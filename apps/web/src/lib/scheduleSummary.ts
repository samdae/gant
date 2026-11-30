export type ScheduleSummary = {
  total: number;
  done: number;
  failed: number;
  skipped: number;
  running: number;
  pending: number;
  pending_source?: "queue";
  as_of: string;
};

export type AnalysisQueue = { running: string | null; pending: string[]; total: number };
type Schedule = {
  ticker: string;
  next_run_time: string | null;
  latest_cycle?: { status: string; created_at: string } | null;
};

const kstDay = new Intl.DateTimeFormat("sv-SE", { timeZone: "Asia/Seoul" });

export async function dashboardScheduleSummary(
  summary: ScheduleSummary | null, queue: AnalysisQueue, loadSchedules: () => Promise<unknown>
): Promise<ScheduleSummary | null> {
  if (!summary || summary.pending_source === "queue") return summary;

  // During a rolling release an older worker reports only persisted jobs. Reconcile
  // a normal, complete batch only if all three independently cached reads agree.
  if (!Array.isArray(queue?.pending)) return null;
  const pending = new Set(queue.pending);
  if (pending.size !== queue.pending.length || summary.pending !== 0 ||
      summary.running !== Number(Boolean(queue.running)) || queue.total !== pending.size + summary.running ||
      summary.total !== summary.done + summary.failed + summary.skipped + summary.running) return null;
  if (!pending.size) return summary;
  if (!queue.running || pending.has(queue.running) || summary.skipped || summary.failed) return null;

  try {
    const schedules = await loadSchedules() as Schedule[];
    const asOf = Date.parse(summary.as_of);
    const day = kstDay.format(asOf);
    const active = schedules.find(s => s.ticker === queue.running);
    if (!active?.next_run_time || active.latest_cycle?.status !== "running") return null;

    const today = schedules.filter(s => s.latest_cycle && kstDay.format(Date.parse(s.latest_cycle.created_at)) === day);
    const completed = today.filter(s => s.latest_cycle?.status === "done");
    if (!today.includes(active) || today.length !== summary.total || completed.length !== summary.done ||
        today.some(s => Date.parse(s.latest_cycle!.created_at) > asOf)) return null;

    const batch = schedules.filter(s => s.next_run_time === active.next_run_time);
    const waiting = batch.filter(s => !today.includes(s));
    if (waiting.length !== pending.size || !waiting.every(s => pending.has(s.ticker) &&
        s.latest_cycle?.status === "done" && kstDay.format(Date.parse(s.latest_cycle.created_at)) < day)) return null;
    return { ...summary, pending: pending.size, total: summary.total + pending.size };
  } catch {
    return null;
  }
}
