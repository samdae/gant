import hashlib
import importlib.util
from pathlib import Path

import pytest


path = Path(__file__).resolve().parents[1] / "scripts/column_comments.py"
spec = importlib.util.spec_from_file_location("column_comments", path)
comments = importlib.util.module_from_spec(spec)
spec.loader.exec_module(comments)


def article(pid, content="처음 발행한 칼럼"):
    digest = hashlib.sha256((pid + content).encode()).hexdigest()
    return dict(post_id=pid, text=content, content_sha256=digest, source_text_sha256=digest)


def publish_index(archive, records):
    for rec in records:
        comments.save(archive / "posts" / (rec["post_id"] + ".json"), rec)
    comments.save(archive / "index.json", {"posts": records, "total": len(records)})


def test_agent_context_only_reads_prior_public_linked_editions(tmp_path):
    older = dict(article("100"), title="이전 칼럼", published_at="2026-02-01", linked_post_ids=[])
    today = dict(article("101"), title="오늘 칼럼", published_at="2026-03-01", linked_post_ids=["100", "102", "999"])
    later = dict(article("102"), title="이후 칼럼", published_at="2026-04-01", linked_post_ids=["101"])
    publish_index(tmp_path, [today, older, later])
    observed = {}

    def reader(records):
        observed.update({r["post_id"]: r["prior_columns"] for r in records})
        return model_answers(records)

    comments.sync_comments(tmp_path, generate=reader)
    assert observed["100"] == []
    assert [r["post_id"] for r in observed["101"]] == ["100"]
    assert observed["101"][0]["excerpt"] == older["text"]
    result = comments.load(tmp_path / "comments/101.json")
    assert result["consulted_versions"] == {"100": older["content_sha256"]}


def model_answers(records):
    return [dict(post_id=r["post_id"], model="test-model", basis="full_text", summary="원문 요약",
                 takeaway="해석 " + r["post_id"], watch="확인할 점 " + r["post_id"])
            for r in reversed(records)]


def test_each_new_column_gets_one_durable_comment_even_with_shuffled_outputs(tmp_path):
    publish_index(tmp_path, [article("100"), article("101")])
    st = comments.sync_comments(tmp_path, generate=model_answers)
    assert (st["planned"], st["ready"], st["remaining"]) == (2, 2, 0)
    for pid in ("100", "101"):
        rec = comments.load(tmp_path / "comments" / f"{pid}.json")
        assert rec["post_id"] == pid and rec["takeaway"] == "해석 " + pid
        assert rec["source_version"] == article(pid)["content_sha256"]
    st = comments.sync_comments(tmp_path, generate=lambda _: pytest.fail("already covered"))
    assert st["phase"] == "complete" and st["saved"] == 0


def test_previous_comment_retained_and_reused_when_source_reverts(tmp_path):
    first = article("100")
    second = article("100", "사료를 정정한 칼럼")
    publish_index(tmp_path, [first])
    comments.sync_comments(tmp_path, generate=model_answers)
    target = tmp_path / "comments/100.json"
    original = comments.load(target)
    publish_index(tmp_path, [second])
    comments.sync_comments(tmp_path, generate=model_answers)
    assert comments.load(comments.history_path(tmp_path, "100", first["content_sha256"])) == original
    publish_index(tmp_path, [first])
    comments.sync_comments(tmp_path, generate=lambda _: pytest.fail("retained revision"))
    assert comments.load(target) == original
    assert comments.load(comments.history_path(tmp_path, "100", second["content_sha256"]))["source_version"] == second["content_sha256"]


@pytest.mark.parametrize("modify", [
    lambda a: a[:1],
    lambda a: [a[0], a[0]],
    lambda a: [a[0], dict(a[1], post_id="999")],
    lambda a: [a[0], dict(a[1], watch=" ")],
])
def test_incomplete_unrelated_and_duplicate_answers_do_not_publish(tmp_path, modify):
    publish_index(tmp_path, [article("100"), article("101")])
    with pytest.raises(RuntimeError, match="Incomplete"):
        comments.sync_comments(tmp_path, generate=lambda r: modify(model_answers(r)))
    assert not list((tmp_path / "comments").glob("*.json"))
    st = comments.load(tmp_path / "comment-status.json")
    assert st["phase"] == "failed" and st["remaining"] == 2


def test_retry_uses_saved_successes_and_recovers_missing_comments(tmp_path):
    publish_index(tmp_path, [article("100"), article("101"), article("102")])

    def sometimes_missing(records):
        if records[0]["post_id"] == "101":
            raise RuntimeError("temporary service failure")
        return model_answers(records)

    with pytest.raises(RuntimeError, match="1 outstanding"):
        comments.sync_comments(tmp_path, generate=sometimes_missing, batch_size=1, workers=2)
    st = comments.sync_comments(tmp_path, generate=model_answers)
    assert st["saved"] == 1 and st["ready"] == 3


def test_changed_article_during_inference_remains_pending(tmp_path):
    publish_index(tmp_path, [article("100")])

    def changed(records):
        publish_index(tmp_path, [article("100", "수정된 칼럼")])
        return model_answers(records)

    with pytest.raises(RuntimeError, match="1 outstanding"):
        comments.sync_comments(tmp_path, generate=changed)
    assert not (tmp_path / "comments/100.json").exists()
    assert comments.sync_comments(tmp_path, generate=model_answers)["ready"] == 1


def test_cross_process_lock_and_withdrawn_articles(tmp_path):
    publish_index(tmp_path, [article("100"), article("101")])
    with comments.writer_lock(tmp_path), pytest.raises(RuntimeError, match="writer is active"):
        comments.sync_comments(tmp_path, generate=model_answers)
    publish_index(tmp_path, [article("101")])
    assert comments.sync_comments(tmp_path, generate=model_answers)["total"] == 1
    assert not (tmp_path / "comments/100.json").exists()
