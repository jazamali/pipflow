"""OANDA v20 demo order execution and position monitoring.

Live endpoints are blocked unless ``OANDA_ENV=live`` **and**
``ALLOW_LIVE_TRADING=yes`` are both explicitly set by the user.
"""

from __future__ import annotations

import json
import os
from typing import Any

import numpy as np
import requests

import config as cfg
import performance_tracker as tracker
from risk_manager import PositionSize
from telegram_notifier import TelegramNotifier


class ExecutionError(RuntimeError):
    """Raised when an order cannot be submitted or monitored."""


def _first_path(record: dict[str, Any], *paths: tuple[str, ...]) -> Any:
    """Return the first non-empty value found at nested dictionary paths."""
    for path in paths:
        current: Any = record
        for key in path:
            if not isinstance(current, dict) or key not in current:
                current = None
                break
            current = current[key]
        if current not in (None, ""):
            return current
    return None


def _as_float(value: Any) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _as_text(value: Any) -> str:
    return "" if value is None else str(value).strip()


class ExecutionEngine:
    """Thin wrapper around the OANDA v20 REST API."""

    def __init__(self, notifier: TelegramNotifier | None = None) -> None:
        self.notifier = notifier or TelegramNotifier()

    @property
    def dry_run(self) -> bool:
        """True when credentials are missing (orders are logged only)."""
        return not (cfg.get_secret("OANDA_API_KEY") and cfg.get_secret("OANDA_ACCOUNT_ID"))

    def _headers(self) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {cfg.get_secret('OANDA_API_KEY', required=True)}",
            "Content-Type": "application/json",
        }

    def _account_url(self, suffix: str = "") -> str:
        if cfg.is_live_environment() and os.getenv("ALLOW_LIVE_TRADING", "").lower() != "yes":
            raise ExecutionError(
                "LIVE trading is blocked: set ALLOW_LIVE_TRADING=yes only with explicit approval"
            )
        account = cfg.get_secret("OANDA_ACCOUNT_ID", required=True)
        return f"{cfg.oanda_base_url()}/accounts/{account}{suffix}"

    def account_equity(self) -> float:
        """Return current account NAV, or 0.0 in dry-run mode."""
        if self.dry_run:
            return 0.0
        try:
            response = requests.get(self._account_url(), headers=self._headers(), timeout=20)
            response.raise_for_status()
            return float(response.json()["account"]["nav"])
        except (requests.RequestException, KeyError, ValueError, ExecutionError) as exc:
            raise ExecutionError(f"Failed to read account equity: {exc}") from exc

    def place_market_order(
        self,
        pair: str,
        signal: str,
        sizing: PositionSize,
    ) -> dict[str, Any]:
        """Submit a market order with broker-side SL/TP."""
        if signal not in {"BUY", "SELL"}:
            raise ExecutionError(f"Cannot execute signal: {signal!r}")
        signed_units = sizing.units if signal == "BUY" else -sizing.units
        ladder = "\n".join(
            f"  {level['label']} {float(level['ratio']):g}R @ {float(level['price']):.5f} "
            f"({float(level['allocation']) * 100:.0f}%)"
            for level in sizing.take_profit_levels
        )
        if self.dry_run:
            print(
                f"[execution:dry-run] {signal} {pair} {signed_units} units "
                f"SL {sizing.stop_loss:.5f} TP {sizing.take_profit:.5f}"
            )
            if ladder:
                print(f"[execution:dry-run] staged TP ladder:\n{ladder}")
            return {"dry_run": True, "pair": pair, "signal": signal, "units": signed_units}

        body = {
            "order": {
                "instrument": pair,
                "units": str(signed_units),
                "type": "MARKET",
                "positionFill": "DEFAULT",
                "stopLossOnFill": {"price": f"{sizing.stop_loss:.5f}"},
                "takeProfitOnFill": {"price": f"{sizing.take_profit:.5f}"},
            }
        }
        try:
            response = requests.post(
                self._account_url("/orders"),
                headers=self._headers(),
                json=body,
                timeout=30,
            )
            response.raise_for_status()
            result: dict[str, Any] = response.json()
        except requests.RequestException as exc:
            message = f"Order failed for {pair}: {exc}"
            self.notifier.send_error(message)
            raise ExecutionError(message) from exc
        message = f"✅ Order filled: {signal} {pair} {signed_units} units"
        if ladder:
            message += f"\nStaged TP ladder:\n{ladder}"
        self.notifier.send_message(message)
        result.update(self.journal_ids(result))
        return result

    @staticmethod
    def journal_ids(order_result: dict[str, Any]) -> dict[str, str]:
        """Extract broker ids and fill time from an OANDA order response."""
        trade_id = _first_path(
            order_result,
            ("tradeOpened", "id"),
            ("tradeOpened", "tradeID"),
            ("orderFillTransaction", "tradeOpenedID"),
            ("_journal_trade_id",),
        )
        order_id = _first_path(
            order_result,
            ("orderCreateTransaction", "id"),
            ("order", "id"),
            ("orderFillTransaction", "id"),
            ("_journal_order_id",),
            ("id",),
        )
        fill_time = _first_path(
            order_result,
            ("orderFillTransaction", "time"),
            ("orderCreateTransaction", "time"),
            ("_journal_fill_time",),
        )
        return {
            "broker_id": _as_text(trade_id or order_id),
            "broker_order_id": _as_text(order_id),
            "broker_trade_id": _as_text(trade_id),
            "fill_time": _as_text(fill_time),
            "_journal_order_id": _as_text(order_id),
            "_journal_trade_id": _as_text(trade_id),
            "_journal_fill_time": _as_text(fill_time),
        }

    def fetch_closed_trades(self, limit: int = 100) -> list[dict[str, Any]]:
        """Return completed OANDA trades for journal reconciliation."""
        if self.dry_run:
            return []
        try:
            response = requests.get(
                self._account_url(f"/trades?state=CLOSED&count={int(limit)}"),
                headers=self._headers(),
                timeout=20,
            )
            response.raise_for_status()
            payload = response.json()
        except (requests.RequestException, ExecutionError, ValueError) as exc:
            raise ExecutionError(f"Failed to fetch closed trades: {exc}") from exc
        if isinstance(payload, list):
            return [item for item in payload if isinstance(item, dict)]
        return [item for item in dict(payload).get("trades", []) if isinstance(item, dict)]

    def sync_journal(self, limit: int = 100, *, notify: bool = False) -> list[int]:
        """Match broker-closed demo trades to stored plans and journal them."""
        pending = tracker.fetch_pending_orders(limit=limit)
        if pending.empty:
            return []
        closed = self.fetch_closed_trades(limit=limit)
        if not closed:
            return []
        logged: list[int] = []
        used: set[str] = set()
        for trade in closed:
            broker_trade_id = _as_text(
                _first_path(trade, ("id",), ("tradeID",), ("tradeId",))
            )
            match: dict[str, Any] | None = None
            if broker_trade_id:
                candidates = pending[pending["broker_trade_id"] == broker_trade_id]
                if not candidates.empty:
                    match = dict(candidates.iloc[0])
            if match is None:
                instrument = _as_text(
                    _first_path(trade, ("instrument",), ("pair",))
                )
                units = _as_float(
                    _first_path(trade, ("initialUnits",), ("units",))
                )
                price = _as_float(
                    _first_path(trade, ("initialPrice",), ("price",))
                )
                for _, candidate in pending.iterrows():
                    candidate_units = _as_float(candidate.get("units"))
                    candidate_price = _as_float(candidate.get("entry"))
                    if (
                        _as_text(candidate.get("pair")) == instrument
                        and np.sign(units) == np.sign(candidate_units)
                        and abs(price - candidate_price) <= max(abs(candidate_price) * 1e-4, 1e-8)
                    ):
                        match = dict(candidate)
                        break
            if match is None or _as_text(match.get("broker_id")) in used:
                continue
            exit_price = _as_float(
                _first_path(trade, ("averageClosePrice",), ("closePrice",), ("close",))
            )
            exit_ts = _as_text(
                _first_path(trade, ("closeTime",), ("exit_ts",), ("time",))
            )
            pnl = _as_float(_first_path(trade, ("realizedPL",), ("pl",), ("profit",)))
            if exit_price <= 0 or not exit_ts:
                print(f"[journal] skipped broker trade {broker_trade_id or 'unknown'}: no close price/time")
                continue
            try:
                trade_row_id = tracker.log_trade(
                    pair=str(match["pair"]),
                    timeframe=str(match["timeframe"]),
                    entry_ts=str(_first_path(trade, ("openTime",)) or match.get("entry_ts") or ""),
                    exit_ts=exit_ts,
                    entry=float(match["entry"]),
                    exit_price=exit_price,
                    pnl=pnl,
                    features=self._pending_features(match),
                    broker_trade_id=broker_trade_id or None,
                    broker_order_id=_as_text(match.get("broker_order_id")) or None,
                    side=str(match.get("side") or "BUY"),
                    units=float(match.get("units") or 0.0),
                    style=str(match.get("style") or ""),
                    setup_grade=str(match.get("setup_grade") or ""),
                )
            except tracker.TrackerError as exc:
                print(f"[journal] skipped broker trade {broker_trade_id or 'unknown'}: {exc}")
                continue
            tracker.delete_pending_order(str(match["broker_id"]))
            used.add(str(match["broker_id"]))
            logged.append(trade_row_id)
            if notify:
                risk_distance = abs(float(match.get("entry") or 0) - float(match.get("stop_loss") or 0))
                side = str(match.get("side") or "BUY")
                direction = 1.0 if side == "BUY" else -1.0
                r_multiple = ((exit_price - float(match["entry"])) * direction / risk_distance) if risk_distance > 0 else 0.0
                self.notifier.send_trade_closed(
                    str(match["pair"]), str(match["timeframe"]), side,
                    float(match["entry"]), exit_price, pnl,
                    r_multiple=r_multiple, style=str(match.get("style") or ""),
                    setup_grade=str(match.get("setup_grade") or ""),
                )
        return logged

    @staticmethod
    def _pending_features(match: dict[str, Any]) -> dict[str, Any]:
        """Decode the stored feature snapshot for a closed trade."""
        raw = str(match.get("features_json") or "{}")
        try:
            payload = json.loads(raw)
        except (TypeError, ValueError):
            return {}
        return payload if isinstance(payload, dict) else {}

    def monitor_positions(self) -> list[dict[str, Any]]:
        """Return currently open OANDA positions."""
        if self.dry_run:
            return []
        try:
            response = requests.get(self._account_url("/positions"), headers=self._headers(), timeout=20)
            response.raise_for_status()
            return list(response.json().get("positions", []))
        except (requests.RequestException, ExecutionError) as exc:
            raise ExecutionError(f"Failed to monitor positions: {exc}") from exc

    def fetch_price(self, pair: str, side: str = "BUY") -> float:
        """Fetch the executable closeout quote for an open position."""
        if self.dry_run:
            return 0.0
        if side not in {"BUY", "SELL"}:
            raise ExecutionError(f"Unsupported position side: {side!r}")
        try:
            response = requests.get(
                self._account_url(f"/pricing?instruments={pair}"),
                headers=self._headers(),
                timeout=20,
            )
            response.raise_for_status()
            prices = response.json().get("prices", [])
            instrument = next(
                (row for row in prices if str(row.get("instrument")) == pair), None
            )
            if not instrument:
                raise ExecutionError(f"No OANDA quote returned for {pair}")
            field = "closeoutBid" if side == "BUY" else "closeoutAsk"
            price = _as_float(instrument.get(field))
            if price <= 0:
                raise ExecutionError(f"Invalid OANDA {field} quote for {pair}")
            return price
        except (requests.RequestException, ValueError, ExecutionError) as exc:
            raise ExecutionError(f"Failed to fetch closeout price for {pair}: {exc}") from exc

    def close_position(self, pair: str) -> dict[str, Any]:
        """Close all open positions for a pair."""
        if self.dry_run:
            print(f"[execution:dry-run] close {pair}")
            return {"dry_run": True, "pair": pair}
        result: dict[str, Any] = {}
        try:
            for side in ("longUnits", "shortUnits"):
                response = requests.post(
                    self._account_url(f"/positions/{pair}/close"),
                    headers=self._headers(),
                    json={side: "ALL"},
                    timeout=30,
                )
                response.raise_for_status()
                result[side] = response.json()
            return result
        except requests.RequestException as exc:
            raise ExecutionError(f"Failed to close {pair}: {exc}") from exc
