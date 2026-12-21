import type { Timeframe } from '../src/sim/types.ts'

export const FORECAST_HOURS = { '1H':1, '4H':4 } as const
export type ForecastHorizon = keyof typeof FORECAST_HOURS
export type ForecastBias = 'bullish' | 'bearish' | 'neutral'

export interface ForecastKPIs {
  sentiment_index:number|null
  sentiment_momentum:number|null
  volume_zscore:number|null
}
export interface ForecastTimeframe {
  window:Timeframe
  horizon:ForecastHorizon
}

const horizonWeights:Record<ForecastHorizon,{sentiment:number,momentum:number}> = {
  '1H':{sentiment:.72,momentum:1.08},
  '4H':{sentiment:1.15,momentum:.48},
}
const windowWeight:Record<Timeframe,number> = {'1H':.90,'4H':1,'24H':.95,'7D':.84}
const normalized=(n:number|null)=>n!==null&&Number.isFinite(n)?n:null
const clamp=(n:number,min:number,max:number)=>Math.min(max,Math.max(min,n))
const pctTenths=(p:number)=>Math.round(1000*p)

export function forecastBias(upside:number):ForecastBias {
  return upside>=.58?'bullish':upside<=.42?'bearish':'neutral'
}

/** A bounded logistic score, not a fitted or calibrated probability model. */
export function computePriceForecast(kpis:ForecastKPIs,timeframe:ForecastTimeframe,spamFilterEnabled:boolean) {
  const sentiment=normalized(kpis.sentiment_index)
  const momentum=normalized(kpis.sentiment_momentum)
  const volume=normalized(kpis.volume_zscore)
  const weights=horizonWeights[timeframe.horizon]
  // Sentiment level and momentum independently contribute to the signed logit.
  const levelTerm=sentiment===null?0:clamp((sentiment-50)/18,-2.8,2.8)*weights.sentiment
  const momentumTerm=momentum===null?0:clamp(momentum/8,-2.8,2.8)*weights.momentum
  // Volume changes magnitude, never direction. Unobserved volume is conservative.
  const volumeMultiplier=volume===null?.50:clamp(.65+.20*volume,.25,1.45)
  const qualityMultiplier=spamFilterEnabled?1:.78
  const coverageMultiplier=sentiment!==null&&momentum!==null?1:.60
  const logit=(levelTerm+momentumTerm)*volumeMultiplier*windowWeight[timeframe.window]*qualityMultiplier*coverageMultiplier
  // Quantize once to the displayed precision; classify and derive the complement from that same value.
  const p=pctTenths(.15+.70/(1+Math.exp(-logit)))
  const upsideProbability=p/1000,downsideProbability=(1000-p)/1000
  return {
    upsideProbability,downsideProbability,bias:forecastBias(upsideProbability),
    sentiment,momentum,volume,volumeMultiplier,qualityMultiplier,levelTerm,momentumTerm,logit,
  }
}
export type PriceForecast = ReturnType<typeof computePriceForecast>
