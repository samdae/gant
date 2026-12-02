import importlib.util
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import os
from pathlib import Path
import sys
from types import SimpleNamespace

import pytest


path = Path(__file__).resolve().parents[1] / "scripts" / "collect-column-insight.py"
spec = importlib.util.spec_from_file_location("column_collector", path)
collector = importlib.util.module_from_spec(spec)
spec.loader.exec_module(collector)


def row(pid, title="공개 칼럼"):
    return {"post_id": pid, "title": title, "category_id": "19"}


def article(pid, licensed=True):
    license_url = "http://creativecommons.org/licenses/by-nc-nd/2.0/kr/"
    badge = f'<div class="wrap_ico_ccl"><a href="{license_url}">CC</a></div>'
    return f'''<html><head><meta property="og:url" content="https://blog.naver.com/ranto28/{pid}"></head>
    <body><span class="date pcol2">2030. 1. 1.</span><table class="post-body"><tr><td>
    <div id="post-view{pid}"><span class="nick">메르</span><div class="blog2_series"><a>경제</a></div>
    <span class="se_publishDate">14시간 전</span><div class="se-main-container">
    <div class="se-text"><p class="se-text-paragraph">과거의 시장 가격 변동을 관찰하고 당시의 생산 지표와 함께 비교한다.</p></div>
    <div class="se-oglink">다른 사이트의 미리보기</div>
    <a href="https://m.blog.naver.com/ranto28/987">이전 글</a>
    <a href="https://blog.naver.com/other/777">다른 블로그</a></div></div>
    {badge if licensed else ""}</td></tr></table><table>{badge}</table>
    <script>var postWriteDate = "1796167238116";</script></body></html>'''


def test_article_uses_own_license_timestamp_and_links(monkeypatch):
    monkeypatch.setattr(collector, "get", lambda *a, **k: article("123"))
    rec = collector.collect_post(row("123"), {}, {})
    assert rec["published_at"] == "2026-12-02T08:20:38+09:00"
    assert rec["linked_post_ids"] == ["987"]
    assert rec["author"] == "메르"
    assert "다른 사이트" not in rec["text"]
    monkeypatch.setattr(collector, "get", lambda *a, **k: article("123", licensed=False))
    updated = collector.collect_post(row("123"), rec, {})
    assert updated["license_url"] is None and updated["content_status"] == "no_cc_notice"
    assert "text" not in updated and updated["preview"]
    with pytest.raises(ValueError, match="expected public post"):
        collector.collect_post(row("999"), {}, {})


def test_incremental_resume_and_withdrawn_posts(monkeypatch, tmp_path):
    rows = [row("101"), row("102")]
    monkeypatch.setattr(collector, "enumerate_public", lambda _: list(rows))
    calls = []

    def fetch(_, logNo):
        calls.append(logNo)
        return article(logNo)

    monkeypatch.setattr(collector, "get", fetch)
    collector.run(tmp_path)
    archive = tmp_path / "archive"
    assert {r["post_id"] for r in collector.read(archive / "index.json")["posts"]} == {"101", "102"}
    calls.clear()
    collector.run(tmp_path)
    assert not calls
    rows[:] = [row("103"), row("101", "변경된 제목")]
    monkeypatch.setattr(collector, "get", lambda _, logNo: article("000" if logNo == "103" else logNo))
    with pytest.raises(RuntimeError, match="Incomplete collection"):
        collector.run(tmp_path)
    assert [r["post_id"] for r in collector.read(archive / "index.json")["posts"]] == ["101", "102"]
    monkeypatch.setattr(collector, "get", fetch)
    collector.run(tmp_path)
    assert calls == ["103"]
    assert [r["post_id"] for r in collector.read(archive / "index.json")["posts"]] == ["103", "101"]
    assert (archive / "posts/102.json").exists()


def test_index_rejects_duplicates_even_when_total_count_matches(monkeypatch):
    first = [row(str(i)) for i in range(30)]
    monkeypatch.setattr(collector, "page", lambda n: (31, first if n == 1 else [first[-1]]))
    with ThreadPoolExecutor(max_workers=2) as pool, pytest.raises(RuntimeError, match="index changed"):
        collector.enumerate_public(pool)


def test_local_note_only_applies_to_reviewed_source_version(monkeypatch, tmp_path):
    monkeypatch.setattr(collector, "enumerate_public", lambda _: [row("101")])
    monkeypatch.setattr(collector, "get", lambda *a, **k: article("101"))
    collector.run(tmp_path)
    path = tmp_path / "archive/posts/101.json"
    checksum = collector.read(path)["source_text_sha256"]
    collector.write(tmp_path / "editorial-notes.json", {"101": {"source_text_sha256": checksum, "summary_ko": "편집 요약"}})
    collector.run(tmp_path)
    previous = collector.read(path)
    assert previous["summary_ko"] == "편집 요약"
    monkeypatch.setattr(collector, "get", lambda *a, **k: article("101").replace("생산 지표", "수요 지표"))
    new = collector.collect_post(row("101"), previous, {"source_text_sha256": checksum, "summary_ko": "편집 요약"})
    assert "summary_ko" not in new


def test_server_requested_pause_survives_process_restart(monkeypatch, tmp_path):
    archive = tmp_path / "archive"
    until = (collector.datetime.now(collector.KST) + timedelta(hours=1)).isoformat()
    collector.write(archive / "status.json", {"phase": "failed", "retry_not_before": until})
    monkeypatch.setattr(collector, "page", lambda _: pytest.fail("must not request a page during backoff"))
    with pytest.raises(collector.UpstreamLimit):
        collector.run(tmp_path)
    assert collector.read(archive / "status.json")["retry_not_before"] == until


@pytest.mark.skipif(os.name != "nt", reason="Windows scheduled task entry point")
def test_daily_entry_reconciles_comments_and_relations_even_without_new_articles(monkeypatch, tmp_path):
    stages = []
    monkeypatch.setattr(sys, "argv", ["collect-column-insight.py", "--root", str(tmp_path)])
    monkeypatch.setattr(collector, "run", lambda root: stages.append(("collect", root)))
    monkeypatch.setitem(sys.modules, "column_comments", SimpleNamespace(
        sync_comments=lambda archive, **settings: stages.append(("comments", archive, settings))))
    monkeypatch.setitem(sys.modules, "column_relations", SimpleNamespace(
        daily_relations=lambda archive: stages.append(("relations", archive))))
    assert collector.main() == 0
    assert stages[0] == ("collect", tmp_path)
    assert sorted(stages[1:]) == [("comments", tmp_path / "archive", {"batch_size": 1, "workers": 2}),
                                  ("relations", tmp_path / "archive")]
