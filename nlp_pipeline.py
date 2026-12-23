#!/usr/bin/env python3
"""Offline research pipeline; no trading, API keys, or public data uploads."""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import re
import time
import unicodedata
from pathlib import Path
from typing import Callable

import numpy as np
import pandas as pd

LOG = logging.getLogger("pulse.nlp")
HOUR = pd.Timedelta(hours=1)
ASSETS = {
    "BTC": ("CRYPTO", "ElKulako/cryptobert", "StephanAkkerman/financial-tweets-crypto", "bitcoin"),
    "ETH": ("CRYPTO", "ElKulako/cryptobert", "StephanAkkerman/financial-tweets-crypto", "ethereum|ether"),
    "SOL": ("CRYPTO", "ElKulako/cryptobert", "StephanAkkerman/financial-tweets-crypto", "solana"),
    "BNB": ("CRYPTO", "ElKulako/cryptobert", "StephanAkkerman/financial-tweets-crypto", "binance coin|bnb chain"),
    "XRP": ("CRYPTO", "ElKulako/cryptobert", "StephanAkkerman/financial-tweets-crypto", "ripple"),
    "NVDA": ("US_EQUITIES", "ProsusAI/finbert", "StephanAkkerman/financial-tweets-stocks", "nvidia"),
    "TSLA": ("US_EQUITIES", "ProsusAI/finbert", "StephanAkkerman/financial-tweets-stocks", "tesla"),
    "AAPL": ("US_EQUITIES", "ProsusAI/finbert", "StephanAkkerman/financial-tweets-stocks", "apple"),
    "MSFT": ("US_EQUITIES", "ProsusAI/finbert", "StephanAkkerman/financial-tweets-stocks", "microsoft"),
    "AMD": ("US_EQUITIES", "ProsusAI/finbert", "StephanAkkerman/financial-tweets-stocks", "advanced micro devices"),
}
CRYPTO_ASSETS = tuple(a for a, spec in ASSETS.items() if spec[0] == "CRYPTO")
EQUITY_ASSETS = tuple(a for a, spec in ASSETS.items() if spec[0] == "US_EQUITIES")

def resolve_assets(values, universe=tuple(ASSETS)):
    """Resolve all or explicit unique tickers, preserving registry order."""
    values = [str(v).upper() for v in values]
    if values == ["ALL"]:
        return tuple(universe)
    if not values or "ALL" in values or set(values)-set(universe):
        raise ValueError(f"Select all or tickers from {tuple(universe)}")
    return tuple(a for a in universe if a in values)

SLANG = {"rekt": -.90, "rug pull": -.95, "liquidated": -.85, "fud": -.60,
         "diamond hands": .75, "whale alert": .65, "earnings beat": .80, "guidance cut": -.85}
EQUITY_SLANG = {"earnings beat":.80,"guidance cut":-.85,"price target raised":.70,"short squeeze":.65}
CASHTAG = re.compile(r"(?<!\w)\$[A-Za-z][A-Za-z0-9]{0,14}(?!\w)")
SPAM = re.compile(r"\b(?:airdrops?|giveaways?|dm\s+me)\b", re.I)
METADATA = ("followers", "likes", "replies", "retweets")
PRICE_COLS = ["open", "high", "low", "close", "volume"]


def utc(value):
    return pd.Timestamp(value).tz_localize("UTC") if pd.Timestamp(value).tzinfo is None else pd.Timestamp(value).tz_convert("UTC")


def validate_window(start, end):
    start, end = utc(start), utc(end)
    if start != start.floor("h") or end != end.floor("h") or start >= end:
        raise ValueError("start/end must be increasing UTC hour boundaries (end exclusive)")
    if end > pd.Timestamp.now(tz="UTC").floor("h"):
        raise ValueError("end must not be in the future")
    return start, end


def bucket_end(timestamps):
    """[10:00,11:00) maps to 11:00, including posts at exactly 10:00."""
    return pd.to_datetime(timestamps, utc=True, errors="raise").dt.floor("h") + HOUR


def _scalar_time(value):
    return pd.to_datetime(value, utc=True, errors="coerce")


def _asset_match(text, asset, tickers=None):
    if isinstance(tickers, (list, tuple, np.ndarray)):
        if any(str(t).upper().lstrip("$") == asset for t in tickers):
            return True
    return bool(re.search(rf"(?<![\w])(?:\$|#)?(?:{asset}|{ASSETS[asset][3]})(?![\w])", text, re.I))


def normalise_posts(raw: pd.DataFrame, asset: str, start, end) -> pd.DataFrame:
    """Use the latest known publication/first-availability/edit time; don't invent timestamps."""
    data = raw.copy()
    if "text" not in data or not ({"timestamp", "created_at"} & set(data)):
        raise ValueError("Posts require text plus timestamp or created_at; undated news labels cannot be aligned")
    ts = "created_at" if "created_at" in data else "timestamp"
    data["published_at"] = pd.to_datetime(data[ts], utc=True, errors="coerce", format="mixed")
    if data["published_at"].isna().any():
        raise ValueError("Invalid/missing publication timestamp in posts")
    data["available_at"] = data["published_at"]
    for field in ("first_posted_at", "first_available_at", "edited_at"):
        if field in data:
            candidate = pd.to_datetime(data[field], utc=True, errors="coerce", format="mixed")
            if (data[field].notna() & candidate.isna()).any():
                raise ValueError(f"Invalid {field} timestamp")
            data["available_at"] = data["available_at"].where(candidate.isna() | (candidate <= data["available_at"]), candidate)
    data["text"] = data["text"].fillna("").astype(str)
    if "asset" in data:
        matched = data["asset"].astype(str).str.upper().eq(asset)
    else:
        matched = pd.Series([_asset_match(t, asset, tags) for t, tags in zip(
            data["text"], data.get("tickers", pd.Series([None]*len(data), index=data.index)))], index=data.index)
    if "tweet_type" in data:
        # Retweets can carry the original post's timestamp rather than repost time.
        matched &= data["tweet_type"].fillna("tweet").str.lower().eq("tweet")
    data = data.loc[matched & data["available_at"].ge(start) & data["available_at"].lt(end)].copy()
    for col in METADATA:
        data[col] = pd.to_numeric(data.get(col, pd.Series(np.nan, index=data.index)), errors="coerce")
    # Only explicit point-in-time snapshots may influence historical weights.
    data["metadata_asof"] = pd.to_datetime(data.get("metadata_asof", pd.Series(pd.NaT, index=data.index)),
                                           utc=True, errors="coerce", format="mixed")
    timely = data["metadata_asof"].ge(data["published_at"]) & data["metadata_asof"].lt(bucket_end(data["available_at"]))
    data.loc[~timely, list(METADATA)] = np.nan
    return data[["published_at", "available_at", "text", *METADATA, "metadata_asof"]].reset_index(drop=True)


def load_posts(asset, start, end, csv_path=None, dataset=None, revision=None):
    if csv_path:
        raw = pd.read_csv(csv_path)
        sample_flag = raw.get("synthetic", pd.Series(False,index=raw.index)).astype(str).str.lower().isin(["true","1"])
        if sample_flag.any() and not sample_flag.all():
            raise ValueError("Do not mix synthetic and historical posts in one run")
        source = {"kind": "synthetic_csv" if sample_flag.any() else "local_csv", "file": Path(csv_path).name}
        return normalise_posts(raw, asset, start, end), source
    from datasets import load_dataset
    from huggingface_hub import HfApi
    name = dataset or ASSETS[asset][2]
    sha = revision or HfApi().dataset_info(name).sha
    stream = load_dataset(name, split="train", streaming=True, revision=sha)
    cols = set(stream.column_names or [])
    if cols and ("text" not in cols or not ({"created_at", "timestamp"} & cols)):
        raise ValueError(f"{name} lacks timestamped posts; provide a timestamped CSV or the default financial-tweets dataset")
    keep = ["text", "created_at", "timestamp", "first_posted_at", "first_available_at", "edited_at",
            "tickers", "tweet_type", "asset", *METADATA, "metadata_asof"]
    rows = []
    for r in stream:
        if not ("created_at" in r or "timestamp" in r):
            raise ValueError(f"{name} is undated; cannot be used for time-series features")
        t = _scalar_time(r.get("created_at", r.get("timestamp")))
        # Filter by known availability rather than by potentially older creation time.
        times = [x for x in [t, *[_scalar_time(r.get(k)) for k in
                 ("first_posted_at", "first_available_at", "edited_at")]] if pd.notna(x)]
        if times and start <= max(times) < end and (_asset_match(str(r.get("text", "")), asset, r.get("tickers")) or r.get("asset") == asset):
            rows.append({k: r[k] for k in keep if k in r})
    if not rows:
        raise ValueError(f"No matching timestamped {asset} posts in {name} for the requested dates")
    return normalise_posts(pd.DataFrame(rows), asset, start, end), {"kind":"huggingface","dataset":name,"revision":sha}


def filter_spam(posts: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    """Chronological exact normalized hash dedup; each row counted once."""
    raw = len(posts)
    data = posts.sort_values("available_at", kind="stable").copy()
    text = data["text"].astype(str)
    def digest(s):
        s = unicodedata.normalize("NFKC", s).casefold()
        s = re.sub(r"https?://\S+", "", s)
        return hashlib.sha256(" ".join(s.split()).encode("utf-8")).hexdigest()
    data["text_hash"] = text.map(digest)
    bad = text.str.strip().eq("") | text.str.count(CASHTAG).gt(3) | text.str.contains(SPAM)
    candidates = data.loc[~bad]
    clean = candidates.loc[~candidates["text_hash"].duplicated(keep="first")].copy()
    count = raw-len(clean)
    stats = {"filtered_ratio":count/raw if raw else 0.0, "filtered_count":count, "total_raw_posts":raw,
             "rule_filtered_count":int(bad.sum()), "duplicate_count":len(candidates)-len(clean)}
    LOG.info("Spam filter: %s", stats)
    return clean.reset_index(drop=True), stats


def slang_override(text, base, asset=None):
    terms=EQUITY_SLANG if asset in EQUITY_ASSETS else SLANG
    matches = [value for term, value in terms.items() if re.search(r"(?<!\w)" + re.escape(term).replace(r"\ ", r"\s+") + r"(?!\w)", text, re.I)]
    # Conflicting terms are averaged rather than privileging dictionary order.
    return float(np.mean(matches)) if matches else float(base)


def influence_weights(posts):
    followers = posts["followers"].where(posts["followers"].ge(0))
    engagement = posts[["likes","replies","retweets"]].where(lambda d:d.ge(0)).sum(axis=1,min_count=1)
    engagement_weight = 1 + np.log1p(engagement.fillna(0))
    # Missing followers: neutral unit weight, not a fabricated follower count.
    return (np.log1p(followers) * engagement_weight).where(followers.notna(), 1.0)


def label_indices(id2label):
    labels = {str(v).lower(): int(k) for k,v in id2label.items()}
    pos = labels.get("positive", labels.get("bullish"))
    neg = labels.get("negative", labels.get("bearish"))
    neut = labels.get("neutral")
    if any(v is None for v in (pos, neg, neut)) or len({pos,neg,neut}) != 3:
        raise ValueError(f"Unknown classifier label map: {id2label}")
    return pos, neg, neut


def load_sentiment_predictor(asset: str, device="auto", revision=None):
    """Load one reusable model/tokenizer pair; no remote executable code."""
    import torch
    from transformers import AutoTokenizer, AutoModelForSequenceClassification
    from huggingface_hub import HfApi
    model_name = ASSETS[asset][1]
    if device == "auto":
        device = "cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu"
    revision = revision or HfApi().model_info(model_name).sha
    tokenizer = AutoTokenizer.from_pretrained(model_name, revision=revision, trust_remote_code=False)
    model = AutoModelForSequenceClassification.from_pretrained(model_name, revision=revision,
                                                              trust_remote_code=False, use_safetensors=True).to(device).eval()
    pos, neg, _ = label_indices(model.config.id2label)
    def predictor(texts):
        encoded = tokenizer(texts, padding=True, truncation=True, max_length=128 if asset in CRYPTO_ASSETS else 256,
                            return_tensors="pt")
        with torch.inference_mode():
            probs = model(**{k:v.to(device) for k,v in encoded.items()}).logits.float().softmax(-1).cpu().numpy()
        return probs[:,pos]-probs[:,neg]
    return predictor, {"model":model_name,"revision":revision,"device":device}


def compute_sentiment(posts: pd.DataFrame, asset: str, batch_size=32, device="auto",
                      revision=None, *, predictor: Callable | None = None) -> tuple[pd.DataFrame, dict]:
    """Full softmax p(positive)-p(negative), optional explicit test predictor."""
    result = posts.copy()
    if len(result) == 0:
        raise ValueError("No usable posts after spam filtering")
    if batch_size < 1:
        raise ValueError("batch_size must be positive")
    if predictor is None:
        predictor, info = load_sentiment_predictor(asset, device, revision)
    else:
        info = {"model":ASSETS[asset][1],"revision":revision,"device":"injected-test-predictor"}
    values = []
    for i in range(0,len(result),batch_size):
        texts = result["text"].iloc[i:i+batch_size].tolist()
        scores = np.asarray(predictor(texts),dtype=float)
        if scores.shape != (len(texts),) or not np.isfinite(scores).all() or (np.abs(scores)>1.000001).any():
            raise ValueError("Invalid classifier scores")
        values.extend(slang_override(text, score, asset) for text,score in zip(texts,scores))
    result["sentiment_score"] = values
    result["influence_weight"] = influence_weights(result)
    return result, {**info, "point_in_time_weighted_posts":int(result["followers"].notna().sum())}


def retry(call, attempts=3):
    for i in range(attempts):
        try:
            return call()
        except Exception:
            if i == attempts-1:
                raise
            LOG.warning("Provider call failed; retrying (%s/%s)", i+1, attempts)
            time.sleep(2**i)


def _validate_prices(data):
    if data.empty:
        raise ValueError("Provider returned no completed price bars for requested dates")
    if data["price_close_at"].duplicated().any():
        raise ValueError("Duplicate price closes")
    if not np.isfinite(data[PRICE_COLS].to_numpy(dtype=float)).all():
        raise ValueError("Non-finite OHLCV prices")
    if (data[["open","high","low","close"]] <= 0).any().any() or (data["volume"] < 0).any():
        raise ValueError("Invalid OHLCV prices/volume")
    return data.sort_values("price_close_at")


def load_price_csv(path,start,end):
    data=pd.read_csv(path)
    required={"price_open_at","price_close_at",*PRICE_COLS}
    if not required.issubset(data.columns):
        raise ValueError(f"Price CSV missing: {sorted(required-set(data.columns))}")
    for col in ("price_open_at","price_close_at"):
        data[col]=pd.to_datetime(data[col],utc=True,errors="raise",format="mixed")
    for col in PRICE_COLS:
        data[col]=pd.to_numeric(data[col],errors="raise")
    if data[["price_open_at","price_close_at"]].isna().any().any() or (data.price_close_at<=data.price_open_at).any():
        raise ValueError("Invalid source bar timestamps")
    return _validate_prices(data.loc[data.price_open_at.ge(start)&data.price_close_at.le(end)]), {"provider":"local_csv","file":Path(path).name}


def fetch_prices(asset, start, end, equity_interval="1h"):
    if ASSETS[asset][0] == "CRYPTO":
        import ccxt
        exchange = ccxt.binance({"enableRateLimit":True,"timeout":30_000,"requests_trust_env":True,
            "urls":{"api":{"public":"https://data-api.binance.vision/api/v3"}}})
        since=int(start.timestamp()*1000)
        until=int(end.timestamp()*1000)
        raw=[]
        while since < until:
            chunk=retry(lambda:exchange.public_get_klines({"symbol":f"{asset}USDT","interval":"1h",
                          "startTime":since,"endTime":until-1,"limit":1000}))
            if not chunk:
                break
            raw.extend([int(r[0]), *[float(x) for x in r[1:6]]] for r in chunk if since <= int(r[0]) < until)
            cursor=int(chunk[-1][0])+3_600_000
            if cursor <= since:
                raise RuntimeError("Binance pagination stopped advancing")
            since=cursor
        data=pd.DataFrame(raw,columns=["ms",*PRICE_COLS])
        data["price_open_at"]=pd.to_datetime(data.pop("ms"),unit="ms",utc=True)
        data["price_close_at"]=data["price_open_at"]+HOUR
        return _validate_prices(data.loc[data["price_close_at"].le(end)]), {"provider":"Binance/ccxt","symbol":f"{asset}/USDT","interval":"1h"}
    import yfinance as yf
    import exchange_calendars as xcals
    interval = pd.Timedelta(minutes=30 if equity_interval=="30m" else 60)
    # Yahoo native intraday bars start on exchange-local session boundaries.
    result=retry(lambda:yf.Ticker(asset).history(start=start.to_pydatetime(),end=end.to_pydatetime(),
        interval=equity_interval,auto_adjust=False,prepost=False,actions=False,raise_errors=True))
    if result.empty:
        raise ValueError("Yahoo returned no bars; 1h history is limited, and 30m is limited to recent dates")
    data=result.rename(columns=str.lower)[PRICE_COLS].reset_index(drop=True)
    opens=pd.DatetimeIndex(result.index).tz_convert("UTC")
    calendar=xcals.get_calendar("XNYS")
    session_ends={}
    for date in pd.DatetimeIndex(opens.tz_convert("America/New_York").date).unique():
        session=pd.Timestamp(date)
        if calendar.is_session(session):
            session_ends[session.date()]=(calendar.session_open(session),calendar.session_close(session))
    closes=[]
    for t in opens:
        session=session_ends.get(t.tz_convert("America/New_York").date())
        closes.append(min(t+interval,session[1]) if session and session[0]<=t<session[1] else pd.NaT)
    data["price_open_at"]=opens
    data["price_close_at"]=pd.to_datetime(closes,utc=True)
    data=data.loc[data["price_close_at"].notna() & data["price_open_at"].ge(start) & data["price_close_at"].le(end)]
    return _validate_prices(data), {"provider":"Yahoo Finance/yfinance","symbol":asset,"interval":equity_interval,"adjusted":False}


def build_features(posts: pd.DataFrame, prices: pd.DataFrame, start, end, *, equity_native_grid=False) -> pd.DataFrame:
    """UTC hourly decision grid. Never use a price or post unavailable at its boundary."""
    if equity_native_grid:
        start,end=utc(start),utc(end)
        if start.minute!=30 or end.minute!=30 or start.second or end.second or start>=end or end>pd.Timestamp.now(tz="UTC"):
            raise ValueError("Native equity grid requires completed :30 UTC boundaries")
        offset=pd.Timedelta(minutes=30)
    else:
        start,end=validate_window(start,end)
        offset=pd.Timedelta(0)
    index=pd.date_range(start+HOUR,end,freq="h",name="timestamp")
    data=posts.loc[posts["available_at"].ge(start)&posts["available_at"].lt(end)].copy()
    data["timestamp"]=(data["available_at"]-offset).dt.floor("h")+offset+HOUR
    data["weighted_score"]=data["sentiment_score"]*data["influence_weight"]
    data["positive"]=(data["sentiment_score"]>0).astype(int)
    data["negative"]=(data["sentiment_score"]<0).astype(int)
    hourly=data.groupby("timestamp").agg(post_volume=("sentiment_score","size"),
          weight_sum=("influence_weight","sum"),weighted_score=("weighted_score","sum"),
          mean_score=("sentiment_score","mean"),positive=("positive","sum"),negative=("negative","sum"))
    out=hourly.reindex(index)
    out["post_volume"]=out["post_volume"].fillna(0).astype("int64")
    observed=out["post_volume"].gt(0)
    avg=out["weighted_score"].div(out["weight_sum"].where(out["weight_sum"].gt(0))).fillna(out["mean_score"])
    out["sentiment_index"]=(50*(1+avg)).where(observed)
    # Non-identifying sufficient statistics for exact incremental inference.
    out["sentiment_weight_sum"]=out["weight_sum"].fillna(0)
    out["sentiment_weighted_score_sum"]=out["weighted_score"].fillna(0)
    out["sentiment_unweighted_score_sum"]=(out["mean_score"]*out["post_volume"]).fillna(0)
    out["positive_ratio"]=out["positive"].div(out["post_volume"].where(observed))
    out["negative_ratio"]=out["negative"].div(out["post_volume"].where(observed))
    out["ema_1h"]=out["sentiment_index"].ewm(span=1,adjust=False,ignore_na=False).mean().where(observed)
    out["ema_24h"]=out["sentiment_index"].ewm(span=24,adjust=False,ignore_na=False).mean().where(observed)
    out["sentiment_momentum"]=out["ema_1h"]-out["ema_24h"]
    # Dispersion of directional share, across trailing 24 hours with at least 3 observations.
    out["sentiment_polarization"]=(out["positive_ratio"]-out["negative_ratio"]).rolling(24,min_periods=3).std(ddof=1)
    historical=out["post_volume"].shift(1).rolling(168,min_periods=168)
    out["rolling_168h_mean"]=historical.mean()
    out["rolling_168h_std"]=historical.std(ddof=1)
    out["volume_zscore"]=(out["post_volume"]-out["rolling_168h_mean"])/out["rolling_168h_std"].where(out["rolling_168h_std"].gt(0))
    out["sentiment_observed"]=observed
    # Completed source bars are assigned to the next UTC decision boundary.
    # For exact Binance hours these are true matching closes. Yahoo may close at :30:
    # retain actual price timestamps and count; never invent a quote at the UTC hour.
    bars=prices.loc[prices["price_open_at"].ge(start)&prices["price_close_at"].le(end)].copy()
    bars["timestamp"]=(bars["price_close_at"]-offset).dt.ceil("h")+offset
    bars["price_bar_minutes"]=(bars["price_close_at"]-bars["price_open_at"]).dt.total_seconds()/60
    bar_features=bars.sort_values("price_close_at").groupby("timestamp").agg(
        open=("open","first"),high=("high","max"),low=("low","min"),close=("close","last"),
        volume=("volume","sum"),price_open_at=("price_open_at","first"),
        price_close_at=("price_close_at","last"),price_bar_count=("close","size"),price_bar_minutes=("price_bar_minutes","sum"))
    out=out.join(bar_features)
    out["has_price"]=out["close"].notna()
    out["price_exact_hour"]=out["price_close_at"].eq(out.index)
    out["price_full_hour"]=out["price_exact_hour"] & out["price_open_at"].eq(out.index-HOUR) & out["price_bar_minutes"].eq(60)
    return out.drop(columns=["weighted_score","weight_sum","mean_score","positive","negative"]).reset_index()


def sample_csv(asset,start,end,destination):
    """Explicit synthetic fixture generator, never a silent fallback to invented tweets."""
    themes={
        "NVDA":["earnings beat supported by cash conversion","guidance cut leaves demand uncertain",
                "options positioning is mixed","data centre orders broadened"],
        "TSLA":["delivery estimates are improving","guidance cut weighs on margins",
                "retail positioning remains divided","inventory is building"],
    }
    if asset not in themes:
        raise ValueError("Sample CSV is available for NVDA and TSLA only")
    rows=[]
    for i,t in enumerate(pd.date_range(start+pd.Timedelta(minutes=15),end,freq="3h",inclusive="left")):
        rows.append({"asset":asset,"timestamp":t.isoformat(),"text":f"Fixture {i}: ${asset} {themes[asset][i%4]}",
                     "synthetic":True})
    pd.DataFrame(rows).to_csv(destination,index=False)
    return destination


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    group=p.add_mutually_exclusive_group(required=True)
    group.add_argument("--asset",choices=ASSETS)
    group.add_argument("--assets",nargs="+",help="all or selected tickers (real expanding validation via run_universe_validation.py)")
    p.add_argument("--start",help="UTC inclusive start, e.g. 2026-10-01")
    p.add_argument("--end",help="UTC exclusive end, e.g. 2026-10-15")
    sources=p.add_mutually_exclusive_group()
    sources.add_argument("--posts-csv",type=Path)
    sources.add_argument("--dataset",help="Alternative timestamped HF dataset (train split)")
    sources.add_argument("--sample",action="store_true",help="Explicitly create synthetic equity CSV for a mechanics demo")
    p.add_argument("--dataset-revision")
    p.add_argument("--model-revision")
    p.add_argument("--prices-csv",type=Path,help="Authorized local OHLCV instead of contacting the price provider")
    p.add_argument("--equity-interval",choices=["1h","30m"],default="1h")
    p.add_argument("--batch-size",type=int,default=32)
    p.add_argument("--device",choices=["auto","cpu","cuda","mps"],default="auto")
    p.add_argument("--output-dir",type=Path,default=Path("exports"))
    args=p.parse_args(argv)
    logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(message)s")
    if args.assets:
        if args.posts_csv or args.prices_csv or args.sample or args.dataset or args.dataset_revision or args.model_revision or args.equity_interval!="1h":
            p.error("Batch uses pinned real archives and provider-specific 1h bars; use --asset for custom single-asset inputs")
        from run_universe_validation import run_batch,END
        return run_batch(resolve_assets(args.assets),args.output_dir,start=args.start,end=args.end or END,device=args.device,batch_size=args.batch_size,features_only=True)
    if not args.start or not args.end: p.error("--asset requires --start and --end; batch defaults to the pinned archive")
    start,end=validate_window(args.start,args.end)
    args.output_dir.mkdir(parents=True,exist_ok=True)
    csv_path=args.posts_csv
    if args.sample:
        csv_path=sample_csv(args.asset,start,end,args.output_dir/f"synthetic_posts_{args.asset}.csv")
    posts,source=load_posts(args.asset,start,end,csv_path,args.dataset,args.dataset_revision)
    if args.sample:
        source["kind"]="synthetic_csv"
    cleaned,stats=filter_spam(posts)
    if not len(cleaned):
        raise ValueError("No usable posts; check asset, date coverage and filtering")
    native=args.asset in EQUITY_ASSETS and args.equity_interval=="1h"
    if native:
        start,end=start+pd.Timedelta(minutes=30),end-pd.Timedelta(minutes=30)
        posts=posts.loc[posts.available_at.ge(start)&posts.available_at.lt(end)].copy()
        offset=pd.Timedelta(minutes=30)
        boundary=(posts.available_at-offset).dt.floor("h")+offset+HOUR
        posts.loc[~(posts.metadata_asof.notna()&posts.metadata_asof.lt(boundary)),list(METADATA)]=np.nan
        cleaned,stats=filter_spam(posts)
        if cleaned.empty: raise ValueError("No usable posts in native equity window")
    prices,price_source=(load_price_csv(args.prices_csv,start,end) if args.prices_csv else fetch_prices(args.asset,start,end,args.equity_interval))
    scored,model=compute_sentiment(cleaned,args.asset,args.batch_size,args.device,args.model_revision)
    if native:
        from run_equity_validation import validate_bars,audit_corporate_actions
        validate_bars(prices,start,end)
        if not args.prices_csv: price_source["corporate_actions"]=audit_corporate_actions(args.asset,start,end)
    result=build_features(scored,prices,start,end,equity_native_grid=native)
    if native: result["equity_session_mode"]=True
    result.insert(0,"asset",args.asset)
    result["post_data_kind"]=source["kind"]
    out=args.output_dir/f"processed_features_{args.asset}.parquet"
    manifest=out.with_suffix(".json")
    metadata={"asset":args.asset,"start":start.isoformat(),"end":end.isoformat(),"posts":source,"prices":price_source,
              "classifier":model,"filter":stats,"hourly_rows":len(result),"hours_with_posts":int(result["sentiment_observed"].sum()),
              "hours_with_price":int(result["has_price"].sum()),"exact_full_hours":int(result["price_full_hour"].sum()),
              "availability_limit":"Archive collection gaps and missing first-availability timestamps are unknown; current engagement excluded.",
              "research_only":True}
    tmp=out.with_suffix(".parquet.tmp")
    tmp_manifest=manifest.with_suffix(".json.tmp")
    try:
        result.to_parquet(tmp,index=False,engine="pyarrow")
        tmp_manifest.write_text(json.dumps(metadata,indent=2)+"\n",encoding="utf-8")
        tmp.replace(out)
        tmp_manifest.replace(manifest)
    finally:
        tmp.unlink(missing_ok=True)
        tmp_manifest.unlink(missing_ok=True)
    LOG.info("Saved %s and %s",out,manifest)
    return 0


if __name__=="__main__":
    raise SystemExit(main())
