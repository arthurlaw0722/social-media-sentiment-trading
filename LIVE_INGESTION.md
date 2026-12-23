# Market Pulse | Live ingestion

The ten-asset terminal now has two deliberately separate data contracts:

- **Frozen empirical archive** (`pulse.quant.v1`): the reproducible six-month walk-forward experiments, original models and normalized historical OOS curves.
- **Personal-use live snapshot** (`pulse.live.v2`): latest collected news/community stories, domain NLP scores, sampled hourly features, real completed market bars and a spot quote for crypto. It never overwrites the archive, uploads provider data to Pages, places orders or implies that headline-based probabilities are calibrated.

The dark terminal automatically consumes live snapshots on the local FastAPI server and refreshes every five minutes. Historical research remains available from the original archive. Public GitHub Pages stays on the frozen empirical results.

## Local Mac setup

Open Terminal in the existing project; your local `.env` remains untracked. Python 3.12 is recommended for the pinned research stack. If you have Anaconda:

```bash
cd ~/Desktop/social-media-sentiment-trading
git pull
conda create -n market-pulse python=3.12 -y
conda activate market-pulse
python -m pip install -r requirements-live.txt
```

If the environment already exists, skip the create command. Set the keys in your existing `.env` (see `.env.example`). Never commit the actual file, paste secrets into chat, or place secrets in frontend environment variables.

```bash
python live_ingestion.py --check-keys
python live_ingestion.py --assets all --loop --interval 300
```

The first command checks provider authorization without loading the NLP models, printing tokens or returning full articles. Checking CryptoPanic consumes one request from the local budget. The worker's first scored news response may download pinned safetensors weights for CryptoBERT and FinBERT. CPU mode is supported; `--device mps` can be used on supported Macs.

Open a second Terminal:

```bash
cd ~/Desktop/social-media-sentiment-trading
conda activate market-pulse
python api_server.py
```

Visit **http://127.0.0.1:8000/**. Stop the worker/server with Control+C. To run one pass, omit `--loop`. Select a smaller asset subset with `--assets BTC ETH NVDA`. Keys are read from `.env` or existing environment variables, never from the database or browser.

## Sources and limitations

- **CryptoPanic:** [official v2 docs](https://cryptopanic.com/developers/api/) document the developer route and instrument filtering. [Current pricing](https://static.cryptopanic.com/developers/api/plans) does not list a new free real-time plan; a developer/legacy key may be delayed or restricted. We do not upgrade accounts, add paid subscriptions or assume votes exist. One combined first-page request covers all selected crypto instruments; optional returned positive/negative vote counts are displayed as supplied, not backdated or used as NLP training features.
- **Finnhub:** [company news documentation](https://finnhub.io/docs/api), [free plan](https://finnhub.io/pricing). Company-news headlines are scored by FinBERT; the separate paid sentiment endpoints are not required. Five tickers every five minutes are comfortably below Finnhub's stated per-minute limit. Its free plan is for personal use, not public redistribution.
- **Market:** Binance public spot via ccxt, completed 1h OHLCV plus current spot price snapshot (USDT); Yahoo Finance/yfinance completed 1h regular-session bars (USD, not guaranteed exchange-real-time). The exchange calendar retains actual XNYS session clocks and closure gaps.
- **Fear & Greed:** [Alternative.me](https://alternative.me/crypto/fear-and-greed-index/) daily Bitcoin market context, refreshed at most hourly, not an asset-specific signal or an hourly feed. The terminal attributes the value next to its display.

CryptoPanic has plan-level monthly quota and rate limits. The default local budget of 100 requests/month is a deliberately conservative **configuration**, not the provider's advertised entitlement. A persisted quota counter and spacing prevent spending above the configured budget; this means crypto news may refresh much less often than the five-minute market loop. Check the actual plan quota in your provider account and set `CRYPTOPANIC_MONTHLY_BUDGET` accordingly. For example a provider entitlement of 3,000 requests/month permits one combined request approximately every 15 minutes; do not use that number unless your plan permits it. 401/403 and 429 produce explicit unavailable/cooldown statuses. Requests may be skipped to honor the budget rather than incur charges. Previous genuine market quotes remain visibly stale when a provider fails.

## Scientific semantics

SQLite WAL state persists per-asset normalized URL/text hashes, first-seen stamps, source polls, quota counters, and the latest optional provider vote observations. Startup backlog is display-only. Scored new posts use the time first observed by this worker, never silently backdated to publication time. Duplicate votes are updated separately; they do not change the original scored observation. Spam keywords and cashtag stuffing are removed. No claim is made to detect bot identities.

Completed hourly sentiment uses the original frozen domain model and slang overrides, transformed onto 0–100. Momentum is EMA(1) minus EMA(24). Volume Z-score requires 168 preceding sampled hours with successful polling spanning the hour and no lengthy gaps; zero variance is undefined. Fresh headlines appear immediately in the wire, but the chart uses completed hourly buckets. Incomplete coverage and absent scores remain null; an empty collection is not proof of zero market attention. The snapshot notes the source and freshness; `live_streaming` describes acquisition and `live_degraded`/ `live_stale` reflect limitations or age. The price-forecast value is explicitly null until the news-based model is independently validated. Historical tweet-trained calibration is not silently transferred to a different population.

The private local endpoint `GET /api/v1/live/{asset}` validates the separate [live schema](pulse_live.schema.json), rejects non-local clients/public origins, and marks old data stale after 20 minutes. JSON files are atomically replaced. Raw provider data, SQLite, logs, keys and workflow state are excluded from version control. No raw data or precise price is exported to the public GitHub Pages site.

## Scheduled operation

The [workflow](.github/workflows/live_pulse.yml) is configured at minutes 7, 22, 37 and 52 (15 minutes), but intentionally gated by `LIVE_PULSE_ENABLED=true`. GitHub documents that scheduled runs can be delayed. A continuous local loop refreshes at the requested interval without requiring Actions or cloud billing.

For a scheduled **private** deployment, use a trusted dedicated self-hosted runner labelled `pulse-live`, with Python 3.12 and durable private state outside the checkout. Avoid a self-hosted runner on an untrusted public repository; use a private trusted fork or appropriately isolated host, and allow only trusted workflow execution. Set repository Actions variables `LIVE_PULSE_ENABLED=true`, `PULSE_LIVE_STATE_DIR` to an absolute path accessible by the local API server, and optionally `CRYPTOPANIC_MONTHLY_BUDGET`. Set the two keys in **Settings → Secrets and variables → Actions → Repository secrets**, not repository variables. The local .env is not automatically transferred to Actions.

The workflow has read-only repository permissions and does not upload artifacts, commit or deploy private feeds. On an isolated runner, start FastAPI pointing at the same state path (`PULSE_DATA_DIR`); serve locally or use an authenticated private deployment with appropriate licensing. The free/legacy keys do not authorize public redistribution. Public live hosting requires permission from data providers and a secured backend; do not expose keys or change the static Pages archive merely to simulate a live feed.

## Tests

```bash
python -m pip install pytest
python -m pytest tests/test_live_ingestion.py -q
cd web && npm test && npm run typecheck
```

The connector unit tests use explicit mocked HTTP responses and injected NLP predictions; they check authentication shape, deduplication, first-seen time, quota and coverage, graceful failure, XNYS bars and local-only endpoint. A real authenticated provider check must be run with your own keys using `--check-keys`.
