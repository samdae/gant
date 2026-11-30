import assert from "node:assert/strict";
import { test } from "node:test";
import { dashboardScheduleSummary } from "../src/lib/scheduleSummary.ts";

const now = "2026-11-30T23:25:00Z";
const yesterday = "2026-11-30T08:00:00Z";
const next = "2026-12-02T07:00:00+09:00";
const schedule = (ticker, status, created_at) => ({ ticker, next_run_time: next, latest_cycle: { status, created_at } });
const summary = { total: 6, done: 5, running: 1, failed: 0, skipped: 0, pending: 0, as_of: now };
const tickers = Array.from({ length: 8 }, (_, i) => "WAIT" + i);
const queue = { running: "KO", pending: tickers, total: 9 };
const rows = [
  ...Array.from({ length: 5 }, (_, i) => schedule("DONE" + i, "done", now)),
  schedule("KO", "running", now), ...tickers.map(ticker => schedule(ticker, "done", yesterday)),
];

test("a queue-aware summary is authoritative without reading schedule history", async () => {
  const current = { ...summary, total: 14, pending: 8, pending_source: "queue" };
  assert.equal(await dashboardScheduleSummary(current, null, assert.fail), current);
});

test("an older single-worker batch counts all tickers, including across the UTC date boundary", async () => {
  const value = await dashboardScheduleSummary(summary, queue, async () => rows);
  assert.deepEqual(value, { ...summary, pending: 8, total: 14 });
  assert.equal(await dashboardScheduleSummary(summary, { running: "KO", pending: [], total: 1 }, assert.fail), summary);
});

test("ambiguous retries, independent snapshots, partial batches and mixed work stay unknown", async () => {
  const read = async (s = summary, q = queue, configs = rows) =>
    dashboardScheduleSummary(s, q, async () => configs);
  for (const field of ["skipped", "failed", "pending"]) {
    assert.equal(await read({ ...summary, total: 7, [field]: 1 }), null);
  }
  assert.equal(await read(summary, { ...queue, running: "OTHER" }), null);
  assert.equal(await read(summary, { ...queue, pending: [...tickers, tickers[0]], total: 10 }), null);
  assert.equal(await read(summary, queue, rows.slice(1)), null);
  assert.equal(await read(summary, queue, [...rows, schedule("MISSING", "done", yesterday)]), null);
  assert.equal(await read(summary, queue, rows.map(row => row.ticker === "WAIT0" ? schedule("WAIT0", "failed", yesterday) : row)), null);
  assert.equal(await read(summary, queue, rows.map(row => row.ticker === "KO" ? schedule("KO", "running", "2026-12-01T00:01:00Z") : row)), null);
  assert.equal(await dashboardScheduleSummary(summary, queue, async () => { throw new Error("unavailable"); }), null);
});
