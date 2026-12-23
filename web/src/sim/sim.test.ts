import {test} from 'node:test'
import assert from 'node:assert/strict'
import {ASSETS,AS_OF,DAY,HOUR,STEP,type Symbol,type Post} from './types.ts'
import {makeSimulation} from './scenario.ts'
import {computeFeatures,ema,isSpam,makeView,matchingEvents,volumeZ,type Frame} from './features.ts'
import {pearson,runResearch} from './research.ts'
const near=(x:number|null,target:number)=>{assert.ok(x!==null && Math.abs(x-target)<1e-9,`${x} != ${target}`)}

test('EMA uses exponential recurrence and rescales its decay to the sampling interval',()=>{
 const x=ema([50,70,50],3)
 assert.deepEqual(x,[50,60,55])
 assert.deepEqual(ema([50,70,50],3,2),[50,65,53.75])
 assert.deepEqual(ema([50,null,70],3),[50,null,65])
})
test('Z-score uses sample SD; zero variance has no defined score',()=>{
 near(volumeZ(16,[8,10,12]),3)
 assert.equal(volumeZ(11,[10,10,10]),null)
})
test('Spam rule independently flags cashtag stuffing and low credibility',()=>{
 const clean:Post={platform:'X',tag:'ETF',score:45,credibility:.85,cashtags:['BTC','ETH','SOL']}
 assert.equal(isSpam(clean),false)
 assert.equal(isSpam({...clean,cashtags:['BTC','ETH','SOL','TSLA']}),true)
 assert.equal(isSpam({...clean,credibility:.34}),true)
 assert.equal(isSpam({...clean,credibility:.35}),false)
})
test('Feature baseline uses the preceding seven matched UTC hours, excluding the current one',()=>{
 const sim=makeSimulation('BTC'),f=computeFeatures(sim,true).frames
 const i=f.length-1
 const volumeAt=(idx:number)=>f.slice(idx-11,idx+1).reduce((n,r)=>n+r.posts,0)
 near(f[i].z,volumeZ(volumeAt(i),Array.from({length:7},(_,n)=>volumeAt(i-(n+1)*DAY/STEP)))!)
 assert.ok(f[i].z!==computeFeatures(sim,false).frames.at(-1)!.z)
})
for(const symbol of ["BTC","ETH","SOL","NVDA","TSLA"] as Symbol[]) test(symbol+' seeded replay, selection and spam recalculation',()=>{
 const sim=makeSimulation(symbol),clean=computeFeatures(sim,true),full=computeFeatures(sim,false)
 assert.deepEqual(sim.buckets[15],makeSimulation(symbol).buckets[15])
 const ranges=['1H','4H','24H','7D'] as const
 const expect=[[12,5],[24,10],[48,30],[84,120]]
 for(let i=0;i<ranges.length;i++){
   const v=makeView(sim,clean,ranges[i],true),raw=makeView(sim,full,ranges[i],false)
   assert.deepEqual([v.rows.length,v.bucketMinutes],expect[i])
   assert.equal(v.end.time,AS_OF)
   assert.equal(v.active+v.discarded,v.total)
   assert.equal(v.themes.reduce((a,t)=>a+t.count,0),v.active)
   assert.equal(raw.active,raw.total)
   assert.ok(v.index!==raw.index)
   assert.ok(v.events.every(e=>!isSpam(e) && e.time>v.start))
 }
 const one=makeView(sim,clean,'1H',true),last=makeView(sim,clean,'7D',true)
 assert.notEqual(one.end.momentum,last.end.momentum)
 const testEvent=one.events.find(e=>e.platform==='X')!
 assert.ok(testEvent)
 assert.deepEqual(matchingEvents(one.events,'X',testEvent.tag),one.events.filter(e=>e.platform==='X'&&e.tag===testEvent.tag))
 assert.equal(clean.chartEvent.get(testEvent.time)?.time,testEvent.time)
 const r=runResearch(clean.frames)
 assert.ok(r.pairs>0&&r.periods>0)
 assert.ok(Number.isFinite(r.cumulative))
 for(const trade of r.trades){
  assert.equal(trade.entryAt-trade.signalAt,HOUR)
  assert.equal(trade.exitAt-trade.entryAt,HOUR)
 }
})
test('Pearson uses at least three nonconstant pairs',()=>{
 near(pearson([[1,9],[2,6],[3,3]]),-1)
 assert.equal(pearson([[1,1],[1,2],[1,3]]),null)
})
test('Backtest delays execution, pays both fees and never crosses a quote gap',()=>{
 const prices=[100,110,121,133.1,null,100,102,104]
 const frame=(price:number|null,i:number):Frame=>({time:AS_OF+(i-prices.length+1)*HOUR,price,priceTime:null,posts:1,
  seen:1,excluded:0,flagged:0,scoreSum:70,sentiment:70,momentum:0,
  hourSentiment:i===0||i===3?70:50,hourVolume:1,z:i===0||i===3?3:0})
 const r=runResearch(prices.map(frame))
 assert.equal(r.trades.length,1)
 near(r.trades[0].net,1.1*(1-.001)**2-1)
 near(r.winRate,1)
 near(r.cumulative,r.trades[0].net)
 near(r.benchmark,1.04*(1-.001)**2-1)
 assert.equal(r.trades[0].entryAt,frame(110,1).time)
 assert.equal(r.periods,3)
})
