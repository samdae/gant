"""Historical replay tests using only a private, short-lived PostgreSQL cluster."""

import json
import os
import tempfile
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import psycopg
from psycopg.rows import dict_row

from tradingagents.forecast_lab import replay_store as store


class SimulationTests(unittest.TestCase):
    def test_microshares_round_down_and_sell_is_capped(self):
        initial = {"cash": 10, "shares": 0, "avg_cost": 0}
        buy = store.simulate(initial, 6, {"decision": "BUY", "allocation_pct": 100})
        self.assertEqual(buy["after"], {"cash": .000004, "shares": 1.666666, "avg_cost": 6})
        sell = store.simulate(buy["after"], 3, {"decision": "SELL", "allocation_pct": 100})
        self.assertEqual(sell["after"], {"cash": 5.000002, "shares": 0, "avg_cost": 0})
        for decision, pct in (("SELL", 100), ("HOLD", 0), ("BUY", 0.000001)):
            result = store.simulate(initial, 10, {"decision": decision, "allocation_pct": pct})
            self.assertEqual(result, {"after": initial, "executed_action": "HOLD", "executed_shares": 0})
        for price, pct in ((0, 1), (1, -1), (1, 101), (float("nan"), 50)):
            with self.assertRaises(store.ReplayConflict):
                store.simulate(initial, price, {"decision": "BUY", "allocation_pct": pct})


def snapshot(job, _dsn):
    stamp = job["created_at"].isoformat()
    return {
        "ticker": job["ticker"], "market": "us", "currency": "USD",
        "session": (job["created_at"].astimezone(store.KST).date() - timedelta(days=1)).isoformat(),
        "observed_at": stamp, "provenance": {"archived_at": stamp, "hidden": "private"},
        "close": 25, "news_status": "available", "late_observation": False,
        "news": [
            {"ref": "N1", "title": "제목", "url": "https://example.com/news", "other": "private",
             "published_at": "2026-12-13T06:00:00+09:00"},
            {"ref": "N2", "title": "private", "url": "file:///private", "published_at": "2026-12-11T00:00:00Z"},
            {"ref": "N3", "title": "private", "url": "https://example.com/other",
             "published_at": "2026-12-14T12:00:00+00:00", "published_day": "2026-12-13"},
        ],
    }


def review(packet, before, model):
    return {
        "decision": "BUY" if not before["shares"] else "SELL", "allocation_pct": 50,
        "citations": ["N1", "N2"], "hidden": "private",
        **{k: "분석" for k in ("market", "news", "bull", "bear", "risk", "rationale")},
    }


class ProjectionTests(unittest.TestCase):
    def test_latest_news_day_includes_uncited_and_ignores_conservative_day_bound(self):
        when = datetime(2026, 12, 15, 0, 1, tzinfo=store.KST)
        packet = snapshot({"ticker": "FOO", "created_at": when}, "test")
        account = {"cash": 5000, "shares": 0, "avg_cost": 0}
        result = review(packet, account, "stub")
        row = {
            "ticker": "FOO", "cycle": 1, "job_id": 1, "session": date(2026, 12, 14),
            "currency": "USD", "original_at": when, "generated_at": when, "packet": packet,
            "result": result, "simulation": store.simulate(account, packet["close"], result),
        }
        self.assertEqual(store._public(row)["latest_news_at"], "2026-12-13T00:00:00+00:00")
        packet["news"][0]["published_at"] = "2026-12-13T12:00:00+09:00"
        self.assertEqual(store._public(row)["latest_news_at"], "2026-12-13T03:00:00+00:00")
        packet["news"] = []
        self.assertIsNone(store._public(row)["latest_news_at"])


@unittest.skipUnless(os.getenv("PG_TEST_BINDIR"), "Set PG_TEST_BINDIR for disposable PostgreSQL")
class ReplayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Use the same disposable local cluster and real application schema as the ledger tests.
        from test_ledger import LedgerDatabaseTests
        LedgerDatabaseTests.setUpClass.__func__(cls)

    def connect(self):
        return psycopg.connect(self.db.db_url, autocommit=True, row_factory=dict_row)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.public = self.root / "replays" / "public.json"
        self.dbc = self.connect()
        self.addCleanup(self.dbc.close)
        self.dbc.execute("TRUNCATE schedule_configs,positions CASCADE")
        self.dbc.execute("DROP TABLE IF EXISTS schedule_replays")
        self.start = datetime(2026, 12, 15, 0, 1, tzinfo=store.KST)
        self.freeze = self.enterContext(patch("tradingagents.forecast_lab.replay_analysis.freeze", side_effect=snapshot))
        self.analyze = self.enterContext(patch("tradingagents.forecast_lab.replay_analysis.analyze", side_effect=review))

    def jobs(self, ticker, n=2):
        config = self.dbc.execute(
            """INSERT INTO schedule_configs (ticker,current_cycle,created_at)
               VALUES (%s,%s,%s) RETURNING id""", (ticker, n, self.start)
        ).fetchone()["id"]
        return [
            self.dbc.execute(
                """INSERT INTO schedule_jobs (schedule_config_id,scheduled_cycle,status,created_at)
                   VALUES (%s,%s,'failed',%s) RETURNING id""",
                (config, i + 1, self.start + timedelta(days=i)),
            ).fetchone()["id"] for i in range(n)
        ]

    def replay(self, **opts):
        with self.connect() as conn:
            return store.run(conn, self.root, "test", "stub", from_date=date(2026, 12, 15),
                             to_date=date(2026, 12, 16), **opts)

    def test_dry_run_lock_kst_gap_resume_and_isolation(self):
        first, second, _ = self.jobs("FOO", 3)
        self.jobs("BTC-USD")
        other = self.jobs("BAR", 1)[0]
        self.assertEqual(self.replay(), 0)
        self.assertIsNone(self.dbc.execute("SELECT to_regclass('schedule_replays') AS t").fetchone()["t"])
        with self.connect() as other_conn:
            other_conn.execute("SELECT pg_advisory_lock(1847334,1)")
            with self.assertRaises(store.ReplayConflict):
                self.replay(execute=True)
        self.assertEqual(self.replay(execute=True, job_id=[second]), 1)
        self.analyze.assert_not_called()

        def fail_one(packet, before, model):
            if packet["ticker"] == "FOO":
                raise TimeoutError("sensitive")
            return review(packet, before, model)
        self.analyze.side_effect = fail_one
        self.assertEqual(self.replay(execute=True), 1)
        self.assertEqual([row["job_id"] for row in json.loads(self.public.read_text("utf-8"))], [other])
        self.analyze.side_effect = review
        self.freeze.reset_mock()
        self.assertEqual(self.replay(execute=True), 0)
        self.assertEqual(self.freeze.call_count, 1)
        self.analyze.reset_mock()
        self.assertEqual(self.replay(execute=True), 0)
        self.analyze.assert_not_called()
        self.public.unlink()
        self.assertEqual(self.replay(export_only=True), 0)
        text = self.public.read_text("utf-8")
        self.assertNotIn("private", text)
        rows = {r["job_id"]: r for r in json.loads(text)}
        self.assertEqual(set(rows), {first, second, other})
        self.assertEqual(rows[first]["shares_after"], 100)
        self.assertEqual(rows[second]["shares_after"], 50)
        self.assertEqual(rows[second]["cash_after"], 3750)
        self.assertEqual(rows[second]["sources"], [{"ref": "N1", "title": "제목", "url": "https://example.com/news"}])
        for table in ("reports", "positions", "trades", "reflections"):
            self.assertIsNone(self.dbc.execute("SELECT 1 FROM " + table).fetchone())
        self.assertIsNone(self.dbc.execute("SELECT 1 FROM schedule_jobs WHERE status<>'failed'").fetchone())

    def test_changed_source_and_existing_position_block_publication(self):
        self.jobs("OWNED", 1)
        self.dbc.execute(
            "INSERT INTO positions (ticker,shares,opened_at,created_at) VALUES ('OWNED',1,%s,%s)",
            (self.start, self.start),
        )
        first, _ = self.jobs("RACE")

        def real_report_arrived(packet, before, model):
            self.dbc.execute(
                "INSERT INTO reports (schedule_job_id,created_at) VALUES (%s,now())", (first,)
            )
            return review(packet, before, model)
        self.analyze.side_effect = real_report_arrived
        self.assertEqual(self.replay(execute=True), 1)
        self.analyze.assert_called_once()
        self.assertEqual(json.loads(self.public.read_text("utf-8")), [])
