import math
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest

import nlp_pipeline as n

START=n.utc("2026-10-01")
END=START+pd.Timedelta(days=10)

def posts(rows):
    return n.normalise_posts(pd.DataFrame(rows),"BTC",START,END)

def test_filter_exact_counts_chronological_and_boundary():
    raw=posts([
       {"timestamp":"2026-10-01T10:30Z","text":"$BTC giveaway"},
       {"timestamp":"2026-10-01T11:00Z","text":"$BTC good"},
       {"timestamp":"2026-10-01T10:00Z","text":"$BTC GOOD https://example.com"},
       {"timestamp":"2026-10-01T10:59:59Z","text":"$BTC $ETH $SOL $NVDA bullish"},
       {"timestamp":"2026-10-01T11:00Z","text":"$BTC distinct"},
    ])
    clean,stats=n.filter_spam(raw)
    assert stats["total_raw_posts"]==5 and stats["filtered_count"]==3
    assert stats["filtered_ratio"]==.6
    assert n.bucket_end(clean.available_at).tolist()==[n.utc("2026-10-01T11:00Z"),n.utc("2026-10-01T12:00Z")]

def test_availability_late_engagement_and_slang():
    raw=posts([
      {"timestamp":"2026-10-01T10:30Z","first_available_at":"2026-10-01T11:01Z","text":"$BTC diamond hands","followers":100,"likes":9,"metadata_asof":"2026-10-01T11:30Z"},
      {"timestamp":"2026-10-01T10:59Z","text":"$BTC rug pull","followers":1000,"likes":999,"metadata_asof":"2026-10-01T12:00Z"},
      {"timestamp":"2026-10-01T11:59Z","text":"$BTC quiet"}
    ])
    scored,info=n.compute_sentiment(raw,"BTC",batch_size=2,predictor=lambda xs:np.full(len(xs),.2))
    assert scored.sentiment_score.tolist()==[.75,-.95,.2]
    assert scored.influence_weight.iloc[0]==pytest.approx(math.log1p(100)*(1+math.log1p(9)))
    assert scored.influence_weight.iloc[1:].tolist()==[1,1]
    assert raw.available_at.iloc[0]==n.utc("2026-10-01T11:01Z")
    assert n.label_indices({0:"Bearish",1:"Neutral",2:"Bullish"})==(2,0,1)
    assert n.label_indices({0:"Positive",1:"negative",2:"neutral"})==(0,1,2)
    with pytest.raises(ValueError): n.label_indices({0:"LABEL_0"})

def test_leak_free_features_and_price_semantics():
    rows=[]
    for i in range(200):
        for j in range(i%4+1):
            rows.append({"timestamp":(START+pd.Timedelta(hours=i,minutes=j)).isoformat(),"text":f"$BTC note {i}-{j}"})
    raw=posts(rows)
    scored,_=n.compute_sentiment(raw,"BTC",predictor=lambda xs:np.array([.4 if "note" in x else -.2 for x in xs]))
    idx=pd.date_range(START+pd.Timedelta(minutes=30),periods=2,freq="h")
    prices=pd.DataFrame({"price_open_at":idx,"price_close_at":idx+n.HOUR,"open":[100.,102.],"high":[103.,104.],"low":[99.,101.],"close":[102.,103.],"volume":[10.,20.]})
    result=n.build_features(scored,prices,START,END)
    assert result.loc[0,"sentiment_index"]==pytest.approx(70)
    assert not result.loc[0,"has_price"]
    assert result.loc[1,"price_close_at"]==START+pd.Timedelta(hours=1,minutes=30)
    assert not result.loc[1,"price_exact_hour"]
    assert pd.isna(result.loc[167,"volume_zscore"])
    previous=result.post_volume.iloc[:168]
    assert result.loc[168,"volume_zscore"]==pytest.approx((result.loc[168,"post_volume"]-previous.mean())/previous.std(ddof=1))
    changed=scored.copy()
    changed.loc[changed.available_at>=START+pd.Timedelta(hours=180),"sentiment_score"]=-1
    other=n.build_features(changed,prices,START,END)
    pd.testing.assert_frame_equal(result.iloc[:180],other.iloc[:180])
    assert pd.isna(result.loc[201,"sentiment_index"])

def test_undated_and_invalid_timestamps():
    with pytest.raises(ValueError): n.normalise_posts(pd.DataFrame({"text":["$BTC"],"label":[1]}),"BTC",START,END)
    with pytest.raises(ValueError): posts([{"timestamp":"not a date","text":"$BTC"}])

def test_parquet_roundtrip_and_sample_provenance(tmp_path):
    path=n.sample_csv("NVDA",START,END,tmp_path/"fixture.csv")
    raw,info=n.load_posts("NVDA",START,END,path)
    assert info["kind"]=="synthetic_csv"
    clean,stats=n.filter_spam(raw)
    scored,_=n.compute_sentiment(clean,"NVDA",predictor=lambda xs:np.zeros(len(xs)))
    prices=pd.DataFrame({"price_open_at":[START],"price_close_at":[START+n.HOUR],"open":[100.],"high":[101.],"low":[99.],"close":[100.5],"volume":[10.]})
    result=n.build_features(scored,prices,START,END)
    result.to_parquet(tmp_path/"processed_features_NVDA.parquet",index=False)
    pd.testing.assert_frame_equal(pd.read_parquet(tmp_path/"processed_features_NVDA.parquet"),result)

def test_binance_pagination_and_closed_bars(monkeypatch):
    import ccxt
    calls=[]
    class Exchange:
        def public_get_klines(self,params):
            since=params["startTime"]
            calls.append(since)
            return [[since,100,105,95,101,10]] if len(calls)<=2 else []
    monkeypatch.setattr(ccxt,"binance",lambda opts:Exchange())
    result,meta=n.fetch_prices("BTC",START,START+2*n.HOUR)
    assert len(result)==2
    assert result.price_close_at.tolist()==[START+n.HOUR,START+2*n.HOUR]

def test_equity_close_timezone_and_no_partial_future(monkeypatch):
    import yfinance as yf
    idx=pd.DatetimeIndex(["2026-10-01T13:30Z","2026-10-01T19:30Z","2026-10-01T20:30Z"])
    frame=pd.DataFrame({"Open":[100.,102.,103.],"High":[103.,104.,104.],"Low":[99.,101.,102.],"Close":[102.,103.,103.],"Volume":[10.,20.,30.]},index=idx)
    class Ticker:
        def history(self,**kwargs): return frame
    monkeypatch.setattr(yf,"Ticker",lambda name:Ticker())
    result,meta=n.fetch_prices("NVDA",START,START+pd.Timedelta(days=1))
    assert result.price_close_at.tolist()==[n.utc("2026-10-01T14:30Z"),n.utc("2026-10-01T20:00Z")]

def test_local_price_csv(tmp_path):
    path=tmp_path/"prices.csv"
    pd.DataFrame({"price_open_at":[START],"price_close_at":[START+n.HOUR],"open":[100.],"high":[101.],"low":[99.],"close":[100.5],"volume":[10.]}).to_csv(path,index=False)
    frame,meta=n.load_price_csv(path,START,END)
    assert frame.price_close_at.iloc[0]==START+n.HOUR
    assert meta["provider"]=="local_csv"
