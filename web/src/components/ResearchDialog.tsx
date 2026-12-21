import { useEffect, useRef } from 'react'
import { Activity, ExternalLink, X } from 'lucide-react'
import type { Research } from '../sim/research.ts'
import type { Symbol } from '../sim/types.ts'

const pct=(value:number|null)=>value===null?'Not available':(value>0?'+':'')+(100*value).toFixed(2)+'%'
const date=new Intl.DateTimeFormat('en-GB',{timeZone:'UTC',dateStyle:'medium'})
const tone=(v:number|null)=>v===null?'':v>=0?'up':'down'

export function ResearchDialog({open,onClose,report,symbol,filterSpam}:{
 open:boolean,onClose:()=>void,report:Research,symbol:Symbol,filterSpam:boolean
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
    <div className="research-bottom"><span>Seeded replay, not evidence of a trading edge.</span><a href="./research.html">Open Python research archive <ExternalLink size={13}/></a></div>
   </div>
  </div>
 </dialog>
}
