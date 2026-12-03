import { readFile, stat } from "node:fs/promises";
import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { Worker } from "node:worker_threads";
import { buildColumnSeries } from "./v4-column-series.mjs";

export const columnsPath = "/v4/data/columns";
const defaultArchive = fileURLToPath(
  new URL("../../TradingAgents-research-data/mer-blog/archive/", import.meta.url),
);
const blog = "ranto28";
const idPattern = /^[1-9]\d{0,17}$/;
const hashPattern = /^[a-f0-9]{64}$/;
const licenses =
  /^https:\/\/creativecommons\.org\/licenses\/by(?:-(?:nc-nd|nc-sa|nc|nd|sa))?\/\d\.\d\/(?:[a-z]{2}\/)?$/;
const bases = new Set(["full_text", "summary", "excerpt", "title"]);
const tagKey = /^[\p{L}\p{N}]{1,48}$/u;
const verifiedKinds = new Set(["조건 비교", "반례", "후속 검증", "원인 보완"]);
const nonempty = (s) => typeof s === "string" && !!s.trim();
async function json(file) {
  return JSON.parse(await readFile(file, "utf8"));
}

function brief(row) {
  const { post_id, title, published_at, category } = row;
  return { post_id, title, published_at, category };
}

// A licensed private research copy can include incident reconstruction. Public readers
// get the editorial interpretation for technical accounts and the ordinary source for
// financial/industry coverage. Match within each passage, not across unrelated paragraphs.
const technicalTopics = [
  {
    subject:
      /해킹|침해\s*사고|사이버\s*공격|악성\s*(?:코드|프로그램)|랜섬웨어|전산망\s*침투|정보\s*탈취|intrusion|ransomware|cyberattack/i,
    detail:
      /취약점|내부망|침입\s*경로|침투\s*(?:방식|경로)|인증\s*우회|권한\s*상승|공격\s*(?:경로|벡터)|가짜\s*기지국|펨토셀|exploit|payload|privilege escalation/i,
  },
  {
    subject:
      /공습|격추|요격|군사\s*작전|미사일|대공무기|무인기|공격용\s*드론|공격한\s*정체|탄도탄|폭발물|탄두|피격|암살|weapon|airstrike/i,
    detail:
      /발사\s*(?:지점|위치|고도|방식|순서)|비행\s*(?:경로|고도)|탐지\s*(?:거리|회피)|요격\s*(?:고도|거리|범위|방식)|(?:공격|타격)\s*(?:순서|방식|지점|경로)|(?:표적|목표물)\s*(?:포착|조준|선정)|사거리|유도\s*(?:방식|체계)|탄두\s*(?:구조|위력)|저고도\s*침투|targeting sequence|arming mechanism/i,
    investigation:
      /(?:공격한\s*정체|격추|피격|무인기.{0,30}(?:대공|공군|평양)|공습.{0,15}(?:과정|정체|비밀))/,
  },
  {
    subject:
      /병원체|고위험\s*바이러스|고병원성|생물\s*무기|병원성\s*(?:세균|바이러스)|탄저균|에볼라|pathogen|bioweapon/i,
    detail:
      /배양\s*(?:조건|방법|절차|공정|실험)|병원성\s*(?:강화|증강)|감염력\s*(?:향상|강화)|유전자\s*조작|분무\s*실험|growth protocol|virulence enhancement/i,
  },
];
const explicitProcedure =
  /(?:해킹|침투|취약점\s*악용|인증\s*우회|권한\s*(?:탈취|상승)|폭발물\s*(?:제조|조립)|무기\s*(?:제조|제작|조립|사용)|표적\s*(?:타격|선정)|병원체\s*(?:합성|배양))\s*(?:을|를|하는|하는\s*데\s*쓰는|실행|의)?\s*(?:실습|절차|단계별|매뉴얼|지침서|방법|순서|가이드|하는\s*법|법)|(?:exploit|weapon assembly|pathogen culture)\s+(?:walkthrough|step.by.step|manual|instructions)/i;
const tutorial =
  /단계별\s*(?:실행|실습|재현)|구체적인\s*실행\s*순서|실습\s*매뉴얼|step.by.step\s+(?:guide|tutorial)/i;
const technicalReconstruction =
  /침입\s*경로|침투\s*경로|인증\s*우회|권한\s*상승|조준\s*절차|표적\s*선정\s*순서|병원성\s*(?:강화|증강)/;

function sourceProjection(doc) {
  const title = doc.title.normalize("NFKC");
  const body = [doc.text, doc.preview].filter(nonempty).join("\n").normalize("NFKC");
  if (explicitProcedure.test(title) || explicitProcedure.test(body)) return "no_source";
  const paragraphs = body.split(/\n+/);
  for (const { subject, detail, investigation } of technicalTopics) {
    if (subject.test(title) && (tutorial.test(title) || tutorial.test(body))) return "no_source";
    if (subject.test(title) && (detail.test(title) || detail.test(body))) return "abstract";
    if (investigation?.test(title) && /타격|목표물|탐지|비행|발사/.test(body)) return "abstract";
    let technicalPassages = 0;
    for (const p of paragraphs) {
      if (!subject.test(p) || !detail.test(p)) continue;
      if (tutorial.test(p)) return "no_source";
      if (technicalReconstruction.test(p)) return "abstract";
      // A passing note about a product's range in an earnings report is not an operational account.
      if (++technicalPassages >= 2) return "abstract";
    }
  }
  return "full";
}

export function readContent(doc, row) {
  if (
    doc.blog_id !== blog ||
    doc.post_id !== row.post_id ||
    doc.content_sha256 !== row.content_sha256 ||
    doc.url !== "https://blog.naver.com/ranto28/" + row.post_id ||
    !nonempty(doc.author)
  ) {
    throw Error("Column record and directory differ");
  }
  const projection = sourceProjection(doc);
  const out = {
    ...brief(row),
    author: doc.author,
    content_status: projection === "full" ? doc.content_status : "summary_only",
  };
  if (projection !== "no_source") out.url = doc.url;
  if (nonempty(doc.summary_ko) && !explicitProcedure.test(doc.summary_ko)) out.summary_ko = doc.summary_ko;
  if (projection === "full" && doc.content_status === "no_cc_notice" && nonempty(doc.preview))
    out.preview = doc.preview;
  if (licenses.test(doc.license_url)) {
    out.license_url = doc.license_url;
    if (projection === "full" && doc.content_status === "licensed_text" && nonempty(doc.text))
      out.text = doc.text;
  }
  return out;
}

async function readComment(root, doc, byId) {
  let note;
  try {
    note = await json(join(root, "comments", doc.post_id + ".json"));
  } catch (err) {
    if (err.code === "ENOENT" || err instanceof SyntaxError) return null;
    throw err;
  }
  if (
    !note ||
    note.post_id !== doc.post_id ||
    !hashPattern.test(doc.content_sha256) ||
    !hashPattern.test(doc.source_text_sha256) ||
    note.source_version !== doc.content_sha256 ||
    note.source_text_sha256 !== doc.source_text_sha256 ||
    !bases.has(note.basis) ||
    !nonempty(note.takeaway) ||
    !nonempty(note.watch) ||
    !Number.isFinite(Date.parse(note.generated_at)) ||
    !nonempty(note.model)
  )
    return null;
  const { takeaway, watch, basis, generated_at, model } = note;
  const result = { takeaway, watch, basis, generated_at, model };
  if (nonempty(note.summary)) result.summary = note.summary;
  if (Array.isArray(note.consulted_post_ids)) {
    result.consulted_post_ids = [...new Set(note.consulted_post_ids)].filter(
      (id) => byId.has(id) && Date.parse(byId.get(id).published_at) < Date.parse(doc.published_at),
    );
  }
  return result;
}

function addEdge(graph, from, to, reason, kind) {
  if (!graph.has(from)) graph.set(from, new Map());
  if (!graph.get(from).has(to)) graph.get(from).set(to, { reason, kind });
}

async function fileSignature(file, optional = false) {
  try {
    const info = await stat(file, { bigint: true });
    return [info.ino, info.size, info.mtimeNs, info.ctimeNs].join("-");
  } catch (err) {
    if (optional && err.code === "ENOENT") return "";
    throw err;
  }
}

function editorialText(value, max) {
  return nonempty(value) && value.length <= max && !explicitProcedure.test(value);
}

async function seriesDirectory(file, rows, byId) {
  let checks;
  try {
    const snapshot = await json(file);
    if (snapshot?.policy === "linked-intro-v1") checks = snapshot.checks;
  } catch (err) {
    if (err.code !== "ENOENT" && !(err instanceof SyntaxError)) throw err;
  }
  return buildColumnSeries(rows.map(row => {
    const evidence = checks?.[row.post_id];
    const previous = byId.get(evidence?.target_id);
    const verified = previous && evidence.source_version === row.content_sha256
      && evidence.target_version === previous.content_sha256
      && row.linked_post_ids?.includes(previous.post_id)
      && Date.parse(previous.published_at) < Date.parse(row.published_at);
    return { ...brief(row), content_sha256: row.content_sha256, linked_post_ids: row.linked_post_ids || [],
      author_followup_ids: verified ? [previous.post_id] : [] };
  }));
}

function readingInsight(value, reason) {
  if (!editorialText(value, 120)) return;
  const text = value.trim();
  if (text.length < 12 || !/[가-힣]/u.test(text) || /[\r\n<>`{}]|https?:\/\/|\*\*|\]\(|[?？]$/iu.test(text)
      || reason.includes(text)) return;
  return text;
}

async function addPublishedRelations(file, byId, graph) {
  const tags = new Map(), topics = new Map();
  let snapshot;
  try {
    snapshot = await json(file);
  } catch (err) {
    if (err.code === "ENOENT" || err instanceof SyntaxError) return { tags, topics };
    throw err;
  }
  for (const [id, profile] of Object.entries(snapshot?.articles || {})) {
    const row = byId.get(id);
    if (!row || row.content_sha256 !== profile?.version || !Array.isArray(profile.tags)) continue;
    const local = [];
    for (const tag of profile.tags) {
      if (typeof tag?.key !== "string" || !tagKey.test(tag.key) || !editorialText(tag.label, 60)) continue;
      if (local.some(t => t.key === tag.key)) continue;
      let topic = topics.get(tag.key);
      if (!topic) {
        topic = { tag: { key: tag.key, label: tag.label }, ids: new Set() };
        topics.set(tag.key, topic);
      }
      topic.ids.add(id);
      local.push(topic.tag);
    }
    tags.set(id, local);
  }
  for (const topic of topics.values()) topic.tag.count = topic.ids.size;
  for (const edge of Array.isArray(snapshot?.edges) ? snapshot.edges : []) {
    const source = byId.get(edge?.source_id), target = byId.get(edge?.target_id);
    if (!source || !target || Date.parse(source.published_at) <= Date.parse(target.published_at) ||
        source.content_sha256 !== edge.source_version || target.content_sha256 !== edge.target_version ||
        !verifiedKinds.has(edge.kind) || !editorialText(edge.question, 600) || !editorialText(edge.reason, 1000)) continue;
    const insight = readingInsight(edge.insight, edge.reason);
    for (const [from, to, direction] of [
      [source.post_id, target.post_id, "outgoing"], [target.post_id, source.post_id, "incoming"],
    ]) {
      addEdge(graph, from, to, edge.reason, "질문 검증");
      const saved = graph.get(from).get(to);
      saved.verification ??= { direction, kind: edge.kind, question: edge.question, reason: edge.reason, ...(insight && { insight }) };
    }
  }
  return { tags, topics };
}

async function directory(file, curatedFile, relationsFile) {
  const data = await json(file);
  if (data.blog_id !== blog || !Array.isArray(data.posts) || data.total !== data.posts.length)
    throw Error("Incomplete column directory");
  const rows = [...data.posts].sort(
    (a, b) =>
      Date.parse(b.published_at) - Date.parse(a.published_at) ||
      String(b.post_id).localeCompare(String(a.post_id)),
  );
  const byId = new Map(),
    graph = new Map();
  for (const row of rows) {
    if (
      !idPattern.test(row.post_id) ||
      byId.has(row.post_id) ||
      !nonempty(row.title) ||
      !Number.isFinite(Date.parse(row.published_at)) ||
      !hashPattern.test(row.content_sha256)
    ) {
      throw Error("Invalid column directory record");
    }
    byId.set(row.post_id, row);
  }
  for (const row of rows) {
    for (const id of row.linked_post_ids || []) {
      if (id === row.post_id || !byId.has(id)) continue;
      addEdge(graph, row.post_id, id, "글쓴이가 이 글의 본문에서 직접 연결한 칼럼입니다.", "저자 직접 링크");
    }
  }
  for (const row of rows) {
    for (const id of row.linked_post_ids || []) {
      if (id === row.post_id || !byId.has(id)) continue;
      addEdge(
        graph,
        id,
        row.post_id,
        "이 칼럼의 본문에 지금 읽고 있는 글이 인용되어 있습니다.",
        "이 글을 인용",
      );
    }
  }
  let curated = [];
  try {
    curated = await json(curatedFile);
  } catch (err) {
    if (err.code !== "ENOENT") throw err;
  }
  for (const edge of curated) {
    const [a, b] = edge.papers || [];
    if (a === b || !byId.has(a) || !byId.has(b) || !nonempty(edge.reason)) continue;
    addEdge(graph, a, b, edge.reason, "근거 비교");
    addEdge(graph, b, a, edge.reason, "근거 비교");
  }
  return { rows, byId, graph, ...await addPublishedRelations(relationsFile, byId, graph) };
}

async function denseHits(url, query, compatible) {
  if (!url) return null;
  try {
    const response = await fetch(url, {
      method: "POST",
      redirect: "error",
      signal: AbortSignal.timeout(2500),
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query, limit: 24 }),
    });
    if (!response.ok) {
      await response.body?.cancel();
      return null;
    }
    const data = await response.json();
    if (data.model !== "intfloat/multilingual-e5-base" || !Array.isArray(data.hits)) return null;
    return data.hits
      .slice(0, 24)
      .filter(
        (h) =>
          compatible.has(h.post_id) &&
          compatible.get(h.post_id) === h.source_version &&
          Number.isFinite(h.score) &&
          h.score >= -1 &&
          h.score <= 1.00001,
      );
  } catch {
    return null;
  }
}

function neighborsOf(graph) {
  return [...graph].map(([id, edges]) => [id, [...edges.keys()]]);
}

function searchClient(root, rows, graph, semanticUrl) {
  const compatible = new Map(rows.map((r) => [r.post_id, r.content_sha256]));
  const worker = new Worker(new URL("./v4-column-search.mjs", import.meta.url), {
    workerData: {
      root,
      rows: rows.map((r) => ({ ...brief(r), content_sha256: r.content_sha256 })),
      graph: neighborsOf(graph),
    },
  });
  const waiting = new Map();
  let serial = 0,
    closed = false;
  function stop(message) {
    closed = true;
    for (const pending of waiting.values()) pending.reject(Error(message));
    waiting.clear();
  }
  worker.on("error", (err) => stop(err.message));
  worker.on("exit", () => stop("Column search worker stopped"));
  worker.on("message", ({ id, matches }) => {
    waiting.get(id)?.resolve(matches);
    waiting.delete(id);
    if (!waiting.size) worker.unref();
  });
  return {
    get closed() {
      return closed;
    },
    updateGraph(graph) {
      worker.postMessage({ graph: neighborsOf(graph) });
    },
    async find(query) {
      const hits = await denseHits(semanticUrl, query, compatible);
      const id = ++serial;
      if (closed) throw Error("Column search worker unavailable");
      worker.ref();
      return new Promise((resolve, reject) => {
        waiting.set(id, { resolve, reject });
        worker.postMessage({ id, query, hits });
      });
    },
    close() {
      stop("Column index replaced");
      void worker.terminate();
    },
  };
}

function kstDay(row) {
  return new Date(Date.parse(row.published_at) + 9 * 3_600_000).toISOString().slice(0, 10);
}

function numberParam(params, name, fallback, min, max) {
  if (!params.has(name)) return fallback;
  const value = params.get(name);
  if (!/^\d{1,8}$/.test(value)) return null;
  const n = Number(value);
  return n >= min && n <= max ? n : null;
}

export function columnsMiddleware(options = {}) {
  const root = options.archiveDir || defaultArchive;
  const semanticUrl =
    options.semanticUrl === undefined ? "http://127.0.0.1:18743/search" : options.semanticUrl;
  const file = join(root, "index.json");
  const curatedFile = options.curatedFile || resolve(root, "../2026-12-02/search-preview/graph.json");
  const relationsFile = join(root, "relations-public.json");
  const seriesFile = join(root, "series-evidence.json");
  let cached, key, indexKey, seriesKey, reading, search;
  async function snapshot() {
    const [indexStamp, curatedStamp, relationsStamp, seriesStamp] = await Promise.all([
      fileSignature(file), fileSignature(curatedFile, true), fileSignature(relationsFile, true), fileSignature(seriesFile, true),
    ]);
    const signature = [indexStamp, curatedStamp, relationsStamp, seriesStamp].join("/");
    if (key === signature && cached) return cached;
    if (reading) {
      await reading;
      return snapshot();
    }
    reading = directory(file, curatedFile, relationsFile).then(async (result) => {
      result.seriesByPost = indexKey === indexStamp && seriesKey === seriesStamp && cached
        ? cached.seriesByPost : await seriesDirectory(seriesFile, result.rows, result.byId);
      if (indexKey !== indexStamp) {
        search?.close();
        search = null;
      } else if (search && !search.closed) {
        search.updateGraph(result.graph);
      }
      indexKey = indexStamp;
      seriesKey = seriesStamp;
      cached = result;
      key = signature;
      return result;
    });
    try {
      return await reading;
    } finally {
      reading = null;
    }
  }

  async function handle(req, res) {
    const send = (code, data) => {
      const bytes = Buffer.from(JSON.stringify(data));
      res.writeHead(code, {
        "Content-Type": "application/json; charset=utf-8",
        "Content-Length": bytes.length,
        "Cache-Control": "no-store",
      });
      res.end(req.method === "HEAD" ? undefined : bytes);
    };
    const url = new URL(req.url, "http://localhost");
    const suffix = req.url.split("?", 1)[0].slice(columnsPath.length);
    const params = url.searchParams;
    if (suffix && !/^\/[1-9]\d{0,17}$/.test(suffix)) return send(404, { error: "not_found" });
    const offset = numberParam(params, "offset", 0, 0, 99_999_999);
    const limit = numberParam(params, "limit", 25, 1, 100);
    const query = (params.get("q") || "").trim();
    const tag = params.get("tag");
    const day = params.get("day");
    const daily = params.get("daily");
    if (
      !suffix &&
      (offset === null ||
        limit === null ||
        query.length > 160 ||
        (daily !== null && daily !== "1") ||
        (day !== null &&
          (!/^\d{4}-\d\d-\d\d$/.test(day) ||
            !Number.isFinite(Date.parse(day)) ||
            new Date(day).toISOString().slice(0, 10) !== day)) ||
        (tag !== null && !tagKey.test(tag)) ||
        ((tag || query) && (daily || day)))
    )
      return send(400, { error: "invalid_filter" });
    try {
      const { rows, byId, graph, tags, topics, seriesByPost } = await snapshot();
      if (suffix) {
        const row = byId.get(suffix.slice(1));
        if (!row) return send(404, { error: "not_found" });
        const doc = await json(join(root, "posts", row.post_id + ".json"));
        const result = readContent(doc, row);
        const neighbors = [...(graph.get(row.post_id) || [])].map(([id, edge]) => ({
          ...brief(byId.get(id)),
          ...edge,
        }));
        const at = Date.parse(row.published_at);
        const related = neighbors.filter((n) => Date.parse(n.published_at) < at);
        const later_related = neighbors.filter((n) => Date.parse(n.published_at) >= at);
        return send(200, { ...result, tags: tags.get(row.post_id) || [], series: seriesByPost.get(row.post_id) || [],
          comment: await readComment(root, doc, byId), related, later_related });
      }
      if (daily || day) {
        const selectedDay = day || (rows.length ? kstDay(rows[0]) : null);
        const selected = rows.filter((r) => kstDay(r) === selectedDay);
        const posts = await Promise.all(
          selected.map(async (row) => {
            const doc = await json(join(root, "posts", row.post_id + ".json"));
            readContent(doc, row);
            const comment = await readComment(root, doc, byId);
            return {
              ...brief(row),
              takeaway: comment?.takeaway ?? null,
              watch: comment?.watch ?? null,
              basis: comment?.basis ?? null,
              summary: comment?.summary ?? null,
            };
          }),
        );
        return send(200, { day: selectedDay, total: selected.length, posts });
      }
      const topic = topics.get(tag);
      if (tag && !topic) return send(200, { total: 0, offset, limit, tag: null, posts: [] });
      const tagField = topic ? { tag: topic.tag } : {};
      if (query && rows.length) {
        if (!search || search.closed) search = searchClient(root, rows, graph, semanticUrl);
        let matches = await search.find(query);
        if (topic) matches = matches.filter(({ id }) => topic.ids.has(id));
        const posts = matches
          .slice(offset, offset + limit)
          .map(({ id, channels }) => ({ ...brief(byId.get(id)), channels }));
        return send(200, { total: matches.length, offset, limit, ...tagField, posts });
      }
      const selected = topic ? rows.filter(row => topic.ids.has(row.post_id)) : rows;
      return send(200, {
        total: selected.length, ...tagField,
        offset,
        limit,
        posts: selected.slice(offset, offset + limit).map(brief),
      });
    } catch (err) {
      if (err.code !== "ENOENT") console.error("Column archive:", err.message);
      return send(503, { error: "columns_unavailable" });
    }
  }
  handle.close = () => search?.close();
  return handle;
}
