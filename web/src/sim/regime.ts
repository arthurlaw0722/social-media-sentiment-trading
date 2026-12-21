import { STEP } from './types.ts'
import type { Asset, Polarity } from './types.ts'

export const POLARITY:Record<Polarity,{label:string,color:string}> = {
  bullish:{label:'Bullish',color:'#34d399'},
  bearish:{label:'Bearish',color:'#fb7185'},
  neutral:{label:'Neutral / divergent',color:'#a0b4c8'},
}
const nyTime = new Intl.DateTimeFormat('en-US',{
  timeZone:'America/New_York',weekday:'short',hour:'numeric',minute:'numeric',hourCycle:'h23',
})
// The seeded replay uses normal weekday sessions; this is not a live exchange calendar.
export function equitySession(time:number):'REGULAR HOURS'|'PRE-MARKET'|'AFTER-HOURS'|'MARKET CLOSED' {
  const parts=nyTime.formatToParts(time)
  const weekday=parts.find(p=>p.type==='weekday')?.value
  if(weekday==='Sat'||weekday==='Sun') return 'MARKET CLOSED'
  const minutes=60*Number(parts.find(p=>p.type==='hour')?.value)+Number(parts.find(p=>p.type==='minute')?.value)
  if(minutes>=570&&minutes<960) return 'REGULAR HOURS'
  if(minutes>=960&&minutes<1200) return 'AFTER-HOURS'
  if(minutes>=240&&minutes<570) return 'PRE-MARKET'
  return 'MARKET CLOSED'
}
export function marketSession(market:Asset['market'],time:number) {
  return market==='Crypto'?'24/7 LIVE':equitySession(time)
}
export function hasPriceAtClose(market:Asset['market'],time:number):boolean {
  // A bucket ending at 16:00 ET still includes the final regular-session print.
  return market==='Crypto'||equitySession(time-1)==='REGULAR HOURS'
}
export function nonRegularBands(market:Asset['market'],start:number,end:number) {
  if(market==='Crypto'||start>=end) return []
  const bands:{start:number,end:number}[]=[]
  let closedFrom:number|null=null
  for(let t=start;t<end;){
    if(equitySession(t)==='REGULAR HOURS'){
      if(closedFrom!==null){bands.push({start:closedFrom,end:t});closedFrom=null}
    } else if(closedFrom===null) closedFrom=t
    // Scan exact five-minute boundaries so either viewport edge may be clipped.
    t=Math.min(end,(Math.floor(t/STEP)+1)*STEP)
  }
  if(closedFrom!==null) bands.push({start:closedFrom,end})
  return bands
}
