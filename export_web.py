"""Export the read-only public preview from the Python research pipeline."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from engine import demo_csvs, load_posts, load_prices, score_posts
from experiment import COST_BPS, evaluate

ROOT = Path(__file__).resolve().parent


def export(out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    price_csv, posts_csv = demo_csvs()
    prices, _ = load_prices(price_csv)
    posts, _ = load_posts(posts_csv)
    result = evaluate(prices, score_posts(posts))
    l = result.ledger
    snapshot = {
        "schema_version": 1,
        "btc": json.loads((ROOT / "btc_case_metrics.json").read_text(encoding="utf-8")),
        "equity": {
            "dataset": "synthetic_equity_fixture",
            "cost_bps": COST_BPS,
            "summary": result.summary.to_dict(orient="index"),
            "kept": result.kept_sessions,
            "vetoed": result.vetoed_sessions,
            "holdout": [{
                "date": day.strftime("%Y-%m-%d"),
                "baseline": round(float(row.baseline_equity), 8),
                "sentiment": round(float(row.sentiment_equity), 8)
            } for day, row in l.iterrows()],
            "history": [{"date": day.strftime("%Y-%m-%d"), "close": round(float(close), 4)}
                        for day, close in prices["close"].items()],
        },
    }
    for name, raw in (("demo-prices.csv", price_csv), ("demo-posts.csv", posts_csv)):
        (out / name).write_bytes(raw)
    (out / "research.json").write_text(json.dumps(snapshot, indent=2, allow_nan=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=ROOT / "docs" / "data")
    export(parser.parse_args().out)
