import test from "node:test"
import assert from "node:assert/strict"
import {ASSETS} from "./types.ts"
test("Ten registered symbols are grouped in the intended market order",()=>{
 assert.deepEqual(Object.keys(ASSETS),["BTC","ETH","SOL","BNB","XRP","NVDA","TSLA","AAPL","MSFT","AMD"])
 assert.equal(Object.values(ASSETS).filter(x=>x.market==="Crypto").length,5)
 assert.equal(Object.values(ASSETS).filter(x=>x.market==="US Equities").length,5)
})
