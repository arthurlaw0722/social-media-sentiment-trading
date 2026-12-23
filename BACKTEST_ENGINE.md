# Hourly quantitative research and validation

This engine consumes the actual output of [the NLP pipeline](NLP_PIPELINE.md). It is independent of the current React simulation and does not change its UI. No order execution, network access or API key is needed.

## Run

Python 3.12, in the same environment as the feature pipeline:

```bash
python -m pip install -r requirements-backtest.txt
python backtest_engine.py --asset BTC
python backtest_engine.py --asset NVDA --input exports/processed_features_NVDA.parquet
```

With no explicit input it reads `exports/processed_features_ASSET.parquet` and writes `exports/pulse_output_ASSET.json` (or specify `--output-dir`). Both model families, both ablations and both horizons run in one invocation. Provide several months of continuous data including the first seven days of volume-feature warm-up, especially for equities. Exact four-hour equity labels are sparse. Insufficient training/calibration/test rows or single-class fit/calibration is an explicit error, not a synthetic fallback. Data licensed for research must remain in permitted environments.

## Default: expanding walk-forward

The CLI and Python `run()` now default to the walk-forward method. For comparison with older short samples and the frozen [static study](VALIDATION_REPORT_STATIC.md), the following original method remains available with `--mode static` or `run(path, asset, mode="static")`.

- First 90 calendar days, expanding refit every 14 calendar days, final partial block included. For each 1h/4h task, only outcomes strictly before the refit cutoff enter training. Split the known labels chronologically 70% fit / 15% calibration / 15% policy, purging overlapping outcomes at each partition boundary. Fit scalers, imputation and model only on fit; calibrate on calibration; set each model's Q90 probability from the separate trailing policy slice. No test data determines the policy.
- `hours_since_last_post` is elapsed completed-hour time since last observed clean post bucket. `decayed_sentiment = last_observed_score * 2^(-age/4)`, where score = (sentiment_index-50)/50; before any observation neutral 0 and missing age. `posts_in_last_3h` is the sum of cleaned counts in the three latest completed buckets. No future fill or exact post timestamps invented.
- Both model variants share OOS decision timestamps. Evaluate pooled all hours, active (≥3 clean posts/3h) and silent/low (<3). Thresholds are strictly exceeded, not forced trade counts. For full model and matched-gate baseline, require active; pure price-only comparator does not use the gate. Positions carry across folds, use next observed close, and liquidate once at the end; every entry/exit costs 15 bps.
- The v1 JSON schema accepts old static artifacts and optional new `walk_forward`, `conditional_metrics`, forecast policy threshold/refit timestamp, and OOS fold/coverage fields. Static threshold and train-fraction fields are null in walk-forward mode because a single number would misrepresent the method. `split` summarizes the initial fit/calibration partition, while fold metadata records all later partitions and thresholds.
- Earlier static results were already viewed, so the current historical reanalysis is exploratory even though each new fold is chronologically held out; validate a later independent dataset before claiming incremental alpha.

## Legacy static 70/30 method

For each 1h and 4h horizon, positive direction means `close[t+h] > close[t]`; equality is class 0. The target requires a valid endpoint at precisely the specified elapsed time (no filling a missing candle with Friday/Monday). Timestamped equity source closes can be :30 and are assigned to the next UTC decision boundary. The target is then measured from the actual source-close price to its matching source-close price h hours later, with the future observation strictly after the decision. The reference time is exported so this is not represented as an exact UTC-hour close. Use finer price bars if an exact UTC-hour target is essential.

- Price-only: 1h/2h/4h/24h backward returns, trailing 6/24h return standard deviations, log-volume and volume relative to past 24h.
- Price + sentiment: the same price inputs and `sentiment_index`, `sentiment_momentum`, `sentiment_polarization` and `volume_zscore`.
- Missing observations are not forward filled. Median imputation and missingness indicators are fitted on the earlier fit partition alone. Return lags require matching elapsed source-close times.
- First 70% of valid labelled decisions, chronologically, is the training partition. Its trailing 20% is reserved for sigmoid calibration; earlier 80% fits the models. Labels whose outcomes reach either subsequent partition's start are purged. Preprocessing, StandardScaler (logistic only), regularized logistic (C=.5), shallow depth-3 regularized XGBoost (150 trees), and calibration never see the final 30%. Fixed parameters; XGBoost is the declared primary model, logistic a robustness check. No picking the OOS winner.
- Both model variants use identical test observations. AUC, accuracy at .5, Brier score and Spearman IC against realized forward returns are printed, with a training-prevalence constant comparator. Null means the statistic is undefined (e.g. single-class AUC). Paired moving-block bootstrap gives a descriptive 95% interval for Brier loss improvement (positive favors sentiment); short series report no interval. Observations overlap at longer horizons, so naive independent-sample significance is inappropriate.
- OOS Pearson r and Spearman IC compare current sentiment with cumulative forward returns at exact horizons 1–8h, with endpoints inside the evaluation period.

Probability calibration follows [scikit-learn's independent calibration guidance](https://scikit-learn.org/stable/modules/calibration.html). Tree attributions use [XGBoost's raw-margin contributions](https://xgboost.readthedocs.io/en/stable/python/python_api.html); linear contributions use standardized features × coefficients. Multiply by the calibration slope and add the calibrated intercept: these sum to calibrated log-odds, not probability percentage points or causal effects.

## Execution and metrics

- Long if calibrated full-model upside > .58 **and** observed social-volume Z > 1.5; otherwise flat. Signal at decision t can only execute at the observed close assigned to the next hourly boundary, strictly after t. This deliberately sacrifices the first subsequent return rather than claiming a fill at the decision price. Rebalance hourly for either forecast horizon; horizons describe targets, not required holding times.
- No prices are fabricated during market closure. Existing position remains exposed until next observable close; an unavailable/stale prior-hour signal exits then. Signals are generated for all observed OOS decision prices, including rows without a known future label. Future label availability cannot gate trades. Every simulation starts flat and liquidates its final position. Both model families have the same long/flat backtest, and buy-and-hold enters at the first available OOS execution close and exits at the same terminal close.
- Each entry/exit applies 0.10% fee + 0.05% slippage, multiplicatively to traded notional (15 bps per side). No leverage or shorts. Compare pure price-only strategy (no social gate) and the price-only model under the identical social-volume gate to isolate the added model features. Buy-and-hold is also net of costs.
- Total return is cumulative net change; drawdown is positive peak-to-trough percentage, including initial equity of 1; win rate counts profitable closed round trips net of cost; total trades counts round trips, total orders counts each side. Daily equity returns give annualized Sharpe at zero risk-free, sqrt(365) for crypto UTC days, sqrt(252) for observed NY equity session dates; missing equity sessions are not fabricated. Report null Sharpe if zero variance, null win rate if no trades. Check provider coverage and corporate actions before research.
- A higher AUC or positive IC alone does not establish tradable alpha. Inspect Brier lift/uncertainty, net return versus matched gate and buy-and-hold, number of trades, drawdown, and repeated frozen holdouts across different regimes/assets. One test is not proof of persistence. Synthetic inputs never establish real-world alpha. A model with no trades is a legitimate result.

## JSON API contract (pulse.quant.v1)

The file is strict JSON (no NaN/Infinity), replaced atomically. [JSON Schema](pulse_output.schema.json) describes the public interface for a React or FastAPI consumer. Values are decimals for probabilities/returns, percentages only where the field name ends in `_pct` or `_pct_points`. Key fields:

| Key | Contents |
| --- | --- |
| `schema_version, asset, market_regime, data_kind` | version, asset, market and provenance |
| `data_sha256, data_start, data_end, generated_at` | reproducibility and data freshness |
| `forecast_status` | historical as-of, not a live feed |
| `horizons.1h` / `horizons.4h` | independently trained models and evaluation |
| `split` (within horizon) | fit/calibration endpoints, OOS boundaries, counts and purge |
| `metrics` | four model vectors, training prior, paired Brier lift/interval |
| `forecast.xgboost` / `forecast.logistic` | latest observed reference price, as-of and target timestamps, regular-session eligibility, calibrated upside/downside and signed feature contributions |
| `backtest.*` | strategy metrics, timestamped normalized equity, positions and net round-trip ledger |
| `oos_lead_lag` | 8 exact-horizon correlations and sample sizes |
| `oos_predictions` | chronological probabilities, targets and realized forward returns, for audit/reliability charts |
| `evidence` | paired AUC and economic deltas, not a profitability declaration |

The latest probability is produced by the frozen training/calibration artifact using the newest observed price row, not refitted using test labels. It is not real-time unless a production point-in-time feed and appropriate model refresh are implemented later. Equity forecast windows are checked against the XNYS regular-session calendar; if outside the session the probability remains an illustrative model output, not a tradable forecast. The JSON has its own version and is not yet wired to the simulated terminal. Keep research exports private unless data and model licenses permit redistribution.

## Verification

```bash
python -m pip install pytest jsonschema
python -m pytest tests/test_backtest_engine.py -q
```

Tests generate deterministic labelled synthetic fixture Parquet using the actual NLP aggregation function. They exercise both market regimes, interval alignment, chronological purges, prefix invariance, preprocessing, cost accounting, no-trade outcomes, both horizons and model families, attribution additivity, and strict JSON export. They validate software mechanics, not financial alpha.

The exporter also includes the final 168 hourly aggregate market rows in optional `market_history`, allowing the [FastAPI service](API_SERVER.md) to serve chart data from JSON alone. POST inference separately needs matching Parquet to reconstruct the frozen models.

The current default expanding policy uses Q90 entry and Q75 exit thresholds from the pre-fold policy slice. A position cannot exit before the forecast horizon's minimum holding period except forced end-of-study liquidation. After minimum age, exit below Q75 or inactive social attention; the pure price-only comparator ignores the social gate. Costs stay at 15 bps/side, fills use next observed close, positions carry across folds. Gross same-fill return and cost drag quantify friction without changing the fills. Forecasts, conditional ablation and model training remain identical on the frozen cohort. See [execution upgrade and fresh-holdout protocol](REAL_VALIDATION.md).
