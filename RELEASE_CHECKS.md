# Release and regression checks

The primary site is [Market Pulse](https://arthurlaw0722.github.io/social-media-sentiment-trading/). GitHub Pages must be configured to use **GitHub Actions**; a branch deployment would omit the encrypted and live telemetry artifacts.

## Repeatable checks

| Check | Expected |
| --- | --- |
| Python regression suite | `python -m pytest -q` |
| Frontend | `cd web && npm ci && npm run typecheck && npm test && npm run build` |
| Checked-in dashboard | Built HTML, JavaScript and CSS match `docs/` |
| Deployment | All 10 open telemetry and 10 encrypted private snapshots, verified SHA-256 against the deployed release |
| Research archive | Separate 10-ticker frozen study with exact source and regime labels |
| Security | AES-GCM authentication rejects wrong keys, tampering and cross-asset substitution; no plaintext provider snapshots in Pages |
| Data outages | Last valid private snapshots retain original timestamps and are explicitly stale; failed recovery preserves the prior deployed site |
| Research governance | Signals execute only after actual availability; equity promotion coverage uses exchange sessions, not calendar-day activity |

The [release quality workflow](.github/workflows/release_quality.yml) runs Python and frontend checks on source changes and pull requests without live API credentials. Code-triggered live deployments also run focused ingestion and privacy regression tests before publishing. Every scheduled live deployment validates both data layers and verifies the hosted files after publishing.

## Interpreting missing fields

Partial GDELT GAL samples are not exhaustive hourly coverage, so a public volume Z-score may remain unavailable even after seven days. The private Z-score requires 168 valid historical hourly observations. Unobserved or invalid features are not replaced by fabricated values. Public equity quotes require redistribution permission. Neither passing CI nor a successful deployment establishes forecasting alpha; the weekly optimizer is a shadow research protocol, not automatic model promotion.

## Validation scope

The frontend, original research engine, API, data contracts, encryption, and new release and calendar regressions are tested on deterministic fixtures. The live site is separately checked through its public URLs; this does not reveal or require the owner's private encryption key. The first formal prospective promotion window has not completed. External providers, GitHub Actions scheduling and licensing constraints remain operational dependencies.
