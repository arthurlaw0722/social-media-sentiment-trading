"""Fixed-protocol ablation: can covered sentiment improve a price-only rule?"""
from dataclasses import dataclass

import numpy as np
import pandas as pd

from engine import DataError, run_backtest

RULESET = "momentum-sentiment-v1"
MIN_SESSIONS = 80
MOMENTUM_LOOKBACK = 5
MIN_POSTS = 3
SENTIMENT_THRESHOLD = .20
COST_BPS = 10
MIN_COVERED_OPPORTUNITIES = 20
MIN_PER_GROUP = 5


@dataclass(frozen=True)
class Experiment:
    ledger: pd.DataFrame
    summary: pd.DataFrame
    warmup_sessions: int
    kept_sessions: int
    vetoed_sessions: int
    kept_mean_return: float | None
    vetoed_mean_return: float | None


def _simulate(wanted, market_return):
    held = wanted.shift(1, fill_value=0)
    turnover = (wanted-held).abs()
    net = (1 + held*market_return) * (1-turnover*COST_BPS/10_000) - 1
    with np.errstate(over="ignore", under="ignore", invalid="ignore"):
        equity = (1+net).cumprod()
    if not np.isfinite(equity).all() or (equity<=0).any():
        raise DataError("Numerical overflow in the fixed-protocol equity curve. Check the price data.")
    entries = int(((wanted-held)>0).sum())
    peak = equity.cummax().clip(lower=1)
    return equity, turnover, {
        "Net return": float(equity.iloc[-1]-1),
        "Max drawdown": float((equity/peak-1).min()),
        "Exposure": float(held.iloc[1:].mean()),
        "Entries": entries
    }


def evaluate(prices: pd.DataFrame, daily: pd.DataFrame) -> Experiment:
    """Hold out the final 30% of supplied sessions; never tune on either slice.

    At close t, use the close and complete prior-UTC-day sentiment. Execute
    at close t+1, then earn return from t+1 to t+2. Flat at holdout start
    before the first close's execution. Missing sentiment leaves the price
    rule unchanged, making the policies differ only on covered observations.
    """
    if len(prices)<MIN_SESSIONS:
        raise DataError(f"The signal comparison requires at least {MIN_SESSIONS} price sessions.")
    split = 7*len(prices)//10
    aligned = run_backtest(prices,daily,SENTIMENT_THRESHOLD,MIN_POSTS,0)
    momentum = prices["close"].pct_change(MOMENTUM_LOOKBACK)
    positive_trend = momentum.gt(0)
    covered = (aligned["posts"]>=MIN_POSTS) & aligned["sentiment"].notna()
    allow = ~covered | aligned["sentiment"].gt(SENTIMENT_THRESHOLD)
    ledger = pd.DataFrame({
        "close": prices["close"], "decision_session": prices.index.to_series().shift(1),
        "decision_momentum": momentum.shift(1),
        "decision_posts": aligned["posts"].shift(1),
        "decision_sentiment": aligned["sentiment"].shift(1),
        "covered": covered.shift(1,fill_value=False),
        "baseline_position": positive_trend.shift(1,fill_value=False).astype(int),
        "sentiment_position": (positive_trend & allow).shift(1,fill_value=False).astype(int)
    }).iloc[split:].copy()
    ret = ledger["close"].pct_change().fillna(0)
    ledger["market_return"] = ret
    ledger["next_market_return"] = ret.shift(-1)
    stats = {}
    for tag, title in (("baseline","Price trend"),("sentiment","Price trend + sentiment")):
        eq, turnover, st = _simulate(ledger[tag+"_position"],ret)
        ledger[tag+"_equity"],ledger[tag+"_turnover"] = eq,turnover
        stats[title]=st
    # Diagnose the actual opportunities where the social gate could differ.
    # The final close has no measured following return and is excluded here.
    opportunities = (ledger["baseline_position"]==1) & ledger["covered"] & ledger["next_market_return"].notna()
    kept = ledger.loc[opportunities & (ledger["sentiment_position"]==1),"next_market_return"]
    vetoed = ledger.loc[opportunities & (ledger["sentiment_position"]==0),"next_market_return"]
    return Experiment(
        ledger,pd.DataFrame.from_dict(stats,orient="index").rename_axis("Rule"),split,len(kept),len(vetoed),
        float(kept.mean()) if len(kept) else None,float(vetoed.mean()) if len(vetoed) else None,
    )
