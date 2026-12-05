"""Weighted multi-engine decision logic with confluence filters."""

from __future__ import annotations

from dataclasses import dataclass, field, replace

import config as cfg


@dataclass(frozen=True)
class Decision:
    """Final trade decision and the reasons behind it."""

    signal: str
    score: float
    probabilities: dict[str, float]
    reasons: list[str] = field(default_factory=list)
    news_lockout: bool = False

    @property
    def should_trade(self) -> bool:
        """Whether the decision permits order execution."""
        return self.signal in {"BUY", "SELL"} and not self.news_lockout


def decision_score(
    technical: float,
    fundamental: float,
    sentiment: float,
    *,
    ignore_neutral: bool = True,
) -> float:
    """Combine informative engine scores using configured weights.

    A neutral macro or sentiment feed is non-directional. Renormalising over
    the remaining active engines lets a strong technical edge propose a trade
    for every instrument instead of dragging all pairs toward 50.
    """
    weights = cfg.ENGINE_WEIGHTS
    contributions = [(technical, float(weights["technical_smc"]))]
    active_weight = float(weights["technical_smc"])
    epsilon = float(cfg.NEUTRAL_FEED_EPSILON)
    for value, weight in (
        (fundamental, float(weights["fundamental"])),
        (sentiment, float(weights["sentiment"])),
    ):
        if ignore_neutral and abs(float(value) - 50.0) < epsilon:
            continue
        contributions.append((float(value), weight))
        active_weight += weight
    if active_weight <= 0:
        return 50.0
    return float(sum(value * weight for value, weight in contributions) / active_weight)


def decide(
    *,
    technical: float,
    fundamental: float,
    sentiment: float,
    probabilities: dict[str, float],
    adx: float,
    news_lockout: bool,
    buy_threshold: float | None = None,
    sell_threshold: float | None = None,
    min_adx: float | None = None,
) -> Decision:
    """Apply weighted scoring and confluence rules to produce a signal."""
    buy_limit = cfg.BUY_SCORE_THRESHOLD if buy_threshold is None else buy_threshold
    sell_limit = cfg.SELL_SCORE_THRESHOLD if sell_threshold is None else sell_threshold
    adx_limit = cfg.MIN_ADX if min_adx is None else min_adx
    score = decision_score(technical, fundamental, sentiment)
    epsilon = float(cfg.NEUTRAL_FEED_EPSILON)
    neutral_feeds = [
        name for name, value in (("macro", fundamental), ("sentiment", sentiment))
        if abs(float(value) - 50.0) < epsilon
    ]
    reasons = [
        f"Tech {technical:.1f} / Fund {fundamental:.1f} / Sent {sentiment:.1f}",
        f"Weighted score {score:.1f}" + (
            f" · neutral {', '.join(neutral_feeds)} excluded" if neutral_feeds else ""
        ),
        f"ADX {adx:.1f}",
    ]
    if news_lockout:
        reasons.append("NEWS_LOCKOUT active -> HOLD")
        return Decision("HOLD", score, probabilities, reasons, True)

    min_probability = _probability(cfg.MIN_ML_PROBABILITY)
    buy_ok = (
        score >= buy_limit
        and _probability(probabilities.get("BUY", 0.0)) >= min_probability
        and adx > adx_limit
    )
    sell_ok = (
        score <= sell_limit
        and _probability(probabilities.get("SELL", 0.0)) >= min_probability
        and adx > adx_limit
    )

    if buy_ok and not sell_ok:
        reasons.append("BUY confluence confirmed")
        return Decision("BUY", score, probabilities, reasons, False)
    if sell_ok and not buy_ok:
        reasons.append("SELL confluence confirmed")
        return Decision("SELL", score, probabilities, reasons, False)

    reasons.append("Confluence requirements not met -> HOLD")
    return Decision("HOLD", score, probabilities, reasons, False)


def _probability(value: float) -> float:
    """Accept either 0-1 or 0-100 probability representations."""
    number = float(value)
    return number * 100.0 if 0.0 <= number <= 1.0 else number


def finalize_decision(
    result: Decision,
    report: dict[str, object],
    analysis: dict[str, object],
    *,
    timeframes: dict[str, str],
) -> tuple[Decision, dict[str, object]]:
    """Combine engine, bias-evidence and risk gates into one final verdict.

    The weighted engines propose a direction; this function is the last gate.
    A higher-timeframe bias is accepted only when at least
    :data:`config.MIN_BIAS_FACTORS` independent closed-candle factors agree. If
    that quality check fails the final result is HOLD, not a forced bias.
    """
    score = float(result.score)
    technical = float(report.get("score", score))
    buy_threshold = float(report.get("buy_threshold", cfg.BUY_SCORE_THRESHOLD))
    sell_threshold = float(report.get("sell_threshold", cfg.SELL_SCORE_THRESHOLD))
    # The scoring engine's HOLD may mean the score passed but ADX, ML
    # probability, or a news lockout failed. Never reconstruct a direction from
    # the score here: doing so would undo that earlier veto. Older callers that
    # omit proposed_signal use the already-gated Decision.signal.
    candidate_value = report.get("proposed_signal")
    candidate = str(result.signal if candidate_value is None else candidate_value).upper()
    if candidate not in {"BUY", "SELL"}:
        candidate = "HOLD"
    direction = candidate if candidate in {"BUY", "SELL"} else "HOLD"
    fundamental = float(report.get("fundamental", 50.0))
    sentiment = float(report.get("sentiment", 50.0))
    adx = float(report.get("adx", 0.0))
    min_adx = float(report.get("min_adx", cfg.MIN_ADX))
    probabilities = {
        key: _probability(value) for key, value in dict(report.get("probabilities", {})).items()
    }
    news_lockout = bool(report.get("news_lockout", False))
    calendar_note = str(report.get("calendar_note") or "")
    freshness_warning = str(analysis.get("freshness_warning") or "")
    freshness_age = float(analysis.get("price_age_minutes") or 0.0)
    risk_reward = float(analysis.get("risk_reward") or 0.0)
    style = str(analysis.get("style") or report.get("style") or "day")
    engine = dict(analysis.get("engine") or report.get("engine") or {})
    pair = str(analysis.get("pair") or report.get("pair") or "this pair")
    point_source = str(
        engine.get("point_source") or analysis.get("point_source") or "placeholder"
    )
    # The entry-derived risk engine is authoritative. A bias-timeframe stop can
    # still be present in ``analysis``; it must never replace the native-point
    # plan that actually sizes the entry, stop and TP ladder.
    sl_points = float(
        engine.get("sl_points") or analysis.get("sl_points")
        or engine.get("sl_eu_pips") or analysis.get("sl_eu_pips") or 0.0
    )
    sl_pips = float(engine.get("sl_pips") or analysis.get("sl_pips") or sl_points or 0.0)
    display_note = ""
    if str(engine.get("display_unit") or "") == "pips" and engine.get("sl_pips_display") is not None:
        display_note = f" · {float(engine['sl_pips_display']):.1f} pips"
    band = dict(
        engine.get("point_band") or engine.get("pip_band_eu")
        or cfg.STYLE_STOP_POINTS.get(style, cfg.STYLE_STOP_POINTS["day"])
    )
    band_min = float(band.get("min", 0.0))
    band_max = float(band.get("max", 0.0))
    quality_bias = str(analysis.get("quality_bias", "NEUTRAL"))
    quality_factors = int(analysis.get("quality_factors") or 0)
    # ``bias`` is the post-conflict value: a strong quality lean still becomes
    # NEUTRAL when the raw score/DXY side disagrees, and that veto must gate
    # alignment. ``quality_bias`` is evidence only. Fixtures that predate the
    # conflict field fall back to the structure lean.
    bias = str(analysis.get("bias") or quality_bias or "NEUTRAL")
    # Confirmation belongs to the completed entry candle. ``body_close`` is the
    # higher-timeframe map's close and stays available for bias evidence only.
    body_close = str(
        analysis.get("entry_body_close")
        or analysis.get("body_close")
        or "unknown"
    )
    body_close_role = "entry" if analysis.get("entry_body_close") else "bias"
    wanted = {"BUY": "BULLISH", "SELL": "BEARISH"}.get(direction, "NEUTRAL")
    body_direction = {"bullish close": "BUY", "bearish close": "SELL"}.get(body_close)
    # Directional gates describe a BUY/SELL proposal. When the weighted score
    # stays inside the neutral band there is no proposal, so they are reported
    # as not applicable instead of "failed" — a true HOLD is not a blocked trade.
    directional = direction in {"BUY", "SELL"}

    def directional_score_pass(value: float) -> bool:
        if direction == "BUY":
            return value >= float(report.get("buy_threshold", cfg.BUY_SCORE_THRESHOLD))
        if direction == "SELL":
            return value <= float(report.get("sell_threshold", cfg.SELL_SCORE_THRESHOLD))
        return False

    def agrees(score_value: float) -> bool:
        if abs(score_value - 50.0) < 1e-9:
            return True  # neutral feed: checked, but not a directional veto
        if direction == "BUY":
            return score_value >= 50.0
        if direction == "SELL":
            return score_value <= 50.0
        return False

    checks: list[dict[str, object]] = [
        {
            "label": "Agent-selected style", "required": True,
            "passed": style in cfg.TRADING_STYLES and str(engine.get("selection", "agent")) == "agent",
            "detail": f"{style.upper()} · {str(engine.get('selection_reason') or 'auto by market conditions')}",
        },
        {
            "label": "Technical / SMC", "required": True, "applicable": directional,
            "passed": directional_score_pass(technical),
            "detail": f"Score {technical:.1f} · ADX {adx:.1f}",
        },
        {
            "label": "ADX trend strength", "required": True, "applicable": directional,
            "passed": adx > min_adx,
            "detail": f"ADX {adx:.1f} · requires > {min_adx:.1f} for {style.upper()}",
        },
        {
            # FRED covers only one currency for most pairs, so macro is a
            # weighted input and a guide — never a stand-alone veto.
            "label": "Economic / fundamental", "required": False, "applicable": directional,
            "passed": agrees(fundamental),
            "detail": f"Macro {fundamental:.1f} (guide)" + (" · neutral feed" if abs(fundamental - 50.0) < 1.0 else ""),
        },
        {
            "label": "News sentiment", "required": False, "applicable": directional,
            "passed": agrees(sentiment),
            "detail": f"Sentiment {sentiment:.1f} (guide)" + (" · neutral feed" if abs(sentiment - 50.0) < 1.0 else ""),
        },
        {
            "label": "ML probability ≥ 60%", "required": True, "applicable": directional,
            "passed": direction != "HOLD" and probabilities.get(direction, 0.0) >= cfg.MIN_ML_PROBABILITY * 100.0,
            "detail": " · ".join(f"{key} {value:.0f}%" for key, value in probabilities.items()),
        },
        {
            "label": "News lockout clear", "required": True,
            "passed": not news_lockout,
            "detail": (
                "Clear around high-impact events" if not news_lockout else "HOLD forced by calendar"
            ) + (f" · {calendar_note}" if calendar_note else ""),
        },
        {
            # Freshness is reported as a warning, not a trading veto. A closed
            # market legitimately leaves the last completed candle old.
            "label": "Market data freshness", "required": False,
            "passed": not freshness_warning,
            "detail": freshness_warning or f"Last completed candle {freshness_age:.0f}m old · fresh",
        },
        {
            "label": "Completed-candle BOS / sweep-reclaim trigger",
            "required": True, "applicable": directional,
            "passed": bool(dict(analysis.get("entry_trigger") or {}).get(direction.lower(), False)),
            "detail": str(dict(analysis.get("entry_trigger") or {}).get("detail") or "No aligned trigger on the completed entry candle"),
        },
        {
            "label": "Continuous-market candle freshness", "required": True,
            "applicable": pair in cfg.CONTINUOUS_PAIRS,
            "passed": str(analysis.get("freshness_status") or "unknown") == "fresh",
            "detail": str(analysis.get("freshness_warning") or "Latest completed crypto candle is fresh"),
        },
        {
            "label": f"Bias quality ≥ {cfg.MIN_BIAS_FACTORS} factors", "required": True, "applicable": directional,
            "passed": quality_bias != "NEUTRAL" and quality_factors >= cfg.MIN_BIAS_FACTORS,
            "detail": f"{quality_bias} · {quality_factors} agreeing factors / {len(list(analysis.get('evidence', [])))} checked",
        },
        {
            "label": "Bias alignment", "required": True, "applicable": directional,
            "passed": direction == "HOLD" or bias == wanted,
            "detail": (
                f"{bias} vs {'no directional proposal' if direction == 'HOLD' else wanted}"
                + (
                    f" · structure leans {quality_bias} ({quality_factors} factors) but the score veto keeps bias neutral"
                    if bias == "NEUTRAL" and quality_bias != "NEUTRAL"
                    else ""
                )
            ),
        },
        {
            "label": "Entry candle confirmation", "required": True, "applicable": directional,
            "passed": body_direction == direction,
            "detail": (
                f"{body_close} confirms {direction} · {timeframes.get('entry', 'entry')} completed candle ({body_close_role})"
                if body_direction == direction else
                f"{body_close} does not confirm {direction} · {timeframes.get('entry', 'entry')} completed candle ({body_close_role})"
            ),
        },
        {
            "label": "Higher-timeframe POI tap + rejection", "required": True, "applicable": directional,
            "passed": bool(analysis.get("entry_poi_confirmed")),
            "detail": (
                f"{dict(analysis.get('entry_poi') or {}).get('timeframe', 'HTF')} "
                f"{dict(analysis.get('entry_poi') or {}).get('kind', 'FVG/OB')} tapped and rejected"
                if analysis.get("entry_poi_confirmed") else "Waiting for a completed entry candle to tap and reject an aligned higher-timeframe FVG/OB"
            ),
        },
        {
            "label": "Chart shape guide", "required": False, "applicable": directional,
            "passed": str(analysis.get("pattern", "none")) != "No confirmed shape",
            "detail": str(analysis.get("pattern", "none")),
        },
        {
            "label": f"Native SL band ({band_min:.0f}-{band_max:.0f} points)", "required": True,
            "passed": band_min <= sl_points <= band_max and sl_pips > 0,
            "detail": f"{sl_points:.1f} native points · {sl_pips:.1f} pair points{display_note}",
        },
        {
            "label": "Pair SL points supplied", "required": True,
            "passed": point_source in {"configured", "atr_scaled"} or (
                point_source == "structural_poi" and bool(analysis.get("entry_poi_confirmed"))
            ),
            "detail": (
                f"{pair} uses its supplied SL band"
                if point_source == "configured"
                else f"{pair} stop band scales with completed-candle ATR"
                if point_source == "atr_scaled"
                else f"Stop is sized from confirmed {dict(analysis.get('entry_poi') or {}).get('timeframe', 'HTF')} POI invalidation"
                if point_source == "structural_poi" and analysis.get("entry_poi_confirmed")
                else f"{pair} is on placeholder SL points · awaiting exact range"
            ),
        },
        {
            "label": "2:1 minimum gate", "required": True, "applicable": directional,
            "passed": risk_reward >= cfg.MIN_RISK_REWARD - 1e-9,
            "detail": f"Planned {risk_reward:.2f}R"
                      + (" · scalp fallback" if analysis.get("style_fallback") == "scalp" else ""),
        },
    ]

    failed = [
        str(check["label"]) for check in checks
        if check.get("required") and check.get("applicable", True) and not check.get("passed")
    ]
    final_signal = direction if direction in {"BUY", "SELL"} and not failed else "HOLD"
    actionable = final_signal in {"BUY", "SELL"} and not news_lockout
    two_r_ok = risk_reward >= cfg.MIN_RISK_REWARD - 1e-9
    fallback_style = str(analysis.get("style_fallback") or "")
    graded_style = "scalp" if fallback_style == "scalp" else style
    if point_source not in {"configured", "atr_scaled", "structural_poi"} or (
        point_source == "structural_poi" and not analysis.get("entry_poi_confirmed")
    ):
        setup_grade = "NO_SETUP_PLACEHOLDER_SL"
        setup_grade_detail = f"{pair} SL points not supplied · awaiting exact range"
    elif direction == "HOLD":
        # No directional proposal exists, so there is no 2R trade to grade.
        setup_grade = "NO_SETUP"
        setup_grade_detail = f"True HOLD · no directional proposal · plan would be {risk_reward:.2f}R"
    elif actionable and two_r_ok:
        setup_grade = f"{graded_style.upper()}_2R"
        setup_grade_detail = f"{graded_style.upper()} route confirmed · TP2 {risk_reward:.2f}R"
    elif not two_r_ok:
        setup_grade = "NO_SETUP_2R_FAIL"
        setup_grade_detail = f"TP2 {risk_reward:.2f}R below {cfg.MIN_RISK_REWARD:.1f}R"
    else:
        setup_grade = "NO_SETUP"
        setup_grade_detail = "Final gates not satisfied"
    style_tag = f" · {style.upper()} setup" if style in cfg.TRADING_STYLES else ""
    if final_signal == "BUY":
        verdict = f"Good time to BUY{style_tag}"
    elif final_signal == "SELL":
        verdict = f"Good time to SELL{style_tag}"
    else:
        verdict = f"No trade — wait for confluence{style_tag}"
    score_note = str(report.get("score_note") or "")
    if bias == "NEUTRAL" and quality_bias != "NEUTRAL":
        bias_text = (
            f"Bias from {timeframes.get('bias', 'higher timeframe')} is NEUTRAL: "
            f"structure leans {quality_bias} ({quality_factors} agreeing factors) "
            "but the score/DXY side disagrees and the veto holds"
        )
    else:
        bias_text = (
            f"Bias from {timeframes.get('bias', 'higher timeframe')} is {bias} "
            f"(quality {quality_bias}, {quality_factors} agreeing factors)"
        )
    summary = (
        f"Agent chose {style.upper()}: {str(engine.get('selection_reason') or 'market conditions')}. "
        f"{bias_text}. Technical {technical:.0f}, economic {fundamental:.0f}, "
        f"sentiment {sentiment:.0f}. Stop {sl_points:.1f} native points; entry from "
        f"{timeframes.get('entry', 'entry timeframe')} targets {risk_reward:.2f}R."
        + (f" {score_note}" if score_note else "")
    )
    entry_tf = str(timeframes.get("entry", "entry"))
    market_tf = str(timeframes.get("market", "H1"))
    bias_tf = str(timeframes.get("bias", "higher timeframe"))
    min_ml = _probability(cfg.MIN_ML_PROBABILITY)
    failed_checks = [
        check for check in checks
        if check.get("required") and check.get("applicable", True) and not check.get("passed")
    ]

    def _gate_reason(check: dict[str, object]) -> str:
        label = str(check.get("label") or "")
        if label.startswith("Technical / SMC"):
            return f"technical {technical:.1f} misses the {direction} threshold"
        if label.startswith("ADX trend strength"):
            return f"ADX {adx:.1f} is not above {min_adx:.1f}"
        if label.startswith("ML probability"):
            probability = _probability(probabilities.get(direction, 0.0))
            return f"{direction} ML probability {probability:.1f}% is below {min_ml:.0f}%"
        if label.startswith("News lockout"):
            return "a high-impact news window is active"
        if label.startswith("Bias quality"):
            return f"{quality_bias} bias has only {quality_factors}/{cfg.MIN_BIAS_FACTORS} agreeing factors"
        if label.startswith("Bias alignment"):
            return f"{bias} bias does not align with {wanted}"
        if label.startswith("Entry candle confirmation"):
            return f"the {entry_tf} candle closed {body_close}, not {direction.lower()}"
        if label.startswith("Higher-timeframe POI"):
            return f"no completed {entry_tf} candle has tapped and rejected an aligned {market_tf} FVG/OB yet"
        if label.startswith("Native SL band"):
            return f"stop {sl_points:.1f} points sits outside the {band_min:.0f}-{band_max:.0f} band"
        if label.startswith("Pair SL points"):
            return "the pair's stop points are still placeholders"
        if label.startswith("2:1 minimum"):
            return f"the plan reaches only {risk_reward:.2f}R (needs {cfg.MIN_RISK_REWARD:.0f}R)"
        detail = str(check.get("detail") or "").strip()
        return f"{label.lower()} ({detail})" if detail else label.lower()

    def _next_trigger(wanted_direction: str, failed_labels: list[str]) -> str:
        if any(label.startswith("Higher-timeframe POI") for label in failed_labels):
            return (
                f"waiting for a completed {entry_tf} sweep/tap and rejection of an aligned "
                f"{market_tf} FVG/OB"
            )
        if any(label.startswith("Entry candle confirmation") for label in failed_labels):
            return f"waiting for the {entry_tf} candle to close {wanted_direction.lower()}"
        if any(label.startswith("ML probability") for label in failed_labels):
            probability = _probability(probabilities.get(wanted_direction, 0.0))
            return (
                f"waiting for {wanted_direction} ML probability to reach {min_ml:.0f}% "
                f"(currently {probability:.1f}%)"
            )
        if any(label.startswith("ADX trend strength") for label in failed_labels):
            return f"waiting for ADX to rise above {min_adx:.1f} (currently {adx:.1f})"
        if any(label.startswith("Bias quality") for label in failed_labels):
            return f"waiting for {cfg.MIN_BIAS_FACTORS}+ agreeing {bias_tf} bias factors"
        if any(label.startswith("Bias alignment") for label in failed_labels):
            return f"waiting for {wanted.lower()} bias alignment (currently {bias})"
        if any(label.startswith("News lockout") for label in failed_labels):
            return "waiting for the high-impact news window to clear"
        if any(label.startswith("2:1 minimum") for label in failed_labels):
            return f"waiting for an entry/stop pair that clears {cfg.MIN_RISK_REWARD:.0f}R"
        if wanted_direction == "trade":
            return (
                f"waiting for a completed {entry_tf} FVG/OB tap and rejection "
                f"aligned with the {bias_tf} map"
            )
        return f"waiting for {entry_tf} confluence to confirm the {wanted_direction} setup"

    if final_signal == "HOLD" and direction == "HOLD":
        score_direction = (
            "BUY" if score >= buy_threshold else
            "SELL" if score <= sell_threshold else "HOLD"
        )
        proposal_blocks: list[str] = []
        proposal_labels: list[str] = []
        if score_direction in {"BUY", "SELL"}:
            if adx <= min_adx:
                proposal_blocks.append(f"ADX {adx:.1f} is below the {min_adx:.1f} minimum")
                proposal_labels.append("ADX trend strength")
            probability = _probability(probabilities.get(score_direction, 0.0))
            if probability < min_ml:
                proposal_blocks.append(
                    f"{score_direction} probability {probability:.1f}% is below {min_ml:.0f}%"
                )
                proposal_labels.append("ML probability")
            if news_lockout:
                proposal_blocks.append("a high-impact news lockout is active")
                proposal_labels.append("News lockout")
        if proposal_blocks:
            target = score_direction if score_direction in {"BUY", "SELL"} else "trade"
            hold_reason = (
                f"Blocked {score_direction} proposal · " + "; ".join(proposal_blocks)
                + f". Next trigger: {_next_trigger(target, proposal_labels)}."
            )
        else:
            structure_direction = (
                quality_bias if quality_bias in {"BULLISH", "BEARISH"} else bias
            )
            target = {"BULLISH": "BUY", "BEARISH": "SELL"}.get(structure_direction, "trade")
            model_direction = max(
                ("BUY", "SELL"), key=lambda key: _probability(probabilities.get(key, 0.0))
            )
            model_probability = _probability(probabilities.get(model_direction, 0.0))
            extra = ""
            if model_probability >= min_ml:
                extra += (
                    f" ML leans {model_direction} at {model_probability:.0f}%, "
                    "but the weighted score is neutral so no entry triggers."
                )
            if failed_checks:
                extra += (
                    " Data blockers: "
                    + "; ".join(_gate_reason(check) for check in failed_checks) + "."
                )
            hold_reason = (
                "True HOLD · no directional edge: "
                f"the weighted score {score:.1f} stayed inside the neutral band "
                f"({sell_threshold:.0f}-{buy_threshold:.0f}) with technical {technical:.1f}, "
                f"macro {fundamental:.1f}, sentiment {sentiment:.1f}."
                f"{extra} Next trigger: {_next_trigger(target, failed)}."
            )
    elif final_signal == "HOLD":
        details = "; ".join(_gate_reason(check) for check in failed_checks)
        hold_reason = (
            f"Blocked {direction} setup · {details or 'final gates not met'}. "
            f"Next trigger: {_next_trigger(direction, failed)}."
        )
    else:
        hold_reason = ""
    reasons = list(result.reasons) + [
        f"Final decision: {verdict} · bias {bias} ({quality_factors} factors) · R:R {risk_reward:.2f}",
        f"Setup grade: {setup_grade} · {setup_grade_detail}",
        f"Stop set to {sl_points:.1f} native points ({sl_pips:.1f} pair points{display_note}) · no cross-pair conversion",
    ]
    if freshness_warning:
        reasons.append(f"Market data: {freshness_warning}")
    if failed:
        reasons.append("Final gates not satisfied: " + ", ".join(failed))

    final: dict[str, object] = {
        "signal": final_signal,
        "verdict": verdict,
        "summary": summary,
        "actionable": actionable,
        "setup_grade": setup_grade,
        "setup_grade_detail": setup_grade_detail,
        "point_source": point_source,
        "failed_gates": failed,
        "proposed_signal": direction,
        "hold_reason": hold_reason,
        "bias": bias,
        "quality_bias": quality_bias,
        "quality_factors": quality_factors,
        "required_factors": cfg.MIN_BIAS_FACTORS,
        "timeframes": timeframes,
        "checks": checks,
        "evidence": list(analysis.get("evidence", [])),
        "engine": engine,
        "style": style,
        "raw": {
            "style": style,
            "sl_points": sl_points,
            "sl_eu_pips": sl_points,
            "sl_pips": sl_pips,
            "point_risk_usd": round(float(engine.get("point_risk_usd") or 0.0), 2),
            "equivalent_risk_usd": round(float(engine.get("benchmark_risk_usd") or 0.0), 2),
            "weighted_score": score,
            "technical": technical,
            "fundamental": fundamental,
            "sentiment": sentiment,
            "adx": adx,
            "ml_probabilities": probabilities,
            "news_lockout": news_lockout,
            "last_closed_candle_age_minutes": round(freshness_age, 1),
            "freshness_warning": freshness_warning,
            "risk_reward": risk_reward,
            "body_close": body_close,
            "body_close_role": body_close_role,
            "pattern": analysis.get("pattern", "none"),
            "trend": analysis.get("trend", "unknown"),
            "liquidity": analysis.get("liquidity_state", "unknown"),
            "pois": analysis.get("pois", []),
        },
    }
    return replace(result, signal=final_signal, reasons=reasons), final


def breakdown(decision: Decision) -> str:
    """Format a decision for logs and Telegram messages."""
    lines = [f"Signal: {decision.signal}", *decision.reasons]
    lines.append(
        "ML: "
        + " / ".join(f"{key} {value:.2f}" for key, value in decision.probabilities.items())
    )
    return "\n".join(lines)
