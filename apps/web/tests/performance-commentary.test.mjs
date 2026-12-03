import assert from "node:assert/strict";
import { once } from "node:events";
import { test } from "node:test";
import { previewServer } from "../../../scripts/v4-preview.mjs";

const saved = {
  market: "kr", scored_count: 10, as_of: "2026-12-03T11:00:00Z", generated_at: "2026-12-03T12:00:00Z",
  headline: "발행된 해설", calibration: "확률 해석", methods: "방법 비교", memory: "기억 효과",
  metrics: {
    debate_calibration: { n: 10, mean_probability: 0.49, observed_rate: 0.8 },
    single_vs_debate: { n: 7, distinct_tickers: 4, distinct_entry_dates: 3, single_brier: 0.39, debate_brier: 0.31 },
  },
};

async function viewer(t, upstream) {
  const calls = [];
  const server = previewServer("", undefined, undefined, undefined, (url, options) => {
    calls.push({ url, options });
    return upstream();
  });
  server.listen(0, "127.0.0.1");
  await once(server, "listening");
  t.after(() => server.close());
  const endpoint = "http://127.0.0.1:" + server.address().port + "/v4/data/performance-commentary";
  return { calls, get: (query, options) => fetch(endpoint + query, options) };
}

test("v4 only reads the fixed writer resource and projects published fields", async t => {
  const body = structuredClone(saved);
  body.draft = "internal";
  body.metrics.debate_calibration.extra = "internal";
  const { calls, get } = await viewer(t, () => Response.json({ commentary: body, internal: true }));
  const response = await get("?market=kr", { headers: { Cookie: "visitor=1", Authorization: "Bearer visitor" } });
  assert.equal(response.status, 200);
  assert.equal(response.headers.get("Cache-Control"), "no-store");
  assert.deepEqual(await response.json(), { commentary: saved });
  assert.equal(calls[0].url, "http://127.0.0.1:8014/api/performance-commentary?market=kr");
  assert.equal(calls[0].options.method, "GET");
  assert.equal(calls[0].options.redirect, "error");
  assert.deepEqual(calls[0].options.headers, { Accept: "application/json" });
});

test("unsupported methods and filters never cause an upstream request", async t => {
  const { calls, get } = await viewer(t, () => Response.json({ commentary: null }));
  for (const method of ["HEAD", "POST", "PUT"]) {
    const response = await get("?market=all", { method });
    assert.equal(response.status, 405);
    assert.equal(response.headers.get("allow"), "GET");
  }
  for (const query of ["", "?market=", "?market=xx", "?market=us&market=kr", "?market=all&from_date=2026-01-01"]) {
    assert.equal((await get(query)).status, 400, query);
  }
  assert.equal(calls.length, 0);
  for (const market of ["all", "kr", "us"]) {
    const response = await get("?market=" + market);
    assert.equal(response.status, 200);
    assert.deepEqual(await response.json(), { commentary: null });
  }
});

test("absent, invalid and unavailable snapshots cannot leak or mix markets", async t => {
  let upstream = () => Response.json({ commentary: null });
  const { get } = await viewer(t, () => upstream());
  for (const broken of [
    () => { throw Error("private upstream failure"); },
    () => new Response("private", { status: 503 }),
    () => new Response("<p>private</p>", { headers: { "Content-Type": "text/html" } }),
    () => Response.json({ commentary: { ...saved, market: "us" } }),
    () => Response.json({ commentary: { ...saved, generated_at: null } }),
  ]) {
    upstream = broken;
    const r = await get("?market=kr");
    assert.equal(r.status, 503);
    assert.equal(await r.text(), "");
  }
  upstream = () => Response.json({ commentary: { ...saved, metrics: {
    debate_calibration: { ...saved.metrics.debate_calibration, mean_probability: 1.2 },
    single_vs_debate: { ...saved.metrics.single_vs_debate, n: 100 },
  } } });
  const r = await get("?market=kr");
  assert.equal(r.status, 200);
  const { commentary } = await r.json();
  assert.equal(commentary.headline, saved.headline);
  assert.deepEqual(commentary.metrics, { debate_calibration: null, single_vs_debate: null });
});
