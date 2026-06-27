# Social Media Sentiment-Driven Trading Research

A non-commercial Python portfolio project that investigates whether aggregated public discussion sentiment from Reddit can provide useful alternative-data signals when compared with historical stock-price movements.

## Project Overview

This project analyses publicly available discussion from selected finance-related Reddit communities, initially focusing on `r/wallstreetbets` and selected stock tickers such as `NVDA`.

The workflow will:

1. Retrieve a small volume of publicly available Reddit posts through the official Reddit Data API.
2. Extract post titles, self-text, timestamps, subreddit names, and limited public engagement metadata.
3. Use natural-language processing to calculate post-level sentiment scores.
4. Aggregate sentiment into hourly or daily sentiment indices.
5. Compare aggregated sentiment indicators with historical market-price data.
6. Evaluate a simple offline, rules-based backtesting strategy.

The purpose is educational: to develop practical skills in Python, data engineering, natural-language processing, time-series analysis, and quantitative research.

## Important Disclaimer

This is an educational and non-commercial research project.

It is **not** a live trading system and does not execute trades, provide investment advice, guarantee predictions, or recommend securities. Any analysis produced by this project is for learning and portfolio demonstration only.

## Data Use and Privacy

The application is designed to operate in read-only mode.

It will not:

* Post, comment, vote, message users, or moderate content on Reddit.
* Access private or restricted content.
* Build individual user profiles.
* Collect private personal information.
* Sell, redistribute, or publish raw Reddit content.
* Scrape Reddit outside of the official API.

Any public demonstration of results will use aggregated statistics, research charts, and anonymised summaries rather than raw posts or user-level data.

## Planned Tech Stack

* **Python**
* **PRAW** — Reddit Data API access
* **Pandas / NumPy** — data processing
* **NLTK VADER** — sentiment analysis
* **yfinance** — historical market-price data
* **Matplotlib / Seaborn** — data visualisation
* **Jupyter Notebook** — exploratory analysis and reproducible research

## Planned Workflow

```text
Reddit Data API
      ↓
Data ingestion and cleaning
      ↓
Ticker filtering and text preprocessing
      ↓
VADER sentiment scoring
      ↓
Hourly / daily sentiment aggregation
      ↓
Historical stock-price alignment
      ↓
Offline backtesting and performance evaluation
      ↓
Visualisation and research findings
```

## Initial Research Question

> Can aggregate retail-investor discussion sentiment from Reddit provide a measurable signal that is associated with subsequent stock-price movements?

The initial analysis will focus on selected highly discussed equities, such as Nvidia (`NVDA`), and will compare sentiment signals against historical daily market data.

## Repository Structure

```text
social-media-sentiment-trading/
│
├── data/
│   ├── raw/
│   └── processed/
│
├── notebooks/
│
├── src/
│   ├── data_ingestion/
│   ├── sentiment_analysis/
│   ├── backtesting/
│   └── visualisation/
│
├── tests/
│
├── .gitignore
├── requirements.txt
└── README.md
```

## Project Status

**Current stage:** Initial repository setup and Reddit Data API access request.

Planned development stages:

* [ ] Set up Reddit API access and read-only data ingestion
* [ ] Store cleaned post data in a structured dataset
* [ ] Implement sentiment scoring with VADER
* [ ] Build daily sentiment indices
* [ ] Download aligned historical stock-price data
* [ ] Implement offline backtesting logic
* [ ] Evaluate cumulative returns, Sharpe ratio, and maximum drawdown
* [ ] Create portfolio-quality charts and documentation

## Author

Independent developer and MSc Business Analytics student.

## License

This repository will use the MIT License.
