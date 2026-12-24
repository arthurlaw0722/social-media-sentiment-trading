import {test} from 'node:test'
import assert from 'node:assert/strict'
import {isPublicTelemetry,telemetryStatus,telemetryWindow,type PublicTelemetry} from './publicTelemetry.ts'
const end=Date.UTC(2026,11,24,9)
const base:PublicTelemetry={schema_version:'pulse.telemetry.v1',asset:'BTC',generated_at:new Date(end+60000).toISOString(),poll_interval_seconds:1800,pipeline_status:'live_streaming',visibility:'status_only',metrics:null}
test('heartbeat never masquerades as live market data',()=>{
 assert.ok(isPublicTelemetry(base,'BTC'))
 assert.equal(telemetryWindow(base,'24H'),null)
 assert.equal(telemetryStatus(base,end+60000),'live_streaming')
 assert.equal(telemetryStatus(base,end+4600000),'live_stale')
 assert.equal(isPublicTelemetry({...base,headlines:['private']},'BTC'),false)
 assert.equal(isPublicTelemetry({...base,visibility:'derived'},'BTC'),false)
 assert.equal(isPublicTelemetry(base,'ETH'),false)
})
test('derived view has base-100 price, range filtering and only aggregate catalysts',()=>{
 const v:PublicTelemetry={...base,schema_version:'pulse.telemetry.open.v1',visibility:'derived',provenance:{news_source:'GDELT DOC',news_status:'ok',news_as_of:new Date(end).toISOString(),model:'CryptoBERT',sample_sentiment_index:61,sample_count:3,price_source:'Alternative.me',price_status:'sampled',latest_price_index:101,latest_price_observed_at:new Date(end).toISOString(),price_anchor_at:new Date(end-167*3600000).toISOString(),fear_greed:null,fear_greed_as_of:null},metrics:{
 data_end:new Date(end).toISOString(),price_index_base_at:end-167*3600000,sentiment_index:61,sentiment_momentum:2,volume_zscore:1.8,filtered_ratio:.4,upside_probability_1h:null,upside_probability_4h:null,
 rows:Array.from({length:168},(_,i)=>({time:end-(167-i)*3600000,price_index:100+i*.01,sentiment_index:61,sentiment_momentum:2,volume_zscore:1.8,post_count:3,coverage_observed:true})),
 catalysts:[{time:end-2*3600000,tag:'ETF',sentiment_index:63,count:3}],non_regular_bands:[]
 }}
 assert.ok(isPublicTelemetry(v,'BTC'))
 const view=telemetryWindow(v,'4H')!
 assert.equal(view.rows.length,4)
 assert.equal(view.index,61)
 assert.equal(view.catalysts.length,1)
 assert.equal(telemetryWindow(v,'1H')!.catalysts.length,0)
 assert.equal(isPublicTelemetry({...v,metrics:{...v.metrics!,upside_probability_1h:.7}},'BTC'),false)
 assert.equal(isPublicTelemetry({...v,metrics:{...v.metrics!,catalysts:[{time:end,tag:'ETF',sentiment_index:63,count:1}]}},'BTC'),false)
})
