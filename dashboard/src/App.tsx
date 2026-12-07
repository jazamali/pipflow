import { Fragment, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import TradingAssistant, { type AssistantContext } from './TradingAssistant';

type IconName = 'grid' | 'chart' | 'layers' | 'signal' | 'brain' | 'bolt' | 'health' | 'book' | 'settings' | 'bell' | 'sun' | 'refresh' | 'arrow' | 'close' | 'menu' | 'check';

function Icon({ name, className = '' }: { name: IconName; className?: string }) {
  const paths: Record<IconName, string> = {
    grid: 'M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z',
    chart: 'M3 3v18h18 M6 15l4-5 4 3 6-8', layers: 'm12 3 10 5-10 5L2 8z M2 12l10 5 10-5 M2 16l10 5 10-5',
    signal: 'M4 20v-4 M9 20V11 M14 20V7 M19 20V3', brain: 'M9 4a4 4 0 0 0-6 4 4 4 0 0 0 0 7 4 4 0 0 0 6 5V4 M15 4a4 4 0 0 1 6 4 4 4 0 0 1 0 7 4 4 0 0 1-6 5V4 M6 10h3 M15 14h3',
    bolt: 'm13 2-9 12h7l-1 8 10-13h-8z', health: 'M2 12h5l3-8 4 16 3-8h5', book: 'M3 4h7l2 2 2-2h7v16h-7l-2 2-2-2H3z M12 6v16',
    settings: 'M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8 M9 3h6l1 3 3 1 2 5-2 5-3 1-1 3H9l-1-3-3-1-2-5 2-5 3-1z',
    bell: 'M5 17h14l-2-3V9a5 5 0 0 0-10 0v5z M10 21h4', sun: 'M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8 M12 1v3 M12 20v3 M1 12h3 M20 12h3 M4 4l2 2 M18 18l2 2 M4 20l2-2 M18 6l2-2',
    refresh: 'M20 8a8 8 0 1 0 0 8 M20 3v5h-5', arrow: 'M5 17 19 3 M8 3h11v11', close: 'm5 5 14 14 M5 19 19 5', menu: 'M3 6h18 M3 12h18 M3 18h18', check: 'm5 12 4 4L19 6',
  };
  return <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" className={`w-4 h-4 shrink-0 transition-transform duration-300 motion-safe:hover:rotate-12 motion-safe:hover:scale-110 ${className}`} aria-hidden="true"><path d={paths[name]} /></svg>;
}

type Candle = { timestamp_utc: string; open: number; high: number; low: number; close: number; volume: number; spread: number };
type ChartMarker = { bar: number; timestamp: string; kind: string; label: string; direction: string; detail: string; price: number | null };
type CandleFeature = {
  kind: string; label: string; direction: string; detail: string; overlay: ChartFeature;
  price: number | null; zone_low: number | null; zone_high: number | null;
};
type CandleFeatureSnapshot = { timestamp: string; features: CandleFeature[]; metrics: Record<string, number | null> };
type ReferenceSeries = { values: number[]; source: string; bias: string };
type TrendlineEnd = { bar: number; timestamp: string; price: number };
type SelectedTrendline = {
  kind: 'up' | 'down'; label: string; state: string; direction: string;
  selection_reason: string; geometry_reason: string; start: TrendlineEnd; end: TrendlineEnd;
  slope_per_bar: number; slope_label: string; bars: number; source: string;
};
type ChartGuide = {
  timeframe: string; source: string; completed_only: boolean; lookback_bars: number;
  timestamps: string[]; series: Record<string, Array<number | null>>;
  levels: Record<string, number | null>; markers: ChartMarker[]; trendline: SelectedTrendline | null;
  candle_features: Record<string, CandleFeatureSnapshot>;
};
type Poi = { kind: string; price: number; distance_atr: number; strength: number; timeframe?: string; role?: string; guideline?: string; zone_low?: number; zone_high?: number };
type TakeProfit = { label: string; ratio: number; allocation: number; price: number; instruction?: string; basis?: string; direction?: string; move_price?: number; move_percent?: number };
type ReferencePlan = {
  entry: number; stop_loss: number; take_profit: number; direction?: string; entry_type?: string;
  basis?: string; style?: string; risk_reward?: number; take_profit_ladder?: TakeProfit[];
  poi?: { kind: string; timeframe?: string; role?: string; price?: number } | null;
};
type BiasEvidence = { label: string; present: boolean; direction: string; detail: string };
type FinalCheck = { label: string; required?: boolean; passed: boolean; applicable?: boolean; detail: string };
type FinalDecision = {
  signal: 'BUY' | 'SELL' | 'HOLD'; verdict: string; summary: string; actionable: boolean;
  setup_grade?: string; setup_grade_detail?: string; failed_gates?: string[];
  proposed_signal?: string; hold_reason?: string; bias?: string;
  point_source?: string; quality_bias?: string; quality_factors?: number; required_factors?: number;
  engine?: { style?: string; selection_reason?: string; chosen_by?: string; point_source?: string; normalization?: string; sl_points?: number; risk_reward?: number; point_band?: { min: number; target: number; max: number } };
  timeframes?: Record<string, string>; checks?: FinalCheck[]; evidence?: BiasEvidence[];
};
type Analysis = {
  pair: string; label: string; timeframe: string; entry_timeframe: string; analysis_timeframe: string; bias_timeframe: string;
  timeframe_labels?: Record<string, string>; style: string; style_mode?: string; phase: string;
  signal: 'BUY' | 'SELL' | 'HOLD'; should_trade: boolean; score: number; technical: number; fundamental: number; sentiment: number;
  adx: number; news_lockout: boolean; calendar_note?: string; indicators: Record<string, number>; probabilities: Record<string, number>; reasons: string[];
  model?: ModelSummary; model_decision?: ModelDecision; model_feature_drivers?: ModelFeatureDriver[];
  server_time: string; risk: { sl_points?: number; sl_pips_display?: number; tp_pips_display?: number; display_unit?: string; risk_reward?: number; normalization?: string };
  final_decision?: FinalDecision;
  analysis: {
    bias: string; confidence: number; trend: string; trendline: string; liquidity_state: string; phase: string; reference_bias?: string;
    score?: number; quality_factors?: number;
    support?: number | null; resistance?: number | null; entry?: number | null; stop_loss?: number | null; take_profit?: number | null;
    take_profit_ladder?: TakeProfit[]; pois: Poi[]; evidence?: BiasEvidence[]; reasons?: string[];
    chart_guides?: ChartGuide;
    price_age_minutes?: number; freshness_status?: string; freshness_warning?: string; entry_basis?: string;
    entry_poi_confirmed?: boolean; entry_poi?: { kind: string; timeframe: string; role: string; zone_low: number; zone_high: number } | null;
    reference_plan?: ReferencePlan | null; reference_only?: boolean;
  };
  candles: Candle[];
  dxy_reference?: ReferenceSeries;
  recommended_setup?: RecommendedSetup | null;
};
type RecommendedSetup = {
  pair: string; timeframe?: string; bias_timeframe?: string; signal?: string; proposed_signal?: string;
  actionable?: boolean; score?: number; style?: string; failed_gates?: string[]; hold_reason?: string; setup_grade?: string;
  bias?: string; entry?: number | null; stop_loss?: number | null; take_profit?: number | null; risk_reward?: number | null; summary?: string;
};
type SignalRow = {
  pair: string; label: string; timeframe: string; bias_timeframe?: string; signal: string; bias: string; score: number; adx: number;
  technical?: number; fundamental?: number; sentiment?: number; confidence?: number; phase?: string; style?: string;
  entry?: number | null; stop_loss?: number | null; take_profit?: number | null; risk_reward?: number | null;
  reference_plan?: ReferencePlan | null; reference_only?: boolean;
  probabilities?: Record<string, number>; final_decision?: FinalDecision; news_lockout?: boolean;
  snapshot_data_status?: string;
  analysis?: { entry_poi_confirmed?: boolean; pois?: Poi[]; phase?: string; trend?: string; liquidity_state?: string; freshness_status?: string; freshness_warning?: string };
  price?: number; reference_ts?: string; price_age_minutes?: number; changePct?: number; spark?: number[]; error?: string | null;
  recommended_setup?: RecommendedSetup | null;
};
type RankedSignal = SignalRow & { smartScore: number; verdict: 'READY' | 'SIGNAL' | 'WATCH' | 'WAIT'; reasons: string[] };
type TpRule = { label: string; ratio: number; allocation: number; instruction?: string };
type ConfigData = {
  pairs: string[]; labels: Record<string, string>; featured_pairs?: string[]; timeframes?: string[]; timeframe_labels?: Record<string, string>;
  defaults?: { entry: string; analysis: string; bias: string }; entry_timeframes?: string[]; analysis_timeframes?: string[]; bias_timeframes?: string[];
  weights?: Record<string, number>; min_risk_reward?: number; style_mode?: string; styles?: string[];
  pair_stop_points_source?: Record<string, string>; pair_stop_hard_max_points?: Record<string, number>;
  crypto_atr_stop_multipliers?: Record<string, Record<string, { min: number; target: number; max: number }>>;
  stop_unit?: string; display_pip_sizes?: Record<string, number>;
  risk?: { risk_per_trade: number; daily_limit: number; weekly_limit: number; total_limit: number };
  take_profit_ladder?: TpRule[];
};
type SystemService = { name: string; status: string; score: number; detail: string };
type SystemStatus = {
  status: string; mode: string; environment: string; uptime_seconds: number; freshness_minutes: number | null;
  freshness_status?: string; freshness_warning?: string; market_closed?: boolean; datasets: number; models: number;
  services: SystemService[]; time: string;
};
type AutomationActionable = {
  pair: string; timeframe: string; label?: string; signal?: string;
  score?: number; bias?: string; liquidity_state?: string;
};
type AutomationStatus = {
  status: string; mode: string; environment: string; execution: string;
  schedule: { expression: string; cadence: string; next_run: string };
  coverage: { pairs: number; timeframes: number; scans: number; entry?: string[]; analysis?: string[]; bias?: string[] };
  alerts: { browser: boolean; telegram: boolean };
  actionable: AutomationActionable[];
  kill_switches: { label: string; limit: number; action: string }[];
  pipeline: { label: string; detail: string }[];
  time: string;
};
type JournalTrade = {
  id: number; pair: string; timeframe: string; entry_ts: string; exit_ts: string;
  entry: number; exit_price: number; pnl: number; result: string;
  side?: string; units?: number; style?: string; setup_grade?: string; broker_trade_id?: string;
  snapshot?: Record<string, any>;
};
type JournalNote = {
  id: string; created: string; pair: string; timeframe: string; bias_timeframe?: string;
  direction: 'BUY' | 'SELL' | 'HOLD'; thesis: string; invalidation: string; lesson: string;
};
type PerformanceStatus = { metrics: Record<string, number>; trades: JournalTrade[] };
type JournalSnapshot = { generated_at: string; performance: PerformanceStatus; signal_review: SignalReviewStatus };
type SignalReviewCause = { code: string; label: string; detail: string; fix: string };
type SignalReviewCounts = {
  samples: number; precision: number; recall: number; f1: number; accuracy: number;
  true_positive: number; false_positive: number; false_negative: number; true_negative: number;
};
type SignalReviewMetrics = SignalReviewCounts & {
  directional_signals: number; directional_correct: number; directional_wrong: number;
  no_trade_missed_2r: number; no_trade_avoided: number; no_direction: number; pending: number;
  recent?: SignalReviewCounts & { window: number };
  per_pair: Record<string, SignalReviewCounts>; per_style: Record<string, SignalReviewCounts>;
};
type SignalReviewRow = {
  signal_key: string; pair: string; label: string; timeframe: string; bias_timeframe?: string; reference_ts: string;
  signal: 'BUY' | 'SELL' | 'HOLD'; proposed_signal: string; status: string; outcome: string;
  correct: boolean | null; r_multiple: number; max_favorable_r: number; max_adverse_r: number;
  exit_ts: string | null; score: number; adx: number; style: string; setup_grade: string;
  actionable: boolean; entry: number | null; stop_loss: number | null; take_profit: number | null;
  probabilities: Record<string, number>; failed_gates: string[]; causes: SignalReviewCause[];
  decision_snapshot?: { signal?: string; proposed_signal?: string; summary?: string; bias?: string; quality_bias?: string; quality_factors?: number; style?: string; timeframes?: Record<string, string>; checks?: FinalCheck[]; evidence?: BiasEvidence[]; raw?: Record<string, any> };
  entry_context?: { phase?: string; liquidity_state?: string; trend?: string; pattern?: string; freshness_status?: string; point_source?: string; risk_reward?: number };
  prevention: string[]; evaluated_at: string | null;
  stage_progress?: { status: string; last_target_reached: string | null; reached_index: number; next_target: { label: string; r: number; price: number } | null; active_stop: number; exit_ts: string | null; reference_only: boolean } | null;
};
type SignalReviewStatus = {
  grading: { scanned: number; graded: number; missed_2r: number; avoided: number };
  metrics: SignalReviewMetrics; rows: SignalReviewRow[];
  trigger_metrics?: { trigger: string; matured: number; wins: number; win_rate: number | null }[];
  cause_counts: { code: string; count: number }[]; evaluated_at: string; note: string;
};
type ModelFeatureDriver = { feature: string; influence: number };
type ModelSummary = {
  available: boolean; note?: string; feature_schema_version?: string;
  label_rule?: { tp_atr: number; sl_atr: number; horizon: number };
  oos_sharpe?: number; oos_profit_factor?: number; oos_trades?: number;
  oos_window?: { start: string; end: string }; metrics?: Record<string, number>;
  calibrated?: boolean; validated?: boolean; artifact_state?: string;
  feature_drivers?: ModelFeatureDriver[];
};
type ModelDecision = {
  suggested: 'BUY' | 'HOLD' | 'SELL'; confidence: number; threshold: number;
  validated?: boolean; artifact_state?: string;
  gate_passed: boolean; used_in_final: boolean; method: string; note: string;
};
type HealthStatus = { status: string; service: string; time: string };

const nav: [string, IconName][] = [['Overview', 'grid'], ['Live Charts', 'chart'], ['Liquidity Map', 'layers'], ['Signals', 'signal'], ['Intelligence', 'brain'], ['Automation', 'bolt'], ['System Health', 'health'], ['Journal', 'book'], ['Settings', 'settings']];
const TF_LABELS: Record<string, string> = { M5: '5m', M15: '15m', H1: '1H', H4: '4H', D1: '1D', W1: '1W' };
const ENTRY_TFS = ['M5', 'M15', 'H1'];
const BIAS_TFS = ['H1', 'H4', 'D1', 'W1'];
const FALLBACK_PAIRS = ['XAU_USD', 'EUR_USD', 'GBP_USD', 'USD_JPY', 'AUD_USD', 'USD_CHF', 'BTC_USD', 'ETH_USD', 'SOL_USD', 'NAS100_USD'];
const FALLBACK_LABELS: Record<string, string> = { XAU_USD: 'Gold', EUR_USD: 'EUR/USD', GBP_USD: 'GBP/USD', USD_JPY: 'USD/JPY', AUD_USD: 'AUD/USD', USD_CHF: 'USD/CHF', BTC_USD: 'Bitcoin', ETH_USD: 'Ethereum', SOL_USD: 'Solana', NAS100_USD: 'NAS100' };
const CHART_FEATURES = ['FVG', 'OB', 'S/R', 'TL', 'SWEEP', 'E/SL/TP', 'EMA', 'OTE', 'ATR'] as const;
const MIN_VISIBLE_BARS = 20;
const MAX_VISIBLE_BARS = 300;
type ChartFeature = typeof CHART_FEATURES[number];
type ChartFocus = 'all' | 'starred' | 'clean';
const DEFAULT_OVERLAYS: ChartFeature[] = ['FVG', 'OB', 'S/R', 'TL', 'SWEEP', 'E/SL/TP', 'EMA'];
const DEFAULT_STARS: ChartFeature[] = ['TL', 'E/SL/TP'];
const loadChartFeatures = (key: string, fallback: ChartFeature[]): ChartFeature[] => {
  try {
    const raw = localStorage.getItem(key);
    if (!raw) return fallback;
    const parsed: unknown = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed.filter((value): value is ChartFeature => CHART_FEATURES.includes(value as ChartFeature)) : fallback;
  } catch { return fallback; }
};
async function getJson<T>(path: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(path, { signal, headers: { Accept: 'application/json' } });
  if (response.status === 401 && path.startsWith('/api/')) window.dispatchEvent(new Event('pipflow-auth-expired'));
  if (!response.ok || !response.headers.get('content-type')?.includes('application/json')) throw new Error('Backend unavailable');
  return response.json();
}
const tfLabel = (tf?: string) => (tf ? TF_LABELS[tf] ?? tf : '—');
const clamp = (value: number, min: number, max: number) => Math.min(max, Math.max(min, value));
const fmtPrice = (value?: number | null) => {
  if (value === undefined || value === null || Number.isNaN(value)) return '—';
  const decimals = Math.abs(value) >= 1000 ? 2 : Math.abs(value) >= 10 ? 3 : 5;
  return value.toLocaleString('en-US', { minimumFractionDigits: decimals, maximumFractionDigits: decimals });
};
const fmtPnl = (value?: number | null) => value === undefined || value === null || Number.isNaN(value) ? '—' : `${Number(value) > 0 ? '+' : ''}${Number(value).toFixed(2)}`;
const fmtTime = (value?: string | null) => value && !Number.isNaN(Date.parse(value)) ? new Date(value).toLocaleString() : '—';
const timeKey = (value: string) => Number.isNaN(Date.parse(value)) ? Number.NaN : Date.parse(value);
const changePercent = (rows: Candle[]) => {
  if (rows.length < 2) return 0;
  const first = rows[0].close, last = rows[rows.length - 1].close;
  return first ? ((last - first) / first) * 100 : 0;
};
const sparkPoints = (values: number[] | undefined, width: number, height: number) => {
  const clean = (values ?? []).filter(value => Number.isFinite(value));
  if (clean.length < 2) return '';
  const low = Math.min(...clean), high = Math.max(...clean), span = Math.max(high - low, Math.abs(high || 1) * 0.0001);
  return clean.map((value, index) => `${(index / (clean.length - 1) * width).toFixed(1)},${(height - ((value - low) / span) * height).toFixed(1)}`).join(' ');
};
const toneFor = (signal?: string) => signal === 'BUY' ? 'emerald' : signal === 'SELL' ? 'rose' : 'amber';
const poiTone = (kind: string) => /BULL|SUPPORT|TRENDLINE_UP/.test(kind) ? 'emerald' : /BEAR|RESISTANCE|TRENDLINE_DOWN/.test(kind) ? 'rose' : 'violet';
const poiColor = (kind: string) => poiTone(kind) === 'emerald' ? '#34d399' : poiTone(kind) === 'rose' ? '#fb7185' : '#a78bfa';
const overlayPoiColor = (kind: string) => {
  const value = kind.toUpperCase();
  if (value.includes('FVG')) return value.includes('BEAR') ? '#db2777' : '#f472b6';
  if (value.includes('OB')) return value.includes('BEAR') ? '#8b5cf6' : '#c084fc';
  if (value.includes('TRENDLINE_UP')) return '#e879f9';
  if (value.includes('TRENDLINE_DOWN')) return '#a855f7';
  if (value.includes('SUPPORT')) return '#f0abfc';
  if (value.includes('RESISTANCE')) return '#a78bfa';
  return '#d946ef';
};
const roleTone = (role?: string) => role === 'bias' ? 'violet' : role === 'market' ? 'blue' : 'emerald';
const roleRank = (role?: string) => role === 'bias' ? 0 : role === 'market' ? 1 : 2;
const guideDirectionColor = (direction?: string) => direction === 'BULLISH' ? '#34d399' : direction === 'BEARISH' ? '#fb7185' : '#fbbf24';
const directionTone = (direction?: string) => direction === 'BULLISH' ? 'emerald' : direction === 'BEARISH' ? 'rose' : direction === 'TARGET' ? 'violet' : 'amber';
const guideDirectionTone = (direction?: string) => direction === 'BULLISH' ? 'text-emerald-400' : direction === 'BEARISH' ? 'text-rose-400' : 'text-amber-300';
const toneText = (tone: string) => tone === 'rose' ? 'text-rose-400' : tone === 'violet' ? 'text-violet-400' : tone === 'blue' ? 'text-blue-400' : tone === 'amber' ? 'text-amber-300' : 'text-emerald-400';
const hasZone = (poi?: Poi | null) => Boolean(poi && Number(poi.zone_low) > 0 && Number(poi.zone_high) > Number(poi.zone_low));
const riskRewardOf = (row: SignalRow) => {
  if (typeof row.risk_reward === 'number' && row.risk_reward > 0) return row.risk_reward;
  const entry = Number(row.entry), stop = Number(row.stop_loss), tp = Number(row.take_profit);
  const risk = Math.abs(entry - stop);
  if (!Number.isFinite(entry) || !Number.isFinite(stop) || !Number.isFinite(tp) || risk <= 0) return 0;
  return Math.abs(tp - entry) / risk;
};
const ScanPlanCell = ({ row }: { row: SignalRow }) => {
  const ref = row.reference_plan;
  const useReference = row.entry == null && ref?.entry != null && ref?.stop_loss != null && ref?.take_profit != null;
  const levels = useReference
    ? [{ value: ref!.entry, tone: 'text-blue-400' }, { value: ref!.stop_loss, tone: 'text-rose-400' }, { value: ref!.take_profit, tone: 'text-emerald-400' }]
    : [{ value: row.entry, tone: 'text-blue-400' }, { value: row.stop_loss, tone: 'text-rose-400' }, { value: row.take_profit, tone: 'text-emerald-400' }];
  return <>
    <div>{levels.map((level, index) => <Fragment key={index}>{index > 0 && <span className="text-[var(--muted)] mx-1">/</span>}<span className={level.tone}>{fmtPrice(level.value)}</span></Fragment>)}</div>
    {useReference && <div className="text-xs mt-1 text-amber-300" title={ref?.basis ?? 'Reference watch plan from completed structure; not actionable.'}>ref · watch only{ref?.direction ? ` · ${ref.direction}` : ''}</div>}
  </>;
};
const rankSignal = (row: SignalRow): RankedSignal => {
  const decision = row.final_decision;
  const visibleSignal = decision?.actionable ? decision.signal : 'HOLD';
  const directional = visibleSignal === 'BUY' ? Number(row.score) : visibleSignal === 'SELL' ? 100 - Number(row.score) : Math.max(Number(row.score), 100 - Number(row.score));
  const confidence = Number(row.confidence ?? 0);
  const ml = Number(row.probabilities?.[visibleSignal] ?? 0);
  const adx = Number(row.adx ?? 0);
  const rr = riskRewardOf(row);
  const configured = decision?.point_source === 'configured';
  const riskSourceOk = configured || decision?.point_source === 'atr_scaled' || (decision?.point_source === 'structural_poi' && Boolean(row.analysis?.entry_poi_confirmed));
  const failed = decision?.failed_gates?.length ?? 0;
  let smartScore = 8 + confidence * .28 + Math.max(directional - 50, 0) * .28 + Math.min(adx, 60) * .12 + ml * 14 + (rr >= 2 ? 8 : 0) + (riskSourceOk ? 6 : -7) - Math.min(failed, 5) * 2.5;
  if (decision?.actionable) smartScore += 35;
  smartScore = clamp(Math.round(smartScore), 0, 100);
  const verdict: RankedSignal['verdict'] = decision?.actionable ? 'READY' : smartScore >= 55 ? 'WATCH' : 'WAIT';
  const reasons: string[] = [];
  if (decision?.actionable) reasons.push('Backend actionable');
  if (confidence >= 50) reasons.push(`${row.bias.toLowerCase()} bias · ${decision?.quality_factors ?? 0} agreeing factors`);
  if (adx >= 40) reasons.push(`ADX ${Math.round(adx)} trend strength`);
  if (rr >= 2) reasons.push('Exact 2R plan');
  reasons.push(configured ? 'Configured SL points' : decision?.point_source === 'atr_scaled' ? 'ATR-scaled crypto stop' : riskSourceOk ? 'Confirmed structural POI stop' : 'SL range pending');
  if (failed) reasons.push(`${failed} gate${failed > 1 ? 's' : ''} pending`);
  return { ...row, signal: visibleSignal, smartScore, verdict, reasons };
};
const PAIR_KEY = 'soko-pair';
const ENTRY_TF_KEY = 'soko-entry-tf';
const BIAS_TF_KEY = 'soko-bias-tf';
const PAGE_KEY = 'soko-workspace-page';
const initialPage = () => {
  try {
    const params = new URLSearchParams(window.location.search);
    const requested = (params.get('page') ?? '').toLowerCase();
    const requestedPage = nav.find(([name]) => name.toLowerCase().replace(/\s+/g, '-') === requested)?.[0];
    if (requestedPage) return requestedPage;
    // Pair/timeframe links are agent scan links: land directly on the complete
    // scan board while preserving the requested chart selection.
    if (params.has('pair') || params.has('tf') || params.has('bias')) return 'Signals';
    const stored = sessionStorage.getItem(PAGE_KEY);
    if (stored && nav.some(([name]) => name === stored)) return stored;
  } catch { /* use the standard landing page */ }
  return 'Overview';
};
const initialPair = () => {
  try {
    const params = new URLSearchParams(window.location.search);
    const requested = params.get('pair');
    if (requested && FALLBACK_PAIRS.includes(requested)) return requested;
    const stored = localStorage.getItem(PAIR_KEY);
    return stored && FALLBACK_PAIRS.includes(stored) ? stored : 'XAU_USD';
  } catch { return 'XAU_USD'; }
};
const initialEntryTf = () => {
  try {
    const params = new URLSearchParams(window.location.search);
    const requested = params.get('tf') ?? localStorage.getItem(ENTRY_TF_KEY);
    return requested && ENTRY_TFS.includes(requested) ? requested : 'M15';
  } catch { return 'M15'; }
};
const initialBiasTf = () => {
  try {
    const params = new URLSearchParams(window.location.search);
    const requested = params.get('bias') ?? localStorage.getItem(BIAS_TF_KEY);
    return requested && BIAS_TFS.includes(requested) ? requested : 'H1';
  } catch { return 'H1'; }
};
const JOURNAL_NOTES_KEY = 'soko-journal-notes';
const loadJournalNotes = (): JournalNote[] => {
  try {
    const raw = localStorage.getItem(JOURNAL_NOTES_KEY);
    if (raw) {
      const parsed: unknown = JSON.parse(raw);
      if (Array.isArray(parsed)) {
        return parsed.filter(note => note && typeof note === 'object' && typeof note.id === 'string' && typeof note.thesis === 'string') as JournalNote[];
      }
    }
    const legacy = localStorage.getItem('soko-journal')?.trim();
    if (legacy) {
      return [{ id: 'legacy', created: new Date().toISOString(), pair: 'XAU_USD', timeframe: 'M15', bias_timeframe: 'H1', direction: 'HOLD', thesis: legacy, invalidation: '', lesson: '' }];
    }
  } catch { /* local storage may be unavailable */ }
  return [];
};

function Badge({ children, color = 'emerald' }: { children: React.ReactNode; color?: string }) {
  const colors: Record<string, string> = { emerald: 'text-emerald-300 bg-emerald-400/10 border-emerald-400/20', amber: 'text-amber-300 bg-amber-400/10 border-amber-400/20', rose: 'text-rose-300 bg-rose-400/10 border-rose-400/20', violet: 'text-violet-300 bg-violet-400/10 border-violet-400/20', blue: 'text-blue-300 bg-blue-400/10 border-blue-400/20', gray: 'text-[var(--muted)] bg-[var(--hover)] border-[var(--line)]' };
  return <span className={`inline-flex items-center gap-1.5 rounded border px-2 py-1 text-xs font-medium whitespace-nowrap ${colors[color]}`}>{children}</span>;
}
function Panel({ title, note, right, children, className = '' }: { title: string; note?: string; right?: React.ReactNode; children: React.ReactNode; className?: string }) {
  return <section className={`chart-enter min-w-0 rounded-lg border border-[var(--line)] bg-[var(--panel)] transition-all duration-300 hover:border-pink-400/20 hover:shadow-[0_10px_30px_-26px_#ec489980] ${className}`}><div className="flex items-center justify-between gap-2 px-4 py-3 border-b border-[var(--line)]"><div className="flex min-w-0 items-center gap-2"><h2 className="truncate text-sm font-semibold tracking-tight">{title}</h2>{note && <span className="hidden text-xs text-[var(--muted)] sm:inline">{note}</span>}</div>{right && <div className="flex shrink-0 items-center gap-2">{right}</div>}</div>{children}</section>;
}
function EvidenceMindmap({ evidence, signal, reasons }: { evidence: BiasEvidence[]; signal: string; reasons: string[] }) {
  const [selectedIndex, setSelectedIndex] = useState(0);
  const nodes = evidence.slice(0, 8);
  const selected = evidence[Math.min(selectedIndex, Math.max(0, evidence.length - 1))];
  const appliedCount = evidence.filter(item => item.present).length;
  const share = appliedCount ? 100 / appliedCount : 0;
  const selectedShare = selected?.present ? share : 0;
  const colorFor = (item: BiasEvidence) => !item.present ? '#64748b' : item.direction === 'BULLISH' ? '#34d399' : item.direction === 'BEARISH' ? '#fb7185' : '#a78bfa';
  const shortLabel = (label: string) => ({
    'Liquidity hunt / sweep': 'Liquidity / sweep',
    'Market structure / BOS / ChoCH': 'Structure · BOS / ChoCH',
    'Chart shape (W / M / V / wedge)': 'Chart pattern',
    'POI (FVG / OB / support / resistance)': 'POI alignment',
    'Trend line break / retest': 'Trend line',
    'Candle body closure': 'Candle close',
  }[label] ?? label);
  const allNodes = evidence.map((item, index) => ({ item, index }));
  return <div className="space-y-4 p-4">
    <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_280px]">
      <section className="min-w-0 rounded-xl border border-[var(--line)] bg-[var(--bg)] p-3 sm:p-4" aria-label="Completed-candle evidence inputs">
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2"><div><div className="text-[10px] font-bold uppercase tracking-[.16em] text-pink-400">Evidence inputs</div><div className="mt-1 text-xs text-[var(--muted)]">Select a factor to inspect its completed-candle evidence.</div></div><Badge color="violet">{appliedCount} / {evidence.length} applied</Badge></div>
        {nodes.length ? <div className="grid gap-2 sm:grid-cols-2">
          {allNodes.map(({ item, index }) => {
            const color = colorFor(item);
            const chosen = selectedIndex === index;
            return <button key={`${item.label}-${index}`} type="button" aria-pressed={chosen} onClick={() => setSelectedIndex(index)} className={`group relative min-w-0 overflow-hidden rounded-lg border p-3 text-left transition-all duration-200 hover:-translate-y-0.5 hover:shadow-lg focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-pink-400/70 ${chosen ? 'border-pink-400/50 bg-pink-400/[.06]' : 'border-[var(--line)] bg-[var(--panel)] hover:border-[var(--line)]'}`} style={{ animationDelay: `${index * 35}ms` }}>
              <div className="flex min-w-0 items-start justify-between gap-2"><div className="min-w-0"><div className="truncate text-sm font-semibold">{shortLabel(item.label)}</div><div className="mt-1 text-[10px] font-bold uppercase tracking-wide" style={{ color }}>{item.present ? item.direction : 'NOT DETECTED'}</div></div><span className="shrink-0 rounded-md px-2 py-1 text-[10px] font-bold tabular-nums" style={{ color, backgroundColor: `${color}18` }}>{item.present ? `${share.toFixed(0)}%` : '—'}</span></div>
              <div className="mt-2 truncate text-[11px] text-[var(--muted)]">{item.present ? item.detail : 'No completed-candle input applied'}</div>
            </button>;
          })}
        </div> : <div className="rounded-lg border border-dashed border-[var(--line)] px-4 py-8 text-center text-sm text-[var(--muted)]">Waiting for completed-candle evidence…</div>}
        <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1 border-t border-[var(--line)] pt-3 text-[10px] text-[var(--muted)]"><span className="text-emerald-400">● Bullish</span><span className="text-rose-400">● Bearish</span><span className="text-violet-400">● Neutral</span><span className="text-slate-400">● Not detected</span></div>
      </section>
      <aside className="flex min-w-0 flex-col gap-3">
        <div className="relative overflow-hidden rounded-xl border border-pink-400/30 bg-gradient-to-br from-pink-500/[.12] via-[var(--panel)] to-violet-500/[.08] p-4 shadow-[0_12px_36px_-28px_#ec4899]">
          <div className="absolute -right-10 -top-12 h-32 w-32 rounded-full bg-pink-400/10 blur-2xl" />
          <div className="relative"><div className="flex items-center justify-between gap-2"><div className="text-[10px] font-bold uppercase tracking-[.16em] text-pink-400">Final decision</div><span className="h-2 w-2 animate-pulse rounded-full bg-pink-400" /></div><div className="mt-5 text-4xl font-black tracking-tight">{signal || '—'}</div><div className="mt-1 text-xs text-[var(--muted)]">Backend finalizer output</div><div className="mt-5 rounded-lg border border-[var(--line)] bg-[var(--bg)]/70 p-3"><div className="flex items-center justify-between text-xs"><span className="text-[var(--muted)]">Evidence applied</span><b className="tabular-nums">{appliedCount} / {evidence.length}</b></div><div className="mt-2 flex h-2 gap-1">{evidence.map((item, index) => <span key={`${item.label}-${index}`} className="flex-1 rounded-full" style={{ backgroundColor: item.present ? colorFor(item) : 'var(--line)' }} />)}</div></div></div>
        </div>
        <div className="min-w-0 rounded-xl border border-[var(--line)] bg-[var(--bg)] p-4">
          <div className="flex items-center justify-between gap-2"><div className="text-[10px] font-bold uppercase tracking-[.14em] text-[var(--muted)]">Selected evidence</div>{selected && <Badge color={!selected.present ? 'gray' : selected.direction === 'BULLISH' ? 'emerald' : selected.direction === 'BEARISH' ? 'rose' : 'violet'}>{selected.present ? selected.direction : 'ABSENT'}</Badge>}</div>
          <div className="mt-2 text-sm font-bold">{selected?.label ?? 'Evidence loading'}</div><p className="mt-1 min-h-10 text-xs leading-relaxed text-[var(--muted)]">{selected?.detail ?? 'Evidence appears after completed-candle analysis returns.'}</p>
          <div className="mt-3 flex items-end justify-between gap-2 border-t border-[var(--line)] pt-3"><div><div className="text-[10px] uppercase tracking-wide text-[var(--muted)]">Equal input share</div><div className="mt-1 text-2xl font-black tabular-nums" style={{ color: selected ? colorFor(selected) : undefined }}>{selected?.present ? `${selectedShare.toFixed(0)}%` : '—'}</div></div><div className="max-w-[130px] text-right text-[10px] leading-relaxed text-[var(--muted)]">of detected inputs<br />not model weights</div></div>
          <div className="mt-2 h-2 overflow-hidden rounded-full bg-[var(--line)]"><div className="h-full rounded-full transition-all duration-500" style={{ width: `${selectedShare}%`, backgroundColor: selected ? colorFor(selected) : '#64748b' }} /></div>
        </div>
      </aside>
    </div>
    <details className="rounded-lg border border-[var(--line)] bg-[var(--bg)] px-3 py-2 text-xs text-[var(--muted)]"><summary className="min-h-6 cursor-pointer font-semibold">Backend reasoning trace · {reasons.length}</summary><ul className="mt-2 list-disc space-y-1 pl-5">{reasons.map((reason, index) => <li key={`${reason}-${index}`}>{reason}</li>)}</ul>{!reasons.length && <p className="mt-2">No reasoning trace returned yet.</p>}</details>
  </div>;
}
function Ring({ value, label }: { value: number; label: string }) {
  const bounded = clamp(Math.round(value || 0), 0, 100);
  return <div className="relative h-24 w-24 shrink-0" title={`${label}: ${bounded}%`}><svg viewBox="0 0 80 80" className="h-full w-full -rotate-90 overflow-visible" role="img" aria-label={`${label}: ${bounded} percent`}><circle cx="40" cy="40" r="32" fill="none" stroke="var(--line)" strokeWidth="8" /><circle className="chart-ring score-ring" cx="40" cy="40" r="32" fill="none" stroke="#ec4899" strokeWidth="8" strokeDasharray={`${bounded * 2.011} 201.1`} strokeLinecap="round" /></svg><div className="absolute inset-0 flex flex-col items-center justify-center"><b className="text-2xl font-extrabold tabular-nums tracking-tight">{bounded}<span className="text-sm font-bold text-[var(--muted)]">%</span></b><span className="text-[11px] font-semibold uppercase tracking-wide text-[var(--muted)]">{label}</span></div></div>;
}
function SetupPath({ direction, targets, reference }: { direction: string; targets: TakeProfit[]; reference: boolean }) {
  const sign = direction === 'SELL' ? -1 : 1;
  const entryX = 400;
  const stopX = entryX - sign * 65;
  const stopSide = direction === 'SELL' ? 'above entry' : 'below entry';
  const points = targets.map(target => ({ ...target, x: entryX + sign * Number(target.ratio) * 65 }));
  const minX = Math.min(stopX, ...points.map(point => point.x), entryX);
  const maxX = Math.max(stopX, ...points.map(point => point.x), entryX);
  return <div className="chart-enter rounded-lg border border-[var(--line)] bg-gradient-to-r from-rose-400/[.045] via-[var(--bg)] to-emerald-400/[.055] px-3 pb-2 pt-3">
    <div className="flex items-center justify-between gap-2"><div className="text-[10px] uppercase tracking-[.1em] text-[var(--muted)]">Risk / target path</div><span className="rounded-full border border-[var(--line)] px-2 py-0.5 text-[10px] text-[var(--muted)]">{reference ? 'WATCH ONLY' : 'COMPLETED-CANDLE PLAN'}</span></div>
    <svg viewBox={`0 0 800 92`} preserveAspectRatio="none" className="mt-2 h-20 w-full" role="img" aria-label={`${direction} setup path: stop ${stopSide}, targets progress by risk multiples`}>
      <line x1={minX - 18} y1="42" x2={maxX + 18} y2="42" stroke="var(--line)" strokeWidth="4" strokeLinecap="round" />
      <line className="path-reveal" x1={entryX} y1="42" x2={stopX} y2="42" stroke="#fb7185" strokeWidth="4" strokeLinecap="round" />
      {points.length > 0 && <line className="path-reveal" style={{ animationDelay: '120ms' }} x1={entryX} y1="42" x2={points[points.length - 1].x} y2="42" stroke="#34d399" strokeWidth="4" strokeLinecap="round" />}
      <circle cx={entryX} cy="42" r="6" fill="#60a5fa" stroke="var(--panel)" strokeWidth="2" />
      <text x={entryX} y="16" fill="#93c5fd" textAnchor="middle" fontSize="10" fontWeight="600">ENTRY</text>
      <circle cx={stopX} cy="42" r="5" fill="#fb7185" stroke="var(--panel)" strokeWidth="2" />
      <text x={stopX} y="16" fill="#fda4af" textAnchor="middle" fontSize="9">SL</text>
      {points.map((point, index) => <g key={`${point.label}-${point.ratio}`} className="chart-enter" style={{ animationDelay: `${180 + index * 90}ms` }}><circle cx={point.x} cy="42" r={index === 1 ? 5 : 4} fill={index === 1 ? '#34d399' : '#86efac'} stroke="var(--panel)" strokeWidth="2" /><text x={point.x} y="72" fill={index === 1 ? '#6ee7b7' : 'var(--muted)'} textAnchor="middle" fontSize="9">{point.ratio}R</text></g>)}
      <text x={minX - 18} y="88" fill="var(--muted)" textAnchor="start" fontSize="8">{direction === 'SELL' ? 'TARGETS' : 'STOP'}</text>
      <text x={maxX + 18} y="88" fill="var(--muted)" textAnchor="end" fontSize="8">{direction === 'SELL' ? 'STOP' : 'TARGETS'}</text>
    </svg>
  </div>;
}
function SignalReviewPanel({ review, compact = false, onReplay }: { review: SignalReviewStatus | null; compact?: boolean; onReplay: (row: SignalReviewRow) => void }) {
  const label = 'text-xs uppercase tracking-[.1em] text-[var(--muted)]';
  const metrics = review?.metrics;
  const rows = review?.rows ?? [];
  const directional = rows.filter(row => row.signal === 'BUY' || row.signal === 'SELL');
  const maturedDirectional = directional.filter(row => row.status === 'MATURED' && row.correct !== null);
  const pendingDirectional = directional.filter(row => row.status === 'PENDING');
  const directionWins = maturedDirectional.filter(row => row.correct === true).length;
  const directionalWinRate = maturedDirectional.length ? directionWins / maturedDirectional.length * 100 : null;
  const recentDirectional = [...maturedDirectional].sort((a, b) => Date.parse(b.reference_ts) - Date.parse(a.reference_ts)).slice(0, 20);
  const recentDirectionalWinRate = recentDirectional.length ? recentDirectional.filter(row => row.correct === true).length / recentDirectional.length * 100 : null;
  const averageDirectionalR = maturedDirectional.length ? maturedDirectional.reduce((total, row) => total + Number(row.r_multiple || 0), 0) / maturedDirectional.length : null;
  const weeklyOutcomes = new Map<string, { calls: number; wins: number; r: number }>();
  maturedDirectional.forEach(row => {
    const day = new Date(row.reference_ts);
    if (Number.isNaN(day.getTime())) return;
    day.setUTCDate(day.getUTCDate() - ((day.getUTCDay() + 6) % 7));
    const week = day.toISOString().slice(0, 10);
    const item = weeklyOutcomes.get(week) ?? { calls: 0, wins: 0, r: 0 };
    item.calls += 1;
    if (row.correct) item.wins += 1;
    item.r += Number(row.r_multiple || 0);
    weeklyOutcomes.set(week, item);
  });
  const weeklyRows = Array.from(weeklyOutcomes.entries()).sort((a, b) => b[0].localeCompare(a[0]));
  const timeframeOutcomes = ['M5', 'M15', 'H1'].map(timeframe => {
    const matured = maturedDirectional.filter(row => row.timeframe === timeframe);
    const wins = matured.filter(row => row.correct === true).length;
    const pending = pendingDirectional.filter(row => row.timeframe === timeframe).length;
    const totalR = matured.reduce((total, row) => total + Number(row.r_multiple || 0), 0);
    return { timeframe, calls: matured.length, wins, losses: matured.length - wins, pending, averageR: matured.length ? totalR / matured.length : null };
  });
  const pairOutcomes = FALLBACK_PAIRS.map(pair => {
    const matured = maturedDirectional.filter(row => row.pair === pair);
    const wins = matured.filter(row => row.correct === true).length;
    const losses = matured.length - wins;
    const pending = pendingDirectional.filter(row => row.pair === pair).length;
    const avgR = matured.length ? matured.reduce((sum, row) => sum + Number(row.r_multiple || 0), 0) / matured.length : null;
    return { pair, label: matured[0]?.label ?? pair.replace(/_/g, '/'), calls: matured.length, wins, losses, pending, winRate: matured.length ? wins / matured.length * 100 : null, avgR };
  });
  const pairChartMax = Math.max(1, ...pairOutcomes.map(item => item.calls));
  const winShare = maturedDirectional.length ? directionWins / maturedDirectional.length : 0;
  const lossShare = maturedDirectional.length ? 1 - winShare : 0;
  const outcomeTone = (row: SignalReviewRow) => row.correct === true ? 'text-emerald-300' : row.correct === false ? 'text-rose-300' : row.status === 'PENDING' ? 'text-amber-300' : 'text-[var(--muted)]';
  const cards: [string, string, string][] = [
    ['BUY/SELL win rate', directionalWinRate === null ? '—' : `${directionalWinRate.toFixed(1)}%`, 'text-emerald-300'],
    ['Recent 20 win rate', recentDirectionalWinRate === null ? '—' : `${recentDirectionalWinRate.toFixed(1)}%`, 'text-violet-300'],
    ['Matured BUY/SELL', String(maturedDirectional.length), 'text-[var(--text)]'],
    ['Wins / losses', `${directionWins} / ${maturedDirectional.length - directionWins}`, 'text-[var(--text)]'],
    ['Pending BUY/SELL', String(pendingDirectional.length), 'text-amber-300'],
    ['Average reference R', averageDirectionalR === null ? '—' : `${averageDirectionalR.toFixed(2)}R`, 'text-blue-300'],
  ];
  const grading = review?.grading;
  return <Panel title="Passed-signal review" note="LATER COMPLETED CANDLES ONLY" right={<div className="flex items-center gap-2">{grading ? <span className="hidden sm:inline text-xs text-[var(--muted)]">{grading.scanned} checked · {grading.graded} newly graded</span> : null}<Badge color={metrics?.directional_signals ? 'emerald' : 'gray'}>{metrics?.directional_signals ?? 0} matured BUY/SELL</Badge></div>} className="col-span-12">
    {!review && <div className="px-4 py-6 text-sm text-[var(--muted)]">Loading completed-candle signal review…</div>}
    <div className="grid gap-3 p-4 sm:grid-cols-3 xl:grid-cols-6">{cards.map(([name, value, color]) => <div key={name} className="rounded-md border border-[var(--line)] bg-[var(--bg)] p-3"><div className="text-xs uppercase tracking-[.1em] text-[var(--muted)]">{name}</div><div className={`mt-2 text-xl font-semibold ${color}`}>{value}</div></div>)}</div>
    {review && <div className="mx-4 mb-4 rounded-md border border-[var(--line)] bg-[var(--bg)] px-3 py-2 text-xs text-[var(--muted)]">Only finalized BUY/SELL calls appear as signal rows or count toward win rate. Counterfactual HOLD reviews remain separate: <span className="text-amber-300">{metrics?.no_trade_missed_2r ?? 0} missed 2R</span> · <span className="text-emerald-300">{metrics?.no_trade_avoided ?? 0} avoided loss</span>.</div>}
    {review?.trigger_metrics && <div className="mx-4 mb-4 rounded-md border border-[var(--line)] bg-[var(--bg)] p-3"><div className="text-xs font-medium">Trigger outcomes · matured actionable calls</div><div className="mt-2 grid gap-2 sm:grid-cols-3">{review.trigger_metrics.map(item => <div key={item.trigger} className="flex justify-between gap-3 text-xs"><span className="text-[var(--muted)]">{item.trigger} · {item.matured} calls</span><span className="text-emerald-300">{item.win_rate === null ? '—' : `${item.win_rate.toFixed(1)}%`} ({item.wins} wins)</span></div>)}</div><p className="mt-2 text-[10px] text-[var(--muted)]">Triggers can overlap. Small samples are descriptive and do not establish predictive performance.</p></div>}
    <div className="grid gap-4 border-t border-[var(--line)] p-4 xl:grid-cols-[minmax(0,1.7fr)_minmax(260px,.8fr)]">
      <section className="min-w-0 rounded-md border border-[var(--line)] bg-[var(--bg)] p-4">
        <div className="flex flex-wrap items-start justify-between gap-2"><div><div className={label}>Outcome by market</div><p className="mt-1 text-xs text-[var(--muted)]">Loaded matured calls · bar length = sample size (max {pairChartMax}) · color split = win/loss share</p></div><div className="flex gap-3 text-[10px] text-[var(--muted)]"><span><i className="mr-1 inline-block h-2 w-2 rounded-full bg-emerald-400" />TP2 wins</span><span><i className="mr-1 inline-block h-2 w-2 rounded-full bg-rose-400" />Stops / time limit</span></div></div>
        <div className="mt-4 space-y-2">{pairOutcomes.map((item, index) => <div key={item.pair} className="chart-enter grid grid-cols-[minmax(74px,115px)_minmax(0,1fr)_minmax(112px,160px)] items-center gap-3 rounded-md px-2 py-2 text-xs transition-colors hover:bg-[var(--hover)]" style={{ animationDelay: `${index * 55}ms` }}><div className="truncate font-medium" title={item.pair}>{item.label}</div><div className="h-3 overflow-hidden rounded-full bg-[var(--line)]" role="img" aria-label={`${item.label}: ${item.calls} matured, ${item.wins} wins, ${item.losses} losses`}><div className={`flex h-full ${item.calls ? 'chart-grow' : ''}`} style={{ width: item.calls ? `${Math.max(4, item.calls / pairChartMax * 100)}%` : '100%', animationDelay: `${index * 65}ms` }}><div className="h-full bg-emerald-400" style={{ width: item.calls ? `${item.wins / item.calls * 100}%` : '0%' }} /><div className="h-full bg-rose-400" style={{ width: item.calls ? `${item.losses / item.calls * 100}%` : '0%' }} /></div></div><div className="text-right tabular-nums"><div className="text-[var(--text)]">{item.calls ? `${item.calls} calls · ${item.winRate?.toFixed(0)}%` : 'No sample'}</div><div className="mt-0.5 text-[10px] text-[var(--muted)]">{item.calls ? `${item.wins}W · ${item.losses}L · ${item.avgR! >= 0 ? '+' : ''}${item.avgR!.toFixed(2)}R avg` : item.pending ? `${item.pending} pending` : 'Waiting for grades'}{item.calls && item.pending > 0 ? ` · ${item.pending} pending` : ''}</div></div></div>)}</div>
        {!maturedDirectional.length && <p className="mt-4 rounded border border-dashed border-[var(--line)] px-3 py-2 text-xs text-[var(--muted)]">{review ? 'No matured BUY/SELL outcomes yet. The market rows are shown as empty baselines; win rates will appear only after later completed candles grade calls.' : 'Loading completed-candle outcome data…'}</p>}
      </section>
      <section className="flex min-w-0 flex-col rounded-md border border-[var(--line)] bg-[var(--bg)] p-4">
        <div className={label}>Win / loss mix</div><div className="mt-1 text-xs text-[var(--muted)]">Across {maturedDirectional.length} matured calls</div>
        <div className="flex flex-1 flex-wrap items-center justify-center gap-5 py-4">
          <div className="relative h-32 w-32 shrink-0"><svg viewBox="0 0 100 100" className="h-full w-full -rotate-90" role="img" aria-label={maturedDirectional.length ? `${directionWins} wins and ${maturedDirectional.length - directionWins} losses` : 'No matured outcome data'}><circle cx="50" cy="50" r="38" fill="none" stroke="var(--line)" strokeWidth="12" />{maturedDirectional.length > 0 && <><circle className="chart-ring" cx="50" cy="50" r="38" fill="none" stroke="#f472b6" strokeWidth="12" strokeDasharray={`${winShare * 239} 239`} /><circle className="chart-ring" cx="50" cy="50" r="38" fill="none" stroke="#be185d" strokeWidth="12" strokeDasharray={`${lossShare * 239} 239`} strokeDashoffset={`${-winShare * 239}`} style={{ animationDelay: '180ms' }} /></>}</svg><div className="absolute inset-0 flex flex-col items-center justify-center"><b className="text-xl">{maturedDirectional.length ? `${directionWins}/${maturedDirectional.length}` : '—'}</b><span className="text-[10px] text-[var(--muted)]">wins</span></div></div>
          <div className="space-y-2 text-xs"><div><span className="text-emerald-300">{directionWins} wins</span><span className="ml-2 text-[var(--muted)]">TP2 before stop</span></div><div><span className="text-rose-300">{maturedDirectional.length - directionWins} losses</span><span className="ml-2 text-[var(--muted)]">stop / time limit</span></div><div><span className="text-amber-300">{pendingDirectional.length} pending</span><span className="ml-2 text-[var(--muted)]">excluded above</span></div></div>
        </div>
        <p className="border-t border-[var(--line)] pt-3 text-[10px] leading-relaxed text-[var(--muted)]">Reference grades from completed candles, not broker fills. Compare both sample size and average R before judging a market.</p>
      </section>
    </div>
    <div className="overflow-x-auto border-t border-[var(--line)]"><table className="w-full min-w-[1040px] text-left text-sm"><thead className="text-xs text-[var(--muted)]"><tr>{['Market / TF', 'Signal time', 'Call · direction check', 'Entry · SL · TP2', 'Result · reference R', 'Confluence · outcome cause'].map(head => <th key={head} className="font-normal px-3 py-3">{head}</th>)}</tr></thead><tbody>{directional.slice(0, compact ? 5 : directional.length).map(row => { const cause = row.causes[0]; const snapshot = row.decision_snapshot; const raw = snapshot?.raw ?? {}; const probs = row.probabilities ?? {}; const poiCheck = snapshot?.checks?.find(check => /POI tap \+ rejection/i.test(check.label)); const bias = snapshot?.bias ?? 'NEUTRAL'; const outcomeName = row.status === 'PENDING' ? 'PENDING' : row.correct ? `WIN · ${row.outcome.replace(/_/g, ' ')}` : row.outcome === 'SL' ? 'LOSS · STOP' : row.outcome === 'TIME_EXPIRY' ? 'LOSS · TP2 NOT REACHED' : `LOSS · ${row.outcome.replace(/_/g, ' ')}`; const biasAligned = (row.signal === 'BUY' && bias === 'BULLISH') || (row.signal === 'SELL' && bias === 'BEARISH'); return <Fragment key={row.signal_key}><tr className="border-t border-[var(--line)] align-top"><td className="px-3 py-3"><div className="font-medium">{row.label}</div><div className="text-xs text-[var(--muted)]">{tfLabel(row.timeframe)} entry · {row.style || 'auto'} · {row.setup_grade || '—'}</div></td><td className="px-3 py-3 text-xs text-[var(--muted)]">{fmtTime(row.reference_ts)}<div className="mt-1">{row.exit_ts ? `Graded ${fmtTime(row.exit_ts)}` : 'Waiting for later closes'}</div></td><td className="px-3 py-3"><Badge color={row.signal === 'BUY' ? 'emerald' : row.signal === 'SELL' ? 'rose' : 'amber'}>{row.signal}</Badge><div className="mt-1 text-xs font-medium">{bias} bias · {biasAligned ? 'aligned' : 'counter/neutral'}</div><div className={`mt-1 text-xs ${poiCheck?.passed ? 'text-emerald-300' : 'text-amber-300'}`}>{poiCheck ? poiCheck.passed ? 'POI rejection confirmed' : 'POI rejection not confirmed' : row.actionable ? 'Final confirmation passed' : 'No actionable confirmation'}</div></td><td className="px-3 py-3 font-mono text-xs"><div><span className="text-blue-300">{fmtPrice(row.entry)}</span><span className="text-[var(--muted)]"> · </span><span className="text-rose-300">{fmtPrice(row.stop_loss)}</span></div><div className="mt-1 text-emerald-300">TP2 {fmtPrice(row.take_profit)}</div></td><td className={`px-3 py-3 ${outcomeTone(row)}`}><div className="font-medium">{outcomeName}</div><div className="text-xs text-[var(--muted)]">{row.status === 'PENDING' ? `pending · ${Number(row.r_multiple || 0).toFixed(2)}R` : row.outcome === 'TIME_EXPIRY' ? `window-close reference · ${Number(row.r_multiple || 0).toFixed(2)}R` : `graded · ${Number(row.r_multiple || 0).toFixed(2)}R`}</div><div className="mt-1 text-xs text-[var(--muted)]">MFE {Number(row.max_favorable_r || 0).toFixed(1)}R · MAE {Number(row.max_adverse_r || 0).toFixed(1)}R</div></td><td className="px-3 py-3 text-xs"><div className="font-medium">{cause?.label ?? 'Awaiting completed candles'}</div><div className="mt-1 max-w-[220px] text-[var(--muted)]">{cause?.detail ?? 'Outcome pending its review window.'}</div><details className="mt-2"><summary className="cursor-pointer text-violet-300">What the agent saw</summary><button onClick={() => onReplay(row)} className="ml-3 min-h-8 rounded border border-violet-400/25 px-2 text-[10px] text-violet-300 hover:bg-violet-400/10">Replay signal candle ↗</button><div className="mt-2 max-w-lg whitespace-normal rounded border border-[var(--line)] bg-[var(--bg)] p-3 leading-relaxed"><div className="font-medium text-[var(--text)]">Frozen entry-time call: {snapshot?.signal ?? row.signal} · {snapshot?.summary || 'Saved decision summary unavailable.'}</div><div className="mt-2">{bias} bias · {row.entry_context?.trend ?? raw.trend ?? 'trend unknown'} · {row.entry_context?.phase ?? 'phase unknown'} · {row.entry_context?.liquidity_state ?? raw.liquidity ?? 'liquidity unknown'}</div><div className="mt-1 text-[var(--muted)]">Score {Number(row.score).toFixed(1)} · ADX {Number(row.adx).toFixed(1)} · ML B/H/S {Number(probs.BUY ?? 0).toFixed(0)}/{Number(probs.HOLD ?? 0).toFixed(0)}/{Number(probs.SELL ?? 0).toFixed(0)}%</div><div className="mt-1 text-[var(--muted)]">Technical {raw.technical ?? '—'} · macro {raw.fundamental ?? '—'} · sentiment {raw.sentiment ?? '—'}</div>{(snapshot?.checks ?? []).map(check => <div key={check.label} className="mt-1"><span className={check.passed ? 'text-emerald-300' : 'text-amber-300'}>{check.passed ? 'PASS' : 'WAIT'}</span> · {check.label}: {check.detail}</div>)}{row.failed_gates.length > 0 && <div className="mt-2 text-amber-300">Failed gates: {row.failed_gates.join(' · ')}</div>}<div className="mt-2 border-t border-[var(--line)] pt-2 text-emerald-300">{cause?.fix ?? row.prevention[0] ?? 'Continue reviewing outcomes against the original evidence.'}</div><div className="mt-2 text-[10px] text-[var(--muted)]">Entry-time snapshot only · later candles were used for the result, never for the recorded call.</div></div></details></td></tr></Fragment>; })}</tbody></table>{!directional.length && <div className="px-4 py-8 text-center text-sm text-[var(--muted)]">No finalized BUY/SELL signals recorded yet. HOLD decisions are excluded from this trade history.</div>}</div>
    <div className="border-t border-[var(--line)] px-4 py-4"><div className={label}>BUY/SELL outcomes by entry timeframe</div><div className="mt-1 text-xs text-[var(--muted)]">Matured calls only · TP2 before stop is a win · a completed holding window without TP2 is a loss for signal accuracy. Pending calls are excluded from win rate.</div><div className="mt-2 overflow-x-auto"><table className="w-full min-w-[620px] text-left text-xs"><thead className="text-[var(--muted)]"><tr>{['Entry timeframe', 'Matured calls', 'Wins / losses', 'Win rate', 'Avg reference R', 'Pending'].map(head => <th key={head} className="py-2 pr-4 font-normal">{head}</th>)}</tr></thead><tbody>{timeframeOutcomes.map(item => <tr key={item.timeframe} className="border-t border-[var(--line)]"><td className="py-2 pr-4 font-medium">{tfLabel(item.timeframe)}</td><td className="pr-4">{item.calls}</td><td className="pr-4"><span className="text-emerald-300">{item.wins}</span><span className="text-[var(--muted)]"> / </span><span className="text-rose-300">{item.losses}</span></td><td className="pr-4">{item.calls ? `${(item.wins / item.calls * 100).toFixed(1)}%` : '—'}</td><td className={item.averageR === null ? 'pr-4 text-[var(--muted)]' : item.averageR >= 0 ? 'pr-4 text-emerald-300' : 'pr-4 text-rose-300'}>{item.averageR === null ? '—' : `${item.averageR.toFixed(2)}R`}</td><td className="pr-4 text-amber-300">{item.pending}</td></tr>)}</tbody></table></div><div className="mt-2 text-xs text-[var(--muted)]">Reference R is measured against the plan; at time limit it uses the last completed close and is not broker realized PnL. Compare larger samples before judging a route.</div></div>
    <div className="border-t border-[var(--line)] px-4 py-4"><div className={label}>BUY/SELL outcomes by week</div>{weeklyRows.length ? <div className="mt-2 overflow-x-auto"><table className="w-full min-w-[520px] text-left text-xs"><thead className="text-[var(--muted)]"><tr>{['Week starting (UTC)', 'Calls', 'Wins', 'Win rate', 'Avg R'].map(head => <th key={head} className="py-2 pr-4 font-normal">{head}</th>)}</tr></thead><tbody>{weeklyRows.map(([week, item]) => <tr key={week} className="border-t border-[var(--line)]"><td className="py-2 pr-4">{week}</td><td className="pr-4">{item.calls}</td><td className="pr-4 text-emerald-300">{item.wins}</td><td className="pr-4">{(item.wins / item.calls * 100).toFixed(1)}%</td><td className={item.r >= 0 ? 'text-emerald-300' : 'text-rose-300'}>{(item.r / item.calls).toFixed(2)}R</td></tr>)}</tbody></table></div> : <div className="mt-2 text-xs text-[var(--muted)]">Weekly win-rate history appears after BUY/SELL calls mature.</div>}</div>
    <div className="border-t border-[var(--line)] px-4 py-3 text-xs leading-relaxed text-[var(--muted)]">TP2 before stop counts as a correct signal outcome. A stop or completed time limit without TP2 is shown as a loss; pending calls remain separate until the holding window finishes. These are completed-candle reference grades, not broker fills. Matured evidence can guide retraining, but a model must pass purged walk-forward validation before promotion.</div>
  </Panel>;
}

function TradeLifecyclePanel({ pairLabel, row, className = 'col-span-12' }: { pairLabel: string; row: SignalReviewRow | null; className?: string }) {
  const label = 'text-xs uppercase tracking-[.1em] text-[var(--muted)]';
  if (!row) return <Panel title="Trade state" note="WAIT FOR ENTRY" className={`col-span-12 ${className}`}>
    <div className="flex flex-wrap items-start gap-3 p-4"><Badge color="amber">WAIT · NO ENTRY</Badge><div className="min-w-0 flex-1"><div className="text-sm font-medium">{pairLabel} has no pending finalized BUY/SELL reference call to manage.</div><p className="mt-1 text-xs leading-relaxed text-[var(--muted)]">HOLD here means wait for a new setup and completed-candle confluence. It is different from MANAGE, which tracks a previously finalized directional reference call after entry.</p><p className="mt-2 text-[10px] text-[var(--muted)]">Reference monitoring only. The dashboard does not detect manual positions or change broker orders.</p></div></div>
  </Panel>;

  const favorable = Math.max(0, Number(row.max_favorable_r) || 0);
  const currentR = Number(row.r_multiple) || 0;
  const stage = row.stage_progress;
  const nextTarget = stage?.next_target ? `${stage.next_target.label} · ${stage.next_target.r}R` : stage?.status === 'TARGETS_COMPLETE' ? 'All targets complete' : 'No active target';
  const progress = stage?.last_target_reached ? `${stage.last_target_reached} reached` : stage?.status === 'STOPPED' ? 'Initial stop reached' : stage?.status === 'STOPPED_AFTER_TP1' ? 'Break-even stop after TP1' : stage?.status === 'TIME_LIMIT' ? 'Holding window complete' : 'TP1 not reached';
  return <Panel title="Trade state" note="REFERENCE SIGNAL · COMPLETED CANDLES ONLY" className={`col-span-12 ${className}`}>
    <div className="grid gap-4 p-4 md:grid-cols-[minmax(0,1fr)_auto]"><div className="min-w-0"><div className="flex flex-wrap items-center gap-2"><Badge color="violet">MANAGE · {row.signal}</Badge><span className="text-sm font-medium">{row.label} · {tfLabel(row.timeframe)} entry</span><span className="text-xs text-[var(--muted)]">since {fmtTime(row.reference_ts)}</span></div><p className="mt-2 text-sm">{progress}. Next checkpoint: <span className="font-medium text-violet-300">{nextTarget}</span>{stage?.next_target ? ` · ${fmtPrice(stage.next_target.price)}` : ''}.</p><p className="mt-1 text-xs leading-relaxed text-[var(--muted)]">Sequential checkpoints: TP1 1R → TP2 2R → TP3 2.5R → TP4 4R. After TP1, the reference stop moves to entry; later targets are evaluated in order from subsequent completed candles. TP2 remains the signal accuracy grade.</p><p className="mt-2 text-[10px] text-[var(--muted)]">Reference only: this is not confirmation of an open broker position and does not modify broker stops, size, partial closes, or take-profit orders.</p></div><div className="grid grid-cols-2 gap-3 self-start md:min-w-[300px]"><div className="rounded-md border border-[var(--line)] bg-[var(--bg)] p-3"><div className={label}>TP2 result R</div><div className={`mt-1 text-lg font-semibold ${currentR >= 0 ? 'text-emerald-300' : 'text-rose-300'}`}>{currentR >= 0 ? '+' : ''}{currentR.toFixed(2)}R</div></div><div className="rounded-md border border-[var(--line)] bg-[var(--bg)] p-3"><div className={label}>Best move</div><div className="mt-1 text-lg font-semibold text-blue-300">{favorable.toFixed(2)}R</div></div><div className="rounded-md border border-[var(--line)] bg-[var(--bg)] p-3"><div className={label}>Active reference stop</div><div className="mt-1 text-sm font-medium text-rose-300">{fmtPrice(stage?.active_stop ?? row.stop_loss)}</div></div><div className="rounded-md border border-[var(--line)] bg-[var(--bg)] p-3"><div className={label}>TP2 grade</div><div className="mt-1 text-sm font-medium text-emerald-300">{row.correct === true ? 'Reached' : row.status === 'MATURED' ? 'Not reached' : fmtPrice(row.take_profit)}</div></div></div></div>
  </Panel>;
}

function OverviewOutcomeMix({ review }: { review: SignalReviewStatus | null }) {
  const rows = review?.rows ?? [];
  const directional = rows.filter(row => row.signal === 'BUY' || row.signal === 'SELL');
  const matured = directional.filter(row => row.status === 'MATURED' && row.correct !== null);
  const wins = matured.filter(row => row.correct === true).length;
  const losses = matured.length - wins;
  const pending = directional.filter(row => row.status === 'PENDING').length;
  const averageR = matured.length ? matured.reduce((sum, row) => sum + Number(row.r_multiple || 0), 0) / matured.length : null;
  const winShare = matured.length ? wins / matured.length : 0;
  const lossShare = matured.length ? losses / matured.length : 0;
  const rate = matured.length ? winShare * 100 : null;
  return <Panel title="Signal outcome mix" note="MATURED BUY / SELL · TP2 GRADE" right={<Badge color={matured.length ? 'violet' : 'gray'}>{matured.length} matured calls</Badge>} className="col-span-12 lg:col-span-5">
    <div className="grid min-h-[220px] gap-4 p-4 sm:grid-cols-[minmax(120px,.75fr)_minmax(0,1.25fr)] sm:items-center">
      <div className="flex items-center justify-center"><div className="relative h-36 w-36 shrink-0"><svg viewBox="0 0 100 100" className="h-full w-full -rotate-90" role="img" aria-label={matured.length ? `${wins} wins and ${losses} losses from ${matured.length} matured calls; ${pending} pending excluded` : 'No matured signal outcomes'}><circle cx="50" cy="50" r="38" fill="none" stroke="var(--line)" strokeWidth="16" />{matured.length > 0 && <><circle className="chart-ring" cx="50" cy="50" r="38" fill="none" stroke="#f472b6" strokeWidth="16" strokeDasharray={`${winShare * 239} 239`} /><circle className="chart-ring" cx="50" cy="50" r="38" fill="none" stroke="#be185d" strokeWidth="16" strokeDasharray={`${lossShare * 239} 239`} strokeDashoffset={`${-winShare * 239}`} style={{ animationDelay: '160ms' }} /></>}</svg><div className="absolute inset-0 flex flex-col items-center justify-center"><b className="text-2xl tabular-nums">{matured.length ? `${wins}/${matured.length}` : '—'}</b><span className="text-[10px] uppercase tracking-wide text-[var(--muted)]">wins</span></div></div></div>
      <div className="min-w-0 space-y-3"><div className="flex items-center justify-between gap-3 rounded-md border border-emerald-400/15 bg-emerald-400/[.035] px-3 py-2"><span className="text-xs text-[var(--muted)]">TP2 before stop</span><span className="text-sm font-semibold text-emerald-300">{wins} wins</span></div><div className="flex items-center justify-between gap-3 rounded-md border border-rose-400/15 bg-rose-400/[.035] px-3 py-2"><span className="text-xs text-[var(--muted)]">Stop / time limit</span><span className="text-sm font-semibold text-rose-300">{losses} losses</span></div><div className="flex items-center justify-between gap-3 rounded-md border border-amber-400/15 bg-amber-400/[.035] px-3 py-2"><span className="text-xs text-[var(--muted)]">Still pending</span><span className="text-sm font-semibold text-amber-300">{pending} excluded</span></div><div className="flex justify-between border-t border-[var(--line)] pt-3 text-xs"><span className="text-[var(--muted)]">Win rate</span><span className="font-medium text-[var(--text)]">{rate === null ? '—' : `${rate.toFixed(1)}%`}</span></div><div className="flex justify-between text-xs"><span className="text-[var(--muted)]">Average reference R</span><span className={averageR === null ? 'text-[var(--muted)]' : averageR >= 0 ? 'text-blue-300' : 'text-rose-300'}>{averageR === null ? '—' : `${averageR.toFixed(2)}R`}</span></div></div>
    </div>
    <div className="border-t border-[var(--line)] px-4 py-3 text-[10px] leading-relaxed text-[var(--muted)]">Later completed candles only · reference grades, not broker fills. Pending calls stay outside the matured win/loss denominator.</div>
  </Panel>;
}

function TraderFocusArt({ compact = false }: { compact?: boolean }) {
  return <svg viewBox="0 0 220 78" className={compact ? 'h-10 w-10' : 'h-[62px] w-full'} role="img" aria-label="Animated trader and completed-candle chart illustration">
    <defs><linearGradient id="trader-line" x1="0" x2="1"><stop stopColor="#ec4899" /><stop offset="1" stopColor="#a78bfa" /></linearGradient><linearGradient id="trader-glow" x1="0" x2="1"><stop stopColor="#ec4899" stopOpacity=".16" /><stop offset="1" stopColor="#8b5cf6" stopOpacity=".02" /></linearGradient></defs>
    {!compact && <><rect x="2" y="2" width="216" height="74" rx="13" fill="url(#trader-glow)" /><path d="M76 16H207M76 34H207M76 52H207M76 68H207" stroke="var(--line)" strokeDasharray="2 5" strokeOpacity=".7" /><g className="trader-bars" fill="#c084fc" fillOpacity=".46"><rect x="88" y="46" width="5" height="19" rx="2" /><rect x="108" y="37" width="5" height="28" rx="2" /><rect x="128" y="43" width="5" height="22" rx="2" /><rect x="148" y="28" width="5" height="37" rx="2" /><rect x="168" y="34" width="5" height="31" rx="2" /></g></>}
    <g className="trader-avatar"><circle cx="43" cy="27" r="10" fill="#f9a8d4" /><path d="M29 25c1-10 7-15 14-15 7 0 13 5 14 15-4-4-8-6-14-6s-10 2-14 6Z" fill="#6b3159" /><path d="M20 68c1-17 10-27 23-27s22 10 23 27" fill="#7c3aed" /><path d="M31 47c4 5 8 7 12 7s8-2 12-7" fill="none" stroke="#f0abfc" strokeWidth="2" strokeLinecap="round" /></g>
    {!compact && <><polyline className="trader-chart-line" points="78,59 96,49 112,53 130,38 147,44 165,27 181,34 201,17" fill="none" stroke="url(#trader-line)" strokeWidth="3" strokeLinecap="round" strokeLinejoin="round" /><circle className="trader-pulse" cx="201" cy="17" r="5" fill="#f472b6" /><circle cx="201" cy="17" r="9" fill="none" stroke="#f472b6" strokeOpacity=".48" /></>}
  </svg>;
}

function ModelDecisionPanel({ analysis, review, loading = false, reviewLoading = false, reviewUnavailable = false }: { analysis: Analysis | null; review: SignalReviewStatus | null; loading?: boolean; reviewLoading?: boolean; reviewUnavailable?: boolean }) {
  const model = analysis?.model;
  const decision = analysis?.model_decision;
  const drivers = analysis?.model_feature_drivers ?? model?.feature_drivers ?? [];
  const metrics = model?.metrics ?? {};
  const grades = review?.metrics;
  const rule = model?.label_rule;
  const validated = Boolean(decision?.validated ?? model?.validated);
  const hasOos = validated && Number(model?.oos_trades ?? 0) > 0;
  const hasArtifactMetrics = Boolean(model?.available) && !hasOos;
  const microLabel = 'text-[10px] uppercase tracking-[.12em] text-[var(--muted)]';
  const fmt = (value?: number, digits = 2) => value !== undefined && Number.isFinite(value) ? value.toFixed(digits) : '—';
  const driverName = (name: string) => name.replace(/_/g, ' ').replace(/^./, char => char.toUpperCase());
  const decisionColor = decision?.suggested === 'BUY' ? 'emerald' : decision?.suggested === 'SELL' ? 'rose' : 'amber';
  const probabilities = analysis?.probabilities ?? {};
  const probabilityPercent = (key: string) => {
    const value = Number(probabilities[key] ?? 0);
    return clamp(value >= 0 && value <= 1 ? value * 100 : value, 0, 100);
  };
  const probabilityColors: Record<string, string> = { BUY: 'bg-emerald-400', HOLD: 'bg-amber-400', SELL: 'bg-rose-400' };
  const path: [string, string][] = [
    ['Input', model ? `${model.feature_schema_version ?? 'completed candles'} · open candles excluded` : 'Awaiting promoted model'],
    ['Label', rule ? `TP ${fmt(rule.tp_atr, 1)} ATR / SL ${fmt(rule.sl_atr, 1)} ATR · ${Math.round(rule.horizon)} completed bars` : 'Triple-barrier labels pending'],
    ['Validation', hasOos && model?.oos_window?.start ? `${String(model.oos_window.start).slice(0, 10)} → ${String(model.oos_window.end ?? '').slice(0, 10)} · ${model.oos_trades ?? 0} OOS trades` : model?.available ? 'Unvalidated artifact · no purged OOS sample yet' : 'Purged walk-forward pending'],
    ['Calibration', hasOos && model?.calibrated ? `Out-of-fold calibrated · Brier ${fmt(metrics.brier_score, 3)} · ECE ${fmt(metrics.ece, 3)}` : model?.available ? 'Legacy artifact · probabilities not reliability-scored' : 'Neutral probabilities'],
  ];
  const directionalReviewRows = (review?.rows ?? []).filter(row => row.status === 'MATURED' && (row.signal === 'BUY' || row.signal === 'SELL') && row.correct !== null).sort((a, b) => Date.parse(b.reference_ts) - Date.parse(a.reference_ts));
  const directionalWinRate = grades?.directional_signals ? Number(grades.directional_correct) / Number(grades.directional_signals) * 100 : null;
  const recentDirectionalRows = directionalReviewRows.slice(0, 20);
  const recentWinRate = recentDirectionalRows.length ? recentDirectionalRows.filter(row => row.correct).length / recentDirectionalRows.length * 100 : null;
  const averageSignalR = directionalReviewRows.length ? directionalReviewRows.reduce((sum, row) => sum + Number(row.r_multiple || 0), 0) / directionalReviewRows.length : null;
  const legacyTag = hasArtifactMetrics ? ' (legacy)' : '';
  const correctness: [string, string, string][] = [
    [`OOS Sharpe${legacyTag}`, hasOos ? fmt(model?.oos_sharpe) : hasArtifactMetrics && model?.oos_sharpe != null ? fmt(model.oos_sharpe) : loading && !analysis ? 'Loading…' : 'N/A', 'text-emerald-300'],
    [`OOS profit factor${legacyTag}`, hasOos ? fmt(model?.oos_profit_factor) : hasArtifactMetrics && model?.oos_profit_factor != null ? fmt(model.oos_profit_factor) : loading && !analysis ? 'Loading…' : 'N/A', 'text-violet-300'],
    [`Walk-forward F1${legacyTag}`, hasOos ? fmt(metrics.f1, 3) : hasArtifactMetrics && metrics.f1 != null ? fmt(metrics.f1, 3) : loading && !analysis ? 'Loading…' : 'N/A', 'text-blue-300'],
    ['Brier / ECE', hasOos ? `${fmt(metrics.brier_score, 3)} / ${fmt(metrics.ece, 3)}` : loading && !analysis ? 'Loading…' : 'N/A', 'text-amber-300'],
    ['BUY/SELL win rate', directionalWinRate === null ? '—' : `${directionalWinRate.toFixed(1)}%`, 'text-emerald-300'],
    ['Recent signal win rate', recentWinRate === null ? '—' : `${recentWinRate.toFixed(1)}%`, 'text-violet-300'],
    ['Average signal R', averageSignalR === null ? '—' : `${averageSignalR.toFixed(2)}R`, 'text-blue-300'],
    ['Matured BUY/SELL', grades ? String(grades.directional_signals) : review ? '0' : '—', 'text-[var(--text)]'],
  ];
  const biasDetail = analysis?.analysis;
  const biasEvidence = biasDetail?.evidence ?? [];
  const biasDirection = biasDetail?.bias ?? 'NEUTRAL';
  const modelBadge = loading && !analysis ? 'Loading model' : model?.available ? (validated ? 'Promoted model' : 'Unvalidated artifact') : 'Neutral fallback';
  return <Panel title="How the model decided" note="ADVISORY · NO ORDER EXECUTION" right={<Badge color={loading && !analysis ? 'blue' : model?.available ? (validated ? 'violet' : 'amber') : 'gray'}>{modelBadge}</Badge>} className="col-span-12">
    {!model?.available && !(loading && !analysis) && <div className="mx-4 mt-4 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-sky-400/15 bg-sky-400/[.035] px-3 py-2.5"><span className="text-xs text-[var(--muted)]">Neutral fallback · no promoted model yet</span><span className="text-[10px] text-[var(--muted)]">Promotion requires purged walk-forward validation.</span></div>}
    <div className="grid gap-3 p-4 md:grid-cols-2 xl:grid-cols-4">
      <div className="min-w-0 rounded-md border border-[var(--line)] bg-[var(--bg)] p-3">
        <div className={microLabel}>Decision path</div>
        <div className="mt-3 space-y-3">{path.map(([name, text]) => <div key={name}><div className="text-xs text-violet-300">{name}</div><p className="mt-1 text-xs leading-relaxed text-[var(--muted)]">{text}</p></div>)}</div>
      </div>
      <div className="min-w-0 rounded-md border border-[var(--line)] bg-[var(--bg)] p-3">
        <div className={microLabel}>What influenced it</div>
        {drivers.length ? <div className="mt-3 space-y-2.5">{drivers.slice(0, 6).map(driver => <div key={driver.feature}><div className="flex items-center justify-between gap-2 text-xs"><span className="min-w-0 truncate text-[var(--text)]">{driverName(driver.feature)}</span><span className="shrink-0 text-violet-300">{fmt(driver.influence, 1)}%</span></div><div className="mt-1 h-1.5 overflow-hidden rounded-full bg-[var(--line)]"><div className="chart-grow h-full rounded-full bg-gradient-to-r from-violet-500 to-sky-400" style={{ width: `${clamp(Number(driver.influence), 0, 100)}%` }} /></div></div>)}</div> : loading && !analysis ? <div className="mt-4 space-y-3" aria-label="Loading model drivers">{[1, 2, 3].map(item => <div key={item}><div className="shimmer-line h-3 w-2/3 rounded" /><div className="shimmer-line mt-2 h-2 rounded-full" /></div>)}</div> : <div className="mt-3 rounded-lg border border-dashed border-[var(--line)] p-3"><div className="text-xs font-medium text-[var(--text)]">No feature drivers yet</div><p className="mt-1 text-xs leading-relaxed text-[var(--muted)]">They appear after a model passes walk-forward validation.</p></div>}
        {drivers.length > 0 && <p className="mt-3 text-[10px] leading-relaxed text-[var(--muted)]">Feature influence · advisory only.</p>}
      </div>
      <div className="min-w-0 rounded-md border border-[var(--line)] bg-[var(--bg)] p-3">
        <div className={microLabel}>How it suggested the call</div>
        <div className="mt-3 flex flex-wrap items-center gap-2"><Badge color={decisionColor}>{decision?.suggested ?? 'HOLD'}</Badge><span className="text-xs text-[var(--muted)]">confidence {fmt(decision?.confidence, 1)}% · gate {fmt(decision?.threshold, 0)}%</span></div>
        <div className="mt-3 grid grid-cols-2 gap-2"><div className="rounded border border-[var(--line)] p-2"><div className="text-[10px] text-[var(--muted)]">ML gate</div><div className={`mt-1 text-xs ${decision?.gate_passed ? 'text-emerald-300' : 'text-amber-300'}`}>{decision ? decision.gate_passed ? 'PASSED' : 'PENDING' : '—'}</div></div><div className="rounded border border-[var(--line)] p-2"><div className="text-[10px] text-[var(--muted)]">Used in final</div><div className={`mt-1 text-xs ${decision?.used_in_final ? 'text-emerald-300' : 'text-amber-300'}`}>{decision ? decision.used_in_final ? 'YES' : 'NO' : '—'}</div></div></div>
        <div className="mt-3 rounded-md border border-[var(--line)] p-2.5"><div className="flex items-center justify-between gap-2"><div className={microLabel}>Class probabilities</div><span className="text-[10px] text-[var(--muted)]">advisory</span></div><div className="mt-2 flex h-2 overflow-hidden rounded-full bg-[var(--line)]">{(['BUY', 'HOLD', 'SELL'] as const).map((key, index) => <div key={key} className={`chart-grow ${probabilityColors[key]}`} style={{ width: `${probabilityPercent(key)}%`, animationDelay: `${index * 75}ms` }} />)}</div><div className="mt-2 grid grid-cols-3 gap-1 text-[10px]">{(['BUY', 'HOLD', 'SELL'] as const).map(key => <div key={key} className="flex items-center justify-between gap-1"><span className={key === 'BUY' ? 'text-emerald-300' : key === 'SELL' ? 'text-rose-300' : 'text-amber-300'}>{key}</span><span className="tabular-nums text-[var(--muted)]">{analysis ? `${Math.round(probabilityPercent(key))}%` : '—'}</span></div>)}</div></div>
        <p className="mt-3 text-xs leading-relaxed text-[var(--muted)]">{decision?.method ?? 'No promoted model; probabilities are neutral.'}</p>
        {model?.available && !validated && <p className="mt-2 text-[10px] leading-relaxed text-amber-300">Unvalidated legacy artifact: this suggestion is illustrative and was not scored on a purged out-of-sample sample.</p>}
        <p className="mt-2 text-xs leading-relaxed text-[var(--muted)]">{decision?.note ?? model?.note ?? 'finalize_decision() remains the only authority.'}</p>
      </div>
      <div className="min-w-0 rounded-md border border-[var(--line)] bg-[var(--bg)] p-3">
        <div className={microLabel}>Correctness measures</div>
        <div className="mt-3 grid grid-cols-2 gap-2">{correctness.map(([name, value, color]) => { const reviewMetric = name.includes('win rate') || name.includes('Matured') || name.includes('Average signal'); return <div key={name} className="rounded-lg border border-[var(--line)] bg-[var(--panel)] p-2.5"><div className="text-[10px] leading-snug text-[var(--muted)]">{name}</div>{reviewMetric && reviewLoading && !review ? <div className="shimmer-line mt-2 h-4 w-12 rounded" aria-label={`Loading ${name}`} /> : <div className={`mt-1 text-sm font-bold tabular-nums ${color}`}>{reviewMetric && !review && reviewUnavailable ? 'Unavailable' : value}</div>}</div>; })}</div>
        <p className="mt-3 text-[10px] leading-relaxed text-[var(--muted)]">{!model?.available && !loading ? `No model artifact for ${analysis?.label ?? analysis?.pair ?? 'this market'} ${tfLabel(analysis?.entry_timeframe ?? '')}; OOS metrics are unavailable for this route.` : hasArtifactMetrics ? 'Legacy artifact metrics are shown where present; they are not OOS validated.' : 'OOS metrics come from this route’s purged walk-forward validation.'} Signal grades use later completed candles.{reviewLoading && !review ? ' Loading review…' : reviewUnavailable && !review ? ' Review data unavailable.' : ''}</p>
      </div>
    </div>
    <details className="border-t border-[var(--line)]">
      <summary className="cursor-pointer px-4 py-3 text-sm font-medium hover:bg-[var(--hover)]">Higher-timeframe bias details</summary>
      <div className="grid gap-4 px-4 pb-4 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)]">
        <div className="rounded-lg border border-[var(--line)] bg-[var(--bg)] p-4">
          <div className="flex flex-wrap items-center justify-between gap-3"><div><div className={microLabel}>Bias map · {tfLabel(analysis?.bias_timeframe)}</div><div className={`mt-1 text-xl font-semibold ${biasDirection === 'BEARISH' ? 'text-rose-300' : biasDirection === 'BULLISH' ? 'text-emerald-300' : 'text-amber-300'}`}>{biasDirection}</div></div><div className="text-right"><div className={microLabel}>Adjusted score</div><div className="mt-1 text-lg font-semibold tabular-nums">{fmt(biasDetail?.score, 1)} <span className="text-xs text-[var(--muted)]">/ 100</span></div></div></div>
          <div className="mt-4 grid grid-cols-3 gap-2 text-center text-xs"><div className="rounded border border-[var(--line)] p-2"><div className="text-[var(--muted)]">BULLISH</div><div className="mt-1">≥ 60</div></div><div className="rounded border border-[var(--line)] p-2"><div className="text-[var(--muted)]">NEUTRAL</div><div className="mt-1">40–&lt;60</div></div><div className="rounded border border-[var(--line)] p-2"><div className="text-[var(--muted)]">BEARISH</div><div className="mt-1">≤ 40</div></div></div>
          <p className="mt-3 text-xs leading-relaxed text-[var(--muted)]">The completed-candle score combines EMA structure (up to ±18), RSI momentum (±7), MACD (±5), liquidity sweep (±7), order block (±5), and BOS/ChoCH (±4), then applies the pair-specific DXY reference adjustment. A directional bias requires at least {analysis?.final_decision?.required_factors ?? 3} agreeing completed-candle evidence factors; this setup has {biasDetail?.quality_factors ?? 0}. It must also pass the score/DXY conflict check. Confidence: {fmt(biasDetail?.confidence, 0)}% · DXY reference: {biasDetail?.reference_bias ?? 'NEUTRAL'}.</p>
        </div>
        <div className="rounded-lg border border-[var(--line)] bg-[var(--bg)] p-4"><div className={microLabel}>Evidence checklist · {biasEvidence.filter(item => item.present && item.direction === biasDirection).length} agreeing / {biasEvidence.length} checked</div><div className="mt-3 grid gap-2 sm:grid-cols-2">{biasEvidence.map(item => <div key={item.label} className="rounded border border-[var(--line)] p-3"><div className="flex items-start justify-between gap-2"><span className="text-xs font-medium">{item.label}</span><Badge color={!item.present ? 'gray' : item.direction === 'BEARISH' ? 'rose' : item.direction === 'BULLISH' ? 'emerald' : 'amber'}>{item.present ? item.direction : 'NO CONFIRM'}</Badge></div><p className="mt-2 text-xs leading-relaxed text-[var(--muted)]">{item.detail}</p></div>)}{!biasEvidence.length && <p className="text-xs text-[var(--muted)]">Bias evidence will appear when completed-candle analysis loads.</p>}</div></div>
      </div>
    </details>
    <div className="border-t border-[var(--line)] px-4 py-3 text-xs leading-relaxed text-[var(--muted)]">No gate was loosened: the ensemble only suggests BUY / HOLD / SELL probabilities. The final call comes from <span className="text-emerald-400">finalize_decision()</span>; dashboard, scan and signal paths are reference-only and place no orders.</div>
  </Panel>;
}

function Modal({ title, children, close }: { title: string; children: React.ReactNode; close: () => void }) {
  const ref = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const prior = document.activeElement as HTMLElement;
    ref.current?.focus();
    const key = (e: KeyboardEvent) => {
      if (e.key === 'Escape') close();
      if (e.key === 'Tab') {
        const items = ref.current?.querySelectorAll<HTMLElement>('button, input, select, [tabindex="0"]');
        if (!items?.length) return;
        const first = items[0], last = items[items.length - 1];
        if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
        else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
      }
    };
    document.addEventListener('keydown', key);
    return () => { document.removeEventListener('keydown', key); prior?.focus(); };
  }, [close]);
  return <div className="fixed inset-0 z-50 flex items-end justify-center bg-black/70 backdrop-blur-sm sm:items-center sm:p-4" onClick={close}><div ref={ref} tabIndex={-1} role="dialog" aria-modal="true" aria-labelledby="dialog-title" onClick={e => e.stopPropagation()} className="scroll-thin max-h-[92vh] w-full max-w-2xl overflow-y-auto rounded-t-2xl border border-[var(--line)] bg-[var(--panel)] p-4 pb-[calc(1rem+env(safe-area-inset-bottom))] shadow-2xl motion-safe:animate-[sheetUp_.2s_ease-out] sm:max-h-[88vh] sm:rounded-xl sm:p-6"><div className="mb-4 flex items-center justify-between sm:mb-5"><h2 id="dialog-title" className="text-lg font-semibold">{title}</h2><button onClick={close} aria-label="Close dialog" className="flex min-h-11 min-w-11 items-center justify-center"><Icon name="close" /></button></div>{children}</div></div>;
}

function MobileNav({ page, signals, onNavigate, onMore }: { page: string; signals: number; onNavigate: (name: string) => void; onMore: () => void }) {
  const items: [string, IconName][] = [['Overview', 'grid'], ['Live Charts', 'chart'], ['Signals', 'signal'], ['Journal', 'book']];
  const moreActive = !items.some(([name]) => name === page);
  const base = 'relative flex min-h-[3.5rem] flex-col items-center justify-center gap-0.5 px-1 text-[10px] font-medium transition-colors';
  const tone = (active: boolean) => active ? 'text-emerald-300' : 'text-[var(--muted)] active:text-[var(--text)]';
  const bar = <span className="absolute inset-x-4 top-0 h-0.5 rounded-full bg-emerald-400" />;
  return <nav aria-label="Primary navigation" className="fixed inset-x-0 bottom-0 z-40 border-t border-[var(--line)] bg-[var(--panel)] shadow-[0_-8px_30px_-20px_rgba(0,0,0,.9)] lg:hidden" style={{ paddingBottom: 'env(safe-area-inset-bottom)' }}>
    <div className="mx-auto grid w-full max-w-3xl grid-cols-5">
      {items.map(([name, icon]) => {
        const active = page === name;
        return <button key={name} onClick={() => onNavigate(name)} aria-label={name} aria-current={active ? 'page' : undefined} className={`${base} ${tone(active)}`}>
          {active && bar}
          <span className="relative"><Icon name={icon} className="!h-5 !w-5" />{name === 'Signals' && signals > 0 && <span className="absolute -right-2 -top-1 flex h-4 min-w-4 items-center justify-center rounded-full bg-emerald-400 px-1 text-[9px] font-bold text-black">{signals > 99 ? '99+' : signals}</span>}</span>
          <span className="max-w-full truncate">{name === 'Live Charts' ? 'Charts' : name}</span>
        </button>;
      })}
      <button onClick={onMore} aria-label="More destinations" aria-current={moreActive ? 'page' : undefined} className={`${base} ${tone(moreActive)}`}>
        {moreActive && bar}
        <Icon name="menu" className="!h-5 !w-5" />
        <span>More</span>
      </button>
    </div>
  </nav>;
}

const LOGIN_QUOTES = [
  'Patience is a position. Wait for the candle to close.',
  'Protect the downside; let confirmed structure guide the next move.',
  'A clear HOLD is a disciplined decision.',
  'React to evidence. Keep risk defined before entry.',
];

function LoginScreen({ onLogin }: { onLogin: (username: string, password: string) => Promise<string | null> }) {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [quoteIndex, setQuoteIndex] = useState(0);
  const [error, setError] = useState('');
  const [submitting, setSubmitting] = useState(false);
  useEffect(() => {
    const timer = window.setInterval(() => setQuoteIndex(index => (index + 1) % LOGIN_QUOTES.length), 5200);
    return () => window.clearInterval(timer);
  }, []);
  const submit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    setError(''); setSubmitting(true);
    const message = await onLogin(username, password);
    setSubmitting(false);
    if (message) setError(message);
  };
  return <main className="login-shell min-h-screen bg-[#080b10] p-3 text-white sm:p-6 lg:p-10">
    <div className="mx-auto grid min-h-[calc(100vh-1.5rem)] max-w-7xl overflow-hidden rounded-[28px] border border-white/10 bg-[#0c1118] shadow-2xl shadow-black/40 lg:min-h-[calc(100vh-5rem)] lg:grid-cols-[1.08fr_.92fr]">
      <section className="login-art relative hidden min-h-[620px] flex-col justify-between overflow-hidden p-10 lg:flex xl:p-14" aria-label="Pipflow market discipline">
        <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_at_20%_15%,rgba(236,72,153,.20),transparent_42%),radial-gradient(ellipse_at_80%_75%,rgba(124,58,237,.20),transparent_38%)]" />
        <div className="relative z-10 flex items-center gap-3"><div className="flex h-11 w-11 items-center justify-center rounded-2xl bg-pink-500/15 text-pink-300 ring-1 ring-pink-300/25"><svg viewBox="0 0 32 32" className="h-7 w-7" fill="none"><path d="M4 23 11 16l5 4 11-12" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round"/><path d="M20 8h7v7" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round"/></svg></div><span className="text-lg font-semibold tracking-wide">Pipflow</span><span className="rounded-full border border-pink-300/20 px-2.5 py-1 text-[10px] font-semibold uppercase tracking-[.18em] text-pink-200/80">Market intelligence</span></div>
        <div className="relative z-10 my-auto max-w-xl py-12">
          <div className="mb-5 flex items-center gap-2 text-xs font-semibold uppercase tracking-[.2em] text-pink-200"><span className="h-2 w-2 animate-pulse rounded-full bg-pink-400"/> Evidence first · completed candles only</div>
          <h1 className="text-4xl font-semibold leading-[1.12] tracking-tight xl:text-5xl">Clarity for every<br/><span className="bg-gradient-to-r from-pink-300 via-fuchsia-300 to-violet-300 bg-clip-text text-transparent">market decision.</span></h1>
          <p key={quoteIndex} className="mt-6 min-h-14 max-w-md text-base leading-7 text-slate-300 transition-opacity duration-500 motion-safe:animate-[fadeIn_.5s_ease_both]">“{LOGIN_QUOTES[quoteIndex]}”</p>
          <div className="mt-8 flex gap-2" aria-label={`Motivation ${quoteIndex + 1} of ${LOGIN_QUOTES.length}`}>{LOGIN_QUOTES.map((_, index) => <span key={index} className={`h-1 rounded-full transition-all duration-500 ${index === quoteIndex ? 'w-8 bg-pink-400' : 'w-2 bg-white/20'}`} />)}</div>
        </div>
        <div className="relative z-10 rounded-2xl border border-white/10 bg-black/20 p-4 backdrop-blur-sm">
          <svg viewBox="0 0 600 150" className="h-32 w-full" role="img" aria-label="Decorative completed-candle market chart">
            <defs><linearGradient id="loginGlow" x1="0" x2="1"><stop stopColor="#ec4899" stopOpacity=".08"/><stop offset="1" stopColor="#8b5cf6" stopOpacity=".35"/></linearGradient></defs>
            {[25,60,95,130].map(y=><line key={y} x1="0" x2="600" y1={y} y2={y} stroke="white" strokeOpacity=".07" strokeDasharray="3 7"/>)}
            <path d="M0 115 C55 105 68 120 108 92 S180 105 222 75 S288 86 326 53 S385 69 430 44 S492 60 535 28 S568 36 600 14 V150 H0Z" fill="url(#loginGlow)"/>
            <path d="M0 115 C55 105 68 120 108 92 S180 105 222 75 S288 86 326 53 S385 69 430 44 S492 60 535 28 S568 36 600 14" fill="none" stroke="#f472b6" strokeWidth="2.5" strokeDasharray="800" className="trader-chart-line"/>
            {[['70','88','102','18'],['145','73','90','22'],['220','62','80','20'],['295','38','61','24'],['370','48','65','20'],['445','31','52','22'],['520','20','40','19']].map(([x,y1,y2,w],i)=><g key={i} opacity=".78"><line x1={Number(x)+Number(w)/2} x2={Number(x)+Number(w)/2} y1={Number(y1)-12} y2={Number(y2)+12} stroke={i===4?'#a78bfa':'#f9a8d4'} strokeOpacity=".8"/><rect x={x} y={Math.min(Number(y1),Number(y2))} width={w} height={Math.max(7,Math.abs(Number(y2)-Number(y1)))} rx="2" fill={i===4?'#8b5cf6':'#ec4899'} className="trader-bars"/></g>)}
            <circle cx="535" cy="28" r="5" fill="#f9a8d4" className="trader-pulse"/>
          </svg>
          <div className="mt-2 flex justify-between text-[10px] uppercase tracking-[.15em] text-slate-500"><span>Structure</span><span>Confluence</span><span>Confirmation</span></div>
        </div>
        <p className="relative z-10 mt-5 text-xs text-slate-500">Practice intelligence · dashboard access only · no orders submitted</p>
      </section>
      <section className="flex min-h-[calc(100vh-1.5rem)] items-center justify-center px-5 py-10 sm:px-10 lg:min-h-0 lg:px-14">
        <div className="w-full max-w-md">
          <div className="mb-10 flex items-center gap-3 lg:hidden"><div className="flex h-10 w-10 items-center justify-center rounded-xl bg-pink-500/15 text-pink-300"><span className="text-xl font-bold">P</span></div><span className="text-lg font-semibold">Pipflow</span></div>
          <div className="login-mobile-art relative mb-9 overflow-hidden rounded-2xl border border-pink-300/10 p-5 lg:hidden"><div className="absolute inset-0 bg-[radial-gradient(ellipse_at_10%_20%,rgba(236,72,153,.18),transparent_55%),radial-gradient(ellipse_at_90%_90%,rgba(124,58,237,.22),transparent_55%)]"/><div className="relative"><div className="text-[10px] font-semibold uppercase tracking-[.18em] text-pink-200">Evidence first · completed candles</div><p key={`mobile-${quoteIndex}`} className="mt-3 min-h-12 text-sm leading-6 text-slate-200 motion-safe:animate-[fadeIn_.5s_ease_both]">“{LOGIN_QUOTES[quoteIndex]}”</p><div className="mt-3 flex gap-1.5">{LOGIN_QUOTES.map((_, index) => <span key={index} className={`h-1 rounded-full transition-all ${index === quoteIndex ? 'w-7 bg-pink-400' : 'w-1.5 bg-white/20'}`}/>)}</div></div></div>
          <div className="mb-8"><div className="text-xs font-semibold uppercase tracking-[.2em] text-pink-300">Secure workspace</div><h2 className="mt-3 text-3xl font-semibold tracking-tight">Welcome back</h2><p className="mt-2 text-sm leading-6 text-slate-400">Sign in to view your market intelligence dashboard.</p></div>
          <form onSubmit={submit} className="space-y-5">
            <label className="block"><span className="mb-2 block text-sm font-medium text-slate-300">Username</span><input autoComplete="username" required value={username} onChange={event => setUsername(event.target.value)} className="h-12 w-full rounded-xl border border-white/10 bg-[#080c12] px-4 text-sm outline-none transition placeholder:text-slate-600 focus:border-pink-400/70 focus:ring-4 focus:ring-pink-400/10" placeholder="Enter your username"/></label>
            <label className="block"><span className="mb-2 block text-sm font-medium text-slate-300">Password</span><input autoComplete="current-password" required type="password" value={password} onChange={event => setPassword(event.target.value)} className="h-12 w-full rounded-xl border border-white/10 bg-[#080c12] px-4 text-sm outline-none transition placeholder:text-slate-600 focus:border-pink-400/70 focus:ring-4 focus:ring-pink-400/10" placeholder="Enter your password"/></label>
            {error && <p role="alert" className="rounded-xl border border-rose-400/20 bg-rose-400/5 px-3 py-2.5 text-sm text-rose-300">{error}</p>}
            <button disabled={submitting} className="flex h-12 w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-pink-500 to-fuchsia-600 px-4 text-sm font-semibold text-white shadow-lg shadow-pink-950/30 transition hover:brightness-110 focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-pink-300/30 disabled:cursor-wait disabled:opacity-70">{submitting ? <><span className="h-4 w-4 animate-spin rounded-full border-2 border-white/35 border-t-white"/>Checking access…</> : 'Sign in'}{!submitting && <span aria-hidden="true">→</span>}</button>
          </form>
          <div className="mt-7 flex items-start gap-3 rounded-xl border border-white/[.07] bg-white/[.025] p-3.5"><span className="mt-0.5 text-pink-300">●</span><p className="text-xs leading-5 text-slate-400">Access is managed by the Pipflow workspace administrator. Your password is sent over HTTPS and is never saved in this browser.</p></div>
          <p className="mt-8 text-center text-[11px] text-slate-600">COMPLETED CANDLES · REFERENCE ONLY · PRACTICE</p>
        </div>
      </section>
    </div>
  </main>;
}

export default function App() {
  const [authState, setAuthState] = useState<'checking' | 'authenticated' | 'unauthenticated'>('checking');
  const login = useCallback(async (username: string, password: string) => {
    try {
      const response = await fetch('/api/auth/login', { method: 'POST', credentials: 'same-origin', headers: { 'Content-Type': 'application/json', Accept: 'application/json' }, body: JSON.stringify({ username, password }) });
      if (!response.ok) return response.status === 401 ? 'Username or password is incorrect.' : 'Sign-in is unavailable. Check the portal deployment settings.';
      setAuthState('authenticated');
      return null;
    } catch { return 'Unable to reach the sign-in service. Check your connection and try again.'; }
  }, []);
  useEffect(() => {
    if (import.meta.env.DEV) {
      const preview = new URLSearchParams(window.location.search).get('login') === 'preview';
      setAuthState(preview ? 'unauthenticated' : 'authenticated');
      return;
    }
    let active = true;
    fetch('/api/auth/session', { credentials: 'same-origin', headers: { Accept: 'application/json' } })
      .then(response => response.ok ? response.json() : null)
      .then(session => { if (active) setAuthState(session?.authenticated ? 'authenticated' : 'unauthenticated'); })
      .catch(() => { if (active) setAuthState('unauthenticated'); });
    return () => { active = false; };
  }, []);
  useEffect(() => {
    const expire = () => setAuthState('unauthenticated');
    window.addEventListener('pipflow-auth-expired', expire);
    return () => window.removeEventListener('pipflow-auth-expired', expire);
  }, []);
  const logout = useCallback(async () => {
    if (import.meta.env.DEV) return;
    try { await fetch('/api/auth/logout', { method: 'POST', credentials: 'same-origin' }); } finally { setAuthState('unauthenticated'); }
  }, []);
  const [light, setLight] = useState(() => { try { return localStorage.getItem('soko-theme') === 'light'; } catch { return false; } });
  const [page, setPage] = useState(initialPage);
  const [drawer, setDrawer] = useState(false);
  const [sidebarCompact, setSidebarCompact] = useState(() => { try { return localStorage.getItem('soko-sidebar-compact') === 'on'; } catch { return false; } });
  const [notifications, setNotifications] = useState(false);
  const [read, setRead] = useState(false);
  const [notificationPermission, setNotificationPermission] = useState<NotificationPermission | 'unsupported'>(() => typeof Notification === 'undefined' ? 'unsupported' : Notification.permission);
  const [tf, setTf] = useState(initialEntryTf);
  const [biasTf, setBiasTf] = useState(initialBiasTf);
  const [gateView, setGateView] = useState<'required' | 'all'>('required');
  const [pair, setPair] = useState(initialPair);
  const [config, setConfig] = useState<ConfigData | null>(null);
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [signals, setSignals] = useState<SignalRow[]>([]);
  const [scanDataMode, setScanDataMode] = useState<'loading' | 'live' | 'offline_snapshot' | 'unavailable'>('loading');
  const [scanSnapshotAt, setScanSnapshotAt] = useState('');
  const [system, setSystem] = useState<SystemStatus | null>(null);
  const [automation, setAutomation] = useState<AutomationStatus | null>(null);
  const [performance, setPerformance] = useState<PerformanceStatus | null>(null);
  const [signalReview, setSignalReview] = useState<SignalReviewStatus | null>(null);
  const [journalDataMode, setJournalDataMode] = useState<'loading' | 'live' | 'offline_snapshot' | 'unavailable'>('loading');
  const [journalSnapshotAt, setJournalSnapshotAt] = useState('');
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [analysisError, setAnalysisError] = useState('');
  const [quickCandles, setQuickCandles] = useState<Candle[]>([]);
  const [candlesLoading, setCandlesLoading] = useState(true);
  const analysisKeyRef = useRef('');
  const candleKeyRef = useRef('');
  const signalRetryRef = useRef(0);
  const [overlays, setOverlays] = useState<ChartFeature[]>(() => loadChartFeatures('soko-chart-overlays', DEFAULT_OVERLAYS));
  const [starredOverlays, setStarredOverlays] = useState<ChartFeature[]>(() => loadChartFeatures('soko-chart-stars', DEFAULT_STARS));
  const [chartFocus, setChartFocus] = useState<ChartFocus>(() => { try { const stored = localStorage.getItem('soko-chart-focus'); return stored === 'starred' || stored === 'clean' ? stored : 'all'; } catch { return 'all'; } });
  const [showOverlayLabels, setShowOverlayLabels] = useState(() => { try { return localStorage.getItem('soko-chart-labels') !== 'off'; } catch { return true; } });
  const [poiRole, setPoiRole] = useState(() => { try { const stored = localStorage.getItem('soko-poi-role') ?? 'all'; return ['all', 'bias', 'market', 'entry'].includes(stored) ? stored : 'all'; } catch { return 'all'; } });
  const [selectedPoi, setSelectedPoi] = useState<number | null>(null);
  const [modal, setModal] = useState('');
  const [selectedCandle, setSelectedCandle] = useState(0);
  const [historicalReplay, setHistoricalReplay] = useState<SignalReviewRow | null>(null);
  const historicalReplayRef = useRef<SignalReviewRow | null>(null);
  const manualMarketSelectionRef = useRef(false);
  const autoSetupOpenedRef = useRef(false);
  const [viewCount, setViewCount] = useState(70);
  const [viewOffset, setViewOffset] = useState(0);
  const [hover, setHover] = useState<{ index: number; price: number } | null>(null);
  const dragRef = useRef<{ x: number; offset: number } | null>(null);
  const dragMovedRef = useRef(false);
  const miniDragRef = useRef(false);
  const svgRef = useRef<SVGSVGElement | null>(null);
  const [toast, setToast] = useState('');
  const [updated, setUpdated] = useState(new Date());
  const [alerts, setAlerts] = useState<number[]>([1]);
  const [browserAlerts, setBrowserAlerts] = useState(() => { try { return localStorage.getItem('soko-best-alerts') === 'on'; } catch { return false; } });
  const notifiedBestRef = useRef('');
  const [journalNotes, setJournalNotes] = useState<JournalNote[]>(loadJournalNotes);
  const [noteDirection, setNoteDirection] = useState<'BUY' | 'SELL' | 'HOLD'>('HOLD');
  const [noteThesis, setNoteThesis] = useState('');
  const [noteInvalidation, setNoteInvalidation] = useState('');
  const [noteLesson, setNoteLesson] = useState('');

  const loadConfig = useCallback(async (signal?: AbortSignal) => {
    try { setConfig(await getJson<ConfigData>('/api/config', signal)); } catch { /* keep fallback pair list */ }
  }, []);
  const loadSignals = useCallback(async (signal?: AbortSignal) => {
    const queueRetry = () => {
      if (signal?.aborted || signalRetryRef.current >= 3) return;
      signalRetryRef.current += 1;
      const retry = window.setTimeout(() => { void loadSignals(signal); }, 1500);
      signal?.addEventListener('abort', () => window.clearTimeout(retry), { once: true });
    };
    try {
      const response = await getJson<SignalRow[] | { rows?: SignalRow[]; generated_at?: string; data_mode?: string }>(`/api/signals?${new URLSearchParams({ bias_timeframe: 'H1' })}`, signal);
      const rows = Array.isArray(response) ? response : response.rows ?? [];
      if (!rows.length) throw new Error('Backend returned an empty signal scan');
      signalRetryRef.current = 0;
      if (!Array.isArray(response) && response.data_mode === 'scheduled_snapshot') {
        // Enrich snapshot rows with last-close/mini-spark from bundled workspace details when available.
        let details: Record<string, any> = {};
        try {
          const snap = await getJson<{ details?: Record<string, any> }>(new URL('workspace-snapshot.json', document.baseURI).toString(), signal);
          details = snap.details ?? {};
        } catch { /* ignore */ }
        const enriched = rows.map((row) => {
          if (!row || typeof row !== 'object') return row;
          const keyPrefix = `${row.pair}:${row.timeframe}:`;
          const detailKey = Object.keys(details).find(k => k === `${row.pair}:${row.timeframe}:${row.bias_timeframe ?? 'H1'}`) ?? Object.keys(details).find(k => k.startsWith(keyPrefix));
          const detail = detailKey ? details[detailKey] : null;
          const candles = Array.isArray(detail?.candles) ? detail.candles : [];
          const closes = candles.map((c: any) => Number(c?.close)).filter((n: number) => Number.isFinite(n));
          const last = closes.length ? closes[closes.length - 1] : undefined;
          const prev = closes.length > 1 ? closes[closes.length - 2] : undefined;
          const changePct = last !== undefined && prev ? ((last - prev) / prev) * 100 : row.changePct;
          return { ...row, price: row.price ?? last, changePct: row.changePct ?? changePct, spark: (row as any).spark?.length ? (row as any).spark : closes.slice(-24) };
        });
        setSignals(enriched);
        setScanSnapshotAt(response.generated_at ?? '');
        setScanDataMode('offline_snapshot');
        return;
      }
      const uniquePairs = Array.from(new Set(rows.map(row => row.pair)));
      const priceEntries = await Promise.all(uniquePairs.map(async pairCode => {
        try {
          const payload = await getJson<Candle[] | { candles: Candle[] }>(`/api/candles?${new URLSearchParams({ pair: pairCode, timeframe: 'M15', limit: '200' })}`, signal);
          const candles = Array.isArray(payload) ? payload : payload.candles ?? [];
          return [pairCode, { price: candles.length ? candles[candles.length - 1].close : undefined, changePct: changePercent(candles), spark: candles.slice(-24).map(candle => candle.close) }] as const;
        } catch { return [pairCode, { price: undefined, changePct: undefined, spark: [] as number[] }] as const; }
      }));
      const priceMap = new Map<string, { price?: number; changePct?: number; spark?: number[] }>(priceEntries);
      setSignals(rows.map(row => ({ ...row, ...(priceMap.get(row.pair) ?? {}), price: row.price ?? priceMap.get(row.pair)?.price })));
      setScanDataMode('live');
      setScanSnapshotAt('');
    } catch {
      if (signal?.aborted) return;
      try {
        const snapshot = await getJson<{ generated_at?: string; scan_rows?: SignalRow[] }>(new URL('scan-snapshot.json', document.baseURI).toString(), signal);
        if (signal?.aborted) return;
        const rows = Array.isArray(snapshot.scan_rows) ? snapshot.scan_rows : [];
        setSignals(rows);
        setScanSnapshotAt(snapshot.generated_at ?? '');
        setScanDataMode(rows.length ? 'offline_snapshot' : 'unavailable');
      } catch {
        if (!signal?.aborted) { setSignals([]); setScanDataMode('unavailable'); }
      }
      queueRetry();
    }
  }, []);
  const loadCandles = useCallback(async (nextPair: string, entryTf: string, signal?: AbortSignal) => {
    const key = `${nextPair}:${entryTf}`;
    if (candleKeyRef.current !== key) {
      candleKeyRef.current = key;
      setQuickCandles([]);
    }
    setCandlesLoading(true);
    try {
      const query = new URLSearchParams({ pair: nextPair, timeframe: entryTf, limit: '600' });
      const payload = await getJson<Candle[] | { candles: Candle[] }>(`/api/candles?${query}`, signal);
      const candles = Array.isArray(payload) ? payload : payload.candles ?? [];
      if (!signal?.aborted) setQuickCandles(candles);
    } catch {
      // Snapshot-mode fallback: read candles bundled into workspace snapshot.
      try {
        const snap = await getJson<{ details?: Record<string, any> }>(new URL('workspace-snapshot.json', document.baseURI).toString(), signal);
        const details = snap.details ?? {};
        const exact = details[`${nextPair}:${entryTf}:H1`] ?? details[`${nextPair}:${entryTf}:H4`] ?? details[`${nextPair}:${entryTf}:D1`] ?? details[Object.keys(details).find(k => k.startsWith(`${nextPair}:${entryTf}:`)) ?? ''];
        const candles = Array.isArray(exact?.candles) ? exact.candles : [];
        if (!signal?.aborted) setQuickCandles(candles);
      } catch {
        if (!signal?.aborted) setQuickCandles([]);
      }
    } finally {
      if (!signal?.aborted) setCandlesLoading(false);
    }
  }, []);
  const loadAnalysis = useCallback(async (nextPair: string, entryTf: string, nextBiasTf: string, signal?: AbortSignal) => {
    const key = `${nextPair}:${entryTf}:${nextBiasTf}`;
    setLoading(true);
    setAnalysisError('');
    if (analysisKeyRef.current !== key) setAnalysis(null);
    try {
      const query = new URLSearchParams({ pair: nextPair, timeframe: entryTf, bias_timeframe: nextBiasTf, no_news: '0' });
      const payload = await getJson<Analysis>(`/api/analysis?${query}`, signal);
      if (!signal?.aborted) {
        analysisKeyRef.current = key;
        setAnalysis(payload);
      }
    } catch (error) {
      // Snapshot-mode fallback: read compact analysis from workspace snapshot.
      try {
        const snap = await getJson<{ details?: Record<string, any> }>(new URL('workspace-snapshot.json', document.baseURI).toString(), signal);
        const details = snap.details ?? {};
        const exact = details[`${nextPair}:${entryTf}:${nextBiasTf}`] ?? details[Object.keys(details).find(k => k.startsWith(`${nextPair}:${entryTf}:`)) ?? ''];
        if (exact && !signal?.aborted) {
          analysisKeyRef.current = key;
          setAnalysis(exact as Analysis);
          setAnalysisError('');
          return;
        }
      } catch { /* ignore */ }
      if (!signal?.aborted) {
        if (analysisKeyRef.current !== key) setAnalysis(null);
        setAnalysisError(error instanceof Error ? error.message : 'Backend analysis failed');
      }
    } finally {
      if (!signal?.aborted) setLoading(false);
    }
  }, []);
  const loadSystem = useCallback(async (signal?: AbortSignal) => {
    const automationRequest = getJson<AutomationStatus>('/api/automation', signal);
    void automationRequest.then(setAutomation).catch(() => undefined);
    const signalReviewRequest = getJson<SignalReviewStatus>('/api/signal-review?limit=200', signal);
    void signalReviewRequest.then(setSignalReview).catch(() => undefined);
    const results = await Promise.allSettled([
      getJson<SystemStatus>('/api/system', signal),
      automationRequest,
      getJson<PerformanceStatus>('/api/performance', signal),
      getJson<HealthStatus>('/api/health', signal),
      signalReviewRequest,
    ]);
    if (results[0].status === 'fulfilled') setSystem(results[0].value);
    if (results[1].status === 'fulfilled') setAutomation(results[1].value);
    if (results[2].status === 'fulfilled') setPerformance(results[2].value);
    if (results[3].status === 'fulfilled') setHealth(results[3].value);
    if (results[4].status === 'fulfilled') setSignalReview(results[4].value);
    const scheduledSnapshot = results[0].status === 'fulfilled' ? results[0].value.mode === 'scheduled_snapshot' : false;
    const systemSnapshotTime = results[0].status === 'fulfilled' ? results[0].value.time : '';
    if (scheduledSnapshot) {
      setJournalDataMode('offline_snapshot');
      setJournalSnapshotAt(systemSnapshotTime);
    }
    const needsSnapshot = results[2].status !== 'fulfilled' || results[4].status !== 'fulfilled';
    if (needsSnapshot) {
      try {
        const snapshot = await getJson<JournalSnapshot>(new URL('journal-snapshot.json', document.baseURI).toString(), signal);
        if (results[2].status !== 'fulfilled') setPerformance(snapshot.performance);
        if (results[4].status !== 'fulfilled') setSignalReview(snapshot.signal_review);
        setJournalSnapshotAt(snapshot.generated_at);
        setJournalDataMode('offline_snapshot');
      } catch {
        setJournalDataMode(results[2].status === 'fulfilled' || results[4].status === 'fulfilled' ? 'live' : 'unavailable');
      }
    } else if (!scheduledSnapshot) {
      setJournalDataMode('live');
      setJournalSnapshotAt('');
    }
  }, []);

  useEffect(() => { try { localStorage.setItem('soko-theme', light ? 'light' : 'dark'); } catch {} }, [light]);
  useEffect(() => { try { localStorage.setItem('soko-sidebar-compact', sidebarCompact ? 'on' : 'off'); } catch {} }, [sidebarCompact]);
  useEffect(() => {
    try {
      sessionStorage.setItem(PAGE_KEY, page);
      const url = new URL(window.location.href);
      url.searchParams.set('page', page.toLowerCase().replace(/\s+/g, '-'));
      window.history.replaceState(window.history.state, '', `${url.pathname}${url.search}${url.hash}`);
    } catch { /* page persistence is best-effort in restricted browser contexts */ }
  }, [page]);
  useEffect(() => { window.scrollTo({ top: 0, behavior: 'smooth' }); }, [page]);
  useEffect(() => { try { localStorage.setItem('soko-poi-role', poiRole); } catch {} }, [poiRole]);
  useEffect(() => { try { localStorage.setItem('soko-chart-overlays', JSON.stringify(overlays)); } catch {} }, [overlays]);
  useEffect(() => { try { localStorage.setItem('soko-chart-stars', JSON.stringify(starredOverlays)); } catch {} }, [starredOverlays]);
  useEffect(() => { try { localStorage.setItem('soko-chart-focus', chartFocus); } catch {} }, [chartFocus]);
  useEffect(() => { try { localStorage.setItem('soko-chart-labels', showOverlayLabels ? 'on' : 'off'); } catch {} }, [showOverlayLabels]);
  useEffect(() => { try { localStorage.setItem('soko-best-alerts', browserAlerts ? 'on' : 'off'); } catch {} }, [browserAlerts]);
  useEffect(() => { try { localStorage.setItem(JOURNAL_NOTES_KEY, JSON.stringify(journalNotes)); } catch {} }, [journalNotes]);
  useEffect(() => { if (!toast) return; const t = setTimeout(() => setToast(''), 4000); return () => clearTimeout(t); }, [toast]);
  useEffect(() => { if (authState !== 'authenticated') return; const controller = new AbortController(); void loadConfig(controller.signal); void loadSignals(controller.signal); void loadSystem(controller.signal); return () => controller.abort(); }, [authState, loadConfig, loadSignals, loadSystem]);
  useEffect(() => {
    if (authState !== 'authenticated') return;
    const refreshCompletedCandleViews = () => {
      if (document.visibilityState !== 'visible') return;
      setUpdated(new Date());
      void loadSignals();
      void loadSystem();
      void loadCandles(pair, tf);
      void loadAnalysis(pair, tf, biasTf);
    };
    const timer = window.setInterval(refreshCompletedCandleViews, 60 * 1000);
    document.addEventListener('visibilitychange', refreshCompletedCandleViews);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener('visibilitychange', refreshCompletedCandleViews);
    };
  }, [authState, pair, tf, biasTf, loadSignals, loadSystem, loadCandles, loadAnalysis]);
  useEffect(() => {
    if (authState !== 'authenticated' || page !== 'Automation' || automation?.status !== 'warming') return;
    let active = true;
    let timer = 0;
    const pollWarmSnapshot = async () => {
      try {
        const latest = await getJson<AutomationStatus>('/api/automation');
        if (!active) return;
        setAutomation(latest);
        if (latest.status === 'warming') timer = window.setTimeout(() => void pollWarmSnapshot(), 1800);
      } catch {
        if (active) timer = window.setTimeout(() => void pollWarmSnapshot(), 3000);
      }
    };
    timer = window.setTimeout(() => void pollWarmSnapshot(), 900);
    return () => { active = false; window.clearTimeout(timer); };
  }, [authState, page, automation?.status]);
  useEffect(() => {
    if (authState !== 'authenticated') return;
    const controller = new AbortController();
    void loadCandles(pair, tf, controller.signal);
    void loadAnalysis(pair, tf, biasTf, controller.signal);
    return () => controller.abort();
  }, [authState, pair, tf, biasTf, loadCandles, loadAnalysis]);

  const pairs = useMemo(
    () => Array.from(new Set([...(config?.pairs ?? []), ...FALLBACK_PAIRS])),
    [config?.pairs],
  );
  const labels = useMemo(
    () => ({ ...FALLBACK_LABELS, ...(config?.labels ?? {}) }),
    [config?.labels],
  );
  const pairLabel = labels[pair] ?? pair.replace(/_/g, '/');
  const hasBackend = Boolean((analysis?.candles?.length ? analysis.candles : quickCandles).length);
  const allCandles = analysis?.candles?.length ? analysis.candles : quickCandles;
  const effectiveCount = Math.min(viewCount, Math.max(MIN_VISIBLE_BARS, allCandles.length));
  const maxOffset = Math.max(0, allCandles.length - effectiveCount);
  const safeOffset = Math.min(viewOffset, maxOffset);
  const chartCandles = useMemo(() => {
    const end = allCandles.length - safeOffset;
    return allCandles.slice(Math.max(0, end - effectiveCount), end);
  }, [allCandles, effectiveCount, safeOffset]);
  const lastCandle = chartCandles[chartCandles.length - 1];
  const lastClose = lastCandle?.close ?? 0;
  const pairChange = hasBackend ? changePercent(allCandles) : undefined;
  const chartMin = useMemo(() => {
    if (!chartCandles.length) return 0;
    const low = Math.min(...chartCandles.map(c => c.low));
    const high = Math.max(...chartCandles.map(c => c.high));
    const pad = Math.max((high - low) * .08, Math.abs(high || 1) * .0002, .00001);
    return low - pad;
  }, [chartCandles]);
  const chartMax = useMemo(() => {
    if (!chartCandles.length) return 1;
    const low = Math.min(...chartCandles.map(c => c.low));
    const high = Math.max(...chartCandles.map(c => c.high));
    const pad = Math.max((high - low) * .08, Math.abs(high || 1) * .0002, .00001);
    return high + pad;
  }, [chartCandles]);
  const miniBounds = useMemo(() => {
    if (!allCandles.length) return { low: 0, high: 1 };
    const low = Math.min(...allCandles.map(c => c.close));
    const high = Math.max(...allCandles.map(c => c.close));
    return { low, high: high > low ? high : low + 1 };
  }, [allCandles]);
  const miniStart = Math.max(0, allCandles.length - safeOffset - effectiveCount);
  const miniX = allCandles.length ? (miniStart / allCandles.length) * 1000 : 0;
  const miniWidth = allCandles.length ? clamp((effectiveCount / allCandles.length) * 1000, 6, 1000) : 1000;
  const miniPath = allCandles.length > 1 ? allCandles.map((candle, index) => {
    const x = (index / (allCandles.length - 1)) * 1000;
    const y = 47 - ((candle.close - miniBounds.low) / (miniBounds.high - miniBounds.low)) * 40;
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  }).join(' ') : '';
  const selectedSnapshotRow = signals.find(row => row.pair === pair && row.timeframe === tf);
  const snapshotDetail = (selectedSnapshotRow?.analysis as any) ?? null;
  const detail = (analysis?.analysis ?? snapshotDetail) as any;
  const analysisTs = analysis?.server_time ?? (selectedSnapshotRow as any)?.server_time ?? '';
  const dataMode = analysis?.data_mode ?? (scanDataMode === 'offline_snapshot' ? 'scheduled_snapshot' : analysis ? 'live' : 'unavailable');
  const hasMarketData = Boolean(hasBackend || detail || selectedSnapshotRow);
  const scoreValue = analysis?.score ?? (selectedSnapshotRow as any)?.score ?? null;
  const technicalValue = analysis?.technical ?? (selectedSnapshotRow as any)?.technical ?? null;
  const fundamentalValue = analysis?.fundamental ?? (selectedSnapshotRow as any)?.fundamental ?? null;
  const sentimentValue = analysis?.sentiment ?? (selectedSnapshotRow as any)?.sentiment ?? null;
  const adxValue = analysis?.adx ?? (selectedSnapshotRow as any)?.adx ?? null;
  const snapshotStale = Boolean((analysis as any)?.snapshot_stale) || (selectedSnapshotRow as any)?.snapshot_data_status === 'stale' || (detail as any)?.freshness_status === 'stale';
  const chartY = (value: number) => clamp(300 - ((value - chartMin) / Math.max(chartMax - chartMin, .00001)) * 270, 18, 304);
  const step = 1000 / Math.max(1, chartCandles.length - 1);
  const chartX = (index: number) => 20 + index * step;
  const guide = detail?.chart_guides;
  const guideIndexByTimestamp = useMemo(
    () => new Map(chartCandles.map((candle, index) => [timeKey(candle.timestamp_utc), index] as const)),
    [chartCandles],
  );
  const selectedCandleIndex = Math.min(selectedCandle, Math.max(0, chartCandles.length - 1));
  const selectedCandleRow = chartCandles[selectedCandleIndex] ?? lastCandle;
  useEffect(() => {
    const replay = historicalReplayRef.current;
    if (!replay || replay.pair !== pair || replay.timeframe !== tf || analysis?.pair !== pair || analysis.timeframe !== tf || !allCandles.length) return;
    const target = timeKey(replay.reference_ts);
    const index = allCandles.findIndex(candle => timeKey(candle.timestamp_utc) === target);
    if (index < 0) return;
    const offset = clamp(allCandles.length - index - Math.floor(effectiveCount / 2), 0, maxOffset);
    const start = Math.max(0, allCandles.length - offset - effectiveCount);
    setViewOffset(offset);
    setSelectedCandle(index - start);
  }, [allCandles, pair, tf, analysis?.pair, analysis?.timeframe, effectiveCount, maxOffset]);
  const selectedCandleKey = selectedCandleRow ? timeKey(selectedCandleRow.timestamp_utc) : Number.NaN;
  const candleFeatureByKey = useMemo(() => {
    const map = new Map<number, CandleFeatureSnapshot>();
    Object.values(guide?.candle_features ?? {}).forEach(item => map.set(timeKey(item.timestamp), item));
    return map;
  }, [guide?.candle_features]);
  const selectedCandleSnapshot = useMemo(() => {
    if (!Number.isFinite(selectedCandleKey)) return null;
    return candleFeatureByKey.get(selectedCandleKey) ?? null;
  }, [candleFeatureByKey, selectedCandleKey]);
  const candleFeatures = selectedCandleSnapshot?.features ?? [];
  const candleMetrics = selectedCandleSnapshot?.metrics ?? {};
  const guidePoints = (key: string) => {
    const stamps = guide?.timestamps ?? [];
    const values = guide?.series?.[key] ?? [];
    const points: Array<{ x: number; y: number; index: number; price: number }> = [];
    stamps.forEach((stamp, i) => {
      const index = guideIndexByTimestamp.get(timeKey(stamp));
      const price = values[i];
      if (index === undefined || price === undefined || price === null || !Number.isFinite(price)) return;
      points.push({ x: chartX(index), y: chartY(price), index, price });
    });
    return points;
  };
  const guidePath = (key: string) => guidePoints(key).map(point => `${point.x.toFixed(1)},${point.y.toFixed(1)}`).join(' ');
  const rsiY = (value: number) => clamp(78 - value * 0.7, 8, 80);
  const rsiVisiblePoints = guidePoints('rsi_14').map(point => ({ ...point, sy: rsiY(point.price) }));
  const rsiPath = rsiVisiblePoints.map(point => `${point.x.toFixed(1)},${point.sy.toFixed(1)}`).join(' ');
  const rsiMarkers = chartCandles.flatMap((candle, index) => {
    const snapshot = candleFeatureByKey.get(timeKey(candle.timestamp_utc));
    const feature = snapshot?.features.find(item => item.kind === 'RSI_BULL_DIV' || item.kind === 'RSI_BEAR_DIV');
    if (!feature) return [];
    const price = rsiVisiblePoints.find(point => point.index === index)?.price ?? 50;
    return [{ index, x: chartX(index), y: rsiY(price), bull: feature.kind === 'RSI_BULL_DIV', label: feature.label }];
  }).slice(-8);
  const guideMarkers = useMemo(() => (guide?.markers ?? []).flatMap(marker => {
    const index = guideIndexByTimestamp.get(timeKey(marker.timestamp));
    if (index === undefined || marker.price === null || !Number.isFinite(marker.price)) return [];
    return [{ ...marker, index, x: chartX(index), y: chartY(marker.price) }];
  }).slice(0, 8), [guide?.markers, guideIndexByTimestamp, step, chartMin, chartMax]);
  const selectedTrendline = guide?.trendline ?? null;
  const trendlineIndex = (end: TrendlineEnd) => {
    const byTime = guideIndexByTimestamp.get(timeKey(end.timestamp));
    if (byTime !== undefined) return byTime;
    const offset = chartCandles.length - (guide?.timestamps.length ?? chartCandles.length);
    return clamp(offset + end.bar, 0, chartCandles.length - 1);
  };
  const trendLine = selectedTrendline ? (() => {
    const startIndex = trendlineIndex(selectedTrendline.start);
    const endIndex = trendlineIndex(selectedTrendline.end);
    return {
      x1: chartX(startIndex), y1: chartY(selectedTrendline.start.price),
      x2: chartX(endIndex), y2: chartY(selectedTrendline.end.price),
      color: selectedTrendline.direction === 'BEARISH' ? '#8b5cf6' : '#e879f9',
      labelX: clamp(Math.min(chartX(startIndex), chartX(endIndex)), 24, 930),
      labelY: clamp(Math.min(chartY(selectedTrendline.start.price), chartY(selectedTrendline.end.price)) - 8, 24, 302),
    };
  })() : null;
  const signal = analysis?.signal ?? 'HOLD';
  const decision = analysis?.final_decision;
  const selectedSnapshotPois = (selectedSnapshotRow?.analysis as any)?.pois ?? [];
  const pois = Array.isArray(detail?.pois) ? detail.pois : selectedSnapshotPois;
  const poiDetailsAvailable = Array.isArray(detail?.pois) || Array.isArray((selectedSnapshotRow?.analysis as any)?.pois);
  const zonePois = useMemo(
    () => pois.filter(poi => hasZone(poi) && /FVG|OB/.test(poi.kind)).slice(0, 6),
    [pois],
  );
  const sortedPois = useMemo(() => [...pois].sort((a, b) => roleRank(a.role) - roleRank(b.role) || Number(a.distance_atr) - Number(b.distance_atr) || Number(b.strength) - Number(a.strength)), [pois]);
  const visiblePois = useMemo(() => sortedPois.filter(p => poiRole === 'all' || (p.role ?? 'entry') === poiRole), [sortedPois, poiRole]);
  const selectedPoiData = visiblePois.length ? visiblePois[Math.min(selectedPoi ?? 0, visiblePois.length - 1)] : null;
  const nearestPoi = useMemo(() => [...pois].sort((a, b) => Number(a.distance_atr) - Number(b.distance_atr))[0], [pois]);
  const biasAnchor = pois.find(p => p.role === 'bias');
  const entryTrigger = pois.find(p => p.role === 'entry');
  const fvgCount = pois.filter(p => p.kind.includes('FVG')).length;
  const obCount = pois.filter(p => p.kind.includes('OB')).length;
  const riskPointsRaw = analysis?.risk?.sl_points ?? detail?.risk?.sl_points;
  const riskPoints = Number.isFinite(Number(riskPointsRaw)) ? Number(riskPointsRaw) : null;
  const confirmedEntry = detail?.entry ?? null;
  const confirmedStop = detail?.stop_loss ?? null;
  const confirmedLadder = detail?.take_profit_ladder ?? [];
  const confirmedTp2 = confirmedLadder.find(p => Number(p.ratio) === 2)?.price ?? detail?.take_profit ?? null;
  const hasConfirmedPlan = confirmedEntry !== null && confirmedStop !== null && confirmedTp2 !== null;
  const referencePlan = detail?.reference_plan ?? null;
  const watchEntry = referencePlan?.entry ?? null;
  const watchStop = referencePlan?.stop_loss ?? null;
  const watchLadder = referencePlan?.take_profit_ladder ?? [];
  const watchTp2 = watchLadder.find(p => Number(p.ratio) === 2)?.price ?? referencePlan?.take_profit ?? null;
  const hasWatchPlan = !hasConfirmedPlan && watchEntry !== null && watchStop !== null && watchTp2 !== null;
  const planEntry = hasConfirmedPlan ? confirmedEntry : watchEntry;
  const shownPrice = (value?: number | null) => (hasBackend || planEntry !== null ? fmtPrice(value) : '—');
  const planStop = hasConfirmedPlan ? confirmedStop : watchStop;
  const ladder = hasConfirmedPlan ? confirmedLadder : hasWatchPlan ? watchLadder : [];
  const planTp2 = hasConfirmedPlan ? confirmedTp2 : watchTp2;
  const planDirection = planEntry !== null && planStop !== null ? (planStop > planEntry ? 'SELL' : 'BUY') : null;
  const displayDirection = planDirection ?? 'BUY';
  const referenceEntry = planEntry;
  const referenceStop = planStop;
  const referenceTp2 = planTp2;
  // Derive the displayed risk metrics from the same entry, stop and TP2 shown
  // below. The generic engine risk fields can describe a different fallback.
  const planStopDistance = referenceEntry !== null && referenceStop !== null
    ? Math.abs(referenceStop - referenceEntry)
    : null;
  const planRiskReward = planStopDistance && referenceEntry !== null && referenceTp2 !== null
    ? Math.abs(referenceTp2 - referenceEntry) / planStopDistance
    : null;
  const displayLadder = hasConfirmedPlan || hasWatchPlan ? ladder : [];
  const hasPlan = hasConfirmedPlan;
  const hasReferencePlan = hasWatchPlan;
  const planBasis = hasConfirmedPlan
    ? detail?.entry_basis ?? 'Completed candle close after POI rejection'
    : hasWatchPlan
      ? referencePlan?.basis ?? 'Levels from completed-candle structure · watch only until POI confirmation.'
      : 'Levels require a completed POI rejection candle and structural invalidation.';
  const directionLine = displayDirection === 'SELL' ? 'Stop above entry · targets below entry' : 'Stop below entry · targets above entry';
  const levelY = (value?: number | null) => value === undefined || value === null || !Number.isFinite(value) ? null : chartY(value);
  const rectFor = (high?: number | null, low?: number | null) => {
    const top = levelY(high), bottom = levelY(low);
    if (top === null || bottom === null) return null;
    return { y: Math.min(top, bottom), height: Math.max(6, Math.abs(top - bottom)) };
  };
  const planIsReference = !hasConfirmedPlan && hasReferencePlan;
  const planLevels = [
    { label: `${planIsReference ? 'REF ' : ''}ENTRY`, price: referenceEntry, color: '#60a5fa', dash: undefined, opacity: planIsReference ? .35 : .8 },
    { label: `${planIsReference ? 'REF ' : ''}STOP`, price: referenceStop, color: '#fb7185', dash: '4 4', opacity: planIsReference ? .3 : .75 },
    ...displayLadder.map((tp, i) => ({
      label: `${planIsReference ? 'REF ' : ''}${tp.label.toUpperCase()} ${fmtPrice(tp.price)}`,
      price: tp.price,
      color: '#34d399',
      dash: i === 1 ? undefined : '3 5',
      opacity: planIsReference ? (i === 1 ? .4 : .28) : (i === 1 ? .8 : .42 + i * .08),
    })),
  ].filter(level => level.price !== null && Number.isFinite(Number(level.price)));
  const planArrowPath = hasPlan && referenceTp2 !== null
    ? `M830 ${levelY(referenceEntry) ?? 160} L875 ${levelY(referenceTp2) ?? 160}`
    : '';
  const probabilities = analysis?.probabilities ?? {};
  const topProbability = Object.entries(probabilities).sort((a, b) => Number(b[1]) - Number(a[1]))[0];
  const gates = decision?.checks ?? [];
  const requiredGates = gates.filter(check => check.required && check.applicable !== false).slice(0, 3);
  const evidence = decision?.evidence ?? detail?.evidence ?? [];
  const directionalEvidence = evidence.filter(item => item.present && ['BULLISH', 'BEARISH'].includes(item.direction));
  const evidenceBull = directionalEvidence.filter(item => item.direction === 'BULLISH').length;
  const evidenceBear = directionalEvidence.filter(item => item.direction === 'BEARISH').length;
  const evidenceNeutral = evidence.filter(item => item.present && !['BULLISH', 'BEARISH'].includes(item.direction)).length;
  const evidenceTotal = Math.max(1, evidenceBull + evidenceBear + evidenceNeutral);
  const evidenceBullPct = evidenceBull / evidenceTotal * 100;
  const evidenceBearPct = evidenceBear / evidenceTotal * 100;
  const evidenceNeutralPct = evidenceNeutral / evidenceTotal * 100;
  const weights = config?.weights ?? { technical_smc: .4, fundamental: .35, sentiment: .25 };
  const allRequiredGates = gates.filter(check => check.required && check.applicable !== false);
  const shownGates = gateView === 'required' ? allRequiredGates : gates;
  const requiredPassed = allRequiredGates.filter(check => check.passed).length;
  const engineRows = [
    { name: 'Technical / SMC', weight: Number(weights.technical_smc ?? weights.technical ?? .4), value: technicalValue, bar: 'bg-emerald-400', tone: 'text-emerald-400' },
    { name: 'Fundamental', weight: Number(weights.fundamental ?? .35), value: fundamentalValue, bar: 'bg-blue-400', tone: 'text-blue-400' },
    { name: 'Sentiment', weight: Number(weights.sentiment ?? .25), value: sentimentValue, bar: 'bg-violet-400', tone: 'text-violet-400' },
  ];
  const activeEngineWeight = engineRows.filter(row => row.value !== null && Math.abs(Number(row.value) - 50) > 1).reduce((sum, row) => sum + row.weight, 0) || engineRows.reduce((sum, row) => sum + row.weight, 0) || 1;
  const decisionEngine = decision?.engine;
  const backendReasons = analysis?.reasons ?? [];
  const utcHour = new Date().getUTCHours();
  const session = utcHour >= 7 && utcHour < 10 ? 'London open' : utcHour >= 12 && utcHour < 15 ? 'NY open' : utcHour >= 12 && utcHour < 16 ? 'Overlap' : 'Between sessions';
  const systemHealthy = system?.status === 'healthy' && health?.status === 'ok';
  const systemHealthScore = system?.services.length ? system.services.reduce((sum, service) => sum + clamp(service.score, 0, 100), 0) / system.services.length : 0;
  const uptimeText = system ? `${Math.floor(system.uptime_seconds / 3600)}h ${Math.floor((system.uptime_seconds % 3600) / 60)}m` : '—';
  const freshnessText = system?.freshness_minutes !== undefined && system.freshness_minutes !== null ? `${Math.round(system.freshness_minutes)}m` : '—';
  const serviceTone = (status: string) => ['online', 'ready', 'armed', 'healthy', 'operational', 'connected', 'ok'].includes(status.toLowerCase()) ? 'emerald' : ['warming', 'connecting', 'checking', 'closed'].some(state => status.toLowerCase().includes(state)) ? 'amber' : 'rose';
  const watchRows = pairs.map(code => {
    const pairRows = signals.filter(item => item.pair === code);
    const recommendation = pairRows.find(item => item.recommended_setup)?.recommended_setup;
    const row = pairRows.find(item => item.timeframe === (recommendation?.timeframe ?? 'M15'));
    const active = code === pair;
    return {
      code, label: labels[code] ?? code.replace(/_/g, '/'),
      setup: recommendation,
      price: active && analysis?.candles?.length ? lastClose : row?.price,
      change: active && analysis?.candles?.length ? pairChange : row?.changePct,
      spark: active && allCandles.length ? allCandles.slice(-24).map(candle => candle.close) : row?.spark,
      signal: recommendation
        ? recommendation.actionable ? recommendation.signal ?? 'HOLD' : 'HOLD'
        : row?.final_decision?.actionable ? row.signal : active ? signal : 'HOLD',
      bias: recommendation?.actionable ? recommendation.bias ?? row?.bias ?? 'NEUTRAL' : row?.bias ?? (active ? detail?.bias ?? 'NEUTRAL' : 'NEUTRAL'),
    };
  });
  const pairRecommendations = pairs.map(code => {
    const setup = signals.find(item => item.pair === code && item.recommended_setup)?.recommended_setup ?? null;
    return { code, label: labels[code] ?? code.replace(/_/g, '/'), setup };
  });
  const actionableCount = scanDataMode === 'live' ? signals.filter(row => row.final_decision?.actionable).length : 0;
  const automationActions: AutomationActionable[] = Array.isArray(automation?.actionable) ? automation!.actionable : [];
  const automationNextRun = automation?.schedule?.next_run ? new Date(automation.schedule.next_run) : null;
  const automationNextRunText = automationNextRun && !Number.isNaN(automationNextRun.getTime())
    ? `${automationNextRun.toLocaleTimeString()} · ${automationNextRun.toISOString().slice(11, 16)} UTC`
    : '—';
  const automationTopSignal = signals.map(rankSignal).sort((a, b) => b.smartScore - a.smartScore)[0];
  const automationPlannedScans = Math.max(0, Number(automation?.coverage.pairs ?? 0) * Number(automation?.coverage.timeframes ?? 0));
  const automationScanCoverage = automationPlannedScans ? clamp(Number(automation?.coverage.scans ?? 0) / automationPlannedScans * 100, 0, 100) : 0;
  const automationActionRate = automation?.coverage.scans ? clamp(automationActions.length / automation.coverage.scans * 100, 0, 100) : 0;
  const signalAccuracySeries = useMemo(() => {
    const matured = (signalReview?.rows ?? [])
      .filter(row => row.status === 'MATURED' && (row.signal === 'BUY' || row.signal === 'SELL') && row.correct !== null)
      .sort((a, b) => Date.parse(a.reference_ts) - Date.parse(b.reference_ts));
    return matured.map((row, index) => {
      const window = matured.slice(Math.max(0, index - 9), index + 1);
      const accuracy = window.filter(item => item.correct === true).length / window.length;
      return { key: row.signal_key, accuracy: accuracy * 100, count: window.length, timestamp: row.reference_ts };
    });
  }, [signalReview]);
  const signalAccuracyCurve = signalAccuracySeries.map((point, index) =>
    `${(index / Math.max(signalAccuracySeries.length - 1, 1)) * 600},${112 - point.accuracy * .95}`,
  ).join(' ');
  const signalConditionBreakdown = useMemo(() => {
    const groups = new Map<string, { pair: string; timeframe: string; style: string; phase: string; wins: number; samples: number }>();
    (signalReview?.rows ?? []).filter(row => row.status === 'MATURED' && (row.signal === 'BUY' || row.signal === 'SELL') && row.correct !== null).forEach(row => {
      const phase = row.entry_context?.phase ?? 'unknown';
      const key = `${row.pair}|${row.timeframe}|${row.style}|${phase}`;
      const bucket = groups.get(key) ?? { pair: row.label, timeframe: row.timeframe, style: row.style, phase, wins: 0, samples: 0 };
      bucket.samples += 1;
      if (row.correct) bucket.wins += 1;
      groups.set(key, bucket);
    });
    return Array.from(groups.values()).sort((a, b) => b.samples - a.samples || b.wins / b.samples - a.wins / a.samples);
  }, [signalReview]);
  const signalBiasBreakdown = useMemo(() => {
    const groups = new Map<string, { bias: string; alignment: string; calls: number; wins: number }>();
    (signalReview?.rows ?? []).filter(row => row.status === 'MATURED' && (row.signal === 'BUY' || row.signal === 'SELL') && row.correct !== null).forEach(row => {
      const bias = row.decision_snapshot?.quality_bias ?? row.decision_snapshot?.bias ?? 'NEUTRAL';
      const aligned = (row.signal === 'BUY' && bias === 'BULLISH') || (row.signal === 'SELL' && bias === 'BEARISH');
      const alignment = aligned ? 'aligned' : 'counter/neutral';
      const key = `${bias}|${alignment}`;
      const bucket = groups.get(key) ?? { bias, alignment, calls: 0, wins: 0 };
      bucket.calls += 1;
      if (row.correct) bucket.wins += 1;
      groups.set(key, bucket);
    });
    return Array.from(groups.values()).sort((a, b) => b.calls - a.calls);
  }, [signalReview]);
  // Rank the complete scan universe so the agent feed can surface any valid
  // pair/timeframe setup without a user-selected timeframe filter.
  const signalRows = useMemo(() => signals.filter((row): row is SignalRow => Boolean(row && typeof row.pair === 'string' && typeof row.timeframe === 'string' && !row.error && typeof (row as any).score === 'number')), [signals]);
  const rankedSignals = useMemo(() => signalRows.map(rankSignal).sort((a, b) => b.smartScore - a.smartScore || Number(b.confidence ?? 0) - Number(a.confidence ?? 0)), [signalRows]);
  const validSignals = useMemo(() => rankedSignals.filter(row => row.final_decision?.actionable), [rankedSignals]);
  const assistantContext = useMemo<AssistantContext>(() => {
    const snapshotSetup = rankedSignals.find(row => row.pair === pair && row.timeframe === tf);
    const snapshotDecision = snapshotSetup?.final_decision;
    const currentDecision = analysis?.final_decision ?? snapshotDecision;
    const probabilities = Object.entries(analysis?.probabilities ?? snapshotSetup?.probabilities ?? {}).filter(([, value]) => Number.isFinite(Number(value)));
    const topProbability = probabilities.sort((a, b) => Number(b[1]) - Number(a[1]))[0];
    const probabilityLabel = topProbability
      ? `${topProbability[0]} ${Math.round(Number(topProbability[1]) * (Number(topProbability[1]) <= 1 ? 100 : 1))}%`
      : '';
    const latestCompleted = allCandles[allCandles.length - 1];
    const freshnessLabel = detail?.freshness_status
      ?? snapshotSetup?.snapshot_data_status
      ?? (snapshotDecision?.failed_gates?.includes('Fresh completed-candle data required') ? 'stale' : snapshotSetup?.price_age_minutes !== undefined ? `${Math.round(snapshotSetup.price_age_minutes)}m candle age` : 'freshness unknown');
    return {
      page, pair, pairLabel, timeframe: tf, biasTimeframe: biasTf,
      signal: analysis?.signal ?? snapshotSetup?.signal ?? signal,
      bias: detail?.bias ?? snapshotSetup?.bias ?? '',
      phase: detail?.phase ?? snapshotSetup?.phase ?? '',
      trigger: analysis?.reasons?.join('; ') ?? snapshotSetup?.reasons?.join('; ') ?? '',
      failedGates: currentDecision?.failed_gates?.join('; ') ?? '',
      actionable: analysis ? analysis.should_trade === true : snapshotDecision?.actionable === true,
      setupGrade: currentDecision?.setup_grade ?? snapshotSetup?.recommended_setup?.setup_grade ?? '',
      decisionSummary: currentDecision?.summary ?? snapshotSetup?.recommended_setup?.summary ?? '',
      holdReason: currentDecision?.hold_reason ?? snapshotSetup?.recommended_setup?.hold_reason ?? '',
      price: latestCompleted?.close ?? snapshotSetup?.price ?? null,
      entry: referenceEntry ?? snapshotSetup?.entry ?? snapshotSetup?.reference_plan?.entry ?? null,
      stopLoss: referenceStop ?? snapshotSetup?.stop_loss ?? snapshotSetup?.reference_plan?.stop_loss ?? null,
      target: referenceTp2 ?? snapshotSetup?.take_profit ?? snapshotSetup?.reference_plan?.take_profit ?? null,
      technical: analysis?.technical ?? snapshotSetup?.technical ?? null,
      fundamental: analysis?.fundamental ?? snapshotSetup?.fundamental ?? null,
      sentiment: analysis?.sentiment ?? snapshotSetup?.sentiment ?? null,
      adx: analysis?.adx ?? snapshotSetup?.adx ?? null,
      topProbability: probabilityLabel,
      newsLockout: analysis ? analysis.news_lockout : snapshotSetup?.news_lockout ?? null,
      dataMode: analysisError ? 'unavailable' : `${analysis ? 'live analysis' : scanDataMode === 'offline_snapshot' ? 'scheduled snapshot' : scanDataMode} · ${freshnessLabel}`,
      candleTimestamp: latestCompleted?.timestamp_utc ?? snapshotSetup?.reference_ts ?? '',
    };
  }, [page, pair, pairLabel, tf, biasTf, signal, decision, allCandles, referenceEntry, referenceStop, referenceTp2, analysis, analysisError, scanDataMode, rankedSignals, detail]);
  useEffect(() => {
    if (scanDataMode !== 'live' || manualMarketSelectionRef.current || autoSetupOpenedRef.current) return;
    const available = pairRecommendations
      .filter(item => item.setup?.actionable && (item.setup.signal === 'BUY' || item.setup.signal === 'SELL'))
      .sort((a, b) => Number(b.setup?.score ?? 0) - Number(a.setup?.score ?? 0));
    const setup = available.find(item => item.code === pair)?.setup ?? available[0]?.setup;
    if (!setup?.timeframe) return;
    autoSetupOpenedRef.current = true;
    if (setup.pair === pair && setup.timeframe === tf && (setup.bias_timeframe ?? 'H1') === biasTf) return;
    setPair(setup.pair);
    setTf(setup.timeframe);
    setBiasTf(setup.bias_timeframe ?? 'H1');
    setPage('Overview');
    setSelectedCandle(0);
    setSelectedPoi(null);
    persistSelection(setup.pair, setup.timeframe, setup.bias_timeframe ?? 'H1');
    setToast(`${labels[setup.pair] ?? setup.pair.replace(/_/g, '/')} · ${tfLabel(setup.timeframe)} · finalized ${setup.signal}`);
  }, [scanDataMode, pairRecommendations, pair, tf, biasTf, labels]);
  const pendingManagement = useMemo(() => {
    const rows = (signalReview?.rows ?? []).filter(row =>
      row.pair === pair && row.stage_progress?.status === 'OPEN' && row.actionable && (row.signal === 'BUY' || row.signal === 'SELL')
    );
    rows.sort((a, b) => Date.parse(b.reference_ts) - Date.parse(a.reference_ts));
    return rows[0] ?? null;
  }, [signalReview, pair]);
  const sequentialDisplayLadder = displayLadder.filter((_, index) =>
    index <= (pendingManagement?.stage_progress?.reached_index ?? -1) + 1
  );
  const smartMoveRows = validSignals.length ? validSignals : rankedSignals;
  const bestSignal = scanDataMode === 'live' ? validSignals[0] : undefined;
  const bestKey = bestSignal ? `${bestSignal.timeframe}:${bestSignal.pair}:${bestSignal.signal}:${bestSignal.verdict}` : '';
  useEffect(() => {
    if (!browserAlerts || !bestSignal || !bestKey || notifiedBestRef.current === bestKey) return;
    if (!('Notification' in window) || Notification.permission !== 'granted') return;
    try {
      new Notification(`Pipflow best signal · ${bestSignal.label}`, {
        body: `${bestSignal.final_decision?.actionable ? 'Ready setup' : 'Best watch candidate'} · ${bestSignal.signal} · smart score ${bestSignal.smartScore}\n${bestSignal.reasons.slice(0, 2).join(' · ')}\nPractice reference only · no order placed.`,
      });
      notifiedBestRef.current = bestKey;
      setToast(`Best-signal alert sent · ${bestSignal.label}`);
    } catch { /* browser notifications can be blocked by the host */ }
  }, [browserAlerts, bestSignal, bestKey]);
  const sweepText = Number(analysis?.indicators.sweep_bull ?? 0) > .5 ? 'Bullish sweep detected' : Number(analysis?.indicators.sweep_bear ?? 0) > .5 ? 'Bearish sweep detected' : 'No confirmed sweep';
  const trendlinePoi = selectedPoiData?.kind.includes('TRENDLINE') ? selectedPoiData : pois.find(p => p.kind.includes('TRENDLINE'));
  const mapCandles = chartCandles.slice(-50);
  const mapBounds = useMemo(() => {
    const sample = chartCandles.slice(-50);
    const prices = [
      ...sample.flatMap(c => [c.low, c.high]), lastClose,
      ...pois.flatMap(p => [p.price, ...(hasZone(p) ? [Number(p.zone_low), Number(p.zone_high)] : [])]),
    ].filter(v => Number.isFinite(v));
    if (!prices.length) return { min: 0, max: 1 };
    const low = Math.min(...prices), high = Math.max(...prices);
    const pad = Math.max((high - low) * .07, Math.abs(high || 1) * .0002, .00001);
    return { min: low - pad, max: high + pad };
  }, [chartCandles, lastClose, pois]);
  const mapY = (value: number) => clamp(280 - ((value - mapBounds.min) / Math.max(mapBounds.max - mapBounds.min, .00001)) * 250, 18, 292);
  const mapStep = 980 / Math.max(1, mapCandles.length - 1);

  const button = 'min-h-11 rounded-md px-3 text-sm transition-colors hover:bg-[var(--hover)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-400';
  const input = 'w-full rounded-md border border-[var(--line)] bg-[var(--bg)] px-3 py-2 text-sm text-[var(--text)] placeholder:text-[var(--muted)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-emerald-400';
  const label = 'text-xs uppercase tracking-[.1em] text-[var(--muted)]';
  const entryTfOptions = config?.entry_timeframes?.length ? config.entry_timeframes : ENTRY_TFS;
  const biasTfOptions = config?.bias_timeframes?.length ? config.bias_timeframes : BIAS_TFS;
  const configuredStopPairs = pairs.filter(code => config?.pair_stop_points_source?.[code] === 'configured');
  const atrScaledStopPairs = pairs.filter(code => config?.pair_stop_points_source?.[code] === 'atr_scaled');
  const riskConfiguredPairs = [...configuredStopPairs, ...atrScaledStopPairs];
  const blockedStopPairs = pairs.filter(code => !riskConfiguredPairs.includes(code));
  const localTimeZone = Intl.DateTimeFormat().resolvedOptions().timeZone || 'device local';
  const policyWeights = [
    { name: 'Technical / SMC', weight: Number(config?.weights?.technical_smc ?? config?.weights?.technical ?? .4), bar: 'bg-emerald-400' },
    { name: 'Fundamental', weight: Number(config?.weights?.fundamental ?? .35), bar: 'bg-blue-400' },
    { name: 'Sentiment', weight: Number(config?.weights?.sentiment ?? .25), bar: 'bg-violet-400' },
  ];
  const riskPolicy = [
    ['Per trade', config?.risk?.risk_per_trade],
    ['Daily drawdown', config?.risk?.daily_limit],
    ['Weekly drawdown', config?.risk?.weekly_limit],
    ['Total drawdown', config?.risk?.total_limit],
  ].map(([name, value]) => {
    const percent = Number(value ?? 0) * 100;
    return [name, `${Number.isInteger(percent) ? percent.toFixed(0) : percent.toFixed(1)}%`] as const;
  });
  const tpPolicy = config?.take_profit_ladder?.length ? config.take_profit_ladder : [
    { label: 'TP1', ratio: 1, allocation: .25, instruction: 'de-risk 25% at 1:1' },
    { label: 'TP2', ratio: 2, allocation: .3, instruction: 'bank 30% at 1:2' },
    { label: 'TP3', ratio: 2.5, allocation: .25, instruction: 'bank 25% at 1:2.5' },
    { label: 'TP4', ratio: 4, allocation: .2, instruction: 'trail final 20% as a runner' },
  ];
  const showOverlay = (feature: ChartFeature) => chartFocus === 'clean' ? false : chartFocus === 'starred' ? starredOverlays.includes(feature) : overlays.includes(feature);
  const toggleOverlay = (feature: ChartFeature) => setOverlays(prev => prev.includes(feature) ? prev.filter(value => value !== feature) : [...prev, feature]);
  const toggleStar = (feature: ChartFeature) => {
    const adding = !starredOverlays.includes(feature);
    setStarredOverlays(prev => adding ? [...prev, feature] : prev.filter(value => value !== feature));
    if (adding) setOverlays(prev => Array.from(new Set([...prev, feature])));
    setToast(`${feature} ${adding ? 'starred · pinned for Starred view' : 'unstarred · removed from Starred view'}`);
  };
  const focusPoiOnChart = (poi: Poi) => {
    const needed: ChartFeature[] = poi.kind.includes('FVG') ? ['FVG'] : poi.kind.includes('OB') ? ['OB'] : poi.kind.includes('TRENDLINE') ? ['TL'] : ['S/R'];
    setOverlays(prev => Array.from(new Set([...prev, ...needed])));
    setStarredOverlays(prev => Array.from(new Set([...prev, ...needed])));
    setChartFocus('starred');
    setPage('Live Charts');
    setToast(`${poi.kind.replace(/_/g, ' ')} ${fmtPrice(poi.price)} pinned on the completed-candle chart`);
  };
  const pinChartFeature = (feature: ChartFeature) => {
    setOverlays(prev => Array.from(new Set([...prev, feature])));
    setStarredOverlays(prev => Array.from(new Set([...prev, feature])));
    setChartFocus('starred');
    setPage('Live Charts');
    setModal('');
    setToast(`${feature} pinned · showing only starred overlays on the completed-candle chart`);
  };
  const zoomAround = (delta: number, fraction = 1) => {
    const total = allCandles.length;
    const ceiling = Math.min(MAX_VISIBLE_BARS, Math.max(MIN_VISIBLE_BARS, total));
    const next = clamp(viewCount + delta, MIN_VISIBLE_BARS, ceiling);
    if (!total) { setViewCount(next); return; }
    const anchor = clamp(fraction, 0, 1);
    const start = total - safeOffset - effectiveCount;
    const anchorIndex = start + anchor * Math.max(effectiveCount - 1, 1);
    const nextStart = anchorIndex - anchor * Math.max(next - 1, 1);
    setViewCount(next);
    setViewOffset(clamp(Math.round(total - next - nextStart), 0, Math.max(0, total - next)));
    setHover(null);
    setModal('');
  };
  const zoomBy = (delta: number) => zoomAround(delta, 1);
  const panBy = (bars: number) => {
    setViewOffset(current => clamp(current + bars, 0, maxOffset));
    setHover(null);
    setModal('');
  };
  const navigateMini = (clientX: number, element: Element) => {
    if (!allCandles.length) return;
    const rect = element.getBoundingClientRect();
    const fraction = clamp((clientX - rect.left) / Math.max(rect.width, 1), 0, 1);
    const start = fraction * allCandles.length - effectiveCount / 2;
    setViewOffset(clamp(Math.round(allCandles.length - effectiveCount - start), 0, maxOffset));
    setHover(null);
    setModal('');
  };
  const handleMiniPointerDown = (event: React.PointerEvent<SVGSVGElement>) => {
    if (event.button !== 0) return;
    miniDragRef.current = true;
    try { event.currentTarget.setPointerCapture(event.pointerId); } catch { /* capture unavailable */ }
    navigateMini(event.clientX, event.currentTarget);
  };
  const handleMiniPointerMove = (event: React.PointerEvent<SVGSVGElement>) => {
    if (miniDragRef.current) navigateMini(event.clientX, event.currentTarget);
  };
  const handleMiniPointerUp = (event: React.PointerEvent<SVGSVGElement>) => {
    miniDragRef.current = false;
    try { event.currentTarget.releasePointerCapture(event.pointerId); } catch { /* capture may already be released */ }
  };
  const resetView = () => {
    setViewCount(70);
    setViewOffset(0);
    setHover(null);
    setModal('');
    setToast('Chart view reset to the latest 70 completed candles');
  };
  const handleWheel = (event: WheelEvent | React.WheelEvent<SVGSVGElement>) => {
    event.preventDefault();
    const direction = event.deltaY > 0 ? 1 : -1;
    if (event.shiftKey) { panBy(direction * 6); return; }
    const rect = svgRef.current?.getBoundingClientRect();
    const fraction = rect && rect.width > 0 ? clamp((event.clientX - rect.left) / rect.width, 0, 1) : 0.5;
    zoomAround(direction * 5, fraction);
  };
  const handlePointerDown = (event: React.PointerEvent<SVGSVGElement>) => {
    if (event.button !== 0) return;
    dragRef.current = { x: event.clientX, offset: safeOffset };
    dragMovedRef.current = false;
    try { event.currentTarget.setPointerCapture(event.pointerId); } catch { /* pointer capture unavailable */ }
  };
  const handlePointerMove = (event: React.PointerEvent<SVGSVGElement>) => {
    const rect = event.currentTarget.getBoundingClientRect();
    const svgX = (event.clientX - rect.left) * (1120 / Math.max(rect.width, 1));
    const svgY = (event.clientY - rect.top) * (340 / Math.max(rect.height, 1));
    const index = clamp(Math.round((svgX - 20) / Math.max(step, 0.0001)), 0, Math.max(0, chartCandles.length - 1));
    const price = chartMax - (chartMax - chartMin) * ((svgY - 35) / 275);
    setHover({ index, price });
    if (!dragRef.current) return;
    const dx = event.clientX - dragRef.current.x;
    if (Math.abs(dx) > 4) dragMovedRef.current = true;
    const screenStep = Math.max(step * rect.width / 1120, 4);
    setViewOffset(clamp(dragRef.current.offset + Math.round(dx / screenStep), 0, maxOffset));
    setModal('');
  };
  const handlePointerUp = (event: React.PointerEvent<SVGSVGElement>) => {
    dragRef.current = null;
    try { event.currentTarget.releasePointerCapture(event.pointerId); } catch { /* capture may already be released */ }
    // Keep the guard long enough to swallow the click that ends a drag, then
    // release it so the next deliberate candle click opens candle intelligence.
    window.setTimeout(() => { dragMovedRef.current = false; }, 0);
  };
  useEffect(() => {
    const element = svgRef.current;
    if (!element) return;
    const listener = (event: WheelEvent) => handleWheel(event);
    element.addEventListener('wheel', listener, { passive: false });
    return () => element.removeEventListener('wheel', listener);
  }, [handleWheel]);
  useEffect(() => {
    if (modal || (page !== 'Overview' && page !== 'Live Charts')) return;
    const onKeyDown = (event: KeyboardEvent) => {
      const target = event.target as HTMLElement | null;
      if (target && (['INPUT', 'TEXTAREA', 'SELECT'].includes(target.tagName) || target.isContentEditable)) return;
      if (event.metaKey || event.ctrlKey || event.altKey) return;
      const pageStep = Math.max(1, Math.round(effectiveCount * 0.8));
      if (event.key === 'ArrowLeft') { event.preventDefault(); panBy(-1); }
      else if (event.key === 'ArrowRight') { event.preventDefault(); panBy(1); }
      else if (event.key === 'PageUp') { event.preventDefault(); panBy(-pageStep); }
      else if (event.key === 'PageDown') { event.preventDefault(); panBy(pageStep); }
      else if (event.key === 'Home') { event.preventDefault(); setViewOffset(maxOffset); setHover(null); setModal(''); }
      else if (event.key === 'End') { event.preventDefault(); setViewOffset(0); setHover(null); setModal(''); }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [modal, page, panBy, effectiveCount, maxOffset]);
  const poiTable = (rows: Poi[], filtered = false) => <div className="overflow-x-auto px-4"><table className="w-full min-w-[640px] text-left"><thead className="text-xs text-[var(--muted)]"><tr>{['Kind / price', 'Role / TF', 'Completed zone', 'Distance', 'Strength'].map(t => <th key={t} className="font-normal py-3">{t}</th>)}</tr></thead><tbody>{rows.map((p, i) => {
    const active = selectedPoiData?.kind === p.kind && selectedPoiData?.price === p.price;
    const select = () => setSelectedPoi(filtered ? i : Math.max(0, pois.findIndex(item => item.kind === p.kind && item.price === p.price)));
    return <tr key={`${p.kind}-${p.price}-${i}`} tabIndex={0} onClick={select} onKeyDown={e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); select(); } }} title={p.guideline ?? 'Backend zone'} className={`border-t border-[var(--line)] cursor-pointer hover:bg-[var(--hover)] focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-emerald-400 ${active ? 'bg-violet-400/5' : ''}`}><td className="py-3"><div className={`text-sm ${poiTone(p.kind) === 'emerald' ? 'text-emerald-400' : poiTone(p.kind) === 'rose' ? 'text-rose-400' : 'text-violet-400'}`}>{p.kind.replace(/_/g, ' ')} <span className="ml-2 text-[var(--text)]">{fmtPrice(p.price)}</span></div><div className="text-xs text-[var(--muted)] mt-1">backend zone · completed candles</div></td><td><div className="flex flex-wrap items-center gap-2"><Badge color={roleTone(p.role)}>{p.role ?? 'entry'}</Badge><Badge color="gray">{tfLabel(p.timeframe)}</Badge></div></td><td className="text-xs text-[var(--muted)]">{hasZone(p) ? `${fmtPrice(p.zone_low)} → ${fmtPrice(p.zone_high)}` : 'Reference level'}</td><td>{Number(p.distance_atr).toFixed(2)} <span className="text-xs text-[var(--muted)]">ATR</span></td><td><div className="flex gap-2 items-center"><div className="w-14 h-1 bg-[var(--line)] rounded"><div className={`h-full rounded ${poiTone(p.kind) === 'rose' ? 'bg-rose-400' : 'bg-emerald-400'}`} style={{ width: `${clamp(p.strength, 0, 100)}%` }} /></div><span className="text-xs">{Math.round(p.strength)}</span></div></td></tr>;
  })}{!rows.length && <tr><td colSpan={5} className="py-6 text-center text-sm text-[var(--muted)]">No backend zones for this role.</td></tr>}</tbody></table></div>;
  const persistSelection = (nextPair: string, nextTf: string, nextBiasTf: string) => {
    try {
      localStorage.setItem(PAIR_KEY, nextPair);
      localStorage.setItem(ENTRY_TF_KEY, nextTf);
      localStorage.setItem(BIAS_TF_KEY, nextBiasTf);
      const url = new URL(window.location.href);
      url.searchParams.set('pair', nextPair);
      url.searchParams.set('tf', nextTf);
      url.searchParams.set('bias', nextBiasTf);
      window.history.replaceState(null, '', url);
    } catch { /* storage/url unavailable: session state still works */ }
  };
  const selectPair = (code: string) => {
    manualMarketSelectionRef.current = true;
    historicalReplayRef.current = null;
    setHistoricalReplay(null);
    setPair(code);
    setSelectedCandle(0);
    setSelectedPoi(null);
    persistSelection(code, tf, biasTf);
    setToast(`${labels[code] ?? code.replace(/_/g, '/')} loading backend reference`);
  };
  const openSetupView = (setup: { pair: string; timeframe?: string; bias_timeframe?: string; signal?: string }) => {
    const nextTf = setup.timeframe ?? tf;
    const nextBiasTf = setup.bias_timeframe ?? 'H1';
    manualMarketSelectionRef.current = true;
    historicalReplayRef.current = null;
    setHistoricalReplay(null);
    setPair(setup.pair);
    setTf(nextTf);
    setBiasTf(nextBiasTf);
    setSelectedCandle(0);
    setSelectedPoi(null);
    setPage('Overview');
    persistSelection(setup.pair, nextTf, nextBiasTf);
    setToast(`${labels[setup.pair] ?? setup.pair.replace(/_/g, '/')} · ${tfLabel(nextTf)} · ${setup.signal ?? 'Finalized setup'}`);
  };
  const chooseEntryTf = (nextTf: string) => { manualMarketSelectionRef.current = true; historicalReplayRef.current = null; setHistoricalReplay(null); setTf(nextTf); persistSelection(pair, nextTf, biasTf); };
  const chooseBiasTf = (nextBiasTf: string) => { manualMarketSelectionRef.current = true; historicalReplayRef.current = null; setHistoricalReplay(null); setBiasTf(nextBiasTf); persistSelection(pair, tf, nextBiasTf); };
  const replaySignal = (row: SignalReviewRow) => {
    manualMarketSelectionRef.current = true;
    historicalReplayRef.current = row;
    setHistoricalReplay(row);
    setPair(row.pair);
    setTf(row.timeframe);
    setBiasTf(row.bias_timeframe ?? 'H1');
    setPage('Live Charts');
    setSelectedCandle(0);
    setSelectedPoi(null);
    setViewOffset(0);
    persistSelection(row.pair, row.timeframe, row.bias_timeframe ?? 'H1');
  };
  useEffect(() => { persistSelection(pair, tf, biasTf); }, [pair, tf, biasTf]);
  useEffect(() => { setViewOffset(0); setHover(null); setModal(''); }, [pair, tf]);
  const agentAppliedRef = useRef<Record<string, string>>({});
  const recommendedForPair = useMemo(() => {
    if (scanDataMode !== 'live') return null;
    const rows = signals.filter(r => r.pair === pair);
    const rec = rows.find(r => r.recommended_setup)?.recommended_setup ?? analysis?.recommended_setup ?? null;
    return rec;
  }, [signals, pair, analysis?.recommended_setup, scanDataMode]);
  useEffect(() => {
    if (!recommendedForPair?.actionable || !recommendedForPair.timeframe) return;
    const key = `${pair}:${recommendedForPair.timeframe}:${recommendedForPair.bias_timeframe ?? ''}:${recommendedForPair.signal ?? ''}`;
    if (agentAppliedRef.current[pair] === key) return;
    agentAppliedRef.current[pair] = key;
    const nextTf = recommendedForPair.timeframe;
    const nextBiasTf = recommendedForPair.bias_timeframe ?? config?.defaults?.bias ?? 'H1';
    if (nextTf !== tf || nextBiasTf !== biasTf) {
      setTf(nextTf);
      setBiasTf(nextBiasTf);
      persistSelection(pair, nextTf, nextBiasTf);
    }
  }, [recommendedForPair, pair, tf, biasTf, config?.defaults?.bias]);
  const refresh = () => {
    setUpdated(new Date());
    void loadConfig();
    void loadSignals();
    void loadSystem();
    void loadCandles(pair, tf);
    void loadAnalysis(pair, tf, biasTf);
    setToast('Refresh requested · practice reference only');
  };
  const allowBrowserNotifications = async () => {
    if (!('Notification' in window)) { setNotificationPermission('unsupported'); setToast('Browser notifications are unavailable'); return 'unsupported' as const; }
    const permission = await Notification.requestPermission();
    setNotificationPermission(permission);
    setToast(permission === 'granted' ? 'Browser notifications allowed' : permission === 'denied' ? 'Allow notifications in browser site settings' : 'Browser notification permission not granted');
    return permission;
  };
  const enableBrowserAlerts = async () => {
    if (browserAlerts) { setBrowserAlerts(false); setToast('Best-signal alerts disabled'); return; }
    const permission = notificationPermission === 'granted' ? 'granted' : await allowBrowserNotifications();
    const enabled = permission === 'granted';
    setBrowserAlerts(enabled);
    if (enabled) setToast('Best-signal alerts enabled');
  };
  const sendBestAlert = () => {
    if (!bestSignal) { setToast('No ranked signal available yet'); return; }
    if (!('Notification' in window) || Notification.permission !== 'granted') { void enableBrowserAlerts(); return; }
    try {
      new Notification(`Pipflow best signal · ${bestSignal.label}`, {
        body: `${bestSignal.final_decision?.actionable ? 'Ready setup' : 'Best watch candidate'} · ${bestSignal.signal} · smart score ${bestSignal.smartScore}\n${bestSignal.reasons.slice(0, 2).join(' · ')}\nPractice reference only · no order placed.`,
      });
      notifiedBestRef.current = bestKey;
      setToast(`Best-signal test alert sent · ${bestSignal.label}`);
    } catch { setToast('Browser blocked the notification'); }
  };
  const resetWorkspacePreferences = () => {
    try {
      ['soko-theme', 'soko-poi-role', 'soko-best-alerts', 'soko-chart-overlays', 'soko-chart-stars', 'soko-chart-focus', 'soko-chart-labels', 'soko-sidebar-compact'].forEach(key => localStorage.removeItem(key));
    } catch { /* local storage may be unavailable */ }
    setLight(false);
    setPoiRole('all');
    setBrowserAlerts(false);
    setOverlays(DEFAULT_OVERLAYS);
    setStarredOverlays(DEFAULT_STARS);
    setChartFocus('all');
    setShowOverlayLabels(true);
    setSidebarCompact(false);
    setToast('Interface preferences reset · market selection, backend policy and journal notes unchanged');
  };
  const saveJournalNote = () => {
    if (!noteThesis.trim() && !noteInvalidation.trim() && !noteLesson.trim()) {
      setToast('Add an observation, invalidation or lesson first');
      return;
    }
    const note: JournalNote = {
      id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
      created: new Date().toISOString(), pair, timeframe: tf, bias_timeframe: biasTf,
      direction: noteDirection, thesis: noteThesis.trim(),
      invalidation: noteInvalidation.trim(), lesson: noteLesson.trim(),
    };
    setJournalNotes(previous => [note, ...previous].slice(0, 100));
    setNoteThesis(''); setNoteInvalidation(''); setNoteLesson('');
    setToast('Practice note saved on this device · not a broker trade');
  };
  const deleteJournalNote = (id: string) => setJournalNotes(previous => previous.filter(note => note.id !== id));

  const renderSidebar = (compact = sidebarCompact) => <>
    <div className={`mb-3 flex items-center ${compact ? 'justify-center' : 'justify-between px-2'}`}>
      {!compact && <span className={label}>Workspace</span>}
      <button onClick={() => setSidebarCompact(value => !value)} aria-label={compact ? 'Expand sidebar' : 'Collapse sidebar'} title={compact ? 'Expand sidebar' : 'Collapse sidebar'} className={`${button} !min-h-10 !px-2.5 border border-[var(--line)] ${compact ? 'w-10 justify-center' : ''}`}><Icon name="menu" /></button>
    </div>
    <nav className="space-y-1">{nav.map(([name, icon]) => <button key={name} onClick={() => { setPage(name); setDrawer(false); }} title={compact ? name : undefined} aria-label={name} aria-current={page === name ? 'page' : undefined} className={`relative min-h-11 w-full flex items-center rounded-lg text-sm transition-all duration-200 ${compact ? 'justify-center px-0' : 'gap-3 px-3'} ${page === name ? 'bg-pink-400/10 text-pink-200 border border-pink-400/20 shadow-[0_4px_18px_-14px_#ec4899]' : 'text-[var(--muted)] hover:bg-[var(--hover)] border border-transparent'}`}><Icon name={icon} className={page === name ? 'text-pink-300' : ''} />{!compact && <span className="truncate">{name}</span>}{name === 'Signals' && actionableCount > 0 && <span className={`${compact ? 'absolute right-0.5 top-0.5 min-w-4 px-1 text-[9px]' : 'ml-auto px-1.5 text-xs'} rounded bg-emerald-400/15 py-0.5 font-semibold text-emerald-300`}>{actionableCount > 99 ? '99+' : actionableCount}</span>}{page === name && !compact && <span className="ml-auto h-1.5 w-1.5 rounded-full bg-emerald-400" />}</button>)}</nav>
    <div className={`mt-4 border-t border-[var(--line)] pt-4 ${compact ? 'px-0' : ''}`}>
      {!compact && <div className="mb-3 flex justify-between px-3"><span className={label}>Watchlist</span><span className="text-xs text-[var(--muted)]">{pairs.length} PAIRS</span></div>}
      {compact ? <div className="space-y-1">{watchRows.map(row => <button onClick={() => row.setup?.actionable ? openSetupView({ ...row.setup, pair: row.code }) : selectPair(row.code)} key={row.code} title={`${row.label} · ${row.signal} · ${row.bias} · ${row.price !== undefined ? fmtPrice(row.price) : '—'} · ${row.change !== undefined ? `${row.change.toFixed(2)}%` : '—'}`} aria-label={`Select ${row.label}`} className={`relative flex h-10 w-full items-center justify-center rounded-lg transition-colors hover:bg-[var(--hover)] ${pair === row.code ? 'bg-[var(--hover)] ring-1 ring-pink-400/30' : ''}`}><Icon name="chart" className={pair === row.code ? 'text-pink-300' : row.signal === 'BUY' ? 'text-emerald-400' : row.signal === 'SELL' ? 'text-rose-400' : 'text-[var(--muted)]'} /><span className={`absolute right-1.5 top-1.5 h-1.5 w-1.5 rounded-full ${row.change !== undefined && row.change < 0 ? 'bg-rose-400' : 'bg-emerald-400'}`} /></button>)}</div> : watchRows.map(row => <button onClick={() => row.setup?.actionable ? openSetupView({ ...row.setup, pair: row.code }) : selectPair(row.code)} key={row.code} className={`flex min-h-11 w-full items-center justify-between rounded px-3 text-xs ${pair === row.code ? 'bg-[var(--hover)]' : ''}`}><span className="font-medium">{row.label}<span className={`block text-left text-xs text-[var(--muted)] ${row.signal === 'HOLD' ? '' : row.signal === 'BUY' ? 'text-emerald-400' : 'text-rose-400'}`}>{row.signal} · {row.bias}</span></span><span className="text-right">{row.price !== undefined ? fmtPrice(row.price) : '—'}<span className={`block ${row.change !== undefined && row.change < 0 ? 'text-rose-400' : 'text-emerald-400'}`}>{row.change !== undefined ? `${row.change >= 0 ? '+' : ''}${row.change.toFixed(2)}%` : '—'}</span>{row.spark?.length ? <svg viewBox="0 0 56 16" className="mt-0.5 h-4 w-14" aria-hidden="true"><polyline points={sparkPoints(row.spark, 56, 16)} fill="none" stroke={row.change !== undefined && row.change < 0 ? '#fb7185' : '#34d399'} strokeWidth="1.3" /></svg> : null}</span></button>)}
    </div>
    <div className={`mt-4 border-t border-[var(--line)] pt-4 ${compact ? 'px-0' : 'px-3'}`}>
      {!compact && <div className={`${label} mb-3`}>Market pulse</div>}
      {compact ? <div className="grid grid-cols-2 gap-1">{([['BIAS', detail?.bias ?? 'NEUTRAL', 'chart'], ['ADX', adxValue !== null && Number.isFinite(Number(adxValue)) ? Number(adxValue).toFixed(1) : '—', 'signal'], ['LIQ', detail?.liquidity_state ?? '—', 'bolt'], ['R:R', analysis?.risk.risk_reward ? `1 : ${analysis.risk.risk_reward.toFixed(1)}` : '—', 'grid'], ['SL', riskPoints !== null ? `${fmtPrice(riskPoints)} ${analysis?.risk?.display_unit ?? (selectedSnapshotRow as any)?.risk?.display_unit ?? 'pts'}` : '—', 'health'], ['ATR', analysis?.indicators?.atr_14 !== undefined ? fmtPrice(analysis.indicators.atr_14) : (detail as any)?.atr_14 !== undefined ? fmtPrice((detail as any).atr_14) : '—', 'chart']] as const).map(([name, value, icon]) => <button key={name} title={`${name}: ${value}`} aria-label={`${name}: ${value}`} className="flex h-9 items-center justify-center rounded-md text-[var(--muted)] transition-colors hover:bg-[var(--hover)]"><Icon name={icon} className={name === 'BIAS' && String(value).includes('BEAR') ? 'text-rose-400' : name === 'BIAS' && String(value).includes('BULL') ? 'text-emerald-400' : ''} /></button>)}</div> : <><div className="grid grid-cols-2 gap-x-4 gap-y-3">{[['BIAS', detail?.bias ?? 'NEUTRAL'], ['ADX', adxValue !== null && Number.isFinite(Number(adxValue)) ? Number(adxValue).toFixed(1) : '—'], ['LIQ', detail?.liquidity_state ?? '—'], ['R:R', analysis?.risk.risk_reward ? `1 : ${analysis.risk.risk_reward.toFixed(1)}` : '—'], ['SL', riskPoints !== null ? `${fmtPrice(riskPoints)} ${analysis?.risk?.display_unit ?? (selectedSnapshotRow as any)?.risk?.display_unit ?? 'pts'}` : '—'], ['ATR', analysis?.indicators?.atr_14 !== undefined ? fmtPrice(analysis.indicators.atr_14) : (detail as any)?.atr_14 !== undefined ? fmtPrice((detail as any).atr_14) : '—']].map(([k, v]) => <div key={k}><div className="text-xs text-[var(--muted)]">{k}</div><div className={`mt-1 text-sm ${k === 'BIAS' && String(v).includes('BULL') || k === 'LIQ' ? 'text-emerald-400' : k === 'BIAS' && String(v).includes('BEAR') ? 'text-rose-400' : ''}`}>{v}</div></div>)}</div><div className="mt-4 flex justify-between text-xs text-[var(--muted)]"><span>FVG <b className="text-violet-300">{fvgCount}</b></span><span>OB <b className="text-violet-300">{obCount}</b></span><span>S/R <b>2</b></span><span>TL <b>{selectedTrendline || trendlinePoi ? 1 : 0}</b></span></div></>}
    </div>
    {compact ? <div className="mt-3 flex justify-center" title="Patience pays · confirm the candle before acting"><TraderFocusArt compact /></div> : <div className="mt-4 overflow-hidden rounded-xl border border-pink-400/15 bg-gradient-to-br from-pink-400/[.06] via-[var(--bg)] to-violet-400/[.04] p-3"><TraderFocusArt /><div className="mt-1 text-[10px] font-semibold uppercase tracking-[.1em] text-pink-300">Trader focus</div><p className="mt-1 text-[11px] leading-relaxed text-[var(--muted)]">Patience pays. Confirm the candle, then act.</p></div>}
    <div className={`mt-4 border-t border-[var(--line)] pt-4 text-xs ${compact ? 'flex flex-col items-center gap-3 px-0' : 'space-y-2 px-3'}`}>
      {compact ? <><button title="DXY reference · bias guide" aria-label="DXY reference · bias guide" className="flex h-9 w-9 items-center justify-center rounded-md text-[var(--muted)] hover:bg-[var(--hover)]"><Icon name="chart" /></button><button title={`Session: ${session}`} aria-label={`Session: ${session}`} className="flex h-9 w-9 items-center justify-center rounded-md text-[var(--muted)] hover:bg-[var(--hover)]"><Icon name="grid" /></button><span title={analysis ? 'Live Python analysis connected' : journalDataMode === 'offline_snapshot' ? 'Cloudflare snapshot service connected; market data is scheduled' : 'Connecting to Pipflow services'} aria-label={analysis ? 'Live Python analysis connected' : journalDataMode === 'offline_snapshot' ? 'Cloudflare snapshot service connected; market data is scheduled' : 'Connecting to Pipflow services'} className={`flex h-9 w-9 items-center justify-center rounded-md ${analysis || journalDataMode === 'offline_snapshot' ? 'text-emerald-400' : 'text-amber-400'}`}><Icon name="health" /></span></> : <><div className="flex justify-between"><span className="text-[var(--muted)]">DXY reference</span><span className="text-[var(--muted)]">bias guide</span></div><div className="flex justify-between"><span className="text-[var(--muted)]">Session</span><span>{session}</span></div><div className="flex items-center gap-2 pt-2"><span className={`h-1.5 w-1.5 rounded-full ${analysis || journalDataMode === 'offline_snapshot' ? 'bg-emerald-400' : 'bg-amber-400'}`} /><span className="text-[var(--muted)]">{analysis ? 'Live Python analysis connected' : journalDataMode === 'offline_snapshot' ? 'Snapshot service connected · scheduled data' : 'Connecting to Pipflow services'}</span></div></>}
    </div>
  </>;

  const tiles = [
    ['Decision', signal, decision?.setup_grade ?? 'Awaiting confluence', 'signal', `text-${toneFor(signal)}-300`],
    ['Directional bias', (detail?.bias ?? 'NEUTRAL').toLowerCase().replace(/^./, c => c.toUpperCase()), `${Math.round(detail?.confidence ?? 0)}% confidence · ${tfLabel(biasTf)} map`, 'chart', (detail?.bias ?? '').includes('BEAR') ? 'text-rose-400' : 'text-emerald-400'],
    ['Entry', shownPrice(referenceEntry), hasPlan ? (detail?.entry_basis ?? 'Completed candle close after POI rejection') : hasReferencePlan ? 'Current level · awaiting POI confirmation' : 'Awaiting confirmed POI tap + rejection', 'arrow', hasReferencePlan ? 'text-amber-300' : 'text-blue-400'],
    ['Invalidation / SL', shownPrice(referenceStop), referenceStop !== null ? (hasPlan ? (displayDirection === 'SELL' ? 'Above entry · SELL risk' : 'Below entry · BUY risk') : 'Watch level · not actionable') : 'No confirmed invalidation', 'health', hasReferencePlan ? 'text-amber-300' : 'text-rose-400'],
    ['Target · TP2', shownPrice(referenceTp2), referenceTp2 !== null ? (hasPlan ? `${displayDirection} · exact 2.00R` : 'Watch level · exact 2R') : 'Awaiting confirmed plan', 'layers', hasReferencePlan ? 'text-amber-300' : 'text-emerald-400'],
    ['Risk : reward', analysis?.risk.risk_reward ? `1 : ${analysis.risk.risk_reward.toFixed(1)}` : '—', '2R gate · backend math', 'grid', 'text-emerald-400'],
    ['Stop distance', riskPoints !== null ? `${fmtPrice(riskPoints)} ${analysis?.risk?.display_unit ?? (selectedSnapshotRow as any)?.risk?.display_unit ?? 'pts'}` : '—', analysis ? `${fmtPrice(analysis.risk.sl_pips_display)} display · native risk` : 'Backend unavailable', 'settings', 'text-[var(--text)]'],
    ['Trend strength', adxValue !== null && Number.isFinite(Number(adxValue)) ? Number(adxValue).toFixed(1) : '—', analysis ? `ADX · ATR ${fmtPrice(analysis.indicators.atr_14)}` : 'ADX / ATR', 'chart', 'text-[var(--text)]'],
    ['FVG / Order block', `${fvgCount} / ${obCount}`, 'Unmitigated · role-ranked', 'layers', 'text-violet-400'],
    ['Liquidity', detail?.liquidity_state?.split(' ').slice(0, 2).join(' ') || 'Unknown', sweepText, 'bolt', 'text-emerald-400'],
    ['ML probability', topProbability ? `${Math.round(Number(topProbability[1]) * 100)}%` : '—', topProbability ? `${topProbability[0]} · Tech ${Math.round(analysis?.technical ?? 0)} / Fund ${Math.round(analysis?.fundamental ?? 0)}` : 'Backend unavailable', 'brain', 'text-violet-400'],
    ['Candle freshness', detail?.freshness_status ?? '—', detail?.price_age_minutes !== undefined ? `${Math.round(detail.price_age_minutes)}m since last close` : `${tfLabel(tf)} completed`, 'refresh', 'text-[var(--text)]'],
  ];

  if (authState === 'checking') return <div className="grid min-h-screen place-items-center bg-[#080b10] text-sm text-slate-400"><div className="flex items-center gap-3"><span className="h-5 w-5 animate-spin rounded-full border-2 border-pink-400/25 border-t-pink-400"/>Securing Pipflow workspace…</div></div>;
  if (authState !== 'authenticated') return <LoginScreen onLogin={login} />;
  return <div style={{ '--panel': light ? '#ffffff' : '#0c1015', '--bg': light ? '#f4f6f8' : '#06090d', '--line': light ? '#dce1e7' : '#20262e', '--text': light ? '#18232e' : '#e6ebf1', '--muted': light ? '#536273' : '#94a0b1', '--hover': light ? '#edf1f5' : '#151b23', ...(light ? { '--color-emerald-300': '#047857', '--color-emerald-400': '#047857', '--color-violet-300': '#6d28d9', '--color-violet-400': '#7c3aed', '--color-amber-300': '#92400e', '--color-amber-400': '#92400e', '--color-rose-300': '#be123c', '--color-rose-400': '#be123c', '--color-blue-400': '#2563eb' } : {}) } as React.CSSProperties} className="min-h-screen bg-[var(--bg)] text-[var(--text)] font-sans text-sm tabular-nums overflow-x-clip">
    <header className="sticky top-0 z-30 flex h-14 items-center gap-2 border-b border-[var(--line)] bg-[var(--bg)] px-3 sm:h-16 sm:gap-3 sm:px-4 lg:px-5">
      <button className={`${button} !px-1.5 lg:hidden`} aria-label="Open navigation" onClick={() => setDrawer(true)}><Icon name="menu" className="!h-5 !w-5" /></button>
      <a href="#" onClick={e => { e.preventDefault(); setPage('Overview'); }} aria-label="Pipflow home" className="group flex shrink-0 items-center gap-2 lg:w-[195px]"><span className="relative flex h-9 w-9 items-center justify-center overflow-hidden rounded-xl border border-pink-300/35 bg-gradient-to-br from-pink-400 via-fuchsia-500 to-violet-600 text-white shadow-[0_4px_18px_-8px_rgba(236,72,153,.8)] transition-transform duration-300 group-hover:scale-105"><svg viewBox="0 0 36 36" className="h-7 w-7" fill="none" aria-hidden="true"><path d="M8 27V9h9.2a6.2 6.2 0 0 1 0 12.4H8" stroke="currentColor" strokeWidth="3.2" strokeLinecap="round" strokeLinejoin="round"/><path d="M15 25.5c3.8 3.2 8.9 2.5 12-1.5M23.5 24h4v4" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round"/><circle cx="27.5" cy="10" r="2" fill="currentColor" opacity=".9"/></svg></span><span className="hidden text-lg font-bold tracking-tight sm:block">Pip<span className="bg-gradient-to-r from-pink-300 to-violet-300 bg-clip-text text-transparent">flow</span></span></a>
      <select aria-label="Trading pair" value={pair} onChange={e => selectPair(e.target.value)} className="min-h-11 w-full max-w-[150px] flex-1 min-w-0 rounded-md border border-[var(--line)] bg-[var(--panel)] px-2 text-sm font-semibold sm:w-auto sm:max-w-none sm:flex-none sm:text-base">{pairs.map(code => <option key={code} value={code}>{labels[code] ?? code.replace(/_/g, '/')}</option>)}</select>
      <span className="hidden text-xs text-[var(--muted)] xl:inline">{pairLabel} <span className={pairChange === undefined ? 'ml-1 text-[var(--muted)]' : pairChange >= 0 ? 'ml-1 text-emerald-400' : 'ml-1 text-rose-400'}>{pairChange === undefined ? '—' : `${pairChange >= 0 ? '+' : ''}${pairChange.toFixed(2)}%`}</span></span>
      <div className="hidden flex-1 sm:block" /><span className="hidden items-center gap-2 text-xs text-[var(--muted)] xl:flex"><span className={`h-1.5 w-1.5 rounded-full ${analysis || journalDataMode === 'offline_snapshot' ? 'bg-emerald-400' : 'bg-amber-400'} motion-safe:animate-pulse`} />{analysis ? 'Live analysis connected' : journalDataMode === 'offline_snapshot' ? 'Snapshot service connected · market data updates on schedule' : 'Connecting to Pipflow services'}</span>
      <span className="hidden xl:block"><Badge color="violet"><Icon name="brain" />Agent decides</Badge></span><span className="hidden 2xl:block"><Badge><Icon name="check" />Risk guard</Badge></span>
      <span className="hidden md:block"><Badge color="amber">Practice · demo</Badge></span>
      <div className="ml-auto flex h-11 shrink-0 items-center gap-1 rounded-xl border border-[var(--line)] bg-[var(--panel)] p-1 shadow-sm"><button className={`${button} hidden !h-9 !min-h-9 !w-9 !rounded-lg !px-0 sm:inline-flex sm:items-center sm:justify-center`} aria-label="Toggle light and dark theme" title={light ? 'Switch to dark mode' : 'Switch to light mode'} aria-pressed={light} onClick={() => setLight(!light)}><Icon name="sun" /></button><button className={`${button} relative !h-9 !min-h-9 !w-9 !rounded-lg !px-0`} aria-label={`Notifications, ${read ? 0 : Math.max(actionableCount, analysis?.news_lockout ? 1 : 0)} unread`} aria-haspopup="dialog" aria-expanded={notifications} onClick={() => { setNotifications(!notifications); setRead(true); }}><Icon name="bell" />{!read && <span className="absolute right-1.5 top-1.5 h-1.5 w-1.5 rounded-full bg-pink-400 ring-2 ring-[var(--panel)]" />}</button><button className={`${button} !h-9 !min-h-9 !w-9 !rounded-lg !px-0`} aria-label="Refresh backend analysis" title="Refresh analysis" onClick={refresh}><Icon name="refresh" /></button>{!import.meta.env.DEV && <button className={`${button} !h-9 !min-h-9 !rounded-lg !px-2 text-xs text-[var(--muted)] hover:text-pink-300`} onClick={() => void logout()} title="Sign out of Pipflow">Sign out</button>}</div>
    </header>
    <aside className={`fixed top-16 bottom-0 left-0 z-20 hidden overflow-y-auto border-r border-[var(--line)] bg-[var(--panel)] pt-5 transition-[width] duration-300 ease-out lg:block ${sidebarCompact ? 'w-[72px] px-2' : 'w-[220px] p-3'}`}>{renderSidebar()}</aside>
    <main className={`max-w-[1900px] p-3 pb-28 transition-[margin] duration-300 ease-out sm:p-4 sm:pb-28 lg:p-6 ${sidebarCompact ? 'lg:ml-[72px]' : 'lg:ml-[220px]'}`}>
      <div className="mb-4 flex flex-wrap items-start justify-between gap-3 sm:mb-5"><div className="min-w-0"><div className={`${label} mb-1 flex flex-wrap items-center gap-2`}>Workspace <span>/</span> <span className="text-emerald-400">{page}</span></div><h1 className="text-xl font-semibold tracking-tight sm:text-2xl">{page === 'Overview' ? 'Market overview' : page}</h1><p className="mt-1 text-xs text-[var(--muted)] sm:text-sm">{page === 'Overview' ? journalDataMode === 'offline_snapshot' ? `${pairLabel} · scheduled completed-candle snapshot; live chart analysis unavailable` : `${pairLabel} · ${loading || candlesLoading ? 'loading backend completed candles…' : 'every angle from backend completed candles.'}` : page === 'Journal' ? 'Matured signal outcomes · entry-time confluence, bias and causes' : page === 'System Health' ? journalDataMode === 'offline_snapshot' ? 'Connected Worker diagnostics · scheduled market-data snapshots' : 'Live backend diagnostics · practice environment' : page === 'Liquidity Map' ? `${pairLabel} · ${loading ? 'backend analysis loading…' : analysisError ? 'backend analysis unavailable' : 'completed-candle reference intelligence'}` : `${pairLabel} · completed-candle reference intelligence`}</p></div><div className="hidden shrink-0 text-right sm:block"><div className="flex items-center justify-end gap-2"><span className="hidden text-xs text-[var(--muted)] md:inline">{system ? `${system.mode === 'scheduled_snapshot' ? 'Worker' : 'Backend'} ${system.mode} · ${system.environment}` : journalDataMode === 'offline_snapshot' ? 'Worker snapshot service connected' : 'Backend connecting'}</span><Badge color="gray">Practice · demo</Badge></div><div className="mt-2 hidden text-xs text-[var(--muted)] md:block">{journalDataMode === 'offline_snapshot' && journalSnapshotAt ? `Snapshot ${fmtTime(journalSnapshotAt)}` : `Refreshed ${updated.toLocaleTimeString()} · UTC${ -new Date().getTimezoneOffset() / 60 >= 0 ? '+' : ''}${-new Date().getTimezoneOffset() / 60}`}</div></div></div>
      <div className="mb-4 flex items-start gap-2 text-[11px] text-[var(--muted)] sm:text-xs"><Icon name="health" className="mt-0.5 text-emerald-400" /><span className="leading-relaxed">Reference-only workspace · backend completed candles only · no order execution</span></div>
      {recommendedForPair?.actionable && (page === 'Overview' || page === 'Signals' || page === 'Live Charts' || page === 'Liquidity Map' || page === 'Intelligence') && (() => {
        const rec = recommendedForPair;
        const color = toneFor(rec.signal ?? 'HOLD');
        return <div className="mb-4 rounded-lg border border-emerald-400/20 bg-emerald-400/5 p-3 flex flex-wrap items-center gap-3 text-sm"><Badge color={color}><Icon name="brain" />VALID SETUP</Badge><div className="min-w-0 flex-1"><span className="font-medium">{pairLabel}</span><span className="text-[var(--muted)]"> · agent-selected </span><span className="text-violet-300">{tfLabel(rec.timeframe)} entry / {tfLabel(rec.bias_timeframe ?? biasTf)} bias</span><span className="text-[var(--muted)]"> · </span><span className={toneText(color)}>{rec.signal}</span><span className="text-[var(--muted)]"> · {rec.setup_grade ?? 'passes backend gates'}</span></div></div>;
      })()}
      <div key={page} className="grid grid-cols-12 gap-3 motion-safe:animate-[fadeIn_.25s_ease-out] sm:gap-4">
      {page === 'Live Charts' && historicalReplay && <div className="col-span-12 flex flex-wrap items-center gap-3 rounded-lg border border-violet-400/25 bg-violet-400/5 px-4 py-3"><Badge color={historicalReplay.correct ? 'emerald' : historicalReplay.status === 'PENDING' ? 'amber' : 'rose'}>HISTORICAL REVIEW</Badge><p className="min-w-0 flex-1 text-xs text-[var(--muted)]"><span className="font-medium text-[var(--text)]">Original {historicalReplay.signal} · {historicalReplay.label}</span> · {fmtTime(historicalReplay.reference_ts)} · {tfLabel(historicalReplay.timeframe)} · {historicalReplay.status === 'PENDING' ? 'outcome pending' : historicalReplay.correct ? `WIN · ${historicalReplay.outcome}` : 'LOSS · TP2 not reached or stop hit'}. The chart marker is the original signal candle; current analysis is not a replayed decision.</p><button onClick={() => { historicalReplayRef.current = null; setHistoricalReplay(null); }} className={`${button} border border-[var(--line)] text-xs`}>Exit review</button></div>}
      {(page === 'Overview' || page === 'Live Charts') && <Panel
        title={`${pairLabel} · ${tfLabel(tf)} entry`}
        note={pair.replace(/_/g, ' / ').toUpperCase()}
        right={<>
          <span className="hidden sm:inline"><Badge color="amber">Practice · demo</Badge></span>
          <Badge color={toneFor(signal)}>{signal}</Badge>
          <span className="hidden md:inline"><Badge color="violet"><Icon name="layers" />Chart focus</Badge></span>
        </>}
        className={`col-span-12 ${page === 'Overview' ? 'order-last' : ''}`}>
        <div className="px-4 pt-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-end gap-3"><span className="text-3xl font-semibold tracking-tight">{hasBackend ? fmtPrice(lastClose) : '—'}</span><span className={`text-sm pb-1 ${pairChange === undefined ? 'text-[var(--muted)]' : pairChange >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>{pairChange === undefined ? '—' : `${pairChange >= 0 ? '+' : ''}${pairChange.toFixed(2)}%`}</span><span className="hidden md:block pb-1"><Badge color="gray">Completed close</Badge></span></div>
          <div className="flex flex-wrap items-center gap-2">
            <details className="relative"><summary className={`${button} !min-h-11 !px-2.5 cursor-pointer list-none text-[var(--muted)]`}>Advanced TF</summary><div className="absolute right-0 z-20 mt-2 w-[min(92vw,340px)] rounded-lg border border-[var(--line)] bg-[var(--panel)] p-3 shadow-xl"><div className="text-xs text-[var(--muted)] mb-3">Advanced: manual timeframe override. The agent recommendation stays visible above.</div><div className="flex flex-wrap items-center gap-1 mb-2"><span className={`${label} mr-2`}>Entry</span>{ENTRY_TFS.map(t => <button key={t} onClick={() => chooseEntryTf(t)} aria-pressed={tf === t} className={`${button} !min-h-10 !px-2.5 ${tf === t ? 'text-emerald-400 bg-emerald-400/10' : 'text-[var(--muted)]'}`}>{tfLabel(t)}</button>)}</div><div className="flex flex-wrap items-center gap-1"><span className={`${label} mr-2`}>Bias</span>{BIAS_TFS.map(t => <button key={t} onClick={() => chooseBiasTf(t)} aria-pressed={biasTf === t} className={`${button} !min-h-10 !px-2.5 ${biasTf === t ? 'text-violet-300 bg-violet-400/10' : 'text-[var(--muted)]'}`}>{tfLabel(t)}</button>)}</div></div></details>
          </div>
        </div>
        <div className="px-4 mt-2 flex flex-wrap items-center gap-2 border-t border-[var(--line)] pt-2">
          <span className={label}>Chart focus</span>
          <div className="flex items-center gap-1">{(['all', 'starred', 'clean'] as const).map(mode => <button key={mode} onClick={() => setChartFocus(mode)} aria-pressed={chartFocus === mode} className={`${button} !px-2.5 text-xs capitalize ${chartFocus === mode ? 'text-emerald-400 bg-emerald-400/10' : 'text-[var(--muted)]'}`}>{mode}</button>)}</div>
          <button onClick={() => setShowOverlayLabels(value => !value)} aria-pressed={showOverlayLabels} className={`${button} !px-2 text-xs ${showOverlayLabels ? 'text-amber-300 bg-amber-300/10' : 'text-[var(--muted)]'}`}>Labels {showOverlayLabels ? 'on' : 'off'}</button>
          {chartFocus === 'starred' && starredOverlays.length > 0 && <button onClick={() => { setStarredOverlays([]); setToast('Pinned chart features cleared'); }} className={`${button} !px-2 text-xs text-[var(--muted)]`}>Clear stars</button>}
          <div className="flex items-center gap-1 border-l border-[var(--line)] pl-2"><span className={label}>View</span><button onClick={() => zoomBy(10)} aria-label="Zoom out" title="Zoom out" className={`${button} !px-2 text-sm text-[var(--muted)]`}>−</button><span className="min-w-[56px] text-center text-[10px] text-[var(--muted)]">{chartCandles.length} bars</span><button onClick={() => zoomBy(-10)} aria-label="Zoom in" title="Zoom in" className={`${button} !px-2 text-sm text-[var(--muted)]`}>+</button><button onClick={resetView} className={`${button} !px-2 text-xs text-[var(--muted)]`}>Reset</button></div>
          <span className="ml-auto text-[10px] text-[var(--muted)]">{chartFocus === 'starred' ? `${starredOverlays.length} pinned · ${starredOverlays.length ? 'only these overlays render' : 'star a feature below to pin it'}` : chartFocus === 'clean' ? 'price action only · overlays hidden' : `${overlays.filter(feature => showOverlay(feature)).length} active overlays · star any feature to pin it`}</span>
        </div>
        <div className="px-4 mt-2">
          <div className="flex flex-wrap items-center gap-1"><span className={`${label} mr-2`}>Agent overlays</span>{CHART_FEATURES.map(feature => { const enabled = overlays.includes(feature), starred = starredOverlays.includes(feature), active = showOverlay(feature); return <span key={feature} className={`inline-flex items-center rounded-md ${active ? 'bg-pink-400/5 ring-1 ring-pink-400/20' : ''}`}><button onClick={() => toggleOverlay(feature)} aria-pressed={enabled} className={`${button} !px-2 text-xs ${active ? 'text-[var(--text)]' : 'text-[var(--muted)]'}`}><span className={`inline-block w-2 h-2 rounded-sm mr-1.5 ${active ? feature === 'FVG' ? 'bg-pink-400' : feature === 'OB' || feature === 'ATR' ? 'bg-violet-400' : feature === 'TL' || feature === 'EMA' ? 'bg-fuchsia-400' : feature === 'S/R' || feature === 'OTE' ? 'bg-purple-300' : feature === 'SWEEP' ? 'bg-emerald-400' : 'bg-pink-300' : 'bg-[var(--line)]'}`} />{feature}</button><button onClick={() => toggleStar(feature)} aria-label={`${starred ? 'Unstar' : 'Star'} ${feature} chart feature`} aria-pressed={starred} title={`${starred ? 'Unpin' : 'Pin'} ${feature} for Starred view`} className={`${button} !min-h-11 !px-1.5 text-sm ${starred ? 'text-amber-300' : 'text-[var(--muted)] hover:text-amber-300'}`}>★</button></span>; })}<span className="ml-auto text-xs text-[var(--muted)]">{hasPlan ? `${displayDirection} reference plan · not a signal` : 'Conditional reference · not a signal'}</span></div>
          <div className="mt-1.5 text-[10px] uppercase tracking-[.1em] text-[var(--muted)]">{analysis ? (dataMode === 'scheduled_snapshot' ? 'Snapshot analysis loaded' : 'Live analysis connected') : journalDataMode === 'offline_snapshot' ? 'Worker connected · scheduled snapshot mode' : quickCandles.length ? 'candles ready · analysis loading' : candlesLoading ? 'loading candles' : 'connecting'} · {analysis?.style ?? (selectedSnapshotRow as any)?.style ?? 'agent'} route · {tfLabel(analysis?.entry_timeframe ?? tf)} entry / {tfLabel(analysis?.bias_timeframe ?? biasTf)} bias · {analysisTs ? new Date(analysisTs).toLocaleTimeString() : journalDataMode === 'offline_snapshot' ? 'snapshot only' : 'awaiting server time'}</div>
          <div className="mt-1 text-[10px] text-[var(--muted)]">Cursor-anchored wheel zoom · Shift+wheel / arrows / PageUp-PageDown scroll · drag or navigator to pan · click any completed candle for detected features</div>
        </div>
        {(loading || candlesLoading) && <div className="mx-4 mt-2 h-0.5 overflow-hidden rounded bg-emerald-400/10"><div className="h-full w-1/3 bg-emerald-400/70 motion-safe:animate-pulse" /></div>}
        <div className="relative h-[320px] md:h-[350px] px-2">{hasBackend ? <svg ref={svgRef} viewBox="0 0 1120 340" preserveAspectRatio="none" className="w-full h-full cursor-crosshair touch-none" role="img" onPointerDown={handlePointerDown} onPointerMove={handlePointerMove} onPointerUp={handlePointerUp} onPointerLeave={() => { setHover(null); dragRef.current = null; }} aria-label={`${pairLabel} completed candles with backend trend, liquidity and entry overlays, last close ${fmtPrice(lastClose)}, signal ${signal}`}>
          <defs>
            <linearGradient id="zone" x1="0" x2="1"><stop stopColor="#8b5cf6" stopOpacity=".02" /><stop offset="1" stopColor="#8b5cf6" stopOpacity=".13" /></linearGradient>
            <marker id="arrow-bull" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto"><path d="M0,0 L0,6 L7,3 z" fill="#34d399" /></marker>
            <marker id="arrow-bear" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto"><path d="M0,0 L0,6 L7,3 z" fill="#fb7185" /></marker>
          </defs>
          {[35, 90, 145, 200, 255, 310].map(y => <g key={y}><line x1="0" y1={y} x2="1040" y2={y} stroke="var(--line)" strokeDasharray="2 5" /><text x="1055" y={y + 4} fill="var(--muted)" fontSize="12">{fmtPrice(chartMax - (chartMax - chartMin) * ((y - 35) / 275))}</text></g>)}
          {[0, 1, 2, 3, 4, 5, 6].map(i => { const index = Math.round(i * (chartCandles.length - 1) / 6), x = chartX(index); return <g key={i}><line x1={x} y1="10" x2={x} y2="310" stroke="var(--line)" strokeDasharray="2 5" /><text x={x} y="334" fill="var(--muted)" fontSize="12">{chartCandles[index]?.timestamp_utc?.slice(11, 16) ?? ''}</text></g>; })}
          {hover && chartCandles[hover.index] && <g pointerEvents="none">
            <line x1={chartX(hover.index)} y1="10" x2={chartX(hover.index)} y2="310" stroke="#93c5fd" strokeOpacity=".5" strokeDasharray="3 4" />
            <line x1="20" y1={chartY(hover.price)} x2="1020" y2={chartY(hover.price)} stroke="#93c5fd" strokeOpacity=".5" strokeDasharray="3 4" />
            <rect x="28" y={clamp(chartY(hover.price) - 9, 20, 300)} width="92" height="18" rx="3" fill="var(--panel)" fillOpacity=".9" />
            <text x="35" y={clamp(chartY(hover.price) + 3, 32, 312)} fill="#93c5fd" fontSize="10">{fmtPrice(hover.price)}</text>
            <text x={clamp(chartX(hover.index), 42, 1010)} y="330" fill="#93c5fd" fontSize="10" textAnchor="middle">{chartCandles[hover.index].timestamp_utc.slice(11, 16)}</text>
          </g>}
          {page === 'Live Charts' && historicalReplay?.pair === pair && historicalReplay.timeframe === tf && chartCandles[selectedCandleIndex] && <g pointerEvents="none"><line x1={chartX(selectedCandleIndex)} y1="10" x2={chartX(selectedCandleIndex)} y2="310" stroke="#c4b5fd" strokeWidth="2" strokeDasharray="5 4" /><rect x={clamp(chartX(selectedCandleIndex) - 45, 22, 925)} y="12" width="90" height="18" rx="3" fill="var(--panel)" stroke="#c4b5fd" /><text x={clamp(chartX(selectedCandleIndex), 42, 1010)} y="24" fill="#c4b5fd" fontSize="10" textAnchor="middle">SIGNAL BAR</text></g>}
          {modal === 'Candle intelligence' && selectedCandleRow && <g>
            <rect x={chartX(selectedCandleIndex) - Math.max(step / 2, 3)} y="12" width={Math.max(step, 6)} height="298" fill="#60a5fa" fillOpacity=".12" stroke="#60a5fa" strokeOpacity=".55" />
            <text x={clamp(chartX(selectedCandleIndex), 42, 1010)} y="20" fill="#93c5fd" fontSize="10" textAnchor="middle">SELECTED · {selectedCandleSnapshot?.features.length ?? 0} FEATURES</text>
          </g>}
          {showOverlay('ATR') && (() => { const rect = rectFor(guide?.levels.atr_upper, guide?.levels.atr_lower); return rect ? <g><rect x="20" y={rect.y} width="1000" height={rect.height} fill="#c084fc" fillOpacity=".035" stroke="#c084fc" strokeOpacity=".28" strokeDasharray="7 5" />{showOverlayLabels && <text x="28" y={clamp(rect.y + 13, 25, 302)} fill="#d8b4fe" fontSize="11">ATR BAND · 1.5R RISK ENVELOPE</text>}</g> : null; })()}
          {showOverlay('OTE') && [
            { label: 'OTE BUY', low: guide?.levels.ote_bull_low, high: guide?.levels.ote_bull_high, color: '#f472b6' },
            { label: 'OTE SELL', low: guide?.levels.ote_bear_low, high: guide?.levels.ote_bear_high, color: '#8b5cf6' },
          ].map(zone => { const rect = rectFor(zone.high, zone.low); return rect ? <g key={zone.label}><rect x="20" y={rect.y} width="1000" height={rect.height} fill={zone.color} fillOpacity={displayDirection === (zone.label === 'OTE BUY' ? 'BUY' : 'SELL') ? .07 : .025} stroke={zone.color} strokeOpacity=".3" strokeDasharray="2 5" />{showOverlayLabels && <text x="28" y={clamp(rect.y + 12, 25, 302)} fill={zone.color} fontSize="10">{zone.label}</text>}</g> : null; })}
          {showOverlay('FVG') && zonePois.filter(poi => poi.kind.includes('FVG')).map((poi, i) => { const rect = rectFor(poi.zone_high, poi.zone_low); if (!rect) return null; const color = overlayPoiColor(poi.kind); return <g key={`fvg-${poi.kind}-${poi.price}-${i}`}><rect x="20" y={rect.y} width="1000" height={rect.height} fill={color} fillOpacity=".07" stroke={color} strokeOpacity={poi.role === 'bias' ? .55 : .3} strokeWidth={poi.role === 'bias' ? 2 : 1} strokeDasharray={poi.role === 'bias' ? undefined : poi.role === 'market' ? '8 4' : '2 4'} />{showOverlayLabels && <text x="930" y={clamp(rect.y + 13, 25, 302)} fill={color} fontSize="11">{tfLabel(poi.timeframe)} {poi.role ?? 'entry'} FVG</text>}</g>; })}
          {showOverlay('OB') && zonePois.filter(poi => poi.kind.includes('OB')).map((poi, i) => { const rect = rectFor(poi.zone_high, poi.zone_low); if (!rect) return null; const color = overlayPoiColor(poi.kind); return <g key={`ob-${poi.kind}-${poi.price}-${i}`}><rect x="20" y={rect.y} width="1000" height={rect.height} fill={color} fillOpacity=".05" stroke={color} strokeOpacity={poi.role === 'bias' ? .6 : .35} strokeWidth={poi.role === 'bias' ? 2 : 1} strokeDasharray={poi.role === 'entry' ? '2 4' : undefined} />{showOverlayLabels && <text x="930" y={clamp(rect.y + 25, 25, 306)} fill={color} fontSize="11">{tfLabel(poi.timeframe)} {poi.role ?? 'entry'} OB</text>}</g>; })}
          {showOverlay('EMA') && ([['ema_20', 'EMA20', '#f472b6'], ['ema_50', 'EMA50', '#c084fc'], ['ema_200', 'EMA200', '#8b5cf6']] as const).map(([key, name, color]) => { const points = guidePoints(key), lastPoint = points[points.length - 1]; if (!lastPoint) return null; const labelX = lastPoint.x > 900 ? lastPoint.x - 94 : lastPoint.x + 6; return <g key={key}><polyline points={guidePath(key)} fill="none" stroke={color} strokeWidth={key === 'ema_20' ? 1.6 : 1.2} strokeOpacity={key === 'ema_200' ? .65 : .9} strokeDasharray={key === 'ema_200' ? '6 4' : undefined} />{showOverlayLabels && <g><rect x={labelX - 3} y={lastPoint.y - 11} width="92" height="18" rx="3" fill="var(--panel)" fillOpacity=".85" /><text x={labelX + 2} y={lastPoint.y + 2} fill={color} fontSize="10">{name} {fmtPrice(lastPoint.price)}</text></g>}</g>; })}
          {chartCandles.map((c, i) => { const x = chartX(i), green = c.close >= c.open; return <g key={`${c.timestamp_utc}-${i}`} onClick={() => { if (dragMovedRef.current) { dragMovedRef.current = false; return; } setSelectedCandle(i); setModal('Candle intelligence'); }} className="cursor-pointer"><rect x={x - step / 2} y="20" width={step} height="290" fill="transparent" /><line x1={x} y1={chartY(c.high)} x2={x} y2={chartY(c.low)} stroke={green ? '#38cca1' : '#e4687b'} /><rect x={x - Math.max(2, step * .3)} y={Math.min(chartY(c.open), chartY(c.close))} width={Math.max(3, step * .6)} height={Math.max(2, Math.abs(chartY(c.close) - chartY(c.open)))} rx=".7" fill={green ? '#38cca1' : '#e4687b'} /></g>; })}
          {modal === 'Candle intelligence' && (selectedCandleSnapshot?.features ?? []).slice(0, 6).map((feature, i) => {
            const price = feature.price ?? selectedCandleRow?.close ?? lastClose;
            const anchorX = chartX(selectedCandleIndex);
            const dotX = anchorX + 11 + Math.floor(i / 3) * 9;
            const dotY = clamp(chartY(price) + ((i % 3) - 1) * 7, 22, 306);
            const color = guideDirectionColor(feature.direction);
            return <g key={`${feature.kind}-${i}`}><line x1={anchorX} y1={chartY(price)} x2={dotX} y2={dotY} stroke={color} strokeOpacity=".45" /><circle cx={dotX} cy={dotY} r="3.2" fill={color} stroke="var(--panel)" strokeWidth="1" /></g>;
          })}
          {showOverlay('TL') && trendLine && selectedTrendline && <g>
            <title>{`${selectedTrendline.label} · ${selectedTrendline.state} · ${selectedTrendline.selection_reason} · ${selectedTrendline.geometry_reason}`}</title>
            <line x1={trendLine.x1} y1={trendLine.y1} x2={trendLine.x2} y2={trendLine.y2} stroke={trendLine.color} strokeWidth="2.4" strokeOpacity=".95" strokeDasharray="7 4" />
            <circle cx={trendLine.x1} cy={trendLine.y1} r="3" fill={trendLine.color} />
            <circle cx={trendLine.x2} cy={trendLine.y2} r="3" fill={trendLine.color} />
            {showOverlayLabels && <g><rect x={trendLine.labelX - 4} y={trendLine.labelY - 12} width="164" height="19" rx="3" fill="var(--panel)" fillOpacity=".9" /><text x={trendLine.labelX + 2} y={trendLine.labelY + 2} fill={trendLine.color} fontSize="10">TL · {selectedTrendline.slope_label} · {selectedTrendline.state}</text></g>}
          </g>}
          {showOverlay('TL') && !trendLine && trendlinePoi && <line x1="20" x2="1020" y1={chartY(trendlinePoi.price)} y2={chartY(trendlinePoi.price)} stroke="#a78bfa" strokeDasharray="5 4" />}
          {showOverlay('S/R') && [
            { label: 'RESISTANCE', price: guide?.levels.resistance ?? detail?.resistance ?? null, color: '#a78bfa' },
            { label: 'SUPPORT', price: guide?.levels.support ?? detail?.support ?? null, color: '#f0abfc' },
          ].map(level => { const y = levelY(level.price); return y === null ? null : <g key={level.label}><line x1="20" y1={y} x2="1020" y2={y} stroke={level.color} strokeOpacity=".65" strokeDasharray="8 5" />{showOverlayLabels && <text x="28" y={clamp(y - 5, 25, 302)} fill={level.color} fontSize="10">{level.label} {fmtPrice(level.price)}</text>}</g>; })}
          {showOverlay('SWEEP') && guideMarkers.map(marker => { const color = guideDirectionColor(marker.direction), labelX = marker.x > 870 ? marker.x - 112 : marker.x + 7, labelY = clamp(marker.y + (marker.direction === 'BULLISH' ? 17 : -12), 25, 300); return <g key={`${marker.timestamp}-${marker.kind}`}><circle cx={marker.x} cy={marker.y} r="4.5" fill={color} stroke="var(--panel)" strokeWidth="1.5" />{showOverlayLabels && <g><line x1={marker.x} y1={marker.y} x2={labelX + (marker.x > 870 ? 100 : 0)} y2={labelY - 3} stroke={color} strokeOpacity=".5" /><text x={labelX} y={labelY} fill={color} fontSize="10">{marker.label}</text></g>}</g>; })}
          {showOverlay('E/SL/TP') && hasBackend && planLevels.map(level => { const y = levelY(level.price); return y === null ? null : <g key={`${level.label}-${level.price}`}><line x1="20" y1={y} x2="1020" y2={y} stroke={level.color} strokeOpacity={level.opacity} strokeDasharray={level.dash} />{showOverlayLabels && <g><rect x="872" y={y - 10} width="148" height="20" rx="3" fill="var(--panel)" fillOpacity=".9" /><text x="879" y={y + 4} fill={level.color} fontSize="11">{level.label}</text></g>}</g>; })}
          {showOverlay('E/SL/TP') && planArrowPath && <path d={planArrowPath} fill="none" stroke={displayDirection === 'SELL' ? '#fb7185' : '#34d399'} strokeWidth="2" strokeDasharray="5 3" markerEnd={`url(#arrow-${displayDirection === 'SELL' ? 'bear' : 'bull'})`} />}
          {hasBackend && <g><line x1="20" y1={chartY(lastClose)} x2="1020" y2={chartY(lastClose)} stroke="#60a5fa" strokeOpacity=".45" strokeDasharray="2 6" /><rect x="20" y={clamp(chartY(lastClose) - 9, 20, 300)} width="122" height="18" rx="3" fill="var(--panel)" fillOpacity=".9" /><text x="27" y={clamp(chartY(lastClose) + 3, 32, 312)} fill="#60a5fa" fontSize="11">LAST {fmtPrice(lastClose)}</text></g>}
        </svg> : <div aria-busy={candlesLoading} className="relative flex h-full items-center justify-center overflow-hidden rounded border border-dashed border-[var(--line)] text-sm text-[var(--muted)]">{candlesLoading ? <div className="w-full px-8"><div className="shimmer-line mb-5 h-2 w-1/3 rounded" /><div className="flex h-44 items-end justify-around border-b border-[var(--line)]">{[42, 64, 36, 78, 52, 88, 45, 69, 38, 58, 74, 48].map((height, index) => <span key={index} className="shimmer-bar w-2 rounded-t" style={{ height: `${height}%`, animationDelay: `${index * 70}ms` }} />)}</div><p className="mt-4 text-center">Loading completed candles and market structure…</p></div> : analysisError ? 'Backend data unavailable · retrying on refresh' : 'Backend completed candles unavailable'}</div>}</div>
        {hasBackend && <div className="px-2 mt-1.5">
          <div className="mb-1 flex items-center justify-between text-[10px] text-[var(--muted)]"><span>RSI(14) · completed candles</span><span>{rsiMarkers.length ? `${rsiMarkers.length} divergence marker${rsiMarkers.length > 1 ? 's' : ''} in view` : 'No divergence flagged in view'}</span></div>
          <svg viewBox="0 0 1120 92" preserveAspectRatio="none" className="h-[72px] w-full rounded border border-[var(--line)] bg-[var(--bg)]" role="img" aria-label={`RSI 14 subchart for ${pairLabel} with ${rsiMarkers.length} divergence markers`}>
            {[30, 50, 70].map(level => <g key={level}><line x1="20" y1={rsiY(level)} x2="1020" y2={rsiY(level)} stroke="var(--line)" strokeDasharray={level === 50 ? '5 5' : '2 6'} /><text x="1030" y={rsiY(level) + 3} fill="var(--muted)" fontSize="10">{level}</text></g>)}
            <polyline points={rsiPath} fill="none" stroke="#a78bfa" strokeWidth="1.5" />
            {rsiMarkers.map((marker, index) => <g key={`rsi-div-${marker.index}-${index}`}><circle cx={marker.x} cy={marker.y} r="3.5" fill={marker.bull ? '#34d399' : '#fb7185'} stroke="var(--panel)" strokeWidth="1.2" />{showOverlayLabels && <text x={clamp(marker.x + 6, 24, 960)} y={clamp(marker.y - 5, 10, 88)} fill={marker.bull ? '#34d399' : '#fb7185'} fontSize="10">{marker.bull ? 'BULL DIV' : 'BEAR DIV'}</text>}</g>)}
            {!rsiMarkers.length && <text x="28" y="14" fill="var(--muted)" fontSize="10">Backend flags RSI divergences on completed candles only</text>}
          </svg>
        </div>}
        {hasBackend && <div className="px-2 mt-1.5">
          <div className="mb-1 flex items-center justify-between text-[10px] text-[var(--muted)]"><span>Navigator · {chartCandles.length}/{allCandles.length} completed bars in view</span><span>Drag the window to scroll older candles</span></div>
          <svg viewBox="0 0 1000 52" preserveAspectRatio="none" tabIndex={0} role="slider" aria-label="Chart navigator" aria-valuemin={0} aria-valuemax={Math.max(0, allCandles.length - effectiveCount)} aria-valuenow={safeOffset} onPointerDown={handleMiniPointerDown} onPointerMove={handleMiniPointerMove} onPointerUp={handleMiniPointerUp} onPointerLeave={() => { miniDragRef.current = false; }} className="h-[46px] w-full cursor-ew-resize touch-none rounded border border-[var(--line)] bg-[var(--bg)] focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-emerald-400">
            <rect x="0" y="0" width="1000" height="52" fill="transparent" />
            <polyline points={miniPath} fill="none" stroke="#60a5fa" strokeOpacity=".85" strokeWidth="1.4" />
            <rect x={miniX} y="1" width={miniWidth} height="50" rx="2" fill="#34d399" fillOpacity=".08" stroke="#34d399" strokeOpacity=".7" strokeWidth="1.5" />
            <text x="12" y="14" fill="var(--muted)" fontSize="10">OLDER</text>
            <text x="938" y="14" fill="var(--muted)" fontSize="10">LATEST</text>
          </svg>
        </div>}
        <div className="px-4 pt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-[10px] text-[var(--muted)]"><span className="text-violet-300">{guide?.source ?? 'backend completed candles'} · {tfLabel(guide?.timeframe ?? tf)} guide · {chartFocus} view · {guideMarkers.length} structure markers · {zonePois.length} zones</span><span className="flex items-center gap-1"><i className="w-4 h-0.5 bg-blue-400 inline-block" />EMA stack</span><span className="flex items-center gap-1"><i className="w-4 h-0.5 bg-emerald-400 inline-block" />bull trend / targets</span><span className="flex items-center gap-1"><i className="w-4 h-0.5 bg-rose-400 inline-block" />bear trend / stop</span><span className="flex items-center gap-1"><i className="w-4 h-0.5 bg-amber-400 inline-block" />S/R · ATR</span><span>{sweepText}</span></div>
        <div className="grid grid-cols-4 md:grid-cols-8 border-t border-[var(--line)]">{[['ADX', adxValue !== null && Number.isFinite(Number(adxValue)) ? Number(adxValue).toFixed(1) : '—'], ['BIAS', detail?.bias ?? '—'], ['LIQ', detail?.liquidity_state?.split(' ')[0] ?? '—'], ['FVG', `${fvgCount} active`], ['OB', `${obCount} active`], ['R:R', analysis?.risk.risk_reward ? `1 : ${analysis.risk.risk_reward.toFixed(1)}` : '—'], ['SL PT', riskPoints !== null ? fmtPrice(riskPoints) : '—'], ['ATR', analysis?.indicators?.atr_14 !== undefined ? fmtPrice(analysis.indicators.atr_14) : (detail as any)?.atr_14 !== undefined ? fmtPrice((detail as any).atr_14) : '—']].map(([k, v], i) => <div key={k} className="py-3 px-4 border-r border-[var(--line)]"><div className={label}>{k}</div><div className={`font-medium mt-1 ${k === 'BIAS' && String(v).includes('BEAR') ? 'text-rose-400' : i === 1 || i === 2 || i === 5 ? 'text-emerald-400' : i === 3 || i === 4 ? 'text-violet-400' : ''}`}>{v}</div></div>)}</div>
      </Panel>}
      {page === 'Overview' && <div className="col-span-12 order-last"><ModelDecisionPanel analysis={analysis} review={signalReview} loading={loading} reviewLoading={journalDataMode === 'loading'} reviewUnavailable={journalDataMode === 'unavailable'} /></div>}
      {page === 'Live Charts' && <Panel title="Agent chart guide" note="BACKEND CONFLUENCE MAP" className="col-span-12">
        <div className="grid gap-3 p-4 sm:grid-cols-2 xl:grid-cols-4">
          <div className="rounded-md border border-[var(--line)] p-3"><div className={label}>Trend line</div><div className={`mt-2 text-sm ${selectedTrendline?.direction === 'BEARISH' ? 'text-rose-400' : 'text-emerald-400'}`}>{selectedTrendline ? `${selectedTrendline.label}` : 'No selected trend guide'}</div><div className="text-xs text-[var(--muted)] mt-1">{selectedTrendline ? `${selectedTrendline.state} · ${selectedTrendline.selection_reason} ${selectedTrendline.geometry_reason}` : detail?.trendline ?? 'Awaiting backend structure'}</div></div>
          <div className="rounded-md border border-[var(--line)] p-3"><div className={label}>EMA confluence</div><div className="mt-2 text-sm"><span className="text-blue-400">20 {fmtPrice(guide?.levels.ema_20)}</span><span className="text-[var(--muted)] mx-2">/</span><span className="text-amber-300">50 {fmtPrice(guide?.levels.ema_50)}</span><span className="text-[var(--muted)] mx-2">/</span><span className="text-violet-300">200 {fmtPrice(guide?.levels.ema_200)}</span></div><div className="text-xs text-[var(--muted)] mt-1">ADX {adxValue !== null && Number.isFinite(Number(adxValue)) ? Number(adxValue).toFixed(1) : '—'} · RSI {fmtPrice(guide?.levels.rsi_14)}</div></div>
          <div className="rounded-md border border-[var(--line)] p-3"><div className={label}>Range / OTE</div><div className="mt-2 text-sm"><span className="text-amber-300">EQ {fmtPrice(guide?.levels.equilibrium)}</span></div><div className="text-xs text-[var(--muted)] mt-1">Buy {fmtPrice(guide?.levels.ote_bull_low)}–{fmtPrice(guide?.levels.ote_bull_high)} · Sell {fmtPrice(guide?.levels.ote_bear_low)}–{fmtPrice(guide?.levels.ote_bear_high)}</div></div>
          <div className="rounded-md border border-[var(--line)] p-3"><div className={label}>Route</div><div className="mt-2 text-sm text-violet-300">{analysis?.style ?? 'agent'} · {analysis?.phase ?? '—'}</div><div className="text-xs text-[var(--muted)] mt-1">{tfLabel(analysis?.bias_timeframe ?? biasTf)} map → {tfLabel(analysis?.analysis_timeframe ?? 'H1')} structure → {tfLabel(analysis?.entry_timeframe ?? tf)} trigger</div></div>
        </div>
        <div className="grid gap-2 border-t border-[var(--line)] p-4 md:grid-cols-2 xl:grid-cols-3">{evidence.slice(0, 6).map((item, i) => <div key={`${item.label}-${i}`} className="rounded-md border border-[var(--line)] p-3"><div className="flex items-center justify-between gap-2"><span className="text-xs text-[var(--muted)]">{item.label}</span><Badge color={item.present ? item.direction === 'BEARISH' ? 'rose' : 'emerald' : 'gray'}>{item.present ? item.direction : 'absent'}</Badge></div><p className="text-xs text-[var(--text)] mt-2 leading-relaxed">{item.detail}</p></div>)}{!evidence.length && <p className="text-sm text-[var(--muted)] md:col-span-3">Waiting for backend confluence evidence…</p>}</div>
      </Panel>}
      {page === 'Overview' && <>
        <Panel title="Final decision" note="THE ONLY ACTIONABLE LAYER" className="col-span-12 lg:col-span-8">
          <div className="p-4"><div className="flex items-center gap-4"><div className={`w-14 h-14 rounded-lg flex items-center justify-center text-${toneFor(signal)}-300 bg-current/10`}><Icon name="signal" className="!h-7 !w-7" /></div><div><div className="flex items-center gap-3"><b className={`text-3xl tracking-tight text-${toneFor(signal)}-300`}>{signal}</b><Badge color={decision?.actionable ? 'emerald' : 'amber'}>{decision?.actionable ? 'Ready' : decision?.proposed_signal && decision.proposed_signal !== 'HOLD' ? `Blocked ${decision.proposed_signal}` : 'WAIT · no entry'}</Badge></div><p className="text-[var(--muted)] mt-1">{decision?.verdict ?? (analysis ? 'Backend verdict unavailable' : 'Waiting for backend')}</p>{decision?.hold_reason && <p className={`text-xs mt-1 max-w-md ${decision.proposed_signal === 'HOLD' ? 'text-[var(--muted)]' : 'text-amber-300'}`}>{decision.hold_reason}</p>}{decision?.signal === 'HOLD' && <p className="mt-1 max-w-md text-xs text-[var(--muted)]">WAIT means no confirmed entry in this decision. MANAGE below tracks a prior finalized reference signal while its TP ladder is evaluated.</p>}</div><div className="ml-auto hidden sm:block"><Ring value={Number(scoreValue ?? 0)} label="weighted" /></div></div>
            <div className="flex flex-wrap gap-x-5 gap-y-2 border-y border-[var(--line)] py-3 my-4 text-xs"><span className="text-[var(--muted)]">ENTRY <b className="text-[var(--text)] ml-1">{tfLabel(decision?.timeframes?.entry ?? tf)}</b></span><span className="text-[var(--muted)]">MARKET <b className="text-[var(--text)] ml-1">{tfLabel(decision?.timeframes?.market ?? analysis?.analysis_timeframe ?? 'H1')}</b></span><span className="text-[var(--muted)]">BIAS <b className="text-[var(--text)] ml-1">{tfLabel(decision?.timeframes?.bias ?? biasTf)}</b></span><span className="ml-auto text-violet-400">{analysis?.style ?? 'agent'} · agent-selected</span></div>
            <div className="mb-4 rounded-xl border border-[var(--line)] bg-[var(--bg)] p-3 sm:p-4"><div className="mb-3 flex flex-wrap items-center justify-between gap-2"><span className="text-xs font-semibold">Trade levels</span><Badge color={hasPlan ? 'emerald' : hasReferencePlan ? 'amber' : 'gray'}>{hasPlan ? 'Confirmed' : hasReferencePlan ? 'Watch only' : 'Awaiting POI'}</Badge></div><div className="grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-6">{[['Last close', fmtPrice(lastClose), 'text-sky-200'], ['Entry · confirmed', hasPlan ? shownPrice(referenceEntry) : 'Not confirmed', 'text-sky-300'], ['Stop loss', shownPrice(referenceStop), 'text-rose-300'], ['TP2 target', shownPrice(referenceTp2), 'text-emerald-300'], ['Risk : reward', planRiskReward !== null && Number.isFinite(planRiskReward) ? `1 : ${planRiskReward.toFixed(2)}` : '—', 'text-violet-300'], ['Stop distance', planStopDistance !== null ? `${fmtPrice(planStopDistance)} ${analysis?.risk.display_unit ?? 'native pts'}` : '—', 'text-[var(--text)]']].map(([name, value, tone]) => <div key={name} className="min-w-0 rounded-lg border border-[var(--line)] bg-[var(--panel)] px-2.5 py-2"><div className="text-[9px] font-semibold uppercase tracking-wider text-[var(--muted)]">{name}</div><div className={`mt-1 break-all text-sm font-bold tabular-nums sm:text-base ${tone}`}>{value}</div></div>)}</div><p className="mt-2 text-[10px] leading-relaxed text-[var(--muted)]">Risk metrics are calculated from the displayed entry, stop and TP2 levels · {hasPlan ? 'POI confirmed' : 'watch only, not an order or broker fill'}.</p></div>
            <div className="grid sm:grid-cols-2 gap-x-5 gap-y-2.5">{[['Agent-selected style', true, 'Required'], ['Risk : reward ≥ 2.0', Boolean(analysis?.risk.risk_reward && analysis.risk.risk_reward >= 2), 'Required'], ['Entry candle confirmation', gates.find(g => g.label.includes('confirmation'))?.passed ?? false, 'Required'], ['Liquidity sweep detected', evidence.find(e => e.label.includes('Liquidity'))?.present ?? false, 'Guide']].map(([text, ok, tag]) => <div key={String(text)} className="flex items-center gap-2 text-xs"><span className={ok ? 'text-emerald-400' : 'text-amber-300'}>{ok ? '✓' : '○'}</span><span>{text}</span><span className="ml-auto text-[var(--muted)]">{tag}</span></div>)}</div>
            <details className="mt-4 text-xs text-[var(--muted)]"><summary className="cursor-pointer min-h-6">Raw backend values</summary><pre className="mt-2 whitespace-pre-wrap">{`pair: ${analysis?.pair ?? pair}\nsignal: ${signal} · setup: ${decision?.setup_grade ?? '—'}\nstyle: ${analysis?.style ?? 'agent'} · phase: ${analysis?.phase ?? '—'}\nnative_stop: ${fmtPrice(riskPoints)} ${analysis?.risk.display_unit ?? 'pts'} · display: ${fmtPrice(analysis?.risk.sl_pips_display)}\nrisk_reward: ${analysis?.risk.risk_reward?.toFixed(2) ?? '—'}\nfailed_gates: ${(decision?.failed_gates ?? []).join(', ') || 'none'}\nexecution_enabled: false · feed: backend completed candles`}</pre></details>
          </div>
        </Panel>
        <Panel title="Directional bias" note={`${tfLabel(biasTf)} STRUCTURE`} className="col-span-12 lg:col-span-4"><div className="space-y-3 p-4"><div className="flex items-center justify-between gap-2"><div className="min-w-0"><div className={`flex items-center gap-2 text-xl font-semibold ${(detail?.bias ?? '').includes('BEAR') ? 'text-rose-400' : (detail?.bias ?? '').includes('BULL') ? 'text-emerald-400' : 'text-sky-300'}`}>{(detail?.bias ?? 'NEUTRAL').toLowerCase().replace(/^./, c => c.toUpperCase())} <Icon name="arrow" /></div><p className="mt-1 text-xs leading-relaxed text-[var(--muted)]">{detail?.trend ?? 'Awaiting backend structure'}</p></div><Ring value={detail?.confidence ?? 0} label="confidence" /></div><div className="grid grid-cols-3 gap-2">{[['HTF score', detail?.score !== undefined ? Number(detail.score).toFixed(1) : '—', 'text-sky-300'], ['Factors', `${decision?.quality_factors ?? detail?.quality_factors ?? 0} / ${decision?.required_factors ?? 0}`, 'text-violet-300'], ['ADX', analysis?.adx.toFixed(1) ?? '—', 'text-amber-300']].map(([name, value, tone]) => <div key={name} className="min-w-0 rounded-lg border border-[var(--line)] bg-[var(--bg)] p-2"><div className="text-[9px] uppercase tracking-wide text-[var(--muted)]">{name}</div><div className={`mt-1 truncate text-sm font-bold tabular-nums ${tone}`}>{value}</div></div>)}</div><div className="grid grid-cols-2 gap-2"><div className="min-w-0 rounded-lg border border-[var(--line)] bg-[var(--bg)] p-2.5"><div className={label}>Trendline</div><div className={`mt-1 truncate text-xs font-semibold ${selectedTrendline?.direction === 'BEARISH' ? 'text-rose-300' : 'text-emerald-300'}`}>{selectedTrendline?.label ?? 'No selected guide'}</div><p className="mt-1 line-clamp-2 text-[10px] leading-relaxed text-[var(--muted)]">{selectedTrendline?.selection_reason ?? detail?.trendline ?? 'Awaiting structure'}</p></div><div className="min-w-0 rounded-lg border border-[var(--line)] bg-[var(--bg)] p-2.5"><div className={label}>Liquidity</div><div className="mt-1 line-clamp-2 text-xs font-semibold text-sky-300">{detail?.liquidity_state ?? 'Unknown'}</div><p className="mt-1 text-[10px] text-[var(--muted)]">{sweepText}</p></div></div><div className="grid grid-cols-2 gap-2"><div className="rounded-lg border border-[var(--line)] px-2.5 py-2"><div className={label}>Support</div><div className="mt-1 text-sm font-semibold tabular-nums text-emerald-300">{fmtPrice(detail?.support)}</div></div><div className="rounded-lg border border-[var(--line)] px-2.5 py-2"><div className={label}>Resistance</div><div className="mt-1 text-sm font-semibold tabular-nums text-rose-300">{fmtPrice(detail?.resistance)}</div></div></div><div className="rounded-lg border border-[var(--line)] bg-[var(--bg)] p-3"><div className="flex items-center justify-between gap-2"><div className="min-w-0"><div className={label}>DXY · bias reference</div><div className="truncate text-[10px] text-[var(--muted)]" title={analysis?.dxy_reference?.source ?? 'Awaiting reference feed'}>{analysis?.dxy_reference?.source ?? 'No feed'} · {analysis?.dxy_reference?.bias ?? 'NEUTRAL'}</div></div><svg viewBox="0 0 120 32" className="h-7 w-24 shrink-0" role="img" aria-label={`DXY ${analysis?.dxy_reference?.bias ?? 'neutral'} sparkline`}><line x1="0" y1="16" x2="120" y2="16" stroke="var(--line)" strokeDasharray="2 4" /><polyline points={sparkPoints(analysis?.dxy_reference?.values, 120, 32)} fill="none" stroke={(analysis?.dxy_reference?.bias ?? '').includes('BEAR') ? '#fb7185' : '#38bdf8'} strokeWidth="1.8" /></svg></div><div className="mt-3 pt-3 border-t border-[var(--line)]"><div className="flex justify-between items-center text-[10px] text-[var(--muted)] mb-1"><span>Confluence structure profile</span><span className="text-violet-300">{directionalEvidence.length} active</span></div><div className="h-2 flex rounded-full overflow-hidden bg-[var(--line)]"><div className="bg-emerald-400" style={{ width: `${evidenceBullPct}%` }} /><div className="bg-rose-400" style={{ width: `${evidenceBearPct}%` }} /><div className="bg-violet-400" style={{ width: `${evidenceNeutralPct}%` }} /></div><div className="flex justify-between text-[9px] text-[var(--muted)] mt-1"><span>Bull {Math.round(evidenceBullPct)}%</span><span>Bear {Math.round(evidenceBearPct)}%</span><span>Neutral {Math.round(evidenceNeutralPct)}%</span></div></div></div></div></Panel>
        <TradeLifecyclePanel pairLabel={pairLabel} row={pendingManagement} />
        <Panel title="Agent pick · every pair" note="BEST FINALIZED SETUP ACROSS SCANNED TIMEFRAMES" right={<Badge color={pairRecommendations.some(item => item.setup?.actionable) ? 'emerald' : 'gray'}>{pairRecommendations.filter(item => item.setup?.actionable).length} ready</Badge>} className="col-span-12">
          <div className="border-b border-[var(--line)] px-4 py-3"><div className="flex flex-wrap items-center justify-between gap-2"><div className="text-xs text-[var(--muted)]">Completed-candle scan · all pairs</div><div className="flex flex-wrap gap-2"><Badge color="emerald">{pairRecommendations.filter(item => item.setup?.actionable).length} ready</Badge><Badge color="gray">{pairRecommendations.filter(item => !item.setup?.actionable).length} waiting</Badge></div></div></div>
          <div className="grid gap-3 p-3 sm:grid-cols-2 xl:grid-cols-4">{pairRecommendations.map(({ code, label: marketLabel, setup }, index) => {
            const ready = Boolean(setup?.actionable && (setup.signal === 'BUY' || setup.signal === 'SELL'));
            const direction = ready ? setup?.signal ?? 'WAIT' : 'WAIT';
            const proposal = setup?.proposed_signal && setup.proposed_signal !== 'HOLD' ? setup.proposed_signal : null;
            const rawReason = setup?.hold_reason || setup?.summary || '';
            const blocked = !ready && Boolean(proposal || /blocked|lockout|below|minimum/i.test(rawReason));
            const reason = !blocked && !/^True HOLD\b/i.test(rawReason) ? rawReason || 'Waiting for confluence and risk gates.' : '';
            const reasonTone = blocked ? 'text-amber-200' : 'text-[var(--muted)]';
            return <button key={code} onClick={() => setup?.actionable ? openSetupView({ pair: code, timeframe: setup.timeframe, bias_timeframe: setup.bias_timeframe, signal: setup.signal }) : selectPair(code)} style={{ animationDelay: `${index * 45}ms` }} className={`chart-enter group min-w-0 rounded-xl border p-3.5 text-left transition-all duration-300 hover:-translate-y-0.5 hover:bg-[var(--hover)] ${code === pair ? 'border-sky-400/35 bg-sky-400/[.035] shadow-[0_10px_28px_-24px_rgba(56,189,248,.65)]' : ready ? 'border-emerald-400/25 bg-emerald-400/[.035]' : 'border-[var(--line)]'}`}>
              <div className="flex min-w-0 items-center justify-between gap-2"><div className="flex min-w-0 items-center gap-2.5"><span className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-lg ${ready ? 'bg-emerald-400/10 text-emerald-300' : blocked ? 'bg-amber-400/10 text-amber-300' : 'bg-[var(--bg)] text-[var(--muted)]'}`}><Icon name={ready ? 'signal' : 'chart'} /></span><div className="min-w-0"><div className="truncate text-sm font-semibold">{marketLabel}</div><div className="text-[10px] uppercase tracking-wider text-[var(--muted)]">{ready ? `${tfLabel(setup?.timeframe ?? '')} entry` : 'All timeframes'}</div></div></div><Badge color={ready ? toneFor(direction) : 'gray'}>{direction}</Badge></div>
              <div className="mt-3 flex min-h-7 items-center justify-between gap-2 border-y border-[var(--line)] py-2"><span className={`text-[10px] font-semibold uppercase tracking-wider ${ready ? 'text-emerald-300' : blocked ? 'text-amber-300' : 'text-[var(--muted)]'}`}>{ready ? 'Ready' : blocked ? `Blocked${proposal ? ` · ${proposal}` : ''}` : 'Hold'}</span>{setup?.setup_grade && <span className="truncate text-[10px] text-[var(--muted)]">{setup.setup_grade}</span>}</div>
              {ready ? <><div className="mt-2 text-xs text-[var(--muted)]">{tfLabel(setup?.bias_timeframe ?? 'H1')} bias</div><div className="mt-3 grid grid-cols-3 gap-1.5 text-xs"><div className="rounded-md bg-[var(--bg)] p-2"><span className={label}>Entry</span><div className="mt-1 font-semibold text-blue-300">{fmtPrice(setup?.entry)}</div></div><div className="rounded-md bg-[var(--bg)] p-2"><span className={label}>SL</span><div className="mt-1 font-semibold text-rose-300">{fmtPrice(setup?.stop_loss)}</div></div><div className="rounded-md bg-[var(--bg)] p-2"><span className={label}>TP2</span><div className="mt-1 font-semibold text-emerald-300">{fmtPrice(setup?.take_profit)}</div></div></div></> : reason ? <p className={`mt-3 line-clamp-2 min-h-[2.75rem] text-[11px] leading-relaxed ${reasonTone}`}>{reason}</p> : <div className="mt-3 min-h-4" />}
            </button>;
          })}</div>
          <p className="border-t border-[var(--line)] px-4 py-3 text-xs text-[var(--muted)]">Updated each scan · no orders submitted.</p>
        </Panel>
        <div className="col-span-12 mt-1 flex flex-wrap items-end justify-between gap-2"><div><h2 className="font-semibold tracking-tight">Signal intelligence <span className="ml-2 text-xs font-normal text-[var(--muted)]">12 dimensions · one decision</span></h2><p className="mt-1 text-xs text-[var(--muted)]">A compact readout of the current completed-candle analysis.</p></div><Badge color="blue"><Icon name="chart" />{hasBackend ? 'LIVE ANALYSIS' : 'AWAITING BACKEND'}</Badge></div>
        <div className="col-span-12 grid grid-cols-2 gap-2.5 sm:grid-cols-3 sm:gap-3 lg:grid-cols-4 2xl:grid-cols-6">{tiles.map(([title, value, hint, icon, color], index) => {
          const titleText = String(title);
          const progress = titleText === 'Directional bias' ? Number(detail?.confidence ?? 0) : titleText === 'Trend strength' ? clamp((analysis?.adx ?? 0) / 60 * 100, 0, 100) : titleText === 'ML probability' ? Number(topProbability?.[1] ?? 0) * 100 : null;
          const accent = titleText === 'Decision' ? toneFor(signal) : titleText === 'Invalidation / SL' ? 'rose' : titleText === 'Target · TP2' ? 'emerald' : titleText === 'ML probability' ? 'violet' : 'blue';
          const accentClass: Record<string, string> = { emerald: 'from-emerald-400 to-teal-300', rose: 'from-rose-400 to-orange-300', violet: 'from-violet-400 to-fuchsia-300', blue: 'from-sky-400 to-cyan-300', amber: 'from-amber-400 to-yellow-300', gray: 'from-slate-400 to-slate-300' };
          return <div key={titleText} style={{ animationDelay: `${index * 45}ms` }} className="chart-enter group relative flex min-h-[8.25rem] min-w-0 flex-col justify-between overflow-hidden rounded-xl border border-[var(--line)] bg-[var(--panel)] p-3 shadow-[0_8px_22px_-22px_rgba(56,189,248,.55)] transition-all duration-300 hover:-translate-y-0.5 hover:border-sky-400/35 hover:shadow-[0_12px_28px_-20px_rgba(56,189,248,.42)] sm:min-h-[8.75rem] sm:p-3.5"><div className="flex min-w-0 items-start justify-between gap-1.5"><span className="min-w-0 text-[9px] font-semibold uppercase leading-snug tracking-[.08em] text-[var(--muted)] sm:text-[10px]">{titleText}</span><span className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-[var(--bg)] ${color}`}><Icon name={icon as IconName} className="!h-4 !w-4" /></span></div><div className="mt-3 min-w-0"><div className={`break-words text-base font-bold leading-tight tracking-tight sm:text-lg lg:text-xl ${color}`}>{value}</div><p className="mt-1.5 line-clamp-2 min-h-[2rem] text-[10px] leading-relaxed text-[var(--muted)] sm:text-[11px]">{hint}</p>{progress !== null && <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-[var(--line)]" role="progressbar" aria-label={`${titleText} intensity`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={clamp(progress, 0, 100)}><div className={`chart-grow h-full rounded-full bg-gradient-to-r ${accentClass[accent] ?? accentClass.blue}`} style={{ width: `${clamp(progress, 0, 100)}%`, animationDelay: `${index * 45}ms` }} /></div>}</div></div>;
        })}</div>
      </>}
      {page === 'Signals' && <>
        {scanDataMode === 'offline_snapshot' && <div className="col-span-12 rounded-md border border-amber-400/20 bg-amber-400/5 px-4 py-3 text-xs text-amber-200">Scheduled snapshot · last completed scan {scanSnapshotAt ? fmtTime(scanSnapshotAt) : 'time unavailable'}. This is not a live quote; prices and setup status may have changed. Verify current market data before acting.</div>}
        {scanDataMode === 'loading' && !rankedSignals.length && <div className="col-span-12 grid gap-3 sm:grid-cols-3" aria-label="Loading market scan">{[1, 2, 3].map(item => <div key={item} className="rounded-lg border border-[var(--line)] bg-[var(--panel)] p-4"><div className="shimmer-line h-3 w-1/3 rounded" /><div className="shimmer-line mt-5 h-6 w-2/3 rounded" /><div className="shimmer-line mt-4 h-16 rounded" /></div>)}</div>}
        <TradeLifecyclePanel pairLabel={pairLabel} row={pendingManagement} className="lg:col-span-7" />
        <OverviewOutcomeMix review={signalReview} />
        <Panel title={scanDataMode === 'offline_snapshot' ? 'Last saved setups' : 'Valid setups'} note={scanDataMode === 'offline_snapshot' ? 'FINALIZED AT SNAPSHOT TIME' : 'BACKEND FINALIZED'} right={<Badge color={validSignals.length ? 'emerald' : 'gray'}>{validSignals.length} {scanDataMode === 'offline_snapshot' ? 'saved' : 'actionable'}</Badge>} className="col-span-12">
          <div className="p-4">{validSignals.length ? <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-3">{validSignals.map(row => <button key={`${row.pair}-${row.timeframe}-valid`} onClick={() => openSetupView(row)} className="text-left rounded-lg border border-emerald-400/20 bg-emerald-400/5 p-4 hover:border-emerald-400/40"><div className="flex items-center justify-between gap-2"><span className="font-medium">{row.label}</span><Badge color={toneFor(row.signal)}>{row.signal}</Badge></div><div className="text-xs text-[var(--muted)] mt-1">{tfLabel(row.timeframe)} entry · {tfLabel((row.final_decision as any)?.timeframes?.bias ?? biasTf)} bias · {String((row.final_decision as any)?.setup_grade ?? 'actionable')}</div><div className="grid grid-cols-3 gap-2 mt-3 text-xs"><div><div className={label}>Entry</div><div className="text-blue-400 mt-1">{fmtPrice(row.entry)}</div></div><div><div className={label}>SL</div><div className="text-rose-400 mt-1">{fmtPrice(row.stop_loss)}</div></div><div><div className={label}>TP2</div><div className="text-emerald-400 mt-1">{fmtPrice(row.take_profit)}</div></div></div><p className="text-xs text-[var(--muted)] mt-3">{(row.final_decision as any)?.summary ?? 'Backend-finalized actionable setup.'}</p></button>)}</div> : <div className="rounded-md border border-[var(--line)] bg-[var(--bg)] p-4 text-sm text-[var(--muted)]">No backend-finalized actionable setup right now. This is expected when gates fail. The agent checked every scanned entry timeframe. No candidate passed all required decision and risk gates.</div>}</div>
        </Panel>

        <Panel title="All markets" note={`${signalRows.length} PAIR / TIMEFRAME SCANS`} className="col-span-12"><div className="overflow-x-auto px-4"><table className="w-full text-left whitespace-nowrap"><thead className="text-xs text-[var(--muted)]"><tr>{['Pair', 'Entry TF', 'Signal', 'Bias', 'Score', 'ADX', 'Price', 'Entry / Stop / TP2', 'Smart'].map((head, index) => <th key={head} className={`py-3 font-normal ${index === 3 || index === 4 || index === 5 ? 'hidden md:table-cell' : ''} ${index === 8 ? 'hidden lg:table-cell' : ''}`}>{head}</th>)}</tr></thead><tbody>{rankedSignals.map((row, i) => <tr key={`${row.pair}-${row.timeframe}`} onClick={() => openSetupView({ ...row, bias_timeframe: row.final_decision?.timeframes?.bias ?? row.bias_timeframe })} className={`border-t border-[var(--line)] cursor-pointer hover:bg-[var(--hover)] ${row.pair === pair ? 'bg-emerald-400/5' : ''}`}><td className="py-3"><div className="font-medium">{row.label}</div><div className="text-xs text-[var(--muted)] mt-1">{row.pair.replace(/_/g, '/')}</div></td><td><div>{tfLabel(row.timeframe)}</div><div className="mt-1 text-[10px] text-[var(--muted)]">{row.reference_ts ? fmtTime(row.reference_ts) : 'time unavailable'}</div></td><td><Badge color={toneFor(row.signal)}>{row.signal}</Badge></td><td className={`hidden md:table-cell ${String(row.bias).includes('BEAR') ? 'text-rose-400' : String(row.bias).includes('BULL') ? 'text-emerald-400' : 'text-[var(--muted)]'}`}>{row.bias}</td><td className="hidden md:table-cell">{Number(row.score).toFixed(1)}</td><td className="hidden md:table-cell">{Number(row.adx).toFixed(1)}</td><td><div>{fmtPrice(row.price)}</div><div className={`text-xs mt-1 ${Number(row.changePct ?? 0) >= 0 ? 'text-emerald-400' : 'text-rose-400'}`}>{row.changePct !== undefined ? `${Number(row.changePct) >= 0 ? '+' : ''}${Number(row.changePct).toFixed(2)}%` : '—'}</div></td><td className="min-w-[128px] text-xs whitespace-normal"><ScanPlanCell row={row} /></td><td className="hidden lg:table-cell"><div className="flex items-center gap-2"><span className="text-violet-300">#{i + 1} · {row.smartScore}</span><Badge color={row.verdict === 'READY' ? 'emerald' : row.verdict === 'SIGNAL' ? 'rose' : row.verdict === 'WATCH' ? 'violet' : 'amber'}>{row.verdict}</Badge></div></td></tr>)}</tbody></table>{!rankedSignals.length && <p className="py-6 text-sm text-[var(--muted)]">Waiting for agent scan across pairs and entry timeframes.</p>}</div><p className="border-t border-[var(--line)] px-4 py-3 text-xs text-[var(--muted)]">The agent scans all configured entry timeframes. Only backend-finalized BUY / SELL rows count as valid setups; HOLD rows are excluded from valid setups.</p></Panel>
      </>}
      {(page === 'Overview' || page === 'Signals') && <>
        <Panel title="Entry plan" note={hasPlan ? 'COMPLETED CANDLE · POI CONFIRMATION REQUIRED' : hasReferencePlan ? 'WATCH LEVELS · NOT ACTIONABLE · AWAITING POI' : 'COMPLETED CANDLE · POI CONFIRMATION REQUIRED'} className="col-span-12 overflow-hidden transition-all duration-300 hover:border-blue-400/25 hover:shadow-[0_12px_45px_-28px_#60a5fa80] lg:col-span-7"><div className="chart-enter space-y-4 p-4"><div className="flex justify-between items-center gap-2"><Badge color={hasPlan ? (displayDirection === 'SELL' ? 'rose' : 'emerald') : hasReferencePlan ? 'amber' : 'gray'}>{hasPlan ? `${displayDirection} confirmed` : hasReferencePlan ? `${displayDirection} watch` : 'No confirmed entry'}</Badge><Badge color={hasPlan ? 'blue' : hasReferencePlan ? 'amber' : 'blue'}>{hasPlan ? `${detail?.entry_poi?.timeframe ?? 'HTF'} ${detail?.entry_poi?.kind ?? 'POI'} rejection close` : hasReferencePlan ? 'Awaiting POI confirmation' : 'Waiting for POI tap + rejection'}</Badge></div><div className="text-xs text-[var(--muted)] mt-2">{hasPlan ? `${directionLine} · Entry is the completed candle close after the higher-timeframe zone rejection. Broker fill may differ by spread/slippage.` : hasReferencePlan ? `${directionLine} · Current levels come from completed-candle structure and are watch-only until a completed entry candle taps and rejects an aligned higher-timeframe FVG/order block.` : 'A completed entry candle must tap and reject an aligned higher-timeframe FVG or order block before entry, stop, and target levels are published.'}</div><div className="grid grid-cols-3 gap-2 my-5">{[['Entry', shownPrice(referenceEntry), hasPlan ? 'text-blue-400' : hasReferencePlan ? 'text-amber-300' : 'text-blue-400'], ['Stop loss · structural invalidation', shownPrice(referenceStop), hasPlan ? 'text-rose-400' : hasReferencePlan ? 'text-amber-300' : 'text-rose-400'], ['Target · TP2', shownPrice(referenceTp2), hasPlan ? 'text-emerald-400' : hasReferencePlan ? 'text-amber-300' : 'text-emerald-400']].map(([k, v, color]) => <div key={k}><div className={label}>{k}</div><div className={`text-lg lg:text-xl mt-2 font-semibold ${color}`}>{v}</div></div>)}</div><SetupPath direction={displayDirection} targets={sequentialDisplayLadder} reference={hasReferencePlan} /><div className="rounded-md border border-amber-400/15 bg-gradient-to-r from-amber-400/[.08] via-amber-400/[.025] to-transparent px-3 py-3 text-xs leading-relaxed text-amber-200">Final decision {signal} · {hasPlan ? 'confirmed POI plan · TP2 exact 2R' : hasReferencePlan ? 'watch levels · not actionable until POI confirmation' : 'no confirmed POI-triggered plan'} · dashboard/API do not place orders; only `--mode live_demo` can submit OANDA practice orders.</div><div className="overflow-x-auto"><table className="w-full text-sm text-left whitespace-nowrap"><thead className="text-xs text-[var(--muted)]"><tr>{['Target', 'Price', 'R / allocation', 'Move', 'Alert'].map(t => <th key={t} className="py-2 font-normal">{t}</th>)}</tr></thead><tbody>{sequentialDisplayLadder.map((tp, i) => <tr key={`${tp.label}-${i}`} className={`border-t border-[var(--line)] ${i === 1 ? (hasPlan ? 'bg-emerald-400/5' : 'bg-amber-400/5') : ''}`} title={`${tp.instruction || tp.basis || 'Backend ladder'} · basis: exact native risk`}><td className={displayDirection === 'SELL' ? 'text-rose-400' : 'text-emerald-400'}>{tp.label} {i === 1 && <span className="text-xs">PRIMARY</span>}{hasReferencePlan && i === 1 && <span className="ml-1 text-[10px] uppercase text-amber-300">watch</span>}</td><td>{fmtPrice(tp.price)}</td><td className="text-[var(--muted)]">{Number(tp.ratio).toFixed(1).replace(/\.0$/, '')}R / {Math.round(Number(tp.allocation) * 100)}%</td><td className="text-[var(--muted)]">{tp.move_price !== undefined ? `${displayDirection === 'SELL' ? '−' : '+'}${fmtPrice(tp.move_price)}` : 'exact R math'}</td><td><button aria-label={`Toggle ${tp.label} practice alert`} aria-pressed={alerts.includes(i)} onClick={() => setAlerts(prev => prev.includes(i) ? prev.filter(n => n !== i) : [...prev, i])} className={`${button} !px-2 ${alerts.includes(i) ? 'text-emerald-400' : 'text-[var(--muted)]'}`}><Icon name="bell" /></button></td></tr>)}{!sequentialDisplayLadder.length && <tr><td colSpan={5} className="py-5 text-center text-[var(--muted)]">Waiting for confirmed POI plan…</td></tr>}</tbody></table></div><p className="text-xs text-[var(--muted)] mt-3">{planBasis}</p></div></Panel>
        <Panel title="Agent intelligence" note={`AGENT · ${analysis?.style?.toUpperCase() ?? 'AUTO'}`} className="col-span-12 overflow-hidden transition-all duration-300 hover:border-violet-400/25 hover:shadow-[0_12px_45px_-28px_#a78bfa80] lg:col-span-5"><div className="chart-enter space-y-4 p-4"><div className="flex justify-between items-center"><div><Badge color="violet"><Icon name="brain" />Backend model</Badge><div className={`text-2xl text-${toneFor(signal)}-300 font-semibold mt-3`}>{signal} <span className="text-xs font-normal text-[var(--muted)] ml-2">{decision?.actionable ? 'Ready' : 'No qualified setup'}</span></div></div><Ring value={Number(scoreValue ?? 0)} label="weighted" /></div><div className="mt-4 text-sm space-y-3">{(decision?.checks ?? gates).slice(0, 3).map((check, i) => <div className="flex gap-2" key={`${check.label}-${i}`}><span className={check.applicable === false ? 'text-[var(--muted)]' : check.passed ? 'text-emerald-400' : 'text-amber-300'}>{check.applicable === false ? '—' : check.passed ? '✓' : '○'}</span><span className="text-[var(--muted)]">{check.detail || check.label}{check.applicable === false ? ' · no directional proposal' : ''}</span></div>)}</div><div className="border-t border-[var(--line)] mt-5 pt-4"><div className={`${label} mb-3`}>ML probability distribution</div><div className="h-2.5 flex overflow-hidden rounded-full bg-[var(--line)]"><div className="chart-grow bg-emerald-400" style={{ width: `${hasMarketData ? `${Math.round(Number(probabilities.BUY ?? 0) * 100)}%` : '—'}` }} /><div className="chart-grow bg-amber-400" style={{ width: `${hasMarketData ? `${Math.round(Number(probabilities.HOLD ?? 0) * 100)}%` : '—'}`, animationDelay: '100ms' }} /><div className="chart-grow bg-rose-400" style={{ width: `${hasMarketData ? `${Math.round(Number(probabilities.SELL ?? 0) * 100)}%` : '—'}`, animationDelay: '200ms' }} /></div><div className="flex justify-between text-xs mt-2"><span className="text-emerald-400">BUY {hasMarketData ? `${Math.round(Number(probabilities.BUY ?? 0) * 100)}%` : '—'}</span><span className="text-amber-300">HOLD {hasMarketData ? `${Math.round(Number(probabilities.HOLD ?? 0) * 100)}%` : '—'}</span><span className="text-rose-400">SELL {hasMarketData ? `${Math.round(Number(probabilities.SELL ?? 0) * 100)}%` : '—'}</span></div><p className="text-xs text-[var(--muted)] mt-4">Probabilities are intelligence, not commands.</p></div></div></Panel>
        <Panel title="Smart move feed" note={validSignals.length ? 'BACKEND FINALIZED' : 'CLOSEST WATCHES · NOT ACTIONABLE'} className="col-span-12">
          <div className="border-b border-[var(--line)] px-4 py-3 text-xs text-[var(--muted)]">Ranked from this completed-candle scan. Mini bars compare technical score, ADX (capped at 100), and the dashboard confluence score; watch rows remain HOLD context.</div>
          <div className="grid gap-3 p-4 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-5">{smartMoveRows.map((row, i) => {
            const measures = [
              ['Tech', Number(row.technical ?? 0), 'bg-emerald-400'],
              ['ADX', Number(row.adx ?? 0), 'bg-blue-400'],
              ['Smart', Number(row.smartScore ?? 0), 'bg-violet-400'],
            ] as const;
            return <button key={`${row.pair}-${row.timeframe}-move`} onClick={() => openSetupView(row)} className={`min-w-0 rounded-md border p-4 text-left transition-colors hover:bg-[var(--hover)] ${i === 0 ? 'border-violet-400/35 bg-violet-400/[.035]' : row.pair === pair ? 'border-emerald-400/30' : 'border-[var(--line)]'}`}>
              <div className="flex items-center justify-between gap-2"><span className="text-xs text-violet-300">{i === 0 ? 'BEST RANKED · ' : ''}{String(i + 1).padStart(2, '0')} / {row.verdict}</span><Badge color={toneFor(row.signal)}>{row.signal}</Badge></div>
              <div className="mt-3 text-sm font-medium">{row.label} <span className="text-xs font-normal text-[var(--muted)]">{tfLabel(row.timeframe)}</span></div>
              <p className="mt-2 min-h-10 text-xs leading-relaxed text-[var(--muted)]">{row.final_decision?.actionable ? (row.final_decision.setup_grade_detail ?? row.reasons[0]) : row.final_decision?.failed_gates?.length ? `Waiting on: ${row.final_decision.failed_gates.join(' · ')}` : row.final_decision?.hold_reason ?? row.reasons[0] ?? 'No finalized directional setup; this row is watch context only.'}</p>
              <div className="mt-3 space-y-2">{measures.map(([name, value, color]) => <div key={name} className="grid grid-cols-[42px_minmax(0,1fr)_30px] items-center gap-2 text-[10px]"><span className="text-[var(--muted)]">{name}</span><div className="h-1.5 overflow-hidden rounded bg-[var(--line)]"><div className={`h-full rounded ${color}`} style={{ width: `${clamp(value, 0, 100)}%` }} /></div><span className="text-right tabular-nums">{Math.round(value)}</span></div>)}</div>
            </button>;
          })}{!smartMoveRows.length && <p className="text-sm text-[var(--muted)]">Waiting for backend market scan…</p>}</div>
          {!validSignals.length && Boolean(smartMoveRows.length) && <p className="mx-4 mb-4 rounded border border-amber-400/15 bg-amber-400/5 px-3 py-2 text-xs text-[var(--muted)]">No row passed the backend actionability gates. These are the closest ranked candidates, shown as HOLD context only.</p>}
        </Panel>

      </>}
      {page === 'Signals' && <SignalReviewPanel review={signalReview} compact onReplay={replaySignal} />}
      {page === 'Liquidity Map' && <>
        <Panel title="Liquidity snapshot" note={loading ? 'ANALYZING COMPLETED CANDLES' : analysisError ? 'ANALYSIS UNAVAILABLE' : 'BACKEND ZONES'} className="col-span-12"><div className="grid gap-3 p-4 sm:grid-cols-3">{[
          ['Nearest POI', nearestPoi ? fmtPrice(nearestPoi.price) : '—', nearestPoi ? `${nearestPoi.kind.replace(/_/g, ' ')} · ${Number(nearestPoi.distance_atr).toFixed(2)} ATR` : loading ? 'Analyzing completed candles…' : analysisError ? 'Backend analysis unavailable' : 'No completed zone', poiTone(nearestPoi?.kind ?? '')],
          ['Bias anchor', biasAnchor ? fmtPrice(biasAnchor.price) : '—', biasAnchor ? `${tfLabel(biasAnchor.timeframe)} map · ${Number(biasAnchor.distance_atr).toFixed(2)} ATR` : loading ? 'Analyzing higher-timeframe zones…' : analysisError ? 'Backend analysis unavailable' : 'No higher-timeframe zone', 'violet'],
          ['Entry trigger', entryTrigger ? fmtPrice(entryTrigger.price) : '—', entryTrigger ? `${entryTrigger.kind.replace(/_/g, ' ')} · ${Number(entryTrigger.distance_atr).toFixed(2)} ATR` : loading ? 'Analyzing entry triggers…' : analysisError ? 'Backend analysis unavailable' : 'Awaiting entry zone', 'emerald'],
        ].map(([title, value, hint, tone]) => <div key={String(title)} className="min-w-0 rounded-lg border border-[var(--line)] bg-[var(--bg)] p-4"><div className={label}>{title}</div><div className={`mt-2 text-2xl font-semibold tracking-tight ${toneText(String(tone))}`}>{value}</div><p className="text-xs text-[var(--muted)] mt-2 truncate">{hint}</p></div>)}</div></Panel>
        <Panel title="Liquidity map" note={`${visiblePois.length} ZONES · ${tfLabel(biasTf)} → ${tfLabel(tf)}`} right={<div className="flex items-center gap-1"><span className="hidden sm:inline text-xs text-[var(--muted)]">{loading ? 'Analyzing…' : analysisError ? 'Analysis failed' : `${visiblePois.length} backend zones`}</span>{(analysisError || !analysis) && !loading && <button onClick={() => void loadAnalysis(pair, tf, biasTf)} aria-label="Retry backend analysis" className={`${button} !px-2 text-xs text-emerald-400`}><Icon name="refresh" /><span className="hidden sm:inline">Retry</span></button>}{(['all', 'bias', 'market', 'entry'] as const).map(role => <button key={role} onClick={() => { setPoiRole(role); setSelectedPoi(null); }} aria-pressed={poiRole === role} className={`${button} !px-2 text-xs ${poiRole === role ? 'text-emerald-400 bg-emerald-400/10' : 'text-[var(--muted)]'}`}>{role === 'all' ? 'All' : role.toUpperCase()}</button>)}</div>} className="col-span-12">
          <div className="p-4"><div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_320px]">
            <div className="min-w-0">
              {hasBackend && visiblePois.length ? <svg viewBox="0 0 1120 320" preserveAspectRatio="none" className="h-[300px] w-full md:h-[340px]" role="img" aria-label={`${pairLabel} backend liquidity zones on completed candles`}>
                <defs><linearGradient id="liq-zone" x1="0" x2="1"><stop stopColor="#8b5cf6" stopOpacity=".02" /><stop offset="1" stopColor="#8b5cf6" stopOpacity=".12" /></linearGradient></defs>
                {[0, 1, 2, 3, 4].map(i => { const y = 30 + i * 65, price = mapBounds.max - (mapBounds.max - mapBounds.min) * (i / 4); return <g key={i}><line x1="20" y1={y} x2="1100" y2={y} stroke="var(--line)" strokeDasharray="2 5" /><text x="1105" y={y + 4} fill="var(--muted)" fontSize="11">{fmtPrice(price)}</text></g>; })}
                {visiblePois.map((p, i) => { const y = hasZone(p) ? Math.min(mapY(Number(p.zone_high)), mapY(Number(p.zone_low))) : mapY(p.price) - 1, height = hasZone(p) ? Math.max(7, Math.abs(mapY(Number(p.zone_high)) - mapY(Number(p.zone_low)))) : 2, active = selectedPoiData?.kind === p.kind && selectedPoiData?.price === p.price; return <rect key={`zone-${p.kind}-${i}`} x="112" y={y} width="980" height={height} rx="3" fill="url(#liq-zone)" stroke={overlayPoiColor(p.kind)} strokeOpacity={active ? .9 : .28} strokeWidth={active ? 2 : 1} className="cursor-pointer" onClick={() => setSelectedPoi(i)} />; })}
                {mapCandles.map((c, i) => { const x = 20 + i * mapStep, green = c.close >= c.open; return <g key={`${c.timestamp_utc}-${i}`}><line x1={x} y1={mapY(c.high)} x2={x} y2={mapY(c.low)} stroke={green ? '#38cca1' : '#e4687b'} strokeOpacity=".45" /><rect x={x - Math.max(1.5, mapStep * .25)} y={Math.min(mapY(c.open), mapY(c.close))} width={Math.max(2.5, mapStep * .5)} height={Math.max(2, Math.abs(mapY(c.close) - mapY(c.open)))} rx=".6" fill={green ? '#38cca1' : '#e4687b'} fillOpacity=".75" /></g>; })}
                {visiblePois.map((p, i) => { const y = clamp((hasZone(p) ? Math.min(mapY(Number(p.zone_high)), mapY(Number(p.zone_low))) : mapY(p.price)) + 13, 14, 306), active = selectedPoiData?.kind === p.kind && selectedPoiData?.price === p.price; return <g key={`label-${p.kind}-${i}`} onClick={() => setSelectedPoi(i)} className="cursor-pointer"><text x="20" y={y} fill="var(--muted)" fontSize="10">{tfLabel(p.timeframe)} {p.role ?? 'entry'}</text><text x="930" y={y} fill={overlayPoiColor(p.kind)} fontSize="11" fontWeight={active ? 700 : 400}>{p.kind.replace(/_/g, ' ')} · {fmtPrice(p.price)}</text></g>; })}
                <line x1="20" y1={mapY(lastClose)} x2="1100" y2={mapY(lastClose)} stroke="#60a5fa" strokeOpacity=".75" strokeDasharray="6 4" /><rect x="1015" y={mapY(lastClose) - 10} width="85" height="20" rx="3" fill="var(--panel)" /><text x="1022" y={mapY(lastClose) + 4} fill="#60a5fa" fontSize="11">LAST {fmtPrice(lastClose)}</text>
                {hasPlan && [{ label: 'ENTRY', price: referenceEntry, color: '#60a5fa' }, { label: 'STOP', price: referenceStop, color: '#fb7185' }, { label: 'TP2', price: referenceTp2, color: '#34d399' }].filter(level => level.price !== null).map(level => <line key={level.label} x1="112" y1={mapY(Number(level.price))} x2="1100" y2={mapY(Number(level.price))} stroke={level.color} strokeOpacity=".35" strokeDasharray="3 6" />)}
              </svg> : <div className="flex h-[300px] flex-col items-center justify-center gap-3 rounded border border-dashed border-[var(--line)] px-4 text-center text-sm text-[var(--muted)]"><span>{loading ? 'Loading completed candles…' : analysisError ? `Analysis unavailable · ${analysisError}` : poiDetailsAvailable ? 'No POIs found for this pair/timeframe in the saved snapshot.' : 'POI details unavailable in scheduled snapshot mode. Wait for a snapshot that includes analysis details.'}</span>{(analysisError || (!analysis && !poiDetailsAvailable)) && !loading && <button onClick={() => { void loadAnalysis(pair, tf, biasTf); void loadCandles(pair, tf); }} className={`${button} border border-[var(--line)] text-emerald-400`}>Retry</button>}</div>}
              <div className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-xs text-[var(--muted)]"><span className="text-violet-300">Bias map</span><span className="text-blue-300">Market structure</span><span className="text-emerald-400">Entry trigger</span><span>Blue dashed line · last completed close</span></div>
            </div>
            <aside className="min-w-0 rounded-lg border border-[var(--line)] bg-[var(--bg)] p-4">
              <div className="flex items-center justify-between gap-2"><div className={label}>Selected zone</div><Badge color={roleTone(selectedPoiData?.role)}>{selectedPoiData?.role ?? 'entry'}</Badge></div>
              {selectedPoiData ? <>
                <div className={`mt-3 text-xl font-semibold tracking-tight ${toneText(poiTone(selectedPoiData.kind))}`}>{selectedPoiData.kind.replace(/_/g, ' ')}</div>
                <div className="mt-1 text-3xl font-semibold">{fmtPrice(selectedPoiData.price)}</div>
                <div className="grid grid-cols-2 gap-3 border-y border-[var(--line)] py-4 mt-4 text-sm"><div><div className={label}>{hasZone(selectedPoiData) ? 'Zone low' : 'Reference level'}</div><div className="text-blue-400 mt-1">{hasZone(selectedPoiData) ? fmtPrice(selectedPoiData.zone_low) : fmtPrice(selectedPoiData.price)}</div></div><div><div className={label}>{hasZone(selectedPoiData) ? 'Zone high' : 'Level type'}</div><div className="text-emerald-400 mt-1">{hasZone(selectedPoiData) ? fmtPrice(selectedPoiData.zone_high) : selectedPoiData.kind.replace(/_/g, ' ')}</div></div><div><div className={label}>Distance</div><div className="mt-1">{Number(selectedPoiData.distance_atr).toFixed(2)} ATR</div></div><div><div className={label}>Timeframe</div><div className="mt-1">{tfLabel(selectedPoiData.timeframe)}</div></div></div>
                <div className="mt-4"><div className="flex justify-between text-xs text-[var(--muted)]"><span>Zone strength</span><span>{Math.round(selectedPoiData.strength)} / 100</span></div><div className="h-1 bg-[var(--line)] rounded mt-2"><div className={`h-full rounded ${poiTone(selectedPoiData.kind) === 'rose' ? 'bg-rose-400' : 'bg-emerald-400'}`} style={{ width: `${clamp(selectedPoiData.strength, 0, 100)}%` }} /></div></div>
                <p className="text-xs text-[var(--muted)] mt-4 leading-relaxed">{selectedPoiData.guideline ?? 'Backend zone derived from completed candles.'}</p>
                <button onClick={() => focusPoiOnChart(selectedPoiData)} className={`${button} mt-4 w-full border border-[var(--line)] text-violet-300`}>View on completed-candle chart ↗</button>
              </> : <p className="text-sm text-[var(--muted)] mt-4 leading-relaxed">Select a zone on the map or in the table to inspect its backend role, range, ATR distance and guideline.</p>}
            </aside>
          </div></div>
        </Panel>
        <Panel title="Nearest points of interest" note="HIGHER TF → ENTRY TF" right={<Badge color={roleTone(poiRole === 'all' ? 'entry' : poiRole)}>{visiblePois.length} zones</Badge>} className="col-span-12">
          {poiTable(visiblePois, true)}
          <p className="p-4 text-xs text-[var(--muted)] border-t border-[var(--line)]">Showing {poiRole === 'all' ? 'all roles' : `${poiRole} role`} · unmitigated, in-range backend zones only · bias &gt; market &gt; entry.</p>
        </Panel>
      </>}
      {page === 'Overview' && <Panel title="Nearest points of interest" note="HIGHER TF → ENTRY TF" className="col-span-12 lg:col-span-8"><div className="overflow-x-auto px-3 sm:px-4"><table className="w-full text-left whitespace-nowrap"><thead className="text-xs text-[var(--muted)]"><tr>{['Kind / price', 'TF / role', 'ATR distance', 'Strength'].map(t => <th className="py-2.5 font-normal" key={t}>{t}</th>)}</tr></thead><tbody>{pois.map((p, i) => { const tone = p.kind.includes('BEAR') ? 'from-rose-400 to-orange-300' : p.kind.includes('BULL') ? 'from-emerald-400 to-teal-300' : 'from-sky-400 to-cyan-300'; return <tr key={`${p.kind}-${i}`} title={`${p.zone_low !== undefined && p.zone_high !== undefined ? `Zone: ${fmtPrice(p.zone_low)}–${fmtPrice(p.zone_high)} · ` : ''}${p.guideline ?? 'Role-ranked backend POI'}`} className="border-t border-[var(--line)] transition-colors hover:bg-[var(--hover)]"><td className="py-2.5"><div className={`text-sm font-semibold ${p.kind.includes('BEAR') ? 'text-rose-400' : p.kind.includes('BULL') ? 'text-emerald-400' : 'text-sky-300'}`}>{p.kind.replace(/_/g, ' ')} <span className="ml-1.5 font-medium text-[var(--text)]">{fmtPrice(p.price)}</span></div><div className="mt-0.5 text-[10px] text-[var(--muted)]">{p.role ?? 'guide'} · backend zone</div></td><td><Badge color="gray">{p.timeframe ?? '—'}</Badge><span className="ml-1.5 text-xs text-[var(--muted)]">{p.role ?? 'entry'}</span></td><td className="text-sm font-medium tabular-nums">{Number(p.distance_atr).toFixed(2)} <span className="text-xs text-[var(--muted)]">ATR</span></td><td><div className="flex items-center gap-2"><div className="h-2.5 w-16 overflow-hidden rounded-full border border-[var(--line)] bg-[var(--bg)] p-[1px]" role="progressbar" aria-label={`${p.kind} strength`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={clamp(p.strength, 0, 100)}><div className={`chart-grow h-full rounded-full bg-gradient-to-r ${tone}`} style={{ width: `${clamp(p.strength, 0, 100)}%`, animationDelay: `${i * 65}ms` }} /></div><span className="min-w-6 text-right text-xs font-bold tabular-nums">{Math.round(p.strength)}</span></div></td></tr>; })}</tbody></table>          {!pois.length && <p className="py-6 text-sm text-[var(--muted)]">{poiDetailsAvailable ? 'No POIs found for this pair/timeframe in the saved snapshot.' : 'POI details unavailable in scheduled snapshot mode.'}</p>}</div><p className="border-t border-[var(--line)] p-3 text-xs text-[var(--muted)]">Unmitigated, in-range backend zones only · bias &gt; market &gt; entry.</p></Panel>}
      {page === 'Intelligence' && <>
        <Panel title="Decision trace" note={decision?.setup_grade ?? 'AWAITING BACKEND'} right={<Badge color={decision?.actionable ? 'emerald' : 'amber'}>{decision?.actionable ? 'Ready' : decision?.proposed_signal && decision.proposed_signal !== 'HOLD' ? `Blocked ${decision.proposed_signal}` : 'WAIT · no entry'}</Badge>} className="col-span-12"><div className="grid gap-4 p-4 lg:grid-cols-[minmax(0,1fr)_260px]"><div className="min-w-0"><div className="flex flex-wrap items-center gap-3"><span className={`text-4xl font-semibold tracking-tight ${toneText(toneFor(signal))}`}>{signal}</span><Badge color={toneFor(signal)}>{decision?.verdict ?? (analysis ? 'Backend verdict unavailable' : 'Waiting for backend')}</Badge></div><p className="mt-3 text-sm leading-relaxed text-[var(--muted)]">{decision?.summary ?? (loading ? 'Analyzing completed candles…' : analysisError ? `Backend analysis unavailable · ${analysisError}` : 'Backend decision summary unavailable.')}</p>{decision?.hold_reason && <p className={`mt-2 text-xs leading-relaxed ${decision.proposed_signal === 'HOLD' ? 'text-[var(--muted)]' : 'text-amber-300'}`}>{decision.hold_reason}</p>}<div className="mt-4 flex flex-wrap gap-x-5 gap-y-2 border-t border-[var(--line)] pt-3 text-xs"><span className="text-[var(--muted)]">ENTRY <b className="text-[var(--text)] ml-1">{tfLabel(decision?.timeframes?.entry ?? tf)}</b></span><span className="text-[var(--muted)]">MARKET <b className="text-[var(--text)] ml-1">{tfLabel(decision?.timeframes?.market ?? analysis?.analysis_timeframe ?? 'H1')}</b></span><span className="text-[var(--muted)]">BIAS <b className="text-[var(--text)] ml-1">{tfLabel(decision?.timeframes?.bias ?? biasTf)}</b></span><span className="text-[var(--muted)]">STYLE <b className="text-violet-300 ml-1">{(analysis?.style ?? 'agent').toUpperCase()}</b></span><span className="text-[var(--muted)]">PHASE <b className="text-[var(--text)] ml-1">{analysis?.phase ?? '—'}</b></span></div></div><div className="rounded-lg border border-[var(--line)] bg-[var(--bg)] p-4"><div className={label}>Required gates</div><div className="mt-2 text-3xl font-semibold">{requiredPassed}<span className="text-lg text-[var(--muted)]"> / {allRequiredGates.length || 0}</span></div><div className="mt-2 h-1.5 rounded bg-[var(--line)]"><div className="h-full rounded bg-emerald-400 transition-all duration-500" style={{ width: `${allRequiredGates.length ? requiredPassed / allRequiredGates.length * 100 : 0}%` }} /></div><div className="mt-4 flex justify-between text-xs"><span className="text-[var(--muted)]">Setup grade</span><span className="text-violet-300">{decision?.setup_grade ?? '—'}</span></div><div className="mt-2 flex justify-between text-xs"><span className="text-[var(--muted)]">Failed gates</span><span className={decision?.failed_gates?.length ? 'text-amber-300' : 'text-emerald-400'}>{decision?.failed_gates?.length ?? 0}</span></div><div className="mt-2 flex justify-between text-xs"><span className="text-[var(--muted)]">Bias factors</span><span className="text-emerald-400">{decision?.quality_factors ?? 0} / {decision?.required_factors ?? 0}</span></div></div></div></Panel>
        <Panel title="Engine breakdown" note="NORMALIZED CONTRIBUTIONS" className="col-span-12 lg:col-span-6"><div className="p-4"><div className="flex items-center justify-between gap-3"><div><div className={label}>Weighted score</div><div className="mt-2 text-3xl font-semibold text-violet-300">{scoreValue !== null && Number.isFinite(Number(scoreValue)) ? Number(scoreValue).toFixed(1) : '—'}<span className="ml-1 text-xs text-[var(--muted)]">/ 100</span></div></div><Ring value={Number(scoreValue ?? 0)} label="final" /></div><div className="mt-5 space-y-4">{engineRows.map(row => { const neutral = Math.abs(row.value - 50) <= 1, contribution = neutral ? 0 : row.value * row.weight / activeEngineWeight; return <div key={row.name}><div className="flex flex-wrap items-center justify-between gap-2"><span className="text-sm">{row.name} <span className="text-xs text-[var(--muted)]">{Math.round(row.weight * 100)}% weight</span>{neutral && <Badge color="gray">neutral · excluded</Badge>}</span><span className={row.tone}>{row.value !== null && Number.isFinite(Number(row.value)) ? Number(row.value).toFixed(0) : '—'} <span className="text-xs text-[var(--muted)]">/ 100</span></span></div><div className="mt-2 h-1.5 overflow-hidden rounded bg-[var(--line)]"><div className={`h-full rounded transition-all duration-500 ${row.bar}`} style={{ width: `${clamp(Number(row.value ?? 0), 0, 100)}%` }} /></div><div className="mt-1 flex justify-between text-xs text-[var(--muted)]"><span>{neutral ? 'guide only · excluded from score' : `contributes ≈${contribution.toFixed(1)} pts`}</span><span>{neutral ? 'no directional signal' : `${Math.round(row.weight / activeEngineWeight * 100)}% active weight`}</span></div></div>; })}</div><p className="mt-5 text-xs leading-relaxed text-[var(--muted)]">Neutral macro and sentiment feeds are guides, not required gates. Contributions are normalized across active feeds to match the backend weighted score.</p></div></Panel>
        <Panel title="Model probability" note="INTELLIGENCE · NOT COMMANDS" className="col-span-12 lg:col-span-6"><div className="p-4"><div className={label}>ML distribution</div><div className="mt-3 flex h-3 overflow-hidden rounded bg-[var(--line)]"><div className="bg-emerald-400" style={{ width: `${clamp(Number(probabilities.BUY ?? 0) * 100, 0, 100)}%` }} /><div className="bg-amber-400" style={{ width: `${clamp(Number(probabilities.HOLD ?? 0) * 100, 0, 100)}%` }} /><div className="bg-rose-400" style={{ width: `${clamp(Number(probabilities.SELL ?? 0) * 100, 0, 100)}%` }} /></div><div className="mt-4 grid grid-cols-3 gap-2">{[['BUY', 'BUY', 'text-emerald-400', 'border-emerald-400/20'], ['HOLD', 'HOLD', 'text-amber-300', 'border-amber-400/20'], ['SELL', 'SELL', 'text-rose-400', 'border-rose-400/20']].map(([labelText, key, color, border]) => <div key={labelText} className={`rounded-md border ${border} bg-[var(--bg)] p-3`}><div className="text-xs text-[var(--muted)]">{labelText}</div><div className={`mt-1 text-2xl font-semibold ${color}`}>{hasBackend ? `${Math.round(Number(probabilities[key] ?? 0) * 100)}%` : '—'}</div></div>)}</div><div className="mt-4 border-t border-[var(--line)] pt-3 text-xs leading-relaxed text-[var(--muted)]">Executable direction requires ≥ 60% matching ML probability plus all required confluence gates. HOLD can never be promoted by probability alone.</div></div></Panel>
        <Panel title="Confluence profile" note="DIRECTIONAL EVIDENCE MIX" className="col-span-12 lg:col-span-4"><div className="chart-enter flex flex-col items-center gap-5 p-4"><div className="relative h-40 w-40 rounded-full transition-transform duration-500 hover:scale-105" style={{ background: "conic-gradient(#34d399 0 " + evidenceBullPct + "%, #fb7185 " + evidenceBullPct + "% " + (evidenceBullPct + evidenceBearPct) + "%, #8b5cf6 " + (evidenceBullPct + evidenceBearPct) + "% 100%)" }} role="img" aria-label="Backend evidence direction mix"><div className="absolute inset-4 flex flex-col items-center justify-center rounded-full border border-[var(--line)] bg-[var(--panel)]"><span className="text-3xl font-semibold">{directionalEvidence.length}</span><span className="text-[10px] uppercase tracking-wide text-[var(--muted)]">directional</span><span className="text-[10px] text-[var(--muted)]">of {evidence.length} checks</span></div></div><div className="w-full space-y-3">{[["Bullish", evidenceBull, evidenceBullPct, "bg-emerald-400"], ["Bearish", evidenceBear, evidenceBearPct, "bg-rose-400"], ["Neutral", evidenceNeutral, evidenceNeutralPct, "bg-violet-400"]].map(([name, value, pct, color]) => <div key={String(name)}><div className="mb-1 flex justify-between text-xs"><span className="text-[var(--muted)]">{name}</span><span>{value}</span></div><div className="h-1.5 overflow-hidden rounded bg-[var(--line)]"><div className={`chart-grow h-full rounded ${color}`} style={{ width: `${pct}%` }} /></div></div>)}</div><p className="w-full border-t border-[var(--line)] pt-3 text-xs leading-relaxed text-[var(--muted)]">Evidence direction is context, not a vote count. Backend gates and completed-candle structure determine the final decision.</p></div></Panel>
        <Panel title="Agent next move" note="CONDITIONAL PLAYBOOK" className="col-span-12 lg:col-span-8"><div className="grid gap-3 p-4 sm:grid-cols-3">{[['01', 'Trigger', (() => { const gate = gates.find(g => g.applicable !== false && !g.passed); return gate ? /news|calendar/i.test(gate.label) ? 'News lockout · wait for a clear window.' : gate.detail : `Wait for a completed ${tfLabel(tf)} candle aligned with ${tfLabel(biasTf)} bias.`; })(), 'text-emerald-400', 'WAIT'], ['02', 'Invalidation', referenceStop !== null ? `Close ${displayDirection === 'SELL' ? 'above' : 'below'} ${fmtPrice(referenceStop)}.` : 'Stop unavailable.', 'text-rose-400', 'RISK'], ['03', 'Target', referenceTp2 !== null ? `${fmtPrice(referenceTp2)} · TP2 · 2R` : '2R target unavailable.', 'text-sky-300', 'TP2']].map(([n, title, text, color, tag]) => <div key={n} className="group min-w-0 rounded-xl border border-[var(--line)] bg-[var(--bg)] p-3.5 transition-all duration-300 hover:border-sky-400/25 hover:bg-[var(--hover)]"><div className="flex items-center justify-between gap-2"><span className={`text-[10px] font-bold tracking-[.12em] ${color}`}>{n} / {String(title).toUpperCase()}</span><span className={`rounded-full border border-[var(--line)] px-2 py-0.5 text-[9px] font-semibold tracking-wide text-[var(--muted)]`}>{tag}</span></div><p className="mt-3 min-h-12 text-sm font-medium leading-relaxed text-[var(--text)]">{text}</p></div>)}</div><div className="flex flex-wrap items-center justify-between gap-3 border-t border-[var(--line)] px-4 py-3"><p className="min-w-0 max-w-2xl text-xs leading-relaxed text-[var(--muted)]">{decisionEngine?.selection_reason ?? 'Wait for a completed-candle confirmation.'}</p><button onClick={() => setModal('Agent playbook')} className={`${button} border border-[var(--line)] whitespace-nowrap`}>Playbook ↗</button></div></Panel>
        <Panel title="Confluence gates" note={`${requiredPassed} / ${allRequiredGates.length || 0} REQUIRED`} right={<div className="flex items-center gap-1">{(['required', 'all'] as const).map(view => <button key={view} onClick={() => setGateView(view)} aria-pressed={gateView === view} className={`${button} !px-2 text-xs ${gateView === view ? 'text-emerald-400 bg-emerald-400/10' : 'text-[var(--muted)]'}`}>{view === 'required' ? 'Required' : 'All'}</button>)}</div>} className="col-span-12 lg:col-span-4"><div className="space-y-2 p-4">{shownGates.map((check, i) => { const calendarDetail = /news|calendar/i.test(check.label) && /403|denied|key\/plan|calendar/i.test(check.detail); return <div key={`${check.label}-${i}`} className={`rounded-lg border p-3 transition-colors ${check.applicable === false ? 'border-[var(--line)] bg-[var(--bg)]' : check.passed ? 'border-emerald-400/15 bg-emerald-400/[.03]' : 'border-amber-400/20 bg-amber-400/[.03]'}`}><div className="flex items-center justify-between gap-2"><span className="text-sm font-medium">{check.label}</span><span className={`text-xs whitespace-nowrap ${check.applicable === false ? 'text-[var(--muted)]' : check.passed ? 'text-emerald-400' : 'text-amber-300'}`}>{check.applicable === false ? 'N/A' : check.passed ? 'PASS' : 'WAIT'}</span></div><p className="mt-1 text-xs leading-relaxed text-[var(--muted)]">{calendarDetail ? 'Calendar feed unavailable.' : check.detail || '—'}</p></div>; })}{!shownGates.length && <p className="text-sm text-[var(--muted)]">Waiting for backend gates…</p>}</div><div className="border-t border-[var(--line)] px-4 py-3 text-xs text-[var(--muted)]">Blocking: <span className="text-amber-300">{(decision?.failed_gates ?? []).join(' · ') || 'none'}</span></div></Panel>
        <Panel title="Backend evidence mindmap" note="COMPLETED-CANDLE INPUTS → FINAL DECISION" className="col-span-12 lg:col-span-8"><EvidenceMindmap evidence={evidence} signal={signal} reasons={backendReasons} /></Panel>
        <Panel title="Risk math" note="NATIVE POINTS" className="col-span-12 lg:col-span-6"><div className="p-4 grid grid-cols-2 gap-4 sm:grid-cols-4">{[['Stop distance', hasBackend ? `${fmtPrice(riskPoints)} ${analysis?.risk.display_unit ?? 'pts'}` : '—'], ['Risk : reward', analysis?.risk.risk_reward ? `1 : ${analysis.risk.risk_reward.toFixed(1)}` : '—'], ['Point source', decisionEngine?.point_source ?? decision?.point_source ?? '—'], ['SL band', decisionEngine?.point_band ? `${fmtPrice(decisionEngine.point_band.min)}–${fmtPrice(decisionEngine.point_band.max)}` : '—']].map(([k, v]) => <div key={k}><div className={label}>{k}</div><div className="mt-2 text-lg font-semibold">{v}</div></div>)}</div><div className="border-t border-[var(--line)] px-4 py-3 text-xs text-[var(--muted)]">{decisionEngine?.normalization ?? 'Native instrument points · no cross-pair conversion.'}</div></Panel>
        <Panel title="Bias quality" note={`${tfLabel(biasTf)} MAP`} className="col-span-12 lg:col-span-6"><div className="flex items-center gap-4 p-4"><Ring value={detail?.confidence ?? 0} label="confidence" /><div className="min-w-0"><div className={`text-2xl font-semibold ${(detail?.bias ?? '').includes('BEAR') ? 'text-rose-400' : 'text-emerald-400'}`}>{detail?.bias ?? 'NEUTRAL'}</div><p className="mt-1 text-sm text-[var(--muted)]">{detail?.trend ?? 'Awaiting backend structure'}</p><p className="mt-1 text-xs text-[var(--muted)]">{detail?.liquidity_state ?? 'Liquidity state unavailable'}</p></div></div><div className="border-t border-[var(--line)] px-4 py-3 text-xs text-[var(--muted)]">{decision?.quality_bias ?? '—'} bias · {decision?.quality_factors ?? 0} agreeing factors · minimum {decision?.required_factors ?? 0}</div></Panel>
      </>}
      {page === 'Overview' && <Panel title="Engine breakdown" note="WEIGHTED" className="col-span-12 lg:col-span-4"><div className="p-4 sm:p-5"><div className="mb-5 flex items-center justify-between gap-3 rounded-lg border border-[var(--line)] bg-[var(--bg)] px-3 py-2.5"><div><div className={label}>Combined score</div><div className="mt-0.5 text-xs text-[var(--muted)]">Normalized active engine inputs</div></div><span className="text-xl font-extrabold tabular-nums text-sky-300">{scoreValue !== null && Number.isFinite(Number(scoreValue)) ? Number(scoreValue).toFixed(1) : '—'}<span className="ml-1 text-xs font-semibold text-[var(--muted)]">/ 100</span></span></div><div className="space-y-6">{[['Technical / SMC', Number(weights.technical ?? .4), analysis?.technical ?? 0, 'from-emerald-400 to-teal-300'], ['Fundamental', Number(weights.fundamental ?? .35), analysis?.fundamental ?? 0, 'from-sky-400 to-cyan-300'], ['Sentiment', Number(weights.sentiment ?? .25), analysis?.sentiment ?? 0, 'from-violet-400 to-fuchsia-300']].map(([name, weight, val, color], index) => <div key={String(name)} className="group min-w-0"><div className="mb-2 flex flex-wrap items-end justify-between gap-x-3 gap-y-1"><div className="min-w-0"><span className="text-sm font-semibold">{String(name)}</span><span className="ml-2 text-xs text-[var(--muted)]">{Math.round(Number(weight) * 100)}% weight</span></div><span className="text-lg font-bold tabular-nums">{Number.isFinite(Number(val)) ? Number(val).toFixed(0) : '—'}<span className="ml-1 text-xs font-medium text-[var(--muted)]">/ 100</span></span></div><div className="h-3.5 overflow-hidden rounded-full border border-[var(--line)] bg-[var(--bg)] p-[2px] shadow-inner" role="progressbar" aria-label={`${String(name)} score`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Number.isFinite(Number(val)) ? clamp(Number(val), 0, 100) : 0}><div className={`engine-meter-fill h-full rounded-full bg-gradient-to-r ${String(color)} shadow-[0_0_10px_-2px_currentColor]`} style={{ width: `${Number.isFinite(Number(val)) ? clamp(Number(val), 0, 100) : 0}%`, animationDelay: `${index * 120}ms` }} /></div><div className="mt-1.5 flex justify-between text-[10px] text-[var(--muted)]"><span>0</span><span>{Math.round(Number(weight) * 100)}% contribution weight</span><span>100</span></div></div>)}</div><p className="mt-5 rounded-lg border border-[var(--line)] px-3 py-2.5 text-xs leading-relaxed text-[var(--muted)]">Neutral macro and sentiment feeds are guides, not required gates.</p></div></Panel>}
      {page === 'Overview' && <><Panel title="Agent next move" note="CONDITIONAL PLAYBOOK" className="col-span-12 lg:col-span-8"><div className="grid sm:grid-cols-3 gap-4 p-4">{[['01', 'Trigger', gates.find(g => g.applicable !== false && !g.passed)?.detail ?? `Wait for completed ${tfLabel(tf)} candle aligned with ${tfLabel(biasTf)} bias.`, 'text-emerald-400'], ['02', 'Invalidation', referenceStop !== null ? `Completed close ${displayDirection === 'SELL' ? 'above' : 'below'} ${fmtPrice(referenceStop)}.` : 'Awaiting backend stop.', 'text-rose-400'], ['03', 'Target', referenceTp2 !== null ? `${fmtPrice(referenceTp2)} · TP2 / exact 2R.` : 'Awaiting confirmed 2R plan.', 'text-blue-400']].map(([n, title, text, color]) => <div key={n}><div className={`text-xs ${color}`}>{n} / {title.toUpperCase()}</div><p className="text-sm mt-2 text-[var(--muted)]">{text}</p></div>)}</div><div className="px-4 pb-4 flex justify-between items-center gap-3"><span className="text-xs text-[var(--muted)]">Wait for confirmation. Never anticipate the close.</span><button onClick={() => setModal('Agent playbook')} className={`${button} border border-[var(--line)] whitespace-nowrap`}>Open playbook ↗</button></div></Panel><Panel title="Confluence gates" note={`${requiredGates.filter(g => g.passed).length} / ${requiredGates.length || 3} REQUIRED`} className="col-span-12 lg:col-span-4"><div className="p-4 space-y-3">{(requiredGates.length ? requiredGates : [{ label: 'Backend gates', passed: false, applicable: true, detail: '' }]).map((check, i) => <div key={`${check.label}-${i}`} className="flex justify-between"><span className="text-[var(--muted)]">{check.label}</span><span className={`text-xs ${check.applicable === false ? 'text-[var(--muted)]' : check.passed ? 'text-emerald-400' : 'text-amber-300'}`}>{check.applicable === false ? '— N/A' : check.passed ? '✓ PASS' : '○ WAIT'}</span></div>)}</div></Panel></>}
      {page === 'Automation' && <>
        <Panel title="Automation control" note="BACKEND CONTROL" right={<div className="flex items-center gap-2"><Badge color={automation ? serviceTone(automation.status) : 'gray'}>{automation?.status ?? 'connecting'}</Badge><button onClick={refresh} className={`${button} border border-[var(--line)]`} aria-label="Refresh backend automation status"><Icon name="refresh" /><span className="hidden sm:inline">Refresh</span></button></div>} className="col-span-12"><div className="grid gap-4 p-4 lg:grid-cols-[minmax(0,1fr)_300px]"><div className="min-w-0"><div className="flex items-start gap-3"><div className="flex h-12 w-12 shrink-0 items-center justify-center rounded-lg border border-emerald-400/25 bg-emerald-400/10 text-emerald-400"><Icon name="bolt" className="!h-6 !w-6" /></div><div className="min-w-0"><div className="text-xl font-semibold tracking-tight">Backend {automation?.status ?? 'connecting'}</div><p className="mt-1 text-sm leading-relaxed text-[var(--muted)]">{automation?.status === "warming" ? "Building the first completed-candle scan in the background." : "Scheduled scans are armed. The dashboard monitors completed candles and final decisions; it never submits an order."}</p></div></div><div className="mt-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">{[['Mode', automation?.mode ?? '—', automation?.mode === 'connected' ? 'text-emerald-400' : 'text-amber-300'], ['Environment', automation?.environment ?? '—', 'text-emerald-400'], ['Execution', automation?.execution ?? '—', 'text-emerald-400'], ['Status time', automation?.time ? new Date(automation.time).toLocaleTimeString() : '—', 'text-[var(--text)]']].map(([k, v, color]) => <div key={k} className="rounded-md border border-[var(--line)] bg-[var(--bg)] p-3"><div className={label}>{k}</div><div className={`mt-2 truncate text-sm font-medium ${color}`}>{v}</div></div>)}</div><div className="mt-4 flex flex-wrap gap-x-6 gap-y-2 rounded-md border border-[var(--line)] bg-[var(--bg)] px-3 py-3 text-xs"><span className="text-[var(--muted)]">CRON <b className="ml-1 text-[var(--text)]">{automation?.schedule.expression ?? '—'}</b></span><span className="text-[var(--muted)]">CADENCE <b className="ml-1 text-[var(--text)]">{automation?.schedule.cadence ?? '—'}</b></span><span className="text-[var(--muted)]">NEXT RUN <b className="ml-1 text-violet-300">{automationNextRunText}</b></span></div><div className="mt-4 flex flex-wrap gap-2 border-t border-[var(--line)] pt-3"><button onClick={() => setPage('Signals')} className={`${button} border border-[var(--line)] text-emerald-400`}>Open signals ↗</button><button onClick={() => setPage('System Health')} className={`${button} border border-[var(--line)]`}>Backend diagnostics ↗</button><button onClick={() => setNotifications(true)} className={`${button} border border-[var(--line)]`}>Alert settings ↗</button></div></div><div className="rounded-lg border border-[var(--line)] bg-[var(--bg)] p-4"><div className={label}>Latest backend sweep</div><div className="mt-2 flex items-end gap-2"><span className="text-5xl font-semibold tracking-tight text-violet-300">{automation?.coverage.scans ?? '—'}</span><span className="mb-2 text-xs text-[var(--muted)]">scans</span></div><p className="mt-1 text-xs text-[var(--muted)]">Reference scan cycle · no orders submitted</p><div className="mt-4 space-y-2 border-t border-[var(--line)] pt-3 text-xs">{[['Pairs', automation?.coverage.pairs ?? '—'], ['Timeframes', automation?.coverage.timeframes ?? '—'], ['Actionable', automationActions.length], ['Next run', automationNextRunText]].map(([k, v]) => <div key={k} className="flex justify-between gap-3"><span className="text-[var(--muted)]">{k}</span><span className="text-[var(--text)]">{v}</span></div>)}</div>{automationTopSignal && <div className="mt-4 rounded-md border border-violet-400/20 bg-violet-400/5 px-3 py-2 text-xs text-[var(--muted)]">Highest-ranked reference · <span className="text-violet-300">{automationTopSignal.label}</span> · {automationTopSignal.verdict} · smart {automationTopSignal.smartScore}</div>}</div></div></Panel>
        <Panel title="Scheduled coverage" note="AUTO STYLE · BACKEND ENFORCED" className="col-span-12 lg:col-span-7"><div className="grid gap-3 p-4 sm:grid-cols-3">{[['Pairs', automation?.coverage.pairs ?? '—'], ['Timeframes', automation?.coverage.timeframes ?? '—'], ['Scans', automation?.coverage.scans ?? '—']].map(([k, v]) => <div key={k} className="rounded-md border border-[var(--line)] bg-[var(--bg)] p-3"><div className={label}>{k}</div><div className="mt-2 text-2xl font-semibold">{v}</div></div>)}</div><div className="border-t border-[var(--line)] bg-gradient-to-r from-violet-400/[.04] to-transparent px-4 py-3"><div className="flex items-center justify-between gap-3 text-xs"><span className="font-medium">Scan funnel</span><span className="text-[var(--muted)]">{automation?.status === "warming" ? "building first live snapshot" : "completed scan coverage"}</span></div><div className="mt-3 grid gap-3 sm:grid-cols-3"><div><div className="flex justify-between text-[10px] text-[var(--muted)]"><span>Universe</span><span>{automationPlannedScans}</span></div><div className="mt-1 h-1.5 rounded bg-[var(--line)]"><div className="chart-grow h-full rounded bg-blue-400" style={{ width: String(automationPlannedScans ? 100 : 0) + "%" }} /></div></div><div><div className="flex justify-between text-[10px] text-[var(--muted)]"><span>Scanned</span><span>{automation?.coverage.scans ?? 0} · {Math.round(automationScanCoverage)}%</span></div><div className="mt-1 h-1.5 rounded bg-[var(--line)]"><div className="chart-grow h-full rounded bg-violet-400" style={{ width: String(automationScanCoverage) + "%" }} /></div></div><div><div className="flex justify-between text-[10px] text-[var(--muted)]"><span>Actionable</span><span>{automationActions.length} · {Math.round(automationActionRate)}%</span></div><div className="mt-1 h-1.5 rounded bg-[var(--line)]"><div className="chart-grow h-full rounded bg-emerald-400" style={{ width: String(automationActionRate) + "%" }} /></div></div></div></div><div className="space-y-3 border-t border-[var(--line)] px-4 py-4">{[['Entry ladder', automation?.coverage.entry ?? []], ['Analysis ladder', automation?.coverage.analysis ?? []], ['Bias ladder', automation?.coverage.bias ?? []]].map(([k, values]) => <div key={String(k)} className="flex flex-wrap justify-between gap-2 text-xs"><span className="text-[var(--muted)]">{k}</span><span className="text-[var(--text)]">{(values as string[]).join(' · ') || '—'}</span></div>)}<div className="flex flex-wrap justify-between gap-2 text-xs"><span className="text-[var(--muted)]">Style mode</span><span className="text-violet-300">{config?.style_mode ?? 'auto'} · agent-selected</span></div></div><div className="border-t border-[var(--line)] px-4 py-3 text-xs leading-relaxed text-[var(--muted)]">Manual style controls are ignored by the backend. Direction, route and risk validation come from <span className="text-emerald-400">finalize_decision()</span> only.</div></Panel>
        <Panel title="Alert routes" note="PRACTICE REFERENCE" right={<button aria-label="Manage alerts" onClick={() => setNotifications(true)} className={`${button} border border-[var(--line)]`}>Manage</button>} className="col-span-12 lg:col-span-5"><div className="space-y-3 p-4"><div className="rounded-md border border-[var(--line)] bg-[var(--bg)] p-3"><div className="flex items-center justify-between gap-3"><span className="text-sm font-medium">Browser</span><Badge color={automation?.alerts.browser ? 'emerald' : 'gray'}>{automation?.alerts.browser ? 'available' : 'unavailable'}</Badge></div><p className="mt-2 text-xs text-[var(--muted)]">Ranked signals · alerts only</p></div><div className="rounded-md border border-[var(--line)] bg-[var(--bg)] p-3"><div className="flex items-center justify-between gap-3"><span className="text-sm font-medium">This device</span><button aria-pressed={browserAlerts} onClick={() => void enableBrowserAlerts()} className={`${button} min-w-[88px] shrink-0 justify-center border ${browserAlerts ? 'border-pink-400/30 text-pink-300' : 'border-[var(--line)] text-[var(--muted)]'}`}>{browserAlerts ? 'On' : 'Turn on'}</button></div><p className="mt-2 text-xs text-[var(--muted)]">All timeframes</p></div><div className="rounded-md border border-[var(--line)] bg-[var(--bg)] p-3"><div className="flex items-center justify-between gap-3"><span className="text-sm font-medium">Telegram</span><Badge color={automation?.alerts.telegram ? 'emerald' : 'amber'}>{automation?.alerts.telegram ? 'ready' : 'off'}</Badge></div></div></div><div className="flex flex-col items-stretch gap-2 border-t border-[var(--line)] px-4 py-3 sm:flex-row sm:items-center sm:justify-between"><span className="text-xs text-[var(--muted)]">{browserAlerts ? 'Alerts on' : 'Alerts off'}</span><button onClick={sendBestAlert} className={`${button} min-h-10 justify-center border border-[var(--line)] px-4`}>Test alert</button></div></Panel>
        <Panel title="Decision pipeline" note="COMPLETED CANDLES ONLY" className="col-span-12 lg:col-span-7"><div className="grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-3">{(automation?.pipeline ?? []).map((step, i) => <div key={step.label} className="min-w-0 rounded-md border border-[var(--line)] bg-[var(--bg)] p-3"><div className="text-xs text-violet-300">{String(i + 1).padStart(2, '0')}</div><div className="mt-1 text-sm font-medium">{step.label}</div><div className="mt-1 text-xs leading-relaxed text-[var(--muted)]">{step.detail}</div></div>)}{!automation?.pipeline.length && <p className="text-sm text-[var(--muted)]">Waiting for backend pipeline status…</p>}</div><div className="border-t border-[var(--line)] px-4 py-3 text-xs leading-relaxed text-[var(--muted)]">Route: agent style → exact 2R gate → scalp retry → HOLD. No unclosed candle or screenshot-derived level enters the pipeline.</div></Panel>
        <Panel title="Hard circuit breakers" note="RISK POLICY" className="col-span-12 lg:col-span-5"><div className="space-y-3 p-4">{(automation?.kill_switches ?? []).map(kill => <div key={kill.label} className="flex items-center justify-between gap-3 rounded-md border border-[var(--line)] bg-[var(--bg)] p-3"><div className="min-w-0"><div className="text-sm font-medium">{kill.label}</div><div className="mt-1 text-xs text-[var(--muted)]">{kill.action}</div></div><Badge color="rose">{Math.round(kill.limit * 100)}%</Badge></div>)}{!automation?.kill_switches.length && <p className="text-sm text-[var(--muted)]">Waiting for backend risk policy…</p>}</div><div className="border-t border-[var(--line)] px-4 py-3 text-xs leading-relaxed text-[var(--muted)]">Breakers are enforced before any <span className="text-emerald-400">--mode live_demo</span> order. This dashboard remains read-only.</div></Panel>
        <Panel title="Actionable queue" note={`${automationActions.length} BACKEND READY`} right={<button onClick={() => setPage('Signals')} className={`${button} border border-[var(--line)]`}>View all scans</button>} className="col-span-12">{automationActions.length ? <div className="overflow-x-auto px-4"><table className="w-full min-w-[640px] text-left text-sm"><thead className="text-xs text-[var(--muted)]"><tr>{['Pair', 'TF', 'Signal', 'Score', 'Bias', 'Liquidity'].map(head => <th key={head} className="font-normal py-3">{head}</th>)}</tr></thead><tbody>{automationActions.map((action, i) => <tr key={`${action.pair}-${action.timeframe}-${i}`} className="border-t border-[var(--line)]"><td className="py-3 font-medium">{labels[action.pair] ?? action.label ?? action.pair.replace(/_/g, '/')}</td><td>{tfLabel(action.timeframe)}</td><td><Badge color={toneFor(action.signal)}>{action.signal ?? '—'}</Badge></td><td>{action.score !== undefined ? Number(action.score).toFixed(1) : '—'}</td><td>{action.bias ?? '—'}</td><td className="text-[var(--muted)]">{action.liquidity_state ?? '—'}</td></tr>)}</tbody></table></div> : <div className="px-4 py-8 text-center"><div className="mx-auto flex h-11 w-11 items-center justify-center rounded-full border border-emerald-400/25 bg-emerald-400/10 text-emerald-400"><Icon name="check" className="!h-5 !w-5" /></div><div className="mt-3 text-base font-medium">No backend-actionable setups</div><p className="mx-auto mt-2 max-w-xl text-xs leading-relaxed text-[var(--muted)]">All scan rows remain reference-only until <span className="text-emerald-400">finalize_decision()</span> marks them actionable. HOLD is the default outcome.</p><button onClick={() => setPage('Signals')} className={`${button} mt-4 border border-[var(--line)] text-emerald-400`}>Inspect complete signal board ↗</button></div>}<div className="border-t border-[var(--line)] px-4 py-3 text-xs text-[var(--muted)]">Only rows with final_decision.actionable appear here. Dashboard scans are for research and alerting; no broker order is submitted.</div></Panel>
        <Panel title="Execution guardrails" note="DASHBOARD READ-ONLY" className="col-span-12"><div className="grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-4">{[['01', 'Final authority', 'Only finalize_decision() can make a setup actionable.'], ['02', 'Native 2R', `Minimum R:R ${config?.min_risk_reward?.toFixed(1) ?? '2.0'} with native instrument SL points.`], ['03', 'Route fallback', 'If the selected style fails 2R, retry scalp; if scalp fails, force HOLD.'], ['04', 'Completed candles', 'No unclosed candle, invented level, or chart-image price is used.']].map(([n, title, text]) => <div key={n} className="min-w-0 rounded-md border border-[var(--line)] bg-[var(--bg)] p-3"><div className="text-xs text-emerald-400">{n} / {title.toUpperCase()}</div><p className="mt-2 text-xs leading-relaxed text-[var(--muted)]">{text}</p></div>)}</div><div className="border-t border-[var(--line)] px-4 py-3 text-xs leading-relaxed text-[var(--muted)]">Live-demo execution is available only through the CLI with configured OANDA practice credentials. This workspace never connects to an order endpoint.</div></Panel>
      </>}
      {page === 'System Health' && <>
        <Panel title="Backend status" note={`${system?.environment ?? 'loading'} · ${system?.mode ?? 'connecting'}`} right={system ? <Badge color={systemHealthScore >= 90 ? 'emerald' : systemHealthScore >= 70 ? 'amber' : 'rose'}><Icon name="health" />{Math.round(systemHealthScore)}% service score</Badge> : <span className="shimmer-line h-3 w-16 rounded" />} className="col-span-12">
          <div className="grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-4">
            {[
              ['Interface', health?.status ?? 'checking', `${health?.service && health.service.toLowerCase() !== 'sokosweep' ? health.service : 'Pipflow'} · ${health?.time ? new Date(health.time).toLocaleTimeString() : 'awaiting health'}`],
              ['Backend engine', system?.status ?? 'checking', `uptime ${uptimeText} · ${system?.datasets ?? '—'} datasets · ${system?.models ?? '—'} models`],
              ['Market data', system?.freshness_status ?? 'checking', `last completed candle ${freshnessText} old · ${system?.market_closed ? 'market closed (healthy)' : 'session active'}`],
              ['Broker execution', automation?.execution ?? 'checking', `${automation?.environment ?? 'practice'} · dashboard order submission disabled`],
            ].map(([title, status, detail]) => { const state = String(status).toLowerCase(); const tone = ['ok', 'healthy', 'connected', 'disabled in dashboard', 'fresh', 'armed', 'online', 'ready'].some(value => state.includes(value)) ? 'emerald' : state.includes('closed') ? 'amber' : 'gray'; return <div key={title} className="rounded-xl border border-[var(--line)] bg-[var(--bg)] p-4 transition-colors hover:border-sky-400/20"><div className={`${label} mb-2`}>{title}</div><div className="mt-2 text-sm font-semibold"><Badge color={tone}>{status}</Badge></div><p className="text-xs text-[var(--muted)] mt-3 leading-relaxed">{detail}</p></div>; })}
          </div>
          {system?.mode === 'scheduled_snapshot' && <div className="mx-4 mb-4 rounded border border-emerald-400/20 bg-emerald-400/5 px-3 py-2 text-xs leading-relaxed text-emerald-200">Worker connected · scheduled Python snapshot generated {system.time ? fmtTime(system.time) : 'time unavailable'}. The dashboard service is healthy; market data updates on the GitHub Actions schedule. This Worker does not run the Python API, so per-candle chart analysis is unavailable between scans.</div>}
          {system?.freshness_warning && <div className="mx-4 mb-4 rounded border border-amber-400/20 bg-amber-400/5 px-3 py-2 text-xs text-amber-300">{system.freshness_warning}</div>}
        </Panel>
        <Panel title="Service health" note={`${system?.services.length ?? 0} services`} right={system ? <span className="text-xs tabular-nums text-[var(--muted)]">service status snapshot</span> : null} className="col-span-12 lg:col-span-8">
          <div className="grid gap-3 p-4 sm:grid-cols-2 xl:grid-cols-3">{(system?.services ?? []).map((service, index) => <div key={service.name} className="chart-enter min-w-0 rounded-xl border border-[var(--line)] bg-[var(--bg)] p-4 transition-all duration-300 hover:-translate-y-0.5 hover:border-emerald-400/25" style={{ animationDelay: `${index * 45}ms` }}><div className="flex items-center justify-between gap-2"><span className="text-sm font-medium">{service.name}</span><Badge color={serviceTone(service.status)}>{service.status}</Badge></div><div className="mt-3 flex items-center gap-2"><div className="h-2.5 flex-1 overflow-hidden rounded-full bg-[var(--line)] p-[1px]"><div className="chart-grow h-full rounded-full bg-gradient-to-r from-emerald-400 to-sky-300" style={{ width: `${clamp(service.score, 0, 100)}%`, animationDelay: `${index * 45}ms` }} /></div><span className="w-10 text-right text-sm font-bold tabular-nums text-[var(--muted)]">{Math.round(service.score)}%</span></div><p className="mt-3 line-clamp-2 text-xs leading-relaxed text-[var(--muted)]">{service.detail}</p></div>)}{!system?.services.length && <div className="col-span-full grid min-h-36 place-items-center rounded-md border border-dashed border-[var(--line)]"><div className="flex items-center gap-3"><span className="shimmer-line h-8 w-8 rounded-full" /><span className="text-sm text-[var(--muted)]">Waiting for backend diagnostics…</span></div></div>}</div>
        </Panel>
        <Panel title="Automation + coverage" note="SCHEDULED" className="col-span-12 lg:col-span-4"><div className="p-4 space-y-4">
          <div className="grid grid-cols-2 gap-2">{[['Status', automation?.status ?? '—'], ['Schedule', automation?.schedule.expression ?? '—'], ['Cadence', automation?.schedule.cadence ?? '—'], ['Next run', automation?.schedule.next_run ? new Date(automation.schedule.next_run).toLocaleTimeString() : '—']].map(([k, v]) => <div key={k} className="min-w-0 rounded-lg border border-[var(--line)] bg-[var(--bg)] p-2.5"><div className={label}>{k}</div><div className="mt-1 truncate text-sm font-bold tabular-nums">{v}</div></div>)}</div>
          <div className="grid grid-cols-3 gap-2 border-t border-[var(--line)] pt-4">{[['Pairs', automation?.coverage.pairs ?? '—'], ['Timeframes', automation?.coverage.timeframes ?? '—'], ['Scans', automation?.coverage.scans ?? '—']].map(([k, v]) => <div key={k}><div className={label}>{k}</div><div className="mt-1 text-2xl font-extrabold tabular-nums text-sky-300">{v}</div></div>)}</div>
          <div className="text-xs text-[var(--muted)] border-t border-[var(--line)] pt-4 space-y-2"><div className="flex justify-between"><span>Entry ladder</span><span>{(automation?.coverage.entry ?? []).join(' · ') || '—'}</span></div><div className="flex justify-between"><span>Bias ladder</span><span>{(automation?.coverage.bias ?? []).join(' · ') || '—'}</span></div><div className="flex justify-between"><span>Browser alerts</span><span className={automation?.alerts.browser ? 'text-emerald-400' : 'text-amber-300'}>{automation?.alerts.browser ? 'enabled' : 'disabled'}</span></div><div className="flex justify-between"><span>Telegram bridge</span><span className={automation?.alerts.telegram ? 'text-emerald-400' : 'text-amber-300'}>{automation?.alerts.telegram ? 'enabled' : 'not configured'}</span></div><div className="flex justify-between"><span>Actionable setups</span><span>{automation?.actionable.length ?? 0}</span></div></div>
        </div></Panel>
        <Panel title="Risk circuit breakers" note="HARD LIMITS" className="col-span-12 lg:col-span-4"><div className="p-4 space-y-3">{(automation?.kill_switches ?? []).map(kill => <div key={kill.label} className="flex items-center justify-between gap-3 rounded-xl border border-rose-400/15 bg-rose-400/[.035] p-3"><div className="min-w-0"><div className="text-sm font-semibold">{kill.label}</div><div className="mt-1 text-xs text-[var(--muted)]">{kill.action}</div></div><span className="shrink-0 text-xl font-extrabold tabular-nums text-rose-300">{Math.round(kill.limit * 100)}%</span></div>)}{!automation?.kill_switches.length && <p className="text-sm text-[var(--muted)]">Waiting for risk policy…</p>}</div></Panel>
        <Panel title="Signal pipeline" note="COMPLETED CANDLES ONLY" className="col-span-12 lg:col-span-8"><div className="p-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">{(automation?.pipeline ?? []).map((step, i) => <div key={step.label} className="rounded-xl border border-[var(--line)] bg-[var(--bg)] p-3.5 transition-colors hover:border-violet-400/20"><div className="flex h-7 w-7 items-center justify-center rounded-lg bg-violet-400/10 text-xs font-bold text-violet-300">{String(i + 1).padStart(2, '0')}</div><div className="text-sm font-medium mt-1">{step.label}</div><div className="text-xs text-[var(--muted)] mt-1">{step.detail}</div></div>)}{!automation?.pipeline.length && <p className="text-sm text-[var(--muted)]">Waiting for pipeline status…</p>}</div><div className="border-t border-[var(--line)] px-4 py-3 text-xs text-[var(--muted)]">Entry / SL / TP use native-point math only · no unclosed candles · no screenshot-derived levels · dashboard never places orders.</div></Panel>
        <Panel title="Journal + execution" note="PRACTICE" className="col-span-12"><div className="p-4 grid gap-3 sm:grid-cols-2 lg:grid-cols-6">{[['Trades', performance?.metrics.trade_count ?? 0], ['Win rate', `${Math.round(performance?.metrics.win_rate ?? 0)}%`], ['Sharpe', performance?.metrics.sharpe ?? 0], ['Profit factor', performance?.metrics.profit_factor ?? 0], ['Max drawdown', `${Math.round(performance?.metrics.max_drawdown ?? 0)}%`], ['Total PnL', performance?.metrics.total_pnl ?? 0]].map(([k, v]) => <div key={k} className="rounded-xl border border-[var(--line)] bg-[var(--bg)] p-3.5"><div className={label}>{k}</div><div className="mt-2 text-2xl font-extrabold tabular-nums text-sky-300">{typeof v === 'number' ? Number(v).toFixed(k === 'Trades' ? 0 : 2) : v}</div></div>)}</div><div className="border-t border-[var(--line)] px-4 py-3 text-xs text-[var(--muted)]">Only verified broker-closed demo trades are journaled. Live order submission requires <span className="text-emerald-400">--mode live_demo</span> with OANDA practice credentials; this dashboard remains reference-only.</div></Panel>
      </>}
      {page === 'Journal' && <>
        <SignalReviewPanel review={signalReview} onReplay={replaySignal} />
        <Panel title="Signal edge trend" note="ROLLING 10 MATURED CALLS · TP2 BEFORE STOP" className="col-span-12 lg:col-span-7"><div className="p-4">{signalAccuracySeries.length >= 2 ? <><div className="flex items-end justify-between gap-3"><div><div className={label}>Latest rolling accuracy</div><div className="mt-1 text-2xl font-semibold text-violet-300">{signalAccuracySeries[signalAccuracySeries.length - 1].accuracy.toFixed(1)}%</div></div><div className="text-right text-xs text-[var(--muted)]">{signalAccuracySeries.length} matured directional outcomes<br />window {signalAccuracySeries[signalAccuracySeries.length - 1].count} calls</div></div><svg viewBox="0 0 600 125" className="mt-4 h-36 w-full" role="img" aria-label="Rolling accuracy over matured directional signals"><line x1="0" y1="17" x2="600" y2="17" stroke="var(--line)" strokeDasharray="4 4"/><line x1="0" y1="112" x2="600" y2="112" stroke="var(--line)"/><text x="4" y="14" fill="var(--muted)" fontSize="10">100%</text><text x="4" y="108" fill="var(--muted)" fontSize="10">0%</text><polyline className="chart-line-draw" points={signalAccuracyCurve} fill="none" stroke="#a78bfa" strokeWidth="3" strokeLinejoin="round" strokeLinecap="round" />{signalAccuracySeries.map((point, index) => <circle key={point.key} cx={(index / Math.max(signalAccuracySeries.length - 1, 1)) * 600} cy={112 - point.accuracy * .95} r="3" fill="#c4b5fd"><title>{fmtTime(point.timestamp)} · {point.accuracy.toFixed(1)}% rolling accuracy, {point.count} outcomes</title></circle>)}</svg><div className="flex justify-between text-xs text-[var(--muted)]"><span>Oldest matured signal</span><span>Newest matured signal</span></div></> : <div className="py-8 text-center text-sm text-[var(--muted)]">The rolling accuracy chart needs at least two matured BUY/SELL outcomes. Pending and HOLD reviews are excluded.</div>}<div className="mt-4 border-t border-[var(--line)] pt-3"><div className={label}>Repeatability by pair · timeframe · style · phase</div>{signalConditionBreakdown.length ? <div className="mt-2 overflow-x-auto"><table className="w-full min-w-[520px] text-left text-xs"><thead className="text-[var(--muted)]"><tr>{['Conditions', 'Correct', 'Calls', 'Accuracy'].map(head => <th key={head} className="py-2 pr-3 font-normal">{head}</th>)}</tr></thead><tbody>{signalConditionBreakdown.slice(0, 8).map(group => <tr key={`${group.pair}-${group.timeframe}-${group.style}-${group.phase}`} className="border-t border-[var(--line)]"><td className="py-2 pr-3">{group.pair} · {tfLabel(group.timeframe)} · {group.style} · {group.phase}</td><td className="pr-3 text-emerald-300">{group.wins}</td><td className="pr-3">{group.samples}</td><td className="pr-3">{(group.wins / group.samples * 100).toFixed(0)}%</td></tr>)}</tbody></table></div> : <p className="mt-2 text-xs text-[var(--muted)]">No matured signals to compare across conditions yet.</p>}</div></div><div className="border-t border-[var(--line)] px-4 py-3 text-xs leading-relaxed text-[var(--muted)]">A falling line is a review prompt, not proof of strategy decay. Compare enough trades by pair, timeframe and market regime before changing rules.</div></Panel>
        <Panel title="Bias performance" note="FROZEN HTF BIAS · MATURED BUY/SELL ONLY" className="col-span-12 lg:col-span-5"><div className="p-4">{signalBiasBreakdown.length ? <div className="overflow-x-auto"><table className="w-full min-w-[420px] text-left text-xs"><thead className="text-[var(--muted)]"><tr>{['Entry bias', 'Alignment', 'Calls', 'Wins / losses', 'Win rate'].map(head => <th key={head} className="py-2 pr-3 font-normal">{head}</th>)}</tr></thead><tbody>{signalBiasBreakdown.map(row => <tr key={`${row.bias}-${row.alignment}`} className="border-t border-[var(--line)]"><td className="py-2 pr-3">{row.bias}</td><td className="pr-3">{row.alignment}</td><td className="pr-3">{row.calls}</td><td className="pr-3"><span className="text-emerald-300">{row.wins}</span><span className="text-[var(--muted)]"> / </span><span className="text-rose-300">{row.calls - row.wins}</span></td><td className="pr-3">{(row.wins / row.calls * 100).toFixed(1)}%</td></tr>)}</tbody></table></div> : <p className="py-6 text-center text-sm text-[var(--muted)]">Bias comparison appears after directional calls mature.</p>}<p className="mt-3 text-xs leading-relaxed text-[var(--muted)]">Bias and alignment are taken from each frozen entry-time snapshot. Small samples are descriptive; they do not change signal gates automatically.</p></div></Panel>
        <Panel title="Where results come from" note="ATTRIBUTION BOUNDARIES" className="col-span-12 lg:col-span-7"><div className="space-y-3 p-4">{[['Strategy outcome', 'Passed-signal review grades stored entry, stop and TP2 against later completed candles. Cause tags describe follow-through, stop hits, time limits and rejected gates.'], ['Market conditions', 'Entry-time ADX, bias, phase, liquidity, trend, model probabilities and gate checks are frozen with each signal for grouping wins and losses.'], ['Reference outcome', 'The grader checks whether later completed candles reached TP2 (2R) before the stop. Time limit without TP2 counts as a signal loss; reference R is not broker PnL.'], ['Same-time decision check', 'Expand a signal row to inspect the frozen final call and its original gate checks. No later candle or current model is substituted into that entry-time record.']].map(([title, copy]) => <div key={title} className="rounded-md border border-[var(--line)] bg-[var(--bg)] p-3"><div className="text-xs font-medium text-violet-300">{title}</div><p className="mt-1 text-xs leading-relaxed text-[var(--muted)]">{copy}</p></div>)}</div><div className="border-t border-[var(--line)] px-4 py-3 text-xs text-[var(--muted)]">This history records evidence for evaluation; it does not change the live model or gates automatically. Any retrained candidate must pass purged chronological validation and beat the production model before promotion.</div></Panel>
        <Panel title="Saved practice notes" note={`${journalNotes.length} ON THIS DEVICE`} className="col-span-12 lg:col-span-5">{journalNotes.length ? <div className="grid gap-3 p-4 md:grid-cols-2 xl:grid-cols-3">{journalNotes.map(note => <div key={note.id} className="min-w-0 rounded-md border border-[var(--line)] bg-[var(--bg)] p-3"><div className="flex items-center justify-between gap-2"><div className="flex min-w-0 flex-wrap items-center gap-2"><Badge color={toneFor(note.direction)}>{note.direction}</Badge><span className="truncate text-sm font-medium">{labels[note.pair] ?? note.pair.replace(/_/g, '/')} · {tfLabel(note.timeframe)}</span></div><button aria-label={`Delete note ${note.id}`} onClick={() => deleteJournalNote(note.id)} className="min-h-11 min-w-11 flex items-center justify-center text-[var(--muted)] hover:text-rose-400"><Icon name="close" /></button></div><div className="mt-2 text-xs text-[var(--muted)]">{fmtTime(note.created)}</div>{note.thesis && <p className="mt-3 text-xs leading-relaxed"><span className="text-[var(--muted)]">Thesis · </span>{note.thesis}</p>}{note.invalidation && <p className="mt-2 text-xs leading-relaxed"><span className="text-amber-300">Invalidation · </span>{note.invalidation}</p>}{note.lesson && <p className="mt-2 text-xs leading-relaxed"><span className="text-emerald-400">Lesson · </span>{note.lesson}</p>}</div>)}</div> : <div className="px-4 py-8 text-center text-sm text-[var(--muted)]">No local notes yet. Capture the current observation above; it will stay on this device.</div>}<div className="border-t border-[var(--line)] px-4 py-3 text-xs leading-relaxed text-[var(--muted)]">Notes guide review only. They do not change signals, gates, ML probabilities, or broker state.</div></Panel>

        <Panel title="Guided review" note="LOCAL NOTE TEMPLATE" className="col-span-12 lg:col-span-7"><div className="grid gap-4 p-4 md:grid-cols-[180px_minmax(0,1fr)]"><div className="space-y-3"><div><div className={label}>Market</div><div className="mt-1 truncate text-sm font-medium">{pairLabel}</div></div><div><div className={label}>Entry timeframe</div><div className="mt-1 text-sm">{tfLabel(tf)}</div></div><div><div className={label}>Bias timeframe</div><div className="mt-1 text-sm">{tfLabel(biasTf)}</div></div><div><label htmlFor="note-direction" className={label}>Direction</label><select id="note-direction" value={noteDirection} onChange={e => setNoteDirection(e.target.value as 'BUY' | 'SELL' | 'HOLD')} className={`${input} mt-1`}><option value="BUY">BUY</option><option value="SELL">SELL</option><option value="HOLD">HOLD</option></select></div><div className="rounded-md border border-[var(--line)] bg-[var(--bg)] p-3 text-xs text-[var(--muted)]">Backend final decision: <span className={toneText(toneFor(signal))}>{signal}</span> · {decision?.setup_grade ?? '—'}</div></div><div className="space-y-3"><div><label htmlFor="note-thesis" className={label}>Observation / thesis</label><textarea id="note-thesis" value={noteThesis} onChange={e => setNoteThesis(e.target.value)} rows={3} placeholder="What did the completed candle, bias and liquidity map actually confirm?" className={`${input} mt-1`} /></div><div><label htmlFor="note-invalidation" className={label}>Invalidation</label><textarea id="note-invalidation" value={noteInvalidation} onChange={e => setNoteInvalidation(e.target.value)} rows={2} placeholder="What close or structure would prove this observation wrong?" className={`${input} mt-1`} /></div><div><label htmlFor="note-lesson" className={label}>Lesson / next action</label><textarea id="note-lesson" value={noteLesson} onChange={e => setNoteLesson(e.target.value)} rows={2} placeholder="What will you repeat, avoid, or wait for next time?" className={`${input} mt-1`} /></div><div className="flex flex-wrap items-center justify-between gap-3 border-t border-[var(--line)] pt-3"><span className="text-xs text-[var(--muted)]">Saved on this device · never a broker trade</span><button onClick={saveJournalNote} className={`${button} bg-emerald-400 !text-black font-semibold`}>Save practice note</button></div></div></div></Panel>
        <Panel title="Review playbook" note="WHERE WE ARE MOVING" className="col-span-12 lg:col-span-5"><div className="space-y-3 p-4">{[['01', 'Setup quality', `Compare the note with setup grade ${decision?.setup_grade ?? '—'} and ${requiredPassed}/${allRequiredGates.length || 0} required gates.`], ['02', 'Risk discipline', `Confirm native SL points, exact ${config?.min_risk_reward?.toFixed(1) ?? '2.0'}R, and that invalidation was respected.`], ['03', 'Repeatable edge', 'Compare matured outcomes by entry timeframe, higher-timeframe bias and market phase; wait for a larger sample before changing rules.']].map(([n, title, text]) => <div key={n} className="rounded-md border border-[var(--line)] bg-[var(--bg)] p-3"><div className="text-xs text-violet-300">{n} / {title.toUpperCase()}</div><p className="mt-2 text-xs leading-relaxed text-[var(--muted)]">{text}</p></div>)}</div><div className="border-t border-[var(--line)] px-4 py-3"><div className={label}>Current valid setups</div><div className="mt-2 flex flex-wrap gap-2">{validSignals.slice(0, 3).map(row => <button key={`${row.pair}-journal-watch`} onClick={() => { selectPair(row.pair); setPage('Overview'); }} className={`${button} border border-[var(--line)] text-xs`}>{row.label} · {row.verdict}</button>)}{!rankedSignals.length && <span className="text-xs text-[var(--muted)]">Waiting for backend scan…</span>}</div></div></Panel>
      </>}
      {page === 'Settings' && <>
        <Panel title="Workspace preferences" note="LOCAL SETTINGS" right={<button onClick={refresh} className={`${button} border border-[var(--line)]`} aria-label="Refresh workspace"><Icon name="refresh" /><span className="hidden sm:inline">Refresh</span></button>} className="col-span-12">
          <div className="grid gap-4 p-4 lg:grid-cols-2">
            <div className="space-y-3">
              <div className="flex items-center justify-between gap-3 rounded-xl border border-[var(--line)] bg-[var(--bg)] p-3.5 transition-colors hover:border-sky-400/25"><div className="min-w-0"><div className={label}>Appearance</div><p className="mt-1 text-xs text-[var(--muted)]">Saved on this device</p></div><button aria-pressed={light} onClick={() => setLight(!light)} className={`${button} min-w-16 shrink-0 justify-center border ${light ? 'border-sky-400/35 bg-sky-400/10 text-sky-300' : 'border-[var(--line)]'}`}>{light ? 'Light' : 'Dark'}</button></div>
        <div className="flex flex-col gap-3 rounded-xl border border-[var(--line)] bg-[var(--bg)] p-3.5 transition-colors hover:border-pink-400/25 min-[380px]:flex-row min-[380px]:items-center min-[380px]:justify-between"><div className="min-w-0"><div className={label}>Best-signal alerts</div><p className="mt-1 text-xs text-[var(--muted)]">All timeframes</p></div><button aria-pressed={browserAlerts} onClick={() => void enableBrowserAlerts()} className={`min-h-10 w-full shrink-0 justify-center border min-[380px]:w-[76px] ${button} ${browserAlerts ? 'border-pink-400/35 bg-pink-400/10 text-pink-300' : 'border-[var(--line)]'}`}>{browserAlerts ? 'On' : 'Off'}</button></div>
              <div className="rounded-md border border-[var(--line)] bg-[var(--bg)] p-3"><div className={label}>Liquidity map role</div><div className="mt-2 flex flex-wrap gap-2">{['all', 'bias', 'market', 'entry'].map(role => <button key={role} aria-pressed={poiRole === role} onClick={() => setPoiRole(role)} className={`${button} !px-2 text-xs capitalize ${poiRole === role ? 'bg-emerald-400/10 text-emerald-400 border border-emerald-400/30' : 'border border-[var(--line)] text-[var(--muted)]'}`}>{role}</button>)}</div></div>
            </div>
            <div className="space-y-3">
              <div><label htmlFor="settings-market" className={label}>Active market</label><select id="settings-market" value={pair} onChange={e => selectPair(e.target.value)} className={`${input} mt-2`}>{pairs.map(code => <option key={code} value={code}>{labels[code] ?? code.replace(/_/g, '/')} · {code}</option>)}</select></div>
              <div className="grid grid-cols-2 gap-3"><div><label htmlFor="settings-entry-tf" className={label}>Entry timeframe</label><select id="settings-entry-tf" value={tf} onChange={e => chooseEntryTf(e.target.value)} className={`${input} mt-2`}>{entryTfOptions.map(value => <option key={value} value={value}>{tfLabel(value)}</option>)}</select></div><div><label htmlFor="settings-bias-tf" className={label}>Bias timeframe</label><select id="settings-bias-tf" value={biasTf} onChange={e => chooseBiasTf(e.target.value)} className={`${input} mt-2`}>{biasTfOptions.map(value => <option key={value} value={value}>{tfLabel(value)}</option>)}</select></div></div>
              <div className="rounded-md border border-[var(--line)] bg-[var(--bg)] p-3 text-xs leading-relaxed text-[var(--muted)]">Selections persist in this browser and in the URL. The backend still forces the agent-selected route; Settings never overrides style, gates or risk math.</div>
            </div>
          </div>
          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[var(--line)] px-4 py-3"><span className="text-xs text-[var(--muted)]">Refreshed {updated.toLocaleTimeString()} · {localTimeZone} · reference only</span><button onClick={resetWorkspacePreferences} className={`${button} border border-[var(--line)] text-xs`}>Reset interface preferences</button></div>
        </Panel>
        <Panel title="Execution safety" note="LOCKED BY DESIGN" className="col-span-12 lg:col-span-8"><div className="grid gap-3 p-4 sm:grid-cols-2">{[
          ['Dashboard orders', automation?.execution ?? 'disabled in dashboard', 'emerald', 'This workspace never submits, edits or cancels broker orders.'],
          ['Environment', automation?.environment ?? system?.environment ?? 'practice', 'emerald', 'Demo context only. Live endpoints require an explicit CLI override outside this dashboard.'],
          ['Risk stop policies', `${riskConfiguredPairs.length} / ${pairs.length}`, riskConfiguredPairs.length ? 'emerald' : 'amber', `ATR-scaled crypto: ${atrScaledStopPairs.map(code => labels[code] ?? code).join(', ') || 'none'} · blocked: ${blockedStopPairs.map(code => labels[code] ?? code).join(', ') || 'none'}.`],
          ['Risk gate', `≥ ${Number(config?.min_risk_reward ?? 2).toFixed(1)} R`, 'violet', 'Native-point SL math only · selected-style failure retries scalp, otherwise HOLD.'],
          ['Candle policy', 'Completed only', 'emerald', 'No unclosed candles are used for chart, features, inference or TP math.'],
          ['Style control', config?.style_mode ?? 'agent', 'blue', `Backend-selected ${config?.styles?.[0] ?? 'auto'} route · manual style controls are disabled.`],
        ].map(([title, status, tone, detail]) => <div key={String(title)} className="min-w-0 rounded-xl border border-[var(--line)] bg-[var(--bg)] p-4 transition-colors hover:border-sky-400/20"><div className="flex flex-wrap items-center justify-between gap-2"><span className="text-sm font-semibold">{title}</span><Badge color={String(tone)}>{status}</Badge></div><p className="mt-2 text-xs leading-relaxed text-[var(--muted)]">{detail}</p></div>)}</div><div className="border-t border-[var(--line)] px-4 py-3 text-xs text-[var(--muted)]">Orders disabled · practice only · unconfigured pairs blocked.</div></Panel>
        <Panel title="Workspace state" note="LIVE BACKEND" className="col-span-12 lg:col-span-4"><div className="space-y-3 p-4">
          <div className="flex items-center justify-between gap-3 rounded-xl border border-[var(--line)] bg-[var(--bg)] p-3"><span className="text-sm font-medium">Backend bridge</span><Badge color={systemHealthy ? 'emerald' : 'amber'}>{systemHealthy ? 'Backend connected' : 'Connecting'}</Badge></div>
          <div className="rounded-xl border border-[var(--line)] bg-[var(--bg)] p-3.5"><div className="flex flex-wrap items-center justify-between gap-2"><span className="text-sm font-medium">Market data</span><Badge color={system?.market_closed ? 'amber' : 'emerald'}>{system?.freshness_status ?? '—'}</Badge></div><p className="mt-2 text-xs leading-relaxed text-[var(--muted)]">{system?.freshness_warning ?? 'Waiting for completed-candle freshness…'}</p></div>
          <div className="grid grid-cols-3 gap-3">{[['Datasets', system?.datasets ?? '—'], ['Models', system?.models ?? '—'], ['Uptime', uptimeText]].map(([name, value]) => <div key={name} className="rounded-xl border border-[var(--line)] bg-[var(--bg)] p-3"><div className={label}>{name}</div><div className="mt-2 text-xl font-extrabold tabular-nums">{value}</div></div>)}</div>
          <div className="grid grid-cols-2 gap-3 border-t border-[var(--line)] pt-3 text-xs">{[['Schedule', automation?.schedule.expression ?? '—'], ['Next scan', automation?.schedule.next_run ? new Date(automation.schedule.next_run).toLocaleTimeString() : '—'], ['Active market', pairLabel], ['Scan coverage', 'all entry timeframes']].map(([name, value]) => <div key={name} className="min-w-0"><div className={label}>{name}</div><div className="mt-1 truncate text-[var(--muted)]">{value}</div></div>)}</div>
        </div></Panel>
        <Panel title="Backend policy" note="FROM /API/CONFIG" className="col-span-12 lg:col-span-7"><div className="grid gap-4 p-4 md:grid-cols-2"><div><div className={label}>Engine weights</div><div className="mt-3 space-y-3">{policyWeights.map(item => <div key={item.name}><div className="flex justify-between gap-2 text-xs"><span>{item.name}</span><span className="text-[var(--muted)]">{Math.round(item.weight * 100)}%</span></div><div className="mt-2 h-2.5 overflow-hidden rounded-full bg-[var(--line)]"><div className={`chart-grow h-full rounded-full ${item.bar}`} style={{ width: `${clamp(item.weight * 100, 0, 100)}%` }} /></div></div>)}</div></div><div><div className={label}>Risk limits</div><div className="mt-3 grid grid-cols-2 gap-3">{riskPolicy.map(([name, value]) => <div key={name} className="rounded-xl border border-[var(--line)] bg-[var(--bg)] p-3.5"><div className="text-xs text-[var(--muted)]">{name}</div><div className="mt-1 text-xl font-extrabold tabular-nums text-rose-300">{value}</div></div>)}</div></div></div><div className="border-t border-[var(--line)] px-4 py-4"><div className={label}>Take-profit ladder</div><div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">{tpPolicy.map(step => <div key={step.label} className="rounded-xl border border-[var(--line)] bg-[var(--bg)] p-3.5"><div className="flex items-center justify-between gap-2"><span className="text-sm font-medium">{step.label}</span><Badge color="emerald">{step.ratio.toFixed(step.ratio % 1 ? 1 : 0)}R</Badge></div><div className="mt-2 text-xs text-[var(--muted)]">{Math.round(step.allocation * 100)}% · {step.instruction ?? 'ladder allocation'}</div></div>)}</div></div></Panel>
        <Panel title="Market coverage" note="BACKEND UNIVERSE" className="col-span-12 lg:col-span-5"><div className="space-y-3 p-4"><div className="grid grid-cols-3 gap-3">{[['Pairs', pairs.length], ['Entry TFs', entryTfOptions.length], ['Bias TFs', biasTfOptions.length]].map(([name, value]) => <div key={name} className="rounded-xl border border-[var(--line)] bg-[var(--bg)] p-3.5"><div className={label}>{name}</div><div className="mt-2 text-2xl font-extrabold tabular-nums text-sky-300">{value}</div></div>)}</div><div><div className={label}>Fixed SL bands</div><div className="mt-2 flex flex-wrap gap-2">{configuredStopPairs.map(code => <Badge key={code} color="emerald">{labels[code] ?? code}</Badge>)}{!configuredStopPairs.length && <span className="text-xs text-[var(--muted)]">Waiting for backend SL policy…</span>}</div></div><div><div className={label}>ATR-scaled crypto stops</div><div className="mt-2 flex flex-wrap gap-2">{atrScaledStopPairs.map(code => <Badge key={code} color="violet">{labels[code] ?? code}</Badge>)}{!atrScaledStopPairs.length && <span className="text-xs text-[var(--muted)]">None configured.</span>}</div></div><div><div className={label}>Pending SL bands</div><div className="mt-2 flex flex-wrap gap-2">{blockedStopPairs.map(code => <Badge key={code} color="amber">{labels[code] ?? code}</Badge>)}{!blockedStopPairs.length && <span className="text-xs text-[var(--muted)]">No blocked pairs reported.</span>}</div></div><div className="border-t border-[var(--line)] pt-3 text-xs leading-relaxed text-[var(--muted)]">Stop unit: <span className="text-[var(--text)]">{config?.stop_unit ?? 'native points'}</span>. Gold uses a display-only relabel of <span className="text-[var(--text)]">1 pip = {config?.display_pip_sizes?.XAU_USD ?? 0.1} price</span>; native risk math is unchanged.</div></div></Panel>
        <Panel title="Data integrity + alerts" note="REFERENCE GUARDRAILS" className="col-span-12"><div className="grid gap-3 p-4 md:grid-cols-3"><div className="rounded-xl border border-[var(--line)] bg-[var(--bg)] p-4"><div className={label}>Candle integrity</div><p className="mt-2 text-xs leading-relaxed text-[var(--muted)]">Cached candles render while analysis refreshes. Sync every 60s; BTC, ETH, and SOL update 24/7. Indicators use the latest 600 completed bars. Open or synthetic candles are excluded. Last close: <span className="text-[var(--text)]">{freshnessText}</span>.</p></div><div className="rounded-xl border border-[var(--line)] bg-[var(--bg)] p-4"><div className={label}>Alert routes</div><p className="mt-2 text-xs leading-relaxed text-[var(--muted)]">Browser: <span className={automation?.alerts.browser ? 'text-emerald-400' : 'text-amber-300'}>{automation?.alerts.browser ? 'available' : 'unavailable'}</span> · Telegram: <span className={automation?.alerts.telegram ? 'text-emerald-400' : 'text-amber-300'}>{automation?.alerts.telegram ? 'configured' : 'not configured'}</span> · no orders.</p></div><div className="rounded-xl border border-[var(--line)] bg-[var(--bg)] p-4"><div className={label}>Local data</div><p className="mt-2 text-xs leading-relaxed text-[var(--muted)]">{journalNotes.length} practice note{journalNotes.length === 1 ? '' : 's'} saved on this device. Preferences stay on this device; no broker changes.</p></div></div><div className="flex flex-wrap items-center justify-between gap-3 border-t border-[var(--line)] px-4 py-3"><span className="text-xs text-[var(--muted)]">Reference-only workspace · backend completed candles only · no order execution</span><div className="flex gap-2"><button onClick={() => setPage('Journal')} className={`${button} border border-[var(--line)] text-xs`}>Open journal ↗</button><button onClick={() => setPage('Automation')} className={`${button} border border-[var(--line)] text-xs`}>Open automation ↗</button></div></div></Panel>
      </>}
      </div>
      <footer className="border-t border-[var(--line)] mt-6 py-4 flex flex-wrap gap-2 justify-between text-xs text-[var(--muted)]"><span className="flex gap-2 items-center"><span className="h-1.5 w-1.5 bg-pink-400 rounded-full" />Pipflow · backend practice intelligence</span><span>Reference only. No real-money orders.</span></footer>
    </main>
    <MobileNav page={page} signals={actionableCount} onNavigate={name => { setPage(name); setDrawer(false); window.scrollTo({ top: 0, behavior: 'smooth' }); }} onMore={() => setDrawer(true)} />
    {drawer && <Modal title="Workspace" close={() => setDrawer(false)}><div className="max-h-[70vh] overflow-y-auto">{renderSidebar(false)}</div></Modal>}
    {notifications && <Modal title="Alert settings" close={() => setNotifications(false)}>
      <div className="mb-4 flex items-center gap-3 rounded-xl border border-pink-400/15 bg-pink-400/[.04] p-3"><span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-pink-400/10 text-pink-300"><Icon name="bell" className="!h-5 !w-5" /></span><div><div className="text-sm font-semibold">Practice alerts</div><div className="mt-0.5 text-xs text-[var(--muted)]">Reference signals · no orders placed</div></div></div>
      {scanDataMode === 'offline_snapshot' && <p className="mb-3 rounded-lg border border-amber-400/20 bg-amber-400/5 p-3 text-xs text-amber-200">Scheduled scan snapshot · browser alerts paused because these results are not live. Data from {fmtTime(scanSnapshotAt)}.</p>}
      <div className="space-y-2.5">
        <div className="flex items-center justify-between gap-3 rounded-xl border border-[var(--line)] bg-[var(--bg)] p-3.5"><div className="flex min-w-0 items-center gap-3"><span className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-lg ${notificationPermission === 'granted' ? 'bg-emerald-400/10 text-emerald-300' : 'bg-[var(--hover)] text-[var(--muted)]'}`}><Icon name="bell" /></span><div className="min-w-0"><div className="text-sm font-semibold">Allow browser notifications</div><div className="mt-0.5 text-xs text-[var(--muted)]">{notificationPermission === 'granted' ? 'Permission allowed' : notificationPermission === 'denied' ? 'Blocked in browser settings' : notificationPermission === 'unsupported' ? 'Not supported in this browser' : 'Ask this browser for permission'}</div></div></div><button type="button" disabled={notificationPermission === 'granted' || notificationPermission === 'unsupported' || notificationPermission === 'denied'} onClick={() => void allowBrowserNotifications()} aria-label={notificationPermission === 'granted' ? 'Browser notifications allowed' : notificationPermission === 'denied' ? 'Browser notifications blocked in browser settings' : notificationPermission === 'unsupported' ? 'Browser notifications unavailable' : 'Allow browser notifications'} title={notificationPermission === 'granted' ? 'Browser notifications allowed' : notificationPermission === 'denied' ? 'Change notification permission in browser site settings' : notificationPermission === 'unsupported' ? 'Notifications are not supported' : 'Allow browser notifications'} className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-full border transition-all duration-200 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-pink-400/70 disabled:cursor-default ${notificationPermission === 'granted' ? 'border-emerald-400/25 bg-emerald-400/10 text-emerald-300' : notificationPermission === 'denied' || notificationPermission === 'unsupported' ? 'border-[var(--line)] bg-[var(--hover)] text-[var(--muted)] opacity-60' : 'border-pink-400/25 bg-pink-400/10 text-pink-200 hover:border-pink-300/50 hover:bg-pink-400/15 active:scale-95'}`}><Icon name={notificationPermission === 'granted' ? 'check' : 'bell'} /></button></div>
        <div className="flex items-center justify-between gap-3 rounded-xl border border-[var(--line)] bg-[var(--bg)] p-3.5"><div className="flex min-w-0 items-center gap-3"><span className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-lg ${browserAlerts ? 'bg-pink-400/10 text-pink-300' : 'bg-[var(--hover)] text-[var(--muted)]'}`}><Icon name="signal" /></span><div className="min-w-0"><div className="text-sm font-semibold">Best-signal alerts</div><div className="mt-0.5 text-xs text-[var(--muted)]">Ranked scans · all entry timeframes</div></div></div><button type="button" role="switch" aria-checked={browserAlerts} aria-label={browserAlerts ? 'Best-signal alerts on' : 'Best-signal alerts off'} onClick={() => void enableBrowserAlerts()} className={`group relative flex h-8 w-[52px] shrink-0 items-center rounded-full border p-1 transition-colors duration-200 ease-out focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-pink-400/70 focus-visible:ring-offset-2 focus-visible:ring-offset-[var(--panel)] ${browserAlerts ? 'border-pink-400/70 bg-pink-500/90' : 'border-[var(--line)] bg-[var(--hover)]'}`}><span className={`h-5 w-5 rounded-full bg-white shadow-[0_1px_4px_rgba(0,0,0,.28)] transition-transform duration-200 ease-out motion-reduce:transition-none ${browserAlerts ? 'translate-x-[20px]' : 'translate-x-0'}`} /></button></div>
      </div>
      {analysis?.news_lockout && <div className="mt-3 flex items-center gap-2 rounded-xl border border-amber-400/20 bg-amber-400/5 p-3"><Icon name="health" className="text-amber-300" /><span className="text-xs text-[var(--muted)]">{pairLabel} · News pause</span></div>}
      <div className="mt-5"><div className="mb-2 flex items-center justify-between"><span className={label}>Signals</span><Badge color={validSignals.length ? 'emerald' : 'gray'}>{validSignals.length}</Badge></div>{validSignals.slice(0, 3).map(row => <div key={`${row.pair}-best-alert`} className="flex items-start gap-3 border-t border-[var(--line)] py-3"><Icon name="signal" className="mt-1 text-violet-300" /><div className="min-w-0"><div className="text-sm font-medium">{row.label} · {row.signal}</div><p className="mt-0.5 text-xs text-[var(--muted)]">{row.verdict} · Smart {row.smartScore} · {row.bias}</p></div></div>)}{!validSignals.length && <p className="rounded-lg border border-dashed border-[var(--line)] px-3 py-3 text-center text-xs text-[var(--muted)]">None now</p>}</div>
      <button className={`${button} mt-4 w-full justify-center border border-[var(--line)]`} onClick={sendBestAlert}>Test</button>
    </Modal>}
    {modal && <Modal title={modal} close={() => setModal('')}>{modal === 'Candle intelligence' ? <>
      <div className="flex flex-wrap items-center gap-2"><Badge color="gray">Completed candle {selectedCandleIndex + 1} · {tfLabel(tf)}</Badge><Badge color={candleFeatures.length ? 'violet' : 'gray'}>{candleFeatures.length} feature{candleFeatures.length === 1 ? '' : 's'}</Badge><span className="text-xs text-[var(--muted)]">{selectedCandleRow?.timestamp_utc ?? 'awaiting candle'}</span></div>
      <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">{[['Open', selectedCandleRow?.open], ['High', selectedCandleRow?.high], ['Low', selectedCandleRow?.low], ['Close', selectedCandleRow?.close], ['Volume', selectedCandleRow?.volume], ['Spread', selectedCandleRow?.spread]].map(([key, value]) => <div key={String(key)} className="rounded-md border border-[var(--line)] bg-[var(--bg)] p-3"><div className={label}>{key}</div><div className="mt-1 text-sm">{typeof value === 'number' ? fmtPrice(value) : '—'}</div></div>)}</div>
      <div className="mt-5 border-t border-[var(--line)] pt-4">
        <div className="flex items-center justify-between gap-2"><div className={label}>Detected at this completed candle</div><Badge color="gray">backend flags</Badge></div>
        {candleFeatures.length ? <div className="mt-3 grid gap-2 sm:grid-cols-2">{candleFeatures.map((feature, i) => <div key={`${feature.kind}-${i}`} className="min-w-0 rounded-md border border-[var(--line)] p-3"><div className="flex items-start justify-between gap-2"><div className="min-w-0"><div className="text-sm font-medium">{feature.label}</div><div className="mt-1 text-xs leading-relaxed text-[var(--muted)]">{feature.detail}</div></div><Badge color={directionTone(feature.direction)}>{feature.direction}</Badge></div><div className="mt-2 text-[11px] text-[var(--muted)]">{feature.zone_low !== null && feature.zone_high !== null ? `Zone ${fmtPrice(feature.zone_low)} → ${fmtPrice(feature.zone_high)}` : feature.price !== null ? `Anchor ${fmtPrice(feature.price)}` : 'Backend reference level'}</div><button onClick={() => pinChartFeature(feature.overlay)} className={`${button} mt-3 w-full border border-[var(--line)] text-xs`}>Show {feature.overlay} on chart</button></div>)}</div> : <p className="mt-3 text-sm text-[var(--muted)]">No backend feature flag on this completed candle. It remains valid price-action reference data only.</p>}
      </div>
      <div className="mt-5 border-t border-[var(--line)] pt-4"><div className={label}>Context from completed candles</div><div className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-4">{([['EMA20', candleMetrics.ema_20], ['EMA50', candleMetrics.ema_50], ['EMA200', candleMetrics.ema_200], ['RSI', candleMetrics.rsi_14], ['ADX', candleMetrics.adx_14], ['ATR', candleMetrics.atr_14], ['Bias', candleMetrics.bias_score], ['Structure', candleMetrics.trend_structure]] as Array<[string, number | null | undefined]>).map(([key, value]) => <div key={String(key)} className="rounded-md border border-[var(--line)] bg-[var(--bg)] p-2"><div className={label}>{key}</div><div className="mt-1 text-xs">{value === null || value === undefined ? '—' : fmtPrice(value)}</div></div>)}</div>{selectedTrendline && <p className="mt-3 text-xs leading-relaxed text-[var(--muted)]">Selected straight line: <span className="text-violet-300">{selectedTrendline.label}</span> · {selectedTrendline.state} — {selectedTrendline.selection_reason}</p>}</div>
      <p className="mt-5 text-xs leading-relaxed text-[var(--muted)]">Backend completed candle from {pairLabel}. Feature flags use closed candles only. Reference analysis only; no order is submitted.</p>
    </> : <div className="space-y-4 text-[var(--muted)]"><p>1. Confirm higher-timeframe structure and an unmitigated zone.</p><p>2. Wait for a completed {tfLabel(tf)} candle aligned with the {tfLabel(biasTf)} bias.</p><p>3. Require at least 2R. Retry scalp if the selected style fails; otherwise HOLD.</p><p>4. Invalidate at the backend stop. No orders are submitted by this workspace.</p></div>}</Modal>}
    <TradingAssistant context={assistantContext} />
    {toast && <div role="status" className="fixed bottom-24 left-1/2 z-[60] flex w-max max-w-[92vw] -translate-x-1/2 items-center gap-3 rounded-lg border border-emerald-400/30 bg-[var(--panel)] px-4 py-3 text-sm shadow-2xl sm:px-5 sm:py-4 lg:bottom-5"><Icon name="check" className="text-emerald-400" />{toast}<button aria-label="Dismiss notification" onClick={() => setToast('')} className="min-h-11 min-w-11 flex items-center justify-center"><Icon name="close" /></button></div>}
  </div>;
}
