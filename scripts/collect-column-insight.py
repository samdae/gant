"""File archive of public ranto28 columns. No credentials, database, or trading jobs."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import hashlib
import html
import json
import math
import os
from pathlib import Path
import re
import threading
import time
from urllib.parse import parse_qs, unquote_plus, urlsplit
from uuid import uuid4

from lxml import html as dom
import requests

BLOG = "ranto28"
BASE = "https://blog.naver.com"
KST = timezone(timedelta(hours=9))
DEFAULT_ROOT = Path(__file__).resolve().parents[2] / "TradingAgents-research-data/mer-blog"
LOCAL = threading.local()
GATE = threading.Lock()
backoff_until = None
next_request = 0.0
FORMAT = 1


def now():
    return datetime.now(KST).isoformat(timespec="seconds")


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


class UpstreamLimit(RuntimeError):
    def __init__(self, message, retry_at=None):
        super().__init__(message)
        self.retry_at = retry_at


def retry_time(value):
    current = datetime.now(KST)
    if value and value.isdigit():
        return current + timedelta(seconds=min(int(value), 365 * 86400))
    if value:
        try:
            return parsedate_to_datetime(value).astimezone(KST)
        except (TypeError, ValueError, OverflowError):
            pass
    return current + timedelta(minutes=30)


def get(endpoint, **params):
    global next_request, backoff_until
    if not hasattr(LOCAL, "session"):
        LOCAL.session = requests.Session()
        LOCAL.session.headers["User-Agent"] = "GANT-ColumnArchive/1.0 (private research reader)"
    for attempt in range(4):
        with GATE:
            if backoff_until and backoff_until > datetime.now(KST):
                raise UpstreamLimit("Source requested a pause", backoff_until)
            delay = next_request - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            next_request = time.monotonic() + 0.24
        try:
            r = LOCAL.session.get(f"{BASE}/{endpoint}.naver", params={"blogId": BLOG, **params}, timeout=(8, 25))
            if r.status_code in (403, 429):
                until = retry_time(r.headers.get("Retry-After"))
                with GATE:
                    backoff_until = max(until, backoff_until or until)
                raise UpstreamLimit(f"HTTP {r.status_code}", until)
            r.raise_for_status()
            return r.content.decode("utf-8-sig")
        except (requests.Timeout, requests.ConnectionError, requests.HTTPError) as exc:
            if attempt == 3 or (isinstance(exc, requests.HTTPError) and exc.response.status_code < 500):
                raise
            time.sleep(2 ** attempt)


def page(n):
    raw = get("PostTitleListAsync", categoryNo=0, currentPage=n, countPerPage=30)
    obj = json.loads(raw.replace("\\'", "'"), strict=False)
    if obj["resultCode"] != "S" or obj["blog"]["blogId"] != BLOG or int(obj["parameters"]["currentPage"]) != n:
        raise ValueError(f"Unexpected index data on page {n}")
    rows = []
    for post in obj["postList"]:
        pid = str(post["logNo"])
        if not pid.isdecimal():
            raise ValueError("Unexpected source post ID")
        rows.append({"post_id": pid, "title": html.unescape(unquote_plus(post["title"])).strip(),
                     "category_id": str(post["categoryNo"])})
    return int(obj["totalCount"]), rows


def enumerate_public(pool):
    for _ in range(3):
        total, first = page(1)
        if not total or not first:
            raise ValueError("Empty public index")
        rows = list(first)
        totals = {total}
        for count, batch in pool.map(page, range(2, math.ceil(total / 30) + 1)):
            rows.extend(batch)
            totals.add(count)
        end_total, end_first = page(1)
        if totals == {end_total} and end_first == first and len(rows) == len({r["post_id"] for r in rows}) == total:
            return rows
    raise RuntimeError("Source index changed during enumeration")


def class_nodes(node, name):
    return node.xpath('.//*[contains(concat(" ", normalize-space(@class), " "), $needle)]', needle=f" {name} ")


def first_text(node, name):
    nodes = class_nodes(node, name)
    return nodes[0].text_content().replace("\u200b", "").strip() if nodes else ""


def ref_id(url):
    try:
        u = urlsplit(url)
        if u.hostname not in ("blog.naver.com", "m.blog.naver.com"):
            return None
        path_match = re.fullmatch(r"/ranto28/(\d+)/?", u.path)
        if path_match:
            return path_match[1]
        if u.path.lower() == "/postview.naver":
            q = parse_qs(u.query)
            pid = q.get("logNo", [""])[0]
            if q.get("blogId") == [BLOG] and pid.isdecimal():
                return pid
    except ValueError:
        pass
    return None


def links(body, pid):
    found = set()
    for a in body.xpath(".//a[@href or @data-linkdata]"):
        urls = [a.get("href", "")]
        try:
            urls.append(json.loads(a.get("data-linkdata", "{}")).get("link", ""))
        except (ValueError, AttributeError):
            pass
        for url in urls:
            target = ref_id(url) if isinstance(url, str) and url else None
            if target and target != pid:
                found.add(target)
    return sorted(found)


def record_license(host):
    owners = host.xpath('ancestor::table[contains(concat(" ",normalize-space(@class)," ")," post-body ")][1]')
    if not owners:
        return None
    for ccl in class_nodes(owners[0], "wrap_ico_ccl"):
        for href in ccl.xpath(".//a/@href"):
            if re.fullmatch(r"https?://creativecommons\.org/licenses/by(?:-(?:nc-nd|nc-sa|nc|nd|sa))?/\d\.\d/(?:[a-z]{2}/)?", href):
                return href.replace("http://", "https://", 1)
    return None


def paragraphs(body):
    lines = []
    for block in class_nodes(body, "se-text"):
        for p in class_nodes(block, "se-text-paragraph"):
            line = p.text_content().replace("\u200b", "").replace("\xa0", " ").strip()
            if line:
                lines.append(line)
    return lines


def short_preview(lines):
    """Prefer an author's closing observation; otherwise display a short passage with attribution."""
    candidates = [re.sub(r"^\s*\d+[.)]\s*", "", line).strip() for line in lines]
    close = re.compile(r"^(?:한\s*줄\s*(?:코멘트|코멘|평|요약))\s*[:：.·-]?\s*")
    observations = []
    for i, line in enumerate(candidates):
        if close.match(line):
            value = close.sub("", line, count=1).strip()
            if not value and i + 1 < len(candidates):
                value = candidates[i + 1]
            observations.append(value)
    for line in [*reversed(observations), *candidates]:
        if len(line) < 18 or not re.search(r"[가-힣]{2}", line) or re.search(r"https?://|무단.?전재", line, re.I):
            continue
        words = line.split()
        excerpt = " ".join(words[:16])[:85].strip()
        return excerpt + ("…" if len(excerpt) < len(" ".join(words)) else "")
    return ""


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def collect_post(row, old, seed):
    pid = row["post_id"]
    raw = get("PostView", logNo=pid)
    d = dom.fromstring(raw)
    url = f"{BASE}/{BLOG}/{pid}"
    if d.xpath('//meta[@property="og:url"]/@content') != [url]:
        raise ValueError("Page does not identify the expected public post")
    host = d.get_element_by_id(f"post-view{pid}")
    body_nodes = class_nodes(host, "se-main-container")
    if not body_nodes:
        raise ValueError("Unknown post editor")
    body = body_nodes[0]
    stamp = re.search(r'\bvar postWriteDate\s*=\s*["\x27](\d{13})["\x27]', raw)
    if not stamp:
        raise ValueError("Missing original publication timestamp")
    author = first_text(host, "nick")
    title = first_text(host, "se-title-text") or row["title"]
    if not author or not title:
        raise ValueError("Missing author or title")
    license_url = record_license(host)
    lines = paragraphs(body)
    text_value = "\n\n".join(lines)
    state = "licensed_text" if license_url and lines else ("no_cc_notice" if not license_url else "media_only")
    # Retain previous editorial exclusions. Route potentially operational descriptions to metadata.
    review_words = r"폭발물.{0,12}(제조법|조립법)|해킹.{0,10}(수법|방법|절차)|보안.{0,8}우회.{0,8}(방법|절차)|무기.{0,8}(제작법|사용법)|드론.{0,8}(타격법|폭탄 장착)|병원체.{0,8}(제조법|배양법)"
    if seed.get("content_status") == "summary_only" or re.search(review_words, title + "\n" + text_value):
        state = "metadata_only"
    cats = [a.text_content().strip() for node in class_nodes(host, "blog2_series") for a in node.xpath(".//a")]
    data = {**row, "format": FORMAT, "title": title, "list_title": row["title"], "blog_id": BLOG, "author": author,
            "url": url, "published_at": datetime.fromtimestamp(int(stamp[1]) / 1000, KST).isoformat(timespec="seconds"),
            "category": cats[0] if cats else "", "license_url": license_url, "content_status": state,
            "linked_post_ids": links(body, pid), "source_text_sha256": hashlib.sha256(text_value.encode()).hexdigest()}
    if state == "licensed_text":
        data["text"] = text_value
    if state == "no_cc_notice":
        data["preview"] = short_preview(lines)
    if seed.get("summary_ko"):
        # Editorial notes belong to the version originally sampled.
        expected = seed.get("source_text_sha256")
        matches = expected == data["source_text_sha256"] if expected else (
            not old or (old.get("source_text_sha256") == data["source_text_sha256"] and old.get("summary_ko")))
        if matches:
            data["summary_ko"] = seed["summary_ko"]
            if state == "metadata_only":
                data["content_status"] = "summary_only"
    signature = digest(data)
    checked = now()
    data.update(content_sha256=signature, first_collected_at=old.get("first_collected_at", checked),
                checked_at=checked, changed_at=old["changed_at"] if old.get("content_sha256") == signature else checked)
    return data


def brief(rec):
    fields = ("post_id", "title", "list_title", "category_id", "category", "published_at", "content_status",
              "linked_post_ids", "content_sha256", "changed_at", "checked_at")
    return {k: rec[k] for k in fields}


def saved_record(path):
    if path.exists():
        try:
            rec = read(path)
            if rec["format"] == FORMAT and path.stem == rec["post_id"]:
                brief(rec)
                if rec["content_status"] == "licensed_text" and not rec.get("text"):
                    return {}
                return rec
        except (KeyError, ValueError, TypeError):
            pass
    return {}


def run(root):
    archive = root / "archive"
    posts = archive / "posts"
    posts.mkdir(parents=True, exist_ok=True)
    progress = archive / "status.json"
    started = now()
    if progress.exists():
        previous = read(progress)
        until = previous.get("retry_not_before")
        if until and datetime.fromisoformat(until) > datetime.now(KST):
            raise UpstreamLimit("Retry-After interval has not elapsed", datetime.fromisoformat(until))
    status = {"started_at": started, "phase": "listing"}
    write(progress, status)
    try:
        seed_path = root / "2026-12-02" / "sample.json"
        samples = {e["post_id"]: e for e in read(seed_path)["posts"]} if seed_path.exists() else {}
        notes_path = root / "editorial-notes.json"
        notes = read(notes_path) if notes_path.exists() else {}
        samples.update({key: {**samples.get(key, {}), **note} for key, note in notes.items()})
        with ThreadPoolExecutor(max_workers=4) as pool:
            rows = enumerate_public(pool)
            index = {}
            work = []
            day = datetime.now(KST).date()
            for rank, row in enumerate(rows):
                pid = row["post_id"]
                rec = saved_record(posts / f"{pid}.json")
                if rec:
                    index[pid] = brief(rec)
                    checked_day = datetime.fromisoformat(rec["checked_at"]).date()
                    # Deterministic sharding spreads body rechecks after the initial backfill.
                    slot = int(hashlib.sha256(pid.encode()).hexdigest()[:8], 16) % 30
                    due = checked_day < day and (rank < 50 or slot == day.toordinal() % 30 or (day - checked_day).days >= 30)
                    missing_preview = rec["content_status"] == "no_cc_notice" and "preview" not in rec
                    missing_summary = rec["content_status"] == "summary_only" and not rec.get("summary_ko")
                    note = notes.get(pid, {})
                    note_changed = (bool(note) and note["source_text_sha256"] == rec["source_text_sha256"]
                                    and note["summary_ko"] != rec.get("summary_ko"))
                    if (not due and not missing_preview and not missing_summary and not note_changed
                            and rec["list_title"] == row["title"] and rec["category_id"] == row["category_id"]):
                        continue
                work.append(row)
            status.update(phase="collecting", public_posts=len(rows), planned=len(work), processed=0, added=0,
                          changed=0, rechecked=0, errors={})
            write(progress, status)

            def fetch(row):
                pid = row["post_id"]
                path = posts / f"{pid}.json"
                old = saved_record(path)
                new = collect_post(row, old, samples.get(pid, {}))
                write(path, new)
                action = "added" if not old else ("changed" if old["content_sha256"] != new["content_sha256"] else "rechecked")
                return brief(new), action

            # Submit in bounded batches so a rate-limit response does not queue the rest of the archive.
            for offset in range(0, len(work), 20):
                futures = {pool.submit(fetch, row): row["post_id"] for row in work[offset:offset + 20]}
                for future in as_completed(futures):
                    pid = futures[future]
                    try:
                        info, action = future.result()
                        index[pid] = info
                        status[action] += 1
                    except UpstreamLimit:
                        for pending in futures:
                            pending.cancel()
                        raise
                    except Exception as error:
                        status["errors"][pid] = f"{type(error).__name__}: {error}"[:320]
                    status["processed"] += 1
                write(progress, status)
                if len(status["errors"]) >= 12 and len(status["errors"]) > status["processed"] / 2:
                    raise RuntimeError("Repeated source errors; preserving collected posts")
            if status["errors"] or len(index) != len(rows):
                raise RuntimeError("Incomplete collection; retry uses existing successful files")
            items = [index[row["post_id"]] for row in rows]
            counts = dict(Counter(item["content_status"] for item in items))
            write(archive / "index.json", {"schema_version": FORMAT, "blog_id": BLOG, "checked_at": now(),
                  "source_url": f"{BASE}/{BLOG}", "total": len(items), "content_counts": counts, "posts": items})
            from column_series_evidence import sync_series_evidence
            try:
                status["series_evidence"] = sync_series_evidence(archive)
            except (OSError, ValueError) as error:
                # The public index is already published. A later run can rebuild this supplement.
                status["series_evidence"] = {"error": type(error).__name__}
            status.update(phase="complete", completed_at=now(), counts=counts)
    except Exception as error:
        status.update(phase="failed", ended_at=now(), reason=f"{type(error).__name__}: {error}")
        if isinstance(error, UpstreamLimit) and error.retry_at:
            status["retry_not_before"] = error.retry_at.isoformat(timespec="seconds")
        raise
    finally:
        write(progress, status)
        run_name = datetime.fromisoformat(started).strftime("%Y-%m-%dT%H%M%S")
        write(archive / "runs" / f"{run_name}.json", status)


def daily_reading_notes(archive, upgrade=None):
    # The collector holds .collector.lock from before collection through this checkpoint.
    path = archive / "relation-insights-status.json"
    started = now()
    day = started[:10]
    if path.exists() and read(path).get("day") == day:
        return
    report = {"day": day, "phase": "running", "started_at": started, "limit": 24}
    write(path, report)
    try:
        if upgrade is None:
            from column_relation_insights import historical_batch
            upgrade = historical_batch
        report.update(upgrade(archive, limit=report["limit"]), phase="complete")
    except Exception as error:
        # Source and relation publication already succeeded. Keep the optional batch retryable next day.
        report.update(phase="failed", error=type(error).__name__)
    report["ended_at"] = now()
    write(path, report)


def enrich(archive, comments=None, relations=None, insights=None):
    from column_comments import sync_comments
    from column_relations import daily_relations

    # Both jobs read the already published archive and maintain independent checkpoints.
    # An unavailable relation index must not prevent today's reading notes from being saved.
    with ThreadPoolExecutor(max_workers=2) as pool:
        comment_job = pool.submit(comments or sync_comments, archive, batch_size=1, workers=2)
        relation_job = pool.submit(relations or daily_relations, archive)
        comment_job.result()
        status = relation_job.result()
    if status and status["phase"] in ("complete", "partial"):
        daily_reading_notes(archive, insights)


def main():
    import msvcrt
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=DEFAULT_ROOT)
    args = parser.parse_args()
    root = args.root.resolve()
    archive = root / "archive"
    archive.mkdir(parents=True, exist_ok=True)
    with (archive / ".collector.lock").open("a+b") as lock:
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return 0
        run(root)
        enrich(archive)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
