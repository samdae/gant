"""Sealed-score generation, recovery and read-path tests on the isolated acceptance DB."""

import os
import unittest
import uuid
from threading import Event, Thread
from unittest.mock import Mock

import psycopg
from fastapi.testclient import TestClient
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict
from psycopg.types.json import Jsonb

from tradingagents.forecast_lab.app import application
from tradingagents.forecast_lab.performance_commentary import SECTIONS, chart_metrics, publish_pending
from tradingagents.forecast_lab.store import Store
from tradingagents.forecast_lab.worker import Worker


SESSIONS = [f"2026-01-{day:02}" for day in range(5, 10)]


class IsolatedStore(Store):
    def _connect(self):
        conn = super()._connect()
        conn.execute(sql.SQL("SET search_path TO {}, pg_catalog").format(sql.Identifier(self.schema)))
        conn.commit()
        return conn


def generated(payload):
    return {
        market: {field: f"{scope['scored_count']}건의 검증 결과" for field in SECTIONS}
        for market, scope in payload["scopes"].items()
    }


@unittest.skipUnless(os.getenv("FORECAST_LAB_ACCEPTANCE_DSN"), "isolated acceptance DB required")
class CommentaryStoreTests(unittest.TestCase):
    def setUp(self):
        dsn = os.environ["FORECAST_LAB_ACCEPTANCE_DSN"]
        params = conninfo_to_dict(dsn)
        self.assertEqual((params["host"], params["port"], params["dbname"]),
                         ("127.0.0.1", "55434", "forecast_lab_acceptance"))
        self.store = IsolatedStore(dsn)
        self.store.schema = "qa_commentary_" + uuid.uuid4().hex
        with psycopg.connect(dsn) as conn:
            conn.execute(sql.SQL("CREATE SCHEMA {}").format(sql.Identifier(self.store.schema)))

        def cleanup():
            with psycopg.connect(dsn) as conn:
                conn.execute(sql.SQL("DROP SCHEMA {} CASCADE").format(sql.Identifier(self.store.schema)))

        self.addCleanup(cleanup)
        self.store.init()
        self.worker = Worker(self.store, Mock(), Mock())
        self.model = Mock(side_effect=generated)

    def outcome(self, ticker, market="kr", status="scored", actual=1):
        with self.store._connect() as conn:
            case = conn.execute("""
                INSERT INTO lab_cases(ticker,market,data_session,experiment_version,snapshot,
                                      observed_at,created_at,entry_at,exit_at)
                VALUES(%s,%s,'2026-01-01','v1',%s,'2026-01-01','2026-01-01','2026-01-05','2026-01-09')
                RETURNING id
            """, (ticker,market,Jsonb({"sessions": SESSIONS, "source": "fixture"}))).fetchone()["id"]
            for method, probability in (("single", 0.5), ("debate", 0.8 if actual else 0.3)):
                conn.execute("""
                    INSERT INTO lab_arms(case_id,method,status,probability,rationale,model,version,audit,published_at)
                    VALUES(%s,%s,'published',%s,'','model-1',%s,'{}','2026-01-01')
                """, (case,method,probability,method + "-v1"))
            if status is None:
                return case
            conn.execute("""
                INSERT INTO lab_outcomes(case_id,status,entry_open,exit_close,actual,evidence)
                VALUES(%s,%s,100,%s,%s,'{}')
            """, (case,status,101 if actual else 99,actual if status == "scored" else None))
            return case

    def due(self):
        with self.store._connect() as conn:
            conn.execute("UPDATE lab_commentary_batches SET next_try_at=clock_timestamp()")

    def test_bootstrap_maturity_scopes_and_read_only_get(self):
        kr = self.outcome("KR")
        us = self.outcome("US","us",actual=0)
        self.outcome("OLD-X",status="excluded")
        with TestClient(application(self.store,self.worker,Mock(),enabled=False)) as api:
            self.assertEqual(api.get("/api/performance-commentary").json(), {"commentary":None})
            self.assertEqual(api.get("/api/performance-commentary?market=nope").status_code,422)
            self.assertEqual(self.store.queue_scored_commentary(),2)
            self.assertTrue(publish_pending(self.store,self.model))
            first = self.model.call_args.args[0]["scopes"]
            self.assertEqual(set(first),{"all","kr","us"})
            self.assertEqual({r["case_id"] for r in first["all"]["new_outcomes"]},{kr,us})
            self.assertEqual(first["all"]["metrics"]["single_vs_debate"]["n"],2)
            self.assertAlmostEqual(first["all"]["metrics"]["single_vs_debate"]["debate_brier"],0.065)
            self.assertAlmostEqual(first["all"]["metrics"]["debate_calibration"]["mean_probability"],0.55)
            self.assertEqual(first["all"]["metrics"]["debate_calibration"]["observed_rate"],0.5)
            us_saved = self.store.performance_commentary("us")
            for _ in range(2):
                self.worker.mature([])
                self.assertFalse(publish_pending(self.store,self.model))
                self.assertEqual(api.get("/api/performance-commentary").json()["commentary"]["scored_count"],2)
            self.model.assert_called_once()

            pending = [self.store.detail(self.outcome(ticker, status=None)) for ticker in ("KR2", "KR3", "NEW-X")]
            new_ids = {case["id"] for case in pending[:2]}
            scored = {
                "status": "scored", "entry_open": 100, "exit_close": 102,
                "source": "fixture", "observed_at": "2026-01-10T00:00:00Z",
                "evidence": {
                    "sessions": SESSIONS,
                    "bars": [
                        {"date": day, "open": 100, "high": 103, "low": 99, "close": 102, "volume": 100, "split": 0}
                        for day in SESSIONS
                    ],
                },
            }
            self.worker.engine.outcome.side_effect = [scored, scored, {"status": "excluded", "reason": "split"}]
            self.assertEqual(self.worker.mature(pending), 3)
            self.assertTrue(self.worker.commentary_ready.is_set())
            self.assertEqual(self.store.queue_scored_commentary(), 0)
            self.assertTrue(publish_pending(self.store,self.model))
            self.assertEqual(self.model.call_count,2)
            second = self.model.call_args.args[0]["scopes"]
            self.assertEqual(set(second),{"all","kr"})
            for scope in second.values():
                self.assertEqual({r["case_id"] for r in scope["new_outcomes"]},new_ids)
            self.assertEqual(second["kr"]["previous"]["scored_count"],1)
            self.assertEqual(self.store.performance_commentary("us"),us_saved)
            self.assertEqual(self.store.performance_commentary("kr")["scored_count"],3)
            self.assertEqual(api.get("/api/performance-commentary?market=all").json()["commentary"]["scored_count"],4)
            with self.store._connect() as conn:
                self.assertEqual(conn.execute("SELECT count(*) n FROM lab_performance_commentary").fetchone()["n"],5)

    def test_atomic_bounded_retry_and_new_scores_recover_exhausted_work(self):
        self.outcome("ONE")
        self.store.queue_scored_commentary()
        publish_pending(self.store,self.model)
        last_good = self.store.performance_commentary("all")
        self.outcome("TWO","us")
        self.store.queue_scored_commentary()
        broken = Mock(return_value={"all":dict.fromkeys(SECTIONS,"정상"),"us":{}})
        for _ in range(3):
            self.due()
            with self.assertRaises(ValueError):
                publish_pending(self.store,broken)
            self.assertFalse(publish_pending(self.store,self.model))
            self.assertEqual(self.store.performance_commentary("all"),last_good)
            self.assertIsNone(self.store.performance_commentary("us"))
        self.due()
        self.assertFalse(publish_pending(self.store,self.model))
        self.outcome("THREE")
        self.store.queue_scored_commentary()
        with self.assertRaises(TimeoutError):
            publish_pending(self.store,Mock(side_effect=TimeoutError))
        self.due()
        self.assertTrue(publish_pending(self.store,self.model))
        self.assertEqual(self.store.performance_commentary("all")["scored_count"],3)
        scopes = self.model.call_args.args[0]["scopes"]
        self.assertEqual([r["ticker"] for r in scopes["all"]["new_outcomes"]],["TWO","THREE"])
        self.assertFalse(publish_pending(self.store,self.model))

    def test_inflight_generation_deduplicates_and_pins_evidence(self):
        self.outcome("ONE")
        self.store.queue_scored_commentary()
        entered, release = Event(), Event()
        published = []

        def slow(payload):
            entered.set()
            if not release.wait(15):
                raise AssertionError("test inference timed out")
            return generated(payload)

        thread = Thread(target=lambda:published.append(publish_pending(self.store,slow)))
        thread.start()
        try:
            self.assertTrue(entered.wait(15))
            self.outcome("TWO","us")
            self.assertEqual(self.store.queue_scored_commentary(),1)
            self.assertEqual(self.store.queue_scored_commentary(),0)
            self.assertFalse(publish_pending(self.store,self.model))
            self.model.assert_not_called()
        finally:
            release.set()
            thread.join(15)
        self.assertEqual(published,[True])
        self.assertEqual(self.store.performance_commentary("all")["metrics"]["debate_calibration"]["n"],1)
        self.assertIsNone(self.store.performance_commentary("us"))
        self.assertTrue(publish_pending(self.store,self.model))
        self.assertEqual(set(self.model.call_args.args[0]["scopes"]),{"all","us"})


class CommentaryMetricsTests(unittest.TestCase):
    def test_ambiguous_series_have_no_chart(self):
        bin_ = {"method":"debate","experiment_version":"v1","model":"model","version":"p",
                "n":1,"mean_probability":1,"observed_rate":1}
        pair = {"control":"single","treated":"debate"}
        self.assertEqual(chart_metrics({"calibration":[bin_,dict(bin_,model="other")],"comparisons":[pair,pair]}),
                         {"debate_calibration":None,"single_vs_debate":None})
