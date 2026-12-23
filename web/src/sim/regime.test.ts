import {test} from 'node:test'
import assert from 'node:assert/strict'
import { pulseWire } from '../../mocks/pulseData.ts'
import { ASSETS, type Symbol } from './types.ts'
import { makeSimulation } from './scenario.ts'
import { computeFeatures,makeView } from './features.ts'
import { equitySession,hasPriceAtClose,marketSession,nonRegularBands,POLARITY } from './regime.ts'

const iso=(date:string)=>Date.parse(date)
const cryptoTags=['WhaleAlert','FUD','Liquidations','ETF','HODL','Regulation']
const equityTags=['EarningsBeat','Guidance','ShortSqueeze','FOMC','AnalystUpgrade','OptionsFlow']
test('Each asset has a unique, balanced wire with valid domain tags and score-consistent polarity',()=>{
 const allPosts=new Set<string>()
 for(const key of ["BTC","ETH","SOL","NVDA","TSLA"] as Symbol[]){
  const asset=ASSETS[key],wire=pulseWire(key)
  assert.equal(wire.length,18)
  const required=asset.market==='Crypto'?cryptoTags:equityTags
  for(const tag of required) assert.ok(wire.some(p=>p.catalyst_tag===tag) && (asset.tags as readonly string[]).includes(tag))
  for(const p of wire){
   assert.ok((asset.tags as readonly string[]).includes(p.catalyst_tag))
   assert.ok(p.confidence>=0&&p.confidence<=100)
   assert.ok(!allPosts.has(p.text));allPosts.add(p.text)
  }
  for(const polarity of Object.keys(POLARITY)) assert.equal(wire.filter(p=>p.sentiment_polarity===polarity).length,6)
  const sim=makeSimulation(key),view=makeView(sim,computeFeatures(sim,true),'24H',true)
  assert.equal(view.events.length,16)
  for(const e of view.events) assert.equal(e.sentiment_polarity,e.score>60?'bullish':e.score<40?'bearish':'neutral')
  assert.deepEqual(new Set(view.themes.map(t=>t.tag)),new Set(asset.tags))
 }
})
test('Regular-session rules use Eastern Time, including the open/close boundary and daylight saving',()=>{
 const open=iso('2025-02-14T14:30:00Z'), close=iso('2025-02-14T21:00:00Z')
 assert.equal(equitySession(open-1),'PRE-MARKET')
 assert.equal(equitySession(open),'REGULAR HOURS')
 assert.equal(equitySession(close),'AFTER-HOURS')
 assert.equal(hasPriceAtClose('US Equities',open),false)
 assert.equal(hasPriceAtClose('US Equities',close),true)
 assert.equal(hasPriceAtClose('US Equities',close+300_000),false)
 assert.equal(equitySession(iso('2025-07-10T13:30:00Z')),'REGULAR HOURS')
 assert.equal(equitySession(iso('2025-07-12T13:30:00Z')),'MARKET CLOSED')
 assert.equal(marketSession('Crypto',close),'24/7 LIVE')
})
test('Equity shading joins overnight/weekend gaps and clips both edges; never shades crypto',()=>{
 const start=iso('2025-02-14T01:17:00Z'), end=iso('2025-02-17T15:30:00Z')
 assert.deepEqual(nonRegularBands('US Equities',start,end),[
  {start,end:iso('2025-02-14T14:30:00Z')},
  {start:iso('2025-02-14T21:00:00Z'),end:iso('2025-02-17T14:30:00Z')},
 ])
 assert.deepEqual(nonRegularBands('Crypto',start,end),[])
 assert.deepEqual(nonRegularBands('US Equities',start,start+120_000),[{start,end:start+120_000}])
})
