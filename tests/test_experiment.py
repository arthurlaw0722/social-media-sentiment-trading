import numpy as np
import pandas as pd
import pytest

from engine import DataError
from experiment import COST_BPS, evaluate


def fixture():
    dates = pd.bdate_range("2025-01-06", periods=100, tz="UTC", name="session")
    prices = pd.DataFrame({"close": 100 * 1.005 ** np.arange(len(dates))}, index=dates)
    daily = pd.DataFrame({key: pd.Series(dtype="float64") for key in
                          ("posts", "total_score", "positive", "negative")},
                         index=pd.DatetimeIndex([],tz="UTC"))
    return prices, daily


def test_uncovered_social_never_alters_baseline():
    prices, daily = fixture()
    trial = evaluate(prices,daily)
    assert trial.warmup_sessions == 70
    assert trial.ledger.index[0] == prices.index[70]
    assert trial.kept_sessions == trial.vetoed_sessions == 0
    assert trial.summary.loc["Price trend"].equals(trial.summary.loc["Price trend + sentiment"])
    assert trial.ledger.iloc[0]["baseline_equity"] == pytest.approx(1-COST_BPS/10_000)
    assert trial.ledger.iloc[1]["baseline_equity"] == pytest.approx((1-COST_BPS/10_000)*1.005)


def test_social_veto_appears_only_after_trade_lag():
    prices, daily = fixture()
    execution = prices.index[73]
    when_signal_is_known = prices.index[72]
    yesterday = when_signal_is_known - pd.Timedelta(days=1)
    daily.loc[yesterday] = [4,-3.2,0,4]
    trial = evaluate(prices,daily)
    row=trial.ledger.loc[execution]
    assert row["decision_session"] == when_signal_is_known
    assert row["baseline_position"] == 1 and row["sentiment_position"] == 0
    assert trial.ledger.loc[when_signal_is_known,"sentiment_position"] == 1
    assert trial.ledger.loc[execution,"sentiment_turnover"] == 1
    assert trial.vetoed_sessions == 1
    assert trial.vetoed_mean_return == pytest.approx(.005)


def test_later_posts_cannot_change_earlier_trades():
    prices,daily=fixture()
    cutoff=prices.index[81]
    original=evaluate(prices,daily).ledger.loc[:cutoff]
    daily.loc[cutoff]=[12,-9.6,0,12]
    updated=evaluate(prices,daily).ledger.loc[:cutoff]
    pd.testing.assert_frame_equal(original,updated)


def test_comparison_rejects_a_tiny_price_window():
    prices,daily=fixture()
    with pytest.raises(DataError,match="80 price sessions"):
        evaluate(prices.iloc[:79],daily)
