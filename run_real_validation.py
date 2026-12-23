"""Run a reproducible, multi-month BTC/ETH historical validation. No live orders.

Downloads public archive posts and matching Binance candles, uses the existing
NLP and quantitative engines, and writes private aggregate research artifacts.
No synthetic fallback or model selection on the held-out period.
"""
from __future__ import annotations

import argparse
import hashlib
import re
import json
import logging
import math
import os
from pathlib import Path
from typing import Iterable

import numpy as np
import pandas as pd
from jsonschema import Draft202012Validator, FormatChecker

import nlp_pipeline as nlp
import backtest_engine as quant

LOG = logging.getLogger(__name__)
ASSETS = ("BTC", "ETH")
DEFAULT_DATASET = "StephanAkkerman/financial-tweets-crypto"
TIMESTAMP_ALIASES = ("created_at","timestamp","tweet_created_at","date","datetime","published_at","time")
TEXT_ALIASES = ("text","tweet_text","content","tweet","post","message")
BLOCK_DAYS = 7
BOOTSTRAPS = 4999


def timestamp_value(value):
    if value is None:
        return pd.NaT
    # Numeric epochs use explicit units; reject accidental 1970 timestamps.
    if isinstance(value, (int,float,np.integer,np.floating)) or str(value).isdigit() and len(str(value)) in (10,13,16,19):
        x = float(value)
        if not np.isfinite(x):
            return pd.NaT
        unit = "ns" if abs(x)>=1e17 else "us" if abs(x)>=1e14 else "ms" if abs(x)>=1e11 else "s"
        return pd.to_datetime(x,unit=unit,utc=True,errors="coerce")
    return pd.to_datetime(value,utc=True,errors="coerce")


def first_present(row, aliases):
    for key in aliases:
        if key in row and row[key] is not None:
            return row[key]
    return None


def extract_posts(stream: Iterable[dict], now, assets=ASSETS, *, allow_missing=False):
    """Keep only asset-associated raw text and point-in-time metadata in memory."""
    rows = {a:[] for a in assets}
    seen, invalid_time, future = 0, 0, 0
    supported_schema = False
    for r in stream:
        seen += 1
        if any(k in r for k in TIMESTAMP_ALIASES) and any(k in r for k in TEXT_ALIASES):
            supported_schema = True
        text = first_present(r,TEXT_ALIASES)
        if not isinstance(text,str) or not text.strip():
            continue
        tickers = first_present(r,("tickers","tickers_mentioned","symbols","ticker","symbol","asset"))
        if isinstance(tickers,str):
            tickers = tickers.replace(","," ").split()
        elif isinstance(tickers,dict):
            tickers = list(tickers)
        elif not isinstance(tickers,(list,tuple,np.ndarray)):
            tickers = []
        matched_assets = [a for a in assets if nlp._asset_match(text,a,tickers)]
        if not matched_assets:
            continue
        published = timestamp_value(first_present(r,TIMESTAMP_ALIASES))
        if pd.isna(published):
            invalid_time += 1
            continue
        entry = {"text":text,"timestamp":published}
        for key in ("first_posted_at","first_available_at","edited_at","metadata_asof"):
            if r.get(key) is not None:
                value = timestamp_value(r[key])
                if pd.notna(value):
                    entry[key] = value
        for key in ("tweet_type",*nlp.METADATA):
            if key in r:
                entry[key] = r[key]
        if str(entry.get("tweet_type") or "tweet").lower() != "tweet":
            continue
        available = max(published,*[entry.get(key,published) for key in ("first_posted_at","first_available_at","edited_at")])
        if available >= now:
            future += 1
            continue
        for asset in matched_assets:
            rows[asset].append({**entry,"asset":asset,"available_at":available})
    if not supported_schema:
        raise ValueError("Dataset has no timestamp/text columns; undated sentiment benchmarks cannot be used.")
    if not allow_missing and not all(rows.values()):
        raise ValueError("Archive lacks dated, asset-attributed original posts")
    return {a:pd.DataFrame(v) for a,v in rows.items()}, {"archive_rows_scanned":seen,
                    "invalid_asset_matched_timestamps":invalid_time,"future_rows_excluded":future}


def select_window(raw, months, end=None, *, allow_sparse=False):
    """Latest N calendar months, anchored to the last observed available post (or explicit end)."""
    latest = max(d.available_at.max() for d in raw.values())
    anchor = nlp.utc(end) if end else latest.floor("h")+nlp.HOUR
    if anchor > pd.Timestamp.now(tz="UTC").floor("h") or anchor != anchor.floor("h"):
        raise ValueError("end must be a completed UTC hourly boundary")
    lower = (anchor - pd.DateOffset(months=months)).floor("h")
    selected = {a:d.loc[d.available_at.ge(lower)&d.available_at.lt(anchor)].copy() for a,d in raw.items()}
    if not all(len(d) for d in selected.values()):
        raise ValueError("Selected window has no data for one of the assets")
    start = min(d.available_at.min() for d in selected.values()).floor("h")
    end = max(d.available_at.max() for d in selected.values()).floor("h")+nlp.HOUR
    if (end-start).days < 80:
        raise ValueError("Need at least approximately three months of observed social coverage")
    posts = {}
    for asset,d in selected.items():
        posts[asset] = nlp.normalise_posts(d,asset,start,end)
        s = posts[asset].available_at.sort_values()
        if s.empty or (s.iloc[-1]-s.iloc[0]).days < 80:
            raise ValueError(f"{asset}: less than approximately three months of dated posts")
        # A sparse discussion archive is not a complete firehose. Require no
        # 14-day gap including boundaries; disclose smaller gaps and coverage.
        gaps = pd.concat([pd.Series([start]),s.reset_index(drop=True),pd.Series([end])],ignore_index=True).diff().dropna()
        if gaps.max() > pd.Timedelta(days=14) and not allow_sparse:
            raise ValueError(f"{asset}: archive has a >14-day gap; cannot call it continuous multi-month coverage")
    return posts,start,end


def fetch_real_dataset(dataset=DEFAULT_DATASET, revision=None, months=6, end=None, config=None):
    from datasets import Dataset, load_dataset
    from huggingface_hub import HfApi, hf_hub_download
    if not 3 <= months <= 6:
        raise ValueError("months must be 3–6")
    sha = revision or HfApi().dataset_info(dataset).sha
    LOG.info("Streaming %s @ %s once for both markets",dataset,sha)
    if dataset == DEFAULT_DATASET and config in (None,"default"):
        # This revision has a native Parquet shard. Download it at the exact
        # revision, then use datasets' projected Parquet reader locally. This
        # avoids repeatedly resolving the remote dataset builder/config.
        local = hf_hub_download(dataset,"data/train.parquet",repo_type="dataset",revision=sha)
        import pyarrow.parquet as pq
        available = pq.ParquetFile(local).schema_arrow.names
        needed = set(TIMESTAMP_ALIASES + TEXT_ALIASES + ("tickers","tickers_mentioned","symbols","ticker","symbol","asset",
                     "first_posted_at","first_available_at","edited_at","metadata_asof","tweet_type",*nlp.METADATA))
        columns = [c for c in available if c in needed]
        stream = Dataset.from_parquet(local,columns=columns).to_iterable_dataset()
    else:
        stream=load_dataset(dataset,config,split="train",streaming=True,revision=sha)
    raw, scan = extract_posts(stream,pd.Timestamp.now(tz="UTC").floor("h"))
    archive_latest=max(x.available_at.max() for x in raw.values())
    posts,start,end = select_window(raw,months,end)
    LOG.info("Observed window %s – %s; BTC %s posts; ETH %s posts",start,end,len(posts["BTC"]),len(posts["ETH"]))
    return posts,start,end,{"kind":"huggingface","dataset":dataset,"revision":sha,"config":config,
                             "requested_months":months,"archive_latest_available":quant.iso(archive_latest),**scan}


def coverage(posts, cleaned, frame, start,end, stats, *, allow_sparse=False):
    observed = cleaned.available_at.sort_values()
    gaps = pd.concat([pd.Series([start]),observed.reset_index(drop=True),pd.Series([end])],ignore_index=True).diff().dropna()
    if (observed.iloc[-1]-observed.iloc[0]).days < 80 or (gaps.max() > pd.Timedelta(days=14) and not allow_sparse):
        raise ValueError("Insufficient continuous cleaned-post coverage")
    total = len(frame)
    return {**stats,"first_post_available":quant.iso(posts.available_at.min()),"last_post_available":quant.iso(posts.available_at.max()),
            "market_start":quant.iso(start),"market_end":quant.iso(end),"clean_posts":len(cleaned),
            "hourly_buckets":total,"valid_price_buckets":int(frame.price_full_hour.sum()),
            "observed_sentiment_buckets":int(frame.sentiment_observed.sum()),
            "observed_sentiment_fraction":float(frame.sentiment_observed.mean()),
            "valid_volume_z_buckets":int(frame.volume_zscore.notna().sum()),
            "longest_clean_post_gap_hours":float(gaps.max()/nlp.HOUR),
            "observed_days":int(cleaned.available_at.dt.floor("D").nunique())}


def daily_returns(strategy):
    curve = strategy["equity_curve"]
    marks = pd.Series([r["equity"] for r in curve],index=pd.to_datetime([r["timestamp"] for r in curve],utc=True))
    # A candle close exactly at midnight belongs to the just-completed UTC day.
    # This avoids assigning the Monday 00:00 return to a regime calculated
    # using that very return.
    marks.index = marks.index - pd.Timedelta(nanoseconds=1)
    daily = marks.resample("D").last().ffill().dropna()
    returns = daily.pct_change()
    returns.iloc[0] = daily.iloc[0]-1
    return returns


def block_test(daily, block=BLOCK_DAYS, repetitions=BOOTSTRAPS):
    """One-sided centered circular-block bootstrap of paired daily mean improvement.

    H0: average improvement <= 0. Positive values favor the full model.
    Preserve serial dependence within 7-day blocks, use finite-sample +1 p-value.
    """
    values = np.asarray(daily,dtype=float)
    if not np.isfinite(values).all():
        raise ValueError("Paired test requires finite matched observations")
    n = len(values)
    result={"n_days":n,"block_days":block,"mean_improvement":float(values.mean()) if n else None,
            "p_value":None,"ci95":None,"repetitions":repetitions}
    if n < 4*block:
        return result
    if np.ptp(values)==0:
        # No variation (often neither model traded): no evidence of a stochastic edge.
        result["p_value"]=1.0 if values[0]<=0 else None
        result["ci95"]=[float(values[0])]*2
        return result
    rng=np.random.default_rng(quant.SEED)
    starts=rng.integers(0,n,size=(repetitions,math.ceil(n/block)))
    indices=(starts[:,:,None]+np.arange(block))%n
    means=values[indices.reshape(repetitions,-1)[:,:n]].mean(axis=1)
    mean=values.mean()
    result["p_value"]=float((1+np.count_nonzero(means-mean>=mean))/(repetitions+1))
    result["ci95"]=np.quantile(means,[.025,.975]).tolist()
    return result


def holm_adjust(tests):
    valid=sorted([(float(t["p_value"]),t) for t in tests if t["p_value"] is not None],key=lambda x:x[0])
    m=len(tests)  # predeclared family includes untestable comparisons
    previous=0.
    for i,(p,item) in enumerate(valid):
        previous=max(previous,min(1.,(m-i)*p))
        item["holm_p_value"]=previous
    for t in tests:
        t.setdefault("holm_p_value",None)


def logloss_per_row(y,p):
    p=np.clip(np.asarray(p),np.finfo(float).eps,1-np.finfo(float).eps)
    return -(y*np.log(p)+(1-y)*np.log1p(-p))


def week_start(timestamps):
    idx=pd.DatetimeIndex(timestamps)
    return idx.normalize()-pd.to_timedelta(idx.dayofweek,unit="D")


def regime_labels(frame, oos_start):
    """Volatility of prior completed Monday–Sunday week; training-only median."""
    d=quant.build_model_features(frame)
    r=d.return_1h
    # Assign a return ending Monday 00 to the week it was earned in.
    by=week_start(r.index-nlp.HOUR)
    weekly=r.groupby(by).agg(["count","std"])
    weekly["vol"]=weekly["std"]*np.sqrt(168)
    vol=weekly.vol.where(weekly["count"].eq(168))
    # Prior week end strictly before OOS begins; complete training weeks only.
    train=vol.loc[vol.index+pd.Timedelta(days=7)<=oos_start].dropna()
    if len(train)<4:
        raise ValueError("Need at least four complete training weeks for regime threshold")
    threshold=float(train.median())
    previous=vol.shift(1)
    labels=pd.Series(np.where(previous.isna(),"unknown",np.where(previous>threshold,"high","low")),index=previous.index)
    return labels,threshold,len(train)


def regime_breakdown(frame,horizon):
    start=pd.Timestamp(horizon["split"]["oos_start"])
    labels,cutoff,n_weeks=regime_labels(frame,start)
    preds=pd.DataFrame(horizon["oos_predictions"])
    pred_time=pd.to_datetime(preds.timestamp,utc=True)
    # Restrict labels to horizons ending in the same predeclared week.
    h=horizon["horizon_hours"]
    weeks=week_start(pred_time)
    valid=week_start(pred_time+h*nlp.HOUR-nlp.HOUR)==weeks
    regime=pd.Series(labels.reindex(weeks).values,index=preds.index)
    daily={k:daily_returns(v) for k,v in horizon["backtest"].items()
           if k in ("xgboost_full","xgboost_baseline_matched_gate","buy_hold")}
    trade_table={}
    for label in ("high","low","unknown"):
        selected=preds.loc[(regime==label)&valid]
        metrics={}
        for name in ("xgboost_price_only","xgboost_price_sentiment"):
            if len(selected):
                y=selected.target.to_numpy()
                p=selected[name].to_numpy()
                metrics[name]=quant.evaluate(selected,p)
            else:
                metrics[name]=None
        strat={}
        for key,ret in daily.items():
            # UTC daily close: regime assigned by the UTC day, never its outcome.
            day_regime=labels.reindex(week_start(ret.index)).to_numpy()
            a=ret.loc[day_regime==label]
            sd=a.std(ddof=1)
            strat[key]={"days":len(a),"compounded_return_pct":float(((1+a).prod()-1)*100) if len(a) else None,
                        "annualized_sharpe":quant.finite(a.mean()/sd*np.sqrt(365)) if len(a)>1 and sd>1e-12 else None}
        trade_table[label]={"n_oos_predictions":len(selected),"metrics":metrics,"backtest":strat}
    return {"method":"previous complete UTC week volatility compared with median complete training weeks",
            "training_week_count":n_weeks,"training_median_weekly_volatility":cutoff,"regimes":trade_table}


def conditional_loss_test(preds,method,active):
    """Paired count-weighted conditional log-loss lift, calendar-day blocks.

    Include zero-active days in the resampling frame so sparse hours are not
    artificially adjacent; test the difference of losses on identical rows.
    """
    times=pd.to_datetime(preds.timestamp,utc=True).dt.floor("D")
    mask=preds.active_social.eq(active).to_numpy()
    y=preds.target.to_numpy()
    diff=logloss_per_row(y,preds[f"{method}_price_only"])-logloss_per_row(y,preds[f"{method}_price_sentiment"])
    days=pd.date_range(times.min(),times.max(),freq="D")
    paired=pd.DataFrame({"loss":np.where(mask,diff,0.),"count":mask.astype(int)},index=times).groupby(level=0).sum().reindex(days,fill_value=0)
    count=paired["count"].to_numpy(); total=paired["loss"].to_numpy()
    n=len(days); observed=int((count>0).sum()); points=int(count.sum())
    mean=float(total.sum()/points) if points else None
    result={"n_days":n,"observed_days":observed,"n_predictions":points,"block_days":BLOCK_DAYS,
            "mean_improvement":mean,"p_value":None,"ci95":None,"repetitions":BOOTSTRAPS}
    if n<4*BLOCK_DAYS or observed<4*BLOCK_DAYS or points<30:
        return result
    if np.ptp(total[count>0]/count[count>0]) <= 1e-15:
        result["p_value"]=1.0 if mean<=0 else None
        result["ci95"]=[mean,mean]
        return result
    rng=np.random.default_rng(quant.SEED)
    starts=rng.integers(0,n,size=(BOOTSTRAPS,math.ceil(n/BLOCK_DAYS)))
    ix=((starts[:,:,None]+np.arange(BLOCK_DAYS))%n).reshape(BOOTSTRAPS,-1)[:,:n]
    counts=count[ix].sum(axis=1)
    sums=total[ix].sum(axis=1)
    ratios=sums[counts>0]/counts[counts>0]
    if len(ratios)<BOOTSTRAPS*.95:
        return result
    result["p_value"]=float((1+np.count_nonzero(ratios-mean>=mean))/(len(ratios)+1))
    result["ci95"]=np.quantile(ratios,[.025,.975]).tolist()
    return result


def assess(frame,output,dataset_stats):
    validation={"dataset":dataset_stats,"horizons":{}}
    for h,result in output["horizons"].items():
        preds=pd.DataFrame(result["oos_predictions"])
        times=pd.to_datetime(preds.timestamp,utc=True).dt.floor("D")
        y=preds.target.to_numpy()
        evidence={}
        for method in ("logistic","xgboost"):
            b=preds[f"{method}_price_only"]
            f=preds[f"{method}_price_sentiment"]
            diff=logloss_per_row(y,b)-logloss_per_row(y,f)
            # Equal weight per UTC day; both models evaluated on identical decisions.
            paired=pd.Series(diff,index=times).groupby(level=0).mean()
            base=daily_returns(result["backtest"][f"{method}_baseline_matched_gate"])
            full=daily_returns(result["backtest"][f"{method}_full"])
            if not base.index.equals(full.index):
                raise ValueError("Strategy comparisons must share identical OOS days")
            evidence[method]={"predictive_log_loss_improvement":block_test(paired),
                              "economic_net_daily_return_improvement":block_test(full-base)}
        validation["horizons"][h]={"paired_tests":evidence,"regime_breakdown":regime_breakdown(frame,result)}
        if "active_social" in preds:
            validation["horizons"][h]["conditional_paired_tests"]={
                label:{method:conditional_loss_test(preds,method,active) for method in ("logistic","xgboost")}
                for label,active in (("active",True),("silent",False))}
    output["validation"]=validation
    return output


def fmt(x,n=4):
    return "—" if x is None else f"{x:.{n}f}"


def render_report(outputs,source):
    walk=all(o.get("validation_method")=="expanding_walk_forward" for o in outputs.values())
    fresh=all("fresh_holdout" in o for o in outputs.values())
    lines=["# BTC & ETH | "+("Expanding walk-forward sentiment validation" if walk else "Real historical sentiment validation"),"",
           f"**Archive:** [{source['dataset']}](https://huggingface.co/datasets/{source['dataset']}) · revision `{source['revision']}`.",
           "Real archived posts and Binance spot 1h BTC/USDT and ETH/USDT prices. No synthetic fallback.","",
           "## Research contract","",
           ("First 90 calendar days for training; expanding refit every 14 days. Within each fold, chronological 70/15/15 fit/calibration/policy partitions with label purges at each boundary. Model A uses market data only; Model B adds sentiment, post age, 4-hour half-life decay toward zero, and trailing 3h clean post count. XGBoost is primary; logistic is a robustness check. **This archive was inspected in the earlier static study; these are retrospective walk-forward results, not a fresh untouched experiment.** Freeze this design and test on later independent data." if walk else "Per horizon: chronological 70% training (purged fit and trailing calibration) / 30% OOS. Model A uses market data only; B adds four sentiment features. XGBoost is primary. CryptoBERT weights are frozen."),"",
           ("Each model uses its own 90th-percentile entry and 75th-percentile exit probability computed on the independent trailing policy slice of that fold, strictly before OOS; enter above that threshold and, for B and matched-gate A, require ≥3 clean posts in the latest three hourly buckets. After entry, hold at least the forecast horizon (4h for 4H, 1h for 1H); then exit only below the fold policy Q75 or if social activity is silent (pure A has no social gate). Terminal liquidation is the sole minimum-hold exception. Carry positions between folds, execute next observed hourly close, 15 bps per side. Active = ≥3 posts/3h; silent/low = fewer (not necessarily zero). Age is in completed hourly buckets; an observed bucket resets age to zero. Before any observation, decay is neutral and age missing." if walk else "Probabilities are compared on common OOS timestamps. Strategy executes at the next hour with 15 bps per side."),"",
           "One-sided paired circular-block bootstrap (7 UTC days, 4,999 draws, centred under H0) tests positive improvement in daily log-loss and net daily return separately. Holm correction across the eight asset × horizon × model comparisons per outcome. A retrospective study is not proof of persistent alpha. A non-significant result does not establish that no edge exists. Conditional paired log-loss uses count-weighted calendar-day block resampling retaining empty days, with a separate Holm family of 16 stratum/model/horizon/asset comparisons; fewer than 28 observed days or 30 labels is untestable. Conditional AUC and IC remain descriptive.","",
           "Volatility regimes are assigned from the **previous** completed UTC week; threshold is the median completed training-week realized volatility, not a full-sample cutoff. No trades are changed by regime grouping. Regime returns compound only days in that group; they are descriptive counterfactual subsets, not separate deployable strategies.","",
           "The archive samples selected social accounts; hours without observed posts are not evidence of market-wide silence. Publication/collection/edit availability proxies and contemporaneous influence metadata are imperfect. Results reflect this archive and selected period only. Missing stats are shown as —.",""]
    if fresh:
        lines=[line.replace("**This archive was inspected in the earlier static study; these are retrospective walk-forward results, not a fresh untouched experiment.** Freeze this design and test on later independent data.","**The fresh OOS interval was predeclared and locked beyond the previously inspected archive.** Earlier rows serve as training only.") for line in lines]
    for asset,o in outputs.items():
        v=o["validation"]["dataset"]
        lines += [f"## {asset}","",f"- Shared UTC market interval: {v['market_start']} to {v['market_end']} (exclusive opens).",
                  f"- Matched post availability: {v['first_post_available']} to {v['last_post_available']}.",
                  f"- Archive rows scanned: {source['archive_rows_scanned']:,}; asset raw {v['total_raw_posts']:,}, removed {v['filtered_count']:,} ({v['filtered_ratio']:.1%}), retained {v['clean_posts']:,}.",
                  f"- Valid 1h candles {v['valid_price_buckets']:,}/{v['hourly_buckets']:,}; sentiment observed {v['observed_sentiment_buckets']:,} hours ({v['observed_sentiment_fraction']:.1%}), volume z valid {v['valid_volume_z_buckets']:,}; longest clean-post gap {v['longest_clean_post_gap_hours']:.1f} hours.",
                  f"- NLP model revision: `{o['source_manifest']['classifier']['revision']}`.",""]
        for h,report in o["horizons"].items():
            extra=o["validation"]["horizons"][h]
            split=report["split"]
            lines += [f"### Horizon {h}","",f"OOS {split['oos_start']} → {split['oos_market_end']}; {split['oos_n']:,} labels; {split['fit_n']:,} fit / {split['calibration_n']:,} calibration / {split['purged_n']} purged"+(" (first fold)." if walk else "."),"",
                      "| Model | ROC-AUC ↑ | Log-loss ↓ | Brier ↓ | Spearman IC ↑ |",
                      "|---|---:|---:|---:|---:|"]
            for method in ("logistic","xgboost"):
                for suffix,label in (("price_only","A · Price only"),("price_sentiment","B · Price + sentiment")):
                    m=report["metrics"][f"{method}_{suffix}"]
                    lines.append(f"| {method} {label} | {fmt(m['roc_auc'])} | {fmt(m['log_loss'])} | {fmt(m['brier_score'])} | {fmt(m['ic'])} |")
            if "conditional_metrics" in report:
                lines += ["","#### Conditional OOS by social attention","",
                          "| Social regime | Labels | Model | A AUC | B AUC | A Log-loss | B Log-loss | A IC | B IC | Conditional Holm p (log-loss) |",
                          "|---|---:|---|---:|---:|---:|---:|---:|---:|---:|"]
                for label,g in report["conditional_metrics"].items():
                    for method in ("xgboost","logistic"):
                        a=g["metrics"][f"{method}_price_only"] or {}; b=g["metrics"][f"{method}_price_sentiment"] or {}
                        test=extra.get("conditional_paired_tests",{}).get(label,{}).get(method,{})
                        lines.append(f"| {label} | {g['n']} | {method} | {fmt(a.get('roc_auc'))} | {fmt(b.get('roc_auc'))} | {fmt(a.get('log_loss'))} | {fmt(b.get('log_loss'))} | {fmt(a.get('ic'))} | {fmt(b.get('ic'))} | {fmt(test.get('holm_p_value'))} |")
                lines += ["","#### Walk-forward threshold audit","",
                          "| Fold first decision UTC | Fit / Cal / Policy | OOS labels | XGB A Q90 | XGB B Q90 |",
                          "|---|---:|---:|---:|---:|"]
                for f in report["walk_forward"]["folds"]:
                    lines.append(f"| {f['decision_start']} | {f['fit_n']} / {f['calibration_n']} / {f['policy_n']} | {f['oos_n']} | {fmt(f['thresholds']['xgboost_price_only'])} | {fmt(f['thresholds']['xgboost_price_sentiment'])} |")
            lines += ["","| Model pair (B vs A) | Log-loss improvement/day | raw p | Holm p | Net daily return lift (bp) | raw p | Holm p |","|---|---:|---:|---:|---:|---:|---:|"]
            for method,e in extra["paired_tests"].items():
                p=e["predictive_log_loss_improvement"]; r=e["economic_net_daily_return_improvement"]
                lines.append(f"| {method} | {fmt(p['mean_improvement'],6)} | {fmt(p['p_value'])} | {fmt(p['holm_p_value'])} | {fmt(r['mean_improvement']*1e4 if r['mean_improvement'] is not None else None,2)} | {fmt(r['p_value'])} | {fmt(r['holm_p_value'])} |")
            lines += ["","| Strategy | Net return % | Gross same fills % | Cost drag pp | Sharpe (ann.) | Max drawdown % | Win rate % | Trades |",
                      "|---|---:|---:|---:|---:|---:|---:|---:|"]
            for name,b in report["backtest"].items():
                m=b["metrics"]
                lines.append(f"| {name} | {fmt(m['total_return_pct'],2)} | {fmt(m.get('same_fills_gross_return_pct'),2)} | {fmt(m.get('cost_drag_pct_points'),2)} | {fmt(m['annualized_sharpe'],2)} | {fmt(m['max_drawdown_pct'],2)} | {fmt(m['win_rate_pct'],2)} | {m['total_trades']} |")
            r=extra["regime_breakdown"]
            lines += ["",f"Training median weekly volatility: {r['training_median_weekly_volatility']:.2%} ({r['training_week_count']} weeks).","",
                      "| Prior-week regime | OOS labels | A AUC | B AUC | A log-loss | B log-loss | Days | B net % | A matched net % | Buy & hold net % |",
                      "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
            for label,g in r["regimes"].items():
                a=g["metrics"]["xgboost_price_only"] or {}; b=g["metrics"]["xgboost_price_sentiment"] or {}
                t=g["backtest"]
                lines.append(f"| {label} | {g['n_oos_predictions']} | {fmt(a.get('roc_auc'))} | {fmt(b.get('roc_auc'))} | {fmt(a.get('log_loss'))} | {fmt(b.get('log_loss'))} | {t['xgboost_full']['days']} | {fmt(t['xgboost_full']['compounded_return_pct'],2)} | {fmt(t['xgboost_baseline_matched_gate']['compounded_return_pct'],2)} | {fmt(t['buy_hold']['compounded_return_pct'],2)} |")
            lines += [""]
    first=next(iter(outputs.values()))
    if first.get("fresh_holdout"):
        lines += ["","**Fresh holdout:** "+first["fresh_holdout"]["start"]+" to "+first["fresh_holdout"]["end"]+". Locked protocol; earlier archive used only as available training history.",""]
    exact_end=first["validation"]["dataset"]["market_end"]
    model_revision=first["source_manifest"]["classifier"]["revision"]
    replay_flag=(f" --fresh-holdout --holdout-start {first['fresh_holdout']['start']} --output-dir data/fresh-reproduction" if fresh else "")
    lines += ["## Reproduce this frozen study","", 
              "```bash",
              f"python run_real_validation.py --dataset {source['dataset']} --revision {source['revision']} --months {source.get('requested_months',6)} --end {exact_end} --model-revision {model_revision}{replay_flag}",
              "```","", "## Interpretation",""]
    for asset,o in outputs.items():
        r=o["horizons"]["1h"]; e=o["validation"]["horizons"]["1h"]["paired_tests"]["xgboost"]
        p=e["predictive_log_loss_improvement"]; a=e["economic_net_daily_return_improvement"]
        evidence=(p["holm_p_value"] is not None and p["holm_p_value"]<.05 and p["mean_improvement"]>0
                  and a["holm_p_value"] is not None and a["holm_p_value"]<.05 and a["mean_improvement"]>0
                  and r["evidence"]["net_return_delta_vs_matched_gate_pct_points"]>0)
        lines += [f"- **{asset}, primary 1h XGBoost:** " + ("positive predictive and economic evidence in this retrospective run; replicate on new data before deployment." if evidence else "no joint statistical evidence of incremental predictive and economic alpha in this run."),
                  f"  AUC change {fmt(r['evidence']['auc_delta'])}; net return lift vs matched-gate baseline {fmt(r['evidence']['net_return_delta_vs_matched_gate_pct_points'],2)} pp, vs buy & hold {fmt(r['evidence']['net_return_delta_vs_buy_hold_pct_points'],2)} pp."]
    lines += ["","Data source licence and provider terms apply; no identifiable raw posts are redistributed. Forecasts are historical as-of predictions. Run a fresh frozen holdout before iterative tuning."]
    return "\n".join(lines)+"\n"


def obtain_features(asset, raw, start, end, source, predictor, model_info, batch_size, *, allow_sparse=False):
    clean,stats=nlp.filter_spam(raw)
    if clean.empty:
        raise ValueError(f"{asset}: no usable posts")
    prices,price_source=nlp.fetch_prices(asset,start,end)
    expected=pd.date_range(start+nlp.HOUR,end,freq="h")
    if not pd.DatetimeIndex(prices.price_close_at).equals(expected):
        raise ValueError(f"{asset}: Binance returned missing/irregular hourly candles; refuse incomplete price backtest")
    LOG.info("%s: scoring %s cleaned posts against %s complete candles",asset,len(clean),len(prices))
    scored,info=nlp.compute_sentiment(clean,asset,batch_size=batch_size,revision=model_info["revision"],predictor=predictor)
    classifier={**model_info,"point_in_time_weighted_posts":info["point_in_time_weighted_posts"]}
    frame=nlp.build_features(scored,prices,start,end)
    frame.insert(0,"asset",asset); frame["post_data_kind"]="huggingface"
    stats=coverage(raw,clean,frame,start,end,stats,allow_sparse=allow_sparse)
    manifest={"asset":asset,"start":quant.iso(start),"end":quant.iso(end),"posts":source,"prices":price_source,
              "classifier":classifier,"filter":stats,"research_only":True,
              "availability_limit":"Archived source coverage and collection/first availability are imperfect; no present-day engagement used."}
    return frame,manifest,stats


PINNED_CLASSIFIER="9e37c910fe87727cb842a9ac55c6388256fe0f15"


def fresh_plan(args,root):
    """Reserve a frozen protocol before fetching or scoring new outcomes."""
    if not args.fresh_holdout:
        if args.holdout_start: raise ValueError("--holdout-start requires --fresh-holdout")
        return None
    if not args.holdout_start or not args.end or not args.revision:
        raise ValueError("Fresh holdout requires explicit --holdout-start, --end, and pinned --revision")
    if not re.fullmatch(r"[0-9a-f]{40}",args.revision): raise ValueError("Fresh holdout needs a pinned 40-character dataset commit SHA")
    start,end=nlp.utc(args.holdout_start),nlp.utc(args.end)
    if start<=quant.FROZEN_ARCHIVE_END or start!=start.floor("h") or end!=end.floor("h") or end-start<pd.Timedelta(days=14):
        raise ValueError("Fresh holdout must begin strictly after 2026-10-21T16:00Z and span at least 14 days")
    if end>pd.Timestamp.now(tz="UTC").floor("h"):
        raise ValueError("Fresh holdout end must be in the past")
    if args.model_revision not in (None,PINNED_CLASSIFIER):
        raise ValueError("Fresh holdout uses the fixed archived CryptoBERT revision")
    args.model_revision=PINNED_CLASSIFIER
    if root.resolve()==Path("data").resolve():
        raise ValueError("Use a separate --output-dir for fresh holdout; do not overwrite inspected results")
    root.mkdir(parents=True,exist_ok=True)
    lock=root/"FRESH_HOLDOUT_LOCK.json"
    plan={"status":"reserved","protocol":"locked_expanding_walk_forward_v1","dataset":args.dataset,"revision":args.revision,
          "config":args.config,"months":args.months,"model_revision":args.model_revision,"start":quant.iso(start),"end":quant.iso(end),
          "device":getattr(args,"device","auto"),"batch_size":getattr(args,"batch_size",32),"threads":getattr(args,"threads",4),
          "code_sha256":{f:hashlib.sha256(Path(__file__).with_name(f).read_bytes()).hexdigest()
                         for f in ("backtest_engine.py","nlp_pipeline.py","run_real_validation.py")},
          "initial_training_days":90,"refit_days":14,"entry_quantile":.9,"exit_quantile":.75,
          "min_hold_by_horizon":{"1h":1,"4h":4},"active_min_posts":3,"cost_per_side":.0015,
          "feature_contract":"fixed_causal_decay_4h"}
    if lock.exists():
        old=json.loads(lock.read_text())
        if old!=plan: raise ValueError("Fresh-holdout lock already exists or parameters/code changed; refuse re-tuning")
    else:
        with lock.open("x") as f: json.dump(plan,f,indent=2)
    if any((root/f"pulse_real_{a}.json").exists() for a in ASSETS):
        raise ValueError("Fresh holdout already evaluated (or partially written); do not re-use as fresh")
    return plan


def validate_fresh_coverage(posts,start,end,source,plan):
    cutoff=nlp.utc(plan["start"]); requested_end=nlp.utc(plan["end"])
    if start+pd.Timedelta(days=90)>cutoff:
        raise ValueError("Fresh cohort lacks 90 days of pre-holdout data")
    if nlp.utc(source["archive_latest_available"])<requested_end-nlp.HOUR:
        raise ValueError("Archive does not extend to the locked fresh holdout end; obtain a new timestamped dataset")
    for asset,data in posts.items():
        new=data.loc[data.available_at.ge(cutoff)&data.available_at.lt(requested_end)]
        if new.empty or new.available_at.max()<requested_end-pd.Timedelta(days=14):
            raise ValueError(f"{asset}: no suitable fresh post coverage")
    return requested_end


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dataset",default=DEFAULT_DATASET)
    p.add_argument("--revision")
    p.add_argument("--config")
    p.add_argument("--months",type=int,choices=(3,4,5,6),default=6)
    p.add_argument("--end",help="Optional UTC hourly boundary (exclusive); default latest observed archive hour")
    p.add_argument("--model-revision")
    p.add_argument("--device",choices=("auto","cpu","cuda","mps"),default="auto")
    p.add_argument("--batch-size",type=int,default=32)
    p.add_argument("--threads",type=int,default=4,help="CPU Torch intra-op threads")
    p.add_argument("--output-dir",type=Path,default=Path("data"))
    p.add_argument("--report",type=Path,default=Path("VALIDATION_REPORT.md"))
    p.add_argument("--fresh-holdout",action="store_true",help="Lock protocol and evaluate only a new date window once")
    p.add_argument("--holdout-start",help="Explicit UTC OOS start after prior archive; requires --fresh-holdout")
    p.add_argument("--reuse-features",action="store_true",help="Explicitly reuse both frozen real feature Parquets; rerun only validation/report")
    args=p.parse_args(argv)
    if args.batch_size<1 or args.threads<1:
        p.error("batch-size and threads must be positive")
    logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(message)s")
    root=args.output_dir; root.mkdir(parents=True,exist_ok=True)
    plan=fresh_plan(args,root)
    holdout_start=plan["start"] if plan else None
    outputs={}
    if args.reuse_features:
        source=None
        cohort=None
        for asset in ASSETS:
            path=root/f"processed_features_{asset}.parquet"
            manifest=json.loads(path.with_suffix(".json").read_text())
            frame=quant.load_features(path,asset)
            meta=manifest["posts"]
            if (manifest["asset"]!=asset or meta["kind"]!="huggingface" or meta["dataset"]!=args.dataset
                or (args.revision and meta["revision"]!=args.revision)
                or meta["requested_months"]!=args.months
                or (args.model_revision and manifest["classifier"]["revision"]!=args.model_revision)
                or manifest["classifier"]["model"]!=nlp.ASSETS[asset][1]
                or not frame.post_data_kind.eq("huggingface").all() or not frame.price_full_hour.all()
                or frame.index[0]!=nlp.utc(manifest["start"])+nlp.HOUR or frame.index[-1]!=nlp.utc(manifest["end"])
                or (args.end and nlp.utc(args.end)!=frame.index[-1])):
                raise ValueError(f"{asset}: cached cohort/provenance differs; run without --reuse-features")
            current=(meta,manifest["start"],manifest["end"],manifest["classifier"]["revision"])
            if cohort is not None and current!=cohort:
                raise ValueError("Cached BTC/ETH cohorts do not match")
            cohort,source=current,meta
            if plan and (frame.index[-1]!=nlp.utc(plan["end"]) or frame.index[0]+pd.Timedelta(days=90)>nlp.utc(plan["start"])
                         or not frame.loc[frame.index>=nlp.utc(plan["start"]),"post_volume"].gt(0).any()):
                raise ValueError("Cached data does not cover the locked fresh window")
            outputs[asset]=assess(frame,quant.run(path,asset,mode="walk_forward",holdout_start=holdout_start),manifest["filter"])
            LOG.info("%s: reused frozen features and reran OOS validation",asset)
    else:
        import torch
        torch.set_num_threads(args.threads)
        posts,start,end,source=fetch_real_dataset(args.dataset,args.revision,args.months,args.end,args.config)
        if plan: end=validate_fresh_coverage(posts,start,end,source,plan)
        predictor,model_info=nlp.load_sentiment_predictor("BTC",args.device,args.model_revision)
        for asset in ASSETS:
            frame,manifest,stats=obtain_features(asset,posts[asset],start,end,source,predictor,model_info,args.batch_size)
            path=root/f"processed_features_{asset}.parquet"
            tmp=path.with_suffix(".parquet.tmp"); frame.to_parquet(tmp,index=False); os.replace(tmp,path)
            quant.write_json(manifest,path.with_suffix(".json"))
            output=quant.run(path,asset,mode="walk_forward",holdout_start=holdout_start)
            outputs[asset]=assess(frame.set_index("timestamp"),output,stats)
            LOG.info("%s: strict 1h and 4h OOS evaluation complete",asset)
    # Correct the pre-declared family across both assets and horizons separately for each outcome.
    for outcome in ("predictive_log_loss_improvement","economic_net_daily_return_improvement"):
        holm_adjust([entry[outcome] for o in outputs.values() for h in o["validation"]["horizons"].values() for entry in h["paired_tests"].values()])
    conditional_tests=[t for o in outputs.values() for h in o["validation"]["horizons"].values()
                       for g in h.get("conditional_paired_tests",{}).values() for t in g.values()]
    if conditional_tests:
        holm_adjust(conditional_tests)
    validator=Draft202012Validator(json.loads(Path(__file__).with_name("pulse_output.schema.json").read_text()),format_checker=FormatChecker())
    for asset,output in outputs.items():
        validator.validate(output)
        # Both names are byte-equivalent; canonical name is expected by FastAPI.
        quant.write_json(output,root/f"pulse_real_{asset}.json")
        quant.write_json(output,root/f"pulse_output_{asset}.json")
    if plan and args.report==Path("VALIDATION_REPORT.md"): args.report=root/"VALIDATION_REPORT.md"
    args.report.parent.mkdir(parents=True,exist_ok=True)
    tmp=args.report.with_suffix(".md.tmp"); tmp.write_text(render_report(outputs,source),encoding="utf-8"); os.replace(tmp,args.report)
    if plan: quant.write_json({**plan,"status":"completed","report":args.report.name},root/"FRESH_HOLDOUT_LOCK.json")
    LOG.info("Complete: %s and %s/pulse_real_{BTC,ETH}.json",args.report,root)
    return 0


if __name__=="__main__":
    raise SystemExit(main())
