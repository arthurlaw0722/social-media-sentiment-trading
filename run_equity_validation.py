"""Real NVDA/TSLA archive study; XNYS regular bars and 5 bps all-in each side."""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import os
from pathlib import Path

import numpy as np
import pandas as pd
from jsonschema import Draft202012Validator,FormatChecker

import nlp_pipeline as nlp
import backtest_engine as quant
import run_real_validation as common

LOG=logging.getLogger(__name__)
ASSETS=("NVDA","TSLA")
DATASET="StephanAkkerman/financial-tweets-stocks"
FINBERT_REVISION="0bc2ac10dda6929bcb1f77ccc43c7ec5c424f031"


def fetch_equity_posts(dataset=DATASET,revision=None,months=6,end=None,archive=None,assets=ASSETS):
    from datasets import Dataset,load_dataset
    from huggingface_hub import HfApi,hf_hub_download
    if not 4<=months<=6:
        raise ValueError("Need 4–6 months for 90-day initial training and OOS")
    sha=revision or HfApi().dataset_info(dataset).sha
    if archive and not revision:
        raise ValueError("Local archive requires pinned dataset revision")
    digest=None
    if dataset==DATASET or archive:
        local=Path(archive) if archive else Path(hf_hub_download(dataset,"data/train.parquet",repo_type="dataset",revision=sha))
        with local.open("rb") as f: digest=hashlib.file_digest(f,"sha256").hexdigest()
        import pyarrow.parquet as pq
        needed=set(common.TIMESTAMP_ALIASES+common.TEXT_ALIASES+("tickers","tickers_mentioned","symbols","ticker","symbol","asset",
                    "first_posted_at","first_available_at","edited_at","metadata_asof","tweet_type",*nlp.METADATA))
        columns=[c for c in pq.ParquetFile(local).schema_arrow.names if c in needed]
        stream=Dataset.from_parquet(str(local),columns=columns).to_iterable_dataset()
    else:
        stream=load_dataset(dataset,split="train",streaming=True,revision=sha)
    raw,scan=common.extract_posts(stream,pd.Timestamp.now(tz="UTC").floor("h"),assets=assets)
    posts,start,end=common.select_window(raw,months,end)
    offset=pd.Timedelta(minutes=30)
    first=min(p.available_at.min() for p in posts.values())
    last=max(p.available_at.max() for p in posts.values())
    start=(first-offset).floor("h")+offset
    end=(last-offset).floor("h")+offset+nlp.HOUR
    if end>pd.Timestamp.now(tz="UTC"): raise ValueError("Last equity bucket incomplete")
    for frame in posts.values():
        boundary=(frame.available_at-offset).dt.floor("h")+offset+nlp.HOUR
        frame.loc[~(frame.metadata_asof.notna() & frame.metadata_asof.lt(boundary)),list(nlp.METADATA)]=np.nan
    LOG.info("Real post coverage %s to %s: %s",start,end,{a:len(p) for a,p in posts.items()})
    return posts,start,end,{"kind":"huggingface","dataset":dataset,"revision":sha,"archive_sha256":digest,"requested_months":months,**scan}


def expected_bars(start,end):
    """Actual exchange-local session opens and close-capped source endpoints."""
    import exchange_calendars as xcals
    calendar=xcals.get_calendar("XNYS")
    first=pd.Timestamp(start.tz_convert("America/New_York").date())
    last=pd.Timestamp(end.tz_convert("America/New_York").date())
    sessions=calendar.sessions_in_range(first,last)
    pairs=[]
    for session in sessions:
        a,b=calendar.session_open(session),calendar.session_close(session)
        t=a
        while t<b:
            c=min(t+nlp.HOUR,b)
            if t>=start and c<=end: pairs.append((t,c))
            t+=nlp.HOUR
    return pairs


def validate_bars(prices,start,end):
    expected=expected_bars(start,end)
    got=list(zip(prices.price_open_at,prices.price_close_at))
    if got!=expected:
        missing=set(expected)-set(got);unexpected=set(got)-set(expected)
        raise ValueError(f"Yahoo regular-session coverage mismatch: {len(missing)} absent, {len(unexpected)} unexpected bars; no interpolation")
    return len(expected)


def audit_corporate_actions(asset,start,end):
    """Reject split-affected unadjusted prices; record dividends without claiming total return."""
    import yfinance as yf
    first=pd.Timestamp(start.tz_convert("America/New_York").date())
    last=pd.Timestamp(end.tz_convert("America/New_York").date())+pd.Timedelta(days=1)
    daily=nlp.retry(lambda:yf.Ticker(asset).history(start=first.strftime("%Y-%m-%d"),
        end=last.strftime("%Y-%m-%d"),interval="1d",actions=True,auto_adjust=False,raise_errors=True))
    if daily.empty or not {"Stock Splits","Dividends"}.issubset(daily):
        raise ValueError("Cannot audit corporate actions")
    if daily["Stock Splits"].ne(0).any():
        raise ValueError(f"{asset}: stock split inside raw-price cohort; use a separately audited adjusted price study")
    dividends=[{"date":str(t.date()),"cash_per_share":float(v)} for t,v in daily.Dividends.items() if v!=0]
    return {"provider":"Yahoo Finance daily actions","splits":0,"dividends":dividends,"price_returns_exclude_dividends":True}


def equity_coverage(raw,clean,frame,start,end,stats,prices):
    src=len(prices)
    observed=frame.sentiment_observed
    priced=frame.has_price
    # Closure means source timestamps outside schedule, not merely a missing
    # price on an hourly bucket. Classify each post on exact XNYS session clock.
    import exchange_calendars as xcals
    c=xcals.get_calendar("XNYS")
    times=clean.available_at
    local=times.dt.tz_convert("America/New_York")
    closed=np.ones(len(clean),dtype=bool)
    for date in local.dt.date.unique():
        d=pd.Timestamp(date)
        if c.is_session(d):
            is_regular=times.ge(c.session_open(d))&times.lt(c.session_close(d))
            closed &= ~is_regular.to_numpy()
    return {**stats,"market_start":quant.iso(start),"market_end":quant.iso(end),
            "first_post_available":quant.iso(raw.available_at.min()),"last_post_available":quant.iso(raw.available_at.max()),
            "clean_posts":len(clean),"hourly_buckets":len(frame),"native_regular_bars":src,
            "priced_decision_buckets":int(priced.sum()),"closed_or_no_quote_buckets":int((~priced).sum()),
            "observed_sentiment_buckets":int(observed.sum()),"observed_sentiment_fraction":float(observed.mean()),
            "priced_sentiment_buckets":int((priced&observed).sum()),
            "posts_during_market_closure":int(closed.sum()),
            "price_full_hour_buckets":int(frame.price_full_hour.sum())}


def equity_daily(strategy):
    curve=strategy["equity_curve"]
    marks=pd.Series([r["equity"] for r in curve],index=pd.to_datetime([r["timestamp"] for r in curve],utc=True))
    days=marks.tz_convert("America/New_York").groupby(lambda t:t.date()).last()
    ret=days.pct_change();ret.iloc[0]=days.iloc[0]-1
    return ret


def assess(output,stats):
    result={"dataset":stats,"horizons":{}}
    for h,v in output["horizons"].items():
        p=pd.DataFrame(v["oos_predictions"])
        dates=pd.to_datetime(p.timestamp,utc=True).dt.tz_convert("America/New_York").dt.date
        tests={}
        for model in ("logistic","xgboost"):
            y=p.target.to_numpy()
            diff=common.logloss_per_row(y,p[f"{model}_price_only"])-common.logloss_per_row(y,p[f"{model}_price_sentiment"])
            loss=pd.Series(diff,index=dates).groupby(level=0).mean()
            full=equity_daily(v["backtest"][f"{model}_full"])
            base=equity_daily(v["backtest"][f"{model}_baseline_matched_gate"])
            if not full.index.equals(base.index):raise ValueError("Mismatched exchange trading days")
            tests[model]={"predictive_log_loss_improvement":common.block_test(loss,block=5),
                          "economic_net_daily_return_improvement":common.block_test(full-base,block=5)}
        result["horizons"][h]={"paired_tests":tests,
            "conditional_paired_tests":{label:{model:common.conditional_loss_test(p,model,active) for model in ("logistic","xgboost")}
                               for label,active in (("active",True),("silent",False))}}
    output["validation"]=result
    return output


def report(outputs,source):
    lines=["# NVDA & TSLA | Real US equity walk-forward validation","",
           f"Archive: [{source['dataset']}](https://huggingface.co/datasets/{source['dataset']}) · commit `{source['revision']}`.",
           f"NLP: ProsusAI/finbert, frozen revision `{FINBERT_REVISION}`. Genuine Yahoo Finance hourly regular-session bars, XNYS calendar.","",
           "## Predeclared study design","",
           "Initial 90 calendar days; expanding refits every 14 days; independent purged 70/15/15 fit/calibration/policy partitions. Use exact source-close elapsed 1h/4h labels, never bridge overnight gaps as one-hour returns. Use an hourly grid anchored at UTC :30 (NYSE local-hour bar closes), preserving the six native full bars separately. The final 30-minute stub closes at session end and is assigned to its next :30 decision; its actual quote timestamp is retained. It never creates a one-hour label. No prices filled during closures. Equity calibration/policy minimum is 12 labelled observations rather than 20 because exact 4h labels are limited to two per normal session; both calibration classes still required.","",
           "FinBERT plus fixed equity slang: earnings beat +0.80, guidance cut −0.85, price target raised +0.70, short squeeze +0.65. Raw social buckets retained 24/7. At the next true regular hourly close, consume all completed hourly post buckets since the previous true regular hourly close (the close-capped stub does not consume post-close information), apply 4h half-life to score numerator and retain undamped weight denominator so old information fades toward zero. Full model adds session-decayed sentiment and accumulated count. Active = ≥3 clean posts in latest rolling 3h (all UTC hours).","",
           "Strategies: model-specific Q90 entry / Q75 or silent exit, minimum 1h/4h regular traded duration (terminal liquidation excepted), next eligible observed close. Ignore stale previous-session orders; carry existing positions through closure until a fresh eligible priced signal. 5 bps all-in per side (2.5 bps commission, 2.5 bps slippage), annualized Sharpe sqrt(252) using NY session-date equity changes. Cost assumptions are research parameters, not broker quotes.","",
           "Both model variants share OOS labels. Five-session-day paired block tests on daily mean log-loss improvement and incremental net return, Holm family across both assets/horizons/model types; conditional test uses calendar-day blocks and separate Holm family. Sparse regimes may be untestable. These are historical associations, not evidence of guaranteed alpha.","",
           "Price returns exclude cash dividends; verify splits/corporate actions independently. Yahoo data and archive coverage are limited; archive accounts are not representative of all social discussion. No raw posts or exact market quotes redistributed. FinBERT weights are non-commercial research licensed; no commercial deployment claimed.",""]
    f=common.fmt
    for a,o in outputs.items():
        s=o["validation"]["dataset"]
        lines += [f"## {a}","",f"- UTC interval {s['market_start']} → {s['market_end']}; {s['native_regular_bars']} verified native regular bars, {s['priced_decision_buckets']} priced hourly decision buckets; {s['closed_or_no_quote_buckets']} unpriced grid hours.",
                  f"- Corporate actions: no splits; cash dividend events {len(o['source_manifest']['prices']['corporate_actions']['dividends'])}, excluded from modeled price returns.",
                  f"- Raw posts {s['total_raw_posts']}, filtered {s['filtered_count']}, retained {s['clean_posts']}; {s['posts_during_market_closure']} closure posts. Social coverage: {s['observed_sentiment_fraction']:.1%} of all clock hours; {s['priced_sentiment_buckets']} price buckets have same-hour posts.",""]
        for h,v in o["horizons"].items():
            sp=v["split"]; tests=o["validation"]["horizons"][h]
            lines += [f"### Horizon {h}","",f"{len(v['walk_forward']['folds'])} folds; OOS {sp['oos_start']} → {sp['oos_market_end']}; {sp['oos_n']} eligible exact-duration labels.","",
                      "| Model | Regime | n | A AUC | B AUC | A IC | B IC | A log-loss | B log-loss | Conditional Holm p |",
                      "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
            for regime,g in v["conditional_metrics"].items():
                for name in ("xgboost","logistic"):
                    x=g["metrics"][name+"_price_only"] or {};y=g["metrics"][name+"_price_sentiment"] or {}
                    p=tests["conditional_paired_tests"].get(regime,{}).get(name,{})
                    lines.append(f"| {name} | {regime} | {g['n']} | {f(x.get('roc_auc'))} | {f(y.get('roc_auc'))} | {f(x.get('ic'))} | {f(y.get('ic'))} | {f(x.get('log_loss'))} | {f(y.get('log_loss'))} | {f(p.get('holm_p_value'))} |")
            lines += ["","| Strategy | Net % | Gross same fills % | Sharpe (252) | Max DD % | Win % | Trades |","|---|---:|---:|---:|---:|---:|---:|"]
            for k,vv in v["backtest"].items():
                m=vv["metrics"]
                lines.append(f"| {k} | {f(m['total_return_pct'],2)} | {f(m['same_fills_gross_return_pct'],2)} | {f(m['annualized_sharpe'],2)} | {f(m['max_drawdown_pct'],2)} | {f(m['win_rate_pct'],2)} | {m['total_trades']} |")
            lines += ["","| Model | Predictive paired Holm p | Economic paired Holm p |","|---|---:|---:|"]
            for model,t in tests["paired_tests"].items():
                lines.append(f"| {model} | {f(t['predictive_log_loss_improvement']['holm_p_value'])} | {f(t['economic_net_daily_return_improvement']['holm_p_value'])} |")
            lines+=[""]
    lines += ["## Interpretation",""]
    for a,o in outputs.items():
        for horizon,v in o["horizons"].items():
            g=v["conditional_metrics"]["active"]; aa=g["metrics"]["xgboost_price_only"] or {}; bb=g["metrics"]["xgboost_price_sentiment"] or {}
            strategy=v["backtest"]["xgboost_full"]["metrics"]
            lines.append(f"- {a} {horizon}: active n={g['n']}, A/B AUC {f(aa.get('roc_auc'))} / {f(bb.get('roc_auc'))}; full-model net {f(strategy['total_return_pct'],2)}%, {strategy['total_trades']} trades. Small active cohorts and multiplicity limit inference.")
    lines += ["","Independent later evaluation is needed before any claim of tradable alpha. Do not adjust thresholds on these outcomes."]
    return "\n".join(lines)+"\n"


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--dataset",default=DATASET);p.add_argument("--revision")
    p.add_argument("--archive-parquet",type=Path,help="Explicit pre-downloaded pinned HF archive")
    p.add_argument("--months",type=int,choices=(4,5,6),default=6);p.add_argument("--end")
    p.add_argument("--device",choices=("auto","cpu","cuda","mps"),default="auto")
    p.add_argument("--batch-size",type=int,default=32);p.add_argument("--threads",type=int,default=6)
    p.add_argument("--output-dir",type=Path,default=Path("data"))
    p.add_argument("--report",type=Path,default=Path("EQUITY_VALIDATION_REPORT.md"))
    p.add_argument("--reuse-features",action="store_true")
    args=p.parse_args(argv)
    logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(message)s")
    root=args.output_dir;root.mkdir(parents=True,exist_ok=True)
    outputs={}
    if args.reuse_features:
        cohort=None
        for a in ASSETS:
            path=root/f"processed_features_{a}.parquet";m=json.loads(path.with_suffix(".json").read_text())
            if m["classifier"]["revision"]!=FINBERT_REVISION or m["asset"]!=a or m["posts"]["kind"]!="huggingface":
                raise ValueError("Cached equity feature provenance mismatch")
            source=m["posts"]
            if source["dataset"]!=args.dataset or (args.revision and source["revision"]!=args.revision) or source["requested_months"]!=args.months:
                raise ValueError("Cached source does not match requested dataset cohort")
            f=quant.load_features(path,a)
            if not f.equity_session_mode.all() or not f.post_data_kind.eq("huggingface").all() or f.index[0]!=nlp.utc(m["start"])+nlp.HOUR or f.index[-1]!=nlp.utc(m["end"]):
                raise ValueError("Cached native decision grid/provenance mismatch")
            if int(f.price_bar_count.sum())!=len(expected_bars(nlp.utc(m["start"]),nlp.utc(m["end"]))) or "corporate_actions" not in m["prices"]:
                raise ValueError("Cached price audit missing or mismatched")
            key=(source,m["start"],m["end"])
            if cohort is not None and cohort!=key:raise ValueError("Equity cohorts do not match")
            cohort=key
            outputs[a]=assess(quant.run(path,a),m["filter"])
    else:
        import torch
        torch.set_num_threads(args.threads)
        posts,start,end,source=fetch_equity_posts(args.dataset,args.revision,args.months,args.end,args.archive_parquet)
        # Fail on unavailable/gappy market data before expensive transformer inference.
        quotes={}
        for a in ASSETS:
            bars,price_source=nlp.fetch_prices(a,start,end,equity_interval="1h")
            validate_bars(bars,start,end)
            price_source["corporate_actions"]=audit_corporate_actions(a,start,end)
            quotes[a]=(bars,price_source)
            LOG.info("%s verified %d XNYS native bars",a,len(bars))
        predictor,info=nlp.load_sentiment_predictor("NVDA",args.device,FINBERT_REVISION)
        for a in ASSETS:
            bars,price_source=quotes[a]
            clean,stats=nlp.filter_spam(posts[a])
            if clean.empty:raise ValueError(f"{a}: no usable posts")
            # Dynamic padding by text length avoids padding every batch to the
            # longest text. Ordering is irrelevant to independent classifier scores.
            clean=clean.assign(_length=clean.text.str.len()).sort_values("_length").drop(columns="_length").reset_index(drop=True)
            done=0
            def progress(texts):
                nonlocal done
                value=predictor(texts);done+=len(texts)
                if done//256 != (done-len(texts))//256 or done==len(clean): LOG.info("%s FinBERT %d/%d",a,done,len(clean))
                return value
            scored,meta=nlp.compute_sentiment(clean,a,args.batch_size,revision=FINBERT_REVISION,predictor=progress)
            frame=nlp.build_features(scored,bars,start,end,equity_native_grid=True)
            frame.insert(0,"asset",a);frame["post_data_kind"]="huggingface";frame["equity_session_mode"]=True
            stats=equity_coverage(posts[a],clean,frame,start,end,stats,bars)
            path=root/f"processed_features_{a}.parquet";tmp=path.with_suffix(".parquet.tmp")
            frame.to_parquet(tmp,index=False);os.replace(tmp,path)
            manifest={"asset":a,"start":quant.iso(start),"end":quant.iso(end),"posts":source,"prices":price_source,
                      "classifier":{**info,"point_in_time_weighted_posts":meta["point_in_time_weighted_posts"]},
                      "filter":stats,"research_only":True,"availability_limit":"Archive availability is imperfect; no future engagement used."}
            quant.write_json(manifest,path.with_suffix(".json"))
            outputs[a]=assess(quant.run(path,a),stats)
            LOG.info("%s equity walk-forward complete",a)
    for metric in ("predictive_log_loss_improvement","economic_net_daily_return_improvement"):
        common.holm_adjust([t[metric] for o in outputs.values() for h in o["validation"]["horizons"].values() for t in h["paired_tests"].values()])
    common.holm_adjust([t for o in outputs.values() for h in o["validation"]["horizons"].values() for g in h["conditional_paired_tests"].values() for t in g.values()])
    validator=Draft202012Validator(json.loads(Path(__file__).with_name("pulse_output.schema.json").read_text()),format_checker=FormatChecker())
    for a,o in outputs.items():
        validator.validate(o)
        quant.write_json(o,root/f"pulse_real_{a}.json");quant.write_json(o,root/f"pulse_output_{a}.json")
    args.report.parent.mkdir(parents=True,exist_ok=True)
    tmp=args.report.with_suffix(".md.tmp");tmp.write_text(report(outputs,source));os.replace(tmp,args.report)
    LOG.info("Completed real equity report")
    return 0


if __name__=="__main__":raise SystemExit(main())
