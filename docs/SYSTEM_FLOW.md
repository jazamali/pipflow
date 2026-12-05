# SokoSweep system flows

This document is the visual map of the agent. It complements `AGENTS.md` (rules),
`LIQUIDITY_ANALYSIS.md` (SMC definitions), and `DASHBOARD_INTEGRATION.md` (API wiring).

**How to read the diagrams:** blue nodes are external data, dark violet nodes are analysis
engines, amber diamonds are gates, and green nodes are safe outputs. Arrows are data flow, not
function calls. `final_decision` is the only verdict; engine scores and ML probabilities are
inputs to it. Every price level shown downstream comes from a completed candle.

> **Safety invariant:** the React dashboard is read-only. It renders `/api/*` data and
> never sends orders. Order placement exists only in `main.py --mode live_demo`, and live
> real-money endpoints stay blocked unless both `OANDA_ENV=live` and
> `ALLOW_LIVE_TRADING=yes` are explicitly set.

---

## 1. Architecture at a glance

```mermaid
flowchart TB
    subgraph SOURCES["01 · Data sources"]
        DUKA["Dukascopy<br/>5+ yr bulk history"]
        OANDA["OANDA v20 Practice<br/>completed candles + demo orders"]
        TD["Twelve Data<br/>close cross-check"]
        FRED["FRED<br/>rates · CPI · GDP · jobs"]
        FINN["Finnhub + RSS<br/>calendar · headlines"]
    end

    subgraph CORE["02 · Analysis core"]
        DM["data_manager.py<br/>Parquet / CSV + incremental sync"]
        TECH["technical_smc_engine.py<br/>EMA · RSI · MACD · ADX · FVG · OB · sweeps"]
        STRAT["strategy_engine.py<br/>phase + scalp/day/swing"]
        BIAS["bias_engine.py<br/>HTF bias · liquidity · POIs · entries"]
        FUND["fundamental_engine.py<br/>currency strength + news lockout"]
        SENT["sentiment_engine.py<br/>headline polarity"]
        ML["ml_engine.py<br/>LightGBM + XGBoost<br/>triple-barrier"]
    end

    subgraph DECIDE["03 · Decision + risk"]
        DEC["decision_engine.py<br/>weighted vote + confluence"]
        RR{"R:R >= 2:1?"}
        SCALP["scalp fallback<br/>recompute entry plan"]
        RISK["risk_manager.py<br/>1% sizing · staged TPs<br/>3/8/15% kill-switches"]
        EXEC["execution_engine.py<br/>OANDA practice only"]
    end

    subgraph OUT["04 · Outputs"]
        API["api_server.py<br/>same-origin JSON bridge"]
        UI["React dashboard<br/>9 responsive pages"]
        TEL["Telegram + browser PWA<br/>signals, TP alerts, errors"]
        DB["SQLite journal<br/>broker-closed demo trades"]
        REV["signal_review.py<br/>completed-candle signal grades<br/>causes + precision/recall"]
    end

    DUKA --> DM
    OANDA --> DM
    DM --> TD
    TD -->|"discrepancy > 0.05% → abort + alert"| TEL
    DM --> TECH --> STRAT --> BIAS
    DM --> ML
    FRED --> FUND
    FINN --> FUND
    FINN --> SENT
    TECH --> DEC
    FUND --> DEC
    SENT --> DEC
    ML --> DEC
    BIAS --> DEC
    DEC --> RR
    RR -->|"yes"| RISK
    RR -->|"no"| SCALP --> RISK
    RISK --> EXEC
    EXEC --> DB
    DEC -->|"snapshot final decision at completed reference bar"| REV
    DM -->|"later completed candles only"| REV
    REV --> ML
    DB --> ML
    DEC --> API --> UI
    REV --> API --> UI
    RISK --> API
    DEC --> TEL
    RISK --> TEL

    classDef source fill:#0ea5e9,stroke:#0369a1,color:#fff,stroke-width:1px;
    classDef core fill:#111a2b,stroke:#8b5cf6,color:#e2e8f0,stroke-width:1px;
    classDef gate fill:#f59e0b,stroke:#b45309,color:#0b1220,stroke-width:2px;
    classDef safe fill:#22c55e,stroke:#15803d,color:#052e16,stroke-width:1px;
    class DUKA,OANDA,TD,FRED,FINN source;
    class DM,TECH,STRAT,BIAS,FUND,SENT,ML,DEC,API,UI,REV core;
    class RR,SCALP gate;
    class RISK,EXEC,TEL,DB safe;
```

---

## 2. Timeframe roles

The agent evaluates each eligible `ENTRY` timeframe independently. Its technical score, ML
probabilities, chart, and price plan all use that candidate's completed candles and timeframe model;
the dashboard then selects the best finalized candidate across pairs/timeframes. `BIAS` supplies
the higher-timeframe directional vote, while `H1` supplies intermediate structure and POIs. The same
completed entry frame also produces `chart_guides`: EMA/trend-line series, S/R, ATR/OTE levels and structure
markers that the SVG chart draws as agent overlays. Every level is matched to its candle timestamp
before display, so the diagrams explain the backend decision instead of creating a new one.

```mermaid
flowchart LR
    subgraph ENTRY["ENTRY TF · chart + execution"]
        M5["<b>5m</b><br/>M5"]
        M15["<b>15m</b><br/>M15 · default"]
        H1E["<b>1H</b><br/>H1"]
    end

    subgraph MARKET["INTERMEDIATE MARKET MAP"]
        H1A["<b>1H</b><br/>structure + POIs"]
    end

    subgraph BIASL["BIAS TF · directional ladder"]
        H1B["<b>1H</b> · default"]
        H4["<b>4H</b>"]
        D1["<b>1D</b>"]
        W1["<b>1W</b>"]
    end

    M5 --> MERGE["_build_analysis()"]
    M15 --> MERGE
    H1E --> MERGE
    H1A --> MERGE
    H1B --> MERGE
    H4 --> MERGE
    D1 --> MERGE
    W1 --> MERGE

    MERGE --> CHART["candles · nearby POIs<br/>entry · SL · TP"]
    MERGE --> SCORE["entry-TF weighted score · ADX<br/>matching ML P(BUY/SELL/HOLD)"]
    MERGE --> DIRECTION["bias · confidence<br/>trend · liquidity state"]

    CHART --> PLAN["Entry plan card"]
    SCORE --> INTEL["Agent intelligence card"]
    DIRECTION --> BIASUI["Directional bias card"]

    classDef entry fill:#0ea5e9,stroke:#0369a1,color:#fff;
    classDef market fill:#8b5cf6,stroke:#6d28d9,color:#fff;
    classDef bias fill:#22c55e,stroke:#15803d,color:#052e16;
    class M5,M15,H1E entry;
    class H1A market;
    class H1B,H4,D1,W1 bias;
```

**API contract:** `/api/analysis?pair=XAU_USD&timeframe=M15&bias_timeframe=H4` (any `style`
query is ignored) returns `entry_timeframe: M15`, `analysis_timeframe: H1`,
`bias_timeframe: H4`, `style_mode: agent` and an `engine` plan with the selected style and
normalized stop, plus `timeframe_labels` so the UI always prints `15m / 1H / 4H`, never raw
enum names.

---

## 3. Decision, 2:1 gate, and scalp fallback

A directional vote is not enough to execute. The agent first selects scalp/day/swing from
market conditions, then keeps the stop inside EUR/USD-equivalent risk bands (scalp 10–17,
day 15–25, swing 25–45 pips) so the same cash loss maps across pairs and commodities.
The planned target must be at least twice the initial risk. If the selected style fails
the gate, the agent recomputes a scalp plan on the same entry candles. If that also fails,
the signal becomes `HOLD`. `decision_engine.finalize_decision()` is the only verdict.

Three precision rules keep the verdict honest:

- **Entry confirmation** reads the completed `entry_timeframe` candle. The higher-timeframe
  body close is still shown as bias evidence, but it cannot approve or veto the entry.
- **Native SL band** uses the entry-derived risk engine's `sl_points`. The bias-timeframe ATR
  stop remains part of the higher-timeframe map and never replaces the plan that sizes the trade.
- **Liquidity sweep** evidence counts a wick/back-inside close within the last three completed
  candles, matching the 1–3 candle stop-hunt definition instead of only the newest bar.

Neutral macro/sentiment feeds are weighted guides, not mandatory directional gates. A stale
timestamp during weekend/session closure is a `freshness_warning`, not a false disconnect and
not a reason to substitute an unclosed candle.

```mermaid
flowchart TD
    START(["Latest completed candle"]) --> STYLE["Agent selects scalp / day / swing"]
    STYLE --> ENGINES["Technical 40% + Fundamental 35% + Sentiment 25%"]
    ENGINES --> MLVOTE["ML triple-barrier probabilities"]
    MLVOTE --> CONF{"Score / ML / ADX / bias ≥ 2 / body / news clear?"}
    CONF -->|"no"| HOLD1["HOLD · final gates not met"]
    CONF -->|"yes"| PLAN["Build entry · SL · TP on ENTRY TF<br/>normalize SL to EU pips"]
    PLAN --> RR{"Reward / Risk >= 2?"}
    RR -->|"yes"| EXECUTE["BUY or SELL<br/>2:1 gate passed"]
    RR -->|"no"| SCALP["Recompute scalp plan"]
    SCALP --> SRR{"Scalp Reward / Risk >= 2?"}
    SRR -->|"yes"| SWITCH["Switch style to scalp<br/>keep directional vote"]
    SRR -->|"no"| HOLD2["HOLD · scalp fallback unavailable"]
    SWITCH --> EXECUTE
    HOLD1 --> ALERT["Signal alert + UI reason"]
    HOLD2 --> ALERT
    EXECUTE --> ALERT

    classDef ok fill:#22c55e,stroke:#15803d,color:#052e16;
    classDef bad fill:#f43f5e,stroke:#be123c,color:#fff;
    classDef decision fill:#f59e0b,stroke:#b45309,color:#0b1220;
    class EXECUTE,SWITCH ok;
    class HOLD1,HOLD2 bad;
    class CONF,RR,SRR decision;
```

Implemented in `_build_analysis()` (`main.py`) and `risk_manager.style_risk_plan()`.
The full gate list is returned by `decision.finalize_decision()` as `final_decision.checks`;
`/api/insights` mirrors those exact checks instead of inventing a technical-only verdict.
`risk_manager.calculate_position_size()` raises before any order when a caller supplies a
sub-2:1 multiplier pair.

---

## 4. Four-phase take-profit ladder

The broker-side TP is the final runner. The intermediate phases are management
instructions: de-risk, bank, bank, trail. Each level can raise a browser notification
from the dashboard, and Telegram receives a stage alert when a live/demo trade reaches it.

```mermaid
sequenceDiagram
    autonumber
    participant E as ExecutionEngine
    participant R as risk_manager
    participant T as TelegramNotifier
    participant UI as React dashboard
    participant P as Price feed

    E->>R: calculate_position_size(balance, entry, ATR, side)
    R-->>E: units · SL · final TP · 4-stage ladder
    E->>T: order filled + planned ladder

    rect rgba(34,197,94,.08)
        P-->>UI: new completed candle closes
        UI->>UI: compare last price with each TP level
        UI->>UI: if crossed and bell enabled → local notification
    end

    P-->>E: TP1 hit at 1:1
    E->>T: TP1 reached · de-risk 25%
    P-->>E: TP2 hit at 1:2
    E->>T: TP2 reached · bank 30%
    P-->>E: TP3 hit at 1:2.5
    E->>T: TP3 reached · bank 25%
    P-->>E: TP4 hit at 1:4
    E->>T: TP4 reached · trail final 20%
```

| Phase | Ratio | Allocation | Instruction |
|---|---:|---:|---|
| TP1 | 1.0R | 25% | De-risk; move stop toward break-even |
| TP2 | 2.0R | 30% | Bank into strength |
| TP3 | 2.5R | 25% | Bank into extension |
| TP4 | 4.0R | 20% | Trail the runner until structure breaks |

The allocation ratios are configured once in `config.TAKE_PROFIT_LADDER`, so Python risk
sizing, `/api/config`, chart lines, and the dashboard alert toggles cannot drift apart.

---

## 5. Signal review and learning loop

Every finalized reference signal is stored once at the latest completed reference bar. It is
graded only from **later completed candles**: reaching TP2 (at least 2R) before stop is a win; a
stop or a completed holding window without TP2 is a loss for signal accuracy. On time limit, the
reference R uses the final completed close and is not broker-realized PnL. A plan without an early
decisive barrier stays `PENDING` until the agent-style holding window has enough completed candles.
A blocked HOLD is scored counterfactually in a separate review category. The signal ledger is
separate from broker-closed demo trades and local notes; it records frozen entry-time confluence,
bias, probabilities and gates so outcomes can be compared by timeframe, bias and market phase.
These metrics do not automatically change live gates or start retraining. An explicit
`--mode retrain` may merge matured reference outcomes older than the one-day training quarantine
into candidate rows; only candidates that pass purged chronological validation can be promoted.

```mermaid
flowchart LR
    FINAL["finalize_decision()"] --> SNAP["_record_reference_signal()<br/>latest completed reference bar"]
    SNAP --> DB[("signal_outcomes.db<br/>one row per completed bar")]
    DB --> WAIT{"later completed candles<br/>available?"}
    WAIT -->|"early TP2 or SL"| GRADE["grade now"]
    WAIT -->|"style window complete, TP2 not reached"| EXPIRY["grade loss at time limit"]
    WAIT -->|"not enough bars"| PENDING["PENDING preview<br/>no result frozen"]
    PENDING --> WAIT
    GRADE --> OUTCOME{"outcome"}
    EXPIRY --> OUTCOME
    OUTCOME -->|"TP2 before SL"| RIGHT["BUY / SELL correct"]
    OUTCOME -->|"SL or time limit without TP2"| WRONG["loss + cause / prevention tags"]
    OUTCOME -->|"blocked HOLD"| HOLD["MISSED_2R or AVOIDED_SL / EXPIRY"]
    RIGHT --> METRICS["precision · recall · accuracy<br/>per pair · per style"]
    WRONG --> METRICS
    HOLD --> METRICS
    METRICS --> API["/api/signal-review<br/>Signals + Journal panels"]
    METRICS --> REVIEW["Journal review<br/>timeframe · bias · confluence · causes"]
    REVIEW -. "explicit retrain · outcomes older than 1 day" .-> RETRAIN["candidate training rows"]
    RETRAIN --> GATE["separate purged walk-forward validation"]
    GATE --> MODEL["production model<br/>never auto-promoted by one grade"]

    classDef good fill:#22c55e,stroke:#15803d,color:#052e16;
    classDef bad fill:#f43f5e,stroke:#be123c,color:#fff;
    classDef gate fill:#f59e0b,stroke:#b45309,color:#0b1220;
    class RIGHT,MODEL good;
    class WRONG bad;
    class WAIT,OUTCOME,GATE gate;
```

Passed directional calls also have a separate, refreshable reference stage view: TP1, TP2, TP3,
then TP4 are evaluated in order from subsequent completed candles. After TP1, the reference stop
moves to entry for later candles. TP2 remains the immutable BUY/SELL accuracy grade above; later
stages do not rewrite it. This tracker does not send broker orders or perform partial closes.
Same-candle stop/target ambiguity is resolved stop-first. Details are in
[`NEWS_AND_STAGED_TARGETS.md`](NEWS_AND_STAGED_TARGETS.md).

---

## 6. Machine-learning pipeline — corrected walk-forward design

Every arrow below is implemented. ML probabilities remain advisory evidence;
`finalize_decision()` is still the only final authority and no threshold was loosened.

```mermaid
flowchart LR
    C["completed candles only"] --> F["feature matrix<br/>technical + SMC + ICT"]
    F --> L["triple-barrier labels<br/>2.0 ATR TP / 1.5 ATR SL · 12 bars"]
    L --> Q["purged TimeSeriesSplit<br/>12-bar gap + censored tail"]
    Q --> E["LightGBM + XGBoost<br/>recency + balanced class weights"]
    E --> R["barrier R outcomes<br/>no one-bar return shortcut"]
    R --> CAL["out-of-fold Platt calibration<br/>Brier / ECE reliability"]
    CAL --> P["averaged BUY / HOLD / SELL<br/>probabilities"]
    P --> G["finalize_decision()<br/>ML >= 60% gate"]
    E --> SHAP["mean |SHAP| or booster gain<br/>top drivers"]
    R --> M["annualized OOS Sharpe + PF<br/>min trades + recency gate"]
    G --> M
    M --> PROMOTE["should_promote()<br/>train and retrain only"]

    classDef done fill:#22c55e,stroke:#15803d,color:#052e16;
    class C,F,L,Q,E,R,CAL,P,G,SHAP,M,PROMOTE done;
```

| Area | Status | What to know |
|---|---|---|
| Completed-candle discipline | Good | Ingest, features, inference and signal grading never use open bars. Censored tail bars and ambiguous double-stop paths are dropped. |
| Label definition | Good | ML-specific `2.0 ATR` TP / `1.5 ATR` SL constants are separate from the wider execution plan and the signal-review ladder. |
| No shuffled time series | Good | `TimeSeriesSplit` stays chronological with a purge gap equal to the label horizon; earlier test-fold tails are excluded from evaluation. |
| Ensemble mechanics | Good | LightGBM + XGBoost are both mandatory, class-aligned and averaged, with recency plus balanced class weights in folds and final fit. |
| OOS evaluation | Good | Strategy returns come from the barrier R path, Sharpe is annualized by timeframe, and no-loss profit factor is finite/capped. |
| Calibration | Good | A multinomial Platt calibrator is fitted on out-of-fold probabilities and validated on a later OOS slice; Brier and ECE are reported. |
| Explainability | Good | Mean absolute SHAP (booster-gain fallback) produces normalized feature drivers in `Models`, `/api/analysis`, `/api/insights` and the Overview panel. |
| Retrain chronology | Good | Historical and feedback rows merge by UTC timestamp with newest overlay winning; matured signal grades are quarantined for one day. |
| Promotion | Good | `should_promote()` gates both `--mode train` and `--mode retrain` on schema, sample size, Sharpe, profit factor and a non-stale OOS window. |
| Reference-signal boundary | Good | Signal grades feed review and optional retraining rows only; one grade never promotes a model and never becomes a broker trade. |

ML probabilities are advisory. A promoted artifact means the walk-forward evidence passed the
configured gate, not that live trading has been enabled by the dashboard or signal paths.

---

## 7. Kill-switch state machine

```mermaid
stateDiagram-v2
    [*] --> Armed: equity baseline
    Armed --> DailyPause: daily drawdown >= 3%
    Armed --> WeeklyPause: weekly drawdown >= 8%
    Armed --> Halted: total drawdown >= 15%
    DailyPause --> Armed: after 24h
    WeeklyPause --> Armed: next week
    Halted --> [*]: manual review + restart
    Armed --> Armed: can_trade() true
    DailyPause --> DailyPause: can_trade() false
    WeeklyPause --> WeeklyPause: can_trade() false
```

---

## 8. Dashboard request flow

```mermaid
sequenceDiagram
    autonumber
    participant U as User
    participant A as App.tsx
    participant V as Vite proxy :8443
    participant S as api_server.py :8000
    participant C as stale-while-revalidate cache
    participant D as completed-candle store

    U->>A: choose asset · ENTRY · BIAS · black/white theme
    par chart data
        A->>V: GET /api/candles?pair&timeframe
        V->>S: forward same-origin /api request
        S->>C: candles key
        C-->>S: cached completed candles
        S-->>A: OHLCV array
        A->>A: render chart immediately
    and decision data
        A->>V: GET /api/analysis?pair&timeframe&bias_timeframe
        V->>S: forward same-origin /api request
        S->>S: agent selects style + normalized stop
        S->>C: lookup key incl. bias timeframe
        alt cache fresh
            C-->>S: payload
        else cache stale
            C-->>S: previous payload immediately
            S->>S: rebuild in background
        end
        S->>D: read completed candles only
        S-->>A: JSON with final_decision + engine + TP ladder
    end
    A->>A: header candles ready → analysis loading → Backend connected
    A-->>U: chart first, then engine-selected plan, intelligence, bias
```

Startup runs a `cache-warmup` thread that seeds candles, featured-pair analysis and partial
`/api/signals` rows after each pair. A non-default bias scan (`H4`/`D1`/`W1`) builds its real rows
on first request instead of caching a transient empty list. A separate `market-sync` thread advances
completed candles every 60s. Closed instruments pause during the provider's weekend closure; BTC
keeps syncing from Twelve Data's real 24/7 completed-candle series using absolute UTC boundaries.
No open, synthetic or invented bar is used. Read-path indicators are bounded to
`config.READ_LOOKBACK_BARS = 600` completed bars, while training/backtesting keep the full archive.

No key, account ID, or bot token crosses this boundary. The UI only knows the data it
receives from the bridge; the bridge is the only process holding secrets from `.env`.

---

## 9. Validation checklist

```bash
./venv/bin/python -m compileall -q .
./venv/bin/python -m pytest -q

cd dashboard
pnpm exec tsc --noEmit
pnpm build
```

Backend baseline: `54 passed`. Frontend typecheck/build require Node 22 (`pnpm exec tsc --noEmit`,
`pnpm build`); run them whenever the Node toolchain is available before publishing a bundle.

Browser matrix: **390×844**, **768×1024**, **1440×900**. Verify the chart is the first
section, the **How the model decided** panel follows it with decision path, feature influences,
advisory suggestion and correctness counters, `5m / 15m / 1H` entry labels and
`1H / 4H / 1D / 1W` bias labels are visible,
all nine pages open, there is no manual style dropdown, black/white theme toggles recolor
panels and candles, the visible verdict matches `final_decision.signal`, TP rows show actual
R steps and structural anchors, the aside lower cards are reachable after the page list,
automatic polling updates without a manual refresh, notification opt-in works, the header
stays pinned at `top: 0`, and there is no horizontal overflow or console error.

Load-speed check: the completed-candle chart should paint before the analysis payload.
Typical observed values are chart `~1.17s` and backend connected `~1.21s`. During provider
closure, `market_closed` is healthy context and must not be reported as a sync failure.
