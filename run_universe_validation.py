"""Batch real-market research across the ten-asset registry.

Pinned historical cohorts, frozen model revisions, no synthetic fallbacks.
Independent failures are recorded in UNIVERSE_VALIDATION_REPORT.md; successful
assets are published atomically per file. Run with --assets all or a subset.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import logging
import os
import tempfile
from pathlib import Path

import pandas as pd
import numpy as np
from jsonschema import Draft202012Validator, FormatChecker
import nlp_pipeline as nlp
import backtest_engine as quant
import run_real_validation as crypto
import run_equity_validation as equity

LOG = logging.getLogger(__name__)
CRYPTO_REVISION = "c4b17a94a667af3da1c9ed5144f998e3a4f29966"
EQUITY_REVISION = "55d170abb5a0103dfcdf528ac0d156b9050b6cdc"
END = "2026-10-21T16:00:00Z"
ARCHIVE_DIGESTS = {CRYPTO_REVISION:"81b2f7563a44c1a103e9468a83d52319dfeae0fc616422b4a4df90d8d684b960",
                   EQUITY_REVISION:"57be96603582060c4ccb13c3ceecf4cfa9ac955907c4ebdb10c2149992b7c81d"}
SCHEMA = Path(__file__).with_name("pulse_output.schema.json")


def load_archive(assets, archive=None):
    """Read only timestamp/text and point-in-time metadata. One scan per market."""
    from huggingface_hub import hf_hub_download
    import pyarrow.parquet as pq
    first = assets[0]
    dataset = nlp.ASSETS[first][2]
    revision = CRYPTO_REVISION if first in nlp.CRYPTO_ASSETS else EQUITY_REVISION
    local = Path(archive or hf_hub_download(dataset,"data/train.parquet",revision=revision,repo_type="dataset"))
    with local.open("rb") as handle:
        digest = hashlib.file_digest(handle,"sha256").hexdigest()
    if digest != ARCHIVE_DIGESTS[revision]:
        raise ValueError("Archive bytes do not match the pinned HF revision")
    needed=set(crypto.TIMESTAMP_ALIASES+crypto.TEXT_ALIASES+
       ("tickers","tickers_mentioned","symbols","ticker","symbol","asset","first_posted_at",
        "first_available_at","edited_at","metadata_asof","tweet_type",*nlp.METADATA))
    parquet=pq.ParquetFile(local)
    columns=[c for c in parquet.schema_arrow.names if c in needed]
    def stream():
        for batch in parquet.iter_batches(columns=columns,batch_size=4096):
            yield from batch.to_pylist()
    raw,scan=crypto.extract_posts(stream(),pd.Timestamp.now(tz="UTC").floor("h"),assets,allow_missing=True)
    return raw,{"kind":"huggingface","dataset":dataset,"revision":revision,"archive_sha256":digest,**scan}


def select_asset(raw, asset, end, months, start=None):
    """Use exact observed dates within a fixed requested window; no padding with prices."""
    end=nlp.utc(end)
    start=nlp.utc(start) if start else end-pd.DateOffset(months=months)
    if start>=end or end>pd.Timestamp.now(tz="UTC").floor("h"): raise ValueError("Invalid historical window")
    if raw.empty: raise ValueError("No timestamped archive posts")
    subset=raw.loc[raw.available_at.ge(start)&raw.available_at.lt(end)]
    if subset.empty: raise ValueError("No posts inside the requested study window")
    native=asset in nlp.EQUITY_ASSETS
    offset=pd.Timedelta(minutes=30 if native else 0)
    lower=(subset.available_at.min()-offset).floor("h")+offset
    upper=(subset.available_at.max()-offset).floor("h")+offset+nlp.HOUR
    if (upper-lower).days<95: raise ValueError("Insufficient multi-month history for 90-day initial fit")
    posts=nlp.normalise_posts(subset,asset,lower,upper)
    if native:
        boundary=(posts.available_at-offset).dt.floor("h")+offset+nlp.HOUR
        posts.loc[~(posts.metadata_asof.notna()&posts.metadata_asof.lt(boundary)),list(nlp.METADATA)]=np.nan
    return posts,lower,upper


def equity_features(asset, posts, start, end, source, predictor, info, batch_size):
    bars,price_source=nlp.fetch_prices(asset,start,end,"1h")
    equity.validate_bars(bars,start,end)
    price_source["corporate_actions"]=equity.audit_corporate_actions(asset,start,end)
    clean,stats=nlp.filter_spam(posts)
    if clean.empty: raise ValueError("No usable equity posts")
    clean=clean.assign(_length=clean.text.str.len()).sort_values("_length").drop(columns="_length").reset_index(drop=True)
    scored,meta=nlp.compute_sentiment(clean,asset,batch_size,revision=equity.FINBERT_REVISION,predictor=predictor)
    frame=nlp.build_features(scored,bars,start,end,equity_native_grid=True)
    frame.insert(0,"asset",asset);frame["post_data_kind"]="huggingface";frame["equity_session_mode"]=True
    stats=equity.equity_coverage(posts,clean,frame,start,end,stats,bars)
    ordered=clean.available_at.sort_values().reset_index(drop=True)
    stats["longest_clean_post_gap_hours"]=float(pd.concat([pd.Series([start]),ordered,pd.Series([end])],ignore_index=True).diff().dropna().max()/nlp.HOUR)
    manifest={"asset":asset,"start":quant.iso(start),"end":quant.iso(end),"posts":source,"prices":price_source,
              "classifier":{**info,"point_in_time_weighted_posts":meta["point_in_time_weighted_posts"]},
              "filter":stats,"research_only":True}
    return frame,manifest,stats


def read_frozen(path,asset):
    manifest=json.loads(path.with_suffix(".json").read_text())
    model=manifest["classifier"]
    expected=crypto.PINNED_CLASSIFIER if asset in nlp.CRYPTO_ASSETS else equity.FINBERT_REVISION
    if (manifest["asset"]!=asset or manifest["posts"]["kind"]!="huggingface" or
        model["model"]!=nlp.ASSETS[asset][1] or model["revision"]!=expected):
        raise ValueError("Frozen archive/model provenance differs")
    frame=quant.load_features(path,asset)
    if (not frame.post_data_kind.eq("huggingface").all() or
        frame.index[0]!=nlp.utc(manifest["start"])+nlp.HOUR or frame.index[-1]!=nlp.utc(manifest["end"])):
        raise ValueError("Frozen feature interval or provenance mismatch")
    if asset in nlp.CRYPTO_ASSETS and not frame.price_full_hour.all():
        raise ValueError("Incomplete spot market bars")
    if asset in nlp.EQUITY_ASSETS and (not frame.equity_session_mode.all() or
        int(frame.price_bar_count.sum())!=len(equity.expected_bars(nlp.utc(manifest["start"]),nlp.utc(manifest["end"]))) or
        "corporate_actions" not in manifest["prices"]):
        raise ValueError("Equity native bar audit unavailable")
    return frame,manifest


def summarize(outputs, failures, root):
    lines=["# Market Pulse | Multi-market empirical universe","",
        "Frozen historical archives; expanding 90-day training, 14-day refits, purged calibration and policy, Q90/Q75 hysteresis. No live trading.",
        "Each asset has its own observed archive endpoints. Sparse archives measure source coverage, not market-wide silence. A gap exceeding 14 days is explicitly exploratory, not continuous social coverage.",
        "", "| Asset | Clock-hour coverage | Clean posts | 4h price AUC | 4h + sentiment AUC | Net return | Trades |", "|---|---:|---:|---:|---:|---:|---:|"]
    def fmt(x): return "—" if x is None else f"{x:.4f}"
    for a,o in outputs.items():
        d=o["validation"]["dataset"];h=o["horizons"]["4h"];m=h["metrics"];b=h["backtest"]["xgboost_full"]["metrics"]
        lines.append(f"| {a} | {100*d['observed_sentiment_fraction']:.1f}% | {d['clean_posts']} | {fmt(m['xgboost_price_only']['roc_auc'])} | {fmt(m['xgboost_price_sentiment']['roc_auc'])} | {b['total_return_pct']:.2f}% | {b['total_trades']} |")
    lines.extend(["","## Full OOS and conditional results","",
        "| Asset | Horizon | Regime | n | Price AUC | Full AUC | Price IC | Full IC |",
        "|---|---|---|---:|---:|---:|---:|---:|"])
    for a,o in outputs.items():
        for h,r in o["horizons"].items():
            for regime,g in r["conditional_metrics"].items():
                ma=g["metrics"].get("xgboost_price_only") or {}; mb=g["metrics"].get("xgboost_price_sentiment") or {}
                lines.append(f"| {a} | {h} | {regime} | {g['n']} | {fmt(ma.get('roc_auc'))} | {fmt(mb.get('roc_auc'))} | {fmt(ma.get('ic'))} | {fmt(mb.get('ic'))} |")
    lines.extend(["","## Execution results (XGBoost, matched activity gate)","",
        "| Asset | Horizon | Full net % | Price-only net % | Buy & Hold % | Sharpe | Trades |",
        "|---|---|---:|---:|---:|---:|---:|"])
    for a,o in outputs.items():
        for h,r in o["horizons"].items():
            m=r["backtest"]["xgboost_full"]["metrics"]; base=r["backtest"]["xgboost_baseline_matched_gate"]["metrics"]; bh=r["backtest"]["buy_hold"]["metrics"]
            lines.append(f"| {a} | {h} | {m['total_return_pct']:.2f} | {base['total_return_pct']:.2f} | {bh['total_return_pct']:.2f} | {fmt(m['annualized_sharpe'])} | {m['total_trades']} |")
    lines.extend(["","## Coverage and provenance",""])
    for a,o in outputs.items():
        d=o["validation"]["dataset"];gap=d.get("longest_clean_post_gap_hours")
        lines.append(f"- {a}: {o['data_start']} → {o['data_end']}; longest cleaned-post gap {gap:.1f} hours." if gap is not None else f"- {a}: {o['data_start']} → {o['data_end']}.")
        if gap and gap>336: lines.append("  Sparse exploratory study: archive gap exceeds 14 days; no evidence of uninterrupted collection.")
    if failures:
        lines.extend(["","## Unavailable assets",""]+[f"- {a}: {e}" for a,e in failures.items()])
    lines.extend(["","Full per-asset JSON contains both horizons, active/silent ablations, matched-gate trading curves and paired statistical tests. Equity 252-day Sharpe/5 bps per side; crypto 365-day/15 bps per side. No claim of alpha based on a positive historical return alone."])
    return "\n".join(lines)+"\n"


def run_batch(assets,root,*,start=None,end=END,months=6,device="auto",batch_size=32,threads=6,
              crypto_archive=None,equity_archive=None,features_only=False,reuse_features=False,report=None):
    root=Path(root);root.mkdir(parents=True,exist_ok=True)
    if batch_size<1 or threads<1: raise ValueError("Positive batch size and threads required")
    outputs={};failures={};completed=[]
    stage=tempfile.TemporaryDirectory(prefix=".universe-",dir=root)
    staging=Path(stage.name)
    if not reuse_features:
        import torch
        torch.set_num_threads(threads)
    for market,universe,archive in (("crypto",nlp.CRYPTO_ASSETS,crypto_archive),("equity",nlp.EQUITY_ASSETS,equity_archive)):
        selected=tuple(a for a in assets if a in universe)
        if not selected: continue
        try:
            if not reuse_features:
                raw,source=load_archive(selected,archive)
                pin=crypto.PINNED_CLASSIFIER if market=="crypto" else equity.FINBERT_REVISION
                predictor,info=nlp.load_sentiment_predictor(selected[0],device,pin)
        except Exception as exc:
            LOG.exception("%s archive or model unavailable",market)
            failures.update({a:str(exc) for a in selected});continue
        for a in selected:
            path=(root if reuse_features or features_only else staging)/f"processed_features_{a}.parquet"
            try:
                if reuse_features:
                    frame,manifest=read_frozen(path,a)
                else:
                    posts,lower,upper=select_asset(raw[a],a,end,months,start)
                    provenance={**source,"requested_months":months,"requested_end":end,"requested_start":start}
                    if market=="crypto":
                        frame,manifest,stats=crypto.obtain_features(a,posts,lower,upper,provenance,predictor,info,batch_size,allow_sparse=True)
                    else:
                        frame,manifest,stats=equity_features(a,posts,lower,upper,provenance,predictor,info,batch_size)
                    tmp=path.with_suffix(".parquet.tmp");frame.to_parquet(tmp,index=False);os.replace(tmp,path)
                    quant.write_json(manifest,path.with_suffix(".json"))
                if not features_only:
                    o=quant.run(path,a,mode="walk_forward")
                    stats=manifest["filter"]
                    outputs[a]=(crypto.assess(frame.set_index("timestamp") if "timestamp" in frame else frame,o,stats) if market=="crypto" else equity.assess(o,stats))
                completed.append(a);LOG.info("%s complete",a)
            except Exception as exc:
                LOG.exception("%s failed",a);failures[a]=str(exc)
    if not features_only:
        for metric in ("predictive_log_loss_improvement","economic_net_daily_return_improvement"):
            crypto.holm_adjust([t[metric] for o in outputs.values() for h in o["validation"]["horizons"].values() for t in h["paired_tests"].values()])
        crypto.holm_adjust([t for o in outputs.values() for h in o["validation"]["horizons"].values() for g in h.get("conditional_paired_tests",{}).values() for t in g.values()])
        validator=Draft202012Validator(json.loads(SCHEMA.read_text()),format_checker=FormatChecker())
        for a,o in outputs.items():
            validator.validate(o)
            if not reuse_features:
                name=f"processed_features_{a}.parquet"
                os.replace(staging/name,root/name)
                name=f"processed_features_{a}.json"
                os.replace(staging/name,root/name)
            quant.write_json(o,root/f"pulse_real_{a}.json");quant.write_json(o,root/f"pulse_output_{a}.json")
        dest=Path(report or root/"UNIVERSE_VALIDATION_REPORT.md");dest.parent.mkdir(parents=True,exist_ok=True)
        tmp=dest.with_suffix(".md.tmp");tmp.write_text(summarize(outputs,failures,root));os.replace(tmp,dest)
    quant.write_json({"requested":list(assets),"completed":completed,"failed":failures,"features_only":features_only},root/"universe_run_status.json")
    stage.cleanup()
    return int(bool(failures))


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--assets",nargs="+",default=["all"])
    p.add_argument("--output-dir",type=Path,default=Path("data"))
    p.add_argument("--months",type=int,choices=(4,5,6),default=6)
    p.add_argument("--start");p.add_argument("--end",default=END)
    p.add_argument("--device",choices=("auto","cpu","cuda","mps"),default="auto")
    p.add_argument("--batch-size",type=int,default=32);p.add_argument("--threads",type=int,default=6)
    p.add_argument("--crypto-archive",type=Path);p.add_argument("--equity-archive",type=Path)
    p.add_argument("--reuse-features",action="store_true");p.add_argument("--features-only",action="store_true")
    p.add_argument("--report",type=Path)
    args=p.parse_args(argv);logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(message)s")
    return run_batch(nlp.resolve_assets(args.assets),args.output_dir,start=args.start,end=args.end,months=args.months,
        device=args.device,batch_size=args.batch_size,threads=args.threads,crypto_archive=args.crypto_archive,
        equity_archive=args.equity_archive,reuse_features=args.reuse_features,features_only=args.features_only,report=args.report)

if __name__=="__main__": raise SystemExit(main())
