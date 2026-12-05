"""SQLite trade journal and performance metrics."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Iterator

import numpy as np
import pandas as pd

import config as cfg


class TrackerError(RuntimeError):
    """Raised when the trade journal cannot be read or written."""


_EXTRA_TRADE_COLUMNS: dict[str, str] = {
    "broker_trade_id": "TEXT",
    "broker_order_id": "TEXT",
    "side": "TEXT",
    "units": "REAL",
    "style": "TEXT",
    "setup_grade": "TEXT",
}


def _ensure_schema(connection: sqlite3.Connection) -> None:
    """Create and migrate the journal tables without losing existing rows."""
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS trades (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            pair TEXT NOT NULL,
            timeframe TEXT NOT NULL,
            entry_ts TEXT NOT NULL,
            exit_ts TEXT NOT NULL,
            entry REAL NOT NULL,
            exit_price REAL NOT NULL,
            pnl REAL NOT NULL,
            result TEXT NOT NULL,
            features_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )
    existing = {
        str(row[1]) for row in connection.execute("PRAGMA table_info(trades)").fetchall()
    }
    for name, column_type in _EXTRA_TRADE_COLUMNS.items():
        if name not in existing:
            connection.execute(f"ALTER TABLE trades ADD COLUMN {name} {column_type}")
    connection.execute(
        """
        CREATE UNIQUE INDEX IF NOT EXISTS idx_trades_broker_trade_id
        ON trades(broker_trade_id)
        WHERE broker_trade_id IS NOT NULL AND broker_trade_id <> ''
        """
    )
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS pending_orders (
            broker_id TEXT PRIMARY KEY,
            broker_order_id TEXT,
            broker_trade_id TEXT,
            pair TEXT NOT NULL,
            timeframe TEXT NOT NULL,
            side TEXT NOT NULL,
            units REAL NOT NULL,
            entry REAL NOT NULL,
            stop_loss REAL NOT NULL,
            take_profit REAL NOT NULL,
            entry_ts TEXT NOT NULL,
            style TEXT NOT NULL,
            setup_grade TEXT NOT NULL,
            features_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )


def _ensure_signal_outcome_schema(connection: sqlite3.Connection) -> None:
    """Create the separate ledger used to grade reference signals.

    These rows are not broker trades. A signal is stored at the completed-candle
    reference bar and graded later from newer completed candles only.
    """
    connection.execute(
        """
        CREATE TABLE IF NOT EXISTS signal_outcomes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            signal_key TEXT NOT NULL UNIQUE,
            pair TEXT NOT NULL,
            timeframe TEXT NOT NULL,
            analysis_timeframe TEXT NOT NULL,
            bias_timeframe TEXT NOT NULL,
            reference_ts TEXT NOT NULL,
            signal TEXT NOT NULL,
            proposed_signal TEXT NOT NULL,
            actionable INTEGER NOT NULL,
            style TEXT NOT NULL,
            setup_grade TEXT NOT NULL,
            entry REAL,
            stop_loss REAL,
            take_profit REAL,
            score REAL NOT NULL,
            adx REAL NOT NULL,
            probabilities_json TEXT NOT NULL,
            final_decision_json TEXT NOT NULL,
            ladder_json TEXT NOT NULL,
            features_json TEXT NOT NULL,
            context_json TEXT NOT NULL,
            status TEXT NOT NULL,
            outcome TEXT,
            correct INTEGER,
            r_multiple REAL,
            max_favorable_r REAL,
            max_adverse_r REAL,
            exit_ts TEXT,
            cause_tags_json TEXT NOT NULL,
            prevention_json TEXT NOT NULL,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL,
            evaluated_at TEXT
        )
        """
    )
    connection.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_signal_outcomes_reference
        ON signal_outcomes(pair, timeframe, reference_ts)
        """
    )


def _open_database(path: Path | str) -> sqlite3.Connection:
    """Open SQLite with a wait policy that survives concurrent dashboard reads."""
    connection = sqlite3.connect(path, timeout=30.0)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA busy_timeout = 30000")
    try:
        # Switching journal mode needs a brief exclusive lock. The ledger is
        # converted once; a concurrent process may already hold that lock.
        connection.execute("PRAGMA journal_mode = WAL")
    except sqlite3.OperationalError:
        pass
    connection.execute("PRAGMA synchronous = NORMAL")
    return connection


def _connect() -> sqlite3.Connection:
    connection = _open_database(cfg.TRADES_DB)
    _ensure_schema(connection)
    return connection


@contextmanager
def _session() -> Iterator[sqlite3.Connection]:
    """Yield a committed, always-closed SQLite connection."""
    connection = _connect()
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def _outcome_connect() -> sqlite3.Connection:
    connection = _open_database(cfg.SIGNAL_OUTCOMES_DB)
    _ensure_signal_outcome_schema(connection)
    return connection


@contextmanager
def _outcome_session() -> Iterator[sqlite3.Connection]:
    """Yield a committed, always-closed signal-outcome connection."""
    connection = _outcome_connect()
    try:
        with connection:
            yield connection
    finally:
        connection.close()


def _json(value: Any) -> str:
    return json.dumps(value or {}, sort_keys=True, default=str)


def log_trade(
    *,
    pair: str,
    timeframe: str,
    entry_ts: str,
    exit_ts: str,
    entry: float,
    exit_price: float,
    pnl: float,
    features: dict[str, Any] | None = None,
    broker_trade_id: str | None = None,
    broker_order_id: str | None = None,
    side: str | None = None,
    units: float | None = None,
    style: str | None = None,
    setup_grade: str | None = None,
) -> int:
    """Insert one closed trade into the journal and return its id."""
    trade_id = str(broker_trade_id or "").strip() or None
    try:
        with _session() as connection:
            if trade_id:
                existing = connection.execute(
                    "SELECT id FROM trades WHERE broker_trade_id = ?", (trade_id,)
                ).fetchone()
                if existing is not None:
                    return int(existing["id"])
            cursor = connection.execute(
                """
                INSERT INTO trades
                    (pair, timeframe, entry_ts, exit_ts, entry, exit_price, pnl, result,
                     features_json, created_at, broker_trade_id, broker_order_id, side,
                     units, style, setup_grade)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    pair,
                    timeframe,
                    entry_ts,
                    exit_ts,
                    float(entry),
                    float(exit_price),
                    float(pnl),
                    "WIN" if pnl > 0 else "LOSS",
                    json.dumps(features or {}, sort_keys=True, default=str),
                    datetime.now(timezone.utc).isoformat(),
                    trade_id,
                    str(broker_order_id or "").strip() or None,
                    str(side or "").upper() or None,
                    float(units) if units is not None else None,
                    str(style or "") or None,
                    str(setup_grade or "") or None,
                ),
            )
            return int(cursor.lastrowid or 0)
    except sqlite3.Error as exc:
        raise TrackerError(f"Failed to log trade: {exc}") from exc


def record_pending_order(
    *,
    broker_id: str,
    pair: str,
    timeframe: str,
    side: str,
    units: float,
    entry: float,
    stop_loss: float,
    take_profit: float,
    entry_ts: str,
    style: str,
    setup_grade: str,
    broker_order_id: str | None = None,
    broker_trade_id: str | None = None,
    features: dict[str, Any] | None = None,
) -> int:
    """Store the exact plan and feature snapshot for a newly placed demo order.

    The record is consumed by :func:`fetch_pending_orders` when the broker reports
    the trade as closed. No future candles or inferred levels are stored here.
    """
    key = str(broker_id or "").strip()
    if not key:
        raise TrackerError("A broker order/trade id is required to journal a pending order")
    try:
        with _session() as connection:
            connection.execute(
                """
                INSERT INTO pending_orders
                    (broker_id, broker_order_id, broker_trade_id, pair, timeframe, side,
                     units, entry, stop_loss, take_profit, entry_ts, style, setup_grade,
                     features_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(broker_id) DO UPDATE SET
                    broker_order_id = excluded.broker_order_id,
                    broker_trade_id = excluded.broker_trade_id,
                    pair = excluded.pair,
                    timeframe = excluded.timeframe,
                    side = excluded.side,
                    units = excluded.units,
                    entry = excluded.entry,
                    stop_loss = excluded.stop_loss,
                    take_profit = excluded.take_profit,
                    entry_ts = excluded.entry_ts,
                    style = excluded.style,
                    setup_grade = excluded.setup_grade,
                    features_json = excluded.features_json,
                    created_at = excluded.created_at
                """,
                (
                    key,
                    str(broker_order_id or "").strip() or None,
                    str(broker_trade_id or "").strip() or None,
                    pair,
                    timeframe,
                    str(side).upper(),
                    float(units),
                    float(entry),
                    float(stop_loss),
                    float(take_profit),
                    entry_ts,
                    style,
                    setup_grade,
                    json.dumps(features or {}, sort_keys=True, default=str),
                    datetime.now(timezone.utc).isoformat(),
                ),
            )
            return int(connection.execute("SELECT changes()").fetchone()[0])
    except sqlite3.Error as exc:
        raise TrackerError(f"Failed to record pending order: {exc}") from exc


def fetch_pending_orders(limit: int = 100) -> pd.DataFrame:
    """Return pending demo orders that have not been matched to a closed trade."""
    try:
        with _session() as connection:
            rows = connection.execute(
                "SELECT * FROM pending_orders ORDER BY created_at DESC LIMIT ?", (limit,)
            ).fetchall()
        return pd.DataFrame([dict(row) for row in rows])
    except sqlite3.Error as exc:
        raise TrackerError(f"Failed to read pending orders: {exc}") from exc


def delete_pending_order(broker_id: str) -> None:
    """Remove a pending order after its closed trade has been journaled."""
    try:
        with _session() as connection:
            connection.execute("DELETE FROM pending_orders WHERE broker_id = ?", (str(broker_id),))
    except sqlite3.Error as exc:
        raise TrackerError(f"Failed to remove pending order: {exc}") from exc


def fetch_trades(limit: int = 500) -> pd.DataFrame:
    """Return recent journal entries as a DataFrame."""
    try:
        with _session() as connection:
            rows = connection.execute(
                "SELECT * FROM trades ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return pd.DataFrame([dict(row) for row in rows])
    except sqlite3.Error as exc:
        raise TrackerError(f"Failed to read trades: {exc}") from exc


def performance_metrics() -> dict[str, float]:
    """Compute win rate, Sharpe, profit factor, and max drawdown."""
    trades = fetch_trades()
    if trades.empty:
        return {
            "trade_count": 0.0,
            "win_rate": 0.0,
            "sharpe": 0.0,
            "profit_factor": 0.0,
            "max_drawdown": 0.0,
            "total_pnl": 0.0,
        }
    pnl = trades["pnl"].astype(float).to_numpy()
    equity = np.cumsum(pnl)
    running_peak = np.maximum.accumulate(equity)
    drawdowns = (running_peak - equity) / np.maximum(np.abs(running_peak), 1e-9)
    gains = float(pnl[pnl > 0].sum())
    losses = float(-pnl[pnl < 0].sum())
    return {
        "trade_count": float(len(pnl)),
        "win_rate": float((pnl > 0).mean() * 100.0),
        "sharpe": float(pnl.mean() / pnl.std() * np.sqrt(252.0)) if pnl.std() > 0 else 0.0,
        "profit_factor": float(gains / losses) if losses > 0 else 0.0,
        "max_drawdown": float(drawdowns.max() * 100.0),
        "total_pnl": float(pnl.sum()),
    }


def journal_feature_rows(limit: int = 500) -> pd.DataFrame:
    """Parse stored feature snapshots into a DataFrame for retraining."""
    trades = fetch_trades(limit)
    if trades.empty:
        return pd.DataFrame()
    records = [json.loads(value) if value else {} for value in trades["features_json"]]
    return pd.DataFrame(records)


def journal_training_rows(
    *,
    pair: str,
    timeframe: str,
    feature_columns: Iterable[str],
    start_index: int = 0,
    limit: int = 500,
) -> tuple[pd.DataFrame, pd.Series, pd.Series]:
    """Turn verified broker-closed demo trades into timestamp-indexed ML rows.

    Labels and R outcomes follow the ML barrier convention, not the trade's
    PnL sign: an upward path is BUY (1) with a positive R outcome, a downward
    path is SELL (2) with a negative R outcome. ``start_index`` is retained for
    compatibility but ignored: position is derived from the entry timestamp so
    old trades can never be appended as the newest observation.
    """
    columns = list(feature_columns)
    trades = fetch_trades(int(limit))
    if trades.empty:
        empty = pd.DataFrame(columns=columns)
        return empty, pd.Series(dtype=int), pd.Series(dtype=float)

    selected = trades[
        (trades["pair"] == pair) & (trades["timeframe"] == timeframe)
    ].copy()
    stamps = pd.to_datetime(selected["entry_ts"], utc=True, errors="coerce")
    selected = selected.loc[stamps.notna()].copy()
    stamps = stamps.loc[stamps.notna()]
    if selected.empty:
        empty = pd.DataFrame(columns=columns)
        return empty, pd.Series(dtype=int), pd.Series(dtype=float)

    records = [json.loads(value) if value else {} for value in selected["features_json"]]
    features = pd.DataFrame(records)
    if features.empty:
        empty = pd.DataFrame(columns=columns)
        return empty, pd.Series(dtype=int), pd.Series(dtype=float)
    features = (
        features.reindex(columns=columns, fill_value=0.0)
        .replace([np.inf, -np.inf], np.nan)
        .fillna(0.0)
    )

    labels: list[int] = []
    path_r: list[float] = []
    for position, (_, trade) in enumerate(selected.iterrows()):
        snapshot = records[position]
        pnl = float(trade.get("pnl") or 0.0)
        side = str(trade.get("side") or snapshot.get("signal") or "").upper()
        entry = float(trade.get("entry") or 0.0)
        exit_price = float(trade.get("exit_price") or 0.0)
        stop = float(snapshot.get("stop_loss") or 0.0)
        risk = abs(entry - stop) if entry > 0 and stop > 0 else 0.0
        if risk > 0:
            move = (exit_price - entry) / risk
        elif entry > 0:
            move = (exit_price - entry) / entry
        else:
            move = 0.0
        # The ML outcome series is always from the BUY perspective. A SELL
        # prediction flips it when evaluating strategy returns.
        move = float(np.clip(move, -4.0, 4.0))
        if side not in {"BUY", "SELL"} or pnl == 0:
            labels.append(0)
            path_r.append(0.0)
            continue
        labels.append(1 if move > 0 else 2)
        path_r.append(move)

    index = pd.DatetimeIndex(stamps, name="timestamp_utc")
    features.index = index
    features = features.loc[~features.index.duplicated(keep="last")].sort_index()
    aligned = pd.Series(path_r, index=index, dtype=float)
    aligned_labels = pd.Series(labels, index=index, dtype=int)
    return (
        features,
        aligned_labels.loc[features.index],
        aligned.loc[features.index],
    )


def record_signal_snapshot(
    *,
    pair: str,
    timeframe: str,
    analysis_timeframe: str,
    bias_timeframe: str,
    reference_ts: Any,
    signal: str,
    proposed_signal: str,
    actionable: bool,
    style: str,
    setup_grade: str,
    entry: float | None,
    stop_loss: float | None,
    take_profit: float | None,
    score: float,
    adx: float,
    probabilities: dict[str, Any] | None = None,
    final_decision: dict[str, Any] | None = None,
    ladder: list[dict[str, Any]] | None = None,
    features: dict[str, Any] | None = None,
    context: dict[str, Any] | None = None,
) -> str:
    """Store one completed-candle reference signal for later grading.

    Re-observing the same completed reference bar refreshes the snapshot until
    it has matured. Matured grades are immutable so a dashboard refresh can
    never rewrite an outcome with hindsight.
    """
    stamp = str(reference_ts)
    key_source = "|".join((pair, timeframe, analysis_timeframe, bias_timeframe, stamp))
    signal_key = hashlib.sha256(key_source.encode("utf-8")).hexdigest()[:24]
    resolved = str(signal).upper() in {"BUY", "SELL"} and bool(actionable)
    status = "PENDING" if resolved else "NO_TRADE"
    now = datetime.now(timezone.utc).isoformat()
    try:
        with _outcome_session() as connection:
            connection.execute(
                """
                INSERT INTO signal_outcomes (
                    signal_key, pair, timeframe, analysis_timeframe, bias_timeframe,
                    reference_ts, signal, proposed_signal, actionable, style, setup_grade,
                    entry, stop_loss, take_profit, score, adx, probabilities_json,
                    final_decision_json, ladder_json, features_json, context_json,
                    status, cause_tags_json, prevention_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(signal_key) DO UPDATE SET
                    signal = excluded.signal,
                    proposed_signal = excluded.proposed_signal,
                    actionable = excluded.actionable,
                    style = excluded.style,
                    setup_grade = excluded.setup_grade,
                    entry = excluded.entry,
                    stop_loss = excluded.stop_loss,
                    take_profit = excluded.take_profit,
                    score = excluded.score,
                    adx = excluded.adx,
                    probabilities_json = excluded.probabilities_json,
                    final_decision_json = excluded.final_decision_json,
                    ladder_json = excluded.ladder_json,
                    features_json = excluded.features_json,
                    context_json = excluded.context_json,
                    status = excluded.status,
                    outcome = NULL,
                    correct = NULL,
                    r_multiple = NULL,
                    max_favorable_r = NULL,
                    max_adverse_r = NULL,
                    exit_ts = NULL,
                    cause_tags_json = excluded.cause_tags_json,
                    prevention_json = excluded.prevention_json,
                    updated_at = excluded.updated_at,
                    evaluated_at = NULL
                WHERE signal_outcomes.status IN ('PENDING', 'NO_TRADE')
                """,
                (
                    signal_key,
                    pair,
                    timeframe,
                    analysis_timeframe,
                    bias_timeframe,
                    stamp,
                    str(signal).upper(),
                    str(proposed_signal).upper(),
                    int(bool(actionable)),
                    str(style),
                    str(setup_grade),
                    float(entry) if entry is not None else None,
                    float(stop_loss) if stop_loss is not None else None,
                    float(take_profit) if take_profit is not None else None,
                    float(score),
                    float(adx),
                    _json(probabilities),
                    _json(final_decision),
                    _json(ladder),
                    _json(features),
                    _json(context),
                    status,
                    "[]",
                    "[]",
                    now,
                    now,
                ),
            )
            return signal_key
    except sqlite3.Error as exc:
        raise TrackerError(f"Failed to record signal snapshot: {exc}") from exc


def fetch_signal_rows(
    limit: int = 200, status: str | Iterable[str] | None = None
) -> pd.DataFrame:
    """Return signal snapshots newest first, optionally filtered by status."""
    sql = "SELECT * FROM signal_outcomes"
    parameters: list[Any] = []
    if status is not None:
        statuses = [status] if isinstance(status, str) else [str(item) for item in status]
        if statuses:
            sql += " WHERE status IN (" + ",".join("?" for _ in statuses) + ")"
            parameters.extend(statuses)
    sql += " ORDER BY reference_ts DESC, id DESC LIMIT ?"
    parameters.append(int(limit))
    try:
        with _outcome_session() as connection:
            rows = connection.execute(sql, parameters).fetchall()
        return pd.DataFrame([dict(row) for row in rows])
    except sqlite3.Error as exc:
        raise TrackerError(f"Failed to read signal outcomes: {exc}") from exc


def update_signal_outcome(
    signal_key: str,
    *,
    status: str,
    outcome: str,
    correct: bool | None,
    r_multiple: float | None,
    max_favorable_r: float | None,
    max_adverse_r: float | None,
    exit_ts: str | None,
    cause_tags: list[dict[str, Any]] | None = None,
    prevention: list[str] | None = None,
    evaluated: bool = True,
) -> None:
    """Persist a completed-candle grade, or a refreshable maturity preview."""
    now = datetime.now(timezone.utc).isoformat()
    try:
        with _outcome_session() as connection:
            connection.execute(
                """
                UPDATE signal_outcomes SET
                    status = ?, outcome = ?, correct = ?, r_multiple = ?,
                    max_favorable_r = ?, max_adverse_r = ?, exit_ts = ?,
                    cause_tags_json = ?, prevention_json = ?, updated_at = ?,
                    evaluated_at = CASE WHEN ? THEN ? ELSE evaluated_at END
                WHERE signal_key = ? AND evaluated_at IS NULL
                """,
                (
                    str(status),
                    str(outcome),
                    None if correct is None else int(bool(correct)),
                    float(r_multiple) if r_multiple is not None else None,
                    float(max_favorable_r) if max_favorable_r is not None else None,
                    float(max_adverse_r) if max_adverse_r is not None else None,
                    exit_ts,
                    _json(cause_tags or []),
                    _json(prevention or []),
                    now,
                    int(bool(evaluated)),
                    now,
                    str(signal_key),
                ),
            )
    except sqlite3.Error as exc:
        raise TrackerError(f"Failed to update signal outcome: {exc}") from exc


def signal_training_rows(
    *,
    pair: str,
    timeframe: str,
    feature_columns: Iterable[str],
    start_index: int = 0,
    limit: int = 500,
    max_reference_ts: Any | None = None,
) -> tuple[pd.DataFrame, pd.Series, pd.Series]:
    """Return matured signal grades as timestamp-indexed ML rows.

    Rows are sampled newest-first, then returned oldest-first for walk-forward
    order. ``max_reference_ts`` applies a quarantine window so a grade produced
    during the current retrain pass cannot immediately train that same model.
    Outcomes are converted from the trade perspective to the BUY-perspective R
    series used by :mod:`ml_engine`; no arbitrary ``/1000`` scaling is applied.
    """
    columns = list(feature_columns)
    sql = """
        SELECT * FROM signal_outcomes
        WHERE pair = ? AND timeframe = ? AND status = 'MATURED'
          AND correct IS NOT NULL AND signal IN ('BUY', 'SELL')
    """
    parameters: list[Any] = [pair, timeframe]
    if max_reference_ts is not None:
        sql += " AND reference_ts <= ?"
        parameters.append(str(max_reference_ts))
    sql += " ORDER BY reference_ts DESC, id DESC LIMIT ?"
    parameters.append(int(limit))
    try:
        with _outcome_session() as connection:
            newest = connection.execute(sql, parameters).fetchall()
    except sqlite3.Error as exc:
        raise TrackerError(f"Failed to read signal training rows: {exc}") from exc
    if not newest:
        empty = pd.DataFrame(columns=columns)
        return empty, pd.Series(dtype=int), pd.Series(dtype=float)

    rows = list(reversed(newest))
    stamps = pd.to_datetime(
        [str(row["reference_ts"]) for row in rows], utc=True, errors="coerce"
    )
    valid = [index for index, stamp in enumerate(stamps) if pd.notna(stamp)]
    rows = [rows[index] for index in valid]
    stamps = stamps[[index for index in valid]]
    if not rows:
        empty = pd.DataFrame(columns=columns)
        return empty, pd.Series(dtype=int), pd.Series(dtype=float)

    records = [json.loads(str(row["features_json"]) or "{}") for row in rows]
    features = pd.DataFrame(records)
    if features.empty:
        empty = pd.DataFrame(columns=columns)
        return empty, pd.Series(dtype=int), pd.Series(dtype=float)
    features = (
        features.reindex(columns=columns, fill_value=0.0)
        .replace([np.inf, -np.inf], np.nan)
        .fillna(0.0)
    )

    labels: list[int] = []
    path_r: list[float] = []
    for row in rows:
        side = str(row["signal"]).upper()
        r_multiple = float(row["r_multiple"] or 0.0)
        # Stored R is trade-perspective: SELL wins are positive. The ensemble
        # evaluates a market path from the BUY side and flips SELL predictions.
        move = float(np.clip(r_multiple if side == "BUY" else -r_multiple, -4.0, 4.0))
        labels.append(1 if move > 0 else 2 if move < 0 else 0)
        path_r.append(move)

    index = pd.DatetimeIndex(stamps, name="timestamp_utc")
    features.index = index
    features = features.loc[~features.index.duplicated(keep="last")].sort_index()
    aligned = pd.Series(path_r, index=index, dtype=float)
    aligned_labels = pd.Series(labels, index=index, dtype=int)
    return (
        features,
        aligned_labels.loc[features.index],
        aligned.loc[features.index],
    )
