"""Technical indicators and Smart Money Concepts (SMC) feature engineering.

All features are computed from closed candles only and use shifted/prior
values where necessary so that no future information leaks into training.
"""

from __future__ import annotations

from typing import Any, Callable

import numpy as np
import pandas as pd

import config as cfg

FEATURE_COLUMNS: tuple[str, ...] = (
    "ema_20",
    "ema_50",
    "ema_100",
    "ema_200",
    "ema_20_slope",
    "ema_50_slope",
    "ema_200_slope",
    "rsi_14",
    "macd",
    "macd_signal",
    "macd_hist",
    "stoch_k",
    "cci_14",
    "adx_14",
    "atr_14",
    "atr_zscore",
    "bb_width",
    "sweep_bull",
    "sweep_bear",
    "bull_fvg_distance",
    "bear_fvg_distance",
    "displacement_bull",
    "displacement_bear",
    "order_block_bull",
    "order_block_bear",
    "killzone_london",
    "killzone_ny",
    "killzone_overlap",
)


def _try_ta(primary: Callable[[], pd.Series], fallback: Callable[[], pd.Series]) -> pd.Series:
    """Use the ``ta`` library when available, otherwise a pandas fallback."""
    try:
        result = primary()
        if result is not None and len(result) > 0:
            return result
    except Exception:  # pragma: no cover - depends on optional library version
        pass
    return fallback()


def add_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """Append classic trend, momentum, and volatility indicators."""
    frame = df.copy()
    close, high, low = frame["close"], frame["high"], frame["low"]

    try:  # prefer the ta library as specified, fall back to pandas
        from ta.momentum import CCIIndicator, RSIIndicator, StochasticOscillator
        from ta.trend import ADXIndicator, EMAIndicator, MACD
        from ta.volatility import AverageTrueRange, BollingerBands
    except ImportError:  # pragma: no cover - only when deps missing
        CCIIndicator = RSIIndicator = StochasticOscillator = None  # type: ignore[assignment]
        ADXIndicator = EMAIndicator = MACD = None  # type: ignore[assignment]
        AverageTrueRange = BollingerBands = None  # type: ignore[assignment]

    for window in (20, 50, 100, 200):
        column = f"ema_{window}"
        if EMAIndicator is not None:
            frame[column] = _try_ta(
                lambda w=window: EMAIndicator(close=close, window=w).ema_indicator(),
                lambda w=window: close.ewm(span=w, adjust=False).mean(),
            )
        else:
            frame[column] = close.ewm(span=window, adjust=False).mean()

    if RSIIndicator is not None:
        frame["rsi_14"] = _try_ta(
            lambda: RSIIndicator(close=close, window=14).rsi(),
            lambda: _fallback_rsi(close, 14),
        )
    else:
        frame["rsi_14"] = _fallback_rsi(close, 14)

    if MACD is not None:
        macd = MACD(close=close)
        frame["macd"] = _try_ta(macd.macd, lambda: close.ewm(span=12, adjust=False).mean() - close.ewm(span=26, adjust=False).mean())
        frame["macd_signal"] = _try_ta(macd.macd_signal, lambda: frame["macd"].ewm(span=9, adjust=False).mean())
    else:
        frame["macd"] = close.ewm(span=12, adjust=False).mean() - close.ewm(span=26, adjust=False).mean()
        frame["macd_signal"] = frame["macd"].ewm(span=9, adjust=False).mean()
    frame["macd_hist"] = frame["macd"] - frame["macd_signal"]

    if StochasticOscillator is not None:
        frame["stoch_k"] = _try_ta(
            lambda: StochasticOscillator(high=high, low=low, close=close, window=14, smooth_window=3).stoch(),
            lambda: _fallback_stoch(high, low, close),
        )
    else:
        frame["stoch_k"] = _fallback_stoch(high, low, close)

    if CCIIndicator is not None:
        frame["cci_14"] = _try_ta(
            lambda: CCIIndicator(high=high, low=low, close=close, window=14).cci(),
            lambda: _fallback_cci(high, low, close),
        )
    else:
        frame["cci_14"] = _fallback_cci(high, low, close)

    if ADXIndicator is not None:
        frame["adx_14"] = _try_ta(
            lambda: ADXIndicator(high=high, low=low, close=close, window=14).adx(),
            lambda: _fallback_adx(high, low, close),
        )
    else:
        frame["adx_14"] = _fallback_adx(high, low, close)

    if AverageTrueRange is not None:
        frame["atr_14"] = _try_ta(
            lambda: AverageTrueRange(high=high, low=low, close=close, window=14).average_true_range(),
            lambda: _fallback_atr(high, low, close),
        )
    else:
        frame["atr_14"] = _fallback_atr(high, low, close)

    if BollingerBands is not None:
        frame["bb_width"] = _try_ta(
            lambda: (
                BollingerBands(close=close, window=20, window_dev=2).bollinger_hband()
                - BollingerBands(close=close, window=20, window_dev=2).bollinger_lband()
            )
            / close,
            lambda: (close.rolling(20).std() * 4.0) / close,
        )
    else:
        frame["bb_width"] = (close.rolling(20).std() * 4.0) / close

    atr = frame["atr_14"].replace(0.0, np.nan)
    frame["atr_zscore"] = (atr - atr.rolling(100, min_periods=20).mean()) / atr.rolling(100, min_periods=20).std()
    for window in (20, 50, 200):
        frame[f"ema_{window}_slope"] = (
            frame[f"ema_{window}"] - frame[f"ema_{window}"].shift(5)
        ) / atr
    return frame


def _fallback_rsi(close: pd.Series, window: int) -> pd.Series:
    delta = close.diff()
    gain = delta.clip(lower=0).ewm(alpha=1 / window, adjust=False).mean()
    loss = (-delta.clip(upper=0)).ewm(alpha=1 / window, adjust=False).mean()
    return 100.0 - 100.0 / (1.0 + gain / loss.replace(0.0, np.nan))


def _fallback_atr(high: pd.Series, low: pd.Series, close: pd.Series) -> pd.Series:
    previous = close.shift(1)
    true_range = pd.concat(
        [high - low, (high - previous).abs(), (low - previous).abs()], axis=1
    ).max(axis=1)
    return true_range.rolling(14, min_periods=1).mean()


def _fallback_stoch(high: pd.Series, low: pd.Series, close: pd.Series) -> pd.Series:
    lowest = low.rolling(14, min_periods=1).min()
    highest = high.rolling(14, min_periods=1).max()
    return ((close - lowest) / (highest - lowest).replace(0.0, np.nan) * 100.0).rolling(3).mean()


def _fallback_cci(high: pd.Series, low: pd.Series, close: pd.Series) -> pd.Series:
    typical = (high + low + close) / 3.0
    mean = typical.rolling(14, min_periods=1).mean()
    deviation = (typical - mean).abs().rolling(14, min_periods=1).mean()
    return (typical - mean) / (0.015 * deviation.replace(0.0, np.nan))


def _fallback_adx(high: pd.Series, low: pd.Series, close: pd.Series) -> pd.Series:
    up = high.diff()
    down = -low.diff()
    plus = up.where((up > down) & (up > 0), 0.0)
    minus = down.where((down > up) & (down > 0), 0.0)
    atr = _fallback_atr(high, low, close).replace(0.0, np.nan)
    plus_di = 100.0 * plus.rolling(14, min_periods=1).mean() / atr
    minus_di = 100.0 * minus.rolling(14, min_periods=1).mean() / atr
    dx = ((plus_di - minus_di).abs() / (plus_di + minus_di).replace(0.0, np.nan)) * 100.0
    return dx.rolling(14, min_periods=1).mean()


def add_smc_features(df: pd.DataFrame) -> pd.DataFrame:
    """Detect liquidity sweeps, fair value gaps, displacement, and killzones."""
    frame = df.copy()
    atr = frame["atr_14"].replace(0.0, np.nan)

    prior_high = frame["high"].rolling(20, min_periods=10).max().shift(1)
    prior_low = frame["low"].rolling(20, min_periods=10).min().shift(1)
    frame["sweep_bull"] = (
        (frame["high"] > prior_high) & (frame["close"] < prior_high)
    ).astype(float)
    frame["sweep_bear"] = (
        (frame["low"] < prior_low) & (frame["close"] > prior_low)
    ).astype(float)

    bull_fvg = frame["low"] > frame["high"].shift(2)
    bear_fvg = frame["high"] < frame["low"].shift(2)
    bull_level = frame["low"].where(bull_fvg).ffill().shift(1)
    bear_level = frame["high"].where(bear_fvg).ffill().shift(1)
    frame["bull_fvg_distance"] = ((frame["close"] - bull_level) / atr).fillna(0.0)
    frame["bear_fvg_distance"] = ((bear_level - frame["close"]) / atr).fillna(0.0)

    body = (frame["close"] - frame["open"]).abs()
    displacement = body > 2.0 * atr
    frame["displacement_bull"] = (displacement & (frame["close"] > frame["open"])).astype(float)
    frame["displacement_bear"] = (displacement & (frame["close"] < frame["open"])).astype(float)

    recent_bear_sweep = frame["sweep_bear"].rolling(3, min_periods=1).max().shift(1).fillna(0)
    recent_bull_sweep = frame["sweep_bull"].rolling(3, min_periods=1).max().shift(1).fillna(0)
    frame["order_block_bull"] = ((frame["displacement_bull"] == 1) & (recent_bear_sweep == 1)).astype(float)
    frame["order_block_bear"] = ((frame["displacement_bear"] == 1) & (recent_bull_sweep == 1)).astype(float)

    hour = frame["timestamp_utc"].dt.hour
    frame["killzone_london"] = hour.between(7, 10).astype(float)
    frame["killzone_ny"] = hour.between(12, 15).astype(float)
    frame["killzone_overlap"] = hour.between(12, 16).astype(float)
    return frame


def build_features(df: pd.DataFrame) -> pd.DataFrame:
    """Return a feature frame containing exactly :data:`FEATURE_COLUMNS`."""
    featured = add_smc_features(add_indicators(df))
    features = featured.loc[:, list(FEATURE_COLUMNS)].replace([np.inf, -np.inf], np.nan).fillna(0.0)
    return features


def compute_technical_score(df: pd.DataFrame) -> float:
    """Compute the normalised 0-100 technical/SMC score for the latest bar."""
    if len(df) < 50:
        return 50.0
    featured = add_smc_features(add_indicators(df))
    row = featured.iloc[-1]
    score = 50.0

    trend = 0.0
    if row["ema_50"] > row["ema_200"]:
        trend += 1.0
    if row["close"] > row["ema_200"]:
        trend += 1.0
    score += 7.5 * trend

    score += 10.0 * (float(row["rsi_14"]) - 50.0) / 50.0
    score += 6.0 * np.sign(float(row["macd_hist"]))
    score += 5.0 * np.sign(float(row["ema_20_slope"]))

    if float(row["adx_14"]) > 25.0:
        score += 5.0 * np.sign(float(row["ema_50_slope"]))

    score += 8.0 * (float(row["sweep_bull"]) - float(row["sweep_bear"]))
    score += 6.0 * (float(row["order_block_bull"]) - float(row["order_block_bear"]))
    score += 4.0 * (float(row["displacement_bull"]) - float(row["displacement_bear"]))
    score += 3.0 * np.sign(float(row["bull_fvg_distance"]))
    score -= 3.0 * np.sign(float(row["bear_fvg_distance"]))

    return float(np.clip(score, 0.0, 100.0))


def latest_adx(df: pd.DataFrame) -> float:
    """Return the latest ADX value (0.0 when unavailable)."""
    if len(df) < 20:
        return 0.0
    featured = add_indicators(df)
    return float(featured["adx_14"].iloc[-1] or 0.0)


def signal_reason(df: pd.DataFrame) -> str:
    """Human-readable SMC trigger reason for Telegram alerts."""
    if len(df) < 50:
        return "insufficient history"
    featured = add_smc_features(add_indicators(df))
    row = featured.iloc[-1]
    reasons: list[str] = []
    if row["sweep_bull"]:
        reasons.append("bullish liquidity sweep")
    if row["sweep_bear"]:
        reasons.append("bearish liquidity sweep")
    if row["order_block_bull"]:
        reasons.append("bullish order block")
    if row["order_block_bear"]:
        reasons.append("bearish order block")
    if row["displacement_bull"]:
        reasons.append("upward displacement")
    if row["displacement_bear"]:
        reasons.append("downward displacement")
    if float(row["bull_fvg_distance"]) > 0:
        reasons.append("above bullish FVG")
    if float(row["bear_fvg_distance"]) > 0:
        reasons.append("below bearish FVG")
    return ", ".join(reasons) if reasons else "no SMC confluence"
