import {test} from 'node:test'
import assert from 'node:assert/strict'
import {computePriceForecast,forecastBias,type ForecastKPIs} from './quantMetrics.ts'
import {ASSETS,type Symbol} from '../src/sim/types.ts'
import {makeSimulation} from '../src/sim/scenario.ts'
import {computeFeatures,makeView} from '../src/sim/features.ts'

const benchmark:ForecastKPIs={sentiment_index:59,sentiment_momentum:4,volume_zscore:1.1}
const tf={window:'24H',horizon:'1H'} as const
const score=(kpis:ForecastKPIs=benchmark)=>computePriceForecast(kpis,tf,true)
test('bias thresholds are inclusive at 58% in either direction',()=>{
 for (const p of [.421,.43,.50,.57,.579]) assert.equal(forecastBias(p),'neutral')
 assert.equal(forecastBias(.42),'bearish')
 assert.equal(forecastBias(.58),'bullish')
})
test('probabilities are bounded complements; reversing sentiment and momentum reverses bias',()=>{
 const high=score({sentiment_index:100,sentiment_momentum:50,volume_zscore:100})
 const low=score({sentiment_index:0,sentiment_momentum:-50,volume_zscore:100})
 assert.ok(high.upsideProbability>=.84&&high.upsideProbability<=.85)
 assert.ok(low.upsideProbability>=.15&&low.upsideProbability<=.16)
 assert.equal(high.downsideProbability,low.upsideProbability)
 const a=score(),b=score({...benchmark,sentiment_index:41,sentiment_momentum:-4})
 assert.equal(a.upsideProbability,b.downsideProbability)
 assert.equal(a.upsideProbability+a.downsideProbability,1)
 assert.equal(score({sentiment_index:50,sentiment_momentum:0,volume_zscore:9}).upsideProbability,.50)
})
test('positive volume anomalies strengthen a signed score; quieter periods pull toward 50%',()=>{
 const high=score({...benchmark,volume_zscore:4}).upsideProbability
 const low=score({...benchmark,volume_zscore:-3}).upsideProbability
 assert.ok(high>low&&low>.50)
 const short={sentiment_index:40,sentiment_momentum:-3,volume_zscore:0}
 assert.ok(score({...short,volume_zscore:4}).upsideProbability<score({...short,volume_zscore:-3}).upsideProbability)
})
test('timeframe, horizon and spam setting each affect results',()=>{
 const original=score().upsideProbability
 assert.notEqual(computePriceForecast(benchmark,{window:'1H',horizon:'1H'},true).upsideProbability,original)
 assert.notEqual(computePriceForecast(benchmark,{window:'24H',horizon:'4H'},true).upsideProbability,original)
 const unfiltered=computePriceForecast(benchmark,tf,false)
 assert.ok(unfiltered.upsideProbability<original&&unfiltered.upsideProbability>.50)
})
test('unobserved and invalid inputs never turn into a confident forecast',()=>{
 const f=score({sentiment_index:null,sentiment_momentum:Infinity,volume_zscore:NaN})
 assert.equal(f.upsideProbability,.5)
 assert.equal(f.bias,'neutral')
 assert.equal(f.volume,null)
 assert.ok(score({...benchmark,volume_zscore:null}).upsideProbability<score().upsideProbability)
})
test('existing asset and spam pipeline drives the model rather than fixed probabilities',()=>{
 const all=new Set<number>()
 for(const key of ["BTC","ETH","SOL","NVDA","TSLA"] as Symbol[]){
  const sim=makeSimulation(key),prices=[]
  for(const filter of [true,false]){
   const features=computeFeatures(sim,filter)
   const view=makeView(sim,features,'24H',filter)
   const f=computePriceForecast({sentiment_index:view.index,sentiment_momentum:view.end.momentum,volume_zscore:view.end.z},tf,filter)
   assert.ok(f.upsideProbability>=.15&&f.upsideProbability<=.85)
   assert.equal(f.bias,forecastBias(f.upsideProbability))
   assert.equal(f.sentiment,view.index)
   prices.push(f.upsideProbability)
  }
  assert.notEqual(prices[0],prices[1])
  all.add(prices[0])
 }
 assert.ok(all.size>=4)
})
