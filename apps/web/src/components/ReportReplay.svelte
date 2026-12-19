<script lang="ts">
  import DecisionBadge from "./DecisionBadge.svelte";
  import type { Replay } from "../lib/reportReplays";
  import { callName } from "../lib/reportPulse";
  import { articleUrl, price, timeLabel } from "../lib/researchEvidence";

  export let row: Replay;

  const shares = (n: number) => n.toLocaleString("ko-KR", { maximumFractionDigits: 6 }) + "주";
  const newsDay = new Intl.DateTimeFormat("ko-KR", { timeZone: "Asia/Seoul", year: "numeric", month: "numeric", day: "numeric" });
  $: market = row.currency === "USD" ? "미국" : "한국";
  $: noPosition = row.decision === "SELL" && row.executed_action === "HOLD" && !row.shares_after;
</script>

<article aria-label="소급 분석 결과">
  <div>
    <header>
      <h3>소급 분석 <DecisionBadge value={row.decision} /></h3>
      <p class="summary">{market} 시장 <time datetime={row.session}>{row.session}</time> 종가 {price(row.close, row.currency)}</p>
    </header>
    <p class="notice">발행에 실패한 회차를 당시 자료로 다시 분석했습니다. 정규 리포트, 모의계좌, 성과 집계와 학습에는 반영하지 않습니다.</p>
    {#if row.late_observation}
      <p class="late">원래 작업 시각이 지난 뒤 다음 거래일 개장 전에 저장한 시세를 썼습니다.</p>
    {/if}
    <p class="reason">{row.rationale}</p>
    <section>
      <h4>판단 근거</h4>
      <p><strong>시장 흐름</strong> {row.market}</p>
      <p><strong>상승 근거</strong> {row.bull}</p>
      <p><strong>하락 근거</strong> {row.bear}</p>
      <p><strong>위험 요인</strong> {row.risk}</p>
    </section>
    <section>
      <h4>당시 뉴스</h4>
      <p class="summary">
        {#if row.news_count}장 마감까지 공개·수집된 기사 제목 {row.news_count}건을 검토했습니다.
        {:else if row.news_status === "unavailable"}당시 뉴스 기록을 확인할 수 없었습니다.
        {:else}장 마감까지 확보한 기사 제목이 없었습니다.{/if}
        {#if row.news_status === "partial"}일부 출처만 확인할 수 있었습니다.{/if}
        {#if row.news_count && row.latest_news_at}
          <span class="freshness">가장 최근 기사 발행일 <time datetime={row.latest_news_at}>{newsDay.format(new Date(row.latest_news_at))}</time></span>
        {/if}
      </p>
      <p>{row.news}</p>
      {#if row.sources.length}
        <ul aria-label="인용한 기사">
          {#each row.sources as source}
            {@const url = articleUrl(source.url)}
            <li>{#if url}<a href={url} target="_blank" rel="noopener noreferrer">{source.title}</a>{:else}{source.title}{/if}</li>
          {/each}
        </ul>
      {/if}
    </section>
  </div>
  <aside aria-label="소급 계산 기준">
    <section>
      <h4>소급 모의계좌</h4>
      <p class="summary">종목별로 따로 계산한 결과입니다. 해당 거래일 종가로 체결을 가정했습니다.</p>
      <dl>
        <div><dt>가상 체결</dt><dd>{row.executed_action === "HOLD" ? "체결 없음" : callName[row.executed_action] + " " + shares(row.executed_shares)}</dd></div>
        <div><dt>보유 수량</dt><dd>{shares(row.shares_after)}</dd></div>
        <div><dt>남은 현금</dt><dd>{price(row.cash_after, row.currency)}</dd></div>
      </dl>
      {#if noPosition}<p class="summary">매도 의견이었지만 보유한 주식이 없어 체결되지 않았습니다.</p>{/if}
    </section>
    <section>
      <h4>분석 시점과 한계</h4>
      <dl>
        <div><dt>원래 작업</dt><dd><time datetime={row.original_at}>{timeLabel(row.original_at)}</time></dd></div>
        <div><dt>시세 관측</dt><dd><time datetime={row.observed_at}>{timeLabel(row.observed_at)}</time></dd></div>
        {#if row.archived_at}
          <div><dt>시세 저장</dt><dd><time datetime={row.archived_at}>{timeLabel(row.archived_at)}</time></dd></div>
        {/if}
        <div><dt>재분석</dt><dd><time datetime={row.generated_at}>{timeLabel(row.generated_at)}</time></dd></div>
      </dl>
      <p class="summary">당시 확인할 수 없었던 재무 자료와 소셜 반응, 이후 거래 결과는 입력에서 제외했습니다. 모델이 이미 알고 있는 사후 정보는 판단에 영향을 줄 수 있습니다.</p>
    </section>
  </aside>
</article>

<style>
  article { margin-block:12px; background:var(--fl-surface); color:var(--fl-ink); border:1px solid var(--fl-line); border-radius:var(--fl-radius,16px); padding:clamp(16px,2.8vw,34px); overflow-wrap:anywhere; word-break:keep-all; }
  header { display:flex; align-items:baseline; justify-content:space-between; flex-wrap:wrap; gap:6px 18px; }
  h3,h4 { margin:0; font:710 1.08rem/1.45 var(--fl-display); letter-spacing:-.02em; }
  h3 { display:flex; align-items:center; gap:10px; font-size:1.25rem; }
  p,li { margin:.72rem 0 0; max-width:72ch; font-size:.97rem; line-height:1.75; }
  .summary,.notice,dl,.late { font-size:.87rem; line-height:1.6; color:var(--fl-muted); }
  header .summary { margin:0; }
  .reason { font-size:1.05rem; margin-top:1.1rem; }
  section { border-top:1px solid var(--fl-line); margin-top:1.45rem; padding-top:1.2rem; }
  strong { margin-right:.3em; }
  dl { display:grid; gap:6px; margin:.8rem 0 0; max-width:52ch; font-variant-numeric:tabular-nums; }
  dl div { display:flex; align-items:baseline; justify-content:space-between; flex-wrap:wrap; gap:0 .6rem; }
  dd { margin:0; color:var(--fl-ink); font-weight:600; }
  .late { color:var(--fl-hold); }
  .freshness { display:block; margin-top:.25rem; font-variant-numeric:tabular-nums; }
  ul { list-style:none; margin:.65rem 0 0; padding:0; }
  li { margin:0; }
  a { display:inline-flex; align-items:center; padding:.4rem 0; min-height:44px; font-size:.91rem; color:var(--fl-accent); text-underline-offset:4px; }
  a:hover { text-decoration-thickness:2px; }
  @media(min-width:960px) {
    article { display:grid; grid-template-columns:minmax(0,1fr) minmax(17rem,31%); column-gap:clamp(28px,4vw,56px); }
    aside section:first-child { border:0; margin:0; padding:0; }
  }
</style>
