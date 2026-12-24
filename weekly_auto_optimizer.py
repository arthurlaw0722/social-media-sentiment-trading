"""Weekly, read-only Market Pulse MLOps audit and pre-registered shadow study.

Restricted-provider results are encrypted, never printed or published in plaintext.
The public report uses only GDELT/Alternative.me aggregates and already-public
frozen archive summaries. No production model or strategy state is modified.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import getpass
import io
import json
import math
import os
from pathlib import Path
from statistics import mean, stdev
import zipfile

import numpy as np
import pandas as pd
from scipy.stats import rankdata
from sklearn.metrics import log_loss, roc_auc_score

import backtest_engine as q
import nlp_pipeline as nlp
from cloud_live import ASSETS, atomic, encoded, get_key, seal, unseal
from live_contract import LiveSnapshot
from shadow_capture import FILENAME
from public_telemetry import OpenTelemetry

VERSION="pulse.weekly.audit.v1"
STATE_KIND="weekly-shadow-state-v1"
REPORT_KIND="weekly-private-report-v1"
HOUR=pd.Timedelta(hours=1)
HOUR_MS=3_600_000
MIN_OBSERVED_HOURS=48
MIN_OOS=30
EVIDENCE_DAYS=56
MIN_PROMOTION_DAYS=28
MIN_EQUITY_SESSIONS=15
PROMOTION_PROTOCOL="calendar-v2-before-first-holdout"
MIN_PROMOTION_OUTCOMES=100
MIN_PROMOTION_TRADES=10
BLOCK_DAYS=7
BOOTSTRAPS=1999
# Three pre-registered candidates x 10 tickers x 2 horizons.
ALPHA=0.05/60
PROTOCOL_START=pd.Timestamp("2026-12-24T10:30:00Z")
PROMOTION_ANCHOR=pd.Timestamp("2027-01-24T00:15:00Z")
POLICIES={
 "Champion":{"entry":.90,"exit":.75,"half_life":4,"regime_filter":False},
 "Challenger_1_HigherGate":{"entry":.93,"exit":.75,"half_life":4,"regime_filter":False},
 "Challenger_2_SlowerDecay":{"entry":.90,"exit":.75,"half_life":6,"regime_filter":False},
 "Challenger_3_RegimeFilter":{"entry":.90,"exit":.75,"half_life":4,"regime_filter":True},
}

def ts(x):return pd.Timestamp(x)
def stamp(x):return pd.Timestamp(x).isoformat()
def ms(x):return int(pd.Timestamp(x).timestamp()*1000)
def safe(x):
    return float(x) if x is not None and np.isfinite(x) else None
def fmt(x,places=4):
    return "—" if x is None else f"{x:.{places}f}"
def serialize(frame):
    # JSON null instead of NaN; no pickle or executable model blobs.
    fields=["close","volume","price_open_at","price_close_at","price_bar_minutes","post_volume",
       "sentiment_index","sentiment_momentum","sentiment_polarization","volume_zscore",
       "sentiment_weight_sum","sentiment_weighted_score_sum","sentiment_unweighted_score_sum",
       "equity_session_mode","coverage_observed"]
    return json.loads(frame[fields].reset_index().to_json(orient="records",date_format="iso"))
def deserialize(rows):
    if not rows:return pd.DataFrame()
    d=pd.DataFrame(rows)
    for c in ("timestamp","price_close_at","price_open_at"):
        if c in d:d[c]=pd.to_datetime(d[c],utc=True,errors="coerce")
    return d.set_index("timestamp").sort_index()

def psi(reference,current,bins=10):
    """Fixed training quantile bins, a separate missing-value bin and smoothing.
    PSI detects distribution shift, not proof of changed P(Y|X)."""
    ref=np.asarray(reference,dtype=float);cur=np.asarray(current,dtype=float)
    if len(ref)<MIN_OBSERVED_HOURS or len(cur)<MIN_OBSERVED_HOURS:return None
    finite=ref[np.isfinite(ref)]
    if len(finite)<12 or np.unique(finite).size<2:return None
    cuts=np.unique(np.quantile(finite,np.linspace(0,1,bins+1)[1:-1]))
    def dist(v):
        good=v[np.isfinite(v)]
        n=np.r_[np.histogram(good,bins=np.r_[-np.inf,cuts,np.inf])[0],len(v)-len(good)].astype(float)
        return (n+.5)/(n.sum()+.5*len(n))
    p,r=dist(ref),dist(cur)
    return float(np.sum((r-p)*np.log(r/p)))

def audit_weekly_performance(records,now,*,reference=None,previous_coverage=None,price_volatility=None,previous_volatility=None,shadow=None):
    """Rolling seven calendar days, denominator 168 completed clock hours.
    Missing or incomplete polls are not assumed to contain zero news."""
    end=ms(now.floor("h"));start=end-168*HOUR_MS
    sample=[r for r in records if start<r["t"]<=end]
    observed=[r for r in sample if r["coverage_observed"]]
    scored=[r for r in sample if r.get("sentiment_index") is not None and r.get("post_volume",0)>0]
    indices=[r["sentiment_index"] for r in scored]
    out={"status":"COLD_START" if len(observed)<MIN_OBSERVED_HOURS else "OBSERVING",
         "window_hours":168,"captured_hours":len(sample),"observed_hours":len(observed),
         "sentiment_hours":len(scored),"coverage_rate":len(observed)/168,
         "sentiment_coverage_rate":len(scored)/168,
         "sentiment_index_mean":safe(mean(indices)) if indices else None,
         "sentiment_index_std":safe(stdev(indices)) if len(indices)>1 else None,
         "sentiment_index_stability":safe(max(0.,1-stdev(indices)/50)) if len(indices)>1 else None,
         "psi":{},"production_direction_accuracy":None,"production_net_return_pct":None,
         "diagnostics":[]}
    if reference is not None and len(observed)>=MIN_OBSERVED_HOURS:
        for f in ("sentiment_index","sentiment_momentum","sentiment_polarization","volume_zscore","volatility_24h"):
            values=[r.get(f) for r in observed];cur=np.array([np.nan if v is None else v for v in values])
            ref=reference.get(f,[])
            out["psi"][f]=psi(ref,cur)
        if any(v is not None and v>.20 for v in out["psi"].values()):
            out["diagnostics"].append("CONCEPT_DRIFT")
    else:out["psi_status"]="TRAIN_REFERENCE_OR_OBSERVED_HOURS_INSUFFICIENT"
    if (len(sample)>=MIN_OBSERVED_HOURS and previous_coverage is not None and previous_coverage>0
        and out["sentiment_coverage_rate"]<=previous_coverage*.8 and previous_coverage-out["sentiment_coverage_rate"]>=.05):
        out["diagnostics"].append("DATA_COVERAGE_DROP")
    if shadow:
        m=shadow.get("Champion",{}).get("backtest",{})
        if m.get("same_fills_gross_return_pct",0)>0 and m.get("total_return_pct",0)<0:
            out["diagnostics"].append("EXECUTION_FRICTION")
    threshold=reference.get("weekly_volatility_q90") if reference is not None else None
    if (threshold is not None and price_volatility is not None and previous_volatility is not None
        and previous_volatility<=threshold<price_volatility):
        out["diagnostics"].append("REGIME_SHIFT")
    out["weekly_volatility"]=price_volatility
    out["weekly_volatility_q90"]=threshold
    if out["status"]=="COLD_START":out["note"]="Fewer than 48 adequately sampled completed hours; diagnostics are provisional."
    return out

def historical_summary(directory):
    """Only read published aggregate results; never use the archive OOS rows as training."""
    out={}
    for asset in ASSETS:
        path=Path(directory)/f"pulse_real_{asset}.json"
        try:
            v=json.loads(path.read_bytes())
            if v["schema_version"]!="pulse.empirical.v1" or v["asset"]!=asset:raise ValueError()
            result={}
            for h in (1,4):
                r=v["horizons"][f"{h}h"];m=r["metrics"]["xgboost_price_sentiment"];b=r["backtest"]["xgboost_full"]["metrics"]
                result[str(h)]={"roc_auc":m["roc_auc"],"log_loss":m["log_loss"],"accuracy":m["accuracy"],"net_return_pct":b["total_return_pct"],"trades":b["total_trades"],"first_fit_end":r["split"]["fit_end"],"oos_start":r["split"]["oos_start"]}
            out[asset]={"dataset":v["dataset"],"data_end":v["data_end"],"horizons":result}
        except (OSError,KeyError,ValueError,TypeError):out[asset]=None
    return out

def archive_train_prefix(asset,raw,source,history,predictor,info):
    """Reconstruct only the original initial-training prefix from pinned inputs.
    Do not download or fit on the published OOS period."""
    dataset=history["dataset"]
    start=pd.Timestamp(dataset["market_start"])
    cutoff=min(pd.Timestamp(x["oos_start"]) for x in history["horizons"].values())
    offset=pd.Timedelta(minutes=30 if asset not in nlp.CRYPTO_ASSETS else 0)
    end=(cutoff-offset).floor("h")+offset
    if end>=cutoff:end-=HOUR
    selected=raw.loc[raw.available_at.ge(start)&raw.available_at.lt(end)]
    if selected.empty:raise ValueError("Empty historical training prefix")
    data=nlp.normalise_posts(selected,asset,start,end)
    if asset not in nlp.CRYPTO_ASSETS:
        boundary=(data.available_at-offset).dt.floor("h")+offset+HOUR
        data.loc[~(data.metadata_asof.notna()&data.metadata_asof.lt(boundary)),list(nlp.METADATA)]=np.nan
    clean,_=nlp.filter_spam(data)
    scored,_=nlp.compute_sentiment(clean,asset,32,revision=info["revision"],predictor=predictor)
    prices,_=nlp.fetch_prices(asset,start,end,"1h")
    if asset not in nlp.CRYPTO_ASSETS:
        from run_equity_validation import validate_bars,audit_corporate_actions
        validate_bars(prices,start,end);audit_corporate_actions(asset,start,end)
    elif not pd.DatetimeIndex(prices.price_close_at).equals(pd.date_range(start+HOUR,end,freq="h")):
        raise ValueError("Incomplete historical prices")
    d=nlp.build_features(scored,prices,start,end,equity_native_grid=asset not in nlp.CRYPTO_ASSETS).set_index("timestamp")
    d["equity_session_mode"]=asset not in nlp.CRYPTO_ASSETS
    d["coverage_observed"]=True # archive sampling semantics differ from live; never infer live silence
    assert d.index.max()<cutoff
    return d,{"dataset_revision":source["revision"],"model_revision":info["revision"],"train_cutoff_exclusive":stamp(cutoff),"start":stamp(start),"end":stamp(end),"kind":"pinned_archive_reconstructed_training_prefix"}

def bootstrap_training(assets,history,state):
    """One-time encrypted training reference; no protected inputs written to repo."""
    import run_universe_validation as universe
    import logging
    logging.disable(logging.CRITICAL)
    import torch
    torch.set_num_threads(2)
    results={}
    for market in (nlp.CRYPTO_ASSETS,nlp.EQUITY_ASSETS):
        group=tuple(a for a in assets if a in market and history.get(a) and a not in state["training"])
        if not group:continue
        try:
            raw,source=universe.load_archive(group)
            pin=universe.crypto.PINNED_CLASSIFIER if group[0] in nlp.CRYPTO_ASSETS else universe.equity.FINBERT_REVISION
            predictor,info=nlp.load_sentiment_predictor(group[0],"cpu",pin)
        except Exception as exc:
            results.update({a:type(exc).__name__ for a in group});continue
        for a in group:
            try:
                d,provenance=archive_train_prefix(a,raw[a],source,history[a],predictor,info)
                state["training"][a]={"rows":serialize(d),"provenance":provenance}
                results[a]="ready"
            except Exception as exc:results[a]=type(exc).__name__
    return results

def live_frame(records,asset):
    if not records:return pd.DataFrame()
    d=pd.DataFrame(records).sort_values("t")
    if d.t.duplicated().any():raise ValueError("Duplicate live decision")
    d.index=pd.to_datetime(d.t,unit="ms",utc=True);d.index.name="timestamp"
    full=pd.date_range(d.index.min(),d.index.max(),freq="h",name="timestamp")
    d=d.reindex(full)
    d["available_at"]=pd.to_datetime(d.available_at,unit="ms",utc=True,errors="coerce")
    d["price_close_at"]=pd.to_datetime(d.price_close_at,unit="ms",utc=True,errors="coerce")
    d["price_open_at"]=pd.to_datetime(d.price_open_at,unit="ms",utc=True,errors="coerce")
    for c in ("close","volume","score_sum","positive","negative","sentiment_index","sentiment_momentum","volume_zscore","bar_minutes"):
        d[c]=pd.to_numeric(d[c],errors="coerce").astype(float)
    d["coverage_observed"]=d.coverage_observed.fillna(False).astype(bool)
    d["post_volume"]=d.post_volume.fillna(0).astype(int)
    n=d.post_volume.where(d.post_volume>0)
    d["sentiment_weight_sum"]=d.post_volume.astype(float)
    d["sentiment_weighted_score_sum"]=d.score_sum.fillna(0)
    d["sentiment_unweighted_score_sum"]=d.score_sum.fillna(0)
    d["sentiment_polarization"]=((d.positive-d.negative)/n).rolling(24,min_periods=3).std()
    d["price_bar_minutes"]=d.bar_minutes
    d["equity_session_mode"]=asset not in nlp.CRYPTO_ASSETS
    # Only point-in-time rows captured before the next decision are usable.
    valid=d.available_at.notna()&d.available_at.lt(d.index.to_series()+HOUR)
    d.loc[~valid,["close","volume","price_close_at","price_open_at"]]=np.nan
    d["captured"]=valid
    return d

def with_decay(data,half):
    d=q.build_model_features(data)
    if half!=4:
        observed=d.post_volume.gt(0)&d.sentiment_index.notna()
        age=(d.index.to_series()-d.index.to_series().where(observed).ffill()).dt.total_seconds()/3600
        score=((d.sentiment_index-50)/50).where(observed).ffill()
        d["decayed_sentiment"]=(score*np.exp2(-age/half)).fillna(0.)
        if bool(d.equity_session_mode.iloc[0]):
            count=d.post_volume.to_numpy(float);weight=d.sentiment_weight_sum.to_numpy(float)
            weighted=d.sentiment_weighted_score_sum.to_numpy(float);unweighted=d.sentiment_unweighted_score_sum.to_numpy(float)
            score=np.where(weight>0,weighted,unweighted);weight=np.where(weight>0,weight,count)
            accum=np.full(len(d),np.nan);prev=-1
            for i in np.flatnonzero(d.close.notna().to_numpy()):
                sel=slice(prev+1,i+1);den=weight[sel].sum()
                accum[i]=float((score[sel]*np.exp2(-np.arange(i-prev-1,-1,-1)/half)).sum()/den) if den else 0.
                if d.price_close_at.iloc[i]==d.index[i]:prev=i
            d["session_decayed_sentiment"]=accum
    d["weekly_volatility"]=d.return_1h.rolling(168,min_periods=24 if not bool(d.equity_session_mode.iloc[0]) else 12).std()
    return d

def ref_distribution(frame):
    out={f:frame[f].fillna(np.nan).to_numpy(float) for f in ("sentiment_index","sentiment_momentum","sentiment_polarization","volume_zscore","volatility_24h")}
    valid=frame.weekly_volatility.dropna()
    out["weekly_volatility_q90"]=safe(valid.quantile(.9)) if len(valid)>=48 else None
    return out

def live_labels(frame,h):
    lab=q.labelled(frame,h)
    if "available_at" in frame:
        # Target is after actual capture; both endpoint bars must be real.
        future_available=frame.available_at.shift(-h).reindex(lab.index)
        lab=lab.loc[lab.available_at.notna()&lab.available_at.lt(lab.label_end)&future_available.notna()&future_available.ge(lab.label_end)].copy()
        # The price outcome is known when actually collected, not merely at the
        # exchange timestamp. The fold purge therefore uses the later clock.
        lab["label_end"]=future_available.reindex(lab.index)
    return lab

def fold_start(t):
    # Fixed calendar Sunday 00:15 UTC; hourly decisions cannot fall precisely
    # on the cutoff.  The first partial week is explicitly out-of-sample.
    d=t.normalize()-pd.Timedelta(days=(t.weekday()+1)%7)+pd.Timedelta(minutes=15)
    if d>t:d-=pd.Timedelta(days=7)
    return max(d,PROTOCOL_START)

def shadow_signals(history,live,asset,h,cutoff):
    """All candidates use identical expanding, purged fit/cal/policy splits.
    Frozen archive OOS is never consumed, and live test labels are never fit."""
    signals={k:[] for k in POLICIES};entries={k:[] for k in POLICIES};exits={k:[] for k in POLICIES}
    metadata=[];variants={}
    for half in (4,6):
        hist=with_decay(history,half);lf=with_decay(live,half)
        columns=q.PRICE_FEATURES+q.walk_sentiment_features(hist)
        variants[half]=(hist,lf,columns,pd.concat([live_labels(hist,h),live_labels(lf,h)]).sort_index())
    end=live.index.max()
    cursor=cutoff
    while cursor<=end:
        stop=cursor+pd.Timedelta(days=7)
        # First partial fold ends on next Sunday boundary, not a rolling lookahead.
        if cursor==PROTOCOL_START:
            stop=cursor.normalize()+pd.Timedelta(days=(6-cursor.weekday())%7 or 7,minutes=15)
        if stop<=cursor:stop=cursor+pd.Timedelta(days=7)
        candidates=live.loc[(live.index>=cursor)&(live.index<stop)&live.close.notna()&live.captured]
        if candidates.empty:cursor=stop;continue
        fold_models={};fold_meta={"cutoff":stamp(cursor),"stop":stamp(stop),"policies":{}}
        for half,(hist,lf,cols,labels) in variants.items():
            fit,cal,policy,_=q.walk_forward_partitions(labels,cursor)
            assert fit.label_end.max()<cursor and cal.label_end.max()<cursor and policy.label_end.max()<cursor
            model=q.fit_model("xgboost",cols,fit,cal)
            scores=model.predict(policy)
            vol=fit.weekly_volatility.dropna()
            q90=safe(vol.quantile(.9)) if len(vol)>=48 else None
            idx=candidates.index;p=pd.Series(model.predict(lf.loc[idx]),index=idx)
            fold_models[half]=(p,scores,lf,q90,stamp(policy.label_end.max()))
        for name,spec in POLICIES.items():
            p,scores,lf,vol_threshold,label_end=fold_models[spec["half_life"]]
            active=lf.posts_in_last_3h.reindex(p.index).ge(3)
            entry=float(np.quantile(scores,spec["entry"]));exit=float(np.quantile(scores,spec["exit"]))
            wanted=p.gt(entry)&active
            if spec["regime_filter"]:
                # Unknown volatility cannot pass the filter.
                wanted&=lf.weekly_volatility.reindex(p.index).notna()&(lf.weekly_volatility.reindex(p.index)<=vol_threshold if vol_threshold is not None else False)
            signals[name].append(p);entries[name].append(wanted);exits[name].append(p.lt(exit)|~active)
            fold_meta["policies"][name]={"entry_threshold":entry,"exit_threshold":exit,"volatility_q90":vol_threshold if spec["regime_filter"] else None,"last_training_label_at":label_end}
        metadata.append(fold_meta);cursor=stop
    return ({k:pd.concat(v) if v else pd.Series(dtype=float) for k,v in signals.items()},
            {k:pd.concat(v) if v else pd.Series(dtype=bool) for k,v in entries.items()},
            {k:pd.concat(v) if v else pd.Series(dtype=bool) for k,v in exits.items()},metadata)

def daily(curve):
    x=pd.DataFrame(curve)
    if x.empty:return pd.Series(dtype=float)
    x.index=pd.to_datetime(x.timestamp,utc=True)
    closes=x.equity.resample("1D").last().ffill()
    prior=closes.shift(1).fillna(1.)
    return closes/prior-1

def paired_bootstrap(target,champion,challenger,champion_days,challenger_days,*,repetitions=BOOTSTRAPS):
    """Paired moving-block resampling of calendar-day clusters. Same indices
    for both models; resample fixed realized fills, not a reoptimized strategy."""
    starts=[target.index.min().floor("D")]+[x.index.min() for x in (champion_days,challenger_days) if len(x)]
    ends=[target.index.max().floor("D")]+[x.index.max() for x in (champion_days,challenger_days) if len(x)]
    calendar=pd.date_range(min(starts),max(ends),freq="D")
    if len(calendar)<2*BLOCK_DAYS:return {"status":"INSUFFICIENT_BLOCKS","auc_ci95":None,"log_loss_ci95":None,"net_return_ci95":None,"net_return_p":None}
    y=target.to_numpy(int);a=champion.reindex(target.index).to_numpy(float);b=challenger.reindex(target.index).to_numpy(float)
    groups=[np.flatnonzero(target.index.floor("D")==day) for day in calendar]
    # All calendar days, including no trades. Missing returns outside the
    # evaluated marked curve are zero exposure, not invented market prices.
    ra=champion_days.reindex(calendar,fill_value=0).to_numpy(float);rb=challenger_days.reindex(calendar,fill_value=0).to_numpy(float)
    rng=np.random.default_rng(42);aucs=[];losses=[];nets=[]
    loss=lambda p:-(y*np.log(np.clip(p,1e-9,1-1e-9))+(1-y)*np.log(np.clip(1-p,1e-9,1-1e-9)))
    ld=loss(b)-loss(a)
    for _ in range(repetitions):
        starts=rng.integers(0,len(calendar)-BLOCK_DAYS+1,size=math.ceil(len(calendar)/BLOCK_DAYS))
        d=np.concatenate([np.arange(s,s+BLOCK_DAYS) for s in starts])[:len(calendar)]
        ids=np.concatenate([groups[i] for i in d])
        if len(ids):
            losses.append(float(ld[ids].mean()))
            yy=y[ids];pos=int(yy.sum());neg=len(yy)-pos
            if pos and neg:
                def auc(p):return (rankdata(p[ids])[yy==1].sum()-pos*(pos+1)/2)/(pos*neg)
                aucs.append(float(auc(b)-auc(a)))
        nets.append(float(100*(np.prod(1+rb[d])-np.prod(1+ra[d]))))
    ci=lambda v:[float(x) for x in np.quantile(v,[.025,.975])] if len(v)>=repetitions*.8 else None
    return {"status":"DESCRIPTIVE_PAIRED_BLOCK_BOOTSTRAP","days":len(calendar),"block_days":BLOCK_DAYS,"repetitions":repetitions,
        "auc_ci95":ci(aucs),"log_loss_ci95":ci(losses),"net_return_ci95":ci(nets),"net_return_p":(1+sum(x<=0 for x in nets))/(len(nets)+1)}

def promotion_calendar(asset, start, end, outcomes):
    """Pre-declared, prospective-only 28-calendar-day coverage gate.
    Crypto requires >=28 outcome dates. Equities must cover every scheduled
    XNYS session in the block (holidays and weekends are not missing data).
    """
    observed=pd.DatetimeIndex(outcomes).tz_convert("UTC").normalize().unique()
    if asset in nlp.CRYPTO_ASSETS:
        return {"eligible":len(observed)>=MIN_PROMOTION_DAYS,
                "observed_days":len(observed),"required_days":MIN_PROMOTION_DAYS,
                "calendar":"UTC"}
    import exchange_calendars as xcals
    cal=xcals.get_calendar("XNYS")
    sessions=cal.sessions_in_range(start.normalize().tz_localize(None),end.normalize().tz_localize(None))
    expected={pd.Timestamp(d).date() for d in sessions
              if cal.session_open(d)>=start and cal.session_close(d)<=end}
    seen={d.date() for d in observed}&expected
    return {"eligible":len(expected)>=MIN_EQUITY_SESSIONS and seen==expected,
            "observed_days":len(seen),"required_days":len(expected),"calendar":"XNYS"}


def evaluate_challengers(history,live,asset,h,now):
    """Evaluate fresh point-in-time outcomes only, never tune on historical OOS."""
    if history.empty or live.empty:
        return {"status":"COLD_START","recommendation":"HOLD_CHAMPION","reason":"missing_frozen_train_prefix_or_live_capture"}
    # Formal recommendations are tested only on pre-declared nonoverlapping
    # 28-day windows; interim weekly reports remain descriptive. This avoids
    # repeatedly testing an overlapping rolling holdout until it looks good.
    since=(now.normalize()-PROMOTION_ANCHOR.normalize()).days
    scheduled=since>=0 and since%28==0 and now>=now.normalize()+pd.Timedelta(minutes=15)
    if scheduled:
        now=now.normalize()+pd.Timedelta(minutes=15)
        live=live.loc[live.index<=now]
    start=max(PROTOCOL_START,now-pd.Timedelta(days=28 if scheduled else EVIDENCE_DAYS))
    past=live.loc[live.index>=PROTOCOL_START]
    if past.coverage_observed.sum()<MIN_OBSERVED_HOURS:return {"status":"COLD_START","recommendation":"HOLD_CHAMPION","reason":"fewer_than_48_observed_hours"}
    # Refuse future-dated or post-holdout historical data.
    if history.index.max()>=q.FROZEN_ARCHIVE_END:raise ValueError("Historical training prefix must precede frozen archive end")
    labels=live_labels(with_decay(live,4),h)
    if len(labels.loc[labels.index>=start])<MIN_OOS:return {"status":"COLD_START","recommendation":"HOLD_CHAMPION","reason":"insufficient_completed_horizon_outcomes"}
    first=fold_start(max(PROTOCOL_START,past.index.min()))
    try:sig,entries,exits,folds=shadow_signals(history,live,asset,h,first)
    except ValueError:return {"status":"INSUFFICIENT_TRAIN_PARTITIONS","recommendation":"HOLD_CHAMPION"}
    common=labels.loc[(labels.index>=start)&(labels.label_end<=now)]
    for scores in sig.values():common=common.loc[common.index.isin(scores.index)]
    if len(common)<MIN_OOS:return {"status":"COLD_START","recommendation":"HOLD_CHAMPION","reason":"insufficient_common_outcomes"}
    # Same execution window for all candidates. Decisions scored independent of
    # whether their future label survived. End on a genuinely observed close.
    frame=with_decay(live,4);begin=common.index.min();end=frame.loc[(frame.index<=now)&frame.close.notna()].index.max()
    result={};curves={}
    for name in POLICIES:
        p=sig[name]
        metrics=q.evaluate(common,p.loc[common.index].to_numpy())
        b=q.simulate(frame,begin,end,p,asset,desired_positions=entries[name],exit_positions=exits[name],min_hold_hours=h)
        curves[name]=daily(b["equity_curve"])
        recent=common.loc[common.index>now-pd.Timedelta(days=7)]
        weekly=q.evaluate(recent,p.loc[recent.index].to_numpy()) if len(recent)>=MIN_OOS else None
        marks=pd.DataFrame(b["equity_curve"])
        marks.index=pd.to_datetime(marks.timestamp,utc=True)
        previous=marks.loc[marks.index<=now-pd.Timedelta(days=7),"equity"]
        in_week=marks.loc[marks.index>now-pd.Timedelta(days=7),"equity"]
        weekly_net=safe(100*(in_week.iloc[-1]/previous.iloc[-1]-1)) if len(in_week)>=2 and len(previous) else None
        result[name]={"metrics":metrics,"backtest":b["metrics"],"policy":POLICIES[name],
                      "weekly":{"metrics":weekly,"net_return_pct":weekly_net,"completed_outcomes":len(recent)}}
    base=result["Champion"];recs=[]
    calendar=promotion_calendar(asset,start,now,common.index)
    days=(common.index.max().floor("D")-common.index.min().floor("D")).days+1
    for name in tuple(POLICIES)[1:]:
        v=result[name];m=v["metrics"];bm=base["metrics"]
        v["delta"]={"roc_auc":m["roc_auc"]-bm["roc_auc"] if m["roc_auc"] is not None and bm["roc_auc"] is not None else None,
                    "log_loss":m["log_loss"]-bm["log_loss"],
                    "net_return_pct_points":v["backtest"]["total_return_pct"]-base["backtest"]["total_return_pct"]}
        v["paired_bootstrap"]=paired_bootstrap(common.target,sig["Champion"],sig[name],curves["Champion"],curves[name])
        b=v["paired_bootstrap"];ci=b["net_return_ci95"];p=b["net_return_p"]
        qualifies=(scheduled and calendar["eligible"] and len(common)>=MIN_PROMOTION_OUTCOMES
             and min(v["backtest"]["total_trades"],base["backtest"]["total_trades"])>=MIN_PROMOTION_TRADES
             and ci is not None and ci[0]>0 and p is not None and p<=ALPHA and v["delta"]["net_return_pct_points"]>0
             and v["delta"]["log_loss"]<=0 and v["delta"]["roc_auc"] is not None and v["delta"]["roc_auc"]>=0)
        v["recommendation"]="PROMOTE" if qualifies else "HOLD_CHAMPION"
        if qualifies:recs.append(name)
    return {"status":"SHADOW_OOS","recommendation":"PROMOTE" if recs else "HOLD_CHAMPION","promotion_candidates":recs,
        "oos_n":len(common),"days":days,"evidence_start":stamp(begin),"evidence_end":stamp(end),"folds":folds,
        "familywise_alpha":ALPHA,"formal_promotion_window":scheduled,"promotion_calendar":calendar,"promotion_protocol":PROMOTION_PROTOCOL,"candidates":result,"production_changed":False,
        "scope":"Retrospective replay of immutable first-seen live captures; not production forecasts or real orders."}

def blank_state():
    return {"training":{},"live":{a:{} for a in ASSETS},"audit_history":{}}

def zipped(files):
    buf=io.BytesIO()
    with zipfile.ZipFile(buf,"w",zipfile.ZIP_DEFLATED) as z:
        for name,data in files.items():z.writestr(name,data)
    return buf.getvalue()

def read_zip(path,key,kind,allowed):
    content=unseal(key,kind,json.loads(Path(path).read_bytes()))
    with zipfile.ZipFile(io.BytesIO(content)) as z:
        if set(z.namelist())!=set(allowed) or len(z.namelist())!=len(allowed) or sum(i.file_size for i in z.infolist())>32_000_000:
            raise ValueError("Invalid audit archive")
        return {name:z.read(name) for name in allowed}

def load_weekly_state(path,key):
    if not path.exists():return blank_state()
    data=json.loads(read_zip(path,key,STATE_KIND,["state.json"])["state.json"])
    if set(data)!={"training","live","audit_history"} or set(data["live"])!=set(ASSETS) or not set(data["training"])<=set(ASSETS):
        raise ValueError("Invalid audit ledger")
    return data

def save_weekly_state(path,key,state):
    raw=encoded(state)
    if len(raw)>30_000_000:raise ValueError("Weekly state exceeds safe limit")
    atomic(path,encoded(seal(key,STATE_KIND,zipped({"state.json":raw}))))

def integrate_capture(state,root,now):
    path=Path(root)/FILENAME
    if not path.exists():return
    data=json.loads(path.read_bytes())
    floor=ms(now-pd.Timedelta(days=100))
    for a in ASSETS:
        cached=state["live"][a]
        for k,r in data.get(a,{}).items():
            if int(k)==r["t"] and ms(PROTOCOL_START)<=r["t"]<=ms(now) and r["t"]<=r["available_at"]<r["t"]+HOUR_MS:
                cached.setdefault(k,r) # prior decisions immutable; no revisions
        state["live"][a]={k:r for k,r in cached.items() if r["t"]>=floor}

def public_records(data,asset,now):
    """Use open-only state; don't mix provider-restricted data into public report."""
    import open_live as o
    s=data[asset];polls=[p for p in s["polls"] if p["time"]<=ms(now)]
    if not polls:return [],0
    # Build from source timestamps at last successful/failed sampling time, so
    # missing trailing days remain outages, not newly synthesized hours.
    generated=pd.Timestamp(max(p["time"] for p in polls),unit="ms",tz="UTC")
    report=o.build(asset,s,generated,None)
    first=min(p["time"] for p in polls)
    result=[{"t":r.time,"coverage_observed":r.coverage_observed,"post_volume":r.post_count,"sentiment_index":r.sentiment_index}
       for r in report.metrics.rows if r.time>first]
    sampled={p["time"]//HOUR_MS for p in polls if p["status"] in {"ok","partial"} and p["time"]>ms(now-pd.Timedelta(days=7))}
    return result,len(sampled)

def private_snapshot_records(root,asset,now):
    """Read only aggregate snapshot fields, never raw text for the audit."""
    p=Path(root)/f"pulse_live_{asset}.json"
    if not p.exists():return []
    s=LiveSnapshot.model_validate_json(p.read_bytes())
    if s.asset!=asset or s.generated_at>now:return []
    # Before the first private news poll, the stored 168h grid is historical
    # price backfill, not 168 hours of successful live news monitoring.
    import sqlite3
    db=Path(root)/"live_state.sqlite3";first=None
    if db.exists():
        with sqlite3.connect(f"file:{db}?mode=ro",uri=True) as c:
            first=c.execute("SELECT MIN(time) FROM poll WHERE asset=?",(asset,)).fetchone()[0]
    if first is None:return []
    lower=ms(pd.Timestamp(first))
    return [{"t":r.time,"coverage_observed":r.coverage_observed,"post_volume":r.posts,"sentiment_index":r.sentiment,
             "sentiment_momentum":r.momentum,"volume_zscore":r.z} for r in s.rows if r.time>lower]

def previous_metric(state,kind,a,now):
    hist=state["audit_history"].get(kind,{}).get(a,[])
    candidates=[x for x in hist if 6*24*HOUR_MS<=ms(now)-x["t"]<=8*24*HOUR_MS]
    return max(candidates,key=lambda x:x["t"]) if candidates else {}

def record_history(state,kind,a,now,audit):
    rows=state["audit_history"].setdefault(kind,{}).setdefault(a,[])
    value={"t":ms(now),"coverage":audit["sentiment_coverage_rate"],"volatility":audit.get("weekly_volatility")}
    rows.append(value)
    state["audit_history"][kind][a]=[x for x in rows if x["t"]>=ms(now-pd.Timedelta(days=100))][-30:]

def public_report_markdown(report):
    lines=["# Market Pulse | Weekly AI optimization audit","",
        f"Audit as of **{report['generated_at']} UTC** · scheduled Sundays 00:15 UTC · shadow-only, no model updates.",
        "",f"**Governance: {report['recommendation']}** · no trading or production weight changes.",
        "", "## Open-license live telemetry (rolling 7 days)",
        "", "| Asset | Sampled hours | Fully observed hours | Sentiment hours | Mean | SD | Diagnostics |",
        "|---|---:|---:|---:|---:|---:|---|"]
    for a,v in report["assets"].items():
        lines.append(f"| {a} | {v['sampled_hours']} | {v['observed_hours']} / 168 | {v['sentiment_hours']} | {fmt(v['sentiment_index_mean'],2)} | {fmt(v['sentiment_index_std'],2)} | {', '.join(v['diagnostics']) or v['status']} |")
    lines+=["","A successful partial GDELT sample is not full hourly coverage. Blank statistics mean insufficient observations. Data coverage is not market-wide silence.",
        "Sources: [GDELT Project](https://www.gdeltproject.org/) and [Alternative.me](https://alternative.me/crypto/api/).",
        "","## Frozen historical champion (already-published OOS reference)","","| Asset | Horizon | AUC | Log-loss | Net return (%) | Trades |","|---|---:|---:|---:|---:|---:|"]
    for a,hist in report["historical"].items():
        if hist is None:continue
        for h,m in hist.items():lines.append(f"| {a} | {h}h | {fmt(m['roc_auc'])} | {fmt(m['log_loss'])} | {fmt(m['net_return_pct'],2)} | {m['trades']} |")
    lines+=["","Historical aggregate benchmarks are descriptive only. Already-inspected OOS is not reused for training, challenger selection, or promotion. Public market prices are sampled crypto indices only; no public equity quote licence has been verified.",
      "","## Shadow protocol","","| Candidate | Entry | Exit | Half-life | Extreme volatility exclusion |","|---|---:|---:|---:|---|"]
    for name,s in POLICIES.items():lines.append(f"| {name} | Q{100*s['entry']:.0f} | Q{100*s['exit']:.0f} | {s['half_life']}h | {'Yes' if s['regime_filter'] else 'No'} |")
    lines+=["","Private-source drift, price outcomes, and challenger deltas are restricted-derived data and therefore encrypted in the private report. The public report never contains Finnhub/Yahoo/Binance-derived statistics, exact quotes or news text. Public production directional accuracy, calibrated live returns and training-reference PSI are not claimed.",
       "", "Minimum 48 adequately observed live hours, 30 matched outcomes for exploratory shadow scoring; at least 28 distinct UTC outcome days for crypto or every scheduled XNYS session (minimum 15) in the 28-day block for equities, 100 outcomes, 10 trades per policy, seven-day paired blocks and familywise-adjusted evidence for a promotion recommendation. Formal promotion reviews occur only on fixed, nonoverlapping 28-day windows beginning 2027-01-24; other weekly reports are descriptive. Promotion is a human decision; no automated deployment of weights."]
    return "\n".join(lines)+"\n"

def private_markdown(report):
    lines=["# Market Pulse | Private weekly AI evaluation",f"Generated {report['generated_at']} · shadow only · not for redistribution.",
        "",f"**Recommendation: {report['recommendation']}**","",
        "## Data quality and diagnostics","",
        "| Asset | Observed hours / 168 | Sentiment hours | Sentiment mean | Sentiment SD | PSI | Diagnostic flags |",
        "|---|---:|---:|---:|---:|---|---|"]
    for a,r in report["assets"].items():
        lines.append(f"| {a} | {r['observed_hours']} | {r['sentiment_hours']} | {fmt(r['sentiment_index_mean'],2)} | {fmt(r['sentiment_index_std'],2)} | {'; '.join(k+':'+fmt(v,3) for k,v in r['psi'].items()) or 'Not ready'} | {', '.join(r['diagnostics']) or r['status']} |")
    lines+=["","PSI > 0.20 flags feature-distribution drift, not proof of concept drift. Archive tweets and live news have different sampling populations. Missing values remain missing.",
        "","## Champion versus challengers (fresh live shadow outcomes)","",
        "| Asset | Horizon | Policy | Accuracy | AUC | Log-loss | Gross % | Net % | AUC Δ | Log-loss Δ | Net Δ pp | Decision |",
        "|---|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---|"]
    for a,r in report["assets"].items():
        for h,d in r["shadow"].items():
            if "candidates" not in d:
                lines.append(f"| {a} | {h}h | {d['status']} | — | — | — | — | — | — | — | — | HOLD_CHAMPION |")
                continue
            for name,v in d["candidates"].items():
                m=v["metrics"];b=v["backtest"];delta=v.get("delta",{})
                lines.append(f"| {a} | {h}h | {name} | {fmt(m['accuracy'])} | {fmt(m['roc_auc'])} | {fmt(m['log_loss'])} | {fmt(b['same_fills_gross_return_pct'],2)} | {fmt(b['total_return_pct'],2)} | {fmt(delta.get('roc_auc'))} | {fmt(delta.get('log_loss'))} | {fmt(delta.get('net_return_pct_points'),2)} | {v.get('recommendation','REFERENCE')} |")
    lines+=["","## Latest seven-day shadow champion","","| Asset | Horizon | Completed outcomes | Direction accuracy | Net % |","|---|---:|---:|---:|---:|"]
    for a,r in report["assets"].items():
        for h,m in r["weekly_shadow_champion"].items():
            if m is None:lines.append(f"| {a} | {h}h | — | — | — |");continue
            accuracy=(m["metrics"] or {}).get("accuracy")
            lines.append(f"| {a} | {h}h | {m['completed_outcomes']} | {fmt(accuracy)} | {fmt(m['net_return_pct'],2)} |")
    lines+=["","## Paired block-bootstrap intervals and evidence",""]
    for a,r in report["assets"].items():
        for h,d in r["shadow"].items():
            for name,v in d.get("candidates",{}).items():
                if "paired_bootstrap" not in v:continue
                b=v["paired_bootstrap"]
                lines.append(f"- {a} {h}h {name}: AUC CI95 {b['auc_ci95']}; log-loss CI95 {b['log_loss_ci95']}; net return CI95 (pp) {b['net_return_ci95']}; one-sided net p={fmt(b['net_return_p'],5)}.")
    lines+=["","## Governance","",
       "Current production has no validated live price forecast, so directional accuracy and net returns are shadow only. The pre-registered XGBoost model, Q90/Q75 policy, active-social gate, and minimum holding horizon are retained as champion configuration. Only the original pre-OOS historical train prefix plus labels completed before each live fold may be fitted. Separate source-specific feature grids prevent decay or returns bridging the archive/live gap. No production weights or policies are updated."]
    return "\n".join(lines)+"\n"

def audit(args):
    now=pd.Timestamp(args.as_of or datetime.now(timezone.utc))
    if now.tzinfo is None:raise ValueError("UTC timezone required")
    now=now.tz_convert("UTC")
    if now>pd.Timestamp.now(tz="UTC"):raise ValueError("Future audit timestamp")
    key=get_key()
    state=load_weekly_state(args.state_file,key)
    history=historical_summary(args.archive_dir)
    integrate_capture(state,args.private_dir,now)
    # Reconstruct the pinned historical training prefix once the live capture
    # has enough evidence. First-day audit intentionally needs no model downloads.
    eligible=[a for a in ASSETS if sum(r["coverage_observed"] for r in state["live"][a].values())>=MIN_OBSERVED_HOURS]
    if args.bootstrap and eligible:training_status=bootstrap_training(eligible,history,state)
    else:training_status={}
    import open_live
    open_data=open_live.load_state(args.public_state,key)
    pub_assets={};private_assets={}
    for a in ASSETS:
        records,sampled=public_records(open_data,a,now)
        prev=previous_metric(state,"open",a,now)
        v=audit_weekly_performance(records,now,previous_coverage=prev.get("coverage"))
        v["sampled_hours"]=sampled
        pub_assets[a]=v;record_history(state,"open",a,now,v)

        captured=sorted(state["live"][a].values(),key=lambda r:r["t"])
        live=live_frame(captured,a)
        train=deserialize(state["training"].get(a,{}).get("rows",[]))
        reference=ref_distribution(with_decay(train,4)) if not train.empty else None
        # First audit can use already-existing private snapshot coverage; shadow
        # inference only uses immutable captures recorded after protocol start.
        base=private_snapshot_records(args.private_dir,a,now)
        aug={r["t"]:r for r in base}
        if not live.empty:
            f=with_decay(live,4)
            for r in captured:
                t=pd.Timestamp(r["t"],unit="ms",tz="UTC")
                features=f.loc[t]
                aug[r["t"]]={**r,"sentiment_polarization":safe(features.sentiment_polarization),"volatility_24h":safe(features.volatility_24h)}
            vv=f.loc[(f.index<=now)&(f.index>now-pd.Timedelta(days=7)),"weekly_volatility"].dropna()
            weekvol=safe(vv.iloc[-1]) if len(vv) else None
        else:weekvol=None
        prev=previous_metric(state,"private",a,now)
        shadow={str(h):evaluate_challengers(train,live,a,h,now) for h in (1,4)}
        v=audit_weekly_performance(list(aug.values()),now,reference=reference,previous_coverage=prev.get("coverage"),
               price_volatility=weekvol,previous_volatility=prev.get("volatility"))
        for d in shadow.values():
            b=d.get("candidates",{}).get("Champion",{}).get("backtest",{})
            if b.get("same_fills_gross_return_pct",0)>0 and b.get("total_return_pct",0)<0 and "EXECUTION_FRICTION" not in v["diagnostics"]:
                v["diagnostics"].append("EXECUTION_FRICTION")
        v["shadow"]=shadow
        v["weekly_shadow_champion"]={h:d.get("candidates",{}).get("Champion",{}).get("weekly") for h,d in shadow.items()}
        v["training_reference"]=state["training"].get(a,{}).get("provenance")
        v["training_status"]=training_status.get(a,"ready" if not train.empty else "pending_cold_start")
        v["prospective_capture_hours"]=len(captured)
        private_assets[a]=v;record_history(state,"private",a,now,v)
    # Public report decision remains a governance hold; private results are
    # never inferred or exposed through public fields, even promotion metadata.
    published_history={a:(v["horizons"] if v else None) for a,v in history.items()}
    pub={"schema_version":VERSION,"generated_at":stamp(now),"scope":"open_sources_only","recommendation":"HOLD_CHAMPION",
         "production_changed":False,"policies":POLICIES,"assets":pub_assets,"historical":published_history,
         "private_report":"encrypted artifact; not included in this public report"}
    private={"schema_version":VERSION,"generated_at":stamp(now),"scope":"personal_research_only","production_changed":False,"policies":POLICIES,
        "assets":private_assets,"recommendation":"PROMOTE" if any(d["recommendation"]=="PROMOTE" for v in private_assets.values() for d in v["shadow"].values()) else "HOLD_CHAMPION"}
    dest=Path(args.output_dir)
    if dest.resolve()==(Path(__file__).parent/"docs").resolve() or (Path(__file__).parent/"docs").resolve() in dest.resolve().parents:raise ValueError("Audit reports must not be written to Pages")
    atomic(dest/"WEEKLY_AI_OPTIMIZATION_REPORT.md",public_report_markdown(pub).encode())
    atomic(dest/"data/weekly_audit_latest.json",encoded(pub))
    private_packet=zipped({"WEEKLY_AI_OPTIMIZATION_REPORT.md":private_markdown(private).encode(),"weekly_audit_private.json":encoded(private)})
    atomic(dest/"data/weekly_audit_private.sealed.json",encoded(seal(key,REPORT_KIND,private_packet)))
    save_weekly_state(args.state_file,key,state)
    print("Weekly audit generated; public report + sealed personal report. No production changes.")

def decrypt_report(path,dest):
    repo=Path(__file__).resolve().parent
    dest=Path(dest).expanduser().resolve()
    if dest==repo or repo in dest.parents:raise ValueError("Decrypt outside the Git checkout to avoid committing private results")
    # On local Mac, enter the same key in a hidden prompt. Never print it.
    if not os.getenv("PULSE_LIVE_KEY"):
        os.environ["PULSE_LIVE_KEY"]=getpass.getpass("Private live key: ")
    data=read_zip(path,get_key(),REPORT_KIND,["WEEKLY_AI_OPTIMIZATION_REPORT.md","weekly_audit_private.json"])
    for name,content in data.items():atomic(Path(dest)/name,content)
    print("Private report decrypted locally.")

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--public-state",type=Path);p.add_argument("--private-dir",type=Path)
    p.add_argument("--state-file",type=Path);p.add_argument("--archive-dir",type=Path,default=Path("docs/data"))
    p.add_argument("--output-dir",type=Path,default=Path("."))
    p.add_argument("--as-of");p.add_argument("--bootstrap",action="store_true",help="Reconstruct frozen pre-OOS prefix once eligible; no holdout tuning")
    p.add_argument("--decrypt-report",type=Path)
    args=p.parse_args(argv)
    if args.decrypt_report:
        decrypt_report(args.decrypt_report,args.output_dir)
        return
    if not all((args.public_state,args.private_dir,args.state_file)):p.error("--public-state, --private-dir and --state-file required")
    audit(args)

if __name__=="__main__":
    try:main()
    except Exception as e:raise SystemExit("Weekly audit failed: "+type(e).__name__) from None
