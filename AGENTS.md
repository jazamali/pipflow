# SokoSweep — Ultimate Institutional AI Forex Trading Agent Specification

> **SokoSweep** = `soko` (Swahili: market) + `sweep` (liquidity sweep) — a liquidity-aware AI Forex trading agent.

## 1. System Mission & Execution Rules
- **Role:** Build and maintain a modular, institutional-grade AI Forex Trading & Signal Agent that combines Technical/Smart-Money Analysis, Fundamental Macro Scoring, NLP News Sentiment, Machine Learning, Risk Management, and Continuous Retraining.
- **Market Principle:** **React to the market, never predict it.** Every signal, score, ML probability, and level must be derived from completed market evidence (price action, structure, liquidity, volatility, macro/sentiment context). Do not present outputs as forecasts; present them as conditional reactions to confirmed candles and invalidation levels.
- **Environment:** Always use the isolated Python virtual environment (`./venv/bin/python`).
- **Zero-Cost & Safety Constraints:**
  - Default strictly to `OANDA_ENV=practice` (demo). Never target live real-money endpoints unless explicitly overridden by the user.
  - Load all secrets (`OANDA_API_KEY`, `OANDA_ACCOUNT_ID`, `TWELVEDATA_API_KEY`, `FINNHUB_API_KEY`, `FRED_API_KEY`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`) via `python-dotenv` from `.env`. Never hardcode keys.
  - Never use unclosed candles (`complete=False`) for training, feature calculation, or live trade inference.
  - Verify every created or modified Python module with `./venv/bin/python -m py_compile <file.py>`.

---

## 2. Project Directory & Module Blueprint
```text
forex-bot/
├── AGENTS.md                     # This master specification & rulebook
├── config.py                     # Central settings, pairs, weights, risk limits
├── data_manager.py               # Historical download + incremental live candle syncing
├── technical_smc_engine.py       # Technical indicators + Smart Money / Liquidity detection
├── strategy_engine.py            # Scalp/day/swing selection + ICT/Wyckoff/peak-confluence scoring
├── bias_engine.py                # Bias check, DXY reference, liquidity map, POIs, trend lines, entries
├── api_server.py                 # Read-only JSON bridge for the React dashboard
├── fundamental_engine.py         # FRED macro data + Economic Calendar + Currency Strength Score
├── sentiment_engine.py           # Finnhub/RSS financial news NLP sentiment scoring
├── ml_engine.py                  # LightGBM + XGBoost Triple-Barrier predictor & retraining loop
├── decision_engine.py            # Weighted voting + confluence & manipulation filter
├── risk_manager.py               # ATR position sizing, SL/TP, and drawdown kill-switches
├── execution_engine.py           # OANDA v20 demo order execution & position monitor
├── performance_tracker.py        # Trade journal, metrics (Sharpe, Win Rate, PF), & feedback loop
├── telegram_notifier.py          # Rich Telegram alerts, daily summaries, and error notifications
├── main.py                       # CLI orchestrator (--mode init_history|train|backtest|signal|live_demo|retrain)
├── data/
│   ├── historical/               # Standardized Parquet files ({PAIR}_{TF}.parquet)
│   └── journal/                  # SQLite/CSV trade logs & feature snapshots for retraining
├── models/                       # Serialized ML models (.joblib) & historical regime stats (.json)
└── .github/workflows/bot.yml     # Free scheduled GitHub Actions cloud runner
```

---

## 3. Layer-by-Layer Architecture Specifications

### Layer 1: Data Collection & Incremental Historical Database (`data_manager.py`)
- **Pairs & Timeframes:** Support the configured FX, metals, indices, and crypto instruments, including `BTC_USD`, `ETH_USD`, and `SOL_USD`, across the configured completed-candle timeframes.
- **Standardized Schema:** Every dataset must use UTC timestamps and exact lowercase columns:
  `['timestamp_utc', 'open', 'high', 'low', 'close', 'volume', 'spread']`
- **Initial Bulk History:** Download 5+ years of clean historical data using `dukascopy-python` into `data/historical/{PAIR}_{TF}.parquet`.
- **Incremental Live Sync Algorithm:**
  1. Load existing Parquet file and read the latest `timestamp_utc`.
  2. Fetch ONLY newer completed candles (`complete=True`) from **OANDA v20 Practice API**.
  3. Cross-verify the latest close price against **Twelve Data API** (abort run and alert via Telegram if discrepancy > `0.05%`).
  4. Append missing candles, deduplicate by `timestamp_utc`, validate no `NaN` values, and save back to Parquet.

### Layer 2A: Technical & Smart Money / Liquidity Engine (`technical_smc_engine.py`)
- **Classic Trend, Momentum & Volatility (`ta` library):**
  - EMAs (`EMA20`, `EMA50`, `EMA100`, `EMA200`) and EMA slopes.
  - Momentum: `RSI(14)`, `MACD`, `Stochastic`, `CCI`, and `ADX(14)` (trend quality filter `ADX > 25`).
  - Volatility: `ATR(14)`, Bollinger Band width (compression vs. breakout expansion), and rolling ATR Z-score.
- **Institutional Liquidity & Manipulation Detection (SMC):**
  - **Multi-Timeframe Levels:** Daily, Weekly, and Monthly Highs/Lows + Supply/Demand zones.
  - **Liquidity Sweeps (Stop Hunts):** Flag when price wicks beyond a swing high/low (sweeping Buy-Side or Sell-Side liquidity) and closes back inside the range within 1–3 candles.
  - **Fair Value Gaps (FVG):** Detect 3-candle price imbalances and measure distance to nearest unfilled bullish/bearish FVG.
  - **Order Blocks & Displacement:** Detect high-momentum institutional candles (`body > 2.0 * ATR`) following a liquidity sweep (Break of Structure / Change of Character).
  - **Session Killzones:** Encode London Open (`07:00–10:00 UTC`), NY Open (`12:00–15:00 UTC`), and London/NY Overlap.
- **Output:** Normalized Technical Score (`0–100`) + full feature vector for ML. Every displayed entry, stop and TP is derived only from completed candles and exact R math — never copied from chart images or invented to look precise.
- **Adaptive Style Layer (`strategy_engine.py`):** Classify market phase (accumulation / markup / distribution / markdown / range) and auto-select scalp (M15), day (M15/H1), or swing (H1) using ADX, volatility, session, and ICT/Wyckoff confluence. Check distance to recent swing peaks/troughs in ATR, BOS/ChoCH, equal highs/lows, premium–discount, OTE, FVG, order blocks, spring/SOS/LPS, and RSI peak divergence. Apply style-specific SL/TP and max holding bars. CLI: `--style auto|scalp|day|swing`; `--mode scan` emits signals for all pairs/timeframes.
- **Bias & Liquidity Layer (`bias_engine.py`):** Check directional bias (score + DXY reference + veto), whether previous liquidity was already taken or is the likely next target, trend structure and trend-line obey/retest/break, nearest POIs (FVG, order blocks, support, resistance, trend lines), accumulation phase, and concrete entry/SL/TP. FVGs and order blocks are read on every supplied timeframe: higher timeframe (`D1/H4/H1`) defines the directional map and target zone; `H1` confirms structure; `M5/M15` only triggers an entry aligned with that map. Mitigated gaps and zones beyond the per-role ATR limit are ignored. Definitions in `docs/LIQUIDITY_ANALYSIS.md`; React dashboard spec in `docs/FIGMA_DASHBOARD_PROMPT.md`; integration in `docs/DASHBOARD_INTEGRATION.md`.

### Layer 2B: Fundamental Macro Engine (`fundamental_engine.py`)
- **Data Sources (Free):**
  - **FRED API (`fredapi`):** Interest rates (Fed Funds), CPI inflation, GDP growth, and Unemployment rate.
  - **Finnhub Economic Calendar API:** Upcoming high-impact releases (NFP, CPI, FOMC, ECB, BOE, BOJ rate decisions).
- **Fundamental Currency Scoring:** Score base vs. quote currency strength (e.g., hawkish rate differential + strong employment + strong GDP = positive score) normalized to `0–100`.
- **News Manipulation Shield:** Trigger a mandatory `NEWS_LOCKOUT` (`HOLD`) 90 minutes before and 30 minutes after high-impact events to avoid spread spikes and stop-hunt whipsaws.

### Layer 2C: NLP Sentiment Engine (`sentiment_engine.py`)
- **Data Sources (Free):** Finnhub real-time forex news endpoints and public financial RSS feeds (Reuters, Investing.com, Forex Factory).
- **Processing:** Score headlines relevant to the active currency pair (`-1.0` bearish to `+1.0` bullish) using lightweight financial lexicon/VADER or transformer sentiment scoring, normalized to `0–100`.

### Layer 3: Machine Learning Layer (`ml_engine.py`)
- **Algorithms:** Ensemble of **LightGBM** + **XGBoost** classifiers (with optional LSTM/Transformer extension hook).
- **Target Labeling (Triple-Barrier Method):** Instead of naive next-candle direction, label historical candles based on whether **Take-Profit (`2.0 * ATR`)** is hit before **Stop-Loss (`1.5 * ATR`)** within `N` future candles (e.g., `N=12` bars).
- **Validation:** Strictly use `TimeSeriesSplit` walk-forward validation (never shuffle time-series data). Log Precision, Recall, F1, Sharpe Ratio, and Profit Factor.
- **Output:** Calibrated probabilities `P(BUY)`, `P(SELL)`, `P(HOLD)` and top SHAP/feature importance drivers.

### Layer 4: Weighted Decision Engine (`decision_engine.py`)
- **Weighted Multi-Engine Score:**
  $$\text{Decision Score} = (\text{Technical\_SMC} \times 0.40) + (\text{Fundamental} \times 0.35) + (\text{Sentiment} \times 0.25)$$
- **Confluence & Confluence Override Rules:**
  - Execute `BUY` only when `Decision Score >= 68`, `ML P(BUY) >= 0.60`, `ADX > 20`, and `NEWS_LOCKOUT == False`.
  - Execute `SELL` only when `Decision Score <= 32` (or bearish score >= 68), `ML P(SELL) >= 0.60`, `ADX > 20`, and `NEWS_LOCKOUT == False`.
  - Otherwise output `HOLD`.

### Layer 5: Risk Management & Trade Execution (`risk_manager.py` & `execution_engine.py`)
- **Position Sizing:** Calculate exact lot/unit size dynamically so max loss per trade never exceeds **1.0%** of account equity:
  $$\text{Position Size} = \frac{\text{Account Balance} \times 0.01}{\text{Stop Loss Distance in Account Currency}}$$
- **Crypto Risk Units:** Crypto uses native USD price points and ATR-scaled stop bands per route; fractional token units are sized down in 0.001 increments so the 1% risk cap is not exceeded. Do not copy Bitcoin's fixed-dollar stop band to other tokens.
- **Dynamic SL/TP:** `Stop Loss = 1.5 * ATR`, `Take Profit = 3.0 * ATR` (minimum `1:2` Risk-to-Reward). Risk math always uses native instrument points. Gold is display-only relabelled: `1 pip = 0.1` price, so `20–50` points show as `200–500` pips; all other pairs keep their existing labels.
- **Execution & 2R Grading:** `--mode live_demo` is the only path that may submit an OANDA order, and it must remain practice/demo unless the user explicitly sets both `OANDA_ENV=live` and `ALLOW_LIVE_TRADING=yes`. An order is allowed only after `finalize_decision()` is actionable, the pair's SL points are supplied rather than placeholder, and planned TP2 clears `RiskToReward >= 2`. Grade the setup by the agent-selected route: `SCALP_2R`, `DAY_2R`, or `SWING_2R`; if the selected route fails 2R, retry `scalp`, and if scalp also fails, force `HOLD`. Dashboard/signal endpoints remain reference-only and never place orders.
- **Hard Circuit Breakers (Kill-Switches):**
  - Pause trading for 24 hours if **Daily Drawdown >= 3.0%** (hard cap 5%).
  - Pause trading for the week if **Weekly Drawdown >= 8.0%**.
  - Halt bot completely and alert user if **Total Drawdown >= 15.0%**.

### Layer 6: Performance Tracker & Continuous Learning (`performance_tracker.py`)
- **Trade Logging:** Record every trade's entry, exit, PnL, Win Rate, Sharpe Ratio, Profit Factor, Drawdown, and exact input features into `data/journal/trades.db` (SQLite).
- **Periodic Retraining (`--mode retrain`):** Combine updated historical Parquet data with logged live/demo trade outcomes to retrain the ML models on a rolling window, promoting the new model only if walk-forward out-of-sample Sharpe Ratio beats the current production model.

### Layer 7: Telegram Intelligence & Free Cloud Hosting (`telegram_notifier.py` & `.github/workflows/bot.yml`)
- **Telegram Alerts:** Format clean messages showing Pair, Timeframe, Signal, ML Probability, Weighted Engine Breakdown (`Tech / Fund / Sent`), Entry/SL/TP, and Liquidity/SMC trigger reason.
- **GitHub Actions Automation:** Schedule cron runs (`0 * * * *` for H1) using GitHub Secrets so the bot runs 24/7 in the cloud at $0 cost without needing a credit-card VPS.

---

## 4. Coding Workflow for OpenCode
1. Read this `AGENTS.md` completely before writing code.
2. Start in **Plan mode** (`Tab`) to verify module interfaces and dependencies.
3. Implement each module cleanly with full type hints, docstrings, and structured error handling.
4. Run `py_compile` across all `.py` files and verify `--mode backtest` works end-to-end.
