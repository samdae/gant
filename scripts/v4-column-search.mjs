// Combine Korean full-text BM25, the multilingual E5 service, and the recorded article-link graph.
// Build postings off the HTTP event loop so the daily edition remains responsive.
import { readFile } from "node:fs/promises";
import { join } from "node:path";
import { parentPort, workerData } from "node:worker_threads";
import { readContent } from "./v4-columns.mjs";

const tails = [
  "으로부터",
  "에서는",
  "으로서",
  "으로는",
  "에게서",
  "에서",
  "으로",
  "까지",
  "부터",
  "에게",
  "처럼",
  "보다",
  "에도",
  "에는",
  "이나",
  "은",
  "는",
  "이",
  "가",
  "을",
  "를",
  "에",
  "의",
  "와",
  "과",
  "도",
];
const stop = new Set(
  "것 것들 수 이 그 등 때 한 줄 점 듯 있다 있는 하는 있어 이다 하는데 그리고 그동안 그중 이번 대한 위해 관련 경우 정리 글 생각 지금".split(
    " ",
  ),
);
const aliases = {
  nvda: "엔비디아",
  nvidia: "엔비디아",
  googl: "구글",
  goog: "구글",
  google: "구글",
  tsla: "테슬라",
  amzn: "아마존",
  pltr: "팔란티어",
  boj: "일본은행",
  tsmc: "대만반도체",
  fed: "연준",
  fomc: "연방공개시장위원회",
  usd: "달러",
  jpy: "엔화",
};
const norm = (text) => text.normalize("NFKC").toLowerCase();
function tokens(text) {
  const output = [];
  for (let token of norm(text).match(/[가-힣]+|[a-z0-9]+/gu) || []) {
    if (/^[가-힣]/u.test(token)) {
      const ending = tails.find((t) => token.length > t.length + 1 && token.endsWith(t));
      if (ending) token = token.slice(0, -ending.length);
    }
    if (!stop.has(token) && !/^\d$/u.test(token)) output.push(token);
  }
  return output;
}

async function build({ root, rows }) {
  const docs = [],
    inv = new Map(),
    lengths = [];
  for (let start = 0; start < rows.length; start += 32) {
    const batch = await Promise.all(
      rows.slice(start, start + 32).map(async (row) => {
        const raw = JSON.parse(await readFile(join(root, "posts", row.post_id + ".json"), "utf8"));
        // The collector replaces individual records before publishing a new complete directory.
        // Keep the previous snapshot searchable without using fields from an unpublished revision.
        if (raw.content_sha256 !== row.content_sha256) return [row, "", "", ""];
        const allowed = readContent(raw, row);
        return [row, allowed.text || "", allowed.summary_ko || "", allowed.preview || ""];
      }),
    );
    for (const [row, text, summary, preview] of batch) {
      const counts = new Map();
      let length = 0;
      for (const [field, weight] of [
        [row.title, 4],
        [summary, 2],
        [preview, 1],
        [text, 1],
      ]) {
        for (const term of tokens(field)) {
          counts.set(term, (counts.get(term) || 0) + weight);
          length += weight;
        }
      }
      const idx = docs.length;
      for (const [term, count] of counts) {
        if (!inv.has(term)) inv.set(term, []);
        inv.get(term).push(idx, count);
      }
      lengths.push(length);
      docs.push({ id: row.post_id, title: norm(row.title) });
    }
  }
  const n = docs.length,
    avg = Math.max(1, lengths.reduce((a, b) => a + b, 0) / n);
  function idf(postings) {
    return Math.log(1 + (n - postings.length / 2 + 0.5) / (postings.length / 2 + 0.5));
  }
  const positions = new Map(docs.map((d, i) => [d.id, i]));
  function search(raw, hits, links) {
    const q = norm(raw),
      terms = new Set(tokens(q)),
      lexical = new Float64Array(n);
    for (const term of [...terms]) if (aliases[term]) terms.add(aliases[term]);
    for (const term of terms) {
      const postings = inv.get(term);
      if (!postings) continue;
      const rarity = idf(postings);
      for (let i = 0; i < postings.length; i += 2) {
        const doc = postings[i],
          tf = postings[i + 1];
        lexical[doc] += (rarity * tf * 2.2) / (tf + 1.2 * (0.25 + (0.75 * lengths[doc]) / avg));
      }
    }
    for (let i = 0; i < n; i++) if (docs[i].title.includes(q)) lexical[i] += 10;
    const lexicalRank = docs
      .map((_, i) => i)
      .filter((i) => lexical[i] > 0)
      .sort((a, b) => lexical[b] - lexical[a]);
    const scores = new Map();
    const channels = new Map();
    function vote(list, weight, channel) {
      for (const [rank, i] of list.entries()) {
        scores.set(i, (scores.get(i) || 0) + weight / (18 + rank + 1));
        if (!channels.has(i)) channels.set(i, []);
        channels.get(i).push(channel);
      }
    }
    vote(lexicalRank, 1, "키워드");
    if (hits !== null) {
      vote(
        hits.map((h) => positions.get(h.post_id)),
        1,
        "의미",
      );
    }
    const neighbors = new Map(),
      top = lexicalRank.slice(0, 4);
    for (const anchor of top) {
      if (lexical[anchor] < Math.max(1.6, lexical[top[0]] * 0.58)) continue;
      for (const target of links.get(docs[anchor].id) || []) {
        const i = positions.get(target);
        if (i === undefined || top.includes(i)) continue;
        neighbors.set(i, Math.max(neighbors.get(i) || 0, lexical[anchor]));
      }
    }
    vote(
      [...neighbors]
        .sort((a, b) => b[1] - a[1])
        .slice(0, 12)
        .map(([i]) => i),
      0.35,
      "그래프",
    );
    return [...scores.keys()]
      .sort((a, b) => scores.get(b) - scores.get(a) || a - b)
      .map((i) => ({ id: docs[i].id, channels: channels.get(i) }));
  }
  return search;
}

const find = await build(workerData);
const cache = new Map();
let links = new Map(workerData.graph);
parentPort.on("message", ({ id, query, hits, graph }) => {
  if (graph) {
    links = new Map(graph);
    cache.clear();
    return;
  }
  const key = JSON.stringify([query, hits?.map((h) => [h.post_id, h.score]) ?? null]);
  let matches = cache.get(key);
  if (!matches) {
    matches = find(query, hits, links);
    if (cache.size >= 96) cache.delete(cache.keys().next().value);
    cache.set(key, matches);
  }
  parentPort.postMessage({ id, matches });
});
