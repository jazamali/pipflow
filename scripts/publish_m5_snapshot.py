#!/usr/bin/env python3
"""Lightweight M5-only scan for high-frequency local/self-hosted runs.

Optimized for speed: only scans M5 timeframes, skips heavy fundamental/sentiment
on every run (uses cached macro/sentiment), publishes minimal snapshots.
"""

from __future__ import annotations

import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import api_server
import config as cfg
import data_manager as data
from alert_state import AlertState
from decision_engine import Decision
from telegram_notifier import TelegramNotifier

PUBLIC = ROOT / "dashboard" / "public"
M5_TIMEFRAMES = ["M5"]
REQUIRED_SECRETS = (
    "OANDA_API_KEY", "OANDA_ACCOUNT_ID", "TWELVEDATA_API_KEY",
    "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID",
)


def _require_secrets() -> None:
    missing = [name for name in REQUIRED_SECRETS if not cfg.get_secret(name)]
    if missing:
        raise SystemExit(f"Missing secrets: {', '.join(missing)}")


def _hold_stale_rows(rows: list[dict[str, Any]]) -> int:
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


def _send_alerts(rows: list[dict[str, Any]], notifier: TelegramNotifier) -> None:
    state = AlertState()
    for row in rows:
        final = row.get("final_decision") or {}
        signal = str(final.get("signal") or "HOLD")
        if not final.get("actionable") or signal not in {"BUY", "SELL"}:
            continue
        pair, timeframe = str(row.get("pair") or ""), str(row.get("timeframe") or "")
        if not state.should_send_signal(pair, timeframe, signal, str(row.get("reference_ts") or "")):
            continue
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
            reason=str(final.get("summary") or "M5 completed-candle scan; reference only."),
        )


def _build_m5_details(rows: list[dict[str, Any]], style: str, bias_tf: str) -> dict[str, Any]:
    details: dict[str, Any] = {}
    for row in rows:
        if not isinstance(row, dict) or row.get("error"):
            continue
        pair = str(row.get("pair") or "")
        timeframe = str(row.get("timeframe") or "")
        if not pair or not timeframe:
            continue
        try:
            payload = api_server._cached_analysis(pair, timeframe, style, False, bias_tf)
        except Exception:
            continue
        compact = dict(payload)
        # Keep only last 120 candles for M5 (10 hours)
        compact["candles"] = [
            {"timestamp_utc": c.get("timestamp_utc"), "open": float(c["open"]), "high": float(c["high"]),
             "low": float(c["low"]), "close": float(c["close"]),
             **({"volume": float(c["volume"])} if c.get("volume") is not None else {})}
            for c in (payload.get("candles") or [])[-120:]
            if isinstance(c, dict) and all(k in c for k in ("timestamp_utc", "open", "high", "low", "close"))
        ]
        compact.pop("dxy_reference", None)
        compact["data_mode"] = "m5_snapshot"
        details[f"{pair}:{timeframe}:{row.get('bias_timeframe') or bias_tf}"] = compact
    return details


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


def publish_m5() -> None:
    started = time.monotonic()
    _require_secrets()

    style, bias_tf = cfg.DEFAULT_AGENT_STYLE, cfg.DEFAULT_BIAS_TIMEFRAME

    # Build M5-only signals (faster: fewer timeframes)
    rows = api_server._build_signals_payload(style, False, bias_tf, include_bias_alternatives=False)
    rows = [r for r in rows if r.get("timeframe") in M5_TIMEFRAMES]

    blocked_stale = _hold_stale_rows(rows)
    fresh_rows = sum(row.get("snapshot_data_status") == "fresh" for row in rows)
    if not fresh_rows:
        raise SystemExit("No fresh M5 candles. Check data providers.")

    # Write signal files for dashboard
    if rows:
        api_server._write_signal_files(rows, api_server._pick_recommended_setups(rows))

    # Send Telegram alerts for actionable BUY/SELL
    notifier = TelegramNotifier()
    _send_alerts(rows, notifier)

    # Build minimal workspace snapshot (M5 details only)
    details = _build_m5_details(rows, style, bias_tf)
    now = datetime.now(timezone.utc)
    generated_at = now.isoformat()

    system = api_server.system_payload()
    system["mode"] = "m5_snapshot"
    system["time"] = generated_at
    system["services"] = [
        {**s, "detail": "M5 high-freq scan · every 5 min · last " + generated_at}
        if s.get("name") == "24/7 scheduler" else s
        for s in system.get("services", [])
    ]

    PUBLIC.mkdir(parents=True, exist_ok=True)
    (PUBLIC / "workspace-snapshot.json").write_text(
        json.dumps({
            "generated_at": generated_at,
            "data_mode": "m5_snapshot",
            "system": system,
            "config": _config_snapshot(),
            "details": details,
        }, separators=(",", ":"), default=str),
        encoding="utf-8",
    )

    # Also update scan-snapshot.json with M5 rows
    (PUBLIC / "scan-snapshot.json").write_text(
        json.dumps({
            "generated_at": generated_at,
            "reference_only": True,
            "final_authority": "finalize_decision()",
            "recommended_by_pair": {r["pair"]: r for r in rows if not r.get("error")},
        }, separators=(",", ":"), default=str),
        encoding="utf-8",
    )

    elapsed = time.monotonic() - started
    print(f"[m5-snapshot] published {len(rows)} M5 rows at {generated_at}; stale held: {blocked_stale}; runtime {elapsed:.1f}s")


if __name__ == "__main__":
    publish_m5()