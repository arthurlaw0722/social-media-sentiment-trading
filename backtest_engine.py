"""Chronological, cost-aware social sentiment ablation on NLP pipeline Parquet.

No orders are submitted. Latest forecasts are historical as-of predictions unless
a fresh point-in-time feature file is supplied. Nothing is tuned on the OOS set.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import math
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.stats import pearsonr, spearmanr
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, brier_score_loss, roc_auc_score, log_loss
from sklearn.preprocessing import StandardScaler
from xgboost import DMatrix, XGBClassifier

LOG = logging.getLogger(__name__)
HOUR = pd.Timedelta(hours=1)
from nlp_pipeline import ASSETS as ASSET_REGISTRY, CRYPTO_ASSETS, resolve_assets
ASSETS = tuple(ASSET_REGISTRY)
HORIZONS = (1, 4)
SENTIMENT_FEATURES = ["sentiment_index", "sentiment_momentum",
                      "sentiment_polarization", "volume_zscore"]
COVERAGE_FEATURES = ["hours_since_last_post", "decayed_sentiment", "posts_in_last_3h"]
WF_SENTIMENT_FEATURES = SENTIMENT_FEATURES + COVERAGE_FEATURES
EQUITY_SESSION_FEATURES=["session_decayed_sentiment","session_post_count"]
WF_INITIAL_DAYS, WF_STEP_DAYS, WF_QUANTILE, WF_ACTIVE_MIN = 90, 14, .90, 3
WF_EXIT_QUANTILE = .75
FROZEN_ARCHIVE_END = pd.Timestamp("2026-10-21T16:00:00Z")
PRICE_FEATURES = ["return_1h", "return_2h", "return_4h", "return_24h",
                  "volatility_6h", "volatility_24h", "log_volume",
                  "volume_relative_24h"]
FEE, SLIPPAGE = .001, .0005
COST = FEE + SLIPPAGE
EQUITY_FEE,EQUITY_SLIPPAGE=.00025,.00025

def trading_cost(asset):
    return (FEE,SLIPPAGE) if asset in CRYPTO_ASSETS else (EQUITY_FEE,EQUITY_SLIPPAGE)

def walk_sentiment_features(data):
    return WF_SENTIMENT_FEATURES + (EQUITY_SESSION_FEATURES if "equity_session_mode" in data and bool(data.equity_session_mode.iloc[0]) else [])
PROB_THRESHOLD, Z_THRESHOLD = .58, 1.5
SEED = 42
MIN_FIT, MIN_CAL, MIN_OOS = 40, 20, 30


def finite(value):
    """JSON-safe numeric value; undefined statistics are null, not zero."""
    return float(value) if np.isfinite(value) else None


def iso(t):
    return pd.Timestamp(t).isoformat()


def load_features(path: Path, asset: str) -> pd.DataFrame:
    data = pd.read_parquet(path)
    required = {"timestamp", "close", "volume", "price_close_at",
                "price_open_at", "asset", "post_data_kind", *SENTIMENT_FEATURES}
    missing = required - set(data.columns)
    if missing:
        raise ValueError(f"Missing Parquet columns: {sorted(missing)}")
    if data.empty or not data.asset.eq(asset).all():
        raise ValueError("Empty file or inconsistent asset")
    if data.post_data_kind.isna().any() or data.post_data_kind.nunique() != 1:
        raise ValueError("Use one documented post-data provenance per run")
    for col in ("timestamp", "price_open_at", "price_close_at"):
        data[col] = pd.to_datetime(data[col], utc=True, errors="raise")
    data = data.set_index("timestamp").sort_index()
    if data.index.hasnans or not data.index.is_unique:
        raise ValueError("Missing or duplicate decision timestamps")
    offset=pd.Timedelta(minutes=30) if "equity_session_mode" in data and bool(data.equity_session_mode.iloc[0]) else pd.Timedelta(0)
    if not data.index.equals(pd.date_range(data.index[0], data.index[-1], freq="h")) or not (data.index-offset).floor("h").equals(data.index-offset):
        raise ValueError("Expected complete UTC hourly grid, including no-price rows")
    for col in ["close", "volume", *SENTIMENT_FEATURES]:
        data[col] = pd.to_numeric(data[col], errors="raise").astype(float)
        if np.isinf(data[col]).any():
            raise ValueError(f"Infinite value in {col}")
    price = data.close.notna()
    clock = data.index.to_series()
    if ((data.close[price] <= 0).any() or data.volume[price].isna().any()
            or (data.volume[price] < 0).any()
            or data.loc[price, ["price_close_at", "price_open_at"]].isna().any().any()
            or (data.loc[price, "price_close_at"] > clock[price]).any()
            or (data.loc[price, "price_close_at"] <= clock[price] - HOUR).any()
            or (data.loc[price, "price_open_at"] >= data.loc[price, "price_close_at"]).any()
            or data.loc[price, "price_close_at"].duplicated().any()):
        raise ValueError("Invalid or unavailable price observation")
    if not data.sentiment_index.dropna().between(0, 100).all():
        raise ValueError("sentiment_index must be between 0 and 100")
    return data


def build_model_features(data: pd.DataFrame) -> pd.DataFrame:
    """Every predictor at t uses observations completed no later than t."""
    d = data.copy()
    for h in (1, 2, 4, 24):
        exact = d.price_close_at - d.price_close_at.shift(h) == h * HOUR
        d[f"return_{h}h"] = (d.close / d.close.shift(h) - 1).where(exact)
    d["volatility_6h"] = d.return_1h.rolling(6, min_periods=3).std()
    d["volatility_24h"] = d.return_1h.rolling(24, min_periods=3).std()
    d["log_volume"] = np.log1p(d.volume)
    prior = d.volume.shift(1).rolling(24, min_periods=3).mean()
    d["volume_relative_24h"] = d.volume / prior.where(prior > 0) - 1
    if "post_volume" in d:
        count = pd.to_numeric(d.post_volume,errors="raise")
        if count.isna().any() or (count<0).any() or (count%1!=0).any():
            raise ValueError("post_volume must be a nonnegative integral hourly count")
        observed = count.gt(0) & d.sentiment_index.notna()
        clock = d.index.to_series()
        last = clock.where(observed).ffill()
        age = (clock-last).dt.total_seconds()/3600
        # Hourly archive timestamps give an hour-boundary age, never an
        # invented exact publication time. Before first observation: age null,
        # decayed index neutral. A new observed bucket resets the clock.
        d["hours_since_last_post"] = age
        last_score = ((d.sentiment_index-50)/50).where(observed).ffill()
        d["decayed_sentiment"] = (last_score*np.exp2(-age/4)).fillna(0.)
        d["posts_in_last_3h"] = count.rolling(3,min_periods=1).sum().astype(int)
    if "equity_session_mode" in d and bool(d.equity_session_mode.iloc[0]):
        # All UTC post buckets survive closure. Consume only the accumulation
        # after the previous observed priced decision, through the current
        # completed decision. Divide by UNdecayed weight so old information
        # genuinely fades, even if the entire closure has only one post.
        count=d.post_volume.to_numpy(dtype=float)
        weight=d.sentiment_weight_sum.to_numpy(dtype=float)
        weighted=d.sentiment_weighted_score_sum.to_numpy(dtype=float)
        unweighted=d.sentiment_unweighted_score_sum.to_numpy(dtype=float)
        weight=np.where(weight>0,weight,count)
        score=np.where(d.sentiment_weight_sum.to_numpy(dtype=float)>0,weighted,unweighted)
        accum=np.full(len(d),np.nan); volumes=np.full(len(d),np.nan)
        previous=-1
        for i in np.flatnonzero(d.close.notna().to_numpy()):
            span=slice(previous+1,i+1)
            decay=np.exp2(-np.arange(i-previous-1,-1,-1)/4.)
            denominator=weight[span].sum()
            accum[i]=float((score[span]*decay).sum()/denominator) if denominator>0 else 0.
            volumes[i]=count[span].sum()
            # The close-capped final stub is marked at the next :30 after
            # session end. It may be scored for display but must not consume
            # post-close posts before the next true regular hourly close.
            if d.price_close_at.iloc[i]==d.index[i]: previous=i
        d["session_decayed_sentiment"]=accum
        d["session_post_count"]=volumes
    return d


def forward_returns(data: pd.DataFrame, hours: int) -> pd.Series:
    """Exact clock horizon, not the next available row/session.

    Equities can have :30 source closes mapped to :00 decision boundaries.
    Require matching elapsed source-close time and future close after decision.
    A missing endpoint or mismatched source offset is NOT a flat return.
    """
    future_close_at = data.price_close_at.shift(-hours)
    valid = ((future_close_at - data.price_close_at == hours * HOUR)
             & future_close_at.gt(data.index.to_series()))
    return (data.close.shift(-hours) / data.close - 1).where(valid)


def labelled(data: pd.DataFrame, hours: int) -> pd.DataFrame:
    result = data.copy()
    result["forward_return"] = forward_returns(data, hours)
    result["label_end"] = result.price_close_at.shift(-hours)
    result = result.loc[result.forward_return.notna()].copy()
    result[f"target_{hours}h"] = (result.forward_return > 0).astype(int)
    result["target"] = result[f"target_{hours}h"]
    return result


def chronological_split(rows: pd.DataFrame):
    """Last 30% untouched; calibration is the final fifth of the training slice."""
    split = int(len(rows) * .70)
    train, oos = rows.iloc[:split], rows.iloc[split:]
    if len(oos) < MIN_OOS or len(train) < MIN_FIT + MIN_CAL:
        raise ValueError(f"Insufficient valid labels: {len(rows)} (need enough for fit/calibration/OOS)")
    cal_cut = int(len(train) * .80)
    cal_start, test_start = train.index[cal_cut], oos.index[0]
    fit = train.iloc[:cal_cut].loc[lambda x: x.label_end < cal_start]
    cal = train.iloc[cal_cut:].loc[lambda x: x.label_end < test_start]
    for label, part, minimum in (("fit", fit, MIN_FIT), ("calibration", cal, MIN_CAL)):
        if len(part) < minimum or part.target.nunique() != 2:
            raise ValueError(f"{label} requires at least {minimum} labels and both classes")
    return fit, cal, oos


@dataclass
class FittedModel:
    name: str
    columns: list[str]
    imputer: SimpleImputer
    scaler: StandardScaler | None
    estimator: object
    calibrator: LogisticRegression
    transformed_names: list[str]

    def transform(self, rows):
        x = self.imputer.transform(rows[self.columns])
        return self.scaler.transform(x) if self.scaler is not None else x

    def margin(self, rows):
        x = self.transform(rows)
        if self.name == "logistic":
            return self.estimator.decision_function(x)
        return self.estimator.predict(x, output_margin=True)

    def predict(self, rows):
        return self.calibrator.predict_proba(self.margin(rows).reshape(-1, 1))[:, 1]

    def attribution(self, row):
        x = self.transform(row)
        if self.name == "logistic":
            raw = x[0] * self.estimator.coef_[0]
            intercept = self.estimator.intercept_[0]
        else:
            contributions = self.estimator.get_booster().predict(DMatrix(x), pred_contribs=True)[0]
            raw, intercept = contributions[:-1], contributions[-1]
        slope = float(self.calibrator.coef_[0, 0])
        effects = raw * slope
        return {
            "unit": "calibrated_log_odds",
            "method": "scaled_linear_contribution" if self.name == "logistic" else "tree_shap",
            "intercept": float(intercept * slope + self.calibrator.intercept_[0]),
            "features": sorted(
                [{"feature": name, "contribution": float(value)}
                 for name, value in zip(self.transformed_names, effects, strict=True)],
                key=lambda item: abs(item["contribution"]), reverse=True),
        }


def fit_model(name, columns, fit, cal) -> FittedModel:
    # Preprocessing fitted on the fit partition ONLY, including missing indicators.
    imputer = SimpleImputer(strategy="median", add_indicator=True, keep_empty_features=True)
    x = imputer.fit_transform(fit[columns])
    names = list(imputer.get_feature_names_out(columns))
    # sklearn preserves all-missing columns with keep_empty_features.
    scaler = StandardScaler().fit(x) if name == "logistic" else None
    if name == "logistic":
        model = LogisticRegression(C=.5, max_iter=2000, random_state=SEED)
        model.fit(scaler.transform(x), fit.target)
    elif name == "xgboost":
        model = XGBClassifier(n_estimators=150, max_depth=3, learning_rate=.035,
                              min_child_weight=8, subsample=.8, colsample_bytree=.8,
                              reg_lambda=5, reg_alpha=.5, objective="binary:logistic",
                              eval_metric="logloss", tree_method="hist", n_jobs=2, random_state=SEED)
        model.fit(x, fit.target)
    else:
        raise ValueError(name)
    # Platt scaling on an independent, chronologically later training partition.
    fitted = FittedModel(name, columns, imputer, scaler, model, LogisticRegression(C=1.0), names)
    fitted.calibrator.fit(fitted.margin(cal).reshape(-1, 1), cal.target)
    return fitted


def correlation(x, y, method="spearman"):
    x, y = np.asarray(x), np.asarray(y)
    mask = np.isfinite(x) & np.isfinite(y)
    x, y = x[mask], y[mask]
    if len(x) < 3 or np.ptp(x) == 0 or np.ptp(y) == 0:
        return None
    return finite((spearmanr if method == "spearman" else pearsonr)(x, y).statistic)


def evaluate(rows, prob):
    target = rows.target.to_numpy()
    return {
        "roc_auc": float(roc_auc_score(target, prob)) if len(np.unique(target)) == 2 else None,
        "accuracy": float(accuracy_score(target, prob >= .5)),
        "brier_score": float(brier_score_loss(target, prob)),
        "log_loss": float(log_loss(target, prob, labels=[0, 1])),
        "ic": correlation(prob, rows.forward_return),
        "n": len(rows),
        "positive_fraction": float(target.mean()),
    }


def paired_brier_interval(rows, base, full, asset, repetitions=500):
    """Block bootstrap paired improvement (baseline loss minus full loss).
    Resample consecutive trading-day-length blocks; descriptive uncertainty,
    not a guarantee and not corrected for multiple assets/horizons/models.
    """
    target = rows.target.to_numpy()
    diff = (base - target)**2 - (full - target)**2
    n = len(diff)
    block = min(24 if asset in CRYPTO_ASSETS else 10, n)
    result = {"brier_improvement": float(diff.mean()), "block_observations": block,
              "ci95": None, "repetitions": repetitions}
    if n < block * 5:
        return result
    rng = np.random.default_rng(SEED)
    stats = np.empty(repetitions)
    for i in range(repetitions):
        starts = rng.integers(0, n - block + 1, size=math.ceil(n / block))
        sample = (starts[:, None] + np.arange(block)).ravel()[:n]
        stats[i] = diff[sample].mean()
    result["ci95"] = np.quantile(stats, [.025, .975]).tolist()
    return result


def equity_metrics(curve, trades, asset):
    equity = np.array([1.] + [row["equity"] for row in curve])
    peak = np.maximum.accumulate(equity)
    drawdown = float((1 - equity / peak).max())
    marks = pd.Series(equity[1:], index=pd.to_datetime([row["timestamp"] for row in curve], utc=True))
    # Daily marked equity; include entry cost on the first observed day.
    if asset in CRYPTO_ASSETS:
        daily = marks.resample("D").last().ffill().dropna()
        annual = 365
    else:
        daily = marks.tz_convert("America/New_York").groupby(lambda t: t.date()).last()
        annual = 252
    returns = daily.pct_change()
    returns.iloc[0] = daily.iloc[0] - 1
    sd = returns.std(ddof=1)
    sharpe = finite(returns.mean() / sd * np.sqrt(annual)) if len(returns) > 1 and sd > 1e-12 else None
    return {"total_return_pct": float((equity[-1] - 1) * 100),
            "annualized_sharpe": sharpe, "max_drawdown_pct": drawdown * 100,
            "win_rate_pct": float(100 * np.mean([t["net_return"] > 0 for t in trades])) if trades else None,
            "total_trades": len(trades), "total_orders": len(trades) * 2,
            "daily_observations": len(daily)}


def simulate(data, start, end, probabilities, asset, *, use_volume_gate=True, buy_hold=False, desired_positions=None, exit_positions=None, min_hold_hours=0):
    """Long/flat, decision at t, execution at close of grid t+1 strictly after t.

    Missing prior-hour signal exits at next observed close; never fabricate
    prices during closure. Keep cash otherwise. Terminal liquidation is charged.
    """
    marks = data.loc[start:end].dropna(subset=["close"])
    marks = marks.loc[marks.price_close_at > start]
    if len(marks) < 2:
        raise ValueError("Backtest requires at least two observed prices")
    if min_hold_hours<0: raise ValueError("Minimum holding period must be nonnegative")
    fee,slippage=trading_cost(asset); cost=fee+slippage
    session_mode="equity_session_mode" in data and bool(data.equity_session_mode.iloc[0])
    cash, units, entry_cash, entry_time, entry_signal = 1., 0., None, None, None
    session_hold=0.
    trades, curve = [], []
    for i, (t, row) in enumerate(marks.iterrows()):
        decision = t - HOUR
        actual = row.price_close_at
        price = float(row.close)
        eligible = (decision >= start and actual > decision and decision in probabilities.index)
        # An immutable live capture may arrive after a short equity closing bar.
        # Never execute a signal at a quote observed before that signal existed.
        if eligible and "available_at" in data.columns:
            observed_at = data.loc[decision, "available_at"]
            eligible = pd.notna(observed_at) and observed_at < actual
        probability = float(probabilities.loc[decision]) if eligible else np.nan
        z = float(data.loc[decision, "volume_zscore"]) if eligible else np.nan
        if desired_positions is not None:
            signal = eligible and bool(desired_positions.get(decision, False))
        else:
            signal = eligible and probability > PROB_THRESHOLD and (not use_volume_gate or z > Z_THRESHOLD)
        terminal = i == len(marks)-1
        if units and session_mode:
            session_hold+=float(row.price_bar_minutes)/60
        held=session_hold if units and session_mode else float((actual-entry_time)/HOUR) if units else 0.
        if units and exit_positions is not None and not buy_hold:
            # An exit signal cannot break the minimum hold. The overall final
            # close is the sole mandatory liquidation exception.
            exit_signal = (eligible and bool(exit_positions.get(decision, True))) if session_mode else (not eligible or bool(exit_positions.get(decision, True)))
            wanted = not terminal and (held < min_hold_hours or not exit_signal)
        else:
            wanted = bool((buy_hold or signal) and not terminal)
        if units and not wanted:
            cash = units * price * (1 - cost)
            trades.append({"entry_at": iso(entry_time), "exit_at": iso(actual),
                           "signal_at": iso(entry_signal) if entry_signal is not None else None,
                           "net_return": float(cash / entry_cash - 1),
                           "hold_hours":held,"exit_reason":"terminal_liquidation" if terminal else "policy_exit"})
            units = 0.
        elif not units and wanted:
            entry_cash, entry_time = cash, actual
            entry_signal = None if buy_hold else decision
            units = cash * (1 - cost) / price
            cash = 0.
            session_hold=0.
        curve.append({"timestamp": iso(actual), "decision_at": iso(t),
                      "equity": float(cash + units * price), "position": int(units > 0)})
    metrics=equity_metrics(curve,trades,asset)
    # Same exact fills ignoring the fees/slippage, not a different backtest.
    gross=float(np.prod([(1+t["net_return"])/(1-cost)**2 for t in trades])-1)*100
    metrics.update({"same_fills_gross_return_pct":gross,"cost_drag_pct_points":gross-metrics["total_return_pct"],
                    "mean_hold_hours":float(np.mean([t["hold_hours"] for t in trades])) if trades else None})
    return {"metrics": metrics, "equity_curve": curve, "trades": trades}


def lead_lag(data, start, end):
    output = []
    for h in range(1, 9):
        ret = forward_returns(data, h)
        # Lead–lag endpoints must also land within the evaluation period.
        mask = (data.index >= start) & (data.index + h * HOUR <= end)
        x, y = data.loc[mask, "sentiment_index"], ret.loc[mask]
        valid = x.notna() & y.notna()
        output.append({"horizon_hours": h, "pearson_r": correlation(x, y, "pearson"),
                       "spearman_ic": correlation(x, y), "n": int(valid.sum())})
    return output


def forecast_window(asset, reference, decision, hours):
    target = reference + hours * HOUR
    if asset in CRYPTO_ASSETS:
        return "continuous_market"
    import exchange_calendars as xcals
    calendar = xcals.get_calendar("XNYS")
    session = pd.Timestamp(reference.tz_convert("America/New_York").date())
    if not calendar.is_session(session):
        return "outside_regular_session"
    if calendar.session_open(session) < reference < target <= calendar.session_close(session) and target > decision:
        return "within_regular_session"
    return "outside_regular_session"


def run_horizon(data, asset, hours):
    rows = labelled(data, hours)
    fit, cal, oos = chronological_split(rows)
    if not fit[SENTIMENT_FEATURES].notna().any().all():
        raise ValueError("At least one sentiment feature lacks all training observations; check archive coverage")
    # Latest available close can have no forward label; score it, never fit to it.
    latest = data.loc[data.close.notna()].iloc[[-1]]
    test_start = oos.index[0]
    test_end = oos.index[-1] + hours * HOUR
    comparison, signals, forecasts = {}, {}, {}
    # Predict all eligible observed decision rows through OOS, not just rows with
    # an eventually available target. Otherwise missing future data would gate trades.
    candidates = data.loc[test_start:test_end].dropna(subset=["close"])
    for name in ("logistic", "xgboost"):
        models = {}
        for version, columns in (("price_only", PRICE_FEATURES),
                                 ("price_sentiment", PRICE_FEATURES + SENTIMENT_FEATURES)):
            model = fit_model(name, columns, fit, cal)
            prob = model.predict(oos)
            models[version] = prob
            comparison[f"{name}_{version}"] = evaluate(oos, prob)
            signals[f"{name}_{version}"] = pd.Series(model.predict(candidates), index=candidates.index)
            if version == "price_sentiment":
                up = float(model.predict(latest)[0])
                forecasts[name] = {"as_of": iso(latest.index[0]), "reference_price_at": iso(latest.price_close_at.iloc[0]),
                                   "reference_price": float(latest.close.iloc[0]),
                                   "target_decision_at": iso(latest.index[0] + hours * HOUR),
                                   "target_reference_at": iso(latest.price_close_at.iloc[0] + hours * HOUR),
                                   "market_window_status": forecast_window(asset, latest.price_close_at.iloc[0], latest.index[0], hours),
                                   "upside_probability": up,
                                   "downside_probability": 1 - up,
                                   "calibration_slope": float(model.calibrator.coef_[0, 0]),
                                   "feature_attribution": model.attribution(latest)}
        comparison[f"{name}_incremental"] = paired_brier_interval(
            oos, models["price_only"], models["price_sentiment"], asset)
    comparison["training_prior"] = evaluate(oos, np.full(len(oos), fit.target.mean()))
    # Pre-declared XGBoost primary; logistic reported as robustness, never pick OOS winner.
    results = {}
    for name in ("logistic", "xgboost"):
        results[f"{name}_full"] = simulate(data, test_start, test_end,
                                          signals[f"{name}_price_sentiment"], asset)
        results[f"{name}_baseline"] = simulate(data, test_start, test_end,
                                              signals[f"{name}_price_only"], asset, use_volume_gate=False)
        results[f"{name}_baseline_matched_gate"] = simulate(data, test_start, test_end,
                                                           signals[f"{name}_price_only"], asset)
    results["buy_hold"] = simulate(data, test_start, test_end, pd.Series(dtype=float), asset, buy_hold=True)
    primary = comparison["xgboost_incremental"]
    base, full = comparison["xgboost_price_only"], comparison["xgboost_price_sentiment"]
    net_full = results["xgboost_full"]["metrics"]["total_return_pct"]
    net_baseline = results["xgboost_baseline_matched_gate"]["metrics"]["total_return_pct"]
    evidence = {
        "auc_delta": full["roc_auc"] - base["roc_auc"] if full["roc_auc"] is not None and base["roc_auc"] is not None else None,
        "net_return_delta_vs_matched_gate_pct_points": net_full - net_baseline,
        "net_return_delta_vs_buy_hold_pct_points": net_full - results["buy_hold"]["metrics"]["total_return_pct"],
        "brier_ci_excludes_zero_favourably": bool(primary["ci95"] is not None and primary["ci95"][0] > 0),
        "interpretation": "Single holdout; association and economic performance are evidence, not proof of persistent alpha.",
    }
    return {"horizon_hours": hours, "evidence": evidence, "split": {
                "train_fraction": .70, "labels_total": len(rows), "fit_n": len(fit),
                "calibration_n": len(cal), "oos_n": len(oos),
                "train_initial_n": int(len(rows)*.70),
                "purged_n": int(len(rows)*.70)-len(fit)-len(cal),
                "fit_end": iso(fit.index[-1]), "fit_last_label_at": iso(fit.label_end.max()),
                "calibration_start": iso(cal.index[0]), "calibration_last_label_at": iso(cal.label_end.max()),
                "oos_start": iso(test_start), "oos_last_label_decision": iso(oos.index[-1]),
                "oos_market_end": iso(test_end)},
            "metrics": comparison, "forecast": forecasts, "backtest": results,
            "oos_lead_lag": lead_lag(data, test_start, test_end),
            "oos_predictions": [{"timestamp": iso(t), "target": int(row.target),
                                 "forward_return": float(row.forward_return),
                                 **{k: float(s.loc[t]) for k,s in signals.items()}}
                                for t,row in oos.iterrows()]}


def walk_forward_partitions(rows, cutoff):
    """Fit, calibration, policy quantile: three disjoint strictly past slices."""
    history = rows.loc[(rows.index < cutoff) & (rows.label_end < cutoff)]
    n = len(history)
    a,b = int(n*.70),int(n*.85)
    if a==0 or b<=a or b>=n:
        raise ValueError("Insufficient pre-fold labelled training observations")
    cal_start,policy_start = history.index[a],history.index[b]
    fit = history.iloc[:a].loc[lambda x:x.label_end<cal_start]
    cal = history.iloc[a:b].loc[lambda x:x.label_end<policy_start]
    policy = history.iloc[b:]
    for name,part,minimum in (("fit",fit,MIN_FIT),("calibration",cal,12 if "equity_session_mode" in history and bool(history.equity_session_mode.iloc[0]) else MIN_CAL),("policy",policy,12 if "equity_session_mode" in history and bool(history.equity_session_mode.iloc[0]) else MIN_CAL)):
        if len(part)<minimum or (name!="policy" and part.target.nunique()!=2):
            raise ValueError(f"Walk-forward {name} slice too small or single-class at {cutoff}")
    return fit,cal,policy,n


def fold_policy(name, columns, fit, cal, policy):
    model=fit_model(name,columns,fit,cal)
    scores=model.predict(policy)
    return model,float(np.quantile(scores,WF_QUANTILE)),float(np.quantile(scores,WF_EXIT_QUANTILE))


def fold_model(name, columns, fit, cal, policy):
    model,entry,_=fold_policy(name,columns,fit,cal,policy)
    return model,entry


def conditional_eval(oos, signals):
    active=oos.posts_in_last_3h.ge(WF_ACTIVE_MIN)
    out={}
    for name,mask in (("all",pd.Series(True,index=oos.index)),("active",active),("silent",~active)):
        part=oos.loc[mask]
        out[name]={"n":len(part),"metrics":{k:evaluate(part,s.loc[part.index].to_numpy()) if len(part) else None
                                                  for k,s in signals.items()}}
    return out


def run_walk_forward_horizon(data,asset,hours,*,holdout_start=None):
    """90 calendar days then refit every 14 calendar days on expanding history."""
    if not set(COVERAGE_FEATURES).issubset(data):
        raise ValueError("Walk-forward requires completed hourly post_volume")
    rows=labelled(data,hours)
    earliest=data.index[0]+pd.Timedelta(days=WF_INITIAL_DAYS)
    start=earliest if holdout_start is None else pd.Timestamp(holdout_start)
    if start<earliest: raise ValueError("Fresh holdout needs at least 90 preceding calendar days")
    end=data.loc[data.close.notna()].index[-1]
    if start>=end or len(rows.loc[rows.index>=start])<MIN_OOS:
        raise ValueError("Need more than 90 days plus sufficient subsequent labelled data for walk-forward")
    models=("logistic","xgboost")
    sentiment_columns=walk_sentiment_features(data)
    variants=(("price_only",PRICE_FEATURES),("price_sentiment",PRICE_FEATURES+sentiment_columns))
    keys=[f"{name}_{version}" for name in models for version,_ in variants]
    parts={k:[] for k in keys}; threshold_parts={k:[] for k in keys}; exit_parts={k:[] for k in keys}
    fold_parts=[]; prior_parts=[]; records=[]; forecasts={}
    latest=data.loc[data.close.notna()].iloc[[-1]]
    cutoff=start
    while cutoff<=end:
        stop=cutoff+pd.Timedelta(days=WF_STEP_DAYS)
        candidates=data.loc[(data.index>=cutoff)&(data.index<stop)&(data.index<=end)].dropna(subset=["close"])
        if candidates.empty:
            cutoff=stop
            continue
        fit,cal,policy,n=walk_forward_partitions(rows,cutoff)
        if not fit[sentiment_columns].notna().any().all():
            raise ValueError("Missing sentiment features in the pre-fold fit slice")
        fold_id=len(records)+1
        fold_oos=rows.loc[(rows.index>=cutoff)&(rows.index<stop)]
        record={"fold_id":fold_id,"decision_start":iso(cutoff),"decision_end_exclusive":iso(stop),
                "last_scored_decision":iso(candidates.index[-1]),
                "fit_n":len(fit),"calibration_n":len(cal),"policy_n":len(policy),"known_train_n":n,
                "purged_n":n-len(fit)-len(cal)-len(policy),
                "fit_end":iso(fit.index[-1]),"fit_last_label_at":iso(fit.label_end.max()),
                "calibration_start":iso(cal.index[0]),"calibration_last_label_at":iso(cal.label_end.max()),
                "policy_start":iso(policy.index[0]),"policy_last_label_at":iso(policy.label_end.max()),
                "oos_n":len(fold_oos),"thresholds":{},"exit_thresholds":{}}
        for name in models:
            for version,columns in variants:
                key=f"{name}_{version}"
                model,q,q_exit=fold_policy(name,columns,fit,cal,policy)
                p=model.predict(candidates)
                parts[key].append(pd.Series(p,index=candidates.index))
                threshold_parts[key].append(pd.Series(q,index=candidates.index))
                record["thresholds"][key]=q
                exit_parts[key].append(pd.Series(q_exit,index=candidates.index))
                record["exit_thresholds"][key]=q_exit
                if version=="price_sentiment" and latest.index[0] in candidates.index:
                    up=float(model.predict(latest)[0])
                    forecasts[name]={"as_of":iso(latest.index[0]),"reference_price_at":iso(latest.price_close_at.iloc[0]),
                        "reference_price":float(latest.close.iloc[0]),
                        "target_decision_at":iso(latest.index[0]+hours*HOUR),
                        "target_reference_at":iso(latest.price_close_at.iloc[0]+hours*HOUR),
                        "market_window_status":forecast_window(asset,latest.price_close_at.iloc[0],latest.index[0],hours),
                        "upside_probability":up,"downside_probability":1-up,
                        "calibration_slope":float(model.calibrator.coef_[0,0]),"feature_attribution":model.attribution(latest),
                        "policy_threshold":q,"exit_policy_threshold":q_exit,"trained_before":iso(cutoff)}
        fold_parts.append(pd.Series(fold_id,index=candidates.index))
        prior_parts.append(pd.Series(float(fit.target.mean()),index=candidates.index))
        records.append(record)
        cutoff=stop
    signals={k:pd.concat(v) for k,v in parts.items()}
    thresholds={k:pd.concat(v) for k,v in threshold_parts.items()}
    exit_thresholds={k:pd.concat(v) for k,v in exit_parts.items()}
    fold_index=pd.concat(fold_parts)
    oos=rows.loc[(rows.index>=start)&rows.index.isin(fold_index.index)]
    if len(oos)<MIN_OOS or not oos.index.is_unique:
        raise ValueError("Insufficient or duplicate OOS decisions")
    comparison={k:evaluate(oos,s.loc[oos.index].to_numpy()) for k,s in signals.items()}
    for name in models:
        comparison[f"{name}_incremental"]=paired_brier_interval(oos,
            signals[f"{name}_price_only"].loc[oos.index].to_numpy(),
            signals[f"{name}_price_sentiment"].loc[oos.index].to_numpy(),asset)
    prior=pd.concat(prior_parts)
    comparison["training_prior"]=evaluate(oos,prior.loc[oos.index].to_numpy())
    results={}
    for name in models:
        base=f"{name}_price_only"; full=f"{name}_price_sentiment"
        act=data.posts_in_last_3h.reindex(signals[full].index).ge(WF_ACTIVE_MIN)
        full_wanted=signals[full].gt(thresholds[full])&act
        base_wanted=signals[base].gt(thresholds[base])
        full_exit=signals[full].lt(exit_thresholds[full])|~act
        base_exit=signals[base].lt(exit_thresholds[base])
        for suffix,key,wanted,exit_signal in (("full",full,full_wanted,full_exit),
                    ("baseline",base,base_wanted,base_exit),
                    ("baseline_matched_gate",base,base_wanted&act,base_exit|~act)):
            results[f"{name}_{suffix}"]=simulate(data,start,end,signals[key],asset,
                        desired_positions=wanted,exit_positions=exit_signal,min_hold_hours=hours)
    results["buy_hold"]=simulate(data,start,end,pd.Series(dtype=float),asset,buy_hold=True)
    base,full=comparison["xgboost_price_only"],comparison["xgboost_price_sentiment"]
    ret=results["xgboost_full"]["metrics"]["total_return_pct"]
    primary=comparison["xgboost_incremental"]
    initial=records[0]
    return {"horizon_hours":hours,
            "evidence":{"auc_delta":full["roc_auc"]-base["roc_auc"] if full["roc_auc"] is not None and base["roc_auc"] is not None else None,
                "net_return_delta_vs_matched_gate_pct_points":ret-results["xgboost_baseline_matched_gate"]["metrics"]["total_return_pct"],
                "net_return_delta_vs_buy_hold_pct_points":ret-results["buy_hold"]["metrics"]["total_return_pct"],
                "brier_ci_excludes_zero_favourably":bool(primary["ci95"] is not None and primary["ci95"][0]>0),
                "interpretation":"Retrospective expanding walk-forward on previously inspected archive; confirm on a new frozen period."},
            "split":{"train_fraction":None,"labels_total":len(rows),"fit_n":initial["fit_n"],
                "calibration_n":initial["calibration_n"],"oos_n":len(oos),"train_initial_n":initial["known_train_n"],
                "purged_n":initial["purged_n"],"fit_end":initial["fit_end"],"fit_last_label_at":initial["fit_last_label_at"],
                "calibration_start":initial["calibration_start"],"calibration_last_label_at":initial["calibration_last_label_at"],
                "oos_start":iso(start),"oos_last_label_decision":iso(oos.index[-1]),"oos_market_end":iso(end)},
            "walk_forward":{"initial_days":WF_INITIAL_DAYS,"step_days":WF_STEP_DAYS,"quantile":WF_QUANTILE,
                "active_min_posts":WF_ACTIVE_MIN,"folds":records,"split_summary_scope":"first_fold",
                "exit_quantile":WF_EXIT_QUANTILE,"min_hold_hours":hours},
            "conditional_metrics":conditional_eval(oos,signals),
            "metrics":comparison,"forecast":forecasts,"backtest":results,"oos_lead_lag":lead_lag(data,start,end),
            "oos_predictions":[{"timestamp":iso(t),"target":int(row.target),"forward_return":float(row.forward_return),
                "fold_id":int(fold_index.loc[t]),"posts_in_last_3h":int(row.posts_in_last_3h),
                "active_social":bool(row.posts_in_last_3h>=WF_ACTIVE_MIN),
                **{k:float(s.loc[t]) for k,s in signals.items()}} for t,row in oos.iterrows()]}


def export_market_history(data):
    """Last seven days of aggregate observations; no private raw texts."""
    columns = ["close", "sentiment_index", "sentiment_momentum", "volume_zscore",
               "sentiment_weight_sum", "sentiment_weighted_score_sum", "sentiment_unweighted_score_sum", *COVERAGE_FEATURES]
    return [
        {"timestamp":iso(t), "price_close_at":iso(row.price_close_at) if pd.notna(row.price_close_at) else None,
         "post_volume":int(row.post_volume) if "post_volume" in row and pd.notna(row.post_volume) else None,
         **{col:finite(row[col]) if col in row and pd.notna(row[col]) else None for col in columns}}
        for t,row in data.tail(168).iterrows()
    ]


def run(path, asset, mode="walk_forward", *, holdout_start=None):
    if mode not in ("static","walk_forward"):
        raise ValueError("Unknown validation mode")
    data = build_model_features(load_features(path, asset))
    if holdout_start is not None and (mode!="walk_forward" or pd.Timestamp(holdout_start)<=FROZEN_ARCHIVE_END):
        raise ValueError("Fresh holdout must start at or after the frozen archive end")
    provenance = str(data.post_data_kind.iloc[0])
    manifest_path = path.with_suffix(".json")
    manifest = json.loads(manifest_path.read_text()) if manifest_path.exists() else None
    if manifest and manifest.get("asset") != asset:
        raise ValueError("Manifest asset disagrees with Parquet")
    with path.open("rb") as handle:
        digest = hashlib.file_digest(handle, "sha256").hexdigest()
    fee,slippage=trading_cost(asset)
    output = {"schema_version": "pulse.quant.v1", "asset": asset,
              "market_regime": "CRYPTO" if asset in CRYPTO_ASSETS else "US_EQUITIES",
              "data_kind": provenance, "data_sha256": digest,
              "data_start": iso(data.index[0]), "data_end": iso(data.index[-1]),
              "generated_at": iso(pd.Timestamp.now(tz="UTC")),
              "forecast_status": "historical_as_of_not_live", "primary_model": "xgboost",
              "price_reference": {"exact_close_rows": int(data.price_close_at.eq(data.index.to_series()).sum()),
                                  "observed_close_rows": int(data.close.notna().sum())},
              "methodology": {"fee_per_side": fee, "slippage_per_side": slippage, "total_cost_per_side": fee+slippage,
                              "upside_threshold": PROB_THRESHOLD, "volume_zscore_threshold": Z_THRESHOLD,
                              "execution": "next_hour_observed_close; missing_signal_flat; forced_terminal_exit",
                              "annualization": "daily_returns_365_crypto_252_equity; zero_risk_free",
                              "price_features": PRICE_FEATURES, "sentiment_features": SENTIMENT_FEATURES,
                              "calibration": "independent_trailing_training_sigmoid",
                              "attribution": "additive_calibrated_log_odds_not_causal",
                              "source_limit": "Point-in-time archive coverage, corporate actions and NLP accuracy require independent audit."},
              "source_manifest": manifest,
              "market_history": export_market_history(data),
              "horizons": {f"{h}h": (run_walk_forward_horizon(data,asset,h,holdout_start=holdout_start) if mode=="walk_forward" else run_horizon(data,asset,h)) for h in HORIZONS}}
    if mode=="walk_forward":
        output["validation_method"]="expanding_walk_forward"
        output["methodology"].update({"upside_threshold":None,"volume_zscore_threshold":None,
                                      "sentiment_features":walk_sentiment_features(data),
                                      "calibration":"independent_chronological_fit_calibration_and_policy",
                                      "entry_rule":"fold_training_Q90_strictly_above_and_posts_last_3h_gte_3",
                                      "exit_rule":"fold_training_Q75_strictly_below_or_social_silent_after_horizon_min_hold",
                                      "initial_training_days":WF_INITIAL_DAYS,"refit_every_days":WF_STEP_DAYS})
    if "equity_session_mode" in data and bool(data.equity_session_mode.iloc[0]):
        output["methodology"]["execution"]="next_hour_observed_close; hold_through_closure_until_fresh_signal; min_hold_regular_trading_hours; forced_terminal_exit"
    if holdout_start is not None:
        output["fresh_holdout"]={"start":iso(holdout_start),"end":iso(data.index[-1]),"protocol":"locked_expanding_walk_forward_v1"}
        for horizon in output["horizons"].values():
            horizon["evidence"]["interpretation"]="Predeclared fresh-window OOS evaluation; not evidence of persistent alpha without replication."
    return output


def write_json(output, path):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=path.name, suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(output, handle, allow_nan=False, indent=2)
            handle.write("\n")
        os.replace(tmp, path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    group=p.add_mutually_exclusive_group(required=True)
    group.add_argument("--asset", choices=ASSETS)
    group.add_argument("--assets", nargs="+",help="all or selected tickers")
    p.add_argument("--input", type=Path, help="Defaults to exports/processed_features_ASSET.parquet")
    p.add_argument("--output-dir", type=Path, default=Path("exports"))
    p.add_argument("--mode",choices=("walk_forward","static"),default="walk_forward",help="Use static only to reproduce legacy research")
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO)
    if args.assets:
        if args.input or args.mode!="walk_forward": p.error("Batch validation requires per-asset feature artifacts and walk-forward mode")
        from run_universe_validation import run_batch
        return run_batch(resolve_assets(args.assets),args.output_dir,reuse_features=True)
    path = args.input or Path("exports") / f"processed_features_{args.asset}.parquet"
    output = run(path, args.asset, mode=args.mode)
    for h, result in output["horizons"].items():
        print(f"\n{args.asset} | {h} | {output['data_kind']} | OOS only")
        table = {k:v for k,v in result["metrics"].items() if not k.endswith("_incremental")}
        print(pd.DataFrame(table).T.to_string(float_format=lambda x: f"{x:.5f}"))
        print("\nPaired Brier improvement (positive favours sentiment):")
        for name in ("logistic", "xgboost"):
            print(name, result["metrics"][f"{name}_incremental"])
        print("\nNet-of-cost trading:")
        print(pd.DataFrame({k:v["metrics"] for k,v in result["backtest"].items()}).T.to_string(
            float_format=lambda x: f"{x:.4f}"))
    destination = args.output_dir / f"pulse_output_{args.asset}.json"
    write_json(output, destination)
    LOG.info("Saved %s", destination)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
