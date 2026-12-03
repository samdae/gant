"""Add reader takeaways to existing verified column pairs in small, restartable batches."""
import argparse
from itertools import islice
import json
from pathlib import Path

from psycopg.types.json import Jsonb

from column_comments import load
from column_relation_model import COMMON, KINDS, READING_NOTE_PROMPT, S, array, codex_result, obj, reading_insight
from column_relation_store import open_store
from column_relations import DEFAULT_ARCHIVE, by_identity, directory, literal, quote_context, source_document


SCHEMA = obj(notes=array(obj(source_id=S, target_id=S, insight=S)))
PROMPT = COMMON + READING_NOTE_PROMPT + """
승인된 글 쌍마다 기존의 연결 설명(reason) 위에 실을 분석 한 문장을 작성한다. 제공한 자료만 근거로 쓴다.
각 입력 ID 쌍을 한 번씩 반환한다. 기존 문장을 복사하지 않는다. 수치를 쓰려면 evidence에 그 수치와 단위가 있어야 한다.
두 자료로 결론을 뒷받침할 수 없으면 insight를 빈 문자열로 둔다.
"""


def write_notes(pairs):
    return codex_result(PROMPT + "\n" + json.dumps(pairs, ensure_ascii=False), output_schema=SCHEMA, result_key="notes")


def candidates(archive, store, post_ids, kinds):
    rows, versions = directory(archive)
    if post_ids - rows.keys():
        raise ValueError("Unknown column ID")
    graph = load(archive / "relations-public.json")
    if graph["profile_policy"] != store.profile_policy or graph["review_policy"] != store.review_policy:
        raise ValueError("Public relations and stored review policies differ")
    edges = [edge for edge in graph["edges"] if not edge.get("insight")
             and versions.get(edge["source_id"]) == edge["source_version"]
             and versions.get(edge["target_id"]) == edge["target_version"]
             and (not kinds or edge["kind"] in kinds)
             and (not post_ids or post_ids.intersection((edge["source_id"], edge["target_id"])))]
    edges.sort(key=lambda edge: (rows[edge["source_id"]]["published_at"], edge["source_id"], edge["target_id"]),
               reverse=True)
    for edge in edges:
        src, dst = edge["source_id"], edge["target_id"]
        key = src, versions[src], dst, versions[dst]
        decision = store.get_decision(*key)
        if not decision or decision.get("accepted") is not True or "insight" in decision:
            continue
        if any(decision.get(field) != edge.get(field) for field in ("question", "kind", "reason")):
            continue
        material = {k: edge[k] for k in ("source_id", "target_id", "question", "kind", "reason")}
        for side, pid in (("source", src), ("target", dst)):
            doc = source_document(archive, rows[pid])
            quote = literal(decision.get(side + "_evidence"), doc["body"])
            if not quote:
                break
            material[side] = {"title": doc["title"], "date": doc["published_at"][:10], "evidence": quote,
                              "passage": quote_context(doc["body"], quote)}
        else:
            yield key, decision, material


def update_insight(store, key, decision, note):
    # Compare-and-set also protects against a changed review between inference and this write.
    return store.conn.execute("""
        UPDATE review_result r SET decision=jsonb_set(r.decision,'{insight}',%s)
        WHERE (r.source_id,r.source_version,r.target_id,r.target_version,r.profile_policy,r.review_policy)
            =(%s,%s,%s,%s,%s,%s) AND r.decision=%s AND EXISTS (
            SELECT 1 FROM review_progress c WHERE c.post_id=r.source_id AND c.version=r.source_version
            AND c.profile_policy=r.profile_policy AND c.review_policy=r.review_policy
            AND c.targets->>r.target_id=r.target_version)
        """, (Jsonb(note), *key, store.profile_policy, store.review_policy, Jsonb(decision))).rowcount


def enrich(archive, store, *, limit=8, post_ids=(), kinds=(), generate=write_notes, persist=update_insight,
           repair_when_idle=False):
    if limit < 1:
        raise ValueError("A positive pair limit is required")
    pending = candidates(archive, store, set(post_ids), set(kinds))
    counts = {"examined": 0, "written": 0, "insufficient": 0}
    while counts["examined"] < limit:
        batch = list(islice(pending, min(6, limit - counts["examined"])))
        if not batch:
            break
        materials = [material for _, _, material in batch]
        ids = [(pair["source_id"], pair["target_id"]) for pair in materials]
        answers = by_identity(generate(materials), ("source_id", "target_id"), ids)
        notes = []
        for _, _, pair in batch:
            value = answers[pair["source_id"], pair["target_id"]]["insight"]
            if not isinstance(value, str):
                raise ValueError("Invalid model response structure")
            # Keep the approved analysis when a single headline is unsupported or duplicative.
            notes.append(reading_insight(value, pair["reason"],
                                         evidence=(pair["source"]["evidence"], pair["target"]["evidence"])))
        with store.lock():
            _, versions = directory(archive)
            for (key, decision, _), note in zip(batch, notes, strict=True):
                src, sv, dst, dv = key
                if versions.get(src) == sv and versions.get(dst) == dv and persist(store, key, decision, note):
                    counts["written" if note else "insufficient"] += 1
            store.publish(archive, versions)
        counts["examined"] += len(batch)
    if not counts["examined"] and repair_when_idle:
        # A previous process may have saved its last note just before stopping at publication.
        with store.lock():
            store.publish(archive, directory(archive)[1])
    return counts


def historical_batch(archive, *, limit=24):
    with open_store() as writer:
        return enrich(archive, writer, limit=limit)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    parser.add_argument("--post-id", action="append", default=[], help="article on either side; repeatable")
    parser.add_argument("--kind", action="append", default=[], choices=KINDS, help="relation type; repeatable")
    parser.add_argument("--limit", type=int, default=8, help="maximum pairs for this run")
    args = parser.parse_args()
    with open_store() as writer:
        print(json.dumps(enrich(args.archive, writer, limit=args.limit, post_ids=args.post_id, kinds=args.kind,
                                repair_when_idle=True)))
