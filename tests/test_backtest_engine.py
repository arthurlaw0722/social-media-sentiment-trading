"""No network or financial claims: artificial data tests mechanics and causality."""
import json
from pathlib import Path
from jsonschema import Draft202012Validator, FormatChecker
import numpy as np
import pandas as pd
import pytest

from backtest_engine import (
    ASSETS, PRICE_FEATURES, SENTIMENT_FEATURES, COST, build_model_features,
    chronological_split, fit_model, forward_returns, labelled, load_features,
    main, run_horizon, simulate,
)
from nlp_pipeline import build_features, CRYPTO_ASSETS


def fixture(asset="BTC", n=2400):
    rng = np.random.default_rng(182)
    start = pd.Timestamp("2025-01-01", tz="UTC")
    times = pd.date_range(start, periods=n, freq="h")
    sentiment = rng.uniform(-1, 1, n)
    returns = rng.normal(0, .004, n) + .003 * np.r_[0, sentiment[:-1]]
    close = 100 * np.cumprod(1 + returns)
    opening = np.r_[100, close[:-1]]
    bars = pd.DataFrame({"price_open_at": times, "price_close_at": times + pd.Timedelta(hours=1),
                         "open": opening, "high": np.maximum(opening, close),
                         "low": np.minimum(opening, close), "close": close,
                         "volume": rng.integers(1000, 10000, n)})
    if asset not in CRYPTO_ASSETS:
        # Mimic hourly source closes on :30, with equity session gaps.
        bars["price_open_at"] += pd.Timedelta(minutes=30)
        bars["price_close_at"] += pd.Timedelta(minutes=30)
        ny = bars.price_open_at.dt.tz_convert("America/New_York")
        bars = bars.loc[(ny.dt.dayofweek < 5) & ny.dt.hour.between(9, 14)].copy()
    events = [(t + pd.Timedelta(minutes=10), sentiment[i])
              for i, t in enumerate(times) for _ in range(1 + int(rng.poisson(2)))]
    posts = pd.DataFrame(events, columns=["available_at", "sentiment_score"])
    posts["influence_weight"] = 1.
    out = build_features(posts, bars, start, start + pd.Timedelta(hours=n))
    out["asset"], out["post_data_kind"] = asset, "synthetic_test"
    return out


@pytest.fixture(scope="module")
def data(tmp_path_factory):
    p = tmp_path_factory.mktemp("pulse") / "processed_features_BTC.parquet"
    fixture().to_parquet(p)
    return p, build_model_features(load_features(p, "BTC"))


def test_targets_no_missing_gap_or_stale_mismatch(data):
    _, d = data
    t = d.index[200]
    d = d.copy()
    assert forward_returns(d, 1).loc[t] == pytest.approx(d.close.loc[t+pd.Timedelta(hours=1)]/d.close.loc[t]-1)
    d.loc[t+pd.Timedelta(hours=1), "close"] = np.nan
    assert pd.isna(forward_returns(d, 1).loc[t])
    d.loc[t+pd.Timedelta(hours=4), "price_close_at"] -= pd.Timedelta(minutes=30)
    assert pd.isna(forward_returns(d, 4).loc[t])


def test_chronological_purge(data):
    _, d = data
    for h in (1,4):
        rows = labelled(d, h)
        f, c, o = chronological_split(rows)
        assert len(o) == len(rows)-int(len(rows)*.7)
        assert f.label_end.max() < c.index[0]
        assert c.label_end.max() < o.index[0]
        assert f.index.intersection(o.index).empty
        assert c.index.intersection(o.index).empty


def test_prefix_invariance(data):
    _, d = data
    cutoff = d.index[800]
    changed = d.copy()
    changed.loc[changed.index > cutoff, "close"] *= 4
    left, right = build_model_features(d), build_model_features(changed)
    pd.testing.assert_frame_equal(left.loc[:cutoff, PRICE_FEATURES], right.loc[:cutoff, PRICE_FEATURES])


def test_fit_does_not_depend_oos(data):
    _, d = data
    f,c,o = chronological_split(labelled(d,4))
    columns = PRICE_FEATURES + SENTIMENT_FEATURES
    model = fit_model("logistic", columns, f,c)
    prediction = model.predict(o.iloc[:2])
    changed = o.copy()
    changed.target = 1 - changed.target
    changed.loc[changed.index[2:],columns] = 1000.
    np.testing.assert_allclose(prediction, model.predict(changed.iloc[:2]))


def test_costs_and_lag():
    index = pd.date_range("2025-01-01", periods=5, freq="h", tz="UTC")
    d = pd.DataFrame({"close": [100.,200.,220.,220.,220.], "price_close_at": index,
                      "volume_zscore": [2.]*5},index=index)
    prob = pd.Series([.8,.1,.1,.1,.1], index=index)
    result = simulate(d,index[0],index[-1],prob,"BTC")
    assert result["metrics"]["total_trades"] == 1
    assert result["trades"][0]["entry_at"] == index[1].isoformat()
    assert result["trades"][0]["exit_at"] == index[2].isoformat()
    assert result["equity_curve"][-1]["equity"] == pytest.approx(1.1*(1-COST)**2)
    assert simulate(d,index[0],index[-1],prob*.1,"BTC")["metrics"]["total_trades"] == 0
    d.loc[index[0],"volume_zscore"] = 1.5
    assert simulate(d,index[0],index[-1],prob,"BTC")["metrics"]["total_trades"] == 0


def test_equity_exact_elapsed_and_gap(tmp_path):
    p = tmp_path / "processed_features_NVDA.parquet"
    fixture("NVDA", 6000).to_parquet(p)
    d = build_model_features(load_features(p, "NVDA"))
    for h in (1,4):
        labels = labelled(d,h)
        assert (labels.label_end > labels.index).all()
        assert (labels.label_end - labels.price_close_at == pd.Timedelta(hours=h)).all()
    output = run_horizon(d, "NVDA", 4)
    assert output["split"]["oos_n"] > 30
    assert output["forecast"]["xgboost"]["reference_price_at"] != output["forecast"]["xgboost"]["as_of"]


def test_cli_json_and_attribution(data,tmp_path):
    p,_ = data
    assert main(["--asset","BTC","--input",str(p),"--output-dir",str(tmp_path)]) == 0
    output = json.loads((tmp_path/"pulse_output_BTC.json").read_text())
    schema = json.loads((Path(__file__).resolve().parents[1] / "pulse_output.schema.json").read_text())
    Draft202012Validator(schema, format_checker=FormatChecker()).validate(output)
    assert output["data_kind"] == "synthetic_test"
    assert set(output["horizons"]) == {"1h","4h"}
    for result in output["horizons"].values():
        assert len(result["oos_lead_lag"]) == 8
        assert result["metrics"]["logistic_price_only"]["n"] == result["metrics"]["xgboost_price_sentiment"]["n"]
        for forecast in result["forecast"].values():
            a = forecast["feature_attribution"]
            logit = a["intercept"] + sum(f["contribution"] for f in a["features"])
            assert forecast["upside_probability"] == pytest.approx(1/(1+np.exp(-logit)), abs=1e-6)
        for series in result["backtest"].values():
            assert series["equity_curve"][-1]["position"] == 0
            assert 1 <= len(series["equity_curve"])
            assert series["metrics"]["total_orders"] == series["metrics"]["total_trades"]*2


def test_bad_source_time(data,tmp_path):
    p,_ = data
    d = pd.read_parquet(p)
    d.loc[0,"price_close_at"] = d.loc[0,"timestamp"] + pd.Timedelta(minutes=1)
    path = tmp_path/"bad.parquet"
    d.to_parquet(path)
    with pytest.raises(ValueError, match="Invalid or unavailable"):
        load_features(path,"BTC")
