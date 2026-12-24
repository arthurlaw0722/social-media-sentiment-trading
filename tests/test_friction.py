from argparse import Namespace
from pathlib import Path
import json
import numpy as np
import pandas as pd
import pytest
import backtest_engine as q
import run_real_validation as r


def test_hysteresis_hold_and_costs():
    idx=pd.date_range("2025-01-01",periods=12,freq="h",tz="UTC")
    df=pd.DataFrame({"close":np.arange(100,112,dtype=float),"price_close_at":idx,"volume_zscore":2.},index=idx)
    prob=pd.Series([.9,.81,.65,.65,.65,.65,.91,.81,.81,.81,.81,.81],index=idx)
    # Threshold changes are frozen beforehand; between Q75/Q90 retain.
    entry=prob.gt(.85); exit=prob.lt(.75)
    got=q.simulate(df,idx[0],idx[-1],prob,"BTC",desired_positions=entry,exit_positions=exit,min_hold_hours=4)
    t=got["trades"]
    assert t[0]["entry_at"]==idx[1].isoformat()
    assert t[0]["exit_at"]==idx[5].isoformat() and t[0]["hold_hours"]==4
    assert t[1]["entry_at"]==idx[7].isoformat() and t[1]["exit_reason"]=="terminal_liquidation"
    assert t[1]["hold_hours"]==4
    expected=(105/101)*(111/107)*(1-q.COST)**4
    assert got["equity_curve"][-1]["equity"]==pytest.approx(expected)
    assert got["metrics"]["cost_drag_pct_points"]>0


def test_terminal_exception_and_hysteresis_band():
    idx=pd.date_range("2025-01-01",periods=5,freq="h",tz="UTC")
    df=pd.DataFrame({"close":[100.,100.,100.,100.,100.],"price_close_at":idx,"volume_zscore":1.},index=idx)
    prob=pd.Series([.9,.8,.8,.8,.8],index=idx)
    out=q.simulate(df,idx[0],idx[-1],prob,"BTC",desired_positions=prob>.85,exit_positions=prob<.75,min_hold_hours=4)
    assert len(out["trades"])==1 and out["trades"][0]["hold_hours"]==3
    assert out["trades"][0]["exit_reason"]=="terminal_liquidation"
    assert out["metrics"]["same_fills_gross_return_pct"]==pytest.approx(0.)
    assert out["metrics"]["total_return_pct"]==pytest.approx(((1-q.COST)**2-1)*100)


def test_fresh_plan_rejects_prior_archive_and_retuning(tmp_path):
    args=Namespace(fresh_holdout=True,holdout_start="2026-10-21T16:00:00Z",end="2026-11-20T00:00:00Z",revision="a"*40,
                   model_revision=None,dataset="new",config=None,months=6)
    with pytest.raises(ValueError,match="strictly after"):r.fresh_plan(args,tmp_path)
    args.holdout_start="2026-10-22T00:00:00Z"
    plan=r.fresh_plan(args,tmp_path)
    assert plan==r.fresh_plan(args,tmp_path) and plan["entry_quantile"]==.9 and plan["exit_quantile"]==.75
    args.end="2026-11-21T00:00:00Z"
    with pytest.raises(ValueError,match="lock already exists"):r.fresh_plan(args,tmp_path)
    args.end="2026-11-20T00:00:00Z"
    (tmp_path/"pulse_real_BTC.json").write_text("{}")
    with pytest.raises(ValueError,match="already evaluated"):r.fresh_plan(args,tmp_path)


def test_fresh_data_coverage_rejects_old_archive():
    plan={"start":"2026-10-22T00:00:00Z","end":"2026-11-20T00:00:00Z"}
    with pytest.raises(ValueError,match="does not extend"):
        r.validate_fresh_coverage({},pd.Timestamp("2026-04-21",tz="UTC"),q.FROZEN_ARCHIVE_END,
                                  {"archive_latest_available":q.FROZEN_ARCHIVE_END.isoformat()},plan)

def test_live_capture_cannot_fill_before_actual_availability():
    idx=pd.date_range("2026-12-24 13:00",periods=6,freq="h",tz="UTC")
    df=pd.DataFrame({"close":np.arange(100,106,dtype=float),"price_close_at":idx-pd.Timedelta(minutes=30),
                     "volume_zscore":2.,"available_at":idx+pd.Timedelta(minutes=45)},index=idx)
    p=pd.Series(.95,index=idx)
    delayed=q.simulate(df,idx[0],idx[-1],p,"NVDA",desired_positions=p>.85)
    assert delayed["metrics"]["total_trades"]==0
    df["available_at"]=idx+pd.Timedelta(minutes=15)
    timely=q.simulate(df,idx[0],idx[-1],p,"NVDA",desired_positions=p>.85)
    assert timely["metrics"]["total_trades"]==1
