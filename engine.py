"""Input contracts, NLP and a causal long/cash research backtest."""
from dataclasses import dataclass
from io import BytesIO, StringIO
import csv

import numpy as np
import pandas as pd
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

MAX_BYTES = 8 * 1024 * 1024
MAX_POSTS = 25_000
MAX_BARS = 10_000


class DataError(ValueError):
    """Invalid research input. Messages never echo user-supplied text."""


@dataclass(frozen=True)
class Quality:
    input_rows: int
    accepted_rows: int
    duplicates: int = 0
    excluded: int = 0


def read_csv(raw: bytes, required: set[str], limit: int) -> pd.DataFrame:
    if not raw or len(raw) > MAX_BYTES:
        raise DataError("Choose a non-empty CSV of at most 8 MB.")
    try:
        reader = csv.reader(StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
        header = next(reader, [])
        if len(set(header)) != len(header) or not all(header):
            raise DataError("CSV column names must be non-empty and unique.")
        for i, row in enumerate(reader, 1):
            if i > limit:
                raise DataError(f"The CSV may contain at most {limit:,} data rows.")
            if row and len(row) != len(header):
                raise DataError(f"CSV record {i + 1:,} has the wrong number of fields.")
        frame = pd.read_csv(BytesIO(raw), dtype="string", nrows=limit + 1,
                            encoding="utf-8-sig", keep_default_na=False)
    except DataError:
        raise
    except (UnicodeError, ValueError, csv.Error):
        raise DataError("Could not parse the file as a UTF-8, comma-separated CSV.") from None
    if not required.issubset(frame):
        raise DataError("Missing columns: " + ", ".join(sorted(required - set(frame))))
    if not 1 <= len(frame) <= limit:
        raise DataError(f"The CSV must have between 1 and {limit:,} data rows.")
    return frame


def load_prices(raw: bytes) -> tuple[pd.DataFrame, Quality]:
    df = read_csv(raw, {"date", "close"}, MAX_BARS)
    date = df["date"].str.strip()
    if not date.str.fullmatch(r"\d{4}-\d{2}-\d{2}").all():
        raise DataError("Price dates must be session labels in YYYY-MM-DD format.")
    dates = pd.to_datetime(date, format="%Y-%m-%d", utc=True, errors="coerce")
    close = pd.to_numeric(df["close"], errors="coerce").to_numpy(dtype=float, na_value=np.nan)
    if dates.isna().any() or not (np.isfinite(close) & (close > 0)).all():
        raise DataError("Every price row must have a valid date and a finite positive close.")
    if dates.duplicated().any():
        raise DataError("Price dates must be unique. Upload one asset and one close per session.")
    p = pd.DataFrame({"close": close}, index=pd.DatetimeIndex(dates, name="session")).sort_index()
    with np.errstate(over="ignore", invalid="ignore"):
        returns = p["close"].pct_change().iloc[1:].to_numpy()
    if len(p) < 4 or not np.isfinite(returns).all() or (returns <= -1).any():
        raise DataError("Use at least four sessions with numerically valid close-to-close returns.")
    return p, Quality(len(p), len(p))


def load_posts(raw: bytes) -> tuple[pd.DataFrame, Quality]:
    df = read_csv(raw, {"timestamp", "text"}, MAX_POSTS)
    stamp = df["timestamp"].str.strip()
    # Missing timezone is ambiguous: do not silently guess how to align.
    valid_shape = stamp.str.fullmatch(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(?::\d{2}(?:\.\d{1,9})?)?(?:Z|[+-]\d{2}:?\d{2})")
    ts = pd.to_datetime(stamp.where(valid_shape), utc=True, errors="coerce", format="mixed")
    txt = df["text"].str.strip()
    valid = ts.notna() & txt.str.len().between(1, 4000)
    posts = pd.DataFrame({"date": ts[valid].dt.normalize(), "text": txt[valid]})
    if posts.empty:
        raise DataError("No usable posts. Use timestamp with Z or a UTC offset, and non-empty text up to 4,000 characters.")
    norm = posts["text"].str.replace(r"\s+", " ", regex=True).str.casefold()
    clean = posts.loc[~posts.assign(_key=norm).duplicated(["date", "_key"])].copy()
    return clean, Quality(len(df), len(clean), len(posts) - len(clean), int((~valid).sum()))


def score_posts(posts: pd.DataFrame) -> pd.DataFrame:
    """Return daily aggregates only; never return post-level text or identities."""
    analyzer = SentimentIntensityAnalyzer()
    compound = posts["text"].map(lambda s: analyzer.polarity_scores(s)["compound"]).astype(float)
    data = pd.DataFrame({"signal_date": posts["date"], "compound": compound,
                         "positive": compound >= 0.05, "negative": compound <= -0.05})
    return (data.groupby("signal_date", sort=True)
            .agg(posts=("compound", "size"), total_score=("compound", "sum"),
                 positive=("positive", "sum"), negative=("negative", "sum"))
            .assign(sentiment=lambda t: t.total_score / t.posts))


def run_backtest(prices: pd.DataFrame, daily: pd.DataFrame, threshold: float = 0.20,
                 min_posts: int = 3, cost_bps: float = 10) -> pd.DataFrame:
    if not (0 <= threshold <= 1 and 1 <= min_posts <= MAX_POSTS and 0 <= cost_bps <= 500):
        raise DataError("Backtest parameters are outside the supported range.")
    if len(prices) < 4:
        raise DataError("The selected period needs at least four market sessions.")
    idx = prices.index
    results = prices.copy()
    # Every UTC day's posts are available at end of that day. A row labelled
    # session T can ONLY use complete UTC days strictly earlier than T.
    known = daily.loc[(daily.index >= idx[0]) & (daily.index < idx[-1])].copy()
    known["session"] = idx[idx.searchsorted(known.index, side="right")]
    grouped = known.groupby("session")[["total_score", "posts", "positive", "negative"]].sum()
    results = results.join(grouped)
    for col in ["posts", "positive", "negative"]:
        results[col] = results[col].fillna(0).astype(int)
    results["sentiment"] = results["total_score"] / results["posts"].replace(0, np.nan)
    results["eligible"] = results["posts"] >= min_posts
    # Position chosen after marking the current close. It only earns return
    # from this close to the next one. Fees are charged on each position change.
    results["position"] = (results["eligible"] & (results["sentiment"] > threshold)).astype(int)
    results["exposure"] = results["position"].shift(1, fill_value=0)
    results["turnover"] = (results["position"] - results["exposure"]).abs()
    results["market_return"] = results["close"].pct_change().fillna(0.0)
    results["cost"] = results["turnover"] * (cost_bps / 10_000)
    results["strategy_return"] = ((1 + results["exposure"] * results["market_return"])
                                  * (1 - results["cost"]) - 1)
    with np.errstate(over="ignore", under="ignore", invalid="ignore"):
        results["equity"] = (1 + results["strategy_return"]).cumprod()
        results["benchmark"] = (1 + results["market_return"]).cumprod()
    equity = results[["equity", "benchmark"]].to_numpy()
    if not np.isfinite(equity).all() or (equity <= 0).any():
        raise DataError("Equity cannot be represented for these prices. Verify adjusted closes or use a shorter range.")
    results["drawdown"] = results["equity"] / results["equity"].cummax().clip(lower=1) - 1
    return results.drop(columns="total_score")


def metrics(results: pd.DataFrame, periods_per_year: int) -> dict[str, float | int | None]:
    series = results["strategy_return"].iloc[1:]
    sd = series.std(ddof=1)
    counts = results["position"].diff().fillna(results["position"].iloc[0])
    return {
        "net": float(results["equity"].iloc[-1] - 1),
        "benchmark": float(results["benchmark"].iloc[-1] - 1),
        "max_drawdown": float(results["drawdown"].min()),
        "sharpe": float(series.mean() / sd * np.sqrt(periods_per_year)) if sd > 1e-12 else None,
        "entries": int((counts > 0).sum()),
        "exposure": float(results["exposure"].iloc[1:].mean()),
        "coverage": float((results["posts"].iloc[1:] > 0).mean()),
    }


def demo_csvs() -> tuple[bytes, bytes]:
    """Reproducible synthetic prices and fake posts. Not taken from Reddit."""
    rng = np.random.default_rng(11473)
    dates = pd.bdate_range("2025-01-06", periods=142, tz="UTC")
    regime = np.sin(np.arange(len(dates)) / 10) + rng.normal(0, 0.26, len(dates))
    moves = rng.normal(0.0002, 0.015, len(dates))
    moves[1:] += 0.003 * regime[:-1]
    prices = pd.DataFrame({"date": dates.strftime("%Y-%m-%d"), "close": np.round(100 * np.cumprod(1 + moves), 4)})
    positive = ["Strong results and great execution", "Love the upside, excellent numbers", "Very optimistic, solid growth",
                "Happy with the great report", "Impressive quarter and confident outlook", "Strong recovery, really good momentum"]
    neutral = ["Waiting for the next results", "Trading range unchanged", "The company issued an update"]
    negative = ["Awful numbers and weak demand", "Worried about the risk and losses", "Terrible guidance, very disappointing",
                "Bad report and poor execution", "Unhappy with the slow recovery", "I hate the ugly numbers"]
    records = []
    for i, day in enumerate(dates):
        pool = positive if regime[i] > 0.22 else negative if regime[i] < -0.22 else neutral
        if i % 17 == 0:
            continue
        for j in rng.choice(len(pool), size=min(len(pool), int(rng.integers(3, 7))), replace=False):
            records.append({"timestamp": (day + pd.Timedelta(hours=15, minutes=int(j))).isoformat(), "text": pool[j]})
    posts = pd.DataFrame(records)
    return prices.to_csv(index=False).encode(), posts.to_csv(index=False).encode()
