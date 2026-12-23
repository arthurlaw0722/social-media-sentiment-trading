# NVDA & TSLA | Real US equity walk-forward validation

Archive: [StephanAkkerman/financial-tweets-stocks](https://huggingface.co/datasets/StephanAkkerman/financial-tweets-stocks) · commit `55d170abb5a0103dfcdf528ac0d156b9050b6cdc`.
NLP: ProsusAI/finbert, frozen revision `0bc2ac10dda6929bcb1f77ccc43c7ec5c424f031`. Genuine Yahoo Finance hourly regular-session bars, XNYS calendar.

## Predeclared study design

Initial 90 calendar days; expanding refits every 14 days; independent purged 70/15/15 fit/calibration/policy partitions. Use exact source-close elapsed 1h/4h labels, never bridge overnight gaps as one-hour returns. Use an hourly grid anchored at UTC :30 (NYSE local-hour bar closes), preserving the six native full bars separately. The final 30-minute stub closes at session end and is assigned to its next :30 decision; its actual quote timestamp is retained. It never creates a one-hour label. No prices filled during closures. Equity calibration/policy minimum is 12 labelled observations rather than 20 because exact 4h labels are limited to two per normal session; both calibration classes still required.

FinBERT plus fixed equity slang: earnings beat +0.80, guidance cut −0.85, price target raised +0.70, short squeeze +0.65. Raw social buckets retained 24/7. At the next true regular hourly close, consume all completed hourly post buckets since the previous true regular hourly close (the close-capped stub does not consume post-close information), apply 4h half-life to score numerator and retain undamped weight denominator so old information fades toward zero. Full model adds session-decayed sentiment and accumulated count. Active = ≥3 clean posts in latest rolling 3h (all UTC hours).

Strategies: model-specific Q90 entry / Q75 or silent exit, minimum 1h/4h regular traded duration (terminal liquidation excepted), next eligible observed close. Ignore stale previous-session orders; carry existing positions through closure until a fresh eligible priced signal. 5 bps all-in per side (2.5 bps commission, 2.5 bps slippage), annualized Sharpe sqrt(252) using NY session-date equity changes. Cost assumptions are research parameters, not broker quotes.

Both model variants share OOS labels. Five-session-day paired block tests on daily mean log-loss improvement and incremental net return, Holm family across both assets/horizons/model types; conditional test uses calendar-day blocks and separate Holm family. Sparse regimes may be untestable. These are historical associations, not evidence of guaranteed alpha.

Price returns exclude cash dividends; verify splits/corporate actions independently. Yahoo data and archive coverage are limited; archive accounts are not representative of all social discussion. No raw posts or exact market quotes redistributed. FinBERT weights are non-commercial research licensed; no commercial deployment claimed.

## NVDA

- UTC interval 2026-04-21T20:30:00+00:00 → 2026-10-21T14:30:00+00:00; 883 verified native regular bars, 883 priced hourly decision buckets; 3503 unpriced grid hours.
- Corporate actions: no splits; cash dividend events 2, excluded from modeled price returns.
- Raw posts 1185, filtered 458, retained 727; 357 closure posts. Social coverage: 12.4% of all clock hours; 278 price buckets have same-hour posts.

### Horizon 1h

7 folds; OOS 2026-07-20T21:30:00+00:00 → 2026-10-21T14:30:00+00:00; 325 eligible exact-duration labels.

| Model | Regime | n | A AUC | B AUC | A IC | B IC | A log-loss | B log-loss | Conditional Holm p |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| xgboost | all | 325 | 0.5059 | 0.5001 | 0.0125 | 0.0120 | 0.7056 | 0.7050 | — |
| logistic | all | 325 | 0.5130 | 0.5145 | -0.0104 | -0.0125 | 0.7033 | 0.7027 | — |
| xgboost | active | 43 | 0.4956 | 0.5263 | 0.1139 | 0.1302 | 0.7241 | 0.7125 | — |
| logistic | active | 43 | 0.5022 | 0.5439 | 0.1037 | 0.0985 | 0.7205 | 0.7085 | — |
| xgboost | silent | 282 | 0.5128 | 0.4997 | 0.0105 | 0.0064 | 0.7028 | 0.7038 | 1.0000 |
| logistic | silent | 282 | 0.5172 | 0.5098 | -0.0173 | -0.0264 | 0.7007 | 0.7018 | 1.0000 |

| Strategy | Net % | Gross same fills % | Sharpe (252) | Max DD % | Win % | Trades |
|---|---:|---:|---:|---:|---:|---:|
| logistic_full | -1.88 | -1.39 | -1.14 | 3.11 | 40.00 | 5 |
| logistic_baseline | -3.28 | -0.13 | -0.53 | 8.69 | 43.75 | 32 |
| logistic_baseline_matched_gate | -1.39 | -0.99 | -0.82 | 3.46 | 75.00 | 4 |
| xgboost_full | -0.28 | -0.18 | -1.95 | 0.28 | 0.00 | 1 |
| xgboost_baseline | -2.78 | 1.18 | -0.44 | 9.59 | 45.00 | 40 |
| xgboost_baseline_matched_gate | -1.83 | -1.64 | -1.09 | 3.41 | 50.00 | 2 |
| buy_hold | 6.39 | 6.50 | 0.84 | 11.48 | 100.00 | 1 |

| Model | Predictive paired Holm p | Economic paired Holm p |
|---|---:|---:|
| logistic | 1.0000 | 1.0000 |
| xgboost | 1.0000 | 1.0000 |

### Horizon 4h

7 folds; OOS 2026-07-20T21:30:00+00:00 → 2026-10-21T14:30:00+00:00; 130 eligible exact-duration labels.

| Model | Regime | n | A AUC | B AUC | A IC | B IC | A log-loss | B log-loss | Conditional Holm p |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| xgboost | all | 130 | 0.5519 | 0.5649 | 0.1166 | 0.0968 | 0.6968 | 0.6910 | — |
| logistic | all | 130 | 0.5341 | 0.5709 | 0.0835 | 0.1468 | 0.7014 | 0.7050 | — |
| xgboost | active | 14 | 0.6327 | 0.5306 | 0.1868 | -0.0681 | 0.6684 | 0.6810 | — |
| logistic | active | 14 | 0.5306 | 0.6122 | 0.0769 | 0.1648 | 0.7088 | 0.6600 | — |
| xgboost | silent | 116 | 0.5464 | 0.5739 | 0.1073 | 0.1161 | 0.7003 | 0.6922 | 1.0000 |
| logistic | silent | 116 | 0.5388 | 0.5621 | 0.0850 | 0.1481 | 0.7005 | 0.7104 | 1.0000 |

| Strategy | Net % | Gross same fills % | Sharpe (252) | Max DD % | Win % | Trades |
|---|---:|---:|---:|---:|---:|---:|
| logistic_full | 1.25 | 1.86 | 0.95 | 1.72 | 66.67 | 6 |
| logistic_baseline | 4.09 | 5.35 | 1.42 | 3.66 | 58.33 | 12 |
| logistic_baseline_matched_gate | 0.17 | 0.37 | 0.25 | 1.03 | 50.00 | 2 |
| xgboost_full | -0.80 | -0.40 | -0.47 | 3.69 | 75.00 | 4 |
| xgboost_baseline | 14.70 | 16.20 | 2.53 | 5.43 | 69.23 | 13 |
| xgboost_baseline_matched_gate | 7.08 | 7.62 | 1.88 | 3.10 | 80.00 | 5 |
| buy_hold | 6.39 | 6.50 | 0.84 | 11.48 | 100.00 | 1 |

| Model | Predictive paired Holm p | Economic paired Holm p |
|---|---:|---:|
| logistic | 1.0000 | 1.0000 |
| xgboost | 1.0000 | 1.0000 |

## TSLA

- UTC interval 2026-04-21T20:30:00+00:00 → 2026-10-21T14:30:00+00:00; 883 verified native regular bars, 883 priced hourly decision buckets; 3503 unpriced grid hours.
- Corporate actions: no splits; cash dividend events 0, excluded from modeled price returns.
- Raw posts 688, filtered 215, retained 473; 201 closure posts. Social coverage: 8.2% of all clock hours; 200 price buckets have same-hour posts.

### Horizon 1h

7 folds; OOS 2026-07-20T21:30:00+00:00 → 2026-10-21T14:30:00+00:00; 325 eligible exact-duration labels.

| Model | Regime | n | A AUC | B AUC | A IC | B IC | A log-loss | B log-loss | Conditional Holm p |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| xgboost | all | 325 | 0.4681 | 0.4647 | -0.0664 | -0.0664 | 0.7201 | 0.7164 | — |
| logistic | all | 325 | 0.4826 | 0.4839 | -0.0258 | -0.0248 | 0.7199 | 0.7217 | — |
| xgboost | active | 30 | 0.4842 | 0.4887 | -0.1030 | -0.0759 | 0.7299 | 0.7125 | — |
| logistic | active | 30 | 0.4570 | 0.5204 | 0.0202 | -0.0194 | 0.7356 | 0.6936 | — |
| xgboost | silent | 295 | 0.4718 | 0.4669 | -0.0658 | -0.0698 | 0.7192 | 0.7168 | 1.0000 |
| logistic | silent | 295 | 0.4911 | 0.4797 | -0.0270 | -0.0277 | 0.7183 | 0.7246 | 1.0000 |

| Strategy | Net % | Gross same fills % | Sharpe (252) | Max DD % | Win % | Trades |
|---|---:|---:|---:|---:|---:|---:|
| logistic_full | -5.09 | -4.42 | -2.84 | 5.09 | 28.57 | 7 |
| logistic_baseline | -6.34 | -3.30 | -0.45 | 19.89 | 46.88 | 32 |
| logistic_baseline_matched_gate | -5.56 | -5.28 | -3.22 | 5.59 | 0.00 | 3 |
| xgboost_full | -1.68 | -1.48 | -1.67 | 2.28 | 50.00 | 2 |
| xgboost_baseline | 2.93 | 6.91 | 0.65 | 6.77 | 39.47 | 38 |
| xgboost_baseline_matched_gate | -0.13 | 0.07 | -1.21 | 0.19 | 50.00 | 2 |
| buy_hold | 0.50 | 0.60 | 0.28 | 22.06 | 100.00 | 1 |

| Model | Predictive paired Holm p | Economic paired Holm p |
|---|---:|---:|
| logistic | 1.0000 | 1.0000 |
| xgboost | 1.0000 | 1.0000 |

### Horizon 4h

7 folds; OOS 2026-07-20T21:30:00+00:00 → 2026-10-21T14:30:00+00:00; 130 eligible exact-duration labels.

| Model | Regime | n | A AUC | B AUC | A IC | B IC | A log-loss | B log-loss | Conditional Holm p |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| xgboost | all | 130 | 0.5035 | 0.5526 | -0.0181 | 0.0524 | 0.7168 | 0.7037 | — |
| logistic | all | 130 | 0.4751 | 0.4498 | -0.0656 | -0.1123 | 0.7469 | 0.8259 | — |
| xgboost | active | 12 | 0.1806 | 0.1944 | -0.4308 | -0.3217 | 0.8995 | 0.8887 | — |
| logistic | active | 12 | 0.1389 | 0.2778 | -0.5175 | -0.5594 | 1.0074 | 1.0159 | — |
| xgboost | silent | 118 | 0.5409 | 0.5957 | 0.0512 | 0.1269 | 0.6982 | 0.6849 | 0.4864 |
| logistic | silent | 118 | 0.5147 | 0.4774 | 0.0137 | -0.0459 | 0.7204 | 0.8066 | 1.0000 |

| Strategy | Net % | Gross same fills % | Sharpe (252) | Max DD % | Win % | Trades |
|---|---:|---:|---:|---:|---:|---:|
| logistic_full | -2.15 | -1.85 | -1.59 | 2.60 | 33.33 | 3 |
| logistic_baseline | 22.54 | 24.64 | 3.51 | 5.46 | 52.94 | 17 |
| logistic_baseline_matched_gate | 4.79 | 5.21 | 2.23 | 2.21 | 75.00 | 4 |
| xgboost_full | 2.57 | 3.08 | 1.95 | 0.85 | 40.00 | 5 |
| xgboost_baseline | 9.48 | 12.26 | 1.70 | 5.98 | 44.00 | 25 |
| xgboost_baseline_matched_gate | -2.71 | -2.13 | -1.22 | 6.15 | 33.33 | 6 |
| buy_hold | 0.50 | 0.60 | 0.28 | 22.06 | 100.00 | 1 |

| Model | Predictive paired Holm p | Economic paired Holm p |
|---|---:|---:|
| logistic | 1.0000 | 1.0000 |
| xgboost | 0.3008 | 0.7792 |

## Interpretation

- NVDA 1h: active n=43, A/B AUC 0.4956 / 0.5263; full-model net -0.28%, 1 trades. Small active cohorts and multiplicity limit inference.
- NVDA 4h: active n=14, A/B AUC 0.6327 / 0.5306; full-model net -0.80%, 4 trades. Small active cohorts and multiplicity limit inference.
- TSLA 1h: active n=30, A/B AUC 0.4842 / 0.4887; full-model net -1.68%, 2 trades. Small active cohorts and multiplicity limit inference.
- TSLA 4h: active n=12, A/B AUC 0.1806 / 0.1944; full-model net 2.57%, 5 trades. Small active cohorts and multiplicity limit inference.

Independent later evaluation is needed before any claim of tradable alpha. Do not adjust thresholds on these outcomes.
