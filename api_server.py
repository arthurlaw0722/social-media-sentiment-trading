"""Read-only Market Pulse API; no orders, fake data fallback, or social API calls.

GET serves validated, windowed research output and optional hourly chart frames.
POST scores a new text immediately, then runs a stateless single-post scenario
on the most recent observed market snapshot using frozen calibrated models.
"""
from __future__ import annotations

import copy
import hashlib
import json
import logging
import os
import re
from dataclasses import dataclass
from pathlib import Path
from threading import BoundedSemaphore, RLock
from typing import Literal

import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException, Query, Response, Request
from fastapi.middleware.cors import CORSMiddleware
from jsonschema import Draft202012Validator, FormatChecker
from pydantic import BaseModel, ConfigDict, Field, field_validator

import nlp_pipeline as nlp
from backtest_engine import (
    ASSETS, HOUR, HORIZONS, PRICE_FEATURES, SENTIMENT_FEATURES, build_model_features,
    chronological_split, finite, fit_model, forecast_window, iso, labelled, load_features,
    WF_SENTIMENT_FEATURES, COVERAGE_FEATURES, EQUITY_SESSION_FEATURES, walk_sentiment_features, walk_forward_partitions, fold_model, fold_policy,
)

LOG = logging.getLogger(__name__)
TF = {"1H": 1, "4H": 4, "24H": 24, "7D": 168}
DEFAULT_ORIGINS = ("https://arthurlaw0722.github.io", "http://localhost:5173",
                   "http://127.0.0.1:5173", "http://localhost:4173")
SCHEMA = Path(__file__).with_name("pulse_output.schema.json")
# Explicit lexical catalyst rules. Catalyst detection is not causal inference.
CRYPTO_TAGS = {
    "Liquidations": r"\bliquidat\w*\b|\bleveraged positions?\b",
    "WhaleAlert": r"\bwhales?\b|\bwhale alert\b|\blarge transfer\b",
    "Regulation": r"\bregulat\w*\b|\bsec\b|\bban\b",
    "ETF": r"\betfs?\b",
    "FUD": r"\bfud\b|\brug pull\b|\bexploit\b|\brekt\b",
    "HODL": r"\bhodl\b|\bdiamond hands\b",
    "Breakout": r"\bbreakout\b|\bnew highs?\b",
    "Staking": r"\bstak\w*\b",
    "Layer2": r"\blayer[ -]?2\b|\bl2\b",
    "DEX": r"\bdex\b|\bdecentralized exchange\b",
    "NetworkLoad": r"\bcongestion\b|\bnetwork outage\b",
    "RiskOn": r"\brisk[ -]?on\b",
}
EQUITY_TAGS = {
    "EarningsBeat": r"\bearnings beat\b|\bbeat estimates\b|\bbeats expectations\b",
    "Guidance": r"\bguidance\b|\boutlook\b",
    "ShortSqueeze": r"\bshort squeeze\b",
    "FOMC": r"\bfomc\b|\bfed\b|\brate (?:cut|hike)\b",
    "AnalystUpgrade": r"\bupgrad\w*\b|\braised price target\b",
    "OptionsFlow": r"\boptions?\b|\bcalls?\b|\bputs?\b",
    "Deliveries": r"\bdeliveries\b|\bvehicle sales\b",
    "Margins": r"\bmargins?\b",
    "DataCenter": r"\bdata cent(?:er|re)s?\b",
}


def catalyst(text, asset):
    rules = CRYPTO_TAGS if asset in nlp.CRYPTO_ASSETS else EQUITY_TAGS
    return next((tag for tag, pattern in rules.items() if re.search(pattern, text, re.I)), "Unclassified")


class PredictRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    asset: str = Field(min_length=2, max_length=5)
    text: str = Field(min_length=1, max_length=4000)

    @field_validator("asset")
    @classmethod
    def asset_supported(cls, value):
        value = value.upper()
        if value not in ASSETS:
            raise ValueError("Unsupported asset")
        return value


@dataclass
class Snapshot:
    payload: dict
    frame: pd.DataFrame | None
    fingerprint: tuple
    models: dict | None = None


class DataStore:
    """Cache by inode/mtime/size, reload atomically replaced files, no pickle."""
    def __init__(self, root, *, allow_synthetic=False):
        self.root = Path(root)
        self.allow_synthetic = allow_synthetic
        self.validator = Draft202012Validator(json.loads(SCHEMA.read_text()), format_checker=FormatChecker())
        self.lock = RLock()
        self.cache = {}

    @staticmethod
    def fingerprint(path):
        try:
            s = path.stat()
            return (s.st_ino, s.st_mtime_ns, s.st_size)
        except FileNotFoundError:
            return None

    def load(self, asset, require_frame=False):
        output_path = self.root / f"pulse_real_{asset}.json"
        if not output_path.is_file():
            output_path = self.root / f"pulse_output_{asset}.json"
        parquet_path = self.root / f"processed_features_{asset}.parquet"
        with self.lock:
            signature = self.fingerprint(output_path), self.fingerprint(parquet_path)
            if signature[0] is None:
                raise HTTPException(404, f"No calibrated output for {asset}; run backtest_engine.py")
            cached = self.cache.get(asset)
            if cached is not None and cached.fingerprint == signature:
                if require_frame and cached.frame is None:
                    raise HTTPException(409, "Matching feature Parquet required for inference")
                return cached
            try:
                payload = json.loads(output_path.read_text())
                self.validator.validate(payload)
                if payload["asset"] != asset:
                    raise ValueError("Output asset mismatch")
                if payload["data_kind"] not in ("huggingface","local_csv") and not (self.allow_synthetic and payload["data_kind"].lower().startswith("synthetic")):
                    raise HTTPException(409, "Non-historical or unrecognized data provenance disabled")
                # Strip optional API-only metadata if a response was saved as input.
                payload.pop("window", None)
                payload.pop("dashboard", None)
                frame = None
                if signature[1] is not None:
                    with parquet_path.open("rb") as handle:
                        digest = hashlib.file_digest(handle, "sha256").hexdigest()
                    if digest != payload["data_sha256"]:
                        raise HTTPException(409, "Parquet and research output differ; regenerate together")
                    frame = build_model_features(load_features(parquet_path, asset))
                    if str(frame.post_data_kind.iloc[0]) != payload["data_kind"]:
                        raise HTTPException(409, "Data provenance mismatch")
                if signature != (self.fingerprint(output_path), self.fingerprint(parquet_path)):
                    raise HTTPException(503, "Snapshot changing; retry")
            except HTTPException:
                raise
            except Exception:
                LOG.exception("Invalid research artifact for %s", asset)
                raise HTTPException(503, "Invalid research artifact; regenerate with backtest_engine.py") from None
            snapshot = Snapshot(payload, frame, signature)
            self.cache[asset] = snapshot
            if require_frame and frame is None:
                raise HTTPException(409, "Matching feature Parquet required for inference")
            return snapshot

    def models(self, asset, snapshot):
        """Reconstruct exact frozen training splits once; never fit request text."""
        with self.lock:
            if snapshot.models is not None:
                return snapshot.models
            frame = snapshot.frame
            if frame is None:
                raise HTTPException(409, "Matching feature Parquet required")
            models = {}
            latest = frame.loc[frame.close.notna()].iloc[[-1]]
            try:
                for h in HORIZONS:
                    recorded = snapshot.payload["horizons"][f"{h}h"]["forecast"]["xgboost"]
                    if snapshot.payload.get("validation_method")=="expanding_walk_forward":
                        fit,cal,policy,_=walk_forward_partitions(labelled(frame,h),pd.Timestamp(recorded["trained_before"]))
                        model,threshold,exit_threshold=fold_policy("xgboost",PRICE_FEATURES+walk_sentiment_features(frame),fit,cal,policy)
                        if "exit_policy_threshold" in recorded and not np.isclose(exit_threshold,recorded["exit_policy_threshold"],atol=1e-6,rtol=0):
                            raise ValueError("Reconstructed exit threshold differs")
                        if not np.isclose(threshold,recorded["policy_threshold"],atol=1e-6,rtol=0):
                            raise ValueError("Reconstructed fold threshold differs")
                    else:
                        fit, cal, _ = chronological_split(labelled(frame, h))
                        model = fit_model("xgboost", PRICE_FEATURES + SENTIMENT_FEATURES, fit, cal)
                    if not np.isclose(model.predict(latest)[0], recorded["upside_probability"], atol=1e-6, rtol=0):
                        raise ValueError("Reconstructed probability differs from exported model")
                    if iso(latest.index[0]) != recorded["as_of"]:
                        raise ValueError("Reference timestamp differs")
                    models[h] = model
            except Exception:
                LOG.exception("Model reconstruction failed for %s", asset)
                raise HTTPException(503, "Cannot reconstruct calibrated models; regenerate research with matching dependencies") from None
            snapshot.models = models
            return models


class NLPService:
    def __init__(self, device="auto", loader=nlp.load_sentiment_predictor):
        self.device, self.loader = device, loader
        self.lock = RLock()
        self.models = {}

    def score(self, asset, text, manifest, timestamp):
        if not manifest:
            raise HTTPException(409, "NLP provenance manifest required for live scoring")
        classifier = manifest.get("classifier", {})
        expected = nlp.ASSETS[asset][1]
        revision = classifier.get("revision")
        if classifier.get("model") != expected or not revision:
            raise HTTPException(409, "Pinned NLP model revision missing; rerun nlp_pipeline.py")
        start = timestamp.floor("h")
        raw = pd.DataFrame([{"asset": asset, "text": text, "timestamp": timestamp}])
        posts = nlp.normalise_posts(raw, asset, start, start + HOUR)
        posts, _ = nlp.filter_spam(posts)
        if posts.empty:
            raise HTTPException(422, "Text rejected by spam filter")
        key = expected, revision
        with self.lock:
            try:
                if key not in self.models:
                    self.models[key] = self.loader(asset, self.device, revision)
                predictor, info = self.models[key]
                scored, _ = nlp.compute_sentiment(posts, asset, revision=revision, predictor=predictor)
                return float(scored.sentiment_score.iloc[0]), info
            except Exception:
                LOG.exception("NLP inference failed for %s", asset)
                raise HTTPException(503, "NLP model unavailable; verify pinned weights and device") from None


def ms(t):
    return int(pd.Timestamp(t).value // 1_000_000)


def weighted_totals(row, manifest):
    n = int(row.post_volume)
    if n == 0:
        return 0., 0., 0.
    fields = ("sentiment_weight_sum", "sentiment_weighted_score_sum", "sentiment_unweighted_score_sum")
    if all(f in row.index and pd.notna(row[f]) for f in fields):
        return tuple(float(row[f]) for f in fields)
    # Legacy outputs are exactly reconstructible only if all posts had unit weights.
    if (manifest or {}).get("classifier", {}).get("point_in_time_weighted_posts") == 0:
        total = n * (float(row.sentiment_index)/50 - 1)
        return float(n), total, total
    raise HTTPException(409, "Weighted hourly statistics unavailable; regenerate NLP Parquet and backtest")


def scenario_row(frame, score, manifest):
    """Inject a unit-weight text into the last priced hour, without mutating history.

    Recompute the exact training-time feature definitions. This is a hypothetical
    as-of exercise, not backdating a now-arrived headline as a historical event.
    """
    t = frame.loc[frame.close.notna()].index[-1]
    history = frame.loc[:t]
    latest = history.iloc[-1]
    n = int(latest.post_volume)
    weight, weighted, unweighted = weighted_totals(latest, manifest)
    index = 50 * (1 + (weighted + score) / (weight + 1))
    # Ratio counts and EMA from the same prefix and definitions used in build_features.
    sentiment = history.sentiment_index.copy()
    sentiment.iloc[-1] = index
    ema = sentiment.ewm(span=24, adjust=False, ignore_na=False).mean().iloc[-1]
    positive = history.positive_ratio.copy()
    negative = history.negative_ratio.copy()
    positive.iloc[-1] = (round(n * float(latest.positive_ratio)) if n else 0) / (n+1) + int(score>0)/(n+1)
    negative.iloc[-1] = (round(n * float(latest.negative_ratio)) if n else 0) / (n+1) + int(score<0)/(n+1)
    polarization = (positive-negative).rolling(24,min_periods=3).std(ddof=1).iloc[-1]
    prev = history.post_volume.iloc[-169:-1]
    z = (n+1-prev.mean())/prev.std(ddof=1) if len(prev)==168 and prev.std(ddof=1)>0 else np.nan
    result = history.iloc[[-1]].copy()
    result.loc[t, SENTIMENT_FEATURES] = [index, index-ema, polarization, z]
    result.loc[t, "post_volume"] = n+1
    if all(c in result for c in COVERAGE_FEATURES):
        result.loc[t, COVERAGE_FEATURES] = [0.,index/50-1,int(history.post_volume.iloc[-3:].sum())+1]
    if "equity_session_mode" in history and bool(history.equity_session_mode.iloc[0]):
        updated=history.copy()
        updated.loc[t,"post_volume"]=n+1
        updated.loc[t,"sentiment_index"]=index
        updated.loc[t,"sentiment_weight_sum"]=weight+1
        updated.loc[t,"sentiment_weighted_score_sum"]=weighted+score
        updated.loc[t,"sentiment_unweighted_score_sum"]=unweighted+score
        computed=build_model_features(updated)
        result.loc[t,EQUITY_SESSION_FEATURES]=computed.loc[t,EQUITY_SESSION_FEATURES].to_numpy(dtype=float)
    return result


def dashboard_frames(frame, start, end, manifest):
    if frame is None:
        return None
    data = frame.loc[(frame.index>start)&(frame.index<=end)]
    rows = []
    for t, r in data.iterrows():
        # Unknown per-hour raw/filtered counts are null; no event/author fabrication.
        s = finite(r.sentiment_index)
        rows.append({"time":ms(t), "price":finite(r.close), "priceTime":ms(r.price_close_at) if pd.notna(r.price_close_at) else None,
                     "posts":int(r.post_volume), "seen":None,"excluded":None,"flagged":None,"scoreSum":None,
                     "sentiment":s,"momentum":finite(r.sentiment_momentum),"hourSentiment":s,
                     "hourVolume":int(r.post_volume),"z":finite(r.volume_zscore)})
    stats = []
    try:
        stats = [weighted_totals(r, manifest) for _, r in data.iterrows()]
    except HTTPException:
        pass
    active = int(data.post_volume.sum())
    if stats and active:
        w, wscore, uscore = np.sum(stats, axis=0)
        index = 50*(1+(wscore/w if w>0 else uscore/active))
    else:
        index = None
    return {"start":ms(start),"end":rows[-1] if rows else None,"rows":rows,
            "quotes":[r for r in rows if r["price"] is not None],
            "index":finite(index) if index is not None else None,"total":None,"discarded":None,"flagged":None,
            "active":active,"bucketMinutes":60,"events":[],"themes":[],
            "feed_available":False,"per_hour_spam_stats_available":False,
            "spam_filter_applied":True,"spam_filter_toggle_available":False}


def slice_output(snapshot, timeframe, full_oos=False):
    # Preserve all fitted metrics and forecasts; only slice chronological arrays.
    output = copy.deepcopy(snapshot.payload)
    end = pd.Timestamp(output["data_end"])
    start = end - TF[timeframe]*HOUR
    def inside(t):
        return start < pd.Timestamp(t) <= end
    if not full_oos:
        for h in output["horizons"].values():
            h["oos_predictions"] = [r for r in h["oos_predictions"] if inside(r["timestamp"])]
            for strategy in h["backtest"].values():
                strategy["equity_curve"] = [r for r in strategy["equity_curve"] if inside(r["timestamp"])]
                strategy["trades"] = [r for r in strategy["trades"] if inside(r["exit_at"])]
    else:
        # The UI needs full-study equity curves, not 24h fragments. Return
        # daily marks (including exact terminal point), avoid sending every
        # OOS prediction/trade to the chart client.
        for h in output["horizons"].values():
            h["oos_predictions"]=[]
            for strategy in h["backtest"].values():
                curve=strategy["equity_curve"]
                by_day={}
                for r in curve: by_day[r["timestamp"][:10]]=r
                strategy["equity_curve"]=list(by_day.values())
                strategy["trades"]=[]
    output["window"] = {"timeframe":timeframe,"start":iso(start),"end":iso(end),
                        "metrics_scope":"full_oos","array_scope":"full_oos_daily_equity" if full_oos else "requested_window","equity_basis":"full_oos_normalized"}
    history = output.get("market_history", [])
    output["market_history"] = [r for r in history if inside(r["timestamp"])] if "market_history" in output else []
    display_frame = snapshot.frame
    if display_frame is None and history and all(r["post_volume"] is not None for r in history):
        display_frame = pd.DataFrame(history)
        display_frame["timestamp"] = pd.to_datetime(display_frame.timestamp,utc=True)
        display_frame["price_close_at"] = pd.to_datetime(display_frame.price_close_at,utc=True)
        display_frame = display_frame.set_index("timestamp")
        for col in ("close","sentiment_index","sentiment_momentum","volume_zscore"):
            display_frame[col] = pd.to_numeric(display_frame[col],errors="raise").astype(float)
    output["dashboard"] = dashboard_frames(display_frame,start,end,output.get("source_manifest"))
    if output["asset"] in nlp.EQUITY_ASSETS and output["dashboard"] is not None:
        import exchange_calendars as xcals
        cal=xcals.get_calendar("XNYS")
        days=cal.sessions_in_range(pd.Timestamp(start.tz_convert("America/New_York").date()),
                                   pd.Timestamp(end.tz_convert("America/New_York").date()))
        cursor=start;bands=[];regular=False
        for day in days:
            a,b=cal.session_open(day),cal.session_close(day)
            regular=regular or a<=end<b
            x,y=max(start,a),min(end,b)
            if x<y:
                if cursor<x: bands.append({"start":ms(cursor),"end":ms(x)})
                cursor=max(cursor,y)
        if cursor<end: bands.append({"start":ms(cursor),"end":ms(end)})
        output["dashboard"]["non_regular_bands"]=bands
        output["dashboard"]["market_session"]="REGULAR HOURS" if regular else "AFTER-HOURS"
    return output


def create_app(data_dir=None, *, allow_synthetic=False, origins=None, nlp_service=None):
    store = DataStore(data_dir or os.getenv("PULSE_DATA_DIR","data"), allow_synthetic=allow_synthetic)
    service = nlp_service or NLPService(os.getenv("PULSE_NLP_DEVICE","auto"))
    slots = BoundedSemaphore(2)
    app = FastAPI(title="Market Pulse Research API", version="1.0.0")
    app.add_middleware(CORSMiddleware, allow_origins=list(origins or DEFAULT_ORIGINS),
                       allow_credentials=False, allow_methods=["GET","POST"], allow_headers=["Content-Type"])

    @app.get("/api/v1/pulse/{asset}")
    def pulse(asset: str, response: Response, timeframe: Literal["1H","4H","24H","7D"] = Query("24H"), full_oos: bool = Query(False)):
        asset = asset.upper()
        if asset not in ASSETS:
            raise HTTPException(404,"Unsupported asset")
        snapshot = store.load(asset)
        response.headers["Cache-Control"] = "no-store"
        return slice_output(snapshot,timeframe,full_oos)

    @app.get("/api/v1/live/{asset}")
    def live_snapshot(asset: str, request: Request, response: Response):
        """Private local live data endpoint; do not expose personal-use news to Pages."""
        from live_contract import LiveSnapshot
        asset=asset.upper()
        if asset not in ASSETS: raise HTTPException(404,"Unsupported asset")
        local={"127.0.0.1","::1","localhost","testclient"}
        allowed_origins={"http://127.0.0.1:8000","http://localhost:8000","http://127.0.0.1:5173","http://localhost:5173","http://127.0.0.1:4173","http://localhost:4173"}
        origin=request.headers.get("origin")
        if not request.client or request.client.host not in local or (origin and origin not in allowed_origins):
            raise HTTPException(403,"Live data is restricted to the local personal-use dashboard")
        path=store.root/f"pulse_live_{asset}.json"
        if not path.is_file():raise HTTPException(404,"No live snapshot; start live_ingestion.py")
        try:
            payload=LiveSnapshot.model_validate_json(path.read_bytes())
            if payload.asset!=asset:raise ValueError("Asset mismatch")
            now=pd.Timestamp.now(tz="UTC")
            if pd.Timestamp(payload.generated_at)>now+pd.Timedelta(seconds=60):raise ValueError("Future snapshot")
            if now-pd.Timestamp(payload.generated_at)>pd.Timedelta(seconds=max(1200,int(payload.poll_interval_seconds*2.5))):
                payload.forecast_status="live_stale"
        except Exception:
            raise HTTPException(503,"Invalid live snapshot") from None
        response.headers["Cache-Control"]="no-store"
        return payload.model_dump(mode="json")

    @app.post("/api/v1/predict/live")
    def live(request: PredictRequest, response: Response):
        if not slots.acquire(blocking=False):
            raise HTTPException(429,"Inference capacity busy; retry shortly")
        try:
            now = pd.Timestamp.now(tz="UTC")
            snapshot = store.load(request.asset,require_frame=True)
            manifest = snapshot.payload.get("source_manifest")
            # Reject impossible snapshots before processing raw text.
            if snapshot.frame.index[-1] > now:
                raise HTTPException(409,"Feature snapshot in the future")
            score, info = service.score(request.asset,request.text,manifest,now)
            row = scenario_row(snapshot.frame,score,manifest)
            models = store.models(request.asset,snapshot)
            as_of = row.index[0]
            reference = row.price_close_at.iloc[0]
            forecasts = {}
            for h, model in models.items():
                p = float(model.predict(row)[0])
                original = snapshot.payload["horizons"][f"{h}h"]["forecast"]["xgboost"]["upside_probability"]
                forecasts[f"{h}h"] = {"upside_probability":p,"downside_probability":1-p,
                                        "previous_upside_probability":original,
                                        "delta_probability":p-original, "target_decision_at":iso(as_of+h*HOUR),
                                        "target_reference_at":iso(reference+h*HOUR),
                                        "market_window_status":forecast_window(request.asset,reference,as_of,h),
                                        "feature_attribution":model.attribution(row)}
            response.headers["Cache-Control"] = "no-store"
            return {"schema_version":"pulse.live.v1","asset":request.asset,"received_at":iso(now),
                    "sentiment_score":score, "sentiment_index":50*(1+score),
                    "sentiment_polarity":"bullish" if score>0 else "bearish" if score<0 else "neutral",
                    "catalyst_tag":catalyst(request.text,request.asset), "catalyst_method":"domain_keyword_rules",
                    "classifier":info, "forecast_mode":"single_post_counterfactual_on_snapshot",
                    "live_market_forecast":False,"data_kind":snapshot.payload["data_kind"],
                    "snapshot_as_of":iso(as_of),"reference_price_at":iso(reference),
                    "reference_price":float(row.close.iloc[0]),
                    "snapshot_age_seconds":max(0.,(now-reference).total_seconds()),
                    "updated_features":{key:finite(row[key].iloc[0]) for key in (walk_sentiment_features(snapshot.frame) if snapshot.payload.get("validation_method")=="expanding_walk_forward" else SENTIMENT_FEATURES)},
                    "forecasts":forecasts}
        finally:
            slots.release()

    # Register static routes last so /api remains routed by FastAPI. Local
    # full-data dashboard at http://127.0.0.1:8000/ using same-origin API.
    from fastapi.staticfiles import StaticFiles
    docs=Path(__file__).resolve().parent/"docs"
    if (docs/"index.html").exists():
        app.mount("/",StaticFiles(directory=docs,html=True),name="dashboard")
    return app


app = create_app(allow_synthetic=os.getenv("PULSE_ALLOW_SYNTHETIC")=="1",
                 origins=tuple(x.strip() for x in os.getenv("PULSE_CORS_ORIGINS",",".join(DEFAULT_ORIGINS)).split(",") if x.strip()))


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)
