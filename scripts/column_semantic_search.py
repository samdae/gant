"""Loopback multilingual E5 evidence search for the published column archive."""
from argparse import ArgumentParser
from contextlib import contextmanager
from datetime import datetime
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import threading
import time
import unicodedata
from uuid import uuid4
from zipfile import BadZipFile


MODEL = "intfloat/multilingual-e5-base"
REVISION = "835193815a3936a24a0ee7dc9e3d48c1fbb19c55"
CACHE_VERSION = REVISION + "-allbody256-v1"
DEFAULT_ARCHIVE = Path(__file__).resolve().parents[2] / "TradingAgents-research-data/mer-blog/archive"
DEFAULT_MODEL = Path.home() / ".cache/huggingface/hub/models--intfloat--multilingual-e5-base/snapshots" / REVISION
DIMENSIONS = 768
MAX_TOKENS = 256
OVERLAP = 24
NORM_EPSILON = 1e-12


class Encoder:
    def __init__(self, model_path):
        import torch
        from transformers import AutoModel, AutoTokenizer

        torch.set_num_threads(3)
        if torch.get_num_interop_threads() != 1:
            torch.set_num_interop_threads(1)
        self.torch = torch
        self.tokenizer = AutoTokenizer.from_pretrained(model_path, local_files_only=True, use_fast=True)
        self.model = AutoModel.from_pretrained(model_path, local_files_only=True).eval()
        if torch.cuda.is_available():
            self.device = "cuda"
            self.model = self.model.half().to(self.device)
            self.batch_size = 24
        else:
            self.device = "cpu"
            self.model = torch.ao.quantization.quantize_dynamic(self.model, {torch.nn.Linear}, dtype=torch.qint8, inplace=True)
            self.batch_size = 4
        self.condition = threading.Condition()
        self.busy = False
        self.waiting_queries = 0

    def tokens(self, text):
        return self.tokenizer.encode(text, add_special_tokens=False, verbose=False)

    def passages(self, record):
        title = record["title"].strip()
        prefix = self.tokens("passage: " + title)[:72]
        summary = record.get("summary_ko") or record.get("preview") or ""
        body = (record.get("text") or "").strip()
        snippets = [self.tokenizer.build_inputs_with_special_tokens(
            (prefix + self.tokens("\n" + summary))[:MAX_TOKENS - 2])]
        if body:
            tokens = self.tokens(body)
            width = MAX_TOKENS - len(prefix) - 2
            for start in range(0, len(tokens), width - OVERLAP):
                snippets.append(self.tokenizer.build_inputs_with_special_tokens(prefix + tokens[start:start + width]))
                if start + width >= len(tokens):
                    break
        return snippets

    @contextmanager
    def device_slot(self, query):
        # Release the device between index microbatches and admit waiting readers first.
        with self.condition:
            if query:
                self.waiting_queries += 1
            try:
                self.condition.wait_for(lambda: not self.busy and (query or not self.waiting_queries))
                self.busy = True
            finally:
                if query:
                    self.waiting_queries -= 1
        try:
            yield
        finally:
            with self.condition:
                self.busy = False
                self.condition.notify_all()

    def encode(self, batch, query=False):
        with self.device_slot(query), self.torch.inference_mode():
            torch = self.torch
            inputs = self.tokenizer.pad({"input_ids": batch}, padding=True, return_attention_mask=True,
                                        return_tensors="pt", verbose=False).to(self.device)
            states = self.model(**inputs).last_hidden_state.float()
            mask = inputs["attention_mask"].unsqueeze(-1)
            mean = (states * mask).sum(dim=1) / mask.sum(dim=1)
            return torch.nn.functional.normalize(mean, dim=1, eps=NORM_EPSILON).cpu().numpy()

    def encode_records(self, records):
        import numpy as np
        articles = [self.passages(record) for record in records]
        passages = [p for article in articles for p in article]
        order = sorted(range(len(passages)), key=lambda i: len(passages[i]))
        vectors = np.empty((len(passages), DIMENSIONS), dtype=np.float16)
        for i in range(0, len(order), self.batch_size):
            locations = order[i:i + self.batch_size]
            vectors[locations] = self.encode([passages[j] for j in locations])
        return np.split(vectors, np.cumsum([len(a) for a in articles[:-1]]))

    @lru_cache(maxsize=128)
    def query(self, text):
        tokens = self.tokens("query: " + text)[:MAX_TOKENS - 2]
        return self.encode([self.tokenizer.build_inputs_with_special_tokens(tokens)], query=True)[0]


def cached(path, version):
    import numpy as np
    try:
        with np.load(path, allow_pickle=False) as data:
            if str(data["version"]) == version:
                vectors = data["vectors"]
                if (vectors.ndim == 2 and vectors.shape[1] == DIMENSIONS and vectors.shape[0]
                        and vectors.dtype == np.float16 and np.isfinite(vectors).all()):
                    return vectors
    except (ValueError, OSError, KeyError, EOFError, BadZipFile):
        pass
    return None


def store_vectors(path, version, vectors):
    import numpy as np
    temp = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        with temp.open("wb") as handle:
            np.savez(handle, version=version, vectors=vectors)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def search_vectors(snapshot, query, limit, earlier_than=None):
    import numpy as np
    ids, versions, starts, matrix = snapshot[:4]
    if not ids:
        return []
    scores = np.maximum.reduceat(matrix @ query, starts)
    eligible = np.arange(len(scores)) if earlier_than is None else np.flatnonzero(snapshot[4] < earlier_than)
    if not len(eligible):
        return []
    scoped = scores[eligible]
    cutoff = max(.795, float(np.median(scoped)) + .038, float(scoped.max()) - .029)
    eligible = eligible[scoped >= cutoff]
    ordered = eligible[np.argsort(-scores[eligible], kind="stable")[:limit]]
    hits = []
    for i in ordered:
        hit = {"post_id": ids[i], "source_version": versions[i], "score": float(scores[i])}
        if earlier_than is not None:
            start = starts[i]
            end = starts[i + 1] if i + 1 < len(starts) else len(matrix)
            hit["passage_index"] = int((matrix[start:end] @ query).argmax())
            hit["passage_count"] = int(end - start)
        hits.append(hit)
    return hits


class SearchArchive:
    def __init__(self, archive):
        self.archive = archive
        self.cache = archive / "semantic" / CACHE_VERSION
        self.cache.mkdir(parents=True, exist_ok=True)
        self.snapshot = None
        self.encoder = None
        self.status = dict(model=MODEL, revision=REVISION, phase="loading", indexed=0, total=0, remaining=0)

    def report(self, **changes):
        self.status = dict(self.status, **changes)

    def expose(self, entries, total, dates):
        import numpy as np
        ids = list(entries)
        versions = [entry[0] for entry in entries.values()]
        vectors = [entry[1] for entry in entries.values()]
        starts = np.cumsum([0] + [len(v) for v in vectors[:-1]], dtype=np.intp)
        matrix = (np.concatenate(vectors).astype(np.float32) if vectors
                  else np.empty((0, DIMENSIONS), dtype=np.float32))
        self.snapshot = ids, versions, starts, matrix, np.array([dates[pid] for pid in ids])
        self.report(indexed=len(ids), total=total, remaining=total - len(ids), passages=len(matrix))

    def refresh(self):
        index = json.loads((self.archive / "index.json").read_text(encoding="utf-8"))
        entries, missing, seen = {}, [], set()
        rows = index["posts"]
        dates = {r["post_id"]: datetime.fromisoformat(r["published_at"]).timestamp()
                 if r.get("published_at") else float("nan") for r in rows}
        if len(rows) != index["total"]:
            raise ValueError("Archive index count mismatch")
        for row in rows:
            pid, version = row["post_id"], row["content_sha256"]
            if (pid in seen or not re.fullmatch(r"[0-9]{1,20}", pid)
                    or not re.fullmatch(r"[0-9a-f]{64}", version)):
                raise ValueError("Invalid archive index entry")
            seen.add(pid)
            vec = cached(self.cache / f"{pid}.npz", version)
            if vec is None:
                missing.append((pid, version))
            else:
                entries[pid] = version, vec
        self.expose(entries, len(rows), dates)
        self.report(phase="indexing" if missing else "ready", error=None)
        last_view = time.monotonic()
        for start in range(0, len(missing), 12):
            group = missing[start:start + 12]
            records = []
            for pid, version in group:
                rec = json.loads((self.archive / "posts" / f"{pid}.json").read_text(encoding="utf-8"))
                if rec["post_id"] != pid or rec["content_sha256"] != version:
                    raise ValueError("Source changed during archive refresh")
                records.append(rec)
            for (pid, version), vec in zip(group, self.encoder.encode_records(records), strict=True):
                store_vectors(self.cache / f"{pid}.npz", version, vec)
                entries[pid] = version, vec
            if not self.snapshot[0] or time.monotonic() - last_view >= 8:
                self.expose(entries, len(rows), dates)
                last_view = time.monotonic()
        if missing:
            self.expose(entries, len(rows), dates)
        self.report(phase="ready", error=None)

    def watch(self, model_path):
        while self.encoder is None:
            try:
                self.encoder = Encoder(model_path)
                if self.encoder.device == "cuda":
                    # Cache and query vectors must come from the same numerical backend.
                    self.cache = self.archive / "semantic" / CACHE_VERSION / "cuda-fp16"
                    self.cache.mkdir(parents=True, exist_ok=True)
                self.report(device=self.encoder.device)
            except Exception as exc:
                self.report(phase="error", error=f"{type(exc).__name__}: {str(exc)[:240]}")
                time.sleep(30)
        fingerprint = None
        while True:
            try:
                stat = (self.archive / "index.json").stat()
                key = stat.st_mtime_ns, stat.st_size
                if key != fingerprint:
                    self.refresh()
                    fingerprint = key
            except Exception as exc:
                self.report(phase="error", error=f"{type(exc).__name__}: {str(exc)[:240]}")
            time.sleep(15)

    def search(self, query, limit, before=None):
        query = " ".join(unicodedata.normalize("NFKC", query).split())
        terms = "".join(letter for letter in query.casefold() if letter.isalnum())
        if not terms or (len(terms) >= 5 and len(set(terms)) == 1):
            return {"model": MODEL, "hits": []}
        snapshot = self.snapshot
        if self.encoder is None or snapshot is None or not snapshot[0]:
            raise RuntimeError("Semantic index is warming up")
        if before:
            pid, version = before
            if self.status["phase"] != "ready" or pid not in snapshot[0]:
                raise RuntimeError("Versioned index is warming up")
            location = snapshot[0].index(pid)
            if snapshot[1][location] != version:
                raise RuntimeError("Source revision not yet indexed")
            hits = search_vectors(snapshot, self.encoder.query(query), limit, snapshot[4][location])
            return {"model": MODEL, "before_post_id": pid, "before_version": version, "hits": hits}
        return {"model": MODEL, "hits": search_vectors(snapshot, self.encoder.query(query), limit)}


class LimitedServer(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 8

    def __init__(self, endpoint, archive):
        self.archive = archive
        self.slots = threading.BoundedSemaphore(8)
        super().__init__(endpoint, Handler)

    def process_request(self, request, address):
        request.settimeout(5)
        if not self.slots.acquire(blocking=False):
            try:
                request.sendall(b"HTTP/1.0 503 Service Unavailable\r\nContent-Length: 0\r\n\r\n")
            finally:
                self.shutdown_request(request)
            return
        super().process_request(request, address)

    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request, address)
        finally:
            self.slots.release()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def respond(self, code, obj):
        payload = json.dumps(obj, ensure_ascii=False, allow_nan=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        if self.path == "/ready":
            self.respond(200, self.server.archive.status)
        else:
            self.respond(404, {"error": "unknown route"})

    def do_POST(self):
        if self.path != "/search":
            return self.respond(404, {"error": "unknown route"})
        if self.headers.get("Origin") or self.headers.get_content_type() != "application/json":
            return self.respond(403, {"error": "local JSON clients only"})
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 1 <= length <= 4096:
                raise ValueError()
            args = json.loads(self.rfile.read(length))
            query, limit = args["query"].strip(), args.get("limit", 24)
            before = None
            if "before_post_id" in args or "before_version" in args:
                pid, version = args["before_post_id"], args["before_version"]
                if not re.fullmatch(r"[0-9]{1,20}", pid) or not re.fullmatch(r"[a-f0-9]{64}", version):
                    raise ValueError()
                before = (pid, version)
            if not 1 <= len(query) <= 200 or type(limit) is not int or not 1 <= limit <= 64:
                raise ValueError()
        except (ValueError, TypeError, AttributeError, KeyError):
            return self.respond(400, {"error": "invalid search"})
        try:
            result = self.server.archive.search(query, limit, before)
        except RuntimeError:
            return self.respond(503, {"error": "semantic search temporarily unavailable"})
        self.respond(200, result)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=DEFAULT_ARCHIVE)
    parser.add_argument("--model-path", type=Path, default=DEFAULT_MODEL)
    parser.add_argument("--port", type=int, default=18743)
    args = parser.parse_args()
    for key in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS"):
        os.environ[key] = "1"
    os.environ["TOKENIZERS_PARALLELISM"] = "false"
    os.environ["HF_HUB_OFFLINE"] = "1"
    archive = SearchArchive(args.archive)
    with LimitedServer(("127.0.0.1", args.port), archive) as http:
        threading.Thread(target=archive.watch, args=(args.model_path,), daemon=True).start()
        http.serve_forever()


if __name__ == "__main__":
    main()
