/** Read-only HTTP client for the calibrated research backend.
 * Separate from the seeded simulator; importing this module never contacts a server.
 */
import type { Symbol, Timeframe } from '../sim/types.ts'
import type { Frame, View } from '../sim/features.ts'

type NullableFields<T, K extends keyof T> = Omit<T, K> & {[P in K]: T[P] | null}
export type ResearchFrame = NullableFields<Frame, 'seen' | 'excluded' | 'flagged' | 'scoreSum'>
export type ResearchView = Omit<View, 'end' | 'rows' | 'quotes' | 'total' | 'discarded' | 'flagged'> & {
  end: ResearchFrame | null
  rows: ResearchFrame[]
  quotes: ResearchFrame[]
  total: number | null
  discarded: number | null
  flagged: number | null
  feed_available: false
  per_hour_spam_stats_available: false
  spam_filter_applied: true
  spam_filter_toggle_available: false
  non_regular_bands?: {start:number;end:number}[]
  market_session?: "REGULAR HOURS"|"AFTER-HOURS"
}
type Attribution = {
  unit: 'calibrated_log_odds'
  method: 'scaled_linear_contribution' | 'tree_shap'
  intercept: number
  features: { feature: string; contribution: number }[]
}
type MarketWindow = 'continuous_market' | 'within_regular_session' | 'outside_regular_session'
type Forecast = {
  as_of: string; reference_price_at: string; reference_price: number
  target_decision_at: string; target_reference_at: string; market_window_status: MarketWindow
  upside_probability: number; downside_probability: number; calibration_slope: number
  feature_attribution: Attribution
  policy_threshold?: number; trained_before?: string
}
type TradeMetrics = {
  total_return_pct: number; annualized_sharpe: number | null; max_drawdown_pct: number
  win_rate_pct: number | null; total_trades: number; total_orders: number; daily_observations: number
}
type HorizonReport = {
  horizon_hours: 1 | 4
  forecast: Record<'logistic' | 'xgboost', Forecast>
  metrics: Record<string, unknown>
  evidence: Record<string, unknown>
  split: Record<string, unknown>
  walk_forward?: {initial_days:90;step_days:14;quantile:0.9;active_min_posts:3;folds: {fold_id:number;decision_start:string;decision_end_exclusive:string;thresholds:Record<string,number>;oos_n:number}[];split_summary_scope:"first_fold"}
  conditional_metrics?: Record<"all"|"active"|"silent",{n:number;metrics:Record<string,unknown>}>
  oos_lead_lag: {horizon_hours:number; pearson_r:number|null; spearman_ic:number|null; n:number}[]
  backtest: Record<string, {
    metrics: TradeMetrics
    equity_curve: {timestamp:string; decision_at:string; equity:number; position:0|1}[]
    trades: {entry_at:string; exit_at:string; signal_at:string|null; net_return:number}[]
  }>
  oos_predictions: {timestamp:string; target:0|1; forward_return:number; logistic_price_only:number;
    logistic_price_sentiment:number; xgboost_price_only:number; xgboost_price_sentiment:number; fold_id?:number; posts_in_last_3h?:number; active_social?:boolean}[]
}
type PairedTest = {
  n_days:number; block_days:number; mean_improvement:number|null; p_value:number|null
  holm_p_value:number|null; ci95:[number,number]|null; repetitions:number
}
type ValidationHorizon = {
  paired_tests:Record<'logistic'|'xgboost',{
    predictive_log_loss_improvement:PairedTest
    economic_net_daily_return_improvement:PairedTest
  }>
  conditional_paired_tests?: Record<"active"|"silent",Record<"logistic"|"xgboost",PairedTest & {observed_days:number;n_predictions:number}>>
  regime_breakdown:{
    method:string; training_week_count:number; training_median_weekly_volatility:number
    regimes:Record<'high'|'low'|'unknown',{
      n_oos_predictions:number; metrics:Record<string,unknown>
      backtest:Record<string,{days:number;compounded_return_pct:number|null;annualized_sharpe:number|null}>
    }>
  }
}
export type PulseResponse = {
  schema_version: 'pulse.quant.v1'; asset: Symbol; data_kind: string
  market_regime: 'CRYPTO'|'US_EQUITIES'; data_end: string
  methodology?: {total_cost_per_side:number}
  forecast_status: 'historical_as_of_not_live'; primary_model:'xgboost'
  validation_method?: 'expanding_walk_forward'
  window:{timeframe:Timeframe; start:string; end:string; metrics_scope:'full_oos';
    array_scope:'requested_window'|'full_oos_daily_equity'; equity_basis:'full_oos_normalized'}
  dashboard: ResearchView | null
  horizons: Record<'1h'|'4h', HorizonReport>
  validation?: {dataset:Record<string,unknown>;horizons:Record<'1h'|'4h',ValidationHorizon>}
}
export type LiveResponse = {
  schema_version:'pulse.live.v1'; asset:Symbol; received_at:string
  sentiment_score:number; sentiment_index:number; sentiment_polarity:'bullish'|'bearish'|'neutral'
  catalyst_tag:string; catalyst_method:'domain_keyword_rules'
  forecast_mode:'single_post_counterfactual_on_snapshot'; live_market_forecast:false
  snapshot_as_of:string; reference_price_at:string; reference_price:number; snapshot_age_seconds:number
  updated_features: Record<string,number|null>
  forecasts:Record<'1h'|'4h', Pick<Forecast,'upside_probability'|'downside_probability'|'feature_attribution'|'target_decision_at'|'target_reference_at'|'market_window_status'> & {
    previous_upside_probability:number; delta_probability:number
  }>
}
async function readResponse<T>(url: URL, init: RequestInit, version: string, asset: Symbol): Promise<T> {
  const response = await fetch(url, {...init, cache:'no-store'})
  if (!response.ok) throw new Error(`Pulse API ${response.status}: ${response.statusText}`)
  const value: unknown = await response.json()
  if (!value || typeof value !== 'object' || !('schema_version' in value) || !('asset' in value)
      || value.schema_version !== version || value.asset !== asset) {
    throw new Error('Unexpected Market Pulse API contract')
  }
  return value as T
}
export function getPulse(baseUrl:string, asset:Symbol, timeframe:Timeframe='24H', signal?:AbortSignal) {
  const url = new URL(`/api/v1/pulse/${asset}`,baseUrl)
  url.searchParams.set('timeframe',timeframe)
  return readResponse<PulseResponse>(url,{method:'GET',signal},'pulse.quant.v1',asset)
}
export function predictLive(baseUrl:string, asset:Symbol, text:string, signal?:AbortSignal) {
  return readResponse<LiveResponse>(new URL('/api/v1/predict/live',baseUrl),
    {method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({asset,text}),signal},'pulse.live.v1',asset)
}
