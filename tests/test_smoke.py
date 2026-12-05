"""Offline smoke tests for SokoSweep (no API keys or network required)."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from unittest import mock

import numpy as np
import pandas as pd
from datetime import datetime, timedelta, timezone

os.environ["SOKOSWEEP_OFFLINE"] = "1"

import api_server  # noqa: E402
import bias_engine as bias  # noqa: E402
import config as cfg  # noqa: E402
import data_manager as data  # noqa: E402
import decision_engine as decision  # noqa: E402
import execution_engine as execution  # noqa: E402
import fundamental_engine as fundamental  # noqa: E402
import performance_tracker as tracker  # noqa: E402
import risk_manager as risk  # noqa: E402
import sentiment_engine as sentiment  # noqa: E402
import signal_review  # noqa: E402
import strategy_engine as strategy  # noqa: E402
import technical_smc_engine as smc  # noqa: E402
import main  # noqa: E402
import ml_engine as ml  # noqa: E402


class SokoSweepSmokeTests(unittest.TestCase):
    """Core pipeline checks that run anywhere."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.frame = data.make_synthetic_candles("EUR_USD", "H1", 600)

    def test_candle_schema_and_completeness(self) -> None:
        self.assertEqual(list(self.frame.columns), list(cfg.CANDLE_SCHEMA))
        self.assertFalse(self.frame.isna().any().any())
        self.assertTrue(self.frame["timestamp_utc"].is_monotonic_increasing)
        last = self.frame["timestamp_utc"].iloc[-1].to_pydatetime()
        self.assertLess(last, datetime.now(timezone.utc))

    def test_features_are_finite(self) -> None:
        features = smc.build_features(self.frame)
        self.assertEqual(list(features.columns), list(smc.FEATURE_COLUMNS))
        self.assertTrue(bool(np.isfinite(features.to_numpy()).all()))

    def test_engines_are_neutral_offline(self) -> None:
        self.assertEqual(fundamental.fundamental_score("EUR_USD"), 50.0)
        self.assertEqual(sentiment.sentiment_score("EUR_USD"), 50.0)
        self.assertFalse(fundamental.is_news_lockout("EUR_USD"))

    def test_freshness_warning_distinguishes_closure_from_stale(self) -> None:
        weekend = datetime(2026, 11, 28, 5, 0, tzinfo=timezone.utc)  # Saturday
        result = data.freshness_status(600.0, now=weekend)
        self.assertEqual(result["status"], "market_closed")
        self.assertIn("Market closed", str(result["warning"]))

        active = datetime(2026, 11, 24, 12, 0, tzinfo=timezone.utc)  # Tuesday
        stale = data.freshness_status(30.0, now=active)
        self.assertEqual(stale["status"], "stale")
        self.assertIn("STALE DATA", str(stale["warning"]))
        self.assertEqual(data.freshness_status(5.0, now=active)["warning"], "")

    def test_market_closure_is_instrument_aware(self) -> None:
        weekend = datetime(2026, 11, 28, 5, 0, tzinfo=timezone.utc)
        self.assertTrue(data.market_closed(weekend, "XAU_USD"))
        self.assertFalse(data.market_closed(weekend, "BTC_USD"))

        xau = data.freshness_status(600.0, now=weekend, pair="XAU_USD")
        btc = data.freshness_status(600.0, now=weekend, pair="BTC_USD")
        self.assertEqual(xau["status"], "market_closed")
        self.assertEqual(btc["status"], "stale")
        self.assertIn("STALE DATA", str(btc["warning"]))

        closed_m15 = data.freshness_status(
            27.0, now=weekend, pair="BTC_USD", timeframe="M15"
        )
        self.assertEqual(closed_m15["status"], "fresh")

    def test_twelve_data_feed_drops_open_candle(self) -> None:
        class FakeResponse:
            def raise_for_status(self) -> None:
                return None

            def json(self) -> dict[str, object]:
                def candle(stamp: str, price: float) -> dict[str, str]:
                    return {
                        "datetime": stamp,
                        "open": str(price),
                        "high": str(price + 10),
                        "low": str(price - 10),
                        "close": str(price),
                    }
                return {
                    "status": "ok",
                    "values": [
                        candle("2026-11-28 10:45:00", 59100.0),  # still open
                        candle("2026-11-28 10:30:00", 59000.0),  # completed
                    ],
                }

        now = datetime(2026, 11, 28, 10, 47, tzinfo=timezone.utc)
        empty = pd.DataFrame(columns=list(cfg.CANDLE_SCHEMA))
        with mock.patch.object(data.cfg, "get_secret", return_value="test-key"), \
             mock.patch.object(data.requests, "get", return_value=FakeResponse()):
            frame = data.fetch_twelve_data_candles("BTC_USD", "M15", now=now)
        self.assertEqual(len(frame), 1)
        self.assertEqual(
            frame["timestamp_utc"].iloc[0], pd.Timestamp("2026-11-28 10:30:00", tz="UTC")
        )

        with mock.patch.object(data, "fetch_twelve_data_candles", return_value=empty) as td, \
             mock.patch.object(data, "fetch_oanda_candles", return_value=empty) as oa:
            data.fetch_primary_candles("BTC_USD", "M15", count=10)
            data.fetch_primary_candles("EUR_USD", "M15", count=10)
        td.assert_called_once()
        oa.assert_called_once()

    def test_twelve_data_429_starts_shared_cooldown(self) -> None:
        class RateLimited:
            status_code = 429
            headers = {"Retry-After": "2"}

            def json(self) -> dict[str, object]:
                return {"status": "error", "message": "rate limit"}

            def raise_for_status(self) -> None:
                raise AssertionError("429 must be handled before raise_for_status")

        data._clear_twelve_data_cooldown()
        with mock.patch.object(data.cfg, "get_secret", return_value="test-key"), \
             mock.patch.object(data.requests, "get", return_value=RateLimited()):
            with self.assertRaisesRegex(data.DataError, "rate limit"):
                data.fetch_twelve_data_candles("BTC_USD", "M15")
        self.assertGreater(data._twelve_data_cooldown_remaining(), 0.0)

        with mock.patch.object(data.cfg, "get_secret", return_value="test-key"), \
             mock.patch.object(data.requests, "get") as request:
            with self.assertRaisesRegex(data.DataError, "cooldown active"):
                data.fetch_twelve_data_candles("BTC_USD", "M15")
        request.assert_not_called()
        data._clear_twelve_data_cooldown()

    def test_twelve_data_h4_cutoff_uses_absolute_boundaries(self) -> None:
        class FakeResponse:
            def raise_for_status(self) -> None:
                return None

            def json(self) -> dict[str, object]:
                def candle(stamp: str, price: float) -> dict[str, str]:
                    return {
                        "datetime": stamp,
                        "open": str(price),
                        "high": str(price + 10),
                        "low": str(price - 10),
                        "close": str(price),
                    }
                return {
                    "status": "ok",
                    "values": [
                        candle("2026-11-28 08:00:00", 59100.0),  # still-open H4 bar
                        candle("2026-11-28 04:00:00", 59000.0),  # completed
                    ],
                }

        now = datetime(2026, 11, 28, 10, 47, tzinfo=timezone.utc)
        with mock.patch.object(data.cfg, "get_secret", return_value="test-key"), \
             mock.patch.object(data.requests, "get", return_value=FakeResponse()):
            frame = data.fetch_twelve_data_candles("BTC_USD", "H4", now=now)
        self.assertEqual(len(frame), 1)
        self.assertEqual(
            frame["timestamp_utc"].iloc[0], pd.Timestamp("2026-11-28 04:00:00", tz="UTC")
        )

    def test_continuous_pair_realigns_mismatched_history(self) -> None:
        stale = pd.DataFrame(
            {
                "timestamp_utc": [pd.Timestamp("2026-11-20 22:00:00", tz="UTC")],
                "open": [59000.0], "high": [59100.0], "low": [58900.0],
                "close": [59050.0], "volume": [1.0], "spread": [0.0],
            }
        )
        with mock.patch.object(data, "load_historical", return_value=stale), \
             mock.patch.object(data, "rebuild_from_oanda", return_value=500) as rebuild:
            added = data.sync_incremental("BTC_USD", "W1")
        self.assertEqual(added, 500)
        rebuild.assert_called_once_with("BTC_USD", "W1", count=500)

    def test_one_sided_macro_is_damped(self) -> None:
        snapshot = fundamental.MacroSnapshot(
            fed_funds=2.75, fed_funds_change=0.04, cpi_yoy=1.4,
            gdp_growth=3.1, unemployment=6.5, unemployment_change=-0.1,
        )
        self.assertTrue(snapshot.available)
        for pair in ("EUR_USD", "XAU_USD", "BTC_USD", "USD_JPY", "USD_CHF"):
            score = fundamental.fundamental_score(pair, snapshot)
            self.assertGreaterEqual(score, 50.0 - cfg.MACRO_MAX_SINGLE_CURRENCY_SHIFT)
            self.assertLessEqual(score, 50.0 + cfg.MACRO_MAX_SINGLE_CURRENCY_SHIFT)

    def test_calendar_outage_is_not_a_lockout(self) -> None:
        with mock.patch.object(
            fundamental, "is_news_lockout",
            side_effect=fundamental.FundamentalError("calendar 403"),
        ):
            _, _, lockout = main._engine_scores("EUR_USD", no_news=False)
        self.assertFalse(lockout)

    def test_calendar_403_is_actionable_and_not_a_lockout(self) -> None:
        class DeniedResponse:
            status_code = 403

            def raise_for_status(self) -> None:
                raise fundamental.requests.HTTPError("403 Client Error", response=self)

            def json(self) -> dict[str, str]:
                return {"error": "You don't have access to this resource."}

        fundamental._CALENDAR_CACHE.clear()
        fundamental._CALENDAR_ERROR = None
        try:
            with tempfile.TemporaryDirectory() as folder, mock.patch.object(cfg, "DATA_DIR", cfg.Path(folder)), mock.patch.object(
                cfg, "offline_mode", return_value=False
            ), mock.patch.object(
                cfg, "get_secret", side_effect=lambda name: "calendar-key" if name == "FINNHUB_CALENDAR_API_KEY" else "news-key"
            ), mock.patch.object(fundamental.requests, "get", return_value=DeniedResponse()) as get:
                events = fundamental.fetch_economic_calendar()
                self.assertEqual(events, [])
                self.assertIn("HTTP 403", fundamental.calendar_note())
                self.assertIn("no lockout applied", fundamental.calendar_note())
                self.assertFalse(fundamental.is_news_lockout("EUR_USD", events))
                self.assertEqual(get.call_args.kwargs["params"]["token"], "calendar-key")
        finally:
            fundamental._CALENDAR_CACHE.clear()
            fundamental._CALENDAR_ERROR = None

    def test_calendar_uses_dedicated_key_when_configured(self) -> None:
        class OkResponse:
            status_code = 200

            def raise_for_status(self) -> None:
                return None

            def json(self) -> dict[str, object]:
                return {"economicCalendar": [{
                    "time": "2026-11-28T13:30:00Z", "country": "US",
                    "event": "CPI", "impact": "high",
                }]}

        fundamental._CALENDAR_CACHE.clear()
        fundamental._CALENDAR_ERROR = None
        try:
            with tempfile.TemporaryDirectory() as folder, mock.patch.object(cfg, "DATA_DIR", cfg.Path(folder)), mock.patch.object(
                cfg, "offline_mode", return_value=False
            ), mock.patch.object(
                cfg, "get_secret", side_effect=lambda name: "calendar-key" if name == "FINNHUB_CALENDAR_API_KEY" else "news-key"
            ), mock.patch.object(fundamental.requests, "get", return_value=OkResponse()) as get:
                events = fundamental.fetch_economic_calendar()
                self.assertEqual(len(events), 1)
                self.assertEqual(events[0].currency, "USD")
                self.assertEqual(fundamental.calendar_note(), "")
                self.assertEqual(get.call_args.kwargs["params"]["token"], "calendar-key")
        finally:
            fundamental._CALENDAR_CACHE.clear()
            fundamental._CALENDAR_ERROR = None

    def test_local_calendar_csv_bypasses_finnhub_entitlement(self) -> None:
        now = datetime.now(timezone.utc) + timedelta(minutes=45)
        fundamental._CALENDAR_CACHE.clear()
        fundamental._CALENDAR_ERROR = None
        try:
            with tempfile.TemporaryDirectory() as folder:
                reference = cfg.Path(folder) / "reference"
                reference.mkdir()
                (reference / "calendar.csv").write_text(
                    "timestamp_utc,currency,title,impact\n"
                    f"{now.isoformat()},USD,CPI,high\n",
                    encoding="utf-8",
                )
                with mock.patch.object(cfg, "DATA_DIR", cfg.Path(folder)), mock.patch.object(
                    cfg, "offline_mode", return_value=False
                ), mock.patch.object(fundamental.requests, "get") as get:
                    events = fundamental.fetch_economic_calendar()
                    self.assertEqual(len(events), 1)
                    self.assertEqual(events[0].currency, "USD")
                    self.assertEqual(fundamental.calendar_note(), "")
                    self.assertTrue(fundamental.is_news_lockout("EUR_USD", events))
                    get.assert_not_called()
        finally:
            fundamental._CALENDAR_CACHE.clear()
            fundamental._CALENDAR_ERROR = None

    def test_dxy_reference_series_from_user_csv(self) -> None:
        bias._REFERENCE_SERIES_CACHE.clear()
        try:
            with tempfile.TemporaryDirectory() as folder:
                reference = cfg.Path(folder) / "reference"
                reference.mkdir()
                (reference / "DXY.csv").write_text(
                    "timestamp_utc,close\n" + "\n".join(
                        f"2026-11-27T00:{minute:02d}:00Z,{100 + index}" for index, minute in enumerate(range(60))
                    ),
                    encoding="utf-8",
                )
                with mock.patch.object(cfg, "DATA_DIR", cfg.Path(folder)), mock.patch.object(
                    cfg, "offline_mode", return_value=False
                ), mock.patch.object(cfg, "get_secret", return_value=None):
                    payload = bias.reference_series("DXY", 60)
                    self.assertEqual(payload["bias"], "BULLISH")
                    self.assertEqual(len(payload["values"]), 60)
                    self.assertIn("DXY.csv", payload["source"])
        finally:
            bias._REFERENCE_SERIES_CACHE.clear()

    def test_decision_confluence(self) -> None:
        result = decision.decide(
            technical=80,
            fundamental=70,
            sentiment=65,
            probabilities={"BUY": 0.75, "SELL": 0.05, "HOLD": 0.20},
            adx=30,
            news_lockout=False,
        )
        self.assertEqual(result.signal, "BUY")
        self.assertTrue(result.should_trade)
        locked = decision.decide(
            technical=80,
            fundamental=70,
            sentiment=65,
            probabilities={"BUY": 0.75, "SELL": 0.05, "HOLD": 0.20},
            adx=30,
            news_lockout=True,
        )
        self.assertEqual(locked.signal, "HOLD")

        neutral_feeds = decision.decide(
            technical=18.0,
            fundamental=50.0,
            sentiment=50.0,
            probabilities={"BUY": 0.05, "SELL": 0.84, "HOLD": 0.11},
            adx=30,
            news_lockout=False,
        )
        self.assertEqual(neutral_feeds.signal, "SELL")
        self.assertIn("neutral", " ".join(neutral_feeds.reasons))

    def test_position_sizing(self) -> None:
        size = risk.calculate_position_size(10_000, 1.10, 0.001, "EUR_USD", "BUY")
        self.assertGreater(size.units, 0)
        self.assertAlmostEqual(size.risk_cash, 100.0)
        self.assertAlmostEqual(size.risk_reward, 2.0)

    def test_kill_switches(self) -> None:
        now = datetime(2026, 11, 27, 10, 0, tzinfo=timezone.utc)
        state = risk.RiskState.initial(10_000, now)
        state.update(9_600, now)
        self.assertFalse(state.can_trade(now))
        self.assertTrue(state.can_trade(now + timedelta(hours=25)))
        halted = risk.RiskState.initial(10_000, now)
        halted.update(8_500, now)
        self.assertTrue(halted.halted)

    def test_ict_features_and_style_report(self) -> None:
        frame = strategy.add_ict_features(self.frame)
        self.assertTrue(bool(np.isfinite(frame[list(strategy.ICT_FEATURE_COLUMNS)].to_numpy()).all()))
        for style in ("scalp", "day", "swing"):
            self.assertEqual(strategy.select_style(self.frame, "H1", style), style)
            score = strategy.strategy_score(self.frame, style)
            self.assertGreaterEqual(score, 0.0)
            self.assertLessEqual(score, 100.0)
        report = strategy.style_report(self.frame, "H1", "auto")
        self.assertIn(report["style"], {"scalp", "day", "swing"})
        self.assertIn(report["phase"], {"accumulation", "markup", "distribution", "markdown", "range"})

    def test_style_specific_position_sizing(self) -> None:
        scalp = risk.calculate_position_size(
            10_000, 1.10, 0.001, "EUR_USD", "BUY", sl_mult=0.8, tp_mult=1.6
        )
        swing = risk.calculate_position_size(
            10_000, 1.10, 0.001, "EUR_USD", "BUY", sl_mult=1.8, tp_mult=4.0
        )
        self.assertAlmostEqual(scalp.risk_reward, 2.0)
        self.assertGreaterEqual(swing.risk_reward, 2.0)
        self.assertLess(abs(scalp.stop_loss - 1.10), abs(swing.stop_loss - 1.10))

    def test_bias_report_and_filter(self) -> None:
        frame = bias.add_bias_features(self.frame)
        self.assertIn("bias_score", frame.columns)
        self.assertIn("liquidity_target_buy", frame.columns)
        self.assertTrue(bool(np.isfinite(frame["bias_score"].to_numpy()).all()))
        report = bias.compute_bias(self.frame, "EUR_USD", style="day")
        self.assertIn(report.bias, {bias.BULLISH, bias.BEARISH, bias.NEUTRAL})
        self.assertGreaterEqual(report.confidence, 0.0)
        self.assertLessEqual(report.confidence, 100.0)
        self.assertTrue(bias.to_dict(report)["pois"])
        self.assertLess(bias._reference_adjustment("EUR_USD", bias.BULLISH), 0.0)

        buy = decision.decide(
            technical=80,
            fundamental=70,
            sentiment=65,
            probabilities={"BUY": 0.8, "SELL": 0.1, "HOLD": 0.1},
            adx=30,
            news_lockout=False,
        )
        from dataclasses import replace

        bearish = replace(report, bias=bias.BEARISH, confidence=80.0)
        neutral = replace(report, bias=bias.NEUTRAL, confidence=10.0)
        self.assertEqual(bias.apply_bias_filter(buy, bearish).signal, "HOLD")
        self.assertEqual(bias.apply_bias_filter(buy, neutral).signal, buy.signal)

    def test_liquidity_sweep_within_three_bars_counts_as_evidence(self) -> None:
        raw = data.make_synthetic_candles("EUR_USD", "M15", 200)
        featured = bias.add_bias_features(raw)
        atr = float(featured["atr_14"].iloc[-2] or 1.0)
        sweep_index = raw.index[-2]
        prior_high = float(featured["high"].rolling(20, min_periods=10).max().shift(1).iloc[sweep_index])
        raw.at[sweep_index, "high"] = prior_high + 2.0 * atr
        raw.at[sweep_index, "close"] = prior_high - 0.1 * atr

        report = bias.compute_bias(raw, "EUR_USD", style="day")
        evidence = next(item for item in report.evidence if item.label == "Liquidity hunt / sweep")
        self.assertTrue(evidence.present)
        self.assertEqual(evidence.direction, bias.BEARISH)
        self.assertIn("last 3 completed candles", evidence.detail)

    def test_fvg_and_order_block_features_are_role_guided(self) -> None:
        featured = bias.add_bias_features(self.frame)
        last = featured.index[-1]
        atr = float(featured["atr_14"].iloc[-1] or 1.0)
        price = float(featured["close"].iloc[-1])

        featured.at[last, "bull_fvg_low"] = price - 0.4 * atr
        featured.at[last, "bull_fvg_high"] = price - 0.2 * atr
        featured.at[last, "bull_fvg_mitigated"] = 0.0
        featured.at[last, "validated_ob_bull"] = 1.0
        featured.at[last, "ob_bull_price"] = price - 0.5 * atr
        featured.at[last, "ob_bull_low"] = price - 0.6 * atr
        featured.at[last, "ob_bull_high"] = price - 0.4 * atr
        featured.at[last, "bear_fvg_low"] = price + 2.0 * atr
        featured.at[last, "bear_fvg_high"] = price + 2.1 * atr
        featured.at[last, "bear_fvg_mitigated"] = 0.0

        entry_zones = bias._fvg_ob_pois(featured, "M15", role="entry")
        bias_zones = bias._fvg_ob_pois(featured, "H4", role="bias")
        entry_kinds = {zone.kind for zone in entry_zones}
        self.assertIn("FVG_BULL", entry_kinds)
        self.assertIn("ORDER_BLOCK_BULL", entry_kinds)
        self.assertNotIn("FVG_BEAR", entry_kinds)  # beyond the 0.75 ATR entry limit
        self.assertIn("FVG_BEAR", {zone.kind for zone in bias_zones})
        far_gap = next(zone for zone in bias_zones if zone.kind == "FVG_BEAR")
        self.assertEqual(far_gap.role, "bias")
        self.assertEqual(far_gap.timeframe, "H4")
        self.assertIn("sell premium", far_gap.guideline)
        self.assertLess(far_gap.zone_low, far_gap.zone_high)

    def test_compute_bias_tags_closed_candle_gap_with_entry_role(self) -> None:
        raw = data.make_synthetic_candles("EUR_USD", "M15", 200)
        atr = float(strategy.add_ict_features(raw)["atr_14"].iloc[-1] or 1.0)
        last, reference = raw.index[-1], raw.index[-3]
        new_low = float(raw.at[reference, "high"]) + 0.25 * atr
        raw.at[last, "open"] = new_low + 0.05 * atr
        raw.at[last, "low"] = new_low
        raw.at[last, "close"] = new_low + 0.10 * atr
        raw.at[last, "high"] = new_low + 0.15 * atr

        report = bias.compute_bias(raw, "EUR_USD", style="day", timeframe="M15", role="entry")
        gaps = [poi for poi in report.pois if poi.kind == "FVG_BULL"]
        self.assertTrue(gaps)
        self.assertEqual(gaps[0].role, "entry")
        self.assertEqual(gaps[0].timeframe, "M15")
        self.assertIn("M5 / M15", gaps[0].guideline)
        self.assertTrue(any(reason.startswith("FVG/OB timeframes:") for reason in report.reasons))

    def test_backtest_simulation_executes_forced_signals(self) -> None:
        from decision_engine import Decision

        frame = strategy.add_ict_features(self.frame)
        decisions = [
            Decision("BUY", 80, {"BUY": 0.8, "SELL": 0.1, "HOLD": 0.1})
            for _ in range(len(self.frame))
        ]
        metrics = main._simulate_backtest(
            self.frame, decisions, 300, frame["atr_14"], sl_mult=1.2, tp_mult=2.4, max_hold=24
        )
        self.assertGreater(metrics["trades"], 0)
        self.assertGreaterEqual(metrics["win_rate"], 0.0)

    def test_agent_style_plan_uses_native_points(self) -> None:
        rates = {"USD": 1.0, "JPY": 0.0064, "CHF": 1.12, "AUD": 0.66, "GBP": 1.27}
        for pair in ("EUR_USD", "USD_JPY", "XAU_USD", "BTC_USD"):
            for style in cfg.STYLE_STOP_POINTS:
                band = risk.stop_point_band(pair, style)
                plan = risk.style_risk_plan(pair, 0.0, style, rates)
                self.assertEqual(plan["style"], style)
                self.assertEqual(plan["selection"], "agent")
                self.assertGreaterEqual(plan["sl_points"], band["min"])
                self.assertLessEqual(plan["sl_points"], band["max"])
                self.assertEqual(plan["risk_reward"], cfg.MIN_RISK_REWARD)
                self.assertAlmostEqual(plan["sl_points"], plan["sl_pips"], places=6)
                self.assertAlmostEqual(plan["point_size"], cfg.STOP_POINT_SIZE[pair], places=6)
                self.assertAlmostEqual(plan["sl_distance"], plan["sl_points"] * plan["point_size"], places=6)
        gold = risk.style_risk_plan("XAU_USD", 0.0, "day", rates)
        self.assertGreaterEqual(gold["sl_points"], cfg.GOLD_STOP_POINTS["day"]["min"])
        self.assertLessEqual(gold["sl_points"], cfg.GOLD_STOP_POINTS["day"]["max"])
        self.assertAlmostEqual(gold["point_size"], 1.0)
        self.assertIn("native", gold["normalization"])
        btc = risk.style_risk_plan("BTC_USD", 0.0, "day", rates)
        self.assertAlmostEqual(btc["point_size"], 1.0)
        self.assertAlmostEqual(btc["sl_distance"], btc["sl_points"], places=6)

    def test_pair_stop_bands_match_supplied_ranges(self) -> None:
        ranges = {
            "EUR_USD": (15.0, 25.0),
            "XAU_USD": (20.0, 50.0),
            "BTC_USD": (250.0, 500.0),
            "NAS100_USD": (250.0, 500.0),
        }
        for pair, (low, high) in ranges.items():
            self.assertEqual(risk.stop_point_source(pair), "configured", pair)
            for style in cfg.STYLE_STOP_POINTS:
                band = risk.stop_point_band(pair, style)
                self.assertEqual(band["min"], low, (pair, style, "min"))
                self.assertEqual(band["max"], high, (pair, style, "max"))
                plan = risk.style_risk_plan(pair, 0.0, style)
                self.assertEqual(plan["point_source"], "configured", (pair, style))
                self.assertGreaterEqual(plan["sl_points"], low, (pair, style, "plan"))
                self.assertLessEqual(plan["sl_points"], high, (pair, style, "plan"))
        for pair in ("GBP_USD", "USD_JPY", "AUD_USD", "USD_CHF"):
            self.assertNotIn(pair, cfg.PAIR_STOP_POINTS, pair)
            self.assertEqual(risk.stop_point_source(pair), "placeholder", pair)
            for style in cfg.STYLE_STOP_POINTS:
                band = risk.stop_point_band(pair, style)
                self.assertEqual(band, cfg.PLACEHOLDER_STOP_POINTS[style], (pair, style))
                plan = risk.style_risk_plan(pair, 0.0, style)
                self.assertEqual(plan["point_source"], "placeholder", (pair, style))
        self.assertEqual(cfg.PAIR_STOP_HARD_MAX_POINTS["EUR_USD"], 25.0)
        self.assertEqual(cfg.PAIR_STOP_HARD_MAX_POINTS["BTC_USD"], 500.0)
        self.assertEqual(cfg.PAIR_STOP_HARD_MAX_POINTS["NAS100_USD"], 500.0)

    def test_scalp_fallback_failure_keeps_list_reasons(self) -> None:
        buy = decision.Decision("BUY", 85.0, {"BUY": 0.8, "SELL": 0.1, "HOLD": 0.1}, ["forced buy"])
        with mock.patch.object(main.decision, "decide", return_value=buy), \
             mock.patch.object(main.bias, "apply_bias_filter", side_effect=lambda result, *_a, **_k: result), \
             mock.patch.object(main, "_plan_risk_reward", return_value=1.0):
            result, report = main._build_analysis(
                "EUR_USD", "M15", "H1", "H1", "auto", no_news=True
            )
        self.assertEqual(result.signal, "HOLD")
        self.assertEqual(report["analysis"].get("style_fallback"), "none")
        self.assertTrue(any("scalp fallback unavailable" in reason for reason in result.reasons))

    def test_gold_pip_display_is_label_only(self) -> None:
        rates = {"USD": 1.0}
        gold = risk.style_risk_plan("XAU_USD", 0.0, "day", rates)
        self.assertEqual(gold["display_unit"], "pips")
        self.assertAlmostEqual(gold["pip_size_display"], 0.1)
        self.assertAlmostEqual(gold["sl_pips_display"], gold["sl_points"] * 10.0, places=6)
        self.assertAlmostEqual(gold["tp_pips_display"], gold["sl_points"] * 2.0 * 10.0, places=6)
        self.assertAlmostEqual(gold["sl_distance"], gold["sl_points"] * 1.0, places=6)
        for pair in ("EUR_USD", "USD_JPY", "BTC_USD", "NAS100_USD"):
            plan = risk.style_risk_plan(pair, 0.0, "day", rates)
            self.assertEqual(plan["display_unit"], "points", pair)
            self.assertAlmostEqual(plan["sl_pips_display"], plan["sl_points"], places=6, msg=pair)

    def test_take_profit_ladder_uses_exact_r_multiples(self) -> None:
        closes = np.linspace(2340.0, 2348.0, 120)
        frame = pd.DataFrame({
            "timestamp_utc": pd.date_range("2026-01-01", periods=120, freq="h", tz="UTC"),
            "open": closes, "high": closes + 0.8, "low": closes - 0.8,
            "close": closes + 0.2, "volume": 100.0, "spread": 0.02,
        })
        frame.loc[85, ["open", "high", "low", "close"]] = [2354.0, 2354.4, 2353.6, 2354.2]
        plan = bias.BiasReport(
            bias=bias.BULLISH, confidence=80.0, score=70.0, trend="up", trendline="obeyed",
            liquidity_state="taken", phase="markup", reference_bias=bias.NEUTRAL,
            pois=(bias.Poi("RESISTANCE", 2354.2, 1.2, 0.8),), support=2342.0,
            resistance=2357.0, entry=2343.0, stop_loss=2337.5, take_profit=2354.0,
            reasons=(), body_close="bullish close", pattern="higher high", timeframe="M15",
        )
        ladder = main._take_profit_ladder(plan, frame)
        self.assertEqual([level["label"] for level in ladder], ["TP1", "TP2", "TP3", "TP4"])
        self.assertGreaterEqual(ladder[-1]["ratio"], cfg.MIN_RISK_REWARD)
        self.assertTrue(all(level["basis"] for level in ladder))
        self.assertGreater(ladder[1]["ratio"], ladder[0]["ratio"])
        self.assertGreater(ladder[2]["ratio"], ladder[1]["ratio"])
        self.assertEqual(ladder[1]["price"], 2354.0)
        for level, expected in zip(ladder, (1.0, 2.0, 2.5, 4.0)):
            self.assertAlmostEqual(level["ratio"], expected, places=6)
            self.assertAlmostEqual(abs(level["price"] - 2343.0), expected * 5.5, places=5)

    def test_final_decision_uses_every_gate(self) -> None:
        result = decision.Decision(
            "BUY", 84, {"BUY": 0.78, "SELL": 0.08, "HOLD": 0.14}
        )
        report: dict[str, object] = {
            "proposed_signal": "BUY",
            "score": 84.0,
            "buy_threshold": 68.0,
            "sell_threshold": 32.0,
            "adx": 30.0,
            "probabilities": {"BUY": 0.78, "SELL": 0.08, "HOLD": 0.14},
            "fundamental": 70.0,
            "sentiment": 75.0,
        }
        analysis: dict[str, object] = {
            "pair": "EUR_USD",
            "style": "day",
            "engine": {
                "selection": "agent",
                "selection_reason": "ADX and phase favour a day trade",
                "sl_points": 20.0,
                "sl_eu_pips": 20.0,
                "sl_pips": 20.0,
                "point_band": cfg.EUR_USD_STOP_POINTS["day"],
                "pip_band_eu": cfg.EUR_USD_STOP_POINTS["day"],
                "point_source": "configured",
            },
            "risk_reward": 2.0,
            "entry_poi_confirmed": True,
            "entry_trigger": {"buy": True, "sell": False, "detail": "BOS up"},
            "quality_bias": bias.BULLISH,
            "quality_factors": cfg.MIN_BIAS_FACTORS,
            "body_close": "bullish close",
            "pattern": "W bottom",
        }
        final_result, approved = decision.finalize_decision(
            result, report, analysis, timeframes={"entry": "15m", "market": "1H", "bias": "4H"}
        )
        self.assertEqual(final_result.signal, "BUY")
        self.assertTrue(approved["actionable"])
        self.assertEqual(approved["failed_gates"], [])
        self.assertEqual(approved["setup_grade"], "DAY_2R")

        swing = dict(analysis, style="swing")
        _, swing_final = decision.finalize_decision(
            result, report, swing, timeframes={"entry": "15m", "market": "1H", "bias": "4H"}
        )
        self.assertEqual(swing_final["setup_grade"], "SWING_2R")

        placeholder_engine = dict(analysis["engine"], point_source="placeholder")
        placeholder = dict(analysis, engine=placeholder_engine)
        placeholder_result, placeholder_final = decision.finalize_decision(
            result, report, placeholder, timeframes={"entry": "15m", "market": "1H", "bias": "4H"}
        )
        self.assertEqual(placeholder_result.signal, "HOLD")
        self.assertFalse(placeholder_final["actionable"])
        self.assertEqual(placeholder_final["setup_grade"], "NO_SETUP_PLACEHOLDER_SL")
        self.assertTrue(any("Pair SL points supplied" in gate for gate in placeholder_final["failed_gates"]))

        weak = dict(analysis, quality_factors=cfg.MIN_BIAS_FACTORS - 1)
        held_result, held = decision.finalize_decision(
            result, report, weak, timeframes={"entry": "15m", "market": "1H", "bias": "4H"}
        )
        self.assertEqual(held_result.signal, "HOLD")
        self.assertFalse(held["actionable"])
        self.assertTrue(any("Bias quality" in gate for gate in held["failed_gates"]))

    def test_final_gates_use_entry_candle_and_engine_stop(self) -> None:
        result = decision.Decision(
            "BUY", 84, {"BUY": 0.78, "SELL": 0.08, "HOLD": 0.14}
        )
        report: dict[str, object] = {
            "proposed_signal": "BUY",
            "score": 84.0,
            "buy_threshold": 68.0,
            "sell_threshold": 32.0,
            "adx": 30.0,
            "probabilities": {"BUY": 0.78, "SELL": 0.08, "HOLD": 0.14},
            "fundamental": 70.0,
            "sentiment": 75.0,
        }
        analysis: dict[str, object] = {
            "pair": "EUR_USD",
            "style": "day",
            "engine": {
                "selection": "agent",
                "selection_reason": "ADX and phase favour a day trade",
                "sl_points": 20.0,
                "sl_eu_pips": 20.0,
                "sl_pips": 20.0,
                "point_band": cfg.EUR_USD_STOP_POINTS["day"],
                "pip_band_eu": cfg.EUR_USD_STOP_POINTS["day"],
                "point_source": "configured",
            },
            # Deliberately stale bias-timeframe values and indecisive higher-TF
            # close: neither may veto the completed entry candle or its plan.
            "sl_points": 999.0,
            "sl_pips": 999.0,
            "sl_eu_pips": 999.0,
            "body_close": "indecisive close",
            "entry_body_close": "bullish close",
            "risk_reward": 2.0,
            "entry_poi_confirmed": True,
            "entry_trigger": {"buy": True, "sell": False, "detail": "BOS up"},
            "quality_bias": bias.BULLISH,
            "quality_factors": cfg.MIN_BIAS_FACTORS,
            "pattern": "W bottom",
        }
        _, final = decision.finalize_decision(
            result, report, analysis, timeframes={"entry": "15m", "market": "1H", "bias": "4H"}
        )
        self.assertEqual(final["failed_gates"], [])
        sl_gate = next(item for item in final["checks"] if item["label"].startswith("Native SL band"))
        self.assertIn("20.0 native points", str(sl_gate["detail"]))
        confirmation = next(item for item in final["checks"] if item["label"] == "Entry candle confirmation")
        self.assertIn("bullish close", str(confirmation["detail"]))
        self.assertIn("15m completed candle", str(confirmation["detail"]))

    def test_true_hold_does_not_report_directional_gates_as_failed(self) -> None:
        result = decision.Decision(
            "HOLD", 50.0, {"BUY": 0.2, "SELL": 0.2, "HOLD": 0.6}
        )
        report: dict[str, object] = {
            "proposed_signal": "HOLD",
            "score": 50.0,
            "buy_threshold": 68.0,
            "sell_threshold": 32.0,
            "adx": 18.0,
            "probabilities": {"BUY": 0.2, "SELL": 0.2, "HOLD": 0.6},
            "fundamental": 50.0,
            "sentiment": 50.0,
        }
        analysis: dict[str, object] = {
            "pair": "EUR_USD",
            "style": "day",
            "engine": {
                "selection": "agent",
                "selection_reason": "Range conditions favour no trade",
                "sl_points": 20.0,
                "sl_pips": 20.0,
                "point_band": cfg.EUR_USD_STOP_POINTS["day"],
                "point_source": "configured",
            },
            # Even a sub-2R plan is not a failed trade gate when no BUY/SELL
            # was proposed; it is only a hypothetical plan.
            "risk_reward": 1.1,
            "quality_bias": "NEUTRAL",
            "quality_factors": 0,
            "entry_body_close": "indecisive close",
            "pattern": "No confirmed shape",
        }
        final_result, final = decision.finalize_decision(
            result, report, analysis, timeframes={"entry": "15m", "market": "1H", "bias": "4H"}
        )
        self.assertEqual(final_result.signal, "HOLD")
        self.assertEqual(final["proposed_signal"], "HOLD")
        self.assertEqual(final["failed_gates"], [])
        self.assertEqual(final["setup_grade"], "NO_SETUP")
        self.assertIn("True HOLD", final["hold_reason"])
        self.assertNotIn("Planning gates", final["hold_reason"])
        directional_gates = {
            "Technical / SMC",
            "ML probability ≥ 60%",
            "Bias alignment",
            "Entry candle confirmation",
            "2:1 minimum gate",
        }
        for check in final["checks"]:
            if check["label"] in directional_gates:
                self.assertIs(check.get("applicable"), False, check["label"])

    def test_macro_and_sentiment_are_guides_not_vetoes(self) -> None:
        result = decision.Decision(
            "SELL", 31.0, {"BUY": 0.05, "SELL": 0.84, "HOLD": 0.11}
        )
        report: dict[str, object] = {
            "proposed_signal": "SELL",
            "score": 18.0,
            "buy_threshold": 68.0,
            "sell_threshold": 32.0,
            "adx": 30.0,
            "probabilities": {"BUY": 0.05, "SELL": 0.84, "HOLD": 0.11},
            "fundamental": 6.0,
            "sentiment": 50.0,
            "calendar_note": "Calendar feed unavailable (HTTPError) · no lockout applied",
        }
        analysis: dict[str, object] = {
            "pair": "EUR_USD",
            "style": "day",
            "engine": {
                "selection": "agent",
                "selection_reason": "ADX favours a day trade",
                "sl_points": 20.0,
                "sl_eu_pips": 20.0,
                "sl_pips": 20.0,
                "point_band": cfg.EUR_USD_STOP_POINTS["day"],
                "pip_band_eu": cfg.EUR_USD_STOP_POINTS["day"],
                "point_source": "configured",
            },
            "risk_reward": 2.0,
            "entry_poi_confirmed": True,
            "entry_trigger": {"buy": False, "sell": True, "detail": "BOS down"},
            "quality_bias": bias.BEARISH,
            "quality_factors": cfg.MIN_BIAS_FACTORS,
            "body_close": "bearish close",
            "pattern": "No confirmed shape",
            "price_age_minutes": 600.0,
            "freshness_warning": "Market closed · last completed candle 600m old",
        }
        _, final = decision.finalize_decision(
            result, report, analysis, timeframes={"entry": "15m", "market": "1H", "bias": "1H"}
        )
        self.assertEqual(final["signal"], "SELL")
        self.assertEqual(final["failed_gates"], [])
        self.assertIn("guide", " ".join(c["detail"] for c in final["checks"]))
        self.assertIn("Calendar feed unavailable", " ".join(c["detail"] for c in final["checks"]))
        freshness = next(c for c in final["checks"] if c["label"] == "Market data freshness")
        self.assertFalse(freshness["required"])
        self.assertFalse(freshness["passed"])
        self.assertIn("Market closed", freshness["detail"])

    def test_entry_plan_uses_last_closed_price_and_exact_levels(self) -> None:
        _, report = main._build_analysis(
            "EUR_USD", "M15", "H1", "H1", "auto", no_news=True
        )
        analysis = report["analysis"]
        engine = report["engine"]
        frame = data.ensure_data("EUR_USD", "M15")
        last_close = float(frame["close"].iloc[-1])
        entry = analysis.get("entry")
        if entry is None:
            self.assertIsNone(analysis.get("stop_loss"))
            self.assertIsNone(analysis.get("take_profit"))
            return
        self.assertAlmostEqual(float(entry), last_close, places=5)
        self.assertAlmostEqual(
            abs(float(entry) - float(analysis["stop_loss"])),
            float(engine["sl_distance"]),
            places=5,
        )
        self.assertAlmostEqual(
            abs(float(analysis["take_profit"]) - float(entry)),
            float(engine["tp_distance"]),
            places=5,
        )
        for level, ratio in zip(analysis["take_profit_ladder"], (1.0, 2.0, 2.5, 4.0)):
            self.assertAlmostEqual(float(level["ratio"]), ratio, places=6)
            self.assertAlmostEqual(
                abs(float(level["price"]) - float(entry)),
                ratio * float(engine["sl_distance"]),
                places=4,
            )
        self.assertIn("reference", analysis["entry_basis"].lower())

    def test_non_actionable_analysis_publishes_reference_watch_plan(self) -> None:
        checked = 0
        for pair, timeframe in (("EUR_USD", "M15"), ("XAU_USD", "H1"), ("USD_CHF", "M5")):
            _, report = main._build_analysis(
                pair, timeframe, "H1", "H1", "auto", no_news=True
            )
            analysis = report["analysis"]
            if report["final_decision"].get("actionable"):
                self.assertIsNone(analysis.get("reference_plan"))
                continue
            checked += 1
            self.assertTrue(analysis.get("reference_only"))
            self.assertIsNone(analysis.get("entry"))
            self.assertIsNone(analysis.get("stop_loss"))
            self.assertIsNone(analysis.get("take_profit"))
            plan = analysis.get("reference_plan")
            self.assertIsNotNone(plan)
            entry = float(plan["entry"])
            stop = float(plan["stop_loss"])
            target = float(plan["take_profit"])
            self.assertEqual(plan["entry_type"], "REFERENCE_WATCH")
            risk = abs(entry - stop)
            self.assertGreater(risk, 0.0)
            self.assertAlmostEqual(
                abs(target - entry) / risk, cfg.MIN_RISK_REWARD, places=6
            )
            self.assertGreater(len(plan["take_profit_ladder"]), 0)
        self.assertGreater(checked, 0)

    def test_live_analysis_ignores_manual_style(self) -> None:
        scalp_result, scalp_report = main._build_analysis(
            "EUR_USD", "M15", "H1", "H1", "scalp", no_news=True
        )
        swing_result, swing_report = main._build_analysis(
            "EUR_USD", "M15", "H1", "H1", "swing", no_news=True
        )
        self.assertEqual(scalp_result.signal, swing_result.signal)
        self.assertEqual(scalp_report["style"], swing_report["style"])
        self.assertEqual(scalp_report["final_decision"]["signal"], swing_result.signal)
        self.assertIn("engine", scalp_report)

    def test_system_freshness_uses_last_closed_candle(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = cfg.Path(folder) / "FRESHNESS_TEST_M15.parquet"
            recent = pd.Timestamp.now(tz="UTC") - pd.Timedelta(minutes=3)
            pd.DataFrame({
                "timestamp_utc": [pd.Timestamp("2020-01-01T00:00:00Z"), recent],
            }).to_parquet(path, index=False)
            age, pair, timeframe = api_server._newest_dataset([path])
        self.assertIsNotNone(age)
        self.assertGreater(age, 1.0)
        self.assertLess(age, 5.0)
        self.assertEqual(pair, "FRESHNESS_TEST")
        self.assertEqual(timeframe, "M15")

    def test_chart_guides_use_completed_entry_candles(self) -> None:
        guide = main._chart_guides(self.frame, "H1")
        self.assertTrue(guide["completed_only"])
        self.assertEqual(guide["timeframe"], "H1")
        self.assertEqual(len(guide["timestamps"]), int(main.cfg.READ_LOOKBACK_BARS))
        self.assertEqual(len(guide["series"]["ema_20"]), len(guide["timestamps"]))
        self.assertEqual(
            guide["timestamps"][-1],
            pd.Timestamp(self.frame["timestamp_utc"].iloc[-1]).isoformat(),
        )
        self.assertLessEqual(pd.Timestamp(guide["timestamps"][-1]), pd.Timestamp.now(tz="UTC"))
        self.assertTrue(guide["series"]["trend_up"])
        self.assertTrue(all(value is None or np.isfinite(value) for value in guide["series"]["trend_up"]))
        self.assertIn("atr_upper", guide["levels"])
        self.assertIn("ote_bull_low", guide["levels"])
        self.assertEqual(len(guide["candle_features"]), int(main.cfg.READ_LOOKBACK_BARS))
        first_key = guide["timestamps"][0]
        self.assertEqual(guide["candle_features"][first_key]["timestamp"], first_key)
        last_key = guide["timestamps"][-1]
        snapshot = guide["candle_features"][last_key]
        self.assertEqual(snapshot["timestamp"], last_key)
        self.assertIsInstance(snapshot["features"], list)
        self.assertIn("rsi_14", snapshot["metrics"])
        self.assertTrue(all(item["overlay"] for item in snapshot["features"]))
        trend = guide["trendline"]
        self.assertIsNotNone(trend)
        self.assertIn(trend["kind"], ("up", "down"))
        self.assertTrue(trend["label"].lower().startswith(trend["slope_label"]))
        self.assertIn(trend["start"]["timestamp"], guide["timestamps"])
        self.assertEqual(trend["end"]["timestamp"], guide["timestamps"][-1])
        self.assertLessEqual(trend["end"]["bar"], len(guide["timestamps"]) - 1)
        self.assertTrue(trend["selection_reason"])
        self.assertIn("least-squares", trend["geometry_reason"])

    def test_candle_feature_snapshot_maps_flags_to_pinnable_overlays(self) -> None:
        row = pd.Series({
            "timestamp_utc": pd.Timestamp("2026-11-28T03:45:00Z"),
            "high": 100.5, "low": 99.5, "close": 100.0,
            "sweep_bear": 1.0,
            "bull_fvg_start": 1.0, "bull_fvg_mitigated": 0.0,
            "bull_fvg_low": 99.0, "bull_fvg_high": 99.4,
            "trendline_up_obey": 1.0, "trendline_up": 99.6,
            "ema_20": 101.0, "ema_50": 100.0, "ema_200": 98.0, "adx_14": 30.0,
        })
        selected = {"label": "Rising support", "state": "obeyed"}
        snapshot = main._candle_feature_snapshot(row, selected)
        kinds = {item["kind"] for item in snapshot["features"]}
        overlays = {item["overlay"] for item in snapshot["features"]}
        self.assertIn("SWEEP_SELL_SIDE", kinds)
        self.assertIn("FVG_BULL", kinds)
        self.assertIn("TRENDLINE", kinds)
        self.assertTrue({"SWEEP", "FVG", "TL"}.issubset(overlays))
        trend_item = next(item for item in snapshot["features"] if item["kind"] == "TRENDLINE")
        self.assertIn("Rising support", trend_item["detail"])

    def test_journal_metrics(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            original = cfg.TRADES_DB
            cfg.TRADES_DB = cfg.Path(folder) / "trades.db"  # type: ignore[assignment]
            try:
                tracker.log_trade(
                    pair="EUR_USD",
                    timeframe="H1",
                    entry_ts="2026-01-01T00:00:00Z",
                    exit_ts="2026-01-01T02:00:00Z",
                    entry=1.10,
                    exit_price=1.12,
                    pnl=100.0,
                )
                metrics = tracker.performance_metrics()
                self.assertEqual(metrics["trade_count"], 1.0)
                self.assertEqual(metrics["win_rate"], 100.0)
            finally:
                cfg.TRADES_DB = original  # type: ignore[assignment]

    def test_closed_demo_trade_syncs_from_broker_to_journal_once(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            original = cfg.TRADES_DB
            cfg.TRADES_DB = cfg.Path(folder) / "sync_journal.db"  # type: ignore[assignment]
            try:
                tracker.record_pending_order(
                    broker_id="T-123",
                    broker_order_id="O-123",
                    broker_trade_id="T-123",
                    pair="XAU_USD",
                    timeframe="M15",
                    side="BUY",
                    units=10.0,
                    entry=59_000.0,
                    stop_loss=58_950.0,
                    take_profit=59_100.0,
                    entry_ts="2026-11-28T10:00:00Z",
                    style="day",
                    setup_grade="DAY_2R",
                    features={"rsi_14": 62.0, "signal": "BUY"},
                )
                engine = execution.ExecutionEngine()
                closed = [{
                    "id": "T-123",
                    "instrument": "XAU_USD",
                    "initialUnits": "10",
                    "initialPrice": "59000.0",
                    "averageClosePrice": "59100.0",
                    "openTime": "2026-11-28T10:00:00Z",
                    "closeTime": "2026-11-28T10:15:00Z",
                    "realizedPL": "100.0",
                }]
                with mock.patch.object(engine, "fetch_closed_trades", return_value=closed):
                    first = engine.sync_journal()
                    second = engine.sync_journal()
                self.assertEqual(len(first), 1)
                self.assertEqual(second, [])
                trades = tracker.fetch_trades()
                self.assertEqual(len(trades), 1)
                self.assertEqual(trades.iloc[0]["side"], "BUY")
                self.assertEqual(trades.iloc[0]["setup_grade"], "DAY_2R")
                features = tracker.journal_feature_rows()
                self.assertAlmostEqual(float(features.iloc[0]["rsi_14"]), 62.0)
                self.assertTrue(tracker.fetch_pending_orders().empty)
            finally:
                cfg.TRADES_DB = original  # type: ignore[assignment]

    def test_journal_training_rows_use_verified_outcomes(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            original = cfg.TRADES_DB
            cfg.TRADES_DB = cfg.Path(folder) / "training_rows.db"  # type: ignore[assignment]
            try:
                tracker.log_trade(
                    pair="EUR_USD", timeframe="H1", entry_ts="2026-01-01T00:00:00Z",
                    exit_ts="2026-01-01T02:00:00Z", entry=1.10, exit_price=1.12,
                    pnl=100.0, side="BUY",
                    features={"rsi_14": 70.0, "atr_14": 0.004, "signal": "BUY"},
                )
                tracker.log_trade(
                    pair="EUR_USD", timeframe="H1", entry_ts="2026-01-02T00:00:00Z",
                    exit_ts="2026-01-02T02:00:00Z", entry=1.12, exit_price=1.09,
                    pnl=-100.0, side="BUY",
                    features={"rsi_14": 40.0, "atr_14": 0.005, "signal": "BUY"},
                )
                features, labels, returns = tracker.journal_training_rows(
                    pair="EUR_USD", timeframe="H1",
                    feature_columns=["rsi_14", "atr_14"], start_index=100,
                )
                self.assertEqual(
                    list(features.index),
                    list(pd.to_datetime(["2026-01-01T00:00:00Z", "2026-01-02T00:00:00Z"], utc=True)),
                )
                self.assertEqual(list(labels), [1, 2])
                self.assertGreater(returns.iloc[0], 0.0)
                self.assertLess(returns.iloc[1], 0.0)
            finally:
                cfg.TRADES_DB = original  # type: ignore[assignment]

    def test_signal_outcomes_grade_from_later_completed_candles(self) -> None:
        def frame(rows: list[tuple[str, float, float, float, float]]) -> pd.DataFrame:
            stamps = [pd.Timestamp(item[0], tz="UTC") for item in rows]
            return pd.DataFrame({
                "timestamp_utc": stamps,
                "open": [item[1] for item in rows],
                "high": [item[2] for item in rows],
                "low": [item[3] for item in rows],
                "close": [item[4] for item in rows],
                "volume": [100.0] * len(rows),
                "spread": [0.01] * len(rows),
                "complete": [True] * len(rows),
            })

        winning = frame([
            ("2026-01-01T00:00:00Z", 100.0, 100.2, 99.8, 100.0),
            ("2026-01-01T01:00:00Z", 100.0, 100.8, 99.7, 100.4),
            ("2026-01-01T02:00:00Z", 100.4, 102.0, 100.2, 101.9),
        ])
        avoided = frame([
            ("2026-01-01T00:00:00Z", 100.0, 100.2, 99.8, 100.0),
            ("2026-01-01T01:00:00Z", 100.0, 100.4, 98.6, 99.0),
        ])
        frames = {"EUR_USD": winning, "GBP_USD": avoided}

        with tempfile.TemporaryDirectory() as folder:
            original = cfg.SIGNAL_OUTCOMES_DB
            cfg.SIGNAL_OUTCOMES_DB = cfg.Path(folder) / "signal_outcomes.db"  # type: ignore[assignment]
            try:
                tracker.record_signal_snapshot(
                    pair="EUR_USD", timeframe="H1", analysis_timeframe="H1",
                    bias_timeframe="H1", reference_ts="2026-01-01T00:00:00+00:00",
                    signal="BUY", proposed_signal="BUY", actionable=True, style="day",
                    setup_grade="DAY_2R", entry=100.0, stop_loss=99.0, take_profit=102.0,
                    score=80.0, adx=30.0, probabilities={"BUY": 0.75},
                    final_decision={"signal": "BUY", "failed_gates": []},
                    features={"rsi_14": 68.0},
                    context={"quality_bias": "BULLISH", "quality_factors": 2},
                )
                tracker.record_signal_snapshot(
                    pair="GBP_USD", timeframe="H1", analysis_timeframe="H1",
                    bias_timeframe="H1", reference_ts="2026-01-01T00:00:00+00:00",
                    signal="HOLD", proposed_signal="BUY", actionable=False, style="day",
                    setup_grade="NO_SETUP", entry=100.0, stop_loss=99.0, take_profit=102.0,
                    score=61.0, adx=18.0, probabilities={"BUY": 0.42},
                    final_decision={"signal": "HOLD", "failed_gates": ["Bias quality ≥ 2 factors"]},
                    features={"rsi_14": 44.0},
                    context={"quality_bias": "NEUTRAL", "quality_factors": 1},
                )
                with mock.patch.object(
                    signal_review.data, "ensure_data",
                    side_effect=lambda pair, timeframe, **kwargs: frames[pair],
                ):
                    grading = signal_review.grade_pending_signals()
                    payload = signal_review.review_payload(limit=50)
                self.assertEqual(grading["graded"], 2)
                rows = {row["pair"]: row for row in payload["rows"]}
                self.assertEqual(rows["EUR_USD"]["outcome"], "TP2")
                self.assertTrue(rows["EUR_USD"]["correct"])
                self.assertEqual(rows["GBP_USD"]["outcome"], "AVOIDED_SL")
                self.assertIsNone(rows["GBP_USD"]["correct"])
                self.assertEqual(payload["metrics"]["precision"], 100.0)
                self.assertEqual(payload["metrics"]["recall"], 100.0)
                self.assertEqual(payload["metrics"]["accuracy"], 100.0)
                self.assertEqual(payload["metrics"]["true_positive"], 1)
                self.assertEqual(payload["metrics"]["true_negative"], 1)
                self.assertIn("CONFLUENCE_CONFIRMED", [c["code"] for c in rows["EUR_USD"]["causes"]])
                self.assertIn("GOOD_AVOID", [c["code"] for c in rows["GBP_USD"]["causes"]])

                features, labels, returns = tracker.signal_training_rows(
                    pair="EUR_USD", timeframe="H1", feature_columns=["rsi_14"], start_index=10,
                )
                self.assertEqual(
                    list(features.index),
                    list(pd.to_datetime(["2026-01-01T00:00:00Z"], utc=True)),
                )
                self.assertEqual(list(labels), [1])
                self.assertGreater(float(returns.iloc[0]), 0.0)
            finally:
                cfg.SIGNAL_OUTCOMES_DB = original  # type: ignore[assignment]

    def test_signal_snapshot_dedupes_same_completed_bar(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            original = cfg.SIGNAL_OUTCOMES_DB
            cfg.SIGNAL_OUTCOMES_DB = cfg.Path(folder) / "signal_outcomes.db"  # type: ignore[assignment]
            try:
                for _ in range(2):
                    tracker.record_signal_snapshot(
                        pair="EUR_USD", timeframe="M15", analysis_timeframe="H1",
                        bias_timeframe="H1", reference_ts="2026-01-01T00:00:00+00:00",
                        signal="HOLD", proposed_signal="BUY", actionable=False, style="day",
                        setup_grade="NO_SETUP", entry=100.0, stop_loss=99.0,
                        take_profit=102.0, score=61.0, adx=18.0,
                        probabilities={"BUY": 0.42}, final_decision={"signal": "HOLD"},
                        features={"rsi_14": 44.0}, context={},
                    )
                rows = tracker.fetch_signal_rows(limit=10)
                self.assertEqual(len(rows), 1)
                self.assertEqual(
                    rows.iloc[0]["signal_key"],
                    tracker.record_signal_snapshot(
                        pair="EUR_USD", timeframe="M15", analysis_timeframe="H1",
                        bias_timeframe="H1", reference_ts="2026-01-01T00:00:00+00:00",
                        signal="HOLD", proposed_signal="BUY", actionable=False, style="day",
                        setup_grade="NO_SETUP", entry=100.0, stop_loss=99.0,
                        take_profit=102.0, score=61.0, adx=18.0,
                        probabilities={"BUY": 0.42}, final_decision={"signal": "HOLD"},
                        features={"rsi_14": 44.0}, context={},
                    ),
                )
            finally:
                cfg.SIGNAL_OUTCOMES_DB = original  # type: ignore[assignment]

    def test_signal_time_expiry_and_missed_2r_are_classified(self) -> None:
        def frame(rows: list[tuple[str, float, float, float, float]]) -> pd.DataFrame:
            return pd.DataFrame({
                "timestamp_utc": [pd.Timestamp(item[0], tz="UTC") for item in rows],
                "open": [item[1] for item in rows],
                "high": [item[2] for item in rows],
                "low": [item[3] for item in rows],
                "close": [item[4] for item in rows],
                "volume": [100.0] * len(rows),
                "spread": [0.01] * len(rows),
                "complete": [True] * len(rows),
            })

        flat = frame(
            [("2026-01-01T00:00:00Z", 100.0, 100.2, 99.8, 100.0)]
            + [(f"2026-01-01T0{hour}:00:00Z", 100.0, 100.8, 99.5, 100.2)
               for hour in range(1, 9)]
        )
        winning = frame([
            ("2026-01-01T00:00:00Z", 100.0, 100.2, 99.8, 100.0),
            ("2026-01-01T01:00:00Z", 100.0, 100.6, 99.7, 100.4),
            ("2026-01-01T02:00:00Z", 100.4, 102.1, 100.2, 101.9),
        ])
        frames = {"EUR_USD": flat, "GBP_USD": winning}
        with tempfile.TemporaryDirectory() as folder:
            original = cfg.SIGNAL_OUTCOMES_DB
            cfg.SIGNAL_OUTCOMES_DB = cfg.Path(folder) / "signal_outcomes.db"  # type: ignore[assignment]
            try:
                for pair, signal in (("EUR_USD", "BUY"), ("GBP_USD", "HOLD")):
                    tracker.record_signal_snapshot(
                        pair=pair, timeframe="M15", analysis_timeframe="M15",
                        bias_timeframe="H1", reference_ts="2026-01-01T00:00:00+00:00",
                        signal=signal, proposed_signal="BUY", actionable=signal == "BUY",
                        style="scalp", setup_grade="SCALP_2R" if signal == "BUY" else "NO_SETUP",
                        entry=100.0, stop_loss=99.0, take_profit=102.0, score=80.0, adx=30.0,
                        probabilities={"BUY": 0.75}, final_decision={"signal": signal},
                        features={}, context={},
                    )
                with mock.patch.object(
                    signal_review.data, "ensure_data",
                    side_effect=lambda pair, timeframe, **kwargs: frames[pair],
                ):
                    grading = signal_review.grade_pending_signals()
                    payload = signal_review.review_payload(limit=20)
                self.assertEqual(grading["graded"], 2)
                rows = {row["pair"]: row for row in payload["rows"]}
                self.assertEqual(rows["EUR_USD"]["outcome"], "TIME_EXPIRY")
                self.assertFalse(rows["EUR_USD"]["correct"])
                self.assertEqual(rows["GBP_USD"]["outcome"], "MISSED_2R")
                self.assertIsNone(rows["GBP_USD"]["correct"])
                self.assertEqual(payload["metrics"]["false_positive"], 1)
                self.assertEqual(payload["metrics"]["false_negative"], 1)
                self.assertIn(
                    "MISSED_2R", [c["code"] for c in rows["GBP_USD"]["causes"]]
                )
            finally:
                cfg.SIGNAL_OUTCOMES_DB = original  # type: ignore[assignment]

    def test_pending_signal_waits_for_style_holding_window(self) -> None:
        def frame(rows: list[tuple[str, float, float, float, float]]) -> pd.DataFrame:
            return pd.DataFrame({
                "timestamp_utc": [pd.Timestamp(item[0], tz="UTC") for item in rows],
                "open": [item[1] for item in rows],
                "high": [item[2] for item in rows],
                "low": [item[3] for item in rows],
                "close": [item[4] for item in rows],
                "volume": [100.0] * len(rows),
                "spread": [0.01] * len(rows),
                "complete": [True] * len(rows),
            })

        reference = frame([("2026-01-01T00:00:00Z", 100.0, 100.2, 99.8, 100.0)])
        decisive = frame([
            ("2026-01-01T00:00:00Z", 100.0, 100.2, 99.8, 100.0),
            ("2026-01-01T01:00:00Z", 100.0, 102.1, 99.7, 101.8),
        ])
        with tempfile.TemporaryDirectory() as folder:
            original = cfg.SIGNAL_OUTCOMES_DB
            cfg.SIGNAL_OUTCOMES_DB = cfg.Path(folder) / "signal_outcomes.db"  # type: ignore[assignment]
            try:
                tracker.record_signal_snapshot(
                    pair="EUR_USD", timeframe="M15", analysis_timeframe="M15",
                    bias_timeframe="H1", reference_ts="2026-01-01T00:00:00+00:00",
                    signal="BUY", proposed_signal="BUY", actionable=True, style="scalp",
                    setup_grade="SCALP_2R", entry=100.0, stop_loss=99.0, take_profit=102.0,
                    score=80.0, adx=30.0, probabilities={"BUY": 0.75},
                    final_decision={"signal": "BUY", "failed_gates": []},
                    features={"rsi_14": 68.0}, context={},
                )
                with mock.patch.object(
                    signal_review.data, "ensure_data", return_value=reference
                ):
                    first = signal_review.grade_pending_signals()
                pending = tracker.fetch_signal_rows(limit=10).iloc[0]
                self.assertEqual(first["graded"], 0)
                self.assertEqual(pending["status"], "PENDING")
                self.assertEqual(pending["outcome"], "PENDING")
                self.assertTrue(pd.isna(pending["evaluated_at"]))
                self.assertIn(
                    "NOT_MATURED",
                    [item["code"] for item in json.loads(pending["cause_tags_json"])],
                )

                with mock.patch.object(
                    signal_review.data, "ensure_data", return_value=decisive
                ):
                    second = signal_review.grade_pending_signals()
                matured = tracker.fetch_signal_rows(limit=10).iloc[0]
                self.assertEqual(second["graded"], 1)
                self.assertEqual(matured["status"], "MATURED")
                self.assertEqual(matured["outcome"], "TP2")
                self.assertTrue(bool(matured["correct"]))
                self.assertFalse(pd.isna(matured["evaluated_at"]))
            finally:
                cfg.SIGNAL_OUTCOMES_DB = original  # type: ignore[assignment]

    def test_signal_review_mode_is_available(self) -> None:
        args = main.build_parser().parse_args(["--mode", "signal_review"])
        self.assertEqual(args.mode, "signal_review")

    def test_journal_sync_mode_is_available(self) -> None:
        args = main.build_parser().parse_args(["--mode", "journal_sync"])
        self.assertEqual(args.mode, "journal_sync")


class MachineLearningTests(unittest.TestCase):
    """Focused checks for the corrected supervised-learning pipeline."""

    def test_triple_barrier_uses_ml_barriers_and_censors_tail(self) -> None:
        frame = pd.DataFrame({
            "close": [100.0] * 7,
            "high": [100.2, 101.6, 100.2, 102.1, 100.2, 100.2, 100.2],
            "low": [99.8, 99.9, 98.4, 99.9, 99.8, 99.8, 99.8],
            "atr_14": [1.0] * 7,
        })
        labels, outcomes = ml.make_labels_and_outcomes(
            frame, horizon=3, tp_mult=cfg.ML_TP_ATR_MULTIPLIER,
            sl_mult=cfg.ML_SL_ATR_MULTIPLIER,
        )
        self.assertEqual(list(labels.iloc[:4]), [1, 2, 1, 0])
        self.assertAlmostEqual(float(outcomes.iloc[0]), 1.0)
        self.assertAlmostEqual(float(outcomes.iloc[1]), -1.0)
        self.assertAlmostEqual(float(outcomes.iloc[2]), cfg.ML_TP_ATR_MULTIPLIER / cfg.ML_SL_ATR_MULTIPLIER)
        self.assertTrue((labels.iloc[-3:] == -1).all())

    def test_training_frame_excludes_open_candles_and_live_feeds(self) -> None:
        candles = data.make_synthetic_candles("EUR_USD", "H1", 200)
        candles["complete"] = True
        open_bar = candles.iloc[[-1]].copy()
        open_bar["timestamp_utc"] = open_bar["timestamp_utc"] + pd.Timedelta(hours=1)
        open_bar["complete"] = False
        combined = pd.concat([candles, open_bar], ignore_index=True)
        features, labels, returns = ml.build_training_frame(combined)
        self.assertIsInstance(features.index, pd.DatetimeIndex)
        self.assertNotIn(str(open_bar["timestamp_utc"].iloc[0]), [str(v) for v in features.index])
        self.assertNotIn("fundamental_score", features.columns)
        self.assertNotIn("sentiment_score", features.columns)
        self.assertLessEqual(len(features), len(candles) - int(cfg.TRIPLE_BARRIER_BARS))
        self.assertEqual(len(features), len(labels))
        self.assertEqual(len(features), len(returns))

    def test_profit_factor_handles_no_losses_and_sharpe_respects_timeframe(self) -> None:
        self.assertEqual(
            ml._profit_factor(pd.Series([2.0, 1.0, 0.0])),
            float(cfg.PROFIT_FACTOR_NO_LOSS_CAP),
        )
        self.assertEqual(ml._profit_factor(pd.Series([0.0, 0.0])), 0.0)
        returns = pd.Series([0.01, 0.02, -0.01])
        expected = float(returns.mean() / returns.std() * np.sqrt(cfg.BARS_PER_YEAR["M15"]))
        self.assertAlmostEqual(ml._sharpe(returns, cfg.BARS_PER_YEAR["M15"]), expected)

    def test_promotion_gate_requires_sample_size_and_newer_window(self) -> None:
        def candidate(trades: int, end: str, sharpe: float = 1.0) -> ml.Models:
            return ml.Models(
                lgbm=None, xgb=None, classes=(0, 1, 2), feature_columns=(),
                oos_sharpe=sharpe, oos_profit_factor=2.0, oos_trades=trades,
                feature_schema_version=cfg.FEATURE_SCHEMA_VERSION,
                oos_window={"start": "2026-01-01", "end": end},
            )

        fresh = candidate(40, "2026-02-01")
        self.assertTrue(ml.should_promote(fresh, None))
        self.assertFalse(ml.should_promote(candidate(5, "2026-02-01"), None))
        stale_production = candidate(40, "2026-03-01", sharpe=0.5)
        self.assertFalse(ml.should_promote(fresh, stale_production))

    def test_calibrator_is_finite_and_normalized(self) -> None:
        labels = np.array([1] * 50 + [2] * 5 + [0] * 5)
        probs = np.array([[0.7, 0.2, 0.1]] * 50 + [[0.1, 0.2, 0.7]] * 5 + [[0.1, 0.8, 0.1]] * 5)
        calibrator, classes = ml._fit_calibrator(probs, labels, (0, 1, 2))
        self.assertIsNotNone(calibrator)
        calibrated = ml._apply_calibrator(calibrator, classes, probs)
        self.assertTrue(bool(np.isfinite(calibrated).all()))
        self.assertTrue(bool(np.allclose(calibrated.sum(axis=1), 1.0)))
        reliability = ml._reliability(calibrated, labels, (0, 1, 2))
        self.assertIn("brier", reliability)
        self.assertIn("ece", reliability)

    def test_train_models_runs_purged_walk_forward_with_dummy_boosters(self) -> None:
        class DummyBooster:
            def __init__(self) -> None:
                self.feature_importances_: np.ndarray | None = None

            def fit(self, features: pd.DataFrame, labels: pd.Series, sample_weight: np.ndarray | None = None) -> None:
                encoded = np.asarray(labels, dtype=int)
                counts = np.bincount(encoded, minlength=3)
                # Slight BUY bias so the walk-forward OOS trade metric is exercised.
                self.probs_ = (counts + np.array([1.0, 4.0, 1.0])) / (counts.sum() + 6.0)
                self.feature_importances_ = np.ones(features.shape[1], dtype=float)

            def predict_proba(self, features: pd.DataFrame) -> np.ndarray:
                return np.tile(self.probs_, (len(features), 1))

        stamps = pd.date_range("2026-01-01", periods=210, freq="h", tz="UTC")
        labels = pd.Series([0, 1, 2] * 70, index=stamps, dtype=int)
        returns = pd.Series(
            [0.0 if label == 0 else 1.33 if label == 1 else -1.0 for label in labels],
            index=stamps, dtype=float,
        )
        features = pd.DataFrame(
            {"ema_20": np.sin(np.arange(210)), "rsi_14": np.linspace(30.0, 70.0, 210)},
            index=stamps,
        )
        with mock.patch.object(ml, "_classifier_lgbm", side_effect=DummyBooster), \
             mock.patch.object(ml, "_classifier_xgb", side_effect=DummyBooster):
            models = ml.train_models(features, labels, returns, timeframe="M15")
        self.assertIsNotNone(models.calibrator)
        self.assertEqual(float(models.metrics.get("calibration_validated", 0.0)), 1.0)
        self.assertGreater(models.oos_trades, 0)
        self.assertEqual(models.oos_window["start"].startswith("2026"), True)
        self.assertTrue(bool(models.feature_importance))
        probabilities = ml.predict_probabilities(models, features)
        self.assertAlmostEqual(sum(probabilities.values()), 1.0)
        summary = ml.model_summary(models)
        self.assertTrue(summary["available"])
        self.assertIn("feature_drivers", summary)

    def test_run_train_respects_promotion_gate(self) -> None:
        """--mode train may only persist a candidate through the shared gate."""
        args = mock.Mock(pair="EUR_USD", timeframe="M15", no_news=True, force_promote=False)
        features = pd.DataFrame({"ema_20": [1.0] * 120})
        labels = pd.Series([0, 1, 2] * 40, index=features.index)
        returns = pd.Series([0.0, 1.0, -1.0] * 40, index=features.index)
        candidate, production = mock.Mock(), mock.Mock()
        with mock.patch.object(main.data, "ensure_data", return_value=features), \
             mock.patch.object(main, "_engine_scores", return_value=(50.0, 50.0, False)), \
             mock.patch.object(main.ml, "build_training_frame", return_value=(features, labels, returns)), \
             mock.patch.object(main, "_get_models", return_value=candidate), \
             mock.patch.object(main.ml, "load_models", return_value=production), \
             mock.patch.object(main.ml, "should_promote", return_value=False) as gate, \
             mock.patch.object(main.ml, "save_models") as save:
            main.run_train(args)
        gate.assert_called_once_with(candidate, production)
        save.assert_not_called()

        args.force_promote = True
        with mock.patch.object(main.data, "ensure_data", return_value=features), \
             mock.patch.object(main, "_engine_scores", return_value=(50.0, 50.0, False)), \
             mock.patch.object(main.ml, "build_training_frame", return_value=(features, labels, returns)), \
             mock.patch.object(main, "_get_models", return_value=candidate), \
             mock.patch.object(main.ml, "load_models", return_value=production), \
             mock.patch.object(main.ml, "should_promote", return_value=False), \
             mock.patch.object(main.ml, "save_models") as save:
            main.run_train(args)
        save.assert_called_once_with(candidate, "EUR_USD", "M15")

    def test_analysis_payload_exposes_model_explanation(self) -> None:
        """The dashboard receives advisory drivers without changing decisions."""
        report = {
            "style": "day", "phase": "range", "score": 50.0,
            "fundamental": 50.0, "sentiment": 50.0, "adx": 20.0,
            "probabilities": {"BUY": 0.2, "HOLD": 0.6, "SELL": 0.2},
            "model": {
                "available": True,
                "feature_schema_version": cfg.FEATURE_SCHEMA_VERSION,
                "label_rule": {"tp_atr": cfg.ML_TP_ATR_MULTIPLIER, "sl_atr": cfg.ML_SL_ATR_MULTIPLIER, "horizon": cfg.TRIPLE_BARRIER_BARS},
                "oos_sharpe": 0.4, "oos_profit_factor": 1.3, "oos_trades": 45,
                "oos_window": {"start": "2025-01-01", "end": "2026-01-01"},
                "calibrated": True, "metrics": {"f1": 0.6},
                "feature_drivers": [{"feature": "atr_14", "influence": 42.5}],
            },
            "news_lockout": False, "indicators": {}, "sl_atr": 1.5, "tp_atr": 3.0,
            "max_hold_bars": 12, "risk": {},
            "final_decision": {"signal": "HOLD", "actionable": False},
            "analysis": {"bias": "NEUTRAL"},
        }
        final = mock.Mock(signal="HOLD", should_trade=False, reasons=[], score=50.0)
        with mock.patch.object(api_server.orchestrator, "_build_analysis", return_value=(final, report)), \
             mock.patch.object(api_server, "_candles_payload", return_value=[]), \
             mock.patch.object(api_server.bias, "reference_series", return_value={"values": []}):
            payload = api_server.analysis_payload("EUR_USD", "H1", "auto", True)
        self.assertEqual(payload["model_feature_drivers"][0]["feature"], "atr_14")
        self.assertEqual(payload["model_decision"]["suggested"], "HOLD")
        self.assertFalse(payload["model_decision"]["used_in_final"])
        self.assertIn("method", payload["model_decision"])
        self.assertEqual(payload["model_decision"]["confidence"], 60.0)

    def test_int_query_rejects_out_of_range_values(self) -> None:
        self.assertEqual(api_server._int_query({"limit": "50"}, "limit", 200, 10, 500), 50)
        self.assertEqual(api_server._int_query({}, "limit", 200, 10, 500), 200)
        for raw in ("abc", "9", "501", "-9", ""):
            with self.assertRaises(ValueError):
                api_server._int_query({"limit": raw}, "limit", 200, 10, 500)

    def test_pick_recommended_setups_prefers_actionable_then_closest(self) -> None:
        rows = [
            {"pair": "EUR_USD", "timeframe": "M15", "bias_timeframe": "H1", "score": 70.0,
             "signal": "HOLD", "final_decision": {"signal": "HOLD", "proposed_signal": "BUY", "actionable": False, "failed_gates": ["Risk:Reward"]}},
            {"pair": "EUR_USD", "timeframe": "H1", "bias_timeframe": "H1", "score": 75.0,
             "signal": "BUY", "final_decision": {"signal": "BUY", "proposed_signal": "BUY", "actionable": True, "failed_gates": []}},
            {"pair": "BTC_USD", "timeframe": "M15", "bias_timeframe": "H1", "score": 20.0,
             "signal": "HOLD", "final_decision": {"signal": "HOLD", "proposed_signal": "SELL", "actionable": False, "failed_gates": ["Bias alignment", "ADX"]}},
        ]
        rec = api_server._pick_recommended_setups(rows)
        self.assertEqual(rec["EUR_USD"]["timeframe"], "H1")
        self.assertTrue(rec["EUR_USD"]["actionable"])
        self.assertEqual(rec["BTC_USD"]["proposed_signal"], "SELL")
        self.assertFalse(rec["BTC_USD"]["actionable"])

    def test_signals_payload_attaches_recommended_setup(self) -> None:
        def fake_row(pair, timeframe, style, no_news, bias_timeframe):
            actionable = pair == "EUR_USD" and timeframe == "M15"
            signal = "BUY" if actionable else "HOLD"
            return {
                "pair": pair, "label": pair, "timeframe": timeframe, "bias_timeframe": bias_timeframe,
                "signal": signal, "score": 75.0 if actionable else 50.0,
                "final_decision": {"signal": signal, "proposed_signal": "BUY", "actionable": actionable, "failed_gates": [] if actionable else ["Score threshold"]},
            }
        with mock.patch.object(api_server, "_signal_row", side_effect=fake_row):
            rows = api_server._build_signals_payload("auto", True, "H1")
        self.assertTrue(rows)
        self.assertTrue(all("recommended_setup" in row for row in rows))
        eur = [r for r in rows if r["pair"] == "EUR_USD" and r["timeframe"] == "M15"][0]
        self.assertEqual(eur["recommended_setup"]["timeframe"], "M15")
        self.assertTrue(eur["recommended_setup"]["actionable"])


if __name__ == "__main__":
    unittest.main()
