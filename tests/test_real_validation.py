"""Deterministic research-orchestration fixtures, never empirical alpha."""
import json
from pathlib import Path
import numpy as np
import pandas as pd
import pytest
from jsonschema import Draft202012Validator

import run_real_validation as r
import backtest_engine as q
from test_backtest_engine import fixture


def test_timestamp_normalization_and_selection():
    dates = pd.date_range("2025-01-01","2025-07-01",freq="D",tz="UTC")
    rows = [
        {"tweet_text":f"{asset} observation {i}", "tweet_created_at":int(t.timestamp()*1000),"tweet_type":"tweet"}
        for i,t in enumerate(dates) for asset in r.ASSETS
    ]
    rows += [{"tweet_text":"BTC retweet", "tweet_created_at":int(dates[-1].timestamp()*1000),"tweet_type":"retweet"},
             {"tweet_text":"BTC bad", "tweet_created_at":"bad"}]
    raw,scan = r.extract_posts(rows,pd.Timestamp("2025-08-01",tz="UTC"))
    assert scan["invalid_asset_matched_timestamps"]==1
    posts,start,end=r.select_window(raw,6)
    assert set(posts)=={"BTC","ETH"}
    assert end==dates[-1]+pd.Timedelta(hours=1)
    assert start==dates[1]
    assert all(len(x)==len(dates)-1 for x in posts.values())


def test_undated_and_short_archive_refused():
    with pytest.raises(ValueError,match="timestamp/text"):
        r.extract_posts([{"text":"BTC ETH sentiment"}],pd.Timestamp.now(tz="UTC"))
    rows=[{"text":"BTC ETH event","timestamp":"2025-01-01"}]
    raw,_=r.extract_posts(rows,pd.Timestamp.now(tz="UTC"))
    with pytest.raises(ValueError,match="three months"):
        r.select_window(raw,6)


def test_block_bootstrap_and_holm():
    rng=np.random.default_rng(12)
    positive=r.block_test(rng.normal(.01,.005,70),repetitions=999)
    negative=r.block_test(rng.normal(-.01,.005,70),repetitions=999)
    assert positive["p_value"]<.05 and negative["p_value"]>.95
    assert r.block_test(np.zeros(5))["p_value"] is None
    assert r.block_test(np.zeros(70))["p_value"]==1
    r.holm_adjust([positive,negative])
    assert positive["holm_p_value"]>=positive["p_value"]
    assert negative["holm_p_value"]>=negative["p_value"]


def test_regime_threshold_is_frozen():
    frame=fixture("BTC",2400).set_index("timestamp")
    cutoff=frame.index[1800]
    labels,med,n=r.regime_labels(frame,cutoff)
    changed=frame.copy()
    changed.loc[changed.index>cutoff,"close"]*=100
    other,med2,n2=r.regime_labels(changed,cutoff)
    assert med==med2 and n==n2
    pd.testing.assert_series_equal(labels.loc[:cutoff],other.loc[:cutoff])


def test_real_report_schema(tmp_path):
    path=tmp_path/"processed_features_BTC.parquet"
    data=fixture("BTC",2400)
    data.to_parquet(path)
    path.with_suffix(".json").write_text(json.dumps({"asset":"BTC","classifier":{"revision":"test"}}))
    out=q.run(path,"BTC",mode="static")
    dataset={"market_start":"fixture","market_end":"fixture","first_post_available":"fixture",
             "last_post_available":"fixture","total_raw_posts":100,"filtered_count":1,"filtered_ratio":.01,
             "clean_posts":99,"valid_price_buckets":2400,"hourly_buckets":2400,
             "observed_sentiment_buckets":2400,"observed_sentiment_fraction":1.,
             "valid_volume_z_buckets":2232,"longest_clean_post_gap_hours":1.}
    out=r.assess(data.set_index("timestamp"),out,dataset)
    for outcome in ("predictive_log_loss_improvement","economic_net_daily_return_improvement"):
        r.holm_adjust([e[outcome] for h in out["validation"]["horizons"].values() for e in h["paired_tests"].values()])
    schema=json.loads((Path(__file__).resolve().parents[1]/"pulse_output.schema.json").read_text())
    Draft202012Validator(schema).validate(out)
    report=r.render_report({"BTC":out},{"dataset":"fixture","revision":"test","archive_rows_scanned":100})
    assert "Log-loss" in report and "Holm p" in report and "regime" in report.lower()
    assert "Net return %" in report


def test_midnight_close_assigned_to_completed_day():
    strategy={"equity_curve":[{"timestamp":"2025-01-05T23:00:00+00:00","equity":1.0},
                             {"timestamp":"2025-01-06T00:00:00+00:00","equity":1.1},
                             {"timestamp":"2025-01-06T01:00:00+00:00","equity":1.21}]}
    returns=r.daily_returns(strategy)
    assert list(returns.index.day)==[5,6]
    assert returns.iloc[0]==pytest.approx(.1)
    assert returns.iloc[1]==pytest.approx(.1)
