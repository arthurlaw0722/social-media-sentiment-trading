"""One continuous work surface for the Pulse research terminal."""
from html import escape

import pandas as pd
import streamlit as st


CSS = """
<style>
:root{--surface:#0a111b;--ink:#e8f1ff;--sub:#a2b2c8;--rule:#26384d;
 --sky:#78dcff;--amber:#efc185;--mono:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace}
.stApp,[data-testid=stHeader]{background:var(--surface)}
.block-container{max-width:1480px;padding:4.25rem clamp(.8rem,3vw,2.5rem) 2rem}
[data-testid=stMainBlockContainer]>[data-testid=stVerticalBlock]{gap:.76rem}
.shell-head{display:flex;align-items:baseline;justify-content:space-between;gap:.55rem;flex-wrap:wrap;padding:0 0 .68rem;
 border-bottom:1px solid var(--rule);position:relative}
.shell-head:before{content:"";position:absolute;bottom:-1px;left:0;width:40px;height:1px;background:var(--sky)}
.identity{display:flex;align-items:baseline;gap:.65rem;flex-wrap:wrap}
.identity h1{color:var(--ink);font:680 clamp(1.13rem,3vw,1.65rem)/1.15 var(--mono);letter-spacing:-.045em;margin:0;padding:0}
.identity span,.evidence,.tape-range,.section-detail{font:.72rem/1.45 var(--mono);color:var(--sub);letter-spacing:.025em}
.evidence em{font-style:normal;color:var(--amber)}.evidence.csv em{color:var(--sky)}
.tape{display:flex;align-items:end;gap:clamp(.75rem,3.45vw,3rem);flex-wrap:wrap;
 padding:.16rem 0 .7rem;border-bottom:1px solid var(--rule)}
.tape-stats{display:flex;align-items:baseline;flex-wrap:wrap;gap:.4rem clamp(.8rem,2.25vw,1.75rem);
 margin:0;color:var(--ink);font-family:var(--mono)}
.tape-stats div{display:flex;align-items:baseline;gap:.34rem}.tape-stats dt{color:var(--sub);font-size:.72rem}
.tape-stats dd{font-size:.92rem;margin:0;font-variant-numeric:tabular-nums}
.close-price{display:flex;gap:.4rem .65rem;align-items:baseline;flex-wrap:wrap;line-height:1.15}
.close-price strong{color:var(--ink);font:720 clamp(1.85rem,4.2vw,3rem)/1 var(--mono);letter-spacing:-.06em}
.close-price small{color:var(--sub);font:.7rem var(--mono)}
.close-price .rise{color:#8fe8d1}.close-price .fall{color:#f2b5b0}
.research-caption{font:.79rem/1.5 system-ui,sans-serif;color:var(--sub);margin:.25rem 0 0}
.section-line{display:flex;align-items:baseline;justify-content:space-between;gap:.3rem 1rem;flex-wrap:wrap;padding:.12rem 0 .45rem;
 border-bottom:1px solid var(--rule);color:var(--ink);font:650 .85rem/1.4 var(--mono)}
.signal-line{display:flex;align-items:center;gap:.4rem 1.05rem;flex-wrap:wrap;padding:.26rem 0 .52rem;
 color:var(--sub);font:.74rem/1.4 var(--mono)}
.signal-line strong{color:var(--ink)}.signal-line .pulse-state{color:var(--sky)}
.signal-line .rail{width:clamp(98px,17vw,190px);height:5px;margin:0 .3rem;position:relative;
 background:linear-gradient(90deg,#887daa 0 49.5%,#0a111b 49.5% 50.5%,#3d829f 50.5% 100%)}
.rail i{position:absolute;top:-3px;height:11px;pointer-events:none}.rail .cut{border-left:1px dashed var(--amber)}
.rail .point{border-left:2px solid #f3f8ff}
[data-baseweb=tab-list]{border-bottom:1px solid var(--rule);gap:.5rem;background:transparent}
[data-baseweb=tab]{font-family:var(--mono);padding:.5rem .25rem}
[data-testid=stPopover] button{background:transparent;border-color:var(--rule);min-height:2.2rem;font-family:var(--mono)}
@media(max-width:640px){.block-container{padding-top:4.25rem}
 .identity span{display:none}.tape{gap:.62rem}.tape-stats dt{font-size:.68rem}
 .tape-stats dd{font-size:.83rem}[data-baseweb=tab-list]{overflow-x:auto;gap:.32rem}
 [data-baseweb=tab]{white-space:nowrap;font-size:.71rem}.section-detail{font-size:.65rem}}
</style>
"""


def render_header(demo: bool) -> None:
    evidence = ("<em>SYNTHETIC DEMO</em> / NO LIVE FEED" if demo else "<em>UPLOADED CSV</em> / HISTORICAL")
    st.html(CSS + f"""
    <header class="shell-head">
      <div class="identity"><h1>Pulse Terminal</h1><span>/ SENTIMENT RESEARCH</span></div>
      <div class="evidence {'demo' if demo else 'csv'}">{evidence}</div>
    </header>""")


def render_metrics(result: pd.DataFrame, summary: dict) -> None:
    end = result.iloc[-1]
    start, last = (result.index[i].strftime("%Y-%m-%d") for i in (0, -1))
    moves = float(end["market_return"])
    stats = [("Net", f"{summary['net']:+.2%}"), ("Benchmark", f"{summary['benchmark']:+.2%}"),
             ("Max DD", f"{summary['max_drawdown']:.2%}"), ("Coverage", f"{summary['coverage']:.0%}")]
    readings = "".join(f"<div><dt>{escape(k)}</dt><dd>{escape(v)}</dd></div>" for k, v in stats)
    st.html(f"""
    <div class="tape">
      <div class="close-price">
       <strong>{end['close']:,.2f}</strong><small>LAST CLOSE</small>
       <small class="{'rise' if moves >= 0 else 'fall'}">{moves:+.2%}</small>
      </div>
      <dl class="tape-stats">{readings}</dl>
      <span class="tape-range">{start} → {last} · {len(result):,} sessions</span>
    </div>""")


def panel_bar(_code: str, title: str, feed: str = "") -> None:
    st.html(f'<div class="section-line"><span>{escape(title)}</span>'
            f'<span class="section-detail">{escape(feed)}</span></div>')


def render_telemetry(result: pd.DataFrame, threshold: float, floor: int, bps: int) -> None:
    end = result.iloc[-1]
    measured = pd.notna(end["sentiment"])
    raw = float(end["sentiment"]) if measured else 0.0
    value = max(-1., min(1., raw))
    cutoff = 50 * (1 + threshold)
    marker = f'<i class="point" style="left:{50*(1+value):.2f}%"></i>' if measured else ""
    score = f"{value:+.3f}" if measured else "—"
    state = "LONG" if end["position"] else "CASH"
    decision = ("No posts" if not measured else "Below volume floor" if not end["eligible"] else
                "Above entry cutoff" if end["position"] else "At or below entry cutoff")
    st.html(f"""
    <div class="signal-line">
      <span>LAST SESSION <strong>{result.index[-1]:%Y-%m-%d}</strong></span>
      <span>VADER <strong>{score}</strong></span>
      <span class="rail" role="img" aria-label="Score {score}; entry threshold {threshold:+.2f}; scale minus one to one">
       <i class="cut" style="left:{cutoff:.2f}%"></i>{marker}
      </span>
      <span class="pulse-state">{state}</span><span>{decision}</span>
      <span>{int(end['posts']):,} posts · min {floor} · {bps} bps</span>
    </div>""")
