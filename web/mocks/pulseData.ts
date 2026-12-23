// Authored scenario commentary, not scraped posts or claims about the replay date.
import type { Platform, Polarity, Symbol } from '../src/sim/types.ts'

type WireRow = readonly [
  catalyst_tag:string, sentiment_polarity:Polarity, platform:Platform, confidence:number, text:string,
]
type WireEvent = {
  catalyst_tag:string
  sentiment_polarity:Polarity
  platform:Platform
  confidence:number
  text:string
  lag:number
}
const slots=[5,9,17,27,39,58,71,85,116,132,160,188,211,232,251,270,356,487]
const templates = {
  BTC:[
    ['WhaleAlert','bullish','X',84,'The same custody cluster has absorbed three rounds of spot selling. Bid replenishment matters more than the wallet label.'],
    ['ETF','neutral','Reddit',75,'One spot fund is leading the indicative flow, but secondary-market turnover cannot tell us the net creation figure.'],
    ['FUD','bearish','X',89,'Leverage is rebuilding while spot bids thin out. A low-volume bounce here looks vulnerable to another sweep.'],
    ['HODL','bullish','Reddit',79,'Dormant supply stayed quiet during the dip, and the coins that moved were mostly recent buyers.'],
    ['Regulation','neutral','X',72,'The draft changes reporting scope, not custody permissions; desks are still split on its effect on the spot market.'],
    ['Liquidations','bearish','Reddit',91,'The long unwind cleared the first bid shelf and depth has not returned; the liquidation print may not mark the low.'],
    ['ETF','bullish','X',88,'Illustrative creation demand lines up with stronger exchange spot buying, rather than another perp-led rally.'],
    ['Breakout','neutral','Reddit',77,'The range high was tagged on two venues, but the composite close is still inside it.'],
    ['WhaleAlert','bearish','X',82,'Older coins entered exchange custody while near-touch bids faded. The deposit does not prove selling, but the book leaves less room.'],
    ['Liquidations','bullish','X',86,'A short squeeze restarted the move; unusually, spot taker buying continued after open interest stopped falling.'],
    ['RiskOn','neutral','Reddit',68,'Bitcoin is firm while most high-beta tokens are flat, so the tape does not yet look like broad risk-on.'],
    ['Regulation','bearish','X',83,'Market makers widened stablecoin pairs after a compliance headline raised questions about near-term settlement routes.'],
    ['HODL','bullish','Reddit',80,'Illiquid supply is still growing despite the whipsaw, a better sign than a one-day exchange balance drop.'],
    ['WhaleAlert','neutral','X',76,'The large output split into several established custodian addresses; the routing resembles an internal rebalance.'],
    ['ETF','bearish','Reddit',81,'Indicative redemptions are concentrated in a large fund while the spot book looks increasingly one-sided.'],
    ['Breakout','bullish','X',85,'The morning resistance retest held on both spot venues while futures basis barely moved.'],
    ['Liquidations','neutral','Reddit',74,'Both sides lost leverage during the spike and open interest is below the starting point; there is no clean winner.'],
    ['FUD','bearish','Reddit',78,'The upside faded once short covering slowed, and cash buyers are quoting materially wider spreads now.'],
  ],
  ETH:[
    ['WhaleAlert','bullish','X',82,'A cohort moved inventory from exchange wallets into staking queues, letting the nearby spot bid hold through a second test.'],
    ['ETF','neutral','Reddit',74,'The ETH vehicle flow estimates diverge by provider; wait for final creations before reading it as allocation demand.'],
    ['FUD','bearish','X',86,'ETH is losing the cross against BTC while perpetual longs pay up, leaving the spot side of the move unconvincing.'],
    ['HODL','bullish','Reddit',79,'Long-held ether barely moved through the volatility, and validator entry interest stayed steady in this replay.'],
    ['Regulation','neutral','X',73,'The staking terminology in the draft was revised, but execution guidance has not changed in the scenario.'],
    ['Liquidations','bearish','Reddit',90,'The drop clipped leveraged ETH longs before cash volume picked up; forced selling is still setting the price.'],
    ['ETF','bullish','X',87,'Cash-linked inflows picked up as the ETH/BTC cross recovered, a healthier pairing than a futures-only pop.'],
    ['Layer2','neutral','Reddit',77,'Rollup activity increased in one segment while mainnet fees fell; the two measures are describing different things.'],
    ['WhaleAlert','bearish','X',81,'A substantial ETH deposit hit an exchange-tagged cluster at the same time that nearby liquidity stepped away.'],
    ['Liquidations','bullish','X',85,'Short liquidations eased into a rising spot bid, so the move is no longer relying entirely on forced buying.'],
    ['Staking','neutral','Reddit',71,'New validator entries and withdrawals both climbed; the net stake balance barely moved.'],
    ['Regulation','bearish','X',84,'Uncertainty about which staking wrappers can be distributed has pushed traders to pay more for downside protection.'],
    ['HODL','bullish','Reddit',78,'Old ETH supply remained parked while the bid recovered, indicating the selloff mostly rotated newer inventory.'],
    ['WhaleAlert','neutral','X',75,'The transfer looks like a reshuffle across multisig addresses rather than an immediate sale on an order book.'],
    ['ETF','bearish','Reddit',83,'Discount pressure in a proxy product is widening even as cash ETH attempts to bounce.'],
    ['Layer2','bullish','X',86,'Usage broadened beyond one incentive campaign while settlement demand stayed firm, improving the quality of the activity uptick.'],
    ['Liquidations','neutral','Reddit',73,'Small squeezes hit both directions and left the basis largely unchanged after a busy funding reset.'],
    ['FUD','bearish','Reddit',80,'Spot volume failed to confirm the bounce and liquidity remains concentrated on one venue.'],
  ],
  SOL:[
    ['WhaleAlert','bullish','X',82,'A large unstake reached liquid inventory without breaking the bid, and the first spot retest held.'],
    ['ETF','neutral','Reddit',72,'The proposed product came back into conversation, but the scenario contains no effective date or net subscription flows.'],
    ['FUD','bearish','X',86,'The rally rests on a handful of pools; wider cross-venue spreads expose how shallow the nearby bid is.'],
    ['HODL','bullish','Reddit',79,'Long-duration stake is steady while spot supply tightens, despite the churn in short-lived tokens.'],
    ['Regulation','neutral','X',74,'A venue is reviewing its token listing criteria, not changing trading status in the replay.'],
    ['Liquidations','bearish','Reddit',90,'SOL perp liquidations cascaded through three levels while spot bids did not refill.'],
    ['DEX','bullish','X',86,'Swap volume has broadened outside the meme pairs and execution quality improved on the main routes.'],
    ['NetworkLoad','neutral','Reddit',77,'Priority fees rose around one launch, but the rest of the observed routes stayed close to the baseline.'],
    ['WhaleAlert','bearish','X',83,'Large SOL deposits arrived on multiple venues just as the price pushed into lower depth.'],
    ['Liquidations','bullish','X',87,'Short covering cleared overhead while native spot pools kept attracting bids after the first wave.'],
    ['ETF','neutral','Reddit',69,'The discussion is pricing headlines, not a live fund; there is no creation or redemption series to compare.'],
    ['Regulation','bearish','X',84,'Listing uncertainty pushed liquidity providers wider on smaller SOL pairs while the majors held steadier.'],
    ['HODL','bullish','Reddit',78,'Staked balances recovered after the volatility, with less unlocked inventory sitting near exchange addresses.'],
    ['WhaleAlert','neutral','X',75,'The largest apparent print was split across known staking accounts, so ownership did not necessarily change.'],
    ['DEX','bearish','Reddit',81,'A single reward campaign explains much of the DEX spike; ex-incentive volumes are trailing the previous window.'],
    ['NetworkLoad','bullish','X',85,'Transaction inclusion recovered after the burst while swap quotes tightened on the main pairs.'],
    ['Liquidations','neutral','Reddit',73,'The funding reset drained leverage on both sides and left spot inventory broadly where it started.'],
    ['FUD','bearish','Reddit',80,'Large pools look liquid on screen, but the replay shows much worse depth once the order size is doubled.'],
  ],
  NVDA:[
    ['EarningsBeat','bullish','X',87,'The simulated sales beat is backed by conversion to cash, not a large receivables build, and the higher opening bid held.'],
    ['OptionsFlow','neutral','Reddit',75,'A large call print traded against an existing leg; the tape looks more like a calendar roll than fresh upside risk.'],
    ['Guidance','bearish','X',90,'The midpoint beat was smaller than the buy-side setup implied, and the gross-margin band narrowed at the low end.'],
    ['AnalystUpgrade','bullish','Reddit',79,'The upgraded model lifts unit shipments without needing a higher valuation multiple.'],
    ['FOMC','neutral','X',74,'The rates leg is moving more than the stock-specific tape; sector-relative performance is nearly flat.'],
    ['ShortSqueeze','bearish','Reddit',89,'Borrow demand eased after the opening pop, but the move failed once mechanical covering slowed.'],
    ['Guidance','bullish','X',86,'Forward data-center demand moved higher even after taking the one-off inventory catch-up out of the estimate.'],
    ['Margins','neutral','Reddit',75,'Product mix improved while packaging costs rose; the gross-margin implication is close to zero for now.'],
    ['OptionsFlow','bearish','X',84,'Downside spreads traded repeatedly while same-week calls were offered, consistent with hedging into the event.'],
    ['ShortSqueeze','bullish','X',85,'Shares cleared the prior high on expanding cash-equity volume as crowded shorts reduced exposure.'],
    ['DataCenter','neutral','Reddit',72,'Order visibility improved for two customers, but supply allocation is the gating factor for recognised revenue.'],
    ['FOMC','bearish','X',83,'A back-up in long rates compressed semiconductor multiples even as the near-term earnings revisions held.'],
    ['EarningsBeat','bullish','Reddit',83,'Operating leverage was visible below gross profit; expense growth did not cancel the revenue surprise.'],
    ['AnalystUpgrade','neutral','X',76,'The new target mostly reflects a change in discount-rate assumptions; shipment estimates barely moved.'],
    ['Margins','bearish','Reddit',82,'Warranty and ramp costs eat into the apparent mix benefit when the new product cohort is modelled separately.'],
    ['OptionsFlow','bullish','X',84,'Multi-week call demand came with persistent cash bids rather than a burst of same-day gamma only.'],
    ['Guidance','neutral','Reddit',73,'Management widened the forecast interval instead of lifting the midpoint, leaving estimates more dispersed.'],
    ['FOMC','bearish','Reddit',80,'The selloff broadened across duration-sensitive names as the sector lost its post-open relative strength.'],
  ],
  TSLA:[
    ['OptionsFlow','bullish','X',84,'Call spreads were lifted across several strikes and the cash bid stayed firm beyond the early hedging burst.'],
    ['Guidance','neutral','Reddit',76,'The delivery scenario raises units but trims assumed selling prices; revenue sensitivity remains two-sided.'],
    ['EarningsBeat','bearish','X',87,'The headline profit beat depends on credits; auto gross margin excluding them fell in the scenario.'],
    ['AnalystUpgrade','bullish','Reddit',81,'The upgrade is based on a leaner cost curve and better cash conversion, not merely a higher autonomy multiple.'],
    ['FOMC','neutral','X',73,'The share move tracks the high-duration basket, and the rate-sensitive relative spread is almost unchanged.'],
    ['ShortSqueeze','bearish','Reddit',88,'Pre-market strength reversed once the cash session opened; higher borrow turnover did not create a lasting bid.'],
    ['Deliveries','bullish','X',85,'The distribution mix improved and inventory days shortened, which is more useful than the unit headline alone.'],
    ['Margins','neutral','Reddit',77,'Lower input costs offset most of the discounting, leaving the direction of operating profit unresolved.'],
    ['OptionsFlow','bearish','X',83,'Later expiries saw protective puts bought while upside strikes were offered into each bounce.'],
    ['ShortSqueeze','bullish','X',85,'A break through the opening range forced shorts to reduce exposure, and trading stayed active after the first squeeze.'],
    ['EarningsBeat','neutral','Reddit',74,'Earnings exceeded the headline estimate, but one-time gains make the ongoing comparison less clear.'],
    ['FOMC','bearish','X',84,'Higher real yields hit the valuation premium even though the delivery estimates in the scenario were unchanged.'],
    ['Guidance','bullish','Reddit',80,'A more conservative spending profile lifts the implied free cash flow despite an unchanged volume midpoint.'],
    ['AnalystUpgrade','neutral','X',76,'The revised target moved up with peers; the analyst left delivery and gross-margin assumptions intact.'],
    ['Deliveries','bearish','Reddit',82,'Factory output is running ahead of deliveries, pushing inventory higher as the discount sensitivity increases.'],
    ['Margins','bullish','X',85,'Per-unit cost declines outpaced the latest change in selling prices, giving the auto margin model more room.'],
    ['OptionsFlow','neutral','Reddit',72,'Much of the print is part of a collar; call and put legs should be read together rather than as separate directional trades.'],
    ['Guidance','bearish','Reddit',79,'The new range implies a weaker cash conversion quarter once deferred orders and capex timing are normalised.'],
  ],
} as const satisfies Partial<Record<Symbol,readonly WireRow[]>>

const normalise=(text:string)=>text.normalize('NFKC').toLowerCase().replace(/[^\p{L}\p{N}]+/gu,' ').trim()
export function pulseWire(symbol:Symbol):WireEvent[] {
  const seen=new Set<string>()
  return ((templates as Partial<Record<Symbol,readonly WireRow[]>>)[symbol]??[]).flatMap(([catalyst_tag,sentiment_polarity,platform,confidence,text],i)=>{
    const key=normalise(text)
    if(!key||seen.has(key)) return []
    seen.add(key)
    return [{catalyst_tag,sentiment_polarity,platform,confidence,text,lag:slots[i]}]
  })
}
