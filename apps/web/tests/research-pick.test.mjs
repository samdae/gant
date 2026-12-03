import assert from "node:assert/strict";
import { once } from "node:events";
import { test } from "node:test";
import { previewServer } from "../../../scripts/v4-preview.mjs";
import { createResearchPickReader } from "../../../scripts/v4-research-pick.mjs";

function row(id, probabilities, changes = {}) {
  return {
    id, ticker: "S" + id, market: "us", status: "matured", data_session: "2026-11-24",
    exit_close_at: "2026-12-02T21:00:00Z", experiment_version: "direction-5s-v2",
    forecast_probabilities: probabilities, ...changes,
  };
}
function detail(item, actual = 1, changes = {}) {
  return {
    ...item, arms: Object.entries(item.forecast_probabilities).map(([method, probability]) =>
      ({ method, probability, status: "published", model: "test-model" })),
    selected_memory: { ticker: "ABC" },
    outcome: { status: "scored", actual, entry_open: 100, exit_close: actual ? 110 : 90 },
    ...changes,
  };
}

function fixture(rows, details = new Map()) {
  const calls = [];
  let time = 0;
  const pick = createResearchPickReader({ now: () => time, read: async path => {
    calls.push(path);
    const url = new URL(path, "http://localhost");
    if (url.pathname === "/api/cases") {
      const before = Number(url.searchParams.get("before_id") ?? Infinity);
      return rows.filter(row => row.id < before).slice(0, Number(url.searchParams.get("limit")));
    }
    const id = Number(url.pathname.split("/").pop());
    const result = details.get(id) ?? detail(rows.find(item => item.id === id));
    if (result instanceof Error) throw result;
    return result;
  } });
  return { pick, calls, expire: () => { time += 300001; } };
}

test("scans beyond the first page, ranks within the latest KST market-close day, and can feature a worse result", async () => {
  const old = row(4, { single: .01, debate: .99 }, { exit_close_at: "2026-12-02T14:59:00Z" });
  const biggest = row(3, { single: .62, debate: .42 }, { exit_close_at: "2026-12-02T15:01:00Z" });
  const later = row(2, { single: .44, debate: .54 }, { market: "kr", data_session: "2026-11-25" });
  const pending = Array.from({ length: 200 }, (_, i) => row(204 - i, { single: .9, debate: .01 }, { status: "awaiting" }));
  const { pick, calls, expire } = fixture([...pending, old, biggest, later]);
  const [first, second] = await Promise.all([pick(), pick()]);
  assert.deepEqual(first, second);
  assert.equal(first.case_id, 3);
  assert.deepEqual(first.comparison, { from_method: "single", to_method: "debate", from_probability: .62,
    to_probability: .42, actual: 1, price_direction: "up" });
  assert.deepEqual(calls, ["/api/cases?limit=200", "/api/cases?limit=200&before_id=5", "/api/cases/3"]);
  assert.equal((await pick({ market: "kr" })).case_id, later.id);
  assert.equal((await pick({ from_date: "2026-11-25", to_date: "2026-11-25" })).case_id, later.id);
  expire();
  await pick();
  assert.equal(calls.filter(path => path === "/api/cases/3").length, 2);
});

test("uses the matching single-model memory comparison, resolves decimal ties, and preserves flat outcomes", async () => {
  const largeButNotComparable = row(17, { single: .1, memory: .99, memory_sector: .98 });
  const noPrior = row(16, { single: .1, memory: .95 });
  const unknownExperiment = row(15, { single: .1, memory: .9 }, { experiment_version: null });
  const debate = row(14, { single: .44, debate: .64 });
  const memory = row(13, { single: .6, memory: .8, baseline: 0 });
  const tied = row(12, { single: .5, memory: .7 });
  const mismatch = detail(largeButNotComparable);
  mismatch.arms[1].model = "different-model";
  const { pick } = fixture([largeButNotComparable, noPrior, unknownExperiment, debate, memory, tied], new Map([
    [17, mismatch], [16, detail(noPrior, 1, { selected_memory: null })],
    [13, detail(memory, 0, { outcome: { status: "scored", actual: 0, entry_open: 100, exit_close: 100 } })],
  ]));
  const result = await pick();
  assert.equal(result.case_id, 13);
  assert.deepEqual(result.comparison, { from_method: "single", to_method: "memory",
    from_probability: .6, to_probability: .8, actual: 0, price_direction: "flat" });
});

test("gaps in published comparison data fall through, empty filters and upstream errors stay distinct", async () => {
  const incomplete = row(9, { single: .1, debate: .8 });
  const next = row(8, { single: .6, debate: .4 });
  const excluded = row(7, { single: .1, debate: .99 }, { market: "kr", status: "excluded" });
  const details = new Map([[9, detail(incomplete, 1, { outcome: null })], [8, Error("timeout")]]);
  const { pick, calls } = fixture([incomplete, next, excluded], details);
  await assert.rejects(pick(), /timeout/);
  details.set(8, detail(next, 0));
  assert.equal((await pick()).comparison.price_direction, "down");
  assert.deepEqual(await pick({ market: "kr" }), { reason: "latest", case_id: 7, verified_at: null, comparison: null });
  assert.deepEqual(await pick({ from_date: "2040-01-01" }), { reason: "empty", case_id: null, verified_at: null, comparison: null });
  assert.equal(calls.includes("/api/cases/7"), false);
});

test("preview exposes the strict read-only endpoint, rejects bad filters, and reports transient failure", async t => {
  const server = previewServer(undefined, undefined, undefined, async params => {
    if (params.market === "us") throw Error("unavailable");
    return params;
  });
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  t.after(() => server.close());
  const path = "http://127.0.0.1:" + server.address().port + "/v4/data/research-pick";
  for (const query of ["?market=all", "?foo=1", "?from_date=2026-02-30", "?from_date=2026-11-10&to_date=2026-10-21",
    "?market=kr&market=us"]) assert.equal((await fetch(path + query)).status, 400);
  const valid = await fetch(path + "?market=kr&from_date=2026-11-10");
  assert.deepEqual(await valid.json(), { market: "kr", from_date: "2026-11-10" });
  assert.equal((await fetch(path, { method: "HEAD" })).status, 200);
  assert.equal((await fetch(path, { method: "POST" })).status, 405);
  assert.equal((await fetch(path + "?market=us")).status, 503);
});
