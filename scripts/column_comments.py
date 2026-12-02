"""Persist one model interpretation per public column and source revision."""
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import re
from uuid import uuid4


KST = timezone(timedelta(hours=9))
SHA = re.compile(r"[a-f0-9]{64}")
POST_ID = re.compile(r"[0-9]{1,20}")
BASES = {"full_text", "summary", "excerpt", "title"}


def now():
    return datetime.now(KST).isoformat(timespec="seconds")


def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        temp.write_text(json.dumps(value, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


@contextmanager
def writer_lock(archive):
    with (archive / ".column-comments.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            if os.name == "nt":
                import msvcrt
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise RuntimeError("Another column comment writer is active") from exc
        yield


def current_versions(archive):
    index = load(archive / "index.json")
    versions = {}
    for post in index["posts"]:
        pid = post["post_id"]
        version = post["content_sha256"]
        if not POST_ID.fullmatch(pid) or not SHA.fullmatch(version) or pid in versions:
            raise ValueError("Invalid or repeated public column identity")
        versions[pid] = version
    if len(versions) != index["total"]:
        raise ValueError("Public column index count mismatch")
    return versions


def valid_fields(comment):
    return (isinstance(comment, dict) and comment.get("basis") in BASES
            and all(isinstance(comment.get(k), str) and comment[k].strip()
                    for k in ("summary", "takeaway", "watch", "model")))


def prior_graph(archive):
    rows = {r["post_id"]: r for r in load(archive / "index.json")["posts"]}
    edges = {pid: set() for pid in rows}
    def link(a, b):
        if a in rows and b in rows and a != b:
            for newer, older in ((a, b), (b, a)):
                if rows[older].get("published_at", "") < rows[newer].get("published_at", ""):
                    edges[newer].add(older)
    for pid, row in rows.items():
        for other in row.get("linked_post_ids", []):
            link(pid, other)
    curated = archive.parent / "2026-12-02/search-preview/graph.json"
    if curated.exists():
        for edge in load(curated):
            link(*edge["papers"])
    return {k: sorted(v, key=lambda pid: (rows[pid]["published_at"], pid), reverse=True)[:2] for k, v in edges.items() if v}


def prior_evidence(archive, versions, ids):
    passages = []
    for pid in ids:
        r = load(archive / "posts" / f"{pid}.json")
        if r["content_sha256"] != versions[pid]:
            continue
        text = r.get("text") or r.get("summary_ko") or r.get("preview")
        if not text:
            continue
        excerpt = text if len(text) <= 1800 else text[:850] + "\n[…]\n" + text[-900:]
        passages.append(dict(post_id=pid, title=r["title"], published_at=r["published_at"],
                             source_version=r["content_sha256"], excerpt=excerpt))
    return passages


def read_comment(path, pid):
    try:
        comment = load(path)
        if (valid_fields(comment) and comment.get("post_id") == pid
                and SHA.fullmatch(comment.get("source_version", ""))
                and SHA.fullmatch(comment.get("source_text_sha256", ""))
                and datetime.fromisoformat(comment["generated_at"]).tzinfo is not None):
            return comment
    except (FileNotFoundError, ValueError, KeyError, TypeError):
        pass
    return {}


def history_path(archive, pid, version):
    return archive / "comment-history" / pid / f"{version}.json"


def publish(archive, note):
    pid = note["post_id"]
    path = archive / "comments" / f"{pid}.json"
    old = read_comment(path, pid)
    if old and old["source_version"] != note["source_version"]:
        save(history_path(archive, pid, old["source_version"]), old)
    save(path, note)


def pending_ids(archive, versions):
    pending = []
    for pid, version in versions.items():
        current = read_comment(archive / "comments" / f"{pid}.json", pid)
        if current.get("source_version") != version:
            pending.append(pid)
    return pending


def generate_group(archive, versions, ids, generate, graph=None):
    sources = []
    ready = {}
    for pid in ids:
        post = load(archive / "posts" / f"{pid}.json")
        if (post["post_id"] != pid or post["content_sha256"] != versions[pid]
                or not SHA.fullmatch(post["source_text_sha256"])):
            raise ValueError("Article changed after index publication")
        previous = read_comment(history_path(archive, pid, versions[pid]), pid)
        if previous.get("source_version") == versions[pid] and previous["source_text_sha256"] == post["source_text_sha256"]:
            ready[pid] = previous
        else:
            post["prior_columns"] = prior_evidence(archive, versions, (graph or {}).get(pid, []))
            sources.append(post)
    if sources:
        answers = generate(sources)
        required = {s["post_id"] for s in sources}
        if (not isinstance(answers, list) or len(answers) != len(required)
                or not all(valid_fields(a) for a in answers)
                or {a.get("post_id") for a in answers} != required):
            raise ValueError("Expected one complete, identifiable comment per requested post")
        by_id = {a["post_id"]: a for a in answers}
        for post in sources:
            pid = post["post_id"]
            note = {k: by_id[pid][k].strip() for k in ("model", "basis", "summary", "takeaway", "watch")}
            consulted = {r["post_id"]: r["source_version"] for r in post["prior_columns"]}
            note.update(consulted_post_ids=list(consulted), consulted_versions=consulted)
            ready[pid] = dict(note, post_id=pid, source_version=versions[pid],
                              source_text_sha256=post["source_text_sha256"], generated_at=now())
    for pid, note in ready.items():
        if load(archive / "posts" / f"{pid}.json")["content_sha256"] != note["source_version"]:
            raise ValueError("Article changed during comment generation")
        publish(archive, note)
    return len(ready)


def sync_comments(archive: Path, *, batch_size=6, workers=1, generate=None):
    """Reconcile the published index with durable comments, including failed previous runs."""
    if batch_size < 1 or workers < 1:
        raise ValueError("batch_size and workers must be positive")
    if generate is None:
        from column_comment_model import generate_comments
        generate = generate_comments
    archive = Path(archive)
    status_path = archive / "comment-status.json"
    with writer_lock(archive):
        versions = current_versions(archive)
        graph = prior_graph(archive)
        pending = pending_ids(archive, versions)
        status = dict(phase="generating", started_at=now(), total=len(versions), planned=len(pending),
                      ready=len(versions) - len(pending), saved=0, remaining=len(pending), errors={})
        save(status_path, status)
        groups = iter(pending[i:i + batch_size] for i in range(0, len(pending), batch_size))
        try:
            with ThreadPoolExecutor(max_workers=workers) as pool:
                active = {}
                consecutive_errors = 0
                while True:
                    # Pause dispatch after three consecutive failures; on the next run already saved
                    # records are skipped. In-flight calls may still succeed and be checkpointed.
                    while consecutive_errors < 3 and len(active) < workers:
                        ids = next(groups, None)
                        if ids is None:
                            break
                        active[pool.submit(generate_group, archive, versions, ids, generate, graph)] = ids
                    if not active:
                        break
                    done, _ = wait(active, return_when=FIRST_COMPLETED)
                    for future in done:
                        ids = active.pop(future)
                        try:
                            number = future.result()
                        except Exception as exc:
                            consecutive_errors += 1
                            status["errors"].update({pid: type(exc).__name__ for pid in ids})
                        else:
                            consecutive_errors = 0
                            status["saved"] += number
                            status["ready"] += number
                            status["remaining"] -= number
                    save(status_path, status)
            latest = current_versions(archive)
            remaining = pending_ids(archive, latest)
            status.update(total=len(latest), ready=len(latest) - len(remaining), remaining=len(remaining))
            if remaining or status["errors"]:
                raise RuntimeError(f'Incomplete column comments: {len(remaining)} outstanding')
            status.update(phase="complete", completed_at=now())
        except Exception as exc:
            status.update(phase="failed", ended_at=now(), error=type(exc).__name__)
            raise
        finally:
            save(status_path, status)
        return status
