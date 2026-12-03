from contextlib import nullcontext
import hashlib
import importlib
import json
from pathlib import Path

import pytest


@pytest.fixture
def engine(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    return importlib.import_module("column_relations")


SOURCE = "일본은행의 국채 매입 축소에 따른 금리 상승이 엔화 가치에 영향을 미친다."
PAST = "이 시기에는 임금 상승이 미약해 일본은행이 국채 매입을 유지했다."
QUESTION = "임금 상승이 미약했던 과거 일본은행의 국채 매입은 어땠나?"
INSIGHT = "국채 매입 축소를 가늠하려면 당시 임금이 얼마나 올랐는지 함께 봐야 한다."


def store_archive(archive, entries):
    rows = []
    (archive / "posts").mkdir(exist_ok=True)
    for pid, day, body in entries:
        version = hashlib.sha256(body.encode()).hexdigest()
        row = {"post_id": pid, "content_sha256": version, "title": pid, "published_at": day}
        doc = dict(row, text=body, content_status="licensed_text")
        (archive / "posts" / (pid + ".json")).write_text(json.dumps(doc), encoding="utf-8")
        rows.append(row)
    (archive / "index.json").write_text(json.dumps({"total": len(rows), "posts": rows}), encoding="utf-8")
    return rows


class MemoryStore:
    def __init__(self):
        self.profiles, self.decisions, self.completed = {}, {}, {}

    def lock(self):
        return nullcontext()

    def get_profile(self, *key):
        return self.profiles.get(key)

    def save_profile(self, pid, version, profile):
        self.profiles[pid, version] = profile

    def get_decision(self, *key):
        return self.decisions.get(key)

    def save_decision(self, a, av, b, bv, decision):
        self.decisions[a, av, b, bv] = decision

    def mark_complete(self, pid, version, targets):
        self.completed[pid, version] = targets

    def completed_versions(self, versions):
        return {pid for (pid, v), deps in self.completed.items() if versions.get(pid) == v and
                all(versions.get(other) == edition for other, edition in deps.items())}

    def publish(self, archive, versions):
        pass


def answer_profile(doc):
    return {"post_id": doc["post_id"], "evidence": doc["body"], "claim": "일본은행이 임금과 국채 정책을 비교한다.",
            "tags": [{"label": label, "evidence": doc["body"]} for label in ("BOJ", "일본은행", "경제")] +
                    [{"label": "엔화 위기", "evidence": "원문에 없는 해석에 의한 조작된 근거"}],
            "questions": [{"question": QUESTION, "keywords": "일본은행 국채 임금"}]}


class Index:
    def __init__(self, a, rows):
        self.rows = rows

    def find(self, pid, questions, limit):
        assert limit == 5
        return [{"post_id": x, "question": QUESTION, "passage": PAST} for x in ("102", "103", "104")]


def test_real_pair_provenance_and_rejection_resume(engine, tmp_path):
    rows = store_archive(tmp_path, [("101", "2026-01-03", SOURCE), ("102", "2026-01-02", PAST),
                                    ("103", "2026-01-01", PAST), ("104", "2026-01-04", PAST)])
    store = MemoryStore()
    calls = {"extract": 0, "verify": 0}

    def extract(docs):
        calls["extract"] += 1
        return [answer_profile(d) for d in docs]

    def verify(pairs):
        calls["verify"] += 1
        return [{"source_id": p["source_id"], "target_id": p["target_id"], "kind": "조건 비교", "accepted": True,
                 "insight": INSIGHT,
                 "reason": "이전에는 임금 상승이 미약해서 국채 매입을 유지했다는 조건을 비교할 수 있다.",
                 "source_evidence": SOURCE, "target_evidence": PAST if p["target_id"] == "102" else "근거가 문서에 없는 주장이다."}
                for p in pairs]

    args = dict(ids=["101"], workers=1, extract=extract, verify=verify, retriever_factory=Index)
    engine.sync_relations(tmp_path, store, **args)
    version = rows[0]["content_sha256"]
    assert [t["key"] for t in store.profiles["101", version]["tags"]] == ["일본은행"]
    assert {key[2]: value["accepted"] for key, value in store.decisions.items()} == {"102": True, "103": False}
    assert [decision.get("insight") for decision in store.decisions.values()] == [INSIGHT, None]
    engine.sync_relations(tmp_path, store, **args)
    assert calls == {"extract": 1, "verify": 1}
    store_archive(tmp_path, [("101", "2026-01-03", SOURCE), ("102", "2026-01-02", PAST + " 원문 정정."),
                             ("103", "2026-01-01", PAST), ("104", "2026-01-04", PAST)])
    engine.sync_relations(tmp_path, store, **args)
    assert calls == {"extract": 1, "verify": 2}
    assert len(store.decisions) == 3


def test_missing_article_and_bad_model_do_not_starve_siblings(engine, tmp_path):
    store_archive(tmp_path, [("101", "2026-01-03", SOURCE), ("102", "2026-01-02", PAST)])
    store = MemoryStore()
    def malformed(docs):
        return [dict(answer_profile(doc), questions=[]) for doc in docs if doc["post_id"] != "101"]

    with pytest.raises(RuntimeError, match="incomplete"):
        engine.sync_relations(tmp_path, store, extract=malformed, retriever_factory=Index)
    report = json.loads((tmp_path / "relations-status.json").read_text())
    assert list(report["errors"]) == ["101"]
    assert report["ready"] == 1


def test_candidate_can_answer_a_different_question_from_the_one_that_retrieved_it(engine):
    pair = {"source_passage": SOURCE, "target_passage": PAST, "questions": [
        "원화 외환 거래량은 얼마나 증가했나?", QUESTION]}
    answer = {"accepted": True, "kind": "조건 비교", "question_index": 1, "source_evidence": SOURCE,
              "target_evidence": PAST, "reason": "과거 임금 상승이 미약할 때 국채 매입을 유지한 조건을 설명한다."}
    assert engine.checked_review(answer, pair)["question"] == QUESTION
    assert "insight" not in engine.checked_review(answer, pair)
    assert not engine.checked_review(dict(answer, question_index=2), pair)["accepted"]
    assert engine.tag_key("일본은행(BOJ)") == engine.tag_key("BOJ")


@pytest.mark.parametrize("lead", [None, "짧다", "가" * 121, QUESTION, "결론은 지표마다 달라진다. https://example.org",
                                  "강조된 **조건**부터 확인해야 한다.", "과거에는 임금 반등이 늦어졌다."])
def test_malformed_or_duplicate_lead_preserves_the_verified_analysis(engine, lead):
    pair = {"source_passage": SOURCE, "target_passage": PAST, "questions": [QUESTION]}
    reason = "과거에는 임금 반등이 늦어졌다. 일본은행은 국채 매입을 유지했다."
    decision = engine.checked_review({"accepted": True, "kind": "조건 비교", "reason": reason,
                                      "insight": lead, "source_evidence": SOURCE, "target_evidence": PAST}, pair)
    assert decision["accepted"] and decision["reason"] == reason
    assert "insight" not in decision


def test_partial_source_and_tags_do_not_establish_a_pair(engine, tmp_path):
    rows = store_archive(tmp_path, [("101", "2026-01-01", SOURCE)])
    path = tmp_path / "posts/101.json"
    doc = json.loads(path.read_text())
    doc.update(content_status="no_cc_notice", preview="짧은 단신", text="이 내용은 사용 및 출력 금지")
    path.write_text(json.dumps(doc))
    assert engine.source_document(tmp_path, rows[0])["body"] == "짧은 단신"
    store = MemoryStore()
    engine.sync_relations(tmp_path, store, extract=lambda _: pytest.fail("Title only"),
                          verify=lambda _: pytest.fail("No question"), retriever_factory=Index)
    assert not store.decisions and not list(store.profiles.values())[0]["tags"]


def test_example_numbers_must_match_the_units_in_the_two_verified_passages(engine):
    reasons = "과거 사례에서 대주주별로 제한이 풀리는 시점이 달랐다."
    evidence = ("대주주에게는 366일 제한이 적용된다.", "해제 예정 물량은 1,000만 주였다.")
    for lead in ["대주주의 366일 매도 제한은 해제 대상자를 가르는 조건이다.",
                 "1000만 주의 해제 예고는 실제 매도 시점을 확정하지 않는다."]:
        assert engine.reading_insight(lead, reasons, evidence=evidence) == lead
    for lead in ["대주주의 366개월 매도 제한은 해제 대상자를 가르는 조건이다.",
                 "2026년부터 대주주의 매도 기회가 사라진다.",
                 "1000만 원의 해제 예고는 실제 매도 시점을 확정하지 않는다."]:
        assert not engine.reading_insight(lead, reasons, evidence=evidence)


def test_collector_attempts_both_enrichments_if_one_fails(engine, tmp_path):
    collector = importlib.import_module("collect-column-insight")
    called = []
    def fails(archive, **opts):
        called.append("comments")
        raise RuntimeError("model temporarily offline")
    with pytest.raises(RuntimeError, match="temporarily offline"):
        collector.enrich(tmp_path, comments=fails, relations=lambda archive: called.append("relations"))
    assert sorted(called) == ["comments", "relations"]
