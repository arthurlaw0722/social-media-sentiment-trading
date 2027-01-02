import React,{useEffect,useMemo,useRef,useState,type CSSProperties,type ReactNode} from 'react'
import {createRoot} from 'react-dom/client'
import {type LucideIcon,Activity,AudioLines,ChartNoAxesCombined,CircleHelp,ExternalLink,Layers3,MessageSquare,Radio,ShieldCheck,Zap} from 'lucide-react'
import {Area,CartesianGrid,ComposedChart,Line,ReferenceArea,ReferenceDot,ReferenceLine,ResponsiveContainer,Tooltip,XAxis,YAxis} from 'recharts'
import {Card} from './components/ui/card.tsx'
import {Select,SelectContent,SelectItem,SelectTrigger,SelectValue} from './components/ui/select.tsx'
import {ASSETS,AS_OF,RANGE,HOUR,type Asset,type Symbol,type Event,type PlatformFilter,type Timeframe} from './sim/types.ts'
import {computeFeatures,makeView,matchingEvents,type View,type Frame} from './sim/features.ts'
import {makeSimulation} from './sim/scenario.ts'
import {hasPriceAtClose,marketSession,nonRegularBands,POLARITY} from './sim/regime.ts'
import {runResearch} from './sim/research.ts'
import {ResearchDialog} from './components/ResearchDialog.tsx'
import {SignalForecast} from './components/SignalForecast.tsx'
import {computePriceForecast,forecastBias,FORECAST_HOURS,type ForecastHorizon} from '../utils/quantMetrics.ts'
import {loadPulse,isRealAsset,type EmpiricalStudy} from './services/pulseService.ts'
import {importLiveKey} from './services/cloudLive.ts'
import {loadLivePulse,liveWindow,isHostedPages,type LiveSnapshot,type LiveHeadline} from './services/livePulse.ts'
import {loadPublicTelemetry,telemetryStatus,telemetryWindow,type PublicTelemetry,type Catalyst,type OpenProvenance} from './services/publicTelemetry.ts'
import type {ResearchFrame,ResearchView} from './api/pulseClient.ts'
import {DASHBOARD_MODES,DEFAULT_DASHBOARD_MODE,displaySource,type DashboardMode} from './services/displayMode.ts'
import './style.css'

const timeFmt=new Intl.DateTimeFormat('en-GB',{timeZone:'UTC',hour:'2-digit',minute:'2-digit',hourCycle:'h23'})
const dayFmt=new Intl.DateTimeFormat('en-GB',{timeZone:'UTC',day:'2-digit',month:'short'})
const priceFmt=new Intl.NumberFormat('en-US',{style:'currency',currency:'USD'})
const compact=new Intl.NumberFormat('en-US',{notation:'compact',maximumFractionDigits:1})
const num=new Intl.NumberFormat('en-US')
const signed=(x:number|null,n=1)=>x==null?'—':(x>0?'+':'')+x.toFixed(n)
const markTime=(t:number)=>timeFmt.format(t)
const sourceTypes:PlatformFilter[]=['All','X','Reddit']
function Range<T extends string>({value,onChange,options,label,disabled=false}:{value:T,onChange:(v:T)=>void,options:T[],label:string,disabled?:boolean}) {
 return <div role="group" aria-label={label} className="segmented">{options.map(o=><button key={o} type="button" aria-pressed={value===o} disabled={disabled} onClick={()=>onChange(o)}>{o}</button>)}</div>
}
function Gauge({value}:{value:number}) {
 const circumference=2*Math.PI*29
 const color=value>=55?'var(--up)':value<=45?'var(--down)':'var(--cyan)'
 return <svg className="gauge" viewBox="0 0 76 76" aria-hidden="true" style={{color}}>
  <circle cx="38" cy="38" r="29" fill="none" stroke="#243744" strokeWidth="4"/>
  <circle cx="38" cy="38" r="29" fill="none" stroke="currentColor" strokeLinecap="round" strokeWidth="4" strokeDasharray={circumference} strokeDashoffset={circumference*(1-value/100)} transform="rotate(-90 38 38)" className="glow"/>
  <text x="38" y="43" textAnchor="middle" fill="currentColor" fontSize="15">{value.toFixed(0)}</text>
 </svg>
}
function Spark({rows,value}:{rows:ResearchFrame[],value:number}) {
 const slice=rows.slice(-60), peak=Math.max(1,...slice.map(x=>Math.abs(x.momentum??0)))
 const points=slice.map((x,i)=>[i*104/Math.max(1,slice.length-1),19-(x.momentum??0)/peak*15])
 const path=points.map(([x,y],i)=>(i?'L':'M')+x.toFixed(2)+' '+y.toFixed(2)).join(' ')
 return <svg className="spark" viewBox="0 0 104 38" aria-hidden="true"><path d="M0 19H104" stroke="#29404e" strokeDasharray="3 3"/><path d={path} fill="none" stroke={value>=0?'#10b981':'#f43f5e'} strokeWidth="1.6"/></svg>
}
function Metric({index,title,Icon,children,aside,foot,hint}:{index:string,title:string,Icon:LucideIcon,children:ReactNode,aside:ReactNode,foot:string,hint:string}) {
 return <Card className="panel metric">
  <div className="metric-label"><Icon size={15}/><span>{title}</span><span aria-hidden="true" className="metric-index">{index}</span></div>
  <div className="metric-body"><div>{children}</div>{aside}</div>
  <div className="metric-foot" title={hint}>{foot}</div>
 </Card>
}
function ChartTip({row,minutes,event,indexed=false}:{row:ResearchFrame,minutes:number,event?:Event,indexed?:boolean}) {
 return <div className="chart-tip">
 <div>{dayFmt.format(row.time)} · {markTime(row.time)} UTC</div>
 {event&&<div className="tip-catalyst"><span style={{color:POLARITY[event.sentiment_polarity].color}}>#{event.tag}</span><strong>{event.platform}</strong></div>}
 <div><span>{indexed?'Price index':'Price'}</span><strong>{row.price===null?'No quote':indexed?row.price.toFixed(2):priceFmt.format(row.price)}</strong></div>
 {row.priceTime!==null&&row.priceTime!==row.time&&<div><span>Last quote</span><strong>{markTime(row.priceTime)} UTC</strong></div>}
 <div><span>Sentiment</span><strong>{row.sentiment===null?'No posts':row.sentiment.toFixed(1)+' / 100'}</strong></div>
 <div><span>Posts / {minutes}m</span><strong>{num.format(row.posts)}</strong></div></div>
}
type DisplayView=Omit<ResearchView,"end"|"feed_available"|"per_hour_spam_stats_available"|"spam_filter_applied"|"spam_filter_toggle_available"|"themes"> & {end:ResearchFrame;themes:{tag:string;count:number}[]}
function Timeline({asset,range,data,visible,selected,eventFrame,onClear,indexed=false,empirical=false,liveQuote,publicQuote}:{
 asset:Asset,range:Timeframe,data:DisplayView,visible:Set<string>,selected:Event|null,
 eventFrame:Frame|undefined,onClear:()=>void,indexed?:boolean,empirical?:boolean,liveQuote?:LiveSnapshot["market_quote"];publicQuote?:OpenProvenance
}) {
 const {quotes,start,end,events,rows}=data
 const bands=useMemo(()=>data.non_regular_bands??nonRegularBands(asset.market,start,end.time),[data.non_regular_bands,asset.market,start,end.time])
 const close=quotes.at(-1)?.price, first=quotes[0]?.price
 const displayPrice=liveQuote?.price??publicQuote?.latest_price_index??close
 const move=first!=null&&close!=null&&quotes.length>1?100*(close/first-1):null
 const positives=quotes.flatMap(r=>r.price===null?[]:[r.price]), min=Math.min(...positives), max=Math.max(...positives)
 const pad=quotes.length?Math.max(max-min,(min+max)*.002)*.19:1;
 const [showMarks,setShowMarks]=useState(true)
 const focusTip=useRef<HTMLDivElement>(null)
 useEffect(()=>{
   if(!selected||!eventFrame) return
   const tip=focusTip.current
   tip?.focus({preventScroll:true})
   tip?.scrollIntoView({behavior:window.matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth',block:'nearest'})
 },[selected,eventFrame])
 const tick=(t:number)=>(range==='7D'?dayFmt.format(t):markTime(t))
 const tickCount=range==='7D'?7:5
 const focusFraction=selected?(selected.time-start)/(end.time-start):0
 return <Card className="panel timeline">
  <div className="panel-head chart-head"><div><div className="kicker"><Activity size={15}/> MARKET OVERLAY</div><h2>{asset.name} <span>{indexed?" / INDEX 100":liveQuote?.unit==="USDT"?" / USDT":" / USD"}</span></h2></div>
   <div className="price-readout"><strong>{displayPrice==null?'—':indexed?displayPrice.toFixed(2):priceFmt.format(displayPrice)}</strong><small className={move==null?'':move>=0?'up':'down'}>{move==null?'No quote comparison':signed(move,2)+'%'} <span> / {range}</span></small>{liveQuote&&<small>{liveQuote.source} · {markTime(Date.parse(liveQuote.observed_at))} UTC</small>}{publicQuote?.latest_price_observed_at&&<small>Sampled index · {markTime(Date.parse(publicQuote.latest_price_observed_at))} UTC</small>}{publicQuote?.price_status==='license_required'&&<small>Equity quote available in private vault</small>}</div>
  </div>
  <div className="legend"><span><i className="key-price"/> {indexed?"Price index · base 100":"Price · quote currency"}</span><span><i className="key-sentiment"/> Sentiment · 0–100</span><button aria-pressed={showMarks} disabled={empirical} onClick={()=>setShowMarks(v=>!v)}><Zap size={12}/> Events</button></div>
  {selected&&<div className="selected-event" role="status"><Zap size={13}/><b>{selected.tag}</b><span>{dayFmt.format(selected.time)} {markTime(selected.time)} UTC</span><span>{selected.platform} · simulated</span></div>}
  <div className="chart-wrap" aria-label={asset.name+' price and sentiment chart'}>
   <ResponsiveContainer width="100%" height="100%">
    <ComposedChart data={rows} margin={{top:12,right:0,bottom:5,left:0}} accessibilityLayer>
     <defs>
      <linearGradient id="sentimentFill" x1="0" y1="0" x2="0" y2="1" gradientUnits="objectBoundingBox"><stop offset="0%" stopColor="#10b981" stopOpacity=".36"/><stop offset="48%" stopColor="#10b981" stopOpacity=".11"/><stop offset="100%" stopColor="#f43f5e" stopOpacity=".11"/></linearGradient>
     </defs>
     <CartesianGrid stroke="#203440" strokeOpacity={.68} strokeDasharray="3 6" vertical={false}/>
     <XAxis dataKey="time" type="number" domain={[start,end.time]} tickCount={tickCount} tickFormatter={tick} tick={{fill:'#93a7b6',fontSize:10}} tickMargin={9} axisLine={false} tickLine={false} minTickGap={14}/>
     <YAxis yAxisId="price" width={63} domain={quotes.length?[min-pad,max+pad]:[0,1]} hide={!quotes.length} tickFormatter={x=>(indexed?'':'$')+compact.format(x)} tick={{fill:'#88aabb',fontSize:10}} axisLine={false} tickLine={false} tickCount={5}/>
     <YAxis yAxisId="sentiment" orientation="right" width={31} domain={[0,100]} ticks={[0,25,50,75,100]} tick={{fill:'#93a7b6',fontSize:10}} axisLine={false} tickLine={false}/>
     {!selected&&<Tooltip content={({active,payload})=>{
      const row=payload?.[0]?.payload as ResearchFrame|undefined
      return active&&row?<ChartTip row={row} minutes={data.bucketMinutes} indexed={indexed}/>:null
     }} cursor={{stroke:'#356378',strokeDasharray:'3 4'}} isAnimationActive={false}/>}
     {bands.map(band=><ReferenceArea key={band.start} className="off-session-band" yAxisId="sentiment"
      x1={band.start} x2={band.end} y1={0} y2={100} fill="#3b82f6" fillOpacity={.105} stroke="none"
      zIndex={-50} ifOverflow="hidden"/>)}
     <ReferenceLine yAxisId="sentiment" y={50} stroke="#375160" strokeDasharray="4 5"/>
     <Area yAxisId="sentiment" type="monotone" dataKey="sentiment" stroke="#10b981" strokeWidth={1.45} fill="url(#sentimentFill)" connectNulls={false} dot={rows.some(r=>r.sentiment===null)?{r:2,fill:"#10b981",stroke:"none"}:false} isAnimationActive={false} activeDot={{r:3,fill:'#10b981',stroke:'#06090f'}}/>
     {quotes.length>0&&<Line yAxisId="price" type="monotone" dataKey="price" stroke="#22d3ee" strokeWidth={2} className="price-line" connectNulls={false} dot={quotes.length<rows.length?{r:2.4,fill:"#22d3ee",stroke:"none"}:false} isAnimationActive={false} activeDot={{r:4,fill:'#22d3ee',stroke:'#06090f'}}/>}
     {showMarks&&events.map(e=>{
      const emphasized=visible.has(e.id), focused=selected?.id===e.id
      return <ReferenceDot className={`event-marker event-${e.sentiment_polarity} ${emphasized?'is-match':'is-muted'}`} key={e.id} yAxisId="sentiment" x={e.time} y={e.score}
       r={focused?6:emphasized?3.5:2.5} fill={POLARITY[e.sentiment_polarity].color} stroke={focused?'#22d3ee':'#071017'} strokeWidth={focused?2.5:1.5} opacity={emphasized?1:.18}/>
     })}
     {selected&&<ReferenceLine yAxisId="sentiment" x={selected.time} stroke="#67e8f9" strokeDasharray="3 3"/>}
    </ComposedChart>
   </ResponsiveContainer>
   {selected&&eventFrame&&<div ref={focusTip} tabIndex={-1} role="region" aria-label="Focused timestamp tooltip" className="focused-tooltip"
    style={{'--chart-fraction':focusFraction} as CSSProperties} onKeyDown={e=>{if(e.key==='Escape')onClear()}}>
     <ChartTip row={eventFrame} minutes={5} event={selected} indexed={indexed}/>
     <button type="button" aria-label="Clear focused timestamp" onClick={onClear}>×</button>
   </div>}
  </div>
  <div className="chart-note"><span><i className="mini-dot"/> {num.format(rows.length)} × {data.bucketMinutes}m buckets · {num.format(quotes.length)} price / {num.format(rows.filter(r=>r.sentiment!==null).length)} sentiment observations</span><span>{asset.market==='Crypto'?'24/7 sample':<><i className="session-band-key"/> Outside regular hours</>} · UTC</span></div>
 </Card>
}
function Feed({visible,platform,setPlatform,tag,onClearTag,selected,onSelect,empirical=false}:{
 visible:Event[],platform:PlatformFilter,setPlatform:(v:PlatformFilter)=>void,
 tag:string|null,onClearTag:()=>void,selected:Event|null,onSelect:(e:Event,from:HTMLButtonElement)=>void,empirical?:boolean
}) {
 return <Card className="panel feed"><div className="panel-head">
  <div className="kicker"><Radio size={15}/> CATALYST WIRE</div><div className="feed-title"><h2>High-impact feed</h2><span className="counter">{visible.length}</span></div>
  <div className="feed-filters"><Range value={platform} onChange={setPlatform} options={sourceTypes} label="Social source" disabled={empirical}/>
  {tag&&<button type="button" className="tag filter-chip" aria-label={'Clear keyword filter '+tag} onClick={onClearTag}>#{tag} ×</button>}</div>
 </div>
 <div className="feed-body">
  {visible.length===0&&<p className="empty">{empirical?"Raw posts and platform-level catalysts are not retained in the empirical archive.":"No events match the current filters."}</p>}
  {visible.map(e=><button key={e.id} type="button" className="post" aria-pressed={e.id===selected?.id} data-platform={e.platform} data-tag={e.tag} data-polarity={e.sentiment_polarity}
    style={{'--wire-accent':POLARITY[e.sentiment_polarity].color} as CSSProperties} onClick={click=>onSelect(e,click.currentTarget)}>
   <div className="post-head"><span className={'source-icon '+(e.platform==='X'?'source-x':'source-reddit')}>{e.platform==='X'?'𝕏':<MessageSquare size={13}/>}</span><strong>{e.author}</strong><span className="post-time">{markTime(e.time)}</span></div>
   <p>{e.text}</p>
   <div className="post-meta"><span className="tag">#{e.tag}</span><span className="wire-polarity">{POLARITY[e.sentiment_polarity].label}</span><span className="influence"><Zap size={11}/> {e.credibility>=.85?'High':e.credibility>=.35?'Elevated':'Low credibility'}</span></div>
   <div className="confidence"><span>Confidence</span><span className="bar"><i className="wire-confidence" style={{width:e.confidence+'%'}}/></span><code>{e.confidence}%</code></div>
  </button>)}
 </div>
 <div className="feed-foot">{empirical?"Frozen aggregate research · live social API offline":"Simulated authors and scores · click to locate event"}</div>
 </Card>
}
function ArchiveSummary({study,horizon,onResearch,error}:{study:EmpiricalStudy|null;horizon:ForecastHorizon;onResearch:()=>void;error:string|null}) {
 const h=study?.horizons[horizon==='1H'?'1h':'4h']
 const format=(x:number|null|undefined)=>x==null?'—':x.toFixed(4)
 const a=h?.conditional_metrics.all.metrics.xgboost_price_only?.roc_auc,b=h?.conditional_metrics.all.metrics.xgboost_price_sentiment?.roc_auc
 const active=h?.conditional_metrics.active
 const full=h?.backtest.xgboost_full.metrics
 return <Card className="panel feed"><div className="panel-head">
  <div className="kicker"><Activity size={15}/> EMPIRICAL STUDY</div><div className="feed-title"><h2>Research snapshot</h2><span className="counter">{horizon}</span></div>
  <div className="feed-filters"><span className="tag">FROZEN ARCHIVE · OUT OF SAMPLE</span></div>
 </div><div className="feed-body archive-summary">
  {h?<><div className="post"><div className="post-head"><strong>Price vs. price + sentiment</strong></div>
   <div className="post-meta"><span>XGBoost ROC-AUC · all hours</span></div>
   <div className="archive-value">{format(a)} <span>→</span> <strong className={a!=null&&b!=null?(b>=a?'up':'down'):''}>{format(b)}</strong></div>
   <div className="post-meta"><span>{num.format(h.split.oos_n)} OOS labels · {h.fold_count} walk-forward folds</span></div></div>
   <div className="post"><div className="post-head"><strong>Active-social regime</strong></div>
    <div className="archive-value">{format(active?.metrics.xgboost_price_only?.roc_auc)} <span>→</span> <strong>{format(active?.metrics.xgboost_price_sentiment?.roc_auc)}</strong></div>
    <div className="post-meta"><span>{num.format(active?.n??0)} observations · ≥3 posts / 3h</span></div></div>
   <div className="post"><div className="post-head"><strong>Net-of-cost backtest</strong></div>
    <div className="archive-value"><strong className={(full?.total_return_pct??0)>=0?'up':'down'}>{signed(full?.total_return_pct??null,2)}%</strong><span> · {full?.total_trades??'—'} trades</span></div>
    <div className="post-meta"><span>Historical execution only · no live trading</span></div></div>
   <button type="button" className="research-link archive-research-link" onClick={onResearch}>Open historical research <ExternalLink size={13}/></button>
  </>:<p className="empty">{error?'Archive unavailable.':'Loading the frozen historical study…'}</p>}
 </div><div className="feed-foot">Retrospective evidence · no claim of persistent alpha</div></Card>
}
function LiveFeed({headlines,status,tag,onClearTag}:{headlines:LiveHeadline[],status:string,tag:string|null,onClearTag:()=>void}){
 const visible=tag?headlines.filter(h=>h.catalyst===tag):headlines
 return <Card className="panel feed"><div className="panel-head"><div className="kicker"><Radio size={15}/> CATALYST WIRE</div>
 <div className="feed-title"><h2>High-impact feed</h2><span className="counter">{visible.length}</span></div>
 <div className="feed-filters"><span className="tag">NEWS / COMMUNITY</span>{tag&&<button className="tag filter-chip" onClick={onClearTag}>#{tag} ×</button>}</div></div>
 <div className="feed-body">{!visible.length&&<p className="empty">No collected headlines in this window. Provider status: {status}.</p>}
 {visible.map((h,i)=>{const polarity=h.sentiment_index>=55?'bullish':h.sentiment_index<=45?'bearish':'neutral';return <article key={h.seen_at+':'+i} className="post" style={{'--wire-accent':POLARITY[polarity].color} as CSSProperties}>
 <div className="post-head"><span className="source-icon source-reddit"><MessageSquare size={13}/></span><strong>{h.source}</strong><span className="post-time">{dayFmt.format(new Date(h.published_at))} {markTime(Date.parse(h.published_at))}</span></div>
 <p>{h.title}</p><div className="post-meta"><span className="tag">#{h.catalyst}</span><span className="wire-polarity">{POLARITY[polarity].label}</span><span>{h.signal_eligible?'Observed':'Backfill · display only'}</span></div>
 <div className="confidence"><span>NLP sentiment</span><span className="bar"><i className="wire-confidence" style={{width:h.sentiment_index+'%'}}/></span><code>{h.sentiment_index.toFixed(1)}</code></div>
 <div className="post-meta">{h.positive_votes!=null&&<span className="up">+{h.positive_votes} votes</span>}{h.negative_votes!=null&&<span className="down">−{h.negative_votes} votes</span>}
 {h.url&&/^https?:\/\//i.test(h.url)&&<a href={h.url} target="_blank" rel="noopener noreferrer">Original source ↗</a>}</div></article>})}</div>
 <div className="feed-foot">Collected provider sample · {status} · votes shown only if supplied</div></Card>
}
function TelemetryFeed({catalysts,tag,onClearTag}:{catalysts:Catalyst[],tag:string|null,onClearTag:()=>void}){
 const visible=tag?catalysts.filter(c=>c.tag===tag):catalysts
 return <Card className="panel feed"><div className="panel-head"><div className="kicker"><Radio size={15}/> CATALYST WIRE</div>
 <div className="feed-title"><h2>High-impact feed</h2><span className="counter">{visible.length}</span></div>
 <div className="feed-filters"><span className="tag">AGGREGATE EVENTS</span>{tag&&<button className="tag filter-chip" onClick={onClearTag}>#{tag} ×</button>}</div></div>
 <div className="feed-body">{!visible.length&&<p className="empty">No eligible catalyst group (minimum 3 items per hour). Raw headlines remain in the private vault.</p>}
 {visible.map(c=>{const polarity=c.sentiment_index>=55?'bullish':c.sentiment_index<=45?'bearish':'neutral';return <article key={c.time+':'+c.tag} className="post" style={{'--wire-accent':POLARITY[polarity].color} as CSSProperties}>
 <div className="post-head"><span className="source-icon source-reddit"><MessageSquare size={13}/></span><strong>#{c.tag}</strong><span className="post-time">{dayFmt.format(c.time)} {markTime(c.time)} UTC</span></div>
 <div className="post-meta"><span className="wire-polarity">{POLARITY[polarity].label}</span><span>{c.count} items · hourly group</span></div>
 <div className="confidence"><span>Mean NLP sentiment</span><span className="bar"><i className="wire-confidence" style={{width:c.sentiment_index+'%'}}/></span><code>{c.sentiment_index.toFixed(1)}</code></div></article>})}</div>
 <div className="feed-foot">Derived catalyst sample · no verbatim text or individual scores</div></Card>
}
function Heat({themes,total,range,selected,onTag,empirical=false}:{themes:{tag:string;count:number}[],total:number,range:Timeframe,selected:string|null,onTag:(tag:string)=>void,empirical?:boolean}) {
 return <Card className="panel heat">
  <div className="panel-head heat-head"><div><div className="kicker"><Layers3 size={15}/> NARRATIVE DENSITY</div><h2>Keyword heatmap</h2></div><span className="heat-caption">Mention counts <b>{range}</b></span></div>
  <div className="tiles">{!themes.length&&<p className="empty">{empirical?"Keyword-level aggregates are unavailable in the frozen archive.":"No eligible keyword aggregates in this window."}</p>}{themes.map(({tag,count},i)=><button key={tag} type="button" className="tile"
   aria-pressed={selected===tag} aria-label={'Filter by #'+tag} onClick={()=>onTag(tag)}
   style={{'--intensity':.09+.36*count/Math.max(1,themes[0].count)} as CSSProperties}
   title={num.format(count)+' matching collected items'}>
   <span className="tile-rank">{String(i+1).padStart(2,'0')}</span><b>#{tag}</b><code>{compact.format(count)}</code>
  </button>)}</div>
 </Card>
}
function App() {
 const [symbol,setSymbol]=useState<Symbol>('BTC'),[range,setRange]=useState<Timeframe>('7D')
 const [mode,setMode]=useState<DashboardMode>(DEFAULT_DASHBOARD_MODE)
 const [platform,setPlatform]=useState<PlatformFilter>('All'),[keyword,setKeyword]=useState<string|null>(null)
 const [selected,setSelected]=useState<Event|null>(null),[filterSpam,setFilterSpam]=useState(true)
 const [researchOpen,setResearchOpen]=useState(false)
 const [horizon,setHorizon]=useState<ForecastHorizon>('1H')
 const selectedFrom=useRef<HTMLButtonElement|null>(null)
 const empirical=isRealAsset(symbol)
 const [loaded,setLoaded]=useState<{key:string;study:EmpiricalStudy}|null>(null)
 const [loadError,setLoadError]=useState<string|null>(null)
 const key=symbol+":"+range
 useEffect(()=>{
   if(!empirical)return
   const controller=new AbortController()
   setLoadError(null)
   loadPulse(symbol,range,controller.signal).then(study=>setLoaded({key,study})).catch(e=>{
    if(!controller.signal.aborted)setLoadError(String(e))
   })
   return ()=>controller.abort()
 },[key,empirical,symbol,range])
 const archive=empirical&&loaded?.key===key?loaded.study:null
 const [liveLoaded,setLiveLoaded]=useState<LiveSnapshot|null>(null)
 const [telemetry,setTelemetry]=useState<PublicTelemetry|null>(null)
 useEffect(()=>{
  if(!isHostedPages())return
  let active=true
  const controller=new AbortController()
  const tick=async()=>{try{const data=await loadPublicTelemetry(symbol,controller.signal);if(active)setTelemetry(data)}catch{if(active)setTelemetry(prev=>prev?.asset===symbol?{...prev}:null)}}
  setTelemetry(null);void tick()
  const timer=window.setInterval(tick,60000)
  return ()=>{active=false;controller.abort();window.clearInterval(timer)}
 },[symbol])
 const [cloudKey,setCloudKey]=useState<CryptoKey|null>(null)
 const [unlockOpen,setUnlockOpen]=useState(false),[unlockInput,setUnlockInput]=useState(''),[unlockError,setUnlockError]=useState('')
 const [unlockBusy,setUnlockBusy]=useState(false)
 const unlockDialog=useRef<HTMLDialogElement>(null)
 useEffect(()=>{if(unlockOpen)unlockDialog.current?.showModal();else unlockDialog.current?.close()},[unlockOpen])
 async function unlock(){
   setUnlockBusy(true);setUnlockError('')
   try{
    const key=await importLiveKey(unlockInput)
    await loadLivePulse(symbol,undefined,key)
    setCloudKey(key);setMode('Live Telemetry');setSelected(null);setKeyword(null);setUnlockInput('');setUnlockOpen(false)
   }catch(e){setUnlockError(e instanceof DOMException?'Incorrect private live key or encrypted snapshot unavailable':String(e))}
   finally{setUnlockBusy(false)}
 }
 useEffect(()=>{
  let active=true
  const controller=new AbortController()
  const tick=async()=>{try{const data=await loadLivePulse(symbol,controller.signal,cloudKey);if(active)setLiveLoaded(data)}
    catch{if(active)setLiveLoaded(prev=>prev?.asset===symbol?{...prev,forecast_status:'live_stale'}:null)}}
  setLiveLoaded(null);void tick()
  const timer=window.setInterval(tick,300000)
  return ()=>{active=false;controller.abort();window.clearInterval(timer)}
 },[symbol,cloudKey])
 const liveCandidate=liveLoaded?.asset===symbol&&(!isHostedPages()||cloudKey)?liveLoaded:null
 const publicStatus=telemetry?.asset===symbol?telemetry:null
 const publicCandidate=publicStatus?telemetryWindow(publicStatus,range):null
 const source=displaySource(mode,!!liveCandidate,!!publicCandidate)
 const archiveMode=source==='archive'
 const liveUnavailable=source==='unavailable'
 const live=source==='private'?liveCandidate:null
 const publicView=source==='public'?publicCandidate:null
 const derived=!!publicView
 const publicFresh=publicStatus?telemetryStatus(publicStatus):null
 const liveView=live?liveWindow(live,range):null
 const simulation=useMemo(()=>empirical?null:makeSimulation(symbol),[symbol,empirical])
 const features=useMemo(()=>simulation?computeFeatures(simulation,filterSpam):null,[simulation,filterSpam])
 const demoReport=useMemo(()=>simulation&&features?makeView(simulation,features,range,filterSpam):null,[simulation,features,range,filterSpam])
 const research=useMemo(()=>features?runResearch(features.frames):null,[features])
 const emptyTime=Math.floor(Date.now()/HOUR)*HOUR
 const emptyRow:ResearchFrame={time:emptyTime,price:null,priceTime:null,posts:0,seen:null,excluded:null,flagged:null,scoreSum:null,sentiment:null,momentum:null,hourSentiment:null,hourVolume:0,z:null}
 const report:DisplayView=liveView??publicView??(archiveMode?(archive?.dashboard??demoReport):null)??{start:emptyTime-RANGE[range].hours*HOUR,end:emptyRow,rows:[],quotes:[],index:null,total:null,discarded:null,flagged:null,active:0,bucketMinutes:60,events:[],themes:[]}
 const visible=useMemo(()=>matchingEvents(report.events,platform,keyword),[report.events,platform,keyword])
 const highlights=useMemo(()=>new Set(visible.map(e=>e.id)),[visible])
 const {end,rows,total,discarded,flagged}=report
 const sample=derived?publicStatus?.provenance:null
 const sampleFallback=derived&&report.index===null&&sample?.sample_sentiment_index!=null
 const index=sampleFallback?sample!.sample_sentiment_index:report.index
 const stance=index===null?'No usable posts':index>=55?'Bullish':index<=45?'Bearish':'Balanced'
 const filtered=liveUnavailable?null:derived?(publicStatus?.metrics?.filtered_ratio==null?null:100*publicStatus.metrics.filtered_ratio):live?(live.stats.raw_seen?100*live.stats.filtered_or_duplicate/live.stats.raw_seen:null):empirical?(archive?100*archive.dataset.filtered_ratio:null):(total?100*(discarded??0)/total:0)
 const z=end.z, momentum=end.momentum
 const q=!archiveMode?undefined:archive?.horizons[horizon==='1H'?'1h':'4h'].forecast
 const forecast=!archiveMode?{upsideProbability:.5,downsideProbability:.5,bias:"neutral" as const,sentiment:end.hourSentiment,momentum,volume:z,volumeMultiplier:1}:q?{upsideProbability:q.upside_probability,downsideProbability:q.downside_probability,bias:forecastBias(q.upside_probability),sentiment:end.hourSentiment,momentum,volume:z,volumeMultiplier:1}:
       computePriceForecast({sentiment_index:index,sentiment_momentum:momentum,volume_zscore:z},{window:range,horizon},filterSpam)
 const target=q?Date.parse(q.target_decision_at):end.time+FORECAST_HOURS[horizon]*HOUR
 const asset=ASSETS[symbol]
 const isCrypto=asset.market==='Crypto'
 const session=liveUnavailable?'LIVE DATA UNAVAILABLE':live?(live.forecast_status==='live_streaming'?'LIVE STREAMING':live.forecast_status==='live_stale'?'LIVE DATA STALE':'LIVE · LIMITED'):derived?(publicFresh==='live_streaming'?'LIVE TELEMETRY':publicFresh==='live_stale'?'TELEMETRY STALE':'TELEMETRY · LIMITED'):empirical?'FROZEN ARCHIVE':marketSession(asset.market,end.time)
 const asOf=liveUnavailable?emptyTime:live?Date.parse(live.generated_at):derived&&publicStatus?Date.parse(publicStatus.generated_at):archive?Date.parse(archive.data_end):AS_OF
 const changeMode=(value:DashboardMode)=>{setMode(value);setSelected(null);setKeyword(null)}
 const clearFocus=()=>{setSelected(null);selectedFrom.current?.focus()}
 return <><header className="site-header"><div className="nav-shell">
  <div className="brand"><div className="brand-icon"><AudioLines size={22}/></div><div><b>PULSE<span> TERMINAL</span></b><small>SOCIAL INTELLIGENCE</small></div></div>
  <div className="nav-controls">
   <Select value={symbol} onValueChange={v=>{if(Object.hasOwn(ASSETS,v)){setSymbol(v as Symbol);setSelected(null);setKeyword(null)}}}>
    <SelectTrigger aria-label="Asset" className="asset-control"><SelectValue/></SelectTrigger>
    <SelectContent position="popper" className="asset-options">{Object.entries(ASSETS).map(([s,a])=><SelectItem key={s} value={s}><span className="asset-option"><span>{a.mark}</span><b>{s}</b><small>{a.name}</small></span></SelectItem>)}</SelectContent>
   </Select>
   <Range value={range} options={Object.keys(RANGE) as Timeframe[]} onChange={v=>{setRange(v);setSelected(null)}} label="Timeframe"/>
  </div>
  <div className={'stream '+(isCrypto?'stream-crypto':'stream-equity')} data-session={session}
   aria-label={session+(liveUnavailable?' · No valid live snapshot.':live?' · Private live research.':derived?' · Public derived metrics.':empirical?' · Empirical research, not live.':' market regime. Simulated replay; live APIs disconnected.')}><i/><div><b>{session}</b><small>{liveUnavailable?'No valid snapshot':live?("Market "+live.sources.market.status+" · News "+live.sources.news.status):derived?(sample?.news_source??"Derived metrics")+" · 30m schedule":empirical?(archive?"Empirical study · historical":loadError?"Archive unavailable":"Loading archive…"):"Simulated replay · APIs offline"}</small></div></div>
 </div></header>
 <main className="shell">
  <div className="workspace-heading"><div><div className="breadcrumb">WORKSPACE <span>/</span> SOCIAL SENTIMENT</div><h1>Market Pulse</h1></div><div className="workspace-meta"><span className={isCrypto?'market-crypto':'market-equity'}>{asset.market.toUpperCase()}</span>{liveUnavailable?<span>Awaiting live snapshot</span>:empirical&&!archive&&!live&&!derived?<span>{loadError?"Archive unavailable":"Loading archive…"}</span>:<time dateTime={new Date(asOf).toISOString()}>{dayFmt.format(asOf)} {new Date(asOf).getUTCFullYear()} · {markTime(asOf)} UTC</time>}</div></div>
  <div className="mode-toolbar" data-mode={mode}>
   <Range value={mode} onChange={changeMode} options={[...DASHBOARD_MODES]} label="Dashboard view"/>
   <span className="mode-context" role="status">{archiveMode?"Historical research · fixed archive, not a current-market forecast":liveUnavailable?"Live data unavailable · select Historical Research to view the frozen study":live?"Private live snapshot · unlocked locally":"Public live telemetry · sparse observations may leave gaps"}</span>
   {archiveMode&&archive&&<button className="research-link mode-research" type="button" onClick={()=>setResearchOpen(true)}>View backtest <ExternalLink size={13}/></button>}
  </div>
  <section className="metrics" aria-label="Sentiment metrics">
   <Metric index="01" title="Sentiment index" Icon={Activity} aside={index!==null&&<Gauge value={index}/>} foot={sampleFallback?'Latest 6h observed sample · '+sample!.sample_count+' items':range+' window · '+stance} hint={derived?"GDELT news sample; completed first-seen buckets or clearly labelled latest observed sample.":live?"First-seen news sentiment in completed hourly buckets; 50 neutral.":empirical?"Clean archive weighted sentiment; 50 neutral.":"Synthetic aggregate on a 0–100 scale; 50 is neutral."}><strong>{index?.toFixed(1)??'—'}</strong><span className="suffix"> / 100</span></Metric>
   <Metric index="02" title="Sentiment momentum" Icon={ChartNoAxesCombined} aside={momentum!==null&&<Spark rows={rows} value={momentum}/>} foot="EMA 1h − EMA 24h" hint="EMA spans 1h and 24h, rescaled to the selected chart resolution."><strong className={(momentum??0)>=0?'up':'down'}>{signed(momentum)}</strong><span className="suffix"> pts</span></Metric>
   <Metric index="03" title="Social volume Z-score" Icon={MessageSquare} aside={<span className={'metric-orb '+((z??0)>=2?'alert':'')}><Zap size={20}/></span>} foot={num.format(end.hourVolume)+' posts in latest hour'} hint="Compares the latest completed hour with matching UTC windows over the prior seven days."><strong>{signed(z,2)}</strong><span className="suffix"> σ</span></Metric>
   <Metric index="04" title="Bot / spam filtered" Icon={ShieldCheck}
    aside={<button type="button" className="filter-switch" role="switch" aria-checked={empirical||filterSpam} disabled={empirical} aria-label="Bot/spam filter"
      onClick={()=>{setFilterSpam(v=>!v);setSelected(null)}}><span>{empirical?'ON':filterSpam?'ON':'OFF'}</span><i/></button>}
    foot={liveUnavailable?'Live snapshot unavailable':derived?"Filtered share · collected sample":live?num.format(live.stats.filtered_or_duplicate)+" / "+num.format(live.stats.raw_seen)+" · collected sample":empirical?(archive?num.format(archive.dataset.filtered_count)+' / '+num.format(archive.dataset.total_raw_posts)+' · full archive':'Archive not loaded'):filterSpam?num.format(discarded??0)+' / '+num.format(total??0)+' posts · '+range:num.format(flagged??0)+' flagged · filter off'}
    hint={derived?"Aggregate filtered ratio; raw counts private.":live?"Duplicate repeats and spam removed; no bot identity inference.":empirical?"Frozen archive spam/dedup statistics; cannot rerun raw posts.":"Flag posts with more than three cashtags or low credibility."}><strong>{filtered?.toFixed(1)??"—"}</strong><span className="suffix"> %</span></Metric>
  </section>
  <SignalForecast forecast={forecast} horizon={horizon} window={range} target={target}
   regularQuote={q?q.market_window_status!=="outside_regular_session":hasPriceAtClose(asset.market,target)} spamEnabled={empirical||filterSpam} onHorizon={setHorizon} empirical={empirical} unavailable={!archiveMode||(empirical&&!archive)} unavailableReason={!archiveMode?"Live headline NLP · price forecast not validated":undefined} entryThreshold={q?.policy_threshold} exitThreshold={q?.exit_policy_threshold}/>
  <section className="desk" aria-label="Sentiment workspace">
   <Timeline asset={asset} range={range} data={report} visible={highlights} selected={selected}
    eventFrame={selected?features?.chartEvent.get(selected.time):undefined} onClear={clearFocus} empirical={empirical} indexed={derived||(archiveMode&&archive?.price_unit==="index_base_100")} liveQuote={live?.market_quote} publicQuote={sample??undefined}/>
   {archiveMode&&empirical?<ArchiveSummary study={archive} horizon={horizon} onResearch={()=>setResearchOpen(true)} error={loadError}/>:liveUnavailable?<LiveFeed headlines={[]} status="Awaiting valid live snapshot" tag={null} onClearTag={()=>setKeyword(null)}/>:live&&liveView?<LiveFeed headlines={liveView.headlines} status={live.sources.news.status.replaceAll("_"," ")+(live.sources.news.last_success?" · collected "+dayFmt.format(new Date(live.sources.news.last_success))+" "+markTime(Date.parse(live.sources.news.last_success))+" UTC":"")} tag={keyword} onClearTag={()=>setKeyword(null)}/>:publicView?<TelemetryFeed catalysts={publicView.catalysts} tag={keyword} onClearTag={()=>setKeyword(null)}/>:<Feed visible={visible} platform={platform} setPlatform={v=>{setPlatform(v);setSelected(null)}}
    tag={keyword} onClearTag={()=>{setKeyword(null);setSelected(null)}} selected={selected}
    onSelect={(e,from)=>{selectedFrom.current=from;setSelected(selected?.id===e.id?null:e)}} empirical={empirical}/>}
  </section>
  <Heat themes={report.themes} total={report.active} range={range} selected={keyword}
   onTag={tag=>{setKeyword(tag===keyword?null:tag);setSelected(null)}} empirical={empirical&&archiveMode}/>
  <footer><div>{liveUnavailable?<><b>LIVE DATA UNAVAILABLE</b> · No valid snapshot; historical research remains available separately.</>:live?<><b>{session}</b> · Personal-use snapshot. Completed hourly bars; price model not validated on news feed. {live.fear_greed&&<><a href={live.fear_greed.url} target="_blank" rel="noopener noreferrer">Alternative.me Bitcoin Fear &amp; Greed</a>: {live.fear_greed.value}/100 · {live.fear_greed.classification} · daily.</>}</>:derived?<><b>LIVE TELEMETRY (DERIVED METRICS)</b> · {publicFresh==='live_stale'?"Stale snapshot":publicFresh==='live_degraded'?"Limited sources":"Sampled data"}. News: <a href="https://www.gdeltproject.org/" target="_blank" rel="noopener noreferrer">GDELT Project</a> / {sample?.model} · {sample?.news_status??"unknown"}. {sample?.price_status==='license_required'?"Public equity quotes require a data licence.":<>Price: <a href="https://alternative.me/crypto/api/" target="_blank" rel="noopener noreferrer">Alternative.me</a> · sampled base 100 {sample?.price_anchor_at?new Date(sample.price_anchor_at).toISOString():"(no quote)"}.</>} {sample?.fear_greed!=null&&<> <a href="https://alternative.me/crypto/fear-and-greed-index/" target="_blank" rel="noopener noreferrer">Alternative.me Bitcoin Fear &amp; Greed</a>: {sample.fear_greed}/100 · daily.</>} Live probability not validated.</>:empirical?<><b>{archive?"EMPIRICAL STUDY (FROZEN ARCHIVE)":"EMPIRICAL ARCHIVE UNAVAILABLE"}</b> {archive?.price_unit==="index_base_100"?"Derived price index and research metrics; historical, not live.":"Historical aggregate research; not live."}</>:<><b>DEMO DATA</b> No empirical archive for this asset. Seeded simulation, APIs offline.</>}</div>
   <div>{archiveMode&&publicStatus&&<span title="Pipeline heartbeat only; displayed chart and research are frozen historical data"><b>{publicFresh==='live_stale'?'CLOUD TELEMETRY STALE':'CLOUD TELEMETRY (STATUS ONLY)'}</b> · {dayFmt.format(new Date(publicStatus.generated_at))} {markTime(Date.parse(publicStatus.generated_at))} UTC · {publicFresh==='live_degraded'?'limited':publicFresh==='live_stale'?'stale':'refreshed'} · derived metrics require source rights. </span>}{isHostedPages()&&<button className="research-link" type="button" onClick={()=>{if(cloudKey){setCloudKey(null);setLiveLoaded(null)}else{setUnlockError("");setUnlockOpen(true)}}}>{cloudKey?"Lock private live":"Unlock private live"}</button>} <button className="research-link" type="button" aria-haspopup="dialog" onClick={()=>setResearchOpen(true)}>Historical research <ExternalLink size={13}/></button></div></footer>
  <details className="method"><summary><CircleHelp size={14}/> Metric definitions</summary><p>{liveUnavailable?"No valid live snapshot. Historical research uses a separate frozen dataset.":derived?"Public live telemetry: sample counts and scores from independent sources. Missing values are not neutral or zero. Price forecasts not validated.":live?"Live: first-seen headlines; startup backlog is display-only. Volume Z requires 168 observed hours; source delays and gaps are not zero volume. Historical research is separate.":empirical?"Archive: weighted sentiment, previous 168-hour volume baseline, calibrated frozen XGBoost. No post-level feed or spam-toggle recalculation survives aggregation.":"Index: mean score of included posts in the selected window. Momentum: EMA 1h minus EMA 24h at the selected bucket resolution, warmed up on earlier data. Volume Z-score: latest hour versus matching UTC hours on the previous seven days using sample standard deviation. The bot filter removes posts with more than three cashtags or credibility below 0.35. Source and keyword filters change the feed and chart event highlights, not aggregate KPIs. Confidence and credibility are simulated."}</p></details>
  <dialog ref={unlockDialog} className="research-dialog" onClose={()=>{setUnlockOpen(false);setUnlockInput('');setUnlockError('')}}>
   <div className="dialog-content"><h2>Private cloud live</h2><p>Enter the private live encryption key. It stays in this browser tab and is never sent to GitHub or any API.</p>
   <form onSubmit={e=>{e.preventDefault();void unlock()}}>
    <label htmlFor="cloud-live-key">Private live key</label><input id="cloud-live-key" type="password" autoComplete="off" value={unlockInput} onChange={e=>setUnlockInput(e.target.value)} style={{display:"block",width:"100%",background:"#0b1824",border:"1px solid #2a6578",color:"#d8e7ef",padding:10,margin:"8px 0"}}/>
    {unlockError&&<p role="alert">{unlockError}</p>}<button type="submit" className="research-link" disabled={unlockBusy||!unlockInput}>{unlockBusy?"Unlocking…":"Unlock"}</button> <button type="button" className="research-link" onClick={()=>setUnlockOpen(false)}>Cancel</button>
   </form></div>
  </dialog>
  <ResearchDialog open={researchOpen} onClose={()=>setResearchOpen(false)} report={research} symbol={symbol} filterSpam={filterSpam} empirical={empirical} archive={archive} horizon={horizon}/>
 </main></>
}
const root=document.getElementById('root')
if(!root) throw new Error('Dashboard root is missing')
createRoot(root).render(<App/>)
