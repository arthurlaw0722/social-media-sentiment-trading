import { ScanLine } from 'lucide-react'
import {Card} from './ui/card.tsx'
import { FORECAST_HOURS, type ForecastBias, type ForecastHorizon, type PriceForecast } from '../../utils/quantMetrics.ts'
import type { Timeframe } from '../sim/types.ts'

const titles:Record<ForecastBias,string> = {bullish:'BULLISH BIAS',bearish:'BEARISH BIAS',neutral:'NEUTRAL / NO EDGE'}
const percent=(x:number)=>(x*100).toFixed(1)+'%'
const signed=(x:number|null,places=1)=>x===null?'Not observed':(x>0?'+':'')+x.toFixed(places)
const clock=new Intl.DateTimeFormat('en-GB',{timeZone:'UTC',day:'2-digit',month:'short',hour:'2-digit',minute:'2-digit',hourCycle:'h23'})
const directs=(x:number|null)=>x===null||x===0?'flat':x>0?'up':'down'

export function SignalForecast({forecast,horizon,window,target,regularQuote,spamEnabled,onHorizon,empirical=false,unavailable=false,unavailableReason,entryThreshold,exitThreshold}:{
  forecast:Pick<PriceForecast,"upsideProbability"|"downsideProbability"|"bias"|"sentiment"|"momentum"|"volume"|"volumeMultiplier">,horizon:ForecastHorizon,window:Timeframe,target:number,regularQuote:boolean,spamEnabled:boolean,
  onHorizon:(value:ForecastHorizon)=>void,empirical?:boolean,unavailable?:boolean,unavailableReason?:string,entryThreshold?:number,exitThreshold?:number,
}) {
 const {upsideProbability,downsideProbability,bias,sentiment,momentum,volume,volumeMultiplier}=forecast
 const upside=unavailable?"—":percent(upsideProbability),downside=unavailable?"—":percent(downsideProbability)
 const delta=sentiment===null?null:sentiment-50
 return <Card role="region" aria-labelledby="signal-forecast-heading" className="panel signal-forecast">
  <div className="signal-head">
   <h2 id="signal-forecast-heading" className="kicker"><ScanLine size={15}/> SIGNAL FORECAST</h2>
   <span className={'signal-bias signal-'+bias}>{unavailable?"NOT AVAILABLE":titles[bias]}</span>
  </div>
  <div className="signal-split" role="status" aria-label={`${upside} upside, ${downside} downside`}>
   <div className="signal-split-copy">
    <span className="up"><b data-probability="up">{upside}</b> Upside</span>
    <span className="down"><b data-probability="down">{downside}</b> Downside</span>
   </div>
   <div className="signal-meter" aria-hidden="true">{!unavailable&&<><i style={{width:upside}}/><i style={{width:downside}}/></>}</div>
  </div>
  <div className="signal-control">
   <div className="segmented" role="group" aria-label="Forecast horizon">
    {(Object.keys(FORECAST_HOURS) as ForecastHorizon[]).map(h=><button type="button" key={h} aria-pressed={h===horizon} onClick={()=>onHorizon(h)}>t+{h}</button>)}
   </div>
  </div>
  <div className="signal-drivers" aria-label="Forecast drivers">
   <span className="signal-driver" data-direction={directs(delta)} title="Deviation from neutral sentiment; shown in index points.">
    Sentiment <b>{delta===null?signed(delta):signed(delta)+' pts'}</b>
   </span>
   <span className="signal-driver" data-direction={directs(momentum)} title="Fast 1h EMA minus slow 24h EMA.">
    Momentum <b>{momentum===null?signed(momentum):signed(momentum)+' pts'}</b>
   </span>
   <span className="signal-driver" title={empirical?"Observed archive social volume Z-score":"Multiplier applied to directional score. Values below one dampen conviction."}>
    Volume Z <b>{volume===null?signed(volume):signed(volume,2)+'σ'}</b> {!empirical&&<small>×{volumeMultiplier.toFixed(2)}</small>}
   </span>
  </div>
  <div className="signal-meta">
   <span>{unavailable?(unavailableReason??"Archive not loaded"):empirical?"Calibrated XGBoost · frozen archive":`Uncalibrated simulation · ${window} inputs${!spamEnabled?" · spam filter off":""}`}</span>
   {empirical&&entryThreshold!=null&&exitThreshold!=null&&<span>Q90 {percent(entryThreshold)} / Q75 {percent(exitThreshold)}</span>}
   {!unavailable&&<time dateTime={new Date(target).toISOString()}>Target {clock.format(target)} UTC</time>}
   {!regularQuote&&<span className="signal-session-note">Outside regular session</span>}
  </div>
 </Card>
}
