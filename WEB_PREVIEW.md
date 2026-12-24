# Market Pulse web architecture and data contract

**[Open Market Pulse — Live Dashboard](https://arthurlaw0722.github.io/social-media-sentiment-trading/)**

The current React / TypeScript dashboard is the presentation layer for a ten-asset empirical research and cloud telemetry platform. Python and the private FastAPI are separate; the public GitHub Pages site requires no local server. There are no live trading orders.

## Architecture

```text
Historical authorised archives + OHLCV
  -> CryptoBERT / FinBERT -> timestamp-safe hourly features
  -> walk-forward ablation and cost-aware backtests
  -> derived frozen empirical JSON -> Historical research

GDELT + Alternative.me (independent open sources)
  -> deduplicated first-observed scores and sampled index
  -> public live telemetry -> React dashboard

Personal feeds (Finnhub, Binance, Yahoo Finance)
  -> separate private worker and state -> AES-256-GCM snapshots
  -> browser-only unlock with the owner key

Immutable first-seen private observations + frozen training prefix
  -> weekly shadow audit -> paired challenger comparisons
  -> public open-source diagnostics + encrypted private report
  -> human review; no automatic production weight changes
```

## Current contracts

| Input / output | Contract | Viewer |
| --- | --- | --- |
| Historical research | [pulse_output.schema.json](pulse_output.schema.json), derived public projection `docs/data/pulse_real_*.json` | Frozen research, not a live forecast |
| Open telemetry | [pulse_telemetry_open.schema.json](pulse_telemetry_open.schema.json), `data/pulse_telemetry_ASSET.json` on Pages | Public independent derived metrics |
| Private live | [pulse_live.schema.json](pulse_live.schema.json), encrypted `data/pulse_live_ASSET.json` on Pages | Owner; key stays in browser |
| Local API | [FastAPI endpoints](API_SERVER.md), typed adapter in `web/src/services/pulseService.ts` | Authorized private research |
| Weekly audit | [Protocol and report access](WEEKLY_OPTIMIZATION.md) | Open-source diagnostics, private report encrypted |

Crypto is continuous; equities use XNYS regular sessions and completed bars. Hourly features use first-available news timestamps, never invented social coverage or flat overnight equity prices. Partial GDELT GAL samples cannot alone produce a valid 168-hour volume Z-score. Live price probabilities remain unavailable until prospective calibration is validated. Public equity quotes remain unavailable without redistribution rights. See [live ingestion and source rights](LIVE_INGESTION.md).

## Deployment

[Cloud live workflow](.github/workflows/live_pulse.yml) runs twice hourly and publishes the checked-in dashboard plus independently validated telemetry and sealed snapshots. Pages Source must be **GitHub Actions**, not branch deployment. The build verifies all 20 live artifacts after deployment. A failed private refresh restores the last valid encrypted snapshots marked stale, or stops deployment if none can be recovered. [Weekly shadow audit](.github/workflows/weekly_audit.yml) runs Sundays at 00:15 UTC.

## Legacy simulation reference

The earlier seeded replay, static research workbench and Streamlit interface remain separate demonstrations. The original simulator contract below is preserved for reproducibility; it does **not** describe the empirical or cloud live data pipeline.

### Client-side feature and execution contracts (legacy)

- The chart aggregates five-minute observations into 5 / 10 / 30 / 120-minute buckets for 1H / 4H / 24H / 7D. The headline index is the included-post-weighted mean of the selected window. EMA spans map to 12 and 288 five-minute intervals; for a bucket of size k the effective alpha is `1 - (1 - alpha)^k`. Warm-up uses earlier observations; the UI does not refill empty sentiment buckets with neutral.
- The current-hour volume Z-score uses the preceding seven same-UTC-hour observations and their **sample** standard deviation; it is undefined when the baseline is constant. This is a trailing one-hour metric regardless of chart window, but filtering spam changes both current and reference volumes. Flag any post with four or more cashtags, or credibility below 0.35. Source and keyword filters narrow catalysts, not aggregate sentiment.
- The research dialog uses the latest seven replay days for the selected asset and spam setting regardless of chart range. Pearson pairs the preceding hourly sentiment with the subsequent one-hour close-to-close return, using contiguous quotes only. For the strategy, a signal at t fills at t+1h and exits at t+2h, only across quoted hourly boundaries. Net trade growth is `(exit / entry) × (1 - 0.001)^2`; buy & hold is net of the same two fees across its entire horizon, including closures. Sharpe is non-annualized mean divided by sample standard deviation of eligible hourly strategy returns, including zero returns in cash. Win rate uses completed trades after fees.
- Wire fixtures are authored in `web/mocks/pulseData.ts`: 18 unique posts per asset, evenly split across bullish, bearish and neutral/divergent. The feed card, confidence bar and chart marker share the same polarity color. The aggregate post population and the wire are both simulated.
- Crypto is a continuous market regime with no shaded sessions. Equities use the replay timestamp in `America/New_York`: the Market Overlay shades every period outside the regular session, including extended hours, overnight and weekends, while sentiment continues. Session badges describe the replay timestamp, not live quote availability. Regular sessions follow the weekday 09:30–16:00 ET convention documented in [NYSE hours](https://www.nyse.com/markets/hours-calendars); the seeded period does not require a holiday or early-close calendar. Do not use it for real execution.

### Demo Signal Forecast

The separate direction panel calls `computePriceForecast(kpis, timeframe, spamFilterEnabled)` in `web/utils/quantMetrics.ts`. It uses the exact selected-window sentiment index and EMA spread shown in the dashboard, with matching-hour volume Z as a **conviction multiplier**, not a signed directional input. The 1h horizon weights momentum more; the 4h horizon weights sentiment level more. Window size and spam-filter status apply explicit heuristic multipliers. Missing features reduce conviction instead of inventing input values.

Scores are a deterministic logistic transform, bounded at 15–85%, with bearish/bullish bias at 58% in the corresponding direction. The selected horizon is a UTC wall-clock offset; the panel flags US equities targets without regular-session replay quotes. No training, calibration, price target or confidence interval is implied. The Historical research modal is a separate backtest and does **not** validate the forecast.

### Legacy provider boundary

No provider is connected. A future adapter should save a dataset manifest
(provider, asset, collection interval, timezone, permission/reuse status,
cutoff convention, and source limitations). Ingestion should record
`published_at_utc`, `first_available_at_utc`, `source`, an opaque source
reference for deduplication, and authorised text. Keep the adapter, tokens
and text out of the Pages directory, source control and published snapshots.
Do not infer availability from a current engagement count. Treat collection
gaps separately from neutral sentiment. Existing local CSV tests use
`timestamp,text`; preserve point-in-time availability when adapting real
data rather than silently treating a delayed archive as an instant feed.

US equities and crypto are independent research contexts. Crypto bucket
boundaries are stated in UTC; an equities run requires the exchange's actual
sessions, including closures and early closes. The demo uses generated
business-day fixtures and is not an exchange calendar validation.

### Legacy snapshot v1

- `schema_version`: currently `1`. A breaking change requires a bump.
- `btc`: frozen historical **aggregate results** only, generated by the separate
  BTC case-study script. Never publish the licensed vendor CSV with the site.
- `equity`: clearly synthetic history / holdout curves generated by the same
  Python experiment module as Streamlit. No real equities result yet.
- `demo-prices.csv` and `demo-posts.csv`: generated examples only, not harvested data.

Regenerate with `python export_web.py`; run the full test suite before publishing.
For local browsing, serve `docs/` over HTTP with
`python -m http.server 8000 --directory docs`.
