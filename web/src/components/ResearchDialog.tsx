import { useEffect, useRef } from 'react'
import { Activity, ExternalLink, X } from 'lucide-react'
import type { Research } from '../sim/research.ts'
import type { Symbol } from '../sim/types.ts'
import type {EmpiricalStudy} from '../services/pulseService.ts'
import type {ForecastHorizon} from '../../utils/quantMetrics.ts'
import {LineChart,Line,XAxis,YAxis,Tooltip,CartesianGrid,ResponsiveContainer} from 'recharts'

const pct=(value:number|null)=>value===null?'Not available':(value>0?'+':'')+(100*value).toFixed(2)+'%'
const date=new Intl.DateTimeFormat('en-GB',{timeZone:'UTC',dateStyle:'medium'})
const tone=(v:number|null)=>v===null?'':v>=0?'up':'down'

export function ResearchDialog({open,onClose,report,symbol,filterSpam,empirical=false,archive=null,horizon="1H"}:{
 open:boolean,onClose:()=>void,report:Research|null,symbol:Symbol,filterSpam:boolean,empirical?:boolean,archive?:EmpiricalStudy|null,horizon?:ForecastHorizon
}) {
 const ref=useRef<HTMLDialogElement>(null)
 useEffect(()=>{
  const dialog=ref.current
  if(open&&!dialog?.open) dialog?.showModal()
  if(!open&&dialog?.open) dialog.close()
 },[open])
 return <dialog ref={ref} className="research-dialog" aria-labelledby="research-title" onClose={onClose} onClick={e=>{if(e.target===e.currentTarget)e.currentTarget.close()}}>
  <div className="research-inner">
   <div className="panel-head chart-head research-head">
    <div><div className="kicker"><Activity size={15}/> QUANT WORKBENCH</div><h2 id="research-title">{symbol} · Historical research</h2></div>
    <button type="button" className="dialog-close" aria-label="Close research" onClick={()=>ref.current?.close()}><X size={18}/></button>
   </div>
   <div className="research-content">
    {empirical?(archive?<EmpiricalResearch archive={archive} horizon={horizon}/>:<div className="research-scope"><b>EMPIRICAL STUDY (FROZEN ARCHIVE)</b><span>Archive unavailable or loading.</span></div>):report&&<>
    <div className="research-scope"><b>SIMULATED · 7 DAYS</b><span>{date.format(report.from)} to {date.format(report.to)} UTC</span><span>Spam filter {filterSpam?'on':'off'}</span></div>
    <section className="research-section" aria-label="Lead-lag correlation">
     <h3>Lead-lag correlation</h3>
     <p>Pearson r: sentiment in the preceding hour versus the following one-hour price return.</p>
     <div className="research-lead"><strong>{report.correlation===null?'Not enough variation':report.correlation.toFixed(3)}</strong><span>{report.pairs} matched hourly pairs</span></div>
    </section>
    <section className="research-section" aria-label="Strategy backtest">
     <h3>Strategy backtest</h3>
     <p>Long when volume Z &gt; 2.0 and hourly sentiment &gt; 60. Enter one hour after the signal, exit an hour later. Fee: {(report.fee*100).toFixed(1)}% per side. Cash otherwise.</p>
     <div className="research-grid">
      <div><span>Strategy net return</span><strong className={tone(report.cumulative)}>{pct(report.cumulative)}</strong></div>
      <div><span>Buy &amp; hold net return</span><strong className={tone(report.benchmark)}>{pct(report.benchmark)}</strong></div>
      <div><span>Win rate</span><strong>{report.winRate===null?'No trades':(100*report.winRate).toFixed(1)+'%'}</strong></div>
      <div><span>Hourly Sharpe</span><strong>{report.sharpe===null?'Not defined':report.sharpe.toFixed(3)}</strong></div>
     </div>
     <p>{report.trades.length} closed trades across {report.periods} eligible hours. Sharpe includes cash hours and is not annualized. Buy &amp; hold stays invested across any market closures; strategy trades only contiguous quoted hours.</p>
    </section>
    <div className="research-bottom"><span>Seeded replay, not evidence of a trading edge.</span><a href="./research.html">Open Python research archive <ExternalLink size={13}/></a></div></>}
   </div>
  </div>
 </dialog>
}


const dec=(x:number|null|undefined)=>x==null?"—":x.toFixed(4)
const reportBase="https://github.com/arthurlaw0722/social-media-sentiment-trading/blob/main/"
function EmpiricalResearch({archive,horizon}:{archive:EmpiricalStudy;horizon:ForecastHorizon}){
 const r=archive.horizons[horizon==="1H"?"1h":"4h"]
 const equity=["NVDA","TSLA","AAPL","MSFT","AMD"].includes(archive.asset)
 const reportLink=reportBase+(["BTC","ETH"].includes(archive.asset)?"VALIDATION_REPORT.md":["NVDA","TSLA"].includes(archive.asset)?"EQUITY_VALIDATION_REPORT.md":"UNIVERSE_VALIDATION_REPORT.md")
 const cost=(archive.cost_per_side??(equity ? .0005 : .0015))*10000
 const full=r.backtest.xgboost_full.metrics,baseline=r.backtest.xgboost_baseline_matched_gate.metrics,benchmark=r.backtest.buy_hold.metrics
 const series=new Map<string,{day:string;full?:number;baseline?:number;buyHold?:number}>()
 for(const [key,values] of [["full",r.backtest.xgboost_full.equity_curve],["baseline",r.backtest.xgboost_baseline_matched_gate.equity_curve],["buyHold",r.backtest.buy_hold.equity_curve]] as const){
  for(const mark of values){
   const day=mark.timestamp.slice(0,10),row=series.get(day)??{day}
   row[key]=mark.equity;series.set(day,row)
  }
 }
 const chart=Array.from(series.values()).sort((a,b)=>a.day.localeCompare(b.day))
 return <>
  <div className="research-scope"><b>EMPIRICAL STUDY (FROZEN ARCHIVE)</b><span>{horizon} · {r.fold_count} folds · {r.split.oos_n.toLocaleString()} OOS labels</span><span>{date.format(new Date(r.split.oos_start))} – {date.format(new Date(r.split.oos_market_end))} UTC</span></div>
  <section className="research-section" aria-label="Active versus silent ablation">
   <h3>Walk-forward OOS ablation · XGBoost</h3><p>A: price only · B: price + sentiment. Active ≥3 posts/3h; silent &lt;3. These are fixed historical results independent of the display timeframe.</p>
   <div className="empirical-table-wrap"><table className="empirical-table"><thead><tr><th>Regime</th><th>n</th><th>A AUC</th><th>B AUC</th><th>A IC</th><th>B IC</th></tr></thead><tbody>
   {(["all","active","silent"] as const).map(k=>{const g=r.conditional_metrics[k],a=g.metrics.xgboost_price_only,b=g.metrics.xgboost_price_sentiment;return <tr key={k}><th>{k}</th><td>{g.n.toLocaleString()}</td><td>{dec(a?.roc_auc)}</td><td className={a?.roc_auc!=null&&b?.roc_auc!=null?(b.roc_auc>=a.roc_auc?"up":"down"):""}>{dec(b?.roc_auc)}</td><td>{dec(a?.ic)}</td><td>{dec(b?.ic)}</td></tr>})}
   </tbody></table></div>
  </section>
  <section className="research-section" aria-label="Net-of-cost equity curves">
   <h3>Net-of-cost equity curves · daily marks</h3>
   <p>Q90 entry, Q75/silent exit after {horizon} minimum hold; next observed close. {cost.toFixed(0)} bps per side. Both models share the activity gate. {equity?"NYSE regular trading hours · FinBERT.":""}</p>
   <div className="research-grid"><div><span>Full model net return</span><strong className={tone(full.total_return_pct)}>{pct(full.total_return_pct/100)}</strong></div><div><span>Price only · same gate</span><strong className={tone(baseline.total_return_pct)}>{pct(baseline.total_return_pct/100)}</strong></div><div><span>Buy &amp; hold net return</span><strong className={tone(benchmark.total_return_pct)}>{pct(benchmark.total_return_pct/100)}</strong></div><div><span>Trades / annualized Sharpe</span><strong>{full.total_trades} / {full.annualized_sharpe?.toFixed(2)??"—"}</strong></div></div>
   <div className="empirical-chart" aria-label="Full study daily normalized equity">
    <ResponsiveContainer width="100%" height={180}><LineChart data={chart} margin={{top:8,right:5,bottom:0,left:0}}><CartesianGrid stroke="#203440" strokeDasharray="3 5"/><XAxis dataKey="day" tick={{fontSize:9,fill:"#93a7b6"}} minTickGap={34} tickFormatter={s=>s.slice(5)}/><YAxis domain={["auto","auto"]} tick={{fontSize:9,fill:"#93a7b6"}} width={45} tickFormatter={v=>Number(v).toFixed(2)}/><Tooltip contentStyle={{background:"#0b1824",border:"1px solid #2a6578",fontSize:11}} formatter={v=>Number(v).toFixed(4)}/><Line type="linear" dataKey="full" name="Full model" stroke="#10b981" dot={false} isAnimationActive={false}/><Line type="linear" dataKey="baseline" name="Matched baseline" stroke="#22d3ee" dot={false} isAnimationActive={false}/><Line type="linear" dataKey="buyHold" name="Buy & hold" stroke="#a6bbca" strokeDasharray="4 3" dot={false} isAnimationActive={false}/></LineChart></ResponsiveContainer>
   </div>
   <div className="research-scope"><span className="up">● Full model</span><span style={{color:"#22d3ee"}}>● Matched baseline</span><span>┄ Buy &amp; hold</span></div>
   <p>Max drawdown {full.max_drawdown_pct.toFixed(2)}% · Win rate {full.win_rate_pct?.toFixed(1)??"—"}% · Gross same fills {full.same_fills_gross_return_pct?.toFixed(2)??"—"}%.</p>
  </section>
  <div className="research-bottom"><span>Retrospective frozen archive; no proof of a persistent trading edge. Daily equity curves are full OOS, not display-window slices.</span><a href={reportLink}>Open empirical report <ExternalLink size={13}/></a></div>
 </>
}
