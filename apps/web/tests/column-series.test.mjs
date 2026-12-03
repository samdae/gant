import assert from "node:assert/strict";
import test from "node:test";
import { buildColumnSeries } from "../../../scripts/v4-column-series.mjs";

function post(id, title, date, links = []) {
  return { post_id: String(id), title, published_at: date + "T08:00:00+09:00", linked_post_ids: links.map(String) };
}
const ids = group => group.entries.map(e => e.post_id);

test("all numbered installments and the extra are reachable from each article, including later feat titles", () => {
  const rows = [
    post(1, "아파트 이야기 1 (feat 1기 신도시)", "2024-10-03"),
    post(2, "아파트 이야기 2", "2024-10-04", [1]),
    post(9, "아파트 이야기 외전 (feat 브랜드 아파트)", "2024-10-04"),
    post(3, "아파트 이야기 3", "2024-10-05", [2]),
    post(4, "아파트 이야기 4", "2024-10-06", [3]),
    post(5, "일본을 보면, 재건축이 다르게 보일지도 (feat 아파트 이야기 5)", "2026-12-01", [1]),
    post(6, "아파트 관리비는 얼마까지 올라갈까? (feat 아파트 이야기 6)", "2026-12-03", [5]),
    post(7, "아파트 관리비의 비밀", "2026-12-04", [6]),
  ];
  const lookup = buildColumnSeries(rows.reverse());
  assert.ok(!lookup.has("7"));
  const [group] = lookup.get("6");
  assert.equal(group.title, "아파트 이야기");
  assert.deepEqual(ids(group), ["1","2","3","4","5","6","9"]);
  assert.deepEqual(group.entries.map(e => e.label), ["1편","2편","3편","4편","5편","6편","외전"]);
  for (const id of ids(group)) assert.equal(lookup.get(id)[0], group);
});

test("number restarts form separate editions; the author's links place an ambiguous supplement", () => {
  const lookup = buildColumnSeries([
    post(1,"중국 이야기 2 (feat 후계다툼)","2022-09-11"),
    post(2,"중국 이야기 1","2024-09-11"), post(3,"중국 이야기 2","2024-09-15",[2]),
    post(4,"중국이야기 3","2024-09-18",[3]), post(5,"중국이야기 4","2024-09-22",[4]),
    post(6,"전세 이야기 2","2023-03-10"), post(7,"전세 이야기 3","2023-03-10",[6]),
    post(8,"휴일에 읽는 전세 이야기 1","2026-03-01"), post(9,"휴일에 읽는 전세이야기 2","2026-03-01",[8]),
    post(10,"전세이야기 외전","2026-03-01",[9,11,12]), post(11,"휴일에 읽는 전세 이야기 3","2026-03-02",[9]),
    post(12,"무관한 글","2026-03-01"),
  ]);
  assert.equal(lookup.has("1"),false);
  assert.deepEqual(ids(lookup.get("2")[0]),["2","3","4","5"]);
  assert.deepEqual(ids(lookup.get("6")[0]),["6","7"]);
  assert.deepEqual(ids(lookup.get("10")[0]),["8","9","11","10"]);
});

test("subchapters, the unnumbered original and renamed chapters preserve published labels", () => {
  const lookup = buildColumnSeries([
    post(1,"조선업 근황 3","2023-04-17"), post(2,"조선업 근황 4-1","2023-04-26"),
    post(3,"조선업 근황 4-2","2023-04-27",[2]), post(4,"조선업 근황 5","2023-06-06",[3]),
    post(5,"조선업 근황 1","2024-11-28"), post(6,"조선업 근황 2","2024-11-28",[5]),
    post(7,"주린이는 알아둬야 할 ETF의 함정 (feat 2배)","2024-02-01"),
    post(8,"주린이가 알아둬야 할 ETF의 함정 2 (feat 매수)","2024-02-03",[7]),
    post(9,"새로운 에너지, 핵융합 발전속도가 빨라지고 있다. 1","2026-08-30",[10]),
    post(10,"새로운 에너지, 핵융합 발전이 빨라지고 있다. 2","2026-08-30",[9,11]),
    post(11,"새로운 에너지, 핵융합 속도가 빨라지고 있다. 3","2026-08-31",[10]),
    post(12,"보도: 인기 주식 Top 10","2026-08-30"), post(13,"보도: 인기 주식 Top 20","2026-08-31",[12]),
  ]);
  assert.deepEqual(lookup.get("2")[0].entries.map(e => e.label),["3편","4-1편","4-2편","5편"]);
  assert.deepEqual(ids(lookup.get("5")[0]),["5","6"]);
  assert.deepEqual(lookup.get("8")[0].entries.map(e => e.label),["원글","2편"]);
  assert.deepEqual(ids(lookup.get("11")[0]),["9","10","11"]);
  assert.ok(!lookup.has("12") && !lookup.has("13"));
});

test("chapter markers preserve Korean words ending in 제, spelled-out series aliases and later coverage", () => {
  const lookup = buildColumnSeries([
    post(1,"내가 먹는 영양제 1(코엔자임큐텐)","2022-09-03"),
    post(2,"내가 먹는 영양제(건강식품) 2 (feat 차전자피)","2022-09-04"),
    post(3,"내가 먹는 영양제 3(feat 마그네슘)","2022-09-23",[1,2]),
    post(4,"늦었다고 생각할때가 시작일 경우가 많다 5 (feat 방위산업)","2025-02-18"),
    post(5,"늦생시(늦었다고 생각할 때 시작일 경우가 많다) 6(feat 구리)","2025-06-17"),
    post(6,"늦생시(늦었다고 생각할때 시작일 경우가 많다)7, 희토류,TMC","2025-06-18"),
    post(7,"별도 원전 제1편","2025-05-01"), post(8,"별도 원전 제2편","2025-05-03"),
    post(9,"정유 산업 (상)","2025-05-02"), post(10,"정유 산업 (하)","2025-05-09"),
  ]);
  assert.equal(lookup.get("3")[0].title,"내가 먹는 영양제");
  assert.deepEqual(ids(lookup.get("3")[0]),["1","2","3"]);
  assert.deepEqual(ids(lookup.get("6")[0]),["4","5","6"]);
  assert.equal(lookup.get("7")[0].title,"별도 원전");
  assert.deepEqual(lookup.get("9")[0].entries.map(e=>e.label),["상편","하편"]);
});

test("an explicitly linked update to one chapter is reachable from the entire series", () => {
  const lookup = buildColumnSeries([
    post(1,"금값이 계속 오를까? 1","2025-02-10",[2]),
    post(2,"금값이 계속 오를까? 2","2025-02-11",[1]),
    post(3,"금값이 계속 오를까? 2 A/S","2025-03-10",[2]),
  ]);
  assert.equal(lookup.get("2").length,1);
  assert.deepEqual(ids(lookup.get("1")[0]),["1","2","3"]);
  assert.deepEqual(lookup.get("3")[0].entries.map(e=>e.label),["1편","2편","후속"]);
});

test("a dated author continuation grounds a title change across consecutive installments", () => {
  const rows = [
    post(1,"베트남이 중국을 상대하는 방법 1","2025-08-31",[2]),
    post(2,"베트남이 중국을 대하는 화끈한 방법 2","2025-08-31",[1]),
    post(3,"한국 중국 일본 에너지 전쟁 3","2025-09-01",[2]),
  ];
  assert.deepEqual(ids(buildColumnSeries(rows).get("1")[0]),["1","2"]);
  rows[2].author_followup_ids = ["2"];
  assert.deepEqual(ids(buildColumnSeries(rows).get("1")[0]),["1","2","3"]);
});
