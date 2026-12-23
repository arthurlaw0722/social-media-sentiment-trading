"""HTTP-level tests use explicit synthetic artifacts; no post/price services contacted."""
import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from jsonschema import Draft202012Validator, FormatChecker

from api_server import NLPService, create_app, scenario_row
from backtest_engine import run, write_json, build_model_features, load_features
from test_backtest_engine import fixture


@pytest.fixture(scope="module")
def artifacts(tmp_path_factory):
    root = tmp_path_factory.mktemp("pulse_api")
    for asset, n in (("BTC",2400),("NVDA",6000)):
        path = root/f"processed_features_{asset}.parquet"
        fixture(asset,n).to_parquet(path)
        path.with_suffix(".json").write_text(json.dumps({
            "asset":asset,"classifier":{"model":"ElKulako/cryptobert" if asset=="BTC" else "ProsusAI/finbert",
                                      "revision":"test-revision","point_in_time_weighted_posts":0},
        }))
        write_json(run(path,asset,mode="static"),root/f"pulse_output_{asset}.json")
    return root


@pytest.fixture
def client(artifacts):
    loaded = []
    def loader(asset, device, revision):
        loaded.append(asset)
        return lambda texts: np.full(len(texts), .15), {"model":"test", "revision":revision,"device":"test"}
    service = NLPService(loader=loader)
    return TestClient(create_app(artifacts,allow_synthetic=True,nlp_service=service)), loaded


def test_get_exact_contract_and_windows(client):
    c,_ = client
    schema = json.loads((Path(__file__).resolve().parents[1]/"pulse_output.schema.json").read_text())
    validator = Draft202012Validator(schema,format_checker=FormatChecker())
    for span, hours in (("1H",1),("4H",4),("24H",24),("7D",168)):
        r = c.get(f"/api/v1/pulse/BTC?timeframe={span}")
        assert r.status_code == 200, r.text
        q = r.json()
        validator.validate(q)
        assert len(q["dashboard"]["rows"]) == hours
        assert q["dashboard"]["rows"][-1]["time"]-q["dashboard"]["start"] == hours*3600000
        assert q["window"]["metrics_scope"] == "full_oos"
        start,end = map(pd.Timestamp,(q["window"]["start"],q["window"]["end"]))
        for h in q["horizons"].values():
            assert all(start<pd.Timestamp(row["timestamp"])<=end for row in h["oos_predictions"])
    assert c.get("/api/v1/pulse/BTC?timeframe=10H").status_code == 422
    assert c.get("/api/v1/pulse/../../etc").status_code == 404
    assert c.get("/api/v1/pulse/ETH").status_code == 404
    assert c.get("/api/v1/pulse/INVALID").status_code == 404


def test_cors(client):
    c,_=client
    origin="https://arthurlaw0722.github.io"
    r=c.options("/api/v1/predict/live",headers={"Origin":origin,"Access-Control-Request-Method":"POST",
                                               "Access-Control-Request-Headers":"content-type"})
    assert r.status_code==200
    assert r.headers["access-control-allow-origin"]==origin
    assert c.options("/api/v1/predict/live",headers={"Origin":"https://unknown.example",
           "Access-Control-Request-Method":"POST"}).status_code==400


def test_live_inference_slanger_and_model_cache(client):
    c, loaded=client
    a=c.post("/api/v1/predict/live",json={"asset":"btc","text":"BTC whale alert; diamond hands"})
    assert a.status_code==200,a.text
    b=c.post("/api/v1/predict/live",json={"asset":"BTC","text":"BTC rekt, liquidated"})
    assert b.status_code==200,b.text
    x,y=a.json(),b.json()
    assert x["sentiment_score"]==pytest.approx(.70)
    assert x["catalyst_tag"]=="WhaleAlert"
    assert y["sentiment_score"]==pytest.approx(-.875)
    assert y["catalyst_tag"]=="Liquidations"
    assert not x["live_market_forecast"]
    assert x["snapshot_as_of"]==y["snapshot_as_of"]
    assert x["updated_features"]["sentiment_index"]>y["updated_features"]["sentiment_index"]
    for h in ("1h","4h"):
        for forecast in (x["forecasts"][h],y["forecasts"][h]):
            assert forecast["upside_probability"]+forecast["downside_probability"]==pytest.approx(1.)
            assert forecast["delta_probability"]==pytest.approx(forecast["upside_probability"]-forecast["previous_upside_probability"])
        assert x["forecasts"][h]["previous_upside_probability"]==y["forecasts"][h]["previous_upside_probability"]
    assert loaded==["BTC"]
    assert c.post("/api/v1/predict/live",json={"asset":"BTC","text":"BTC giveaway dm me"}).status_code==422
    assert c.post("/api/v1/predict/live",json={"asset":"BTC","text":" "}).status_code==422
    assert c.post("/api/v1/predict/live",json={"asset":"XXX","text":"text"}).status_code==422
    assert c.post("/api/v1/predict/live",json={"asset":"BTC","text":"x"*4001}).status_code==422


def test_equity_no_fabricated_quote(client):
    c,loaded=client
    r=c.get("/api/v1/pulse/NVDA?timeframe=7D").json()
    assert any(row["price"] is None for row in r["dashboard"]["rows"])
    p=c.post("/api/v1/predict/live",json={"asset":"NVDA","text":"NVDA guidance cut"}).json()
    assert p["sentiment_score"]==pytest.approx(-.85)
    assert p["catalyst_tag"]=="Guidance"
    assert p["forecasts"]["4h"]["market_window_status"] in {"within_regular_session","outside_regular_session"}
    assert loaded==["NVDA"]


def test_synthetic_requires_opt_in(artifacts):
    c=TestClient(create_app(artifacts))
    assert c.get("/api/v1/pulse/BTC").status_code==409


def test_json_only_and_corrupt_pair(artifacts,tmp_path):
    src=artifacts/"pulse_output_BTC.json"
    (tmp_path/src.name).write_bytes(src.read_bytes())
    c=TestClient(create_app(tmp_path,allow_synthetic=True))
    r=c.get("/api/v1/pulse/BTC")
    assert r.status_code==200 and len(r.json()["dashboard"]["rows"])==24
    assert c.post("/api/v1/predict/live",json={"asset":"BTC","text":"BTC price"}).status_code==409
    legacy=json.loads(src.read_text()); legacy.pop("market_history")
    (tmp_path/src.name).write_text(json.dumps(legacy))
    assert c.get("/api/v1/pulse/BTC").json()["dashboard"] is None
    (tmp_path/"processed_features_BTC.parquet").write_bytes(b"not the matching parquet")
    assert c.get("/api/v1/pulse/BTC").status_code==409


def test_exact_weighted_scenario_and_no_mutation(artifacts):
    path=artifacts/"processed_features_BTC.parquet"
    frame=build_model_features(load_features(path,"BTC"))
    copy=frame.copy(deep=True)
    t=frame.index[-1]
    n=frame.loc[t,"post_volume"]
    oldw=frame.loc[t,"sentiment_weight_sum"]
    oldscore=frame.loc[t,"sentiment_weighted_score_sum"]
    updated=scenario_row(frame,1.,None)
    assert updated.sentiment_index.iloc[0]==pytest.approx(50*(1+(oldscore+1)/(oldw+1)))
    assert updated.post_volume.iloc[0]==n+1
    pd.testing.assert_frame_equal(frame,copy)
