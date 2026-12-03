"""Selective upgrades keep the stored verified decisions and article versions intact."""
from contextlib import nullcontext
import importlib
import json
from pathlib import Path
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from column_relation_insights import enrich


class ReaderStore:
    profile_policy = "profile"
    review_policy = "review"

    def __init__(self):
        self.decisions = {}
        self.publications = []

    def get_decision(self, *key):
        return self.decisions.get(key)

    def lock(self):
        return nullcontext()

    def publish(self, _, versions):
        self.publications.append(versions)


def archive_fixture(root):
    store = ReaderStore()
    ids = ("1", "2", "3", "4")
    rows, edges = [], []
    (root / "posts").mkdir()
    for pid in ids:
        row = {"post_id": pid, "title": "석유 수출 조건", "published_at": f"2026-01-0{pid}T10:00:00+09:00",
               "content_sha256": pid * 64, "content_status": "licensed_text"}
        (root / "posts" / f"{pid}.json").write_text(json.dumps({**row, "text": "항만 시설의 처리 능력이 부족했다."}))
        rows.append(row)
    (root / "index.json").write_text(json.dumps({"posts": rows, "total": len(rows)}))
    for src, dst in [("3", "1"), ("4", "2"), ("2", "1")]:
        meta = {"kind": "조건 비교", "reason": "유전과 항구를 잇는 시설이 갖춰져야 물량을 수출할 수 있다.",
                "question": "수출 물량 확보에는 무엇이 필요한가?"}
        sv, dv = src * 64, dst * 64
        edges.append(dict(source_id=src, source_version=sv, target_id=dst, target_version=dv, **meta))
        store.decisions[src, sv, dst, dv] = {**meta, "accepted": True,
            "source_evidence": "항만 시설의 처리 능력", "target_evidence": "항만 시설의 처리 능력"}
    graph = {"profile_policy": store.profile_policy, "review_policy": store.review_policy, "edges": edges}
    (root / "relations-public.json").write_text(json.dumps(graph))
    return store


def response(pairs, note="항구의 처리 능력이 늘어야 추가 생산분이 수출로 이어진다."):
    return [{"source_id": p["source_id"], "target_id": p["target_id"], "insight": note} for p in pairs]


def persist(store, key, original, note):
    assert "insight" not in original
    store.decisions[key] = {**original, "insight": note}
    return 1


def test_either_direction_priority_limit_resume_and_bilateral_evidence(tmp_path):
    db = archive_fixture(tmp_path)
    submitted = []

    def generate(pairs):
        submitted.extend((p["source_id"], p["target_id"]) for p in pairs)
        assert all("처리 능력" in p[side]["passage"] for p in pairs for side in ("source", "target"))
        return response(pairs)

    for wanted in (["2"], ["1"], ["2"]):
        assert enrich(tmp_path, db, post_ids=wanted, limit=1, generate=generate, persist=persist)["written"] == 1
    assert submitted == [("4", "2"), ("3", "1"), ("2", "1")]
    published = len(db.publications)
    assert enrich(tmp_path, db, generate=generate, persist=persist)["examined"] == 0
    assert len(db.publications) == published
    assert len(submitted) == 3


def test_version_rechecked_after_inference_and_missing_evidence_excluded(tmp_path):
    db = archive_fixture(tmp_path)
    db.decisions["3", "3"*64, "1", "1"*64]["source_evidence"] = "어느 글에도 없는 구절입니다."
    def revise(pairs):
        assert [p["source_id"] for p in pairs] == ["4", "2"]
        index = tmp_path / "index.json"
        value = json.loads(index.read_text())
        value["posts"][1]["content_sha256"] = "a" * 64
        index.write_text(json.dumps(value))
        return response(pairs)

    result = enrich(tmp_path, db, generate=revise, persist=persist)
    assert result == {"examined": 2, "written": 0, "insufficient": 0}
    assert all("insight" not in row for row in db.decisions.values())


def test_unknown_ids_unsupported_numbers_and_abstention(tmp_path):
    db = archive_fixture(tmp_path)
    with pytest.raises(ValueError, match="Unknown column ID"):
        enrich(tmp_path, db, post_ids={"999"}, generate=lambda _: [])
    with pytest.raises(ValueError, match="IDs differ"):
        enrich(tmp_path, db, generate=lambda _: [], persist=persist)
    def mixed(pairs):
        return response(pairs[:1], "현재 항만은 원유를 연간 999톤만 처리할 수 있다.") + response(pairs[1:2], "") + response(pairs[2:])
    stats = enrich(tmp_path, db, generate=mixed, persist=persist)
    assert stats == {"examined": 3, "written": 1, "insufficient": 2}
    assert all(row["reason"] == "유전과 항구를 잇는 시설이 갖춰져야 물량을 수출할 수 있다." for row in db.decisions.values())
    assert enrich(tmp_path, db, generate=lambda _: [], persist=persist)["examined"] == 0


def test_daily_upgrade_is_bounded_and_does_not_abort_new_publication(tmp_path, monkeypatch):
    collector = importlib.import_module("collect-column-insight")
    stages = []
    def upgrade(archive, limit):
        stages.append(limit)
        raise RuntimeError("Private source details")
    common = dict(comments=lambda *a, **kw: None, insights=upgrade)
    collector.enrich(tmp_path, relations=lambda _: {"phase": "writer_active"}, **common)
    assert not stages
    collector.enrich(tmp_path, relations=lambda _: {"phase": "partial"}, **common)
    collector.enrich(tmp_path, relations=lambda _: {"phase": "complete"}, **common)
    assert stages == [24]
    status = json.loads((tmp_path / "relation-insights-status.json").read_text())
    assert status["phase"] == "failed" and status["error"] == "RuntimeError"
    assert "Private source details" not in str(status)
    monkeypatch.setattr(collector, "now", lambda: "2099-01-02T08:00:00+09:00")
    collector.daily_reading_notes(tmp_path, lambda *a, **kw: {"examined": 0, "written": 0, "insufficient": 0})
    assert json.loads((tmp_path / "relation-insights-status.json").read_text())["phase"] == "complete"
