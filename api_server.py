"""Lightweight JSON bridge between SokoSweep and the React dashboard.

No third-party web framework is required. Start it with::

    ./venv/bin/python api_server.py --port 8000

Endpoints (CORS restricted to local development origins; Vite proxies ``/api``):

* ``GET /api/health``
* ``GET /api/config``
* ``GET /api/analysis?pair=XAU_USD&timeframe=M15&bias_timeframe=H4&style=auto``
* ``GET /api/signals?style=auto&bias_timeframe=H1``
* ``GET /api/candles?pair=EUR_USD&timeframe=M5&limit=200``
* ``GET /api/performance``
* ``GET /api/signal-review?limit=200``
* ``GET /api/insights?pair=...&timeframe=M15&bias_timeframe=H1&style=...``
* ``GET /api/system``
* ``GET /api/automation?style=auto``
"""

from __future__ import annotations

import argparse
import json
import mimetypes
import os
import secrets
import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlparse

import numpy as np
import pandas as pd

import bias_engine as bias
import config as cfg
import data_manager as data
import main as orchestrator
import performance_tracker as tracker
import signal_review

_CACHE: dict[str, tuple[float, Any]] = {}
_CACHE_TTL_SECONDS = 10.0
_CACHE_LOCK = threading.Lock()
_CACHE_CONDITION = threading.Condition(_CACHE_LOCK)
_CACHE_KEY_LOCKS: dict[str, threading.Lock] = {}
_REFRESHING: set[str] = set()
_NO_EMPTY = object()
_HIGH_TIMEFRAME_WARM_SECONDS = 900.0
_MARKET_SYNC_WORKERS = 4
_SIGNAL_WARM_WORKERS = 8
_LAST_DATA_WARM: dict[tuple[str, str], float] = {}
START_TIME = time.monotonic()


def _next_snapshot_run(now: datetime) -> datetime:
    """Return the next four-hourly UTC snapshot slot (minute 7)."""
    candidate = now.replace(minute=7, second=0, microsecond=0)
    if candidate <= now:
        candidate += timedelta(hours=1)
    candidate += timedelta(hours=(-candidate.hour) % 4)
    return candidate


def _key_lock(key: str) -> threading.Lock:
    """Return a single-flight lock so parallel polls share one build."""
    with _CACHE_LOCK:
        lock = _CACHE_KEY_LOCKS.get(key)
        if lock is None:
            lock = threading.Lock()
            _CACHE_KEY_LOCKS[key] = lock
        return lock


def _cached(key: str, builder: Any, ttl: float = _CACHE_TTL_SECONDS) -> Any:
    """Return a cached payload, building each key at most once at a time."""
    hit = _CACHE.get(key)
    now = time.monotonic()
    if hit is not None and now - hit[0] < ttl:
        return hit[1]
    with _key_lock(key):
        hit = _CACHE.get(key)
        now = time.monotonic()
        if hit is not None and now - hit[0] < ttl:
            return hit[1]
        value = builder()
        _CACHE[key] = (time.monotonic(), value)
        return value


_SIGNALS_CACHE_FILE = cfg.DATA_DIR / "cache" / "signals.json"
_SIGNAL_FILES_DIR: Path = cfg.DATA_DIR / "signals"
# Bump when the lightweight signal row shape changes so stale caches are not
# served with missing fields after an upgrade.
_SIGNALS_CACHE_SCHEMA = 8


def _persist_signals_cache(key: str, value: Any) -> None:
    """Keep the last scan on disk so a restart never blocks the dashboard."""
    if not key.startswith("signals:") or not isinstance(value, list) or not value:
        return
    try:  # pragma: no cover - best-effort disk cache
        _SIGNALS_CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        temp = _SIGNALS_CACHE_FILE.with_name(f"{_SIGNALS_CACHE_FILE.name}.tmp")
        temp.write_text(
            json.dumps(
                {
                    "schema": _SIGNALS_CACHE_SCHEMA,
                    "key": key,
                    "saved_at": datetime.now(timezone.utc).isoformat(),
                    "value": value,
                },
                default=_json_default,
            ),
            encoding="utf-8",
        )
        temp.replace(_SIGNALS_CACHE_FILE)
    except Exception:
        pass


def _restore_signals_cache() -> bool:
    """Load the persisted scan as stale data that refreshes in the background."""
    try:  # pragma: no cover - best-effort disk cache
        payload = json.loads(_SIGNALS_CACHE_FILE.read_text(encoding="utf-8"))
        if int(payload.get("schema", 0)) != _SIGNALS_CACHE_SCHEMA:
            return False
        key = str(payload["key"])
        value = payload.get("value")
        if not key.startswith("signals:") or not isinstance(value, list) or not value:
            return False
        # Mark it stale so the first poll returns instantly and starts a rebuild.
        _CACHE[key] = (time.monotonic() - 3600.0, value)
        return True
    except Exception:
        return False


def _finish_cache(key: str, value: Any | None = None) -> None:
    """Store a refreshed value, release the key and wake waiting requests."""
    with _CACHE_CONDITION:
        if value is not None:
            _CACHE[key] = (time.monotonic(), value)
        _REFRESHING.discard(key)
        _CACHE_CONDITION.notify_all()
    if value is not None:
        _persist_signals_cache(key, value)


def _start_cache_refresh(key: str, builder: Any, ttl: float) -> None:
    """Rebuild stale dashboard data off the request path."""

    def refresh() -> None:
        try:
            _finish_cache(key, builder())
        except Exception:  # pragma: no cover - background diagnostics only
            _finish_cache(key)

    threading.Thread(target=refresh, name=f"cache:{key}", daemon=True).start()


def _cached_stale(
    key: str, builder: Any, ttl: float = _CACHE_TTL_SECONDS, empty: Any = _NO_EMPTY
) -> Any:
    """Serve stale data instantly while refreshing it in the background.

    This keeps wide scans, analysis and automation status from blocking
    dashboard polls. ``empty`` is only returned for list endpoints that can
    tolerate a transient empty result; dict endpoints rebuild synchronously.
    """
    with _CACHE_CONDITION:
        now = time.monotonic()
        hit = _CACHE.get(key)
        if hit is not None and now - hit[0] < ttl:
            return hit[1]
        if hit is not None:
            if key not in _REFRESHING:
                _REFRESHING.add(key)
                _start_cache_refresh(key, builder, ttl)
            return hit[1]
        if key in _REFRESHING:
            if empty is not _NO_EMPTY:
                return empty
            _CACHE_CONDITION.wait(timeout=90.0)
            hit = _CACHE.get(key)
            if hit is not None:
                return hit[1]
        if hit is None and empty is not _NO_EMPTY:
            if key not in _REFRESHING:
                _REFRESHING.add(key)
                _start_cache_refresh(key, builder, ttl)
            return empty
        _REFRESHING.add(key)
    try:
        value = builder()
    except Exception:
        _finish_cache(key)
        raise
    _finish_cache(key, value)
    return value


def _json_default(value: Any) -> Any:
    """Convert pandas/numpy values into JSON-safe primitives."""
    if isinstance(value, (pd.Timestamp, datetime)):
        return value.isoformat()
    if isinstance(value, np.integer):
        return int(value)
    if isinstance(value, np.floating):
        return float(value)
    if isinstance(value, np.bool_):
        return bool(value)
    return str(value)


def _candles_payload(pair: str, timeframe: str, limit: int) -> list[dict[str, Any]]:
    frame = data.ensure_data(pair, timeframe).tail(limit)
    return json.loads(frame.to_json(orient="records", date_format="iso"))


def _role_timeframe(value: str | None, allowed: tuple[str, ...], default: str) -> str:
    """Return a validated role timeframe, falling back to the safe default."""
    return value if value in allowed else default


def _int_query(
    query: dict[str, str], name: str, default: int, minimum: int, maximum: int
) -> int:
    """Parse a bounded integer query parameter, rejecting malformed input."""
    raw = query.get(name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be an integer") from exc
    if value < minimum or value > maximum:
        raise ValueError(f"{name} must be between {minimum} and {maximum}")
    return value


def analysis_payload(
    pair: str,
    timeframe: str,
    style: str,
    no_news: bool,
    bias_timeframe: str = cfg.DEFAULT_BIAS_TIMEFRAME,
    analysis_timeframe: str = cfg.DEFAULT_ANALYSIS_TIMEFRAME,
) -> dict[str, Any]:
    """Build the complete signal + analysis + chart payload for one asset."""
    bias_timeframe = _role_timeframe(bias_timeframe, cfg.BIAS_TIMEFRAMES, cfg.DEFAULT_BIAS_TIMEFRAME)
    analysis_timeframe = _role_timeframe(
        analysis_timeframe, cfg.ANALYSIS_TIMEFRAMES, cfg.DEFAULT_ANALYSIS_TIMEFRAME
    )
    result, report = orchestrator._build_analysis(
        pair, timeframe, analysis_timeframe, bias_timeframe, style, no_news=no_news
    )
    probabilities = report["probabilities"]
    final = dict(report.get("final_decision") or {})
    decision_signal = str(final.get("signal") or result.signal)
    actionable = bool(final.get("actionable", result.should_trade))
    explanation = _model_explanation(
        report.get("model"), probabilities, decision_signal, actionable
    )
    return {
        "pair": pair,
        "label": cfg.ASSET_LABELS.get(pair, pair),
        "timeframe": timeframe,
        "entry_timeframe": timeframe,
        "analysis_timeframe": analysis_timeframe,
        "bias_timeframe": bias_timeframe,
        "timeframe_labels": cfg.TIMEFRAME_LABELS,
        "style": report["style"],
        "engine": report.get("engine"),
        "style_mode": "agent",
        "phase": report["phase"],
        "signal": result.signal,
        "should_trade": bool(result.should_trade),
        "score": float(result.score),
        "technical": float(report["score"]),
        "fundamental": float(report["fundamental"]),
        "sentiment": float(report["sentiment"]),
        "adx": float(report["adx"]),
        "news_lockout": bool(report["news_lockout"]),
        "indicators": {
            key: float(np.nan_to_num(value, nan=0.0, posinf=0.0, neginf=0.0))
            for key, value in report.get("indicators", {}).items()
        },
        "risk": {
            "sl_atr": float(report["sl_atr"]),
            "tp_atr": float(report["tp_atr"]),
            "max_hold_bars": int(report["max_hold_bars"]),
            "sl_points": float(report.get("risk", {}).get("sl_points", 0.0)),
            "sl_eu_pips": float(report.get("risk", {}).get("sl_eu_pips", 0.0)),
            "sl_pips": float(report.get("risk", {}).get("sl_pips", 0.0)),
            "sl_pips_display": float(report.get("risk", {}).get("sl_pips_display", report.get("risk", {}).get("sl_pips", 0.0))),
            "tp_pips_display": float(report.get("risk", {}).get("tp_pips_display", report.get("risk", {}).get("sl_pips", 0.0) * cfg.MIN_RISK_REWARD)),
            "pip_size_display": float(report.get("risk", {}).get("pip_size_display", report.get("risk", {}).get("pip_size", 0.0))),
            "display_unit": str(report.get("risk", {}).get("display_unit", "points")),
            "risk_reward": float(report.get("risk", {}).get("risk_reward", 0.0)),
            "normalization": report.get("risk", {}).get("normalization", ""),
        },
        "probabilities": {key: float(value) for key, value in probabilities.items()},
        **explanation,
        "reasons": list(result.reasons),
        "final_decision": report.get("final_decision"),
        "analysis": report["analysis"],
        "candles": _candles_payload(pair, timeframe, int(cfg.READ_LOOKBACK_BARS)),
        "dxy_reference": bias.reference_series("DXY"),
        "recommended_setup": None,
        "server_time": datetime.now(timezone.utc).isoformat(),
    }
    try:
        for row in signals_payload(cfg.DEFAULT_AGENT_STYLE, False, cfg.DEFAULT_BIAS_TIMEFRAME):
            if isinstance(row, dict) and row.get("pair") == pair:
                payload["recommended_setup"] = row.get("recommended_setup")
                break
    except Exception:
        pass
    return payload


def _signal_row(
    pair: str,
    timeframe: str,
    style: str,
    no_news: bool,
    bias_timeframe: str,
) -> dict[str, Any]:
    """Build one lightweight signal row, caching its full analysis payload."""

    try:
        cached = _cached(
            f"analysis:{pair}:{timeframe}:{style}:{no_news}:{bias_timeframe}",
            lambda: analysis_payload(
                pair, timeframe, style, no_news, bias_timeframe=bias_timeframe
            ),
        )
    except Exception as exc:  # keep other assets available
        return {"pair": pair, "timeframe": timeframe, "error": str(exc)}
    # Copy before trimming: the cached analysis payload still serves the chart
    # endpoint and must keep its candles.
    payload = dict(cached)
    payload.pop("candles", None)
    # The watchlist only renders summary fields. Keep the multi-megabyte
    # analysis/candles payload on /api/analysis and /api/insights instead of
    # shipping it 24 times in the scan response.
    payload.pop("analysis", None)
    payload.pop("dxy_reference", None)
    analysis = cached["analysis"]
    payload["take_profit_levels"] = analysis.get("take_profit_ladder") or []
    # Keep the snapshot useful for the hosted Worker without copying the full
    # candle/indicator payload into every pair-timeframe row. These compact
    # completed-candle fields power the POI and explanation panels offline.
    payload["analysis"] = {
        key: analysis.get(key)
        for key in (
            "bias", "confidence", "trend", "trendline", "liquidity_state", "phase",
            "pois", "entry_poi_confirmed", "entry_poi", "entry_basis",
            "price_age_minutes", "freshness_status", "freshness_warning",
            "reference_only", "reference_plan",
        )
        if key in analysis
    }
    payload.update(
        {
            "bias": analysis["bias"],
            "confidence": analysis["confidence"],
            "liquidity_state": analysis["liquidity_state"],
            "trend": analysis["trend"],
            "entry": analysis["entry"],
            "stop_loss": analysis["stop_loss"],
            "take_profit": analysis["take_profit"],
            "reference_plan": analysis.get("reference_plan"),
            "reference_only": bool(analysis.get("reference_only")),
            "price": analysis.get("market_reference"),
            "reference_ts": analysis.get("market_reference_time"),
            "price_age_minutes": analysis.get("price_age_minutes"),
            "adx": payload["adx"],
            "news_lockout": payload["news_lockout"],
            "final_decision": payload.get("final_decision"),
        }
    )
    return payload


def _write_signal_files(rows: list[dict[str, Any]], recommended: dict[str, dict[str, Any]]) -> None:
    """Persist scan snapshots and valid actionable setups for offline review."""
    try:
        _SIGNAL_FILES_DIR.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).isoformat()
        valid = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            fd = dict(row.get("final_decision") or {})
            if not fd.get("actionable"):
                continue
            valid.append({
                "pair": row.get("pair"), "label": row.get("label"),
                "timeframe": row.get("timeframe"), "bias_timeframe": row.get("bias_timeframe"),
                "signal": fd.get("signal"), "proposed_signal": fd.get("proposed_signal"),
                "score": row.get("score"),
                "style": (row.get("analysis") or {}).get("style") if isinstance(row.get("analysis"), dict) else row.get("style"),
                "setup_grade": fd.get("setup_grade"),
                "entry": row.get("entry"), "stop_loss": row.get("stop_loss"), "take_profit": row.get("take_profit"),
                "risk_reward": row.get("risk_reward"),
                "reasons": row.get("reasons", []), "failed_gates": fd.get("failed_gates", []),
                "hold_reason": fd.get("hold_reason"),
            })
        payload = {"generated_at": stamp, "reference_only": True, "final_authority": "finalize_decision()",
                   "recommended_by_pair": recommended, "valid_signals": valid, "scan_rows": rows}
        (_SIGNAL_FILES_DIR / "latest_scan.json").write_text(json.dumps(payload, default=_json_default), encoding="utf-8")
        (_SIGNAL_FILES_DIR / "valid_signals.json").write_text(
            json.dumps({"generated_at": stamp, "valid_signals": valid, "recommended_by_pair": recommended}, default=_json_default),
            encoding="utf-8")
        if valid:
            with (_SIGNAL_FILES_DIR / "valid_signals_history.jsonl").open("a", encoding="utf-8") as fh:
                for item in valid:
                    fh.write(json.dumps({"generated_at": stamp, **item}, default=_json_default) + "\n")
    except Exception:
        pass


def _pick_recommended_setups(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Pick the best setup per pair so beginners don't pick timeframes.

    Priority: actionable final decision > non-HOLD proposed with fewer failed
    gates > highest score. This is a presentation aid; finalize_decision()
    remains the sole authority for each row.
    """
    best: dict[str, dict[str, Any]] = {}
    for row in rows:
        if not isinstance(row, dict) or row.get("error"):
            continue
        pair = str(row.get("pair") or "")
        if not pair:
            continue
        fd = row.get("final_decision") or {}
        signal = str(fd.get("signal") or row.get("signal") or "HOLD")
        actionable = bool(fd.get("actionable"))
        proposed = str(fd.get("proposed_signal") or signal)
        failed = fd.get("failed_gates") or []
        failed_n = len(failed) if isinstance(failed, list) else 99
        score = float(row.get("score") or 0.0)
        # rank: actionable first, then directional proposal closeness, then score
        rank = (
            1 if actionable else 0,
            1 if proposed in {"BUY", "SELL"} else 0,
            -failed_n,
            score if proposed == "BUY" else (100.0 - score) if proposed == "SELL" else score,
        )
        prev = best.get(pair)
        if prev is None or rank > prev["_rank"]:
            best[pair] = {
                "_rank": rank,
                "pair": pair,
                "timeframe": row.get("timeframe"),
                "bias_timeframe": row.get("bias_timeframe"),
                "signal": signal,
                "proposed_signal": proposed,
                "actionable": actionable,
                "score": score,
                "style": (row.get("analysis") or {}).get("style") if isinstance(row.get("analysis"), dict) else row.get("style"),
                "failed_gates": failed,
                "hold_reason": fd.get("hold_reason"),
                "setup_grade": fd.get("setup_grade"),
                "bias": row.get("bias"),
                "entry": row.get("entry"),
                "stop_loss": row.get("stop_loss"),
                "take_profit": row.get("take_profit"),
                "risk_reward": row.get("risk_reward"),
                "summary": fd.get("summary"),
            }
    for v in best.values():
        v.pop("_rank", None)
    return best


def _build_signals_payload(
    style: str, no_news: bool, bias_timeframe: str = cfg.DEFAULT_BIAS_TIMEFRAME,
    *, include_bias_alternatives: bool = True,
) -> list[dict[str, Any]]:
    """Build lightweight signals for every configured pair/timeframe."""

    bias_timeframe = _role_timeframe(bias_timeframe, cfg.BIAS_TIMEFRAMES, cfg.DEFAULT_BIAS_TIMEFRAME)
    jobs = [(pair, timeframe) for pair in cfg.PAIRS for timeframe in cfg.SCAN_TIMEFRAMES]
    with ThreadPoolExecutor(max_workers=_SIGNAL_WARM_WORKERS) as pool:
        futures = [
            pool.submit(_signal_row, pair, timeframe, style, no_news, bias_timeframe)
            for pair, timeframe in jobs
        ]
        rows = [future.result() for future in futures]
    # Attach system-recommended setup per pair so beginners don't need to pick TFs.
    # We also check alternate bias timeframes for pairs with no actionable setup.
    recommended = _pick_recommended_setups(rows)
    # For pairs without an actionable default-bias result, compare every
    # configured entry timeframe against every alternate bias timeframe.
    # Only finalized candidates are considered; this does not relax any gate.
    if include_bias_alternatives:
        try:
            for pair in cfg.PAIRS:
                rec = recommended.get(pair, {})
                if rec.get("actionable"):
                    continue
                pair_rows = [r for r in rows if r.get("pair") == pair and not r.get("error")]
                if not pair_rows:
                    continue
                alternatives: list[dict[str, Any]] = []
                for entry_tf in cfg.SCAN_TIMEFRAMES:
                    for alt_bias in cfg.BIAS_TIMEFRAMES:
                        if alt_bias == bias_timeframe:
                            continue
                        try:
                            alt = _signal_row(pair, entry_tf, style, no_news, alt_bias)
                        except Exception:
                            continue
                        if isinstance(alt, dict) and not alt.get("error") and (alt.get("final_decision") or {}).get("actionable"):
                            alternatives.append(alt)
                if alternatives:
                    alternate_recommendations = _pick_recommended_setups(alternatives)
                    if pair in alternate_recommendations:
                        recommended[pair] = alternate_recommendations[pair]
        except Exception:
            pass
    for row in rows:
        if isinstance(row, dict):
            row["recommended_setup"] = recommended.get(str(row.get("pair") or ""))
    _write_signal_files(rows, recommended)
    return rows


def signals_payload(
    style: str, no_news: bool, bias_timeframe: str = cfg.DEFAULT_BIAS_TIMEFRAME
) -> list[dict[str, Any]]:
    """Return cached signals, refreshing a stale scan without blocking UI polls."""
    bias_timeframe = _role_timeframe(bias_timeframe, cfg.BIAS_TIMEFRAMES, cfg.DEFAULT_BIAS_TIMEFRAME)
    # No empty sentinel here: a first H4/D1/W1 request must build the scan and
    # return real rows, not cache a transient [] that looks like "no signals".
    return _cached_stale(
        f"signals:{style}:{no_news}:{bias_timeframe}",
        lambda: _build_signals_payload(style, no_news, bias_timeframe),
        10.0,
    )


def performance_payload() -> dict[str, Any]:
    """Return journal metrics plus recent closed trades for the Journal page."""
    trades = tracker.fetch_trades(limit=100)
    columns = [
        "id", "pair", "timeframe", "entry_ts", "exit_ts", "entry", "exit_price", "pnl", "result",
        "side", "units", "style", "setup_grade", "broker_trade_id", "features_json",
    ]
    records = json.loads(trades[columns].to_json(orient="records", date_format="iso")) if not trades.empty else []
    for record in records:
        try:
            record["snapshot"] = json.loads(str(record.pop("features_json") or "{}"))
        except (TypeError, ValueError):
            record["snapshot"] = {}
    return {"metrics": tracker.performance_metrics(), "trades": records}


def signal_review_payload(limit: int) -> dict[str, Any]:
    """Return matured signal grades without any execution side effect."""
    return signal_review.review_payload(limit=limit)


def _cached_analysis(
    pair: str,
    timeframe: str,
    style: str,
    no_news: bool,
    bias_timeframe: str = cfg.DEFAULT_BIAS_TIMEFRAME,
) -> dict[str, Any]:
    bias_timeframe = _role_timeframe(bias_timeframe, cfg.BIAS_TIMEFRAMES, cfg.DEFAULT_BIAS_TIMEFRAME)
    key = f"analysis:{pair}:{timeframe}:{style}:{no_news}:{bias_timeframe}"
    return _cached_stale(
        key, lambda: analysis_payload(pair, timeframe, style, no_news, bias_timeframe=bias_timeframe)
    )


def _as_percent(value: float) -> float:
    """Accept either 0-1 probabilities or 0-100 scores."""
    return float(value) * 100.0 if 0.0 <= float(value) <= 1.0 else float(value)


def _model_explanation(
    model_summary: dict[str, Any] | None,
    probabilities: dict[str, float],
    decision_signal: str,
    actionable: bool,
) -> dict[str, Any]:
    """Describe the advisory model's suggestion without changing the decision."""
    model = dict(model_summary or orchestrator.ml.model_summary(None))
    probability_pairs = {
        name: round(_as_percent(probabilities.get(name, 0.0)), 2)
        for name in ("BUY", "HOLD", "SELL")
    }
    ranked = sorted(probability_pairs.items(), key=lambda item: item[1], reverse=True)
    # Equal probabilities are a neutral HOLD suggestion, not an arbitrary BUY.
    suggested = ranked[0][0] if ranked[0][1] > ranked[1][1] + 1e-6 else "HOLD"
    confidence = probability_pairs[suggested]
    threshold = round(float(cfg.MIN_ML_PROBABILITY) * 100.0, 2)
    # The ML gate is directional, exactly like finalize_decision(): a confident
    # HOLD is not a passed BUY/SELL gate and must never read as actionable.
    directional = suggested in {"BUY", "SELL"}
    gate_passed = bool(directional and confidence >= threshold)
    return {
        "model": model,
        "model_feature_drivers": list(model.get("feature_drivers") or []),
        "model_decision": {
            "suggested": suggested,
            "confidence": confidence,
            "threshold": threshold,
            "validated": bool(model.get("validated")),
            "artifact_state": str(model.get("artifact_state") or "unknown"),
            "gate_passed": gate_passed,
            "used_in_final": bool(
                actionable and decision_signal == suggested and gate_passed
            ),
            "method": (
                "Highest out-of-fold calibrated class probability; "
                "ties return neutral HOLD."
            ),
            "note": (
                "Advisory only · finalize_decision() is the sole final authority."
                if not actionable or decision_signal != suggested
                else "Advisory agrees with the final actionable decision."
            ),
        },
    }


def insights_payload(
    pair: str,
    timeframe: str,
    style: str,
    no_news: bool,
    bias_timeframe: str = cfg.DEFAULT_BIAS_TIMEFRAME,
) -> dict[str, Any]:
    """Turn one analysis into actionable next-move intelligence for the UI."""
    payload = _cached_analysis(pair, timeframe, style, no_news, bias_timeframe)
    b, probabilities = payload["analysis"], payload["probabilities"]
    final = dict(payload.get("final_decision") or {})
    decision_signal = str(final.get("signal") or payload["signal"])
    actionable = bool(final.get("actionable", payload["should_trade"]))
    failed_gates = [str(gate) for gate in final.get("failed_gates", [])]
    final_summary = str(final.get("summary") or "").strip()
    style = str(payload.get("style") or "day")
    engine = dict(payload.get("engine") or {})
    # The playbook follows the final decision, not a single technical signal.
    bull = decision_signal == "BUY" and actionable
    bear = decision_signal == "SELL" and actionable
    buy_probability = _as_percent(probabilities.get("BUY", 0.0))
    sell_probability = _as_percent(probabilities.get("SELL", 0.0))
    hold_probability = _as_percent(probabilities.get("HOLD", 0.0))
    entry, stop, target = b["entry"], b["stop_loss"], b["take_profit"]
    entry_tf = cfg.TIMEFRAME_LABELS.get(timeframe, timeframe)

    if bull:
        next_move = {
            "title": "Follow the validated BUY setup",
            "summary": final_summary or f"{b['liquidity_state']} Bias is {b['bias']} at {b['confidence']:.0f}% confidence.",
            "trigger": f"Wait for a bullish body close near {entry if entry is not None else b['support']} on the {entry_tf} chart",
            "invalidation": f"Close below {stop if stop is not None else b['support']}",
            "target": f"{target if target is not None else b['resistance']}",
        }
    elif bear:
        next_move = {
            "title": "Follow the validated SELL setup",
            "summary": final_summary or f"{b['liquidity_state']} Bias is {b['bias']} at {b['confidence']:.0f}% confidence.",
            "trigger": f"Wait for a bearish body close near {entry if entry is not None else b['resistance']} on the {entry_tf} chart",
            "invalidation": f"Close above {stop if stop is not None else b['resistance']}",
            "target": f"{target if target is not None else b['support']}",
        }
    else:
        gate_note = ", ".join(failed_gates[:3]) or "2 agreeing higher-timeframe factors and a 2R plan"
        next_move = {
            "title": "Stand aside — the engine has not confirmed a trade",
            "summary": final_summary or f"{b['liquidity_state']} Phase is {payload['phase']}; no directional edge yet.",
            "trigger": f"Wait for {gate_note}",
            "invalidation": f"Recheck after the next completed {entry_tf} candle",
            "target": "No target until every required gate passes",
        }

    drivers = [
        {"label": "Technical / SMC", "value": round(float(payload["technical"]), 1),
         "weight": float(cfg.ENGINE_WEIGHTS["technical_smc"]), "detail": b["trend"]},
        {"label": "Fundamental", "value": round(float(payload["fundamental"]), 1),
         "weight": float(cfg.ENGINE_WEIGHTS["fundamental"]), "detail": "Macro rate and employment differential"},
        {"label": "Sentiment", "value": round(float(payload["sentiment"]), 1),
         "weight": float(cfg.ENGINE_WEIGHTS["sentiment"]), "detail": "Headline and feed polarity"},
        {"label": "ML conviction", "value": round(max(buy_probability, sell_probability, hold_probability), 1),
         "weight": 0.20, "detail": "Triple-barrier ensemble probability"},
        {"label": "Bias confidence", "value": round(float(b["confidence"]), 1),
         "weight": 0.15, "detail": f"DXY reference {b['reference_bias']}"},
        {"label": "Trend quality", "value": round(min(float(payload["adx"]) / 50.0 * 100.0, 100.0), 1),
         "weight": 0.10, "detail": f"ADX {float(payload['adx']):.1f}"},
    ]
    for driver in drivers:
        driver["impact"] = round(driver["value"] * driver["weight"], 1)

    # Mirror the exact gates used by the final decision so the UI never shows a
    # different verdict from a technical-only shortcut.
    checks = list(final.get("checks") or [])
    if not checks:
        checks = [
            {"label": "Score threshold", "required": True,
             "passed": float(payload["score"]) >= cfg.BUY_SCORE_THRESHOLD if bull
                       else float(payload["score"]) <= cfg.SELL_SCORE_THRESHOLD if bear else False,
             "detail": f"Score {float(payload['score']):.1f}"},
            {"label": "ML probability ≥ 60%", "required": True,
             "passed": max(buy_probability, sell_probability) >= cfg.MIN_ML_PROBABILITY * 100.0,
             "detail": f"BUY {buy_probability:.0f}% · SELL {sell_probability:.0f}%"},
            {"label": "Bias quality", "required": True,
             "passed": int(b.get("quality_factors") or 0) >= cfg.MIN_BIAS_FACTORS,
             "detail": f"{b.get('quality_bias', b['bias'])} · {b.get('quality_factors', 0)} factors"},
            {"label": "R:R ≥ 2:1", "required": True,
             "passed": float(b.get("risk_reward") or 0.0) >= cfg.MIN_RISK_REWARD,
             "detail": f"Planned {float(b.get('risk_reward') or 0.0):.2f}R"},
        ]

    scenarios = [
        {"name": "Bullish continuation", "probability": round(buy_probability, 1),
         "trigger": f"Close above {b['resistance']} after a bullish sweep", "invalidation": f"Loss of {b['support']}",
         "target": f"{target if bull else b['resistance']}", "detail": b["liquidity_state"]},
        {"name": "Bearish sweep", "probability": round(sell_probability, 1),
         "trigger": f"Close below {b['support']} after a bearish sweep", "invalidation": f"Reclaim of {b['resistance']}",
         "target": f"{target if bear else b['support']}", "detail": b["trend"]},
        {"name": "Range / no trade", "probability": round(hold_probability, 1),
         "trigger": f"Price stays between {b['support']} and {b['resistance']}", "invalidation": "ADX expansion above 25",
         "target": "Wait for liquidity sweep",
         "detail": ("Failed gates: " + ", ".join(failed_gates[:3])) if failed_gates else payload["phase"]},
    ]
    explanation = _model_explanation(
        payload.get("model"), probabilities, decision_signal, actionable
    )
    recommended = None
    try:
        for row in signals_payload(cfg.DEFAULT_AGENT_STYLE, False, cfg.DEFAULT_BIAS_TIMEFRAME):
            if isinstance(row, dict) and row.get("pair") == pair:
                recommended = row.get("recommended_setup")
                break
    except Exception:
        pass
    return {
        "pair": pair, "label": payload["label"], "timeframe": timeframe,
        "entry_timeframe": payload.get("entry_timeframe", timeframe),
        "analysis_timeframe": payload.get("analysis_timeframe", cfg.DEFAULT_ANALYSIS_TIMEFRAME),
        "bias_timeframe": payload.get("bias_timeframe", cfg.DEFAULT_BIAS_TIMEFRAME),
        "style": style, "style_mode": "agent", "engine": engine,
        "actionable": actionable, "decision_signal": decision_signal,
        "failed_gates": failed_gates,
        "generated_at": datetime.now(timezone.utc).isoformat(), "next_move": next_move,
        "final_decision": final or None,
        "recommended_setup": recommended,
        "drivers": drivers, "checks": checks, "scenarios": scenarios,
        "indicators": payload.get("indicators", {}),
        "pois": b["pois"],
        **explanation,
    }


def _newest_dataset(paths: list[Any]) -> tuple[float | None, str | None, str | None]:
    """Return age, pair and timeframe of the newest completed candle."""
    newest: pd.Timestamp | None = None
    source: tuple[str, str] | None = None
    for path in paths:
        try:
            frame = pd.read_parquet(path, columns=["timestamp_utc"])
            if frame.empty:
                continue
            stamp = pd.Timestamp(frame["timestamp_utc"].iloc[-1])
            stamp = (
                stamp.tz_localize("UTC") if stamp.tzinfo is None
                else stamp.tz_convert("UTC")
            )
            if newest is None or stamp > newest:
                newest = stamp
                stem = str(Path(path).stem)
                pair, _, timeframe = stem.rpartition("_")
                source = (pair, timeframe)
        except Exception:
            continue
    if newest is None:
        return None, None, None
    age = max(0.0, (datetime.now(timezone.utc) - newest.to_pydatetime()).total_seconds() / 60.0)
    return age, source[0] if source else None, source[1] if source else None


def system_payload() -> dict[str, Any]:
    """Report subsystem health for the animated System Health page."""
    datasets = list(cfg.HISTORICAL_DIR.glob("*.parquet")) + list(cfg.HISTORICAL_DIR.glob("*.csv"))
    age_minutes, newest_pair, newest_timeframe = _newest_dataset(
        list(cfg.HISTORICAL_DIR.glob("*.parquet"))
    )
    if age_minutes is None:
        newest = max((path.stat().st_mtime for path in datasets), default=None)
        age_minutes = (time.time() - newest) / 60.0 if newest else None
    models = list(cfg.MODELS_DIR.glob("*.joblib"))
    freshness = data.freshness_status(
        age_minutes, pair=newest_pair, timeframe=newest_timeframe
    )
    fresh = freshness["status"] == "fresh"
    expected = freshness["status"] in {"fresh", "market_closed"}
    data_score = 100.0 if fresh else 75.0 if freshness["status"] == "market_closed" else 45.0
    warning = str(freshness["warning"])
    services = [
        {"name": "API bridge", "status": "online", "score": 100.0,
         "detail": f"uptime {int(time.monotonic() - START_TIME)}s"},
        {"name": "Market data", "status": str(freshness["status"]), "score": data_score,
         "detail": (
             f"{len(datasets)} datasets · last completed candle {age_minutes:.0f}m old"
             if age_minutes is not None else "no datasets"
         ) + (f" · {warning}" if warning else "")},
        {"name": "ML ensemble", "status": "ready" if models else "training", "score": 100.0 if models else 55.0,
         "detail": f"{len(models)} model artifacts"},
        {"name": "Decision engine", "status": "armed", "score": 100.0, "detail": "weighted confluence + bias veto"},
        {"name": "Risk guards", "status": "armed", "score": 100.0, "detail": "1% risk · 3/8/15% circuit breakers"},
        {"name": "24/7 scheduler", "status": "armed", "score": 100.0, "detail": "scheduled completed-candle scan · 7 */4 * * * UTC"},
        {"name": "Notifications", "status": "ready", "score": 90.0, "detail": "browser alerts + Telegram bridge"},
    ]
    return {
        "status": "healthy" if expected and models else "degraded",
        "mode": "offline" if cfg.offline_mode() else "connected",
        "environment": cfg.oanda_environment(),
        "uptime_seconds": int(time.monotonic() - START_TIME),
        "freshness_minutes": round(age_minutes, 1) if age_minutes is not None else None,
        "freshness_status": str(freshness["status"]),
        "freshness_warning": warning,
        "market_closed": bool(freshness["market_closed"]),
        "datasets": len(datasets), "models": len(models), "services": services,
        "time": datetime.now(timezone.utc).isoformat(),
    }


def automation_payload(
    style: str, no_news: bool, bias_timeframe: str = cfg.DEFAULT_BIAS_TIMEFRAME
) -> dict[str, Any]:
    """Describe the unattended scan pipeline for the Automation page."""
    rows = signals_payload(style, no_news, bias_timeframe)
    actionable = [
        {key: row.get(key) for key in ("pair", "timeframe", "label", "signal", "score", "bias", "liquidity_state")}
        for row in rows if (row.get("final_decision") or {}).get("actionable", row.get("should_trade"))
    ]
    now = datetime.now(timezone.utc)
    next_run = _next_snapshot_run(now)
    return {
        "status": "armed", "mode": "offline" if cfg.offline_mode() else "connected",
        "environment": "practice", "execution": "disabled in dashboard",
        "schedule": {"expression": "7 */4 * * *", "cadence": "every 4 hours", "next_run": next_run.isoformat()},
        "coverage": {
            "pairs": len(cfg.PAIRS),
            "timeframes": len(cfg.SCAN_TIMEFRAMES),
            "scans": len(rows),
            "entry": [cfg.TIMEFRAME_LABELS[tf] for tf in cfg.ENTRY_TIMEFRAMES],
            "analysis": [cfg.TIMEFRAME_LABELS[tf] for tf in cfg.ANALYSIS_TIMEFRAMES],
            "bias": [cfg.TIMEFRAME_LABELS[tf] for tf in cfg.BIAS_TIMEFRAMES],
        },
        "alerts": {"browser": True, "telegram": bool(cfg.get_secret("TELEGRAM_BOT_TOKEN"))},
        "actionable": actionable,
        "kill_switches": [
            {"label": "Daily drawdown", "limit": cfg.DAILY_DRAWDOWN_LIMIT, "action": "pause 24h"},
            {"label": "Weekly drawdown", "limit": cfg.WEEKLY_DRAWDOWN_LIMIT, "action": "pause week"},
            {"label": "Total drawdown", "limit": cfg.TOTAL_DRAWDOWN_LIMIT, "action": "halt + alert"},
        ],
        "pipeline": [
            {"label": "History sync", "detail": "completed candles only"},
            {"label": "Feature build", "detail": "technical + SMC + bias evidence"},
            {"label": "ML inference", "detail": "LightGBM / XGBoost ensemble"},
            {"label": "Decision + veto", "detail": "tech + macro + sentiment + ML + HTF bias"},
            {"label": "Risk gate", "detail": "agent style + native SL points + 2R"},
            {"label": "Alert", "detail": "browser / Telegram"},
        ],
        "time": now.isoformat(),
    }


def automation_loading_payload(
    style: str, no_news: bool, bias_timeframe: str = cfg.DEFAULT_BIAS_TIMEFRAME
) -> dict[str, Any]:
    """Return immediate, explicitly warming status while a cold scan builds."""
    now = datetime.now(timezone.utc)
    next_run = _next_snapshot_run(now)
    return {
        "status": "warming", "mode": "connecting", "environment": "practice",
        "execution": "disabled in dashboard",
        "schedule": {"expression": "7 */4 * * *", "cadence": "every 4 hours", "next_run": next_run.isoformat()},
        "coverage": {
            "pairs": len(cfg.PAIRS), "timeframes": len(cfg.SCAN_TIMEFRAMES), "scans": 0,
            "entry": [cfg.TIMEFRAME_LABELS[tf] for tf in cfg.ENTRY_TIMEFRAMES],
            "analysis": [cfg.TIMEFRAME_LABELS[tf] for tf in cfg.ANALYSIS_TIMEFRAMES],
            "bias": [cfg.TIMEFRAME_LABELS[tf] for tf in cfg.BIAS_TIMEFRAMES],
        },
        "alerts": {"browser": True, "telegram": bool(cfg.get_secret("TELEGRAM_BOT_TOKEN"))},
        "actionable": [],
        "kill_switches": [
            {"label": "Daily drawdown", "limit": cfg.DAILY_DRAWDOWN_LIMIT, "action": "pause 24h"},
            {"label": "Weekly drawdown", "limit": cfg.WEEKLY_DRAWDOWN_LIMIT, "action": "pause week"},
            {"label": "Total drawdown", "limit": cfg.TOTAL_DRAWDOWN_LIMIT, "action": "halt + alert"},
        ],
        "pipeline": [
            {"label": "History sync", "detail": "completed candles only"},
            {"label": "Feature build", "detail": "technical + SMC + bias evidence"},
            {"label": "ML inference", "detail": "LightGBM / XGBoost ensemble"},
            {"label": "Decision + veto", "detail": "tech + macro + sentiment + ML + HTF bias"},
            {"label": "Risk gate", "detail": "agent style + native SL points + 2R"},
            {"label": "Alert", "detail": "browser / Telegram"},
        ],
        "time": now.isoformat(),
    }


def _seed_cache(key: str, builder: Any) -> bool:
    """Populate a cache key without blocking request handlers."""

    try:
        value = builder()
    except Exception:  # pragma: no cover - warm-up is best effort
        _finish_cache(key)
        return False
    with _CACHE_CONDITION:
        _CACHE[key] = (time.monotonic(), value)
        _REFRESHING.discard(key)
        _CACHE_CONDITION.notify_all()
    _persist_signals_cache(key, value)
    return True


def warm_dashboard_cache() -> None:
    """Seed chart, analysis and scan caches before the first dashboard poll."""

    style = cfg.DEFAULT_AGENT_STYLE
    bias = cfg.DEFAULT_BIAS_TIMEFRAME
    featured = list(dict.fromkeys((*cfg.FEATURED_PAIRS, *cfg.PAIRS)))
    warm_pairs = featured or list(cfg.PAIRS)

    # Candle payloads are cheap once local history is loaded; seed every pair
    # first so switching markets never repeats a cold fetch.
    with ThreadPoolExecutor(max_workers=_SIGNAL_WARM_WORKERS) as pool:
        futures = [
            pool.submit(
                _seed_cache,
                f"candles:{pair}:{cfg.DEFAULT_ENTRY_TIMEFRAME}:200",
                lambda p=pair: _candles_payload(p, cfg.DEFAULT_ENTRY_TIMEFRAME, 200),
            )
            for pair in cfg.PAIRS
        ]
        for future in futures:
            try:
                future.result()
            except Exception:  # pragma: no cover - warm-up is best effort
                pass

    # Publish partial scan results after each pair so the watchlist fills in
    # progressively instead of waiting for all 24 analyses. On restart the
    # persisted scan is served immediately and rebuilt on first poll instead.
    signals_key = f"signals:{style}:False:{bias}"
    if not _restore_signals_cache():
        accumulated: list[dict[str, Any]] = []
        for pair in warm_pairs:
            with ThreadPoolExecutor(max_workers=len(cfg.SCAN_TIMEFRAMES)) as pool:
                futures = [
                    pool.submit(_signal_row, pair, timeframe, style, False, bias)
                    for timeframe in cfg.SCAN_TIMEFRAMES
                ]
                for future in futures:
                    try:
                        accumulated.append(future.result())
                    except Exception:  # pragma: no cover - keep remaining pairs
                        accumulated.append({"pair": pair, "timeframe": "unknown", "error": "scan failed"})
            snapshot = tuple(accumulated)
            _seed_cache(signals_key, lambda rows=snapshot: list(rows))

    # Grade due reference signals once at startup so the first Journal poll
    # does not pay the multi-second grading cost while the UI is loading.
    try:
        limit = int(cfg.SIGNAL_REVIEW_ROW_LIMIT)
        _cached(
            f"signal-review:{limit}",
            lambda: signal_review_payload(limit),
            30.0,
        )
    except Exception:  # pragma: no cover - warm-up is best effort
        pass


def _warm_pair_timeframe(pair: str, timeframe: str) -> None:
    """Best-effort sync of completed candles for one instrument/role."""

    try:
        data.ensure_data(pair, timeframe)
    except Exception:  # pragma: no cover - background sync is best effort
        pass


def warm_market_data_once() -> None:
    """Advance completed-candle storage on a bounded cadence."""

    if cfg.offline_mode():
        return
    closed = data.market_closed()
    now = time.monotonic()
    jobs: list[tuple[str, str]] = []
    for pair in cfg.PAIRS:
        # BTC keeps syncing through the forex weekend from its 24/7 provider.
        if closed and not data.is_continuous_pair(pair):
            continue
        for timeframe in cfg.TIMEFRAMES:
            interval = (
                data.SYNC_TTL_SECONDS
                if timeframe in cfg.SCAN_TIMEFRAMES
                else _HIGH_TIMEFRAME_WARM_SECONDS
            )
            if now - _LAST_DATA_WARM.get((pair, timeframe), 0.0) < interval:
                continue
            _LAST_DATA_WARM[(pair, timeframe)] = now
            jobs.append((pair, timeframe))
    if not jobs:
        return
    with ThreadPoolExecutor(max_workers=_MARKET_SYNC_WORKERS) as pool:
        futures = [pool.submit(_warm_pair_timeframe, pair, tf) for pair, tf in jobs]
        for future in as_completed(futures):
            try:
                future.result()
            except Exception:  # pragma: no cover - failure already swallowed
                pass


def background_market_sync() -> None:
    """Keep completed candles near-live while the API server is running."""

    while True:
        warm_market_data_once()
        time.sleep(max(15.0, min(data.SYNC_TTL_SECONDS, 60.0)))


DASHBOARD_DIST = cfg.ROOT_DIR / "dashboard" / "dist"


class DashboardHandler(BaseHTTPRequestHandler):
    """Serve read-only JSON endpoints consumed by the React prototype."""

    def _cors_origin(self) -> str | None:
        """Return the request origin only when it is an approved dev origin.

        The dashboard is normally served from the same origin as ``/api``, so
        CORS is only needed for a separate Vite dev server. Extra origins can be
        added with ``SOKOSWEEP_CORS_ORIGINS`` (comma separated).
        """
        origin = self.headers.get("Origin")
        if not origin:
            return None
        host = (urlparse(origin).hostname or "").lower()
        if host in {"localhost", "127.0.0.1", "::1"}:
            return origin
        configured = {
            item.strip().rstrip("/")
            for item in os.environ.get("SOKOSWEEP_CORS_ORIGINS", "").split(",")
            if item.strip()
        }
        return origin if origin.rstrip("/") in configured else None

    def _send(self, status: int, payload: Any) -> None:
        body = json.dumps(payload, default=_json_default).encode("utf-8")
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            origin = self._cors_origin()
            if origin:
                self.send_header("Access-Control-Allow-Origin", origin)
                self.send_header("Access-Control-Allow-Headers", "Content-Type")
                self.send_header("Vary", "Origin")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            # The dashboard aborts obsolete polls when the user switches assets.
            pass

    def _query(self) -> dict[str, str]:
        parsed = urlparse(self.path)
        return {key: values[0] for key, values in parse_qs(parsed.query).items()}

    def _send_file(self, file_path: Path) -> None:
        """Serve a built dashboard asset with safe MIME and cache headers."""
        try:
            body = file_path.read_bytes()
        except OSError:
            self._send(404, {"error": "not found"})
            return
        content_type = mimetypes.guess_type(str(file_path))[0] or "application/octet-stream"
        if content_type.startswith("text/") or content_type in {
            "application/javascript",
            "application/json",
            "application/manifest+json",
        }:
            content_type = f"{content_type}; charset=utf-8"
        immutable = file_path.parent.name == "assets"
        try:
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header(
                "Cache-Control",
                "public, max-age=31536000, immutable" if immutable else "no-cache",
            )
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _serve_dashboard(self, path: str) -> bool:
        """Serve the built SPA from dashboard/dist when it exists."""
        if not DASHBOARD_DIST.is_dir():
            return False
        # Reject encoded traversal (``/%2e%2e/...``) before any filesystem
        # lookup so it is a real 404 instead of an SPA fallback.
        decoded = unquote(path)
        if any(part == ".." for part in Path(decoded).parts) or "\x00" in decoded:
            return False
        relative = path.lstrip("/") or "index.html"
        candidate = (DASHBOARD_DIST / relative).resolve()
        try:
            candidate.relative_to(DASHBOARD_DIST.resolve())
        except ValueError:
            return False
        if candidate.is_file():
            self._send_file(candidate)
            return True
        # Client-side routes fall back to the SPA shell, but only when the
        # request does not look like a missing asset.
        if "." not in Path(relative).name:
            index = DASHBOARD_DIST / "index.html"
            if index.is_file():
                self._send_file(index)
                return True
        return False

    def do_GET(self) -> None:  # noqa: N802 - stdlib handler name
        path = urlparse(self.path).path
        query = self._query()
        proxy_token = os.environ.get("PIPFLOW_API_PROXY_TOKEN", "")
        if path.startswith("/api/") and path != "/api/health" and proxy_token:
            supplied = self.headers.get("Authorization", "")
            expected = f"Bearer {proxy_token}"
            if not secrets.compare_digest(supplied, expected):
                self._send(401, {"error": "authentication required"})
                return
        try:
            if path == "/api/health":
                self._send(200, {"status": "ok", "service": "sokosweep", "time": datetime.now(timezone.utc).isoformat()})
            elif path == "/api/config":
                self._send(
                    200,
                    {
                        "pairs": list(cfg.PAIRS),
                        "featured_pairs": list(cfg.FEATURED_PAIRS),
                        "labels": cfg.ASSET_LABELS,
                        "timeframes": list(cfg.TIMEFRAMES),
                        "entry_timeframes": list(cfg.ENTRY_TIMEFRAMES),
                        "analysis_timeframes": list(cfg.ANALYSIS_TIMEFRAMES),
                        "bias_timeframes": list(cfg.BIAS_TIMEFRAMES),
                        "timeframe_labels": cfg.TIMEFRAME_LABELS,
                        "defaults": {
                            "entry": cfg.DEFAULT_ENTRY_TIMEFRAME,
                            "analysis": cfg.DEFAULT_ANALYSIS_TIMEFRAME,
                            "bias": cfg.DEFAULT_BIAS_TIMEFRAME,
                        },
                        "styles": [cfg.DEFAULT_AGENT_STYLE],
                        "style_mode": "agent",
                        "style_pip_bands": cfg.STYLE_STOP_POINTS,
                        "style_stop_points": cfg.STYLE_STOP_POINTS,
                        "pair_stop_points": cfg.PAIR_STOP_POINTS,
                        "pair_stop_points_source": cfg.PAIR_STOP_POINTS_SOURCE,
                        "pair_stop_hard_max_points": cfg.PAIR_STOP_HARD_MAX_POINTS,
                        "crypto_atr_stop_multipliers": cfg.CRYPTO_ATR_STOP_MULTIPLIERS,
                        "fvg_ob_guidelines": cfg.FVG_OB_GUIDELINES,
                        "fvg_ob_style_timeframes": cfg.FVG_OB_STYLE_TIMEFRAMES,
                        "fvg_ob_role_priority": cfg.FVG_OB_ROLE_PRIORITY,
                        "fvg_ob_max_distance_atr": cfg.FVG_OB_MAX_DISTANCE_ATR,
                        "stop_point_sizes": cfg.STOP_POINT_SIZE,
                        "display_pip_sizes": cfg.DISPLAY_PIP_SIZE,
                        "stop_unit": "native points",
                        "benchmark_pair": cfg.BENCHMARK_PAIR,
                        "reference": cfg.DXY_SYMBOL,
                        "weights": cfg.ENGINE_WEIGHTS,
                        "min_risk_reward": cfg.MIN_RISK_REWARD,
                        "min_bias_factors": cfg.MIN_BIAS_FACTORS,
                        "take_profit_ladder": [
                            {
                                "label": label,
                                "ratio": ratio,
                                "allocation": allocation,
                                "instruction": instruction,
                            }
                            for label, ratio, allocation, instruction in cfg.TAKE_PROFIT_LADDER
                        ],
                        "risk": {
                            "risk_per_trade": cfg.RISK_PER_TRADE,
                            "daily_limit": cfg.DAILY_DRAWDOWN_LIMIT,
                            "weekly_limit": cfg.WEEKLY_DRAWDOWN_LIMIT,
                            "total_limit": cfg.TOTAL_DRAWDOWN_LIMIT,
                        },
                    },
                )
            elif path == "/api/analysis":
                pair = query.get("pair", "EUR_USD")
                if pair not in cfg.PAIRS:
                    self._send(400, {"error": f"unknown pair {pair}"})
                    return
                timeframe = query.get("timeframe", cfg.DEFAULT_ENTRY_TIMEFRAME)
                bias_timeframe = query.get("bias_timeframe", cfg.DEFAULT_BIAS_TIMEFRAME)
                if timeframe not in cfg.TIMEFRAMES:
                    self._send(400, {"error": f"unknown timeframe {timeframe}"})
                    return
                if bias_timeframe not in cfg.BIAS_TIMEFRAMES:
                    self._send(400, {"error": f"unknown bias timeframe {bias_timeframe}"})
                    return
                style = cfg.DEFAULT_AGENT_STYLE  # agent-only dashboard
                no_news = query.get("no_news", "0") in {"1", "true", "yes"}
                key = f"analysis:{pair}:{timeframe}:{style}:{no_news}:{bias_timeframe}"
                payload = _cached_stale(
                    key,
                    lambda: analysis_payload(pair, timeframe, style, no_news, bias_timeframe=bias_timeframe),
                )
                if isinstance(payload, dict) and not payload.get("recommended_setup"):
                    try:
                        scan = signals_payload(style, no_news, cfg.DEFAULT_BIAS_TIMEFRAME)
                        for row in scan:
                            if isinstance(row, dict) and row.get("pair") == pair:
                                payload = dict(payload)
                                payload["recommended_setup"] = row.get("recommended_setup")
                                break
                    except Exception:
                        pass
                self._send(200, payload)
            elif path == "/api/signals":
                style = cfg.DEFAULT_AGENT_STYLE  # agent-only dashboard
                no_news = query.get("no_news", "0") in {"1", "true", "yes"}
                bias_timeframe = query.get("bias_timeframe", cfg.DEFAULT_BIAS_TIMEFRAME)
                if bias_timeframe not in cfg.BIAS_TIMEFRAMES:
                    self._send(400, {"error": f"unknown bias timeframe {bias_timeframe}"})
                    return
                self._send(200, signals_payload(style, no_news, bias_timeframe))
            elif path == "/api/candles":
                pair = query.get("pair", "EUR_USD")
                timeframe = query.get("timeframe", cfg.DEFAULT_ENTRY_TIMEFRAME)
                if pair not in cfg.PAIRS or timeframe not in cfg.TIMEFRAMES:
                    self._send(400, {"error": "unknown pair or timeframe"})
                    return
                try:
                    limit = _int_query(query, "limit", 200, 10, 2000)
                except ValueError as exc:
                    self._send(400, {"error": str(exc)})
                    return
                key = f"candles:{pair}:{timeframe}:{limit}"
                self._send(200, _cached_stale(key, lambda: _candles_payload(pair, timeframe, limit), 10.0))
            elif path == "/api/insights":
                pair = query.get("pair", "EUR_USD")
                timeframe = query.get("timeframe", cfg.DEFAULT_ENTRY_TIMEFRAME)
                bias_timeframe = query.get("bias_timeframe", cfg.DEFAULT_BIAS_TIMEFRAME)
                style = cfg.DEFAULT_AGENT_STYLE  # agent-only dashboard
                no_news = query.get("no_news", "0") in {"1", "true", "yes"}
                if pair not in cfg.PAIRS or timeframe not in cfg.TIMEFRAMES:
                    self._send(400, {"error": "unknown pair or timeframe"})
                    return
                if bias_timeframe not in cfg.BIAS_TIMEFRAMES:
                    self._send(400, {"error": f"unknown bias timeframe {bias_timeframe}"})
                    return
                key = f"insights:{pair}:{timeframe}:{style}:{no_news}:{bias_timeframe}"
                self._send(200, _cached(
                    key,
                    lambda: insights_payload(
                        pair, timeframe, style, no_news, bias_timeframe=bias_timeframe
                    ),
                ))
            elif path == "/api/system":
                self._send(200, _cached("system", system_payload, 10.0))
            elif path == "/api/automation":
                style = cfg.DEFAULT_AGENT_STYLE  # agent-only dashboard
                no_news = query.get("no_news", "0") in {"1", "true", "yes"}
                bias_timeframe = query.get("bias_timeframe", cfg.DEFAULT_BIAS_TIMEFRAME)
                if bias_timeframe not in cfg.BIAS_TIMEFRAMES:
                    self._send(400, {"error": f"unknown bias timeframe {bias_timeframe}"})
                    return
                key = f"automation:{style}:{no_news}:{bias_timeframe}"
                self._send(200, _cached_stale(
                    key,
                    lambda: automation_payload(style, no_news, bias_timeframe),
                    15.0,
                    empty=automation_loading_payload(style, no_news, bias_timeframe),
                ))
            elif path == "/api/performance":
                self._send(200, _cached("performance", performance_payload, 15.0))
            elif path == "/api/signal-review":
                try:
                    limit = _int_query(
                        query, "limit", int(cfg.SIGNAL_REVIEW_ROW_LIMIT), 10, 500
                    )
                except ValueError as exc:
                    self._send(400, {"error": str(exc)})
                    return
                key = f"signal-review:{limit}"
                self._send(200, _cached(key, lambda: signal_review_payload(limit), 30.0))
            elif path == "/api/valid-signals":
                path_file = _SIGNAL_FILES_DIR / "valid_signals.json"
                if path_file.exists():
                    try:
                        self._send(200, json.loads(path_file.read_text(encoding="utf-8")))
                    except Exception:
                        self._send(200, {"generated_at": None, "valid_signals": [], "recommended_by_pair": {}})
                else:
                    self._send(200, {"generated_at": None, "valid_signals": [], "recommended_by_pair": {}})
            elif not path.startswith("/api/") and self._serve_dashboard(path):
                return
            else:
                self._send(404, {"error": "not found"})
        except Exception:  # pragma: no cover - HTTP error surface
            # Log the full traceback locally but never leak paths or data to
            # the client through an error string.
            traceback.print_exc()
            self._send(500, {"error": "internal server error"})

    def do_OPTIONS(self) -> None:  # noqa: N802 - stdlib handler name
        self.send_response(204)
        origin = self._cors_origin()
        if origin:
            self.send_header("Access-Control-Allow-Origin", origin)
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
            self.send_header("Vary", "Origin")
        self.end_headers()

    def log_message(self, format: str, *args: Any) -> None:
        print(f"[api] {self.address_string()} - {format % args}")


def main() -> None:
    """Run the dashboard bridge until interrupted."""
    parser = argparse.ArgumentParser(description="SokoSweep dashboard API")
    # Hosted platforms (Railway, Render, Fly, Docker) inject PORT and require the
    # process to listen on all interfaces. Default to that only when PORT is
    # present so local development keeps binding loopback.
    hosted = bool(os.environ.get("PORT"))
    default_host = os.environ.get("HOST") or ("0.0.0.0" if hosted else "127.0.0.1")
    default_port = int(os.environ.get("PORT", "8000"))
    parser.add_argument("--host", default=default_host)
    parser.add_argument("--port", type=int, default=default_port)
    args = parser.parse_args()
    server = ThreadingHTTPServer((args.host, args.port), DashboardHandler)
    print(f"[api] SokoSweep listening on http://{args.host}:{args.port}")
    threading.Thread(target=warm_dashboard_cache, name="cache-warmup", daemon=True).start()
    threading.Thread(target=background_market_sync, name="market-sync", daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("[api] stopped")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
