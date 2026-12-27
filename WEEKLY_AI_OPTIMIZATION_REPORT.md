# Market Pulse | Weekly AI optimization audit

Audit as of **2026-12-27T05:36:38.417311+00:00 UTC** · scheduled Sundays 00:15 UTC · shadow-only, no model updates.

**Governance: HOLD_CHAMPION** · no trading or production weight changes.

## Open-license live telemetry (rolling 7 days)

| Asset | Sampled hours | Fully observed hours | Sentiment hours | Mean | SD | Diagnostics |
|---|---:|---:|---:|---:|---:|---|
| BTC | 14 | 0 / 168 | 7 | 58.49 | 14.91 | COLD_START |
| ETH | 14 | 0 / 168 | 0 | — | — | COLD_START |
| SOL | 14 | 0 / 168 | 1 | 58.21 | — | COLD_START |
| BNB | 14 | 0 / 168 | 1 | 66.67 | — | COLD_START |
| XRP | 14 | 0 / 168 | 0 | — | — | COLD_START |
| NVDA | 14 | 0 / 168 | 9 | 43.29 | 24.96 | COLD_START |
| TSLA | 14 | 0 / 168 | 4 | 52.89 | 11.21 | COLD_START |
| AAPL | 14 | 0 / 168 | 8 | 53.80 | 8.50 | COLD_START |
| MSFT | 14 | 0 / 168 | 3 | 36.03 | 24.94 | COLD_START |
| AMD | 14 | 0 / 168 | 2 | 51.17 | 0.68 | COLD_START |

A successful partial GDELT sample is not full hourly coverage. Blank statistics mean insufficient observations. Data coverage is not market-wide silence.
Sources: [GDELT Project](https://www.gdeltproject.org/) and [Alternative.me](https://alternative.me/crypto/api/).

## Frozen historical champion (already-published OOS reference)

| Asset | Horizon | AUC | Log-loss | Net return (%) | Trades |
|---|---:|---:|---:|---:|---:|
| BTC | 1h | 0.5235 | 0.6922 | -8.33 | 39 |
| BTC | 4h | 0.5329 | 0.6936 | -6.00 | 26 |
| ETH | 1h | 0.5248 | 0.6932 | -5.34 | 17 |
| ETH | 4h | 0.5269 | 0.6910 | -3.11 | 16 |
| SOL | 1h | 0.5035 | 0.6953 | 0.00 | 0 |
| SOL | 4h | 0.5024 | 0.6952 | -0.51 | 1 |
| BNB | 1h | 0.4805 | 0.6955 | 0.00 | 0 |
| BNB | 4h | 0.4905 | 0.6961 | 0.00 | 0 |
| XRP | 1h | 0.4912 | 0.6945 | -0.50 | 1 |
| XRP | 4h | 0.5032 | 0.6963 | 2.90 | 1 |
| NVDA | 1h | 0.5001 | 0.7050 | -0.28 | 1 |
| NVDA | 4h | 0.5649 | 0.6910 | -0.80 | 4 |
| TSLA | 1h | 0.4647 | 0.7164 | -1.68 | 2 |
| TSLA | 4h | 0.5526 | 0.7037 | 2.57 | 5 |
| AAPL | 1h | 0.4982 | 0.7097 | -0.67 | 2 |
| AAPL | 4h | 0.4699 | 0.7144 | 0.00 | 0 |
| MSFT | 1h | 0.4800 | 0.7057 | -0.19 | 2 |
| MSFT | 4h | 0.4363 | 0.7606 | -0.46 | 1 |
| AMD | 1h | 0.5443 | 0.6951 | 6.62 | 2 |
| AMD | 4h | 0.5012 | 0.7143 | 0.00 | 0 |

Historical aggregate benchmarks are descriptive only. Already-inspected OOS is not reused for training, challenger selection, or promotion. Public market prices are sampled crypto indices only; no public equity quote licence has been verified.

## Shadow protocol

| Candidate | Entry | Exit | Half-life | Extreme volatility exclusion |
|---|---:|---:|---:|---|
| Champion | Q90 | Q75 | 4h | No |
| Challenger_1_HigherGate | Q93 | Q75 | 4h | No |
| Challenger_2_SlowerDecay | Q90 | Q75 | 6h | No |
| Challenger_3_RegimeFilter | Q90 | Q75 | 4h | Yes |

Private-source drift, price outcomes, and challenger deltas are restricted-derived data and therefore encrypted in the private report. The public report never contains Finnhub/Yahoo/Binance-derived statistics, exact quotes or news text. Public production directional accuracy, calibrated live returns and training-reference PSI are not claimed.

Minimum 48 adequately observed live hours, 30 matched outcomes for exploratory shadow scoring; at least 28 distinct UTC outcome days for crypto or every scheduled XNYS session (minimum 15) in the 28-day block for equities, 100 outcomes, 10 trades per policy, seven-day paired blocks and familywise-adjusted evidence for a promotion recommendation. Formal promotion reviews occur only on fixed, nonoverlapping 28-day windows beginning 2027-01-24; other weekly reports are descriptive. Promotion is a human decision; no automated deployment of weights.
