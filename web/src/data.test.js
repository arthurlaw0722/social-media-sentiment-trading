import test from 'node:test'
import assert from 'node:assert/strict'
import {ASSETS,AS_OF,RANGES,STEP,fixture,view} from './data.js'

for (const symbol of Object.keys(ASSETS)) {
 test(symbol+' deterministic fixture, time window, and denominators',()=>{
  const d=fixture(symbol)
  assert.deepEqual(d,fixture(symbol))
  for (const [range,n] of Object.entries(RANGES)) {
   const v=view(d,range)
   assert.equal(v.rows.length,n)
   assert.equal(v.end.time,AS_OF)
   assert.equal(v.rows[0].time,AS_OF-(n-1)*STEP)
   assert.equal(v.total,v.rows.reduce((a,r)=>a+r.posts,0))
   assert.equal(v.discarded,v.rows.reduce((a,r)=>a+r.excluded,0))
   assert.ok(v.total>=v.discarded&&v.discarded>=0)
   assert.ok(Number.isFinite(v.z))
   assert.ok(v.events.every(e=>e.time>v.start && e.time<=v.end.time))
   assert.ok(v.plotted.length<=300)
   assert.ok(v.themes.every((x,i)=>i===0||v.themes[i-1].count>=x.count))
  }
 })
}
test('equity prices skip closed sessions; crypto does not',()=>{
 const n=view(fixture('NVDA'),'7D')
 const b=view(fixture('BTC'),'7D')
 assert.ok(n.quotes.length>0&&n.quotes.length<n.rows.length)
 assert.ok(n.quotes.every(r=>!([0,6].includes(new Date(r.time).getUTCDay()))))
 assert.equal(b.quotes.length,b.rows.length)
})
test('volume Z-score excludes current hour from prior-seven-day baseline',()=>{
 const fixtureData=fixture('BTC'), before=view(fixtureData,'1H')
 fixtureData.rows.at(-1).posts+=50
 const after=view(fixtureData,'1H')
 assert.equal(after.avg,before.avg)
 assert.ok(after.z>before.z)
})
