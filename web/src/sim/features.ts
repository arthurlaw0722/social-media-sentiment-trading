import { AS_OF, DAY, HOUR, RANGE, STEP, type Event, type PlatformFilter, type Post, type Simulation, type Timeframe } from './types.ts'

export const isSpam = (post:Post):boolean => post.cashtags.length>3 || post.credibility<.35
export const mean = (values:number[]) => values.length ? values.reduce((a,b)=>a+b,0)/values.length : null
export function sampleSD(values:number[]):number|null {
  const m=mean(values)
  return m===null||values.length<2?null:Math.sqrt(values.reduce((a,x)=>a+(x-m)**2,0)/(values.length-1))
}
export function volumeZ(current:number, history:number[]):number|null {
  const m=mean(history),sd=sampleSD(history)
  return m===null||sd===null||sd===0?null:(current-m)/sd
}

/** Integral number of equally spaced, trailing buckets. Empty buckets stay unobserved. */
export function ema(series:(number|null)[],spanInBuckets:number,stepInBuckets=1):(number|null)[] {
  if(spanInBuckets<=0||stepInBuckets<=0) throw new RangeError('EMA spans and sample interval must be positive')
  const decay=1-2/(spanInBuckets+1)
  let state:number|null=null, elapsed=0
  return series.map((value)=>{
    elapsed+=stepInBuckets
    if(value===null) return null
    state=state===null?value:state+(1-decay**elapsed)*(value-state)
    elapsed=0
    return state
  })
}
export interface Frame {
  time:number
  price:number|null
  priceTime:number|null
  posts:number
  seen:number
  excluded:number
  flagged:number
  scoreSum:number
  sentiment:number|null
  momentum:number|null
  hourSentiment:number|null
  hourVolume:number
  z:number|null
}
export interface Features {
  frames:Frame[]
  events:Event[]
  chartEvent:Map<number,Frame>
}
const rolling=(prefix:number[],end:number,width:number):number|null =>
  end+1<width||end>=prefix.length-1?null:prefix[end+1]-prefix[end+1-width]

export function computeFeatures(simulation:Simulation,filterSpam:boolean):Features {
  const used=[0], weighted=[0]
  const events:Event[]=[]
  const frames:Frame[]=simulation.buckets.map((b,i)=>{
    let posts=0,scoreSum=0,flagged=0
    for(const p of b.posts){
      const spam=isSpam(p)
      if(spam) flagged++
      if(spam&&filterSpam) continue
      posts++;scoreSum+=p.score
    }
    events.push(...b.events.filter(p=>!filterSpam||!isSpam(p)))
    used.push(used[i]+posts);weighted.push(weighted[i]+scoreSum)
    const hourVolume=rolling(used,i,HOUR/STEP)
    const hourScore=rolling(weighted,i,HOUR/STEP)
    const baseline=Array.from({length:7},(_,k)=>rolling(used,i-(k+1)*DAY/STEP,HOUR/STEP))
    const z=hourVolume===null||!baseline.every(n=>n!==null)?null:volumeZ(hourVolume,baseline)
    return {time:b.time,price:b.price,priceTime:b.price===null?null:b.time,posts,seen:b.posts.length,flagged,
      excluded:filterSpam?flagged:0,scoreSum,sentiment:posts?scoreSum/posts:null,momentum:null,
      hourSentiment:hourVolume&&hourScore!==null?hourScore/hourVolume:null,hourVolume:hourVolume??0,z}
  })
  return {frames,events,chartEvent:new Map(frames.map(f=>[f.time,f]))}
}

export function aggregateFrames(frames:Frame[],size:number):Frame[] {
  // Anchor complete buckets at the last observation, so changes never shift the replay's right edge.
  const result:Frame[]=[]
  for(let i=frames.length%size;i<frames.length;i+=size){
    const slice=frames.slice(i,i+size), last=slice[slice.length-1]
    const posts=slice.reduce((a,r)=>a+r.posts,0), scoreSum=slice.reduce((a,r)=>a+r.scoreSum,0)
    const close=slice.findLast(r=>r.price!==null)
    result.push({...last,posts,scoreSum,sentiment:posts?scoreSum/posts:null,price:close?.price??null,priceTime:close?.time??null})
  }
  const values=result.map(r=>r.sentiment)
  const fast=ema(values,12,size), slow=ema(values,288,size)
  return result.map((frame,i)=>({...frame,momentum:fast[i]===null||slow[i]===null?null:fast[i]!-slow[i]!}))
}

export function makeView(simulation:Simulation,features:Features,range:Timeframe,filterSpam:boolean) {
  const config=RANGE[range],n=config.hours*HOUR/STEP,start=AS_OF-config.hours*HOUR
  const raw=features.frames.slice(-n)
  const rows=aggregateFrames(features.frames,config.buckets).slice(-n/config.buckets)
  const total=raw.reduce((a,r)=>a+r.seen,0), discarded=raw.reduce((a,r)=>a+r.excluded,0)
  const flagged=raw.reduce((a,r)=>a+r.flagged,0)
  const active=raw.reduce((a,r)=>a+r.posts,0)
  const index=active?raw.reduce((a,r)=>a+r.scoreSum,0)/active:null
  const counts=new Map<string,number>()
  for(const b of simulation.buckets.slice(-n)) for(const p of b.posts){
    if(!filterSpam||!isSpam(p)) counts.set(p.tag,(counts.get(p.tag)??0)+1)
  }
  return {start,end:rows.at(-1)!,rows,quotes:raw.filter(r=>r.price!==null),index,total,discarded,flagged,active,
    bucketMinutes:config.buckets*5,
    events:features.events.filter(e=>e.time>start).reverse(),
    themes:simulation.asset.tags.map(tag=>({tag,count:counts.get(tag)??0})).sort((a,b)=>b.count-a.count||a.tag.localeCompare(b.tag))}
}
export type View=ReturnType<typeof makeView>
export function matchingEvents(events:Event[],source:PlatformFilter,tag:string|null) {
  return events.filter(e=>(source==='All'||e.platform===source)&&(!tag||e.tag===tag))
}
