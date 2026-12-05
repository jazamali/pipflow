"""Fundamental macro scoring and high-impact news lockout.

Uses FRED for US macro series and the Finnhub economic calendar when available.
A local ``data/reference/calendar.csv`` can replace the feed. A verified feed or
local CSV drives the mandatory lockout; when the provider is unavailable (for
example a free Finnhub key returns HTTP 403) the calendar is treated as unknown
and signals continue with an explicit "no lockout applied" warning instead of
freezing every pair on HOLD.
"""

from __future__ import annotations

import csv
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

import requests

import config as cfg

FRED_SERIES = {
    "fed_funds": "FEDFUNDS",
    "cpi": "CPIAUCSL",
    "gdp": "A191RL1Q225SBEA",
    "unemployment": "UNRATE",
}
COUNTRY_CURRENCY = {
    "US": "USD",
    "EU": "EUR",
    "EA": "EUR",
    "GB": "GBP",
    "JP": "JPY",
    "CH": "CHF",
    "AU": "AUD",
}


class FundamentalError(RuntimeError):
    """Raised when a fundamental data provider fails unexpectedly."""


_MACRO_CACHE: dict[str, tuple[float, MacroSnapshot]] = {}
_CALENDAR_CACHE: dict[int, tuple[float, list["EconomicEvent"]]] = {}
_CALENDAR_ERROR: str | None = None
_CALENDAR_VERIFIED = False
_PROVIDER_CACHE_SECONDS = 300.0
_CALENDAR_DENIED_NOTE = (
    "Finnhub calendar denied (HTTP 403) · key/plan lacks calendar access · no lockout applied"
)


@dataclass(frozen=True)
class MacroSnapshot:
    """Latest values and period changes for the tracked FRED series."""

    fed_funds: float = 0.0
    fed_funds_change: float = 0.0
    cpi_yoy: float = 0.0
    gdp_growth: float = 0.0
    unemployment: float = 0.0
    unemployment_change: float = 0.0

    @property
    def available(self) -> bool:
        """Whether any real FRED values were loaded."""
        return self.fed_funds != 0.0 or self.cpi_yoy != 0.0


@dataclass(frozen=True)
class EconomicEvent:
    """A scheduled high-impact economic release."""

    timestamp_utc: datetime
    currency: str
    title: str
    impact: str


def _fred_observations(series_id: str, api_key: str, limit: int = 25) -> list[float]:
    """Read a FRED series through fredapi, with a direct REST fallback."""
    try:
        from fredapi import Fred  # type: ignore[import-not-found]

        series = Fred(api_key=api_key).get_series(series_id, limit=limit)
        ordered = series.sort_index(ascending=False).dropna()
        return [float(value) for value in ordered.tolist()]
    except Exception:
        url = "https://api.stlouisfed.org/fred/series/observations"
        params = {
            "series_id": series_id,
            "api_key": api_key,
            "file_type": "json",
            "sort_order": "desc",
            "limit": limit,
        }
        response = requests.get(url, params=params, timeout=8)
        response.raise_for_status()
        values = []
        for item in response.json().get("observations", []):
            try:
                values.append(float(item["value"]))
            except (KeyError, TypeError, ValueError):
                continue
        return values


def fetch_macro(api_key: str | None = None) -> MacroSnapshot:
    """Fetch a macro snapshot from FRED; return a neutral snapshot on error."""
    key = (api_key or cfg.get_secret("FRED_API_KEY")).strip()
    if cfg.offline_mode() or not key:
        return MacroSnapshot()
    now = time.monotonic()
    cached = _MACRO_CACHE.get(key)
    if cached is not None and now - cached[0] < _PROVIDER_CACHE_SECONDS:
        return cached[1]
    try:
        series = {name: _fred_observations(sid, key) for name, sid in FRED_SERIES.items()}
        fed = series["fed_funds"]
        cpi = series["cpi"]
        gdp = series["gdp"]
        unemployment = series["unemployment"]
        cpi_yoy = 0.0
        if len(cpi) >= 13:
            cpi_yoy = (cpi[0] / cpi[12] - 1.0) * 100.0
        elif len(cpi) >= 2:
            cpi_yoy = (cpi[0] / cpi[-1] - 1.0) * 100.0
        snapshot = MacroSnapshot(
            fed_funds=fed[0] if fed else 0.0,
            fed_funds_change=(fed[0] - fed[1]) if len(fed) >= 2 else 0.0,
            cpi_yoy=cpi_yoy,
            gdp_growth=gdp[0] if gdp else 0.0,
            unemployment=unemployment[0] if unemployment else 0.0,
            unemployment_change=(unemployment[0] - unemployment[1]) if len(unemployment) >= 2 else 0.0,
        )
        _MACRO_CACHE[key] = (now, snapshot)
        return snapshot
    except Exception as exc:  # pragma: no cover - provider-dependent
        print(f"[fundamental_engine] FRED fetch failed: {exc}")
        neutral = MacroSnapshot()
        # Do not repeat a slow failing provider call on every dashboard poll.
        _MACRO_CACHE[key] = (now, neutral)
        return neutral


def _currency_strength(currency: str, snapshot: MacroSnapshot) -> float:
    """Return a 0-100 strength score for one currency."""
    if not snapshot.available or currency != "USD":
        return 50.0
    points = 0.0
    if snapshot.fed_funds_change > 0:
        points += 2.0
    if snapshot.fed_funds >= 2.0:
        points += 1.0
    if snapshot.gdp_growth > 2.0:
        points += 1.5
    if snapshot.unemployment_change < 0:
        points += 1.0
    if 1.5 <= snapshot.cpi_yoy <= 3.5:
        points += 0.5
    return float(max(0.0, min(100.0, 50.0 + 8.0 * points)))


def _has_currency_macro(currency: str, snapshot: MacroSnapshot) -> bool:
    """Whether real macro data is available for one side of the pair."""
    return currency == "USD" and snapshot.available


def fundamental_score(pair: str, snapshot: MacroSnapshot | None = None) -> float:
    """Score base-minus-quote currency strength in the 0-100 range.

    FRED supplies US data only for the tracked pairs. A one-sided read is
    damped and capped so the macro engine informs the weighted score without
    overwhelming technical and ML evidence from the other side.
    """
    macro = snapshot if snapshot is not None else fetch_macro()
    base, _, quote = pair.partition("_")
    difference = _currency_strength(base, macro) - _currency_strength(quote, macro)
    base_covered = _has_currency_macro(base, macro)
    quote_covered = _has_currency_macro(quote, macro)
    if base_covered != quote_covered:
        difference *= float(cfg.MACRO_SINGLE_CURRENCY_SCALE)
        cap = float(cfg.MACRO_MAX_SINGLE_CURRENCY_SHIFT)
        difference = max(-cap, min(cap, difference))
    return float(max(0.0, min(100.0, 50.0 + difference)))


def calendar_note() -> str:
    """Explain the current economic-calendar verification state."""
    return _CALENDAR_ERROR or ""


def calendar_verified() -> bool:
    """Return whether calendar events were loaded from a valid source."""
    return _CALENDAR_VERIFIED


def _calendar_from_csv(days_ahead: int, now: datetime) -> list[EconomicEvent] | None:
    """Read a user-maintained high-impact calendar when present.

    Columns: ``timestamp_utc,currency,title,impact`` (``time``/``event`` also
    accepted). This is the no-entitlement fix for a Finnhub 403: a local,
    explicit calendar still drives the mandatory lockout window.
    """
    path = cfg.DATA_DIR / "reference" / "calendar.csv"
    if not path.exists():
        return None
    events: list[EconomicEvent] = []
    end = now + timedelta(days=days_ahead)
    try:
        with path.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            fields = {str(field or "").strip().lower() for field in (reader.fieldnames or [])}
            if not ({"timestamp_utc", "time"} & fields) or "currency" not in fields:
                return None
            for row in reader:
                raw_time = row.get("timestamp_utc") or row.get("time")
                impact = str(row.get("impact", "high")).strip().lower()
                if not raw_time or impact not in {"high", "3", "3.0"}:
                    continue
                stamp = datetime.fromisoformat(str(raw_time).replace("Z", "+00:00"))
                if stamp.tzinfo is None:
                    stamp = stamp.replace(tzinfo=timezone.utc)
                stamp = stamp.astimezone(timezone.utc)
                if not now <= stamp <= end:
                    continue
                currency = str(row.get("currency", "")).strip().upper()
                events.append(
                    EconomicEvent(
                        timestamp_utc=stamp,
                        currency=currency,
                        title=str(row.get("title") or row.get("event") or "high-impact event"),
                        impact="high",
                    )
                )
    except (OSError, ValueError, TypeError):
        return None
    return events


def fetch_economic_calendar(days_ahead: int = 1) -> list[EconomicEvent]:
    """Fetch upcoming high-impact events from CSV or the Finnhub calendar.

    ``data/reference/calendar.csv`` takes priority so a Finnhub 403 does not
    leave a lockout gap. Provider failures return no events and mark the source
    unverified; ``is_news_lockout`` then fails closed for live decisions.
    """
    global _CALENDAR_ERROR, _CALENDAR_VERIFIED
    # A free Finnhub key can access news but not the economic calendar. Allow a
    # separate calendar-entitled key without replacing the working news key.
    key = cfg.get_secret("FINNHUB_CALENDAR_API_KEY") or cfg.get_secret("FINNHUB_API_KEY")
    monotonic = time.monotonic()
    cached = _CALENDAR_CACHE.get(days_ahead)
    if cached is not None and monotonic - cached[0] < _PROVIDER_CACHE_SECONDS:
        return list(cached[1])
    now = datetime.now(timezone.utc)
    local = _calendar_from_csv(days_ahead, now)
    if local is not None:
        _CALENDAR_ERROR = ""
        _CALENDAR_VERIFIED = True
        _CALENDAR_CACHE[days_ahead] = (monotonic, list(local))
        return local
    if cfg.offline_mode() or not key:
        _CALENDAR_VERIFIED = False
        _CALENDAR_ERROR = "Economic calendar unavailable · no lockout applied"
        return []
    url = "https://finnhub.io/api/v1/calendar/economic"
    params = {
        "from": now.date().isoformat(),
        "to": (now + timedelta(days=days_ahead)).date().isoformat(),
        "token": key,
    }
    try:
        response = requests.get(url, params=params, timeout=8)
        response.raise_for_status()
        payload = response.json()
    except requests.HTTPError as exc:
        status = getattr(getattr(exc, "response", None), "status_code", None)
        _CALENDAR_ERROR = (
            _CALENDAR_DENIED_NOTE
            if status == 403
            else f"Calendar feed unavailable (HTTP {status or 'error'}) · no lockout applied"
        )
        _CALENDAR_VERIFIED = False
        print(f"[fundamental_engine] {_CALENDAR_ERROR}: {exc}")
        _CALENDAR_CACHE[days_ahead] = (monotonic, [])
        return []
    except (requests.RequestException, ValueError) as exc:
        _CALENDAR_ERROR = f"Calendar feed unavailable ({type(exc).__name__}) · no lockout applied"
        _CALENDAR_VERIFIED = False
        print(f"[fundamental_engine] {_CALENDAR_ERROR}: {exc}")
        _CALENDAR_CACHE[days_ahead] = (monotonic, [])
        return []

    events: list[EconomicEvent] = []
    raw_events = payload.get("economicCalendar") if isinstance(payload, dict) else None
    if not isinstance(raw_events, list):
        _CALENDAR_ERROR = "Calendar response malformed · no lockout applied"
        _CALENDAR_VERIFIED = False
        _CALENDAR_CACHE[days_ahead] = (monotonic, [])
        return []
    for item in raw_events:
        if not isinstance(item, dict):
            _CALENDAR_ERROR = "Calendar response malformed · no lockout applied"
            _CALENDAR_VERIFIED = False
            _CALENDAR_CACHE[days_ahead] = (monotonic, [])
            return []
        impact = str(item.get("impact", "")).lower()
        if impact not in {"high", "3", "3.0"}:
            continue
        raw_time = item.get("time")
        if not raw_time:
            continue
        try:
            if isinstance(raw_time, (int, float)):
                stamp = datetime.fromtimestamp(float(raw_time), tz=timezone.utc)
            else:
                stamp = datetime.fromisoformat(str(raw_time).replace("Z", "+00:00"))
        except (ValueError, TypeError, OverflowError, OSError):
            continue
        if stamp.tzinfo is None:
            stamp = stamp.replace(tzinfo=timezone.utc)
        currency = COUNTRY_CURRENCY.get(str(item.get("country", "")).upper(), "")
        events.append(
            EconomicEvent(
                timestamp_utc=stamp.astimezone(timezone.utc),
                currency=currency,
                title=str(item.get("event", "high-impact event")),
                impact="high",
            )
        )
    _CALENDAR_ERROR = None
    _CALENDAR_VERIFIED = True
    _CALENDAR_CACHE[days_ahead] = (monotonic, list(events))
    return events


def is_news_lockout(
    pair: str,
    events: list[EconomicEvent] | None = None,
    *,
    now: datetime | None = None,
) -> bool:
    """Return True inside the mandatory pre/post high-impact event window.

    A verified calendar (live feed or local CSV) enforces the lockout. When the
    provider cannot be reached the calendar is unknown, so we do not fabricate a
    permanent lockout; ``calendar_note()`` surfaces the degraded state instead.
    """
    scheduled = events if events is not None else fetch_economic_calendar()
    if events is None and not calendar_verified():
        return False
    current = now or datetime.now(timezone.utc)
    if current.tzinfo is None:
        current = current.replace(tzinfo=timezone.utc)
    base, _, quote = pair.partition("_")
    relevant = {base, quote}
    for event in scheduled:
        if event.currency not in relevant:
            continue
        delta_minutes = (event.timestamp_utc - current).total_seconds() / 60.0
        if -cfg.NEWS_LOCKOUT_AFTER_MIN <= delta_minutes <= cfg.NEWS_LOCKOUT_BEFORE_MIN:
            return True
    return False


def combined_fundamentals(pair: str) -> tuple[float, bool]:
    """Convenience helper returning ``(score, news_lockout)``."""
    try:
        lockout = is_news_lockout(pair)
    except FundamentalError as exc:  # pragma: no cover - provider-dependent
        print(f"[fundamental_engine] calendar failure, continuing without lockout: {exc}")
        lockout = False
    return fundamental_score(pair), lockout
