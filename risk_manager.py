"""ATR-based position sizing and hard drawdown circuit breakers."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Any, Final, Mapping
import math

import config as cfg


class RiskError(RuntimeError):
    """Raised when risk limits prevent a trade."""


@dataclass(frozen=True)
class PipSpec:
    """Contract and price increment used to compare risk across instruments."""

    pip_size: float
    contract_size: float


PIP_SPECS: Final[dict[str, PipSpec]] = {
    "EUR_USD": PipSpec(0.0001, 100_000.0),
    "GBP_USD": PipSpec(0.0001, 100_000.0),
    "AUD_USD": PipSpec(0.0001, 100_000.0),
    "USD_JPY": PipSpec(0.01, 100_000.0),
    "USD_CHF": PipSpec(0.0001, 100_000.0),
    "XAU_USD": PipSpec(0.01, 100.0),
    "BTC_USD": PipSpec(0.01, 1.0),
    "ETH_USD": PipSpec(1.0, 1.0),
    "SOL_USD": PipSpec(1.0, 1.0),
    "NAS100_USD": PipSpec(0.1, 1.0),
}
DEFAULT_PIP_SPEC: Final[PipSpec] = PipSpec(0.0001, 100_000.0)


FALLBACK_QUOTE_RATES: Final[dict[str, float]] = {
    "USD": 1.0,
    "EUR": 1.08,
    "GBP": 1.27,
    "AUD": 0.66,
    "JPY": 1.0 / 150.0,
    "CHF": 1.0 / 0.90,
}
DIRECT_RATE_RANGES: Final[dict[str, tuple[float, float]]] = {
    "EUR": (0.80, 1.40),
    "GBP": (1.00, 1.70),
    "AUD": (0.50, 0.90),
}
INVERSE_RATE_RANGES: Final[dict[str, tuple[float, float]]] = {
    "JPY": (50.0, 250.0),
    "CHF": (0.50, 2.00),
}


@lru_cache(maxsize=1)
def quote_rates() -> dict[str, float]:
    """Latest quote-to-USD rates, with sane anchors for offline synthetic data."""
    from data_manager import ensure_data  # local import keeps this module lightweight

    rates: dict[str, float] = dict(FALLBACK_QUOTE_RATES)
    for quote, (low, high) in DIRECT_RATE_RANGES.items():
        frame = ensure_data(f"{quote}_USD", cfg.DEFAULT_ANALYSIS_TIMEFRAME)
        close = float(frame["close"].iloc[-1]) if not frame.empty else 0.0
        if low <= close <= high:
            rates[quote] = close
    for quote, (low, high) in INVERSE_RATE_RANGES.items():
        frame = ensure_data(f"USD_{quote}", cfg.DEFAULT_ANALYSIS_TIMEFRAME)
        close = float(frame["close"].iloc[-1]) if not frame.empty else 0.0
        if low <= close <= high:
            rates[quote] = 1.0 / close
    return rates


def pip_spec(pair: str) -> PipSpec:
    """Return the contract/pip convention for a traded instrument."""
    return PIP_SPECS.get(pair, DEFAULT_PIP_SPEC)


def _pip_value_usd(pair: str, rates: Mapping[str, float]) -> float:
    spec = pip_spec(pair)
    quote = pair.partition("_")[2]
    conversion = float(rates.get(quote, 1.0)) if quote != "USD" else 1.0
    return spec.pip_size * spec.contract_size * conversion


def stop_point_size(pair: str) -> float:
    """Price move represented by one user-facing point for ``pair``."""
    return float(cfg.STOP_POINT_SIZE.get(pair, cfg.DEFAULT_STOP_POINT_SIZE))


def display_pip_size(pair: str) -> float:
    """Pip size used only for labels; defaults to the native point size."""
    override = cfg.DISPLAY_PIP_SIZE.get(pair)
    return float(override) if override is not None else stop_point_size(pair)


def display_pips(pair: str, native_points: float) -> float:
    """Relabel native points as pips without changing risk calculations."""
    divisor = display_pip_size(pair)
    return float(native_points) * stop_point_size(pair) / divisor if divisor > 0 else 0.0


def _point_value_usd(pair: str, rates: Mapping[str, float]) -> float:
    """USD value of one native point for one base-unit/contract."""
    quote = pair.partition("_")[2]
    conversion = float(rates.get(quote, 1.0)) if quote != "USD" else 1.0
    return stop_point_size(pair) * pip_spec(pair).contract_size * conversion


def to_eu_pips(pair: str, price_distance: float, rates: Mapping[str, float] | None = None) -> float:
    """Legacy cash-risk conversion helper; live plans use native points."""
    if price_distance <= 0:
        return 0.0
    conversion = rates if rates is not None else quote_rates()
    spec = pip_spec(pair)
    pip_value = _pip_value_usd(pair, conversion)
    if pip_value <= 0 or spec.pip_size <= 0:
        return 0.0
    return (price_distance / spec.pip_size) * pip_value / cfg.BENCHMARK_PIP_VALUE_USD


def from_eu_pips(pair: str, eu_pips: float, rates: Mapping[str, float] | None = None) -> float:
    """Legacy inverse conversion helper; live plans use native points."""
    if eu_pips <= 0:
        return 0.0
    conversion = rates if rates is not None else quote_rates()
    spec = pip_spec(pair)
    pip_value = _pip_value_usd(pair, conversion)
    if pip_value <= 0:
        return 0.0
    return eu_pips * cfg.BENCHMARK_PIP_VALUE_USD / pip_value * spec.pip_size


def stop_point_source(pair: str) -> str:
    """Return ``configured`` only when exact per-pair SL points were supplied."""
    if pair in cfg.CRYPTO_ATR_STOP_MULTIPLIERS:
        return "atr_scaled"
    return str(cfg.PAIR_STOP_POINTS_SOURCE.get(pair, "placeholder"))


def stop_point_band(pair: str, style: str, atr: float = 0.0) -> dict[str, float]:
    """Return a native-point band, scaling configured crypto bands by ATR."""
    crypto_styles = cfg.CRYPTO_ATR_STOP_MULTIPLIERS.get(pair)
    if crypto_styles:
        if atr <= 0:
            return {"min": 0.0, "target": 0.0, "max": 0.0}
        point_size = stop_point_size(pair)
        atr_points = float(atr) / point_size if point_size > 0 else 0.0
        multipliers = crypto_styles.get(style, crypto_styles["day"])
        return {key: round(float(value) * atr_points, 2) for key, value in multipliers.items()}
    per_pair = cfg.PAIR_STOP_POINTS.get(pair, {})
    band = per_pair.get(style) or cfg.STYLE_STOP_POINTS.get(style, cfg.STYLE_STOP_POINTS["day"])
    result = {key: float(value) for key, value in band.items()}
    hard_max = cfg.PAIR_STOP_HARD_MAX_POINTS.get(pair)
    if hard_max is not None:
        result["max"] = min(result["max"], float(hard_max))
    return result


def style_risk_plan(
    pair: str,
    atr: float,
    style: str,
    rates: Mapping[str, float] | None = None,
) -> dict[str, Any]:
    """Build the stop/target plan in the instrument's own price points.

    No EUR/USD-equivalent conversion is applied. Configured pairs use their own
    PAIR_STOP_POINTS band; all others use a clearly marked placeholder band.
    """
    band = stop_point_band(pair, style, atr)
    conversion = rates if rates is not None else quote_rates()
    point_size = stop_point_size(pair)
    point_value = _point_value_usd(pair, conversion)
    atr_points = float(atr or 0.0) / point_size if point_size > 0 else 0.0
    target_points = float(band["target"])
    preferred = target_points if atr_points <= 0 else 0.65 * target_points + 0.35 * atr_points
    chosen_points = min(max(preferred, float(band["min"])), float(band["max"]))
    sl_distance = chosen_points * point_size
    tp_distance = sl_distance * cfg.MIN_RISK_REWARD
    point_band = {key: float(value) for key, value in band.items()}
    label_pip_size = display_pip_size(pair)
    return {
        "style": style,
        "selection": "agent",
        "sl_points": round(chosen_points, 2),
        "sl_pips": round(chosen_points, 2),  # legacy alias: same native points
        "sl_eu_pips": round(chosen_points, 2),  # legacy alias: same native points
        "sl_distance": float(sl_distance),
        "tp_distance": float(tp_distance),
        "risk_reward": float(cfg.MIN_RISK_REWARD),
        "point_size": float(point_size),
        "pip_size": float(point_size),  # legacy alias
        "point_band": point_band,
        "pip_band_eu": dict(point_band),  # legacy alias
        "point_source": stop_point_source(pair),
        "sl_pips_display": round(display_pips(pair, chosen_points), 2),
        "tp_pips_display": round(display_pips(pair, chosen_points * cfg.MIN_RISK_REWARD), 2),
        "pip_size_display": label_pip_size,
        "display_unit": "pips" if pair in cfg.DISPLAY_PIP_SIZE else "points",
        "atr_points": round(atr_points, 2),
        "atr_eu_pips": round(atr_points, 2),  # legacy alias
        "pip_value_usd": round(point_value, 4),  # legacy alias
        "point_risk_usd": round(chosen_points * point_value, 2),
        "benchmark_risk_usd": round(chosen_points * point_value, 2),  # legacy alias
        "normalization": "native instrument points · no cross-pair conversion",
    }


def structural_risk_plan(
    pair: str,
    entry: float,
    stop: float,
    atr: float,
    style: str,
    rates: Mapping[str, float] | None = None,
) -> dict[str, Any]:
    """Build exact native-point risk values from a confirmed POI invalidation.

    The stop is supplied by the caller from beyond a completed-candle FVG/OB
    zone. Position sizing uses that full structural distance; TP is exactly the
    configured minimum R multiple from the confirmed entry candle close.
    """
    plan = style_risk_plan(pair, atr, style, rates)
    point_size = stop_point_size(pair)
    distance = abs(float(stop) - float(entry))
    points = distance / point_size if point_size > 0 else 0.0
    point_value = _point_value_usd(pair, rates if rates is not None else quote_rates())
    target_points = points * cfg.MIN_RISK_REWARD
    plan.update({
        "sl_points": round(points, 2),
        "sl_pips": round(points, 2),
        "sl_eu_pips": round(points, 2),
        "sl_distance": distance,
        "tp_distance": distance * cfg.MIN_RISK_REWARD,
        "risk_reward": float(cfg.MIN_RISK_REWARD),
        "point_source": "structural_poi",
        "point_risk_usd": round(points * point_value, 2),
        "benchmark_risk_usd": round(points * point_value, 2),
        "sl_pips_display": round(display_pips(pair, points), 2),
        "tp_pips_display": round(display_pips(pair, target_points), 2),
        "normalization": "confirmed POI invalidation · native instrument points",
    })
    return plan


@dataclass(frozen=True)
class PositionSize:
    """Computed order size and price levels."""

    units: float
    entry: float
    stop_loss: float
    take_profit: float
    risk_cash: float
    risk_reward: float
    take_profit_levels: tuple[dict[str, Any], ...] = ()


def _staged_targets(entry: float, direction: int, risk_distance: float) -> tuple[dict[str, Any], ...]:
    """Return the configured four-phase TP ladder for a sized trade."""
    return tuple(
        {
            "label": label,
            "ratio": ratio,
            "allocation": allocation,
            "instruction": instruction,
            "price": round(entry + direction * ratio * risk_distance, 5),
        }
        for label, ratio, allocation, instruction in cfg.TAKE_PROFIT_LADDER
    )


def _loss_per_unit(pair: str, entry: float, sl_distance: float) -> float:
    """Loss in USD for one base unit when the stop is hit."""
    base, _, quote = pair.partition("_")
    if base == "XAU":
        return sl_distance  # quoted in USD per ounce
    if quote == "USD":
        return sl_distance
    if quote in {"JPY", "CHF"}:
        return sl_distance / entry  # convert quote-currency move back to USD
    return sl_distance


def calculate_position_size(
    balance: float,
    entry: float,
    atr: float,
    pair: str,
    signal: str,
    *,
    risk_pct: float = cfg.RISK_PER_TRADE,
    sl_mult: float | None = None,
    tp_mult: float | None = None,
) -> PositionSize:
    """Size a trade so the stop loss risks at most ``risk_pct`` of equity."""
    if balance <= 0 or entry <= 0 or atr <= 0:
        raise RiskError("Balance, entry price, and ATR must be positive")
    if signal not in {"BUY", "SELL"}:
        raise RiskError(f"Invalid signal for sizing: {signal!r}")

    stop_mult = cfg.SL_ATR_MULTIPLIER if sl_mult is None else sl_mult
    target_mult = cfg.TP_ATR_MULTIPLIER if tp_mult is None else tp_mult
    if stop_mult <= 0:
        raise RiskError("Stop-loss distance must be positive")
    if target_mult / stop_mult < cfg.MIN_RISK_REWARD:
        raise RiskError(
            f"R:R {target_mult / stop_mult:.2f} is below the {cfg.MIN_RISK_REWARD:.1f} minimum"
        )
    direction = 1 if signal == "BUY" else -1
    sl_distance = stop_mult * atr
    stop_loss = entry - direction * sl_distance
    take_profit = entry + direction * target_mult * atr
    risk_cash = balance * risk_pct
    loss_per_unit = _loss_per_unit(pair, entry, sl_distance)
    if loss_per_unit <= 0:
        raise RiskError("Invalid stop-loss distance in account currency")

    raw_units = risk_cash / loss_per_unit
    if pair in cfg.CONTINUOUS_PAIRS:
        lot_step = 0.001
        units = math.floor(raw_units / lot_step) * lot_step
        if units < lot_step:
            raise RiskError("Risk budget is below the minimum crypto unit size")
    else:
        lot_step = 1 if pair == "XAU_USD" else 1000
        units = max(lot_step, int(raw_units // lot_step) * lot_step)
    return PositionSize(
        units=float(units),
        entry=float(entry),
        stop_loss=float(stop_loss),
        take_profit=float(take_profit),
        risk_cash=float(risk_cash),
        risk_reward=float(target_mult / stop_mult),
        take_profit_levels=_staged_targets(entry, direction, sl_distance),
    )


@dataclass
class RiskState:
    """Tracks drawdown-based kill switches across sessions."""

    peak_equity: float
    daily_start_equity: float
    weekly_start_equity: float
    daily_anchor: datetime
    weekly_anchor: datetime
    paused_until: datetime | None = None
    halted: bool = False

    @classmethod
    def initial(cls, equity: float, now: datetime | None = None) -> "RiskState":
        """Create a fresh state anchored at the current equity."""
        stamp = now or datetime.now(timezone.utc)
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        return cls(
            peak_equity=equity,
            daily_start_equity=equity,
            weekly_start_equity=equity,
            daily_anchor=stamp,
            weekly_anchor=stamp,
        )

    def update(self, equity: float, now: datetime | None = None) -> None:
        """Recompute drawdown limits and pause/halt flags."""
        stamp = now or datetime.now(timezone.utc)
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        if stamp.date() != self.daily_anchor.date():
            self.daily_start_equity = equity
            self.daily_anchor = stamp
        if stamp.isocalendar()[:2] != self.weekly_anchor.isocalendar()[:2]:
            self.weekly_start_equity = equity
            self.weekly_anchor = stamp
        self.peak_equity = max(self.peak_equity, equity)

        daily_dd = (self.daily_start_equity - equity) / self.daily_start_equity if self.daily_start_equity else 0.0
        weekly_dd = (self.weekly_start_equity - equity) / self.weekly_start_equity if self.weekly_start_equity else 0.0
        total_dd = (self.peak_equity - equity) / self.peak_equity if self.peak_equity else 0.0

        if daily_dd >= cfg.DAILY_DRAWDOWN_LIMIT:
            self.paused_until = stamp + timedelta(hours=24)
        if weekly_dd >= cfg.WEEKLY_DRAWDOWN_LIMIT:
            self.paused_until = stamp + timedelta(days=7)
        if total_dd >= cfg.TOTAL_DRAWDOWN_LIMIT:
            self.halted = True

    def can_trade(self, now: datetime | None = None) -> bool:
        """Return True when neither a pause nor a hard halt is active."""
        stamp = now or datetime.now(timezone.utc)
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        if self.halted:
            return False
        return self.paused_until is None or stamp >= self.paused_until
