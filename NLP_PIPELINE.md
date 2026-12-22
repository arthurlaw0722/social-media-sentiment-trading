# Historical NLP feature pipeline

The Python research pipeline operates independently of the existing Market Pulse website. It writes local, timestamped feature Parquet and a JSON provenance manifest. It sends no trades and does not copy posts or models to GitHub Pages.

## Run (Python 3.12)

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements-nlp.txt
python nlp_pipeline.py --asset BTC --start 2026-10-01 --end 2026-10-15
python nlp_pipeline.py --asset NVDA --start 2026-10-01 --end 2026-10-15
```

For Linux CPU-only use, install PyTorch first from its official CPU index: `pip install torch==2.9.1 --index-url https://download.pytorch.org/whl/cpu`. CUDA or Apple MPS is selected automatically when available; force CPU with `--device cpu`. Models download on first run. Use `--batch-size 8` to limit memory. Exact dataset/model revision hashes are recorded and can be passed on reruns. Price dates are half-open and must be UTC hour boundaries. Include at least seven days of warm-up data before a separate evaluation interval.

### Input provenance

- Crypto: [StephanAkkerman/financial-tweets-crypto](https://huggingface.co/datasets/StephanAkkerman/financial-tweets-crypto), the timestamped successor available under that publisher. Prices from Binance's [public spot market-data endpoint](https://developers.binance.com/en/docs/products/spot/rest-api) through ccxt, paginated hourly candles.
- Equities: [StephanAkkerman/financial-tweets-stocks](https://huggingface.co/datasets/StephanAkkerman/financial-tweets-stocks). The suggested [zeroshot dataset](https://huggingface.co/datasets/zeroshot/twitter-financial-news-sentiment) has text and labels but **no timestamps**, so it is unsuitable for price alignment. Yahoo hourly history has limited retention. Use `--equity-interval 30m` for recent finer observations (provider limits apply).
- Both markets: `--posts-csv path.csv` accepts timestamped, authorized historical posts (columns `text,timestamp`, optional `asset,first_available_at,edited_at,followers,likes,replies,retweets,metadata_asof`). Naive timestamps are interpreted as UTC. The `--sample` option creates an explicitly synthetic NVDA/TSLA CSV for pipeline mechanics. No silent synthetic substitution on a provider error. If price API access is unavailable, `--prices-csv path.csv` accepts authorized OHLCV with explicit `price_open_at,price_close_at,open,high,low,close,volume` columns. Outputs under `exports/` are git-ignored.
- CryptoBERT [model card](https://huggingface.co/ElKulako/cryptobert) and [FinBERT model card](https://huggingface.co/ProsusAI/finbert): scores use the complete softmax distribution, bullish/positive minus bearish/negative. FinBERT's weights are licensed CC BY-NC-SA 4.0; this is **non-commercial research**, not authorization for commercial deployment. Verify all source terms before publishing outputs or using commercially. Archived influencer samples are not representative of all social media.

## Feature contract

- Availability is the latest known publication, collection or edit timestamp; retweets/quotes with ambiguous original timestamps are excluded. Use a continuous date range for sequential deduplication. With no collection timestamp, publication time is an optimistic proxy; complete point-in-time availability cannot be certified from the source. Observed zero posts is not proof of market-wide silence.
- Filter spam by word-boundary keyword, more than three cashtags, then normalized text SHA-256; count each dropped row once. Raw count means matched asset/date observations entering the filter. Log exact counts and ratio, include metadata in manifest.
- Slang overrides use whole term matches; competing matches are averaged. They are explicit rules, not calibrated sentiment probabilities. Model language is English; mention-based asset attribution can still be ambiguous when posts discuss multiple assets.
- Influence weight is `log1p(followers) * (1 + log1p(likes+replies+retweets))` only when the snapshot was observable before bucket close. Missing followers use unit weight; missing engagement contributes zero to the engagement increment. Never reuse present-day engagement for old tweets. If all usable weights equal zero, use the unweighted mean.
- `[10:00, 11:00)` availability joins the 11:00 UTC decision boundary. Sentiment index is `50*(1+weighted sentiment)`; missing post hours are null, not neutral. EMA spread uses spans 1 and 24 with only past/current inputs. Polarization is the trailing 24-hour sample standard deviation of (positive post share minus negative post share), requiring three observed hours. Volume Z uses **previous** 168 hourly counts (excludes current), sample SD and null if undefined.
- Binance bars end at exact UTC hour boundaries; Yahoo regular-session bars may end at :30 or have an early close. Aggregate only completed source bars by ceiling of their real close time; record `price_open_at,price_close_at,price_bar_count,price_bar_minutes,price_exact_hour,price_full_hour`. No after-hours price filling. Use only `price_full_hour` rows if true UTC-hour OHLCV is required, with 30-minute Yahoo source bars when available. The grid retains overnight sentiment and absent quotes separately. Do not use this table for execution without explicit future labels, training/test splits, and a proper trading calendar.
- Outputs are `exports/processed_features_ASSET.parquet` and a JSON manifest; no raw texts, names or user handles are exported.

## Verification

```bash
pip install pytest
python -m pytest tests/test_nlp_pipeline.py -q
```

Tests cover exact filtering totals, availability and future engagement, label maps, feature boundaries, rolling-volume math, future mutation, price adapter pagination/session boundaries, and Parquet round-trip. Tests inject deterministic classifier scores and provider fixtures; that is not a validation of model accuracy or service access.

For incremental counterfactual scoring, the Parquet also retains non-identifying hourly sufficient statistics (`sentiment_weight_sum`, `sentiment_weighted_score_sum`, `sentiment_unweighted_score_sum`). The [FastAPI service](API_SERVER.md) uses these to add a unit-weight post without inventing metadata or re-fitting historical models.
