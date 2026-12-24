from pathlib import Path
import json
import logging
import httpx
import pandas as pd
import numpy as np
import pytest
from fastapi.testclient import TestClient
from live_ingestion import (State,Settings,cycle,crypto_posts,equity_posts,make_snapshot,normalize_post,
                            get_json,ProviderError,iso,market_data)
from live_contract import LiveSnapshot
from api_server import create_app

NOW=pd.Timestamp("2026-12-23T17:10:00Z")

def cp_record(title,when,link="https://news.example/a?utm_source=test",votes=None):
    return {"title":title,"published_at":iso(when),"original_url":link,"instruments":[{"code":"BTC"}],"votes":votes or {"positive":3,"negative":1},"source":{"title":"Example Wire"}}

def finn_record(title,when,link="https://news.example/stock"):
    return {"headline":title,"datetime":int(when.timestamp()),"url":link,"source":"Example Wire"}

def quote(asset,now):
    return {},{"price":100.,"observed_at":iso(now),"source":"Fixture quote","unit":"USDT" if asset=="BTC" else "USD"},{}

def test_provider_auth_routes_and_optional_votes():
    def response(req):
        assert req.headers["X-Finnhub-Token"]=="secret-finn"
        assert "token" not in req.url.params
        if req.url.path=="/api/v1/news":
            assert req.url.params["category"]=="crypto"
            return httpx.Response(200,json=[finn_record("BTC whale alert and Solana growth",NOW-pd.Timedelta(minutes=5)),
                                            finn_record("Binance exchange suspends trading",NOW-pd.Timedelta(minutes=5))])
        return httpx.Response(200,json=[finn_record("NVIDIA guidance cut",NOW-pd.Timedelta(minutes=2))])
    with httpx.Client(transport=httpx.MockTransport(response)) as c:
        items=crypto_posts(c,"secret-finn",("BTC","ETH","SOL","BNB","XRP"),NOW)
        assert len(items["BTC"])==1 and len(items["SOL"])==1
        assert not items["ETH"] and not items["BNB"]
        assert items["BTC"][0]["positive_votes"] is None
        data,_=equity_posts(c,"secret-finn","NVDA",NOW)
        assert data[0]["positive_votes"] is None

def test_secret_safe_failures_and_rate_limit(caplog):
    with httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(429,headers={"Retry-After":"1200"}))) as c:
        with pytest.raises(ProviderError,match="rate_limited") as e:get_json(c,"https://cryptopanic.com/test",params={"auth_token":"do-not-leak"},attempts=1)
    assert e.value.retry_seconds==1200
    assert "do-not-leak" not in caplog.text and "do-not-leak" not in str(e.value)

def test_dedup_startup_votes_and_observed_hour(tmp_path):
    s=State(tmp_path)
    calls=[]
    def predictor(a,texts):calls.extend(texts);return np.full(len(texts),.2)
    p=normalize_post(cp_record("BTC diamond hands",NOW-pd.Timedelta(minutes=5)),"cryptopanic","BTC",NOW)
    s.ingest("BTC",[p,p],NOW,predictor)
    assert len(calls)==1 and len(s.items("BTC"))==1 and not s.items("BTC")[0]["eligible"]
    now=NOW+pd.Timedelta(minutes=5)
    revised=normalize_post(cp_record("Different headline",NOW-pd.Timedelta(minutes=5),"https://news.example/a?utm_medium=other",{"positive":9}),"cryptopanic","BTC",now)
    new=normalize_post(cp_record("BTC rug pull",now-pd.Timedelta(seconds=30),"https://news.example/b"),"cryptopanic","BTC",now)
    s.ingest("BTC",[revised,new],now,predictor)
    assert len(calls)==2 and len(s.items("BTC"))==2
    assert s.items("BTC")[0]["positive_votes"]==9
    assert s.items("BTC")[1]["eligible"]==1 and s.items("BTC")[1]["score"]==-.95
    s.close()

def test_missing_credentials_no_unauthorized_rss(tmp_path):
    s=State(tmp_path)
    def response(req):
        assert req.url.host=="api.alternative.me", "unauthorized RSS must not be fetched"
        return httpx.Response(200,json={"data":[{"value":"40","timestamp":str(int((NOW-pd.Timedelta(hours=1)).timestamp())),"value_classification":"Fear"}]})
    with httpx.Client(transport=httpx.MockTransport(response)) as c:
        assert cycle(("BTC","NVDA"),tmp_path,s,Settings(None),c,lambda *_:pytest.fail("unexpected inference"),market_fetch=quote,now=NOW)==0
    for a in ("BTC","NVDA"):
        v=LiveSnapshot.model_validate_json((tmp_path/f"pulse_live_{a}.json").read_bytes())
        assert v.forecast_status=="live_degraded" and v.sources.news.status in ("missing_key","news_sources_unavailable") and v.price_forecast is None
        assert v.features.volume_zscore is None and all(r.price is None for r in v.rows)
    s.close()

def test_hourly_coverage_and_zscore_no_implied_silent_data():
    now=NOW.floor("h")
    good=[{"time":iso(t),"status":"ok","raw":0,"rejected":0} for t in pd.date_range(now-pd.Timedelta(days=14),now,freq="5min")]
    posts=[]
    for i,t in enumerate(pd.date_range(now-169*pd.Timedelta(hours=1),now-pd.Timedelta(hours=1),freq="h")):
        for j in range(1+(i%3)):
            posts.append({"eligible":1,"score":.2,"seen_at":iso(t+pd.Timedelta(minutes=1)),"published_at":iso(t),
                          "title":f"BTC report {i}-{j}","provider":"cryptopanic","source":"Test","url":None,"positive_votes":None,"negative_votes":None})
    news={"news":{"status":"ok","last_success":iso(now)},"market":{"status":"ok"}}
    full=make_snapshot("BTC",now,posts,good,{},None,news,None)
    assert full["features"]["volume_zscore"] is not None
    empty=make_snapshot("BTC",now,posts,[],{},None,news,None)
    assert empty["features"]["volume_zscore"] is None
    assert empty["features"]["covered_hours_7d"]==0

def test_private_local_endpoint_and_staleness(tmp_path):
    s=State(tmp_path)
    now=NOW-pd.Timedelta(hours=2)
    with httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(400))) as c:
        cycle(("NVDA",),tmp_path,s,Settings(None),c,lambda *_:pytest.fail("unexpected inference"),market_fetch=quote,now=now)
    s.close()
    client=TestClient(create_app(tmp_path))
    res=client.get("/api/v1/live/NVDA")
    assert res.status_code==200
    assert res.json()["forecast_status"]=="live_stale"
    assert client.get("/api/v1/live/NVDA",headers={"Origin":"https://arthurlaw0722.github.io"}).status_code==403
    assert client.get("/api/v1/live/AAPL").status_code==404
    assert client.get("/api/v1/live/UNKNOWN").status_code==404

def test_live_market_real_adapter_preserves_session_closes(monkeypatch):
    from run_equity_validation import expected_bars
    from live_ingestion import time_grid
    start,end,_=time_grid("NVDA",NOW)
    pairs=expected_bars(start,end)
    bars=pd.DataFrame({"price_open_at":[a for a,b in pairs],"price_close_at":[b for a,b in pairs],"close":100.})
    monkeypatch.setattr("live_ingestion.nlp.fetch_prices",lambda *a:(bars,{"provider":"fixture"}))
    rows,q,_=market_data("NVDA",NOW)
    assert len(rows)==len(pairs)
    assert all(pd.Timestamp(t).minute==30 for t in rows)
    assert q["observed_at"]==iso(pairs[-1][1])
