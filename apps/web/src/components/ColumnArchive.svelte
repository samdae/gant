<script lang="ts">
  import { onDestroy } from "svelte";
  import { columnDate, columnHref, columnPageSize, fetchColumnList, type ColumnList, type ColumnLocation } from "../lib/columns";
  import PendingState from "./PendingState.svelte";
  import WorkspaceIcon from "./WorkspaceIcon.svelte";

  export let view: ColumnLocation;
  export let skip = 0;
  let data: ColumnList | null = null;
  let error = "";
  let request: AbortController | undefined;
  let attempt = 0;
  $: compact = !view.archive;
  $: searchValue = view.search;
  $: load(view.search, view.tag, view.archive ? (view.page - 1) * columnPageSize : skip, view.archive ? columnPageSize : 5, attempt);

  async function load(q: string, tag: string, offset: number, limit: number, _attempt: number) {
    request?.abort();
    const controller = request = new AbortController();
    data = null;
    error = "";
    try {
      const result = await fetchColumnList(q, offset, limit, controller.signal, tag);
      if (!controller.signal.aborted) data = result;
    } catch (err) {
      if (!controller.signal.aborted) error = err instanceof Error ? err.message : "컬럼 목록을 불러올 수 없습니다.";
    }
  }
  function search(event: SubmitEvent) {
    const form = event.currentTarget as HTMLFormElement;
    const query = String(new FormData(form).get("q") || "").trim();
    location.hash = columnHref({ archive: true, tag: view.tag, search: query });
  }
  onDestroy(() => request?.abort());
</script>

<section class="archive" aria-label="컬럼 보관함">
  <header>
    <h2>{compact ? "컬럼 보관함" : view.tag ? (data?.tag?.label || view.tag) + " 컬럼" : view.search ? "검색 결과" : "전체 컬럼"}</h2>
    {#if data}<span class="column-meta">{data.total.toLocaleString("ko-KR")}편</span>{/if}
  </header>
  {#if view.tag}<a class="remove-tag" href={columnHref({archive:true, search:view.search})}>태그 필터 해제 <WorkspaceIcon name="close" size={14} /></a>{/if}
  <form role="search" on:submit|preventDefault={search}>
    <WorkspaceIcon name="search" size={20} />
    <input name="q" value={searchValue} type="search" maxlength="160" aria-label="컬럼 검색" placeholder={view.tag ? "이 태그의 글에서 검색" : "주제나 종목으로 검색"} />
    <button type="submit">검색</button>
  </form>
  {#if error}
    <div class="column-state" role="alert">{error} <button on:click={() => attempt += 1}>다시 시도</button></div>
  {:else if !data}
    <PendingState label="컬럼 보관함 조회 중" />
  {:else if data.posts.length}
    <ul class="entries">
      {#each data.posts as post (post.post_id)}
        <li><a href={columnHref(view, post.post_id)}>
          <time datetime={post.published_at}>{columnDate(post.published_at)}</time>
          <strong>{post.title}{#if view.search && post.channels?.length}<small>{post.channels.join(" · ")}</small>{/if}</strong><WorkspaceIcon name="chevron" size={17} />
        </a></li>
      {/each}
    </ul>
  {:else if view.search}
    <p class="column-state">‘{view.search}’에 해당하는 컬럼이 없습니다. <a href={columnHref({archive:true,tag:view.tag})}>{view.tag ? "이 태그의 모든 컬럼" : "전체 컬럼"}</a></p>
  {:else if !compact && view.page > 1}
    <p class="column-state">이 페이지에 컬럼이 없습니다. <a href={columnHref({...view,page:1})}>첫 페이지</a></p>
  {:else if view.tag}
    <p class="column-state">이 태그로 분류된 컬럼이 없습니다.</p>
  {:else if !compact || !skip}<p class="column-state">공개된 컬럼이 없습니다.</p>{/if}
  {#if data && compact && data.total > data.posts.length}
    <a class="archive-link" href={columnHref({archive:true})}>보관함 전체 열기 <WorkspaceIcon name="arrow" size={16} /></a>
  {:else if data && !compact && data.total > columnPageSize}
    <nav class="pagination" aria-label="보관함 페이지">
      {#if view.page > 1}<a rel="prev" href={columnHref({...view, page: view.page-1})}>이전</a>{/if}
      <span>{view.page.toLocaleString("ko-KR")} / {Math.ceil(data.total / columnPageSize).toLocaleString("ko-KR")}</span>
      {#if view.page * columnPageSize < data.total}<a rel="next" href={columnHref({...view, page: view.page+1})}>다음</a>{/if}
    </nav>
  {/if}
</section>

<style>
  .archive { min-width:0; margin-top:clamp(24px,4vw,44px); }
  header { display:flex; align-items:baseline; justify-content:space-between; gap:12px; margin-bottom:14px; }
  header h2 { font-size:clamp(1.1rem,2vw,1.35rem); margin:0; line-height:1.4; }
  form { display:flex; align-items:center; gap:10px; padding-inline:15px 3px; min-height:46px; margin-bottom:14px; background:var(--fl-surface); border:1px solid var(--fl-line); border-radius:12px; color:var(--fl-muted); }
  form:focus-within { outline:2px solid var(--fl-accent); outline-offset:2px; }
  form input { min-width:0; flex:1; border:0; padding:0; border-radius:0; outline:0; box-shadow:none; height:42px; font:inherit; color:var(--fl-ink); background:transparent; }
  form input::placeholder { color:var(--fl-muted); }
  form input:focus,form input:focus-visible { outline:0; box-shadow:none; }
  form button,.pagination a,.archive-link { display:inline-flex; align-items:center; justify-content:center; gap:8px; min-height:44px; font:inherit; font-weight:650; color:var(--fl-accent); background:transparent; border:0; cursor:pointer; text-decoration:none; }
  form button,.pagination a { padding-inline:14px; }
  .entries { margin:0; padding:0; list-style:none; border-top:1px solid var(--fl-line); }
  .entries li { border-bottom:1px solid var(--fl-line); }
  .entries a { display:grid; grid-template-columns:9rem minmax(0,1fr) auto; align-items:center; gap:15px; min-height:55px; padding:11px 3px; text-decoration:none; color:var(--fl-ink); }
  .entries a:hover strong,.archive-link:hover { color:var(--fl-accent-hover); text-decoration:underline; text-underline-offset:4px; }
  time,.entries a :global(svg),.pagination span { font-size:.8rem; color:var(--fl-muted); }
  strong { font-size:.99rem; line-height:1.5; word-break:keep-all; overflow-wrap:anywhere; }
  strong small { display:block; color:var(--fl-muted); font-size:.75rem; font-weight:500; }
  .pagination { display:flex; justify-content:center; gap:16px; align-items:center; padding-top:12px; }
  .archive-link { margin-top:6px; }
  .remove-tag { display:inline-flex; align-items:center; gap:5px; min-height:44px; color:var(--fl-accent); font-size:.86rem; text-underline-offset:3px; }
  @media(max-width:620px) { .entries a { grid-template-columns:minmax(0,1fr) auto; gap:3px 12px; } .entries time { grid-column:1; } .entries strong { grid-column:1; } .entries a :global(svg) { grid-column:2; grid-row:1/3; } }
</style>
