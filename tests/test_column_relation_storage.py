"""Storage and retrieval regression checks for version-scoped, two-path column relationships."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from urllib.error import HTTPError
from uuid import uuid4

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import column_relation_retrieval as retrieval
from column_relation_retrieval import CandidateIndex
from column_relation_store import StoreBusy, open_store


@pytest.mark.parametrize(("statuses", "expected_delays"), [
    ([503, 200], [5]),
    ([503] * 5, [5, 10, 15, 30]),
    ([400], []),
])
def test_versioned_search_retries_only_transient_unavailability(monkeypatch, statuses, expected_delays):
    from threading import BoundedSemaphore
    row = {"post_id": "7", "content_sha256": "c" * 64}
    attempts, delays = [], []
    slot = BoundedSemaphore(1)

    def respond(request, timeout):
        status = statuses[len(attempts)]
        attempts.append(json.loads(request.data))
        if status != 200:
            raise HTTPError(request.full_url, status, "search failed", {}, BytesIO())
        return BytesIO(json.dumps({"model": "intfloat/multilingual-e5-base", "hits": [],
                                   "before_post_id": "7", "before_version": row["content_sha256"]}).encode())

    def wait(seconds):
        assert slot.acquire(blocking=False)
        slot.release()
        delays.append(seconds)

    monkeypatch.setattr(retrieval, "QUERY_SLOTS", slot)
    monkeypatch.setattr(retrieval, "urlopen", respond)
    monkeypatch.setattr(retrieval, "sleep", wait)
    if statuses[-1] == 200:
        assert retrieval.semantic("수요 전망", row) == []
    else:
        with pytest.raises(HTTPError) as error:
            retrieval.semantic("수요 전망", row)
        assert error.value.code == statuses[-1]
    assert delays == expected_delays
    assert attempts == [{"query": "수요 전망", "limit": 24, "before_post_id": "7",
                         "before_version": row["content_sha256"]}] * len(statuses)


def post(archive, pid, day, text):
    (archive / "posts").mkdir(exist_ok=True)
    version = hashlib.sha256(text.encode()).hexdigest()
    fields = {"post_id": str(pid), "title": str(pid), "published_at": f"2026-01-{day:02d}T10:00:00+09:00",
              "content_sha256": version, "content_status": "licensed_text"}
    (archive / "posts" / f"{pid}.json").write_text(json.dumps({
        **fields, "text": text, "license_url": "https://creativecommons.org/licenses/by/4.0/"}), encoding="utf8")
    return fields


def test_questions_retrieve_separately_and_drop_self_future_and_stale(tmp_path):
    rows = [post(tmp_path, i, day, text) for i, (day, text) in enumerate([
        (1, "비용과 판매 단가 사이의 차이를 기록했다."), (2, "수주잔고 매출인식 리드타임"),
        (3, "비용과 판매 단가 사이의 차이를 기록했다."), (3, "리드타임 격차"),
        (4, "수주잔고 매출인식 리드타임"), (2, "무관한 사례 하나")], 1)]
    questions = [{"question": "적자를 불렀던 조건은 무엇인가", "keywords": "원가 압박"},
                 {"question": "수주잔고 매출인식 리드타임", "keywords": "수주잔고 매출인식"}]
    def semantic(question, _):
        return [{"post_id": str(n), "source_version": rows[n - 1]["content_sha256"] if n != 6 else "f" * 64}
                for n in [3, 4, 5, 6, 1]] if question == questions[0]["question"] else []
    lookup = CandidateIndex(tmp_path, rows, semantic_search=semantic)
    assert [r["post_id"] for r in lookup.find("3", questions)] == ["1", "2"]
    assert [r["question"] for r in lookup.find("3", questions)] == [q["question"] for q in questions]
    assert lookup.find("1", questions) == []
    with ThreadPoolExecutor(2) as pool:
        assert list(pool.map(lambda _: len(lookup.find("3", questions, 1)), range(2))) == [1, 1]


def test_lexical_index_only_reads_revisions_and_semantic_failure_is_retryable(tmp_path, monkeypatch):
    older = post(tmp_path, 1, 1, "금리 하락")
    newer = post(tmp_path, 2, 2, "환율 상승")
    reads = []
    original = CandidateIndex.document
    def track(self, pid):
        reads.append(pid)
        return original(self, pid)
    monkeypatch.setattr(CandidateIndex, "document", track)
    def offline(*_):
        raise RuntimeError("offline")
    CandidateIndex(tmp_path, [older, newer], semantic_search=offline)
    assert reads == ["1", "2"]
    reads.clear()
    revised = post(tmp_path, 1, 1, "금리 반등")
    lookup = CandidateIndex(tmp_path, [revised, newer], semantic_search=offline)
    assert reads == ["1"]
    with pytest.raises(RuntimeError, match="offline"):
        lookup.find("2", [{"question": "과거 금리 반등의 효과", "keywords": "금리"}])


@pytest.mark.skipif(not os.getenv("GANT_COLUMN_TEST_DSN"), reason="isolated PostgreSQL test DSN required")
def test_postgres_decisions_survive_restart_and_export_omits_quotes_and_stale_pairs(tmp_path):
    import psycopg
    from psycopg import sql
    dsn = os.environ["GANT_COLUMN_TEST_DSN"]
    schema = "test_column_relations_" + uuid4().hex
    p = {"tags": [{"key": "margin", "label": "원가", "evidence": "PRIVATE"}]}
    versions = {"1": "a" * 64, "2": "b" * 64, "3": "c" * 64, "4": "d" * 64}
    insight = "계약 시점이 다르면 같은 원가 상승도 마진에 다르게 반영된다."
    try:
        with open_store(dsn, schema=schema) as writer, open_store(dsn, schema=schema) as contender:
            with writer.lock():
                with pytest.raises(StoreBusy), contender.lock():
                    pass
                writer.save_profile("1", versions["1"], p)
                for pid, accepted in [("2", True), ("3", False), ("4", True)]:
                    review = dict(accepted=accepted, reason="조건이 다름", kind="조건 비교", question="조건은?",
                                  target_evidence="PRIVATE")
                    if pid != "4":
                        review["insight"] = insight
                    writer.save_decision("1", versions["1"], pid, versions[pid], review)
                writer.mark_complete("1", versions["1"], {pid: versions[pid] for pid in ["2", "3", "4"]})
        with open_store(dsn, schema=schema) as reopened:
            assert reopened.get_decision("1", versions["1"], "3", versions["3"])["accepted"] is False
            assert reopened.get_profile("1", versions["1"])["policy_version"]
            assert reopened.completed_versions(versions) == {"1"}
            public = reopened.publish(tmp_path, versions)
            assert [(r["target_id"], r.get("insight")) for r in public["edges"]] == [("2", insight), ("4", None)]
            assert "insight" not in public["edges"][1]
            assert "PRIVATE" not in (tmp_path / "relations-public.json").read_text(encoding="utf8")
            with open_store(dsn, schema=schema, review_policy="new-comparison-policy") as upgraded:
                assert upgraded.get_profile("1", versions["1"]) == reopened.get_profile("1", versions["1"])
                assert upgraded.get_decision("1", versions["1"], "2", versions["2"]) is None
                assert upgraded.completed_versions(versions) == set()
                assert upgraded.publish(tmp_path, versions)["edges"] == []
                upgraded.save_decision("1", versions["1"], "2", versions["2"], {"accepted": False})
                upgraded.mark_complete("1", versions["1"], {"2": versions["2"]})
            assert reopened.get_decision("1", versions["1"], "2", versions["2"])["accepted"] is True
            with open_store(dsn, schema=schema, profile_policy="different-questions") as new_questions:
                assert new_questions.get_profile("1", versions["1"]) is None
                assert new_questions.get_decision("1", versions["1"], "2", versions["2"]) is None
                assert new_questions.completed_versions(versions) == set()
                empty = new_questions.publish(tmp_path, versions)
                assert empty["articles"] == {} and empty["edges"] == []
                new_questions.save_profile("1", versions["1"], {"tags": [], "questions": ["새 질문"]})
                new_questions.save_decision("1", versions["1"], "2", versions["2"], {"accepted": False})
                new_questions.mark_complete("1", versions["1"], {"2": versions["2"]})
                fresh = new_questions.publish(tmp_path, versions)
                assert fresh["articles"]["1"]["tags"] == [] and fresh["edges"] == []
                assert fresh["profile_policy"] == "different-questions"
            prior = reopened.publish(tmp_path, versions)
            assert prior["articles"]["1"]["tags"] == [{"key": "margin", "label": "원가"}]
            assert [r["target_id"] for r in prior["edges"]] == ["2", "4"]
            versions["2"] = "f" * 64
            assert reopened.completed_versions(versions) == set()
            assert [r["target_id"] for r in reopened.publish(tmp_path, versions)["edges"]] == ["4"]
            reopened.mark_complete("1", versions["1"], {})
            assert reopened.completed_versions(versions) == {"1"}
    finally:
        with psycopg.connect(dsn, autocommit=True) as db:
            db.execute(sql.SQL("DROP SCHEMA IF EXISTS {} CASCADE").format(sql.Identifier(schema)))
