// Article citations can point to background reading. A follow-up title must also
// identify the earlier article, and an ambiguous citation cannot join two series.
const followMark = /A\s*\/\s*S|후속(?:편|글|\s*이야기|(?=\s*(?:\(|$)))|속편|후일담|외전|번외(?:편)?/iu;
const updateMark = /업데이트|경과\s*보고/u;
const reviewMark = /후기\s*$/u;
const removeMarks = /(?:빠른\s*|간단(?:한)?\s*)?A\s*\/\s*S(?:의\s*A\s*\/\s*S)?|후속(?:편|글|\s*이야기|(?=\s*(?:\(|$)))|속편|후일담|외전|번외(?:편)?|업데이트|경과\s*보고|후기\s*$/giu;
const compact = text => text.toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");
const topic = text => text.replace(/이번주|오늘|근황|이야기|현황|어떻게(?:될까|됐을까)?|들여다보자|알아보자|어디까지왔나|무엇일까|가능할까|있을까|무슨일|오르는이유|내리는이유|정리해보자|주절주절|총정리|결과는|된이유/gu, "");
const trigrams = text => new Set(Array.from({ length: Math.max(0, text.length - 2) }, (_, i) => text.slice(i, i + 3)));
const genericWords = new Set("근황 오늘 이번 최근 정리 결과 상황 현재 이것 이유 비밀 이번주 다음 어떤 어떻게 진짜 정말 주가 이제 끝난 무엇 빠른 간단 발표 이야기".split(" "));

function titleData(row) {
  const title = row.title.normalize("NFKC").trim();
  const [main, note = ""] = title.split(/\s*[(（]\s*feat\.?\s*[:,]?\s*/iu, 2);
  const clean = text => text.replace(removeMarks, "").replace(/\(\s*\)/gu, "").replace(/[.·,\s]+$/u, "").trim();
  const display = clean(main) || main;
  const noteMark = note.match(followMark);
  const kind = followMark.test(title) ? (/외전|번외/u.test(title) ? "외전" : "후속")
    : updateMark.test(main) ? "업데이트" : reviewMark.test(main) ? "후기" : "";
  const anchor = text => {
    const key = compact(clean(text));
    const core = topic(key);
    const words = clean(text).toLowerCase().split(/[^\p{L}\p{N}]+/u)
      .map(w => w.replace(/(?:에서는|에서|하고|에는|으로|과|와|이|가|을|를|의|은|는|에)$/u, ""))
      .filter(w => w.length >= 2 && !genericWords.has(w));
    return { key, core, grams: trigrams(core), words: new Set(words) };
  };
  const primary = anchor(main);
  const anchors = [primary];
  if (noteMark && !followMark.test(main)) {
    // Some titles name the article being continued inside "(feat … A/S)".
    const subject = note.slice(0, noteMark.index).split(/[,;]/u).at(-1).trim();
    if (subject) anchors.push(anchor(subject));
  }
  const subtitles = note.split(/[,，]/u).map(s => compact(clean(s)));
  return { row, id: row.post_id, time: Date.parse(row.published_at), display, primary, anchors, subtitles, kind };
}

function linkedScore(from, to) {
  if (!from.key || !to.key) return 0;
  if (from.key === to.key) return 1;
  const short = from.key.length < to.key.length ? from : to;
  const long = short === from ? to : from;
  // Korean titles often add a short lead-in to the complete original headline.
  if (short.key.length >= 6 && short.core.length >= 4 && long.key.includes(short.key)) return .9;
  let shared = 0;
  for (const t of from.grams) if (to.grams.has(t)) shared++;
  if (shared < 4) return 0;
  const coverage = shared / Math.min(from.grams.size, to.grams.size);
  const dice = 2 * shared / (from.grams.size + to.grams.size);
  const commonWords = [...from.words].filter(w => to.words.has(w)).length;
  // A long company name alone can dominate a character score even where one
  // post discusses its dividend and the other its factory. Require two cues.
  if (commonWords < 2 || !(coverage >= .48 && dice >= .36 || commonWords >= 3 && dice >= .29)) return 0;
  return .48 * coverage + .38 * dice;
}

function identifiable(key) {
  // A weekly opener or an undated "market today?" can recur with unrelated subjects.
  return topic(key).length >= 6 && !/^(?:이번주|오늘|지금|내일|이번달|주절주절)|^.*(?:중요한일정|봐야할한가지|포트폴리오근황)/u.test(key);
}

export function followupSeries(rows) {
  const records = [...rows].map(titleData).sort((a, b) => a.time - b.time || a.id.localeCompare(b.id));
  const prior = new Map(), byKey = new Map(), root = new Map(), groups = new Map();
  for (const item of records) {
    const { id, primary, kind, time } = item;
    let first = id;
    const declarations = item.row.author_followup_ids;
    const named = Array.isArray(declarations) && declarations.length === 1 ? prior.get(declarations[0]) : null;
    // The archive collector found one explicitly named earlier instalment in
    // the author's text. Recheck its identity against this public index.
    if (named && named.time < time && item.row.linked_post_ids?.includes(named.id)) {
      first = root.get(named.id);
      item.kind ||= "후속";
    } else if (kind) {
      const candidates = new Map();
      for (const linkedId of item.row.linked_post_ids || []) {
        const earlier = prior.get(linkedId);
        if (!earlier || earlier.time >= time) continue;
        const score = Math.max(...item.anchors.map(a =>
          a.key.length >= 6 && earlier.subtitles.includes(a.key) ? .95 : linkedScore(a, earlier.primary)));
        if (!score) continue;
        const oldRoot = root.get(linkedId);
        candidates.set(oldRoot, Math.max(candidates.get(oldRoot) || 0, score));
      }
      const ranked = [...candidates].sort((a, b) => b[1] - a[1]);
      if (ranked.length && (!ranked[1] || ranked[0][1] - ranked[1][1] >= .10)) {
        first = ranked[0][0];
      } else if (!ranked.length && !["업데이트", "후기"].includes(kind) && identifiable(primary.key)) {
        // Identical full titles may reconnect an omitted hyperlink. Multiple roots
        // with that title can be different instalments, so require a single origin.
        const matches = byKey.get(primary.key) || [];
        const origins = new Set(matches.filter(old => old.time < time).map(old => root.get(old.id)));
        if (origins.size === 1) first = [...origins][0];
      }
    }
    root.set(id, first);
    if (first !== id) {
      if (!groups.has(first)) groups.set(first, [prior.get(first)]);
      groups.get(first).push(item);
    }
    prior.set(id, item);
    if (!byKey.has(primary.key)) byKey.set(primary.key, []);
    byKey.get(primary.key).push(item);
  }
  const series = [...groups.values()].map(members => ({
    title: members[0].display,
    entries: members.map(({ row, kind }) => ({
      post_id: row.post_id, title: row.title, published_at: row.published_at, label: kind || "앞선 글",
    })),
  }));
  return [...series, ...declaredSeries(prior)];
}

// Two independently published columns name these three earlier articles as a
// series. The later columns reporting that fact are not instalments themselves.
// Bind the declaration to the archived revisions that were actually reviewed.
const pfWitnesses = [
  ["223885681167", "ab845913bb8b636cf641b0fbeb016ec838ef2702d793e529600cbde7cd762825"],
  ["223672379928", "f07290ffea041852bad51b7fb3bde4d05f1df96fd9f81a8c0732572a0e202ed1"],
];
const pfArticles = [
  ["223352591525", "9c8d45e9a9227a71f4ae311d632d4c02f06b7a11eb033e69eb97359a2b5a99e5", "지식산업센터"],
  ["223353712000", "9d304e5b34c4bae9a45ab4f2ea4eb3eb1b0e1a2f0f27f19b9725d35d51b0cc64", "생활형 숙박시설"],
  ["223354621578", "dff16a08d655a3bcf39ecd4e5478f98b3f48c580f889944b04142cd38dcd4d79", "저온 물류센터"],
];

function declaredSeries(prior) {
  const corroborated = pfWitnesses.some(([id, revision]) => {
    const row = prior.get(id)?.row;
    return row?.content_sha256 === revision && pfArticles.every(([member]) => row.linked_post_ids?.includes(member));
  });
  if (!corroborated) return [];
  const entries = [];
  for (const [id, revision, label] of pfArticles) {
    const row = prior.get(id)?.row;
    if (row?.content_sha256 === revision) {
      entries.push({ post_id: id, title: row.title, published_at: row.published_at, label });
    }
  }
  return entries.length >= 2 ? [{ title: "부동산 PF 부실 3대장", entries }] : [];
}
