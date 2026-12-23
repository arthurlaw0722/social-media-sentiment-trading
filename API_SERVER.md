# Market Pulse API

A separate FastAPI service for precomputed hourly research output and on-demand text inference. The original React terminal styling is preserved. GitHub Pages cannot host the Python server. The [typed browser client](web/src/api/pulseClient.ts) loads real empirical data through FastAPI locally or derived static snapshots on Pages.

## Start locally

Python 3.12. Install into the research environment (for Linux CPU-only PyTorch, see [NLP setup](NLP_PIPELINE.md)).

```bash
python -m pip install -r requirements-api.txt
# When you have a timestamped dataset:
python nlp_pipeline.py --asset BTC --start 2026-07-01 --end 2026-10-01
python backtest_engine.py --asset BTC
python -m uvicorn api_server:app --host 127.0.0.1 --port 8000
```

Choose dates with authorized post and price coverage. Use multiple months of data; this command does not guarantee the archive covers every hour. Repeat ingestion/backtest for each required asset. All files are read from `data/` by default; override with `PULSE_DATA_DIR`. The API never downloads historical data or writes a new research artifact on a request. First model inference may download pinned, non-executable safetensor weights and reconstruct the two frozen XGBoost models from matching Parquet; later requests reuse them. Set `PULSE_NLP_DEVICE=cpu` to force CPU.

The default CORS origin allowlist includes Arthur's GitHub Pages origin and local Vite origins. Set comma-separated `PULSE_CORS_ORIGINS` as needed ([FastAPI CORS documentation](https://fastapi.tiangolo.com/tutorial/cors/)). No credentials/cookies. The default bind is local-only. For remote deployment use HTTPS, authentication, request body/rate limits and an appropriate reverse proxy; CORS itself is not authentication. FinBERT licensing and upstream archive terms must permit the intended use. Do not upload raw posts, weights, credentials or private datasets to GitHub Pages.

## GET /api/v1/pulse/{asset}?timeframe=24H

```bash
curl 'http://127.0.0.1:8000/api/v1/pulse/BTC?timeframe=24H'
```

Supported assets: BTC, ETH, SOL, BNB, XRP, NVDA, TSLA, AAPL, MSFT, AMD. Timeframes: 1H, 4H, 24H, 7D.

Reads and validates `pulse_output_ASSET.json` against [pulse.quant.v1](pulse_output.schema.json). The latest version embeds the trailing 168 hourly aggregate market observations so this GET can work from JSON alone. Older exports without embedded history use the matching Parquet if available, otherwise dashboard chart is null. The response preserves original model forecasts, OOS metrics, lead-lag statistics and provenance, with the optional `window` and `dashboard` objects:

- Window is anchored to the latest **dataset** hour, not wall-clock time. Array rows (market observations, equity curves, OOS predictions, trade exits) use `(start, end]`. Equity curve values remain normalized to the original OOS start. No rebasing or changing test metrics when a display window is selected.
- Dashboard frames use the existing UI's field names, epoch milliseconds and hourly granularity. Price and sentiment gaps remain null. Latest calibrated forecast is under `horizons.1h.forecast.xgboost` and `horizons.4h.forecast.xgboost`, not the client-side heuristic.
- The aggregate files do not retain original social texts, platform-level catalyst counts or rejected per-hour counts. Events/themes are empty, those counts are null, and capability flags tell the UI to disable unsupported filters. The full archive spam totals remain in the NLP provenance manifest. No fake social feed is inserted.
- If both JSON and Parquet are present, their SHA-256 fingerprints must match. Files replaced during a request are rejected; validated snapshots are cached until changed.

## POST /api/v1/predict/live

```bash
curl -X POST 'http://127.0.0.1:8000/api/v1/predict/live' \
  -H 'Content-Type: application/json' \
  -d '{"asset":"BTC","text":"Bitcoin whale alert as spot demand rises"}'
```

This requires matching Parquet and classifier provenance with a pinned model revision. It normalizes and spam-checks the new text, routes to CryptoBERT/FinBERT, applies the same slang overrides as the training pipeline and uses domain-specific catalyst tagging (keyword rules, not a causal claim). It rejects spam (422); archive-wide text de-duplication is not possible from aggregate exports. Raw request text is not persisted or returned. New author has unit weight because no point-in-time influence metadata is supplied.

The feature row is recomputed by injecting the new text into the latest **priced** historical hour as a stateless counterfactual, using exact weighted sums, EMA, polarization and previous-168-hour volume Z. The frozen XGBoost model and training-only sigmoid calibration are reconstructed once from the original partition and checked against the exported baseline probabilities before scoring. Neither the input text nor holdout labels retrain anything. A legacy weighted Parquet lacking sufficient statistics must be regenerated; legacy unit-weight data with confirmed zero weighted posts are reconstructible.

Response version `pulse.live.v1`: immediate text-level `sentiment_score` [-1,1], `sentiment_index` [0,100], polarity, catalyst tag, pinned NLP model; `updated_features`; calibrated `forecasts.1h` and `forecasts.4h` with upside/downside, baseline probability and change, target time, session status and additive feature attribution. It also returns `snapshot_as_of`, reference-price timestamp, snapshot age and `live_market_forecast: false`. A text arriving today cannot truthfully change a previously closed historical candle; this delivers a **live NLP / conditional model scenario**, not an actual current-market forecast. To enable genuine live price prediction, ingest and finalize current posts and OHLCV using the same point-in-time pipeline. No fabricated current quotes or price probability.

## API errors and tests

- 404: unsupported asset or missing calibrated JSON.
- 409: missing matching Parquet/pinned provenance, inconsistent artifacts, unsupported old weighted data, or synthetic data.
- 422: unsupported timeframe/body, invalid or spam text.
- 429: inference capacity busy.
- 503: corrupt/changing data, unavailable model or non-reproducible calibration.

Synthetic data is rejected by default. Set `PULSE_ALLOW_SYNTHETIC=1` only for explicitly labelled local development fixtures.

```bash
python -m pip install pytest httpx
python -m pytest tests/test_api_server.py tests/test_backtest_engine.py tests/test_nlp_pipeline.py -q
```

HTTP tests use synthetic fixtures with injected NLP scores to validate routing and math (not financial performance); they test CORS, time windows, JSON schema, both market regimes, exact weighted update, immutable history, model caching, missing artifacts, and invalid text. FastAPI interactive OpenAPI documentation is at `http://127.0.0.1:8000/docs`.

Walk-forward artifacts retain `pulse.quant.v1` and optional conditional/fold fields; legacy static artifacts remain readable. On POST, the API reconstructs the final scheduled fold from its saved cutoff, verifies the probability and Q90, and updates the sparse sentiment features when injecting a hypothetical unit-weight post. All OOS aggregate and conditional metrics remain full-study metrics even when display arrays are sliced.

## Real dashboard integration

The default artifact directory is now `data/`; the loader prioritizes `pulse_real_ASSET.json` (legacy `pulse_output_ASSET.json` remains accepted). Start `python -m uvicorn api_server:app --host 127.0.0.1 --port 8000` and open `http://127.0.0.1:8000/`. FastAPI serves the existing checked-in React build after API routes. With the private research bundle extracted into `data/`, all ten registered assets read actual observed closes when matching artifacts exist and calibrated forecasts; `full_oos=true` returns daily full-study normalized curves separately from window-filtered chart rows. The POST endpoint reconstructs both entry and exit thresholds from the final fold.

GitHub Pages is static and cannot execute Python. The same dashboard defaults there to the repository's anonymous **derived** `docs/data/pulse_real_{ASSET}.json` snapshots: real conditional metrics, daily net equity, aggregate sentiment hours and price index (base 100, not USD). No raw posts, exact quotes, or per-decision OOS outputs are published. Use `python export_empirical_dashboard.py` to regenerate these snapshots after a completed real run (review before publishing). A configured `VITE_PULSE_API_BASE` loads full artifacts first. Any asset missing an empirical snapshot is explicitly unavailable; there is no simulated fallback. The raw feed, keyword heatmap, and dynamic spam toggle cannot be reconstructed from aggregate history and are labelled unavailable instead of populated with invented events.

For NVDA/TSLA, the [equity runner](run_equity_validation.py) verifies XNYS trading sessions, preserves actual close timestamps, accumulates closed-session sentiment with 4h decay, and exports 5 bps/side research results with 252-day annualization. The optional dashboard `non_regular_bands` and `market_session` fields expose the archive's session state. See [EQUITY_VALIDATION_REPORT.md](EQUITY_VALIDATION_REPORT.md).
