"""Completed-candle grading for passed reference signals.

A signal is stored by ``main._build_analysis`` at the last completed candle.
This module grades it only from *later completed candles*: TP2 before SL is a
correct directional call, SL or expiry is wrong, and a blocked HOLD is graded
counterfactually so missed 2R moves are visible. Nothing here places an order,
uses an open candle, or promotes a model automatically.
"""

from __future__ import annotations

import json
import threading
from collections import Counter, defaultdict
from datetime import datetime, timezone
from typing import Any, Iterable

import numpy as np
import pandas as pd

import config as cfg
import data_manager as data
import performance_tracker as tracker

_DIRECTIONS = {"BUY", "SELL"}
_GRADE_LOCK = threading.Lock()
_TP_LABELS = {
    float(ratio): str(label)
    for label, ratio, _, _ in cfg.TAKE_PROFIT_LADDER
}


def _loads(value: Any, default: Any) -> Any:
    if isinstance(value, (list, dict)):
        return value
    try:
        parsed = json.loads(str(value or ""))
    except (TypeError, ValueError):
        return default
    return parsed if parsed is not None else default


def _as_percent(value: Any) -> float:
    number = float(value or 0.0)
    return number * 100.0 if 0.0 <= number <= 1.0 else number


def _completed_future(candles: pd.DataFrame, reference_ts: Any) -> pd.DataFrame:
    """Return completed candles strictly newer than the signal reference bar."""
    if candles is None or candles.empty or "timestamp_utc" not in candles.columns:
        return pd.DataFrame()
    frame = candles.copy()
    if "complete" in frame.columns:
        frame = frame[frame["complete"].astype(bool)]
    frame["timestamp_utc"] = pd.to_datetime(
        frame["timestamp_utc"], errors="coerce", utc=True
    )
    frame = frame.dropna(subset=["timestamp_utc"]).sort_values("timestamp_utc")
    frame = frame.reset_index(drop=True)
    reference = pd.to_datetime(reference_ts, errors="coerce", utc=True)
    if pd.isna(reference):
        return frame.iloc[0:0].reset_index(drop=True)
    stamps = frame["timestamp_utc"]
    exact = stamps[stamps == reference]
    if len(exact):
        start = int(exact.index[-1]) + 1
    else:
        later = stamps[stamps > reference]
        if later.empty:
            return frame.iloc[0:0].reset_index(drop=True)
        start = int(later.index[0])
    return frame.iloc[start:].reset_index(drop=True)


def _horizon(row: pd.Series) -> int:
    """Use the holding window recorded at signal time, or the style default."""
    context = _loads(row.get("context_json"), {}) or {}
    recorded = context.get("max_hold_bars")
    if recorded not in (None, ""):
        try:
            return max(2, int(recorded))
        except (TypeError, ValueError):
            pass
    style = str(row.get("style") or "day")
    configured = dict(cfg.TRADING_STYLES.get(style, {}))
    bars = configured.get("max_hold_bars", cfg.TRIPLE_BARRIER_BARS)
    return max(2, int(bars))


def _grade_plan(
    row: pd.Series, future: pd.DataFrame, *, status: str, direction: str
) -> dict[str, Any]:
    """Grade one exact native-point plan against later completed candles."""
    empty = {
        "status": status,
        "outcome": "NO_DIRECTION",
        "correct": None,
        "stored_correct": None,
        "actual_positive": False,
        "r_multiple": 0.0,
        "max_favorable_r": 0.0,
        "max_adverse_r": 0.0,
        "exit_ts": None,
        "horizon": 0,
        "same_candle_conflict": False,
        "tp1_seen": False,
        "direction": direction,
        "mature": True,
    }


    if direction not in _DIRECTIONS:
        return empty
    horizon = _horizon(row)
    if future.empty:
        return {
            **empty,
            "status": "PENDING",
            "outcome": "PENDING",
            "horizon": horizon,
            "mature": False,
        }
    try:
        entry = float(row.get("entry") or 0.0)
        stop = float(row.get("stop_loss") or 0.0)
    except (TypeError, ValueError):
        return empty
    risk = abs(entry - stop)
    if entry <= 0.0 or stop <= 0.0 or risk <= 0.0:
        return empty

    sign = 1 if direction == "BUY" else -1
    window = future.head(horizon)
    levels: list[tuple[float, str, float]] = []
    for ratio in cfg.SIGNAL_OUTCOME_TP_RATIOS:
        ratio = float(ratio)
        levels.append((ratio, _TP_LABELS.get(ratio, f"TP {ratio:g}R"), entry + sign * ratio * risk))

    favorable: list[float] = []
    adverse: list[float] = []
    outcome = "TIME_EXPIRY"
    decided = False
    correct = False
    r_multiple = 0.0
    exit_stamp: Any = window.iloc[-1]["timestamp_utc"]
    conflict = False
    tp1_seen = False
    decisive_ratio = 0.0

    for _, candle in window.iterrows():
        high = float(candle.get("high") or 0.0)
        low = float(candle.get("low") or 0.0)
        # Use the true directional extreme of the candle, never its body alone.
        favorable.append(((high if sign > 0 else low) - entry) * sign / risk)
        adverse.append(((low if sign > 0 else high) - entry) * sign / risk)

        stop_hit = low <= stop if sign > 0 else high >= stop
        hit_levels = [
            (ratio, label)
            for ratio, label, price in levels
            if (high >= price if sign > 0 else low <= price)
        ]
        if stop_hit:
            decided = True
            conflict = bool(hit_levels)
            outcome = "SL"
            correct = False
            decisive_ratio = -1.0
            r_multiple = -1.0
            exit_stamp = candle["timestamp_utc"]
            break
        main_levels = [(ratio, label) for ratio, label in hit_levels if ratio >= cfg.MIN_RISK_REWARD]
        if main_levels:
            decisive_ratio, label = max(main_levels, key=lambda item: item[0])
            decided = True
            outcome = label
            correct = True
            r_multiple = float(decisive_ratio)
            exit_stamp = candle["timestamp_utc"]
            break
        if hit_levels:
            tp1_seen = True

    if not decided:
        last_close = float(window.iloc[-1].get("close") or entry)
        r_multiple = (last_close - entry) * sign / risk
        exit_stamp = None
        if len(window) < horizon:
            # Do not freeze an expiry before the style-specific holding window
            # has completed. Early TP/SL decisions above are still mature.
            return {
                **empty,
                "status": "PENDING",
                "outcome": "PENDING",
                "correct": None,
                "stored_correct": None,
                "actual_positive": False,
                "r_multiple": float(r_multiple),
                "max_favorable_r": float(max(favorable)) if favorable else 0.0,
                "max_adverse_r": float(abs(min(adverse))) if adverse else 0.0,
                "exit_ts": None,
                "horizon": int(horizon),
                "same_candle_conflict": bool(conflict),
                "tp1_seen": bool(tp1_seen),
                "decisive_ratio": 0.0,
                "direction": direction,
                "mature": False,
            }
        outcome = "TIME_EXPIRY"
        correct = False
        exit_stamp = window.iloc[-1]["timestamp_utc"]

    if status == "NO_TRADE":
        if correct:
            outcome = "MISSED_2R"
        elif outcome == "SL":
            outcome = "AVOIDED_SL"
        else:
            outcome = "AVOIDED_EXPIRY"

    return {
        "status": status,
        "outcome": outcome,
        "correct": bool(correct),
        "stored_correct": bool(correct) if status == "MATURED" else None,
        "actual_positive": bool(correct),
        "r_multiple": float(r_multiple),
        "max_favorable_r": float(max(favorable)) if favorable else 0.0,
        "max_adverse_r": float(abs(min(adverse))) if adverse else 0.0,
        "exit_ts": pd.Timestamp(exit_stamp).isoformat() if exit_stamp is not None else None,
        "horizon": int(len(window)),
        "same_candle_conflict": bool(conflict),
        "tp1_seen": bool(tp1_seen),
        "decisive_ratio": float(decisive_ratio),
        "direction": direction,
        "mature": True,
    }



def _stage_progress(row: pd.Series, future: pd.DataFrame) -> dict[str, Any] | None:
    """Track sequential, reference-only targets from later completed candles."""
    direction = str(row.get("signal") or "").upper()
    if direction not in _DIRECTIONS or not bool(row.get("actionable")):
        return None
    try:
        entry, stop = float(row.get("entry") or 0), float(row.get("stop_loss") or 0)
    except (TypeError, ValueError):
        return None
    risk = abs(entry - stop)
    if entry <= 0 or risk <= 0:
        return None
    sign = 1 if direction == "BUY" else -1
    ladder = list(cfg.TAKE_PROFIT_LADDER)
    reached = -1
    active_stop = stop
    status = "OPEN"
    exit_ts = None
    window = future.head(_horizon(row))
    for _, candle in window.iterrows():
        high, low = float(candle.get("high") or 0), float(candle.get("low") or 0)
        stop_hit = low <= active_stop if sign > 0 else high >= active_stop
        # Resolve same-candle ambiguity conservatively in favor of the stop.
        next_index = reached + 1
        target_hit = False
        target_price = None
        if next_index < len(ladder):
            _, ratio, _, _ = ladder[next_index]
            target_price = entry + sign * float(ratio) * risk
            target_hit = high >= target_price if sign > 0 else low <= target_price
        if stop_hit:
            status = "STOPPED" if reached < 0 else "STOPPED_AFTER_TP1"
            exit_ts = pd.Timestamp(candle["timestamp_utc"]).isoformat()
            break
        if target_hit:
            reached = next_index
            if reached == 0:
                active_stop = entry
            if reached == len(ladder) - 1:
                status = "TARGETS_COMPLETE"
                exit_ts = pd.Timestamp(candle["timestamp_utc"]).isoformat()
                break
    if status == "OPEN" and len(window) >= _horizon(row):
        status = "TIME_LIMIT"
        if not window.empty:
            exit_ts = pd.Timestamp(window.iloc[-1]["timestamp_utc"]).isoformat()
    next_index = reached + 1
    next_target = None
    if status == "OPEN" and next_index < len(ladder):
        label, ratio, _, _ = ladder[next_index]
        next_target = {"label": str(label), "r": float(ratio), "price": entry + sign * float(ratio) * risk}
    return {
        "status": status,
        "last_target_reached": str(ladder[reached][0]) if reached >= 0 else None,
        "reached_index": reached,
        "next_target": next_target,
        "active_stop": active_stop,
        "exit_ts": exit_ts,
        "reference_only": True,
    }

def _cause(
    code: str, label: str, detail: str, fix: str
) -> dict[str, str]:
    return {"code": code, "label": label, "detail": detail, "fix": fix}


_GATE_RULES: tuple[tuple[str, str, str, str], ...] = (
    (
        "Pair SL points supplied", "PLACEHOLDER_SL", "Exact native SL range missing",
        "Keep the pair reference-only until its real native-point SL band is supplied; never borrow another pair's points.",
    ),
    (
        "2:1 minimum", "TP2_BELOW_2R", "Planned TP2 missed the 2R gate",
        "Wait for TP2 >= 2R or the scalp fallback; do not force an entry below the configured reward gate.",
    ),
    (
        "Bias quality", "THIN_BIAS", "Higher-timeframe bias had too few agreeing factors",
        "Require at least the configured number of independent completed-candle bias factors before trading.",
    ),
    (
        "Bias alignment", "BIAS_MISALIGNMENT", "Proposed direction opposed the higher-timeframe map",
        "Only take entries aligned with the higher-timeframe map, or wait for a confirmed Change of Character.",
    ),
    (
        "ML probability", "LOW_ML_CONVICTION", "ML probability stayed below the required threshold",
        "Wait for calibrated probability to clear the gate; do not lower the threshold to create activity.",
    ),
    (
        "News lockout", "NEWS_LOCKOUT", "High-impact event window was active",
        "Stay flat from 90 minutes before to 30 minutes after high-impact releases to avoid spread spikes and stop hunts.",
    ),
    (
        "Entry candle confirmation", "WEAK_ENTRY_CLOSE", "Entry candle lacked a decisive completed close",
        "Wait for a closed candle that confirms direction instead of trading an indecisive or open bar.",
    ),
    (
        "Native SL band", "SL_BAND_FAIL", "Stop fell outside the supplied native-point band",
        "Place the stop beyond structure inside the exact per-pair native-point band; no cross-pair conversion.",
    ),
    (
        "Technical / SMC", "TECH_CONFLUENCE_FAIL", "Technical/SMC score opposed the proposal",
        "Wait for trend, ADX, liquidity and structure confluence instead of trading a single indicator.",
    ),
    (
        "Agent-selected style", "STYLE_GATE_FAIL", "Agent style gate was not satisfied",
        "Let the agent reselect style from completed-candle conditions; manual overrides are ignored.",
    ),
)


def _failed_gate_causes(final: dict[str, Any]) -> list[dict[str, str]]:
    failed = [str(item) for item in final.get("failed_gates", [])]
    causes: list[dict[str, str]] = []
    for gate in failed:
        for needle, code, label, fix in _GATE_RULES:
            if needle.lower() in gate.lower():
                causes.append(_cause(code, label, gate, fix))
                break
        else:
            causes.append(
                _cause("FINAL_GATE", "Final gate blocked the setup", gate,
                       "Keep the setup reference-only until every required finalize_decision() gate passes.")
            )
    return causes


def _diagnose(row: pd.Series, grade: dict[str, Any]) -> tuple[list[dict[str, str]], list[str]]:
    """Translate stored evidence and the grade into causes and prevention steps."""
    final = _loads(row.get("final_decision_json"), {}) or {}
    context = _loads(row.get("context_json"), {}) or {}
    probabilities = _loads(row.get("probabilities_json"), {}) or {}
    causes: list[dict[str, str]] = []
    status = str(grade.get("status") or row.get("status") or "")
    outcome = str(grade.get("outcome") or row.get("outcome") or "")

    if status == "PENDING" or outcome == "PENDING":
        causes.append(_cause(
            "NOT_MATURED", "Waiting for later completed candles",
            "The style-specific holding window has not completed without an early TP/SL decision.",
            "Recheck after more completed candles; open candles are never used.",
        ))
    elif status == "NO_TRADE":
        if outcome == "MISSED_2R":
            causes.append(_cause(
                "MISSED_2R", "Blocked call would have reached TP2",
                "Later completed candles cleared 2R before the planned stop.",
                "Review the failed gates below; add replacement evidence rather than loosening thresholds.",
            ))
            causes.extend(_failed_gate_causes(final))
        elif outcome.startswith("AVOIDED"):
            causes.append(_cause(
                "GOOD_AVOID", "No-trade call avoided a losing move",
                f"Counterfactual plan ended as {outcome.lower().replace('_', ' ')}.",
                "Keep this rejection logic; it protected capital without an order.",
            ))
        elif outcome == "NO_DIRECTION":
            causes.append(_cause(
                "NO_DIRECTION", "No directional plan to grade",
                "The weighted engines and final decision stayed non-directional.",
                "Leave the pair on watch until a completed-candle plan exists.",
            ))
            causes.extend(_failed_gate_causes(final))
        else:
            causes.append(_cause(
                "NOT_MATURED", "Waiting for later completed candles",
                "The holding window has not produced enough completed candles yet.",
                "Recheck after the style-specific holding window; open candles are never used.",
            ))
    elif grade.get("correct"):
        causes.append(_cause(
            "CONFLUENCE_CONFIRMED", "Planned confluence held",
            f"{row.get('signal')} reached {outcome} before stop on later completed candles.",
            "Repeat only while the same final gates hold; do not loosen rules after a win.",
        ))
    else:
        if grade.get("same_candle_conflict"):
            causes.append(_cause(
                "WICK_STOP_HUNT", "Stop and target shared one candle",
                "Bar extremes hit both barriers; conservative grading counted the stop first.",
                "Place stops beyond sweep wicks and require a completed close back inside the range.",
            ))
        if outcome == "SL" and float(grade.get("max_favorable_r") or 0.0) < cfg.MIN_RISK_REWARD:
            causes.append(_cause(
                "TP2_NEVER_REACHED", "Price never reached the planned 2R target",
                f"Best favourable move was {float(grade.get('max_favorable_r') or 0.0):.2f}R.",
                "Require the nearest unmitigated POI to clear TP2 before accepting the entry.",
            ))
        if outcome == "TIME_EXPIRY" and grade.get("tp1_seen"):
            causes.append(_cause(
                "PARTIAL_ONLY", "Only TP1 was reached before expiry",
                "The move paid the partial target but never confirmed the 2R plan.",
                "Treat TP1 as de-risking only; keep the full grade tied to TP2.",
            ))
        if outcome == "TIME_EXPIRY" and not grade.get("tp1_seen"):
            causes.append(_cause(
                "NO_FOLLOW_THROUGH", "No follow-through after entry",
                "Price stayed inside the initial risk range until expiry.",
                "Wait for displacement or BOS before entry instead of anticipating the move.",
            ))
        adx = float(row.get("adx") or 0.0)
        if 0.0 < adx < 25.0:
            causes.append(_cause(
                "WEAK_TREND_ADX", "Trend quality was marginal",
                f"ADX was {adx:.1f}; choppy conditions can invalidate a directional plan.",
                "Prefer ADX > 25 with BOS/ChoCH and an aligned higher-timeframe map.",
            ))
        quality_factors = int(context.get("quality_factors") or 0)
        quality_bias = str(context.get("quality_bias") or "NEUTRAL")
        wanted = {"BUY": "BULLISH", "SELL": "BEARISH"}.get(str(row.get("signal")), "")
        if quality_factors < cfg.MIN_BIAS_FACTORS or (wanted and quality_bias not in {"NEUTRAL", wanted}):
            causes.append(_cause(
                "THIN_BIAS", "Bias evidence was too thin or opposed the trade",
                f"{quality_bias or 'NEUTRAL'} with {quality_factors} agreeing factors.",
                "Require aligned, independent higher-timeframe factors before repeating this setup.",
            ))
        direction = str(row.get("signal") or "").upper()
        probability = _as_percent(probabilities.get(direction))
        if probability > 0.0 and probability < 70.0:
            causes.append(_cause(
                "LOW_ML_CONVICTION", "ML conviction was near the minimum",
                f"{direction} probability was {probability:.0f}%.",
                "Wait for stronger calibrated probability or cleaner features; never lower the 60% gate.",
            ))
        if bool(context.get("news_lockout")) or str(context.get("calendar_note") or ""):
            causes.append(_cause(
                "NEWS_CONTEXT", "High-impact news context was present",
                str(context.get("calendar_note") or "News lockout context recorded at signal time."),
                "Avoid the 90m-before / 30m-after event window and confirm the calendar feed is entitled.",
            ))
        if float(grade.get("max_adverse_r") or 0.0) > 1.2 and outcome == "SL":
            causes.append(_cause(
                "STOP_TOO_TIGHT", "Initial stop was inside normal noise",
                f"Adverse excursion reached {float(grade.get('max_adverse_r') or 0.0):.2f}R.",
                "Place the stop beyond the invalidation structure inside the exact native-point band.",
            ))
        freshness = str(context.get("freshness_status") or "")
        if freshness == "stale":
            causes.append(_cause(
                "STALE_CONTEXT", "Signal was built on stale completed data",
                str(context.get("freshness_warning") or "Stale completed candle at signal time."),
                "Sync completed candles before trusting the signal; closed-market bars are labelled separately.",
            ))
        if not causes:
            causes.append(_cause(
                "UNKNOWN_CONTEXT", "No single dominant cause identified",
                f"Grade was {outcome.lower()} without a dominant stored veto.",
                "Log the setup for walk-forward review; do not override the final decision from one outcome.",
            ))

    causes = causes[:6]
    prevention = [str(item["fix"]) for item in causes]
    return causes, prevention


def grade_pending_signals(limit: int | None = None) -> dict[str, int]:
    """Evaluate ungraded reference bars, serialized inside one process."""
    with _GRADE_LOCK:
        return _grade_pending_signals(limit)


def _grade_pending_signals(limit: int | None = None) -> dict[str, int]:
    """Evaluate ungraded reference bars using only newer completed candles."""
    rows = tracker.fetch_signal_rows(
        limit=int(limit or cfg.SIGNAL_REVIEW_GRADE_LIMIT),
        status=("PENDING", "NO_TRADE"),
    )
    if rows.empty:
        return {"scanned": 0, "graded": 0, "missed_2r": 0, "avoided": 0}
    rows = rows[rows["evaluated_at"].isna()]
    if rows.empty:
        return {"scanned": 0, "graded": 0, "missed_2r": 0, "avoided": 0}

    candle_cache: dict[tuple[str, str], pd.DataFrame] = {}
    graded = missed = avoided = 0
    for _, row in rows.iterrows():
        pair = str(row.get("pair") or "")
        timeframe = str(row.get("timeframe") or "")
        cache_key = (pair, timeframe)
        if cache_key not in candle_cache:
            # Read local completed candles only: the scan that stored the
            # signal has already synced these files, and re-syncing every pair
            # inside a dashboard request made grading take a minute.
            candle_cache[cache_key] = data.ensure_data(pair, timeframe, refresh=False)
        future = _completed_future(candle_cache[cache_key], row.get("reference_ts"))
        is_directional = str(row.get("signal") or "").upper() in _DIRECTIONS
        status = "MATURED" if is_directional else "NO_TRADE"
        direction = (
            str(row.get("signal") or "").upper() if is_directional
            else str(row.get("proposed_signal") or "").upper()
        )
        grade = _grade_plan(row, future, status=status, direction=direction)
        causes, prevention = _diagnose(row, grade)
        mature = bool(grade.get("mature", True))
        tracker.update_signal_outcome(
            str(row["signal_key"]),
            status=str(grade["status"]),
            outcome=str(grade["outcome"]),
            correct=grade["stored_correct"],
            r_multiple=float(grade["r_multiple"]),
            max_favorable_r=float(grade["max_favorable_r"]),
            max_adverse_r=float(grade["max_adverse_r"]),
            exit_ts=grade["exit_ts"],
            cause_tags=causes,
            prevention=prevention,
            evaluated=mature,
        )
        if not mature:
            continue
        graded += 1
        if grade["outcome"] == "MISSED_2R":
            missed += 1
        elif str(grade["outcome"]).startswith("AVOIDED"):
            avoided += 1
    return {
        "scanned": int(len(rows)),
        "graded": int(graded),
        "missed_2r": int(missed),
        "avoided": int(avoided),
    }


def _counts(rows: Iterable[dict[str, Any]]) -> dict[str, float | int]:
    items = list(rows)
    true_positive = sum(1 for row in items if row["classification"] == "TP")
    false_positive = sum(1 for row in items if row["classification"] == "FP")
    false_negative = sum(1 for row in items if row["classification"] == "FN")
    true_negative = sum(1 for row in items if row["classification"] == "TN")
    precision_denominator = true_positive + false_positive
    recall_denominator = true_positive + false_negative
    accuracy_denominator = true_positive + false_positive + false_negative + true_negative
    precision = true_positive / precision_denominator if precision_denominator else 0.0
    recall = true_positive / recall_denominator if recall_denominator else 0.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    return {
        "samples": len(items),
        "precision": round(precision * 100.0, 2),
        "recall": round(recall * 100.0, 2),
        "f1": round(f1 * 100.0, 2),
        "accuracy": round(
            (true_positive + true_negative) / accuracy_denominator * 100.0
            if accuracy_denominator else 0.0,
            2,
        ),
        "true_positive": true_positive,
        "false_positive": false_positive,
        "false_negative": false_negative,
        "true_negative": true_negative,
    }


def review_metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute directional precision/recall/accuracy plus confusion counts."""
    classified: list[dict[str, Any]] = []
    pending = 0
    no_direction = 0
    for row in rows:
        signal = str(row.get("signal") or "").upper()
        status = str(row.get("status") or "")
        outcome = str(row.get("outcome") or "")
        if signal in _DIRECTIONS and status == "MATURED":
            classification = "TP" if row.get("correct") is True else "FP"
        elif signal not in _DIRECTIONS and status == "NO_TRADE":
            if outcome == "MISSED_2R":
                classification = "FN"
            elif outcome.startswith("AVOIDED"):
                classification = "TN"
            else:
                no_direction += 1
                continue
        else:
            pending += 1
            continue
        classified.append({**row, "classification": classification})

    per_pair: dict[str, dict[str, float | int]] = {}
    per_style: dict[str, dict[str, float | int]] = {}
    for field, target in (("pair", per_pair), ("style", per_style)):
        grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
        for row in classified:
            grouped[str(row.get(field) or "unknown")].append(row)
        for key, group in grouped.items():
            target[key] = _counts(group)

    directional = [row for row in classified if row["signal"] in _DIRECTIONS]
    recent_window = max(1, int(cfg.SIGNAL_REVIEW_RECENT_WINDOW))
    return {
        **_counts(classified),
        "recent": {
            **_counts(classified[:recent_window]),
            "window": recent_window,
        },
        "directional_signals": len(directional),
        "directional_correct": sum(1 for row in directional if row.get("correct") is True),
        "directional_wrong": sum(1 for row in directional if row.get("correct") is not True),
        "no_trade_missed_2r": sum(1 for row in classified if row["classification"] == "FN"),
        "no_trade_avoided": sum(1 for row in classified if row["classification"] == "TN"),
        "no_direction": int(no_direction),
        "pending": int(pending),
        "per_pair": per_pair,
        "per_style": per_style,
    }


def _enrich(row: pd.Series) -> dict[str, Any]:
    causes = _loads(row.get("cause_tags_json"), []) or []
    prevention = _loads(row.get("prevention_json"), []) or []
    if not causes:
        causes, prevention = _diagnose(
            row,
            {
                "status": row.get("status"),
                "outcome": row.get("outcome"),
                "correct": row.get("correct"),
                "max_favorable_r": row.get("max_favorable_r"),
                "max_adverse_r": row.get("max_adverse_r"),
                "same_candle_conflict": False,
                "tp1_seen": False,
            },
        )
    correct_value = row.get("correct")
    final_snapshot = _loads(row.get("final_decision_json"), {}) or {}
    context = _loads(row.get("context_json"), {}) or {}
    raw_snapshot = dict(final_snapshot.get("raw") or {})
    return {
        "signal_key": str(row.get("signal_key") or ""),
        "pair": str(row.get("pair") or ""),
        "label": cfg.ASSET_LABELS.get(str(row.get("pair") or ""), str(row.get("pair") or "")),
        "timeframe": str(row.get("timeframe") or ""),
        "analysis_timeframe": str(row.get("analysis_timeframe") or ""),
        "bias_timeframe": str(row.get("bias_timeframe") or ""),
        "reference_ts": str(row.get("reference_ts") or ""),
        "signal": str(row.get("signal") or "").upper(),
        "proposed_signal": str(row.get("proposed_signal") or "").upper(),
        "status": str(row.get("status") or ""),
        "outcome": str(row.get("outcome") or ""),
        "correct": None if pd.isna(correct_value) else bool(correct_value),
        "r_multiple": float(row.get("r_multiple") or 0.0),
        "max_favorable_r": float(row.get("max_favorable_r") or 0.0),
        "max_adverse_r": float(row.get("max_adverse_r") or 0.0),
        "exit_ts": row.get("exit_ts") or None,
        "score": float(row.get("score") or 0.0),
        "adx": float(row.get("adx") or 0.0),
        "style": str(row.get("style") or ""),
        "setup_grade": str(row.get("setup_grade") or ""),
        "actionable": bool(row.get("actionable")),
        "entry": row.get("entry") if pd.notna(row.get("entry")) else None,
        "stop_loss": row.get("stop_loss") if pd.notna(row.get("stop_loss")) else None,
        "take_profit": row.get("take_profit") if pd.notna(row.get("take_profit")) else None,
        "probabilities": _loads(row.get("probabilities_json"), {}),
        # This is the immutable decision/evidence captured at signal time; it
        # is deliberately not recomputed from today's model or later candles.
        "decision_snapshot": {
            "signal": str(final_snapshot.get("signal") or row.get("signal") or "HOLD"),
            "proposed_signal": str(final_snapshot.get("proposed_signal") or row.get("proposed_signal") or "HOLD"),
            "summary": str(final_snapshot.get("summary") or ""),
            "bias": str(final_snapshot.get("bias") or context.get("quality_bias") or "NEUTRAL"),
            "quality_bias": str(final_snapshot.get("quality_bias") or context.get("quality_bias") or "NEUTRAL"),
            "quality_factors": int(final_snapshot.get("quality_factors") or context.get("quality_factors") or 0),
            "style": str(final_snapshot.get("style") or row.get("style") or ""),
            "timeframes": dict(final_snapshot.get("timeframes") or {}),
            "checks": list(final_snapshot.get("checks") or []),
            "evidence": list(final_snapshot.get("evidence") or []),
            "raw": raw_snapshot,
        },
        "entry_context": {
            "phase": str(context.get("phase") or "unknown"),
            "liquidity_state": str(context.get("liquidity_state") or "unknown"),
            "trend": str(context.get("trend") or "unknown"),
            "pattern": str(context.get("pattern") or "none"),
            "freshness_status": str(context.get("freshness_status") or "unknown"),
            "point_source": str(context.get("point_source") or "unknown"),
            "risk_reward": float(context.get("risk_reward") or 0.0),
        },
        "failed_gates": list((_loads(row.get("final_decision_json"), {}) or {}).get("failed_gates", [])),
        "causes": causes,
        "prevention": prevention,
        "created_at": str(row.get("created_at") or ""),
        "updated_at": str(row.get("updated_at") or ""),
        "evaluated_at": str(row.get("evaluated_at") or "") or None,
    }


def review_payload(limit: int | None = None) -> dict[str, Any]:
    """Grade due signals and return review rows, metrics and cause counts."""
    grading = grade_pending_signals()
    # Bound table payload size, but calculate metrics against the full ledger.
    # A recent run of HOLD bars must not hide matured BUY/SELL outcomes that
    # have fallen outside the newest 200 rows.
    all_rows = tracker.fetch_signal_rows(limit=1_000_000)
    trigger_totals: dict[str, list[int]] = {
        "BOS": [0, 0], "ChoCH": [0, 0], "Sweep/reclaim": [0, 0],
    }
    for _, stored in all_rows.iterrows():
        if stored.get("status") != "MATURED" or pd.isna(stored.get("correct")) or not bool(stored.get("actionable")):
            continue
        features = _loads(stored.get("features_json"), {}) or {}
        triggers = {
            "BOS": any(float(features.get(key) or 0.0) == 1.0 for key in ("bos_bull", "bos_bear")),
            "ChoCH": any(float(features.get(key) or 0.0) == 1.0 for key in ("choch_bull", "choch_bear")),
            "Sweep/reclaim": any(float(features.get(key) or 0.0) == 1.0 for key in ("sweep_bull", "sweep_bear")),
        }
        for name, present in triggers.items():
            if present:
                trigger_totals[name][0] += 1
                trigger_totals[name][1] += int(bool(stored.get("correct")))
    candle_cache: dict[tuple[str, str], pd.DataFrame] = {}
    all_enriched = []
    for _, row in all_rows.iterrows():
        item = _enrich(row)
        if str(row.get("signal") or "").upper() in _DIRECTIONS and bool(row.get("actionable")):
            cache_key = (str(row.get("pair") or ""), str(row.get("timeframe") or ""))
            if cache_key not in candle_cache:
                candle_cache[cache_key] = data.ensure_data(*cache_key, refresh=False)
            future = _completed_future(candle_cache[cache_key], row.get("reference_ts"))
            item["stage_progress"] = _stage_progress(row, future)
        all_enriched.append(item)
    row_limit = max(1, int(limit or cfg.SIGNAL_REVIEW_ROW_LIMIT))
    recent = all_enriched[:row_limit]
    recent_keys = {row["signal_key"] for row in recent}
    reviewed_history = [
        row for row in all_enriched
        if row["signal_key"] not in recent_keys and (
            (row["status"] == "MATURED" and row["signal"] in _DIRECTIONS)
            or row["outcome"] in {"MISSED_2R", "AVOIDED_SL", "AVOIDED_EXPIRY"}
            or (row["status"] == "PENDING" and row["proposed_signal"] in _DIRECTIONS)
        )
    ]
    # Keep the latest working view plus every meaningful matured/pending
    # directional review, even when newer HOLD bars would otherwise bury it.
    enriched = recent + reviewed_history
    causes = Counter(
        str(item.get("code") or "") for row in all_enriched for item in row["causes"]
    )
    return {
        "grading": grading,
        "metrics": review_metrics(all_enriched),
        "trigger_metrics": [
            {"trigger": name, "matured": totals[0], "wins": totals[1],
             "win_rate": (100.0 * totals[1] / totals[0]) if totals[0] else None}
            for name, totals in trigger_totals.items()
        ],
        "rows": enriched,
        "cause_counts": [
            {"code": code, "count": int(count)} for code, count in causes.most_common()
        ],
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
        "note": (
            "Reference signal grades only. Broker-closed demo trades and local notes "
            "are stored separately; models are never promoted automatically."
        ),
    }
