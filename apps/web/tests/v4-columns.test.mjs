import assert from "node:assert/strict";
import { once } from "node:events";
import { createServer } from "node:http";
import { mkdtemp, mkdir, rm, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { basename, dirname, join, resolve } from "node:path";
import test from "node:test";
import { previewServer } from "../../../scripts/v4-preview.mjs";
import { readContent } from "../../../scripts/v4-columns.mjs";

const digest = "a".repeat(64);
const version = "b".repeat(64);
const license = "https://creativecommons.org/licenses/by-nc-nd/2.0/kr/";
async function fixture(t, semanticUrl = null) {
  const root = await mkdtemp(join(tmpdir(), "gant-columns-"));
  await Promise.all(["posts", "comments"].map((p) => mkdir(join(root, p))));
  const write = (p, obj) => writeFile(join(root, p), JSON.stringify(obj));
  const post = (post_id, title, published_at, ext = {}) => ({
    post_id,
    title,
    published_at,
    category: "경제",
    blog_id: "ranto28",
    author: "메르",
    content_status: "licensed_text",
    content_sha256: version,
    source_text_sha256: digest,
    text: "공통 연관성 지표의 변화",
    license_url: license,
    url: "https://blog.naver.com/ranto28/" + post_id,
    linked_post_ids: [],
    filename: "secret-file",
    ...ext,
  });
  const posts = [
    post("1002", "첫 번째 분석", "2026-12-01T23:30:00Z", {
      text: "브렌트유 해상운송 유조선 운임",
      linked_post_ids: ["1001", "9000"],
    }),
    post("1003", "두 번째 분석", "2026-12-02T00:30:00+09:00", {
      text: "글 내부 전용",
      content_status: "no_cc_notice",
      license_url: null,
      preview: "자료 일부",
    }),
    post("1001", "과거 분석", "2026-12-01T09:00:00+09:00", { text: "원유 유조선 해상운송과 물동량" }),
  ];
  const note = (id) => ({
    post_id: id,
    takeaway: "발행 당시 시사점",
    watch: "운임과 물동량을 비교",
    basis: "full_text",
    source_version: version,
    source_text_sha256: digest,
    generated_at: "2026-12-03T02:00:00+09:00",
    model: "codex",
    summary: "글 요약",
    consulted_post_ids: ["1001", "9999", "1002", "1001"],
    secret: "never public",
  });
  await Promise.all(posts.map((p) => write("posts/" + p.post_id + ".json", p)));
  await Promise.all([
    write("comments/1002.json", note("1002")),
    write("comments/1001.json", { ...note("1001"), source_version: "c".repeat(64) }),
    write("posts/9999.json", post("9999", "비공개 보관", "2020-01-01")),
    write("graph.json", [{ papers: ["1001", "1003"], reason: "수급 판단이 이어집니다." }]),
  ]);
  const publishIndex = (rows) => write("index.json", { blog_id: "ranto28", posts: rows, total: rows.length });
  await publishIndex(posts);
  const server = previewServer(undefined, undefined, {
    archiveDir: root,
    curatedFile: join(root, "graph.json"),
    semanticUrl,
  });
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  t.after(async () => {
    await new Promise((resolve) => server.close(resolve));
    assert.equal(dirname(resolve(root)), resolve(tmpdir()));
    assert.match(basename(root), /^gant-columns-[a-z0-9]+$/i);
    await rm(root, { recursive: true, force: true });
  });
  const base = "http://127.0.0.1:" + server.address().port + "/v4/data/columns";
  const req = (suffix = "", opts) => fetch(base + suffix, opts);
  const get = async (suffix) => {
    const res = await req(suffix);
    assert.equal(res.status, 200);
    return res.json();
  };
  return { req, get, write, posts, publishIndex, note };
}

test("series contents track the current public index in both directions without changing related articles", async (t) => {
  const { get, req, write, posts, publishIndex } = await fixture(t);
  const first = { ...posts[2], title: "아파트 이야기 1 (feat 1기 신도시)" };
  const sixth = { ...posts[0], title: "아파트 관리비는 얼마까지 올라갈까? (feat 아파트 이야기 6)", linked_post_ids: [] };
  const side = { ...posts[1], title: "아파트 이야기 외전 (feat 신도시)" };
  await write("graph.json", []);
  await write("posts/9999.json", { ...first, post_id: "9999", title: "아파트 이야기 2" });
  for (const row of [first, sixth, side]) await write("posts/" + row.post_id + ".json", row);
  await publishIndex([first, sixth]);
  const initial = (await get("/1002")).series;
  assert.deepEqual(initial[0].entries.map(row => row.post_id), ["1001", "1002"]);
  assert.deepEqual((await get("/1001")).series, initial);
  assert.ok((await get("?daily=1")).posts.every(row => !("series" in row)));
  assert.ok((await get("")).posts.every(row => !("series" in row)));
  await publishIndex([side, first, sixth]);
  const { series, related, later_related } = await get("/1002");
  assert.deepEqual(related, []);
  assert.deepEqual(later_related, []);
  assert.deepEqual(series[0].entries.map(row => row.post_id), ["1001", "1002", "1003"]);
  assert.deepEqual((await get("/1003")).series, series);
  for (const entry of series[0].entries) assert.deepEqual(Object.keys(entry).sort(), ["label", "post_id", "published_at", "title"]);
  await publishIndex([side, first]);
  assert.equal((await req("/1002")).status, 404);
  assert.ok((await get("/1001")).series.every(group => group.entries.every(entry => entry.post_id !== "1002")));
});

test("explicit author continuations refresh the warm index and require a live earlier link at both revisions", async (t) => {
  const { get, posts, publishIndex, write } = await fixture(t);
  const snapshot = target => ({ policy: "linked-intro-v1", checks: {
    "1002": { target_id: target, source_version: version, target_version: version, signature: "private" },
  } });
  const before = await get("/1002");
  assert.deepEqual(before.series, []);
  await write("series-evidence.json", snapshot("1001"));
  const matched = await get("/1002");
  assert.deepEqual(matched.series[0].entries.map(row => row.post_id), ["1001", "1002"]);
  assert.deepEqual(matched.series, (await get("/1001")).series);
  assert.deepEqual(matched.related, before.related);
  assert.ok(!JSON.stringify(matched).includes("signature"));
  await write("series-evidence.json", snapshot("1003"));
  assert.deepEqual((await get("/1002")).series, []);
  await write("series-evidence.json", snapshot("1001"));
  await publishIndex(posts.map(row => row.post_id === "1001" ? { ...row, content_sha256: "a".repeat(64) } : row));
  assert.deepEqual((await get("/1002")).series, []);
});

test("daily returns one interpretation per original Korean publication date and tracks new saved comments", async (t) => {
  const { get, write, note } = await fixture(t);
  const day = await get("?daily=1");
  assert.equal(day.day, "2026-12-02");
  assert.deepEqual(
    day.posts.map((r) => [r.post_id, r.takeaway]),
    [
      ["1002", "발행 당시 시사점"],
      ["1003", null],
    ],
  );
  assert.equal((await get("?day=2026-12-01")).total, 1);
  assert.equal((await get("?day=2020-01-01")).total, 0);
  assert.equal((await get("?limit=1&offset=1")).posts[0].post_id, "1003");
  await write("comments/1003.json", { ...note("1003"), basis: "excerpt", takeaway: "새로 저장한 글별 해석" });
  assert.equal((await get("?daily=1")).posts[1].takeaway, "새로 저장한 글별 해석");
  assert.equal((await get("/1003")).comment.basis, "excerpt");
});

test("public projection uses attributed summaries for operational incidents and keeps ordinary industry coverage", async (t) => {
  const { get, posts, write, publishIndex } = await fixture(t);
  const source = {
    ...posts[0],
    title: "통신사 해킹 사고 조사",
    text: "조사 보고서에는 침입 경로 항목이 있다. 세부 내용 없는 시험 자료다.",
    summary_ko: "통신사 사고 조사 발표와 고객 보상 논의를 다룬다.",
  };
  await write("posts/1002.json", source);
  await publishIndex([source, ...posts.slice(1)]);
  const result = await get("/1002");
  assert.equal(result.content_status, "summary_only");
  assert.equal(result.summary_ko, source.summary_ko);
  assert.equal(result.comment.summary, "글 요약");
  assert.equal(result.url, source.url);
  assert.equal(result.text, undefined);
  assert.equal(result.author, source.author);
  assert.deepEqual(
    result.related.map((r) => r.post_id),
    ["1001"],
  );
  const project = (updates) => {
    const doc = { ...source, ...updates };
    return readContent(doc, doc);
  };
  const original = "방위산업체는 미사일 제품군의 사거리를 언급했다. 수출액과 영업이익 변화를 살핀다.";
  assert.equal(project({ title: "방위산업 수주와 이익률", text: original }).text, original);
  for (const [title, preview] of [
    ["해킹 사고 조사", "사고 조사 중 침입 경로 항목을 검토했다."],
    ["무인기 운용 조사", "조사단이 전날 비행 고도 자료를 확인했다."],
    ["고위험 병원체 연구", "실험실의 병원성 강화 연구를 심의했다."],
  ]) {
    const doc = project({ title, preview, text: "", content_status: "no_cc_notice", license_url: null });
    assert.equal(doc.preview, undefined);
    assert.equal(doc.content_status, "summary_only");
  }
  const explicit = project({ title: "해킹 실습 매뉴얼", text: "세부 내용 없는 가상 제목이다." });
  assert.equal(explicit.url, undefined);
  assert.equal(explicit.text, undefined);
  assert.equal(explicit.summary_ko, source.summary_ko);
});

test("public detail allows verified content and explicit relationships; withdrawn, corrupt, stale and private data stay out", async (t) => {
  const { get, req, write, posts, publishIndex, note } = await fixture(t);
  const first = await get("/1002"),
    older = await get("/1001");
  assert.equal(first.text, "브렌트유 해상운송 유조선 운임");
  assert.equal(first.comment.takeaway, "발행 당시 시사점");
  assert.equal(first.comment.summary, "글 요약");
  assert.deepEqual(first.comment.consulted_post_ids, ["1001"]);
  assert.ok(!("secret" in first.comment) && !("filename" in first) && !("content_sha256" in first));
  assert.deepEqual(
    first.related.map((i) => [i.post_id, i.kind]),
    [["1001", "저자 직접 링크"]],
  );
  assert.deepEqual(
    older.later_related.map((i) => [i.post_id, i.kind]),
    [
      ["1002", "이 글을 인용"],
      ["1003", "근거 비교"],
    ],
  );
  assert.equal(older.comment, null);
  assert.deepEqual(older.related, []);
  assert.ok(!("text" in (await get("/1003"))));
  assert.equal((await req("/9999")).status, 404);
  assert.equal((await req("/1002", { method: "POST" })).status, 405);
  const head = await req("/1002", { method: "HEAD" });
  assert.equal(head.status, 200);
  assert.equal(await head.text(), "");
  for (const path of ["/%2Fsecret", "/comments/1002.json", "/00"])
    assert.equal((await req(path)).status, 404);
  for (const q of ["?day=2026-02-30", "?limit=0", "?offset=-1", "?daily=0", "?daily=1&q=x"])
    assert.equal((await req(q)).status, 400);
  await write("comments/1002.json", { ...note("1002"), source_text_sha256: "f".repeat(64) });
  assert.equal((await get("/1002")).comment, null);
  await publishIndex(posts.filter((p) => p.post_id !== "1002"));
  assert.equal((await req("/1002")).status, 404);
  assert.ok(!(await get("/1001")).related.some((p) => p.post_id === "1002"));
  assert.ok(!(await get("/1001")).later_related.some((p) => p.post_id === "1002"));
});

test("semantic search accepts only corpus members scored for their current source version", async (t) => {
  const semantic = createServer(async (req, res) => {
    const chunks = [];
    for await (const chunk of req) chunks.push(chunk);
    const sent = JSON.parse(Buffer.concat(chunks));
    assert.equal(sent.query, "unseen literal");
    assert.equal(sent.limit, 24);
    res.writeHead(200, { "Content-Type": "application/json" });
    res.end(
      JSON.stringify({
        model: "intfloat/multilingual-e5-base",
        hits: [
          { post_id: "9999", score: 0.99, source_version: version },
          { post_id: "1002", score: 0.96, source_version: "d".repeat(64) },
          { post_id: "1001", score: 0.87, source_version: version },
        ],
      }),
    );
  });
  semantic.listen(0, "127.0.0.1");
  await once(semantic, "listening");
  t.after(() => new Promise((resolve) => semantic.close(resolve)));
  const { get } = await fixture(t, "http://127.0.0.1:" + semantic.address().port + "/search");
  assert.deepEqual(
    (await get("?q=unseen%20literal")).posts.map((r) => [r.post_id, r.channels]),
    [["1001", ["의미"]]],
  );
});

test("topic browsing is exact; independently verified answers enter reading and search once at their current revision", async (t) => {
  const { get, req, write, posts, publishIndex } = await fixture(t);
  const topic = { key: "해상운임", label: "해상 운임" };
  const articles = Object.fromEntries(posts.map(p => [p.post_id, {
    version, tags: [topic, topic, {key:"",label:"무효"}],
  }]));
  const singleton = {key:"정유마진", label:"정유 마진"};
  articles["1002"].tags.push(singleton);
  const edge = {source_id:"1002", target_id:"1003", source_version:version, target_version:version,
    question:"어떤 조건에서 운임이 달라졌나?", reason:"두 시기의 물동량과 운임 조건을 비교한다.", kind:"조건 비교",
    insight:"선복이 충분한 시기에는 물동량이 늘어도 운임이 덜 오른다.",
    private_evidence:"절대 공개하지 않을 원문 발췌"};
  const search = "?q=" + encodeURIComponent("첫");
  assert.ok(!(await get(search)).posts.some(p => p.post_id === "1003"));
  await write("relations-public.json", {articles, edges:[]});
  const before = await get("/1002");
  assert.deepEqual(before.tags, [{...topic,count:3}, {...singleton,count:1}]);
  const singletonList = await get("?tag=" + encodeURIComponent(singleton.key));
  assert.equal(singletonList.tag.count, 1);
  assert.deepEqual(singletonList.posts.map(p => p.post_id), ["1002"]);
  assert.ok(!before.related.some(p => p.post_id === "1003"));
  const byTag = await get("?tag=" + encodeURIComponent(topic.key) + "&offset=1&limit=1");
  assert.equal(byTag.total, 3);
  assert.deepEqual(byTag.tag, {...topic,count:3});
  assert.deepEqual(byTag.posts.map(p => p.post_id), ["1003"]);
  assert.equal((await get("?tag=" + encodeURIComponent("해상"))).total, 0);
  assert.equal((await req("?daily=1&tag=x")).status, 400);
  await write("relations-public.json", {articles, edges:[
    edge, edge, {...edge,target_id:"1001",insight:edge.reason}, {...edge,source_id:"1003",target_id:"1002"},
    {...edge,source_id:"1003",target_id:"1001",source_version:"c".repeat(64)},
    {...edge,source_id:"1003",target_id:"1001",kind:"명칭만 일치"},
    {...edge,target_id:"9999"},
  ]});
  const source = await get("/1002"), target = await get("/1003");
  assert.deepEqual(source.related.map(p => p.post_id).sort(), ["1001","1003"]);
  assert.equal(source.related.find(p => p.post_id === "1001").kind, "저자 직접 링크");
  assert.equal(source.related.find(p => p.post_id === "1001").verification.insight, undefined);
  assert.deepEqual(source.related.find(p => p.post_id === "1003").verification,
    {direction:"outgoing",kind:edge.kind,question:edge.question,reason:edge.reason,insight:edge.insight});
  assert.deepEqual(target.later_related[0].verification,
    {direction:"incoming",kind:edge.kind,question:edge.question,reason:edge.reason,insight:edge.insight});
  assert.ok(!target.related[0].verification);
  assert.ok(!JSON.stringify(source).includes(edge.private_evidence));
  assert.ok((await get(search + "&tag=" + encodeURIComponent(topic.key))).posts.find(p => p.post_id === "1003").channels.includes("그래프"));
  const revised = {...posts[1], content_sha256:"d".repeat(64)};
  await write("posts/1003.json", revised);
  await publishIndex([posts[0], revised, posts[2]]);
  assert.deepEqual((await get("/1003")).tags, []);
  assert.ok(!(await get("/1002")).related.some(p => p.post_id === "1003"));
  assert.equal((await get("?tag=" + encodeURIComponent(topic.key))).total, 2);
  assert.equal((await get("/1001")).tags[0].count, 2);
});

test("search uses visible full text, graph and current directory membership", async (t) => {
  const { get, posts, publishIndex } = await fixture(t);
  const q = (x) => "?q=" + encodeURIComponent(x);
  assert.equal((await get(q("브렌트유"))).posts[0].post_id, "1002");
  assert.equal((await get(q("ZZZXQTEST"))).total, 0);
  assert.equal((await get(q("글 내부 전용"))).total, 0);
  await publishIndex(posts.filter((p) => p.post_id !== "1002"));
  assert.equal((await get(q("브렌트유"))).total, 0);
});

test("a relation backfill updates a warm search worker without interrupting an in-flight query", async (t) => {
  let announce, release, hold = false;
  const received = new Promise(resolve => { announce = resolve; });
  const resume = new Promise(resolve => { release = resolve; });
  const semantic = createServer(async (_req, res) => {
    if (hold) {
      announce();
      await resume;
    }
    res.setHeader("Content-Type", "application/json");
    res.end(JSON.stringify({model:"intfloat/multilingual-e5-base", hits:[]}));
  });
  semantic.listen(0, "127.0.0.1");
  await once(semantic, "listening");
  t.after(() => new Promise(resolve => semantic.close(resolve)));
  const {get, write} = await fixture(t, "http://127.0.0.1:" + semantic.address().port);
  const search = "?q=" + encodeURIComponent("첫");
  assert.ok(!(await get(search)).posts.some(p => p.post_id === "1003"));
  hold = true;
  const pending = get(search);
  try {
    await received;
    await write("relations-public.json", {articles:{}, edges:[
      {source_id:"1002", target_id:"1003", source_version:version, target_version:version,
       question:"운임은 왜 달라졌나?", reason:"공급 조건을 대조한다.", kind:"조건 비교"},
    ]});
    const legacy = (await get("/1002")).related.find(p => p.post_id === "1003");
    assert.equal(legacy.verification.reason, "공급 조건을 대조한다.");
    assert.equal(legacy.verification.insight, undefined);
  } finally { release(); }
  assert.ok((await pending).posts.find(p => p.post_id === "1003").channels.includes("그래프"));
});
