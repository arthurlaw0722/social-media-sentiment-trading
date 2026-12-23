import type { Symbol,Timeframe } from '../sim/types.ts'
import { RANGE } from '../sim/types.ts'
import type { ResearchView,ResearchFrame,PulseResponse } from '../api/pulseClient.ts'

export type ComparativeMetric={roc_auc:number|null;ic:number|null;log_loss:number;brier_score:number}
export type ResearchForecast={as_of:string;target_decision_at:string;market_window_status:string;upside_probability:number;downside_probability:number;policy_threshold?:number;exit_policy_threshold?:number}
export type StrategySummary={metrics:{total_return_pct:number;annualized_sharpe:number|null;max_drawdown_pct:number;win_rate_pct:number|null;total_trades:number;same_fills_gross_return_pct?:number;cost_drag_pct_points?:number;mean_hold_hours?:number|null};equity_curve:{timestamp:string;equity:number}[]}
export type EmpiricalHorizon={
 split:{oos_start:string;oos_market_end:string;oos_n:number};fold_count:number
 conditional_metrics:Record<'all'|'active'|'silent',{n:number;metrics:Record<string,ComparativeMetric|null>}>
 forecast:ResearchForecast;backtest:Record<'xgboost_full'|'xgboost_baseline_matched_gate'|'buy_hold',StrategySummary>
}
export type EmpiricalStudy={
 asset:Symbol;data_end:string;dataset:{filtered_ratio:number;filtered_count:number;total_raw_posts:number}
 cost_per_side?:number;price_unit:'usd'|'index_base_100';dashboard:ResearchView & {end:ResearchFrame}
 horizons:Record<'1h'|'4h',EmpiricalHorizon>
}
type PublicSnapshot=Omit<EmpiricalStudy,'dashboard'|'price_unit'> & {
 schema_version:'pulse.empirical.v1';data_kind:'huggingface';price_unit:'index_base_100';rows:ResearchFrame[];
 indices:Record<Timeframe,number|null>;non_regular_bands?:{start:number;end:number}[];market_session?:"REGULAR HOURS"|"AFTER-HOURS"|null
}
const isRealAsset=(asset:Symbol)=>asset==='BTC'||asset==='ETH'||asset==='NVDA'||asset==='TSLA'
export {isRealAsset}
const finite=(n:unknown):n is number=>typeof n==='number'&&Number.isFinite(n)
function validateStudy(study:EmpiricalStudy,asset:Symbol):EmpiricalStudy {
 if(study.asset!==asset||!study.dashboard?.end||!study.dashboard.rows.length||
    !finite(study.dataset?.filtered_ratio)||!study.horizons['1h']?.conditional_metrics||!study.horizons['4h']?.conditional_metrics)
   throw new Error('Incomplete empirical archive')
 for(const h of Object.values(study.horizons)){
  if(!finite(h.forecast.upside_probability)||h.forecast.upside_probability<0||h.forecast.upside_probability>1||
     !finite(h.forecast.downside_probability)||Math.abs(h.forecast.upside_probability+h.forecast.downside_probability-1)>1e-7||
     !h.backtest.xgboost_full.equity_curve.length||!finite(h.forecast.exit_policy_threshold)) throw new Error('Invalid research forecast or equity curve')
 }
 return study
}
export function adaptApi(value:PulseResponse,asset:Symbol):EmpiricalStudy {
 if(value.schema_version!=='pulse.quant.v1'||value.data_kind!=='huggingface'||value.validation_method!=='expanding_walk_forward'||!value.dashboard?.end)
   throw new Error('API did not return calibrated real archive')
 const horizons=Object.fromEntries(Object.entries(value.horizons).map(([k,h])=>[k,{
   split:h.split,fold_count:h.walk_forward?.folds.length??0,conditional_metrics:h.conditional_metrics,
   forecast:h.forecast.xgboost,backtest:h.backtest
 }])) as unknown as EmpiricalStudy['horizons']
 return validateStudy({asset:value.asset,data_end:value.data_end,price_unit:'usd',cost_per_side:value.methodology?.total_cost_per_side,
   dataset:value.validation?.dataset as EmpiricalStudy['dataset'],
   dashboard:value.dashboard as EmpiricalStudy['dashboard'],horizons},asset)
}
export function adaptPublic(value:PublicSnapshot,asset:Symbol,range:Timeframe):EmpiricalStudy {
 if(value.schema_version!=='pulse.empirical.v1'||value.data_kind!=='huggingface'||value.price_unit!=='index_base_100')
   throw new Error('Unexpected public archive format')
 const endAt=Date.parse(value.data_end),start=endAt-RANGE[range].hours*3600000
 const rows=value.rows.filter(r=>r.time>start&&r.time<=endAt)
 const end=rows.at(-1)
 if(!end) throw new Error('No archive observations in selected window')
 const dashboard:EmpiricalStudy['dashboard']={start,end,rows,quotes:rows.filter(r=>r.price!==null),
   index:value.indices[range],total:null,discarded:null,flagged:null,active:rows.reduce((sum,r)=>sum+r.posts,0),
   bucketMinutes:60,events:[],themes:[],feed_available:false,per_hour_spam_stats_available:false,
   spam_filter_applied:true,spam_filter_toggle_available:false,
   non_regular_bands:value.non_regular_bands?.map(b=>({start:Math.max(b.start,start),end:Math.min(b.end,endAt)})).filter(b=>b.end>b.start),
   market_session:value.market_session??undefined}
 return validateStudy({asset:value.asset,data_end:value.data_end,price_unit:value.price_unit,cost_per_side:value.cost_per_side,dataset:value.dataset,horizons:value.horizons,dashboard},asset)
}
/** Local/API deployment first; GitHub Pages has no Python runtime and loads
 * anonymous derived archive snapshots. No synthetic fallback for validated BTC/ETH/NVDA/TSLA. */
export async function loadPulse(asset:Symbol,range:Timeframe,signal?:AbortSignal):Promise<EmpiricalStudy> {
 const options:RequestInit={signal,cache:'no-store'}
 if(!isRealAsset(asset)) throw new Error('No empirical study for this asset')
 const configured=import.meta.env.VITE_PULSE_API_BASE as string|undefined
 const publicPages=window.location.hostname.endsWith('.github.io')
 if(configured||!publicPages){
   try{
     const url=new URL('/api/v1/pulse/'+asset,configured||window.location.origin)
     url.searchParams.set('timeframe',range);url.searchParams.set('full_oos','true')
     const response=await fetch(url,options)
     if(!response.ok) throw new Error('Archive API unavailable')
     return adaptApi(await response.json(),asset)
   }catch(e){if(signal?.aborted) throw e}
 }
 const response=await fetch(new URL('./data/pulse_real_'+asset+'.json',document.baseURI),options)
 if(!response.ok) throw new Error('Empirical archive unavailable')
 return adaptPublic(await response.json(),asset,range)
}
