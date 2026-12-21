import React,{useMemo,useState} from 'react'
import {createRoot} from 'react-dom/client'
import {Activity,AudioLines,ChartNoAxesCombined,CircleHelp,ExternalLink,Layers3,MessageSquare,Radio,ShieldCheck,Zap} from 'lucide-react'
import {Area,CartesianGrid,ComposedChart,Line,ReferenceDot,ReferenceLine,ResponsiveContainer,Tooltip,XAxis,YAxis} from 'recharts'
import {Card} from './components/ui/card.tsx'
import {Select,SelectContent,SelectItem,SelectTrigger,SelectValue} from './components/ui/select.tsx'
import {ASSETS,AS_OF,RANGES,fixture,view} from './data.js'
import './style.css'

const timeFmt=new Intl.DateTimeFormat('en-GB',{timeZone:'UTC',hour:'2-digit',minute:'2-digit',hourCycle:'h23'})
const dayFmt=new Intl.DateTimeFormat('en-GB',{timeZone:'UTC',day:'2-digit',month:'short'})
const priceFmt=new Intl.NumberFormat('en-US',{style:'currency',currency:'USD'})
const compact=new Intl.NumberFormat('en-US',{notation:'compact',maximumFractionDigits:1})
const num=new Intl.NumberFormat('en-US')
const signed=(x,n=1)=>x==null?'—':(x>0?'+':'')+x.toFixed(n)
const markTime=(t)=>timeFmt.format(t)
const sourceTypes=['All','X','Reddit']
function Range({value,onChange,options,label}) {
 return <div role="group" aria-label={label} className="segmented">{options.map(o=><button key={o} type="button" aria-pressed={value===o} onClick={()=>onChange(o)}>{o}</button>)}</div>
}
function Gauge({value}) {
 const circumference=2*Math.PI*29
 const color=value>=55?'var(--up)':value<=45?'var(--down)':'var(--cyan)'
 return <svg className="gauge" viewBox="0 0 76 76" aria-hidden="true" style={{color}}>
  <circle cx="38" cy="38" r="29" fill="none" stroke="#243744" strokeWidth="4"/>
  <circle cx="38" cy="38" r="29" fill="none" stroke="currentColor" strokeLinecap="round" strokeWidth="4" strokeDasharray={circumference} strokeDashoffset={circumference*(1-value/100)} transform="rotate(-90 38 38)" className="glow"/>
  <text x="38" y="43" textAnchor="middle" fill="currentColor" fontSize="15">{value.toFixed(0)}</text>
 </svg>
}
function Spark({rows,value}) {
 const slice=rows.slice(-60), peak=Math.max(1,...slice.map(x=>Math.abs(x.momentum)))
 const points=slice.map((x,i)=>[i*104/Math.max(1,slice.length-1),19-x.momentum/peak*15])
 const path=points.map(([x,y],i)=>(i?'L':'M')+x.toFixed(2)+' '+y.toFixed(2)).join(' ')
 return <svg className="spark" viewBox="0 0 104 38" aria-hidden="true"><path d="M0 19H104" stroke="#29404e" strokeDasharray="3 3"/><path d={path} fill="none" stroke={value>=0?'#10b981':'#f43f5e'} strokeWidth="1.6"/></svg>
}
function Metric({index,title,Icon,children,aside,foot,hint}) {
 return <Card className="panel metric">
  <div className="metric-label"><Icon size={15}/><span>{title}</span><span aria-hidden="true" className="metric-index">{index}</span></div>
  <div className="metric-body"><div>{children}</div>{aside}</div>
  <div className="metric-foot" title={hint}>{foot}</div>
 </Card>
}
function ChartTip({active,payload,label}) {
 if(!active||!payload?.length) return null
 const row=payload[0].payload
 return <div className="chart-tip"><div>{dayFmt.format(label)} · {markTime(label)} UTC</div>
 <div><span>Price</span><strong>{row.price===null?'Session closed':priceFmt.format(row.price)}</strong></div>
 <div><span>Sentiment</span><strong>{row.sentiment.toFixed(1)} / 100</strong></div>
 <div><span>Posts / 5m</span><strong>{num.format(row.posts)}</strong></div></div>
}
function Timeline({asset,range,data,selected}) {
 const {quotes,start,end,plotted,events,rows}=data
 const close=quotes.at(-1)?.price, first=quotes[0]?.price, move=quotes.length>1?100*(close/first-1):null
 const positives=quotes.map(r=>r.price), min=Math.min(...positives), max=Math.max(...positives)
 const pad=quotes.length?Math.max(max-min,(min+max)*.002)*.19:1;
 const [showMarks,setShowMarks]=useState(true)
 const pins=events.filter((e,i)=>i<7||e.id===selected?.id)
 const tick=t=>(range==='7D'?dayFmt.format(t):markTime(t))
 const tickCount=range==='7D'?7:5
 return <Card className="panel timeline">
  <div className="panel-head chart-head"><div><div className="kicker"><Activity size={15}/> MARKET OVERLAY</div><h2>{asset.name} <span> / USD</span></h2></div>
   <div className="price-readout"><strong>{close==null?'—':priceFmt.format(close)}</strong><small className={move==null?'':move>=0?'up':'down'}>{move==null?'No quote comparison':signed(move,2)+'%'} <span> / {range}</span></small></div>
  </div>
  <div className="legend"><span><i className="key-price"/> Price · USD</span><span><i className="key-sentiment"/> Sentiment · 0–100</span><button aria-pressed={showMarks} onClick={()=>setShowMarks(v=>!v)}><Zap size={12}/> Events</button></div>
  {selected&&<div className="selected-event" role="status"><Zap size={13}/><b>{selected.tag}</b><span>{dayFmt.format(selected.time)} {markTime(selected.time)} UTC</span><span>{selected.platform} · simulated</span></div>}
  <div className="chart-wrap" aria-label={asset.name+' price and sentiment chart'}>
   <ResponsiveContainer width="100%" height="100%">
    <ComposedChart data={plotted} margin={{top:12,right:0,bottom:5,left:0}} accessibilityLayer>
     <defs>
      <linearGradient id="sentimentFill" x1="0" y1="0" x2="0" y2="1" gradientUnits="objectBoundingBox"><stop offset="0%" stopColor="#10b981" stopOpacity=".36"/><stop offset="48%" stopColor="#10b981" stopOpacity=".11"/><stop offset="100%" stopColor="#f43f5e" stopOpacity=".11"/></linearGradient>
     </defs>
     <CartesianGrid stroke="#203440" strokeOpacity={.68} strokeDasharray="3 6" vertical={false}/>
     <XAxis dataKey="time" type="number" domain={[start,end.time]} tickCount={tickCount} tickFormatter={tick} tick={{fill:'#93a7b6',fontSize:10}} tickMargin={9} axisLine={false} tickLine={false} minTickGap={14}/>
     <YAxis yAxisId="price" width={63} domain={quotes.length?[min-pad,max+pad]:[0,1]} hide={!quotes.length} tickFormatter={x=>'$'+compact.format(x)} tick={{fill:'#88aabb',fontSize:10}} axisLine={false} tickLine={false} tickCount={5}/>
     <YAxis yAxisId="sentiment" orientation="right" width={31} domain={[0,100]} ticks={[0,25,50,75,100]} tick={{fill:'#93a7b6',fontSize:10}} axisLine={false} tickLine={false}/>
     <Tooltip content={<ChartTip/>} cursor={{stroke:'#356378',strokeDasharray:'3 4'}} isAnimationActive={false}/>
     <ReferenceLine yAxisId="sentiment" y={50} stroke="#375160" strokeDasharray="4 5"/>
     <Area yAxisId="sentiment" type="monotone" dataKey="sentiment" stroke="#10b981" strokeWidth={1.45} fill="url(#sentimentFill)" isAnimationActive={false} activeDot={{r:3,fill:'#10b981',stroke:'#06090f'}}/>
     {quotes.length>0&&<Line yAxisId="price" type="monotone" dataKey="price" stroke="#22d3ee" strokeWidth={2} className="price-line" dot={false} isAnimationActive={false} activeDot={{r:4,fill:'#22d3ee',stroke:'#06090f'}}/>}
     {showMarks&&pins.map(e=><ReferenceDot key={e.id} yAxisId="sentiment" x={e.time} y={e.sentiment} r={selected?.id===e.id?6:3.5} fill={e.sign>0?'#a7f3d0':'#fda4af'} stroke={selected?.id===e.id?'#22d3ee':'#071017'} strokeWidth={selected?.id===e.id?2.5:1.5}/>)}
     {selected&&<ReferenceLine yAxisId="sentiment" x={selected.time} stroke="#67e8f9" strokeDasharray="3 3"/>}
    </ComposedChart>
   </ResponsiveContainer>
  </div>
  <div className="chart-note"><span><i className="mini-dot"/> {num.format(rows.length)} five-minute buckets</span><span>{asset.market==='Crypto'?'24/7 sample':'Regular session quotes only'} · UTC</span></div>
 </Card>
}
function Feed({events,platform,setPlatform,selected,setSelected}) {
 const visible=events.filter(e=>platform==='All'||e.platform===platform)
 return <Card className="panel feed"><div className="panel-head">
  <div className="kicker"><Radio size={15}/> CATALYST WIRE</div><div className="feed-title"><h2>High-impact feed</h2><span className="counter">{visible.length}</span></div>
  <Range value={platform} onChange={setPlatform} options={sourceTypes} label="Social source"/>
 </div>
 <div className="feed-body">
  {visible.length===0&&<p className="empty">No example events for this source and window.</p>}
  {visible.map(e=><button key={e.id} type="button" className="post" aria-pressed={e.id===selected?.id} onClick={()=>setSelected(e.id===selected?.id?null:e)}>
   <div className="post-head"><span className={'source-icon '+(e.platform==='X'?'source-x':'source-reddit')}>{e.platform==='X'?'𝕏':<MessageSquare size={13}/>}</span><strong>{e.author}</strong><span className="post-time">{markTime(e.time)}</span></div>
   <p>{e.text}</p>
   <div className="post-meta"><span className="tag">#{e.tag}</span><span className="influence"><Zap size={11}/> {e.influence}</span></div>
   <div className="confidence"><span>Confidence</span><span className="bar"><i className={e.sign>0?'bull':'bear'} style={{width:e.confidence+'%'}}/></span><code>{e.confidence}%</code></div>
  </button>)}
 </div>
 <div className="feed-foot">Simulated authors and scores · click to locate event</div>
 </Card>
}
function Heat({themes,total,range}) {
 return <Card className="panel heat">
  <div className="panel-head heat-head"><div><div className="kicker"><Layers3 size={15}/> NARRATIVE DENSITY</div><h2>Keyword heatmap</h2></div><span className="heat-caption">Mention counts <b>{range}</b></span></div>
  <div className="tiles">{themes.map(({tag,count},i)=><div key={tag} className="tile" style={{'--intensity':.09+.36*count/Math.max(1,themes[0].count)}} title={num.format(count)+' of '+num.format(total)+' simulated posts; topics can overlap'}><span className="tile-rank">{String(i+1).padStart(2,'0')}</span><b>#{tag}</b><code>{compact.format(count)}</code></div>)}</div>
 </Card>
}
function App() {
 const [symbol,setSymbol]=useState('BTC'),[range,setRange]=useState('24H'),[platform,setPlatform]=useState('All'),[selected,setSelected]=useState(null)
 const asset=ASSETS[symbol],data=useMemo(()=>fixture(symbol),[symbol]), report=useMemo(()=>view(data,range),[data,range])
 const {end,rows,z,curr,total,discarded}=report
 const stance=end.sentiment>=55?'Bullish':end.sentiment<=45?'Bearish':'Balanced'
 const filtered=100*discarded/total;
 return <><header className="site-header"><div className="nav-shell">
  <div className="brand"><div className="brand-icon"><AudioLines size={22}/></div><div><b>PULSE<span> TERMINAL</span></b><small>SOCIAL INTELLIGENCE</small></div></div>
  <div className="nav-controls">
   <Select value={symbol} onValueChange={v=>{setSymbol(v);setSelected(null)}}>
    <SelectTrigger aria-label="Asset" className="asset-control"><SelectValue/></SelectTrigger>
    <SelectContent position="popper" className="asset-options">{Object.entries(ASSETS).map(([s,a])=><SelectItem key={s} value={s}><span className="asset-option"><span>{a.mark}</span><b>{s}</b><small>{a.name}</small></span></SelectItem>)}</SelectContent>
   </Select>
   <Range value={range} options={Object.keys(RANGES)} onChange={v=>{setRange(v);setSelected(null)}} label="Timeframe"/>
  </div>
  <div className="stream" aria-label="Demo replay ready; live APIs disconnected"><i/><div><b>DEMO REPLAY</b><small>Live APIs disconnected</small></div></div>
 </div></header>
 <main className="shell">
  <div className="workspace-heading"><div><div className="breadcrumb">WORKSPACE <span>/</span> SOCIAL SENTIMENT</div><h1>Market Pulse</h1></div><div className="workspace-meta"><span>{asset.market.toUpperCase()}</span><time dateTime={new Date(AS_OF).toISOString()}>{dayFmt.format(AS_OF)} 2025 · {markTime(AS_OF)} UTC</time></div></div>
  <section className="metrics" aria-label="Sentiment metrics">
   <Metric index="01" title="Sentiment index" Icon={Activity} aside={<Gauge value={end.sentiment}/>} foot={'Latest 5m bucket · '+stance} hint="Synthetic aggregate on a 0–100 scale; 50 is neutral."><strong>{end.sentiment.toFixed(1)}</strong><span className="suffix"> / 100</span></Metric>
   <Metric index="02" title="Sentiment momentum" Icon={ChartNoAxesCombined} aside={<Spark rows={rows} value={end.momentum}/>} foot="EMA 1h − EMA 24h" hint="EMA spans 12 and 288 five-minute buckets."><strong className={end.momentum>=0?'up':'down'}>{signed(end.momentum)}</strong><span className="suffix"> pts</span></Metric>
   <Metric index="03" title="Social volume Z-score" Icon={MessageSquare} aside={<span className={'metric-orb '+(z>=2?'alert':'')}><Zap size={20}/></span>} foot={num.format(curr)+' posts in latest hour'} hint="Compares the latest completed hour with matching UTC windows over the prior seven days."><strong>{signed(z,2)}</strong><span className="suffix"> σ</span></Metric>
   <Metric index="04" title="Bot / spam filtered" Icon={ShieldCheck} aside={<span className="metric-orb"><ShieldCheck size={21}/></span>} foot={num.format(discarded)+' / '+num.format(total)+' posts · '+range} hint="Simulated filtered posts divided by incoming posts in the selected window."><strong>{filtered.toFixed(1)}</strong><span className="suffix"> %</span></Metric>
  </section>
  <section className="desk" aria-label="Sentiment workspace">
   <Timeline asset={asset} range={range} data={report} selected={selected}/>
   <Feed events={report.events} platform={platform} setPlatform={v=>{setPlatform(v);setSelected(null)}} selected={selected} setSelected={setSelected}/>
  </section>
  <Heat themes={report.themes} total={total} range={range}/>
  <footer><div><b>DEMO DATA</b> Prices, social posts and confidence are simulated UI fixtures. No exchange or social API is connected.</div><a href="./research.html">Historical research <ExternalLink size={13}/></a></footer>
  <details className="method"><summary><CircleHelp size={14}/> Metric definitions</summary><p>Index: latest 5-minute bucket on a 0–100 scale. Momentum: difference between EMAs over 12 and 288 buckets. Volume Z-score: latest hour versus the same UTC hour over the previous seven days (sample standard deviation). Filtered ratio: excluded posts divided by incoming posts in the selected window. Topics can overlap, so mention counts do not sum to the total. Confidence badges and author influence are illustrative, not model outputs.</p></details>
 </main></>
}
createRoot(document.getElementById('root')).render(<App/>)
