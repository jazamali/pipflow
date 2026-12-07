#!/usr/bin/env python3
"""Run one completed-candle scan and publish static dashboard snapshots.

GitHub Actions commits the generated JSON assets; Cloudflare then serves them
through the authenticated Worker. The Worker never runs the Python engine.
"""

from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import api_server
import config as cfg
import data_manager as data
import main
import signal_review
from alert_state import AlertState
from decision_engine import Decision
from telegram_notifier import TelegramNotifier
from scripts.export_journal_snapshot import export_snapshot as export_journal_snapshot


PUBLIC = ROOT / "dashboard" / "public"
REQUIRED_PROVIDER_SECRETS = (
    "OANDA_API_KEY", "OANDA_ACCOUNT_ID", "TWELVEDATA_API_KEY", "FINNHUB_API_KEY",
    "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID",
)


def _require_provider_secrets() -> None:
    missing = [name for name in REQUIRED_PROVIDER_SECRETS if not cfg.get_secret(name)]
    if missing:
        raise SystemExit("Cannot publish a live scan; add these GitHub Actions secrets: " + ", ".join(missing))


def _hold_stale_rows(rows: list[dict[str, Any]]) -> int:
    """Fail closed when inputs are stale or that market is closed."""
    blocked = 0
    for row in rows:
        if row.get("error"):
            continue
        freshness = data.freshness_status(
            row.get("price_age_minutes"),
            pair=str(row.get("pair") or ""),
            timeframe=str(row.get("timeframe") or ""),
        )
        row["snapshot_data_status"] = freshness["status"]
        if not freshness["stale"] and not freshness["market_closed"]:
            continue
        final = row.get("final_decision") or {}
        direction = str(final.get("signal") or row.get("signal") or "HOLD")
        if direction in {"BUY", "SELL"}:
            final["proposed_signal"] = final.get("proposed_signal") or direction
            final["signal"] = "HOLD"
            final["actionable"] = False
            final["hold_reason"] = str(freshness["warning"] or "Market is closed")
            final["summary"] = "HOLD · " + final["hold_reason"]
            final["failed_gates"] = list(final.get("failed_gates") or []) + ["Current completed-candle data required"]
            row["final_decision"] = final
            row["signal"] = "HOLD"
            row["should_trade"] = False
            row["reasons"] = list(row.get("reasons") or []) + [str(freshness["warning"] or "Market closed; no current entry")]
            blocked += 1
    return blocked


def _send_scan_alerts(rows: list[dict[str, Any]], notifier: TelegramNotifier) -> None:
    state = AlertState()
    for row in rows:
        final = row.get("final_decision") or {}
        signal = str(final.get("signal") or "HOLD")
        if not final.get("actionable") or signal not in {"BUY", "SELL"}:
            continue
        pair, timeframe = str(row.get("pair") or ""), str(row.get("timeframe") or "")
        if not state.should_send_signal(pair, timeframe, signal, str(row.get("reference_ts") or "")):
            continue
        analysis = row.get("analysis") or {}
        reasons = list(row.get("reasons") or [])
        item = Decision(
            signal=signal,
            score=float(row.get("score") or 50.0),
            probabilities={str(k): float(v) for k, v in (row.get("probabilities") or {}).items()},
            reasons=reasons,
            news_lockout=bool(row.get("news_lockout")),
        )
        notifier.send_signal(
            pair,
            timeframe,
            item,
            levels={
                "entry": row.get("entry"),
                "stop_loss": row.get("stop_loss"),
                "take_profit": row.get("take_profit"),
                "take_profit_levels": row.get("take_profit_levels") or [],
                "risk_reward": (row.get("risk") or {}).get("risk_reward"),
                "style": row.get("style"),
                "bias": row.get("bias"),
            },
            reason=str(final.get("summary") or "Completed-candle scan; reference only."),
        )


def _config_snapshot() -> dict[str, Any]:
    return {
        "pairs": list(cfg.PAIRS),
        "featured_pairs": list(cfg.FEATURED_PAIRS),
        "labels": cfg.ASSET_LABELS,
        "timeframes": list(cfg.TIMEFRAMES),
        "entry_timeframes": list(cfg.ENTRY_TIMEFRAMES),
        "analysis_timeframes": list(cfg.ANALYSIS_TIMEFRAMES),
        "bias_timeframes": list(cfg.BIAS_TIMEFRAMES),
        "weights": cfg.ENGINE_WEIGHTS,
        "min_risk_reward": cfg.MIN_RISK_REWARD,
        "take_profit_ladder": [
            {"label": label, "ratio": ratio, "allocation": allocation, "instruction": instruction}
            for label, ratio, allocation, instruction in cfg.TAKE_PROFIT_LADDER
        ],
        "risk": {
            "risk_per_trade": cfg.RISK_PER_TRADE,
            "daily_limit": cfg.DAILY_DRAWDOWN_LIMIT,
            "weekly_limit": cfg.WEEKLY_DRAWDOWN_LIMIT,
            "total_limit": cfg.TOTAL_DRAWDOWN_LIMIT,
        },
    }


def _compact_candles(candles: list[dict[str, Any]], limit: int = 240) -> list[dict[str, Any]]:
    out = []
    for candle in candles[-limit:]:
        if not isinstance(candle, dict):
            continue
        ts = candle.get("timestamp_utc")
        try:
            o, h, l, c = (float(candle.get(k)) for k in ("open", "high", "low", "close"))
        except (TypeError, ValueError):
            continue
        if not ts or any(v != v for v in (o, h, l, c)):  # NaN check
            continue
        row = {"timestamp_utc": ts, "open": o, "high": h, "low": l, "close": c}
        vol = candle.get("volume")
        if vol is not None:
            try:
                row["volume"] = float(vol)
            except (TypeError, ValueError):
                pass
        out.append(row)
    return out


def _detail_key(pair: str, timeframe: str, bias_timeframe: str) -> str:
    return f"{pair}:{timeframe}:{bias_timeframe}"


def _build_details(rows: list[dict[str, Any]], *, style: str, no_news: bool, bias_timeframe: str) -> dict[str, Any]:
    details: dict[str, Any] = {}
    for row in rows:
        if not isinstance(row, dict) or row.get("error"):
            continue
        pair = str(row.get("pair") or "")
        timeframe = str(row.get("timeframe") or "")
        if not pair or not timeframe:
            continue
        try:
            payload = api_server._cached_analysis(pair, timeframe, style, no_news, bias_timeframe)
        except Exception:
            continue
        compact = dict(payload)
        compact["candles"] = _compact_candles(payload.get("candles") or [], limit=240)
        # Drop bulky/unused fields for hosted snapshot mode.
        compact.pop("dxy_reference", None)
        compact["data_mode"] = "scheduled_snapshot"
        details[_detail_key(pair, timeframe, str(row.get("bias_timeframe") or bias_timeframe))] = compact
    return details


def publish() -> None:
    started = time.monotonic()
    _require_provider_secrets()
    style, bias_tf = cfg.DEFAULT_AGENT_STYLE, cfg.DEFAULT_BIAS_TIMEFRAME
    rows = api_server._build_signals_payload(style, False, bias_tf, include_bias_alternatives=False)
    blocked_stale = _hold_stale_rows(rows)
    fresh_rows = sum(row.get("snapshot_data_status") == "fresh" for row in rows)
    if not fresh_rows:
        raise SystemExit("Cannot publish a live snapshot: no candidate has a fresh completed candle. Check provider credentials and data-source access.")
    if rows:
        api_server._write_signal_files(rows, api_server._pick_recommended_setups(rows))
    cache_key = f"signals:{style}:False:{bias_tf}"
    api_server._seed_cache(cache_key, lambda: rows)
    details = _build_details(rows, style=style, no_news=False, bias_timeframe=bias_tf)

    notifier = TelegramNotifier()
    _send_scan_alerts(rows, notifier)
    now = datetime.now(timezone.utc)
    stale = [
        f"{row.get('pair')} {row.get('timeframe')} · {row.get('price_age_minutes')}m old"
        for row in rows
        if row.get("price_age_minutes") is not None and float(row["price_age_minutes"]) > 30.0
    ]
    errors = [f"{row.get('pair')} {row.get('timeframe')}" for row in rows if row.get("error")]
    if AlertState().should_send_event(f"heartbeat|{now:%Y-%m-%dT%H}"):
        notifier.send_heartbeat({
            "UTC": now.strftime("%Y-%m-%d %H:%M"),
            "Pairs scanned": len(rows),
            "Actionable": sum(bool((row.get("final_decision") or {}).get("actionable")) for row in rows),
            "Stale": len(stale),
            "Errors": len(errors),
        }, stale=stale, errors=errors)
    try:
        grading = signal_review.grade_pending_signals()
        for item in grading.get("matured_signals", []):
            notifier.send_signal_grade(
                str(item.get("pair") or ""), str(item.get("timeframe") or ""),
                str(item.get("signal") or ""), str(item.get("outcome") or ""),
                r_multiple=float(item.get("r_multiple") or 0.0), causes=item.get("causes"),
            )
        main._maybe_daily_summary(notifier, grading, quiet=False)
    except Exception as exc:
        print(f"[snapshot] signal grading skipped: {type(exc).__name__}: {exc}")
    try:
        import execution_engine
        equity = execution_engine.ExecutionEngine().account_equity() or 0.0
        main._notify_risk(notifier, equity)
    except Exception as exc:
        print(f"[snapshot] risk status unavailable: {type(exc).__name__}: {exc}")

    export_journal_snapshot()
    generated_at = datetime.now(timezone.utc).isoformat()
    system = api_server.system_payload()
    automation = api_server.automation_payload(style, False, bias_tf)
    automation["mode"] = "scheduled_snapshot"
    automation["status"] = "scheduled"
    automation["schedule"] = {
        "expression": "7 */4 * * *",
        "cadence": "every 4 hours",
        "next_run": api_server.automation_payload(style, False, bias_tf)["schedule"]["next_run"],
    }
    system["mode"] = "scheduled_snapshot"
    system["time"] = generated_at
    system["services"] = [
        {**service, "detail": "Scheduled scan · every 4 hours · last snapshot " + generated_at}
        if service.get("name") == "24/7 scheduler" else service
        for service in system.get("services", [])
    ]

    PUBLIC.mkdir(parents=True, exist_ok=True)
    (PUBLIC / "workspace-snapshot.json").write_text(
        json.dumps({
            "generated_at": generated_at,
            "data_mode": "scheduled_snapshot",
            "system": system,
            "automation": automation,
            "config": _config_snapshot(),
            "details": details,
        }, separators=(",", ":"), default=str),
        encoding="utf-8",
    )
    elapsed = time.monotonic() - started
    print(f"[snapshot] published {len(rows)} scan rows at {generated_at}; stale/closed candidates held: {blocked_stale}; runtime {elapsed:.1f}s")


if __name__ == "__main__":
    publish()
