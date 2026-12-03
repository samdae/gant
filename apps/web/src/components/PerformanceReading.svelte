<script lang="ts">
  import { onDestroy, onMount } from "svelte";
  import PendingState from "./PendingState.svelte";
  import { publicJson } from "../lib/api/publicReads";
  import { marketName, timeLabel } from "../lib/researchEvidence";

  type Calibration = { n: number; mean_probability: number; observed_rate: number };
  type MethodPair = { n: number; distinct_tickers: number; distinct_entry_dates: number; single_brier: number; debate_brier: number };
  type Reading = {
    market: string; scored_count: number; as_of: string; generated_at: string;
    headline: string; calibration: string; methods: string; memory: string;
    metrics: { debate_calibration: Calibration | null; single_vs_debate: MethodPair | null };
  };
  export let market: string;
  export let filtered: boolean;
  export let liveCount: number | undefined;
  export let refresh: number;
  export let busy = false;
  export let failed = false;

  let mounted = false;
  let request: AbortController | undefined;
  let reading: Reading | null = null;
  let lastScope: string | null = null;
  const percent = new Intl.NumberFormat("ko-KR", { style: "percent", maximumFractionDigits: 1 });
  $: if (mounted) load(filtered ? null : market || "all", refresh);
  $: chart = reading?.metrics.debate_calibration;
  $: pair = reading?.metrics.single_vs_debate;

  async function load(scope: string | null, _refresh: number) {
    request?.abort();
    if (scope !== lastScope) reading = null;
    lastScope = scope;
    failed = false;
    busy = scope !== null;
    if (!scope) return;
    const controller = new AbortController();
    request = controller;
    try {
      const value = await publicJson<{ commentary: Reading | null }>(
        "/v4/data/performance-commentary?market=" + encodeURIComponent(scope),
        { signal: controller.signal, refresh: true, errorMessage: "성과 해설을 불러오지 못했습니다." },
      );
      if (controller.signal.aborted) return;
      if (value.commentary && value.commentary.market !== scope) throw Error("해설의 시장이 일치하지 않습니다.");
      reading = value.commentary;
    } catch {
      if (!controller.signal.aborted) failed = true;
    } finally {
      if (!controller.signal.aborted) busy = false;
    }
  }
  onMount(() => { mounted = true; });
  onDestroy(() => { request?.abort(); });
</script>

{#if filtered}
  <p class="scope-note">선택한 기간의 채점 결과입니다. 저장된 성과 해설은 시장별 전체 기간을 다룹니다.</p>
{:else if reading}
  <div class="readout" aria-label="저장된 예측 성과 해설">
    <div class="meta"><span>{market ? marketName(market) : "전체 시장"} · 전체 기간</span><span><time datetime={reading.as_of}>{timeLabel(reading.as_of)}</time> 기준</span></div>
    {#if failed}<p class="scope-note" role="status">갱신에 실패해 마지막으로 조회한 해설을 표시합니다.</p>{/if}
    <section class="lead">
      <h3>{reading.headline}</h3>
      <p>{reading.calibration}</p>
      {#if chart}
        <dl class="probabilities" aria-label="토론 모델 상승 확률과 실제 결과">
          {#each [{ label: "평균 상승 예측", value: chart.mean_probability }, { label: "실제 상승 비율", value: chart.observed_rate }] as point}
            <div><dt>{point.label}</dt><dd>
              <span class="track" aria-hidden="true"><i style:width={point.value * 100 + "%"}></i></span>
              <strong>{percent.format(point.value)}</strong>
            </dd></div>
          {/each}
        </dl>
      {/if}
      <div class="foot">해설 기준 채점 {reading.scored_count}건{#if chart && chart.n !== reading.scored_count} · 확률 비교 {chart.n}건{/if}</div>
    </section>
    <section class="answer">
      <h3>토론을 더하면 나아졌을까?</h3>
      <p>{reading.methods}</p>
      {#if pair}
        <dl class="method-scores">
          <div><dt>단일 모델</dt><dd>{pair.single_brier.toFixed(3)}</dd></div>
          <div><dt>토론 모델</dt><dd>{pair.debate_brier.toFixed(3)}</dd></div>
          <div><dt>항상 50%로 예측</dt><dd>0.250</dd></div>
        </dl>
        <p class="note">확률 오차 점수(Brier) · 낮을수록 정확해요.<br/>공통 채점 {pair.n}건 · {pair.distinct_tickers}종목 · 진입일 {pair.distinct_entry_dates}일</p>
      {/if}
    </section>
    <section class="answer">
      <h3>과거 경험이 도움이 됐을까?</h3>
      <p>{reading.memory}</p>
    </section>
    <p class="note">해설 작성 <time datetime={reading.generated_at}>{timeLabel(reading.generated_at)}</time></p>
    {#if liveCount !== undefined && reading.scored_count !== liveCount}
      <p class="scope-note" role="status">위 해설의 기준은 {reading.scored_count}건입니다. 현재 집계한 통계에는 {liveCount}건이 있습니다.</p>
    {/if}
  </div>
{:else if busy}
  <PendingState label="저장된 성과 해설 조회 중" />
{:else if failed}
  <p class="scope-note" role="status">저장된 성과 해설을 불러오지 못했습니다. 새로고침으로 다시 조회할 수 있습니다.</p>
{:else}
  <p class="scope-note">이 시장의 전체 기간 성과 해설은 아직 발행되지 않았습니다.</p>
{/if}

<style>
  .readout { font-variant-numeric:tabular-nums; color:var(--fl-ink); word-break:keep-all; overflow-wrap:anywhere; }
  .meta { display:flex; align-items:baseline; justify-content:space-between; gap:5px 16px; flex-wrap:wrap; margin:10px 0 14px; font-size:.81rem; color:var(--fl-muted); }
  .lead { padding:clamp(17px, 2.8vw, 30px); background:var(--fl-feature); border:1px solid var(--fl-line); border-radius:var(--fl-radius,16px); }
  h3 { margin:0; color:var(--fl-ink); font:700 clamp(1.12rem,2.1vw,1.4rem)/1.43 var(--fl-display); letter-spacing:-.025em; }
  .lead h3 { font-size:clamp(1.42rem,3vw,2rem); line-height:1.33; }
  p { margin:9px 0 0; max-width:70ch; font-size:1rem; line-height:1.68; color:var(--fl-muted); white-space:pre-line; }
  dl,dd { margin:0; }
  .probabilities,.method-scores { margin:17px 0 8px; display:grid; gap:8px; }
  .probabilities > div { display:grid; grid-template-columns:max-content minmax(0,1fr); align-items:center; column-gap:12px; }
  .probabilities dt { min-width:6em; font-size:.85rem; color:var(--fl-muted); font-weight:600; }
  .probabilities dd { display:flex; align-items:center; gap:11px; }
  .probabilities strong { min-width:5.5ch; text-align:end; }
  .track { display:block; flex:1; height:7px; border-radius:10px; background:var(--fl-line); }
  .track i { display:block; height:100%; border-radius:inherit; background:var(--fl-muted); }
  .probabilities > div:last-child i { background:var(--fl-accent); }
  .foot { border-top:1px solid var(--fl-line); padding-top:10px; margin-top:14px; color:var(--fl-muted); font-size:.85rem; }
  .answer { border-bottom:1px solid var(--fl-line); padding:clamp(16px,2.5vw,28px) 0; }
  .method-scores { max-width:44rem; }
  .method-scores div { display:flex; justify-content:space-between; align-items:baseline; gap:10px; }
  .method-scores dt { color:var(--fl-muted); }
  .method-scores dd { font-weight:650; }
  .note,.scope-note { color:var(--fl-muted); font-size:.85rem; line-height:1.6; }
  .scope-note { margin:12px 0; }
</style>
