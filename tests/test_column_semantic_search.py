"""Exercise the index lifecycle and API without downloading an embedding model."""
import hashlib
import http.client
import importlib.util
import json
from pathlib import Path
import threading

import numpy as np


path = Path(__file__).resolve().parents[1] / "scripts/column_semantic_search.py"
spec = importlib.util.spec_from_file_location("column_semantic_search", path)
search = importlib.util.module_from_spec(spec)
spec.loader.exec_module(search)


def test_passages_keep_the_tail_and_use_a_bounded_model_sequence():
    class Tokenizer:
        def encode(self, text, **kwargs):
            return [int(word) if word.isdigit() else 5 for word in text.split()]

        def build_inputs_with_special_tokens(self, ids):
            return [0, *ids, 2]

    encoder = object.__new__(search.Encoder)
    encoder.tokenizer = Tokenizer()
    body = list(range(100, 5100))
    passages = encoder.passages({"title": "긴 경제 글", "text": " ".join(map(str, body))})
    assert len(passages) > 12 and all(len(p) <= search.MAX_TOKENS for p in passages)
    assert set(body).issubset({v for p in passages for v in p})
    assert body[-1] in passages[-1]
    short = encoder.passages({"title": "공개 제목", "preview": "간단한 공개 미리보기"})
    assert len(short) == 1 and len(short[0]) > 5


def test_only_current_public_source_versions_are_scored_and_rebuilt(tmp_path):
    class FakeEncoder:
        def __init__(self):
            self.seen = []

        def encode_records(self, records):
            self.seen.extend(r["post_id"] for r in records)
            groups = []
            for r in records:
                vectors = np.zeros((2, search.DIMENSIONS), dtype=np.float16)
                # The second evidence passage carries a relevant term for a single document.
                vectors[1, 0] = .93 if r["post_id"] == "3" else .70
                groups.append(vectors)
            return groups

        def query(self, text):
            result = np.zeros(search.DIMENSIONS, dtype=np.float32)
            result[0] = 1
            return result

    def publish(items):
        (tmp_path / "posts").mkdir(exist_ok=True)
        index = []
        for pid, value in items:
            version = hashlib.sha256(value.encode()).hexdigest()
            record = dict(post_id=pid, content_sha256=version, title=value)
            (tmp_path / "posts" / f"{pid}.json").write_text(json.dumps(record), encoding="utf8")
            index.append(record)
        (tmp_path / "index.json").write_text(json.dumps({"posts": index, "total": len(index)}), encoding="utf8")
        return index

    docs = [("1", "one"), ("2", "two"), ("3", "three"), ("4", "four")]
    first = publish(docs)
    engine = search.SearchArchive(tmp_path)
    engine.encoder = FakeEncoder()
    engine.refresh()
    assert engine.status["phase"] == "ready" and engine.status["passages"] == 8
    hits = engine.search("실수요", 10)["hits"]
    assert len(hits) == 1 and hits[0]["post_id"] == "3" and hits[0]["source_version"] == first[2]["content_sha256"]
    assert engine.search("!!!!", 10)["hits"] == []
    assert engine.search("z" * 16, 10)["hits"] == []
    assert engine.search("QQQ", 10)["hits"]
    # A fresh process can answer from disk and indexes only a revised / new post.
    second = publish(docs[1:-1] + [("4", "updated"), ("5", "new")])
    reopened = search.SearchArchive(tmp_path)
    reopened.encoder = FakeEncoder()
    reopened.refresh()
    assert reopened.encoder.seen == ["4", "5"]
    assert reopened.snapshot[0] == [r["post_id"] for r in second]
    assert reopened.status["remaining"] == 0
    reopened.refresh()
    assert reopened.encoder.seen == ["4", "5"]


def test_http_contract_checks_limits_origin_and_readiness(tmp_path):
    engine = search.SearchArchive(tmp_path)
    server = search.LimitedServer(("127.0.0.1", 0), engine)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        conn = http.client.HTTPConnection("127.0.0.1", server.server_port)
        for url, body, extra, expected in [
            ("/other", "{}", {}, 404),
            ("/search", "{}", {"Origin": "https://example.com"}, 403),
            ("/search", json.dumps({"query": "q", "limit": 4000}), {}, 400),
            ("/search", json.dumps({"query": "q" * 201}), {}, 400),
            ("/search", json.dumps({"query": "q", "limit": 24}), {}, 503),
        ]:
            conn.request("POST", url, body=body, headers={"Content-Type": "application/json", **extra})
            response = conn.getresponse()
            assert response.status == expected
            response.read()
        conn.request("GET", "/ready")
        response = conn.getresponse()
        assert json.loads(response.read())["model"] == search.MODEL
        conn.close()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(2)


def test_scoped_search_filters_same_day_and_future_before_ranking():
    scores = np.array([[.94], [.79], [.99], [.98], [1.0]], dtype=np.float32)
    ids = ["older", "noise", "equal", "future", "other"]
    snapshot = (ids, ["v"] * len(ids), np.arange(len(ids)), scores, np.array([1., 2., 3., 4., 5.]))
    hits = search.search_vectors(snapshot, np.array([1.], dtype=np.float32), limit=1, earlier_than=3.)
    assert [(row["post_id"], row["passage_index"], row["passage_count"]) for row in hits] == [("older", 0, 1)]
    assert search.search_vectors(snapshot, np.array([1.], dtype=np.float32), limit=1, earlier_than=1.) == []
