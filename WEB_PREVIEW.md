# Pulse Terminal web preview

GitHub Pages hosts two separate views:

- Dashboard (`docs/index.html`): React, Tailwind CSS, shadcn/ui, Lucide and Recharts. The TypeScript simulator generates seeded prices and individual posts and computes its own display metrics and demo research in the browser. It does not replace the Python research engine.
- Research (`docs/research.html`): the existing read-only view of Python-exported research results and downloads. No page scores live posts, optimises models or places orders.

The dashboard marks the feed as demo replay and the upstream APIs as disconnected. A production adapter would need timestamped quotes, available-at timestamps, sentiment and source provenance, included/excluded counts, catalyst events and sample coverage; it must keep credentials server-side. It should supply an exchange calendar for equities and UTC buckets for crypto.

```text
Approved provider (future) --> local Python ingestion --> validated inputs
                                                        |
                                           Python research engine
                                                        |
                                                  export_web.py
                                                        |
                                         docs/data/research.json --> HTML
```

## Client-side feature and execution contracts

- The chart aggregates five-minute observations into 5 / 10 / 30 / 120-minute buckets for 1H / 4H / 24H / 7D. The headline index is the included-post-weighted mean of the selected window. EMA spans map to 12 and 288 five-minute intervals; for a bucket of size k the effective alpha is `1 - (1 - alpha)^k`. Warm-up uses earlier observations; the UI does not refill empty sentiment buckets with neutral.
- The current-hour volume Z-score uses the preceding seven same-UTC-hour observations and their **sample** standard deviation; it is undefined when the baseline is constant. This is a trailing one-hour metric regardless of chart window, but filtering spam changes both current and reference volumes. Flag any post with four or more cashtags, or credibility below 0.35. Source and keyword filters narrow catalysts, not aggregate sentiment.
- The research dialog uses the latest seven replay days for the selected asset and spam setting regardless of chart range. Pearson pairs the preceding hourly sentiment with the subsequent one-hour close-to-close return, using contiguous quotes only. For the strategy, a signal at t fills at t+1h and exits at t+2h, only across quoted hourly boundaries. Net trade growth is `(exit / entry) × (1 - 0.001)^2`; buy & hold is net of the same two fees across its entire horizon, including closures. Sharpe is non-annualized mean divided by sample standard deviation of eligible hourly strategy returns, including zero returns in cash. Win rate uses completed trades after fees.
- Wire fixtures are authored in `web/mocks/pulseData.ts`: 18 unique posts per asset, evenly split across bullish, bearish and neutral/divergent. The feed card, confidence bar and chart marker share the same polarity color. The aggregate post population and the wire are both simulated.
- Crypto is a continuous market regime with no shaded sessions. Equities use the replay timestamp in `America/New_York`: the Market Overlay shades every period outside the regular session, including extended hours, overnight and weekends, while sentiment continues. Session badges describe the replay timestamp, not live quote availability. Regular sessions follow the weekday 09:30–16:00 ET convention documented in [NYSE hours](https://www.nyse.com/markets/hours-calendars); the seeded period does not require a holiday or early-close calendar. Do not use it for real execution.

## Signal Forecast

The separate direction panel calls `computePriceForecast(kpis, timeframe, spamFilterEnabled)` in `web/utils/quantMetrics.ts`. It uses the exact selected-window sentiment index and EMA spread shown in the dashboard, with matching-hour volume Z as a **conviction multiplier**, not a signed directional input. The 1h horizon weights momentum more; the 4h horizon weights sentiment level more. Window size and spam-filter status apply explicit heuristic multipliers. Missing features reduce conviction instead of inventing input values.

Scores are a deterministic logistic transform, bounded at 15–85%, with bearish/bullish bias at 58% in the corresponding direction. The selected horizon is a UTC wall-clock offset; the panel flags US equities targets without regular-session replay quotes. No training, calibration, price target or confidence interval is implied. The Historical research modal is a separate backtest and does **not** validate the forecast.

## Provider boundary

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

## Snapshot v1

- `schema_version`: currently `1`. A breaking change requires a bump.
- `btc`: frozen historical **aggregate results** only, generated by the separate
  BTC case-study script. Never publish the licensed vendor CSV with the site.
- `equity`: clearly synthetic history / holdout curves generated by the same
  Python experiment module as Streamlit. No real equities result yet.
- `demo-prices.csv` and `demo-posts.csv`: generated examples only, not harvested data.

Regenerate with `python export_web.py`; run the full test suite before publishing.
For local browsing, serve `docs/` over HTTP with
`python -m http.server 8000 --directory docs`.
