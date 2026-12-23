export type Polarity = 'bullish' | 'bearish' | 'neutral'
export type Platform = 'X' | 'Reddit'
export type PlatformFilter = 'All' | Platform
export const ASSETS = {
  BTC: { name:'Bitcoin', market:'Crypto', base:96780, seed:31, mark:'₿', bias:6, vol:0.0018, tags:['ETF','Breakout','WhaleAlert','FUD','Liquidations','Regulation','HODL','RiskOn'] },
  ETH: { name:'Ethereum', market:'Crypto', base:2680, seed:73, mark:'Ξ', bias:1, vol:0.0024, tags:['WhaleAlert','FUD','Liquidations','ETF','HODL','Regulation','Layer2','Staking'] },
  SOL: { name:'Solana', market:'Crypto', base:185, seed:99, mark:'◎', bias:9, vol:0.0032, tags:['WhaleAlert','FUD','Liquidations','ETF','HODL','Regulation','DEX','NetworkLoad'] },
  BNB: { name:'BNB', market:'Crypto', base:600, seed:107, mark:'◈', bias:3, vol:0.0021, tags:['WhaleAlert','FUD','Liquidations','Regulation','HODL','NetworkLoad','DEX','Breakout'] },
  XRP: { name:'XRP', market:'Crypto', base:2.4, seed:113, mark:'X', bias:2, vol:0.0031, tags:['WhaleAlert','FUD','Liquidations','Regulation','HODL','ETF','RiskOn','Breakout'] },
  NVDA:{ name:'NVIDIA', market:'US Equities', base:135.4, seed:119, mark:'N', bias:4, vol:0.0016, tags:['EarningsBeat','Guidance','ShortSqueeze','FOMC','AnalystUpgrade','OptionsFlow','Margins','DataCenter'] },
  TSLA:{ name:'Tesla', market:'US Equities', base:354.2, seed:209, mark:'T', bias:-5, vol:0.0026, tags:['EarningsBeat','Guidance','ShortSqueeze','FOMC','AnalystUpgrade','OptionsFlow','Deliveries','Margins'] },
  AAPL:{ name:'Apple', market:'US Equities', base:230, seed:227, mark:'A', bias:2, vol:0.0014, tags:['EarningsBeat','Guidance','ShortSqueeze','FOMC','AnalystUpgrade','OptionsFlow','Margins','Services'] },
  MSFT:{ name:'Microsoft', market:'US Equities', base:410, seed:241, mark:'M', bias:3, vol:0.0015, tags:['EarningsBeat','Guidance','ShortSqueeze','FOMC','AnalystUpgrade','OptionsFlow','Margins','Cloud'] },
  AMD:{ name:'Advanced Micro Devices', market:'US Equities', base:115, seed:263, mark:'A', bias:4, vol:0.0025, tags:['EarningsBeat','Guidance','ShortSqueeze','FOMC','AnalystUpgrade','OptionsFlow','Margins','DataCenter'] },
} as const
export type Symbol = keyof typeof ASSETS
export type Asset = typeof ASSETS[Symbol]
export const RANGE = { '1H':{hours:1,buckets:1}, '4H':{hours:4,buckets:2}, '24H':{hours:24,buckets:6}, '7D':{hours:168,buckets:24} } as const
export type Timeframe = keyof typeof RANGE
export const STEP = 5*60_000
export const HOUR = 12*STEP
export const DAY = 24*HOUR
export const AS_OF = Date.UTC(2025,1,14,20,30)
export interface Post {
  platform: Platform
  tag: string
  score: number
  credibility: number
  cashtags: readonly string[]
}
export interface Event extends Post {
  id:string
  time:number
  author:string
  text:string
  confidence:number
  sentiment_polarity:Polarity
}
export interface Bucket {
  time:number
  price:number|null
  posts:Post[]
  events:Event[]
}
export interface Simulation {
  asset:Asset
  buckets:Bucket[]
}
