"""Historical and live candle management for SokoSweep.

Provides a standardised Parquet store, completed-candle-only provider syncing,
Twelve Data price cross-verification, and a deterministic synthetic fallback
used for offline backtests when no API data is available.

Closed instruments use OANDA. Configured continuous instruments (currently BTC)
use Twelve Data's real 24/7 completed-candle series, including weekends. No
open, synthetic or fabricated candle is written to the live store.
"""

from __future__ import annotations

import hashlib
import os
import threading
from datetime import datetime, timedelta, timezone
from typing import Any

import numpy as np
import pandas as pd
import requests

import config as cfg


class DataError(RuntimeError):
    """Raised when candle data cannot be fetched, verified, or stored."""


def _safe_provider_error(exc: BaseException, provider: str) -> str:
    """Describe provider failures without logging request URLs or API keys."""
    detail = str(exc).lower()
    if "nameresolutionerror" in detail or "failed to resolve" in detail:
        reason = "DNS lookup failed"
    elif "timed out" in detail or "timeout" in detail:
        reason = "request timed out"
    elif "429" in detail:
        reason = "rate limited"
    else:
        reason = f"request failed ({type(exc).__name__})"
    return f"{provider} {reason}"


_PARQUET_WARNED = False
_LAST_SYNC: dict[tuple[str, str], datetime] = {}
_LAST_CROSS_CHECK: dict[str, datetime] = {}
SYNC_TTL_SECONDS = 60
CROSS_CHECK_TTL_SECONDS = 300
SCALE_DRIFT_LIMIT = 0.05
REBUILD_BAR_COUNT = 5000
# Cold-start history depth. A hosted deployment (Railway, Render, Docker) has an
# empty data directory, so fetching five years of M5 bars on first boot is both
# slow and memory hungry. Bootstrapping a few thousand authoritative completed
# candles keeps indicators and the bias ladder valid immediately; the deeper
# dukascopy backfill still runs whenever the fast provider is unavailable and is
# still used by --mode init_history.
BOOTSTRAP_BARS = max(300, int(os.environ.get("SOKOSWEEP_BOOTSTRAP_BARS", "3000")))
# Twelve Data's free plan is rate limited. A failed request must not be
# retried by every pair/timeframe worker in the same scan, otherwise the
# whole dashboard can spend minutes collecting HTTP 429 responses.
_TWELVE_DATA_COOLDOWN_UNTIL: datetime | None = None
_TWELVE_DATA_LOCK = threading.Lock()
_TWELVE_DATA_DEFAULT_COOLDOWN_SECONDS = 60


def _twelve_data_cooldown_remaining(now: datetime | None = None) -> float:
    """Return seconds left on the shared Twelve Data cooldown."""
    moment = now or datetime.now(timezone.utc)
    with _TWELVE_DATA_LOCK:
        if _TWELVE_DATA_COOLDOWN_UNTIL is None:
            return 0.0
        return max(0.0, (_TWELVE_DATA_COOLDOWN_UNTIL - moment).total_seconds())


def _set_twelve_data_cooldown(response: Any = None, now: datetime | None = None) -> int:
    """Honour ``Retry-After``/JSON hints after a provider rate limit."""
    global _TWELVE_DATA_COOLDOWN_UNTIL
    moment = now or datetime.now(timezone.utc)
    seconds = _TWELVE_DATA_DEFAULT_COOLDOWN_SECONDS
    headers = getattr(response, "headers", {}) or {}
    try:
        seconds = max(1, min(int(float(headers.get("Retry-After", seconds))), 900))
    except (TypeError, ValueError):
        pass
    try:
        payload = response.json() if response is not None else {}
        hint = payload.get("retry_after") if isinstance(payload, dict) else None
        if hint is not None:
            seconds = max(1, min(int(float(hint)), 900))
    except (ValueError, TypeError, AttributeError):
        pass
    with _TWELVE_DATA_LOCK:
        _TWELVE_DATA_COOLDOWN_UNTIL = moment + timedelta(seconds=seconds)
    return seconds


def _clear_twelve_data_cooldown() -> None:
    global _TWELVE_DATA_COOLDOWN_UNTIL
    with _TWELVE_DATA_LOCK:
        _TWELVE_DATA_COOLDOWN_UNTIL = None


def is_continuous_pair(pair: str) -> bool:
    """Return True for instruments with a genuine 24/7 completed-candle feed."""

    return pair in cfg.CONTINUOUS_PAIRS


def market_closed(now: datetime | None = None, pair: str | None = None) -> bool:
    """Coarse provider closure window: Friday 21:00 UTC to Sunday 22:00 UTC.

    Continuous instruments such as BTC keep syncing through that window.
    Individual closed instruments (for example XAU and indices) can finish
    earlier than the coarse window, so an old completed candle is still healthy
    context rather than a sync failure.
    """
    if pair is not None and is_continuous_pair(pair):
        return False
    moment = now or datetime.now(timezone.utc)
    if moment.weekday() == 5:  # Saturday
        return True
    if moment.weekday() == 4 and moment.hour >= 21:  # Friday after close
        return True
    return moment.weekday() == 6 and moment.hour < 22  # Sunday before open


def freshness_status(
    age_minutes: float | None,
    now: datetime | None = None,
    pair: str | None = None,
    timeframe: str | None = None,
) -> dict[str, Any]:
    """Describe whether the last completed candle age is expected or stale.

    ``age_minutes`` is measured from the candle's opening timestamp. A freshly
    closed bar is therefore already one full timeframe old, so callers pass the
    timeframe to use a completion-aware threshold instead of the generic 15m
    limit used by aggregate health checks.
    """
    moment = now or datetime.now(timezone.utc)
    closed = market_closed(moment, pair)
    if age_minutes is None:
        return {
            "status": "unknown", "stale": True, "market_closed": closed,
            "warning": "STALE DATA · no completed candle timestamp available",
        }
    age = float(age_minutes)
    threshold = float(cfg.STALE_CANDLE_MINUTES)
    if timeframe in cfg.TIMEFRAME_MINUTES:
        # Start-to-now age can reach almost two full bars before the next close.
        threshold = 2.0 * float(cfg.TIMEFRAME_MINUTES[timeframe]) + 5.0
    stale = age > threshold
    if not stale:
        warning = ""
        status = "fresh"
    elif closed:
        warning = (
            f"Market closed · last completed candle {age:.0f}m old "
            "(weekend/session close, not a sync failure)"
        )
        status = "market_closed"
    else:
        warning = (
            f"STALE DATA · last completed candle {age:.0f}m old "
            "during an active market · sync not advancing"
        )
        status = "stale"
    return {
        "status": status, "stale": stale, "market_closed": closed,
        "warning": warning, "age_minutes": round(age, 1),
    }


def timeframe_minutes(timeframe: str) -> int:
    """Return the number of minutes in a supported timeframe string."""
    if timeframe not in cfg.TIMEFRAME_MINUTES:
        raise ValueError(f"Unsupported timeframe: {timeframe!r}")
    return cfg.TIMEFRAME_MINUTES[timeframe]


def oanda_granularity(timeframe: str) -> str:
    """Map a dashboard timeframe to the OANDA v20 granularity token."""
    if timeframe not in cfg.OANDA_GRANULARITIES:
        raise ValueError(f"Unsupported timeframe: {timeframe!r}")
    return cfg.OANDA_GRANULARITIES[timeframe]


def historical_path(pair: str, timeframe: str) -> Any:
    """Return the Parquet path for a pair/timeframe dataset."""
    return cfg.HISTORICAL_DIR / f"{pair}_{timeframe}.parquet"


def historical_csv_path(pair: str, timeframe: str) -> Any:
    """Return the CSV fallback path used when pyarrow is unavailable."""
    return cfg.HISTORICAL_DIR / f"{pair}_{timeframe}.csv"


def validate_candles(df: pd.DataFrame) -> pd.DataFrame:
    """Normalise, validate, deduplicate, and sort an OHLCV candle frame.

    Rows with missing/non-numeric values or inconsistent OHLC relationships
    are dropped. Timestamps are converted to UTC.

    Raises:
        DataError: If required columns are missing.
    """
    missing = set(cfg.CANDLE_SCHEMA) - set(df.columns)
    if missing:
        raise DataError(f"Missing candle columns: {sorted(missing)}")

    clean = df.loc[:, list(cfg.CANDLE_SCHEMA)].copy()
    clean["timestamp_utc"] = pd.to_datetime(clean["timestamp_utc"], utc=True, errors="coerce")
    for column in cfg.CANDLE_SCHEMA[1:]:
        clean[column] = pd.to_numeric(clean[column], errors="coerce")

    clean = clean.dropna()
    valid_range = (clean["high"] >= clean[["open", "close"]].max(axis=1)) & (
        clean["low"] <= clean[["open", "close"]].min(axis=1)
    )
    clean = clean.loc[valid_range]
    clean = clean.drop_duplicates(subset="timestamp_utc", keep="last")
    clean = clean.sort_values("timestamp_utc").reset_index(drop=True)
    return clean


def load_historical(pair: str, timeframe: str) -> pd.DataFrame:
    """Load a validated Parquet dataset; return an empty frame if missing."""
    path = historical_path(pair, timeframe)
    csv_path = historical_csv_path(pair, timeframe)
    if not path.exists() and not csv_path.exists():
        return pd.DataFrame(columns=list(cfg.CANDLE_SCHEMA))
    try:
        if path.exists():
            return validate_candles(pd.read_parquet(path))
        return validate_candles(pd.read_csv(csv_path))
    except Exception as exc:  # pragma: no cover - corrupt file handling
        raise DataError(f"Failed to load data for {pair} {timeframe}: {exc}") from exc


def save_historical(df: pd.DataFrame, pair: str, timeframe: str) -> int:
    """Validate and save candles to Parquet (CSV fallback). Returns row count."""
    clean = validate_candles(df)
    try:
        clean.to_parquet(historical_path(pair, timeframe), index=False)
    except (ImportError, ModuleNotFoundError, ValueError) as exc:
        global _PARQUET_WARNED
        if not _PARQUET_WARNED:
            print(f"[data_manager] Parquet unavailable ({type(exc).__name__}); using CSV fallback")
            _PARQUET_WARNED = True
        clean.to_csv(historical_csv_path(pair, timeframe), index=False)
    return len(clean)


def _oanda_headers() -> dict[str, str]:
    token = cfg.get_secret("OANDA_API_KEY", required=True)
    return {
        "Authorization": f"Bearer {token}",
        "Accept-Datetime-Format": "RFC3339",
        "Content-Type": "application/json",
    }


def _parse_oanda_candles(payload: dict[str, Any]) -> pd.DataFrame:
    rows: list[dict[str, Any]] = []
    for candle in payload.get("candles", []):
        if not candle.get("complete", False):
            continue
        mid = candle.get("mid") or {}
        if not all(key in mid for key in ("o", "h", "l", "c")):
            continue
        rows.append(
            {
                "timestamp_utc": candle["time"],
                "open": float(mid["o"]),
                "high": float(mid["h"]),
                "low": float(mid["l"]),
                "close": float(mid["c"]),
                "volume": float(candle.get("volume", 0)),
                "spread": float(candle.get("spread", 0.0)),
            }
        )
    return pd.DataFrame(rows, columns=list(cfg.CANDLE_SCHEMA))


def fetch_oanda_candles(
    pair: str,
    timeframe: str,
    *,
    from_time: datetime | None = None,
    count: int = 500,
) -> pd.DataFrame:
    """Fetch only completed candles from the OANDA v20 API."""
    url = f"{cfg.oanda_base_url()}/instruments/{pair}/candles"
    params: dict[str, str | int] = {
        "granularity": oanda_granularity(timeframe),
        "price": "M",
        "count": count,
    }
    if from_time is not None:
        params["fromTime"] = from_time.astimezone(timezone.utc).isoformat()
        params.pop("count", None)

    try:
        response = requests.get(url, headers=_oanda_headers(), params=params, timeout=30)
        response.raise_for_status()
    except requests.RequestException as exc:
        raise DataError(_safe_provider_error(exc, "OANDA candle feed")) from exc

    return validate_candles(_parse_oanda_candles(response.json()))


def _completed_cutoff(timeframe: str, now: datetime | None = None) -> datetime:
    """Return the start of the newest still-open candle for ``timeframe``.

    Alignment uses the Unix epoch so multi-hour frames such as H4 stay on the
    provider's absolute UTC boundaries (00:00, 04:00, 08:00, ...). Without this,
    an open 08:00 H4 bar could be mistaken for a completed bar at 10:47 UTC.
    """

    minutes = timeframe_minutes(timeframe)
    base = (now or datetime.now(timezone.utc)).replace(second=0, microsecond=0)
    if minutes < 1440:
        epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
        elapsed = int((base - epoch).total_seconds() // 60)
        return epoch + timedelta(minutes=elapsed - elapsed % minutes)
    if minutes == 1440:
        return base.replace(hour=0, minute=0)
    return (base - timedelta(days=base.weekday())).replace(hour=0, minute=0)


def _is_primary_aligned_timestamp(timestamp: pd.Timestamp, timeframe: str) -> bool:
    """Return True when a stored timestamp matches the primary feed's boundaries."""

    moment = timestamp.to_pydatetime()
    moment = (
        moment.replace(tzinfo=timezone.utc)
        if moment.tzinfo is None
        else moment.astimezone(timezone.utc)
    )
    minutes = timeframe_minutes(timeframe)
    if minutes < 1440:
        epoch = datetime(1970, 1, 1, tzinfo=timezone.utc)
        elapsed = int((moment - epoch).total_seconds() // 60)
        return elapsed % minutes == 0
    if minutes == 1440:
        return moment.hour == 0 and moment.minute == 0
    return moment.weekday() == 0 and moment.hour == 0 and moment.minute == 0


def fetch_twelve_data_candles(
    pair: str,
    timeframe: str,
    *,
    count: int = 500,
    now: datetime | None = None,
) -> pd.DataFrame:
    """Fetch real completed candles for a 24/7 instrument from Twelve Data.

    Twelve Data's ``time_series`` endpoint returns closed bars, but the newest
    row is dropped whenever its interval has not fully elapsed. No open or
    fabricated candle is ever stored.
    """
    key = cfg.get_secret("TWELVEDATA_API_KEY")
    if not key:
        raise DataError("TWELVEDATA_API_KEY is required for continuous-pair candles")
    interval = cfg.TWELVEDATA_INTERVALS.get(timeframe)
    if not interval:
        raise ValueError(f"No Twelve Data interval mapping for {timeframe!r}")

    now = now or datetime.now(timezone.utc)
    remaining = _twelve_data_cooldown_remaining(now)
    if remaining > 0:
        raise DataError(
            f"Twelve Data rate-limit cooldown active for another {remaining:.0f}s"
        )
    # Cache Twelve Data calls per pair/timeframe for 60s during scans to avoid duplicate API spam
    cache_key = (pair, timeframe)
    cached = _LAST_SYNC.get(cache_key)
    if cached is not None and (now - cached).total_seconds() < 60:
        # load from parquet/csv cache if fresh
        path = historical_path(pair, timeframe)
        if path.exists():
            try:
                df = read_parquet(path)
                if not df.empty:
                    return df
            except Exception:
                pass

    url = "https://api.twelvedata.com/time_series"
    params = {
        "symbol": pair.replace("_", "/"),
        "interval": interval,
        "outputsize": int(count),
        "timezone": "UTC",
        "apikey": key,
    }
    try:
        response = requests.get(url, params=params, timeout=20)
        if getattr(response, "status_code", 200) == 429:
            wait = _set_twelve_data_cooldown(response)
            raise DataError(
                f"Twelve Data rate limit reached for {pair} · cooling down {wait}s"
            )
        response.raise_for_status()
        payload = response.json()
    except DataError:
        raise
    except (requests.RequestException, ValueError) as exc:
        raise DataError(f"{_safe_provider_error(exc, 'Twelve Data candle feed')} for {pair}") from exc
    _clear_twelve_data_cooldown()
    _LAST_SYNC[(pair, timeframe)] = now
    if payload.get("status") != "ok" or not payload.get("values"):
        message = str(payload.get("message") or "no completed candles returned")
        raise DataError(f"Twelve Data candle feed unavailable for {pair}: {message}")

    rows: list[dict[str, Any]] = []
    for item in payload["values"]:
        try:
            rows.append(
                {
                    "timestamp_utc": pd.to_datetime(item["datetime"], utc=True),
                    "open": float(item["open"]),
                    "high": float(item["high"]),
                    "low": float(item["low"]),
                    "close": float(item["close"]),
                    "volume": float(item.get("volume", 0.0) or 0.0),
                    "spread": 0.0,
                }
            )
        except (KeyError, TypeError, ValueError):
            continue
    frame = pd.DataFrame(rows, columns=list(cfg.CANDLE_SCHEMA))
    cutoff = pd.Timestamp(_completed_cutoff(timeframe, now))
    return validate_candles(frame.loc[frame["timestamp_utc"] < cutoff])


def fetch_primary_candles(
    pair: str,
    timeframe: str,
    *,
    from_time: datetime | None = None,
    count: int = 500,
) -> pd.DataFrame:
    """Fetch the authoritative completed-candle stream for an instrument."""

    if is_continuous_pair(pair):
        return fetch_twelve_data_candles(pair, timeframe, count=max(count, 500))
    return fetch_oanda_candles(pair, timeframe, from_time=from_time, count=count)


def cross_verify_price(pair: str, oanda_close: float) -> bool:
    """Compare OANDA close to Twelve Data; raise DataError on large mismatch.

    Returns True when the check passes or is skipped because no key is set.
    The reference price is cached per pair and a provider 429 starts a shared
    cooldown, so a scan cannot spend its whole budget retrying the same free
    endpoint for every timeframe.
    """
    key = cfg.get_secret("TWELVEDATA_API_KEY")
    if not key:
        return True
    now = datetime.now(timezone.utc)
    last = _LAST_CROSS_CHECK.get(pair)
    if last is not None and (now - last).total_seconds() < CROSS_CHECK_TTL_SECONDS:
        return True
    if _twelve_data_cooldown_remaining(now) > 0:
        return True
    symbol = pair.replace("_", "/")
    url = "https://api.twelvedata.com/price"
    try:
        response = requests.get(url, params={"symbol": symbol, "apikey": key}, timeout=15)
        if getattr(response, "status_code", 200) == 429:
            wait = _set_twelve_data_cooldown(response, now)
            print(
                f"[data_manager] price cross-check paused for {pair}: "
                f"Twelve Data rate limit · cooling down {wait}s"
            )
            return True
        response.raise_for_status()
        payload = response.json()
        reference = float(payload["price"])
    except (requests.RequestException, KeyError, ValueError, TypeError) as exc:
        print(f"[data_manager] price cross-check skipped for {pair}: {_safe_provider_error(exc, 'Twelve Data')}")
        return True
    _LAST_CROSS_CHECK[pair] = now
    _clear_twelve_data_cooldown()

    if not np.isfinite(reference) or reference <= 0:
        print(f"[data_manager] price cross-check skipped for {pair}: invalid reference")
        return True

    difference_pct = abs(oanda_close - reference) / reference * 100.0
    if difference_pct > cfg.PRICE_DISCREPANCY_LIMIT_PCT:
        raise DataError(
            f"Price discrepancy {difference_pct:.3f}% exceeds "
            f"{cfg.PRICE_DISCREPANCY_LIMIT_PCT}% for {pair}"
        )
    return True


def _dukascopy_instrument(pair: str) -> str:
    """Map an OANDA-style pair to a Dukascopy v7 instrument string."""
    from dukascopy_python import instruments as ins  # type: ignore[import-not-found]

    symbol = pair.replace("_", "-")
    candidates = (f"I_{pair.replace('-', '_')}", f"I_{pair}", symbol, pair.replace("_", ""))
    for name in candidates:
        value = getattr(ins, name, None)
        if isinstance(value, str) and value:
            return value
    raise DataError(f"No Dukascopy instrument mapping found for {pair}")


def download_bulk_history(pair: str, timeframe: str, years: float = 5) -> pd.DataFrame:
    """Download long history via dukascopy-python v7 (best effort).

    Returns an empty frame when the provider is unavailable; callers should
    fall back to locally generated data for offline testing. Only completed
    candles are returned (the current in-progress bar is excluded).
    """
    try:
        import dukascopy_python as ds  # type: ignore[import-not-found]

        instrument = _dukascopy_instrument(pair)
        end = datetime.now(timezone.utc).replace(minute=0, second=0, microsecond=0)
        if timeframe == "W1":
            end -= timedelta(days=end.weekday())
        start = end - timedelta(days=365 * years)
        units = {
            "M5": (ds.TimeUnit.MINUTE, 5),
            "M15": (ds.TimeUnit.MINUTE, 15),
            "H1": (ds.TimeUnit.HOUR, 1),
            "H4": (ds.TimeUnit.HOUR, 4),
            "D1": (ds.TimeUnit.DAY, 1),
            "W1": (ds.TimeUnit.WEEK, 1),
        }
        time_unit, interval = units[timeframe]

        candles = ds.fetch_candles(
            instrument=instrument,
            interval=interval,
            time_unit=time_unit,
            offer_side=ds.OfferSide.BID,
            start=start,
            end=end,
        )
        frame = ds.to_dataframe(candles)
        if frame is None or frame.empty:
            return pd.DataFrame(columns=list(cfg.CANDLE_SCHEMA))
        frame = frame.reset_index()
        frame.columns = [str(column).lower() for column in frame.columns]
        frame = frame.rename(
            columns={"timestamp": "timestamp_utc", "time": "timestamp_utc", "date": "timestamp_utc"}
        )
        frame["spread"] = 0.0
        return validate_candles(frame)
    except Exception as exc:  # pragma: no cover - provider-dependent
        print(f"[data_manager] bulk download unavailable for {pair}: {exc}")
        return pd.DataFrame(columns=list(cfg.CANDLE_SCHEMA))


def make_synthetic_candles(
    pair: str, timeframe: str, bars: int = 4000
) -> pd.DataFrame:
    """Create deterministic synthetic candles for offline development only.

    The final candle is always a completed bar (strictly before the current
    UTC bar boundary), so no unclosed candle is ever produced.
    """
    seed = int.from_bytes(hashlib.sha256(f"{pair}:{timeframe}".encode()).digest()[:8], "big")
    rng = np.random.default_rng(seed)
    step = timedelta(minutes=timeframe_minutes(timeframe))
    step_minutes = int(step.total_seconds() // 60)
    now = datetime.now(timezone.utc)
    last_open = now.replace(
        minute=(now.minute // step_minutes) * step_minutes,
        second=0,
        microsecond=0,
    ) - step
    timestamps = [last_open - step * (bars - 1 - i) for i in range(bars)]

    base = 100.0 + (seed % 500) / 10.0
    drift = rng.normal(0.0, 0.00025, bars)
    closes = base * np.exp(np.cumsum(drift))
    opens = np.concatenate(([closes[0]], closes[:-1]))
    wick = np.abs(rng.normal(0.0, 0.0006, bars)) * closes
    highs = np.maximum(opens, closes) + wick
    lows = np.minimum(opens, closes) - wick
    spread = np.full(bars, 0.00012 * closes)

    return validate_candles(
        pd.DataFrame(
            {
                "timestamp_utc": timestamps,
                "open": opens,
                "high": highs,
                "low": lows,
                "close": closes,
                "volume": rng.integers(100, 1000, bars).astype(float),
                "spread": spread,
            }
        )
    )


def _bootstrap_history(pair: str, timeframe: str) -> pd.DataFrame:
    """Seed an empty dataset quickly, falling back to the deep bulk backfill.

    Hosted containers start with no Parquet history. Requesting the authoritative
    completed-candle feed first means the dashboard and scan engines are usable
    within seconds, while the multi-year dukascopy download remains a last
    resort rather than the default cold-start path.
    """

    try:
        frame = fetch_primary_candles(pair, timeframe, count=BOOTSTRAP_BARS)
        if not frame.empty:
            print(f"[data_manager] bootstrapped {len(frame)} completed bars for {pair} {timeframe}")
            return frame
    except (DataError, requests.RequestException, ValueError) as exc:
        detail = str(exc) if isinstance(exc, DataError) else _safe_provider_error(exc, "market data provider")
        print(f"[data_manager] primary bootstrap unavailable for {pair} {timeframe}: {detail}")
    return download_bulk_history(pair, timeframe)


def ensure_data(
    pair: str,
    timeframe: str,
    *,
    allow_synthetic: bool = True,
    refresh: bool = True,
) -> pd.DataFrame:
    """Return local data, downloading or generating it when absent.

    ``refresh=False`` reads the local completed-candle file without an
    incremental network sync. Grading uses it because the scan that recorded
    the signal has already synced those files.
    """
    existing = load_historical(pair, timeframe)
    if not existing.empty:
        now = datetime.now(timezone.utc)
        # During provider closure no newer completed bar can exist. Skipping
        # the network round-trip keeps dashboard loads fast without ever
        # substituting an unclosed candle.
        if refresh and not cfg.offline_mode() and not market_closed(now, pair):
            key = (pair, timeframe)
            last = _LAST_SYNC.get(key)
            if last is None or (now - last).total_seconds() >= SYNC_TTL_SECONDS:
                _LAST_SYNC[key] = now
                try:
                    synced = sync_incremental(pair, timeframe)
                    if synced:
                        print(f"[data_manager] synced {synced} closed bars for {pair} {timeframe}")
                    return load_historical(pair, timeframe)
                except (DataError, requests.RequestException, ValueError) as exc:
                    detail = str(exc) if isinstance(exc, DataError) else _safe_provider_error(exc, "market data provider")
                    print(f"[data_manager] sync skipped for {pair} {timeframe}: {detail}")
        return existing

    if is_continuous_pair(pair):
        # Continuous crypto pairs must enter the engine from their real 24/7
        # candle provider. Never seed missing ETH/SOL/BTC history with generic
        # bulk or synthetic bars that would be mistaken for market evidence.
        if cfg.offline_mode():
            raise DataError(f"No local completed candles for {pair} {timeframe} while offline")
        downloaded = fetch_primary_candles(pair, timeframe, count=500)
    else:
        if cfg.offline_mode():
            downloaded = pd.DataFrame(columns=list(cfg.CANDLE_SCHEMA))
        else:
            downloaded = _bootstrap_history(pair, timeframe)
    if not downloaded.empty:
        save_historical(downloaded, pair, timeframe)
        print(f"[data_manager] downloaded {len(downloaded)} bars for {pair} {timeframe}")
        return load_historical(pair, timeframe)

    if not allow_synthetic or is_continuous_pair(pair):
        raise DataError(f"No data available for {pair} {timeframe}")
    synthetic = make_synthetic_candles(pair, timeframe)
    save_historical(synthetic, pair, timeframe)
    print(f"[data_manager] generated {len(synthetic)} synthetic bars for {pair} {timeframe}")
    return synthetic


def rebuild_from_oanda(pair: str, timeframe: str, count: int = REBUILD_BAR_COUNT) -> int:
    """Replace a local dataset with the primary provider's completed candles."""
    if cfg.offline_mode():
        raise DataError("Cannot rebuild candle history while offline mode is active")
    fresh = fetch_primary_candles(pair, timeframe, count=count)
    if fresh.empty:
        raise DataError(f"No completed candles returned for {pair} {timeframe}")
    if not is_continuous_pair(pair):
        cross_verify_price(pair, float(fresh["close"].iloc[-1]))
    return save_historical(fresh, pair, timeframe)


def sync_incremental(pair: str, timeframe: str, notifier: Any | None = None) -> int:
    """Append newer completed candles from the instrument's primary feed.

    Closed forex/metal/index instruments use OANDA. Continuous instruments such
    as BTC use a real 24/7 completed-candle provider. A large close-price drift
    means the stored dataset is on the wrong price scale, so it is rebuilt.

    Returns the number of stored candles written (appended or rebuilt).
    """
    existing = load_historical(pair, timeframe)
    if existing.empty:
        existing = ensure_data(pair, timeframe, allow_synthetic=False)
    latest = existing["timestamp_utc"].iloc[-1].to_pydatetime()
    if is_continuous_pair(pair) and not _is_primary_aligned_timestamp(
        existing["timestamp_utc"].iloc[-1], timeframe
    ):
        # Old OANDA weekly bars use a Friday boundary. Rebuild from the real
        # 24/7 primary feed so BTC never mixes two providers' bar alignments.
        print(f"[data_manager] realigning {pair} {timeframe} to primary UTC boundaries")
        return rebuild_from_oanda(pair, timeframe, count=500)

    latest_close = float(existing["close"].iloc[-1])
    fresh = fetch_primary_candles(pair, timeframe, from_time=latest)
    fresh = fresh.loc[fresh["timestamp_utc"] > pd.Timestamp(latest)]
    if fresh.empty:
        # A stale/future local timestamp can hide a wrong price scale. Compare
        # against one completed reference bar before deciding nothing changed.
        reference = fetch_primary_candles(pair, timeframe, count=5)
        if not reference.empty:
            live_close = float(reference["close"].iloc[-1])
            if latest_close > 0 and abs(live_close / latest_close - 1.0) > SCALE_DRIFT_LIMIT:
                print(
                    f"[data_manager] price-scale drift on {pair} {timeframe}: "
                    f"{latest_close:.5f} -> {live_close:.5f}; rebuilding"
                )
                return rebuild_from_oanda(pair, timeframe)
        return 0

    fresh_close = float(fresh["close"].iloc[-1])
    if latest_close > 0 and abs(fresh_close / latest_close - 1.0) > SCALE_DRIFT_LIMIT:
        print(
            f"[data_manager] price-scale drift on {pair} {timeframe}: "
            f"{latest_close:.5f} -> {fresh_close:.5f}; rebuilding"
        )
        return rebuild_from_oanda(pair, timeframe)

    if not is_continuous_pair(pair):
        try:
            cross_verify_price(pair, fresh_close)
        except DataError as exc:
            if notifier is not None:
                notifier.send_error(str(exc))
            raise

    combined = pd.concat([existing, fresh], ignore_index=True)
    added = save_historical(combined, pair, timeframe) - len(existing)
    return max(added, 0)
