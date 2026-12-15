"""Pulse Terminal — social-sentiment research in Streamlit."""
from hashlib import sha256

import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from plotly.subplots import make_subplots

from engine import DataError, demo_csvs, load_posts, load_prices, metrics, run_backtest, score_posts

st.set_page_config(page_title="Pulse Terminal | Sentiment Research", page_icon="📡", layout="wide")
CYAN, VIOLET, SLATE, INK, PANEL, GRID = "#4DEAD9", "#B998FF", "#8FA5C6", "#E9F3FF", "#101B2C", "#243651"
st.markdown("""
<style>
.stApp{background:radial-gradient(ellipse at 88% 0%,#132647 0%,transparent 43%),#080D18}
[data-testid=stSidebar]{background:#0C1526;border-right:1px solid #263957}
.block-container{padding-top:3.15rem;max-width:1420px}
.hero{overflow:hidden;border:1px solid #294468;border-left:3px solid #4DEAD9;
 border-radius:16px;padding:clamp(1.2rem,3vw,2.5rem);margin-bottom:1.25rem;
 background:linear-gradient(110deg,#101F36 28%,#192346a0),repeating-linear-gradient(90deg,#345174 0px,#345174 1px,transparent 1px,transparent 22px)}
.hero .badge{display:inline-block;color:#81FBEE;font:bold .75rem ui-monospace,monospace;letter-spacing:.13em;
 padding:.28rem .52rem;background:#113739;border:1px solid #30676A;border-radius:5px}
.hero h1{color:#F0F7FF;font-weight:760;font-size:clamp(2.3rem,5vw,4.5rem);letter-spacing:-.065em;
 line-height:1.04;padding:0;margin:.7rem 0 .36rem}.hero p{margin:.6rem 0 0;color:#AFC4DE;max-width:46rem}
.kpi{height:100%;min-height:7.45rem;background:#101B2C;border:1px solid #243651;border-radius:12px;padding:1rem}
.kpi b{display:block;color:#AFC4DE;font:bold .72rem ui-monospace,monospace;letter-spacing:.08em}
.kpi strong{display:block;color:#F0F7FF;font-size:clamp(1.35rem,2.9vw,2.4rem);margin:.22rem 0;line-height:1.18}
.kpi span{color:#A1B5D0;font-size:.82rem}
@media(max-width:640px){.block-container{padding-top:3.4rem}.hero h1{letter-spacing:-.04em}}
</style>
<div class="hero"><span class="badge">RESEARCH TERMINAL / 01</span>
<h1>Pulse Terminal</h1>
<p>Social sentiment, market context and transparent historical simulation in one workspace.</p></div>
""", unsafe_allow_html=True)


def card(label, value, note):
    # Only fixed labels and formatted numbers; never render uploaded strings as HTML.
    st.markdown(f'<div class="kpi"><b>{label}</b><strong>{value}</strong><span>{note}</span></div>',
                unsafe_allow_html=True)


def style(fig, title, height):
    fig.update_layout(title=dict(text=title, x=.035), height=height, template="plotly_dark",
                      font=dict(color=INK), paper_bgcolor=PANEL, plot_bgcolor=PANEL,
                      margin=dict(l=14, r=16, t=64, b=18), hovermode="x unified",
                      legend=dict(orientation="h", y=-.14, x=0))
    fig.update_xaxes(gridcolor=GRID, zerolinecolor=GRID)
    fig.update_yaxes(gridcolor=GRID, zerolinecolor=GRID)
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


with st.sidebar:
    st.caption("PULSE / CONTROL DECK")
    st.header("Data & assumptions")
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

if mode == "Synthetic demo":
    st.info("SYNTHETIC DEMO · These prices and posts are generated, not live market data or evidence of an edge.")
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

a, b, c, d = st.columns(4)
with a:
    card("STRATEGY / NET", f"{summary['net']:+.2%}", "After fees and slippage")
with b:
    card("BUY & HOLD / GROSS", f"{summary['benchmark']:+.2%}", "Price-only benchmark")
with c:
    card("MAX DRAWDOWN", f"{summary['max_drawdown']:.2%}", "Peak-to-trough strategy loss")
with d:
    card("SIGNAL COVERAGE", f"{summary['coverage']:.0%}", "Sessions with available posts")

t1, t2, t3, t4 = st.tabs(["Market & sentiment", "Backtest", "Data quality & exports", "Methodology"])
with t1:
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
    st.plotly_chart(style(market, "Price and signal availability", 580), key="market")
    st.caption("Signals are plotted on the first session when they can be used. A blank score means no posts, not neutral sentiment.")

with t2:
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

with t3:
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
