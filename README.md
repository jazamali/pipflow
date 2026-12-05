# PipFlow

PipFlow is a liquidity-aware AI Forex trading and market-analysis agent. It reacts to completed market evidence and presents conditional signals with explicit invalidation levels.

## Quick start (Kali Linux)

```bash
cd ~/projects/forex-bot
cp .env.example .env           # fill in free API keys
./venv/bin/python -m pip install -r requirements.txt
./venv/bin/python main.py --mode init_history
./venv/bin/python main.py --mode backtest --pair EUR_USD --timeframe H1
./venv/bin/python main.py --mode scan --style auto --entry-timeframe M15 --bias-timeframe H4
./scripts/start_all.sh start                  # API + built dashboard on :8000
```

### One-command runtime

```bash
./scripts/start_all.sh start        # API + dashboard (one origin) on :8000
./scripts/start_all.sh status       # pids, health, scan readiness
./scripts/start_all.sh restart      # stop and start again
./scripts/start_all.sh stop
./scripts/start_all.sh logs api     # or: logs dashboard
./scripts/start_all.sh doctor       # venv, models, history, Node, ports
```

Pass `--dev` to also run Vite on `:8443` (hot reload; requires Node, or a local
Node at `/tmp/opencode/node/bin`). Pass `--offline` to skip provider calls.
`SOKOSWEEP_API_HOST=0.0.0.0` exposes the read-only dashboard on the LAN.

Economic news lockout and sequential completed-candle target review rules are documented in
[`docs/NEWS_AND_STAGED_TARGETS.md`](docs/NEWS_AND_STAGED_TARGETS.md).
PID files live in `run/`, logs in `logs/`, and the last scan cache in
`data/cache/signals.json` so restarts never block the dashboard.

`--no-news` forces neutral fundamental/sentiment scores. `SOKOSWEEP_OFFLINE=1` disables all provider calls (no network); data is generated deterministically for development. Storage is Parquet when `pyarrow` is installed, with an automatic CSV fallback otherwise.

## Modes

| Mode | Purpose |
|---|---|
| `init_history` | Download (or generate synthetic) Parquet history |
| `train` | Train LightGBM + XGBoost with walk-forward validation |
| `backtest` | Simulate trades on out-of-sample bars |
| `signal` | Latest completed candle → Telegram signal, no execution |
| `scan` | Scan all configured instruments × 3 entry timeframes, alert only actionable signals |
| `live_demo` | Signal + OANDA practice order, risk-guarded; stores the exact feature snapshot |
| `journal_sync` | Match broker-closed demo trades to stored plans and write verified outcomes to SQLite |
| `retrain` | Retrain all pairs with historical bars plus verified broker and matured reference outcomes; promote only better models |

The dashboard's **Journal** page is for finalized BUY/SELL reference signals graded against later
completed candles. TP2 (at least 2R) before stop is a win; a stop or a completed holding window
without TP2 is a loss for signal accuracy. Pending calls remain pending until their recorded
holding window completes. These signal grades, frozen confluence/bias evidence, and cause tags are
separate from broker-closed trades and local notes. Time-limit R is a completed-close reference
estimate, not broker PnL. Signal review does not automatically change decision gates or start
retraining. An explicit `--mode retrain` may use matured signal outcomes older than the one-day
training quarantine; candidates still require purged walk-forward validation before promotion.

## Adaptive trading styles

Use `--style auto|scalp|day|swing` (default `auto`). `strategy_engine.py` classifies the market as accumulation, markup, distribution, markdown, or range, then applies ICT / Smart Money checks (BOS, ChoCH, equal highs/lows, premium–discount, OTE, Wyckoff spring/SOS/LPS, FVG, order blocks, RSI peak/trough divergence, distance to recent peaks/troughs in ATR) and selects:

| Style | Timeframe | SL / TP (ATR) | Min score | Min ADX | Max hold |
|---|---|---|---|---|---|
| Scalp | M5, M15 | 0.8 / 1.6 | 65 | 24 | 8 bars |
| Day | M15, H1 | 1.2 / 2.4 | 68 | 22 | 24 bars |
| Swing | H1, H4 | 1.8 / 4.0 | 70 | 18 | 96 bars |

```bash
./venv/bin/python main.py --mode scan --style auto        # all pairs, M5 + M15 + H1
./venv/bin/python main.py --mode signal --pair XAU_USD --style scalp
./venv/bin/python main.py --mode backtest --pair EUR_USD --style swing
./venv/bin/python -m unittest discover -s tests -v
```

## How signal selection works

The scan evaluates every configured pair on each configured entry timeframe (`M5`, `M15`, and
`H1`). Every pair/timeframe candidate uses its own latest completed candle, technical features,
and matching model. Higher timeframes supply the structural map and potential target zones; the
entry timeframe supplies the trigger. DXY contributes to directional bias but cannot trigger an
entry by itself. The dashboard ranks finalized candidates and counts only actionable BUY/SELL
calls as valid signals; HOLD/watch rows do not count. See `docs/LIQUIDITY_ANALYSIS.md` for the
structure and liquidity definitions.

```mermaid
flowchart TD
    C["Completed candles for pair and entry TF"] --> MAP["Build HTF bias map<br/>H1 / H4 / D1 / W1 structure and POIs"]
    MAP --> CAND["Score this pair / entry TF<br/>technical + macro + sentiment + ML"]
    CAND --> PROPOSE{"Directional proposal?"}
    PROPOSE -->|"No"| HOLD["HOLD<br/>no qualified direction"]
    PROPOSE -->|"BUY / SELL"| GATES["Check completed entry candle<br/>directional close + aligned BOS / ChoCH / sweep-reclaim"]
    GATES --> POI["Require tap and rejection<br/>of aligned higher-TF FVG / OB"]
    POI --> OTHER["Check bias quality and alignment<br/>news lockout · ML · ADX · data freshness"]
    OTHER --> RISK["Validate native stop<br/>and TP2 >= 2R"]
    RISK --> PASS{"All required gates pass?"}
    PASS -->|"No"| HOLD
    PASS -->|"Yes"| READY["Actionable BUY / SELL<br/>entry, invalidation, targets, timestamp"]
    HOLD --> RANK["Rank all pair / timeframe rows"]
    READY --> RANK
    RANK --> UI["Dashboard shows best-ranked row<br/>and all scan rows"]
```

### Entry confirmation and final gates

`technical_smc_engine.py` and `strategy_engine.py` calculate sweeps, BOS, ChoCH,
displacement, FVGs, and other completed-candle features. For an actionable direction, the
latest completed entry candle must now also show a direction-aligned BOS, ChoCH, or
sweep/reclaim. A wick alone does not satisfy a sweep/reclaim because the sweep feature
requires the close back inside the prior range. This trigger is in addition to the existing
entry-candle direction check and the required tap/rejection of an aligned higher-timeframe
FVG or order block. A lower-timeframe trigger cannot replace the higher-timeframe map.

The final decision remains the only authority. Required checks include the agent-selected
style, technical score, style-specific ADX, ML probability, news lockout, minimum independent
bias factors, bias alignment, entry-candle direction, the new structure/liquidity trigger,
higher-timeframe POI rejection, valid native stop, and minimum 2:1 reward/risk. Fundamental
and headline sentiment remain weighted context rather than independent hard vetoes.
`finalize_decision()` returns HOLD if any applicable required check fails.

BTC, ETH, and SOL are continuous markets. Their actionable signals now require a fresh
completed candle with a valid timestamp. A stale or unknown crypto candle fails that gate.
Non-crypto freshness is still reported with its warning because a closed market can naturally
leave the last completed candle older than the active-session threshold.

### Ranking and displayed market data

The dashboard ranks the scan rows using its confluence score and promotes backend-actionable
rows in that ranking. **BEST RANKED** means the highest dashboard rank. A HOLD row is still a
watch candidate, not a trade signal. Only backend-finalized BUY/SELL rows count as valid
signals and contribute to the Signals sidebar count. The Smart move feed contains every
returned scan row, including NAS100 and the crypto pairs, and selecting a row opens its pair
and entry timeframe for review.

Each scan row carries the close and timestamp for its own entry timeframe. For example, an H1
row shows the latest completed H1 close, not an M15 quote. The All markets table shows the
candle timestamp beside the timeframe. Actionable entry, stop, and TP levels are only published
after all required gates pass. HOLD rows may have conditional watch levels, which the UI labels
as watch-only and not actionable.

### Journal and trigger outcome measurement

Every signal snapshot stores its decision, feature vector, and entry-time evidence. Signal
review grades only from later completed candles. A directional call is counted correct when
TP2 reaches at least 2R before the original stop within the style's holding window. Stop or
window expiry without TP2 counts as a signal-grade loss. These are reference outcomes, not
broker fills or realized PnL.

The Journal now reports matured win counts and win rates for calls whose frozen feature
snapshot contained BOS, ChoCH, or sweep/reclaim evidence. A call can contain more than one
trigger, so these groups overlap. The figures are descriptive and require adequate samples
before they can support a rule change. They do not automatically change thresholds or promote
a model. `--mode retrain` remains separate and subject to chronological, purged validation.

### Targets and broker execution boundary

The analytical ladder is TP1 1R / 25%, TP2 2R / 30%, TP3 2.5R / 25%, and TP4 4R / 20%.
Signal review evaluates reference stages in sequence from later completed candles. TP1 moves
the **reference** stop to entry for later review candles. This is not live broker-side partial
close or stop management. The current OANDA order path attaches its broker stop and TP2 to the
trade. The dashboard's staged review and browser alerts must not be interpreted as broker
execution or position reconciliation. Only `--mode live_demo` can submit an OANDA order, and
the default target remains the practice environment.

```mermaid
sequenceDiagram
    participant Scan as Completed-candle scan
    participant Gate as finalize_decision()
    participant UI as Dashboard
    participant Journal as Signal review
    participant Broker as OANDA practice
    Scan->>Gate: Pair / entry TF evidence, HTF map, levels, timestamp
    Gate-->>UI: Actionable BUY/SELL or HOLD plus passed/failed gates
    UI->>UI: Rank rows, mark the best row, and count actionable BUY/SELL calls
    Gate->>Journal: Freeze signal-time features and decision
    Journal->>Journal: Grade with later completed candles
    Journal-->>UI: TP2 outcome, reference R, trigger-group metrics
    Scan->>Broker: No order from scan or dashboard
    Note over UI,Broker: Only explicit live_demo mode submits orders. Reference stages do not manage broker positions.
```

Dashboard assets include Gold (`XAU_USD`), EUR/USD (`EUR_USD`), Bitcoin (`BTC_USD`),
Ethereum (`ETH_USD`), Solana (`SOL_USD`), NAS100 (`NAS100_USD`), and the other configured FX
pairs. Crypto uses completed Twelve Data candles and ATR-scaled native-point stops; fractional
units respect the configured risk cap. You can feed reference CSV files via
`data/reference/{NAME}.csv` (a `close` column is required).

## Dashboard (React prototype)

1. Generate the prototype from `docs/FIGMA_DASHBOARD_PROMPT.md` and unzip it into `dashboard/`.
2. Start everything: `./scripts/start_all.sh start` → `http://127.0.0.1:8000/`.
   The Python bridge serves `dashboard/dist` and `/api/*` from the same origin.
3. For hot reload, run `./scripts/start_all.sh restart --dev` and open `http://127.0.0.1:8443/`;
   Vite proxies `/api` to the bridge.
4. Follow `docs/DASHBOARD_INTEGRATION.md`; the React client is already connected to the API.
5. The chart is the first section, with `ENTRY` and `BIAS` timeframe selectors in the header.

## Free infrastructure

OANDA v20 Practice (market data/execution), Dukascopy (bulk history), Twelve Data (price cross-check), FRED (macro), Finnhub + RSS (news/calendar), Telegram (alerts), GitHub Actions (four-hour scan and hourly monitor), Parquet + SQLite (storage).

The hosted dashboard uses a Cloudflare Worker at [`https://pipflow.jazamali.workers.dev`](https://pipflow.jazamali.workers.dev). It serves the authenticated React app and snapshot-backed read-only API. GitHub Actions runs the Python scan every four hours at minute 7 UTC, commits fresh JSON snapshots, and the repository push triggers the Worker build/deploy. The practice-position monitor runs hourly at minute 20. The Worker does not run Python; per-candle chart analysis and live Python API routes require the local bridge or a separately hosted Python service. See [`docs/FREE_DEPLOYMENT.md`](docs/FREE_DEPLOYMENT.md) for the deployed architecture and setup.

The dashboard reports the snapshot service as connected when the Worker is responding, while identifying market data as scheduled. The System Health page shows snapshot time and freshness; stale actionable rows are changed to HOLD. A successful Worker deployment alone does not mean a fresh scan succeeded. GitHub Actions needs repository secrets `OANDA_API_KEY`, `OANDA_ACCOUNT_ID`, `TWELVEDATA_API_KEY`, `FINNHUB_API_KEY`, `TELEGRAM_BOT_TOKEN`, and `TELEGRAM_CHAT_ID` (FRED is optional). Never commit these credentials. GitHub schedule starts may be delayed, and Actions cache is best-effort storage rather than a durable database.

## Safety

- `OANDA_ENV=practice` by default; live trading requires `ALLOW_LIVE_TRADING=yes` explicitly.
- Secrets come only from `.env` / GitHub Secrets.
- Only completed candles (`complete=True`) are ever used.
- Every module is verified with `./venv/bin/python -m py_compile <file.py>`.
