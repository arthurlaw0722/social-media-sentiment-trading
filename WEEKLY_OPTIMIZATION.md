# Market Pulse — weekly shadow MLOps

The [weekly audit workflow](.github/workflows/weekly_audit.yml) runs every Sunday at **00:15 UTC**, supports manual dispatch, and executes on the cloud runner. No local terminal is needed. The initial push triggers an immediate cold-start audit. **No dashboard changes, no trades, no automatic changes to production models or policies.**

## Data flow and privacy

The live worker now captures the first completed-hour decision that it actually observes (within 60 minutes of the bucket boundary). This separate private ledger contains sufficient statistics for sentiment and completed price/volume features; it never changes the existing live/dashboard schema. Older market backfill is not treated as live observations. The actual first-available clock is retained, and labels use the future bar's availability clock for purging. The ledger is included only in the existing sealed live cache.

The weekly worker reads copies of the current encrypted open-source and restricted state. It preserves immutable captured decisions and a separately encrypted audit ledger. The public report and JSON contain GDELT/Alternative.me-derived telemetry and already-published frozen OOS benchmarks only. Finnhub/Yahoo/Binance and derived results from restricted inputs are never copied into the public report or logs.

- [Public weekly Markdown](WEEKLY_AI_OPTIMIZATION_REPORT.md) and [JSON](data/weekly_audit_latest.json) update after a successful audit.
- The full private Markdown and JSON are packaged in **`data/weekly_audit_private.sealed.json`** with AES-256-GCM; the ciphertext alone is committed. This is personal access only, using the same private live key. Keep the key private.
- To open the private report locally, download the sealed JSON from the repo and run from an updated checkout in the existing Python environment:
  ```bash
  python weekly_auto_optimizer.py --decrypt-report data/weekly_audit_private.sealed.json --output-dir ~/Downloads/market-pulse-private
  ```
  Enter the same private live key at the hidden prompt. Do not commit the resulting plaintext.

The publish job is separate from the read-only calculation, has no secrets, validates the public/sealed contracts, and commits only the three report files. Artifact names are unique per attempt.

## Audit metrics

Each run measures seven calendar days: captured and sampled hours, fully observed news hours, sentiment-bearing hours, mean/SD/stability, data coverage, feature PSI (training quantile bins with a missing-data bin), and shadow outcomes if available. Fewer than 48 adequately observed hours means **COLD_START**, not pipeline failure. For GDELT GAL the 15-minute sampled feed is explicitly partial; do not interpret it as an exhaustive hourly feed.

The original historical model weights and training feature files are not stored in the public repo. Once enough point-in-time live rows exist, the runner reconstructs the original *initial-training-only prefix* from the pinned HuggingFace archive revisions and frozen classifier revisions using the existing audited market connectors. It cuts strictly before the earliest published OOS boundary and purges labels. Reconstruction is encrypted and reused, may differ from historical vendor revisions, and is explicitly identified as such; an unavailable source or small partition is reported, not replaced by synthetic data. Historical OOS summaries remain reference-only. PSI is a distribution-shift diagnostic, not proof of concept drift; news versus tweets are different source populations.

Diagnostic buckets: DATA_COVERAGE_DROP (relative reduction of >=20% and >=5 percentage points against a previous week's sample), CONCEPT_DRIFT (PSI >0.20), EXECUTION_FRICTION (same-fills gross positive and net negative), REGIME_SHIFT (recent seven-day realized volatility crosses the past-training 90th percentile from below).

## Fixed shadow protocol

The champion configuration uses the existing regularized XGBoost, disjoint purged fit / Platt calibration / policy partitions, Q90 entry, Q75 exit, active-social >=3 posts/3 hours, minimum holding period = horizon, and existing 15 bps crypto / 5 bps equity cost per side. Challengers differ only in Q93 entry, six-hour decay (including overnight accumulation), or blocking entries during extreme past-trained trailing-week volatility. This is an offline shadow replay of the champion configuration, not a claim that production live forecasts currently exist.

Fixed weekly expanding folds use only reconstructed original pre-OOS training and newly captured live outcomes known before the cutoff. Archive/live feature series are built independently so returns and sentiment decay never bridge a multi-month gap. Exact completed label horizons and next-bar executions are required. AUC, accuracy, log-loss and trade results are paired on identical fresh decisions. Daily returns from fixed fills, and observations within day clusters, use a common seven-day moving-block bootstrap. Intermediate reports are descriptive over up to 56 days; a formal recommendation is eligible only on fixed nonoverlapping 28-day blocks beginning 2027-01-24, at least 28 distinct UTC outcome days (crypto) or every scheduled XNYS regular session (minimum 15, equities), 100 common outcomes, 10 trades on each side, favorable net-return CI and one-sided p <=0.05/60, non-worsening AUC and log-loss. Repeated weekly inspections cannot alter the candidate set or the production champion. PROMOTE is a human-review recommendation only.

Production price prediction accuracy and realized economic returns remain unavailable until a separately approved, validated live forecasting deployment exists. No false performance numbers are generated during cold start.

**Calendar protocol v2 (declared 2026-12-24, before the first formal holdout):** XNYS weekends and holidays do not count as missing outcome days. The 28-calendar-day review schedule, candidates, costs, and evidence thresholds other than this calendar correction remain frozen. The correction was made without viewing prospective model outcomes. Live signals may only execute at a close strictly after their actual capture timestamp.
