"""Index explicit references to an earlier installment in a column's opening paragraphs."""
import argparse
from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import unicodedata

from column_comments import POST_ID, SHA, load, save


POLICY = "linked-intro-v1"
DEFAULT_ARCHIVE = Path(__file__).resolve().parents[2] / "TradingAgents-research-data/mer-blog/archive"
CARD_END = re.compile(r"\s*[:|]\s*네이버\s*블로그\s*$")
TRUNCATED = re.compile(r"(?:\.{2,}|…+)\s*$")
NUMBERED_BODY = re.compile(r"^\s*1[.)]\s+")
CONTINUATION = re.compile(
    r"(?:위|앞|지난|이전|아래)\s*글.{0,14}이어(?:지|서)|(?:편|글|내용)에\s*이어(?:지는\s*(?:내용|글)|서\s*(?:계속|\d+편))"
    r"|(?:업데이트|[Aa]\s*/\s*[Ss]|보완|보충\s*설명)(?:를|을)?\s*(?:해\s*(?:봅니다|본다|봄|보겠|볼까)|합니다|한다|하고.{0,32}정리해)"
    r"|(?:기존|이전|지난|원)\s*글.{0,40}(?:요약|반복|그대로|중복).{0,85}(?:추가|부터\s*(?:읽|보))"
    r"|(?:추가\s*설명|보충\s*설명)이\s*필요.{0,75}(?:기존\s*글|위\s*글|추가\s*글)"
    r"|(?:위|이전|지난|앞)\s*글.{0,18}(?:속편|후속\s*글|후속\s*편)"
)


def normalized_title(text):
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", text).casefold())


def explicit_predecessor(body, linked):
    """Require one identifiable link card and the author's own statement of continuation nearby."""
    lines = []
    for line in body[:1800].splitlines():
        line = line.strip()
        if NUMBERED_BODY.match(line) or len(lines) == 12:
            break
        if line:
            lines.append(line)
    titles = {row["post_id"]: normalized_title(row["title"]) for row in linked}
    refs = set()
    positions = []
    for i, line in enumerate(lines):
        card = CARD_END.search(line)
        label = line[:card.start()] if card else line
        prefix = TRUNCATED.search(label)
        key = normalized_title(label[:prefix.start()] if prefix else label)
        if len(key) < 6:
            continue
        matches = {pid for pid, title in titles.items()
                   if key == title or card and prefix and len(key) >= 10 and title.startswith(key)}
        if card and not matches:
            return None  # A second, unidentifiable card makes the follow-up attribution ambiguous.
        if matches:
            refs.update(matches)
            positions.append(i)
    if len(refs) != 1:
        return None
    for i in positions:
        # The embedded card title/summary can contain first-person text from the older post.
        prose = " ".join(line for j, line in enumerate(lines) if i - 2 <= j <= i + 7
                         and j not in positions and not TRUNCATED.search(line)
                         and not CARD_END.search(line) and not line.startswith(("http", "blog.naver.com", "©")))
        if CONTINUATION.search(prose):
            return next(iter(refs))
    return None


def sync_series_evidence(archive):
    index = load(archive / "index.json")
    rows = {r["post_id"]: r for r in index["posts"]}
    if index.get("blog_id") != "ranto28" or len(rows) != index.get("total") or len(rows) != len(index["posts"]):
        raise ValueError("Incomplete column archive")
    if any(not POST_ID.fullmatch(pid) or not SHA.fullmatch(row["content_sha256"]) for pid, row in rows.items()):
        raise ValueError("Invalid column identity")
    dates = {pid: datetime.fromisoformat(row["published_at"]) for pid, row in rows.items()}
    path = archive / "series-evidence.json"
    try:
        old = load(path)
    except (FileNotFoundError, json.JSONDecodeError):
        old = {}
    previous = old.get("checks") if isinstance(old, dict) and old.get("policy") == POLICY else None
    previous = previous if isinstance(previous, dict) else {}
    checks = {}
    scanned = 0
    for pid, row in rows.items():
        linked = [rows[target] for target in sorted(set(row.get("linked_post_ids", [])))
                  if target in rows and dates[target] < dates[pid]]
        if not linked or row.get("content_status") != "licensed_text":
            continue
        signature = hashlib.sha256(json.dumps([row["content_sha256"], *[(r["post_id"], r["content_sha256"])
                                                                      for r in linked]]).encode()).hexdigest()
        cached = previous.get(pid)
        if isinstance(cached, dict) and cached.get("signature") == signature:
            checks[pid] = cached
            continue
        doc = load(archive / "posts" / (pid + ".json"))
        if doc.get("post_id") != pid or doc.get("content_sha256") != row["content_sha256"]:
            continue
        target = explicit_predecessor(doc.get("text", ""), linked)
        checked = {"signature": signature}
        if target:
            checked.update(source_version=row["content_sha256"], target_id=target, target_version=rows[target]["content_sha256"])
        checks[pid] = checked
        scanned += 1
    snapshot = {"policy": POLICY, "checks": checks}
    if snapshot != old:
        save(path, snapshot)
    return {"scanned": scanned, "linked": sum("target_id" in checked for checked in checks.values())}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    archive = parser.parse_args().archive.resolve()
    # Share the scheduled collector's writer lock during a manual reconciliation.
    with (archive / ".collector.lock").open("a+b") as lock:
        lock.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        print(json.dumps(sync_series_evidence(archive)))
