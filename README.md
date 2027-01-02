# Pulse Terminal
### Financial sentiment intelligence and quantitative market research

## [Open Market Pulse — Live Dashboard](https://arthurlaw0722.github.io/social-media-sentiment-trading/)

**Start here.** Interactive dashboard for ten assets. Opens the frozen, real-data historical research by default; choose Live Telemetry to view autonomous data collection. No login, API key or local server is required for the public view.

---

Pulse Terminal (Market Pulse) is an end-to-end research platform that investigates whether financial news and social sentiment improve short-horizon market-direction forecasts beyond price and volume features alone. It combines domain-specific NLP, point-in-time feature engineering, calibrated machine learning, transaction-cost-aware backtesting and automated model monitoring. It is a research platform, not a broker or trading bot.

| Market | Asset universe | Sentiment model |
| --- | --- | --- |
| Crypto | BTC, ETH, SOL, BNB, XRP | CryptoBERT |
| US equities | NVDA, TSLA, AAPL, MSFT, AMD | FinBERT |

## Platform capabilities

| Component | Current implementation |
| --- | --- |
| Data collection | Independent public news telemetry and separate personal-use market/news ingestion; timestamp and source-health tracking |
| NLP | Pinned CryptoBERT / FinBERT models, domain slang, ticker routing, duplicate and spam filtering |
| Feature engineering | Hourly sentiment, EMA momentum, polarization, volume Z-score where supported, information age and 4h decay; XNYS session-aware equity alignment |
| Quantitative research | Price-only versus price + sentiment ablations with regularized Logistic Regression and XGBoost; purged expanding walk-forward validation, probability calibration and cost-aware execution |
| Web application | React, TypeScript, Tailwind CSS and Recharts; interactive asset, timeframe and horizon selection; historical research curves and conditional results |
| Private live access | AES-256-GCM encrypted snapshots, unlocked locally in the browser |
| Cloud operation | GitHub Actions collection and Pages deployment; schema checks, recovery of last valid private snapshots and deployed-file integrity verification |
| Model governance | Weekly shadow evaluation, coverage and drift monitoring, champion–challenger comparison and human approval before promotion |

## Dashboard: what the data means

The main dashboard opens in **Historical Research** mode with a clearly dated frozen archive and out-of-sample research snapshot. Choose **Live Telemetry** at the top to view recent derived observations; unlock the private vault separately when needed. The historical research modal is available in either mode. Missing observations are not interpolated.

| Mode | Data and access | Interpretation |
| --- | --- | --- |
| Public live telemetry | GDELT DOC / GAL headline samples scored with CryptoBERT or FinBERT; Alternative.me sampled crypto indices (base 100) and daily Bitcoin Fear & Greed | Derived metrics only. No raw headlines or exact USD quotes. Public equity prices are unavailable because redistribution rights have not been established. |
| Private live vault | Owner-authorized Finnhub headlines, Binance crypto prices and Yahoo Finance equity bars; encrypted per asset | Click **Unlock private live** in the footer and enter the owner's independent vault key. The key remains in browser memory; the site does not send it to the providers. |
| Frozen historical research | Ten real-data archived studies, indexed price overlays, calibrated historical model outputs, AUC/IC, trading curves and active/silent regime results | Retrospective out-of-sample evidence, not a forecast of today's market. US equities follow actual XNYS regular-session bars, with no invented overnight prices. |
| Legacy simulation | Separate earlier demo / local Streamlit CSV workspace | Synthetic data is explicitly labeled and is not evidence of market performance. |

**Live status:** collection is scheduled at :07 and :37 UTC each hour (approximately every 30 minutes), not a guaranteed real-time feed. Actual freshness depends on GitHub Actions scheduling and provider availability. Inspect the source status and timestamps rather than inferring freshness from a successful deployment.

- Missing values mean there is insufficient valid data, not neutral sentiment or market-wide silence. GDELT GAL fallback provides partial samples; even seven calendar days do not guarantee the 168-hour fully observed volume baseline.
- Live direction probabilities and realized production trading results remain unavailable pending independent prospective validation. Historical model probabilities are explicitly tied to their archive dates.
- The public and private feeds use separate inputs and state. Restricted provider data and derived metrics are never copied into the public layer. See [source permissions and ingestion](LIVE_INGESTION.md).

## Empirical research

Historical data uses pinned timestamped social archives and matched market bars, with a default end date of October 21, 2026. The research covers all ten assets, with individual date ranges and data-coverage limitations documented in the reports. Models compare price-only inputs with price plus sentiment under the same chronological folds.

- Expanding training starts with 90 days; refits occur every 14 days. Separate fit, calibration and policy slices are purged to prevent future-label leakage.
- Both 1h and 4h forecasts are studied. Active social attention is defined as at least three clean posts in the trailing three hours; low/silent periods are evaluated separately.
- Q90 entry / Q75 exit hysteresis, horizon-length minimum holding, next-observed-close execution and modeled costs of 15 bps per side for crypto and 5 bps per side for equities.
- Reported measures include ROC-AUC, log-loss, Brier score, Spearman IC, net return, drawdown, Sharpe ratio and trade count. Paired block-bootstrap tests address temporal dependence and multiple comparisons.

### Historical results

All-hours **4h XGBoost** comparison (price-only vs price + sentiment). Net return and trade count refer to the full sentiment strategy after modeled costs, not live trading. Results are asset-specific, not an aggregate portfolio.

| Asset | Price-only AUC | + Sentiment AUC | Net return | Trades |
| --- | ---: | ---: | ---: | ---: |
| BTC | 0.5221 | 0.5329 | -6.00% | 26 |
| ETH | 0.5455 | 0.5269 | -3.11% | 16 |
| SOL | 0.4922 | 0.5024 | -0.51% | 1 |
| BNB | 0.4845 | 0.4905 | 0.00% | 0 |
| XRP | 0.5121 | 0.5032 | +2.90% | 1 |
| NVDA | 0.5519 | 0.5649 | -0.80% | 4 |
| TSLA | 0.5035 | 0.5526 | +2.57% | 5 |
| AAPL | 0.4999 | 0.4699 | 0.00% | 0 |
| MSFT | 0.4317 | 0.4363 | -0.46% | 1 |
| AMD | 0.5175 | 0.5012 | 0.00% | 0 |

During BTC's active-social 4h observations (496 labels), sentiment improved AUC from **0.5648 to 0.5790** and Spearman IC from **0.0583 to 0.0783**. However, the full-period strategy remained negative after transaction costs. TSLA's positive historical return is based on only five trades. BNB had just 0.8% hourly social coverage. Zero returns with zero trades are not evidence of performance.

**Conclusion:** sentiment has conditional predictive potential, but the studies do not establish statistically robust, economically tradable alpha. They are retrospective walk-forward evaluations on already-inspected archives; a genuinely independent later evaluation is required.

- [BTC and ETH validation](VALIDATION_REPORT.md)
- [NVDA and TSLA validation](EQUITY_VALIDATION_REPORT.md)
- [Six additional assets](UNIVERSE_VALIDATION_REPORT.md)
- [Original static 70/30 study](VALIDATION_REPORT_STATIC.md) · [Earlier walk-forward study](VALIDATION_REPORT_WALK_FORWARD_V1.md)

## Automated monitoring and shadow optimization

The weekly audit is scheduled for Sundays at 00:15 UTC. It inspects rolling seven-day coverage, sentiment stability, Population Stability Index (PSI), capture-time-aligned outcomes and net-of-cost performance when sufficient observations exist.

The fixed champion uses Q90 / Q75 thresholds and 4h sentiment decay. Three predeclared challengers test a stricter Q93 entry, six-hour decay and an extreme-volatility entry filter. Comparisons use paired walk-forward outcomes and seven-day block bootstraps. The first formal prospective review windows start January 24, 2027; this is not a forecast launch date.

The [latest public weekly audit](WEEKLY_AI_OPTIMIZATION_REPORT.md) and [machine-readable diagnostics](data/weekly_audit_latest.json) update automatically after successful runs. The December 27, 2026 audit reported cold-start coverage for every asset and **HOLD_CHAMPION**. Private-source outcomes and full challenger results remain encrypted. Insufficient observations are marked COLD_START, not fabricated. No production weights are overwritten automatically, and no orders are placed.

## System architecture

```text
Historical posts + OHLCV
  -> NLP pipeline -> timestamp-aligned features (Parquet)
  -> walk-forward models -> validated historical JSON -> research view

GDELT / Alternative.me -> independent public telemetry ------------+
                                                                    |
Finnhub / Binance / Yahoo -> private worker -> AES-GCM snapshots --+-> GitHub Pages / React
                                                                    |
Point-in-time observations -> weekly shadow audit -> reports -------+
```

| Area | Main entry points |
| --- | --- |
| Historical data / NLP | [nlp_pipeline.py](nlp_pipeline.py) · [NLP pipeline guide](NLP_PIPELINE.md) |
| Quantitative engine | [backtest_engine.py](backtest_engine.py) · [method and CLI](BACKTEST_ENGINE.md) |
| Research runners | [Crypto](run_real_validation.py) · [Equities](run_equity_validation.py) · [Universe](run_universe_validation.py) |
| API and frontend | [api_server.py](api_server.py) · [API guide](API_SERVER.md) · [React source](web/) |
| Live ingestion / security | [live_ingestion.py](live_ingestion.py) · [open_live.py](open_live.py) · [cloud_live.py](cloud_live.py) |
| Shadow MLOps | [weekly_auto_optimizer.py](weekly_auto_optimizer.py) · [protocol](WEEKLY_OPTIMIZATION.md) |
| Operations | [Live deployment](.github/workflows/live_pulse.yml) · [Weekly audit](.github/workflows/weekly_audit.yml) · [Release quality](.github/workflows/release_quality.yml) |

## Run and reproduce

The hosted dashboard requires no local installation. The following commands are for development and research.

### Frontend development (Node.js 24)

```bash
cd web
npm ci
npm run dev
```

Run `npm run typecheck && npm test && npm run build` to verify the frontend. `npm run publish:pages` regenerates the checked-in static assets; the hosted workflow assembles the live data separately. Pages must use **GitHub Actions** as its deployment source, not a branch-only build.

### Historical data and models (Python 3.12)

Use an isolated native Python environment. Only acquire data that you are permitted to process; raw historical datasets and model weights are not bundled.

```bash
python -m pip install -r requirements-api.txt
python run_universe_validation.py --assets all --output-dir data --device cpu
python export_empirical_dashboard.py --assets all --root data --dest docs/data
```

Use [the research guides](REAL_VALIDATION.md) and individual reports to reproduce specific frozen revisions and comparison windows. The universe runner records coverage and failed assets explicitly, with no synthetic fallback. For an existing matching Parquet bundle, `python backtest_engine.py --assets all --output-dir data` runs the research engine without reacquiring posts.

### Local research API and private feeds

```bash
python -m pip install -r requirements-live.txt
python api_server.py
```

The local FastAPI server exposes the historical research endpoint `GET /api/v1/pulse/{asset}?timeframe=24H`, private live snapshots and on-demand text scoring. Its `POST /api/v1/predict/live` route is a conditional **historical model scenario**, not a validated current-market price forecast. FastAPI itself is not hosted on GitHub Pages.

For personal live collection, set the required provider secrets locally and follow [LIVE_INGESTION.md](LIVE_INGESTION.md). For the cloud deployment, configure the separate Finnhub API and vault encryption secrets, enable the live workflow, and use workflow-based Pages deployment. Never commit API keys, the vault key, decrypted snapshots or restricted provider data.

### Tests and release checks

```bash
python -m pip install -r requirements-dev.txt -r requirements-live.txt
python -m pytest -q
cd web
npm ci
npm run typecheck
npm test
npm run build
```

CI verifies the Python and frontend suites and the checked-in build. The live workflow also validates both data layers, verifies deployed files against a SHA-256 manifest and preserves the previous valid site if private snapshot recovery fails. See [release and regression checks](RELEASE_CHECKS.md). Passing tests verifies engineering behavior, not financial profitability.

## Further documentation

- [Historical research workbench](https://arthurlaw0722.github.io/social-media-sentiment-trading/research.html) — earlier standalone research preview
- [BTC research case](BTC_CASE.md) — original Reddit ablation
- [Web architecture and data contracts](WEB_PREVIEW.md)
- [Live data sources, authorization and cloud setup](LIVE_INGESTION.md)
- [Weekly shadow protocol and private report access](WEEKLY_OPTIMIZATION.md)

<details>
<summary>Legacy Streamlit workspace and original research methods</summary>

### Legacy Streamlit research workbench

The original local CSV research workspace is retained for reproducible experiments and demonstrations, separate from the current Market Pulse dashboard. Run `python export_web.py` to regenerate the earlier standalone static research workbench.

| Workspace | What works |
| --- | --- |
| Market & sentiment | Interactive matched price, sentiment and post-count charts |
| Backtest | Adjustable threshold, post floor and one-way trading cost; equity and drawdown versus gross buy & hold |
| Signal test | Price-only trend vs. that same rule plus a fixed sentiment filter, on the last 30% of sessions |
| BTC case | Frozen real-data ablation of market features, Reddit volume and polarity |
| Data quality | Input validation, duplicate and rejection counts, per-session ledger and aggregate CSV exports |
| Data sources | Deterministic synthetic demo or authorised CSV uploads; optional read-only Reddit importer |

#### Run locally

Use Python **3.12**.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

On Windows, activate with `.venv\Scripts\Activate.ps1`. The app opens in **Synthetic demo** mode. Demo prices and text are fabricated, with a weak simulated relationship between sentiment and price in the generator. The demo is a software walkthrough, not evidence of profitability.

### Use your own data

Use **Upload CSVs** and the templates in the sidebar. Supply one asset and pre-filter related posts before uploading. Each file may be up to 8 MB, with up to 10,000 price rows or 25,000 post rows.

| File | Required columns | Example |
| --- | --- | --- |
| Prices | `date,close` | `2025-01-06,145.50` |
| Posts | `timestamp,text` | `2025-01-05T19:40:00Z,"Strong results this quarter"` |

Use consistently adjusted closes and all market sessions in the period. Use an authorised data provider. Use UTC or an explicit offset for post timestamps; the app normalises to UTC. Invalid price rows are rejected rather than filled. Invalid post rows are counted and skipped. Same-day identical normalised text is deduplicated; differently worded spam is not automatically detected. Blank sentiment means **no usable posts**, not neutral sentiment.

#### Optional: Reddit ingestion (recent posts only)

The app itself never connects to Reddit. Run the optional importer **locally** only with Reddit-approved Data API access and a read-only OAuth token. Supply `REDDIT_ACCESS_TOKEN` and a descriptive `REDDIT_USER_AGENT` via your environment or secrets manager; never commit a token. The importer makes a single authenticated GET, filters literal uppercase ticker mentions, and keeps timestamps and text only. It does not retrieve a complete history.

```bash
python reddit_import.py --subreddit wallstreetbets --ticker NVDA --limit 50
```

The default output, `exports/reddit_posts.csv`, is ignored by Git. Do not redistribute raw posts. Follow [Reddit Data API requirements](https://support.reddithelp.com/hc/en-us/articles/16160319875092-Reddit-Data-API-Wiki) for retention and deletion. **The importer is fixture-tested, not verified against a live approved Reddit account.**

### Legacy Streamlit backtest contract

1. Score English text with VADER compound, then average scores across the posts made available to each session. VADER is a lexicon baseline; finance jargon, sarcasm, bots and ticker ambiguity can distort scores.
2. Map complete UTC-day buckets to **the first strictly later market session**. Friday and weekend posts can roll into Monday; Monday posts cannot set the Monday close position.
3. At the close, go long only when mean sentiment is **above** the threshold and the post floor is met. Otherwise hold cash. Start flat. Today's new position earns no return until the following close.
4. Apply one-way cost at every entry and exit: `(1 + prior_position × market_return) × (1 − cost) − 1`. Mark open positions to market at the end without forced liquidation. Buy & hold is gross over the same window.
5. Sharpe uses a zero risk-free rate and the selected 252 or 365 periods. It is undefined for near-zero variability. Drawdown is relative to peak net equity.

The legacy interactive backtest has no parameter optimisation, live price feed, broker integration, or claim of out-of-sample validity. Lock parameters before testing unseen periods. Check corporate actions, missing sessions, upstream data handling, and licensing. Raw text is not displayed or exported. Uploaded data is processed by the Streamlit host, so do not upload confidential or unauthorised material.

### Legacy Streamlit signal test

The adjustable backtest is for exploration. **Signal test** asks a narrower question: does adding sentiment change the result of the same price rule?

- **Price trend:** long when the last five-session price change is positive.
- **With sentiment:** use the same rule. When at least three already-available posts have a mean VADER score at or below 0.20, stay in cash instead. Missing or sparse posts do not veto the price rule.
- **Same execution:** decide at a close, execute at the next close, start flat at the evaluation boundary and charge both rules 10 bps per entry or exit. Use the final 30% of at least 80 supplied sessions; the earlier slice supplies context, not training. Neither rule uses the exploration sliders.
- **Read the comparison:** net return, drawdown, exposure, entries, and the next gross returns of kept versus skipped covered opportunities. Different exposure can explain a result. The 20-opportunity total and five-per-group floors are diagnostics, not a statistical test; one narrow sample never proves edge.
- **Audit:** export a numeric ledger with decision timestamps, positions, turnover and equity. Do not reuse inspected dates as a genuinely unseen test. Before a real case, pre-specify a ticker, periods, approved post source and missing-session policy. This legacy signal test does not bundle a real-market result; the separate frozen empirical studies are linked above.

### Real data: BTC Reddit case

[Read the case and reproduce the run](BTC_CASE.md). Across 143 historical holdout decisions, discussion count and stance changed the forecast rankings but not the long/cash positions. The static **BTC case** tab displays aggregate results separately from the adjustable simulator. It does not redistribute the archive or imply a live trading signal.

### Tests and deployment

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

Legacy coverage includes CSV validation, deduplication and timezones, causality and weekend alignment, entry and exit costs, missing signals, a mocked Reddit importer, and Streamlit smoke tests.

For [Streamlit Community Cloud](https://docs.streamlit.io/deploy/streamlit-community-cloud/deploy-your-app/deploy), select this repo, branch `main`, entrypoint **`app.py`**, and Python **3.12**. Demo and CSV mode do not need any secrets. The repo is ready for deployment; the app is not currently deployed to Community Cloud.

| File | Role |
| --- | --- |
| `app.py` | Streamlit UI, charts and export |
| `engine.py` | Validation, NLP, time alignment and simulation |
| `experiment.py` | Frozen chronological price-only vs. price-plus-sentiment comparison |
| `terminal_ui.py` | Continuous market tape and inline latest-session signal |
| `reddit_import.py` | Optional local Reddit API import |
| `tests/` | Regression and UI tests |
| `.streamlit/config.toml` | Theme and upload limit |

</details>

---

The interface is an original implementation informed by [TradingView chart layouts](https://www.tradingview.com/support/solutions/43000746975-tradingview-layouts-a-quick-guide/) and [Grafana panel patterns](https://grafana.com/docs/grafana/latest/visualizations/dashboards/build-dashboards/modify-dashboard-settings/).

MIT licence for project code; see [LICENSE](LICENSE). Third-party data, model weights and provider terms remain subject to their own licences. Research and educational use only; no investment advice.
