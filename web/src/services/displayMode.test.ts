import {test} from 'node:test'
import assert from 'node:assert/strict'
import {DEFAULT_DASHBOARD_MODE,displaySource} from './displayMode.ts'

test('initial visit is historical even when public telemetry or an unlocked private snapshot exists',()=>{
  assert.equal(DEFAULT_DASHBOARD_MODE,'Historical Research')
  assert.equal(displaySource(DEFAULT_DASHBOARD_MODE,true,true),'archive')
  assert.equal(displaySource(DEFAULT_DASHBOARD_MODE,false,true),'archive')
  assert.equal(displaySource(DEFAULT_DASHBOARD_MODE,false,false),'archive')
})
test('live selection prioritizes private only when ready, otherwise uses public',()=>{
  assert.equal(displaySource('Live Telemetry',true,true),'private')
  assert.equal(displaySource('Live Telemetry',true,false),'private')
  assert.equal(displaySource('Live Telemetry',false,true),'public')
})
test('missing live data does not display historical data under a live label',()=>{
  assert.equal(displaySource('Live Telemetry',false,false),'unavailable')
})
