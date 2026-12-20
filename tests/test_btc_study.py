import numpy as np
import pandas as pd
import pytest

from btc_study import DAY, design, evaluate, prior_z, simulate, split


def fixture():
    idx=pd.date_range("2019-01-01","2019-12-31",tz="UTC",name="bucket_start")
    n=np.arange(len(idx))
    return pd.DataFrame({
        "open":100+n*.25+np.sin(n), "close":100+n*.25+np.sin(n+.4),
        "volumeUSD":500+50*np.sin(n/2), "count":100+10*np.cos(n/3),
        "positive":.25+.03*np.sin(n), "negative":.3+.06*np.cos(n)
    },index=idx)


def test_label_execution_and_train_cutoff():
    f=fixture()
    d=design(f)
    k=f.index[50]
    assert d.loc[k,"execution_at"]==k+2*DAY
    assert d.loc[k,"target"]==pytest.approx(f.loc[k+3*DAY,"open"]/f.loc[k+2*DAY,"open"]-1)
    tr,te=split(d)
    assert tr.label_end.max()<te.available_at.min()
    assert len(tr)==187 and len(te)==143


def test_current_observation_not_in_volume_baseline():
    x=pd.Series(np.arange(40,dtype=float))
    assert prior_z(x).iloc[30]==pytest.approx((30-np.mean(x.iloc[:30]))/np.std(x.iloc[:30]))
    assert prior_z(x).iloc[:30].isna().all()


def test_entry_and_exit_cost_even_when_next_period_is_flat():
    r=simulate(np.array([.01,-.01]), np.array([.05,.02]),10)
    assert r["trade_sides"]==2
    assert r["exposure"]==.5
    assert r["net"]==pytest.approx(1.05*.999*.999-1)


def test_all_ablation_arms_run_on_common_holdout():
    r=evaluate(fixture())
    assert len(r["models"])==3
    assert r["test_rows"]==143
    assert all(set(row["costs"])=={"10","25"} for row in r["models"].values())
