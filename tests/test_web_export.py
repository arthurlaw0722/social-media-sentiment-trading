import json
from pathlib import Path

from export_web import export


def test_public_snapshot_keeps_real_aggregates_apart_from_demo(tmp_path):
    export(tmp_path)
    out = json.loads((tmp_path / "research.json").read_text())
    assert out["schema_version"] == 1
    assert out["btc"] == json.loads(Path("btc_case_metrics.json").read_text())
    assert out["btc"]["test_rows"] == 143
    assert out["equity"]["dataset"] == "synthetic_equity_fixture"
    assert out["equity"]["holdout"][0]["date"] > out["equity"]["history"][0]["date"]
    assert len(out["equity"]["holdout"]) == 43
    assert all(set(row) == {"date", "baseline", "sentiment"} for row in out["equity"]["holdout"])
    assert (tmp_path / "demo-posts.csv").read_text().startswith("timestamp,text")
    assert (tmp_path / "demo-prices.csv").read_text().startswith("date,close")
    # The static page is a committed derived build, not a parallel backtester.
    for name in ("research.json", "demo-posts.csv", "demo-prices.csv"):
        assert (tmp_path / name).read_bytes() == (Path("docs/data") / name).read_bytes()
