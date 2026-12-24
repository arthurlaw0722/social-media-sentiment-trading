import {RANGE,type Symbol,type Timeframe} from '../sim/types.ts'
import type {ResearchFrame} from '../api/pulseClient.ts'

type Status='live_streaming'|'live_degraded'|'live_stale'
type Row={time:number;price_index:number|null;sentiment_index:number|null;sentiment_momentum:number|null;volume_zscore:number|null;post_count:number;coverage_observed:boolean}
export type Catalyst={time:number;tag:string;sentiment_index:number;count:number}
type Metrics={data_end:string;price_index_base_at:number|null;sentiment_index:number|null;sentiment_momentum:number|null;volume_zscore:number|null;filtered_ratio:number|null;upside_probability_1h:null;upside_probability_4h:null;rows:Row[];catalysts:Catalyst[];non_regular_bands:[number,number][]}
export type PublicTelemetry={schema_version:'pulse.telemetry.v1';asset:Symbol;generated_at:string;poll_interval_seconds:number;pipeline_status:Status;visibility:'status_only'|'derived';metrics:Metrics|null}

const exact=(value:unknown,keys:string[])=>!!value&&typeof value==='object'&&Object.keys(value).length===keys.length&&keys.every(k=>Object.hasOwn(value,k))
const numberOrNull=(value:unknown)=>value===null||(typeof value==='number'&&Number.isFinite(value))
const tags=new Set(['Liquidations','WhaleAlert','Regulation','ETF','FUD','HODL','Breakout','Staking','Layer2','DEX','NetworkLoad','RiskOn','EarningsBeat','Guidance','ShortSqueeze','FOMC','AnalystUpgrade','OptionsFlow','Deliveries','Margins','DataCenter','Unclassified'])
export function isPublicTelemetry(value:unknown,asset:Symbol):value is PublicTelemetry{
 if(!exact(value,['schema_version','asset','generated_at','poll_interval_seconds','pipeline_status','visibility','metrics']))return false
 const v=value as PublicTelemetry
 if(v.schema_version!=='pulse.telemetry.v1'||v.asset!==asset||!Number.isFinite(Date.parse(v.generated_at))||
    !Number.isFinite(v.poll_interval_seconds)||v.poll_interval_seconds<300||
    !['live_streaming','live_degraded','live_stale'].includes(v.pipeline_status))return false
 if(v.visibility==='status_only')return v.metrics===null
 if(v.visibility!=='derived'||!exact(v.metrics,['data_end','price_index_base_at','sentiment_index','sentiment_momentum','volume_zscore','filtered_ratio','upside_probability_1h','upside_probability_4h','rows','catalysts','non_regular_bands']))return false
 const m=v.metrics!
 if(!Number.isFinite(Date.parse(m.data_end))||Date.parse(m.data_end)>Date.parse(v.generated_at)||m.upside_probability_1h!==null||m.upside_probability_4h!==null||
    ![m.price_index_base_at,m.sentiment_index,m.sentiment_momentum,m.volume_zscore,m.filtered_ratio].every(numberOrNull)||
    !Array.isArray(m.rows)||m.rows.length!==168||m.rows.at(-1)?.time!==Date.parse(m.data_end)||
    !Array.isArray(m.catalysts)||!Array.isArray(m.non_regular_bands))return false
 if(!m.rows.every((r,i)=>exact(r,['time','price_index','sentiment_index','sentiment_momentum','volume_zscore','post_count','coverage_observed'])&&Number.isFinite(r.time)&&
     (!i||r.time-m.rows[i-1].time===3600000)&&[r.price_index,r.sentiment_index,r.sentiment_momentum,r.volume_zscore].every(numberOrNull)&&Number.isInteger(r.post_count)&&r.post_count>=0&&typeof r.coverage_observed==='boolean'))return false
 const times=new Set(m.rows.map(r=>r.time))
 return m.catalysts.every(c=>exact(c,['time','tag','sentiment_index','count'])&&times.has(c.time)&&tags.has(c.tag)&&Number.isFinite(c.sentiment_index)&&c.sentiment_index>=0&&c.sentiment_index<=100&&Number.isInteger(c.count)&&c.count>=3)&&
     m.non_regular_bands.every(b=>Array.isArray(b)&&b.length===2&&b.every(Number.isFinite)&&b[1]>b[0])
}
export function telemetryStatus(v:PublicTelemetry,now=Date.now()){
 const age=now-Date.parse(v.generated_at)
 return age< -60000||age>Math.max(4500000,v.poll_interval_seconds*2500)?'live_stale':v.pipeline_status
}
export async function loadPublicTelemetry(asset:Symbol,signal?:AbortSignal):Promise<PublicTelemetry|null>{
 const response=await fetch(new URL('./data/pulse_telemetry_'+asset+'.json',document.baseURI),{signal,cache:'no-store'})
 if(response.status===404)return null
 if(!response.ok)throw Error('Telemetry unavailable')
 const data:unknown=await response.json()
 if(!isPublicTelemetry(data,asset)||Date.parse(data.generated_at)>Date.now()+60000)throw Error('Invalid telemetry')
 return data
}
export function telemetryWindow(v:PublicTelemetry,range:Timeframe){
 const m=v.metrics
 if(!m)return null
 const endAt=Date.parse(m.data_end),start=endAt-RANGE[range].hours*3600000
 const rows:ResearchFrame[]=m.rows.filter(r=>r.time>start&&r.time<=endAt).map(r=>({
  time:r.time,price:r.price_index,priceTime:r.price_index===null?null:r.time,posts:r.post_count,
  seen:null,excluded:null,flagged:null,scoreSum:null,sentiment:r.sentiment_index,momentum:r.sentiment_momentum,
  hourSentiment:r.sentiment_index,hourVolume:r.post_count,z:r.volume_zscore
 }))
 const end=rows.at(-1)!
 const scored=rows.filter(r=>r.sentiment!==null&&r.posts>0)
 const n=scored.reduce((sum,r)=>sum+r.posts,0)
 const catalysts=m.catalysts.filter(c=>c.time>start&&c.time<=endAt).sort((a,b)=>b.time-a.time)
 const counts=new Map<string,number>()
 for(const c of catalysts)counts.set(c.tag,(counts.get(c.tag)??0)+c.count)
 return {start,end,rows,quotes:rows.filter(r=>r.price!==null),index:n?scored.reduce((sum,r)=>sum+(r.sentiment??0)*r.posts,0)/n:null,
  total:null,discarded:null,flagged:null,active:rows.reduce((sum,r)=>sum+r.posts,0),bucketMinutes:60,events:[],
  themes:[...counts].map(([tag,count])=>({tag,count})).sort((a,b)=>b.count-a.count),catalysts,
  non_regular_bands:m.non_regular_bands.map(([s,e])=>({start:Math.max(s,start),end:Math.min(e,endAt)})).filter(b=>b.end>b.start)}
}
