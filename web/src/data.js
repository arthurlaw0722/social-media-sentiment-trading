export const ASSETS = {
  BTC: {name:'Bitcoin', market:'Crypto', base:96780, seed:31, mark:'₿'},
  ETH: {name:'Ethereum', market:'Crypto', base:2680, seed:73, mark:'Ξ'},
  NVDA:{name:'NVIDIA', market:'US Equities', base:135.4, seed:119, mark:'N'},
  TSLA:{name:'Tesla', market:'US Equities', base:354.2, seed:209, mark:'T'},
}
export const RANGES = {'1H':12,'4H':48,'24H':288,'7D':2016}
export const STEP=300000
const DAY=288
export const AS_OF=Date.UTC(2025,1,14,20,30)
const clamp=(n,a,b)=>Math.min(b,Math.max(a,n))
const TAGS={
  BTC:['ETF','Breakout','WhaleAlert','FUD','Liquidations','Regulation','HODL','RiskOn'],
  ETH:['Layer2','GasFees','Staking','Breakout','ETF','WhaleAlert','FUD','Upgrade'],
  NVDA:['Earnings','AIChips','Guidance','Breakout','Margins','DataCenter','Valuation','Options'],
  TSLA:['Deliveries','Margins','Options','FUD','Breakout','Demand','Guidance','EV'],
}
const THEMES=['FlowWatch','MarketDesk','OrderBook','MacroTape','VolumeLab','SignalDesk','OpenInterest','ChartDesk']
const SCRIPTS=[
  'The first burst of chatter has cooled. Watching whether follow-through volume holds after the reaction.',
  'Unusual volume around this level. Price has moved, but the bigger question is whether discussion stays elevated.',
  'Lots of duplicate takes in this wave. Looking for independent confirmation before reading it as broad conviction.',
  'The discussion is turning more constructive, although there are still competing views on what drove the move.',
  'The latest move pulled in a fresh wave of interest. Watching how quickly the discussion dies down.',
  'Seeing more disagreement around this level than earlier in the session.',
  'Most of the discussion is focused on one catalyst. The reaction looks stronger than the breadth so far.',
  'Early reactions are mixed. Looking at price and volume together before drawing a conclusion.',
]
const sum=(rows,k)=>rows.reduce((a,r)=>a+r[k],0)
function seed(s){return ()=>{s=(Math.imul(s,1664525)+1013904223)>>>0;return s/4294967296}}
export function fixture(symbol) {
 const a=ASSETS[symbol], tags=TAGS[symbol], random=seed(a.seed);
 const events=[5,9,17,27,39,58,85,116,160,211,270,356,487,655,863,1132,1544,1960].map((lag,i)=>({
   time:AS_OF-lag*STEP, tag:tags[(i+a.seed)%tags.length],
   platform:i%3===1?'Reddit':'X', author:THEMES[i%THEMES.length], text:SCRIPTS[(i+a.seed)%SCRIPTS.length],
   influence:i%4===0?'High':'Elevated', confidence:72+(i*7+a.seed)%24,
   sign:(i+a.seed)%5===0?-1:1, id: symbol+'-'+i
 }))
 const rows=[];let fast=50,slow=50
 // The entire tape is illustrative; social activity and quotes are deterministic fixtures.
 for(let j=12*DAY;j>=0;j--){
   const time=AS_OF-j*STEP, d=new Date(time), m=d.getUTCHours()*60+d.getUTCMinutes()
   const open=a.market==='Crypto'||(d.getUTCDay()>=1&&d.getUTCDay()<=5&&m>=875&&m<=1260)
   const stage=events.reduce((acc,e)=>acc+(time>=e.time&&time-e.time<18*STEP?e.sign*Math.exp(-(time-e.time)/(6*STEP)):0),0)
   const price=open?Math.round(100*a.base*(1+0.031*Math.sin(j/116+a.seed)+0.019*Math.cos(j/49+a.seed)+0.0016*(random()-.5)-j*.000009))/100:null
   const sentiment=clamp(54+14*Math.sin(j/45+a.seed)+10*Math.cos(j/11+a.seed)+8*stage+6*(random()-.5),3,97)
   const dayFactor=1+0.25*Math.sin(Math.floor(time/86400000)*1.71+a.seed);
   const posts=Math.max(1,Math.round(dayFactor*(18+a.seed%16)*(0.77+0.26*Math.sin(m/229)+0.29*random())+(j<11?14:0)+8*Math.abs(stage)))
   const excluded=Math.round(posts*(0.04+0.19*random()+0.025*Math.abs(stage)))
   fast+=(sentiment-fast)*2/13; slow+=(sentiment-slow)*2/289
   const themes=tags.map((_,k)=>Math.max(0,Math.round((posts-excluded)*(0.04+0.08*random()+0.09*Math.max(0,Math.sin(k+j/103+a.seed))))))
   const row={time,price,sentiment,posts,excluded,momentum:fast-slow,themes};rows.push(row)
 }
 const rowsByTime=new Map(rows.map(r=>[r.time,r]));
 return {rows,events:events.map(e=>({...e,...{sentiment:rowsByTime.get(e.time).sentiment}})),tags};
}
export function view(data,range) {
 const n=RANGES[range], end=data.rows.at(-1), start=end.time-n*STEP
 const rows=data.rows.slice(-n), quotes=rows.filter(r=>r.price!==null);
 const step=Math.max(1,Math.floor(n/112))
 const plotted=rows.filter((r,i)=>i%step===0||i===rows.length-1);
 let baseline=[];
 for(let day=1;day<=7;day++){
   const cut=data.rows.length-DAY*day
   baseline.push(sum(data.rows.slice(cut-12,cut),'posts'))
 }
 const avg=baseline.reduce((a,b)=>a+b,0)/baseline.length;
 const sd=Math.sqrt(baseline.reduce((a,b)=>a+(b-avg)**2,0)/(baseline.length-1))
 const curr=sum(data.rows.slice(-12),'posts'), z=sd?(curr-avg)/sd:null;
 const total=sum(rows,'posts'), discarded=sum(rows,'excluded');
 return {start,end,rows,plotted,quotes,total,discarded,z,curr,avg,
  events:data.events.filter(e=>e.time>start),
  themes:data.tags.map((tag,i)=>({tag,count:rows.reduce((acc,r)=>acc+r.themes[i],0)})).sort((a,b)=>b.count-a.count)
 }
}
