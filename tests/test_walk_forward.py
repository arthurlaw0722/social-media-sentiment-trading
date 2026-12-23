"""Causality, threshold audit, holdout slicing and backward-compatible API tests."""
import json
from pathlib import Path
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator,FormatChecker

import backtest_engine as q
from api_server import create_app,NLPService,DataStore,scenario_row
from test_backtest_engine import fixture


def test_decay_and_sparsity_are_causal():
    d=fixture("BTC",60).set_index("timestamp")
    d["post_volume"]=0; d["sentiment_index"]=np.nan
    d.loc[d.index[2],["post_volume","sentiment_index"]]=[3,90.]
    d.loc[d.index[45],["post_volume","sentiment_index"]]=[1,20.]
    out=q.build_model_features(d)
    assert pd.isna(out.hours_since_last_post.iloc[0])
    assert out.decayed_sentiment.iloc[0]==0.
    assert out.hours_since_last_post.iloc[2]==0.
    assert out.decayed_sentiment.iloc[6]==pytest.approx(.4)
    assert out.decayed_sentiment.iloc[42]==pytest.approx(.8/1024)
    assert out.posts_in_last_3h.iloc[4]==3
    assert out.posts_in_last_3h.iloc[5]==0
    assert out.decayed_sentiment.iloc[45]==pytest.approx(-.6)
    changed=d.copy();changed.loc[changed.index[45]:,"sentiment_index"]=50.
    pd.testing.assert_frame_equal(out.loc[:d.index[44],q.COVERAGE_FEATURES],
                                  q.build_model_features(changed).loc[:d.index[44],q.COVERAGE_FEATURES])


@pytest.fixture(scope="module")
def wf(tmp_path_factory):
    root=tmp_path_factory.mktemp("walk")
    p=root/"processed_features_BTC.parquet"
    data=fixture("BTC",3000)
    # Test with both active and silent periods (not empirical findings).
    sparse=np.arange(len(data))%9<5
    data.loc[sparse,"post_volume"]=0
    data.loc[sparse,"sentiment_index"]=np.nan
    data.to_parquet(p)
    p.with_suffix(".json").write_text(json.dumps({"asset":"BTC","classifier":{"model":"ElKulako/cryptobert","revision":"test","point_in_time_weighted_posts":0}}))
    output=q.run(p,"BTC",mode="walk_forward")
    q.write_json(output,root/"pulse_output_BTC.json")
    return root,q.build_model_features(q.load_features(p,"BTC")),output


def test_fold_thresholds_and_no_future_fit(wf):
    _,d,o=wf
    for horizon,h in o["horizons"].items():
        hours=int(horizon[0])
        folds=h["walk_forward"]["folds"]
        assert len(folds)==3
        assert pd.Timestamp(folds[0]["decision_start"])==d.index[0]+pd.Timedelta(days=90)
        prev=None
        for f in folds:
            cutoff=pd.Timestamp(f["decision_start"])
            assert pd.Timestamp(f["fit_last_label_at"])<pd.Timestamp(f["calibration_start"])
            assert pd.Timestamp(f["calibration_last_label_at"])<pd.Timestamp(f["policy_start"])
            assert pd.Timestamp(f["policy_last_label_at"])<cutoff
            if prev is not None:
                assert cutoff-prev==pd.Timedelta(days=14)
            prev=cutoff
        f=folds[0]; start=pd.Timestamp(f["decision_start"])
        fit,cal,policy,_=q.walk_forward_partitions(q.labelled(d,hours),start)
        changed=d.copy(); changed.loc[changed.index>=start,"close"]*=5
        a,b,c,_=q.walk_forward_partitions(q.labelled(q.build_model_features(changed),hours),start)
        pd.testing.assert_frame_equal(fit,a)
        pd.testing.assert_frame_equal(cal,b)
        pd.testing.assert_frame_equal(policy,c)
        _,threshold=q.fold_model("logistic",q.PRICE_FEATURES+q.WF_SENTIMENT_FEATURES,fit,cal,policy)
        assert threshold==pytest.approx(f["thresholds"]["logistic_price_sentiment"])
        pred=h["oos_predictions"]
        ts=pd.to_datetime([p["timestamp"] for p in pred],utc=True)
        assert ts.is_unique and ts.is_monotonic_increasing
        assert h["conditional_metrics"]["active"]["n"]+h["conditional_metrics"]["silent"]["n"]==len(pred)
        assert all(p["active_social"]==(p["posts_in_last_3h"]>=3) for p in pred)
        for trade in h["backtest"]["xgboost_full"]["trades"]:
            t=pd.Timestamp(trade["signal_at"])
            assert d.loc[t,"posts_in_last_3h"]>=3
            assert pd.Timestamp(trade["entry_at"])>t


def test_schema_and_api_reconstruct(wf):
    root,d,o=wf
    schema=json.loads((Path(__file__).resolve().parents[1]/"pulse_output.schema.json").read_text())
    Draft202012Validator(schema,format_checker=FormatChecker()).validate(o)
    store=DataStore(root,allow_synthetic=True)
    snap=store.load("BTC",require_frame=True)
    models=store.models("BTC",snap)
    assert len(models)==2
    latest=d.loc[d.close.notna()].iloc[[-1]]
    for h,model in models.items():
        assert model.predict(latest)[0]==pytest.approx(o["horizons"][f"{h}h"]["forecast"]["xgboost"]["upside_probability"])
    scenario=scenario_row(d,.5,snap.payload["source_manifest"])
    assert scenario.hours_since_last_post.iloc[0]==0
    assert scenario.decayed_sentiment.iloc[0]==pytest.approx(scenario.sentiment_index.iloc[0]/50-1)
    c=TestClient(create_app(root,allow_synthetic=True,nlp_service=NLPService(loader=lambda a,b,c:(lambda texts:np.full(len(texts),.1),{"model":"test","revision":c,"device":"test"}))))
    response=c.get("/api/v1/pulse/BTC?timeframe=24H")
    assert response.status_code==200
    assert response.json()["horizons"]["1h"]["walk_forward"]["folds"]==o["horizons"]["1h"]["walk_forward"]["folds"]
    live=c.post("/api/v1/predict/live",json={"asset":"BTC","text":"BTC whale alert"})
    assert live.status_code==200,live.text
    assert live.json()["updated_features"]["hours_since_last_post"]==0.


def test_legacy_json_still_accepted(wf):
    root,_,_=wf
    p=root/"processed_features_BTC.parquet"
    old=q.run(p,"BTC",mode="static")
    assert "validation_method" not in old
    schema=json.loads((Path(__file__).resolve().parents[1]/"pulse_output.schema.json").read_text())
    Draft202012Validator(schema).validate(old)


def test_conditional_inference_keeps_empty_days():
    import run_real_validation as r
    dates=pd.date_range("2025-01-01",periods=80,freq="D",tz="UTC")
    rng=np.random.default_rng(4)
    preds=pd.DataFrame({"timestamp":dates,"target":np.ones(80,dtype=int),
                        "active_social":np.arange(80)%2==0,
                        "xgboost_price_only":np.full(80,.5),
                        "xgboost_price_sentiment":rng.uniform(.6,.8,80)})
    p=r.conditional_loss_test(preds,"xgboost",True)
    assert p["n_days"]==80 and p["observed_days"]==40 and p["n_predictions"]==40
    assert p["mean_improvement"]>0 and p["p_value"]<.05
    assert r.conditional_loss_test(preds.iloc[:20],"xgboost",True)["p_value"] is None
    preds.xgboost_price_sentiment=.8
    assert r.conditional_loss_test(preds,"xgboost",True)["p_value"] is None
