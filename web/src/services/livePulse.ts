import {RANGE,type Symbol,type Timeframe} from '../sim/types.ts'
import {decryptLiveEnvelope} from "./cloudLive.ts"
import type {ResearchFrame} from '../api/pulseClient.ts'

export type LiveHeadline={
 provider:'cryptopanic'|'finnhub'|'finnhub_crypto'|'coindesk_rss'|'cointelegraph_rss';source:string;title:string;url:string|null;published_at:string;seen_at:string
 sentiment_index:number;catalyst:string;positive_votes:number|null;negative_votes:number|null;signal_eligible:boolean
}
type Source={status:string;last_success:string|null;latency?:string|null;cadence_seconds?:number|null;partial:number;contributors?:string[]}
export type LiveSnapshot={
 schema_version:'pulse.live.v2';asset:Symbol;market_regime:'CRYPTO'|'US_EQUITIES'
 forecast_status:'live_streaming'|'live_degraded'|'live_stale';generated_at:string;data_end:string;price_forecast:null;forecast_note:string;poll_interval_seconds?:number
 market_quote:{price:number;observed_at:string;source:string;unit:'USD'|'USDT'}|null
 sources:{news:Source;market:Source;fear_greed:Source|null}
 fear_greed:{value:number;classification:string;as_of:string;source:'Alternative.me';scope:string;url:string}|null
 features:{sentiment_index:number|null;sentiment_momentum:number|null;volume_zscore:number|null;covered_hours_7d:number}
 non_regular_bands:{start:number;end:number}[];market_session:"REGULAR HOURS"|"AFTER-HOURS"|null
 rows:(ResearchFrame&{coverage_observed:boolean})[];headlines:LiveHeadline[]
 stats:{clean_posts:number;signal_posts:number;raw_seen:number;filtered_or_duplicate:number}
}

export function isLiveSnapshot(value:unknown,asset:Symbol):value is LiveSnapshot {
 if(!value||typeof value!=='object')return false
 const v=value as LiveSnapshot
 return v.schema_version==='pulse.live.v2'&&v.asset===asset&&v.price_forecast===null&&
  ['live_streaming','live_degraded','live_stale'].includes(v.forecast_status)&&
  Number.isFinite(Date.parse(v.generated_at))&&Number.isFinite(Date.parse(v.data_end))&&
  v.rows?.length===168&&Array.isArray(v.headlines)&&!!v.sources?.news&&!!v.sources?.market
}
export const isHostedPages=()=>window.location.hostname.endsWith('.github.io')
export async function loadLivePulse(asset:Symbol,signal?:AbortSignal,key?:CryptoKey|null):Promise<LiveSnapshot|null>{
 const cloud=isHostedPages()
 if(cloud){
  if(!key)return null
  const url=new URL('./data/pulse_live_'+asset+'.json',document.baseURI)
  const response=await fetch(url,{signal,cache:'no-store'})
  if(response.status===404)throw new Error('Cloud snapshots are not yet deployed')
  if(!response.ok)throw new Error('Cloud snapshot unavailable')
  const data=await decryptLiveEnvelope(await response.json(),asset,key)
  if(!isLiveSnapshot(data,asset))throw new Error('Invalid decrypted snapshot')
  const age=Date.now()-Date.parse(data.generated_at)
  if(age < -60000)throw new Error('Invalid future snapshot')
  if(age>Math.max(4500000,(data.poll_interval_seconds??1800)*2500))data.forecast_status='live_stale'
  return data
 }
 if(!['localhost','127.0.0.1','::1','[::1]'].includes(window.location.hostname))return null
 const configured=import.meta.env.VITE_PULSE_API_BASE as string|undefined
 const url=new URL('/api/v1/live/'+asset,configured||window.location.origin)
 const response=await fetch(url,{signal,cache:'no-store'})
 if(response.status===404)return null
 if(!response.ok)throw new Error('Live snapshot unavailable')
 const data:unknown=await response.json()
 if(!isLiveSnapshot(data,asset))throw new Error('Invalid live snapshot')
 return data
}
export function liveWindow(v:LiveSnapshot,range:Timeframe){
 const endAt=Date.parse(v.data_end),start=endAt-RANGE[range].hours*3600000,rows=v.rows.filter(r=>r.time>start&&r.time<=endAt)
 const end=rows.at(-1)!
 const headlines=v.headlines.filter(h=>Date.parse(h.seen_at)>start)
 const n=rows.reduce((sum,r)=>sum+r.posts,0)
 const scored=rows.filter(r=>r.sentiment!==null&&r.posts>0)
 const scoreN=scored.reduce((sum,r)=>sum+r.posts,0)
 const counts=new Map<string,number>()
 for(const h of headlines)counts.set(h.catalyst,(counts.get(h.catalyst)??0)+1)
 const themes=[...counts].map(([tag,count])=>({tag,count})).sort((a,b)=>b.count-a.count)
 return {start,end,rows,quotes:rows.filter(r=>r.price!==null),index:scoreN?scored.reduce((sum,r)=>sum+(r.sentiment??0)*r.posts,0)/scoreN:null,total:null,discarded:null,flagged:null,active:n,bucketMinutes:60,events:[],themes,headlines,non_regular_bands:v.non_regular_bands.map(b=>({start:Math.max(b.start,start),end:Math.min(b.end,endAt)})).filter(b=>b.end>b.start),market_session:v.market_session??undefined}
}
