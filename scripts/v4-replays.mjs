import { open } from "node:fs/promises";
import { join } from "node:path";

export const replaysPath = "/v4/data/replays";
const tickerPattern = /^[A-Z0-9][A-Z0-9.-]{0,19}$/;
const actions = new Set(["BUY", "SELL", "HOLD"]);
const proseFields = ["market", "news", "bull", "bear", "risk", "rationale"];
const instant = value => typeof value === "string" && /^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?(?:Z|[+-]\d\d:\d\d)$/.test(value)
  && Number.isFinite(Date.parse(value));
const positiveId = n => Number.isSafeInteger(n) && n > 0;
const text = value => typeof value === "string" && value.length <= 16000 && value.trim().length > 0;

async function readSnapshot() {
  const file = join(process.env.LOCALAPPDATA, "TradingAgentsForecastLab", "replays", "public.json");
  const handle = await open(file, "r");
  try {
    const stat = await handle.stat();
    if (!stat.isFile() || stat.size > 16 * 1024 * 1024) throw Error("Invalid replay export");
    return JSON.parse(await handle.readFile("utf8"));
  } finally {
    await handle.close();
  }
}

// A public export must still pass a second, narrow allowlist at the HTTP boundary.
function project(row, ticker) {
  const { ticker: symbol, job_id, cycle, session, original_at, observed_at, archived_at,
    generated_at, late_observation, close, currency, news_status, news_count, latest_news_at, decision,
    executed_action, executed_shares, cash_after, shares_after, citations, sources } = row;
  if (typeof symbol !== "string" || !tickerPattern.test(symbol) || !positiveId(job_id) || !positiveId(cycle)
      || typeof session !== "string" || !/^\d{4}-\d\d-\d\d$/.test(session)
      || new Date(session).toISOString().slice(0, 10) !== session
      || ![original_at, observed_at, generated_at].every(instant) || (archived_at !== undefined && !instant(archived_at))
      || typeof late_observation !== "boolean" || !Number.isFinite(close) || close <= 0 || !["USD", "KRW"].includes(currency)
      || !["partial", "available", "empty", "unavailable"].includes(news_status) || !Number.isSafeInteger(news_count) || news_count < 0
      || (latest_news_at != null && !instant(latest_news_at))
      || !actions.has(decision) || !actions.has(executed_action)
      || ![executed_shares, cash_after, shares_after].every(n => Number.isFinite(n) && n >= 0)
      || !proseFields.every(key => text(row[key]) && !/^\s*(?:\{|\[\s*[{"\[])/.test(row[key]))
      || !Array.isArray(sources) || !Array.isArray(citations)
      || !citations.every(ref => typeof ref === "string" && /^N\d{1,6}$/.test(ref))) {
    throw Error("Invalid replay");
  }
  const summary = { ticker: symbol, job_id, cycle, session };
  if (!ticker) return summary;
  const links = [];
  for (const source of sources) {
    if (!citations.includes(source?.ref) || !text(source.title) || !text(source.url)) continue;
    try {
      const url = new URL(source.url);
      if (url.protocol === "https:" && !url.username && !url.password) {
        links.push({ ref: source.ref, title: source.title, url: url.href });
      }
    } catch { /* Invalid links must not prevent reading the analysis. */ }
  }
  return { ...summary, original_at, observed_at, archived_at, generated_at, late_observation, close, currency,
    news_status, news_count, latest_news_at, decision, ...Object.fromEntries(proseFields.map(key => [key, row[key]])),
    executed_action, executed_shares, cash_after, shares_after, citations, sources: links };
}

export function replaysMiddleware(read = readSnapshot) {
  return async (req, res, next) => {
    if (req.url?.split("?", 1)[0] !== replaysPath) return next();
    res.setHeader("Cache-Control", "no-store");
    if (req.method !== "GET") {
      res.writeHead(405, { Allow: "GET" }); res.end(); return;
    }
    const params = new URLSearchParams(req.url.slice(replaysPath.length));
    const ticker = params.get("ticker")?.toUpperCase();
    if (params.size && (params.size !== 1 || !ticker || !tickerPattern.test(ticker))) {
      res.writeHead(400); res.end(); return;
    }
    try {
      const rows = await read();
      if (!Array.isArray(rows)) throw Error("Invalid replay export");
      const results = rows.filter(row => !ticker || row?.ticker === ticker)
        .map(row => project(row, ticker))
        .sort((a, b) => b.session.localeCompare(a.session) || b.job_id - a.job_id);
      if (new Set(results.map(row => row.job_id)).size !== results.length) throw Error("Ambiguous replay");
      const body = JSON.stringify(results);
      res.writeHead(200, { "Content-Type": "application/json; charset=utf-8", "Content-Length": Buffer.byteLength(body) });
      res.end(body);
    } catch {
      res.writeHead(503, { "Retry-After": "15" });
      res.end();
    }
  };
}
