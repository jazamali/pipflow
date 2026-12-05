"""Market-bias, liquidity-map and point-of-interest (POI) analysis.

This module answers the questions a discretionary ICT / Smart Money trader asks
before entering:

* What is the higher-timeframe-style bias (bullish / bearish / neutral)?
* Has price already taken previous liquidity, or is it targeting it next?
* Is the trend making higher highs/higher lows, or lower highs/lower lows?
* Is price obeying, retesting, or breaking a trend line?
* Where are the nearest POIs: FVG, order block, support, resistance, trend line?
* If bias and liquidity agree, where are the entry, stop, and target?

All values are derived from **closed candles only** and avoid look-ahead through
shifted levels. The output is a serialisable :class:`BiasReport` used by the CLI
and the dashboard API.
"""

from __future__ import annotations

import time
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any, Mapping

import numpy as np
import pandas as pd
import requests

import config as cfg
import risk_manager as risk
import strategy_engine as strategy

BULLISH = "BULLISH"
BEARISH = "BEARISH"
NEUTRAL = "NEUTRAL"

_REFERENCE_CACHE: dict[str, tuple[float, str]] = {}
_REFERENCE_SERIES_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_REFERENCE_CACHE_SECONDS = 120.0


@dataclass(frozen=True)
class Poi:
    """A tradable point of interest with its distance from the last close."""

    kind: str
    price: float
    distance_atr: float
    strength: float
    timeframe: str = ""
    role: str = "entry"
    guideline: str = ""
    zone_low: float = 0.0
    zone_high: float = 0.0


@dataclass(frozen=True)
class BiasEvidence:
    """One observable factor used to justify (or reject) a higher-timeframe bias."""

    label: str
    present: bool
    direction: str
    detail: str
    raw: dict[str, Any]


@dataclass(frozen=True)
class BiasReport:
    """Complete bias / liquidity / POI / entry analysis for the latest bar."""

    bias: str
    confidence: float
    score: float
    trend: str
    trendline: str
    liquidity_state: str
    phase: str
    reference_bias: str
    pois: tuple[Poi, ...]
    support: float
    resistance: float
    entry: float | None
    stop_loss: float | None
    take_profit: float | None
    reasons: tuple[str, ...]
    raw_bias: str = NEUTRAL
    quality_bias: str = NEUTRAL
    quality_factors: int = 0
    evidence: tuple[BiasEvidence, ...] = ()
    poi_guideline: str = ""
    body_close: str = "unknown"
    pattern: str = "none"
    timeframe: str = ""
    style: str = "day"
    sl_points: float = 0.0
    sl_eu_pips: float = 0.0
    sl_pips: float = 0.0
    risk_reward: float = 0.0


def _rolling_trendline(series: pd.Series, window: int = 30) -> pd.Series:
    """End-point of a rolling least-squares trend line (no future data).

    Vectorised rolling sums avoid a per-window polyfit, which keeps the 24/7
    scanner fast enough for dashboard polling.
    """
    values = series.to_numpy(dtype=float)
    x = np.arange(window, dtype=float)
    mean_x = float(x.mean())
    denominator = float(((x - mean_x) ** 2).sum())
    if len(values) < window or denominator == 0.0:
        return pd.Series(np.nan, index=series.index, dtype=float)

    sum_y = np.convolve(values, np.ones(window), mode="valid")
    sum_xy = np.convolve(values, x[::-1], mode="valid")
    slope = (sum_xy - mean_x * sum_y) / denominator
    endpoint = sum_y / window + slope * ((window - 1) - mean_x)
    result = pd.Series(np.nan, index=series.index, dtype=float)
    result.iloc[window - 1:] = endpoint
    return result


def add_bias_features(df: pd.DataFrame) -> pd.DataFrame:
    """Append bias, liquidity-map, trend-line and POI-distance columns."""
    frame = strategy.add_ict_features(df)
    close, high, low, open_ = frame["close"], frame["high"], frame["low"], frame["open"]
    atr = frame["atr_14"].replace(0.0, np.nan)

    structure = np.where(frame["ema_50"] > frame["ema_200"], 1.0, -1.0) + np.where(
        close > frame["ema_200"], 1.0, -1.0
    )
    raw = (
        50.0
        + 9.0 * structure
        + 7.0 * np.tanh((frame["rsi_14"] - 50.0) / 15.0)
        + 5.0 * np.sign(frame["macd_hist"])
        + 7.0 * (frame["sweep_bull"] - frame["sweep_bear"])
        + 5.0 * (frame["order_block_bull"] - frame["order_block_bear"])
        + 4.0 * (frame["bos_bull"] - frame["bos_bear"])
    )
    frame["bias_score"] = pd.Series(raw, index=frame.index).clip(0.0, 100.0).fillna(50.0)
    frame["bias_confidence"] = (frame["bias_score"] - 50.0).abs() * 2.0

    prior_highs = high.shift(1).rolling(10, min_periods=5)
    prior_lows = low.shift(1).rolling(10, min_periods=5)
    higher_high = (high > prior_highs.max()).astype(float)
    higher_low = (low > prior_lows.min()).astype(float)
    lower_high = (high < prior_highs.median()).astype(float)
    lower_low = (low < prior_lows.median()).astype(float)
    ups = higher_high.rolling(30, min_periods=10).sum() + higher_low.rolling(30, min_periods=10).sum()
    downs = lower_high.rolling(30, min_periods=10).sum() + lower_low.rolling(30, min_periods=10).sum()
    frame["trend_structure"] = np.where(ups > downs + 2, 1.0, np.where(downs > ups + 2, -1.0, 0.0))

    swing_high = high.shift(1).rolling(20, min_periods=10).max()
    swing_low = low.shift(1).rolling(20, min_periods=10).min()
    frame["support_price"] = swing_low
    frame["resistance_price"] = swing_high
    frame["support_distance_atr"] = ((close - swing_low) / atr).fillna(0.0)
    frame["resistance_distance_atr"] = ((swing_high - close) / atr).fillna(0.0)

    frame["liquidity_taken_buy"] = frame["sweep_bull"].rolling(3, min_periods=1).max().fillna(0.0)
    frame["liquidity_taken_sell"] = frame["sweep_bear"].rolling(3, min_periods=1).max().fillna(0.0)
    frame["liquidity_target_buy"] = (
        (frame["equal_highs"] == 1)
        | ((swing_high - close) / atr).between(0.0, 0.4)
    ).astype(float)
    frame["liquidity_target_sell"] = (
        (frame["equal_lows"] == 1)
        | ((close - swing_low) / atr).between(0.0, 0.4)
    ).astype(float)

    trend_up = _rolling_trendline(low)
    trend_down = _rolling_trendline(high)
    frame["trendline_up"] = trend_up
    frame["trendline_down"] = trend_down
    touch_up = ((low - trend_up).abs() <= 0.2 * atr).fillna(False)
    touch_down = ((trend_down - high).abs() <= 0.2 * atr).fillna(False)
    frame["trendline_up_touch"] = touch_up.astype(float)
    frame["trendline_down_touch"] = touch_down.astype(float)
    frame["trendline_up_obey"] = (touch_up & (close > trend_up) & (close > open_)).astype(float)
    frame["trendline_down_obey"] = (touch_down & (close < trend_down) & (close < open_)).astype(float)
    frame["trendline_up_broken"] = (close < trend_up - 0.3 * atr).fillna(False).astype(float)
    frame["trendline_down_broken"] = (close > trend_down + 0.3 * atr).fillna(False).astype(float)

    # Fair value gaps: keep the full 3-candle imbalance and mark it mitigated
    # once a completed candle closes through the gap's far edge.
    bull_gap = frame["low"] > frame["high"].shift(2)
    bear_gap = frame["high"] < frame["low"].shift(2)
    frame["bull_fvg_start"] = bull_gap.astype(float)
    frame["bear_fvg_start"] = bear_gap.astype(float)
    frame["bull_fvg_low"] = frame["high"].shift(2).where(bull_gap).ffill()
    frame["bull_fvg_high"] = frame["low"].where(bull_gap).ffill()
    frame["bear_fvg_high"] = frame["low"].shift(2).where(bear_gap).ffill()
    frame["bear_fvg_low"] = frame["high"].where(bear_gap).ffill()
    frame["bull_fvg_mitigated"] = (close <= frame["bull_fvg_low"]).fillna(False).astype(float)
    frame["bear_fvg_mitigated"] = (close >= frame["bear_fvg_high"]).fillna(False).astype(float)

    # Validated order block: the last opposite-colour candle BEFORE displacement
    # following the opposite liquidity sweep. The raw displacement flag remains
    # available for scoring; this zone is the one used as a bias entry reference.
    previous_open, previous_close = frame["open"].shift(1), frame["close"].shift(1)
    previous_high, previous_low = frame["high"].shift(1), frame["low"].shift(1)
    bear_sweep_recent = (
        frame["sweep_bear"].rolling(3, min_periods=1).max().shift(1).fillna(0.0) == 1.0
    )
    bull_sweep_recent = (
        frame["sweep_bull"].rolling(3, min_periods=1).max().shift(1).fillna(0.0) == 1.0
    )
    ob_bull = (
        (frame["displacement_bull"] == 1.0) & bear_sweep_recent & (previous_close < previous_open)
    )
    ob_bear = (
        (frame["displacement_bear"] == 1.0) & bull_sweep_recent & (previous_close > previous_open)
    )
    frame["validated_ob_bull"] = ob_bull.astype(float)
    frame["validated_ob_bear"] = ob_bear.astype(float)
    frame["ob_bull_low"] = previous_low.where(ob_bull).ffill()
    frame["ob_bull_high"] = previous_high.where(ob_bull).ffill()
    frame["ob_bear_low"] = previous_low.where(ob_bear).ffill()
    frame["ob_bear_high"] = previous_high.where(ob_bear).ffill()
    frame["ob_bull_price"] = ((previous_low + previous_high) / 2.0).where(ob_bull).ffill()
    frame["ob_bear_price"] = ((previous_low + previous_high) / 2.0).where(ob_bear).ffill()
    return frame


def _bias_from_score(score: float) -> str:
    """Map a 0-100 bias score to a directional label."""
    if score >= 60.0:
        return BULLISH
    if score <= 40.0:
        return BEARISH
    return NEUTRAL


def _role_for_timeframe(timeframe: str) -> str:
    """Map a timeframe label to its bias/map/trigger role."""
    return str(cfg.FVG_OB_CONTEXT_ROLE.get(timeframe, "market"))


def _context_role(label: str, timeframe: str) -> str:
    """Context labels may be role names (bias/market/entry) or timeframes."""
    if label in cfg.FVG_OB_ROLE_PRIORITY:
        return label
    return _role_for_timeframe(timeframe or label)


def _fvg_ob_pois(
    frame: pd.DataFrame, timeframe: str, *, role: str | None = None
) -> tuple[Poi, ...]:
    """Return unmitigated FVG / validated-OB zones from one timeframe frame.

    Gaps or order blocks that price has already mitigated are discarded, as are
    zones farther than the configured ATR limit for their role. Higher-timeframe
    zones keep their role so the entry logic can rank them above lower-timeframe
    triggers.
    """
    if frame is None or frame.empty:
        return ()
    featured = frame if {"bias_score", "atr_14"}.issubset(frame.columns) else add_bias_features(frame)
    if featured.empty:
        return ()
    row = featured.iloc[-1]
    selected_role = role or _role_for_timeframe(timeframe)
    priority = float(cfg.FVG_OB_ROLE_PRIORITY.get(selected_role, 1.0))
    limit = float(cfg.FVG_OB_MAX_DISTANCE_ATR.get(selected_role, 0.75))
    guideline = str(cfg.FVG_OB_GUIDELINES.get(selected_role, ""))
    atr = float(row.get("atr_14", 0.0) or 0.0) or 1.0
    price = float(row.get("close", 0.0) or 0.0)
    found: list[Poi] = []

    def add_zone(
        kind: str,
        level: float,
        distance_atr: float,
        base_strength: float,
        zone_low: float,
        zone_high: float,
    ) -> None:
        if not np.isfinite(level) or level <= 0.0 or distance_atr < -0.05:
            return
        distance = max(0.0, float(distance_atr))
        if distance > limit:
            return
        found.append(
            Poi(
                kind, float(level), round(distance, 4),
                round(base_strength + 10.0 * priority, 2),
                timeframe, selected_role, guideline,
                float(zone_low or 0.0), float(zone_high or 0.0),
            )
        )

    if float(row.get("bull_fvg_mitigated", 0.0) or 0.0) != 1.0:
        gap_low = float(row.get("bull_fvg_low", 0.0) or 0.0)
        gap_high = float(row.get("bull_fvg_high", 0.0) or 0.0)
        if gap_low > 0.0 and gap_high >= gap_low:
            level = (gap_low + gap_high) / 2.0
            add_zone("FVG_BULL", level, (price - level) / atr, 70.0, gap_low, gap_high)

    if float(row.get("bear_fvg_mitigated", 0.0) or 0.0) != 1.0:
        gap_low = float(row.get("bear_fvg_low", 0.0) or 0.0)
        gap_high = float(row.get("bear_fvg_high", 0.0) or 0.0)
        if gap_high > 0.0 and gap_high >= gap_low:
            level = (gap_low + gap_high) / 2.0
            add_zone("FVG_BEAR", level, (level - price) / atr, 70.0, gap_low, gap_high)

    if float(row.get("validated_ob_bull", 0.0) or 0.0) == 1.0:
        zone_low = float(row.get("ob_bull_low", 0.0) or 0.0)
        zone_high = float(row.get("ob_bull_high", 0.0) or 0.0)
        level = float(row.get("ob_bull_price", 0.0) or 0.0)
        add_zone("ORDER_BLOCK_BULL", level, (price - level) / atr, 85.0, zone_low, zone_high)

    if float(row.get("validated_ob_bear", 0.0) or 0.0) == 1.0:
        zone_low = float(row.get("ob_bear_low", 0.0) or 0.0)
        zone_high = float(row.get("ob_bear_high", 0.0) or 0.0)
        level = float(row.get("ob_bear_price", 0.0) or 0.0)
        add_zone("ORDER_BLOCK_BEAR", level, (level - price) / atr, 85.0, zone_low, zone_high)

    return tuple(found)


def _merge_pois(*groups: tuple[Poi, ...]) -> tuple[Poi, ...]:
    """De-duplicate POIs by kind, timeframe and price, then rank by role."""
    merged: dict[tuple[str, str, float], Poi] = {}
    for group in groups:
        for poi in group:
            key = (poi.kind, poi.timeframe, round(poi.price, 6))
            existing = merged.get(key)
            if existing is None or poi.strength > existing.strength:
                merged[key] = poi
    return tuple(
        sorted(
            merged.values(),
            key=lambda poi: (
                -cfg.FVG_OB_ROLE_PRIORITY.get(poi.role, 0.0),
                poi.distance_atr,
            ),
        )
    )


def _reference_adjustment(pair: str, reference_bias: str) -> float:
    """Convert the DXY reference into a pair-specific score adjustment."""
    if reference_bias not in {BULLISH, BEARISH}:
        return 0.0
    direction = 1.0 if reference_bias == BULLISH else -1.0
    impact = float(cfg.DXY_IMPACT.get(pair, 0.0))
    return -direction * abs(impact) * 12.0


def fetch_reference_bias(name: str = "DXY") -> str:
    """Read DXY bias from a user-supplied CSV, Twelve Data, or return neutral.

    A user-fed file at ``data/reference/{name}.csv`` takes priority, then the
    configured Twelve Data symbol is queried when an API key is available.
    Offline mode never makes a network call.
    """
    if cfg.offline_mode():
        return NEUTRAL
    now = time.monotonic()
    cached = _REFERENCE_CACHE.get(name)
    if cached is not None and now - cached[0] < _REFERENCE_CACHE_SECONDS:
        return cached[1]

    result = NEUTRAL
    path: Path = cfg.DATA_DIR / "reference" / f"{name}.csv"
    if path.exists():
        try:
            frame = pd.read_csv(path)
            frame.columns = [str(column).lower() for column in frame.columns]
            close = pd.to_numeric(frame.get("close"), errors="coerce").dropna()
            if len(close) >= 50:
                sma20, sma50 = close.rolling(20).mean().iloc[-1], close.rolling(50).mean().iloc[-1]
                last = float(close.iloc[-1])
                result = BULLISH if last > sma50 and sma20 > sma50 else BEARISH if last < sma50 and sma20 < sma50 else NEUTRAL
                _REFERENCE_CACHE[name] = (now, result)
                return result
        except Exception:  # pragma: no cover - user file may be malformed
            pass

    key = cfg.get_secret("TWELVEDATA_API_KEY")
    if key:
        try:
            response = requests.get(
                "https://api.twelvedata.com/time_series",
                params={
                    "symbol": getattr(cfg, "DXY_SYMBOL", name),
                    "interval": "1day",
                    "outputsize": 60,
                    "apikey": key,
                },
                timeout=15,
            )
            response.raise_for_status()
            values = response.json().get("values", [])
            series = pd.Series(
                [float(item["close"]) for item in values if "close" in item], dtype=float
            )
            if len(series) >= 50:
                sma20, sma50 = series.rolling(20).mean().iloc[-1], series.rolling(50).mean().iloc[-1]
                result = BULLISH if float(series.iloc[-1]) > sma50 and sma20 > sma50 else BEARISH if float(series.iloc[-1]) < sma50 and sma20 < sma50 else NEUTRAL
        except (requests.RequestException, ValueError, TypeError, KeyError):
            result = NEUTRAL
    _REFERENCE_CACHE[name] = (now, result)
    return result


def reference_series(name: str = "DXY", limit: int = 60) -> dict[str, Any]:
    """Return a small reference close series for dashboard sparklines.

    A user file at ``data/reference/{name}.csv`` takes priority, then the
    configured Twelve Data symbol when a key is available. Failures return an
    empty series with an explicit source so the client can stay neutral.
    """
    monotonic = time.monotonic()
    key = f"{name}:{limit}"
    cached = _REFERENCE_SERIES_CACHE.get(key)
    if cached is not None and monotonic - cached[0] < _REFERENCE_CACHE_SECONDS:
        return dict(cached[1])

    def result(values: list[float], source: str) -> dict[str, Any]:
        if len(values) >= 50:
            close = pd.Series(values, dtype=float)
            sma20 = close.rolling(20).mean().iloc[-1]
            sma50 = close.rolling(50).mean().iloc[-1]
            bias = BULLISH if values[-1] > sma50 and sma20 > sma50 else BEARISH if values[-1] < sma50 and sma20 < sma50 else NEUTRAL
        else:
            bias = NEUTRAL
        payload = {
            "values": [round(float(value), 6) for value in values[-limit:]],
            "source": source,
            "bias": bias,
        }
        _REFERENCE_SERIES_CACHE[key] = (monotonic, dict(payload))
        return payload

    if cfg.offline_mode():
        return result([], "offline")

    path: Path = cfg.DATA_DIR / "reference" / f"{name}.csv"
    if path.exists():
        try:
            frame = pd.read_csv(path)
            frame.columns = [str(column).lower() for column in frame.columns]
            close = pd.to_numeric(frame.get("close"), errors="coerce").dropna()
            if len(close) >= 2:
                return result([float(value) for value in close.tolist()], f"data/reference/{name}.csv")
        except Exception:  # pragma: no cover - user file may be malformed
            pass

    api_key = cfg.get_secret("TWELVEDATA_API_KEY")
    if api_key:
        try:
            response = requests.get(
                "https://api.twelvedata.com/time_series",
                params={
                    "symbol": getattr(cfg, "DXY_SYMBOL", name),
                    "interval": "1day",
                    "outputsize": limit,
                    "apikey": api_key,
                },
                timeout=15,
            )
            response.raise_for_status()
            values = [float(item["close"]) for item in response.json().get("values", []) if "close" in item]
            if len(values) >= 2:
                return result(values, f"Twelve Data {getattr(cfg, 'DXY_SYMBOL', name)}")
        except (requests.RequestException, ValueError, TypeError, KeyError):
            pass
    return result([], "unavailable · neutral reference")


def compute_bias(
    df: pd.DataFrame,
    pair: str = "EUR_USD",
    *,
    reference_bias: str = NEUTRAL,
    style: str = "auto",
    timeframe: str = "",
    rates: Mapping[str, float] | None = None,
    context_frames: Mapping[str, pd.DataFrame] | None = None,
    context_timeframes: Mapping[str, str] | None = None,
    role: str | None = None,
) -> BiasReport:
    """Produce the bias / liquidity / POI / entry report for the last bar.

    ``context_frames`` maps a role label (``bias``, ``market``, ``entry``) or a
    timeframe label to another completed-candle frame. FVG and order-block zones
    from those frames are merged into the POI list so higher-timeframe zones can
    define the map while lower timeframes only trigger the entry. ``role`` pins
    this primary frame when a timeframe label would otherwise be ambiguous
    (for example H1 acting as the bias frame for a scalp route).
    """
    frame = add_bias_features(df)
    if frame.empty:
        return BiasReport(
            NEUTRAL, 0.0, 50.0, "unknown", "none", "none", "unknown", reference_bias,
            (), 0.0, 0.0, None, None, None, ("insufficient history",),
        )
    row = frame.iloc[-1]
    raw_score = float(row["bias_score"])
    score = float(np.clip(raw_score + _reference_adjustment(pair, reference_bias), 0.0, 100.0))
    raw_bias = _bias_from_score(score)
    bias = raw_bias
    confidence = abs(score - 50.0) * 2.0
    atr = float(row["atr_14"] or 0.0) or 1.0
    price = float(row["close"])
    close_location = float(row["close_location"])
    if close_location >= 0.6:
        body_close, body_direction = "bullish close", BULLISH
    elif close_location <= 0.4:
        body_close, body_direction = "bearish close", BEARISH
    else:
        body_close, body_direction = "indecisive close", NEUTRAL

    trend_value = float(row["trend_structure"])
    adx = float(row["adx_14"] or 0.0)
    if trend_value > 0:
        trend = f"bullish HH/HL (ADX {adx:.0f})"
    elif trend_value < 0:
        trend = f"bearish LH/LL (ADX {adx:.0f})"
    else:
        trend = f"range / no clear structure (ADX {adx:.0f})"

    if row["trendline_up_obey"] or row["trendline_down_obey"]:
        trendline = "obeying trend line (bounce confirmed)"
    elif row["trendline_up_touch"] or row["trendline_down_touch"]:
        trendline = "retesting trend line"
    elif row["trendline_up_broken"]:
        trendline = "bullish trend line broken"
    elif row["trendline_down_broken"]:
        trendline = "bearish trend line broken"
    else:
        trendline = "no trend-line touch"

    if row["liquidity_taken_buy"]:
        liquidity = "buy-side liquidity already taken (sweep)"
    elif row["liquidity_taken_sell"]:
        liquidity = "sell-side liquidity already taken (sweep)"
    elif row["liquidity_target_buy"]:
        liquidity = "going for buy-side liquidity (equal highs above)"
    elif row["liquidity_target_sell"]:
        liquidity = "going for sell-side liquidity (equal lows below)"
    else:
        liquidity = "no immediate liquidity target"

    current_role = role if role in cfg.FVG_OB_ROLE_PRIORITY else _context_role(timeframe or "market", timeframe)
    current_guideline = str(cfg.FVG_OB_GUIDELINES.get(current_role, ""))
    context_groups = [_fvg_ob_pois(frame, timeframe or "market", role=current_role)]
    for label, context_frame in (context_frames or {}).items():
        context_timeframe = str((context_timeframes or {}).get(label, label))
        context_role_name = _context_role(label, context_timeframe)
        context_groups.append(
            _fvg_ob_pois(context_frame, context_timeframe, role=context_role_name)
        )
    fvg_ob_zones = _merge_pois(*context_groups)

    candidates: list[Poi] = list(fvg_ob_zones)
    candidates.append(
        Poi(
            "SUPPORT", float(row["support_price"]), float(row["support_distance_atr"]), 65.0,
            timeframe, current_role, current_guideline,
        )
    )
    candidates.append(
        Poi(
            "RESISTANCE", float(row["resistance_price"]), float(row["resistance_distance_atr"]), 65.0,
            timeframe, current_role, current_guideline,
        )
    )
    if np.isfinite(float(row["trendline_up"])):
        candidates.append(
            Poi(
                "TRENDLINE_UP", float(row["trendline_up"]),
                abs(price - float(row["trendline_up"])) / atr, 60.0,
                timeframe, current_role, current_guideline,
            )
        )
    if np.isfinite(float(row["trendline_down"])):
        candidates.append(
            Poi(
                "TRENDLINE_DOWN", float(row["trendline_down"]),
                abs(float(row["trendline_down"]) - price) / atr, 60.0,
                timeframe, current_role, current_guideline,
            )
        )
    pois = tuple(
        sorted(
            candidates,
            key=lambda poi: (
                -cfg.FVG_OB_ROLE_PRIORITY.get(poi.role, 0.0),
                poi.distance_atr,
                -poi.strength,
            ),
        )[:8]
    )

    # Discretionary bias checklist. Every item is derived from closed candles;
    # absent checks stay absent instead of being forced into a direction.
    factors: list[BiasEvidence] = []

    def add_factor(label: str, present: bool, direction: str, detail: str, raw: dict[str, Any]) -> None:
        factors.append(BiasEvidence(label, bool(present), direction, detail, raw))

    if row["liquidity_taken_buy"]:
        add_factor(
            "Liquidity hunt / sweep", True, BEARISH,
            "Buy-side liquidity swept above the prior high within the last 3 completed candles; candle closed back inside the range.",
            {"type": "buy-side sweep", "close_back_inside": True},
        )
    elif row["liquidity_taken_sell"]:
        add_factor(
            "Liquidity hunt / sweep", True, BULLISH,
            "Sell-side liquidity swept below the prior low within the last 3 completed candles; candle closed back inside the range.",
            {"type": "sell-side sweep", "close_back_inside": True},
        )
    elif row["liquidity_target_buy"] and body_direction == BULLISH:
        add_factor(
            "Liquidity hunt / sweep", True, BULLISH,
            "Price is heading toward equal highs with a bullish body close.",
            {"type": "equal highs target", "distance_atr": float(row["peak_distance_atr"])},
        )
    elif row["liquidity_target_sell"] and body_direction == BEARISH:
        add_factor(
            "Liquidity hunt / sweep", True, BEARISH,
            "Price is heading toward equal lows with a bearish body close.",
            {"type": "equal lows target", "distance_atr": float(row["trough_distance_atr"])},
        )
    else:
        add_factor("Liquidity hunt / sweep", False, NEUTRAL, liquidity, {"type": "none"})

    structure_direction = (
        BULLISH if trend_value > 0 or row["bos_bull"] or row["choch_bull"]
        else BEARISH if trend_value < 0 or row["bos_bear"] or row["choch_bear"]
        else NEUTRAL
    )
    structure_detail = (
        f"{trend}; BOS bull={float(row['bos_bull']):.0f} bear={float(row['bos_bear']):.0f}; "
        f"ChoCH bull={float(row['choch_bull']):.0f} bear={float(row['choch_bear']):.0f}"
    )
    add_factor(
        "Market structure / BOS / ChoCH", structure_direction != NEUTRAL,
        structure_direction, structure_detail,
        {
            "trend_structure": float(trend_value), "bos_bull": float(row["bos_bull"]),
            "bos_bear": float(row["bos_bear"]), "choch_bull": float(row["choch_bull"]),
            "choch_bear": float(row["choch_bear"]),
        },
    )

    pattern_name, pattern_direction, pattern_raw = strategy.detect_price_pattern(df)
    add_factor(
        "Chart shape (W / M / V / wedge)", pattern_direction != NEUTRAL,
        pattern_direction, pattern_name, pattern_raw,
    )

    bullish_pois = {"SUPPORT", "TRENDLINE_UP", "FVG_BULL", "ORDER_BLOCK_BULL"}
    bearish_pois = {"RESISTANCE", "TRENDLINE_DOWN", "FVG_BEAR", "ORDER_BLOCK_BEAR"}
    top_zone = fvg_ob_zones[0] if fvg_ob_zones else None
    poi_direction = NEUTRAL
    poi_detail = "No POI close enough for confirmation"
    poi_raw: dict[str, Any] = {}
    if pois:
        nearest = pois[0]
        poi_raw = {
            "kind": nearest.kind, "price": float(nearest.price),
            "distance_atr": float(nearest.distance_atr),
            "timeframe": nearest.timeframe, "role": nearest.role,
            "guideline": nearest.guideline,
        }

        def confirms(poi: Poi) -> bool:
            if poi.kind in bullish_pois and body_direction == BULLISH:
                return poi.distance_atr <= cfg.FVG_OB_MAX_DISTANCE_ATR.get(poi.role, 0.75)
            if poi.kind in bearish_pois and body_direction == BEARISH:
                return poi.distance_atr <= cfg.FVG_OB_MAX_DISTANCE_ATR.get(poi.role, 0.75)
            return False

        confirming = nearest if confirms(nearest) else None
        if confirming is None and top_zone is not None and confirms(top_zone):
            confirming = top_zone
        if confirming is not None:
            poi_direction = BULLISH if confirming.kind in bullish_pois else BEARISH
            poi_detail = (
                f"Acting from {confirming.timeframe} {confirming.kind} "
                f"({confirming.role}) with a {body_close}"
            )
        else:
            poi_detail = (
                f"Nearest POI is {nearest.timeframe} {nearest.kind} at "
                f"{nearest.distance_atr:.2f} ATR; awaiting body confirmation"
            )
        if top_zone is not None:
            poi_raw["fvg_ob_guide"] = (
                f"{top_zone.timeframe} {top_zone.kind} ({top_zone.role}): {top_zone.guideline}"
            )
            poi_detail += f" · guide: {top_zone.timeframe} {top_zone.kind} ({top_zone.role})"
    add_factor("POI (FVG / OB / support / resistance)", poi_direction != NEUTRAL, poi_direction, poi_detail, poi_raw)

    if row["trendline_up_broken"]:
        tl_direction, tl_detail = BEARISH, "Ascending trend line broken by a closed candle"
    elif row["trendline_down_broken"]:
        tl_direction, tl_detail = BULLISH, "Descending trend line broken by a closed candle"
    elif (row["trendline_up_obey"] or row["trendline_down_obey"]) and body_direction != NEUTRAL:
        tl_direction = BULLISH if row["trendline_up_obey"] else BEARISH
        tl_detail = "Trend line retest obeyed with a confirming body close"
    else:
        tl_direction, tl_detail = NEUTRAL, "No confirmed trend-line break or retest"
    add_factor(
        "Trend line break / retest", tl_direction != NEUTRAL, tl_direction, tl_detail,
        {
            "up_broken": float(row["trendline_up_broken"]), "down_broken": float(row["trendline_down_broken"]),
            "up_obey": float(row["trendline_up_obey"]), "down_obey": float(row["trendline_down_obey"]),
        },
    )

    add_factor(
        "Candle body closure", body_direction != NEUTRAL, body_direction,
        f"{body_close} (close location {close_location:.2f})",
        {"close_location": close_location, "direction": body_direction},
    )

    aligned = {
        direction: sum(1 for factor in factors if factor.present and factor.direction == direction)
        for direction in (BULLISH, BEARISH)
    }
    quality_bias = max(aligned, key=lambda direction: aligned[direction])
    quality_factors = aligned[quality_bias]
    if quality_factors < cfg.MIN_BIAS_FACTORS or aligned[quality_bias] == aligned[
        BEARISH if quality_bias == BULLISH else BULLISH
    ]:
        quality_bias, quality_factors = NEUTRAL, 0
    if quality_bias == NEUTRAL:
        bias = NEUTRAL
        confidence = 0.0
    elif raw_bias == NEUTRAL or raw_bias == quality_bias:
        bias = quality_bias
        confidence = min(100.0, max(abs(score - 50.0) * 2.0, quality_factors * 15.0))
    else:
        bias = NEUTRAL
        confidence = 0.0

    phase = strategy.detect_market_phase(df)

    chosen_style = style if style in cfg.TRADING_STYLES else "day"
    plan = risk.style_risk_plan(pair, atr, chosen_style, rates)
    sl_distance = float(plan["sl_distance"])
    tp_distance = float(plan["tp_distance"])
    entry = stop = target = None
    entry_guide_poi: Poi | None = None
    if confidence >= 50.0 and sl_distance > 0:
        bullish_kinds = {"FVG_BULL", "ORDER_BLOCK_BULL", "SUPPORT", "TRENDLINE_UP"}
        bearish_kinds = {"FVG_BEAR", "ORDER_BLOCK_BEAR", "RESISTANCE", "TRENDLINE_DOWN"}
        fvg_ob_kinds = {"FVG_BULL", "ORDER_BLOCK_BULL", "FVG_BEAR", "ORDER_BLOCK_BEAR"}

        def rank(poi: Poi) -> tuple[float, float]:
            return (-cfg.FVG_OB_ROLE_PRIORITY.get(poi.role, 0.0), poi.distance_atr)

        if bias == BULLISH:
            discount = [poi for poi in pois if poi.kind in bullish_kinds and poi.price <= price]
            preferred = [poi for poi in discount if poi.kind in fvg_ob_kinds]
            pool = preferred or discount
            if pool:
                entry_guide_poi = min(pool, key=rank)
                entry = float(entry_guide_poi.price)
            else:
                entry = price
            stop = entry - sl_distance
            target = entry + tp_distance
        elif bias == BEARISH:
            premium = [poi for poi in pois if poi.kind in bearish_kinds and poi.price >= price]
            preferred = [poi for poi in premium if poi.kind in fvg_ob_kinds]
            pool = preferred or premium
            if pool:
                entry_guide_poi = min(pool, key=rank)
                entry = float(entry_guide_poi.price)
            else:
                entry = price
            stop = entry + sl_distance
            target = entry - tp_distance

    reasons = [
        f"Bias {bias} ({confidence:.0f}% confidence, score {score:.1f})",
        f"Trend {trend}",
        f"Liquidity: {liquidity}",
        f"Trend line: {trendline}",
        f"Phase: {phase}",
        (
            f"Nearest POI: {pois[0].timeframe} {pois[0].kind} @ {pois[0].price:.5f} "
            f"({pois[0].distance_atr:.2f} ATR · {pois[0].role})"
        ) if pois else "No POI",
    ]
    reasons.append(
        f"Bias quality {quality_bias}: {quality_factors}/{len(factors)} factors "
        f"(minimum {cfg.MIN_BIAS_FACTORS}; no forced bias)"
    )
    reasons.append(f"Chart shape: {pattern_name}")
    reasons.append(f"Body close: {body_close}")
    style_timeframes = cfg.FVG_OB_STYLE_TIMEFRAMES.get(chosen_style, {})
    reasons.append(
        "FVG/OB timeframes: "
        f"bias {style_timeframes.get('bias', 'H4')} · "
        f"market {style_timeframes.get('market', 'H1')} · "
        f"trigger {style_timeframes.get('entry', 'M15')} · higher TF map first"
    )
    if entry_guide_poi is not None:
        reasons.append(
            f"FVG/OB entry guide: {entry_guide_poi.timeframe} {entry_guide_poi.kind} "
            f"({entry_guide_poi.role}) · {entry_guide_poi.guideline}"
        )
    reasons.append(
        f"Risk plan {chosen_style}: {float(plan['sl_points']):.1f} native-point stop "
        f"({float(plan['sl_pips']):.1f} {pair} points) · {cfg.MIN_RISK_REWARD:.1f}R target"
    )
    if reference_bias != NEUTRAL:
        reasons.append(f"DXY reference {reference_bias} applied to {pair}")

    return BiasReport(
        bias=bias,
        confidence=float(confidence),
        score=score,
        trend=trend,
        trendline=trendline,
        liquidity_state=liquidity,
        phase=phase,
        reference_bias=reference_bias,
        pois=pois,
        support=float(row["support_price"] or 0.0),
        resistance=float(row["resistance_price"] or 0.0),
        entry=entry,
        stop_loss=stop,
        take_profit=target,
        reasons=tuple(reasons),
        raw_bias=raw_bias,
        quality_bias=quality_bias,
        quality_factors=quality_factors,
        evidence=tuple(factors),
        poi_guideline=(
            entry_guide_poi.guideline
            if entry_guide_poi is not None
            else top_zone.guideline if top_zone is not None else ""
        ),
        body_close=body_close,
        pattern=pattern_name,
        timeframe=timeframe,
        style=chosen_style,
        sl_points=float(plan["sl_points"]),
        sl_eu_pips=float(plan["sl_eu_pips"]),
        sl_pips=float(plan["sl_pips"]),
        risk_reward=float(cfg.MIN_RISK_REWARD),
    )


def apply_bias_filter(result: Any, report: BiasReport, *, min_confidence: float = 55.0) -> Any:
    """Veto a signal that conflicts with a confident opposing bias."""
    reasons = list(result.reasons) + [f"Bias check: {report.bias} ({report.confidence:.0f}%)"]
    signal = result.signal
    if signal == "BUY" and report.bias == BEARISH and report.confidence >= min_confidence:
        signal = "HOLD"
        reasons.append("Bias filter: bearish bias vetoes BUY")
    elif signal == "SELL" and report.bias == BULLISH and report.confidence >= min_confidence:
        signal = "HOLD"
        reasons.append("Bias filter: bullish bias vetoes SELL")
    return replace(result, signal=signal, reasons=reasons)


def to_dict(report: BiasReport) -> dict[str, Any]:
    """Serialise a bias report for the dashboard API."""
    data = asdict(report)
    data["pois"] = [asdict(poi) for poi in report.pois]
    return data
