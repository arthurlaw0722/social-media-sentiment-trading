/** AES-256-GCM personal snapshots; secret never leaves browser memory. */
const VERSION='pulse.live.sealed.v1'
function base64url(value:string):Uint8Array<ArrayBuffer>{
 if(!/^[A-Za-z0-9_-]+$/.test(value))throw new Error('Invalid encoding')
 const padded=value.replace(/-/g,'+').replace(/_/g,'/')+'='.repeat((4-value.length%4)%4)
 const decoded=atob(padded),out=new Uint8Array(decoded.length)
 for(let i=0;i<decoded.length;i++)out[i]=decoded.charCodeAt(i)
 return out
}
export async function importLiveKey(value:string){
 if(!/^[A-Za-z0-9_-]{43}$/.test(value.trim())||!globalThis.crypto?.subtle)throw new Error('Enter your 43-character private live key over HTTPS')
 const bytes=base64url(value.trim())
 if(bytes.length!==32)throw new Error('Invalid private live key')
 return crypto.subtle.importKey('raw',bytes,{name:'AES-GCM'},false,['decrypt'])
}
export async function decryptLiveEnvelope(payload:unknown,asset:string,key:CryptoKey):Promise<unknown>{
 if(!payload||typeof payload!=='object')throw new Error('Invalid snapshot envelope')
 const v=payload as Record<string,unknown>
 if(Object.keys(v).length!==5||v.schema_version!==VERSION||v.kind!==asset||v.encoding!=='gzip'||typeof v.nonce!=='string'||typeof v.ciphertext!=='string'||v.ciphertext.length>10_000_000)
  throw new Error('Invalid snapshot envelope')
 const nonce=base64url(v.nonce),ciphertext=base64url(v.ciphertext)
 if(nonce.length!==12||ciphertext.length<16)throw new Error('Invalid snapshot encryption')
 const bytes=await crypto.subtle.decrypt({name:'AES-GCM',iv:nonce,additionalData:new TextEncoder().encode(VERSION+':'+asset)},key,ciphertext)
 const stream=new Response(bytes).body
 if(!stream)throw new Error('Empty decrypted snapshot')
 const decoded=await new Response(stream.pipeThrough(new DecompressionStream('gzip'))).text()
 return JSON.parse(decoded)
}
