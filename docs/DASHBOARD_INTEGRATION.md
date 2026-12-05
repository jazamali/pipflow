# Dashboard integration (React dashboard ↔ SokoSweep)

The React dashboard in `dashboard/` is wired to the Python JSON bridge in `api_server.py`.
It uses same-origin `/api/*` requests through the Vite proxy, so the browser never sees
API keys, account IDs, or secrets. For visual flow diagrams, see `docs/SYSTEM_FLOW.md`.

## Hosted deployment mode

The public dashboard at [`https://pipflow.jazamali.workers.dev`](https://pipflow.jazamali.workers.dev)
currently runs in **scheduled snapshot mode**. The Cloudflare Worker serves the authenticated
dashboard and snapshot-backed endpoints; GitHub Actions runs the Python scan every four hours,
commits generated JSON, and the commit triggers a Worker deployment. The dashboard should report
**Snapshot service connected · market data updates on schedule** when these routes are responding.
That status means the Worker is reachable; it does not mean the Python engine is continuously
running or that the saved candles are fresh. System Health shows snapshot time and freshness, and
the Worker converts stale actionable scan rows to HOLD.

In hosted snapshot mode, `/api/signals`, `/api/config`, `/api/health`, `/api/system`,
`/api/automation`, `/api/performance`, and `/api/signal-review` are served from snapshots.
`/api/analysis` and `/api/candles` require Python computation and are unavailable from the hosted
Worker until a separately reachable Python API is deployed. For per-candle live analysis, use the
local bridge below or host the Python API with a public HTTPS origin and secure proxy credentials.
Do not configure `127.0.0.1` as the Worker API origin: that points to the visitor's machine.
Deployment, required GitHub secrets, schedules, and verification steps are in
[`FREE_DEPLOYMENT.md`](FREE_DEPLOYMENT.md).

## 1. Layout

```text
forex-bot/
├── api_server.py
├── main.py
├── bias_engine.py
├── docs/...
└── dashboard/
    ├── index.html
    ├── vite.config.ts
    ├── public/
    │   ├── manifest.webmanifest
    │   ├── sw.js
    │   └── icons/
    └── src/
        ├── App.tsx
        ├── index.css
        ├── main.tsx
        └── vite-env.d.ts
```

All dashboard screens live in `dashboard/src/App.tsx`; global styling and theme tokens live in
`dashboard/src/index.css`. The Figma export is the frontend source of truth.

## 2. Start the Python bridge

```bash
cd ~/projects/forex-bot
./venv/bin/python api_server.py --port 8000
```

Secrets are read from `.env`; the bridge must stay in `OANDA_ENV=practice` for the dashboard.
`SOKOSWEEP_OFFLINE=1` is only for isolated local tests and must not be used for live-signal review.
The dashboard always remains in practice/analysis mode and never places orders.

The process starts two daemon threads:

- `cache-warmup` seeds candles, default-timeframe analysis and progressive scan results.
- `market-sync` advances completed candles on a bounded cadence while the market is open.

Keep this process running for near-live freshness. An hourly cron job alone is too slow.

Health check:

```bash
curl http://127.0.0.1:8000/api/health
curl 'http://127.0.0.1:8000/api/analysis?pair=XAU_USD&timeframe=M15&bias_timeframe=H4'
curl 'http://127.0.0.1:8000/api/signals?bias_timeframe=H1'
```

## 3. Start the React dashboard

The Python bridge serves `dashboard/dist` and `/api/*` on one origin, so the
shortest path is:

```bash
./scripts/start_all.sh start          # http://127.0.0.1:8000/
./scripts/start_all.sh status
```

For hot reload (requires Node):

```bash
./scripts/start_all.sh restart --dev  # http://127.0.0.1:8443/
```

Manual equivalent:

```bash
cd dashboard
export PATH=/tmp/opencode/node/bin:$PATH
pnpm install
pnpm dev --host 0.0.0.0 --port 8443
```

`vite.config.ts` proxies `/api` to `http://127.0.0.1:8000` for both dev and preview.
Override it with `SOKOSWEEP_API_TARGET` if the bridge runs elsewhere. The last scan
is persisted at `data/cache/signals.json`, so restarts serve the watchlist instantly
while the background scan refreshes it.

## 4. Theme

The shell is true black/white. `App.tsx` drives CSS variables (`--bg`, `--panel`, `--line`,
`--text`, `--muted`, `--hover`) from the `light` state, and the choice persists in
`localStorage.soko-theme`. The SVG candle renderer reads the same variables, so wicks, bodies,
grid, labels and overlays change together. There is no chart-library theme to keep in sync.

## 5. Live endpoints

| Endpoint | UI consumer | Purpose |
|---|---|---|
| `/api/health` | header connection dot | bridge availability |
| `/api/config` | chart toolbar, watchlist, Settings | pairs, labels, entry/analysis/bias timeframes, labels, 2:1 gate, TP ladder, weights, risk limits |
| `/api/analysis?pair=&timeframe=&bias_timeframe=&no_news=0` | Overview, Charts, Liquidity | full signal, agent-selected style plan, role-aware timeframes, final decision gates, bias evidence, SMC POIs, completed-candle `chart_guides`, `dxy_reference` sparkline series, entry/SL/TP, normalized EU-pip stop, R:R, staged TP ladder, advisory `model`, `model_decision` and `model_feature_drivers` |
| `/api/signals?bias_timeframe=&no_news=0` | Signals, watchlist, alerts | all pair/entry-timeframe setups using the selected bias TF |
| `/api/candles?pair=&timeframe=&limit=` | charts | completed OHLCV candles for the selected **entry** TF |
| `/api/performance` | System Health execution summary | verified broker-closed practice trades and metrics; not the Journal's signal-outcome history |
| `/api/signal-review?limit=200` | Signals, Journal | graded reference signals, cause/prevention tags, precision/recall/accuracy, never broker trades |
| `/api/insights?pair=&timeframe=&bias_timeframe=&no_news=0` | Overview, Intelligence, candle modal | final-decision playbook, engine drivers, exact `final_decision.checks`, scenarios, plus advisory model explanation and normalized feature drivers |
| `/api/system` | System Health, aside pulse | uptime, data freshness, model count, subsystem scores |
| `/api/automation?bias_timeframe=&no_news=0` | Automation | schedule, coverage, pipeline, actionable setups, kill-switches |

Any `style` query parameter is ignored: `main._build_analysis()` forces `auto`, so the backend
alone picks scalp/day/swing. `engine` reports the chosen style, reason, EUR/USD-equivalent stop,
pair-pip stop, normalized band and cash-risk equivalent. Final UI verdicts come from
`final_decision`, never from the technical score alone.
The finalizer preserves an explicit HOLD from `decision.decide()`; it never recreates a BUY/SELL
from a score after ADX, ML-probability or news checks rejected the proposal. For directional
setups, ADX must exceed the selected style's minimum and the completed entry candle must close in
the proposed direction.

When a row is not actionable, `analysis.entry`, `analysis.stop_loss` and `analysis.take_profit`
stay `null`. A separate `analysis.reference_plan` may carry conditional levels for the HOLD. For
M15 entries, it is published only when the entry-timeframe M15 has a fresh, unmitigated FVG/OB
aligned with the selected bias and the H1 market map confirms that direction. The entry is the
M15 zone midpoint; stale data or missing confluence leaves the reference plan empty. Other entry
timeframes use the nearest aligned POI at or better than the last completed close. Stops use the
configured native-point ATR band and TP2 is exact 2R. `entry_type` is `REFERENCE_WATCH` and
`reference_only` is `true`. This display-only object never feeds `final_decision`, execution,
valid-signal lists or the recommended setup.

All analysis uses completed candles. News lockout and bias vetoes are reflected in the payloads.
`main._build_analysis()` snapshots every final decision at the latest completed reference bar into
`data/journal/signal_outcomes.db`. `/api/signal-review` grades those snapshots later from newer
completed candles only. A BUY/SELL is a signal win when TP2 (at least 2R) is reached before the
stop; a stop or a completed style-specific holding window without TP2 is a signal loss. The latter
is displayed as `LOSS · TP2 NOT REACHED`; its reference R uses the final completed close and is not
broker PnL. A plan without an early decisive TP/SL stays `PENDING` until its holding window has
enough later completed candles. Cause and prevention tags use the frozen final gates and later
completed-candle path. The Journal page focuses on this signal history, entry-time confluence,
timeframe and bias comparisons, and replaying the original signal candle. It does not show the
broker-closed trade ledger or equity curve. Those broker records remain separate in the backend
and System Health execution summary. Signal grades do not automatically change live gates or
start retraining. An explicit `./venv/bin/python main.py --mode retrain` can merge matured
reference-signal rows older than the one-day training quarantine into candidate training data;
promotion still requires purged chronological validation and a production-model comparison.
The Overview **How the model decided** panel combines `analysis.model` (label rule, purged OOS
metrics, calibration, SHAP/gain drivers) with `analysis.model_decision` and the separate
`/api/signal-review` correctness counters. It never changes gates or places an order.
`timeframe` is the **entry** timeframe (`M5`/`M15`/`H1`), and that candidate's technical score
and ML probabilities use the matching completed-candle frame and model. `H1` supplies intermediate
market structure; `bias_timeframe` selects `H1`/`H4`/`D1`/`W1`. The shared header keeps the icon-only brand mark,
pair tabs, an `Agent decides` badge and utility icons; the full wordmark/tagline live in the
aside once. The Overview/Live Charts panel owns the Entry TF and Bias TF selectors so the chart
and its decision gates stay in one focused workspace.

## Chart overlay contract

`analysis.chart_guides` is built by `main._chart_guides()` from the same completed entry-candle
frame used for inference. It carries timestamped EMA20/50/200, support/resistance, equilibrium, ATR
and OTE levels, and completed-candle structure markers for sweeps, BOS, ChoCH, displacement, equal
highs/lows, springs and RSI divergences. The rolling `trend_up` / `trend_down` series remain in the
payload as bias evidence, but the chart no longer draws them as a bent polyline. Instead the backend
selects one `trendline`: a single straight least-squares segment fitted to 30 completed lows for
support or 30 completed highs for resistance. Its label states the measured slope (`Rising`,
`Falling` or `Flat`), so a falling support line is never called ascending. It chooses by broken
close, retest/obey, touch, then structure/EMA stack, and ships two timestamped endpoints, slope,
state, `selection_reason` and `geometry_reason`. The client matches timestamps (not array positions)
to `/api/candles` before drawing, so an old payload cannot shift a line onto the wrong bar.
`completed_only: true` is part of the contract; no open or synthetic bar is accepted.

The chart renders role-ranked FVG/order-block rectangles, support/resistance guides, the single
selected straight trend line, structure markers, ATR/OTE bands, the EMA stack, and the complete
backend TP ladder. Blue is entry/EMA, amber is S/R and ATR, violet is a higher-timeframe zone,
green is a bullish guide or target, and rose is a bearish guide, stop or downside target. TP prices
come from the backend ladder, so a SELL plan's TP1–TP4 are drawn below entry without any
client-side guessing. The Live Charts panel shows that one chosen line with its slope/state and a
short reason, plus the EMA stack, OTE range, agent route and present/absent bias evidence behind the
map. Hovering the line reveals the same explanation without crowding the chart.

The chart header has a client-side focus bar: `All` uses the overlay checkboxes, `Starred` renders
only starred overlays, and `Clean` hides every overlay while keeping candles and the last completed
close. Stars pin a feature for `Starred` mode and auto-enable it in `All`; the `Labels` switch hides
annotation text without removing lines, zones or markers. Selections persist in `localStorage`
(`soko-chart-overlays`, `soko-chart-stars`, `soko-chart-focus`, `soko-chart-labels`). Clicking a POI
row pins that feature and switches to `Starred`, so one zone can be inspected without the full map.
This is pure view filtering: it never changes backend scoring, gates, candles or TP math.

The chart loads up to `config.READ_LOOKBACK_BARS` (600) completed candles, but starts with the latest
70 visible. The `View` controls zoom from 20 to 300 bars; mouse-wheel zoom is anchored under the
cursor, Shift+wheel scrolls horizontally, ArrowLeft/ArrowRight move one bar, PageUp/PageDown move
about 80% of the visible window, and click-drag panning or the full-window navigator (minimap)
scrolls through older candles. `Reset` returns to the latest 70. Hovering shows a crosshair with the
exact price/time; dragging never opens the candle dialog. All visible candles remain
backend-completed — zooming and panning only change the window, never the data source. A compact
RSI(14) subchart reads the same guide series and marks only backend-flagged bullish/bearish
divergences on completed candles.

Each `chart_guides.candle_features[timestamp]` snapshot is derived from the same completed entry
candle used for inference and now covers the full loaded window (up to 600 bars), so candles reached
by panning or the navigator open the same feature cards as the newest bar. Clicking a candle
highlights it, shows its backend feature flags, context metrics and the selected straight trendline
explanation, and offers one-click `Show <overlay> on chart` buttons. Each button pins only that
feature and switches to `Starred` view; no client-side flag or price is invented. The Overview bias
card renders the `analysis.dxy_reference` sparkline from Twelve Data or `data/reference/DXY.csv`,
and the watchlist draws 24-bar mini-charts from the signal scan; both stay reference-only.

`analysis.take_profit_ladder` is anchored to completed-candle swing highs/lows, body
closes/opens and POIs. Each level reports actual `ratio` from entry, `planned_ratio`, `step_r`
from the previous target and `basis`; the displayed primary target is TP2 and the final runner
is never below `min_risk_reward`. No unclosed candle contributes to a level. `Practice` means the
OANDA demo environment: data and signals stay dynamic, but no real-money order can be placed
without an explicit live override.

## 6. Performance and responsiveness

The first load is chart-first and never waits for the full 24-scan analysis before painting:

1. `App.tsx` calls `/api/candles` and `/api/analysis` **in parallel**.
2. `/api/candles` resolves from seeded cache and renders the completed-candle SVG.
3. `/api/analysis` refreshes in the background; the header moves from
   `loading candles` → `candles ready · analysis loading` → `Backend connected`.
4. The page subtitle shows `loading backend completed candles…` only while candles are
   genuinely pending. It does not show that message while analysis alone is refreshing.

Backend cache behavior:

- Startup `cache-warmup` seeds:
  - candles for every configured pair at the default entry timeframe,
  - full analysis for featured pairs first (`FEATURED_PAIRS`, then the rest),
  - `/api/signals` **partial results after each pair**, so the watchlist fills progressively.
- `/api/analysis`, `/api/signals`, `/api/candles` and `/api/automation` use
  stale-while-revalidate: a previous payload is served immediately while a fresh payload is
  rebuilt off the request path. List endpoints return `[]` only while their very first scan is
  still warming; the client retries those briefly.
- Individual analyses, candles, insights and system checks use a 10s TTL cache. FRED, economic
  calendar, RSS headlines and DXY/reference quotes have their own provider caches, so a wide
  scan does not repeat the same network call 24 times.
- Promoted model artifacts are loaded once and reused; inference never retrains inside a
  dashboard poll. Artifacts carry purged OOS metrics, out-of-fold calibration and feature drivers.

Read-path work is deliberately bounded:

- `config.READ_LOOKBACK_BARS = 600` completed bars are used for read-path indicators, ML
  inference and style scoring. This is enough to warm EMA200 and all SMC/ICT lookbacks.
- Training, backtesting and retraining still use the **full** historical archive.
- FRED, calendar and Finnhub request timeouts are 8s; failed feeds are cached briefly instead
  of being retried on every poll.
- A Finnhub `403` on the economic calendar means the key lacks that entitlement. Use
  `FINNHUB_CALENDAR_API_KEY` for a calendar-enabled key; the denial is reported as a decision-check
  note and never creates a false `NEWS_LOCKOUT`.

Measured on the current workspace:

```text
browser loading state:      ~1.06s
completed-candle chart:     ~1.17s
backend connected:          ~1.21s

warm /api/candles:          ~0.005s
warm /api/analysis:         ~0.012s – 0.030s
warm /api/signals:          ~0.023s
warm /api/system:           ~0.88s
```

Layout and rendering:

- Viewport targets remain `390×844`, `768×1024` and `1440×900`; the header stays pinned.
- Tables and charts scroll inside their panels instead of widening the page.
- Motion respects `prefers-reduced-motion`.
- The production bundle is served from `dashboard/dist`; `/api/*` is never cached by the service worker.

## 7. Data freshness and near-live accuracy

Completed candles only means the newest decision input is always one full bar behind live price:

| Entry TF | Maximum honest lag | Use |
|---|---:|---|
| `M5` | ~5 minutes | closest safe decision cadence |
| `M15` | ~15 minutes | balanced default |
| `H1` | ~60 minutes | slowest, highest confirmation |

To get as close to live as the rule allows:

1. Keep `api_server.py` running continuously, not only through the hourly GitHub Action.
2. Use `M5` entry with `H1` bias when you need the freshest completed bar.
3. Keep `data_manager.SYNC_TTL_SECONDS = 60` during active market. Lowering it to `30` is
   possible but doubles provider polling.
4. Keep the 10s analysis cache; it is negligible beside a completed M5 bar.
5. `BTC_USD`, `ETH_USD`, and `SOL_USD` are in `config.CONTINUOUS_PAIRS`. They keep syncing through
   the forex weekend from Twelve Data's real 24/7 completed-candle series. No open, synthetic or
   invented bar is stored. Crypto stops are scaled from each instrument's completed-candle ATR.
   M5/M15/H1/H4 use absolute UTC boundaries; D1 and W1 drop the current still-open bar, and any
   old OANDA-aligned weekly history is rebuilt from the 24/7 primary feed.
6. Closed instruments (Forex, Gold, NAS100) pause provider sync during the weekend window. Their
   last timestamp is labelled `market_closed`, never “fresh” and never replaced with an unclosed candle.
7. Freshness uses the completed bar's timeframe: a just-closed M15 bar is already ~15m old by
   timestamp, so the threshold is scaled instead of mislabelling every normal completed bar stale.
8. System Health and analysis use the newest dataset's own pair/timeframe freshness rules, so a
   live BTC feed through the weekend is not reported as a closed-market failure.
9. A live broker quote may be displayed as a separate reference, but entry, SL, TP, R math,
   ML inference and `finalize_decision()` must wait for the candle close.

After a closed instrument's market reopens, sync completed candles and confirm freshness is
`fresh` rather than `market_closed`/`stale`, then consider walk-forward retraining. Never
substitute an open candle to make the dashboard appear faster.

## 8. PWA and notifications

- `public/manifest.webmanifest` makes the dashboard installable.
- `public/sw.js` caches the app shell only; it never caches `/api/*` responses.
- The bell menu lets the user opt into local browser notifications (“Allow access”).
- Notifications are persisted locally and triggered only for actionable practice signals.
- The Entry plan card lets the user enable/disable an alert for each TP phase independently.
  When a completed candle crosses a selected level, the browser raises a local notification.
- Telegram stage alerts are emitted by `TelegramNotifier.send_take_profit_alert()` for
  live/demo trades; the browser never sends Telegram messages itself.
- Periodic sync is requested where supported; unsupported browsers simply skip it.
- Telegram status is read from the bridge as configuration only; no bot token reaches the browser.

## 9. Validation

```bash
./venv/bin/python -m compileall -q .
./venv/bin/python -m pytest -q

cd dashboard
pnpm exec tsc --noEmit
pnpm build
```

Backend baseline: `54 passed`. Frontend typecheck/build require Node 22 (`pnpm exec tsc --noEmit`,
`pnpm build`); run them whenever the Node toolchain is available before publishing a bundle.

Browser checks should cover `390×844`, `768×1024` and `1440×900`: chart-first Overview,
the **How the model decided** panel after the chart (decision path, influences, suggestion,
correctness), navigation menu opening, all nine pages, asset/ENTRY/BIAS switches, no manual
style control, black/white theme toggle, chart click intelligence, notification opt-in, TP
alert toggles, sticky header at `top: 0`, no horizontal overflow, and zero console warnings or errors.
Confirm `final_decision` drives the visible verdict and `engine.sl_eu_pips` matches the
displayed normalized stop.

Load-speed check: the completed-candle SVG should appear before the full analysis payload.
Typical observed values are chart `~1.17s` and backend connected `~1.21s`. If the chart sits on
`Loading backend completed candles…`, check `/api/candles` and the `cache-warmup` thread.

## 10. Troubleshooting

| Symptom | Fix |
|---|---|
| Header stays on `Backend connecting` | Start the bridge on port 8000; Vite proxies `/api` to it |
| Chart shows `Loading backend completed candles…` | Check `/api/candles`; the chart should normally resolve from warm cache |
| `candles ready · analysis loading` persists | First analysis is still warming; later polls are near-instant |
| `/api/signals` briefly returns `[]` | Startup scan is still seeding partial rows; the client retries automatically |
| Last crypto candle is old during weekend | Check `TWELVEDATA_API_KEY`; BTC, ETH, and SOL use the 24/7 completed-candle feed |
| Last Gold/Forex candle is old during weekend | Expected `market_closed`; sync resumes when the provider reopens |
| `unknown pair` | Pair must come from `/api/config` → `pairs` |
| Synthetic candles | You are in offline mode or history was generated; provide real keys and run `init_history` |
| NAS100 candles missing | Dukascopy has no NAS100 series; enable OANDA incremental sync or feed a CSV |
| Notification switch disabled | Browser support is missing or permission was blocked in site settings |
