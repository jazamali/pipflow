"""Central configuration for SokoSweep.

All secrets are read from environment variables (loaded from ``.env`` via
python-dotenv). Nothing sensitive is stored in this file. Default execution
environment is OANDA practice/demo.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Final

try:  # Keep importable even before dependencies are installed.
    from dotenv import load_dotenv
except ImportError:  # pragma: no cover - only when deps are missing
    load_dotenv = None  # type: ignore[assignment]

if load_dotenv is not None:
    load_dotenv()

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
ROOT_DIR: Final[Path] = Path(__file__).resolve().parent
DATA_DIR: Final[Path] = ROOT_DIR / "data"
HISTORICAL_DIR: Final[Path] = DATA_DIR / "historical"
JOURNAL_DIR: Final[Path] = DATA_DIR / "journal"
CACHE_DIR: Final[Path] = DATA_DIR / "cache"
MODELS_DIR: Final[Path] = ROOT_DIR / "models"
LOGS_DIR: Final[Path] = ROOT_DIR / "logs"
TRADES_DB: Final[Path] = JOURNAL_DIR / "trades.db"
# Persistent de-duplication state so an unchanged signal/candle is not re-posted.
ALERT_STATE_PATH: Final[Path] = CACHE_DIR / "alerts.json"
# Reference signal grades live in their own ledger. They are learned outcomes,
# never broker-closed trades and never local dashboard notes.
SIGNAL_OUTCOMES_DB: Final[Path] = JOURNAL_DIR / "signal_outcomes.db"

for directory in (HISTORICAL_DIR, JOURNAL_DIR, CACHE_DIR, MODELS_DIR, LOGS_DIR):
    directory.mkdir(parents=True, exist_ok=True)

# ---------------------------------------------------------------------------
# Instruments and timeframes
# ---------------------------------------------------------------------------
PAIRS: Final[tuple[str, ...]] = (
    "EUR_USD",
    "GBP_USD",
    "USD_JPY",
    "AUD_USD",
    "USD_CHF",
    "XAU_USD",
    "BTC_USD",
    "ETH_USD",
    "SOL_USD",
    "NAS100_USD",
)
TIMEFRAMES: Final[tuple[str, ...]] = ("M5", "M15", "H1", "H4", "D1", "W1")

# Instruments whose provider publishes a genuine 24/7 completed-candle stream.
# Only these pairs keep syncing through the forex weekend. No synthetic bar is
# ever created for a closed market.
CONTINUOUS_PAIRS: Final[tuple[str, ...]] = ("BTC_USD", "ETH_USD", "SOL_USD")
TWELVEDATA_INTERVALS: Final[dict[str, str]] = {
    "M5": "5min",
    "M15": "15min",
    "H1": "1h",
    "H4": "4h",
    "D1": "1day",
    "W1": "1week",
}

# Timeframe roles used by the dashboard and the API bridge. Short frames are
# for entries, H1 drives market analysis, and H1+ frames form the bias ladder.
ENTRY_TIMEFRAMES: Final[tuple[str, ...]] = ("M5", "M15", "H1")
ANALYSIS_TIMEFRAMES: Final[tuple[str, ...]] = ("H1",)
BIAS_TIMEFRAMES: Final[tuple[str, ...]] = ("H1", "H4", "D1", "W1")
SCAN_TIMEFRAMES: Final[tuple[str, ...]] = ("M5", "M15", "H1")
DEFAULT_ENTRY_TIMEFRAME: Final[str] = "M15"
DEFAULT_ANALYSIS_TIMEFRAME: Final[str] = "H1"
DEFAULT_BIAS_TIMEFRAME: Final[str] = "H1"

TIMEFRAME_LABELS: Final[dict[str, str]] = {
    "M5": "5m",
    "M15": "15m",
    "H1": "1H",
    "H4": "4H",
    "D1": "1D",
    "W1": "1W",
}
TIMEFRAME_MINUTES: Final[dict[str, int]] = {
    "M5": 5,
    "M15": 15,
    "H1": 60,
    "H4": 240,
    "D1": 1440,
    "W1": 10080,
}
OANDA_GRANULARITIES: Final[dict[str, str]] = {
    "M5": "M5",
    "M15": "M15",
    "H1": "H1",
    "H4": "H4",
    "D1": "D",
    "W1": "W",
}

# Dashboard labels and the optional DXY reference used for bias checking.
ASSET_LABELS: Final[dict[str, str]] = {
    "XAU_USD": "Gold",
    "EUR_USD": "EUR/USD",
    "BTC_USD": "Bitcoin",
    "ETH_USD": "Ethereum",
    "SOL_USD": "Solana",
    "NAS100_USD": "NAS100",
    "GBP_USD": "GBP/USD",
    "USD_JPY": "USD/JPY",
    "AUD_USD": "AUD/USD",
    "USD_CHF": "USD/CHF",
}
FEATURED_PAIRS: Final[tuple[str, ...]] = (
    "XAU_USD", "EUR_USD", "BTC_USD", "ETH_USD", "SOL_USD", "NAS100_USD"
)
DXY_SYMBOL: Final[str] = "DXY"  # Twelve Data symbol; override in .env if your provider differs
DXY_IMPACT: Final[dict[str, float]] = {
    "EUR_USD": -1.0,   # a stronger dollar is bearish for EUR/USD
    "XAU_USD": -0.7,   # gold is usually pressured by a stronger dollar
    "BTC_USD": -0.4,   # risk assets show a weaker, inconsistent inverse relation
    "NAS100_USD": -0.3,
    "GBP_USD": -0.8,
    "AUD_USD": -0.7,
    "USD_JPY": 0.6,    # a stronger dollar is bullish for USD/JPY
    "USD_CHF": 0.6,
}
# Fair value gaps and order blocks are read by bias_engine on every supplied
# timeframe. Higher-timeframe zones define the map; lower timeframes only pull
# the trigger. These limits filter stale/mitigated zones and are exposed to the
# dashboard so the rule is visible, not hidden in code.
FVG_OB_CONTEXT_ROLE: Final[dict[str, str]] = {
    "W1": "bias", "D1": "bias", "H4": "bias",
    "H1": "market", "M15": "entry", "M5": "entry",
}
FVG_OB_ROLE_PRIORITY: Final[dict[str, float]] = {
    "bias": 3.0, "market": 2.0, "entry": 1.0,
}
FVG_OB_MAX_DISTANCE_ATR: Final[dict[str, float]] = {
    "bias": 2.5, "market": 1.5, "entry": 0.75,
}
FVG_OB_GUIDELINES: Final[dict[str, str]] = {
    "bias": (
        "D1 / H4 / H1 FVG or order block sets the directional map: buy discount, "
        "sell premium; a lower-timeframe zone cannot override it."
    ),
    "market": (
        "H1 FVG or order block confirms structure and the next target; wait for price "
        "to return into the zone on the entry timeframe instead of chasing."
    ),
    "entry": (
        "M5 / M15 FVG or order block is the trigger only: require a completed sweep or "
        "displacement candle aligned with the higher-timeframe bias."
    ),
}
FVG_OB_STYLE_TIMEFRAMES: Final[dict[str, dict[str, str]]] = {
    "scalp": {"bias": "H1", "market": "M15", "entry": "M5"},
    "day": {"bias": "H4", "market": "H1", "entry": "M15"},
    "swing": {"bias": "D1", "market": "H4", "entry": "H1"},
}

CANDLE_SCHEMA: Final[tuple[str, ...]] = (
    "timestamp_utc",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "spread",
)

# ---------------------------------------------------------------------------
# Decision engine
# ---------------------------------------------------------------------------
ENGINE_WEIGHTS: Final[dict[str, float]] = {
    "technical_smc": 0.40,
    "fundamental": 0.35,
    "sentiment": 0.25,
}
BUY_SCORE_THRESHOLD: Final[float] = 58.0
SELL_SCORE_THRESHOLD: Final[float] = 42.0
# Feeds within this distance of 50 carry no directional information and are
# excluded from the weighted score instead of pulling every pair to the mean.
NEUTRAL_FEED_EPSILON: Final[float] = 1.0
# FRED only covers the US side for most pairs. A one-sided read is informative
# but must not dominate the weighted score or veto an otherwise valid setup.
MACRO_SINGLE_CURRENCY_SCALE: Final[float] = 0.30
MACRO_MAX_SINGLE_CURRENCY_SHIFT: Final[float] = 15.0
MIN_ML_PROBABILITY: Final[float] = 0.60
MIN_ADX: Final[float] = 20.0
NEWS_LOCKOUT_BEFORE_MIN: Final[int] = 90
NEWS_LOCKOUT_AFTER_MIN: Final[int] = 30
PRICE_DISCREPANCY_LIMIT_PCT: Final[float] = 0.05
# A completed candle older than this is called out in the dashboard and final
# decision checks. During market closure it is labelled as expected, not stale.
STALE_CANDLE_MINUTES: Final[float] = 15.0
# Dashboard/CLI read requests only need enough completed history to warm the
# slowest indicator (EMA200) and ML feature windows. Training/backtesting keep
# the full archive. This bounds first-load latency without using open candles.
READ_LOOKBACK_BARS: Final[int] = 600

# ---------------------------------------------------------------------------
# Telegram alerting
# ---------------------------------------------------------------------------
TELEGRAM_MESSAGE_LIMIT: Final[int] = 4096
# all | signals | errors | none. ``signals`` keeps trade/risk/grade alerts but
# drops heartbeats and daily summaries; ``errors`` keeps only failures and
# drawdown warnings; ``none`` disables outbound Telegram traffic.
TELEGRAM_ALERT_LEVEL: Final[str] = os.getenv("TELEGRAM_ALERT_LEVEL", "all").strip().lower()
# Send the once-a-day performance summary only after this UTC hour.
DAILY_SUMMARY_HOUR_UTC: Final[int] = 21

# ---------------------------------------------------------------------------
# Risk management
# ---------------------------------------------------------------------------
RISK_PER_TRADE: Final[float] = 0.01
DAILY_DRAWDOWN_LIMIT: Final[float] = 0.03
WEEKLY_DRAWDOWN_LIMIT: Final[float] = 0.08
TOTAL_DRAWDOWN_LIMIT: Final[float] = 0.15
SL_ATR_MULTIPLIER: Final[float] = 1.5
TP_ATR_MULTIPLIER: Final[float] = 3.0

# A setup is actionable only when the planned target is at least 2R. If the
# selected style misses that gate, the agent falls back to a scalp plan.
MIN_RISK_REWARD: Final[float] = 2.0

# A higher-timeframe bias is only "quality" when at least this many independent
# structural factors agree. Below it the agent stays NEUTRAL instead of forcing
# a direction from a single indicator.
MIN_BIAS_FACTORS: Final[int] = 2

# The agent picks the trading style; stop distances are native price points.
# Benchmark constants below are kept only for legacy payload compatibility.
DEFAULT_AGENT_STYLE: Final[str] = "auto"
BENCHMARK_PAIR: Final[str] = "EUR_USD"
BENCHMARK_PIP_SIZE: Final[float] = 0.0001
BENCHMARK_CONTRACT_SIZE: Final[float] = 100_000.0
BENCHMARK_PIP_VALUE_USD: Final[float] = 10.0

# A "point" is the user-facing quote move for each instrument. It is not an
# EUR/USD-equivalent pip. FX points follow quote decimals (JPY uses 0.01);
# gold, crypto, and indices use one full quote point (e.g. $1 per token).
STOP_POINT_SIZE: Final[dict[str, float]] = {
    "EUR_USD": 0.0001,
    "GBP_USD": 0.0001,
    "AUD_USD": 0.0001,
    "USD_CHF": 0.0001,
    "USD_JPY": 0.01,
    "XAU_USD": 1.0,
    "BTC_USD": 1.0,
    "ETH_USD": 1.0,
    "SOL_USD": 1.0,
    "NAS100_USD": 1.0,
}
DEFAULT_STOP_POINT_SIZE: Final[float] = 0.0001

# Crypto uses the same completed-candle strategy/risk engine, with native USD
# price points and an ATR-scaled stop range so different token price scales do
# not inherit Bitcoin's fixed-dollar band.
CRYPTO_ATR_STOP_MULTIPLIERS: Final[dict[str, dict[str, dict[str, float]]]] = {
    pair: {
        "scalp": {"min": 0.75, "target": 1.0, "max": 1.5},
        "day": {"min": 1.0, "target": 1.5, "max": 2.25},
        "swing": {"min": 1.5, "target": 2.0, "max": 3.0},
    }
    for pair in ("ETH_USD", "SOL_USD")
}

# Display-only pip size. Only gold is relabelled in pips: 1 XAU pip = 0.1 of
# price, so the supplied 20-50 native points are shown as 200-500 pips. Other
# pairs keep their existing native-point labels and no risk math is converted.
DISPLAY_PIP_SIZE: Final[dict[str, float]] = {"XAU_USD": 0.1}

# Native price points are NEVER converted across pairs. STYLE_STOP_POINTS is
# only a neutral placeholder for pairs whose exact SL points have not been
# supplied yet. It must not be read as an EUR/USD reference.
PLACEHOLDER_STOP_POINTS: Final[dict[str, dict[str, float]]] = {
    "scalp": {"min": 10.0, "target": 25.0, "max": 50.0},
    "day": {"min": 10.0, "target": 25.0, "max": 50.0},
    "swing": {"min": 10.0, "target": 25.0, "max": 50.0},
}
STYLE_STOP_POINTS: Final[dict[str, dict[str, float]]] = PLACEHOLDER_STOP_POINTS
# Backwards-compatible name used by older payload consumers.
STYLE_RISK_PIPS: Final[dict[str, dict[str, float]]] = STYLE_STOP_POINTS

# Supplied per-pair native point bands only. EUR/USD is 15-25; Gold is 20-50;
# BTC and NAS100 are 250-500. GBP/USD, USD/JPY, AUD/USD, and USD/CHF stay on
# placeholders until their exact ranges are supplied, and cannot be actionable.
EUR_USD_STOP_POINTS: Final[dict[str, dict[str, float]]] = {
    "scalp": {"min": 15.0, "target": 17.0, "max": 25.0},
    "day": {"min": 15.0, "target": 20.0, "max": 25.0},
    "swing": {"min": 15.0, "target": 23.0, "max": 25.0},
}
GOLD_STOP_POINTS: Final[dict[str, dict[str, float]]] = {
    "scalp": {"min": 20.0, "target": 30.0, "max": 50.0},
    "day": {"min": 20.0, "target": 35.0, "max": 50.0},
    "swing": {"min": 20.0, "target": 45.0, "max": 50.0},
}
HIGH_VOLATILITY_STOP_POINTS: Final[dict[str, dict[str, float]]] = {
    "scalp": {"min": 250.0, "target": 300.0, "max": 500.0},
    "day": {"min": 250.0, "target": 375.0, "max": 500.0},
    "swing": {"min": 250.0, "target": 450.0, "max": 500.0},
}
GBP_USD_STOP_POINTS: Final[dict[str, dict[str, float]]] = {
    "scalp": {"min": 15.0, "target": 18.0, "max": 30.0},
    "day": {"min": 15.0, "target": 22.0, "max": 30.0},
    "swing": {"min": 15.0, "target": 25.0, "max": 30.0},
}
USD_JPY_STOP_POINTS: Final[dict[str, dict[str, float]]] = {
    "scalp": {"min": 15.0, "target": 18.0, "max": 30.0},
    "day": {"min": 15.0, "target": 22.0, "max": 30.0},
    "swing": {"min": 15.0, "target": 25.0, "max": 30.0},
}
AUD_USD_STOP_POINTS: Final[dict[str, dict[str, float]]] = {
    "scalp": {"min": 12.0, "target": 15.0, "max": 25.0},
    "day": {"min": 12.0, "target": 18.0, "max": 25.0},
    "swing": {"min": 12.0, "target": 22.0, "max": 25.0},
}
USD_CHF_STOP_POINTS: Final[dict[str, dict[str, float]]] = {
    "scalp": {"min": 12.0, "target": 15.0, "max": 25.0},
    "day": {"min": 12.0, "target": 18.0, "max": 25.0},
    "swing": {"min": 12.0, "target": 22.0, "max": 25.0},
}
PAIR_STOP_POINTS: Final[dict[str, dict[str, dict[str, float]]]] = {
    "EUR_USD": EUR_USD_STOP_POINTS,
    "GBP_USD": GBP_USD_STOP_POINTS,
    "USD_JPY": USD_JPY_STOP_POINTS,
    "AUD_USD": AUD_USD_STOP_POINTS,
    "USD_CHF": USD_CHF_STOP_POINTS,
    "XAU_USD": GOLD_STOP_POINTS,
    "BTC_USD": HIGH_VOLATILITY_STOP_POINTS,
    "NAS100_USD": HIGH_VOLATILITY_STOP_POINTS,
}
PAIR_STOP_POINTS_SOURCE: Final[dict[str, str]] = {
    **{pair: "configured" for pair in PAIR_STOP_POINTS},
    **{pair: "atr_scaled" for pair in CRYPTO_ATR_STOP_MULTIPLIERS},
}
# Absolute ceilings. They are >= the structural band maxima, so the editable
# per-style bands remain the effective limit unless a future config widens one.
PAIR_STOP_HARD_MAX_POINTS: Final[dict[str, float]] = {
    "EUR_USD": 25.0,
    "GBP_USD": 30.0,
    "USD_JPY": 30.0,
    "AUD_USD": 25.0,
    "USD_CHF": 25.0,
    "XAU_USD": 300.0,
    "BTC_USD": 500.0,
    "NAS100_USD": 500.0,
}

TAKE_PROFIT_LADDER: Final[tuple[tuple[str, float, float, str], ...]] = (
    ("TP1", 1.0, 0.25, "de-risk 25% at 1:1"),
    ("TP2", 2.0, 0.30, "bank 30% at 1:2"),
    ("TP3", 2.5, 0.25, "bank 25% at 1:2.5"),
    ("TP4", 4.0, 0.20, "trail final 20% as a runner"),
)

# Rules distilled from docs/trading_setup_and_stop_loss_take_profit_guidelines.pdf.
# A sub-2R setup is converted to the scalp plan (enforced in main.py); stops sit
# beyond structure, and target levels must clear their own R multiple before a
# nearer POI is accepted. Only pairs listed in PAIR_STOP_POINTS have a supplied
# native-point band; all others use PLACEHOLDER_STOP_POINTS and are blocked from
# execution until their exact values are provided.
SETUP_MIN_RISK_REWARD: Final[float] = 2.0
STRUCTURAL_STOP_MIN_POINTS: Final[float] = 10.0
STRUCTURAL_STOP_PREFERRED_POINTS: Final[float] = 25.0
STRUCTURAL_STOP_MAX_POINTS: Final[float] = 500.0
SCALP_EARLY_TARGET_POINTS: Final[float] = 30.0
SCALP_TP3_POINTS: Final[float] = 50.0

# ---------------------------------------------------------------------------
# Trading styles (scalp / day / swing)
# ---------------------------------------------------------------------------
# A passed reference signal is graded only on later completed candles. The
# holding window follows the agent-selected style; TP2 is the primary correct
# outcome because every actionable plan must clear at least 2R.
SIGNAL_OUTCOME_TP_RATIOS: Final[tuple[float, ...]] = tuple(
    ratio for _, ratio, _, _ in TAKE_PROFIT_LADDER
)
SIGNAL_REVIEW_ROW_LIMIT: Final[int] = 200
SIGNAL_REVIEW_GRADE_LIMIT: Final[int] = 1000
SIGNAL_REVIEW_RECENT_WINDOW: Final[int] = 20
# A matured grade is usable as a supervised row only after a cooling-off window.
# This keeps a just-graded snapshot from training the model that graded it.
SIGNAL_TRAINING_MIN_AGE_DAYS: Final[float] = 1.0

TRADING_STYLES: Final[dict[str, dict[str, float | int | tuple[str, ...]]]] = {
    "scalp": {
        "timeframes": ("M5", "M15"),
        "sl_atr": 0.8,
        "tp_atr": 1.6,
        "min_adx": 24.0,
        "min_score": 65.0,
        "max_hold_bars": 8,
    },
    "day": {
        "timeframes": ("M15", "H1"),
        "sl_atr": 1.2,
        "tp_atr": 2.4,
        "min_adx": 22.0,
        "min_score": 68.0,
        "max_hold_bars": 24,
    },
    "swing": {
        "timeframes": ("H1", "H4"),
        "sl_atr": 1.8,
        "tp_atr": 4.0,
        "min_adx": 18.0,
        "min_score": 70.0,
        "max_hold_bars": 96,
    },
}

# ---------------------------------------------------------------------------
# Machine learning
# ---------------------------------------------------------------------------
TRIPLE_BARRIER_BARS: Final[int] = 12
# Supervised labels use their own 2R / 1.5 ATR barriers. Execution keeps its
# wider 3.0 ATR target; the two definitions must never be mixed.
ML_TP_ATR_MULTIPLIER: Final[float] = 2.0
ML_SL_ATR_MULTIPLIER: Final[float] = SL_ATR_MULTIPLIER
TRAIN_TEST_SPLITS: Final[int] = 5
MODEL_FILE_SUFFIX: Final[str] = ".joblib"
FEATURE_SCHEMA_VERSION: Final[str] = "smc-v2-completed-only"
# Overlapping 12-bar labels require a purge between train and test plus an
# embargo between consecutive test folds.
TRIPLE_BARRIER_PURGE_BARS: Final[int] = TRIPLE_BARRIER_BARS
# Recency weighting keeps the supervised ensemble adaptive to the current
# regime while TimeSeriesSplit preserves chronological validation.
RECENT_TRAINING_WEIGHT_FLOOR: Final[float] = 0.5
MIN_OOS_SHARPE_TO_PROMOTE: Final[float] = 0.0
MIN_OOS_PROFIT_FACTOR_TO_PROMOTE: Final[float] = 1.0
MIN_OOS_TRADES_TO_PROMOTE: Final[int] = 30
MIN_OOS_SHARPE_IMPROVEMENT: Final[float] = 0.0
PROFIT_FACTOR_NO_LOSS_CAP: Final[float] = 99.0
# Approximate completed bars per year, used to annualise walk-forward Sharpe.
BARS_PER_YEAR: Final[dict[str, float]] = {
    "M1": 362_880.0, "M5": 72_576.0, "M15": 24_192.0,
    "H1": 6_048.0, "H4": 1_512.0, "D1": 252.0, "W1": 52.0,
}
DEFAULT_BARS_PER_YEAR: Final[float] = BARS_PER_YEAR["H1"]

# ---------------------------------------------------------------------------
# API / environment helpers
# ---------------------------------------------------------------------------
SECRET_NAMES: Final[tuple[str, ...]] = (
    "OANDA_API_KEY",
    "OANDA_ACCOUNT_ID",
    "TWELVEDATA_API_KEY",
    "FINNHUB_API_KEY",
    "FINNHUB_CALENDAR_API_KEY",
    "FRED_API_KEY",
    "TELEGRAM_BOT_TOKEN",
    "TELEGRAM_CHAT_ID",
    "TELEGRAM_SIGNALS_CHAT_ID",
    "TELEGRAM_ERRORS_CHAT_ID",
    "TELEGRAM_SUMMARY_CHAT_ID",
)


def get_secret(name: str, *, required: bool = False) -> str:
    """Return an environment secret by name.

    Args:
        name: One of :data:`SECRET_NAMES`.
        required: Raise ``RuntimeError`` when the value is missing or blank.

    Returns:
        The secret value, or an empty string when not required.

    Raises:
        ValueError: If ``name`` is not a recognised secret.
        RuntimeError: If ``required`` is True and the value is missing.
    """
    if name not in SECRET_NAMES:
        raise ValueError(f"Unknown secret name: {name!r}")
    value = os.getenv(name, "").strip()
    if required and not value:
        raise RuntimeError(f"Missing required environment variable: {name}")
    return value


def oanda_environment() -> str:
    """Return the OANDA environment, defaulting to practice/demo."""
    env = os.getenv("OANDA_ENV", "practice").strip().lower()
    return env if env in {"practice", "live"} else "practice"


def oanda_base_url() -> str:
    """Return the v20 REST base URL for the active OANDA environment."""
    if oanda_environment() == "live":
        return "https://api-fxtrade.oanda.com/v3"
    return "https://api-fxpractice.oanda.com/v3"


def is_live_environment() -> bool:
    """Return True only when live trading has been explicitly enabled."""
    return oanda_environment() == "live"


def offline_mode() -> bool:
    """Return True when ``SOKOSWEEP_OFFLINE=1`` (skip all provider calls)."""
    return os.getenv("SOKOSWEEP_OFFLINE", "").strip() in {"1", "true", "yes"}
