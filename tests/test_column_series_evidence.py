import hashlib
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from column_series_evidence import explicit_predecessor, load, save, sync_series_evidence


def test_explicit_update_needs_one_identified_earlier_column_and_authors_own_prose():
    older = {"post_id": "101", "title": "이스라엘 총선 출구조사 결과가 나왔다. 네타냐후의 운명은?"}
    card = "이스라엘 총선 출구조사 결과가 나왔다. 네타냐.. : 네이버블로그"
    assert explicit_predecessor(card + "\n\n개표 상황을 업데이트 해 봅니다.", [older]) == "101"
    assert explicit_predecessor(older["title"] + "\n\n위 글에 이어지는 내용입니다.", [older]) == "101"
    assert explicit_predecessor(card + "\n\n오늘은 다른 사안을 정리합니다.", [older]) is None
    assert explicit_predecessor("개표 상황을 업데이트 해 봅니다.", [older]) is None
    assert explicit_predecessor(card + "\n1. 지표 변화를 업데이트 해 봅니다.", [older]) is None
    assert explicit_predecessor(card + "\n다른 저자의 글 : 네이버 블로그\n위 글에 이어지는 내용입니다.", [older]) is None
    similar = {**older, "post_id": "102", "title": older["title"] + " A/S"}
    assert explicit_predecessor(card + "\n위 글에 이어지는 내용입니다.", [older, similar]) is None


def test_evidence_is_incremental_versioned_and_disappears_when_missing_or_withdrawn(tmp_path):
    def row(pid, title, day, links=()):
        return {"post_id": pid, "title": title, "published_at": f"2025-01-{day:02d}T00:00:00+09:00",
                "content_status": "licensed_text", "content_sha256": hashlib.sha256(title.encode()).hexdigest(),
                "linked_post_ids": list(links)}

    def publish(*rows):
        save(tmp_path / "index.json", {"blog_id": "ranto28", "posts": rows, "total": len(rows)})

    first = row("101", "미국 생두 수입량과 가격 추이", 1)
    next_post = row("102", "금요일에 발표된 원가 전망", 3, ["101", "104", "999"])
    future = row("104", "커피산업의 운송비와 수입량", 4)
    save(tmp_path / "posts" / "102.json", {**next_post, "text": first["title"] + " : 네이버블로그\n위 글에 이어지는 내용입니다."})
    publish(first, next_post, future)
    stored = tmp_path / "series-evidence.json"
    assert sync_series_evidence(tmp_path) == {"scanned": 1, "linked": 1}
    assert load(stored)["checks"]["102"]["target_version"] == first["content_sha256"]
    assert "미국 생두" not in stored.read_text(encoding="utf8")
    stamp = stored.stat().st_mtime_ns
    assert sync_series_evidence(tmp_path) == {"scanned": 0, "linked": 1}
    assert stored.stat().st_mtime_ns == stamp
    updated = row("101", "커피 원두의 생산 구조 변화", 1)
    publish(updated, next_post, future)
    assert sync_series_evidence(tmp_path) == {"scanned": 1, "linked": 0}
    assert sync_series_evidence(tmp_path) == {"scanned": 0, "linked": 0}
    publish(first, future)
    assert sync_series_evidence(tmp_path) == {"scanned": 0, "linked": 0}
    assert load(stored)["checks"] == {}
