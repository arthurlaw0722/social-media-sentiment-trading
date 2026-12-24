# Market Pulse | Local and serverless live ingestion

The ten-asset terminal retains its original interface, frozen historical research and two live access modes:

- Local `http://127.0.0.1:8000/`: personal API data streamed from a Mac running the worker and FastAPI.
- Existing [GitHub Pages URL](https://arthurlaw0722.github.io/social-media-sentiment-trading/): independent open-source live telemetry by default; archived research remains available in the research modal. Unlock a personal, cloud-refreshed live view with an independent encryption key. No local Python server or Mac running is needed for the cloud view once configured.

## Source routing

One Finnhub [Market News](https://finnhub.io/docs/api) request to `/api/v1/news?category=crypto` covers all five crypto assets. Headlines are routed by ticker, unambiguous asset-name word boundaries or explicit related ticker metadata. Binance the exchange is not automatically BNB. Where there is no recent matching item or the primary source fails, and the publisher has expressly authorized automated collection and NLP processing, the worker can fetch [CoinDesk RSS](https://www.coindesk.com/coindesk-news/2021/09/17/coindesk-rss) and [Cointelegraph RSS](https://cointelegraph.com/rss), one request per publisher, deduplicating cross-source URL/text hashes. RSS processing is disabled by default. Only set `RSS_PROCESSING_AUTHORIZED=coindesk_rss,cointelegraph_rss` (or the authorized subset) after obtaining the relevant publisher permission. No CryptoPanic request or API key is used. RSS is a sampled news wire, not a real-time SLA; assets with a successful source poll but no related headlines have a null sentiment score, not synthetic activity. These sources do not supply community vote counts, so those fields stay null.

CryptoBERT scores the crypto headlines, FinBERT scores Finnhub company news for NVDA, TSLA, AAPL, MSFT and AMD. Both use frozen model revisions and original slang routing. Binance public spot and hourly closes, Yahoo Finance regular-session hourly bars with XNYS handling, and Alternative.me daily Bitcoin Fear & Greed context remain intact. Market and news errors are explicit; existing genuine market snapshots are retained as stale when available.

## Local Mac mode

Stop a currently running worker/API with Control+C in each Terminal before updating. Your previous `.env` keeps its Finnhub key; CryptoPanic settings are now ignored.

```bash
cd ~/Desktop/social-media-sentiment-trading
conda activate market-pulse-arm
git pull
python -m pip install -r requirements-live.txt
python live_ingestion.py --check-keys
```

If you have never created a native Apple Silicon environment, use `CONDA_SUBDIR=osx-arm64 conda create -n market-pulse-arm python=3.12 -y`, then activate it and install `llvm-openmp` (conda-forge) for the XGBoost runtime. Intel users should use a compatible native environment. The news access test prints status and counts, not secrets.

```bash
python live_ingestion.py --loop --interval 300 --device cpu
```

In a second Terminal activate the same environment and run `python api_server.py`. Open the local URL. One-shot collection uses `python live_ingestion.py --once --assets all --interval 1800`. The interval describes sampling cadence for coverage and freshness. First-seen timestamps are authoritative; startup backlog is display-only. Rolling volume Z requires 168 prior sampled hours, with no excessive gaps. No headline-based price probability is claimed calibrated; frozen historical research remains separately accessible.

## Cloud mode (one-time setup)

GitHub Actions runs on a hosted Ubuntu runner, not your Mac. Each refresh uses the Finnhub API Secret and an independent AES-256-GCM key, runs the ten-asset worker once, generates ten independent open-data snapshots, encrypts the separate private snapshots, and uploads the static Pages build. The scheduled trigger runs at minutes 7 and 37 each hour; GitHub scheduling can be delayed. Standard GitHub-hosted runners in public repositories are [free for compute](https://docs.github.com/en/actions/concepts/billing-and-usage); normal artifact/cache limits still apply.

**Important:** [Finnhub free plan](https://finnhub.io/pricing) is personal use and its [terms, Redistribution Rights and Personal Use](https://finnhub.io/terms-of-service), explicitly prohibit sharing derived results without written approval, [Yahoo Finance](https://uk.help.yahoo.com/kb/SLN2352.html) prohibits redistribution, and [CoinDesk](https://www.coindesk.com/terms) and [Cointelegraph](https://cointelegraph.com/terms-of-service) impose content-use restrictions. Public RSS is not blanket redistribution permission. Cointelegraph explicitly restricts AI/ML processing without written consent; CoinDesk restricts automated access. Removing headlines or normalizing prices does not automatically grant rights to publish derivative data. The public site therefore displays independent GDELT / Alternative.me telemetry, while restricted provider data remains private. The private live feed remains authenticated ciphertext. Do not share the unlock key. Confirm your provider's terms cover personal cloud-processing use; no public market/news-derived metrics are enabled without separate permissions.

## Two-tier telemetry contract (independent open inputs)

`open_live.py` writes `pulse_telemetry_{ASSET}.json` for all ten tickers. The live dashboard reads these before the frozen study; no private Finnhub, Yahoo, or Binance snapshot is ever projected into public output. The previous `PUBLIC_DERIVED_METRICS_AUTHORIZED` switch is retired. Restricted inputs remain encrypted in `pulse_live_{ASSET}.json` only.

| Field | Public source and limits |
|---|---|
| News sentiment for all 10 assets | [GDELT Project](https://www.gdeltproject.org/) [open terms](https://gdeltproject.org/about.html), [DOC 2.0](https://blog.gdeltproject.org/gdelt-doc-2-0-api-debuts/) keyword searches, and [GDELT Article List (GAL)](https://blog.gdeltproject.org/announcing-the-gdelt-article-list-rss-feed/) 15-minute RSS fallback. No publisher pages are scraped or article text republished. Conservative English/entity filtering; CryptoBERT or FinBERT with original frozen revisions and domain slang. |
| Crypto price | [Alternative.me public ticker API](https://alternative.me/crypto/api/), whose Terms of Use (II) expressly permit public/commercial use. Five asset prices are sampled each run, normalized to 100 based on the first available observed point. No Binance raw or derived live feed is published. This is a sampled index, not a spot exchange candle. |
| Bitcoin Fear & Greed | [Alternative.me](https://alternative.me/crypto/fear-and-greed-index/), prominently attributed right beside the daily value. Bitcoin context only, not five individual asset scores. |
| US equity price | Unavailable in public mode: Stooq redistribution rights were not verified; [Alpha Vantage](https://www.alphavantage.co/terms_of_service/) explicitly restricts free use to private/individual purposes. Yahoo stays in the private vault. No fabricated values, unrelated instruments, or normalized restricted price feeds. |
| Forecast | Null until the prospective news-based model is calibrated; prior tweet-only OOS study is available in Historical research. |

Binance's [public-data terms](https://github.com/binance/binance-public-data/blob/master/TERMS_AND_CONDITIONS.md) and [API market-data terms](https://www.binance.com/en/about-legal/terms-market-data) distinguish historical archive and live endpoint rights. Public availability alone is not permission to redistribute exchange prices. Alternative.me provides an explicitly permitted alternative, not a substitute for Binance exchange-specific OHLCV. A future public US equity index requires a feed explicitly licensed for redistribution of the derived index.

The public output carries fixed provenance (GDELT DOC/GAL, model, last successful observation, separately timestamped sampled price, sample count and F&G). The first run shows current 6-hour observed headline sample scores, explicitly separate from hourly signals. Later 1h features respect first-seen time and completed buckets. Deduplication by normalized text/URL hash precedes batched inference. GAL samples only the most recent 15 minutes per refresh, while capped DOC queries are partial; neither establishes full coverage for 168-hour volume Z, so unobserved baselines stay null. Catalyst groups require >=3 eligible posts in a completed bucket. No individual text, author, URL, headline timestamp or exact USD quote is in public JSON.

The public cache holds only hashed article identity and derived scores/tags, source poll health and Alternative.me sample prices; separate AES-GCM domain and cache prefix from restricted state. The hosted workflow requires GitHub Actions as the Pages source. If private refresh fails, it restores the prior encrypted state and re-seals all ten last-known-good snapshots with original timestamps and explicit stale status. If no valid vault can be recovered, deployment fails closed and leaves the previous site online; it never silently replaces it with a public-only build. Both layers are schema-validated before deployment, and the deployed bytes of all 20 snapshots and built dashboard entry files are verified against a SHA-256 release manifest. The hosted URL and terminal layout remain unchanged.

1. Create a random independent key once, privately (not your Finnhub key). In your Mac's Terminal:
   ```bash
   python -c 'import secrets; print(secrets.token_urlsafe(32))'
   ```
   Save the 43-character value in your password manager. Do not send it in chat.
2. Open [Repository Actions secrets](https://github.com/arthurlaw0722/social-media-sentiment-trading/settings/secrets/actions). Add two **Repository secrets**:
   - `FINNHUB_API_KEY` – existing Finnhub key.
   - `PULSE_LIVE_KEY` – generated random key. The separate key is for encryption/decryption; it must never be committed or exposed in frontend configuration.
3. In [Actions variables](https://github.com/arthurlaw0722/social-media-sentiment-trading/settings/variables/actions), add `LIVE_PULSE_ENABLED` = `true` only when ready. Until enabled, the scheduled job is skipped.
4. In [Pages settings](https://github.com/arthurlaw0722/social-media-sentiment-trading/settings/pages), select **GitHub Actions** as the Build and deployment source, not Deploy from a branch. GitHub documents that a commit pushed by the workflow's `GITHUB_TOKEN` does not trigger branch Pages builds. Deployment therefore uses the official Pages upload/deploy actions instead of accumulating encrypted updates in Git history. It publishes the same URL and the same checked-in base UI.
5. Visit [Actions](https://github.com/arthurlaw0722/social-media-sentiment-trading/actions), select **Market Pulse cloud live**, click **Run workflow** on main. Wait for the build and deployment jobs to turn green.
6. Open the existing [GitHub Pages website](https://arthurlaw0722.github.io/social-media-sentiment-trading/). Choose **Unlock private live** in the footer and enter `PULSE_LIVE_KEY`. The browser decrypts locally over HTTPS; the key is not sent to GitHub or the providers and is held in tab memory only. Keep the browser open, or re-enter when opening a new tab. Click **Lock private live** to return to the public view.

## State and security

The runner uses distinct private paths and never stores provider credentials in the model cache or data files. SQLite state (URL/text hashes, first-seen samples, poll history, previous snapshots) is archived, authenticated and encrypted before an Actions cache write. No plaintext state or exact quote, headline, or API key is uploaded to Pages, stored in a public cache or committed. Caches may be evicted, resulting in a cold start and unavailable rolling volume Z. The encrypted snapshot contract uses AES-256-GCM, random 12-byte nonce, asset/version associated data and gzip compression. The secrets are passed only to the ingestion/sealing step, read-only repository permissions are used for building, and Pages deployment has separate Pages/OIDC permissions.

If rotating the unlock key, clear the old encrypted state cache or change the cache-key prefix before rerunning (old state cannot decrypt with the new key). Stop automatic updates by setting `LIVE_PULSE_ENABLED=false`, and remove deployed encrypted files by publishing the historical-only static build. GitHub Actions availability and actual API entitlements are user-account dependent. Provider data stays confined to personal access. No trading or payments are initiated.

## Tests

```bash
python -m pip install pytest
python -m pytest tests/test_open_live.py tests/test_public_telemetry.py tests/test_cloud_live.py tests/test_live_ingestion.py -q
cd web && npm test && npm run typecheck
```

Mocked authenticated-provider fixtures test routing, deduplication and graceful fallback. Separate public RSS and market smoke tests use actual providers. An actual Finnhub key test and the first hosted deployment require the owner's Secrets configuration.
