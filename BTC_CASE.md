# BTC Reddit case study: does polarity add anything?

**Verdict: no demonstrated trading benefit in this run.** Adding discussion count and net polarity made the return rankings less negatively aligned, but did not make them positively aligned or change a single long/cash position.

| Fixed model | Holdout rank IC | Direction accuracy | Net at 10 bps | Net at 25 bps | Long exposure |
|---|---:|---:|---:|---:|---:|
| Price + market volume | −0.268 | 42.7% | −36.45% | −36.55% | 100% |
| + Reddit discussion count | −0.110 | 42.7% | −36.45% | −36.55% | 100% |
| + Reddit net stance | −0.085 | 42.7% | −36.45% | −36.55% | 100% |

**Why the curves are identical:** every model predicted a positive return on all 143 holdout decisions. All three therefore entered once and held throughout; under this threshold, they behaved like buy-and-hold with one entry fee. A less negative rank IC is not a usable signal. There is no rationale to tune the threshold on the same holdout just to obtain a better chart.

## Data and design

- **Source:** [Qokka 2019 daily community sentiment and price archive](https://github.com/Qokka/crypto-sentiment-data/tree/ee96212e68e1796b8bb14cdae7e7bacf6d78eed0). `btc_reddit.csv` contains daily aggregate discussion count and classifier-estimated sentiment shares, plus aggregated market prices and volume. The license is CC BY-NC-ND 4.0; this public report shares only our independent analysis, no source data or per-day results. The supplier's README expressly describes noncommercial backtests and articles with attribution.
- **Quality check:** retain the 365 calendar-2019 UTC buckets, exclude the extra 1 January 2020 row, check continuity and percentage ranges. Use positive share minus negative share. Do not use the provider's adjusted score because it already blends sentiment with count; do not use the average field because its observed range conflicts with the documented scale.
- **Features:** market arm uses 1- and 5-day price returns plus log market volume relative to its prior 30 days. The count arm adds a similarly standardised log discussion count. The final arm adds net stance. Each uses the same ridge penalty and common sample; normalisation is fitted on training only.
- **Timing:** 187 eligible training rows and 143 holdout rows. Discard train labels that reach the first test decision. If the daily bucket starts at UTC day D, wait for it to finish, enter at the open of D+2, and measure to the open of D+3. First holdout execution 10 August 2019; last measured exit boundary 31 December 2019. This delay reduces look-ahead risk but the archive provides no verified first-publication timestamps. Positions begin flat; no forced end exit.
- **Interpretation:** this is one retrospective archive, not a live feed, an independently human-labelled NLP evaluation, or a test of CryptoBERT. It does not establish that social sentiment can never help. A future independent window must be reserved before testing any change to the rule.

## Reproduce

Install the repository requirements. Download the [original BTC Reddit CSV](https://raw.githubusercontent.com/Qokka/crypto-sentiment-data/ee96212e68e1796b8bb14cdae7e7bacf6d78eed0/2019-daily-sentiment-price/btc_reddit.csv) outside the repository, then run:

```sh
python btc_study.py /path/to/btc_reddit.csv
```

Input SHA-256: `55f61162954b14f64f533b0febd969013cbb5b12c1100a25047d0c6bc18f6b94`. [Aggregate output](btc_case_metrics.json).
