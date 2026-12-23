# BTC & ETH | Expanding walk-forward sentiment validation

**Archive:** [StephanAkkerman/financial-tweets-crypto](https://huggingface.co/datasets/StephanAkkerman/financial-tweets-crypto) · revision `c4b17a94a667af3da1c9ed5144f998e3a4f29966`.
Real archived posts and Binance spot 1h BTC/USDT and ETH/USDT prices. No synthetic fallback.

## Research contract

First 90 calendar days for training; expanding refit every 14 days. Within each fold, chronological 70/15/15 fit/calibration/policy partitions with label purges at each boundary. Model A uses market data only; Model B adds sentiment, post age, 4-hour half-life decay toward zero, and trailing 3h clean post count. XGBoost is primary; logistic is a robustness check. **This archive was inspected in the earlier static study; these are retrospective walk-forward results, not a fresh untouched experiment.** Freeze this design and test on later independent data.

Each model uses its own 90th-percentile entry and 75th-percentile exit probability computed on the independent trailing policy slice of that fold, strictly before OOS; enter above that threshold and, for B and matched-gate A, require ≥3 clean posts in the latest three hourly buckets. After entry, hold at least the forecast horizon (4h for 4H, 1h for 1H); then exit only below the fold policy Q75 or if social activity is silent (pure A has no social gate). Terminal liquidation is the sole minimum-hold exception. Carry positions between folds, execute next observed hourly close, 15 bps per side. Active = ≥3 posts/3h; silent/low = fewer (not necessarily zero). Age is in completed hourly buckets; an observed bucket resets age to zero. Before any observation, decay is neutral and age missing.

One-sided paired circular-block bootstrap (7 UTC days, 4,999 draws, centred under H0) tests positive improvement in daily log-loss and net daily return separately. Holm correction across the eight asset × horizon × model comparisons per outcome. A retrospective study is not proof of persistent alpha. A non-significant result does not establish that no edge exists. Conditional paired log-loss uses count-weighted calendar-day block resampling retaining empty days, with a separate Holm family of 16 stratum/model/horizon/asset comparisons; fewer than 28 observed days or 30 labels is untestable. Conditional AUC and IC remain descriptive.

Volatility regimes are assigned from the **previous** completed UTC week; threshold is the median completed training-week realized volatility, not a full-sample cutoff. No trades are changed by regime grouping. Regime returns compound only days in that group; they are descriptive counterfactual subsets, not separate deployable strategies.

The archive samples selected social accounts; hours without observed posts are not evidence of market-wide silence. Publication/collection/edit availability proxies and contemporaneous influence metadata are imperfect. Results reflect this archive and selected period only. Missing stats are shown as —.

## BTC

- Shared UTC market interval: 2026-04-21T16:00:00+00:00 to 2026-10-21T16:00:00+00:00 (exclusive opens).
- Matched post availability: 2026-04-21T16:50:13+00:00 to 2026-10-21T15:21:35+00:00.
- Archive rows scanned: 104,379; asset raw 2,595, removed 231 (8.9%), retained 2,364.
- Valid 1h candles 4,392/4,392; sentiment observed 1,523 hours (34.7%), volume z valid 4,224; longest clean-post gap 81.3 hours.
- NLP model revision: `9e37c910fe87727cb842a9ac55c6388256fe0f15`.

### Horizon 1h

OOS 2026-07-20T17:00:00+00:00 → 2026-10-21T16:00:00+00:00; 2,231 labels; 1,510 fit / 323 calibration / 2 purged (first fold).

| Model | ROC-AUC ↑ | Log-loss ↓ | Brier ↓ | Spearman IC ↑ |
|---|---:|---:|---:|---:|
| logistic A · Price only | 0.5016 | 0.6934 | 0.2502 | -0.0000 |
| logistic B · Price + sentiment | 0.4997 | 0.6970 | 0.2517 | -0.0038 |
| xgboost A · Price only | 0.5210 | 0.6926 | 0.2497 | 0.0285 |
| xgboost B · Price + sentiment | 0.5235 | 0.6922 | 0.2495 | 0.0331 |

#### Conditional OOS by social attention

| Social regime | Labels | Model | A AUC | B AUC | A Log-loss | B Log-loss | A IC | B IC | Conditional Holm p (log-loss) |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|
| all | 2231 | xgboost | 0.5210 | 0.5235 | 0.6926 | 0.6922 | 0.0285 | 0.0331 | — |
| all | 2231 | logistic | 0.5016 | 0.4997 | 0.6934 | 0.6970 | -0.0000 | -0.0038 | — |
| active | 497 | xgboost | 0.5376 | 0.5446 | 0.6914 | 0.6900 | 0.0497 | 0.0584 | 1.0000 |
| active | 497 | logistic | 0.5130 | 0.5035 | 0.6919 | 0.6927 | 0.0065 | 0.0124 | 1.0000 |
| silent | 1734 | xgboost | 0.5164 | 0.5175 | 0.6929 | 0.6929 | 0.0215 | 0.0245 | 1.0000 |
| silent | 1734 | logistic | 0.4978 | 0.4982 | 0.6939 | 0.6982 | -0.0045 | -0.0097 | 1.0000 |

#### Walk-forward threshold audit

| Fold first decision UTC | Fit / Cal / Policy | OOS labels | XGB A Q90 | XGB B Q90 |
|---|---:|---:|---:|---:|
| 2026-07-20T17:00:00+00:00 | 1510 / 323 / 324 | 336 | 0.4961 | 0.5426 |
| 2026-08-03T17:00:00+00:00 | 1745 / 373 / 375 | 336 | 0.5492 | 0.5628 |
| 2026-08-17T17:00:00+00:00 | 1980 / 424 / 425 | 336 | 0.5286 | 0.5223 |
| 2026-08-31T17:00:00+00:00 | 2215 / 474 / 476 | 336 | 0.5298 | 0.5037 |
| 2026-09-14T17:00:00+00:00 | 2451 / 524 / 526 | 336 | 0.5414 | 0.5262 |
| 2026-09-28T17:00:00+00:00 | 2686 / 575 / 576 | 336 | 0.5364 | 0.5469 |
| 2026-10-12T17:00:00+00:00 | 2921 / 625 / 627 | 215 | 0.4996 | 0.5357 |

| Model pair (B vs A) | Log-loss improvement/day | raw p | Holm p | Net daily return lift (bp) | raw p | Holm p |
|---|---:|---:|---:|---:|---:|---:|
| logistic | -0.003490 | 0.9108 | 1.0000 | -2.54 | 0.8564 | 1.0000 |
| xgboost | 0.000689 | 0.1648 | 1.0000 | -2.58 | 0.9488 | 1.0000 |

| Strategy | Net return % | Gross same fills % | Cost drag pp | Sharpe (ann.) | Max drawdown % | Win rate % | Trades |
|---|---:|---:|---:|---:|---:|---:|---:|
| logistic_full | -11.67 | 1.41 | 13.08 | -6.90 | 11.67 | 21.74 | 46 |
| logistic_baseline | -21.66 | -0.40 | 21.27 | -7.78 | 22.60 | 31.25 | 80 |
| logistic_baseline_matched_gate | -9.53 | 0.50 | 10.02 | -6.90 | 9.58 | 22.86 | 35 |
| xgboost_full | -8.33 | 3.05 | 11.39 | -7.43 | 8.59 | 17.95 | 39 |
| xgboost_baseline | -24.55 | 10.48 | 35.02 | -11.00 | 25.42 | 21.26 | 127 |
| xgboost_baseline_matched_gate | -6.07 | 4.02 | 10.09 | -6.34 | 6.08 | 20.59 | 34 |
| buy_hold | 28.51 | 28.90 | 0.39 | 2.74 | 7.98 | 100.00 | 1 |

Training median weekly volatility: 4.77% (12 weeks).

| Prior-week regime | OOS labels | A AUC | B AUC | A log-loss | B log-loss | Days | B net % | A matched net % | Buy & hold net % |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| high | 904 | 0.5336 | 0.5333 | 0.6914 | 0.6919 | 38 | -3.52 | -2.40 | 8.32 |
| low | 1327 | 0.5131 | 0.5256 | 0.6934 | 0.6924 | 56 | -4.99 | -3.76 | 18.64 |
| unknown | 0 | — | — | — | — | 0 | — | — | — |

### Horizon 4h

OOS 2026-07-20T17:00:00+00:00 → 2026-10-21T16:00:00+00:00; 2,228 labels; 1,505 fit / 319 calibration / 8 purged (first fold).

| Model | ROC-AUC ↑ | Log-loss ↓ | Brier ↓ | Spearman IC ↑ |
|---|---:|---:|---:|---:|
| logistic A · Price only | 0.5316 | 0.6923 | 0.2495 | 0.0460 |
| logistic B · Price + sentiment | 0.5262 | 0.7010 | 0.2529 | 0.0350 |
| xgboost A · Price only | 0.5221 | 0.6921 | 0.2495 | 0.0227 |
| xgboost B · Price + sentiment | 0.5329 | 0.6936 | 0.2502 | 0.0312 |

#### Conditional OOS by social attention

| Social regime | Labels | Model | A AUC | B AUC | A Log-loss | B Log-loss | A IC | B IC | Conditional Holm p (log-loss) |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|
| all | 2228 | xgboost | 0.5221 | 0.5329 | 0.6921 | 0.6936 | 0.0227 | 0.0312 | — |
| all | 2228 | logistic | 0.5316 | 0.5262 | 0.6923 | 0.7010 | 0.0460 | 0.0350 | — |
| active | 496 | xgboost | 0.5648 | 0.5790 | 0.6873 | 0.6854 | 0.0583 | 0.0783 | 1.0000 |
| active | 496 | logistic | 0.5449 | 0.5180 | 0.6957 | 0.7057 | 0.0474 | -0.0100 | 1.0000 |
| silent | 1732 | xgboost | 0.5106 | 0.5174 | 0.6935 | 0.6960 | 0.0117 | 0.0151 | 1.0000 |
| silent | 1732 | logistic | 0.5274 | 0.5268 | 0.6913 | 0.6997 | 0.0440 | 0.0467 | 1.0000 |

#### Walk-forward threshold audit

| Fold first decision UTC | Fit / Cal / Policy | OOS labels | XGB A Q90 | XGB B Q90 |
|---|---:|---:|---:|---:|
| 2026-07-20T17:00:00+00:00 | 1505 / 319 / 324 | 336 | 0.5540 | 0.6075 |
| 2026-08-03T17:00:00+00:00 | 1740 / 370 / 374 | 336 | 0.6049 | 0.6398 |
| 2026-08-17T17:00:00+00:00 | 1975 / 420 / 425 | 336 | 0.5499 | 0.6332 |
| 2026-08-31T17:00:00+00:00 | 2210 / 471 / 475 | 336 | 0.5191 | 0.5239 |
| 2026-09-14T17:00:00+00:00 | 2446 / 521 / 525 | 336 | 0.5613 | 0.5506 |
| 2026-09-28T17:00:00+00:00 | 2681 / 571 / 576 | 336 | 0.5700 | 0.6011 |
| 2026-10-12T17:00:00+00:00 | 2916 / 622 / 626 | 212 | 0.5427 | 0.5433 |

| Model pair (B vs A) | Log-loss improvement/day | raw p | Holm p | Net daily return lift (bp) | raw p | Holm p |
|---|---:|---:|---:|---:|---:|---:|
| logistic | -0.008395 | 0.9184 | 1.0000 | 2.82 | 0.2752 | 1.0000 |
| xgboost | -0.001015 | 0.6764 | 1.0000 | -2.94 | 0.7878 | 1.0000 |

| Strategy | Net return % | Gross same fills % | Cost drag pp | Sharpe (ann.) | Max drawdown % | Win rate % | Trades |
|---|---:|---:|---:|---:|---:|---:|---:|
| logistic_full | -9.01 | -0.13 | 8.88 | -4.25 | 9.01 | 29.03 | 31 |
| logistic_baseline | -19.82 | 6.64 | 26.46 | -5.87 | 20.90 | 31.58 | 95 |
| logistic_baseline_matched_gate | -11.37 | 0.84 | 12.21 | -5.79 | 12.05 | 30.23 | 43 |
| xgboost_full | -6.00 | 1.64 | 7.63 | -3.67 | 6.02 | 30.77 | 26 |
| xgboost_baseline | -16.43 | 9.50 | 25.93 | -5.42 | 18.42 | 35.56 | 90 |
| xgboost_baseline_matched_gate | -3.35 | 6.08 | 9.43 | -2.41 | 4.95 | 38.71 | 31 |
| buy_hold | 28.51 | 28.90 | 0.39 | 2.74 | 7.98 | 100.00 | 1 |

Training median weekly volatility: 4.77% (12 weeks).

| Prior-week regime | OOS labels | A AUC | B AUC | A log-loss | B log-loss | Days | B net % | A matched net % | Buy & hold net % |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| high | 886 | 0.5480 | 0.5511 | 0.6887 | 0.6889 | 38 | -1.72 | -2.08 | 8.32 |
| low | 1303 | 0.5119 | 0.5282 | 0.6945 | 0.6971 | 56 | -4.36 | -1.30 | 18.64 |
| unknown | 0 | — | — | — | — | 0 | — | — | — |

## ETH

- Shared UTC market interval: 2026-04-21T16:00:00+00:00 to 2026-10-21T16:00:00+00:00 (exclusive opens).
- Matched post availability: 2026-04-21T17:56:28+00:00 to 2026-10-21T15:21:35+00:00.
- Archive rows scanned: 104,379; asset raw 989, removed 156 (15.8%), retained 833.
- Valid 1h candles 4,392/4,392; sentiment observed 681 hours (15.5%), volume z valid 4,224; longest clean-post gap 85.6 hours.
- NLP model revision: `9e37c910fe87727cb842a9ac55c6388256fe0f15`.

### Horizon 1h

OOS 2026-07-20T17:00:00+00:00 → 2026-10-21T16:00:00+00:00; 2,231 labels; 1,510 fit / 323 calibration / 2 purged (first fold).

| Model | ROC-AUC ↑ | Log-loss ↓ | Brier ↓ | Spearman IC ↑ |
|---|---:|---:|---:|---:|
| logistic A · Price only | 0.5173 | 0.6939 | 0.2504 | 0.0045 |
| logistic B · Price + sentiment | 0.5082 | 0.6943 | 0.2505 | -0.0101 |
| xgboost A · Price only | 0.5243 | 0.6918 | 0.2493 | 0.0284 |
| xgboost B · Price + sentiment | 0.5248 | 0.6932 | 0.2500 | 0.0318 |

#### Conditional OOS by social attention

| Social regime | Labels | Model | A AUC | B AUC | A Log-loss | B Log-loss | A IC | B IC | Conditional Holm p (log-loss) |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|
| all | 2231 | xgboost | 0.5243 | 0.5248 | 0.6918 | 0.6932 | 0.0284 | 0.0318 | — |
| all | 2231 | logistic | 0.5173 | 0.5082 | 0.6939 | 0.6943 | 0.0045 | -0.0101 | — |
| active | 151 | xgboost | 0.4938 | 0.4730 | 0.7000 | 0.7042 | 0.0086 | -0.0166 | 1.0000 |
| active | 151 | logistic | 0.4667 | 0.4898 | 0.7084 | 0.7064 | -0.0134 | -0.0157 | 1.0000 |
| silent | 2080 | xgboost | 0.5260 | 0.5292 | 0.6912 | 0.6924 | 0.0288 | 0.0368 | 1.0000 |
| silent | 2080 | logistic | 0.5213 | 0.5100 | 0.6929 | 0.6934 | 0.0063 | -0.0087 | 1.0000 |

#### Walk-forward threshold audit

| Fold first decision UTC | Fit / Cal / Policy | OOS labels | XGB A Q90 | XGB B Q90 |
|---|---:|---:|---:|---:|
| 2026-07-20T17:00:00+00:00 | 1510 / 323 / 324 | 336 | 0.5327 | 0.5559 |
| 2026-08-03T17:00:00+00:00 | 1745 / 373 / 375 | 336 | 0.5428 | 0.5632 |
| 2026-08-17T17:00:00+00:00 | 1980 / 424 / 425 | 336 | 0.5440 | 0.5449 |
| 2026-08-31T17:00:00+00:00 | 2215 / 474 / 476 | 336 | 0.5247 | 0.5151 |
| 2026-09-14T17:00:00+00:00 | 2451 / 524 / 526 | 336 | 0.5297 | 0.5477 |
| 2026-09-28T17:00:00+00:00 | 2686 / 575 / 576 | 336 | 0.5886 | 0.5839 |
| 2026-10-12T17:00:00+00:00 | 2921 / 625 / 627 | 215 | 0.5550 | 0.5267 |

| Model pair (B vs A) | Log-loss improvement/day | raw p | Holm p | Net daily return lift (bp) | raw p | Holm p |
|---|---:|---:|---:|---:|---:|---:|
| logistic | -0.000344 | 0.7292 | 1.0000 | -5.00 | 0.8978 | 1.0000 |
| xgboost | -0.001241 | 0.8776 | 1.0000 | -4.72 | 0.9992 | 1.0000 |

| Strategy | Net return % | Gross same fills % | Cost drag pp | Sharpe (ann.) | Max drawdown % | Win rate % | Trades |
|---|---:|---:|---:|---:|---:|---:|---:|
| logistic_full | -8.22 | 0.73 | 8.95 | -4.83 | 8.22 | 22.58 | 31 |
| logistic_baseline | -23.58 | 12.23 | 35.81 | -6.37 | 24.01 | 35.16 | 128 |
| logistic_baseline_matched_gate | -3.78 | 1.26 | 5.04 | -2.82 | 3.90 | 35.29 | 17 |
| xgboost_full | -5.34 | -0.38 | 4.96 | -6.33 | 5.34 | 17.65 | 17 |
| xgboost_baseline | -31.76 | 8.67 | 40.43 | -8.85 | 33.60 | 25.16 | 155 |
| xgboost_baseline_matched_gate | -1.03 | 1.38 | 2.41 | -2.55 | 1.11 | 25.00 | 8 |
| buy_hold | 31.30 | 31.70 | 0.39 | 2.21 | 16.02 | 100.00 | 1 |

Training median weekly volatility: 6.65% (12 weeks).

| Prior-week regime | OOS labels | A AUC | B AUC | A log-loss | B log-loss | Days | B net % | A matched net % | Buy & hold net % |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| high | 400 | 0.5536 | 0.5398 | 0.6885 | 0.6955 | 17 | -1.09 | 0.06 | 9.05 |
| low | 1831 | 0.5262 | 0.5289 | 0.6925 | 0.6927 | 77 | -4.29 | -1.08 | 20.41 |
| unknown | 0 | — | — | — | — | 0 | — | — | — |

### Horizon 4h

OOS 2026-07-20T17:00:00+00:00 → 2026-10-21T16:00:00+00:00; 2,228 labels; 1,505 fit / 319 calibration / 8 purged (first fold).

| Model | ROC-AUC ↑ | Log-loss ↓ | Brier ↓ | Spearman IC ↑ |
|---|---:|---:|---:|---:|
| logistic A · Price only | 0.5324 | 0.6953 | 0.2505 | 0.0301 |
| logistic B · Price + sentiment | 0.5128 | 0.6918 | 0.2493 | -0.0078 |
| xgboost A · Price only | 0.5455 | 0.6873 | 0.2472 | 0.0589 |
| xgboost B · Price + sentiment | 0.5269 | 0.6910 | 0.2489 | 0.0196 |

#### Conditional OOS by social attention

| Social regime | Labels | Model | A AUC | B AUC | A Log-loss | B Log-loss | A IC | B IC | Conditional Holm p (log-loss) |
|---|---:|---|---:|---:|---:|---:|---:|---:|---:|
| all | 2228 | xgboost | 0.5455 | 0.5269 | 0.6873 | 0.6910 | 0.0589 | 0.0196 | — |
| all | 2228 | logistic | 0.5324 | 0.5128 | 0.6953 | 0.6918 | 0.0301 | -0.0078 | — |
| active | 151 | xgboost | 0.5761 | 0.5296 | 0.6748 | 0.6876 | 0.1479 | -0.0137 | 1.0000 |
| active | 151 | logistic | 0.5586 | 0.4669 | 0.7235 | 0.6954 | -0.0010 | -0.1053 | 1.0000 |
| silent | 2077 | xgboost | 0.5439 | 0.5268 | 0.6882 | 0.6912 | 0.0526 | 0.0226 | 1.0000 |
| silent | 2077 | logistic | 0.5310 | 0.5155 | 0.6933 | 0.6915 | 0.0325 | 0.0002 | 1.0000 |

#### Walk-forward threshold audit

| Fold first decision UTC | Fit / Cal / Policy | OOS labels | XGB A Q90 | XGB B Q90 |
|---|---:|---:|---:|---:|
| 2026-07-20T17:00:00+00:00 | 1505 / 319 / 324 | 336 | 0.5626 | 0.5868 |
| 2026-08-03T17:00:00+00:00 | 1740 / 370 / 374 | 336 | 0.5628 | 0.5404 |
| 2026-08-17T17:00:00+00:00 | 1975 / 420 / 425 | 336 | 0.6679 | 0.5695 |
| 2026-08-31T17:00:00+00:00 | 2210 / 471 / 475 | 336 | 0.5767 | 0.5597 |
| 2026-09-14T17:00:00+00:00 | 2446 / 521 / 525 | 336 | 0.5733 | 0.5709 |
| 2026-09-28T17:00:00+00:00 | 2681 / 571 / 576 | 336 | 0.6299 | 0.6320 |
| 2026-10-12T17:00:00+00:00 | 2916 / 622 / 626 | 212 | 0.5909 | 0.5700 |

| Model pair (B vs A) | Log-loss improvement/day | raw p | Holm p | Net daily return lift (bp) | raw p | Holm p |
|---|---:|---:|---:|---:|---:|---:|
| logistic | 0.003513 | 0.2162 | 1.0000 | -4.11 | 0.7522 | 1.0000 |
| xgboost | -0.003493 | 0.9080 | 1.0000 | -0.08 | 0.5332 | 1.0000 |

| Strategy | Net return % | Gross same fills % | Cost drag pp | Sharpe (ann.) | Max drawdown % | Win rate % | Trades |
|---|---:|---:|---:|---:|---:|---:|---:|
| logistic_full | -5.87 | 1.17 | 7.03 | -2.35 | 7.86 | 37.50 | 24 |
| logistic_baseline | -12.53 | 10.55 | 23.08 | -3.45 | 15.39 | 44.87 | 78 |
| logistic_baseline_matched_gate | -2.02 | 0.66 | 2.68 | -3.21 | 2.42 | 44.44 | 9 |
| xgboost_full | -3.11 | 1.66 | 4.77 | -2.15 | 5.26 | 31.25 | 16 |
| xgboost_baseline | -16.89 | 5.99 | 22.88 | -3.38 | 21.25 | 32.10 | 81 |
| xgboost_baseline_matched_gate | -3.01 | -0.66 | 2.36 | -3.29 | 3.12 | 25.00 | 8 |
| buy_hold | 31.30 | 31.70 | 0.39 | 2.21 | 16.02 | 100.00 | 1 |

Training median weekly volatility: 6.65% (12 weeks).

| Prior-week regime | OOS labels | A AUC | B AUC | A log-loss | B log-loss | Days | B net % | A matched net % | Buy & hold net % |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| high | 391 | 0.5358 | 0.5015 | 0.6879 | 0.7015 | 17 | -0.34 | -1.66 | 9.05 |
| low | 1798 | 0.5502 | 0.5370 | 0.6877 | 0.6891 | 77 | -2.78 | -1.37 | 20.41 |
| unknown | 0 | — | — | — | — | 0 | — | — | — |

## Reproduce this frozen study

```bash
python run_real_validation.py --dataset StephanAkkerman/financial-tweets-crypto --revision c4b17a94a667af3da1c9ed5144f998e3a4f29966 --months 6 --end 2026-10-21T16:00:00+00:00 --model-revision 9e37c910fe87727cb842a9ac55c6388256fe0f15
```

## Interpretation

- **BTC, primary 1h XGBoost:** no joint statistical evidence of incremental predictive and economic alpha in this run.
  AUC change 0.0025; net return lift vs matched-gate baseline -2.26 pp, vs buy & hold -36.84 pp.
- **ETH, primary 1h XGBoost:** no joint statistical evidence of incremental predictive and economic alpha in this run.
  AUC change 0.0005; net return lift vs matched-gate baseline -4.31 pp, vs buy & hold -36.64 pp.

Data source licence and provider terms apply; no identifiable raw posts are redistributed. Forecasts are historical as-of predictions. Run a fresh frozen holdout before iterative tuning.
