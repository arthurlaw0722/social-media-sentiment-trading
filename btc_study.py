"""Local BTC social-sentiment ablation on Qokka's archived daily aggregate CSV.

This is a research reproduction, not an execution system. Supply the unmodified
source file locally; the CLI prints only aggregate results and never writes it.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

DAY = pd.Timedelta(days=1)
FEATURES = {
    "market": ("return_1d", "return_5d", "market_volume_z"),
    "market_and_social_count": ("return_1d", "return_5d", "market_volume_z", "social_count_z"),
    "market_count_and_sentiment": (
        "return_1d", "return_5d", "market_volume_z", "social_count_z", "stance"
    ),
}
COSTS_BPS = (10, 25)
RIDGE = 1.0
FIELDS = ("cryptoId", "source", "start", "duration", "open", "close", "volumeUSD", "count", "positive", "negative")


def read_archive(path: Path) -> pd.DataFrame:
    frame = pd.read_csv(path, usecols=list(FIELDS))
    if set(frame["cryptoId"].astype(str).str.lower()) != {"btc"} or set(frame["source"].astype(str).str.lower()) != {"reddit"}:
        raise ValueError("Use the single BTC Reddit file, not a mixed asset or source file.")
    dates = pd.to_datetime(frame["start"], unit="ms", utc=True, errors="raise")
    if dates.isna().any() or not dates.eq(dates.dt.normalize()).all() or not frame["duration"].eq(86400000).all():
        raise ValueError("Expected UTC-midnight 24-hour buckets.")
    frame = frame.set_index(pd.DatetimeIndex(dates, name="bucket_start")).sort_index()
    if frame.index.has_duplicates:
        raise ValueError("Duplicate bucket starts are not allowed.")
    # The archive includes a 2020-01-01 boundary row. Restrict to calendar 2019.
    frame = frame.loc["2019"].copy()
    expected = pd.date_range("2019-01-01", "2019-12-31", freq="D", tz="UTC", name="bucket_start")
    if not frame.index.equals(expected):
        raise ValueError("Expected each UTC daily bucket in calendar 2019.")
    for name in ("open", "close", "volumeUSD", "count", "positive", "negative"):
        frame[name] = pd.to_numeric(frame[name], errors="raise")
    required = frame[["open", "close", "volumeUSD", "count"]].to_numpy()
    if not np.isfinite(required).all() or (frame[["open", "close", "volumeUSD"]] <= 0).any().any():
        raise ValueError("Expected finite positive prices and volumes.")
    if (frame["count"] < 0).any() or not (frame["count"].mod(1)==0).all():
        raise ValueError("Discussion counts must be nonnegative integers.")
    active = frame["count"].gt(0)
    shares = frame.loc[active, ["positive", "negative"]]
    if not (shares.ge(0).all().all() and shares.le(1).all().all() and shares.sum(axis=1).le(1.000001).all()):
        raise ValueError("Reported positive and negative discussion shares must be valid proportions.")
    return frame


def prior_z(series: pd.Series) -> pd.Series:
    previous = series.shift(1).rolling(30, min_periods=30)
    sd = previous.std(ddof=0)
    return (series-previous.mean()) / sd.where(sd>1e-12)


def design(frame: pd.DataFrame) -> pd.DataFrame:
    idx = frame.index
    return pd.DataFrame({
        "return_1d": frame["close"].pct_change(),
        "return_5d": frame["close"].pct_change(5),
        "market_volume_z": prior_z(np.log(frame["volumeUSD"])),
        "social_count_z": prior_z(np.log1p(frame["count"])),
        # Do not use the provider's adjusted score, which mixes count with polarity.
        "stance": (frame["positive"]-frame["negative"]).where(frame["count"].gt(0)),
        "available_at": idx+DAY,
        "execution_at": idx+2*DAY,
        "label_end": idx+3*DAY,
        "target": frame["open"].shift(-3)/frame["open"].shift(-2)-1,
    }, index=idx)


def split(data: pd.DataFrame):
    # Fix the calendar boundary before handling missing feature rows.
    cutoff = data.index[len(data)*3//5]
    first_test_available = cutoff+DAY
    clean = data.dropna()
    clean = clean.loc[np.isfinite(clean.select_dtypes("number")).all(axis=1)]
    train = clean.loc[(clean.index<cutoff) & (clean["label_end"]<first_test_available)]
    test = clean.loc[clean.index>=cutoff]
    if min(len(train),len(test))<50:
        raise ValueError("The common sample needs at least 50 rows on each side of the cutoff.")
    # A dropped test day must not masquerade as continuously held exposure.
    if not test.index.equals(pd.date_range(test.index[0],test.index[-1],freq="D",name=test.index.name)):
        raise ValueError("Evaluation rows are not continuous; audit missing source buckets first.")
    return train,test


def predict(train: pd.DataFrame, test: pd.DataFrame, features: tuple[str,...]) -> np.ndarray:
    x = train.loc[:,list(features)].to_numpy(dtype=float)
    z = test.loc[:,list(features)].to_numpy(dtype=float)
    mu, sd = x.mean(axis=0), x.std(axis=0)
    sd = np.where(sd>1e-12,sd,1)
    x,z=(x-mu)/sd,(z-mu)/sd
    y=train["target"].to_numpy()
    beta=np.linalg.solve(x.T@x+RIDGE*np.eye(x.shape[1]),x.T@(y-y.mean()))
    return y.mean()+z@beta


def simulate(pred: np.ndarray, actual: np.ndarray, bps: int) -> dict:
    held=pred>0
    turn=np.abs(np.diff(held.astype(int),prepend=0))
    equity=np.cumprod((1+held*actual)*(1-turn*bps/10_000))
    peak=np.maximum.accumulate(np.r_[1.,equity])[1:]
    return {
        "net": float(equity[-1]-1), "drawdown": float((equity/peak-1).min()),
        "exposure": float(held.mean()), "trade_sides": int(turn.sum()),
    }


def score(pred: np.ndarray, actual: np.ndarray) -> dict:
    a,b=pd.Series(pred).rank(),pd.Series(actual).rank()
    ic = None if a.nunique()<2 or b.nunique()<2 else float(a.corr(b))
    return {"rank_ic":ic, "direction_accuracy":float(((pred>0)==(actual>0)).mean()),
            "costs":{str(c):simulate(pred,actual,c) for c in COSTS_BPS}}


def evaluate(frame: pd.DataFrame) -> dict:
    tr,te=split(design(frame))
    actual=te["target"].to_numpy()
    result={
        "protocol":"btc-usd-reddit-ablation-v1",
        "source_days":len(frame),
        "source_first":str(frame.index[0].date()), "source_last":str(frame.index[-1].date()),
        "train_rows":len(tr), "test_rows":len(te),
        "last_training_label_available":tr.label_end.max().isoformat(),
        "first_test_available":te.available_at.min().isoformat(),
        "test_first_execution":te.execution_at.min().isoformat(),
        "test_last_exit":te.label_end.max().isoformat(),
        "models": {},
    }
    for key,features in FEATURES.items():
        pred=predict(tr,te,features)
        result["models"][key]=score(pred,actual)
    return result


if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path, help="Original BTC Reddit Qokka CSV")
    args=parser.parse_args()
    print(json.dumps(evaluate(read_archive(args.csv)),indent=2,allow_nan=False))
