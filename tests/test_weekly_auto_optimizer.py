from pathlib import Path
from types import SimpleNamespace
import json
import os
import base64
import numpy as np
import pandas as pd
import pytest
import weekly_auto_optimizer as w
import open_live
import cloud_live
import shadow_capture

KEY=bytes(range(32))
NOW=pd.Timestamp("2026-12-24T10:35:00Z")

def test_psi_and_diagnostics():
    rng=np.random.default_rng(42)
    ref=rng.normal(0,1,1000);cur=rng.normal(2,1,168)
    assert w.psi(ref,cur)>.2
    assert w.psi(ref,ref)<.001
    assert w.psi(ref,cur[:20]) is None
    rows=[{"t":w.ms(NOW.floor("h"))-i*w.HOUR_MS,"coverage_observed":True,"post_volume":1 if i<5 else 0,
           "sentiment_index":65. if i<5 else None,"volatility_24h":float(v)} for i,v in enumerate(cur)]
    out=w.audit_weekly_performance(rows,NOW,reference={"volatility_24h":ref,"weekly_volatility_q90":.04},previous_coverage=.5,
        price_volatility=.06,previous_volatility=.02,shadow={"Champion":{"backtest":{"same_fills_gross_return_pct":4,"total_return_pct":-1}}})
    assert set(out["diagnostics"])=={"DATA_COVERAGE_DROP","CONCEPT_DRIFT","EXECUTION_FRICTION","REGIME_SHIFT"}
    assert out["production_direction_accuracy"] is None

def test_capture_freezes_first_seen_and_does_not_backdate(tmp_path):
    t=w.ms(NOW.floor("h"));key=pd.Timestamp(t,unit="ms",tz="UTC").isoformat()
    rows=[{"time":t-w.HOUR_MS,"coverage_observed":False,"sentiment":None,"momentum":None,"z":None},
          {"time":t,"coverage_observed":True,"sentiment":55.,"momentum":5.,"z":None}]
    snap={"generated_at":NOW.isoformat(),"rows":rows}
    prices={key:{"price":100,"priceTime":t,"priceOpenTime":t-w.HOUR_MS,"volume":1000}}
    posts=[{"eligible":True,"seen_at":pd.Timestamp(t-60000,unit="ms",tz="UTC").isoformat(),"score":.1}]
    shadow_capture.capture(tmp_path,"BTC",snap,prices,posts,True)
    raw=json.loads((tmp_path/shadow_capture.FILENAME).read_bytes())["BTC"]
    assert list(raw)==[str(t)] and raw[str(t)]["post_volume"]==1 and raw[str(t)]["close"]==100
    prices[key]["price"]=999;shadow_capture.capture(tmp_path,"BTC",snap,prices,posts,True)
    assert json.loads((tmp_path/shadow_capture.FILENAME).read_bytes())["BTC"][str(t)]["close"]==100

def market_frame(start,n,seed):
    rng=np.random.default_rng(seed)
    t=pd.date_range(start,periods=n,freq="h",tz="UTC",name="timestamp")
    score=rng.uniform(-1,1,n);counts=rng.integers(0,5,n);p=100*np.exp(np.cumsum(rng.normal(0,.006,n)))
    d=pd.DataFrame({"close":p,"volume":rng.uniform(10,1000,n),"price_close_at":t,"price_open_at":t-pd.Timedelta(hours=1),
      "price_bar_minutes":60,"post_volume":counts,"sentiment_index":np.where(counts>0,50*(1+score),np.nan),
      "sentiment_momentum":score*10,"sentiment_polarization":rng.uniform(0,1,n),"volume_zscore":rng.normal(size=n),
      "sentiment_weight_sum":counts,"sentiment_weighted_score_sum":counts*score,"sentiment_unweighted_score_sum":counts*score,
      "equity_session_mode":False,"coverage_observed":True,"captured":True,"available_at":t+pd.Timedelta(minutes=7)},index=t)
    return d

def test_shadow_challengers_purged_and_hold():
    train=market_frame("2026-04-21",24*90,2).drop(columns="available_at")
    live=market_frame("2026-12-24 11:00",24*14,3)
    result=w.evaluate_challengers(train,live,"BTC",4,live.index.max())
    assert result["status"]=="SHADOW_OOS" and result["recommendation"]=="HOLD_CHAMPION"
    assert set(result["candidates"])==set(w.POLICIES)
    assert result["candidates"]["Challenger_1_HigherGate"]["delta"]["roc_auc"]==0
    assert result["candidates"]["Challenger_1_HigherGate"]["delta"]["log_loss"]==0
    for fold in result["folds"]:
        assert all(pd.Timestamp(p["last_training_label_at"])<pd.Timestamp(fold["cutoff"]) for p in fold["policies"].values())
    assert result["candidates"]["Challenger_2_SlowerDecay"]["delta"]["roc_auc"] is not None
    with pytest.raises(ValueError):w.evaluate_challengers(live,live,"BTC",4,live.index.max())

def test_cold_start_report_separation(tmp_path,monkeypatch):
    monkeypatch.setenv("PULSE_LIVE_KEY",base64.urlsafe_b64encode(KEY).decode().rstrip("="))
    data=open_live.blank_state()
    data["BTC"]["polls"]=[{"time":w.ms(NOW)-60000,"source":"GDELT GAL","status":"partial","raw":0,"rejected":0}]
    open_cache=tmp_path/"open.json";open_live.save_state(data,open_cache,KEY)
    p=tmp_path/"private";p.mkdir()
    args=SimpleNamespace(as_of=NOW.isoformat(),state_file=tmp_path/"weekly.json",archive_dir=Path("docs/data"),
         private_dir=p,public_state=open_cache,output_dir=tmp_path/"out",bootstrap=False)
    w.audit(args)
    public=json.loads((args.output_dir/"data/weekly_audit_latest.json").read_bytes())
    assert public["recommendation"]=="HOLD_CHAMPION" and len(public["assets"])==10
    assert public["assets"]["BTC"]["status"]=="COLD_START"
    assert all("shadow" not in v for v in public["assets"].values())
    private_path=args.output_dir/"data/weekly_audit_private.sealed.json"
    assert b'"shadow"' not in private_path.read_bytes()
    private=json.loads(w.read_zip(private_path,KEY,w.REPORT_KIND,["WEEKLY_AI_OPTIMIZATION_REPORT.md","weekly_audit_private.json"])["weekly_audit_private.json"])
    assert private["recommendation"]=="HOLD_CHAMPION"
    assert private["assets"]["BTC"]["shadow"]["4"]["status"]=="COLD_START"
    assert not private["production_changed"]

def test_formal_equity_calendar_excludes_weekends_holidays():
    import exchange_calendars as xcals
    start=pd.Timestamp("2026-12-27T00:15Z");end=pd.Timestamp("2027-01-24T00:15Z")
    cal=xcals.get_calendar("XNYS")
    sessions=cal.sessions_in_range("2026-12-27","2027-01-24")
    outcomes=pd.DatetimeIndex([cal.session_open(d)+pd.Timedelta(hours=1) for d in sessions])
    v=w.promotion_calendar("NVDA",start,end,outcomes)
    assert v["eligible"] and 15<=v["required_days"]<28
    assert not w.promotion_calendar("NVDA",start,end,outcomes[1:])["eligible"]
    assert not w.promotion_calendar("BTC",start,end,outcomes)["eligible"]
    assert w.promotion_calendar("BTC",start,end,pd.date_range(start,periods=28,freq="D"))["eligible"]
