"""Pulse Terminal — social-sentiment research in Streamlit."""
from hashlib import sha256
import json
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

from engine import DataError, demo_csvs, load_posts, load_prices, metrics, run_backtest, score_posts
from experiment import (COST_BPS, MIN_COVERED_OPPORTUNITIES, MIN_PER_GROUP, MIN_POSTS, MOMENTUM_LOOKBACK,
                        RULESET, SENTIMENT_THRESHOLD, evaluate)
from terminal_ui import panel_bar, render_header, render_metrics, render_telemetry

st.set_page_config(page_title="Pulse Terminal | Sentiment Research", page_icon="📡", layout="wide")
CYAN, VIOLET, SLATE, INK, PANEL, GRID = "#78DCFF", "#A79AC7", "#65829E", "#EAF3FF", "#0A111B", "#213248"


def style(fig, title, height):
    fig.update_layout(title=dict(text=title, x=.025, y=.98, yanchor="top", font=dict(size=14)),
                      height=height, template="plotly_dark",
                      font=dict(color=INK, family="monospace", size=11),
                      paper_bgcolor=PANEL, plot_bgcolor=PANEL,
                      margin=dict(l=22, r=18, t=75, b=42), hovermode="x unified",
                      hoverlabel=dict(bgcolor="#152438", bordercolor="#4a657e"),
                      legend=dict(orientation="h", y=1.01, x=0, yanchor="bottom"),
                      hoversubplots="axis")
    fig.update_xaxes(gridcolor=GRID, zerolinecolor=GRID, showline=True,
                     linecolor="#36516c", showspikes=True, spikecolor="#94b9d1",
                     spikethickness=1, spikemode="across", spikedash="dot")
    fig.update_yaxes(gridcolor=GRID, zerolinecolor=GRID, side="right",
                     showline=True, linecolor="#36516c")
    return fig


@st.cache_data(show_spinner=False)
def public_demo():
    p_raw, s_raw = demo_csvs()
    prices, pq = load_prices(p_raw)
    posts, sq = load_posts(s_raw)
    return prices, score_posts(posts), pq, sq


def csv_bytes(frame):
    # Data exports contain only dates and numeric aggregates.
    return frame.to_csv(index=True, date_format="%Y-%m-%dT%H:%M:%SZ", lineterminator="\n").encode()


heading = st.container()
control_row = st.container(horizontal=True, gap="small")
with control_row.popover("Data & strategy settings", type="tertiary"):
    st.caption("Source, execution and risk controls")
    mode = st.radio("Data source", ["Synthetic demo", "Upload CSVs"])
    p_upload = s_upload = None
    if mode == "Upload CSVs":
        p_upload = st.file_uploader("Daily closes CSV", type="csv", key="price_upload")
        s_upload = st.file_uploader("Post text CSV", type="csv", key="text_upload")
    with st.expander("CSV templates"):
        p_demo, s_demo = demo_csvs()
        st.download_button("Synthetic closes", p_demo, "synthetic_prices.csv", "text/csv")
        st.download_button("Synthetic posts", s_demo, "synthetic_posts.csv", "text/csv")
    st.markdown("---")
    threshold = st.slider("Long entry threshold", 0.00, 0.95, 0.20, step=0.05)
    min_posts = st.number_input("Minimum posts per signal", min_value=1, max_value=100, value=3)
    cost = st.number_input("One-way cost (bps)", min_value=0, max_value=500, value=10, step=5,
                           help="Combined fee and slippage assumption per full entry or exit. 10 bps = 0.10%.")
    calendar = st.radio("Sharpe annualisation", ["252 equity sessions", "365 daily sessions"])
    st.caption("Long/cash simulation · no broker connection")

with heading:
    render_header(mode == "Synthetic demo")
if mode == "Synthetic demo":
    prices, daily, pq, sq = public_demo()
else:
    st.info("CSV RESEARCH · One asset. Use consistently adjusted closes and authorised English-language posts. "
            "Only upload data permitted for processing on the host.")
    if p_upload is None or s_upload is None:
        st.markdown("**Daily closes:** `date,close`  ·  **Posts:** `timestamp,text`")
        st.caption("Use YYYY-MM-DD price dates and timezone-aware ISO 8601 post timestamps. Examples are in the sidebar.")
        st.stop()
    try:
        prices, pq = load_prices(p_upload.getvalue())
        raw = s_upload.getvalue()
        digest = sha256(raw).hexdigest()
        memo = st.session_state.get("_pulse_upload", {})
        if memo.get("digest") != digest:
            with st.spinner("Scoring English-language posts…"):
                posts, sq = load_posts(raw)
                memo = {"digest": digest, "daily": score_posts(posts), "report": sq}
                st.session_state["_pulse_upload"] = memo
        daily, sq = memo["daily"], memo["report"]
    except DataError as e:
        st.error(str(e))
        st.stop()

lo, hi = prices.index[0].date(), prices.index[-1].date()
with control_row.popover("Research window", type="tertiary"):
    chosen = st.date_input("Research window", (lo, hi), min_value=lo, max_value=hi,
                           key=f"window-{mode}-{lo}-{hi}")
if not isinstance(chosen, (list, tuple)) or len(chosen) != 2:
    st.warning("Select both dates to run the analysis.")
    st.stop()
start, end = (pd.Timestamp(d, tz="UTC") for d in chosen)
try:
    result = run_backtest(prices.loc[start:end], daily, threshold, int(min_posts), float(cost))
except DataError as e:
    st.error(str(e))
    st.stop()
summary = metrics(result, 252 if calendar.startswith("252") else 365)
if summary["coverage"] == 0:
    st.warning("No complete sentiment days align with this window. The simulated strategy remains in cash.")
elif not result["eligible"].any():
    st.warning("No session meets your minimum-post threshold. The simulated strategy remains in cash.")
elif not result["position"].any():
    st.info("Enough posts were available, but no signal crossed the entry threshold.")
if result["market_return"].abs().max() > .33:
    st.warning("A close-to-close move exceeds 33%. Check split adjustments, data gaps and ticker consistency.")

render_metrics(result, summary)

t1, t2, t5, t6, t3, t4 = st.tabs(["Market & sentiment", "Backtest", "Signal test", "BTC case", "Data quality & exports", "Methodology"])
with t1:
    panel_bar("01", "Market tape", "DAILY CLOSE / SENTIMENT / VOLUME")
    render_telemetry(result, threshold, int(min_posts), int(cost))
    market = make_subplots(rows=3, cols=1, shared_xaxes=True, vertical_spacing=.05, row_heights=[.47, .36, .17])
    market.add_trace(go.Scatter(x=result.index, y=result["close"], name="Daily close",
                                line=dict(color=CYAN, width=2.4)), row=1, col=1)
    market.add_trace(go.Bar(x=result.index, y=result["sentiment"], name="VADER compound",
                            marker_color=[CYAN if pd.isna(v) or v >= 0 else VIOLET
                                          for v in result["sentiment"]]), row=2, col=1)
    market.add_trace(go.Bar(x=result.index, y=result["posts"], name="Post count",
                            marker_color=SLATE), row=3, col=1)
    market.add_hline(y=threshold, line_dash="dot", line_color="#FFD28B", row=2, col=1)
    market.update_yaxes(title_text="Close", row=1, col=1)
    market.update_yaxes(title_text="Score", range=[-1, 1], row=2, col=1)
    market.update_yaxes(title_text="Posts", row=3, col=1)
    st.plotly_chart(style(market, "Price and signal availability", 520), key="market")
    st.caption("Signals are plotted on the first session when they can be used. A blank score means no posts, not neutral sentiment.")

with t2:
    panel_bar("03", "Strategy monitor", "Simulated / no orders")
    equity = go.Figure([
        go.Scatter(x=result.index, y=result["equity"], name="Long/cash · net", line=dict(color=CYAN, width=2.4)),
        go.Scatter(x=result.index, y=result["benchmark"], name="Buy & hold · gross", line=dict(color=VIOLET, dash="dot", width=2)),
    ])
    equity.update_yaxes(title_text="Value of 1 starting unit")
    st.plotly_chart(style(equity, "Strategy vs buy & hold", 420), key="equity")
    dd = go.Figure(go.Scatter(x=result.index, y=result["drawdown"], name="Drawdown", fill="tozeroy",
                              line=dict(color=VIOLET), fillcolor="rgba(185,152,255,0.22)"))
    dd.update_yaxes(tickformat=".0%")
    dd.update_layout(showlegend=False)
    st.plotly_chart(style(dd, "Net drawdown", 245), key="drawdown")
    a, b, c = st.columns(3)
    a.metric("Long entries", summary["entries"])
    b.metric("Time invested", f"{summary['exposure']:.1%}")
    sh = summary["sharpe"]
    c.metric("Sharpe (zero risk-free)", "N/A" if sh is None else f"{sh:.2f}")
    st.caption("Open positions at the end are marked to market, without assuming a final closing trade.")

with t5:
    panel_bar("06", "Does sentiment add anything?", RULESET)
    st.markdown("**Price trend vs. the same rule with a sentiment filter.**")
    st.caption(
        "Fixed protocol, separate from your strategy sliders and research date range. "
        "The first 70% of the uploaded history supplies context only; both rules start flat in the final 30%."
    )
    if mode == "Synthetic demo":
        st.info("Synthetic run: test the workflow, not whether the signal works in a real market.")
    try:
        lab = evaluate(prices, daily)
    except DataError as e:
        st.warning(str(e))
    else:
        l = lab.ledger
        st.caption(
            f"{l.index[0]:%Y-%m-%d} to {l.index[-1]:%Y-%m-%d} · "
            f"{len(l):,} evaluation sessions · {lab.warmup_sessions:,} earlier sessions · {COST_BPS} bps per trade side."
        )
        chart = go.Figure([
            go.Scatter(x=l.index, y=l["baseline_equity"], name="Price trend", line=dict(color=SLATE, width=2)),
            go.Scatter(x=l.index, y=l["sentiment_equity"], name="Price trend + sentiment", line=dict(color=CYAN, width=2.4))
        ])
        chart.update_yaxes(title_text="Value of 1 starting unit")
        st.plotly_chart(style(chart, "Final period · after costs", 370), key="signal_check")
        table = lab.summary.copy()
        spread = float(table["Net return"].iloc[1]-table["Net return"].iloc[0])
        st.markdown(f"**Net return difference: {spread * 100:+.2f} percentage points**")
        st.dataframe(table.style.format({"Net return":"{:+.2%}","Max drawdown":"{:.2%}","Exposure":"{:.1%}","Entries":"{:.0f}"}))
        st.caption("A smaller drawdown or higher net return might come from holding more cash. Exposure is shown so those are not confused with prediction quality.")
        total=lab.kept_sessions+lab.vetoed_sessions
        if total<MIN_COVERED_OPPORTUNITIES or min(lab.kept_sessions,lab.vetoed_sessions)<MIN_PER_GROUP:
            st.warning(f"Inconclusive: {total} covered price-long opportunities had a measurable next return "
                       f"({lab.kept_sessions} kept, {lab.vetoed_sessions} vetoed). "
                       f"Use at least {MIN_COVERED_OPPORTUNITIES} in total and {MIN_PER_GROUP} per group as screening floors.")
        else:
            st.caption(f"On covered price-long opportunities, the following gross return averaged "
                       f"{lab.kept_mean_return:+.2%} when exposure was allowed (n={lab.kept_sessions}) and "
                       f"{lab.vetoed_mean_return:+.2%} when vetoed (n={lab.vetoed_sessions}). "
                       "Descriptive comparison, not a significance test.")
        with st.expander("Read the frozen protocol"):
            st.markdown(
                f"- Base rule: long if the trailing {MOMENTUM_LOOKBACK}-session price change is positive.\n"
                f"- Filter: with at least {MIN_POSTS} aligned posts, stay long only if mean sentiment is above "
                f"{SENTIMENT_THRESHOLD:.2f}. With fewer posts, follow the price rule unchanged.\n"
                "- Decide at one close, trade at the following close, and earn the subsequent close-to-close return. "
                "Open positions are not forced to liquidate at the end.\n"
                "- A chronological slice is not proof of an unseen test if these dates have already been inspected. "
                "Use a new, frozen window before drawing a real-market conclusion."
            )
        st.download_button("Download comparison ledger", csv_bytes(l), "signal_check_ledger.csv", "text/csv")

with t6:
    panel_bar("07", "BTC / Reddit historical case", "2019 ARCHIVE / REAL DATA")
    st.markdown("**No demonstrated trading benefit.** Sentiment changed the ranking of forecasts, "
                "but did not change a single position in this holdout.")
    case = json.loads(Path(__file__).with_name("btc_case_metrics.json").read_text(encoding="utf-8"))
    st.caption(f"{case['train_rows']} training rows · {case['test_rows']} evaluation rows · "
               f"{case['test_first_execution'][:10]} to {case['test_last_exit'][:10]} UTC · "
               "Frozen aggregate study, separate from uploads and the synthetic demo.")
    names = {"market": "Price + market volume", "market_and_social_count": "+ Reddit discussion count",
             "market_count_and_sentiment": "+ Reddit net stance"}
    lines = []
    for key, name in names.items():
        row = case["models"][key]
        lines.append({"Model": name, "Rank IC":row["rank_ic"],
                      "Direction accuracy":row["direction_accuracy"],
                      "Net · 10 bps":row["costs"]["10"]["net"], "Net · 25 bps":row["costs"]["25"]["net"],
                      "Long exposure":row["costs"]["10"]["exposure"]})
    st.dataframe(pd.DataFrame(lines).set_index("Model").style.format({
        "Rank IC":"{:+.3f}", "Direction accuracy":"{:.1%}", "Net · 10 bps":"{:+.2%}",
        "Net · 25 bps":"{:+.2%}", "Long exposure":"{:.0%}"}))
    st.caption("All models stayed long throughout, so they performed like buy-and-hold with one entry fee. "
               "This does not test CryptoBERT or establish performance in another period.")
    st.markdown("[Study and reproduction](https://github.com/arthurlaw0722/social-media-sentiment-trading/blob/main/BTC_CASE.md) · "
                "[Qokka source and license](https://github.com/Qokka/crypto-sentiment-data/tree/ee96212e68e1796b8bb14cdae7e7bacf6d78eed0)")

with t3:
    panel_bar("04", "Data audit", "Aggregates only")
    a, b, c = st.columns(3)
    a.metric("Valid closes", f"{pq.accepted_rows:,}")
    b.metric("Unique usable posts", f"{sq.accepted_rows:,}")
    c.metric("Posts mapped in window", f"{int(result['posts'].sum()):,}")
    st.caption(f"Post rows: {sq.input_rows:,} received · {sq.duplicates:,} duplicate texts removed · "
               f"{sq.excluded:,} invalid rows skipped. Only aggregate stats are exported.")
    if sq.excluded:
        st.warning("Some post rows were skipped. Check timestamps, missing text and the 4,000-character limit.")
    st.dataframe(result[["close", "posts", "sentiment", "position", "cost", "equity"]].tail(200))
    a, b = st.columns(2)
    a.download_button("Download backtest ledger", csv_bytes(result), "backtest_ledger.csv", "text/csv")
    b.download_button("Download daily sentiment", csv_bytes(daily.loc[start:end]), "daily_sentiment.csv", "text/csv")

with t4:
    panel_bar("05", "Model notes", "Versioned assumptions")
    st.markdown("""
**1 · Score:** Apply VADER to English texts and deduplicate identical normalised text in each UTC day.
VADER is a lexicon baseline. Sarcasm, finance jargon, bots and ticker ambiguity can distort scores.

**2 · Align:** Map completed UTC-day buckets to the first **strictly later** price session.
Friday and weekend posts can roll into Monday; Monday posts are never used for Monday's close.

**3 · Simulate:** Go long if the average score exceeds the threshold and the post count meets the floor,
otherwise hold cash. Enter at that session's close, earn return from the following close and charge the stated
cost at each entry and exit. No pre-window position is carried in.

**4 · Compare:** Benchmark against gross buy & hold. Use complete, adjusted closes and fixed rules on an
unseen date range before drawing conclusions. This is a historical simulation, not a trained forecast,
a recommendation or a live order system.
""")
