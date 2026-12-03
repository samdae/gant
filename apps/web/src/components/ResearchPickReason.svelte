<script lang="ts">
  import { methodName, type ResearchPick } from "../lib/researchEvidence";

  export let pick: ResearchPick;
  const number = new Intl.NumberFormat("ko-KR", { maximumFractionDigits: 1 });
  const day = new Intl.DateTimeFormat("ko-KR", {
    timeZone: "Asia/Seoul", year: "numeric", month: "long", day: "numeric",
  });
  $: pair = pick.comparison;
  $: date = Date.parse(pick.verified_at ?? "");
  $: closer = pair && pair.from_probability !== pair.to_probability
    ? (Math.abs(pair.actual - pair.from_probability) < Math.abs(pair.actual - pair.to_probability)
      ? pair.from_method : pair.to_method)
    : null;
  $: direction = pair?.price_direction === "up" || pair?.actual === 1 ? "상승"
    : pair?.price_direction === "flat" ? "보합" : pair?.price_direction === "down" ? "하락" : "보합·하락";
</script>

{#if pair}
  <section class="pick-reason" aria-label="사례 선정 이유">
    <p class="caption">{#if Number.isFinite(date)}<time datetime={pick.verified_at}>{day.format(date)}</time>{' 검증'}{:else}최근 검증{/if}{' · 예측 차이가 가장 큰 사례'}</p>
    <p class="comparison">상승 확률 <span>{methodName(pair.from_method)} <b>{number.format(pair.from_probability * 100)}%</b></span>
      <span>→ {methodName(pair.to_method)} <b>{number.format(pair.to_probability * 100)}%</b></span>
      <span class="gap">({number.format(Math.abs(pair.to_probability - pair.from_probability) * 100)}%p 차이)</span></p>
    <p class="result">실제 {direction} · {closer ? methodName(closer) + "의 예측이 결과에 더 가까웠습니다." : "두 예측의 확률이 같았습니다."}</p>
  </section>
{:else if pick.reason === "latest"}
  <p class="pick-reason fallback">비교할 수 있는 검증 결과가 아직 없어 최근 사례를 표시합니다.</p>
{/if}

<style>
  .pick-reason { margin: 14px 0 0; padding-inline-start: 12px; border-inline-start: 2px solid var(--fl-accent); line-height: 1.55; word-break: keep-all; overflow-wrap: anywhere; }
  .pick-reason p { margin: 0; }
  .caption { font-size: .78rem; color: var(--fl-accent); font-weight: 680; }
  .comparison { font-size: .94rem; color: var(--fl-ink); }
  .comparison span { display: inline-block; }
  .comparison b { font-variant-numeric: tabular-nums; }
  .gap, .result, .fallback { color: var(--fl-muted); font-size: .82rem; }
</style>
