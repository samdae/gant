import { readPublic } from "./v4-public-read.mjs";

export const researchPickPath = "/v4/data/research-pick";
const pageSize = 200;
const probability = value => Number.isFinite(value) && value >= 0 && value <= 1;
const kstDay = milliseconds => Math.floor((milliseconds + 9 * 3600_000) / 86_400_000);

function filters(search) {
  const params = Object.fromEntries(search);
  if (Object.keys(params).length !== search.size) throw Error("Duplicate filter");
  for (const [key, value] of search) {
    if (key === "market" && ["us", "kr"].includes(value)) continue;
    if (["from_date", "to_date"].includes(key) && /^\d{4}-\d{2}-\d{2}$/.test(value)
        && value >= "0001-01-01" && Number.isFinite(Date.parse(value))
        && new Date(value).toISOString().slice(0, 10) === value) continue;
    throw Error("Invalid filter");
  }
  if (params.from_date > params.to_date) throw Error("Inverted date range");
  return params;
}

function inRange(row, { market, from_date, to_date }) {
  return (!market || row.market === market) && (!from_date || row.data_session >= from_date)
    && (!to_date || row.data_session <= to_date);
}

async function catalogue(read) {
  const rows = [], ranked = [];
  const signal = AbortSignal.timeout(30_000);
  let before;
  for (;;) {
    const suffix = before ? "&before_id=" + before : "";
    const page = await read("/api/cases?limit=" + pageSize + suffix, signal);
    if (!Array.isArray(page) || page.length > pageSize) throw Error("Invalid case list");
    for (const row of page) {
      if (!row || !Number.isSafeInteger(row.id) || row.id <= 0 || row.id >= (before ?? Infinity)) {
        throw Error("Invalid case cursor");
      }
      before = row.id;
      rows.push(row);
      const close = Date.parse(row.exit_close_at);
      const methods = row.forecast_probabilities || {};
      if (row.status !== "matured" || !Number.isFinite(close) || !probability(methods.single)) continue;
      for (const method of ["debate", "memory"]) {
        if (!probability(methods[method])) continue;
        // Decimal-round gaps so equal published differences break ties deterministically.
        const gap = Math.round(Math.abs(methods[method] - methods.single) * 1e12);
        ranked.push({ row, method, day: kstDay(close), gap });
      }
    }
    if (page.length < pageSize) break;
    signal.throwIfAborted();
  }
  ranked.sort((a, b) => b.day - a.day || b.gap - a.gap
    || Number(b.method === "memory") - Number(a.method === "memory") || b.row.id - a.row.id);
  return { rows, ranked, details: new Map() };
}

function scoredDetail(raw, row) {
  if (raw?.id !== row.id || raw.ticker !== row.ticker || raw.market !== row.market
      || raw.data_session !== row.data_session || Date.parse(raw.exit_close_at) !== Date.parse(row.exit_close_at)) {
    throw Error("Inconsistent case identity");
  }
  const result = raw.outcome;
  if (raw.status !== "matured" || result?.status !== "scored" || ![0, 1].includes(result.actual)) return null;
  let priceDirection = null;
  if (Number.isFinite(result.entry_open) && result.entry_open > 0 && Number.isFinite(result.exit_close) && result.exit_close > 0) {
    priceDirection = result.exit_close === result.entry_open ? "flat" : result.exit_close > result.entry_open ? "up" : "down";
    if (Number(priceDirection === "up") !== result.actual) return null;
  }
  const arms = new Map((raw.arms ?? []).filter(a => a.status === "published" && probability(a.probability))
    .map(a => [a.method, a]));
  const control = arms.get("single"), comparisons = {};
  if (control?.probability !== row.forecast_probabilities.single) return null;
  for (const method of ["debate", "memory"]) {
    const arm = arms.get(method);
    if (!arm || arm.probability !== row.forecast_probabilities[method]) continue;
    // In these experiment versions single and memory use the same frozen-probability
    // prompt implementation. Check the public model AND the actual prior case.
    if (method === "memory" && (!["direction-5s-v1", "direction-5s-v2"].includes(raw.experiment_version)
        || !control.model || control.model !== arm.model || !(raw.selected_memories?.memory || raw.selected_memory))) continue;
    comparisons[method] = {
      from_method: "single", to_method: method,
      from_probability: control.probability, to_probability: arm.probability,
      actual: result.actual, price_direction: priceDirection,
    };
  }
  return comparisons;
}

export function createResearchPickReader({ read = readPublic, now = Date.now } = {}) {
  let snapshot, pending, expires = 0;
  async function directory() {
    if (snapshot && now() < expires) return snapshot;
    if (!pending) pending = catalogue(read).then(value => {
      snapshot = value;
      expires = now() + 5 * 60_000;
      return value;
    }).finally(() => { pending = undefined; });
    return pending;
  }
  return async function pick(params = {}) {
    const { rows, ranked, details } = await directory();
    const deadline = AbortSignal.timeout(15_000);
    for (const { row, method } of ranked) {
      if (!inRange(row, params)) continue;
      deadline.throwIfAborted();
      if (!details.has(row.id)) {
        const pendingDetail = read("/api/cases/" + row.id, deadline).then(raw => scoredDetail(raw, row))
          .catch(error => { details.delete(row.id); throw error; });
        details.set(row.id, pendingDetail);
      }
      const comparison = (await details.get(row.id))?.[method];
      if (comparison) return { case_id: row.id, reason: "verified", verified_at: row.exit_close_at, comparison };
    }
    const latest = rows.find(row => inRange(row, params));
    return { case_id: latest?.id ?? null, reason: latest ? "latest" : "empty", verified_at: null, comparison: null };
  };
}

export function researchPickMiddleware(pick = createResearchPickReader()) {
  return async function servePick(req, res, next) {
    if (req.url?.split("?", 1)[0] !== researchPickPath) return next();
    res.setHeader("Cache-Control", "no-store");
    if (req.method !== "GET" && req.method !== "HEAD") {
      res.writeHead(405, { Allow: "GET, HEAD" }); res.end(); return;
    }
    let params;
    try { params = filters(new URL(req.url, "http://localhost").searchParams); }
    catch { res.writeHead(400); res.end(); return; }
    try {
      const body = JSON.stringify(await pick(params));
      res.writeHead(200, { "Content-Type": "application/json; charset=utf-8", "Content-Length": Buffer.byteLength(body) });
      res.end(req.method === "HEAD" ? undefined : body);
    } catch {
      res.writeHead(503, { "Retry-After": "15" }); res.end();
    }
  };
}
