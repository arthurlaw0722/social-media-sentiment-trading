from pathlib import Path
from datetime import datetime, timezone
from email.utils import format_datetime
import json

import httpx
import numpy as np
import pandas as pd
import pytest
import open_live as o
from public_telemetry import OpenTelemetry

NOW=pd.Timestamp("2026-12-24T10:10:00Z")
ASSET_TITLES=["Bitcoin price rises", "Ethereum token rises", "Solana network gains", "BNB Chain growth", "XRP token rebounds", "Nvidia earnings beat", "Tesla guidance rises", "Apple stock gains", "Microsoft options flow", "AMD margins rise"]

def handler(now,use_gal=False):
    records=[{"title":title,"url":f"https://news.invalid/{i}","seendate":(now-pd.Timedelta(minutes=1)).strftime("%Y%m%dT%H%M%SZ"),"language":"English"} for i,title in enumerate(ASSET_TITLES)]
    def respond(req):
        if str(req.url).startswith(o.DOC):
            if use_gal:return httpx.Response(503)
            return httpx.Response(200,json={"articles":records})
        if str(req.url)==o.GAL:
            items="".join(f"<item><title>{r['title']}</title><link>{r['url']}</link><pubDate>{format_datetime((now-pd.Timedelta(minutes=2)).to_pydatetime())}</pubDate></item>" for r in records)
            return httpx.Response(200,text="<rss><channel>"+items+"</channel></rss>")
        if str(req.url).startswith(o.TICKER):
            return httpx.Response(200,json={"data":[{"symbol":a,"name":n,"quotes":{"USD":{"price":12345.6789+i}},"last_updated":int((now-pd.Timedelta(minutes=1)).timestamp())} for i,(a,n) in enumerate(zip(o.ASSETS[:5],["Bitcoin","Ethereum","Solana","BNB","XRP"]))]})
        if "alternative.me/fng/" in str(req.url):
            return httpx.Response(200,json={"data":[{"value":"40","timestamp":str(int((now-pd.Timedelta(hours=1)).timestamp())),"value_classification":"Fear"}]})
        pytest.fail("Unexpected provider: "+req.url.host)
    return respond

def fake_model(asset,titles):
    return np.full(len(titles),.2)

@pytest.mark.parametrize("use_gal",[False,True])
def test_open_workflow_10_assets_isolated(tmp_path,monkeypatch,use_gal):
    monkeypatch.setattr(o,"english_title",lambda _:True)
    key=bytes(range(32)); cache=tmp_path/"open.cache"; dest=tmp_path/"out"
    with httpx.Client(transport=httpx.MockTransport(handler(NOW,use_gal))) as c:
        r=o.run(dest,cache,key,c,fake_model,now=NOW,pause=lambda _:None)
    assert len(list(dest.glob("pulse_telemetry_*.json")))==10
    for a,v in r.items():
        assert OpenTelemetry.model_validate_json((dest/f"pulse_telemetry_{a}.json").read_bytes()).asset==a
        assert v.provenance.sample_count>=1 and v.provenance.sample_sentiment_index is not None
        assert v.provenance.news_status==("partial" if use_gal else "ok")
        assert v.pipeline_status=="live_streaming"
        assert all(row.post_count==0 for row in v.metrics.rows) # initial backlog no signal
        assert v.metrics.upside_probability_1h is None
        assert v.provenance.latest_price_index==(100 if a in o.CRYPTO_ASSETS else None)
        raw=(dest/f"pulse_telemetry_{a}.json").read_text()
        for forbidden in (*ASSET_TITLES,"12345.6789","https://news.invalid","Finnhub","Yahoo Finance"):assert forbidden not in raw
    assert b"12345.6789" not in cache.read_bytes()
    restored=o.load_state(cache,key)
    assert set(restored)==set(o.ASSETS)
    assert "title" not in restored["BTC"]["posts"][0]
    assert restored["BTC"]["posts"][0]["eligible"]==False

def test_followup_dedup_and_no_late_price(tmp_path,monkeypatch):
    cache=tmp_path/"open.cache";dest=tmp_path/"out";key=bytes(range(32))
    with httpx.Client(transport=httpx.MockTransport(handler(NOW))) as c:o.run(dest,cache,key,c,fake_model,now=NOW,pause=lambda _:None)
    now=NOW+pd.Timedelta(hours=1)
    with httpx.Client(transport=httpx.MockTransport(handler(now))) as c:r=o.run(dest,cache,key,c,fake_model,now=now,pause=lambda _:None)
    assert r["BTC"].metrics.price_index_base_at is not None
    assert sum(x.price_index is not None for x in r["BTC"].metrics.rows)==1 # current sample after most recent bucket close
    assert r["BTC"].provenance.latest_price_index==100
    assert r["BTC"].metrics.filtered_ratio==.5
    assert r["NVDA"].provenance.price_status=="license_required"
    assert r["NVDA"].metrics.price_index_base_at is None
    assert r["BTC"].metrics.volume_zscore is None

def test_ambiguous_tickers_and_invalid_prices():
    assert o.matches("Binance exchange news; apple fruit prices; Nikola Tesla inventor",o.ASSETS)==[]
    assert o.matches("NVDA and AMD earnings",o.ASSETS)==["NVDA","AMD"]
    assert o.matches("XRP and BNB Chain rebound",o.ASSETS)==["BNB","XRP"]
    with httpx.Client(transport=httpx.MockTransport(lambda req:httpx.Response(200,json={"data":[{"symbol":"BTC","name":"Bitcoin","quotes":{"USD":{"price":1}},"last_updated":int(NOW.timestamp())+3600}]}))) as c:
        assert o.alternative_prices(c,NOW)=={}

def test_no_credentials_and_source_failure_is_explicit(tmp_path):
    with httpx.Client(transport=httpx.MockTransport(lambda req:httpx.Response(503))) as c:
        r=o.run(tmp_path/"out",tmp_path/"cache",None,c,lambda *_:pytest.fail("no inference expected"),now=NOW,pause=lambda _:None)
    assert not (tmp_path/"cache").exists()
    assert all(v.pipeline_status=="live_degraded" and v.provenance.sample_count==0 for v in r.values())
