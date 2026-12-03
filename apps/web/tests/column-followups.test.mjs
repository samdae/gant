import assert from "node:assert/strict";
import test from "node:test";
import { followupSeries } from "../../../scripts/v4-column-followups.mjs";

function article(post_id, day, title, links = [], extra = {}) {
  return { post_id, published_at: `2026-01-${String(day).padStart(2, "0")}T09:00:00+09:00`, title, linked_post_ids: links, ...extra };
}
const ids = groups => groups.map(g => g.entries.map(e => e.post_id));

test("explicit followups form an ordered chain across renamed articles and skip incidental citations", () => {
  const start = article("1", 1, "꿈의 암 치료제가 모더나에서 터졌다는데 어떤걸까?");
  const other = article("2", 2, "반도체 시장 전망");
  const next = article("3", 3, "꿈의 암 치료제가 모더나에서 터졌다는데 어떤걸까? A/S", ["2","1"]);
  const changed = article("4", 4, "모더나에서 터졌다는 꿈의 암 치료제 3상결과 A/S", ["3"]);
  const series = followupSeries([changed, next, other, start]);
  assert.deepEqual(ids(series), [["1","3","4"]]);
  assert.deepEqual(series[0].entries.map(e => e.label), ["앞선 글","후속","후속"]);
});

test("one unique original full title can survive a missing hyperlink; generic weekly subjects and equal candidates cannot", () => {
  const a = article("1", 1, "엔화는 언제 강해질까? (feat 일본은행)");
  const b = article("2", 2, "엔화는 언제 강해질까? A/S");
  const w1 = article("3", 1, "이번주에 봐야할 한가지가 있다면? (feat 구글)");
  const w2 = article("4", 2, "이번주에 봐야할 한가지가 있다면? (feat 채권)");
  const w3 = article("5", 3, "이번주에 봐야할 한가지가 있다면? A/S (feat 코어위브)");
  assert.deepEqual(ids(followupSeries([a,b,w1,w2,w3])), [["1","2"]]);
  assert.deepEqual(followupSeries([w1,w2,{...w3, linked_post_ids:["3","4"]}]), []);
  assert.deepEqual(ids(followupSeries([w1,w2,{...w3, linked_post_ids:["4"]}])), [["4","5"]]);
  const original2 = {...a, post_id:"33", published_at:w2.published_at};
  assert.deepEqual(followupSeries([a, original2, {...b,published_at:w3.published_at}]), []);
});

test("an author-linked feature title can carry the actual continuation; a shared company alone cannot", () => {
  const one = article("1", 1, "중국 자금이 한국국채를 사고있나");
  const two = article("2", 2, "환율 변동의 종범 (feat 중국 자금이 한국 국채를 사고 있나? A/S)", ["1"]);
  const base = article("3", 1, "삼성디스플레이의 공장 증설과 투자자 반응");
  const other = article("4", 3, "삼성디스플레이의 배당 정책 A/S", ["3"]);
  assert.deepEqual(ids(followupSeries([one,two,base,other])), [["1","2"]]);
});

test("an explicit introductory continuation can carry a new title; malformed, multiple, future and uncited IDs do not", () => {
  const base = article("1", 1, "한 지방 공장에서 있었던 일");
  const later = article("2", 2, "발표 뒤 달라진 현장의 분위기", ["1"], { author_followup_ids:["1"] });
  assert.deepEqual(ids(followupSeries([base,later])), [["1","2"]]);
  assert.deepEqual(followupSeries([base,{...later,linked_post_ids:[]}]), []);
  assert.deepEqual(followupSeries([base,{...later,author_followup_ids:["1","2"]}]), []);
  assert.deepEqual(followupSeries([base,{...later,published_at:base.published_at}]), []);
  assert.deepEqual(followupSeries([base,{...later,author_followup_ids:null}]), []);
});

test("a 후기 title can identify a directly cited previous article; a standalone review stays separate", () => {
  const original = article("1",1,"초대형 베이커리 카페가 늘어나는 비밀(feat 상속세)");
  const review = article("2",2,"초대형 베이커리 카페가 늘어나는 비밀 후기",["1"]);
  assert.deepEqual(ids(followupSeries([original,review])),[["1","2"]]);
  assert.deepEqual(followupSeries([original,{...review,linked_post_ids:[]}]),[]);
});

test("a revision-bound author declaration includes the three PF subjects but leaves the citing article out", () => {
  const entries=[
    ["223352591525","9c8d45e9a9227a71f4ae311d632d4c02f06b7a11eb033e69eb97359a2b5a99e5","지식산업센터 근황"],
    ["223353712000","9d304e5b34c4bae9a45ab4f2ea4eb3eb1b0e1a2f0f27f19b9725d35d51b0cc64","생활형 숙박시설 근황"],
    ["223354621578","dff16a08d655a3bcf39ecd4e5478f98b3f48c580f889944b04142cd38dcd4d79","저온 물류센터 근황"],
  ];
  const articles=entries.map(([id, version, title],i)=>article(id,i+1,title,[],{content_sha256:version}));
  const witness=article("223885681167",10,"부동산 신탁 문제가 커지고 있다", entries.map(e=>e[0]), {
    content_sha256:"ab845913bb8b636cf641b0fbeb016ec838ef2702d793e529600cbde7cd762825",
  });
  assert.deepEqual(ids(followupSeries([...articles,witness])), [entries.map(e=>e[0])]);
  assert.deepEqual(followupSeries([...articles,{...witness, content_sha256:"new"}]), []);
  assert.deepEqual(followupSeries([...articles,{...witness, linked_post_ids:[]}]), []);
  assert.deepEqual(ids(followupSeries([{...articles[0],content_sha256:"new"},...articles.slice(1),witness])), [entries.slice(1).map(e=>e[0])]);
});
