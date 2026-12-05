"""Persistent de-duplication state for outbound alerts.

The scanner runs every hour, so the same completed-candle signal (or the same
take-profit stage) would otherwise be posted repeatedly. This module keeps a
small JSON ledger under ``data/cache/alerts.json`` and records the first time an
alert key is seen. It is intentionally best-effort: a missing or corrupt cache
must never block trading or alerting.
"""

from __future__ import annotations

import json
import os
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import config as cfg

_BUCKET_LIMIT = 2_000


class AlertState:
    """JSON-backed first-seen ledger for signals, events and TP stages."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = Path(path or cfg.ALERT_STATE_PATH)

    def _load(self) -> dict[str, Any]:
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError, TypeError):
            payload = {}
        if not isinstance(payload, dict):
            payload = {}
        for bucket in ("signals", "events", "tp_levels"):
            table = payload.get(bucket)
            if not isinstance(table, dict):
                payload[bucket] = {}
        return payload

    def _save(self, payload: dict[str, Any]) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            handle = tempfile.NamedTemporaryFile(
                "w",
                encoding="utf-8",
                dir=str(self.path.parent),
                prefix=".alerts-",
                suffix=".tmp",
                delete=False,
            )
            try:
                json.dump(payload, handle, ensure_ascii=False, separators=(",", ":"))
                handle.flush()
                os.fsync(handle.fileno())
            finally:
                handle.close()
            os.replace(handle.name, self.path)
        except OSError:  # pragma: no cover - best-effort cache
            try:
                os.unlink(handle.name)
            except (OSError, UnboundLocalError):
                pass

    @staticmethod
    def _prune(table: dict[str, Any]) -> None:
        overflow = len(table) - _BUCKET_LIMIT
        if overflow <= 0:
            return
        for key in list(table)[:overflow]:
            table.pop(key, None)

    def first_seen(self, bucket: str, key: str) -> bool:
        """Record ``key`` and return True only the first time it is seen."""
        if not key:
            return True
        payload = self._load()
        table = payload.setdefault(bucket, {})
        if key in table:
            return False
        table[key] = datetime.now(timezone.utc).isoformat()
        self._prune(table)
        self._save(payload)
        return True

    def should_send_signal(
        self,
        pair: str,
        timeframe: str,
        signal: str,
        candle_ts: str,
    ) -> bool:
        """Deduplicate one completed-candle signal."""
        key = f"{pair}|{timeframe}|{signal}|{candle_ts or 'unknown'}"
        return self.first_seen("signals", key)

    def should_send_event(self, key: str) -> bool:
        """Deduplicate a non-signal event (heartbeat, risk pause, etc.)."""
        return self.first_seen("events", key)

    def should_send_tp(self, trade_id: str, label: str) -> bool:
        """Deduplicate a staged take-profit alert for one open trade."""
        return self.first_seen("tp_levels", f"{trade_id}|{label}")

    def should_send_daily(self, day: str) -> bool:
        """Return True once per UTC day for the daily summary."""
        return self.first_seen("events", f"daily-summary|{day}")
