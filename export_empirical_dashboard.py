"""Publish only anonymous derived research, not raw prices, tweets or OOS rows."""
from pathlib import Path
import json
import argparse
from api_server import DataStore,slice_output
from nlp_pipeline import resolve_assets

def export(root=Path("data"),dest=Path("docs/data"),assets=("BTC","ETH")):
    store=DataStore(root)
    dest.mkdir(parents=True,exist_ok=True)
    for a in assets:
        snap=store.load(a,require_frame=True)
        if snap.payload.get("validation_method")!="expanding_walk_forward":
            raise ValueError("Expected real walk-forward output")
        full=slice_output(snap,"7D",True)
        dash=full["dashboard"]
        base=next(r["price"] for r in dash["rows"] if r["price"] is not None)
        def idx(price): return round(100*price/base,3) if price is not None else None
        rows=[]
        for row in dash["rows"]:
            rows.append({**row,"price":idx(row["price"])})
        indices={tf:slice_output(snap,tf,True)["dashboard"]["index"] for tf in ("1H","4H","24H","7D")}
        horizons={}
        for h,v in full["horizons"].items():
            # Retain aggregate research metrics and daily normalized equity;
            # do not publish exact benchmark/asset quotes or event-level data.
            f=v["forecast"]["xgboost"]
            selected={k:v["backtest"][k] for k in ("xgboost_full","xgboost_baseline_matched_gate","buy_hold")}
            horizons[h]={"split":v["split"],"fold_count":len(v["walk_forward"]["folds"]),
                         "conditional_metrics":v["conditional_metrics"],"metrics":v["metrics"],
                         "forecast":{k:f[k] for k in ("as_of","target_decision_at","market_window_status","upside_probability","downside_probability","policy_threshold","exit_policy_threshold") if k in f},
                         "backtest":{k:{"metrics":x["metrics"],"equity_curve":[{"timestamp":r["timestamp"],"equity":round(r["equity"],6)} for r in x["equity_curve"]]} for k,x in selected.items()}}
        data={"schema_version":"pulse.empirical.v1","asset":a,"data_kind":"huggingface",
              "status":"EMPIRICAL STUDY (FROZEN ARCHIVE)","price_unit":"index_base_100",
              "data_end":full["data_end"],"dataset":full["validation"]["dataset"],"indices":indices,
              "cost_per_side":full["methodology"]["total_cost_per_side"],
              "non_regular_bands":dash.get("non_regular_bands",[]),"market_session":dash.get("market_session"),
              "rows":rows,"horizons":horizons}
        (dest/f"pulse_real_{a}.json").write_text(json.dumps(data,separators=(",",":"),allow_nan=False)+"\n")
if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--assets",nargs="+",default=("BTC","ETH"))
    p.add_argument("--root",type=Path,default=Path("data"));p.add_argument("--dest",type=Path,default=Path("docs/data"))
    a=p.parse_args();export(a.root,a.dest,resolve_assets(a.assets))
