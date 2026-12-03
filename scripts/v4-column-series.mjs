import { followupSeries } from "./v4-column-followups.mjs";

const day = 86400000;
const compact = text => text.normalize("NFKC").toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");
const published = row => Date.parse(row.published_at);
const byDate = (a, b) => published(a) - published(b) || a.post_id.localeCompare(b.post_id);
const keyOf = title => compact(title)
  // The author spells out this abbreviation in the titles of the later installments.
  .replace(/^늦생시늦었다고생각할때(?:가)?시작일경우가많다$|^늦었다고생각할때(?:가)?시작일경우가많다$/, "늦생시");
const withoutNote = title => title.replace(/\s*\(\s*(?:feat\b\.?|ver\s*\.|ft\s*\.)[^()]*(?:\([^()]*\)[^()]*)*\)?/giu, " ").trim();
const special = /^(.*?)(?:\s|[([{·:–—-])*?(외전|번외|특별편|부록|에필로그|프롤로그|종합편|종합)(?:\s*([1-9]\d?))?[)\]}]?$/u;
const ordinal = /^(.*?)(?:\s*[([{]\s*(상|중|하)[)\]}]|\s+(상|중|하)편)$/u;
const numeric = /^(.*?)(?:\s+(?:제\s*|part\s+)|\s*[([{]?\s*)([1-9]\d?)(?:\s*[-–]\s*([1-9]\d?))?\s*(?:편|부|회|화|탄)?[)\]}]?$/iu;

function chapter(text) {
  const extra = text.match(special);
  if (extra) return { stem: extra[1], label: extra[2] + (extra[3] ? " " + extra[3] : ""), order: null };
  const ordered = text.match(ordinal);
  if (ordered) {
    const part = ordered[2] || ordered[3];
    return { stem: ordered[1], label: part + "편", order: ("상중하".indexOf(part) + 1) * 100 };
  }
  const number = text.match(numeric);
  if (!number || /(?:\btop|랭킹|상위|순위)$/iu.test(number[1].trimEnd())) return;
  const [, stem, part, subpart] = number;
  if (/[A-Za-z\d.]$/u.test(stem) && !/\s|[([]/u.test(text[stem.length])) return;
  return { stem, label: part + (subpart ? "-" + subpart : "") + "편", order: Number(part) * 100 + Number(subpart || 0) };
}

function describe(row) {
  const title = row.title.normalize("NFKC").trim();
  const main = withoutNote(title);
  const feat = title.match(/\(\s*feat\b\.?\s+([^()]+)\)\s*$/iu)?.[1];
  // In this archive an episode can be the main title or a named series in the subtitle.
  const sources = [main, main.replace(/\s*\([^()]+\)\s*$/u, "")];
  if (feat) sources.push(feat);
  if (/\d+\s*,/u.test(main) && !/a\s*\/\s*s/iu.test(main)) sources.push(main.split(/(?<=\d)\s*,/u)[0]);
  for (const source of sources) {
    const item = chapter(source.trim());
    if (!item) continue;
    const stem = item.stem.replace(/^\s*\((?:주식|경제)\)\s*/u, "").trim();
    const key = keyOf(stem);
    if (key.length >= 2) return { row, ...item, stem, key };
  }
  return null;
}

function similarStem(a, b) {
  const short = a.length <= b.length ? a : b, long = a.length <= b.length ? b : a;
  const pieces = new Set();
  for (let i = 1; i < short.length; i++) pieces.add(short.slice(i - 1, i + 1));
  const shared = [...pieces].filter(p => long.includes(p)).length;
  return { shared, coverage: shared / Math.max(1, pieces.size) };
}

function numberedSeries(rows) {
  const byId = new Map(rows.map(row => [row.post_id, row]));
  const parts = rows.map(describe).filter(Boolean);
  const byKey = new Map(), membership = new Map(), groups = new Set();
  for (const part of parts.filter(p => p.order !== null).sort((a,b) => byDate(a.row,b.row))) {
    let group = byKey.get(part.key);
    // A restarted series may reuse the exact title and chapter numbers years later.
    if (!group || group.parts.some(p => p.order === part.order) ||
        part.order === 100 && published(part.row) - published(group.parts.at(-1).row) > 3 * day) {
      group = { parts: [], extras: [] };
      groups.add(group);
      byKey.set(part.key, group);
    }
    group.parts.push(part);
    membership.set(part.row.post_id, group);
  }

  // Renamed chapters require adjacent printed numbers and evidence in the author's links.
  const numberedById = new Map(parts.filter(p => p.order !== null).map(p => [p.row.post_id, p]));
  for (const a of numberedById.values()) {
    for (const id of a.row.linked_post_ids ?? []) {
      const b = numberedById.get(id);
      if (!b || a.key === b.key || Math.abs(a.order-b.order) !== 100) continue;
      const statedContinuation = a.order > b.order && a.row.author_followup_ids?.includes(id) ||
        b.order > a.order && b.row.author_followup_ids?.includes(a.row.post_id);
      const parentheticalAlias = compact(a.stem.replace(/\([^()]+\)/gu, "")) === compact(b.stem.replace(/\([^()]+\)/gu, ""));
      if (!statedContinuation && Math.abs(published(a.row) - published(b.row)) > (parentheticalAlias ? 180 : 10) * day) continue;
      const ga = membership.get(a.row.post_id), gb = membership.get(id);
      if (ga === gb || ga.parts.some(p => gb.parts.some(q => q.order === p.order))) continue;
      const {shared, coverage} = similarStem(a.key, b.key);
      const reciprocal = b.row.linked_post_ids?.includes(a.row.post_id);
      if (!statedContinuation && !parentheticalAlias && (shared < 3 || coverage < (reciprocal ? .22 : .72))) continue;
      ga.parts.push(...gb.parts);
      for (const part of gb.parts) membership.set(part.row.post_id, ga);
      groups.delete(gb);
    }
  }
  for (const group of groups) group.parts.sort((a,b) => a.order-b.order);

  // Extras sometimes omit a prefix from the series title (e.g. 휴일에 읽는).
  for (const extra of parts.filter(p => p.order === null)) {
    const matches = [...groups].filter(g => g.parts.some(p => p.key === extra.key ||
      (extra.row.linked_post_ids?.includes(p.row.post_id) || p.row.linked_post_ids?.includes(extra.row.post_id)) &&
      (p.key.endsWith(extra.key) || extra.key.endsWith(p.key))));
    const cited = matches.filter(g => g.parts.some(p => extra.row.linked_post_ids?.includes(p.row.post_id) ||
      p.row.linked_post_ids?.includes(extra.row.post_id)));
    const eligible = cited.length ? cited : matches.filter(g => g.parts.some(p =>
      Math.abs(published(p.row) - published(extra.row)) < 180 * day));
    if (eligible.length === 1) eligible[0].extras.push(extra);
  }

  const result = [];
  for (const g of groups) {
    const first = g.parts[0], chapters = g.parts.map(p => entry(p.row, p.label));
    if (first.order > 100) {
      // Prefer the author's explicit link. For a unique adjacent exact-title original
      // followed by chapter 2, the two titles themselves identify the sequence.
      const earlier = new Set();
      for (const part of g.parts) for (const id of part.row.linked_post_ids ?? []) {
        const row = byId.get(id);
        if (!row || numberedById.has(id) || published(row) > published(first.row)) continue;
        const titleKey = keyOf(withoutNote(row.title));
        const { shared, coverage } = similarStem(titleKey, part.key);
        if (titleKey === part.key || (shared >= 5 && coverage >= .78 &&
            Math.min(titleKey.length, part.key.length) >= .52 * Math.max(titleKey.length, part.key.length))) earlier.add(row);
      }
      if (!earlier.size && first.order === 200) {
        for (const row of rows) if (!numberedById.has(row.post_id) && keyOf(withoutNote(row.title)) === first.key &&
          published(row) <= published(first.row) && published(first.row) - published(row) <= 14 * day) earlier.add(row);
      }
      if (earlier.size === 1) chapters.unshift(entry([...earlier][0], "원글"));
    }
    chapters.push(...g.extras.sort((a,b) => byDate(a.row,b.row)).map(p => entry(p.row, p.label)));
    if (chapters.length >= 2) result.push({ title: first.stem, entries: chapters });
  }
  return result;
}

function entry(row, label) {
  return { post_id: row.post_id, title: row.title, published_at: row.published_at, label };
}

export function buildColumnSeries(rows) {
  const groups = numberedSeries(rows);
  for (const follow of followupSeries(rows)) {
    const ids = new Set(follow.entries.map(e => e.post_id));
    const overlap = groups.map(g => ({group:g, count:g.entries.filter(e => ids.has(e.post_id)).length})).filter(m => m.count);
    if (overlap.some(m => m.count === ids.size)) continue;
    // An A/S of chapter 2 belongs in the book's contents even when it only cites chapter 2.
    const followTitle = keyOf(chapter(follow.title)?.stem.trim() || follow.title);
    if (overlap.length === 1 && (overlap[0].count >= 2 || keyOf(overlap[0].group.title) === followTitle)) {
      const group = overlap[0].group;
      const existing = new Set(group.entries.map(e => e.post_id));
      const added = follow.entries.filter(e => !existing.has(e.post_id));
      const preceding = added.filter(e => published(e) < published(group.entries[0]));
      if (preceding.length && group.entries[0].label === "원글") group.entries[0].label = "본편";
      group.entries.unshift(...preceding.map(e => ({ ...e, label: "앞선 글" })));
      const included = new Set(group.entries.map(e => e.post_id));
      group.entries.push(...added.filter(e => !included.has(e.post_id)));
    } else groups.push(follow);
  }
  const membership = new Map();
  for (const group of groups) for (const item of group.entries) {
    if (!membership.has(item.post_id)) membership.set(item.post_id, []);
    membership.get(item.post_id).push(group);
  }
  return membership;
}
