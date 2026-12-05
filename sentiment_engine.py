"""NLP-style news sentiment scoring for SokoSweep.

Uses Finnhub forex news and public RSS feeds. A lightweight financial lexicon
is used by default; VADER is used automatically if it is installed.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any, Iterable

import requests

import config as cfg

BULLISH_WORDS = {
    "bullish": 2.0,
    "strong": 1.0,
    "strength": 1.0,
    "hawkish": 1.5,
    "rate hike": 1.5,
    "higher rates": 1.5,
    "growth": 1.0,
    "surge": 1.5,
    "beat": 1.0,
    "recovery": 1.0,
    "optimism": 1.0,
    "gain": 0.8,
    "rise": 0.8,
    "upside": 0.8,
}
BEARISH_WORDS = {
    "bearish": -2.0,
    "weak": -1.0,
    "weakness": -1.0,
    "dovish": -1.5,
    "rate cut": -1.5,
    "recession": -2.0,
    "slump": -1.5,
    "miss": -1.0,
    "loss": -1.0,
    "fall": -0.8,
    "drop": -0.8,
    "lower": -0.8,
    "downside": -0.8,
}
CURRENCY_TERMS = {
    "USD": ("dollar", "fed", "united states", "us "),
    "EUR": ("euro", "ecb", "europe"),
    "GBP": ("pound", "boe", "sterling", "uk "),
    "JPY": ("yen", "boj", "japan"),
    "CHF": ("franc", "snb", "switzerland"),
    "AUD": ("aussie", "rba", "australia"),
    "ETH": ("ethereum", "ether"),
    "SOL": ("solana",),
}
RSS_FEEDS = (
    "https://www.investing.com/rss/news_25.rss",
    "https://www.forexfactory.com/rss.php",
)


@dataclass(frozen=True)
class Headline:
    """A timestamped news headline."""

    text: str
    published_utc: datetime


class SentimentError(RuntimeError):
    """Raised when a news provider fails unexpectedly."""


_HEADLINES_CACHE: tuple[float, list["Headline"]] | None = None
_HEADLINES_CACHE_SECONDS = 180.0


def _fetch_finnhub_news() -> list[Headline]:
    key = cfg.get_secret("FINNHUB_API_KEY")
    if not key:
        return []
    try:
        response = requests.get(
            "https://finnhub.io/api/v1/news",
            params={"category": "forex", "token": key},
            timeout=8,
        )
        response.raise_for_status()
        payload = response.json()
    except (requests.RequestException, ValueError) as exc:
        raise SentimentError(f"Finnhub news request failed: {exc}") from exc

    cutoff = datetime.now(timezone.utc) - timedelta(days=3)
    headlines: list[Headline] = []
    for item in payload if isinstance(payload, list) else []:
        text = str(item.get("headline", "")).strip()
        if not text:
            continue
        stamp = datetime.fromtimestamp(float(item.get("datetime", 0)), tz=timezone.utc)
        if stamp >= cutoff:
            headlines.append(Headline(text=text, published_utc=stamp))
    return headlines


def _fetch_rss_news() -> list[Headline]:
    headlines: list[Headline] = []
    try:
        import feedparser  # type: ignore[import-not-found]
    except ImportError:  # pragma: no cover - only when deps missing
        return headlines
    for url in RSS_FEEDS:
        try:  # pragma: no cover - network dependent
            feed = feedparser.parse(url)
            for entry in feed.entries[:20]:
                text = str(entry.get("title", "")).strip()
                if text:
                    headlines.append(Headline(text=text, published_utc=datetime.now(timezone.utc)))
        except Exception:
            continue
    return headlines


def collect_headlines() -> list[Headline]:
    """Collect recent headlines from all configured free sources."""
    global _HEADLINES_CACHE
    if cfg.offline_mode():
        return []
    now = time.monotonic()
    if _HEADLINES_CACHE is not None and now - _HEADLINES_CACHE[0] < _HEADLINES_CACHE_SECONDS:
        return list(_HEADLINES_CACHE[1])
    headlines: list[Headline] = []
    try:
        headlines.extend(_fetch_finnhub_news())
    except SentimentError as exc:
        print(f"[sentiment_engine] {exc}")
    headlines.extend(_fetch_rss_news())
    _HEADLINES_CACHE = (now, list(headlines))
    return headlines


def _relevant(headline: str, pair: str) -> bool:
    lowered = headline.lower()
    base, _, quote = pair.partition("_")
    terms = CURRENCY_TERMS.get(base, ()) + CURRENCY_TERMS.get(quote, ())
    return any(term in lowered for term in terms)


def _score_text(text: str) -> float:
    """Score one headline in the -1..+1 range."""
    lowered = text.lower()
    total = 0.0
    for word, weight in {**BULLISH_WORDS, **BEARISH_WORDS}.items():
        if word in lowered:
            total += weight
    try:  # pragma: no cover - optional dependency
        from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer  # type: ignore[import-not-found]

        total += SentimentIntensityAnalyzer().polarity_scores(text)["compound"] * 2.0
    except Exception:
        pass
    if total == 0.0:
        return 0.0
    import math

    return math.tanh(total / 3.0)


def sentiment_score(pair: str, headlines: Iterable[Headline] | None = None) -> float:
    """Return a 0-100 sentiment score for the pair (50 = neutral)."""
    items = list(headlines) if headlines is not None else collect_headlines()
    relevant = [item for item in items if _relevant(item.text, pair)]
    if not relevant:
        return 50.0
    average = sum(_score_text(item.text) for item in relevant) / len(relevant)
    return float(max(0.0, min(100.0, (average + 1.0) * 50.0)))


def sentiment_summary(pair: str) -> dict[str, Any]:
    """Return score plus the headlines used, for logging/debugging."""
    headlines = collect_headlines()
    relevant = [item.text for item in headlines if _relevant(item.text, pair)]
    return {
        "pair": pair,
        "score": sentiment_score(pair, headlines),
        "headline_count": len(relevant),
        "headlines": relevant[:5],
    }
