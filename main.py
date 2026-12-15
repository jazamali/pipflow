"""SokoSweep CLI orchestrator.

Modes: init_history | train | backtest | signal | scan | live_demo | journal_sync | signal_review | retrain
"""

from __future__ import annotations

import argparse
import json
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from typing import Any

import numpy as np
import pandas as pd

import bias_engine as bias
import config as cfg
import data_manager as data
import decision_engine as decision
import execution_engine as execution
import fundamental_engine as fundamental
import ml_engine as ml
import performance_tracker as tracker
import risk_manager as risk_manager
import sentiment_engine as sentiment
import signal_review
import strategy_engine as strategy
import technical_smc_engine as smc
from alert_state import AlertState
from telegram_notifier import TelegramNotifier

BUY = "BUY"
SELL = "SELL"
HOLD = "HOLD"

# Long-lived processes (CLI scan, API bridge) reuse loaded model artifacts.
_MODEL_CACHE: dict[tuple[str, str], ml.Models | None] = {}
_ALERT_STATE = AlertState()


def _signal_levels(analysis: dict[str, Any], report: dict[str, Any]) -> dict[str, Any]:
    """Build the Telegram level payload from a finalized analysis."""
    return {
        "entry": analysis.get("entry"),
        "stop_loss": analysis.get("stop_loss"),
        "take_profit": analysis.get("take_profit"),
        "take_profit_levels": list(analysis.get("take_profit_ladder") or []),
        "risk_reward": analysis.get("risk_reward"),
        "sl_points": analysis.get("sl_points"),
        "style": report.get("style") or analysis.get("style"),
        "bias": analysis.get("bias"),
    }


def _signal_stamp(analysis: dict[str, Any]) -> str:
    return str(
        analysis.get("market_reference_time")
        or analysis.get("reference_ts")
        or ""
    )


def _send_actionable_signal(
    notifier: TelegramNotifier,
    pair: str,
    timeframe: str,
    result: decision.Decision,
    report: dict[str, Any],
    reason: str,
) -> bool:
    """Post a valid signal once per completed candle; never post a HOLD."""
    if not result.should_trade:
        return False
    analysis = report["analysis"]
    stamp = _signal_stamp(analysis)
    if not _ALERT_STATE.should_send_signal(pair, timeframe, result.signal, stamp):
        print(f"[telegram] duplicate {result.signal} {pair} {timeframe} @ {stamp or 'unknown'} skipped")
        return False
    return notifier.send_signal(
        pair,
        timeframe,
        result,
        levels=_signal_levels(analysis, report),
        reason=reason,
    )


def _drawdown_snapshot(equity: float) -> dict[str, float]:
    """Estimate daily/weekly/total drawdown from journaled closed trades."""
    base = max(float(equity or 0.0), 1.0)
    try:
        trades = tracker.fetch_trades(limit=100_000)
    except Exception:
        trades = pd.DataFrame()
    if trades.empty or "pnl" not in trades:
        return {"daily": 0.0, "weekly": 0.0, "total": 0.0}
    pnl = pd.to_numeric(trades["pnl"], errors="coerce").fillna(0.0)
    stamps = pd.to_datetime(trades.get("exit_ts"), utc=True, errors="coerce")
    now = pd.Timestamp.now(tz="UTC")
    daily_pnl = float(pnl[stamps >= now.normalize()].sum())
    week_start = now.normalize() - pd.Timedelta(days=now.weekday())
    weekly_pnl = float(pnl[stamps >= week_start].sum())
    curve = pnl.cumsum()
    peak = float(curve.cummax().max()) if not curve.empty else 0.0
    current = float(curve.iloc[-1]) if not curve.empty else 0.0
    total_dd = max(0.0, peak - current) / base if peak > 0 else max(0.0, -current) / base
    return {
        "daily": max(0.0, -daily_pnl) / base,
        "weekly": max(0.0, -weekly_pnl) / base,
        "total": total_dd,
    }


def _notify_risk(notifier: TelegramNotifier, equity: float) -> tuple[bool, dict[str, float]]:
    """Send deduplicated drawdown alerts and report whether trading may continue."""
    snapshot = _drawdown_snapshot(equity)
    now = datetime.now(timezone.utc)
    if snapshot["daily"] >= cfg.DAILY_DRAWDOWN_LIMIT and _ALERT_STATE.should_send_event(
        f"risk|daily|{now.date().isoformat()}"
    ):
        notifier.send_risk_alert(
            "Daily drawdown limit hit",
            f"{snapshot['daily'] * 100:.2f}% ≥ {cfg.DAILY_DRAWDOWN_LIMIT * 100:.0f}% · "
            "trading paused for 24 hours",
        )
    if snapshot["weekly"] >= cfg.WEEKLY_DRAWDOWN_LIMIT and _ALERT_STATE.should_send_event(
        f"risk|weekly|{now.isocalendar()[0]}-W{now.isocalendar()[1]:02d}"
    ):
        notifier.send_risk_alert(
            "Weekly drawdown limit hit",
            f"{snapshot['weekly'] * 100:.2f}% ≥ {cfg.WEEKLY_DRAWDOWN_LIMIT * 100:.0f}% · "
            "trading paused for the week",
        )
    if snapshot["total"] >= cfg.TOTAL_DRAWDOWN_LIMIT and _ALERT_STATE.should_send_event(
        "risk|total"
    ):
        notifier.send_risk_alert(
            "Total drawdown limit hit",
            f"{snapshot['total'] * 100:.2f}% ≥ {cfg.TOTAL_DRAWDOWN_LIMIT * 100:.0f}% · "
            "bot halted, manual review required",
        )
    allowed = (
        snapshot["daily"] < cfg.DAILY_DRAWDOWN_LIMIT
        and snapshot["weekly"] < cfg.WEEKLY_DRAWDOWN_LIMIT
        and snapshot["total"] < cfg.TOTAL_DRAWDOWN_LIMIT
    )
    return allowed, snapshot


def _maybe_daily_summary(
    notifier: TelegramNotifier,
    grading: dict[str, Any] | None = None,
    *,
    quiet: bool = False,
) -> None:
    """Send the once-a-day performance summary after the configured UTC hour."""
    now = datetime.now(timezone.utc)
    if quiet or now.hour < cfg.DAILY_SUMMARY_HOUR_UTC:
        return
    day = now.date().isoformat()
    if not _ALERT_STATE.should_send_daily(day):
        return
    metrics = tracker.performance_metrics()
    summary: dict[str, Any] = {
        "Trades": int(metrics["trade_count"]),
        "Win rate": f"{metrics['win_rate']:.1f}%",
        "Profit factor": f"{metrics['profit_factor']:.2f}",
        "Sharpe": f"{metrics['sharpe']:.2f}",
        "Max drawdown": f"{metrics['max_drawdown']:.2f}%",
        "Total PnL": f"{metrics['total_pnl']:+.2f} USD",
    }
    if grading:
        summary["Signals graded"] = int(grading.get("graded", 0))
        summary["Missed 2R"] = int(grading.get("missed_2r", 0))
        summary["Clean avoids"] = int(grading.get("avoided", 0))
    notifier.send_summary(summary)


def _cached_models(pair: str, timeframe: str) -> ml.Models | None:
    key = (pair, timeframe)
    if key not in _MODEL_CACHE:
        _MODEL_CACHE[key] = ml.load_models(pair, timeframe)
    return _MODEL_CACHE[key]


def _lookback_candles(candles: pd.DataFrame) -> pd.DataFrame:
    """Bound read-path feature work to completed bars needed by indicators."""

    limit = int(cfg.READ_LOOKBACK_BARS)
    return candles.tail(limit) if 0 < limit < len(candles) else candles


_CHART_GUIDE_BARS = 70
_CHART_GUIDE_TREND_BARS = 30
_CHART_GUIDE_EVENTS_PER_KIND = 2
_CHART_GUIDE_EVENT_LIMIT = 12
_CHART_GUIDE_CANDLE_FEATURE_LIMIT = 8


def _guide_float(value: Any) -> float | None:
    """Return a JSON-safe finite float, or ``None`` for absent values."""

    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if np.isfinite(number) else None


def _guide_timestamp(value: Any) -> str:
    """Normalise a completed candle timestamp to UTC ISO text."""

    stamp = pd.Timestamp(value)
    stamp = stamp.tz_localize("UTC") if stamp.tzinfo is None else stamp.tz_convert("UTC")
    return stamp.isoformat()


def _guide_flag(row: pd.Series, column: str) -> bool:
    """Return whether a completed-candle boolean feature is set."""
    return _guide_float(row.get(column, 0.0)) == 1.0


def _straight_trendline(window: pd.DataFrame, kind: str) -> dict[str, Any] | None:
    """Fit one straight trend line to the completed bars in ``window``.

    ``up`` uses candle lows as the support line; ``down`` uses candle highs as
    the resistance line. Two endpoints are returned so the chart can draw a
    straight segment instead of connecting rolling per-bar values.
    """
    price_column = "low" if kind == "up" else "high"
    count = min(_CHART_GUIDE_TREND_BARS, len(window))
    if count < 3:
        return None
    segment = window.tail(count)
    values = np.asarray([_guide_float(value) for value in segment[price_column]], dtype=float)
    if values.size != count or not np.isfinite(values).all():
        return None
    x = np.arange(count, dtype=float)
    mean_x = float(x.mean())
    mean_y = float(values.mean())
    denominator = float(((x - mean_x) ** 2).sum())
    if denominator <= 0.0:
        return None
    slope = float(((x - mean_x) * (values - mean_y)).sum() / denominator)
    intercept = mean_y - slope * mean_x
    start_price = intercept
    end_price = intercept + slope * (count - 1)
    if not np.isfinite(start_price) or not np.isfinite(end_price):
        return None
    first = segment.iloc[0]
    last = segment.iloc[-1]
    slope_label = "rising" if slope > 0.0 else "falling" if slope < 0.0 else "flat"
    return {
        "start": {
            "bar": int(len(window) - count),
            "timestamp": _guide_timestamp(first["timestamp_utc"]),
            "price": float(start_price),
        },
        "end": {
            "bar": int(len(window) - 1),
            "timestamp": _guide_timestamp(last["timestamp_utc"]),
            "price": float(end_price),
        },
        "slope_per_bar": slope,
        "slope_label": slope_label,
        "bars": int(count),
        "source": f"{count}-bar least-squares {'lows' if kind == 'up' else 'highs'}",
    }


def _selected_trendline(featured: pd.DataFrame, window: pd.DataFrame) -> dict[str, Any] | None:
    """Choose the one trend line the agent actually used, never every candidate."""
    last = featured.iloc[-1]
    if _guide_flag(last, "trendline_up_broken"):
        kind, state, direction = "up", "broken", "BEARISH"
        reason = "Support trend line broken by a completed close"
    elif _guide_flag(last, "trendline_down_broken"):
        kind, state, direction = "down", "broken", "BULLISH"
        reason = "Resistance trend line broken by a completed close"
    elif _guide_flag(last, "trendline_up_obey"):
        kind, state, direction = "up", "obeyed", "BULLISH"
        reason = "Support trend line retested and obeyed with a bullish close"
    elif _guide_flag(last, "trendline_down_obey"):
        kind, state, direction = "down", "obeyed", "BEARISH"
        reason = "Resistance trend line retested and obeyed with a bearish close"
    elif _guide_flag(last, "trendline_up_touch"):
        kind, state, direction = "up", "retest", "BULLISH"
        reason = "Price is retesting the support trend line"
    elif _guide_flag(last, "trendline_down_touch"):
        kind, state, direction = "down", "retest", "BEARISH"
        reason = "Price is retesting the resistance trend line"
    else:
        trend_structure = _guide_float(last.get("trend_structure", 0.0)) or 0.0
        ema_50 = _guide_float(last.get("ema_50"))
        ema_200 = _guide_float(last.get("ema_200"))
        bullish_stack = ema_50 is not None and ema_200 is not None and ema_50 > ema_200
        bearish_stack = ema_50 is not None and ema_200 is not None and ema_50 < ema_200
        if trend_structure > 0.0 or bullish_stack:
            kind, state, direction = "up", "structure reference", "BULLISH"
            reason = "No touch or break; higher-low structure / EMA stack favours the support guide"
        elif trend_structure < 0.0 or bearish_stack:
            kind, state, direction = "down", "structure reference", "BEARISH"
            reason = "No touch or break; lower-high structure / EMA stack favours the resistance guide"
        else:
            return None
    line = _straight_trendline(window, kind)
    if line is None:
        return None
    return {
        "kind": kind,
        "label": f"{line['slope_label'].capitalize()} {'support' if kind == 'up' else 'resistance'}",
        "state": state,
        "direction": direction,
        "selection_reason": reason,
        "geometry_reason": (
            f"{line['slope_label'].capitalize()} {line['source']} from completed entry candles"
        ),
        **line,
    }


def _candle_feature_snapshot(row: pd.Series, trendline: dict[str, Any] | None) -> dict[str, Any]:
    """Build the clickable, completed-candle evidence list for one bar.

    Every entry is derived from a flag already computed by the technical/SMC,
    ICT or bias engines. No value is inferred on the client and no open bar is
    included. ``overlay`` names the chart filter a user can pin from the modal.
    """
    features: list[dict[str, Any]] = []

    def add(
        kind: str,
        label: str,
        direction: str,
        detail: str,
        overlay: str,
        price: float | None,
        zone_low: float | None = None,
        zone_high: float | None = None,
    ) -> None:
        features.append({
            "kind": kind,
            "label": label,
            "direction": direction,
            "detail": detail,
            "overlay": overlay,
            "price": price,
            "zone_low": zone_low,
            "zone_high": zone_high,
        })

    high = _guide_float(row.get("high"))
    low = _guide_float(row.get("low"))
    close = _guide_float(row.get("close"))

    if _guide_flag(row, "sweep_bull"):
        add("SWEEP_BUY_SIDE", "BUY-SIDE SWEEP", "BEARISH",
            "Wick above the prior high, then a completed close back inside the range", "SWEEP", high)
    if _guide_flag(row, "sweep_bear"):
        add("SWEEP_SELL_SIDE", "SELL-SIDE SWEEP", "BULLISH",
            "Wick below the prior low, then a completed close back inside the range", "SWEEP", low)
    if _guide_flag(row, "bos_bull"):
        add("BOS_UP", "BOS UP", "BULLISH",
            "Completed close above the prior 10-bar structure high", "SWEEP", close)
    if _guide_flag(row, "bos_bear"):
        add("BOS_DOWN", "BOS DOWN", "BEARISH",
            "Completed close below the prior 10-bar structure low", "SWEEP", close)
    if _guide_flag(row, "choch_bull"):
        add("CHOCH_UP", "ChoCH UP", "BULLISH",
            "Change of character after an earlier bearish break", "SWEEP", close)
    if _guide_flag(row, "choch_bear"):
        add("CHOCH_DOWN", "ChoCH DOWN", "BEARISH",
            "Change of character after an earlier bullish break", "SWEEP", close)
    if _guide_flag(row, "displacement_bull"):
        add("DISPLACEMENT_BULL", "BULL DISPLACEMENT", "BULLISH",
            "Completed body larger than 2.0 ATR with a bullish close", "SWEEP", close)
    if _guide_flag(row, "displacement_bear"):
        add("DISPLACEMENT_BEAR", "BEAR DISPLACEMENT", "BEARISH",
            "Completed body larger than 2.0 ATR with a bearish close", "SWEEP", close)
    if _guide_flag(row, "equal_highs"):
        add("EQUAL_HIGHS", "EQUAL HIGHS", "TARGET",
            "Buy-side liquidity target within 0.12 ATR of the prior swing high", "SWEEP", high)
    if _guide_flag(row, "equal_lows"):
        add("EQUAL_LOWS", "EQUAL LOWS", "TARGET",
            "Sell-side liquidity target within 0.12 ATR of the prior swing low", "SWEEP", low)
    if _guide_flag(row, "wyckoff_spring"):
        add("WYCKOFF_SPRING", "SPRING", "BULLISH",
            "Wick below the prior low with a completed bullish close", "SWEEP", low)

    if _guide_flag(row, "bull_fvg_start") and not _guide_flag(row, "bull_fvg_mitigated"):
        add("FVG_BULL", "BULLISH FVG", "BULLISH",
            "Three-candle imbalance formed on this completed candle", "FVG", close,
            _guide_float(row.get("bull_fvg_low")), _guide_float(row.get("bull_fvg_high")))
    if _guide_flag(row, "bear_fvg_start") and not _guide_flag(row, "bear_fvg_mitigated"):
        add("FVG_BEAR", "BEARISH FVG", "BEARISH",
            "Three-candle imbalance formed on this completed candle", "FVG", close,
            _guide_float(row.get("bear_fvg_low")), _guide_float(row.get("bear_fvg_high")))
    if _guide_flag(row, "validated_ob_bull"):
        add("ORDER_BLOCK_BULL", "BULLISH ORDER BLOCK", "BULLISH",
            "Validated demand zone after an opposing sweep and displacement", "OB", close,
            _guide_float(row.get("ob_bull_low")), _guide_float(row.get("ob_bull_high")))
    if _guide_flag(row, "validated_ob_bear"):
        add("ORDER_BLOCK_BEAR", "BEARISH ORDER BLOCK", "BEARISH",
            "Validated supply zone after an opposing sweep and displacement", "OB", close,
            _guide_float(row.get("ob_bear_low")), _guide_float(row.get("ob_bear_high")))

    trend_detail = ""
    trend_direction = "NEUTRAL"
    trend_price: float | None = None
    if _guide_flag(row, "trendline_up_broken"):
        trend_detail = "Completed close broke the ascending support guide"
        trend_direction = "BEARISH"
        trend_price = _guide_float(row.get("trendline_up"))
    elif _guide_flag(row, "trendline_down_broken"):
        trend_detail = "Completed close broke the descending resistance guide"
        trend_direction = "BULLISH"
        trend_price = _guide_float(row.get("trendline_down"))
    elif _guide_flag(row, "trendline_up_obey"):
        trend_detail = "Low retested the support guide and the completed close held above it"
        trend_direction = "BULLISH"
        trend_price = _guide_float(row.get("trendline_up"))
    elif _guide_flag(row, "trendline_down_obey"):
        trend_detail = "High retested the resistance guide and the completed close held below it"
        trend_direction = "BEARISH"
        trend_price = _guide_float(row.get("trendline_down"))
    elif _guide_flag(row, "trendline_up_touch"):
        trend_detail = "Completed candle touched the ascending support guide"
        trend_direction = "BULLISH"
        trend_price = _guide_float(row.get("trendline_up"))
    elif _guide_flag(row, "trendline_down_touch"):
        trend_detail = "Completed candle touched the descending resistance guide"
        trend_direction = "BEARISH"
        trend_price = _guide_float(row.get("trendline_down"))
    if trend_detail:
        if trendline is not None:
            trend_detail += f" · agent-selected straight line: {trendline['label']} ({trendline['state']})"
        add("TRENDLINE", "TREND LINE EVIDENCE", trend_direction, trend_detail, "TL", trend_price)

    if _guide_flag(row, "bull_divergence"):
        add("RSI_BULL_DIV", "RSI BULL DIV", "BULLISH",
            "Lower price low without a lower RSI low", "SWEEP", low)
    if _guide_flag(row, "bear_divergence"):
        add("RSI_BEAR_DIV", "RSI BEAR DIV", "BEARISH",
            "Higher price high without a higher RSI high", "SWEEP", high)

    ema_20 = _guide_float(row.get("ema_20"))
    ema_50 = _guide_float(row.get("ema_50"))
    ema_200 = _guide_float(row.get("ema_200"))
    adx = _guide_float(row.get("adx_14")) or 0.0
    if None not in (ema_20, ema_50, ema_200) and adx > 25.0:
        if ema_20 > ema_50 > ema_200:
            add("EMA_STACK_BULL", "EMA STACK BULLISH", "BULLISH",
                f"EMA20 > EMA50 > EMA200 with ADX {adx:.0f}", "EMA", ema_20)
        elif ema_20 < ema_50 < ema_200:
            add("EMA_STACK_BEAR", "EMA STACK BEARISH", "BEARISH",
                f"EMA20 < EMA50 < EMA200 with ADX {adx:.0f}", "EMA", ema_20)

    metric_keys = (
        "ema_20", "ema_50", "ema_200", "rsi_14", "adx_14", "atr_14", "bias_score",
        "trend_structure", "support_price", "resistance_price", "bull_fvg_distance",
        "bear_fvg_distance", "close_location",
    )
    return {
        "timestamp": _guide_timestamp(row["timestamp_utc"]),
        "features": features[:_CHART_GUIDE_CANDLE_FEATURE_LIMIT],
        "metrics": {key: _guide_float(row.get(key)) for key in metric_keys},
    }


def _chart_guides(entry_frame: pd.DataFrame, timeframe: str) -> dict[str, Any]:
    """Build completed-candle geometry for the dashboard's agent overlays.

    The payload contains the exact EMA, trend-line, swing, ATR and structure-event
    values already used by the entry engine. It is display-only: no value here is
    a new signal, and no open or synthetic candle is ever included.
    """

    featured = bias.add_bias_features(_lookback_candles(entry_frame))
    window = featured
    if window.empty:
        return {
            "timeframe": timeframe,
            "source": "completed entry candles",
            "completed_only": True,
            "lookback_bars": 0,
            "timestamps": [],
            "series": {},
            "levels": {},
            "markers": [],
            "trendline": None,
            "candle_features": {},
        }

    timestamps = [_guide_timestamp(value) for value in window["timestamp_utc"]]

    def values(column: str) -> list[float | None]:
        if column not in window.columns:
            return [None] * len(window)
        return [_guide_float(value) for value in window[column]]

    series = {
        "ema_20": values("ema_20"),
        "ema_50": values("ema_50"),
        "ema_200": values("ema_200"),
        "trend_up": values("trendline_up"),
        "trend_down": values("trendline_down"),
        "rsi_14": values("rsi_14"),
    }
    last = featured.iloc[-1]
    close = _guide_float(last["close"]) or 0.0
    atr = _guide_float(last["atr_14"]) or 0.0
    range_high = _guide_float(featured["high"].rolling(50, min_periods=20).max().iloc[-1])
    range_low = _guide_float(featured["low"].rolling(50, min_periods=20).min().iloc[-1])
    span = (
        range_high - range_low
        if range_high is not None and range_low is not None and range_high > range_low
        else None
    )
    levels: dict[str, float | None] = {
        "support": _guide_float(last.get("support_price")),
        "resistance": _guide_float(last.get("resistance_price")),
        "equilibrium": (range_high + range_low) / 2.0 if span is not None else None,
        "atr_upper": close + 1.5 * atr if atr > 0.0 else None,
        "atr_lower": close - 1.5 * atr if atr > 0.0 else None,
        "ema_20": series["ema_20"][-1],
        "ema_50": series["ema_50"][-1],
        "ema_200": series["ema_200"][-1],
        "rsi_14": series["rsi_14"][-1],
    }
    if span is not None and range_high is not None and range_low is not None:
        levels.update({
            "ote_bull_low": range_high - 0.786 * span,
            "ote_bull_high": range_high - 0.618 * span,
            "ote_bear_low": range_low + 0.618 * span,
            "ote_bear_high": range_low + 0.786 * span,
        })

    event_specs = (
        ("sweep_bull", "BUY-SIDE SWEEP", "BEARISH", "high", "Stop hunt above the prior high, close back inside"),
        ("sweep_bear", "SELL-SIDE SWEEP", "BULLISH", "low", "Stop hunt below the prior low, close back inside"),
        ("bos_bull", "BOS UP", "BULLISH", "close", "Break of the prior 10-bar structure high"),
        ("bos_bear", "BOS DOWN", "BEARISH", "close", "Break of the prior 10-bar structure low"),
        ("choch_bull", "ChoCH UP", "BULLISH", "close", "Change of character after a bearish break"),
        ("choch_bear", "ChoCH DOWN", "BEARISH", "close", "Change of character after a bullish break"),
        ("displacement_bull", "BULL DISPLACEMENT", "BULLISH", "close", "Body larger than 2.0 ATR"),
        ("displacement_bear", "BEAR DISPLACEMENT", "BEARISH", "close", "Body larger than 2.0 ATR"),
        ("equal_highs", "EQUAL HIGHS", "TARGET", "high", "Buy-side liquidity target"),
        ("equal_lows", "EQUAL LOWS", "TARGET", "low", "Sell-side liquidity target"),
        ("wyckoff_spring", "SPRING", "BULLISH", "low", "Wick below prior low with bullish close"),
        ("bull_divergence", "RSI BULL DIV", "BULLISH", "low", "Lower price low without lower RSI low"),
        ("bear_divergence", "RSI BEAR DIV", "BEARISH", "high", "Higher price high without higher RSI high"),
    )
    per_kind: dict[str, list[dict[str, Any]]] = {}
    marker_start = max(0, len(featured) - _CHART_GUIDE_BARS)
    for bar, (_, row) in enumerate(featured.iloc[marker_start:].iterrows(), start=marker_start):
        for column, kind, direction, price_column, detail in event_specs:
            if _guide_float(row.get(column, 0.0)) != 1.0:
                continue
            per_kind.setdefault(kind, []).append({
                "bar": bar,
                "timestamp": _guide_timestamp(row["timestamp_utc"]),
                "kind": kind,
                "label": kind,
                "direction": direction,
                "detail": detail,
                "price": _guide_float(row.get(price_column)),
            })
    markers = [event for group in per_kind.values() for event in group[-_CHART_GUIDE_EVENTS_PER_KIND:]]
    markers.sort(key=lambda item: (-int(item["bar"]), str(item["kind"])))

    selected_trendline = _selected_trendline(featured, window)
    candle_features = {
        _guide_timestamp(row["timestamp_utc"]): _candle_feature_snapshot(row, selected_trendline)
        for _, row in window.iterrows()
    }

    return {
        "timeframe": timeframe,
        "source": "completed entry candles",
        "completed_only": True,
        "lookback_bars": int(len(featured)),
        "timestamps": timestamps,
        "series": series,
        "levels": levels,
        "markers": markers[:_CHART_GUIDE_EVENT_LIMIT],
        "trendline": selected_trendline,
        "candle_features": candle_features,
    }


def _features_with_scores(candles: pd.DataFrame, fund: float, sent: float) -> pd.DataFrame:
    features, _, _ = ml.build_training_frame(candles, fundamental_score=fund, sentiment_score=sent)
    return features


def _vectorized_technical_scores(featured: pd.DataFrame) -> pd.Series:
    """Vectorised equivalent of the scoring rule in technical_smc_engine."""
    score = pd.Series(50.0, index=featured.index, dtype=float)
    trend = (featured["ema_50"] > featured["ema_200"]).astype(float) + (
        featured["close"] > featured["ema_200"]
    ).astype(float)
    score += 7.5 * trend
    score += 10.0 * (featured["rsi_14"] - 50.0) / 50.0
    score += 6.0 * np.sign(featured["macd_hist"])
    score += 5.0 * np.sign(featured["ema_20_slope"])
    score += 8.0 * (featured["sweep_bull"] - featured["sweep_bear"])
    score += 6.0 * (featured["order_block_bull"] - featured["order_block_bear"])
    score += 4.0 * (featured["displacement_bull"] - featured["displacement_bear"])
    return score.clip(0.0, 100.0)


def run_init_history(args: argparse.Namespace) -> None:
    """Download/generate standardised Parquet history for all pairs."""
    pairs = list(cfg.PAIRS) if getattr(args, "all", False) else [args.pair]
    for pair in pairs:
        for timeframe in cfg.TIMEFRAMES:
            frame = data.ensure_data(pair, timeframe)
            print(f"[init_history] {pair} {timeframe}: {len(frame)} bars")


def _engine_scores(
    pair: str, *, no_news: bool, require_calendar: bool = True
) -> tuple[float, float, bool]:
    if no_news:
        lockout = fundamental.is_news_lockout(pair) if require_calendar else False
        return 50.0, 50.0, lockout
    macro = fundamental.fetch_macro()
    score = fundamental.fundamental_score(pair, macro)
    try:
        lockout = fundamental.is_news_lockout(pair)
    except fundamental.FundamentalError:
        # Provider outage is an unknown calendar, not a confirmed news window.
        lockout = False
    return score, sentiment.sentiment_score(pair), lockout


def _get_models(
    pair: str,
    timeframe: str,
    features: pd.DataFrame,
    labels: pd.Series,
    returns: pd.Series,
    *,
    force_train: bool = False,
) -> ml.Models | None:
    existing = None if force_train else ml.load_models(pair, timeframe)
    if existing is not None:
        return existing
    try:
        models = ml.train_models(features, labels, returns, timeframe=timeframe)
    except ml.ModelError as exc:
        print(f"[ml] {exc}; using neutral probabilities")
        return None
    print(
        f"[ml] trained: Sharpe {models.oos_sharpe:.2f}, PF {models.oos_profit_factor:.2f}, "
        f"F1 {models.metrics.get('f1', 0):.2f}, OOS trades {models.oos_trades}"
    )
    return models


def _normalise_training_index(
    features: pd.DataFrame,
    labels: pd.Series,
    returns: pd.Series,
) -> tuple[pd.DataFrame, pd.Series, pd.Series]:
    """Align history and feedback rows on a comparable chronological index."""
    parsed = pd.to_datetime(features.index, utc=True, errors="coerce")
    if parsed.notna().all():
        index: pd.Index = pd.DatetimeIndex(parsed, name="timestamp_utc")
    else:
        index = pd.Index([str(value) for value in features.index], name="timestamp_utc")
    aligned = features.copy()
    aligned.index = index
    return aligned, labels.set_axis(index), returns.set_axis(index)


def _merge_training_rows(
    features: pd.DataFrame,
    labels: pd.Series,
    returns: pd.Series,
    overlays: list[tuple[pd.DataFrame, pd.Series, pd.Series]],
) -> tuple[pd.DataFrame, pd.Series, pd.Series]:
    """Merge historical rows with feedback rows by timestamp, newest overlay wins."""
    base, base_labels, base_returns = _normalise_training_index(features, labels, returns)
    for extra_features, extra_labels, extra_returns in overlays:
        if extra_features.empty:
            continue
        extra, extra_labels, extra_returns = _normalise_training_index(
            extra_features, extra_labels, extra_returns
        )
        overlap = base.index.intersection(extra.index)
        if len(overlap):
            base = base.drop(index=overlap)
            base_labels = base_labels.drop(index=overlap)
            base_returns = base_returns.drop(index=overlap)
        base = pd.concat([base, extra], axis=0)
        base_labels = pd.concat([base_labels, extra_labels], axis=0)
        base_returns = pd.concat([base_returns, extra_returns], axis=0)
    keep = ~base.index.duplicated(keep="last")
    base, base_labels, base_returns = base.loc[keep], base_labels.loc[keep], base_returns.loc[keep]
    order = np.argsort(base.index.to_numpy())
    return base.iloc[order], base_labels.iloc[order], base_returns.iloc[order]


def run_train(args: argparse.Namespace) -> None:
    """Train a candidate and promote it only through the shared OOS gate."""
    pair, timeframe = args.pair, args.timeframe
    candles = data.ensure_data(pair, timeframe)
    fund, sent, _ = _engine_scores(pair, no_news=args.no_news, require_calendar=False)
    features, labels, returns = ml.build_training_frame(
        candles, fundamental_score=fund, sentiment_score=sent
    )
    candidate = _get_models(pair, timeframe, features, labels, returns, force_train=True)
    if candidate is None:
        return
    production = ml.load_models(pair, timeframe)
    forced = bool(getattr(args, "force_promote", False))
    if not forced and not ml.should_promote(candidate, production):
        print(f"[train] kept production model for {pair} {timeframe} · OOS gate not passed")
        return
    ml.save_models(candidate, pair, timeframe)
    _MODEL_CACHE[(pair, timeframe)] = candidate
    verb = "force-promoted" if forced else "promoted"
    print(f"[train] {verb} model for {pair} {timeframe}")


def _simulate_backtest(
    candles: pd.DataFrame,
    decisions: list[decision.Decision],
    start: int,
    atr: pd.Series,
    *,
    sl_mult: float = cfg.SL_ATR_MULTIPLIER,
    tp_mult: float = cfg.TP_ATR_MULTIPLIER,
    max_hold: int = cfg.TRIPLE_BARRIER_BARS,
) -> dict[str, float]:
    closes = candles["close"].to_numpy(dtype=float)
    highs = candles["high"].to_numpy(dtype=float)
    lows = candles["low"].to_numpy(dtype=float)
    atrs = np.asarray(atr, dtype=float)
    results: list[float] = []

    for i in range(start, min(len(candles) - 1, len(decisions) + start)):
        signal = decisions[i - start].signal
        if signal not in {BUY, SELL} or atrs[i] <= 0:
            continue
        direction = 1 if signal == BUY else -1
        entry = closes[i]
        stop = entry - direction * sl_mult * atrs[i]
        target = entry + direction * tp_mult * atrs[i]
        outcome = 0.0
        for j in range(i + 1, min(i + max_hold, len(candles))):
            if direction == 1 and lows[j] <= stop:
                outcome = -1.0
                break
            if direction == 1 and highs[j] >= target:
                outcome = 2.0
                break
            if direction == -1 and highs[j] >= stop:
                outcome = -1.0
                break
            if direction == -1 and lows[j] <= target:
                outcome = 2.0
                break
        results.append(outcome)

    wins = sum(1 for value in results if value > 0)
    gains, losses = sum(value for value in results if value > 0), -sum(value for value in results if value < 0)
    series = pd.Series(results, dtype=float)
    return {
        "trades": float(len(results)),
        "win_rate": float(wins / len(results) * 100.0) if results else 0.0,
        "profit_factor": float(gains / losses) if losses > 0 else 0.0,
        "total_R": float(series.sum()),
        "sharpe": float(series.mean() / series.std() * np.sqrt(252.0)) if series.std() > 0 else 0.0,
    }


def run_backtest(args: argparse.Namespace) -> None:
    """Run a simple walk-forward backtest on local Parquet data."""
    pair, timeframe = args.pair, args.timeframe
    candles = data.ensure_data(pair, timeframe)
    fund, sent, lockout = _engine_scores(pair, no_news=args.no_news, require_calendar=False)
    features, labels, returns = ml.build_training_frame(
        candles, fundamental_score=fund, sentiment_score=sent
    )
    ict_frame = strategy.add_ict_features(candles)
    # ``features`` carries completed-candle timestamps (and drops the censored
    # tail), while the indicator frame arrives with a positional index. Align
    # them before label lookups so every decision uses the same completed bar.
    ict_frame.index = pd.DatetimeIndex(
        pd.to_datetime(candles["timestamp_utc"], utc=True), name="timestamp_utc"
    )
    ict_frame = ict_frame.loc[features.index]
    report = strategy.style_report(candles, timeframe, args.style)
    style = report["style"]
    style_scores = strategy.vectorized_strategy_scores(ict_frame, style)
    print(f"[backtest] style={style} phase={report['phase']} score={report['score']:.1f}")

    split = int(len(features) * 0.7)
    train_x, train_y, train_r = features.iloc[:split], labels.iloc[:split], returns.iloc[:split]
    test_x = features.iloc[split:]
    models = _get_models(pair, timeframe, train_x, train_y, train_r, force_train=True)

    if models is not None:
        probability_frame = ml.predict_probability_frame(models, test_x)
    else:
        probability_frame = pd.DataFrame(
            [[1 / 3, 1 / 3, 1 / 3]] * len(test_x),
            columns=[BUY, SELL, HOLD],
            index=test_x.index,
        )

    decisions: list[decision.Decision] = []
    for position, (idx, row) in enumerate(test_x.iterrows()):
        probabilities = {key: float(probability_frame.iloc[position][key]) for key in (BUY, SELL, HOLD)}
        decisions.append(
            decision.decide(
                technical=float(style_scores.loc[idx]),
                fundamental=fund,
                sentiment=sent,
                probabilities=probabilities,
                adx=float(ict_frame.loc[idx, "adx_14"]),
                news_lockout=lockout,
                buy_threshold=float(report["min_score"]),
                sell_threshold=100.0 - float(report["min_score"]),
                min_adx=float(strategy.style_thresholds(style)["min_adx"]),
            )
        )

    thresholds = strategy.style_thresholds(style)
    buy_threshold = float(report["min_score"])
    sell_threshold = 100.0 - buy_threshold
    min_adx = float(thresholds["min_adx"])
    scores = [float(style_scores.loc[idx]) for idx in test_x.index]
    adx_values = [float(ict_frame.loc[idx, "adx_14"]) for idx in test_x.index]
    buy_scores = sum(1 for value in scores if value >= buy_threshold)
    sell_scores = sum(1 for value in scores if value <= sell_threshold)
    buy_ready = sum(
        1
        for position, value in enumerate(scores)
        if value >= buy_threshold
        and float(probability_frame.iloc[position][BUY]) >= cfg.MIN_ML_PROBABILITY
        and adx_values[position] > min_adx
    )
    sell_ready = sum(
        1
        for position, value in enumerate(scores)
        if value <= sell_threshold
        and float(probability_frame.iloc[position][SELL]) >= cfg.MIN_ML_PROBABILITY
        and adx_values[position] > min_adx
    )
    print(
        f"[backtest] confluence: {buy_scores} BUY / {sell_scores} SELL score bars · "
        f"ADX>{min_adx:.0f} and ML>={cfg.MIN_ML_PROBABILITY:.0%} leaves "
        f"{buy_ready} BUY / {sell_ready} SELL · generated "
        f"{sum(1 for item in decisions if item.signal in {BUY, SELL})} signal(s)"
    )
    metrics = _simulate_backtest(
        candles,
        decisions,
        split,
        ict_frame["atr_14"],
        sl_mult=float(thresholds["sl_atr"]),
        tp_mult=float(thresholds["tp_atr"]),
        max_hold=int(thresholds["max_hold_bars"]),
    )
    print(f"[backtest] {pair} {timeframe}: {features.shape[0]} bars, {len(test_x)} OOS bars")
    for key, value in metrics.items():
        print(f"  {key}: {value:.2f}" if isinstance(value, float) else f"  {key}: {value}")


def _build_signal(
    pair: str, timeframe: str, style: str, *, no_news: bool
) -> tuple[decision.Decision, dict[str, Any]]:
    """Compute one style-aware signal from the latest completed candle."""
    candles = data.ensure_data(pair, timeframe)
    feature_candles = _lookback_candles(candles)
    fund, sent, lockout = _engine_scores(pair, no_news=no_news)
    models = _cached_models(pair, timeframe)
    if models is not None:
        # Inference only: never retrain inside a read request or a dashboard poll.
        features = ml.build_inference_frame(
            feature_candles, fundamental_score=fund, sentiment_score=sent
        )
        probabilities = ml.predict_probabilities(models, features)
    else:
        probabilities = ml.neutral_probabilities()
    report = strategy.style_report(feature_candles, timeframe, style)
    tech = smc.add_smc_features(smc.add_indicators(feature_candles))
    last_tech = tech.iloc[-1] if not tech.empty else None
    indicator_keys = (
        "rsi_14", "stoch_k", "cci_14", "macd_hist", "atr_14", "atr_zscore", "bb_width",
        "sweep_bull", "sweep_bear", "order_block_bull", "order_block_bear",
        "killzone_london", "killzone_ny",
    )
    report["indicators"] = {
        key: float(last_tech[key])
        for key in indicator_keys
        if last_tech is not None and key in last_tech
    }
    thresholds = strategy.style_thresholds(report["style"])
    buy_threshold = float(report["min_score"])
    sell_threshold = 100.0 - buy_threshold
    result = decision.decide(
        technical=float(report["score"]),
        fundamental=fund,
        sentiment=sent,
        probabilities=probabilities,
        adx=float(report["adx"]),
        news_lockout=lockout,
        buy_threshold=buy_threshold,
        sell_threshold=sell_threshold,
        min_adx=float(thresholds["min_adx"]),
    )
    report["buy_threshold"] = buy_threshold
    report["sell_threshold"] = sell_threshold
    report["min_adx"] = float(thresholds["min_adx"])
    neutral_feeds = [
        name for name, value in (("macro", fund), ("sentiment", sent))
        if abs(value - 50.0) < cfg.NEUTRAL_FEED_EPSILON
    ]
    report["score_note"] = (
        f"Neutral {', '.join(neutral_feeds)} feed(s) excluded from the weighted score"
        if neutral_feeds else ""
    )
    report["calendar_note"] = fundamental.calendar_note()
    report["proposed_signal"] = result.signal
    result.reasons.extend(report["reasons"])
    reference = bias.fetch_reference_bias() if not no_news else bias.NEUTRAL
    analysis = bias.compute_bias(
        candles, pair, reference_bias=reference,
        style=str(report["style"]), timeframe=timeframe, rates=risk_manager.quote_rates(),
    )
    result = bias.apply_bias_filter(result, analysis)
    report["analysis"] = bias.to_dict(analysis)
    report["fundamental"] = fund
    report["sentiment"] = sent
    report["probabilities"] = probabilities
    report["model"] = ml.model_summary(models)
    report["news_lockout"] = bool(lockout)
    return result, report


def _plan_risk_reward(plan: bias.BiasReport) -> float:
    """Return the planned take-profit distance in units of initial risk."""
    if plan.entry is None or plan.stop_loss is None or plan.take_profit is None:
        return 0.0
    risk = abs(float(plan.entry) - float(plan.stop_loss))
    reward = abs(float(plan.take_profit) - float(plan.entry))
    return reward / risk if risk > 0 else 0.0


def _confirmed_poi_entry(
    frame: pd.DataFrame,
    pois: tuple[bias.Poi, ...],
    direction: str,
    pair: str,
    timeframe: str,
) -> tuple[bias.Poi, float, float] | None:
    """Return a completed-candle POI rejection entry and structural stop.

    Higher-timeframe FVG/OB zones must be tapped by the latest completed entry
    candle and rejected in the intended direction. Entry is that candle's close;
    stop is one native point beyond the far edge of the zone.
    """
    if frame is None or frame.empty or direction not in {BUY, SELL}:
        return None
    candle = frame.iloc[-1]
    open_price = float(candle["open"])
    high = float(candle["high"])
    low = float(candle["low"])
    close = float(candle["close"])
    point = risk_manager.stop_point_size(pair)
    kinds = (
        {"FVG_BULL", "ORDER_BLOCK_BULL"} if direction == BUY
        else {"FVG_BEAR", "ORDER_BLOCK_BEAR"}
    )
    candidates = sorted(
        (
            poi for poi in pois
            if poi.kind in kinds
            and poi.timeframe != timeframe
            and poi.role in {"bias", "market"}
            and poi.zone_low > 0.0
            and poi.zone_high >= poi.zone_low
        ),
        key=lambda poi: (
            -cfg.FVG_OB_ROLE_PRIORITY.get(poi.role, 0.0),
            -cfg.TIMEFRAME_MINUTES.get(poi.timeframe, 0),
            poi.distance_atr,
        ),
    )
    for poi in candidates:
        tapped = high >= poi.zone_low and low <= poi.zone_high
        midpoint = (poi.zone_low + poi.zone_high) / 2.0
        rejected = (
            close > open_price and close > midpoint
            if direction == BUY
            else close < open_price and close < midpoint
        )
        if not (tapped and rejected):
            continue
        entry = close
        stop = poi.zone_low - point if direction == BUY else poi.zone_high + point
        if (direction == BUY and stop >= entry) or (direction == SELL and stop <= entry):
            continue
        return poi, entry, stop
    return None


def _journal_snapshot(
    pair: str,
    timeframe: str,
    report: dict[str, Any],
    signal: str,
    entry: float,
    stop: float,
    target: float,
) -> dict[str, Any]:
    """Store the exact completed-candle feature row used for a demo order."""
    candles = data.ensure_data(pair, timeframe)
    features = ml.build_inference_frame(
        candles,
        fundamental_score=float(report.get("fundamental", 50.0)),
        sentiment_score=float(report.get("sentiment", 50.0)),
    )
    if features.empty:
        return {}
    row = features.iloc[-1].replace([np.inf, -np.inf], np.nan).fillna(0.0)
    snapshot = json.loads(pd.DataFrame([row]).to_json(orient="records"))[0]
    final = dict(report.get("final_decision") or {})
    snapshot.update({
        "pair": pair,
        "timeframe": timeframe,
        "signal": signal,
        "style": str(report.get("style") or ""),
        "setup_grade": str(final.get("setup_grade") or ""),
        "entry": float(entry),
        "stop_loss": float(stop),
        "take_profit": float(target),
        "probabilities": dict(report.get("probabilities") or {}),
        # Frozen, signal-time evidence for later review. These nested fields are
        # kept beside the training vector so journal explanations never read
        # current indicators or future candles as if they were known at entry.
        "decision_snapshot": final,
        "entry_context": {
            "score": float(report.get("score") or 0.0),
            "technical": float(report.get("technical") or report.get("score") or 0.0),
            "fundamental": float(report.get("fundamental") or 50.0),
            "sentiment": float(report.get("sentiment") or 50.0),
            "adx": float(report.get("adx") or 0.0),
            "bias": str((report.get("analysis") or {}).get("bias") or "NEUTRAL"),
            "phase": str(report.get("phase") or "unknown"),
            "liquidity_state": str((report.get("analysis") or {}).get("liquidity_state") or "unknown"),
            "trend": str((report.get("analysis") or {}).get("trend") or "unknown"),
            "pattern": str((report.get("analysis") or {}).get("pattern") or "none"),
            "reasons": list(report.get("reasons") or []),
        },
    })
    return snapshot


def _record_reference_signal(
    pair: str,
    timeframe: str,
    analysis_timeframe: str,
    bias_timeframe: str,
    report: dict[str, Any],
    result: decision.Decision,
) -> None:
    """Journal the final completed-candle decision for later outcome grading."""
    analysis = dict(report.get("analysis") or {})
    reference_ts = str(analysis.get("market_reference_time") or "")
    if not reference_ts:
        return
    final = dict(report.get("final_decision") or {})
    entry = analysis.get("entry")
    stop = analysis.get("stop_loss")
    target = analysis.get("take_profit")
    features = _journal_snapshot(
        pair,
        timeframe,
        report,
        str(final.get("signal") or result.signal),
        float(entry or 0.0),
        float(stop or 0.0),
        float(target or 0.0),
    )
    context = {
        "final_signal": str(final.get("signal") or ""),
        "setup_grade": str(final.get("setup_grade") or ""),
        "setup_grade_detail": str(final.get("setup_grade_detail") or ""),
        "failed_gates": list(final.get("failed_gates") or []),
        "quality_bias": str(final.get("quality_bias") or analysis.get("quality_bias") or "NEUTRAL"),
        "quality_factors": int(final.get("quality_factors") or analysis.get("quality_factors") or 0),
        "point_source": str(final.get("point_source") or analysis.get("point_source") or ""),
        "news_lockout": bool(report.get("news_lockout")),
        "calendar_note": str(report.get("calendar_note") or ""),
        "freshness_status": str(analysis.get("freshness_status") or ""),
        "freshness_warning": str(analysis.get("freshness_warning") or ""),
        "liquidity_state": str(analysis.get("liquidity_state") or ""),
        "phase": str(report.get("phase") or ""),
        "trend": str(analysis.get("trend") or ""),
        "pattern": str(analysis.get("pattern") or ""),
        "risk_reward": float(analysis.get("risk_reward") or 0.0),
        "max_hold_bars": int(report.get("max_hold_bars", cfg.TRIPLE_BARRIER_BARS)),
    }
    tracker.record_signal_snapshot(
        pair=pair,
        timeframe=timeframe,
        analysis_timeframe=analysis_timeframe,
        bias_timeframe=bias_timeframe,
        reference_ts=reference_ts,
        signal=str(final.get("signal") or result.signal),
        proposed_signal=str(report.get("proposed_signal") or result.signal),
        actionable=bool(final.get("actionable")),
        style=str(final.get("style") or report.get("style") or "day"),
        setup_grade=str(final.get("setup_grade") or ""),
        entry=float(entry) if entry is not None else None,
        stop_loss=float(stop) if stop is not None else None,
        take_profit=float(target) if target is not None else None,
        score=float(result.score),
        adx=float(report.get("adx") or analysis.get("adx") or 0.0),
        probabilities=dict(report.get("probabilities") or {}),
        final_decision=final,
        ladder=list(analysis.get("take_profit_ladder") or []),
        features=features,
        context=context,
    )


def _completed_candles(frame: pd.DataFrame | None, lookback: int = 160) -> pd.DataFrame:
    """Return only completed candles for structure-based target derivation."""
    if frame is None or frame.empty:
        return pd.DataFrame()
    clean = frame.copy()
    if "complete" in clean.columns:
        clean = clean[clean["complete"].astype(bool)]
    return clean.tail(lookback)


def _structure_candidates(plan: bias.BiasReport, frame: pd.DataFrame) -> list[tuple[float, str]]:
    """List completed-candle and POI prices that can anchor a take-profit."""
    if plan.entry is None or plan.stop_loss is None or plan.take_profit is None:
        return []
    entry, stop, target = map(float, (plan.entry, plan.stop_loss, plan.take_profit))
    risk = abs(entry - stop)
    if risk <= 0:
        return []
    direction = 1 if target > entry else -1
    clean = _completed_candles(frame)
    if clean.empty:
        return []
    candidates: list[tuple[float, str]] = []
    highs = clean["high"].to_numpy(dtype=float)
    lows = clean["low"].to_numpy(dtype=float)
    opens = clean["open"].to_numpy(dtype=float)
    closes = clean["close"].to_numpy(dtype=float)
    for index in range(1, len(clean) - 1):
        if direction > 0:
            if highs[index] >= highs[index - 1] and highs[index] >= highs[index + 1]:
                # A sweep wick marks liquidity; its candle body is the cleaner
                # target reference from the stop-loss / take-profit guideline.
                for value, basis in ((closes[index], "sweep body close"), (opens[index], "sweep body open")):
                    if value > entry:
                        candidates.append((float(value), basis))
                candidates.append((float(highs[index]), "swing high"))
            if closes[index] > entry:
                candidates.append((float(closes[index]), "candle close"))
            if opens[index] > entry:
                candidates.append((float(opens[index]), "candle open"))
        else:
            if lows[index] <= lows[index - 1] and lows[index] <= lows[index + 1]:
                for value, basis in ((closes[index], "sweep body close"), (opens[index], "sweep body open")):
                    if value < entry:
                        candidates.append((float(value), basis))
                candidates.append((float(lows[index]), "swing low"))
            if closes[index] < entry:
                candidates.append((float(closes[index]), "candle close"))
            if opens[index] < entry:
                candidates.append((float(opens[index]), "candle open"))
    for poi in plan.pois:
        price = float(poi.price)
        if (direction > 0 and price > entry) or (direction < 0 and price < entry):
            candidates.append((price, f"POI {poi.kind}"))
    for label, price in (("support", plan.support), ("resistance", plan.resistance)):
        level = float(price or 0.0)
        if level > 0 and ((direction > 0 and level > entry) or (direction < 0 and level < entry)):
            candidates.append((level, label))
    minimum = entry + direction * 0.6 * risk
    ahead = [item for item in candidates if (item[0] >= minimum if direction > 0 else item[0] <= minimum)]
    ahead.sort(key=lambda item: item[0] if direction > 0 else -item[0])
    deduped: list[tuple[float, str]] = []
    for price, basis in ahead:
        if deduped and abs(price - deduped[-1][0]) < 0.12 * risk:
            continue
        deduped.append((price, basis))
    return deduped


def _take_profit_ladder(plan: bias.BiasReport, frame: pd.DataFrame | None = None) -> list[dict[str, Any]]:
    """Build the exact configured R-multiple ladder from the confirmed stop."""
    if plan.entry is None or plan.stop_loss is None or plan.take_profit is None:
        return []
    entry, stop, target = map(float, (plan.entry, plan.stop_loss, plan.take_profit))
    risk = abs(entry - stop)
    if risk <= 0:
        return []
    direction = 1 if target > entry else -1
    # Structure is evidence for the setup, but it never truncates or stretches
    # a displayed target. Every level is exactly its configured R multiple.
    levels: list[dict[str, Any]] = []
    previous_ratio = 0.0
    cumulative_r = 0.0
    plan_direction = "BUY" if direction > 0 else "SELL"
    for label, planned_ratio, allocation, instruction in cfg.TAKE_PROFIT_LADDER:
        ratio = float(planned_ratio)
        chosen = entry + direction * ratio * risk
        stage_r = float(allocation) * ratio
        cumulative_r += stage_r
        levels.append({
            "label": label,
            "ratio": ratio,
            "planned_ratio": ratio,
            "step_r": round(ratio - previous_ratio, 2),
            "allocation": float(allocation),
            "instruction": instruction,
            "price": round(chosen, 5),
            "basis": "exact native-point risk plan",
            "direction": plan_direction,
            "move_price": round(direction * (chosen - entry), 5),
            "move_percent": round(abs(chosen - entry) / entry * 100.0, 3) if entry else 0.0,
            "stage_r": round(stage_r, 2),
            "cumulative_r": round(cumulative_r, 2),
        })
        previous_ratio = ratio
    return levels


_WATCH_BULLISH_POIS = {"FVG_BULL", "ORDER_BLOCK_BULL", "SUPPORT", "TRENDLINE_UP"}
_WATCH_BEARISH_POIS = {"FVG_BEAR", "ORDER_BLOCK_BEAR", "RESISTANCE", "TRENDLINE_DOWN"}
_WATCH_FVG_OB_POIS = {"FVG_BULL", "ORDER_BLOCK_BULL", "FVG_BEAR", "ORDER_BLOCK_BEAR"}


def _aligned_watch_zones(
    view: bias.BiasReport, direction: str, price: float, atr: float = 0.0, limit: int = 3
) -> list[bias.Poi]:
    """Return HTF FVG/OB zones a reference entry could tap in the given direction."""
    if direction not in {BUY, SELL}:
        return []
    kinds = _WATCH_BULLISH_POIS if direction == BUY else _WATCH_BEARISH_POIS
    zones = [
        poi for poi in view.pois
        if poi.kind in _WATCH_FVG_OB_POIS
        and poi.kind in kinds
        and (
            (direction == BUY and poi.price <= price)
            or (direction == SELL and poi.price >= price)
        )
    ]
    zones.sort(key=lambda poi: (poi.distance_atr, -poi.strength))
    unique: list[bias.Poi] = []
    seen: set[tuple[str, str, float]] = set()
    tolerance = 0.1 * atr if atr > 0 else 0.0
    for poi in zones:
        key = (poi.timeframe, poi.kind, round(float(poi.price), 6))
        if key in seen:
            continue
        if tolerance and any(abs(float(poi.price) - float(kept.price)) <= tolerance for kept in unique):
            continue
        seen.add(key)
        unique.append(poi)
        if len(unique) >= limit:
            break
    return unique


def _reference_watch_plan(
    view: bias.BiasReport,
    pair: str,
    price: float,
    atr: float,
    style: str,
    rates: dict[str, float] | None = None,
    *,
    entry_timeframe: str | None = None,
    analysis_timeframe: str | None = None,
    entry_age_minutes: float | None = None,
) -> dict[str, Any] | None:
    """Derive a non-actionable "if it triggers" plan from completed structure.

    This is display-only context for HOLD rows and never becomes a live entry.
    Direction follows the higher-timeframe bias, then the bias-quality vote, then
    the nearest directional POI. For the watch entry, prefer a valid entry-role
    FVG/OB only when an aligned market-role FVG/OB confirms it; otherwise use the
    nearest aligned market-role zone before considering the wider bias map. This
    keeps the plotted entry near the lower-timeframe setup while retaining the
    H1/market confluence. The stop uses the configured native-point ATR band and
    TP2 is an exact 2R.
    """
    if price <= 0 or atr <= 0:
        return None

    direction = view.bias if view.bias in {bias.BULLISH, bias.BEARISH} else view.quality_bias
    if direction not in {bias.BULLISH, bias.BEARISH}:
        for poi in sorted(view.pois, key=lambda item: item.distance_atr):
            if poi.kind in _WATCH_BULLISH_POIS:
                direction = bias.BULLISH
                break
            if poi.kind in _WATCH_BEARISH_POIS:
                direction = bias.BEARISH
                break
    if direction not in {bias.BULLISH, bias.BEARISH}:
        return None

    kinds = _WATCH_BULLISH_POIS if direction == bias.BULLISH else _WATCH_BEARISH_POIS
    if direction == bias.BULLISH:
        aligned = [poi for poi in view.pois if poi.kind in kinds and poi.price <= price]
    else:
        aligned = [poi for poi in view.pois if poi.kind in kinds and poi.price >= price]
    aligned_zones = [poi for poi in aligned if poi.kind in _WATCH_FVG_OB_POIS]
    entry_zones = [poi for poi in aligned_zones if poi.role == "entry"]
    market_zones = [poi for poi in aligned_zones if poi.role == "market"]
    bias_zones = [poi for poi in aligned_zones if poi.role == "bias"]
    if entry_timeframe == "M15":
        # Prefer a current, unmitigated 15m FVG/OB aligned with the higher-
        # timeframe direction and confirmed by the H1 market map. When the M15
        # feed is stale or has no live zone, fall back to the market/bias map so
        # the HOLD row still shows the conditional watch level (reference only,
        # never an actionable entry).
        freshness = data.freshness_status(
            entry_age_minutes, pair=pair, timeframe=entry_timeframe
        )
        m15_zones = [poi for poi in entry_zones if poi.timeframe == entry_timeframe]
        market_mtf_zones = [
            poi for poi in market_zones
            if poi.timeframe == (analysis_timeframe or "H1")
        ]
        if not freshness.get("stale") and m15_zones and market_mtf_zones:
            pool = m15_zones
        elif market_mtf_zones:
            pool = market_mtf_zones
        elif m15_zones:
            pool = m15_zones
        elif bias_zones:
            pool = bias_zones
        else:
            pool = aligned
    elif entry_zones and market_zones:
        # The entry timeframe supplies the watch level; the market timeframe
        # must independently agree with the higher-timeframe direction.
        pool = entry_zones
    elif market_zones:
        pool = market_zones
    elif bias_zones:
        pool = bias_zones
    else:
        pool = aligned

    chosen_poi: bias.Poi | None = None
    if pool:
        chosen_poi = min(
            pool,
            key=lambda poi: (poi.distance_atr, -poi.strength),
        )
        entry = float(chosen_poi.price)
    elif direction == bias.BULLISH and 0.0 < view.support < price:
        entry = float(view.support)
    elif direction == bias.BEARISH and view.resistance > price > 0.0:
        entry = float(view.resistance)
    else:
        entry = float(price)

    engine = risk_manager.style_risk_plan(pair, atr, style, rates)
    sl_distance = float(engine.get("sl_distance", 0.0))
    tp_distance = float(engine.get("tp_distance", 0.0))
    if sl_distance <= 0 or tp_distance <= 0:
        return None

    if direction == bias.BULLISH:
        stop, target, signal = entry - sl_distance, entry + tp_distance, BUY
    else:
        stop, target, signal = entry + sl_distance, entry - tp_distance, SELL

    plan = replace(view, entry=entry, stop_loss=stop, take_profit=target)
    poi_payload = (
        {
            "kind": chosen_poi.kind,
            "timeframe": chosen_poi.timeframe,
            "role": chosen_poi.role,
            "price": float(chosen_poi.price),
        }
        if chosen_poi is not None
        else None
    )
    return {
        "entry": float(entry),
        "stop_loss": float(stop),
        "take_profit": float(target),
        "take_profit_ladder": _take_profit_ladder(plan),
        "direction": signal,
        "entry_type": "REFERENCE_WATCH",
        "basis": (
            (
                f"Reference entry at {chosen_poi.timeframe} {chosen_poi.kind} midpoint; "
                f"{chosen_poi.role}-role completed-candle zone. "
                if chosen_poi is not None else
                "Reference entry at nearest aligned completed-candle support/resistance or last close; "
            )
            + "configured native-point stop, exact 2R TP2. Not actionable."
        ),
        "poi": poi_payload,
        "style": style,
        "risk_reward": float(_plan_risk_reward(plan)),
        "sl_points": float(engine.get("sl_points", 0.0)),
        "reference_only": True,
    }


def _build_analysis(
    pair: str,
    entry_timeframe: str,
    analysis_timeframe: str,
    bias_timeframe: str,
    style: str,
    *,
    no_news: bool,
) -> tuple[decision.Decision, dict[str, Any]]:
    """Build a role-aware analysis for the dashboard and CLI scanner.

    Technical score, ML conviction, style selection and entry confirmation are
    calculated independently from the candidate entry timeframe. Directional
    context comes from the selected bias timeframe; the market-analysis frame
    (H1 by default) supplies intermediate structure and POIs. Every input is
    restricted to completed candles.
    """
    # The agent owns style selection. Callers may still pass a style for
    # backtests, but every live/dashboard signal is auto-selected.
    style = "auto"
    if entry_timeframe not in cfg.TIMEFRAMES:
        raise ValueError(f"Unsupported entry timeframe: {entry_timeframe!r}")
    if analysis_timeframe not in cfg.ANALYSIS_TIMEFRAMES:
        raise ValueError(f"Unsupported analysis timeframe: {analysis_timeframe!r}")
    if bias_timeframe not in cfg.BIAS_TIMEFRAMES:
        raise ValueError(f"Unsupported bias timeframe: {bias_timeframe!r}")

    # Each scan candidate must use its own timeframe's technical score and ML
    # artifact. Previously every M5/M15/H1 candidate inherited the same H1 vote,
    # so scanning entry timeframes could not surface a signal unique to M5/M15.
    result, report = _build_signal(pair, entry_timeframe, style, no_news=no_news)
    chosen_style = str(report["style"])
    rates = risk_manager.quote_rates()
    reference = str(report["analysis"].get("reference_bias", bias.NEUTRAL))
    entry_frame = data.ensure_data(pair, entry_timeframe)
    entry_age_minutes: float | None = None
    if not entry_frame.empty:
        entry_stamp = pd.Timestamp(entry_frame["timestamp_utc"].iloc[-1])
        entry_stamp = (
            entry_stamp.tz_localize("UTC") if entry_stamp.tzinfo is None
            else entry_stamp.tz_convert("UTC")
        )
        entry_age_minutes = round(
            (datetime.now(timezone.utc) - entry_stamp.to_pydatetime()).total_seconds() / 60.0,
            1,
        )
        early_freshness = data.freshness_status(
            entry_age_minutes, pair=pair, timeframe=entry_timeframe
        )
        if early_freshness["warning"]:
            # Visible near the top of the dashboard's reasons list without
            # changing the final decision: this is a warning, never a gate.
            result = replace(result, reasons=[str(early_freshness["warning"]), *result.reasons])
    entry_features = strategy.add_ict_features(_lookback_candles(entry_frame))
    entry_atr = float(entry_features["atr_14"].iloc[-1] or 0.0) if not entry_features.empty else 0.0
    market_entry = float(entry_features["close"].iloc[-1]) if not entry_features.empty else 0.0
    start_engine = risk_manager.style_risk_plan(pair, entry_atr, chosen_style, rates)
    bias_frame = data.ensure_data(pair, bias_timeframe)
    market_frame = data.ensure_data(pair, analysis_timeframe)
    h4_frame = data.ensure_data(pair, "H4")
    # FVG / order-block zones are read on both the higher bias timeframe and the
    # market-analysis timeframe. The entry frame only supplies the lower-timeframe
    # trigger, never a competing directional map.
    entry_view = bias.compute_bias(
        entry_frame,
        pair,
        reference_bias=reference,
        style=chosen_style,
        timeframe=entry_timeframe,
        rates=rates,
        context_frames={"bias": bias_frame, "market": market_frame, "H4": h4_frame},
        context_timeframes={"bias": bias_timeframe, "market": analysis_timeframe, "H4": "H4"},
        role="entry",
    )
    bias_view = bias.compute_bias(
        bias_frame,
        pair,
        reference_bias=reference,
        style=chosen_style,
        timeframe=bias_timeframe,
        rates=rates,
        context_frames={"market": market_frame, "entry": entry_frame, "H4": h4_frame},
        context_timeframes={"market": analysis_timeframe, "entry": entry_timeframe, "H4": "H4"},
        role="bias",
    )
    # A directional model proposal becomes an entry only after a completed
    # entry candle taps and rejects a higher-timeframe FVG/order block.
    direction_hint = result.signal if result.signal in {BUY, SELL} else "HOLD"
    poi_confirmation = _confirmed_poi_entry(
        entry_frame, entry_view.pois, direction_hint, pair, entry_timeframe
    ) if direction_hint in {BUY, SELL} else None
    confirmed_poi, planned_entry, planned_stop = poi_confirmation if poi_confirmation else (None, None, None)
    planned_take = None
    market_sign = 1 if direction_hint == BUY else -1 if direction_hint == SELL else 0
    entry_guide_reasons = tuple(
        reason for reason in entry_view.reasons if reason.startswith("FVG/OB entry guide:")
    )
    merged = replace(
        bias_view,
        phase=str(report["phase"]),
        support=entry_view.support,
        resistance=entry_view.resistance,
        entry=planned_entry,
        stop_loss=planned_stop,
        take_profit=planned_take,
        pois=entry_view.pois,
        poi_guideline=entry_view.poi_guideline or bias_view.poi_guideline,
        reasons=bias_view.reasons + entry_guide_reasons + (
            f"Bias from {cfg.TIMEFRAME_LABELS[bias_timeframe]} higher timeframe",
            f"Entry trigger from completed {cfg.TIMEFRAME_LABELS[entry_timeframe]} POI rejection candle",
            "Structural stop is beyond the confirmed higher-timeframe POI",
        ),
    )

    structural_engine = (
        risk_manager.structural_risk_plan(
            pair, float(planned_entry), float(planned_stop), entry_atr, chosen_style, rates
        ) if planned_entry is not None and planned_stop is not None else None
    )
    if structural_engine:
        planned_take = float(planned_entry) + market_sign * float(structural_engine["tp_distance"])
        merged = replace(merged, take_profit=planned_take)
    risk_reward = _plan_risk_reward(merged)
    fallback_style: str | None = None
    if result.signal in {BUY, SELL} and risk_reward < cfg.MIN_RISK_REWARD - 1e-9:
        scalp_view = bias.compute_bias(
            entry_frame, pair, reference_bias=reference, style="scalp",
            timeframe=entry_timeframe, rates=rates,
            context_frames={"bias": bias_frame, "market": market_frame},
            context_timeframes={"bias": bias_timeframe, "market": analysis_timeframe},
            role="entry",
        )
        scalp_engine = risk_manager.structural_risk_plan(
            pair, float(planned_entry), float(planned_stop), entry_atr, "scalp", rates
        ) if planned_entry is not None and planned_stop is not None else risk_manager.style_risk_plan(pair, entry_atr, "scalp", rates)
        scalp_plan = replace(
            scalp_view,
            entry=planned_entry,
            stop_loss=planned_stop,
            take_profit=(float(planned_entry) + market_sign * float(scalp_engine["tp_distance"]))
                if planned_entry is not None and market_sign else None,
        )
        scalp_rr = _plan_risk_reward(scalp_plan)
        wanted = bias.BULLISH if result.signal == BUY else bias.BEARISH
        if (
            scalp_rr >= cfg.MIN_RISK_REWARD - 1e-9
            and scalp_plan.entry is not None
            and scalp_view.bias in {wanted, bias.NEUTRAL}
        ):
            merged = replace(
                merged,
                entry=scalp_plan.entry,
                stop_loss=scalp_plan.stop_loss,
                take_profit=scalp_plan.take_profit,
                pois=scalp_view.pois,
                poi_guideline=scalp_view.poi_guideline or merged.poi_guideline,
                reasons=merged.reasons + (
                    f"2:1 R:R gate failed ({risk_reward:.2f}R) · scalp fallback selected",
                ),
            )
            thresholds = strategy.style_thresholds("scalp")
            report["style"] = "scalp"
            report["risk"] = {
                "sl_atr": float(thresholds["sl_atr"]),
                "tp_atr": float(thresholds["tp_atr"]),
                "max_hold_bars": int(thresholds["max_hold_bars"]),
            }
            fallback_style = "scalp"
            structural_engine = scalp_engine if confirmed_poi is not None else structural_engine
            risk_reward = scalp_rr
        else:
            result = replace(
                result,
                signal=HOLD,
                reasons=[*result.reasons,
                         f"2:1 R:R gate failed ({risk_reward:.2f}R) · scalp fallback unavailable -> HOLD"],
            )
            fallback_style = "none"

    chosen_style = str(report["style"])
    result = bias.apply_bias_filter(result, merged)
    result.reasons.append(
        f"Timeframes · entry {cfg.TIMEFRAME_LABELS[entry_timeframe]} · "
        f"market {cfg.TIMEFRAME_LABELS[analysis_timeframe]} · "
        f"bias {cfg.TIMEFRAME_LABELS[bias_timeframe]}"
    )
    engine = structural_engine or risk_manager.style_risk_plan(pair, entry_atr, chosen_style, rates)
    engine["selection_reason"] = str(report.get("selection_reason") or "auto-selected from market conditions")
    if fallback_style == "scalp":
        engine["selection_reason"] = "Scalp fallback after the primary 2R gate failed"
    engine["chosen_by"] = "agent"
    analysis_pair = pair
    analysis_point_source = str(engine.get("point_source", "placeholder"))

    ladder = _take_profit_ladder(merged, entry_frame)
    analysis = dict(bias.to_dict(merged))
    # ``merged`` carries the higher-timeframe bias map. Final gates must use the
    # completed entry candle for confirmation and the entry-derived native-point
    # plan for the stop, not the bias-timeframe ATR/stop inside compute_bias().
    analysis.update({
        "entry_body_close": entry_view.body_close,
        "sl_points": engine["sl_points"],
        "sl_pips": engine["sl_pips"],
        "sl_eu_pips": engine["sl_eu_pips"],
        "point_source": engine["point_source"],
        "entry_poi_confirmed": confirmed_poi is not None,
        "entry_poi": ({
            "kind": confirmed_poi.kind, "timeframe": confirmed_poi.timeframe,
            "role": confirmed_poi.role, "zone_low": confirmed_poi.zone_low,
            "zone_high": confirmed_poi.zone_high,
        } if confirmed_poi else None),
    })
    analysis["market_reference"] = market_entry or None
    analysis["entry_type"] = "CONFIRMED_POI_CLOSE" if confirmed_poi else "NONE"
    analysis["entry_basis"] = (
        f"Completed {cfg.TIMEFRAME_LABELS[entry_timeframe]} close after rejection of {confirmed_poi.timeframe} {confirmed_poi.kind}; "
        "structural stop beyond the zone; TP2 is exact 2R. Broker fill may differ by spread/slippage."
        if confirmed_poi else "No confirmed higher-timeframe FVG/order-block tap and rejection"
    )
    if not entry_frame.empty:
        reference_time = pd.Timestamp(entry_frame["timestamp_utc"].iloc[-1])
        reference_time = (
            reference_time.tz_localize("UTC") if reference_time.tzinfo is None
            else reference_time.tz_convert("UTC")
        )
        analysis["market_reference_time"] = reference_time.isoformat()
        analysis["price_age_minutes"] = entry_age_minutes
        freshness = data.freshness_status(
            entry_age_minutes, pair=pair, timeframe=entry_timeframe
        )
        analysis["freshness_status"] = str(freshness["status"])
        analysis["freshness_warning"] = str(freshness["warning"])
        analysis["chart_guides"] = _chart_guides(entry_frame, entry_timeframe)
        report["freshness_warning"] = str(freshness["warning"])
    tp2 = next((level for level in ladder if level["label"] == "TP2"), None)
    if tp2 is not None:
        analysis["take_profit"] = float(tp2["price"])
        if merged.entry is not None and merged.stop_loss is not None:
            risk_distance = abs(float(merged.entry) - float(merged.stop_loss))
            if risk_distance > 0:
                risk_reward = abs(float(tp2["price"]) - float(merged.entry)) / risk_distance
    else:
        risk_reward = float(engine.get("risk_reward", cfg.MIN_RISK_REWARD))
    analysis["risk_reward"] = float(risk_reward)
    trigger_row = entry_features.iloc[-1] if not entry_features.empty else pd.Series(dtype=float)
    trigger_checks = {
        "buy": any(float(trigger_row.get(name, 0.0) or 0.0) == 1.0 for name in ("bos_bull", "choch_bull", "sweep_bull")),
        "sell": any(float(trigger_row.get(name, 0.0) or 0.0) == 1.0 for name in ("bos_bear", "choch_bear", "sweep_bear")),
    }
    trigger_names = {
        "buy": [name for name in ("BOS up", "ChoCH up", "sell-side sweep/reclaim")
                if float(trigger_row.get({"BOS up": "bos_bull", "ChoCH up": "choch_bull", "sell-side sweep/reclaim": "sweep_bull"}[name], 0.0) or 0.0) == 1.0],
        "sell": [name for name in ("BOS down", "ChoCH down", "buy-side sweep/reclaim")
                 if float(trigger_row.get({"BOS down": "bos_bear", "ChoCH down": "choch_bear", "buy-side sweep/reclaim": "sweep_bear"}[name], 0.0) or 0.0) == 1.0],
    }
    analysis["entry_trigger"] = {
        **trigger_checks,
        "detail": "; ".join(trigger_names.get(str(report.get("proposed_signal") or result.signal).lower(), []))
        or "No aligned BOS, ChoCH, or sweep/reclaim on the completed entry candle",
        "evidence": trigger_names,
    }
    analysis["take_profit_ladder"] = ladder
    analysis["style_fallback"] = fallback_style
    analysis["pair"] = analysis_pair
    analysis["point_source"] = analysis_point_source
    analysis["engine"] = engine
    report["engine"] = engine

    role_labels = {
        "entry": cfg.TIMEFRAME_LABELS[entry_timeframe],
        "market": cfg.TIMEFRAME_LABELS[analysis_timeframe],
        "bias": cfg.TIMEFRAME_LABELS[bias_timeframe],
    }
    result, final = decision.finalize_decision(
        result, report, analysis, timeframes=role_labels
    )
    if not bool(final.get("actionable")):
        # Keep failed setup evidence and gates, but never publish entry/SL/TP
        # as a live candidate until every final authority gate passes.
        analysis.update({
            "entry": None, "stop_loss": None, "take_profit": None,
            "take_profit_ladder": [], "entry_type": "NONE",
        })
        ladder = []
        # Separate, clearly non-actionable watch plan for HOLD rows so the scan
        # can show the conditional levels the agent is monitoring. It never
        # feeds the actionable entry/SL/TP fields above or execution.
        analysis["reference_plan"] = _reference_watch_plan(
            merged, pair, market_entry, entry_atr, chosen_style, rates,
            entry_timeframe=entry_timeframe,
            analysis_timeframe=analysis_timeframe,
            entry_age_minutes=entry_age_minutes,
        )
        analysis["reference_only"] = True
        reference_plan = analysis.get("reference_plan")
        if reference_plan:
            direction = str(reference_plan.get("direction") or "")
            entry_label = cfg.TIMEFRAME_LABELS.get(entry_timeframe, entry_timeframe)
            zones = _aligned_watch_zones(merged, direction, market_entry, entry_atr)
            existing = str(final.get("hold_reason") or "").strip()
            if zones:
                zone_text = " / ".join(
                    f"{poi.timeframe} {poi.kind} ~{poi.price:.6g}" for poi in zones
                )
                rejection = "bearish" if direction == SELL else "bullish"
                watch = (
                    f"{direction} watch: aligned {zone_text}. "
                    f"Wait for a completed {entry_label} tap into either zone plus a "
                    f"{rejection} rejection candle to confirm the {direction} entry."
                )
                final["hold_reason"] = watch + (f" Why still HOLD: {existing}" if existing else "")
            else:
                poi = reference_plan.get("poi") or {}
                zone = (
                    f"{poi.get('timeframe')} {poi.get('kind')}"
                    if poi else "the nearest aligned zone"
                )
                entry_price = float(reference_plan.get("entry") or 0.0)
                final["hold_reason"] = (
                    existing
                    + f" Watch level: {direction} reference near {entry_price:.6g} from {zone}; "
                    + f"wait for a completed {entry_label} tap/rejection there before treating it "
                    + "as a trigger."
                )
    report["final_decision"] = final
    report["analysis"] = analysis
    risk_plan = dict(report.get("risk") or {})
    risk_plan.setdefault("sl_atr", float(report.get("sl_atr", cfg.SL_ATR_MULTIPLIER)))
    risk_plan.setdefault("tp_atr", float(report.get("tp_atr", cfg.TP_ATR_MULTIPLIER)))
    risk_plan.setdefault("max_hold_bars", int(report.get("max_hold_bars", 12)))
    risk_plan["take_profit_levels"] = ladder
    risk_plan["risk_reward"] = float(risk_reward)
    risk_plan.update(engine)
    report["risk"] = risk_plan
    report["entry_timeframe"] = entry_timeframe
    report["analysis_timeframe"] = analysis_timeframe
    report["bias_timeframe"] = bias_timeframe
    try:
        _record_reference_signal(pair, entry_timeframe, analysis_timeframe, bias_timeframe, report, result)
    except Exception as exc:  # a journal failure must never break a read-only scan
        print(f"[signal_review] snapshot skipped for {pair} {entry_timeframe}: "
              f"{type(exc).__name__}: {exc}")
    return result, report


def run_signal(args: argparse.Namespace) -> None:
    """Produce a signal from the latest completed candle (no execution)."""
    pair, timeframe = args.pair, args.timeframe
    analysis_tf = getattr(args, "analysis_timeframe", cfg.DEFAULT_ANALYSIS_TIMEFRAME)
    bias_tf = getattr(args, "bias_timeframe", cfg.DEFAULT_BIAS_TIMEFRAME)
    result, report = _build_analysis(
        pair, timeframe, analysis_tf, bias_tf, args.style, no_news=args.no_news
    )
    print(decision.breakdown(result))
    analysis = report["analysis"]
    reason = (
        f"{report['phase']} / {report['style']} | Bias {analysis['bias']} "
        f"({analysis['confidence']:.0f}% · {cfg.TIMEFRAME_LABELS[bias_tf]}) | "
        f"R:R {float(analysis.get('risk_reward', 0.0)):.2f} | "
        f"{analysis['liquidity_state']} | " + ", ".join(report["reasons"])
    )
    _send_actionable_signal(TelegramNotifier(), pair, timeframe, result, report, reason)


def run_scan(args: argparse.Namespace) -> None:
    """Scan every configured pair/timeframe and report actionable signals."""
    notifier = TelegramNotifier()
    quiet = bool(getattr(args, "quiet", False))
    actionable = 0
    stale: list[str] = []
    errors: list[str] = []
    analysis_tf = getattr(args, "analysis_timeframe", cfg.DEFAULT_ANALYSIS_TIMEFRAME)
    bias_tf = getattr(args, "bias_timeframe", cfg.DEFAULT_BIAS_TIMEFRAME)
    for pair in cfg.PAIRS:
        for timeframe in cfg.SCAN_TIMEFRAMES:
            try:
                result, report = _build_analysis(
                    pair, timeframe, analysis_tf, bias_tf, args.style, no_news=args.no_news
                )
            except Exception as exc:  # keep scanning other pairs on provider errors
                message = f"{pair} {timeframe}: {type(exc).__name__}: {exc}"
                print(f"[scan] skipped {message}")
                errors.append(message)
                continue
            probabilities = report["probabilities"]
            analysis = report["analysis"]
            top = max(probabilities, key=lambda key: probabilities[key])
            print(
                f"[scan] {pair:10s} {timeframe:3s} {result.signal:4s} "
                f"style={report['style']:5s} bias={analysis['bias']:7s} "
                f"phase={report['phase']:12s} score={result.score:5.1f} "
                f"ML {top}={probabilities[top]:.2f}"
            )
            warning = str(analysis.get("freshness_warning") or "")
            if warning:
                stale.append(f"{pair} {timeframe}: {warning}")
            if result.should_trade:
                actionable += 1
                reasons = (
                    f"{report['phase']} / {report['style']} | Bias {analysis['bias']} | "
                    f"{analysis['liquidity_state']} | " + ", ".join(report["reasons"])
                )
                _send_actionable_signal(notifier, pair, timeframe, result, report, reasons)
    # Grade reference signals whose holding window has closed, so accuracy is
    # refreshed on every hourly scan instead of only during a retrain.
    grading: dict[str, Any] | None = None
    try:
        grading = signal_review.grade_pending_signals()
        if grading["graded"]:
            print(
                f"[scan] graded {grading['graded']} matured reference signal(s) "
                f"({grading['missed_2r']} missed 2R, {grading['avoided']} clean avoids)"
            )
        for item in grading.get("matured_signals", []):
            notifier.send_signal_grade(
                str(item.get("pair") or ""),
                str(item.get("timeframe") or ""),
                str(item.get("signal") or ""),
                str(item.get("outcome") or ""),
                r_multiple=float(item.get("r_multiple") or 0.0),
                causes=item.get("causes"),
            )
    except Exception as exc:  # never block the scan on ledger maintenance
        print(f"[scan] signal grading skipped: {type(exc).__name__}: {exc}")
    try:
        equity = execution.ExecutionEngine().account_equity() or 0.0
    except Exception:
        equity = 0.0
    _notify_risk(notifier, equity)
    now = datetime.now(timezone.utc)
    if not quiet and _ALERT_STATE.should_send_event(f"heartbeat|{now:%Y-%m-%dT%H}"):
        notifier.send_heartbeat(
            {
                "UTC": now.strftime("%Y-%m-%d %H:%M"),
                "Pairs scanned": len(cfg.PAIRS) * len(cfg.SCAN_TIMEFRAMES),
                "Actionable": actionable,
                "Stale": len(stale),
                "Errors": len(errors),
            },
            stale=stale,
            errors=errors,
        )
    _maybe_daily_summary(notifier, grading, quiet=quiet)
    print(f"[scan] complete: {actionable} actionable signal(s) across "
          f"{len(cfg.PAIRS) * len(cfg.SCAN_TIMEFRAMES)} pair/timeframe combinations")


def run_live_demo(args: argparse.Namespace) -> None:
    """Signal plus OANDA demo execution guarded by role-aware risk checks."""
    from risk_manager import calculate_position_size

    pair, timeframe = args.pair, args.timeframe
    analysis_tf = getattr(args, "analysis_timeframe", cfg.DEFAULT_ANALYSIS_TIMEFRAME)
    bias_tf = getattr(args, "bias_timeframe", cfg.DEFAULT_BIAS_TIMEFRAME)
    result, report = _build_analysis(
        pair, timeframe, analysis_tf, bias_tf, args.style, no_news=args.no_news
    )
    print(decision.breakdown(result))
    analysis = report["analysis"]
    notifier = TelegramNotifier()
    final = report["final_decision"]
    reason = (
        f"{final['setup_grade']} · {report['phase']} / {report['style']} | Bias {analysis['bias']} "
        f"({analysis['confidence']:.0f}% · {cfg.TIMEFRAME_LABELS[bias_tf]}) | "
        f"R:R {float(analysis.get('risk_reward', 0.0)):.2f} | "
        f"{analysis['liquidity_state']} | " + ", ".join(report["reasons"])
    )
    _send_actionable_signal(notifier, pair, timeframe, result, report, reason)

    if not result.should_trade:
        print(f"[live_demo] no qualifying trade · {final['setup_grade']} · {final['setup_grade_detail']}")
        return
    engine = execution.ExecutionEngine()
    equity = engine.account_equity() or 10_000.0
    state = tracker.performance_metrics()
    allowed, drawdown = _notify_risk(notifier, equity)
    if not allowed:
        print(f"[live_demo] risk kill-switch active {drawdown}; no order placed")
        return

    entry = analysis.get("entry")
    stop = analysis.get("stop_loss")
    target = analysis.get("take_profit")
    if entry is None or stop is None or target is None:
        print("[live_demo] incomplete entry plan; no order placed")
        return
    candles = data.ensure_data(pair, timeframe)
    latest_atr = float(strategy.add_ict_features(candles)["atr_14"].iloc[-1]) or 1.0
    sl_distance = abs(float(entry) - float(stop))
    tp_distance = abs(float(target) - float(entry))
    sizing = calculate_position_size(
        equity,
        float(entry),
        latest_atr,
        pair,
        result.signal,
        sl_mult=sl_distance / latest_atr,
        tp_mult=tp_distance / latest_atr,
    )
    order_result = engine.place_market_order(pair, result.signal, sizing)
    ids = execution.ExecutionEngine.journal_ids(order_result)
    if ids["broker_id"]:
        entry_ts = ids["fill_time"] or str(analysis.get("market_reference_time") or "")
        if entry_ts:
            tracker.record_pending_order(
                broker_id=ids["broker_id"],
                broker_order_id=ids["broker_order_id"] or None,
                broker_trade_id=ids["broker_trade_id"] or None,
                pair=pair,
                timeframe=timeframe,
                side=result.signal,
                units=float(sizing.units),
                entry=float(entry),
                stop_loss=float(stop),
                take_profit=float(target),
                entry_ts=entry_ts,
                style=str(report["style"]),
                setup_grade=str(final["setup_grade"]),
                features=_journal_snapshot(pair, timeframe, report, result.signal,
                                           float(entry), float(stop), float(target)),
            )
            print(f"[live_demo] queued journal snapshot for broker id {ids['broker_id']}")
        else:
            print("[live_demo] broker fill time unavailable; journal snapshot skipped")
    else:
        print("[live_demo] broker ids unavailable; journal snapshot skipped")
    synced = engine.sync_journal(notify=True)
    print(f"[live_demo] journaled {len(synced)} newly closed demo trade(s)")
    print(f"[live_demo] executed grade: {final['setup_grade']} · {final['setup_grade_detail']}")
    print(f"[live_demo] journal metrics before trade: {state}")


def run_journal_sync(args: argparse.Namespace) -> None:
    """Reconcile broker-closed demo trades with the local SQLite journal."""
    logged = execution.ExecutionEngine().sync_journal(limit=100, notify=True)
    print(f"[journal_sync] logged {len(logged)} newly closed demo trade(s)")
    for key, value in tracker.performance_metrics().items():
        print(f"  {key}: {value:.2f}" if isinstance(value, float) else f"  {key}: {value}")


def run_monitor(args: argparse.Namespace) -> None:
    """Check open demo positions and alert once per staged take-profit level."""
    notifier = TelegramNotifier()
    engine = execution.ExecutionEngine()
    positions = engine.monitor_positions()
    if not positions:
        print("[monitor] no open positions")
        return
    pending = tracker.fetch_pending_orders(limit=200)
    price_cache: dict[str, float] = {}
    alerts = 0
    for position in positions:
        instrument = str(position.get("instrument") or "")
        if not instrument:
            continue
        long_units = float((position.get("long") or {}).get("units") or 0.0)
        short_units = float((position.get("short") or {}).get("units") or 0.0)
        side = "BUY" if long_units > 0 else "SELL" if short_units > 0 else ""
        if not side:
            continue
        rows = pending[pending["pair"] == instrument] if not pending.empty else pending
        if rows.empty:
            continue
        match = rows.iloc[0]
        try:
            entry = float(match["entry"])
            stop = float(match["stop_loss"])
        except (TypeError, ValueError):
            continue
        if entry <= 0 or stop == entry:
            continue
        if instrument not in price_cache:
            price_cache[instrument] = engine.fetch_price(instrument, side)
        price = price_cache[instrument]
        if price <= 0:
            continue
        direction = 1 if side == "BUY" else -1
        risk_distance = abs(entry - stop)
        trade_id = str(match.get("broker_id") or instrument)
        for label, ratio, allocation, instruction in cfg.TAKE_PROFIT_LADDER:
            level_price = entry + direction * ratio * risk_distance
            hit = price >= level_price if side == "BUY" else price <= level_price
            if not hit or not _ALERT_STATE.should_send_tp(trade_id, label):
                continue
            notifier.send_take_profit_alert(
                instrument,
                side,
                {
                    "label": label,
                    "ratio": ratio,
                    "allocation": allocation,
                    "instruction": instruction,
                    "price": level_price,
                },
                timeframe=str(match.get("timeframe") or ""),
            )
            alerts += 1
    print(f"[monitor] checked {len(positions)} position(s), sent {alerts} staged alert(s)")


def run_retrain(args: argparse.Namespace) -> None:
    """Retrain chronologically and promote only on corrected OOS evidence."""
    grading = signal_review.grade_pending_signals()
    if grading["graded"]:
        print(
            f"[retrain] graded {grading['graded']} reference signal(s) from completed candles "
            f"({grading['missed_2r']} missed 2R, {grading['avoided']} clean avoids)"
        )
    quarantine = (
        datetime.now(timezone.utc) - timedelta(days=float(cfg.SIGNAL_TRAINING_MIN_AGE_DAYS))
    ).isoformat()
    for pair in cfg.PAIRS:
        for timeframe in cfg.TIMEFRAMES:
            candles = data.ensure_data(pair, timeframe)
            features, labels, returns = ml.build_training_frame(
                candles, fundamental_score=50.0, sentiment_score=50.0
            )
            overlays: list[tuple[pd.DataFrame, pd.Series, pd.Series]] = []
            journal_rows = tracker.journal_training_rows(
                pair=pair,
                timeframe=timeframe,
                feature_columns=list(features.columns),
            )
            if not journal_rows[0].empty:
                overlays.append(journal_rows)
                print(f"[retrain] merged {len(journal_rows[0])} verified demo outcome(s) for {pair} {timeframe}")
            signal_rows = tracker.signal_training_rows(
                pair=pair,
                timeframe=timeframe,
                feature_columns=list(features.columns),
                max_reference_ts=quarantine,
            )
            if not signal_rows[0].empty:
                overlays.append(signal_rows)
                print(f"[retrain] merged {len(signal_rows[0])} matured reference signal(s) for {pair} {timeframe}")
            features, labels, returns = _merge_training_rows(features, labels, returns, overlays)
            try:
                candidate = ml.train_models(features, labels, returns, timeframe=timeframe)
            except ml.ModelError as exc:
                print(f"[retrain] skipped {pair} {timeframe}: {exc}")
                continue
            production = ml.load_models(pair, timeframe)
            if ml.should_promote(candidate, production):
                ml.save_models(candidate, pair, timeframe)
                _MODEL_CACHE[(pair, timeframe)] = candidate
                print(
                    f"[retrain] promoted {pair} {timeframe} "
                    f"(Sharpe {candidate.oos_sharpe:.2f}, PF {candidate.oos_profit_factor:.2f})"
                )
            else:
                print(f"[retrain] kept production model for {pair} {timeframe}")


def run_signal_review(args: argparse.Namespace) -> None:
    """Grade passed reference signals and print precision/recall/accuracy."""
    payload = signal_review.review_payload(limit=int(cfg.SIGNAL_REVIEW_ROW_LIMIT))
    grading = payload["grading"]
    metrics = payload["metrics"]
    print(
        f"[signal_review] graded {grading['graded']} completed-candle signal(s): "
        f"{grading['missed_2r']} missed 2R, {grading['avoided']} clean avoids"
    )
    print(
        f"[signal_review] precision {metrics['precision']:.2f}% · "
        f"recall {metrics['recall']:.2f}% · accuracy {metrics['accuracy']:.2f}% · "
        f"F1 {metrics['f1']:.2f}% · samples {metrics['samples']}"
    )
    print(
        f"[signal_review] confusion TP={metrics['true_positive']} FP={metrics['false_positive']} "
        f"FN={metrics['false_negative']} TN={metrics['true_negative']}"
    )
    for row in payload["rows"][:10]:
        causes = ", ".join(str(item["code"]) for item in row["causes"]) or "none"
        print(
            f"[signal_review] {row['pair']:10s} {row['timeframe']:3s} {row['signal']:4s} "
            f"{row['status']:9s} {row['outcome']:16s} {causes}"
        )
    notifier = TelegramNotifier()
    for item in grading.get("matured_signals", []):
        notifier.send_signal_grade(
            str(item.get("pair") or ""),
            str(item.get("timeframe") or ""),
            str(item.get("signal") or ""),
            str(item.get("outcome") or ""),
            r_multiple=float(item.get("r_multiple") or 0.0),
            causes=item.get("causes"),
        )
    print("[signal_review] reference-only grades; broker trades and local notes stay separate")


def build_parser() -> argparse.ArgumentParser:
    """Create the CLI argument parser."""
    parser = argparse.ArgumentParser(description="SokoSweep AI Forex agent")
    parser.add_argument(
        "--mode",
        required=True,
        choices=("init_history", "train", "backtest", "signal", "scan", "live_demo", "journal_sync",
                 "signal_review", "retrain", "monitor"),
    )
    parser.add_argument("--pair", default="EUR_USD", choices=cfg.PAIRS)
    parser.add_argument("--timeframe", default=cfg.DEFAULT_ENTRY_TIMEFRAME, choices=cfg.TIMEFRAMES,
                        help="Entry timeframe (M5/M15 for entries)")
    parser.add_argument("--analysis-timeframe", default=cfg.DEFAULT_ANALYSIS_TIMEFRAME,
                        choices=cfg.ANALYSIS_TIMEFRAMES, help="Market-analysis timeframe (H1)")
    parser.add_argument("--bias-timeframe", default=cfg.DEFAULT_BIAS_TIMEFRAME,
                        choices=cfg.BIAS_TIMEFRAMES, help="Higher timeframe used for directional bias")
    parser.add_argument("--no-news", action="store_true", help="Use neutral fundamental/sentiment scores (offline)")
    parser.add_argument("--quiet", action="store_true", help="Suppress heartbeat and daily-summary Telegram messages")
    parser.add_argument("--force-promote", action="store_true", help="Explicitly override the OOS promotion gate in --mode train")
    parser.add_argument("--all", action="store_true", help="Process every configured pair (init_history/train)")
    parser.add_argument(
        "--style",
        default="auto",
        choices=("auto", "scalp", "day", "swing"),
        help="Legacy/backtest hint; signal, scan and dashboard always auto-select the style",
    )
    return parser


def main() -> None:
    """Dispatch the selected CLI mode."""
    args = build_parser().parse_args()
    handlers = {
        "init_history": run_init_history,
        "train": run_train,
        "backtest": run_backtest,
        "signal": run_signal,
        "scan": run_scan,
        "live_demo": run_live_demo,
        "journal_sync": run_journal_sync,
        "signal_review": run_signal_review,
        "retrain": run_retrain,
        "monitor": run_monitor,
    }
    handlers[args.mode](args)


if __name__ == "__main__":
    main()
