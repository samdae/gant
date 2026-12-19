import type { Call } from "./reportPulse";

export type ReplaySummary = { ticker: string; job_id: number; cycle: number; session: string };
export type Replay = ReplaySummary & {
  original_at: string;
  observed_at: string;
  archived_at?: string;
  late_observation: boolean;
  generated_at: string;
  close: number;
  currency: "USD" | "KRW";
  news_status: "partial" | "available" | "empty" | "unavailable";
  news_count: number;
  latest_news_at?: string | null;
  decision: Call;
  rationale: string;
  market: string;
  news: string;
  bull: string;
  bear: string;
  risk: string;
  executed_action: Call;
  executed_shares: number;
  cash_after: number;
  shares_after: number;
  sources: Array<{ ref: string; title: string; url: string }>;
};

export function replayLink(row: ReplaySummary) {
  return "#/reports/" + encodeURIComponent(row.ticker.toLowerCase()) + "?replay=" + row.job_id;
}

// Replays are published incrementally, outside the regular report cache.
export function fetchReplays(signal: AbortSignal): Promise<ReplaySummary[]>;
export function fetchReplays(signal: AbortSignal, ticker: string): Promise<Replay[]>;
export async function fetchReplays(signal: AbortSignal, ticker?: string) {
  const url = "/v4/data/replays" + (ticker ? "?ticker=" + encodeURIComponent(ticker) : "");
  const response = await fetch(url, { signal, cache: "no-store", redirect: "error" });
  if (!response.ok) throw Error("Replay read failed");
  const rows = await response.json();
  if (!Array.isArray(rows) || (ticker && rows.some(row => row.ticker !== ticker))) throw Error("Invalid replay data");
  return rows;
}
