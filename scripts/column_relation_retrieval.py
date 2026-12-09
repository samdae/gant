"""Question-balanced retrieval over the archive's published evidence, without tag or author-link gates."""
from collections import Counter
from contextlib import closing
from datetime import datetime
import json
from pathlib import Path
import re
import sqlite3
import threading
from time import sleep
import unicodedata
from urllib.error import HTTPError
from urllib.request import Request, urlopen


WORDS = re.compile(r"[가-힣]+|[a-z0-9]+")
PARTICLES = ("으로부터", "에서는", "으로서", "으로는", "에게서", "에서", "으로", "까지", "부터", "에게",
             "처럼", "보다", "에도", "에는", "이나", "은", "는", "이", "가", "을", "를", "에", "의", "와", "과", "도")
STOP = set("그리고 결과 관계 경우 과거 기사 글 때문 때문인가 무엇 어떤 어떻게 왜 있는 있는가 있었나 것이 것은 통해 사례 영향 주었나".split())
ALIASES = {"boj": "일본은행", "fed": "연준", "jpy": "엔화", "usd": "달러", "nvda": "엔비디아",
           "nvidia": "엔비디아", "tsla": "테슬라", "googl": "구글", "google": "구글"}
ID = re.compile(r"[1-9][0-9]{0,19}")
VERSION = re.compile(r"[a-f0-9]{64}")
LICENSE = re.compile(r"https://creativecommons\.org/licenses/by(?:-(?:nc-nd|nc-sa|nc|nd|sa))?/\d\.\d/(?:[a-z]{2}/)?\Z")
QUERY_SLOTS = threading.BoundedSemaphore(2)


def tokens(text):
    words = WORDS.findall(unicodedata.normalize("NFKC", text).casefold())
    result = []
    for word in words:
        for suffix in PARTICLES:
            if len(word) > len(suffix) + 1 and word.endswith(suffix):
                word = word[:-len(suffix)]
                break
        if word not in STOP and not (word.isdecimal() and len(word) == 1):
            result.append(word)
            if word in ALIASES:
                result.append(ALIASES[word])
    return result


def evidence_text(doc):
    if doc.get("content_status") == "licensed_text" and LICENSE.fullmatch(doc.get("license_url") or ""):
        return doc.get("text") or ""
    return doc.get("summary_ko") or doc.get("preview") or ""


def semantic(query, source):
    payload = {"query": query[:200], "limit": 24, "before_post_id": source["post_id"],
               "before_version": source["content_sha256"]}
    request = Request("http://127.0.0.1:18743/search", data=json.dumps(payload).encode(),
                      headers={"Content-Type": "application/json"}, method="POST")
    # The semantic service picks up a newly published index asynchronously.
    delays = iter((5, 10, 15, 30))
    while True:
        try:
            with QUERY_SLOTS, urlopen(request, timeout=15) as response:
                result = json.load(response)
            break
        except HTTPError as error:
            delay = next(delays, None)
            if error.code != 503 or delay is None:
                raise
            error.close()
        sleep(delay)
    if (result.get("model") != "intfloat/multilingual-e5-base" or not isinstance(result.get("hits"), list)
            or result.get("before_post_id") != payload["before_post_id"]
            or result.get("before_version") != payload["before_version"]):
        raise RuntimeError("Versioned semantic search unavailable; retry this article")
    return result["hits"]


def passage(body, keywords, match, width=1500):
    if len(body) <= width:
        return body
    words = set(keywords)
    # Rank actual contiguous character windows; return the original unmodified passage for quotation checks.
    starts = list(range(0, len(body) - width, width // 2)) + [len(body) - width]
    preferred = 0
    if match and match.get("passage_index", 0) > 0:
        # The embedding archive splits by tokens. Use its winning chunk to break ties for long articles.
        fraction = (match["passage_index"] - .5) / max(1, match["passage_count"] - 1)
        preferred = max(0, min(len(body) - width, round(fraction * len(body) - width / 2)))
        starts.append(preferred)
    def score(start):
        overlap = words.intersection(tokens(body[start:start + width]))
        return len(overlap) + (1.5 if match and start == preferred else 0), -abs(start - preferred)
    best = max(starts, key=score)
    return body[best:best + width]


class CandidateIndex:
    def __init__(self, archive: Path, rows: list, *, semantic_search=semantic):
        self.archive = Path(archive)
        self.rows = {row["post_id"]: row for row in rows}
        if len(rows) != len(self.rows) or any(not ID.fullmatch(pid) or not VERSION.fullmatch(row["content_sha256"])
                                              for pid, row in self.rows.items()):
            raise ValueError("Invalid relation search inventory")
        self.dates = {pid: datetime.fromisoformat(row["published_at"]).timestamp() for pid, row in self.rows.items()}
        self.earliest = min(self.dates.values(), default=0)
        self.semantic_search = semantic_search
        cache = self.archive / "semantic"
        cache.mkdir(parents=True, exist_ok=True)
        self.path = cache / "relation-terms-v1.sqlite3"
        self.refresh()

    def document(self, pid):
        doc = json.loads((self.archive / "posts" / (pid + ".json")).read_text(encoding="utf-8-sig"))
        if doc.get("post_id") != pid or doc.get("content_sha256") != self.rows[pid]["content_sha256"]:
            raise ValueError("Candidate changed during retrieval")
        return doc

    def refresh(self):
        # The private FTS5 cache is a derived BM25 index, not relation storage. Daily runs read
        # changed documents only. The publication cutoff is applied in SQL before LIMIT.
        with closing(sqlite3.connect(self.path, timeout=20)) as db, db:
            db.execute("CREATE TABLE IF NOT EXISTS catalog (id TEXT UNIQUE NOT NULL,version TEXT NOT NULL,at REAL NOT NULL)")
            db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS terms USING fts5(title,body)")
            known = {pid: (rowid, version, at) for rowid, pid, version, at in db.execute(
                "SELECT rowid,id,version,at FROM catalog")}
            for pid, (rowid, version, at) in known.items():
                row = self.rows.get(pid)
                if not row or (row["content_sha256"], self.dates[pid]) != (version, at):
                    db.execute("DELETE FROM terms WHERE rowid=?", (rowid,))
                    db.execute("DELETE FROM catalog WHERE rowid=?", (rowid,))
            for pid, row in self.rows.items():
                if known.get(pid, (None, None, None))[1:] == (row["content_sha256"], self.dates[pid]):
                    continue
                doc = self.document(pid)
                rid = db.execute("INSERT INTO catalog(id,version,at) VALUES(?,?,?)",
                                 (pid, row["content_sha256"], self.dates[pid])).lastrowid
                db.execute("INSERT INTO terms(rowid,title,body) VALUES(?,?,?)",
                           (rid, " ".join(tokens(row["title"])), " ".join(tokens(evidence_text(doc)))))

    def find(self, source_id, questions, limit=5):
        if self.dates[source_id] <= self.earliest or not questions or limit <= 0:
            return []
        ranked = []
        with closing(sqlite3.connect(self.path, timeout=20)) as db:
            for item in questions[:2]:
                question = item if isinstance(item, str) else item["question"]
                hints = [] if isinstance(item, str) else item.get("keywords") or []
                if isinstance(hints, str):
                    hints = [hints]
                # BM25 receives the analyst's entities/conditions; question prose goes to E5.
                # Mixing generic interrogative endings into the lexical query crowds out specific evidence.
                query_words = list(dict.fromkeys(tokens(" ".join(hints)) or tokens(question)))[:30]
                text_hits = []
                if query_words:
                    expr = " OR ".join('"' + word + '"' for word in query_words)
                    text_hits = [r[0] for r in db.execute(
                        "SELECT catalog.id FROM terms JOIN catalog ON catalog.rowid=terms.rowid WHERE terms MATCH ? "
                        "AND catalog.at<? ORDER BY bm25(terms,4.0,1.0),catalog.id LIMIT 24", (expr, self.dates[source_id]))]
                hits = self.semantic_search(question, self.rows[source_id])
                dense = {}
                for hit in hits:
                    pid = hit["post_id"]
                    if (pid in self.rows and self.dates[pid] < self.dates[source_id]
                            and self.rows[pid]["content_sha256"] == hit["source_version"]):
                        dense[pid] = hit
                votes = Counter()
                for channel in (text_hits, dense):
                    for rank, pid in enumerate(channel):
                        votes[pid] += 1 / (12 + rank)
                ranked.append((question, query_words, dense, iter(sorted(votes, key=lambda pid: (-votes[pid], pid)))))
        # Give each question one candidate before filling further slots; never require shared tags.
        selected, seen = [], set()
        while len(selected) < min(limit, 5):
            previous = len(selected)
            for question, words, dense, order in ranked:
                for pid in order:
                    if pid in seen:
                        continue
                    seen.add(pid)
                    body = evidence_text(self.document(pid))
                    if body:
                        selected.append({"post_id": pid, "question": question, "passage": passage(body, words, dense.get(pid))})
                        break
                if len(selected) == min(limit, 5):
                    break
            if len(selected) == previous:
                break
        return selected
