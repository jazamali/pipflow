# Figma prompt — SokoSweep institutional trading dashboard

Copy everything in the block below into Figma Make / Figma AI (or any AI UI builder that can
export React code), generate the design, then download the ZIP into this project root. I will
wire it to `api_server.py` afterwards.

```text
Build a production-quality React + TypeScript + Vite dashboard prototype for an AI forex trading
agent called SokoSweep. Export a complete downloadable ZIP with package.json, src/, components,
 Tailwind CSS config, and a README. Use lucide-react icons, framer-motion for smooth animations,
 recharts or lightweight-charts for charts, and next-themes-style dark/light mode with a polished
 toggle. Must be fast: skeleton loaders, memoized components, no blocking requests. Responsive from
 1280px desktop down to tablet; mobile keeps the shared aside as a collapsible drawer.

BRAND / VISUAL LANGUAGE
- Name: SokoSweep (tagline: "soko = market, sweep = liquidity sweep"). Institutional fintech feel.
- Dark theme: true black #000000 background and panels, borders rgba(255,255,255,.10),
  accents: emerald #22C55E (bullish), rose #F43F5E (bearish), amber #F59E0B (neutral/warning),
  violet #8B5CF6 (AI/ML). Light theme is a clean white #FFFFFF equivalent with the same accents.
  The toggle is instant, persists to localStorage, and recolours charts/tooltips as well as panels.
- Typography: Inter or Geist; tabular numerals for prices; subtle glassmorphism, no neon overload.
- Micro-interactions: hover lifts, animated number counters, signal badge pulse, smooth panel
  transitions, and a thin progress line while backend data loads. Respect prefers-reduced-motion.

SHARED SHELL (must be real shared components, not duplicated per page)
1. SharedHeader (sticky, full width):
   - SokoSweep logo + live status dot (green = backend connected, amber = connecting).
     Never show simulated or offline data when the bridge is unreachable.
   - Pair dropdown with all 8 configured markets: EUR/USD, GBP/USD, USD/JPY, AUD/USD,
     USD/CHF, Gold (XAU_USD), Bitcoin (BTC_USD), Ethereum (ETH_USD), Solana (SOL_USD), and NAS100 (NAS100_USD). The watchlist
     highlights the featured markets. Selecting a pair updates the whole page.
   - No style selector: a compact `Agent decides` badge explains that the backend chooses
     scalp/day/swing. Show 1H as the fixed market-analysis TF. Entry/bias selectors belong
     to the chart panel.
   - News-lockout / risk kill-switch indicator, theme toggle (sun/moon with animation), refresh button.
2. SharedAside (collapsible sidebar, shared across every page):
   - Sticky brand header showing `SokoSweep` with the connected dot and a close control on mobile.
   - All nine pages grouped under MONITOR / AUTOMATE, with active-page highlight.
   - Watchlist of all 8 pairs with BUY/SELL/HOLD badges and bias + bias-timeframe labels.
   - Currencies grid (two columns) showing symbol, label, bias abbreviation and signal for every pair.
   - DXY reference card showing its bias and the note "DXY modifies EUR/USD and commodity bias".
   - System pulse and practice-equity cards placed after the page list, with aligned stats and
     daily/weekly/total drawdown meters at 3% / 8% / 15%.
   - Sticky footer: "Reference-only workspace · backend completed candles only · no order execution."

PAGES / CONTENT
A. Overview (default page):
   - The smooth-flowing candlestick chart must be the first, largest section at the top.
   - "How the model decided" panel immediately after the chart: four responsive cards for
     decision path (completed candles, 2.0/1.5 ATR barriers, purged walk-forward, OOF calibration),
     top normalized feature influences, advisory suggestion vs final decision, and correctness
     measures (OOS Sharpe/PF/F1/Brier/ECE plus reference-signal precision/recall/accuracy).
     Label it advisory; never dress it as an order ticket or promotion trigger.
   - Final-decision hero card: large final BUY/SELL/HOLD badge with pulse, weighted score gauge (0-100),
     agent-selected style + market phase chips, ADX, the decision summary, failed gates, ML bars,
     and the normalized EU-pip-equivalent stop.
   - Engine breakdown row: weights read from `/api/config`; Technical/SMC, Fundamental and Sentiment
     as animated bars. ML, news, bias, liquidity, body close and R:R are shown as explicit gates.
   - Bias card: bias label + confidence ring, trend description, trend-line state, liquidity state
     ("liquidity already taken" vs "going for liquidity") with an icon and colour.
   - Entry plan card: Entry / SL / primary TP2 target in tabular numerals, mandatory 2:1 R:R badge,
     normalized stop shown as EU-pip-equivalent and pair-pip distance, 1% risk note, and four staged
     TP rows (25% / 30% / 25% / 20%) with a notification bell. Each row shows real R distance from
     entry, step from the previous TP and the structural anchor (swing, candle close/open, POI or
     ATR plan). Final runner stays ≥ 2R. If entry is null show
     "No setup — wait for POI confluence" with a calm empty state.
   - Nearest POI table: kind, price, distance in ATR, strength bar.

B. Live Charts:
   - Candlestick chart with volume, timeframe and asset switchers, crosshair, and overlays toggles:
     FVG rectangles, order-block rectangles, support/resistance lines, EMA stack, one backend-selected
     straight trend line, structure markers, liquidity targets, ATR/OTE bands, and the full
     entry/SL/TP ladder.
   - Backend geometry drives every overlay: EMA series, the single selected `trendline` endpoints,
     support/resistance, ATR and OTE bands, and sweep/BOS/ChoCH/displacement markers arrive in
     `analysis.chart_guides`. The rolling `trend_up` / `trend_down` arrays stay as bias evidence but
     are not drawn. TP levels point below entry for SELL plans and above entry for BUY plans; no
     level is invented on the client.
   - Chart header focus bar: `All` (checkbox overlays), `Starred` (only star-pinned overlays) and
     `Clean` (price action only). Star buttons sit on each overlay chip, a `Labels` switch hides
     annotation text, and both choices persist locally. This reduces crowding without hiding
     backend evidence from the guide panel.
   - Small DXY comparison sparkline beside EUR/USD, with a caption that DXY is used as bias input.
   - Watchlist mini-charts for Gold, BTC, NAS100.

C. Liquidity Map:
   - Vertical price ladder visual: current price in centre, prior highs/lows marked as
     "buy-side liquidity" above and "sell-side liquidity" below; equal highs/lows highlighted.
   - A clearly worded status strip: "Already swept" vs "Likely next target" with distance in ATR.
   - Market-phase strip: accumulation → markup → distribution → markdown with active stage lit.

D. Signals:
   - Table of all 24 pair/timeframe rows: pair, TF, style, bias, phase, signal, score, top ML
     probability, reasons preview; sortable and filterable; action rows glow for actionable signals.
   - "Passed-signal review" panel: precision/recall/accuracy, TP2-before-stop grades, missed 2R
     and clean-avoid counts, plus one cause and one prevention step per graded reference bar.
   - "Scan all" button.

E. Journal:
   - Center the page on finalized BUY/SELL reference-signal outcomes from later completed candles.
   - Count a signal as a win only when TP2 (at least 2R) is reached before stop. Count a stop or a
     completed holding window without TP2 as a loss; keep signals pending until the recorded
     style-specific window completes. Label time-limit R as a completed-close reference estimate,
     never broker-realized PnL.
   - Show signal time, market/entry timeframe, frozen call and HTF bias, entry/SL/TP2, result/R,
     MFE/MAE, confluence and cause/prevention evidence. Expand to inspect the immutable
     decision-time snapshot and replay its original signal candle on the chart.
   - Summarize win rate and outcomes by timeframe, week, and frozen bias/alignment. Keep pending
     calls out of accuracy and keep blocked HOLD counterfactuals separate from BUY/SELL history.
   - Keep broker-closed execution records and the equity curve out of Journal. Local practice
     notes may remain separate and must not be presented as signal outcomes or trades.
   - Explain that matured signal outcomes can enter an explicit retraining run after the configured
     quarantine; this page itself never changes gates, retrains, or promotes a model.

F. Settings:
   - Read-only display of risk limits, engine weights, data sources, and API base URL.
   - Explicit notice: "Practice environment by default; live trading needs ALLOW_LIVE_TRADING=yes".

DATA / WIRING (do not invent endpoints; use exactly these, with automatic polling every 5-15s)
- GET /api/health -> {status, service, time}
- GET /api/config -> {pairs, featured_pairs, labels, timeframes, entry_timeframes, analysis_timeframes, bias_timeframes, timeframe_labels, defaults, min_risk_reward, min_bias_factors, style_pip_bands, benchmark_pair, take_profit_ladder, styles: ['auto'], style_mode: 'agent', reference, weights, risk}
- GET /api/analysis?pair=XAU_USD&timeframe=M15&bias_timeframe=H4&no_news=0 (style query ignored; agent chooses it)
- GET /api/signals?bias_timeframe=H1 (same shape minus candles, plus top-level bias, confidence, liquidity_state, trend, entry, stop_loss, take_profit aliases)
- GET /api/candles?pair=XAU_USD&timeframe=M15&limit=200
- GET /api/signal-review?limit=200 -> {grading, metrics, rows, cause_counts, evaluated_at, note}
Response shape for /api/analysis (also used by /api/signals minus `candles`):
{
  pair, label, timeframe, entry_timeframe, analysis_timeframe, bias_timeframe,
  timeframe_labels, style, style_mode: 'agent', engine: {style, selection, selection_reason,
    sl_eu_pips, sl_pips, pip_band_eu, risk_reward, pip_value_usd, benchmark_risk_usd},
  phase, signal, should_trade, score,
  technical, fundamental, sentiment,
  probabilities: {BUY, SELL, HOLD}, reasons: string[],
  model: {available, note, feature_schema_version, label_rule: {tp_atr, sl_atr, horizon},
    oos_sharpe, oos_profit_factor, oos_trades, oos_window: {start, end},
    metrics: {f1, brier_score, ece, calibration_validated, ...}, calibrated, feature_drivers: [{feature, influence}]},
  model_decision: {suggested, confidence, threshold, gate_passed, used_in_final, method, note},
  model_feature_drivers: [{feature, influence}],
  final_decision: {signal, verdict, summary, actionable, failed_gates, checks, evidence, raw},
  analysis: {
    bias, confidence, score, trend, trendline, liquidity_state, phase, reference_bias,
    support, resistance, entry, stop_loss, take_profit,
    risk_reward, take_profit_ladder: [{label, ratio, planned_ratio, step_r, allocation, instruction, price, basis}],
    style_fallback,
    pois: [{kind, price, distance_atr, strength, role, timeframe, zone_low, zone_high}],
    chart_guides: {
      timeframe, source: 'completed entry candles', completed_only: true,
      lookback_bars, timestamps: [UTC ISO], series: {ema_20, ema_50, ema_200, trend_up, trend_down, rsi_14},
      levels: {support, resistance, equilibrium, atr_upper, atr_lower, ote_bull_low, ote_bull_high,
        ote_bear_low, ote_bear_high, ema_20, ema_50, ema_200, rsi_14},
      markers: [{bar, timestamp, kind, label, direction, detail, price}],
      trendline: null | {kind: 'up'|'down', label, state, direction, selection_reason,
        geometry_reason, start: {bar, timestamp, price}, end: {bar, timestamp, price},
        slope_per_bar, slope_label, bars, source},
      candle_features: {[UTC ISO]: {timestamp, metrics: {...},
        features: [{kind, label, direction, detail, overlay, price, zone_low, zone_high}]}}
    },
    reasons: string[]
  },
  candles: [{timestamp_utc, open, high, low, close, volume, spread}],
  server_time
}
Use the typed `getJson` helper in `App.tsx` with these endpoints and `AbortController`-based
polling. Keep candles and analysis requests independent so the chart paints first; show
`—`/loading text instead of synthetic data when the bridge is unreachable. All money values use
`toLocaleString` with 5 decimals; all percentages use one decimal. No API keys in the frontend.

ACCEPTANCE CRITERIA
- Shared header and aside are used by every page; the header carries the icon-only brand mark,
  pair tabs, an `Agent decides` badge and compact utility icons. The full `SokoSweep` wordmark
  and `AI market intelligence` tagline appear once, in the aside. Timeframe selectors sit in the chart panel.
- Theme toggle switches true black ↔ white smoothly, including candles/tooltips, and persists to localStorage.
- The chart is the first section on Overview. Its toolbar owns ENTRY 5m/15m/1H and
  BIAS 1H/4H/1D/1W; switching pair or timeframes paints cached completed candles first, then
  loads the analysis payload in the background. Style is never a user choice.
- The chart-only loading state is `Loading backend completed candles…`; once candles are ready
  but analysis is still refreshing, the status reads `candles ready · analysis loading`.
- Market pages refresh themselves automatically (5s analysis/candles, 10–15s scans/status);
  no manual refresh is required, and pair switching uses prefetched responses.
- The final decision card shows every backend gate and never substitutes a technical-only signal.
- Bias check, liquidity taken/to-take, trend, POIs, FVG, order block, support/resistance,
  trend-line retest/obeying, accumulation phase, and entry/SL/TP are all visible somewhere.
- TP rows show real R distance and structural anchor from completed candles only.
- Charts show candles + backend overlays with distinct colours: blue EMA/entry, amber S/R and ATR,
  violet higher-timeframe zones, green bullish guides/targets, and rose bearish guides/stops.
- The chart draws only the one backend-selected straight trend line (never a bent per-bar polyline
  or both candidates). The Live Charts agent guide explains that line's slope, state and selection
  reason, plus the EMA stack, OTE range, route and present/absent bias factors; the app shell has no
  layout shift and the header stays pinned.
- Chart navigation exposes zoom in/out, reset, cursor-anchored wheel zoom, Shift+wheel scroll,
  ArrowLeft/ArrowRight and PageUp/PageDown scrolling, drag panning, a full-window minimap navigator
  and a hover crosshair over the same completed-candle series; zoom never changes the data source.
  A compact RSI(14) subchart marks only backend-flagged divergences.
- Clicking any completed candle in the loaded 600-bar window highlights it and opens a feature detail
  panel with backend flags, context metrics and one-click `Show <overlay> on chart` buttons that pin
  only that feature. The watchlist shows 24-bar mini-charts and the bias card shows a DXY sparkline.
- Market closure is shown as `market_closed` context, never as a disconnect or sync failure.
- Code is clean, typed, commented, and lives in `dashboard/` at the project root.
```

## After you download

1. Unzip the download into `/home/g33k/projects/forex-bot/dashboard/` so that
   `dashboard/package.json` exists.
2. Tell me it is in place. I will run `npm install`, add the API proxy if needed, and verify the
   React app against `api_server.py`.
3. Start the bridge with `./venv/bin/python api_server.py --port 8000` and the frontend with
   `npm run dev -- --host 0.0.0.0`. See `docs/DASHBOARD_INTEGRATION.md`.
