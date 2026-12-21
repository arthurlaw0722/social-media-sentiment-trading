import { DAY, HOUR, STEP } from './types.ts'
import { mean, sampleSD, type Frame } from './features.ts'

export const RULE={z:2,sentiment:60,fee:.001} as const
export function pearson(pairs:[number,number][]):number|null {
  if(pairs.length<3) return null
  const a=mean(pairs.map(p=>p[0]))!, b=mean(pairs.map(p=>p[1]))!
  let ab=0,aa=0,bb=0
  for(const [x,y] of pairs) { ab+=(x-a)*(y-b);aa+=(x-a)**2;bb+=(y-b)**2 }
  return aa>0&&bb>0 ? ab/Math.sqrt(aa*bb) : null
}
export function runResearch(frames:Frame[],fee:number=RULE.fee,days:number=7) {
  if(!Number.isFinite(fee)||fee<0||fee>=1) throw new RangeError('Fee must be in [0,1)')
  const last=frames.at(-1)?.time??0, cutoff=last-days*DAY
  const hourly=frames.filter(f=>f.time>=cutoff&&(last-f.time)%HOUR===0)
  const pairs:[number,number][]=[]
  const closedTrades:{signalAt:number,entryAt:number,exitAt:number,net:number}[]=[]
  const hourlyReturns:number[]=[]
  for(let i=1;i<hourly.length;i++){
    const exit=hourly[i], entry=hourly[i-1]
    if(exit.time-entry.time!==HOUR||entry.price===null||exit.price===null) continue
    const gross=exit.price/entry.price
    if(entry.hourSentiment!==null) pairs.push([entry.hourSentiment,gross-1])
    const signal=hourly[i-2]
    // The threshold is read at the previous hourly close. Fill on the next
    // observed hourly boundary, then exit one hour later; do not bridge closures.
    if(!signal||entry.time-signal.time!==HOUR||signal.price===null) continue
    const eligible=signal.z!==null&&signal.z>RULE.z&&signal.hourSentiment!==null&&signal.hourSentiment>RULE.sentiment
    const net=eligible?gross*(1-fee)**2-1:0
    hourlyReturns.push(net)
    if(eligible) closedTrades.push({signalAt:signal.time,entryAt:entry.time,exitAt:exit.time,net})
  }
  const prices=hourly.filter(f=>f.price!==null)
  const first=prices.at(0)?.price, final=prices.at(-1)?.price
  const stdev=sampleSD(hourlyReturns), average=mean(hourlyReturns)
  return {
    from:cutoff,to:last,pairs:pairs.length,correlation:pearson(pairs),
    trades:closedTrades, periods:hourlyReturns.length,
    winRate:closedTrades.length?closedTrades.filter(t=>t.net>0).length/closedTrades.length:null,
    // Per eligible hour, including periods in cash; no extrapolation/annualisation.
    sharpe:stdev&&average!==null?average/stdev:null,
    cumulative:hourlyReturns.reduce((n,r)=>n*(1+r),1)-1,
    benchmark:first!=null&&final!=null&&prices.length>=2?(final/first)*(1-fee)**2-1:null,
    fee,
  }
}
// Five-minute observations are the shared input to the hourly simulation.
export const HOURLY_OBSERVATIONS=HOUR/STEP
export type Research=ReturnType<typeof runResearch>
