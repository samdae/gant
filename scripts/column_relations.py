"""Reconcile evidence-backed reading relationships for the local column archive."""
import argparse
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from pathlib import Path
import re
import time
import unicodedata

from column_comments import POST_ID, SHA, load, now, save
from column_relation_model import KINDS, extract_profiles, reading_insight, verify_pairs


DEFAULT_ARCHIVE = Path(__file__).resolve().parents[2] / "TradingAgents-research-data/mer-blog/archive"
ALIASES = {"boj": "일본은행", "일본중앙은행": "일본은행", "fed": "연방준비제도", "연준": "연방준비제도",
           "미국연방준비제도": "연방준비제도", "ecb": "유럽중앙은행", "hbm": "고대역폭메모리",
           "액화천연가스": "lng", "상장지수펀드": "etf", "반도체산업": "반도체", "반도체업종": "반도체"}
TAG_LABELS = {"일본은행": "일본은행", "연방준비제도": "연방준비제도", "유럽중앙은행": "유럽중앙은행",
              "고대역폭메모리": "고대역폭 메모리", "lng": "LNG", "etf": "ETF", "반도체": "반도체"}
GENERIC = {"일상", "경제", "주식", "투자", "뉴스", "세계", "산업", "시장", "경제뉴스", "경제이슈", "시사"}


def clean(value):
    return " ".join(value.split()) if isinstance(value, str) else ""


def tag_key(value):
    text = unicodedata.normalize("NFKC", clean(value)).casefold()
    bilingual = re.fullmatch(r"([^()]+)\(([^()]+)\)", text)
    if bilingual and tag_key(bilingual[1]) == tag_key(bilingual[2]):
        return tag_key(bilingual[1])
    key = "".join(c for c in text if c.isalnum())
    return ALIASES.get(key, key)


def bounded(value, minimum, maximum):
    value = clean(value)
    return value if minimum <= len(value) <= maximum else ""


def literal(evidence, body):
    quote = bounded(evidence, 8, 140)
    return quote if quote and "[…]" not in quote and quote in clean(body) else ""


def source_document(archive, row):
    pid = row["post_id"]
    doc = load(archive / "posts" / f"{pid}.json")
    if doc["post_id"] != pid or doc["content_sha256"] != row["content_sha256"]:
        raise ValueError("Column source changed after index publication")
    # Never refetch restricted material or use an agent's inference as primary evidence.
    pieces = []
    if doc["content_status"] == "licensed_text":
        pieces.append(doc.get("text"))
    else:
        pieces.extend([doc.get("summary_ko"), doc.get("preview")])
    body = "\n\n".join(t for t in pieces if t)
    return {"post_id": pid, "title": doc["title"], "published_at": row["published_at"],
            "body": body, "version": row["content_sha256"]}


def checked_profile(data, doc):
    body = doc["body"]
    tags = {}
    for entry in data.get("tags", []):
        label = bounded(entry["label"], 1, 42)
        key = tag_key(label)
        evidence = literal(entry["evidence"], body)
        if key and key not in GENERIC and evidence and len(tags) < 3:
            tags.setdefault(key, {"key": key, "label": TAG_LABELS.get(key, label), "evidence": evidence})
    claim = bounded(data.get("claim"), 6, 420)
    evidence = literal(data.get("evidence"), body)
    questions = []
    if claim and evidence:
        for entry in data.get("questions", []):
            question = bounded(entry["question"], 10, 160)
            keywords = bounded(entry["keywords"], 2, 140)
            if question and keywords and all(q["question"] != question for q in questions):
                questions.append({"question": question, "keywords": keywords})
            if len(questions) == 2:
                break
    return {"post_id": doc["post_id"], "version": doc["version"], "tags": list(tags.values()),
            "claim": claim if evidence else "", "evidence": evidence if claim else "", "questions": questions}


def quote_context(body, evidence, keywords=""):
    normal = clean(body)
    at = normal.find(evidence)
    if at < 0:
        return ""
    anchor = normal[max(0, at - 340):at + len(evidence) + 340]
    if not keywords or len(normal) <= len(anchor):
        return anchor
    # The article's answerable condition may be discussed away from its main claim.
    from column_relation_retrieval import passage, tokens
    section = clean(passage(body, tokens(keywords), None, width=760))
    if not section or section in anchor:
        return anchor
    return section if anchor in section else anchor + "\n[…]\n" + section


def checked_review(answer, pair):
    source_quote = literal(answer.get("source_evidence"), pair["source_passage"])
    target_quote = literal(answer.get("target_evidence"), pair["target_passage"])
    reason = bounded(answer.get("reason"), 16, 450)
    kind = answer.get("kind")
    choice = answer.get("question_index", 0)
    questions = pair["questions"]
    valid_choice = type(choice) is int and 0 <= choice < len(questions)
    accepted = bool(answer.get("accepted") is True and kind in KINDS and reason and
                    re.search(r"[가-힣]{2}", reason) and source_quote and target_quote and valid_choice)
    result = {"accepted": accepted, "question": questions[choice] if accepted else questions[0],
            "kind": kind if accepted else "",
            "reason": reason if accepted else "", "source_evidence": source_quote if accepted else "",
            "target_evidence": target_quote if accepted else ""}
    if accepted and (insight := reading_insight(answer.get("insight"), reason, evidence=(source_quote, target_quote))):
        result["insight"] = insight
    return result


def by_identity(items, fields, expected):
    keyed = {tuple(item[k] for k in fields): item for item in items}
    if len(keyed) != len(items) or set(keyed) != set(expected):
        raise ValueError("Model result IDs differ from the submitted records")
    return keyed


def run_batch(archive, rows, ids, store, index, extract, verify):
    docs = {pid: source_document(archive, rows[pid]) for pid in ids}
    profiles = {}
    pending = []
    for pid, doc in docs.items():
        stored = store.get_profile(pid, doc["version"])
        if stored is not None:
            profiles[pid] = stored
        elif len(clean(doc["body"])) >= 16:
            pending.append(doc)
        else:
            profiles[pid] = checked_profile({}, doc)
            store.save_profile(pid, doc["version"], profiles[pid])
    if pending:
        answers = by_identity(extract(pending), ("post_id",), [(p["post_id"],) for p in pending])
        for doc in pending:
            pid = doc["post_id"]
            profiles[pid] = checked_profile(answers[(pid,)], doc)
            store.save_profile(pid, doc["version"], profiles[pid])

    pairs = []
    dependencies = {pid: {} for pid in ids}
    for pid, profile in profiles.items():
        if not profile["questions"]:
            continue
        candidates = index.find(pid, profile["questions"], limit=5)
        for candidate in candidates:
            other = candidate["post_id"]
            if other not in rows or rows[other]["published_at"] >= rows[pid]["published_at"] or other == pid:
                continue
            if other in dependencies[pid] or len(dependencies[pid]) >= 5:
                continue
            question = candidate["question"]
            if question not in {q["question"] for q in profile["questions"]}:
                raise ValueError("Candidate returned for an unknown question")
            version = rows[other]["content_sha256"]
            dependencies[pid][other] = version
            if store.get_decision(pid, profile["version"], other, version) is not None:
                continue
            target = source_document(archive, rows[other])
            queries = sorted(profile["questions"], key=lambda q: q["question"] != question)
            source_passage = quote_context(docs[pid]["body"], profile["evidence"],
                                           " ".join(q["keywords"] for q in queries))
            # Retrieval returns an original context window; compare it against the correct edition.
            target_passage = clean(candidate["passage"])
            if not target_passage or target_passage not in clean(target["body"]) or not source_passage:
                store.save_decision(pid, profile["version"], other, version,
                                    {"accepted": False, "question": question, "reason": "", "kind": "",
                                     "source_evidence": "", "target_evidence": ""})
                continue
            if len(queries) == 2 and target_passage not in ("", clean(target["body"])):
                from column_relation_retrieval import passage, tokens
                more = clean(passage(target["body"], tokens(queries[1]["keywords"]), None, width=760))
                if more and more not in target_passage:
                    target_passage = more if target_passage in more else target_passage + "\n[…]\n" + more
            pairs.append({"source_id": pid, "target_id": other, "questions": [q["question"] for q in queries],
                          "claim": profile["claim"],
                          "source_title": docs[pid]["title"], "source_date": rows[pid]["published_at"],
                          "source_passage": source_passage, "target_title": target["title"],
                          "target_date": rows[other]["published_at"], "target_passage": target_passage})
    # Bound a single structured response even when a worker processes several source posts.
    for offset in range(0, len(pairs), 10):
        group = pairs[offset:offset + 10]
        keys = [(p["source_id"], p["target_id"]) for p in group]
        answers = by_identity(verify(group), ("source_id", "target_id"), keys)
        for key, pair in zip(keys, group, strict=True):
            pid, other = key
            decision = checked_review(answers[key], pair)
            store.save_decision(pid, docs[pid]["version"], other, dependencies[pid][other], decision)
    for pid in ids:
        store.mark_complete(pid, docs[pid]["version"], dependencies[pid])
    return len(ids)


def directory(archive):
    record = load(archive / "index.json")
    rows = {r["post_id"]: r for r in record["posts"]}
    if len(rows) != len(record["posts"]) or len(rows) != record["total"] or any(
        not POST_ID.fullmatch(pid) or not SHA.fullmatch(row["content_sha256"]) for pid, row in rows.items()
    ):
        raise ValueError("Invalid public column directory")
    return rows, {pid: r["content_sha256"] for pid, r in rows.items()}


def process_group(archive, rows, group, store, retriever, extract, verify):
    try:
        count = run_batch(archive, rows, group, store, retriever, extract, verify)
        return count, {}
    except (ValueError, KeyError, TypeError) as error:
        if len(group) == 1:
            return 0, {group[0]: {"group": group, "error": type(error).__name__}}
        # Retry only malformed groups at a smaller granularity. Valid saved profiles and
        # pair decisions survive this split, and a malformed sibling cannot starve them.
        middle = len(group) // 2
        count, errors = 0, {}
        for part in (group[:middle], group[middle:]):
            saved, failed = process_group(archive, rows, part, store, retriever, extract, verify)
            count += saved
            errors.update(failed)
        return count, errors


def sync_relations(archive, store, *, limit=None, workers=4, batch_size=3, ids=None, preferred=(),
                   retriever_factory=None, extract=extract_profiles, verify=verify_pairs):
    if workers < 1 or batch_size < 1 or (limit is not None and limit < 1):
        raise ValueError("Positive workers, batch size and limit required")
    archive = Path(archive)
    statfile = archive / "relations-status.json"
    indexfile = archive / "index.json"
    wanted = set(ids or [])
    priority = set(preferred)
    rows, versions = directory(archive)
    if wanted - rows.keys():
        raise ValueError("Unknown column ID")
    with store.lock():
        signature = None
        attempted = set()
        published = None
        system_errors = 0
        reported = {"phase": "running", "started_at": now(), "processed": 0, "errors": {}}
        save(statfile, reported)
        try:
            with ThreadPoolExecutor(max_workers=workers) as pool:
                active = {}
                while True:
                    stamp = indexfile.stat().st_mtime_ns
                    if signature != stamp:
                        updated, current = directory(archive)
                        priority.update(pid for pid, version in current.items() if versions.get(pid) != version)
                        rows, versions = updated, current
                        complete = store.completed_versions(versions)
                        order = sorted(rows, key=lambda pid: (pid in priority, rows[pid]["published_at"], pid),
                                       reverse=True)
                        if wanted:
                            order = [pid for pid in order if pid in wanted]
                        pending = iter(pid for pid in order if pid not in complete and (pid, versions[pid]) not in attempted)
                        retriever = None
                        signature = stamp
                        published = None
                        reported.update(total=len(rows), ready=len(complete), remaining=len(rows) - len(complete))
                    while len(active) < workers and system_errors < 3:
                        capacity = batch_size if limit is None else min(batch_size, limit - len(attempted))
                        group = []
                        for _ in range(capacity):
                            pid = next(pending, None)
                            if pid is None:
                                break
                            group.append(pid)
                            attempted.add((pid, versions[pid]))
                        if not group:
                            break
                        if retriever is None:
                            if retriever_factory is None:
                                from column_relation_retrieval import CandidateIndex
                                retriever_factory = CandidateIndex
                            retriever = retriever_factory(archive, list(rows.values()))
                        future = pool.submit(process_group, archive, rows, group, store, retriever, extract, verify)
                        active[future] = group
                    if not active:
                        if indexfile.stat().st_mtime_ns != signature:
                            continue
                        break
                    done, _ = wait(active, return_when=FIRST_COMPLETED)
                    for finished in done:
                        group = active.pop(finished)
                        try:
                            saved, failed = finished.result()
                            reported["processed"] += saved
                            reported["errors"].update(failed)
                            system_errors = 0
                        except Exception as error:
                            system_errors += 1
                            reported["errors"][group[0]] = {"group": group, "error": type(error).__name__,
                                                           "detail": str(error)[:200] if isinstance(error, RuntimeError) else ""}
                    # Publish only current public source revisions, including partially completed batches.
                    _, current = directory(archive)
                    if published is None or time.monotonic() - published >= 60:
                        store.publish(archive, current)
                        published = time.monotonic()
                    complete_now = store.completed_versions(current)
                    reported.update(total=len(current), ready=len(complete_now), remaining=len(current) - len(complete_now))
                    save(statfile, reported)
            _, current = directory(archive)
            store.publish(archive, current)
            reported["phase"] = "failed" if reported["errors"] else "complete" if not reported["remaining"] else "partial"
            if reported["errors"]:
                raise RuntimeError("Relation batch incomplete; see relations-status.json")
        except Exception:
            reported["phase"] = "failed"
            raise
        finally:
            reported["ended_at"] = now()
            save(statfile, reported)
    return reported


def run_relations(archive, **kwargs):
    from column_relation_store import StoreBusy, open_store

    with open_store() as store:
        try:
            return sync_relations(archive, store, **kwargs)
        except StoreBusy:
            return {"phase": "writer_active"}


def daily_relations(archive):
    rows, _ = directory(archive)
    started_at = load(archive / "status.json")["started_at"]
    changed = {pid for pid, row in rows.items() if row["changed_at"] >= started_at}
    # Include every new or revised article from this collection plus a bounded amount of historical work.
    return run_relations(archive, preferred=changed, limit=len(changed) + 12, workers=2, batch_size=3)


def main():
    import json
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--batch-size", type=int, default=3)
    parser.add_argument("--post-id", action="append")
    args = parser.parse_args()
    result = run_relations(args.archive, limit=args.limit, workers=args.workers, batch_size=args.batch_size,
                           ids=args.post_id)
    print(json.dumps(result, ensure_ascii=True))


if __name__ == "__main__":
    main()
