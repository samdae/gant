import { publicJson } from "./api/publicReads";

export const columnPageSize = 20;

export type ColumnTag = { key: string; label: string; count?: number };
export type ColumnRow = {
  post_id: string;
  title: string;
  published_at: string;
  category: string;
  channels?: string[];
};
export type ColumnComment = {
  summary?: string;
  consulted_post_ids?: string[];
  takeaway: string;
  watch: string;
  basis: "full_text" | "summary" | "excerpt" | "title";
  generated_at: string;
  model: string;
};
export type DailyRow = ColumnRow & Partial<Pick<ColumnComment, "summary" | "takeaway" | "watch" | "basis">>;
export type ColumnList = { total: number; posts: ColumnRow[]; offset: number; limit: number; tag?: ColumnTag | null };
export type DailyColumns = { total: number; posts: DailyRow[]; day: string };
type RelatedColumn = {
  post_id: string; title: string; published_at: string; reason: string; kind: string;
  verification?: { question: string; reason: string; insight?: string; kind: string; direction: "outgoing" | "incoming" };
};
export type ColumnSeries = {
  title: string;
  entries: (Pick<ColumnRow, "post_id" | "title" | "published_at"> & { label: string })[];
};
export type ColumnDetail = ColumnRow & {
  author: string;
  url?: string;
  license_url?: string;
  text?: string;
  preview?: string;
  summary_ko?: string;
  comment: ColumnComment | null;
  tags?: ColumnTag[];
  series?: ColumnSeries[];
  related: RelatedColumn[];
  later_related?: RelatedColumn[];
};

export type ColumnLocation = { search: string; tag: string; page: number; day: string; archive: boolean };
export function columnLocation(raw: string): ColumnLocation {
  const query = new URLSearchParams(raw);
  const value = query.get("page") || "";
  const page = /^\d{1,6}$/.test(value) ? Math.max(1, Number(value)) : 1;
  const day = query.get("day") || "";
  const tag = query.get("tag") || "";
  return {
    search: (query.get("q") || "").trim().slice(0, 160),
    tag: /^[\p{L}\p{N}]{1,48}$/u.test(tag) ? tag : "",
    page, day: /^\d{4}-\d\d-\d\d$/.test(day) ? day : "",
    archive: query.get("view") === "archive" || Boolean(query.get("q")?.trim()) || Boolean(tag) || page > 1,
  };
}

export function columnHref(view?: Partial<ColumnLocation>, id?: string, tab?: string) {
  const query = new URLSearchParams();
  if (view?.archive) query.set("view", "archive");
  if (view?.search) query.set("q", view.search);
  if (view?.tag) query.set("tag", view.tag);
  if (view?.page && view.page > 1) query.set("page", String(view.page));
  if (view?.day && !view?.archive) query.set("day", view.day);
  if (id && tab && tab !== "comment") query.set("tab", tab);
  return "#/columns" + (id ? "/" + encodeURIComponent(id) : "") + (query.size ? "?" + query : "");
}

const base = "/v4/data/columns";
export function fetchDailyColumns(day: string, signal?: AbortSignal) {
  const query = new URLSearchParams(day ? {day} : {daily: "1"});
  return publicJson<DailyColumns>(base + "?" + query, {signal, errorMessage: "데일리 컬럼을 불러올 수 없습니다."});
}
export function fetchColumnList(search: string, offset: number, limit: number, signal?: AbortSignal, tag = "") {
  const query = new URLSearchParams({ offset: String(offset), limit: String(limit) });
  if (search) query.set("q", search);
  if (tag) query.set("tag", tag);
  return publicJson<ColumnList>(base + "?" + query, {signal, errorMessage: "컬럼 목록을 불러올 수 없습니다."});
}
export function fetchColumn(id: string, signal?: AbortSignal) {
  return publicJson<ColumnDetail>(base + "/" + encodeURIComponent(id), {
    signal, errorMessage: "컬럼을 불러올 수 없습니다.", notFoundMessage: "이 컬럼은 공개 목록에 없습니다.",
  });
}

const sourceDate = new Intl.DateTimeFormat("ko-KR", {
  timeZone: "Asia/Seoul", year: "numeric", month: "long", day: "numeric",
});
const sourceTime = new Intl.DateTimeFormat("ko-KR", {
  timeZone: "Asia/Seoul", hour: "2-digit", minute: "2-digit", hourCycle: "h23",
});
export function columnDate(iso: string, withTime = false) {
  const value = Date.parse(iso);
  return Number.isFinite(value) ? sourceDate.format(value) + (withTime ? " " + sourceTime.format(value) : "") : "";
}
export function columnBasis(basis?: ColumnComment["basis"]) {
  return basis ? {full_text: "원문 본문", summary: "보관 요약", excerpt: "원문 발췌", title: "글 제목"}[basis] : "";
}

export function distinctSummary(comment?: Partial<ColumnComment> | null) {
  const summary = comment?.summary?.trim();
  return summary && summary !== comment?.takeaway?.trim() && summary !== comment?.watch?.trim() ? summary : "";
}
