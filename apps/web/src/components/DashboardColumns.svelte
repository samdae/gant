<script lang="ts">
  import { onMount } from "svelte";
  import { columnDate, columnHref, fetchDailyColumns, type DailyColumns } from "../lib/columns";
  import { marketInsightEdition, marketInsightHref } from "../lib/marketInsights";
  import WorkspaceIcon from "./WorkspaceIcon.svelte";
  let edition: DailyColumns | null = null;
  const lead = marketInsightEdition.topics[0];
  onMount(() => {
    const controller = new AbortController();
    fetchDailyColumns("", controller.signal).then(value => {
      if (!controller.signal.aborted) edition = value;
    }).catch(() => { /* The destination remains available when the preview cannot load. */ });
    return () => controller.abort();
  });
</script>

<section class="dashboard-insight" aria-labelledby="dashboard-market-title">
  <header><h3 id="dashboard-market-title"><WorkspaceIcon name="market-insights" size={18} />인사이트</h3>
    <a href={marketInsightHref()}>이번 호 보기 <WorkspaceIcon name="arrow" size={16}/></a></header>
  <a class="latest market-lead" href={marketInsightHref(lead.slug)}>
    <time datetime={marketInsightEdition.date}>{columnDate(marketInsightEdition.date)} 기준 · {marketInsightEdition.topics.length}편</time>
    <strong>{lead.title}</strong>
  </a>
</section>

<section class="dashboard-insight dashboard-columns" aria-labelledby="dashboard-column-title">
  <header><h3 id="dashboard-column-title"><WorkspaceIcon name="columns" size={18} />컬럼인사이트</h3>
    <a href={columnHref()}>데일리 보기 <WorkspaceIcon name="arrow" size={16}/></a></header>
  {#if edition?.posts.length}
    <a class="latest" href={columnHref(undefined,edition.posts[0].post_id)}>
      <time datetime={edition.day}>{columnDate(edition.posts[0].published_at)} · {edition.total}편</time>
      <strong>{edition.posts[0].title}</strong>
      {#if edition.posts[0].takeaway}<span><b>GANT 해석</b> {edition.posts[0].takeaway}</span>{/if}
    </a>
  {/if}
</section>

<style>
  .dashboard-insight { grid-column:1/-1; border:1px solid var(--fl-line); background:var(--fl-feature); padding:clamp(15px,2.6vw,23px); border-radius:var(--fl-radius,16px); }
  header,header h3,header a { display:flex; align-items:center; }
  header { justify-content:space-between; gap:8px; }
  header h3 { gap:8px; margin:0; font-size:1.06rem; font-weight:680; }
  header h3 :global(svg) { color:var(--fl-accent); }
  header a { gap:6px; min-height:44px; font-size:.87rem; font-weight:650; text-decoration:none; color:var(--fl-accent); }
  header a:hover,.latest:hover strong { text-decoration:underline; text-underline-offset:4px; }
  .latest { display:grid; gap:4px; border-top:1px solid var(--fl-line); padding-top:12px; margin-top:7px; color:var(--fl-ink); text-decoration:none; }
  time,.latest span { font-size:.83rem; line-height:1.6; color:var(--fl-muted); }
  .latest span { display:-webkit-box; line-clamp:2; -webkit-line-clamp:2; -webkit-box-orient:vertical; overflow:hidden; }
  .latest span b { color:var(--fl-ink); margin-right:3px; }
  a:focus-visible { outline:2px solid var(--fl-accent); outline-offset:4px; }
  strong { font-size:1.08rem; line-height:1.45; word-break:keep-all; overflow-wrap:anywhere; }
</style>
