#!/usr/bin/env python3
"""Export an honest read-only Journal snapshot for an offline dashboard preview."""

from __future__ import annotations

import json
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import pandas as pd

import signal_review

JOURNAL_DB = ROOT / "data" / "journal" / "signal_outcomes.db"
TRADES_DB = ROOT / "data" / "journal" / "trades.db"
OUTPUT = ROOT / "dashboard" / "public" / "journal-snapshot.json"
SCAN_INPUT = ROOT / "data" / "signals" / "latest_scan.json"
SCAN_OUTPUT = ROOT / "dashboard" / "public" / "scan-snapshot.json"


def _read_rows(path: Path, table: str) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    try:
        return [dict(row) for row in connection.execute(f"SELECT * FROM {table} ORDER BY id DESC")]
    except sqlite3.Error:
        return []
    finally:
        connection.close()


def _trade_payload(rows: list[dict[str, Any]]) -> dict[str, Any]:
    pnls = [float(row.get("pnl") or 0.0) for row in rows[:100]]
    gains = sum(pnl for pnl in pnls if pnl > 0)
    losses = -sum(pnl for pnl in pnls if pnl < 0)
    mean = sum(pnls) / len(pnls) if pnls else 0.0
    variance = sum((pnl - mean) ** 2 for pnl in pnls) / len(pnls) if pnls else 0.0
    std = variance**0.5
    peak = 0.0
    max_drawdown = 0.0
    cumulative = 0.0
    for pnl in reversed(pnls):
        cumulative += pnl
        peak = max(peak, cumulative)
        if peak > 0:
            max_drawdown = max(max_drawdown, (peak - cumulative) / peak)
    trades: list[dict[str, Any]] = []
    for row in rows[:100]:
        try:
            snapshot = json.loads(str(row.get("features_json") or "{}"))
        except (TypeError, ValueError):
            snapshot = {}
        trades.append({key: row.get(key) for key in (
            "id", "pair", "timeframe", "entry_ts", "exit_ts", "entry", "exit_price",
            "pnl", "result", "side", "units", "style", "setup_grade", "broker_trade_id",
        )} | {"snapshot": snapshot})
    return {
        "metrics": {
            "trade_count": float(len(pnls)),
            "win_rate": float(sum(pnl > 0 for pnl in pnls) / len(pnls) * 100) if pnls else 0.0,
            "sharpe": float(mean / std * (252**0.5)) if std else 0.0,
            "profit_factor": float(gains / losses) if losses else 0.0,
            "max_drawdown": max_drawdown * 100.0,
            "total_pnl": sum(pnls),
        },
        "trades": trades,
    }


def export_snapshot() -> None:
    signal_rows = _read_rows(JOURNAL_DB, "signal_outcomes")
    all_enriched = [signal_review._enrich(pd.Series(row)) for row in signal_rows]
    # A compact offline preview: latest 50 HOLD/context rows plus every
    # directional, matured, pending or counterfactual outcome below.
    recent = all_enriched[:50]
    recent_keys = {row["signal_key"] for row in recent}
    reviewed_history = [
        row for row in all_enriched
        if row["signal_key"] not in recent_keys and (
            (row["status"] == "MATURED" and row["signal"] in {"BUY", "SELL"})
            or row["outcome"] in {"MISSED_2R", "AVOIDED_SL", "AVOIDED_EXPIRY"}
            or (row["status"] == "PENDING" and row["proposed_signal"] in {"BUY", "SELL"})
        )
    ]
    enriched = recent + reviewed_history
    causes: dict[str, int] = {}
    for row in all_enriched:
        for cause in row.get("causes", []):
            code = str(cause.get("code") or "")
            causes[code] = causes.get(code, 0) + 1
    grading = {
        "scanned": 0,
        "graded": 0,
        "missed_2r": 0,
        "avoided": 0,
    }
    snapshot = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "performance": _trade_payload(_read_rows(TRADES_DB, "trades")),
        "signal_review": {
            "grading": grading,
            "metrics": signal_review.review_metrics(all_enriched),
            "rows": enriched,
            "cause_counts": [{"code": code, "count": count} for code, count in sorted(causes.items(), key=lambda item: -item[1])],
            "evaluated_at": datetime.now(timezone.utc).isoformat(),
            "note": "Read-only local journal snapshot. It does not grade new candles while the API is offline.",
        },
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(snapshot, separators=(",", ":"), default=str), encoding="utf-8")
    if SCAN_INPUT.exists():
        try:
            scan_snapshot = json.loads(SCAN_INPUT.read_text(encoding="utf-8"))
            if isinstance(scan_snapshot, dict) and isinstance(scan_snapshot.get("scan_rows"), list):
                SCAN_OUTPUT.write_text(
                    json.dumps(scan_snapshot, separators=(",", ":"), default=str),
                    encoding="utf-8",
                )
        except (OSError, json.JSONDecodeError):
            pass
    print(f"Exported {len(enriched)} visible of {len(all_enriched)} stored signal rows to {OUTPUT.relative_to(ROOT)}")


if __name__ == "__main__":
    export_snapshot()
