# Pulse Terminal
### Social media sentiment × quantitative market research

## [Open Market Pulse — Live Dashboard](https://arthurlaw0722.github.io/social-media-sentiment-trading/)

**Start here.** The main, current web application covers ten crypto and US equity assets, with automated live telemetry updates every 30 minutes, historical walk-forward validation, and weekly model audits. No local server or login is required to view public telemetry and historical research.

### Additional research and documentation

- [Historical research workbench](https://arthurlaw0722.github.io/social-media-sentiment-trading/research.html) — earlier interactive research preview
- [BTC research case](BTC_CASE.md) — original historical ablation study
- [Web architecture and data contract](WEB_PREVIEW.md) — web architecture and data format
- [Release and regression checks](RELEASE_CHECKS.md) — verification and outage handling

Market Pulse investigates whether financial sentiment adds predictive value beyond market data, using CryptoBERT and FinBERT, cost-aware out-of-sample backtesting, and a governed shadow-model evaluation workflow. Public live telemetry uses independently sourced, derived metrics; private data requires the owner's vault key. Live forecast probabilities remain unavailable until prospectively validated. The platform does not place orders or provide investment advice.

The screen borrows the time-aligned chart hierarchy of [TradingView layouts](https://www.tradingview.com/support/solutions/43000746975-tradingview-layouts-a-quick-guide/) and the panel and shared-hover patterns of [Grafana dashboards](https://grafana.com/docs/grafana/latest/visualizations/dashboards/build-dashboards/modify-dashboard-settings/). The UI and code are original.

## Web preview

The **Market Pulse** dashboard presents calibrated frozen-archive research for BTC, ETH, SOL, BNB, XRP, NVDA, TSLA, AAPL, MSFT and AMD. Switch assets, timeframes and forecast horizons to explore real aggregated sentiment, an indexed price overlay, and historical out-of-sample strategy performance. The equity overlay follows XNYS regular sessions rather than inventing prices overnight or on weekends. Assets without a validated archive show an unavailable status rather than mock prices or probabilities. Raw social posts, source-level filters and per-hour spam toggles are unavailable in empirical snapshots; the original interactive controls remain available in simulation. These are historical model outputs, not current-market forecasts or trading advice.

For the dashboard source, use `cd web && npm ci && npm run typecheck && npm test && npm run dev`. Run `npm run publish:pages` from `web/` to regenerate the checked-in Pages dashboard assets. Regenerate Python research outputs separately with `python export_web.py`. The interactive CSV research workspace remains Streamlit.

## Legacy Streamlit research workbench

The original local CSV research workspace is retained for reproducible experiments and demonstrations, separate from the current Market Pulse dashboard.

| Workspace | What works |
| --- | --- |
| Market & sentiment | Interactive matched price, sentiment and post-count charts |
| Backtest | Adjustable threshold, post floor and one-way trading cost; equity and drawdown versus gross buy & hold |
| Signal test | Price-only trend vs. that same rule plus a fixed sentiment filter, on the last 30% of sessions |
| BTC case | Frozen real-data ablation of market features, Reddit volume and polarity |
| Data quality | Input validation, duplicate and rejection counts, per-session ledger and aggregate CSV exports |
| Data sources | Deterministic synthetic demo or authorised CSV uploads; optional read-only Reddit importer |

### Run locally

Use Python **3.12**.

```bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

On Windows, activate with `.venv\Scripts\Activate.ps1`. The app opens in **Synthetic demo** mode. Demo prices and text are fabricated, with a weak simulated relationship between sentiment and price in the generator. The demo is a software walkthrough, not evidence of profitability.

## Use your own data

Use **Upload CSVs** and the templates in the sidebar. Supply one asset and pre-filter related posts before uploading. Each file may be up to 8 MB, with up to 10,000 price rows or 25,000 post rows.

| File | Required columns | Example |
| --- | --- | --- |
| Prices | `date,close` | `2025-01-06,145.50` |
| Posts | `timestamp,text` | `2025-01-05T19:40:00Z,"Strong results this quarter"` |

Use consistently adjusted closes and all market sessions in the period. Use an authorised data provider. Use UTC or an explicit offset for post timestamps; the app normalises to UTC. Invalid price rows are rejected rather than filled. Invalid post rows are counted and skipped. Same-day identical normalised text is deduplicated; differently worded spam is not automatically detected. Blank sentiment means **no usable posts**, not neutral sentiment.

### Optional: Reddit ingestion (recent posts only)

The app itself never connects to Reddit. Run the optional importer **locally** only with Reddit-approved Data API access and a read-only OAuth token. Supply `REDDIT_ACCESS_TOKEN` and a descriptive `REDDIT_USER_AGENT` via your environment or secrets manager; never commit a token. The importer makes a single authenticated GET, filters literal uppercase ticker mentions, and keeps timestamps and text only. It does not retrieve a complete history.

```bash
python reddit_import.py --subreddit wallstreetbets --ticker NVDA --limit 50
```

The default output, `exports/reddit_posts.csv`, is ignored by Git. Do not redistribute raw posts. Follow [Reddit Data API requirements](https://support.reddithelp.com/hc/en-us/articles/16160319875092-Reddit-Data-API-Wiki) for retention and deletion. **The importer is fixture-tested, not verified against a live approved Reddit account.**

## Legacy Streamlit backtest contract

1. Score English text with VADER compound, then average scores across the posts made available to each session. VADER is a lexicon baseline; finance jargon, sarcasm, bots and ticker ambiguity can distort scores.
2. Map complete UTC-day buckets to **the first strictly later market session**. Friday and weekend posts can roll into Monday; Monday posts cannot set the Monday close position.
3. At the close, go long only when mean sentiment is **above** the threshold and the post floor is met. Otherwise hold cash. Start flat. Today's new position earns no return until the following close.
4. Apply one-way cost at every entry and exit: `(1 + prior_position × market_return) × (1 − cost) − 1`. Mark open positions to market at the end without forced liquidation. Buy & hold is gross over the same window.
5. Sharpe uses a zero risk-free rate and the selected 252 or 365 periods. It is undefined for near-zero variability. Drawdown is relative to peak net equity.

The legacy interactive backtest has no parameter optimisation, live price feed, broker integration, or claim of out-of-sample validity. Lock parameters before testing unseen periods. Check corporate actions, missing sessions, upstream data handling, and licensing. Raw text is not displayed or exported. Uploaded data is processed by the Streamlit host, so do not upload confidential or unauthorised material.

## Legacy Streamlit signal test

The adjustable backtest is for exploration. **Signal test** asks a narrower question: does adding sentiment change the result of the same price rule?

- **Price trend:** long when the last five-session price change is positive.
- **With sentiment:** use the same rule. When at least three already-available posts have a mean VADER score at or below 0.20, stay in cash instead. Missing or sparse posts do not veto the price rule.
- **Same execution:** decide at a close, execute at the next close, start flat at the evaluation boundary and charge both rules 10 bps per entry or exit. Use the final 30% of at least 80 supplied sessions; the earlier slice supplies context, not training. Neither rule uses the exploration sliders.
- **Read the comparison:** net return, drawdown, exposure, entries, and the next gross returns of kept versus skipped covered opportunities. Different exposure can explain a result. The 20-opportunity total and five-per-group floors are diagnostics, not a statistical test; one narrow sample never proves edge.
- **Audit:** export a numeric ledger with decision timestamps, positions, turnover and equity. Do not reuse inspected dates as a genuinely unseen test. Before a real case, pre-specify a ticker, periods, approved post source and missing-session policy. No real-market result is bundled.

## Real data: BTC Reddit case

[Read the case and reproduce the run](BTC_CASE.md). Across 143 historical holdout decisions, discussion count and stance changed the forecast rankings but not the long/cash positions. The static **BTC case** tab displays aggregate results separately from the adjustable simulator. It does not redistribute the archive or imply a live trading signal.

## Tests and deployment

```bash
python -m pip install -r requirements-dev.txt
python -m pytest -q
```

Coverage includes CSV validation, deduplication and timezones, causality and weekend alignment, entry and exit costs, missing signals, a mocked Reddit importer, and Streamlit smoke tests.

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

MIT licence; see [LICENSE](LICENSE).

## Historical NLP pipeline

Build timestamped CryptoBERT/FinBERT research features from authorized historical posts and public OHLCV. See [NLP pipeline](NLP_PIPELINE.md) for installation, source limitations, and Parquet schema. This is separate from the browser simulation.

## Quantitative validation

Run the separate [hourly OOS backtest engine](BACKTEST_ENGINE.md) on the NLP Parquet output to compare calibrated Logistic Regression and XGBoost price-only vs price-plus-sentiment models, with purged chronological splits, net-of-cost execution and a versioned JSON export. No actual market alpha result is claimed by the synthetic software tests. The React simulator remains unchanged.

## Research API

[FastAPI setup and endpoints](API_SERVER.md) · [Typed React API client](web/src/api/pulseClient.ts). The service returns time-windowed calibrated research and scores new text using the original NLP model plus a frozen conditional forecast. The static dashboard consumes derived empirical snapshots; local FastAPI can serve the full research artifacts. The Python server itself is not hosted on GitHub Pages.

## Real historical validation

[BTC/ETH end-to-end study](REAL_VALIDATION.md) runs the historical archive, paginated prices, frozen NLP, strict OOS ablations, cost-aware trading and seven-day block-bootstrap inference. It emits the Markdown report and schema-valid research JSON for FastAPI; no live orders or changes to the dashboard design.

**Completed empirical case:** [BTC & ETH six-month expanding walk-forward validation](VALIDATION_REPORT.md), with sparse-information features, training-only Q90 thresholds, and active/silent conditional results. The original [static 70/30 study](VALIDATION_REPORT_STATIC.md) is preserved. The archive has been inspected before, so the follow-up is retrospective, not independent confirmation. Detailed outputs are generated locally.

**Dashboard now uses empirical data for all registered assets by default.** [Open Market Pulse](https://arthurlaw0722.github.io/social-media-sentiment-trading/) for derived frozen-archive research, an indexed price overlay and full OOS curves. For exact hourly USD quotes use the private data bundle with [local FastAPI](API_SERVER.md). The [execution-friction experiment](VALIDATION_REPORT.md) compares fixed Q90/Q75 hysteresis and minimum holding against the [earlier walk-forward study](VALIDATION_REPORT_WALK_FORWARD_V1.md); no fresh independent alpha is claimed.

**US equity study:** [NVDA & TSLA FinBERT walk-forward results](EQUITY_VALIDATION_REPORT.md) · [Equity runner](run_equity_validation.py). Six months of real timestamped equity posts and XNYS-verified Yahoo Finance regular bars; 5 bps per side, 252-session-day Sharpe, exact elapsed-hour targets and overnight sentiment decay. Reproduce using:

```bash
python -m pip install -r requirements-api.txt
python run_equity_validation.py --revision 55d170abb5a0103dfcdf528ac0d156b9050b6cdc --months 6 --device cpu
python export_empirical_dashboard.py --assets NVDA TSLA
```

Use the matching private archive bundle for exact quotes and model reconstruction. The public snapshots show derived indexed prices, conditional research statistics and normalized OOS curves, not source quotes or individual posts.


## Ten-asset batch research

The same UI and FastAPI contract support five Binance spot assets (BTC, ETH, SOL, BNB, XRP; CryptoBERT) and five US equities (NVDA, TSLA, AAPL, MSFT, AMD; FinBERT). Equity hourly bars use XNYS native-session boundaries, no fabricated overnight quotes. The common runner uses frozen archive/model revisions and records the actual observed range and coverage for each asset.

```bash
python -m pip install -r requirements-api.txt
python run_universe_validation.py --assets all --output-dir data --device cpu
# Or run a subset; the old individual validation studies are preserved.
python run_universe_validation.py --assets SOL BNB XRP AAPL MSFT AMD --output-dir data
# Or generate frozen features first, then backtest them separately.
python nlp_pipeline.py --assets all --output-dir data
# Re-use audited frozen features, without fetching or rescoring texts.
python backtest_engine.py --assets all --output-dir data
# Produce anonymized static dashboard snapshots from successful artifacts.
python export_empirical_dashboard.py --assets all --root data --dest docs/data
```

Batch outputs include paired schema-valid `pulse_real_ASSET.json` and `pulse_output_ASSET.json`, per-ticker feature manifests/Parquet, a research report, and `universe_run_status.json`. Failed tickers are explicitly reported and the CLI exits nonzero; no synthetic replacement. Sparse data is retained as exploratory only (a >14-day social observation gap is not continuous archive coverage). The pinned default end is October 21, 2026. Changing the period remains retrospective, not independent confirmation. Historical price indices are not current trading forecasts.

## Personal-use live ingestion and cloud updates

[Setup guide](LIVE_INGESTION.md). Finnhub Crypto News replaces CryptoPanic; publisher RSS fallback requires express automated-processing permission. The local worker supports `--once` and `--loop --interval 300`. A GitHub-hosted Actions workflow refreshes all ten assets every 30 minutes after the owner configures Secrets, enables the workflow, and sets Pages to GitHub Actions. The static UI remains intact; encrypted live snapshots can be unlocked on the original GitHub Pages URL while public visitors independently see derived GDELT headline sentiment across ten assets and Alternative.me crypto sampled indices. US equity public quotes remain unavailable pending redistribution rights; Finnhub/Yahoo are never projected into the public layer. No live price probability is claimed before prospective calibration. No raw licensed provider data or API credentials are committed.

### Weekly AI shadow audit

[Protocol and private-report access](WEEKLY_OPTIMIZATION.md) · [Latest public weekly audit](WEEKLY_AI_OPTIMIZATION_REPORT.md). Sunday 00:15 UTC; no automatic production promotion.
