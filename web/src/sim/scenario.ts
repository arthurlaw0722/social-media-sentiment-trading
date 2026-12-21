import { ASSETS, AS_OF, DAY, STEP, type Symbol, type Simulation, type Bucket, type Event, type Post } from './types.ts'
import { pulseWire } from '../../mocks/pulseData.ts'
import { hasPriceAtClose } from './regime.ts'

const bound = (x:number,lo:number,hi:number) => Math.max(lo,Math.min(hi,x))
function rng(seed:number) {
  return () => { seed=(Math.imul(seed,1664525)+1013904223)>>>0; return seed/4294967296 }
}
const ACCOUNTS=['FlowWatch','MarketDesk','OrderBook','MacroTape','VolumeLab','SignalDesk','OpenInterest','ChartDesk']
const EXTRA=['BTC','ETH','SOL','NVDA','TSLA']
export function makeSimulation(symbol:Symbol):Simulation {
  const asset=ASSETS[symbol], social=rng(asset.seed), market=rng(asset.seed+81229)
  const from=AS_OF-16*DAY+STEP
  const wire=new Map(pulseWire(symbol).map((post,i)=>[post.lag,{...post,author:ACCOUNTS[(i+asset.seed)%ACCOUNTS.length]}]))
  let price:number=asset.base
  const buckets:Bucket[]=[]
  for(let time=from;time<=AS_OF;time+=STEP) {
    const t=(time-from)/STEP, lag=(AS_OF-time)/STEP
    const open=hasPriceAtClose(asset.market,time)
    if(open) price*=Math.exp(asset.vol*(market()-.5)*2+.00034*Math.sin(t/31+asset.seed))
    const shift=(t+asset.seed)%257
    const pulse=shift<24?1-shift/31:0
    const activity=.84+.22*Math.sin(Math.floor(time/DAY)*1.71+asset.seed)
    const latent=bound(49+asset.bias+12*Math.sin(t/47+asset.seed)+8*Math.cos(t/13+asset.seed)
      +pulse*(Math.floor((t+asset.seed)/257)%3===1?-24:26),3,97)
    const volume=Math.round(11+activity*(8+12*social())+pulse*31)
    const posts:Post[]=[]
    for(let j=0;j<volume;j++){
      const low=social()<(.12+pulse*.09), credibility=low?.12+.41*social():.51+.48*social()
      const packed=low&&social()<.65
      const tag=asset.tags[Math.floor(social()*asset.tags.length)]
      posts.push({platform:social()<.66?'X':'Reddit',tag,credibility,
        cashtags:packed?EXTRA:[symbol],score:bound(latent+(social()-.5)*39+(low?19:0),0,100)})
    }
    const events:Event[]=[]
    const item=wire.get(lag)
    if(item){
      const sentiment_polarity=item.sentiment_polarity
      const wobble=(social()-.5)*12
      const score=(sentiment_polarity==='bullish'?73:sentiment_polarity==='bearish'?27:50)+wobble
      const event:Event={tag:item.catalyst_tag,platform:item.platform,score,credibility:.89,cashtags:[symbol],
        id:`${symbol}-${time}`,time,author:item.author,text:item.text,confidence:item.confidence,sentiment_polarity}
      events.push(event);posts.push(event)
    }
    buckets.push({time,price:open?Math.round(price*100)/100:null,posts,events})
  }
  return {asset,buckets}
}
