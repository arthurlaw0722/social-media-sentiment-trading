import {test} from 'node:test'
import assert from 'node:assert/strict'
import {gzipSync} from 'node:zlib'
import {importLiveKey,decryptLiveEnvelope} from './cloudLive.ts'

test('private snapshot unlock is authenticated, asset-bound and browser-compatible',async()=>{
 const raw=crypto.getRandomValues(new Uint8Array(32))
 const encoded=Buffer.from(raw).toString('base64url')
 const imported=await importLiveKey(encoded)
 const enc=await crypto.subtle.importKey('raw',raw,{name:'AES-GCM'},false,['encrypt'])
 const nonce=crypto.getRandomValues(new Uint8Array(12))
 const sample={schema_version:'pulse.live.v2',asset:'BTC',forecast_status:'live_stale',generated_at:'2026-12-24T00:00:00Z'}
 const data= gzipSync(JSON.stringify(sample))
 const cipher=await crypto.subtle.encrypt({name:'AES-GCM',iv:nonce,additionalData:new TextEncoder().encode('pulse.live.sealed.v1:BTC')},enc,new Uint8Array(data))
 const envelope={schema_version:'pulse.live.sealed.v1',kind:'BTC',encoding:'gzip',nonce:Buffer.from(nonce).toString('base64url'),ciphertext:Buffer.from(cipher).toString('base64url')}
 assert.deepEqual(await decryptLiveEnvelope(envelope,'BTC',imported),sample)
 const wrongKey=await importLiveKey(Buffer.from(crypto.getRandomValues(new Uint8Array(32))).toString('base64url'))
 await assert.rejects(decryptLiveEnvelope(envelope,'BTC',wrongKey))
 await assert.rejects(decryptLiveEnvelope({...envelope,kind:'ETH'},'ETH',imported))
 const tampered=new Uint8Array(cipher);tampered[0]^=1
 await assert.rejects(decryptLiveEnvelope({...envelope,ciphertext:Buffer.from(tampered).toString('base64url')},'BTC',imported))
})
