# SokoSweep — Bias, Liquidity & Technical Analysis Model

This document defines exactly what the agent means when it says “bias”, “liquidity taken”,
“POI”, or “trend-line retest”. The dashboard renders these values from `bias_engine.py`.

## 1. Data sources and trust order

The agent never trains, features, or infers from an unclosed candle (`complete=False`).

| Priority | Source | Use | Config / feed location |
|---|---|---|---|
| 1 | **Your own CSV files** | Reference series (DXY, custom liquidity levels, your feeds) | `data/reference/{NAME}.csv` with a `close` column |
| 2 | **OANDA v20 Practice** | Incremental completed candles, live prices, execution | `.env` → `OANDA_API_KEY`, `OANDA_ACCOUNT_ID` |
| 3 | **Dukascopy** | 5+ year bulk history (v7 `fetch_candles`, bid candles) | automatic; NAS100 unavailable here |
| 4 | **Twelve Data** | Price cross-check (>0.05% → abort + Telegram alert) and DXY fallback | `.env` → `TWELVEDATA_API_KEY`, `DXY_SYMBOL` |
| 5 | **FRED / Finnhub / RSS** | Macro bias, news lockout, sentiment | `.env` → `FRED_API_KEY`, `FINNHUB_API_KEY`, optional `FINNHUB_CALENDAR_API_KEY` |
| 6 | **Synthetic offline bars** | Development/backtest scaffolding only — **never trade these** | `SOKOSWEEP_OFFLINE=1` |

Finnhub news and economic calendar are separate entitlements. A free key can return
`403 {"error":"You don't have access to this resource."}` from `/api/v1/calendar/economic` while
headlines still work. Resolve it in one of two explicit ways:

1. **Calendar-entitled Finnhub key (preferred):** upgrade/confirm the Finnhub plan includes
   `/api/v1/calendar/economic`, put that key in `FINNHUB_CALENDAR_API_KEY`, and keep the working
   news key in `FINNHUB_API_KEY`. Verify with:
   `curl "https://finnhub.io/api/v1/calendar/economic?token=$FINNHUB_CALENDAR_API_KEY"`.
   A `200` with an `economicCalendar` array is the entitlement check; the engine falls back to
   `FINNHUB_API_KEY` only when the dedicated key is absent.
2. **No calendar entitlement:** maintain `data/reference/calendar.csv` with
   `timestamp_utc,currency,title,impact` rows (`time`/`event` aliases are accepted and `impact=high`
   is required). The engine reads this file before Finnhub, so a local high-impact event still
   drives the mandatory 90-minutes-before / 30-minutes-after `NEWS_LOCKOUT` with no paid plan.

If neither a calendar-entitled key nor the CSV can be verified, live signal generation fails
closed with `NEWS_LOCKOUT` and explains that the calendar is unavailable. A verified calendar
with no relevant event in the configured window is clear. `--no-news` neutralizes macro and
headline scores but does not bypass this event gate. Training and historical backtests skip the
current calendar check so today's event schedule cannot leak into historical decisions. See
[`NEWS_AND_STAGED_TARGETS.md`](NEWS_AND_STAGED_TARGETS.md) for the full behavior.

You can feed extra reference data by dropping a CSV into `data/reference/`. DXY is read first
from `data/reference/DXY.csv`, then from Twelve Data, and otherwise stays neutral.

The long-running API bridge advances completed candles every 60s
(`data_manager.SYNC_TTL_SECONDS`). Closed instruments use OANDA and pause during weekend/session
closure, so their last completed bar is labelled `market_closed` rather than “fresh”. BTC is in
`config.CONTINUOUS_PAIRS` (`BTC_USD`, `ETH_USD`, `SOL_USD`) and uses Twelve Data's real 24/7 completed-candle series, including
weekends. Interval cutoffs use absolute UTC boundaries (including H4) and drop the current D1/W1
bar; mismatched older weekly history is rebuilt from the primary feed. No open, synthetic or
invented candle is stored. Read-path indicators, ML inference and style scoring use the latest
`config.READ_LOOKBACK_BARS = 600` completed bars; training and backtesting still use the full archive.
`analysis.chart_guides` exposes the last 70 of those same bars as timestamped EMA/trend-line series,
S/R, ATR/OTE levels and sweep/BOS/ChoCH/displacement markers for the chart overlays.

## 2. Market bias (`bias_engine.add_bias_features`)

A 0–100 score is built only from closed bars:

```
score = 50
      + 9  × (EMA50>EMA200 ? +1 : -1) + (close>EMA200 ? +1 : -1)
      + 7  × tanh((RSI14-50)/15)
      + 5  × sign(MACD histogram)
      + 7  × (bullish sweep - bearish sweep)
      + 5  × (bullish order block - bearish order block)
      + 4  × (bullish BOS - bearish BOS)
```

Labels: **BULLISH** ≥ 60, **BEARISH** ≤ 40, otherwise **NEUTRAL**.
Confidence = `|score − 50| × 2` (0–100).

**DXY adjustment.** `DXY_IMPACT` in `config.py` defines how a strong dollar affects each asset
(EUR/USD and gold are negative, USD/JPY positive). A confident DXY bias shifts the pair score
by up to 12 points. A confident opposing bias **vetoes** a trade with `apply_bias_filter`:
bullish bias blocks SELL, bearish bias blocks BUY (confidence ≥ 55%).

## 3. Trend and trend lines

* Higher highs / higher lows and lower highs / lower lows are counted over 30 closed bars using
  shifted 10-bar reference levels. ADX is displayed alongside the structure label.
* Trend lines are rolling 30-bar least-squares endpoints through lows (support) and highs
  (resistance), never using future bars.
* States: **obeying** (touch + close back above/below line with matching candle direction),
  **retesting** (touch, no confirmation yet), **broken** (close > 0.3 ATR beyond the line),
  or **no touch**.

## 4. Liquidity: taken vs about to be taken

| State | Detection |
|---|---|
| `buy-side liquidity already taken` | Recent bullish sweep: high wicked above a prior 20-bar high and closed back inside within 3 bars |
| `sell-side liquidity already taken` | Recent bearish sweep: low wicked below a prior 20-bar low and closed back inside within 3 bars |
| `going for buy-side liquidity` | Equal highs, or price within 0.4 ATR below the prior swing high |
| `going for sell-side liquidity` | Equal lows, or price within 0.4 ATR above the prior swing low |
| `no immediate liquidity target` | None of the above |

A sweep is treated as a **stop hunt**, not a reversal by itself. It needs a confirming POI and
bias to become an entry.

## 5. Points of interest (POIs)

`compute_bias()` merges FVG / order-block zones from every supplied completed-candle frame and
returns the eight highest-priority POIs. Only closed candles are used.

| POI | Meaning |
|---|---|
| `FVG_BULL` / `FVG_BEAR` | Unfilled 3-candle imbalance. Mitigated gaps (a completed close through the far edge) are discarded. |
| `ORDER_BLOCK_BULL` / `ORDER_BLOCK_BEAR` | Last opposite-colour candle before displacement (`body > 2 × ATR`) that follows the opposite liquidity sweep. |
| `SUPPORT` / `RESISTANCE` | Prior 20-bar swing low / high |
| `TRENDLINE_UP` / `TRENDLINE_DOWN` | Rolling trend-line endpoint |

Every POI carries `timeframe`, `role`, `zone_low`, `zone_high`, and a short `guideline`:

| Role | Timeframes | How to use it |
|---|---|---|
| `bias` | `W1`, `D1`, `H4` (and `H1` when it is the selected bias frame) | Defines the directional map. Bullish map = buy discount only; bearish map = sell premium only. A lower-timeframe zone cannot override it. |
| `market` | `H1` | Confirms structure and nominates the next target zone. Wait for price to return to the zone; do not chase displacement. |
| `entry` | `M15`, `M5` | Trigger only. Require a completed sweep or displacement candle on this frame aligned with the higher-timeframe map. |

Ranking is **role first, then distance**: `bias` > `market` > `entry`. Distance limits are
`2.5 ATR` for `bias`, `1.5 ATR` for `market`, and `0.75 ATR` for `entry`; farther zones are
stale and ignored.

Style routing used when providing entries:

| Style | Bias map | Market confirmation | Entry trigger |
|---|---|---|---|
| Scalp | H1 | M15 | M5 |
| Day | H4 | H1 | M15 |
| Swing | D1 | H4 | H1 |

FVG retest rule: a bullish FVG is support while price is above it and the gap is unfilled;
a bearish FVG is resistance while price is below it. First retest after displacement is the
entry guide; a close through the far edge marks it mitigated. Order-block rule: the zone is
the prior opposite-colour candle's high/low range; a completed close beyond that range by
more than `0.3 ATR` invalidates it.

## 6. Accumulation markets

`strategy_engine.detect_market_phase()` classifies the last bar as **accumulation**, **markup**,
**distribution**, **markdown**, or **range** by combining Bollinger compression, premium/discount
position, Wyckoff spring, sign of strength, last point of supply, and RSI peak divergence.
Accumulation + bullish BOS favours swing longs; distribution + bearish BOS favours swing shorts.

## 7. Entries, stops and targets

When bias confidence ≥ 50:

* **Bullish:** prefer the highest-priority unmitigated `FVG_BULL` / `ORDER_BLOCK_BULL` at or
  below the last closed price; fall back to support / upward trend line, then the last closed
  price. The higher-timeframe zone wins over a nearer lower-timeframe trigger.
* **Bearish:** prefer the highest-priority unmitigated `FVG_BEAR` / `ORDER_BLOCK_BEAR` at or
  above the last closed price; fall back to resistance / downward trend line, then the last
  closed price.
* Lower-timeframe FVG/OB zones never create a direction on their own; they only time an entry
  that already agrees with the bias/market map.

Stop distance comes from `risk_manager.style_risk_plan()` in **native instrument points**,
never EU-pip conversion. Supplied bands are EUR/USD `15–25`, Gold `20–50`, BTC and NAS100
`250–500`. GBP/USD, USD/JPY, AUD/USD and USD/CHF currently use a marked placeholder band and
are blocked from execution until their exact ranges are supplied. The final target is always
at least 2R and every plan respects the 1% equity risk cap in `risk_manager.py`.

Gold has a **display-only** pip relabel: one XAU pip is `0.1` of price, so its `20–50` native
points appear as `200–500` pips in the dashboard. Risk, stop distance, TP ladder and execution
still use native points; every other pair keeps its existing native-point labels.

An actionable entry requires the latest completed entry-timeframe candle to tap and reject an
aligned higher-timeframe FVG or order block. The entry is that candle's close. The structural stop
sits one native instrument point beyond the far edge of the tapped zone, and TP2 is exactly 2R
from that stop distance. The wider target ladder is measured from the same structural risk.
If the entry candle has not confirmed a POI rejection, or any final decision gate fails, no
entry/stop/target plan is published as actionable. Displayed prices are signal-time levels;
broker execution can differ due to spread and slippage.

## 8. Dashboard JSON contract

`GET /api/analysis?pair=EUR_USD&timeframe=H1` returns (style is agent-selected):

```json
{
  "pair": "EUR_USD", "label": "EUR/USD", "timeframe": "H1",
  "style": "day", "style_mode": "agent", "phase": "range",
  "engine": {"style": "day", "selection": "agent", "sl_eu_pips": 20.0,
             "sl_pips": 20.0, "risk_reward": 2.0,
             "pip_band_eu": {"min": 15.0, "target": 20.0, "max": 25.0}},
  "final_decision": {"signal": "HOLD", "actionable": false,
                     "failed_gates": ["ML probability ≥ 60%", "2:1 minimum gate"],
                     "checks": [], "evidence": []},
  "signal": "HOLD", "should_trade": false, "score": 54.2,
  "technical": 60.4, "fundamental": 50.0, "sentiment": 50.0,
  "probabilities": {"BUY": 0.0, "SELL": 0.05, "HOLD": 0.95},
  "reasons": ["..."],
  "analysis": {
    "bias": "NEUTRAL", "confidence": 20.0, "score": 55.0,
    "trend": "range / no clear structure (ADX 16)",
    "trendline": "no trend-line touch",
    "liquidity_state": "no immediate liquidity target",
    "support": 1.095, "resistance": 1.102,
    "entry": null, "stop_loss": null, "take_profit": null,
    "pois": [
      {"kind": "SUPPORT", "price": 1.095, "distance_atr": 0.4, "strength": 65.0}
    ]
  },
  "candles": [{"timestamp_utc": "...", "open": 1.1, "high": 1.11,
               "low": 1.09, "close": 1.10, "volume": 100, "spread": 0.0001}]
}
```

`GET /api/signals` returns the same object **without** `candles` for every pair/timeframe,
plus top-level aliases `bias`, `confidence`, `liquidity_state`, `trend`, `entry`, `stop_loss`,
`take_profit` for simple table rendering.
`GET /api/config` returns pairs, labels, styles, weights and risk limits.
`GET /api/candles?pair=...&timeframe=...&limit=200` returns closed OHLC bars for charts.

## 9. Known limits

* Synthetic offline bars produce realistic-looking but meaningless setups; use real history before judging edge.
* Dukascopy does not provide NAS100 or DXY candles; use OANDA incremental sync or your own CSV feed.
* DXY is a bias modifier, not an independent signal generator.
