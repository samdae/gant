"""Replays can only consume evidence available by the original exchange close."""

import json
import unittest
from copy import deepcopy
from datetime import UTC, date, datetime
from unittest.mock import patch

from tradingagents.forecast_lab import replay_analysis as review


class ReplayAnalysisTests(unittest.TestCase):
    def setUp(self):
        self.job = dict(job_id=1776, ticker="VST", market="us", cycle=4,
                        created_at=datetime(2026, 12, 15, 0, tzinfo=UTC))
        self.cutoff = datetime(2026, 12, 14, 21, tzinfo=UTC)
        cal = review.exchange_calendars.get_calendar("XNYS")
        sessions = cal.sessions_window(date(2026, 12, 14), -65)
        bars = [dict(date=day.date().isoformat(), open=90, high=120, low=70, close=100,
                     volume=220, split=0, dividend=0, unexpected="forbidden") for day in sessions]
        bars[-1]["close"] = 110
        observed = datetime(2026, 12, 14, 22, tzinfo=UTC)
        self.snapshot = dict(
            ticker="VST", market="us", exchange="XNYS", currency="USD", instrument="EQUITY",
            source=review.SOURCE, provider_exchange="NYQ", data_session="2026-12-14",
            data_close_at=self.cutoff.isoformat(), observed_at=observed.isoformat(), bars=bars,
            benchmark=dict(status="available", ticker="SPY", source=review.SOURCE, bars=deepcopy(bars[-21:])),
            features=dict(trend_20d=100, outcome="forbidden"), sessions=["forbidden"],
            baseline="forbidden", actual="forbidden",
        )
        self.row = dict(id=21, observed_at=observed, created_at=observed, snapshot=self.snapshot)
        self.case = self.enterContext(patch.object(review, "_case", return_value=self.row))
        self.news = dict(
            version=1, ticker="VST", as_of=self.cutoff.isoformat(), status="partial",
            items=[dict(ref="N1", source="Google News RSS", publisher="Test", title="수요 증가",
                        published_at="2026-12-14T19:00:00Z", first_seen_at="2026-12-14T20:00:00Z",
                        url="https://example.test/forbidden")],
        )
        self.reader = self.enterContext(patch.object(review, "read_trade_news", return_value=self.news))
        self.enterContext(patch.object(review, "sleep"))
        self.invoke = self.enterContext(patch.object(review, "invoke_codex"))
        self.account = dict(cash=5000.0, shares=0, avg_cost=0.0, history="forbidden")
        self.answer = {k: "수요 증가 여부는 더 확인해야 한다." for k in review.SECTIONS}
        self.answer.update(decision="SELL", allocation_pct=100, citations=["N1"])

    def freeze(self):
        return review.freeze(self.job, "research")

    def test_closed_session_and_allowlist(self):
        packet = self.freeze()
        self.case.assert_called_once_with("research", "VST", "us", date(2026, 12, 14))
        self.reader.assert_called_once_with("VST", "us", self.cutoff)
        self.assertFalse(packet["late_observation"])
        self.assertEqual(packet["close"], 110)
        self.assertEqual(len(packet["bars"]), 65)
        self.assertAlmostEqual(packet["features"]["trend_20d"], .1)
        self.assertAlmostEqual(packet["features"]["relative_trend_20d"], 0)
        self.assertNotIn("forbidden", json.dumps({**packet, "news": []}, allow_nan=False))

    def test_late_session_requires_pre_open_archive(self):
        for hour, minute in [(14, 29), (14, 30)]:
            stamp = datetime(2026, 12, 15, hour, minute, tzinfo=UTC)
            self.row.update(observed_at=stamp, created_at=stamp)
            self.snapshot["observed_at"] = stamp.isoformat()
            if minute == 29:
                self.assertTrue(self.freeze()["late_observation"])
            else:
                with self.assertRaises(ValueError):
                    self.freeze()

    def test_identity_actions_and_quote_checks(self):
        for key, value in (("ticker", "OXY"), ("currency", "KRW"), ("data_close_at", "2026-12-14"),
                           ("data_session", "2026-12-15"), ("provider_exchange", "KSC")):
            with self.subTest(key=key), patch.dict(self.snapshot, {key: value}), self.assertRaises(ValueError):
                self.freeze()
        for key, value in (("date", "2026-12-15"), ("close", 0), ("close", float("nan")),
                           ("high", 90), ("low", True), ("split", 2)):
            with self.subTest(key=key), patch.dict(self.snapshot["bars"][-1], {key: value}), self.assertRaises(ValueError):
                self.freeze()
        self.snapshot["benchmark"]["bars"][-1]["date"] = "2026-12-15"
        with self.assertRaises(ValueError):
            self.freeze()
        self.reader.assert_not_called()

    def test_news_cutoff_and_unavailable_retry(self):
        for key in ("published_at", "first_seen_at"):
            with patch.dict(self.news["items"][0], {key: self.news["as_of"]}), self.assertRaises(ValueError):
                self.freeze()
        self.reader.reset_mock()
        self.reader.return_value = dict(self.news, status="unavailable", items=[])
        with self.assertRaises(RuntimeError):
            self.freeze()
        self.assertEqual(self.reader.call_count, 3)

    def test_sell_without_holdings_and_fresh_retry(self):
        packet = self.freeze()
        packet["features"]["outcome"] = "forbidden"
        packet["bars"][0]["label"] = "forbidden"
        self.invoke.side_effect = [TimeoutError(), json.dumps(self.answer)]
        self.assertEqual(review.analyze(packet, self.account, "model"), self.answer)
        self.assertEqual(self.invoke.call_count, 2)
        prompt = self.invoke.call_args.args[1]
        self.assertIn("수요 증가", prompt)
        self.assertNotIn("forbidden", prompt)
        self.assertNotIn(packet["observed_at"], prompt)

    def test_resumed_packet_checked_before_model(self):
        packet = self.freeze()
        for row, changes in [
            (packet["bars"][-1], {"date": "2026-12-15"}),
            (packet["news"][0], {"first_seen_at": packet["cutoff"]}),
            (packet["features"], {"trend_20d": "extra narrative"}),
            (packet, {"close": 50}),
        ]:
            with self.subTest(changes=changes), patch.dict(row, changes), self.assertRaises(ValueError):
                review.analyze(packet, self.account, "model")
        self.invoke.assert_not_called()

    def test_reject_bad_output_and_limit_retry(self):
        packet = self.freeze()
        for extra in [dict(decision="HOLD"), dict(allocation_pct=101), dict(allocation_pct=True),
                      dict(citations=["N2"]), dict(citations=[]), dict(citations=["N1", "N1"]),
                      dict(market="English"), dict(risk="**약세**"), dict(news="N2에 따르면"),
                      dict(bull="2026-12-16 상승"), dict(bear="12월 15일 급락"), dict(other=2)]:
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                review._review(json.dumps({**self.answer, **extra}), packet)
        self.invoke.return_value = "invalid"
        with self.assertRaises(ValueError):
            review.analyze(packet, self.account, "model")
        self.assertEqual(self.invoke.call_count, 2)

    def test_empty_archive_does_not_require_fabricated_sources(self):
        self.reader.return_value = dict(self.news, status="empty", items=[])
        self.invoke.return_value = json.dumps(dict(self.answer, decision="HOLD", allocation_pct=0, citations=[]))
        self.assertEqual(review.analyze(self.freeze(), self.account, "model")["citations"], [])
