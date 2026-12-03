export const commentaryPath = "/v4/data/performance-commentary";
const writerEndpoint = "http://127.0.0.1:8014/api/performance-commentary";
const markets = new Set(["all", "kr", "us"]);

function positiveCount(n, max) {
  return Number.isSafeInteger(n) && n > 0 && n <= max;
}

function fraction(n) {
  return typeof n === "number" && n >= 0 && n <= 1;
}

function instant(s) {
  return typeof s === "string" && /^\d{4}-\d{2}-\d{2}(?:T[\d:.]+(?:Z|[+-]\d\d:\d\d))?$/.test(s)
    && Number.isFinite(Date.parse(s));
}

// Only the recorded numbers underlying the text may appear in its figures.
function publicMetrics(raw, total) {
  const cal = raw?.debate_calibration;
  const pair = raw?.single_vs_debate;
  return {
    debate_calibration: cal && positiveCount(cal.n, total) && fraction(cal.mean_probability) && fraction(cal.observed_rate)
      ? { n: cal.n, mean_probability: cal.mean_probability, observed_rate: cal.observed_rate } : null,
    single_vs_debate: pair && positiveCount(pair.n, total) && positiveCount(pair.distinct_tickers, pair.n)
      && positiveCount(pair.distinct_entry_dates, pair.n) && fraction(pair.single_brier) && fraction(pair.debate_brier)
      ? { n: pair.n, distinct_tickers: pair.distinct_tickers, distinct_entry_dates: pair.distinct_entry_dates,
          single_brier: pair.single_brier, debate_brier: pair.debate_brier } : null,
  };
}

function publicCommentary(raw, market) {
  const record = raw?.commentary;
  if (record === null) return { commentary: null };
  if (!record || record.market !== market || !Number.isSafeInteger(record.scored_count) || record.scored_count < 0
      || !instant(record.as_of) || !instant(record.generated_at)) throw Error("Invalid saved commentary");
  const result = { market, scored_count: record.scored_count, as_of: record.as_of, generated_at: record.generated_at };
  for (const key of ["headline", "calibration", "methods", "memory"]) {
    if (typeof record[key] !== "string" || !record[key].trim()) throw Error("Incomplete saved commentary");
    result[key] = record[key];
  }
  return { commentary: { ...result, metrics: publicMetrics(record.metrics, record.scored_count) } };
}

async function readCommentary(fetchImpl, market) {
  const response = await fetchImpl(writerEndpoint + "?market=" + market, {
    method: "GET", redirect: "error", cache: "no-store",
    signal: AbortSignal.timeout(5000), headers: { Accept: "application/json" },
  });
  if (!response.ok || !response.headers.get("content-type")?.includes("application/json")) {
    await response.body?.cancel();
    throw Error("Commentary unavailable");
  }
  let length = 0;
  const chunks = [];
  for await (const chunk of response.body) {
    length += chunk.length;
    if (length > 96 * 1024) throw Error("Commentary payload too large");
    chunks.push(chunk);
  }
  return publicCommentary(JSON.parse(Buffer.concat(chunks).toString("utf8")), market);
}

export function performanceCommentaryMiddleware(fetchImpl = fetch) {
  return async (req, res, next) => {
    if (req.url?.split("?", 1)[0] !== commentaryPath) return next();
    res.setHeader("Cache-Control", "no-store");
    if (req.method !== "GET") {
      res.writeHead(405, { Allow: "GET" }); res.end(); return;
    }
    const params = new URLSearchParams(req.url.slice(commentaryPath.length));
    const market = params.get("market");
    if (params.size !== 1 || !markets.has(market)) {
      res.writeHead(400); res.end(); return;
    }
    try {
      const body = JSON.stringify(await readCommentary(fetchImpl, market));
      res.writeHead(200, { "Content-Type": "application/json; charset=utf-8", "Content-Length": Buffer.byteLength(body) });
      res.end(body);
    } catch {
      res.writeHead(503, { "Retry-After": "15" });
      res.end();
    }
  };
}
