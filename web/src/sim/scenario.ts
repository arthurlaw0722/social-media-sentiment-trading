import { ASSETS, AS_OF, DAY, STEP, type Symbol, type Simulation, type Bucket, type Event, type Post } from './types.ts'

const bound = (x:number,lo:number,hi:number) => Math.max(lo,Math.min(hi,x))
function rng(seed:number) {
  return () => { seed=(Math.imul(seed,1664525)+1013904223)>>>0; return seed/4294967296 }
}
const ACCOUNTS=['FlowWatch','MarketDesk','OrderBook','MacroTape','VolumeLab','SignalDesk','OpenInterest','ChartDesk']
const EXTRA=['BTC','ETH','SOL','NVDA','TSLA']
const notes: Record<string,string> = {
  ETF:'Discussion picked up around ETF flows. Traders are comparing the net flow with spot-market volume.',
  WhaleAlert:'A large transfer is getting attention. The destination and timing matter more than its size alone.',
  FUD:'A bearish headline is spreading quickly; several accounts are repeating the same unconfirmed claim.',
  Breakout:'A recent range break is drawing interest. The next bar will show whether volume follows through.',
  Earnings:'Attention shifted to the earnings release; investors are comparing the numbers with prior expectations.',
  Guidance:'The discussion is centred on forward guidance rather than the latest headline result.',
  Deliveries:'Delivery estimates are driving the conversation; traders disagree about the likely margin impact.',
  NetworkLoad:'Users are comparing transaction latency with normal conditions after a burst of activity.',
  DEX:'Activity rose across decentralised venues; discussion is split between organic volume and short-lived incentives.',
}
export function makeSimulation(symbol:Symbol):Simulation {
  const asset=ASSETS[symbol], social=rng(asset.seed), market=rng(asset.seed+81229)
  const from=AS_OF-16*DAY+STEP
  const tagged=new Set([5,9,17,27,39,58,85,116,160,211,270,356,487,655,863,1132,1544,1960])
  for(let i=200;i<7*DAY/STEP;i+=37) tagged.add(i+Math.floor(social()*28))
  let price:number=asset.base
  const buckets:Bucket[]=[]
  for(let time=from;time<=AS_OF;time+=STEP) {
    const t=(time-from)/STEP, lag=(AS_OF-time)/STEP, date=new Date(time)
    const m=date.getUTCHours()*60+date.getUTCMinutes(), weekday=date.getUTCDay()
    // This deliberately fixed winter scenario uses normal Mon–Fri US sessions.
    const open=asset.market==='Crypto'||(weekday>0&&weekday<6&&m>=875&&m<=1260)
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
    if(tagged.has(lag)){
      const idx=lag<18?(lag===9?1:lag===5?0:2):tagged.size+t
      const platform=idx%3===1?'Reddit':'X'
      const tag=lag===5?asset.tags[2]:lag===9?asset.tags[0]:asset.tags[idx%asset.tags.length]
      const credibility=lag>39&&idx%7===0?.21:.72+.24*social()
      const post:Post={tag,platform,credibility,cashtags:credibility<.25?EXTRA:[symbol],score:bound(latent+(social()-.5)*23,0,100)}
      const author=ACCOUNTS[idx%ACCOUNTS.length]
      const text=notes[tag]??`Discussion of ${tag} increased for ${symbol}; this example tracks whether that attention persists after the first burst.`
      const event:Event={...post,id:`${symbol}-${time}`,time,author,text,confidence:Math.round(100*(.52+.39*credibility))}
      events.push(event);posts.push(event)
    }
    buckets.push({time,price:open?Math.round(price*100)/100:null,posts,events})
  }
  return {asset,buckets}
}
