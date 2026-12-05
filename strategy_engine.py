"""Adaptive trading-style selector with ICT / Wyckoff accumulation logic.

The engine classifies the market phase (accumulation, markup, distribution,
markdown, range), scores Smart Money / ICT confluences, and chooses whether the
current setup is best traded as a scalp, an intraday day trade, or a swing.

All features are computed from closed candles only and avoid look-ahead by
using shifted prior swing levels.
"""

from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

import config as cfg
import technical_smc_engine as smc

ICT_FEATURE_COLUMNS: tuple[str, ...] = (
    "bos_bull",
    "bos_bear",
    "choch_bull",
    "choch_bear",
    "equal_highs",
    "equal_lows",
    "premium_discount",
    "in_discount",
    "in_premium",
    "in_ote_bull",
    "in_ote_bear",
    "wyckoff_spring",
    "sos_bull",
    "lps_bull",
    "bull_divergence",
    "bear_divergence",
    "peak_distance_atr",
    "trough_distance_atr",
    "near_sell_side_peak",
    "near_buy_side_trough",
    "close_location",
    "accumulation_score",
    "distribution_score",
)


def add_ict_features(df: pd.DataFrame) -> pd.DataFrame:
    """Append market structure, ICT, and Wyckoff-style accumulation features."""
    frame = smc.add_smc_features(smc.add_indicators(df))
    high, low, close, open_ = frame["high"], frame["low"], frame["close"], frame["open"]
    atr = frame["atr_14"].replace(0.0, np.nan)

    prior_high = high.rolling(10, min_periods=5).max().shift(1)
    prior_low = low.rolling(10, min_periods=5).min().shift(1)
    frame["bos_bull"] = (close > prior_high).astype(float)
    frame["bos_bear"] = (close < prior_low).astype(float)
    frame["choch_bull"] = (
        (frame["bos_bull"] == 1) & (frame["bos_bear"].rolling(5, min_periods=1).max().shift(1) == 1)
    ).astype(float)
    frame["choch_bear"] = (
        (frame["bos_bear"] == 1) & (frame["bos_bull"].rolling(5, min_periods=1).max().shift(1) == 1)
    ).astype(float)

    frame["equal_highs"] = ((high - prior_high).abs() <= 0.12 * atr).astype(float)
    frame["equal_lows"] = ((low - prior_low).abs() <= 0.12 * atr).astype(float)

    range_high = high.rolling(50, min_periods=20).max()
    range_low = low.rolling(50, min_periods=20).min()
    span = (range_high - range_low).replace(0.0, np.nan)
    position = ((close - range_low) / span).fillna(0.5)
    frame["premium_discount"] = position
    frame["in_discount"] = (position < 0.45).astype(float)
    frame["in_premium"] = (position > 0.55).astype(float)
    frame["in_ote_bull"] = close.between(range_high - 0.786 * span, range_high - 0.618 * span).astype(float)
    frame["in_ote_bear"] = close.between(range_low + 0.618 * span, range_low + 0.786 * span).astype(float)

    frame["wyckoff_spring"] = (
        (low < prior_low) & (close > prior_low) & (close > open_)
    ).astype(float)
    recent_spring = frame["wyckoff_spring"].rolling(5, min_periods=1).max().shift(1).fillna(0)
    frame["sos_bull"] = ((frame["displacement_bull"] == 1) & (recent_spring == 1)).astype(float)
    frame["lps_bull"] = (
        (close > prior_high)
        & (close < prior_high + 0.5 * atr)
        & (frame["bos_bull"].rolling(5, min_periods=1).max().shift(1).fillna(0) == 1)
    ).astype(float)

    rsi = frame["rsi_14"]
    price_lower_low = low < low.rolling(20, min_periods=10).min().shift(1)
    rsi_lower_low = rsi < rsi.rolling(20, min_periods=10).min().shift(1)
    frame["bull_divergence"] = (price_lower_low & ~rsi_lower_low).astype(float)
    price_higher_high = high > high.rolling(20, min_periods=10).max().shift(1)
    rsi_higher_high = rsi > rsi.rolling(20, min_periods=10).max().shift(1)
    frame["bear_divergence"] = (price_higher_high & ~rsi_higher_high).astype(float)

    frame["close_location"] = ((close - low) / (high - low).replace(0.0, np.nan)).fillna(0.5)

    prior_peak = high.shift(1).rolling(20, min_periods=10).max()
    prior_trough = low.shift(1).rolling(20, min_periods=10).min()
    frame["peak_distance_atr"] = ((prior_peak - close) / atr).fillna(0.0)
    frame["trough_distance_atr"] = ((close - prior_trough) / atr).fillna(0.0)
    frame["near_sell_side_peak"] = (frame["peak_distance_atr"].abs() <= 0.25).astype(float)
    frame["near_buy_side_trough"] = (frame["trough_distance_atr"].abs() <= 0.25).astype(float)

    compression = (1.0 - frame["bb_width"].rolling(100, min_periods=20).rank(pct=True)).fillna(0.5)
    accumulation = (
        0.25 * compression
        + 0.20 * frame["in_discount"]
        + 0.20 * frame["wyckoff_spring"]
        + 0.15 * frame["sos_bull"]
        + 0.10 * frame["lps_bull"]
        + 0.10 * frame["bull_divergence"]
    )
    distribution = (
        0.25 * compression
        + 0.20 * frame["in_premium"]
        + 0.20 * frame["sweep_bear"]
        + 0.15 * frame["displacement_bear"]
        + 0.10 * frame["bear_divergence"]
    )
    frame["accumulation_score"] = (accumulation * 100.0).clip(0.0, 100.0)
    frame["distribution_score"] = (distribution * 100.0).clip(0.0, 100.0)
    return frame


def detect_price_pattern(df: pd.DataFrame, lookback: int = 24) -> tuple[str, str, dict[str, float]]:
    """Identify closed-candle chart shapes used as discretionary bias guides.

    Returns ``(label, direction, raw_values)``. Direction is one of BULLISH,
    BEARISH or NEUTRAL. A shape is only directional when the last candle closes
    in agreement with it; ambiguous or unfinished shapes stay NEUTRAL.
    """
    if len(df) < 12:
        return "none", "NEUTRAL", {}
    frame = add_ict_features(df).tail(max(12, lookback))
    high = frame["high"].to_numpy(dtype=float)
    low = frame["low"].to_numpy(dtype=float)
    close = frame["close"].to_numpy(dtype=float)
    open_ = frame["open"].to_numpy(dtype=float)
    atr = float(frame["atr_14"].iloc[-1]) or 1.0
    raw: dict[str, float] = {"atr": atr}

    troughs: list[int] = []
    peaks: list[int] = []
    for index in range(2, len(frame) - 2):
        if low[index] <= low[index - 2:index + 3].min():
            troughs.append(index)
        if high[index] >= high[index - 2:index + 3].max():
            peaks.append(index)

    if len(troughs) >= 2:
        first, second = troughs[-2:]
        neckline = float(high[first:second + 1].max())
        raw["w_trough_delta_atr"] = abs(float(low[first] - low[second])) / atr
        if raw["w_trough_delta_atr"] <= 0.35 and close[-1] > neckline + 0.1 * atr:
            return "W bottom breakout", "BULLISH", raw
    if len(peaks) >= 2:
        first, second = peaks[-2:]
        neckline = float(low[first:second + 1].min())
        raw["m_peak_delta_atr"] = abs(float(high[first] - high[second])) / atr
        if raw["m_peak_delta_atr"] <= 0.35 and close[-1] < neckline - 0.1 * atr:
            return "M top breakdown", "BEARISH", raw

    window = min(7, len(frame))
    tail_low, tail_high = low[-window:], high[-window:]
    pivot = int(np.argmin(tail_low))
    raw["v_pivot_offset"] = float(pivot)
    if 1 < pivot < window - 2:
        if close[-1] > tail_high[0] + 0.2 * atr and close[-1] > open_[-1]:
            return "V reversal", "BULLISH", raw
        if close[-1] < tail_low[0] - 0.2 * atr and close[-1] < open_[-1]:
            return "Inverted V reversal", "BEARISH", raw

    count = min(20, len(frame))
    x = np.arange(count, dtype=float)
    high_slope = float(np.polyfit(x, high[-count:], 1)[0])
    low_slope = float(np.polyfit(x, low[-count:], 1)[0])
    spread_first = float(high[-count] - low[-count])
    spread_last = float(high[-1] - low[-1])
    raw.update({
        "high_slope_atr_per_bar": high_slope / atr,
        "low_slope_atr_per_bar": low_slope / atr,
        "wedge_contraction": spread_first / spread_last if spread_last > 0 else 0.0,
    })
    if spread_last < spread_first * 0.8:
        if low_slope > 0 and high_slope <= low_slope * 1.2:
            direction = "BULLISH" if close[-1] >= high[-1] - 0.2 * atr else "NEUTRAL"
            return "Ascending wedge", direction, raw
        if high_slope < 0 and low_slope >= high_slope * 1.2:
            direction = "BEARISH" if close[-1] <= low[-1] + 0.2 * atr else "NEUTRAL"
            return "Descending wedge", direction, raw
    return "No confirmed shape", "NEUTRAL", raw


def detect_market_phase(df: pd.DataFrame) -> str:
    """Classify the latest market phase from structure and volatility."""
    if len(df) < 60:
        return "range"
    frame = add_ict_features(df)
    row = frame.iloc[-1]
    if float(row["accumulation_score"]) >= 60 and float(row["bos_bull"]) == 1:
        return "accumulation"
    if float(row["distribution_score"]) >= 60 and float(row["bos_bear"]) == 1:
        return "distribution"
    if float(row["ema_50"]) > float(row["ema_200"]) and float(row["adx_14"]) > 25:
        return "markup"
    if float(row["ema_50"]) < float(row["ema_200"]) and float(row["adx_14"]) > 25:
        return "markdown"
    return "range"


def style_thresholds(style: str) -> dict[str, Any]:
    """Return risk/confluence settings for a trading style."""
    if style not in cfg.TRADING_STYLES:
        raise ValueError(f"Unknown trading style: {style!r}")
    return dict(cfg.TRADING_STYLES[style])


def select_style(df: pd.DataFrame, timeframe: str, forced: str = "auto") -> str:
    """Choose scalp/day/swing from volatility, session, ADX, and market phase."""
    if forced in cfg.TRADING_STYLES:
        return forced
    if len(df) < 60:
        return "day"
    frame = add_ict_features(df)
    row = frame.iloc[-1]
    adx = float(row["adx_14"])
    atr_z = float(row["atr_zscore"] or 0.0)
    phase = detect_market_phase(df)
    in_killzone = bool(row["killzone_london"] or row["killzone_ny"])

    if timeframe in cfg.ENTRY_TIMEFRAMES[:2] and (atr_z > 0.4 or in_killzone) and adx >= float(
        cfg.TRADING_STYLES["scalp"]["min_adx"]
    ):
        return "scalp"
    if timeframe in {"H1", "H4"} and phase in {"accumulation", "markup", "distribution", "markdown"} and adx >= float(
        cfg.TRADING_STYLES["swing"]["min_adx"]
    ):
        return "swing"
    return "day"


def strategy_score(df: pd.DataFrame, style: str) -> float:
    """Score the latest setup (0-100) with style-specific ICT/SMC bonuses."""
    if len(df) < 50 or style not in cfg.TRADING_STYLES:
        return 50.0
    frame = add_ict_features(df)
    row = frame.iloc[-1]
    base = smc.compute_technical_score(df)
    direction = 1.0 if base >= 50.0 else -1.0
    adjustment = 0.0

    if style == "scalp":
        adjustment += 5.0 * (float(row["killzone_london"]) + float(row["killzone_ny"]))
        adjustment += 4.0 * direction * (float(row["sweep_bull"]) - float(row["sweep_bear"]))
        adjustment += 3.0 * direction * (float(row["bull_divergence"]) - float(row["bear_divergence"]))
        adjustment += 3.0 * (float(row["close_location"]) - 0.5) * 2.0 * direction
        adjustment += 2.0 * (
            float(row["near_buy_side_trough"]) if direction > 0 else float(row["near_sell_side_peak"])
        )
    elif style == "day":
        adjustment += 5.0 * direction * (float(row["bos_bull"]) - float(row["bos_bear"]))
        adjustment += 4.0 * (float(row["in_discount"]) if direction > 0 else float(row["in_premium"]))
        adjustment += 3.0 * (float(row["order_block_bull"]) + float(row["bull_fvg_distance"] > 0))
        adjustment -= 3.0 * (float(row["order_block_bear"]) + float(row["bear_fvg_distance"] > 0))
        adjustment += 2.0 * (
            float(row["near_buy_side_trough"]) if direction > 0 else float(row["near_sell_side_peak"])
        )
    else:  # swing
        quality = float(row["accumulation_score"] if direction > 0 else row["distribution_score"])
        adjustment += 8.0 * (quality / 100.0)
        adjustment += 5.0 * (float(row["in_ote_bull"]) if direction > 0 else float(row["in_ote_bear"]))
        adjustment += 4.0 * (float(row["bull_divergence"]) if direction > 0 else float(row["bear_divergence"]))
        adjustment += 5.0 * (float(row["sos_bull"]) if direction > 0 else float(row["displacement_bear"]))

    return float(np.clip(base + adjustment, 0.0, 100.0))


def vectorized_strategy_scores(frame: pd.DataFrame, style: str) -> pd.Series:
    """Vectorised style-adjusted scores for every row (no look-ahead)."""
    base = pd.Series(50.0, index=frame.index, dtype=float)
    trend = (frame["ema_50"] > frame["ema_200"]).astype(float) + (
        frame["close"] > frame["ema_200"]
    ).astype(float)
    base += 7.5 * trend
    base += 10.0 * (frame["rsi_14"] - 50.0) / 50.0
    base += 6.0 * np.sign(frame["macd_hist"])
    base += 5.0 * np.sign(frame["ema_20_slope"])
    base += 8.0 * (frame["sweep_bull"] - frame["sweep_bear"])
    base += 6.0 * (frame["order_block_bull"] - frame["order_block_bear"])
    base += 4.0 * (frame["displacement_bull"] - frame["displacement_bear"])
    direction = np.where(base >= 50.0, 1.0, -1.0)

    adjustment = pd.Series(0.0, index=frame.index, dtype=float)
    if style == "scalp":
        adjustment += 5.0 * (frame["killzone_london"] + frame["killzone_ny"])
        adjustment += 4.0 * direction * (frame["sweep_bull"] - frame["sweep_bear"])
        adjustment += 3.0 * direction * (frame["bull_divergence"] - frame["bear_divergence"])
        adjustment += 3.0 * (frame["close_location"] - 0.5) * 2.0 * direction
    elif style == "day":
        adjustment += 5.0 * direction * (frame["bos_bull"] - frame["bos_bear"])
        adjustment += 4.0 * np.where(direction > 0, frame["in_discount"], frame["in_premium"])
        adjustment += 3.0 * (frame["order_block_bull"] + (frame["bull_fvg_distance"] > 0).astype(float))
        adjustment -= 3.0 * (frame["order_block_bear"] + (frame["bear_fvg_distance"] > 0).astype(float))
    else:  # swing
        quality = pd.Series(
            np.where(direction > 0, frame["accumulation_score"], frame["distribution_score"]),
            index=frame.index,
        )
        adjustment += 8.0 * (quality / 100.0)
        adjustment += 5.0 * np.where(direction > 0, frame["in_ote_bull"], frame["in_ote_bear"])
        adjustment += 4.0 * np.where(direction > 0, frame["bull_divergence"], frame["bear_divergence"])
        adjustment += 5.0 * np.where(direction > 0, frame["sos_bull"], frame["displacement_bear"])
        adjustment += 2.0 * np.where(direction > 0, frame["near_buy_side_trough"], frame["near_sell_side_peak"])
    return (base + adjustment).clip(0.0, 100.0)


def style_report(df: pd.DataFrame, timeframe: str, style: str = "auto") -> dict[str, Any]:
    """Return a complete style/phase/score report for logs and alerts."""
    chosen = select_style(df, timeframe, style)
    thresholds = style_thresholds(chosen)
    frame = add_ict_features(df)
    row = frame.iloc[-1] if not frame.empty else None
    adx = float(row["adx_14"]) if row is not None else 0.0
    atr_z = float(row["atr_zscore"] or 0.0) if row is not None else 0.0
    in_killzone = bool(row is not None and (float(row["killzone_london"]) or float(row["killzone_ny"])))
    phase = detect_market_phase(df)
    if chosen == "scalp":
        selection_reason = (
            f"Short-term volatility {atr_z:+.2f} ATR-z, {'active session' if in_killzone else 'quiet session'}, "
            f"ADX {adx:.0f} favours a fast scalp"
        )
    elif chosen == "swing":
        selection_reason = (
            f"{phase} structure with ADX {adx:.0f} favours holding through higher-timeframe targets"
        )
    else:
        selection_reason = (
            f"{phase} phase with ADX {adx:.0f} and {atr_z:+.2f} ATR-z favours an intraday day trade"
        )
    reasons = [
        f"Style {chosen} (agent-selected)",
        selection_reason,
        f"Phase {phase}",
        f"ADX {adx:.1f}",
    ]
    if row is not None:
        if float(row["accumulation_score"]) > 55:
            reasons.append(f"accumulation {float(row['accumulation_score']):.0f}")
        if float(row["distribution_score"]) > 55:
            reasons.append(f"distribution {float(row['distribution_score']):.0f}")
        if float(row["wyckoff_spring"]) == 1:
            reasons.append("Wyckoff spring")
        if float(row["sos_bull"]) == 1:
            reasons.append("sign of strength")
        if float(row["lps_bull"]) == 1:
            reasons.append("last point of supply")
        if float(row["bull_divergence"]) == 1:
            reasons.append("bullish peak divergence")
        if float(row["bear_divergence"]) == 1:
            reasons.append("bearish peak divergence")
        if float(row["near_sell_side_peak"]) == 1:
            reasons.append(f"near sell-side peak ({float(row['peak_distance_atr']):.2f} ATR)")
        if float(row["near_buy_side_trough"]) == 1:
            reasons.append(f"near buy-side trough ({float(row['trough_distance_atr']):.2f} ATR)")
        if float(row["in_ote_bull"]) == 1 or float(row["in_ote_bear"]) == 1:
            reasons.append("optimal trade entry zone")
        if float(row["choch_bull"]) == 1 or float(row["choch_bear"]) == 1:
            reasons.append("change of character")
    return {
        "style": chosen,
        "selection": "agent",
        "selection_reason": selection_reason,
        "phase": phase,
        "score": strategy_score(df, chosen),
        "adx": float(row["adx_14"]) if row is not None else 0.0,
        "sl_atr": float(thresholds["sl_atr"]),
        "tp_atr": float(thresholds["tp_atr"]),
        "min_score": float(thresholds["min_score"]),
        "max_hold_bars": int(thresholds["max_hold_bars"]),
        "reasons": reasons,
    }
