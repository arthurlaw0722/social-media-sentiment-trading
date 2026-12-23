# Real historical validation runner

Run the actual BTC/ETH study once from an authorized, timestamped archive, using the existing NLP and OOS engine. This is an offline research command, not a live trading strategy. Requires Python 3.12 and the dependencies in the existing API/research requirements (see [NLP setup](NLP_PIPELINE.md) for CPU PyTorch installation).

```bash
python -m pip install -r requirements-api.txt
python run_real_validation.py --months 6 --device auto
```

Optional `--dataset`, `--revision`, `--config`, `--end` (exclusive UTC hour), `--months 3..6`, `--model-revision`, `--batch-size`, `--threads`, `--output-dir`, `--report`. The default dataset is the real timestamped [StephanAkkerman/financial-tweets-crypto](https://huggingface.co/datasets/StephanAkkerman/financial-tweets-crypto), not the unavailable suggested repository name. Undated evaluation datasets cannot be aligned to a price history and will be rejected.

- Stream the archive once for BTC and ETH. Normalize supported text/timestamp aliases and numeric epochs; match ticker tags or text mentions. Use the latest known publication/first-availability/edit timestamp, exclude retweets/quotes with ambiguous availability, never use future prices or current engagement metadata. Freeze the dataset and classifier revisions. Default window: last six calendar months of observed asset-matched data; explicit end can freeze the study regardless of future source growth. Align the actual earliest/latest selected available posts to their enclosing UTC hourly boundaries. Both assets must span at least roughly three months and have no gap above 14 days; report actual hours/days of coverage rather than claim a complete social firehose.
- Download matching Binance public 1h spot candles using the existing 1,000-candle paginated ccxt adapter. Verify every expected closing timestamp before evaluation; do not fill missing quotes. Apply existing spam filter, CryptoBERT plus slang pipeline, using one reused tokenizer/model and per-asset batches. Only non-identifying aggregate features and supported provenance are written. 
- Use the engine with an initial 90-calendar-day training window, expanding 14-day refits, and strictly disjoint purged fit/calibration/policy splits. Add hourly post age (null before first observed post), 4h exponential sentiment decay to neutral, and trailing three-hour clean count. The full model uses those plus existing sentiment features. Evaluate both models on identical all/active/silent OOS decisions. Use the 90th percentile of calibrated probabilities on the trailing independent policy slice per model/fold; enter strictly above Q90 and ≥3 posts/3h for full and matched-gate baseline. Execute next hourly close, 15 bps per side, continuous equity over folds. No thresholds fitted on the test block.
- Add log-loss and paired tests: compute paired daily average log-loss improvement (price-only loss minus full loss), and daily net return improvement (full strategy minus price-only strategy with identical social-volume gate). Circular moving-block bootstrap, seven-day blocks, centered null, 4,999 draws and one-sided positive-lift p-value. Suppress fragile estimates with fewer than 28 days; zero/constant edge does not become a significant finding. Holm correction across eight predeclared comparisons per outcome (two markets × two horizons × two models), accounting for model/horizon multiplicity. The economic test is an incremental net-return test, not a formal risk-factor-adjusted alpha intercept. See [time-series block bootstrap documentation](https://arch.readthedocs.io/en/stable/bootstrap/timeseries-bootstraps.html).
- Volatility regime is determined from the previous complete UTC week, using a threshold learned from completed pre-OOS weeks only. Compare both models' scores and strategy net returns by regime; not a new strategy that selectively trades regimes. No significant result guarantees persistent alpha.

## Artifacts and API

- `VALIDATION_REPORT.md`: actual cohort statistics, OOS ablations, active/silent conditional AUC, IC and paired log-loss tests, fold threshold audit, bootstrap p-values, net trading metrics, high/low volatility breakdown, conditional interpretation. Generated only after both assets finish.
- `data/pulse_real_BTC.json`, `data/pulse_real_ETH.json`: validated pulse.quant.v1 JSON with optional validation evidence.
- Byte-equivalent `data/pulse_output_BTC.json` and `data/pulse_output_ETH.json`: canonical FastAPI filenames; no manual renaming required.
- `data/processed_features_*.parquet` and corresponding manifests: required for on-demand conditional model inference. Generated JSON/Parquet remain local by default; verify market data and archive redistribution terms before publishing detailed outputs.

Run `PULSE_DATA_DIR=data python -m uvicorn api_server:app --host 127.0.0.1 --port 8000`; request `/api/v1/pulse/BTC?timeframe=7D` or ETH. The existing React client can consume this endpoint. The deployed simulator is intentionally not rewired until the data/real research integration is reviewed; no public server is started by this command. The validation results are historical rather than present-time market forecasts.

```bash
python -m pytest tests/test_real_validation.py tests/test_backtest_engine.py tests/test_nlp_pipeline.py tests/test_api_server.py -q
```

Tests are synthetic mechanics tests. They are not the actual empirical study.

Use `--reuse-features` to explicitly rerun only model validation/reporting from both frozen local real-data Parquet files and matching manifests. It rejects inconsistent cohort IDs, model revision, source, timestamps and absent hourly prices. It never silently substitutes a previous cache for a requested new acquisition.

The original [static study](VALIDATION_REPORT_STATIC.md) used the same archive; the new walk-forward design is retrospective. Freeze it before collecting new out-of-period data. An active-hour predictive improvement is not sufficient evidence of tradable alpha after costs. Conditional p-values use day-block resampling preserving zero-coverage days, with separate Holm correction.

## Locked execution-friction upgrade

The predeclared Q90 entry / Q75 exit policy and holding period change only execution, not forecasts or fit parameters. After entry, hold for at least the prediction horizon (4h for 4H; 1h for 1H); then close if calibrated probability is strictly below Q75, the social gate becomes inactive, or no valid prior signal exists. Pure price-only baseline does not use the social gate. Terminal liquidation is the only hold exception. All policies use the next observable close, 15 bps per side. Both quantiles are computed per model/fold on the same independent pre-OOS policy slice. Gross same-fill returns and cost drag are reported separately. The earlier [walk-forward report](VALIDATION_REPORT_WALK_FORWARD_V1.md) is preserved; the updated report is a retrospective structural comparison, not new independent evidence.

For a **new independent evaluation**, first choose a fixed interval strictly after 2026-10-21 16:00 UTC, at least 14 days long, with at least 90 days of preceding feature context. Provide a new archived dataset revision with both BTC/ETH posts through the requested end. Example syntax (replace the revision and dates with verified coverage):

```bash
python run_real_validation.py --fresh-holdout \
  --dataset <timestamped-dataset> --revision <40-character-commit-sha> \
  --holdout-start <UTC-start> --end <UTC-end> --output-dir data/fresh-study
```

The runner reserves `FRESH_HOLDOUT_LOCK.json` before acquisition (configuration, code hashes, dataset and pinned classifier revision), rejects previously viewed dates and changed locks, runs the existing expanding refits and leaves the lock completed once results are written. It refuses rerunning a completed/partially written evaluation in that directory. A failed acquisition may be retried only under the identical lock. A separate folder prevents overwriting prior research; a lock is not a guarantee against deliberate external re-testing. Do not choose a new window or parameters based on its result. The existing timestamped archive ends on 21 October 2026; no fresh empirical result is claimed here.
