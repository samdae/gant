<script lang="ts">
  import { onDestroy } from "svelte";
  import { querystring } from "svelte-spa-router";
  import { columnDate, columnHref, columnLocation, columnBasis, distinctSummary, fetchDailyColumns, type DailyColumns } from "../lib/columns";
  import ColumnArchive from "../components/ColumnArchive.svelte";
  import InsightTabs from "../components/InsightTabs.svelte";
  import PendingState from "../components/PendingState.svelte";
  import WorkspaceIcon from "../components/WorkspaceIcon.svelte";

  let edition: DailyColumns | null = null;
  let error = "";
  let controller: AbortController | undefined;
  let attempt = 0;
  $: view = columnLocation($querystring || "");
  $: load(view.day, view.archive, attempt);

  async function load(day: string, archive: boolean, _attempt: number) {
    controller?.abort();
    edition = null;
    error = "";
    if (archive) return;
    const pending = controller = new AbortController();
    try {
      const result = await fetchDailyColumns(day, pending.signal);
      if (!pending.signal.aborted) edition = result;
    } catch (err) {
      if (!pending.signal.aborted) error = err instanceof Error ? err.message : "데일리 컬럼을 불러올 수 없습니다.";
    }
  }
  onDestroy(() => controller?.abort());
</script>

<div class="column-page">
  <InsightTabs section="columns" />
  <header class="column-heading">
    <h1>컬럼인사이트</h1>
    <nav class="column-switch" aria-label="컬럼인사이트 보기">
      <a href={columnHref()} aria-current={!view.archive ? "page" : undefined}>데일리</a>
      <a href={columnHref({archive:true})} aria-current={view.archive ? "page" : undefined}>보관함</a>
    </nav>
  </header>

  {#if !view.archive}
    {#if error}
      <p class="column-state" role="alert">{error} <button on:click={() => attempt += 1}>다시 시도</button></p>
    {:else if !edition}
      <PendingState label="데일리 컬럼 조회 중" />
    {:else if edition.posts.length}
      <section class="edition" aria-label="데일리 컬럼">
        <header class="issue-meta"><span><WorkspaceIcon name="columns" size={17} /> {view.day ? "발행 컬럼" : "최근 발행"}</span>
          <time datetime={edition.day}>{columnDate(edition.posts[0].published_at)} · {edition.total}편</time></header>
        {#each edition.posts as post, i (post.post_id)}
          <article class:lead={i === 0}>
            <h2><a href={columnHref(view,post.post_id)}>{post.title}</a></h2>
            {#if distinctSummary(post)}<p class="digest"><b>글 요약</b> {distinctSummary(post)}</p>{/if}
            {#if post.takeaway}
              <div class="interpretation">
                <div><h3>GANT 해석</h3><p>{post.takeaway}</p></div>
                {#if post.watch}<div><h3>다음에 확인할 점</h3><p>{post.watch}</p></div>{/if}
              </div>
              {#if post.basis && post.basis !== "full_text" && columnBasis(post.basis)}
                <p class="column-meta">{columnBasis(post.basis)}를 바탕으로 작성한 해석</p>
              {/if}
            {:else}<p class="column-meta">저장된 코멘트를 기다리고 있습니다.</p>{/if}
            <a class="read" href={columnHref(view,post.post_id)}>글 읽기 <WorkspaceIcon name="arrow" size={16} /></a>
          </article>
        {/each}
      </section>
    {:else}
      <p class="column-state">이 날짜에 발행된 컬럼이 없습니다. <a href={columnHref()}>최근 발행일로</a></p>
    {/if}
  {/if}
  {#if view.archive || edition || error}
    <ColumnArchive {view} skip={!view.day && !view.archive ? edition?.posts.length || 0 : 0} />
  {/if}
</div>

<style>
  .edition { background:var(--fl-feature); color:var(--fl-feature-ink); border:1px solid var(--fl-line); border-radius:var(--fl-radius,18px); padding:clamp(17px,3vw,32px); }
  .issue-meta { display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:8px 16px; }
  .issue-meta span,.read { display:inline-flex; align-items:center; gap:7px; color:var(--fl-accent); font-weight:650; }
  .issue-meta { font-size:.84rem; }
  .issue-meta time { color:var(--fl-muted); }
  article { padding-block:clamp(19px,3vw,28px) 0; }
  article + article { border-top:1px solid var(--fl-line); margin-top:clamp(14px,2vw,22px); }
  article h2 { margin:0 0 1rem; font-size:clamp(1.12rem,2.4vw,1.55rem); line-height:1.4; letter-spacing:-.025em; word-break:keep-all; overflow-wrap:anywhere; }
  article.lead h2 { font-size:clamp(1.5rem,3.1vw,2.3rem); line-height:1.28; }
  article h2 a { color:inherit; text-decoration:none; }
  article h2 a:hover,.read:hover { color:var(--fl-accent-hover); text-decoration:underline; text-underline-offset:4px; }
  .interpretation { display:grid; grid-template-columns:minmax(0,1.5fr) minmax(0,1fr); gap:clamp(18px,4vw,40px); align-items:start; }
  .interpretation > div:only-child { grid-column:1/-1; }
  .digest { margin:0 0 17px; max-width:70ch; font-size:.96rem; line-height:1.75; word-break:keep-all; overflow-wrap:anywhere; }
  .digest b { color:var(--fl-muted); font-size:.8rem; margin-right:4px; }
  .interpretation h3 { color:var(--fl-muted); font-size:.79rem; margin:0 0 4px; line-height:1.5; }
  .interpretation p { font-size:.96rem; line-height:1.75; margin:0; max-width:70ch; word-break:keep-all; overflow-wrap:anywhere; }
  .interpretation div+div { border-left:1px solid var(--fl-line); padding-left:clamp(16px,3vw,30px); }
  .read { min-height:44px; text-decoration:none; font-size:.9rem; }
  article :global(.column-meta) { margin:8px 0 0; }
  @media(max-width:700px){.interpretation { grid-template-columns:1fr; gap:14px; } .interpretation div+div { border:0; padding:0; }}
</style>
