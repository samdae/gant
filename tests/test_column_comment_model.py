import hashlib
import importlib
import json
from pathlib import Path

import pytest


@pytest.fixture
def adapter(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    return importlib.import_module("column_comment_model")


def test_live_transient_text_requires_canonical_source_and_same_checksum(adapter, monkeypatch):
    collector = importlib.import_module("collect-column-insight")
    text = "공개 원문의 당시 문단이다."
    url = "https://blog.naver.com/ranto28/123"
    record = {"post_id": "123", "url": url, "content_status": "no_cc_notice", "preview": "저장된 발췌",
              "source_text_sha256": hashlib.sha256(text.encode()).hexdigest()}
    page = (f'<meta property="og:url" content="{url}"><div id="post-view123"><div class="se-main-container">'
            f'<div class="se-text"><p class="se-text-paragraph">{text}</p></div></div></div>')
    monkeypatch.setattr(collector, "get", lambda *a, **kw: page)
    assert adapter.read_evidence(record) == ("full_text", text)
    assert "text" not in record
    monkeypatch.setattr(collector, "get", lambda *a, **kw: page.replace(text, "새 판본"))
    assert adapter.read_evidence(record) == ("excerpt", "저장된 발췌")
    monkeypatch.setattr(collector, "get", lambda *a, **kw: page.replace(url, url + "0"))
    assert adapter.read_evidence(record) == ("excerpt", "저장된 발췌")


def test_separate_notes_map_to_real_article_and_input_scope(adapter, monkeypatch):
    records = [
        {"post_id": "101", "title": "추모", "text": "기억하는 사람들", "published_at": "2026-01-01", "prior_columns": []},
        {"post_id": "102", "title": "경제", "summary_ko": "공급과 운임", "published_at": "2026-02-01",
         "prior_columns": [{"post_id": "90", "excerpt": "당시의 운임"}]},
    ]
    def answer(prompt):
        items = json.loads(prompt.split("\n\n", 1)[1])
        assert items[1]["함께읽은과거글"][0]["post_id"] == "90"
        assert items[0]["함께읽은과거글"] == []
        return [{"post_id": pid, "summary": "글 요약", "takeaway": "읽은 점", "watch": "확인할 점"} for pid in ("102", "101")]
    monkeypatch.setattr(adapter, "codex_result", answer)
    results = adapter.generate_comments(records)
    assert [(r["post_id"], r["basis"], r["consulted_post_ids"]) for r in results] == [
        ("102", "summary", ["90"]), ("101", "full_text", [])]
    monkeypatch.setattr(adapter, "codex_result", lambda _: [results[1], results[1]])
    with pytest.raises(ValueError, match="IDs differ"):
        adapter.generate_comments(records)
