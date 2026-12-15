from io import BytesIO
import json

import pandas as pd
import pytest

from engine import DataError, demo_csvs, load_posts, load_prices, metrics, run_backtest, score_posts
import reddit_import


def prices():
    return load_prices(b"date,close\n2025-01-03,100\n2025-01-06,200\n2025-01-07,220\n2025-01-08,198\n")[0]


def signals(csv):
    frame, _ = load_posts(csv.encode())
    return score_posts(frame)


def test_post_dates_duplicates_and_exclusions():
    frame, q = load_posts(b"timestamp,text\n2025-01-03T21:00:00-05:00,Great result\n"
                          b"2025-01-04T04:00:00Z, great  result \n2025-01-04 04:00:00,no timezone\n")
    assert (q.input_rows, q.accepted_rows, q.duplicates, q.excluded) == (3, 1, 1, 1)
    assert str(frame.iloc[0]["date"]) == "2025-01-04 00:00:00+00:00"


@pytest.mark.parametrize("lines", [
    b"2025-01-03,100\n2025-01-03,102\n2025-01-06,200\n2025-01-07,220\n",
    b"2025-01-03,100\n2025-01-04,0\n2025-01-06,200\n2025-01-07,220\n",
    b"2025-01-03,100\n2025-02-30,102\n2025-01-06,200\n2025-01-07,220\n",
    b"2025-01-03,100\n2025-01-04,inf\n2025-01-06,200\n2025-01-07,220\n",
])
def test_invalid_prices(lines):
    with pytest.raises(DataError):
        load_prices(b"date,close\n" + lines)


def test_signal_alignment_and_exact_net_return():
    d = signals("timestamp,text\n2025-01-03T20:00:00Z,Wonderful excellent growth\n"
                "2025-01-04T20:00:00Z,Great strength and very positive\n"
                "2025-01-06T10:00:00Z,Awful terrible losses\n")
    r = run_backtest(prices(), d, threshold=.2, min_posts=1, cost_bps=100)
    assert r["posts"].tolist() == [0, 2, 1, 0]
    assert r["position"].tolist() == [0, 1, 0, 0]
    assert r["exposure"].tolist() == [0, 0, 1, 0]
    assert r["equity"].iloc[1] == pytest.approx(.99)  # does not capture Friday–Monday jump
    assert r["equity"].iloc[-1] == pytest.approx(.99 * 1.10 * .99)
    assert r["benchmark"].iloc[-1] == pytest.approx(1.98)
    assert metrics(r, 252)["max_drawdown"] == pytest.approx(-.01)


def test_same_session_posts_cannot_affect_same_close():
    d = signals("timestamp,text\n2025-01-06T06:00:00Z,Wonderful excellent growth\n")
    r = run_backtest(prices(), d, min_posts=1, cost_bps=0)
    assert r["position"].tolist() == [0, 0, 1, 0]
    assert r["equity"].iloc[2] == pytest.approx(1)
    assert r["equity"].iloc[3] == pytest.approx(.9)


def test_future_inputs_do_not_change_past_ledger():
    p = prices()
    d = signals("timestamp,text\n2025-01-03T03:00:00Z,Wonderful\n"
                "2025-01-06T12:00:00Z,Great gains\n")
    later = signals("timestamp,text\n2025-01-07T21:00:00Z,Awful losses\n")
    pd.testing.assert_frame_equal(run_backtest(p, d, min_posts=1).iloc[:3],
                                  run_backtest(p, pd.concat([d, later]), min_posts=1).iloc[:3])


def test_nonoverlap_and_threshold_volume():
    d = signals("timestamp,text\n2025-01-05T20:00:00Z,Great bullish progress\n")
    r = run_backtest(prices(), d, min_posts=2)
    assert r["equity"].eq(1).all()
    assert metrics(r, 252)["sharpe"] is None
    d2 = signals("timestamp,text\n2024-12-01T20:00:00Z,Great bullish progress\n")
    assert run_backtest(prices(), d2, min_posts=1)["posts"].sum() == 0


def test_demo_reproducible_and_aggregate_only():
    a, b = demo_csvs()
    assert (a, b) == demo_csvs()
    d = score_posts(load_posts(b)[0])
    assert "text" not in d.columns
    assert d["sentiment"].between(-1, 1).all()
    r = run_backtest(load_prices(a)[0], d)
    assert metrics(r, 252)["entries"] > 0


def test_importer_is_read_only_and_excludes_identity(monkeypatch):
    payload = {"data": {"children": [
        {"data": {"title": "$NVDA strong numbers", "selftext": "", "created_utc": 1735944800, "author": "private"}},
        {"data": {"title": "NVDAA trading", "selftext": "", "created_utc": 1735944800}},
        {"data": {"title": "NVDA deleted", "selftext": "[deleted]", "created_utc": 1735944800}}
    ]}}
    class MockOpener:
        def open(self, req, timeout):
            assert req.get_method() == "GET"
            assert req.full_url.startswith("https://oauth.reddit.com/r/wallstreetbets/new?")
            assert timeout == 15
            return BytesIO(json.dumps(payload).encode())
    monkeypatch.setattr(reddit_import, "build_opener", lambda _: MockOpener())
    rows = reddit_import.collect("wallstreetbets", "NVDA", 10, "mock", "fixture")
    assert len(rows) == 1
    assert set(rows[0]) == {"timestamp", "text"}


def test_importer_rejects_invalid_target():
    with pytest.raises(reddit_import.ImportErrorSafe):
        reddit_import.collect("https://example.org", "NVDA", 15, "mock", "fixture")


@pytest.mark.parametrize("csv", [
    b"date,date,close\n2025-01-01,2025-01-01,100\n",
    b"date,close\nleading,2025-01-01,100\n",
    b'date,close\n"2025-01-01,100\n',
])
def test_malformed_csv_is_rejected(csv):
    with pytest.raises(DataError):
        load_prices(csv)
