# Market Pulse | Six new assets in the ten-asset universe

Frozen historical archives; expanding 90-day training, 14-day refits, purged calibration and policy, Q90/Q75 hysteresis. No live trading.
Each asset has its own observed archive endpoints. Sparse archives measure source coverage, not market-wide silence. A gap exceeding 14 days is explicitly exploratory, not continuous social coverage.

| Asset | Clock-hour coverage | Clean posts | 4h price AUC | 4h + sentiment AUC | Net return | Trades |
|---|---:|---:|---:|---:|---:|---:|
| SOL | 8.2% | 398 | 0.4922 | 0.5024 | -0.51% | 1 |
| BNB | 0.8% | 36 | 0.4845 | 0.4905 | 0.00% | 0 |
| XRP | 3.3% | 146 | 0.5121 | 0.5032 | 2.90% | 1 |
| AAPL | 7.0% | 387 | 0.4999 | 0.4699 | 0.00% | 0 |
| MSFT | 6.4% | 324 | 0.4317 | 0.4363 | -0.46% | 1 |
| AMD | 5.0% | 259 | 0.5175 | 0.5012 | 0.00% | 0 |

## Full OOS and conditional results

| Asset | Horizon | Regime | n | Price AUC | Full AUC | Price IC | Full IC |
|---|---|---|---:|---:|---:|---:|---:|
| SOL | 1h | all | 2230 | 0.5109 | 0.5035 | 0.0164 | 0.0055 |
| SOL | 1h | active | 20 | 0.4242 | 0.4242 | -0.0707 | -0.2286 |
| SOL | 1h | silent | 2210 | 0.5112 | 0.5038 | 0.0174 | 0.0069 |
| SOL | 4h | all | 2227 | 0.4922 | 0.5024 | -0.0268 | -0.0107 |
| SOL | 4h | active | 20 | 0.1500 | 0.1900 | -0.6556 | -0.5925 |
| SOL | 4h | silent | 2207 | 0.4957 | 0.5051 | -0.0190 | -0.0039 |
| BNB | 1h | all | 2108 | 0.4938 | 0.4805 | -0.0017 | -0.0292 |
| BNB | 1h | active | 0 | — | — | — | — |
| BNB | 1h | silent | 2108 | 0.4938 | 0.4805 | -0.0017 | -0.0292 |
| BNB | 4h | all | 2105 | 0.4845 | 0.4905 | -0.0380 | -0.0250 |
| BNB | 4h | active | 0 | — | — | — | — |
| BNB | 4h | silent | 2105 | 0.4845 | 0.4905 | -0.0380 | -0.0250 |
| XRP | 1h | all | 2230 | 0.5069 | 0.4912 | 0.0206 | -0.0073 |
| XRP | 1h | active | 1 | — | — | — | — |
| XRP | 1h | silent | 2229 | 0.5064 | 0.4909 | 0.0195 | -0.0080 |
| XRP | 4h | all | 2227 | 0.5121 | 0.5032 | 0.0050 | 0.0044 |
| XRP | 4h | active | 1 | — | — | — | — |
| XRP | 4h | silent | 2226 | 0.5123 | 0.5028 | 0.0057 | 0.0035 |
| AAPL | 1h | all | 326 | 0.5030 | 0.4982 | 0.0365 | 0.0302 |
| AAPL | 1h | active | 20 | 0.5800 | 0.6100 | 0.0150 | 0.0977 |
| AAPL | 1h | silent | 306 | 0.4938 | 0.4886 | 0.0350 | 0.0251 |
| AAPL | 4h | all | 130 | 0.4999 | 0.4699 | 0.0074 | -0.0421 |
| AAPL | 4h | active | 7 | 0.1667 | 0.1667 | -0.0714 | -0.3214 |
| AAPL | 4h | silent | 123 | 0.5135 | 0.4821 | 0.0265 | -0.0207 |
| MSFT | 1h | all | 320 | 0.4540 | 0.4800 | -0.0817 | -0.0483 |
| MSFT | 1h | active | 13 | 0.5476 | 0.4048 | 0.1374 | -0.2088 |
| MSFT | 1h | silent | 307 | 0.4494 | 0.4818 | -0.0957 | -0.0458 |
| MSFT | 4h | all | 128 | 0.4317 | 0.4363 | -0.1902 | -0.2115 |
| MSFT | 4h | active | 4 | 0.2500 | 0.5000 | -0.4000 | -0.2000 |
| MSFT | 4h | silent | 124 | 0.4419 | 0.4485 | -0.1714 | -0.1896 |
| AMD | 1h | all | 327 | 0.5303 | 0.5443 | 0.0860 | 0.0714 |
| AMD | 1h | active | 15 | 0.6250 | 0.6250 | 0.1179 | 0.1214 |
| AMD | 1h | silent | 312 | 0.5278 | 0.5428 | 0.0855 | 0.0648 |
| AMD | 4h | all | 130 | 0.5175 | 0.5012 | -0.0099 | -0.0491 |
| AMD | 4h | active | 6 | 0.2000 | 0.6000 | -0.4286 | -0.6000 |
| AMD | 4h | silent | 124 | 0.5289 | 0.5034 | 0.0294 | -0.0206 |

## Execution results (XGBoost, matched activity gate)

| Asset | Horizon | Full net % | Price-only net % | Buy & Hold % | Sharpe | Trades |
|---|---|---:|---:|---:|---:|---:|
| SOL | 1h | 0.00 | 0.00 | 39.26 | — | 0 |
| SOL | 4h | -0.51 | -0.29 | 39.26 | -1.9705 | 1 |
| BNB | 1h | 0.00 | 0.00 | 30.83 | — | 0 |
| BNB | 4h | 0.00 | 0.00 | 30.83 | — | 0 |
| XRP | 1h | -0.50 | -0.50 | 23.53 | -1.9705 | 1 |
| XRP | 4h | 2.90 | 0.00 | 23.53 | 1.9705 | 1 |
| AAPL | 1h | -0.67 | -0.67 | 5.38 | -2.3713 | 2 |
| AAPL | 4h | 0.00 | 2.56 | 5.38 | — | 0 |
| MSFT | 1h | -0.19 | -1.00 | 32.91 | -1.5770 | 2 |
| MSFT | 4h | -0.46 | -0.92 | 32.91 | -1.9843 | 1 |
| AMD | 1h | 6.62 | 7.57 | 3.51 | 1.8303 | 2 |
| AMD | 4h | 0.00 | 1.72 | 3.51 | — | 0 |

## Coverage and provenance

- SOL: 2026-04-21T18:00:00+00:00 → 2026-10-21T16:00:00+00:00; longest cleaned-post gap 98.3 hours.
- BNB: 2026-04-26T07:00:00+00:00 → 2026-10-21T03:00:00+00:00; longest cleaned-post gap 575.4 hours.
  Sparse exploratory study: archive gap exceeds 14 days; no evidence of uninterrupted collection.
- XRP: 2026-04-21T18:00:00+00:00 → 2026-10-21T16:00:00+00:00; longest cleaned-post gap 156.2 hours.
- AAPL: 2026-04-21T22:30:00+00:00 → 2026-10-21T15:30:00+00:00.
- MSFT: 2026-04-22T01:30:00+00:00 → 2026-10-19T23:30:00+00:00.
- AMD: 2026-04-21T17:30:00+00:00 → 2026-10-21T00:30:00+00:00.

Full per-asset JSON contains both horizons, active/silent ablations, matched-gate trading curves and paired statistical tests. Equity 252-day Sharpe/5 bps per side; crypto 365-day/15 bps per side. No claim of alpha based on a positive historical return alone.

Prior four frozen studies are preserved: [BTC & ETH](VALIDATION_REPORT.md), [NVDA & TSLA](EQUITY_VALIDATION_REPORT.md). The new six-asset study is one separate multiple-testing family, not a fresh prospective holdout.
