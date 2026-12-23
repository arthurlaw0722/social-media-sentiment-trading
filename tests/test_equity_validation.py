import numpy as np
import pandas as pd
import pytest
import backtest_engine as q
import nlp_pipeline as n
import run_equity_validation as r


def ts(s): return pd.Timestamp(s,tz="UTC")


def test_calendar_black_friday_and_dst():
    bars=r.expected_bars(ts("2025-11-28 00:30"),ts("2025-11-28 23:30"))
    assert len(bars)==4 and bars[0][0]==ts("2025-11-28 14:30") and bars[-1][1]==ts("2025-11-28 18:00")
    assert r.expected_bars(ts("2025-11-27 00:30"),ts("2025-11-27 23:30"))==[]
    winter=r.expected_bars(ts("2025-03-07 00:30"),ts("2025-03-07 23:30"))
    summer=r.expected_bars(ts("2025-03-10 00:30"),ts("2025-03-10 23:30"))
    assert winter[0][0].hour==14 and summer[0][0].hour==13


def test_closure_accumulation_and_native_stub_no_leak():
    start,end=ts("2025-04-11 18:30"),ts("2025-04-14 15:30")
    opens=[ts("2025-04-11 18:30"),ts("2025-04-11 19:30"),ts("2025-04-14 13:30"),ts("2025-04-14 14:30")]
    closes=[ts("2025-04-11 19:30"),ts("2025-04-11 20:00"),ts("2025-04-14 14:30"),ts("2025-04-14 15:30")]
    bars=pd.DataFrame({"price_open_at":opens,"price_close_at":closes,"open":[100]*4,"high":[101]*4,"low":[99]*4,"close":[100]*4,"volume":[10]*4})
    posts=pd.DataFrame({"available_at":[ts("2025-04-11 20:05"),ts("2025-04-14 14:05"),ts("2025-04-14 14:45")],
                       "sentiment_score":[1.,-1.,.8],"influence_weight":[1.,1.,1.]})
    def generate(p):
        f=n.build_features(p,bars,start,end,equity_native_grid=True).set_index("timestamp")
        f["equity_session_mode"]=True
        return q.build_model_features(f)
    d=generate(posts)
    assert d.loc[ts("2025-04-11 20:30"),"price_close_at"]==ts("2025-04-11 20:00")
    assert d.loc[ts("2025-04-12 14:30"),"close"]!=d.loc[ts("2025-04-12 14:30"),"close"]
    t=ts("2025-04-14 14:30")
    assert d.loc[t,"session_post_count"]==2
    gap=(t-ts("2025-04-11 20:30"))/q.HOUR
    assert d.loc[t,"session_decayed_sentiment"]==pytest.approx((2**(-gap/4)-1)/2)
    changed=posts.copy();changed.loc[2,"sentiment_score"]=-.8
    assert generate(changed).loc[t,"session_decayed_sentiment"]==d.loc[t,"session_decayed_sentiment"]
    assert d.loc[t+q.HOUR,"session_post_count"]==1
    r.validate_bars(bars,start,end)


def test_equity_slang_and_cost():
    assert n.slang_override("price target raised",0.,"NVDA")==.70
    assert n.slang_override("short squeeze",0.,"TSLA")==.65
    assert n.slang_override("short squeeze",0.,"BTC")==0.
    assert sum(q.trading_cost("NVDA"))==.0005
    assert sum(q.trading_cost("BTC"))==.0015


def test_regular_hold_clock_ignores_overnight():
    idx=pd.DatetimeIndex([ts("2025-04-11 18:30"),ts("2025-04-11 19:30"),ts("2025-04-11 20:30"),
                     ts("2025-04-14 14:30"),ts("2025-04-14 15:30"),ts("2025-04-14 16:30"),ts("2025-04-14 17:30")])
    close=idx.to_series();close.iloc[2]=ts("2025-04-11 20:00")
    d=pd.DataFrame({"close":[100.]*len(idx),"price_close_at":close,"volume_zscore":2.,
                    "price_bar_minutes":[60,60,30,60,60,60,60],"equity_session_mode":True},index=idx)
    p=pd.Series(.1,index=idx);p.iloc[0]=.9
    out=q.simulate(d,idx[0],idx[-1],p,"NVDA",desired_positions=p>.8,exit_positions=p<.7,min_hold_hours=4)
    t=out["trades"][0]
    assert t["entry_at"]==idx[1].isoformat() and t["exit_at"]==idx[-1].isoformat()
    assert t["hold_hours"]==4.5
    assert out["metrics"]["total_return_pct"]==pytest.approx(((1-.0005)**2-1)*100)
