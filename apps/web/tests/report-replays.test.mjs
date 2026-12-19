import assert from "node:assert/strict";
import { once } from "node:events";
import { test } from "node:test";
import { previewServer } from "../../../scripts/v4-preview.mjs";

const saved = {
  ticker: "WMT", job_id: 1753, cycle: 14, session: "2026-12-14",
  original_at: "2026-12-15T10:05:00+09:00", observed_at: "2026-12-15T10:30:00+09:00",
  archived_at: "2026-12-15T10:30:10.010234+09:00", late_observation: true,
  generated_at: "2026-12-20T01:20:00+09:00", close: 110, currency: "USD",
  news_status: "partial", news_count: 3, decision: "SELL", market: "하락세", news: "일부 보도",
  bull: "실적 개선", bear: "비용 증가", risk: "변동성", rationale: "비용 부담",
  executed_action: "HOLD", executed_shares: 0, cash_after: 5000, shares_after: 0,
  citations: ["N2"], sources: [{ ref: "N2", title: "공개 기사", url: "https://example.org/article" }],
};

async function viewer(t, read) {
  const server = previewServer("", undefined, undefined, undefined, undefined, read);
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  t.after(() => server.close());
  const path = "http://127.0.0.1:" + server.address().port + "/v4/data/replays";
  return (query = "", options) => fetch(path + query, options);
}

test("directory metadata and per-company details omit raw inputs, private fields and non-cited or unsafe links", async t => {
  const first = { ...saved, packet: { private: true }, account_before: { cash: 1000 }, sources: [
    { ...saved.sources[0], private: true },
    { ref: "N1", title: "not cited", url: "https://example.org/other" },
    ...["http://example.org", "https://user:secret@example.org", "invalid", "javascript:alert(1)"]
      .map(url => ({ ref: "N2", title: "unsafe", url })),
  ] };
  const next = { ...saved, job_id: 1777, cycle: 15, session: "2026-12-15", latest_news_at: "2026-11-25T00:00:00+00:00" };
  const other = { ...saved, ticker: "ABC", job_id: 1754 };
  const get = await viewer(t, () => [first, next, other]);
  const response = await get();
  assert.equal(response.status, 200);
  assert.equal(response.headers.get("cache-control"), "no-store");
  assert.deepEqual(await response.json(), [next, other, first].map(({ ticker, job_id, cycle, session }) =>
    ({ ticker, job_id, cycle, session })));
  const detail = await get("?ticker=wmt");
  assert.equal(detail.headers.get("cache-control"), "no-store");
  assert.deepEqual(await detail.json(), [next, saved]);
  assert.deepEqual(await (await get("?ticker=KO")).json(), []);
});

test("replays are GET-only with a single optional ticker and never read a caller-supplied path", async t => {
  let reads = 0;
  const get = await viewer(t, () => { reads++; return []; });
  for (const method of ["HEAD", "POST", "DELETE"]) {
    const response = await get("", { method });
    assert.equal(response.status, 405);
    assert.equal(response.headers.get("allow"), "GET");
  }
  for (const query of ["?ticker=", "?ticker=WMT&ticker=ABC", "?path=secret", "?ticker=../other", "?ticker=WMT&raw=1"]) {
    assert.equal((await get(query)).status, 400);
  }
  assert.equal(reads, 0);
  assert.deepEqual(await (await get()).json(), []);
});

test("malformed or unavailable replay data never leaks through error bodies or returns a live report", async t => {
  let data;
  const get = await viewer(t, () => {
    if (!data) throw Error("private export path");
    return data;
  });
  for (data of [null, {}, [saved, saved], ...[
    { decision: "other" }, { job_id: -1 }, { news: '{"input":"sensitive"}' }, { session: "2026-02-30" },
    { generated_at: "2026-12-20T09:00:00" }, { late_observation: "false" }, { citations: [{}] },
    { cash_after: -5 }, { risk: {} }, { close: Infinity }, { latest_news_at: "invalid" },
  ].map(fields => [{ ...saved, ...fields }])]) {
    const response = await get("?ticker=WMT");
    assert.equal(response.status, 503);
    assert.equal(response.headers.get("cache-control"), "no-store");
    assert.equal(await response.text(), "");
  }
});

test("no article date is inferred when the export has no headlines", async t => {
  const empty = { ...saved, news_status: "empty", news_count: 0, citations: [], sources: [], latest_news_at: null };
  const get = await viewer(t, () => [empty]);
  assert.deepEqual(await (await get("?ticker=WMT")).json(), [empty]);
});
