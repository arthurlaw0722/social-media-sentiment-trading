import json
from pathlib import Path
import pandas as pd
import pytest
from fastapi.testclient import TestClient
import nlp_pipeline as nlp
import backtest_engine as q
import api_server as api
import run_universe_validation as u

EXPECTED=("BTC","ETH","SOL","BNB","XRP","NVDA","TSLA","AAPL","MSFT","AMD")

def test_registry_schema_and_all():
    assert nlp.resolve_assets(["all"])==EXPECTED==q.ASSETS
    assert set(json.loads(Path("pulse_output.schema.json").read_text())["properties"]["asset"]["enum"])==set(EXPECTED)
    assert nlp.resolve_assets(["amd","bnb","BNB"])==("BNB","AMD")
    with pytest.raises(ValueError): nlp.resolve_assets(["all","BTC"])
    with pytest.raises(ValueError): nlp.resolve_assets(["DOGE"])

@pytest.mark.parametrize("asset",EXPECTED)
def test_market_routing_and_http_acceptance(asset,tmp_path):
    crypto=asset in EXPECTED[:5]
    assert nlp.ASSETS[asset][:2]==(("CRYPTO","ElKulako/cryptobert") if crypto else ("US_EQUITIES","ProsusAI/finbert"))
    assert sum(q.trading_cost(asset))==pytest.approx(.0015 if crypto else .0005)
    assert nlp._asset_match("$"+asset+" gains",asset)
    assert nlp.slang_override("rug pull" if crypto else "guidance cut",0.,asset)==(-.95 if crypto else -.85)
    c=TestClient(api.create_app(tmp_path))
    res=c.get(f"/api/v1/pulse/{asset}?timeframe=24H")
    assert res.status_code==404 and "No calibrated output" in res.text
    assert api.PredictRequest(asset=asset.lower(),text="earnings headline").asset==asset

def test_select_asset_native_grid_and_no_future():
    base=pd.Timestamp("2026-04-21T12:03Z")
    dates=pd.date_range(base,periods=160,freq="D")
    d=pd.DataFrame({"text":["$AAPL report"]*len(dates),"timestamp":dates,"available_at":dates,"asset":"AAPL"})
    posts,start,end=u.select_asset(d,"AAPL","2026-10-21T16:00Z",6)
    assert start.minute==end.minute==30
    assert posts.available_at.min()>=start and posts.available_at.max()<end

def test_missing_artifact_batch_records_failure_without_fabrication(tmp_path):
    assert u.run_batch(("XRP","AMD"),tmp_path,reuse_features=True)==1
    status=json.loads((tmp_path/"universe_run_status.json").read_text())
    assert status["completed"]==[] and set(status["failed"])=={"XRP","AMD"}
    assert not list(tmp_path.glob("pulse_real_*.json"))
