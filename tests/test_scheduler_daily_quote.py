"""Scheduled paper trades must use the intended exchange session's raw close."""

import threading
import unittest
from datetime import date, datetime
from unittest.mock import Mock, patch

import pandas as pd

from tradingagents.errors import DataVendorError
from tradingagents.scheduler.daily_quote import latest_quote_day
from tradingagents.scheduler.ticker_scheduler import TickerScheduler


def chart(days, prices, *, zone="America/New_York", symbol="NVDA"):
    instrument = Mock()
    instrument.history.return_value = pd.DataFrame(
        {"Close": prices}, index=pd.DatetimeIndex(days, tz=zone),
    )
    instrument._price_history._history_metadata = {"symbol": symbol, "exchangeTimezoneName": zone}
    return instrument


class DailyQuoteTests(unittest.TestCase):
    def setUp(self):
        self.scheduler = object.__new__(TickerScheduler)
        self.scheduler._log_schedule_job = Mock()

    def test_closed_session_uses_calendar_and_local_market_time(self):
        cases = [
            ("NVDA", "us", "2026-12-19T01:00:00Z", "2026-12-18"),
            ("NVDA", "us", "2026-11-27T17:59:00Z", "2026-11-25"),  # Thanksgiving
            ("NVDA", "us", "2026-11-27T18:00:00Z", "2026-11-27"),  # early close
            ("005930.KS", "kr", "2026-12-18T06:29:00Z", "2026-12-17"),
            ("005930.KS", "kr", "2026-12-18T06:30:00Z", "2026-12-18"),
            ("BTC-USD", "us", "2026-12-19T01:00:00Z", "2026-12-19"),
        ]
        for ticker, market, instant, expected in cases:
            with self.subTest(instant=instant, ticker=ticker):
                day = latest_quote_day(ticker, market, datetime.fromisoformat(instant))
                self.assertEqual(day.isoformat(), expected)

    @patch("tradingagents.scheduler.daily_quote.yf.Ticker")
    def test_invalid_close_requeries_exact_day_with_matching_metadata(self, ticker):
        broken = chart(["2026-12-17", "2026-12-18"], [120, float("nan")])
        broken._price_history._history_metadata["exchangeName"] = "WRONG"
        valid = chart(["2026-12-18"], [141.22])
        valid._price_history._history_metadata["exchangeName"] = "NMS"
        ticker.side_effect = [broken, valid]
        metadata = {}
        quote = self.scheduler._get_latest_close(
            "NVDA", 1842, expected_date="2026-12-18", quote_metadata=metadata,
        )
        self.assertEqual(quote, (141.22, "2026-12-18"))
        self.assertEqual(metadata["exchangeName"], "NMS")
        self.assertEqual(broken.history.call_args.kwargs["period"], "5d")
        for instrument in (broken, valid):
            self.assertFalse(instrument.history.call_args.kwargs["auto_adjust"])
        args = valid.history.call_args.kwargs
        self.assertEqual((args["start"], args["end"]), ("2026-12-18", "2026-12-19"))

    @patch("tradingagents.scheduler.daily_quote.yf.Ticker")
    def test_future_row_does_not_move_krx_quote_forward(self, ticker):
        ticker.return_value = chart(
            ["2026-12-18", "2026-12-21"], [73000, 90000], zone="Asia/Seoul", symbol="005930.KS",
        )
        quote = self.scheduler._get_latest_close("005930.KS", 1, expected_date="2026-12-18")
        self.assertEqual(quote, (73000, "2026-12-18"))

    @patch("tradingagents.scheduler.daily_quote.yf.Ticker")
    def test_never_fills_from_stale_ambiguous_or_invalid_prices(self, ticker):
        for response in (
            chart(["2026-12-17"], [120]),
            chart(["2026-12-21"], [140]),
            chart(["2026-12-18", "2026-12-18"], [120, 121]),
            chart(["2026-12-18"], [float("inf")]),
            chart(["2026-12-18"], [0]),
            chart(["2026-12-18"], [-10]),
            chart(["2026-12-18"], [140], symbol="OTHER"),
        ):
            ticker.return_value = response
            with self.assertRaises(DataVendorError):
                self.scheduler._get_latest_close("NVDA", 1842, retries=0, expected_date="2026-12-18")

    @patch("tradingagents.storage.ScheduleJobRepository")
    @patch("tradingagents.storage.ScheduleConfigRepository")
    def test_completed_day_cannot_advance_or_repeat_a_cycle(self, configs, jobs):
        scheduler = self.scheduler
        scheduler.db = Mock()
        scheduler._ticker_locks = {"NVDA": threading.Lock()}
        scheduler._requeued_job_ids = set()
        scheduler._on_all_tickers_complete = Mock()
        scheduler.graph = Mock()
        scheduler._get_latest_market_date = Mock(return_value="2026-12-18")
        scheduler._run_analysis_cycle_impl = Mock()
        for recorded in (date(2026, 12, 18), date(2026, 12, 21)):
            configs.return_value.get_by_ticker.return_value = {"id": 1, "last_data_date": recorded}
            self.assertFalse(scheduler._run_analysis_cycle("NVDA"))
        jobs.return_value.create.assert_not_called()
        scheduler.db.execute_in_transaction.assert_not_called()
        scheduler._run_analysis_cycle_impl.assert_not_called()

    @patch("tradingagents.scheduler.ticker_scheduler.time.sleep")
    @patch("tradingagents.scheduler.daily_quote.yf.Ticker")
    @patch("tradingagents.storage.ScheduleJobRepository")
    @patch("tradingagents.storage.ScheduleConfigRepository")
    def test_early_quote_failure_keeps_vendor_classification(self, configs, jobs, ticker, sleep):
        self.scheduler.db = Mock()
        configs.return_value.get_by_ticker.return_value = {"market": "us"}
        ticker.side_effect = TimeoutError("sensitive provider detail")
        with self.assertRaises(DataVendorError):
            self.scheduler._run_analysis_cycle_impl("NVDA", 1842, expected_date="2026-12-18")
        self.assertEqual(ticker.call_count, 3)
        sleep.assert_called_once_with(30)
        failure = jobs.return_value.update_status.call_args
        self.assertEqual(failure.args, (1842, "failed"))
        self.assertEqual(failure.kwargs["error_type"], "vendor_failure")
        self.assertIn("2026-12-18", failure.kwargs["error_message"])
        self.assertIn("TimeoutError", failure.kwargs["error_detail"])
        self.assertNotIn("sensitive", str(failure))
