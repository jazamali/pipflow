"""Machine learning layer: triple-barrier labels, walk-forward ensemble.

LightGBM and XGBoost are averaged, out-of-fold calibrated, and evaluated on
barrier-consistent R outcomes. TimeSeriesSplit is chronological and includes a
purge/embargo so overlapping labels cannot leak across folds. SHAP (with a
booster-gain fallback) exposes the top feature drivers.
"""

from __future__ import annotations

import os
import shutil
from dataclasses import dataclass, field
from inspect import signature
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

try:  # Allow the rest of the bot to run before ML dependencies are installed.
    from sklearn.metrics import precision_recall_fscore_support
    from sklearn.model_selection import TimeSeriesSplit
except ImportError:  # pragma: no cover - only when deps missing
    precision_recall_fscore_support = None  # type: ignore[assignment]
    TimeSeriesSplit = None  # type: ignore[assignment]

import config as cfg
import strategy_engine as strategy
import technical_smc_engine as smc

MODEL_NAMES = ("HOLD", "BUY", "SELL")
LABEL_MAP = {0: "HOLD", 1: "BUY", 2: "SELL"}
NAME_TO_LABEL = {name: label for label, name in LABEL_MAP.items()}


class ModelError(RuntimeError):
    """Raised when a model cannot be trained, loaded, or used."""


def _default_label_rule() -> dict[str, float]:
    return {
        "tp_atr": float(cfg.ML_TP_ATR_MULTIPLIER),
        "sl_atr": float(cfg.ML_SL_ATR_MULTIPLIER),
        "horizon": float(cfg.TRIPLE_BARRIER_BARS),
    }


@dataclass
class Models:
    """Trained ensemble plus its out-of-sample evaluation and explainability."""

    lgbm: Any
    xgb: Any
    classes: tuple[int, ...]
    feature_columns: tuple[str, ...]
    oos_sharpe: float = 0.0
    oos_profit_factor: float = 0.0
    metrics: dict[str, float] = field(default_factory=dict)
    calibrator: Any | None = None
    calibration_classes: tuple[int, ...] = ()
    feature_importance: dict[str, float] = field(default_factory=dict)
    oos_window: dict[str, str] = field(default_factory=dict)
    oos_trades: int = 0
    feature_schema_version: str = cfg.FEATURE_SCHEMA_VERSION
    label_rule: dict[str, float] = field(default_factory=_default_label_rule)


def _attr(models: Any, name: str, default: Any = None) -> Any:
    """Read an optional attribute from older serialized artifacts."""
    return getattr(models, name, default)


def _completed(candles: pd.DataFrame) -> pd.DataFrame:
    """Defensively drop open candles when a feed supplies a ``complete`` flag."""
    if "complete" in candles.columns:
        return candles.loc[candles["complete"].astype(bool)].copy()
    return candles


def _time_index(frame: pd.DataFrame, candles: pd.DataFrame) -> pd.DataFrame:
    """Use completed-candle timestamps as the ML row index when available."""
    if "timestamp_utc" not in candles.columns or len(candles) != len(frame):
        return frame
    stamps = pd.to_datetime(candles["timestamp_utc"], utc=True, errors="coerce")
    if stamps.isna().any():
        return frame
    frame.index = pd.DatetimeIndex(stamps, name="timestamp_utc")
    return frame


def make_labels_and_outcomes(
    df: pd.DataFrame,
    *,
    horizon: int = cfg.TRIPLE_BARRIER_BARS,
    tp_mult: float = cfg.ML_TP_ATR_MULTIPLIER,
    sl_mult: float = cfg.ML_SL_ATR_MULTIPLIER,
) -> tuple[pd.Series, pd.Series]:
    """Return ``(labels, R outcomes)`` from completed candles only.

    Labels are ``0=HOLD``, ``1=BUY`` and ``2=SELL``. Upper barrier touches are
    bullish outcomes, lower barrier touches are bearish outcomes. A stop is
    evaluated before a same-candle target on the same side; candles touching both
    opposing stops are ambiguous and remain censored (``-1``) so callers can drop
    them. The last ``horizon`` bars are censored because their barriers are not
    fully observable. Outcomes are expressed in risk units: ``+tp/sl`` at a full
    target, ``±1`` at the nearer opposing stop, and ``0`` for HOLD.
    """
    highs = df["high"].to_numpy(dtype=float)
    lows = df["low"].to_numpy(dtype=float)
    closes = df["close"].to_numpy(dtype=float)
    atrs = df["atr_14"].to_numpy(dtype=float)
    labels = np.full(len(df), -1, dtype=int)
    outcomes = np.zeros(len(df), dtype=float)
    full_target = tp_mult / sl_mult if sl_mult > 0 else 0.0

    for i in range(len(df) - horizon):
        atr = atrs[i]
        if not np.isfinite(atr) or atr <= 0:
            continue
        upper_stop = closes[i] + sl_mult * atr
        lower_stop = closes[i] - sl_mult * atr
        upper_target = closes[i] + tp_mult * atr
        lower_target = closes[i] - tp_mult * atr
        for j in range(i + 1, i + horizon + 1):
            high, low = highs[j], lows[j]
            upper_hit = high >= upper_stop
            lower_hit = low <= lower_stop
            if upper_hit and lower_hit:
                break  # ambiguous path: keep censored
            if upper_hit:
                labels[i] = 1
                outcomes[i] = full_target if high >= upper_target else 1.0
                break
            if lower_hit:
                labels[i] = 2
                outcomes[i] = -full_target if low <= lower_target else -1.0
                break
        else:
            labels[i] = 0  # full horizon observed without a barrier touch

    return (
        pd.Series(labels, index=df.index, name="label"),
        pd.Series(outcomes, index=df.index, name="barrier_r"),
    )


def make_labels(
    df: pd.DataFrame,
    *,
    horizon: int = cfg.TRIPLE_BARRIER_BARS,
    tp_mult: float = cfg.ML_TP_ATR_MULTIPLIER,
    sl_mult: float = cfg.ML_SL_ATR_MULTIPLIER,
) -> pd.Series:
    """Compatibility wrapper returning only the triple-barrier labels."""
    labels, _ = make_labels_and_outcomes(
        df, horizon=horizon, tp_mult=tp_mult, sl_mult=sl_mult
    )
    return labels


def build_inference_frame(
    candles: pd.DataFrame,
    *,
    fundamental_score: float = 50.0,
    sentiment_score: float = 50.0,
) -> pd.DataFrame:
    """Return the ML feature matrix required for fast live inference.

    Macro and sentiment scores stay in the weighted decision layer. They are
    intentionally excluded here: a single live value copied onto every training
    row creates zero-variance features and train/serve skew. The arguments are
    retained so existing callers do not break.
    """
    clean = _completed(candles)
    featured = smc.add_smc_features(smc.add_indicators(clean))
    features = featured.loc[:, list(smc.FEATURE_COLUMNS)].replace([np.inf, -np.inf], np.nan).fillna(0.0)
    ict = strategy.add_ict_features(clean)
    for column in strategy.ICT_FEATURE_COLUMNS:
        features[column] = ict[column].replace([np.inf, -np.inf], np.nan).fillna(0.0)
    return _time_index(features, clean)


def build_training_frame(
    candles: pd.DataFrame,
    *,
    fundamental_score: float = 50.0,
    sentiment_score: float = 50.0,
) -> tuple[pd.DataFrame, pd.Series, pd.Series]:
    """Return ``(features, labels, barrier_r)`` aligned to completed bars."""
    clean = _completed(candles)
    featured = smc.add_smc_features(smc.add_indicators(clean))
    features = build_inference_frame(
        clean, fundamental_score=fundamental_score, sentiment_score=sentiment_score
    )
    labels, outcomes = make_labels_and_outcomes(featured)
    # Inference features carry completed-candle timestamps; labels are aligned
    # positionally, so re-index them before applying the censored-tail mask.
    labels = labels.set_axis(features.index)
    outcomes = outcomes.set_axis(features.index)
    valid = labels >= 0
    return features.loc[valid], labels.loc[valid], outcomes.loc[valid]


def _classifier_lgbm() -> Any:
    from lightgbm import LGBMClassifier  # type: ignore[import-not-found]

    return LGBMClassifier(
        n_estimators=160,
        learning_rate=0.05,
        num_leaves=15,
        min_child_samples=30,
        subsample=0.9,
        colsample_bytree=0.9,
        verbosity=-1,
        random_state=42,
    )


def _classifier_xgb() -> Any:
    """XGBoost is mandatory; a single-booster model is not a valid ensemble."""
    from xgboost import XGBClassifier  # type: ignore[import-not-found]

    return XGBClassifier(
        n_estimators=160,
        max_depth=4,
        learning_rate=0.05,
        subsample=0.8,
        colsample_bytree=0.8,
        eval_metric="mlogloss",
        tree_method="hist",
        random_state=42,
    )


def _sharpe(returns: pd.Series, bars_per_year: float = cfg.DEFAULT_BARS_PER_YEAR) -> float:
    values = pd.Series(returns, dtype=float).dropna()
    if values.empty or values.std() == 0 or not np.isfinite(values.std()):
        return 0.0
    return float(values.mean() / values.std() * np.sqrt(float(bars_per_year)))


def _profit_factor(strategy_returns: pd.Series) -> float:
    values = pd.Series(strategy_returns, dtype=float).dropna()
    gains = float(values.clip(lower=0).sum())
    losses = float(-values.clip(upper=0).sum())
    if losses > 0:
        return gains / losses
    return float(cfg.PROFIT_FACTOR_NO_LOSS_CAP) if gains > 0 else 0.0


def _supports_sample_weight(model: Any) -> bool:
    try:
        params = signature(model.fit).parameters
    except (TypeError, ValueError):
        return True
    return "sample_weight" in params or any(
        item.kind is item.VAR_KEYWORD for item in params.values()
    )


def _fit_weighted(model: Any, features: pd.DataFrame, labels: pd.Series, weights: np.ndarray) -> None:
    """Fit with recency/class weights, supporting simple test doubles."""
    if _supports_sample_weight(model):
        model.fit(features, labels, sample_weight=weights)
    else:
        model.fit(features, labels)


def _training_weights(labels: pd.Series, recency: np.ndarray) -> np.ndarray:
    """Combine recency with balanced class weights for both boosters."""
    encoded = np.asarray(labels, dtype=int)
    if encoded.size == 0:
        return np.asarray([], dtype=float)
    classes, counts = np.unique(encoded, return_counts=True)
    balanced = {
        int(label): encoded.size / (len(classes) * float(count))
        for label, count in zip(classes, counts)
    }
    return np.asarray(recency, dtype=float) * np.array(
        [balanced[int(label)] for label in encoded], dtype=float
    )


def _probabilities(models: Any, features: pd.DataFrame) -> np.ndarray:
    """Average class-aligned probabilities and apply OOF calibration if present."""
    output = np.zeros((len(features), len(MODEL_NAMES)), dtype=float)
    active = [model for model in (_attr(models, "lgbm"), _attr(models, "xgb")) if model is not None]
    if not active:
        raise ModelError("No trained classifier is available")
    classes = tuple(int(value) for value in _attr(models, "classes", ()))
    for model in active:
        raw = np.asarray(model.predict_proba(features))
        mapped = np.zeros_like(output)
        for column, label in enumerate(classes):
            mapped[:, int(label)] = raw[:, column]
        output += mapped
    output /= len(active)

    calibrator = _attr(models, "calibrator", None)
    if calibrator is None:
        return output
    return _apply_calibrator(calibrator, tuple(_attr(models, "calibration_classes", classes)), output)


def _log_probs(probs: np.ndarray) -> np.ndarray:
    return np.log(np.clip(np.asarray(probs, dtype=float), 1.0e-8, 1.0))


def _fit_calibrator(
    probs: np.ndarray, labels: np.ndarray, expected_classes: tuple[int, ...]
) -> tuple[Any | None, tuple[int, ...]]:
    """Fit a multinomial Platt calibrator on out-of-fold probabilities."""
    from sklearn.linear_model import LogisticRegression  # type: ignore[import-not-found]

    values = np.asarray(labels, dtype=int)
    if len(values) < 40 or set(np.unique(values)) != set(expected_classes):
        return None, ()
    calibrator = LogisticRegression(max_iter=1000, solver="lbfgs", random_state=42)
    calibrator.fit(_log_probs(probs), values)
    classes = tuple(int(value) for value in calibrator.classes_)
    if set(classes) != set(expected_classes):
        return None, ()
    return calibrator, classes


def _apply_calibrator(calibrator: Any, classes: tuple[int, ...], probs: np.ndarray) -> np.ndarray:
    raw = np.asarray(calibrator.predict_proba(_log_probs(probs)), dtype=float)
    mapped = np.zeros((len(probs), len(MODEL_NAMES)), dtype=float)
    for column, label in enumerate(classes):
        mapped[:, int(label)] = raw[:, column]
    totals = mapped.sum(axis=1, keepdims=True)
    return np.divide(mapped, totals, out=np.full_like(mapped, 1.0 / len(MODEL_NAMES)), where=totals > 0)


def _reliability(
    probs: np.ndarray, labels: np.ndarray, classes: tuple[int, ...]
) -> dict[str, float]:
    """Return multiclass Brier score and expected calibration error."""
    values = np.asarray(labels, dtype=int)
    one_hot = np.zeros((len(values), len(MODEL_NAMES)), dtype=float)
    for column, label in enumerate(classes):
        one_hot[values == label, column] = 1.0
    prediction = np.asarray(classes)[np.asarray(probs).argmax(axis=1)]
    correct = prediction == values
    confidence = np.asarray(probs).max(axis=1)
    brier = float(np.mean(np.sum((np.asarray(probs) - one_hot) ** 2, axis=1)))
    ece = 0.0
    for edge in np.linspace(0.0, 1.0, 11):
        lower, upper = edge - 0.1, edge
        mask = (confidence > lower) & (confidence <= upper)
        if mask.any():
            ece += float(mask.mean() * abs(correct[mask].mean() - confidence[mask].mean()))
    return {"brier": brier, "ece": float(ece)}


def _gain_importance(models: Any, columns: tuple[str, ...]) -> dict[str, float]:
    scores = {column: 0.0 for column in columns}
    for model in (_attr(models, "lgbm"), _attr(models, "xgb")):
        if model is None:
            continue
        booster = getattr(model, "booster_", None)
        if booster is not None and hasattr(booster, "feature_importance"):
            names = list(booster.feature_name())
            gains = booster.feature_importance(importance_type="gain")
            for name, gain in zip(names, gains):
                if name in scores:
                    scores[name] += float(gain)
        elif hasattr(model, "feature_importances_"):
            for name, gain in zip(columns, np.asarray(model.feature_importances_)):
                scores[name] += float(gain)
    total = sum(scores.values())
    return {key: round(value / total * 100.0, 3) for key, value in scores.items()} if total > 0 else {}


def _feature_importance(
    models: Any, sample: pd.DataFrame, columns: tuple[str, ...]
) -> dict[str, float]:
    """Prefer mean |SHAP|; fall back to booster gain when SHAP is unavailable."""
    try:
        import shap  # type: ignore[import-not-found]

        if not sample.empty:
            frame = sample.tail(min(256, len(sample)))
            per_model: list[np.ndarray] = []
            for model in (_attr(models, "lgbm"), _attr(models, "xgb")):
                if model is None:
                    continue
                try:
                    values = shap.TreeExplainer(model).shap_values(frame, check_additivity=False)
                except (TypeError, ValueError):
                    values = shap.TreeExplainer(model).shap_values(frame)
                if isinstance(values, list):
                    array = np.stack([np.asarray(item) for item in values], axis=-1)
                else:
                    array = np.asarray(values)
                if array.ndim == 2:
                    array = array[..., None]
                if array.shape[0] == len(frame) and array.shape[1] == len(columns):
                    per_model.append(np.mean(np.abs(array), axis=tuple(range(2, array.ndim))).mean(axis=0))
            if per_model:
                combined = np.mean(np.stack(per_model), axis=0)
                total = float(combined.sum())
                if total > 0:
                    return {
                        column: round(float(value) / total * 100.0, 3)
                        for column, value in zip(columns, combined)
                    }
    except Exception:  # SHAP is explainability only, never a training dependency
        pass
    return _gain_importance(models, columns)


def train_models(
    features: pd.DataFrame,
    labels: pd.Series,
    returns: pd.Series | None = None,
    *,
    timeframe: str = "H1",
) -> Models:
    """Fit the calibrated ensemble with purged walk-forward validation.

    ``returns`` is the barrier R outcome produced by :func:`build_training_frame`.
    The old one-bar price-return convention is no longer accepted as an
    evaluation target because it does not match a 12-bar label horizon.
    """
    if TimeSeriesSplit is None or precision_recall_fscore_support is None:
        raise ModelError("scikit-learn is not installed; run pip install -r requirements.txt")
    try:  # fail early with a clear message when a mandatory booster is missing
        _classifier_lgbm()
        _classifier_xgb()
    except ImportError as exc:
        raise ModelError(f"ML booster dependency missing: {exc}") from exc
    if len(features) < 100:
        raise ModelError(f"Need at least 100 bars to train, got {len(features)}")

    if not features.index.is_monotonic_increasing:
        order = np.argsort(features.index.to_numpy())
        features = features.iloc[order]
        labels = labels.iloc[order]
        if returns is not None:
            returns = returns.iloc[order]

    outcomes = (
        pd.Series(returns, dtype=float).reindex(features.index).fillna(0.0)
        if returns is not None
        else pd.Series(0.0, index=features.index, dtype=float)
    )
    unique = tuple(sorted(int(value) for value in labels.unique()))
    if len(unique) < 2:
        raise ModelError("Training labels contain fewer than two classes")

    horizon = int(cfg.TRIPLE_BARRIER_BARS)
    purge = max(0, int(cfg.TRIPLE_BARRIER_PURGE_BARS), horizon)
    splits = min(cfg.TRAIN_TEST_SPLITS, max(2, len(features) // 50))
    splitter = TimeSeriesSplit(n_splits=splits, gap=purge)
    classes = unique
    label_to_index = {label: index for index, label in enumerate(classes)}
    encoded_labels = labels.map(label_to_index)
    recency = np.linspace(
        float(cfg.RECENT_TRAINING_WEIGHT_FLOOR), 1.0, len(features), dtype=float
    )

    oos_prob_rows: list[np.ndarray] = []
    oos_true: list[int] = []
    oos_pred: list[int] = []
    oos_strategy: list[float] = []
    oos_positions: list[int] = []
    importance_frame = features.iloc[:0]

    for fold, (train_idx, test_idx) in enumerate(splitter.split(features)):
        # The last `purge` bars of a test fold label into the next fold.
        eval_idx = test_idx[:-purge] if fold < splits - 1 and len(test_idx) > purge else test_idx
        if not len(eval_idx):
            continue
        y_train = encoded_labels.iloc[train_idx]
        if set(int(value) for value in y_train.unique()) != set(label_to_index.values()):
            continue
        lgbm, xgb = _classifier_lgbm(), _classifier_xgb()
        weights = _training_weights(y_train, recency[train_idx])
        _fit_weighted(lgbm, features.iloc[train_idx], y_train, weights)
        _fit_weighted(xgb, features.iloc[train_idx], y_train, weights)
        fold_models = Models(lgbm, xgb, classes, tuple(features.columns))
        probs = _probabilities(fold_models, features.iloc[eval_idx])
        pred = np.asarray(classes)[probs.argmax(axis=1)]
        actual = labels.iloc[eval_idx].to_numpy(dtype=int)
        outcome = outcomes.iloc[eval_idx].to_numpy(dtype=float)
        oos_prob_rows.append(probs)
        oos_true.extend(int(value) for value in actual)
        oos_pred.extend(int(value) for value in pred)
        oos_positions.extend(int(value) for value in eval_idx)
        for side, path in zip(pred, outcome):
            if int(side) == 1:
                oos_strategy.append(float(path))
            elif int(side) == 2:
                oos_strategy.append(-float(path))
            else:
                oos_strategy.append(0.0)
        importance_frame = features.iloc[eval_idx]

    if not oos_prob_rows:
        raise ModelError("Walk-forward validation produced no usable folds")

    probs_matrix = np.vstack(oos_prob_rows)
    y_oos = np.asarray(oos_true, dtype=int)
    precision, recall, f1, support = precision_recall_fscore_support(
        y_oos, np.asarray(oos_pred), labels=list(classes), average=None, zero_division=0
    )
    macro_precision, macro_recall, macro_f1, _ = precision_recall_fscore_support(
        y_oos, np.asarray(oos_pred), average="macro", zero_division=0
    )
    strategy_returns = pd.Series(oos_strategy, dtype=float)

    reliability: dict[str, float] = {}
    calibrator: Any | None = None
    calibration_classes: tuple[int, ...] = ()
    split = int(len(probs_matrix) * 0.7)
    if 0 < split < len(probs_matrix):
        trial, trial_classes = _fit_calibrator(probs_matrix[:split], y_oos[:split], classes)
        if trial is not None:
            calibrated = _apply_calibrator(trial, trial_classes, probs_matrix[split:])
            raw_eval = _reliability(probs_matrix[split:], y_oos[split:], classes)
            cal_eval = _reliability(calibrated, y_oos[split:], classes)
            reliability = {
                "brier_score": cal_eval["brier"],
                "ece": cal_eval["ece"],
                "brier_raw": raw_eval["brier"],
                "ece_raw": raw_eval["ece"],
                "calibration_samples": float(len(probs_matrix) - split),
                "calibration_validated": 1.0,
            }
    if not reliability:
        raw_eval = _reliability(probs_matrix, y_oos, classes)
        reliability = {
            "brier_score": raw_eval["brier"],
            "ece": raw_eval["ece"],
            "brier_raw": raw_eval["brier"],
            "ece_raw": raw_eval["ece"],
            "calibration_samples": float(len(probs_matrix)),
            "calibration_validated": 0.0,
        }
    calibrator, calibration_classes = _fit_calibrator(probs_matrix, y_oos, classes)

    bars_per_year = float(cfg.BARS_PER_YEAR.get(timeframe, cfg.DEFAULT_BARS_PER_YEAR))
    metrics: dict[str, float] = {
        "precision": float(macro_precision),
        "recall": float(macro_recall),
        "f1": float(macro_f1),
        "accuracy": float(np.mean(np.asarray(oos_pred) == y_oos)),
        **reliability,
    }
    for label, p_value, r_value, f_value, count in zip(classes, precision, recall, f1, support):
        name = LABEL_MAP.get(int(label), str(label))
        metrics[f"precision_{name}"] = float(p_value)
        metrics[f"recall_{name}"] = float(r_value)
        metrics[f"f1_{name}"] = float(f_value)
        metrics[f"support_{name}"] = float(count)

    start_pos, end_pos = oos_positions[0], oos_positions[-1]
    if isinstance(features.index, pd.DatetimeIndex):
        oos_window = {
            "start": str(features.index[start_pos]),
            "end": str(features.index[end_pos]),
        }
    else:
        oos_window = {"start": str(start_pos), "end": str(end_pos)}

    models = Models(
        lgbm=_classifier_lgbm(),
        xgb=_classifier_xgb(),
        classes=classes,
        feature_columns=tuple(features.columns),
        oos_sharpe=_sharpe(strategy_returns, bars_per_year),
        oos_profit_factor=_profit_factor(strategy_returns),
        metrics=metrics,
        calibrator=calibrator,
        calibration_classes=calibration_classes,
        oos_window=oos_window,
        oos_trades=sum(1 for value in oos_pred if int(value) in {1, 2}),
        feature_schema_version=cfg.FEATURE_SCHEMA_VERSION,
        label_rule=_default_label_rule(),
    )
    final_weights = _training_weights(encoded_labels, recency)
    _fit_weighted(models.lgbm, features, encoded_labels, final_weights)
    _fit_weighted(models.xgb, features, encoded_labels, final_weights)
    models.feature_importance = _feature_importance(
        models, importance_frame, tuple(features.columns)
    )
    return models


def feature_drivers(models: Models | None, limit: int = 8) -> list[dict[str, Any]]:
    """Return normalized feature influences for CLI, API and dashboard use."""
    if models is None:
        return []
    importance = _attr(models, "feature_importance", {}) or {}
    if not importance:
        # Legacy artifacts saved before explainability was added still expose
        # booster gain, so the dashboard can show what influenced the model.
        importance = _gain_importance(
            models, tuple(_attr(models, "feature_columns", ()) or ())
        )
    rows = sorted(importance.items(), key=lambda item: float(item[1]), reverse=True)
    return [
        {"feature": str(name).removeprefix("feature_"), "influence": round(float(value), 2)}
        for name, value in rows[: max(1, int(limit))]
    ]


def model_summary(models: Models | None) -> dict[str, Any]:
    """Return a JSON-safe summary of how the model decided and how it scored."""
    if models is None:
        return {
            "available": False,
            "validated": False,
            "artifact_state": "none",
            "note": "No promoted ML model; probabilities are neutral.",
            "feature_drivers": [],
        }
    metrics = dict(_attr(models, "metrics", {}) or {})
    oos_trades = int(_attr(models, "oos_trades", 0))
    calibrated = bool(_attr(models, "calibrator", None) is not None)
    # Artifacts saved before walk-forward promotion have no usable OOS sample.
    # They still run (kept production), but must not be presented as validated.
    validated = (
        oos_trades >= int(cfg.MIN_OOS_TRADES_TO_PROMOTE)
        and calibrated
        and bool(_attr(models, "label_rule", None))
    )
    return {
        "available": True,
        "validated": validated,
        "artifact_state": "validated" if validated else "legacy-production",
        "feature_schema_version": str(_attr(models, "feature_schema_version", "")),
        "label_rule": dict(_attr(models, "label_rule", _default_label_rule()) or {}),
        "oos_sharpe": round(float(_attr(models, "oos_sharpe", 0.0)), 3),
        "oos_profit_factor": round(float(_attr(models, "oos_profit_factor", 0.0)), 3),
        "oos_trades": oos_trades,
        "oos_window": dict(_attr(models, "oos_window", {}) or {}),
        "metrics": {key: round(float(value), 4) for key, value in metrics.items()},
        "calibrated": calibrated,
        "feature_drivers": feature_drivers(models),
    }


def predict_probabilities(models: Models, features: pd.DataFrame) -> dict[str, float]:
    """Return normalized, calibrated ``{BUY, SELL, HOLD}`` probabilities."""
    # Old artifacts may still list the removed live-feed columns; reindex with
    # zeros instead of failing so persisted models remain loadable.
    frame = features.reindex(columns=list(models.feature_columns), fill_value=0.0).tail(1)
    probabilities = _probabilities(models, frame)[0]
    result = {name: float(probabilities[index]) for index, name in LABEL_MAP.items()}
    total = sum(result.values())
    return {key: value / total for key, value in result.items()} if total else neutral_probabilities()


def predict_probability_frame(models: Models, features: pd.DataFrame) -> pd.DataFrame:
    """Return a calibrated probabilities DataFrame for many rows in one call."""
    frame = features.reindex(columns=list(models.feature_columns), fill_value=0.0)
    values = _probabilities(models, frame)
    return pd.DataFrame(values, columns=list(LABEL_MAP.values()), index=frame.index)


def neutral_probabilities() -> dict[str, float]:
    """Return equal probabilities when no trained model is available."""
    return {"BUY": 1 / 3, "SELL": 1 / 3, "HOLD": 1 / 3}


def model_path(pair: str, timeframe: str) -> Path:
    """Return the joblib path for a pair/timeframe model."""
    return cfg.MODELS_DIR / f"{pair}_{timeframe}{cfg.MODEL_FILE_SUFFIX}"


def save_models(models: Models, pair: str, timeframe: str) -> Path:
    """Serialise atomically and keep the previous model as a rollback copy."""
    import joblib  # type: ignore[import-not-found]

    cfg.MODELS_DIR.mkdir(parents=True, exist_ok=True)
    path = model_path(pair, timeframe)
    if path.exists():
        shutil.copy2(path, path.with_name(f"{path.stem}.previous{path.suffix}"))
    temp = path.with_name(f"{path.name}.tmp")
    try:
        joblib.dump(models, temp)
        os.replace(temp, path)
    finally:
        if temp.exists():
            temp.unlink()
    return path


def load_models(pair: str, timeframe: str) -> Models | None:
    """Load a trained ensemble; return None when absent or corrupt."""
    path = model_path(pair, timeframe)
    if not path.exists():
        return None
    try:  # pragma: no cover - depends on file state
        import joblib  # type: ignore[import-not-found]

        return joblib.load(path)
    except Exception:
        return None


def should_promote(candidate: Models, production: Models | None) -> bool:
    """Promote only on valid, sufficiently sampled, newer OOS evidence."""
    if str(_attr(candidate, "feature_schema_version", "")) != cfg.FEATURE_SCHEMA_VERSION:
        return False
    if candidate.oos_sharpe < float(cfg.MIN_OOS_SHARPE_TO_PROMOTE):
        return False
    if candidate.oos_profit_factor < float(cfg.MIN_OOS_PROFIT_FACTOR_TO_PROMOTE):
        return False
    if int(_attr(candidate, "oos_trades", 0)) < int(cfg.MIN_OOS_TRADES_TO_PROMOTE):
        return False
    if production is None:
        return True
    if candidate.oos_sharpe < (
        float(_attr(production, "oos_sharpe", 0.0)) + float(cfg.MIN_OOS_SHARPE_IMPROVEMENT)
    ):
        return False
    if candidate.oos_profit_factor < float(_attr(production, "oos_profit_factor", 0.0)):
        return False
    candidate_end = str((_attr(candidate, "oos_window", {}) or {}).get("end", ""))
    production_end = str((_attr(production, "oos_window", {}) or {}).get("end", ""))
    if candidate_end and production_end and candidate_end < production_end:
        return False
    return True
