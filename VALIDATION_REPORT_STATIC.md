# BTC & ETH | Real historical sentiment validation

**Archive:** [StephanAkkerman/financial-tweets-crypto](https://huggingface.co/datasets/StephanAkkerman/financial-tweets-crypto) · revision `c4b17a94a667af3da1c9ed5144f998e3a4f29966`.
Real archived posts and Binance spot 1h BTC/USDT and ETH/USDT prices. No synthetic fallback.

## Research contract

Per horizon: chronological 70% training (purged fit and trailing calibration) / 30% untouched OOS. Model A uses only market data; Model B adds four sentiment features. XGBoost depth 3 is predeclared primary; logistic is a robustness check. No thresholds chosen using this holdout. CryptoBERT's pretrained weights are frozen; this is not a validation of NLP label accuracy.

Probabilities are evaluated on common OOS timestamps. Economic test compares full model versus price-only under the same social-volume gate, isolating the additional model features; pure price-only and buy & hold are listed separately. Long/flat signals execute at the next observed hourly close, 15 bps per entry and exit. Winning trades are net of costs.

One-sided paired circular-block bootstrap (7 UTC days, 4,999 draws, centred under H0) tests positive improvement in daily log-loss and net daily return separately. Holm correction across the eight asset × horizon × model comparisons per outcome. A single historical holdout is not proof of persistent alpha. A non-significant result does not establish that no edge exists.

Volatility regimes are assigned from the **previous** completed UTC week; threshold is the median completed training-week realized volatility, not a full-sample cutoff. No trades are changed by regime grouping. Regime returns compound only days in that group; they are descriptive counterfactual subsets, not separate deployable strategies.

The archive samples selected social accounts; hours without observed posts are not evidence of market-wide silence. Publication/collection/edit availability proxies and contemporaneous influence metadata are imperfect. Results reflect this archive and selected period only. Missing stats are shown as —.

## BTC

- Shared UTC market interval: 2026-04-21T16:00:00+00:00 to 2026-10-21T16:00:00+00:00 (exclusive opens).
- Matched post availability: 2026-04-21T16:50:13+00:00 to 2026-10-21T15:21:35+00:00.
- Archive rows scanned: 104,379; asset raw 2,595, removed 231 (8.9%), retained 2,364.
- Valid 1h candles 4,392/4,392; sentiment observed 1,523 hours (34.7%), volume z valid 4,224; longest clean-post gap 81.3 hours.
- NLP model revision: `9e37c910fe87727cb842a9ac55c6388256fe0f15`.

### Horizon 1h

OOS 2026-08-27T18:00:00+00:00 → 2026-10-21T16:00:00+00:00; 1,318 labels; 2,457 fit / 614 calibration / 2 purged.

| Model | ROC-AUC ↑ | Log-loss ↓ | Brier ↓ | Spearman IC ↑ |
|---|---:|---:|---:|---:|
| logistic A · Price only | 0.5158 | 0.6930 | 0.2499 | 0.0351 |
| logistic B · Price + sentiment | 0.4784 | 0.6932 | 0.2500 | -0.0380 |
| xgboost A · Price only | 0.5411 | 0.6909 | 0.2489 | 0.0543 |
| xgboost B · Price + sentiment | 0.5324 | 0.6921 | 0.2495 | 0.0472 |

| Model pair (B vs A) | Log-loss improvement/day | raw p | Holm p | Net daily return lift (bp) | raw p | Holm p |
|---|---:|---:|---:|---:|---:|---:|
| logistic | -0.000262 | 0.7428 | 1.0000 | 0.00 | 1.0000 | 1.0000 |
| xgboost | -0.001471 | 0.9842 | 1.0000 | 0.00 | 1.0000 | 1.0000 |

| Strategy | Net return % | Sharpe (ann.) | Max drawdown % | Win rate % | Trades |
|---|---:|---:|---:|---:|---:|
| logistic_full | 0.00 | — | 0.00 | — | 0 |
| logistic_baseline | 0.00 | — | 0.00 | — | 0 |
| logistic_baseline_matched_gate | 0.00 | — | 0.00 | — | 0 |
| xgboost_full | 0.00 | — | 0.00 | — | 0 |
| xgboost_baseline | 0.00 | — | 0.00 | — | 0 |
| xgboost_baseline_matched_gate | 0.00 | — | 0.00 | — | 0 |
| buy_hold | 5.16 | 1.10 | 7.98 | 100.00 | 1 |

Training median weekly volatility: 4.46% (17 weeks).

| Prior-week regime | OOS labels | A AUC | B AUC | A log-loss | B log-loss | Days | B net % | A matched net % | Buy & hold net % |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| high | 982 | 0.5469 | 0.5386 | 0.6903 | 0.6917 | 42 | 0.00 | 0.00 | 1.55 |
| low | 336 | 0.5206 | 0.5109 | 0.6927 | 0.6933 | 14 | 0.00 | 0.00 | 3.55 |
| unknown | 0 | — | — | — | — | 0 | — | — | — |

### Horizon 4h

OOS 2026-08-27T16:00:00+00:00 → 2026-10-21T16:00:00+00:00; 1,317 labels; 2,452 fit / 611 calibration / 8 purged.

| Model | ROC-AUC ↑ | Log-loss ↓ | Brier ↓ | Spearman IC ↑ |
|---|---:|---:|---:|---:|
| logistic A · Price only | 0.5578 | 0.6922 | 0.2495 | 0.0943 |
| logistic B · Price + sentiment | 0.4581 | 0.6946 | 0.2507 | -0.0694 |
| xgboost A · Price only | 0.5429 | 0.6909 | 0.2489 | 0.0545 |
| xgboost B · Price + sentiment | 0.5401 | 0.6909 | 0.2489 | 0.0559 |

| Model pair (B vs A) | Log-loss improvement/day | raw p | Holm p | Net daily return lift (bp) | raw p | Holm p |
|---|---:|---:|---:|---:|---:|---:|
| logistic | -0.002561 | 0.9834 | 1.0000 | -0.15 | 0.9392 | 1.0000 |
| xgboost | -0.000039 | 0.5106 | 1.0000 | 0.00 | 1.0000 | 1.0000 |

| Strategy | Net return % | Sharpe (ann.) | Max drawdown % | Win rate % | Trades |
|---|---:|---:|---:|---:|---:|
| logistic_full | -0.08 | -2.55 | 0.15 | 0.00 | 1 |
| logistic_baseline | 0.00 | — | 0.00 | — | 0 |
| logistic_baseline_matched_gate | 0.00 | — | 0.00 | — | 0 |
| xgboost_full | 0.00 | — | 0.00 | — | 0 |
| xgboost_baseline | 0.00 | — | 0.00 | — | 0 |
| xgboost_baseline_matched_gate | 0.00 | — | 0.00 | — | 0 |
| buy_hold | 4.87 | 1.05 | 7.98 | 100.00 | 1 |

Training median weekly volatility: 4.46% (17 weeks).

| Prior-week regime | OOS labels | A AUC | B AUC | A log-loss | B log-loss | Days | B net % | A matched net % | Buy & hold net % |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| high | 963 | 0.5568 | 0.5513 | 0.6898 | 0.6899 | 42 | 0.00 | 0.00 | 1.27 |
| low | 330 | 0.5038 | 0.5483 | 0.6946 | 0.6935 | 14 | 0.00 | 0.00 | 3.55 |
| unknown | 0 | — | — | — | — | 0 | — | — | — |

## ETH

- Shared UTC market interval: 2026-04-21T16:00:00+00:00 to 2026-10-21T16:00:00+00:00 (exclusive opens).
- Matched post availability: 2026-04-21T17:56:28+00:00 to 2026-10-21T15:21:35+00:00.
- Archive rows scanned: 104,379; asset raw 989, removed 156 (15.8%), retained 833.
- Valid 1h candles 4,392/4,392; sentiment observed 681 hours (15.5%), volume z valid 4,224; longest clean-post gap 85.6 hours.
- NLP model revision: `9e37c910fe87727cb842a9ac55c6388256fe0f15`.

### Horizon 1h

OOS 2026-08-27T18:00:00+00:00 → 2026-10-21T16:00:00+00:00; 1,318 labels; 2,457 fit / 614 calibration / 2 purged.

| Model | ROC-AUC ↑ | Log-loss ↓ | Brier ↓ | Spearman IC ↑ |
|---|---:|---:|---:|---:|
| logistic A · Price only | 0.4820 | 0.6935 | 0.2502 | -0.0213 |
| logistic B · Price + sentiment | 0.4899 | 0.6933 | 0.2501 | -0.0072 |
| xgboost A · Price only | 0.5152 | 0.6922 | 0.2495 | 0.0276 |
| xgboost B · Price + sentiment | 0.5047 | 0.6940 | 0.2504 | 0.0097 |

| Model pair (B vs A) | Log-loss improvement/day | raw p | Holm p | Net daily return lift (bp) | raw p | Holm p |
|---|---:|---:|---:|---:|---:|---:|
| logistic | 0.000043 | 0.4626 | 1.0000 | 0.00 | 1.0000 | 1.0000 |
| xgboost | -0.001247 | 0.8584 | 1.0000 | -2.23 | 0.9310 | 1.0000 |

| Strategy | Net return % | Sharpe (ann.) | Max drawdown % | Win rate % | Trades |
|---|---:|---:|---:|---:|---:|
| logistic_full | 0.00 | — | 0.00 | — | 0 |
| logistic_baseline | 0.00 | — | 0.00 | — | 0 |
| logistic_baseline_matched_gate | 0.00 | — | 0.00 | — | 0 |
| xgboost_full | -1.25 | -3.09 | 1.25 | 33.33 | 3 |
| xgboost_baseline | -0.20 | -0.42 | 1.13 | 66.67 | 3 |
| xgboost_baseline_matched_gate | 0.00 | — | 0.00 | — | 0 |
| buy_hold | -0.07 | 0.20 | 16.02 | 0.00 | 1 |

Training median weekly volatility: 6.33% (17 weeks).

| Prior-week regime | OOS labels | A AUC | B AUC | A log-loss | B log-loss | Days | B net % | A matched net % | Buy & hold net % |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| high | 478 | 0.5218 | 0.5143 | 0.6912 | 0.6936 | 21 | -1.01 | 0.00 | 11.33 |
| low | 840 | 0.5186 | 0.5045 | 0.6928 | 0.6942 | 35 | -0.24 | 0.00 | -10.23 |
| unknown | 0 | — | — | — | — | 0 | — | — | — |

### Horizon 4h

OOS 2026-08-27T16:00:00+00:00 → 2026-10-21T16:00:00+00:00; 1,317 labels; 2,452 fit / 611 calibration / 8 purged.

| Model | ROC-AUC ↑ | Log-loss ↓ | Brier ↓ | Spearman IC ↑ |
|---|---:|---:|---:|---:|
| logistic A · Price only | 0.5379 | 0.6907 | 0.2488 | 0.0635 |
| logistic B · Price + sentiment | 0.5279 | 0.6912 | 0.2490 | 0.0482 |
| xgboost A · Price only | 0.5467 | 0.6880 | 0.2474 | 0.0619 |
| xgboost B · Price + sentiment | 0.5313 | 0.6890 | 0.2479 | 0.0428 |

| Model pair (B vs A) | Log-loss improvement/day | raw p | Holm p | Net daily return lift (bp) | raw p | Holm p |
|---|---:|---:|---:|---:|---:|---:|
| logistic | -0.000528 | 0.9996 | 1.0000 | -3.41 | 0.9264 | 1.0000 |
| xgboost | -0.001077 | 0.7286 | 1.0000 | -1.69 | 0.8976 | 1.0000 |

| Strategy | Net return % | Sharpe (ann.) | Max drawdown % | Win rate % | Trades |
|---|---:|---:|---:|---:|---:|
| logistic_full | -1.90 | -3.74 | 2.03 | 14.29 | 7 |
| logistic_baseline | -0.32 | -0.29 | 3.38 | 50.00 | 12 |
| logistic_baseline_matched_gate | 0.00 | — | 0.00 | — | 0 |
| xgboost_full | -2.80 | -6.32 | 3.07 | 10.00 | 10 |
| xgboost_baseline | -10.96 | -3.32 | 15.40 | 24.05 | 79 |
| xgboost_baseline_matched_gate | -1.87 | -4.81 | 1.87 | 0.00 | 5 |
| buy_hold | -0.69 | 0.10 | 16.02 | 0.00 | 1 |

Training median weekly volatility: 6.33% (17 weeks).

| Prior-week regime | OOS labels | A AUC | B AUC | A log-loss | B log-loss | Days | B net % | A matched net % | Buy & hold net % |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| high | 468 | 0.5339 | 0.5038 | 0.6841 | 0.6897 | 21 | -1.72 | -1.46 | 10.64 |
| low | 825 | 0.5613 | 0.5536 | 0.6906 | 0.6891 | 35 | -1.10 | -0.42 | -10.23 |
| unknown | 0 | — | — | — | — | 0 | — | — | — |

## Reproduce this frozen study

```bash
python run_real_validation.py --dataset StephanAkkerman/financial-tweets-crypto --revision c4b17a94a667af3da1c9ed5144f998e3a4f29966 --months 6 --end 2026-10-21T16:00:00+00:00 --model-revision 9e37c910fe87727cb842a9ac55c6388256fe0f15
```

## Interpretation

- **BTC, primary 1h XGBoost:** no joint statistical evidence of incremental predictive and economic alpha in this holdout.
  AUC change -0.0087; net return lift vs matched-gate baseline 0.00 pp, vs buy & hold -5.16 pp.
- **ETH, primary 1h XGBoost:** no joint statistical evidence of incremental predictive and economic alpha in this holdout.
  AUC change -0.0105; net return lift vs matched-gate baseline -1.25 pp, vs buy & hold -1.18 pp.

Data source licence and provider terms apply; no identifiable raw posts are redistributed. Forecasts are historical as-of predictions. Run a fresh frozen holdout before iterative tuning.
