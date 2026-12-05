"""Telegram alerting for signals, staged targets, trades, risk and summaries.

The client is dependency-light (``requests`` only) and handles the operational
details that matter for a 24/7 cron bot: per-category chat routing, HTML-safe
text, 4096-character chunking, and retry/backoff on rate limits.
"""

from __future__ import annotations

import html
import time
from typing import Any, Iterable

import requests

import config as cfg
from decision_engine import Decision

_RETRY_ATTEMPTS = 4


def _fmt(value: Any, digits: int = 5) -> str:
    """Format a price-like value for display, tolerating missing data."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    if number == 0:
        return "0"
    magnitude = abs(number)
    if magnitude >= 1_000:
        return f"{number:,.2f}"
    if magnitude >= 1:
        return f"{number:.{min(digits, 4)}f}".rstrip("0").rstrip(".")
    return f"{number:.{digits}f}".rstrip("0").rstrip(".")


def _escape(text: Any) -> str:
    return html.escape(str(text), quote=False)


def _chunks(text: str, limit: int) -> Iterable[str]:
    """Split ``text`` into Telegram-sized chunks, preferring newline breaks."""
    if len(text) <= limit:
        yield text
        return
    remaining = text
    while len(remaining) > limit:
        split = remaining.rfind("\n", 0, limit)
        if split <= 0:
            split = limit
        yield remaining[:split]
        remaining = remaining[split:].lstrip("\n")
    if remaining:
        yield remaining


class TelegramNotifier:
    """Small, dependency-light Telegram Bot API client."""

    def __init__(
        self,
        token: str | None = None,
        chat_id: str | None = None,
        *,
        dry_run: bool | None = None,
        signals_chat_id: str | None = None,
        errors_chat_id: str | None = None,
        summary_chat_id: str | None = None,
        alert_level: str | None = None,
    ) -> None:
        self.token = token if token is not None else cfg.get_secret("TELEGRAM_BOT_TOKEN")
        self.chat_id = chat_id if chat_id is not None else cfg.get_secret("TELEGRAM_CHAT_ID")
        self.signals_chat_id = (
            signals_chat_id
            if signals_chat_id is not None
            else cfg.get_secret("TELEGRAM_SIGNALS_CHAT_ID")
        ) or self.chat_id
        self.errors_chat_id = (
            errors_chat_id
            if errors_chat_id is not None
            else cfg.get_secret("TELEGRAM_ERRORS_CHAT_ID")
        ) or self.chat_id
        self.summary_chat_id = (
            summary_chat_id
            if summary_chat_id is not None
            else cfg.get_secret("TELEGRAM_SUMMARY_CHAT_ID")
        ) or self.chat_id
        self.alert_level = (alert_level or cfg.TELEGRAM_ALERT_LEVEL or "all").lower()
        targets = [self.signals_chat_id, self.errors_chat_id, self.summary_chat_id]
        self.dry_run = dry_run if dry_run is not None else not (self.token and any(targets))

    # ------------------------------------------------------------------
    # Delivery primitives
    # ------------------------------------------------------------------
    def _allowed(self, category: str) -> bool:
        level = self.alert_level
        if level == "none":
            return False
        if level == "all":
            return True
        if level == "signals":
            return category in {"signal", "trade", "risk", "grade", "error"}
        if level == "errors":
            return category in {"error", "risk"}
        return True

    def _post(self, chat_id: str, text: str) -> bool:
        url = f"https://api.telegram.org/bot{self.token}/sendMessage"
        payload: dict[str, Any] = {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
        for attempt in range(_RETRY_ATTEMPTS):
            try:
                response = requests.post(url, json=payload, timeout=20)
            except requests.RequestException as exc:  # pragma: no cover - network dependent
                print(f"[telegram] send failed: {exc}")
                return False
            if response.status_code == 429:
                retry_after = 1.0
                try:
                    retry_after = float(
                        response.json().get("parameters", {}).get("retry_after", 1.0)
                    )
                except (ValueError, AttributeError):
                    pass
                if attempt + 1 < _RETRY_ATTEMPTS:
                    time.sleep(min(max(retry_after, 1.0), 30.0))
                    continue
            if response.status_code >= 500 and attempt + 1 < _RETRY_ATTEMPTS:
                time.sleep(min(2 ** attempt, 8))
                continue
            if not response.ok:
                print(
                    f"[telegram] HTTP {response.status_code}: "
                    f"{response.text[:300]}"
                )
                return False
            return True
        return False

    def send_message(
        self,
        text: str,
        *,
        chat_id: str | None = None,
        category: str = "signal",
        silent: bool = False,
    ) -> bool:
        """Send a message; return False when skipped or failed."""
        if not self._allowed(category):
            return False
        target = chat_id or self.chat_id
        if self.dry_run or not self.token or not target:
            print(f"[telegram:dry-run] {text}")
            return False
        sent = False
        for chunk in _chunks(text, cfg.TELEGRAM_MESSAGE_LIMIT):
            sent = self._post(target, chunk) or sent
        return sent

    # ------------------------------------------------------------------
    # Signals and trade lifecycle
    # ------------------------------------------------------------------
    def send_error(self, message: str) -> bool:
        """Send a clearly labelled error notification."""
        return self.send_message(
            f"⚠️ <b>SokoSweep ERROR</b>\n{_escape(message)}",
            chat_id=self.errors_chat_id,
            category="error",
        )

    def send_signal(
        self,
        pair: str,
        timeframe: str,
        decision: Decision,
        levels: dict[str, Any] | None = None,
        reason: str = "",
    ) -> bool:
        """Send a formatted BUY/SELL signal with entry, stop and TP ladder."""
        levels = levels or {}
        style = str(levels.get("style") or "").upper()
        bias = str(levels.get("bias") or "")
        header = f"📊 <b>SokoSweep {_escape(decision.signal)}</b>"
        meta = f"Pair: <code>{_escape(pair)}</code> | TF: <code>{_escape(timeframe)}</code>"
        if style:
            meta += f" | Style: <code>{_escape(style)}</code>"
        lines = [header, meta]
        if bias:
            lines.append(f"Bias: <b>{_escape(bias)}</b>")

        entry = levels.get("entry")
        stop = levels.get("stop_loss")
        if entry is not None or stop is not None:
            sl_points = levels.get("sl_points")
            stop_line = f"<b>Entry</b> {_fmt(entry)} | <b>SL</b> {_fmt(stop)}"
            if sl_points is not None:
                stop_line += f" ({_fmt(sl_points, 2)} pts)"
            lines.append(stop_line)

        ladder = levels.get("take_profit_levels") or []
        if ladder:
            lines.append("<b>Take-profit stages</b>")
            for level in ladder:
                label = _escape(level.get("label", "TP"))
                ratio = level.get("ratio", 0.0)
                price = _fmt(level.get("price"))
                allocation = float(level.get("allocation", 0.0)) * 100.0
                instruction = _escape(level.get("instruction", "manage position"))
                lines.append(
                    f"{label} · {float(ratio):g}R · {price} · {allocation:.0f}% · {instruction}"
                )
        elif levels.get("take_profit") is not None:
            lines.append(f"<b>TP</b> {_fmt(levels.get('take_profit'))}")

        if levels.get("risk_reward") is not None:
            lines.append(f"R:R {float(levels['risk_reward']):.2f}")

        if decision.probabilities:
            lines.append(
                "ML: "
                + " / ".join(
                    f"{key} {float(value):.2f}"
                    for key, value in decision.probabilities.items()
                )
            )
        if decision.reasons:
            reasons = [_escape(item) for item in decision.reasons[:10]]
            lines.append("<b>Why</b>")
            lines.extend(f"• {item}" for item in reasons)
        if reason:
            lines.append(f"<b>SMC</b>: {_escape(reason)}")
        return self.send_message(
            "\n".join(lines),
            chat_id=self.signals_chat_id,
            category="signal",
        )

    def send_take_profit_alert(
        self,
        pair: str,
        signal: str,
        level: dict[str, Any],
        timeframe: str = "",
    ) -> bool:
        """Send a signal when a staged take-profit phase is reached."""
        label = str(level.get("label", "TP"))
        price = _fmt(level.get("price"))
        ratio = float(level.get("ratio", 0.0))
        allocation = float(level.get("allocation", 0.0)) * 100.0
        instruction = _escape(level.get("instruction", "manage position"))
        detail = f" | {_escape(timeframe)}" if timeframe else ""
        text = (
            f"🎯 <b>{_escape(pair)} {_escape(label)} reached</b>\n"
            f"{_escape(signal)} · {label} at {ratio:g}R{detail} · {price}\n"
            f"{instruction} ({allocation:.0f}% of position)"
        )
        return self.send_message(
            text,
            chat_id=self.signals_chat_id,
            category="signal",
        )

    def send_trade_closed(
        self,
        pair: str,
        timeframe: str,
        side: str,
        entry: float,
        exit_price: float,
        pnl: float,
        *,
        r_multiple: float = 0.0,
        style: str = "",
        setup_grade: str = "",
    ) -> bool:
        """Send a win/loss summary when the broker reports a closed trade."""
        icon = "✅" if pnl >= 0 else "❌"
        detail = f" · {_escape(style.upper())}" if style else ""
        grade = f" · {_escape(setup_grade)}" if setup_grade else ""
        text = (
            f"{icon} <b>Trade closed</b> {_escape(pair)} {_escape(side)}"
            f" ({_escape(timeframe)}){detail}{grade}\n"
            f"Entry {_fmt(entry)} → Exit {_fmt(exit_price)}\n"
            f"PnL {pnl:+.2f} USD · {r_multiple:+.2f}R"
        )
        return self.send_message(
            text,
            chat_id=self.signals_chat_id,
            category="trade",
        )

    def send_signal_grade(
        self,
        pair: str,
        timeframe: str,
        signal: str,
        outcome: str,
        *,
        r_multiple: float = 0.0,
        causes: Iterable[Any] | None = None,
    ) -> bool:
        """Send a matured reference-signal grade (TP2 hit / missed / avoided)."""
        tags = []
        for cause in causes or []:
            if isinstance(cause, dict):
                tags.append(str(cause.get("code") or cause.get("label") or ""))
            else:
                tags.append(str(cause))
        tags = [tag for tag in tags if tag]
        cause_text = f"\nCause: {_escape(', '.join(tags))}" if tags else ""
        text = (
            f"🧾 <b>Signal grade</b> {_escape(pair)} {_escape(timeframe)} "
            f"{_escape(signal)}\n"
            f"Outcome: <b>{_escape(outcome)}</b> · {r_multiple:+.2f}R{cause_text}"
        )
        return self.send_message(
            text,
            chat_id=self.signals_chat_id,
            category="grade",
        )

    # ------------------------------------------------------------------
    # Risk, heartbeat and summaries
    # ------------------------------------------------------------------
    def send_risk_alert(self, title: str, detail: str) -> bool:
        """Send a drawdown kill-switch / risk-limit notification."""
        return self.send_message(
            f"🛑 <b>{_escape(title)}</b>\n{_escape(detail)}",
            chat_id=self.errors_chat_id,
            category="risk",
        )

    def send_news_lockout(self, pair: str, timeframe: str, note: str) -> bool:
        """Warn that a high-impact news window is blocking new trades."""
        return self.send_message(
            f"📰 <b>News lockout</b> {_escape(pair)} {_escape(timeframe)}\n"
            f"{_escape(note)}",
            chat_id=self.signals_chat_id,
            category="news",
        )

    def send_heartbeat(
        self,
        summary: dict[str, Any],
        *,
        stale: Iterable[str] | None = None,
        errors: Iterable[str] | None = None,
    ) -> bool:
        """Send a compact scan heartbeat with freshness/error counts."""
        body = "\n".join(f"{_escape(key)}: {_escape(value)}" for key, value in summary.items())
        lines = [f"💓 <b>SokoSweep heartbeat</b>\n{body}"]
        stale_list = [item for item in (stale or []) if item]
        error_list = [item for item in (errors or []) if item]
        if stale_list:
            lines.append("<b>Stale data</b>")
            lines.extend(f"• {_escape(item)}" for item in stale_list[:8])
        if error_list:
            lines.append("<b>Scan errors</b>")
            lines.extend(f"• {_escape(item)}" for item in error_list[:8])
        return self.send_message(
            "\n".join(lines),
            chat_id=self.summary_chat_id,
            category="heartbeat",
        )

    def send_summary(self, metrics: dict[str, Any]) -> bool:
        """Send a daily performance summary."""
        body = "\n".join(
            f"{_escape(key)}: {_escape(value)}" for key, value in metrics.items()
        )
        return self.send_message(
            f"📈 <b>SokoSweep daily summary</b>\n{body}",
            chat_id=self.summary_chat_id,
            category="summary",
        )
