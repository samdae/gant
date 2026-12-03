<script lang="ts">
  import { onDestroy } from "svelte";
  import { querystring } from "svelte-spa-router";
  import { columnBasis, columnDate, columnHref, columnLocation, distinctSummary, fetchColumn, type ColumnDetail } from "../lib/columns";
  import PendingState from "../components/PendingState.svelte";
  import WorkspaceIcon from "../components/WorkspaceIcon.svelte";
  import ColumnSeriesContents from "../components/ColumnSeriesContents.svelte";

  export let params: {id: string};
  let article: ColumnDetail | null = null;
  let error = "";
  let attempt = 0;
  let controller: AbortController | undefined;
  $: load(params.id, attempt);
  $: raw = $querystring || "";
  $: view = columnLocation(raw);
  $: requestedTab = new URLSearchParams(raw).get("tab");
  $: tab = requestedTab === "body" || requestedTab === "related" ? requestedTab : "comment";
  $: agentSummary = article?.comment?.summary?.trim();
  $: bodyLabel = article?.text ? "본문" : article?.summary_ko ? "보관 요약"
    : article?.preview ? "원문 발췌" : agentSummary ? "에이전트 요약" : "수록 정보";
  $: tabs = [{key:"comment",label:"GANT 해석"},{key:"body",label:bodyLabel},{key:"related",label:"함께 읽기"}];
  $: consulted = article?.related.filter(other => article?.comment?.consulted_post_ids?.includes(other.post_id)) || [];
  $: neighbors = article ? [...article.related, ...(article.later_related || [])] : [];
  $: relatedGroups = [
    {title:"이 글의 질문에 답하는 과거 컬럼", posts:neighbors.filter(p => p.verification?.direction === "outgoing")},
    {title:"이 글을 근거로 읽는 후속 컬럼", posts:neighbors.filter(p => p.verification?.direction === "incoming")},
    {title:"자료를 비교한 컬럼", posts:neighbors.filter(p => !p.verification && p.kind === "근거 비교")},
    {title:"원문 인용으로 연결된 컬럼", posts:neighbors.filter(p => !p.verification && p.kind !== "근거 비교")}
  ].filter(group => group.posts.length);
  $: relatedCount = relatedGroups.reduce((count,group) => count + group.posts.length, 0);

  async function load(id: string, _attempt: number) {
    controller?.abort();
    const pending = controller = new AbortController();
    article = null;
    error = "";
    try {
      const result = await fetchColumn(id, pending.signal);
      if (!pending.signal.aborted) article = result;
    } catch (err) {
      if (!pending.signal.aborted) error = err instanceof Error ? err.message : "컬럼을 불러올 수 없습니다.";
    }
  }
  onDestroy(() => controller?.abort());
</script>

<div class="column-page reader">
  <a class="back" href={columnHref(view)}><WorkspaceIcon name="back" size={16} />{view.archive ? "컬럼 보관함" : "컬럼 데일리"}</a>
  {#if error}
    <p class="column-state" role="alert">{error} <button on:click={() => attempt += 1}>다시 시도</button></p>
  {:else if !article}
    <PendingState label="컬럼 상세 조회 중" />
  {:else}
    <header class="reader-head">
      <h1>{article.title}</h1>
      <p class="column-meta"><a href={columnHref({day:article.published_at.slice(0,10)})}><time datetime={article.published_at}>{columnDate(article.published_at,true)} KST 발행</time></a>{#if article.category}<span>{article.category}</span>{/if}</p>
      {#if article.tags?.length}
        <ul class="topics" aria-label="이 글의 핵심 태그">
          {#each article.tags as tag (tag.key)}
            <li>{#if tag.count === 1}
              <span>#{tag.label} <small>1편</small></span>
            {:else}
              <a href={columnHref({archive:true,tag:tag.key})} aria-label={tag.label + " 태그의 컬럼 보기"}>#{tag.label}{#if tag.count} <small>{tag.count.toLocaleString("ko-KR")}편</small>{/if}</a>
            {/if}</li>
          {/each}
        </ul>
      {/if}
    </header>
    {#each article.series ?? [] as series}
      <ColumnSeriesContents {series} {view} {tab} currentId={article.post_id} />
    {/each}
    <nav class="reader-nav" aria-label="글 읽기">
      {#each tabs as item}
        <a href={columnHref(view,article.post_id,item.key)} aria-current={tab === item.key ? "page" : undefined}>{item.label}{#if item.key === "related" && relatedCount}<small>{relatedCount}</small>{/if}</a>
      {/each}
    </nav>
    <div class="reader-layout">
      <section class="paper" aria-label={tabs.find(item => item.key === tab)?.label}>
        {#if tab === "comment"}
          {#if distinctSummary(article.comment)}
            <h2>에이전트 요약</h2><p class="digest">{distinctSummary(article.comment)}</p>
          {/if}
          <h2>GANT 해석</h2>
          {#if article.comment}
            <p>{article.comment.takeaway}</p>
            <h3>다음에 확인할 점</h3><p>{article.comment.watch}</p>
            {#if consulted.length}
              <h3>해석에 참고한 컬럼</h3>
              <ul class="consulted">{#each consulted as other}<li><a href={columnHref(view,other.post_id)}>{other.title}</a></li>{/each}</ul>
            {/if}
            <footer class="column-meta">
              {#if columnBasis(article.comment.basis)}<span>해석 근거 · {columnBasis(article.comment.basis)}</span>{/if}
              {#if article.comment.generated_at}<span><time datetime={article.comment.generated_at}>{columnDate(article.comment.generated_at,true)} KST</time> 작성</span>{/if}
            </footer>
          {:else}<p class="column-state">이 글에는 아직 저장된 코멘트가 없습니다.</p>{/if}
        {:else if tab === "related"}
          {#each relatedGroups as group}
            <section class="relation-group"><h2>{group.title}</h2>
            <ul class="relations">
              {#each group.posts as other (other.post_id)}
                <li>
                  {#if other.verification}
                    <div class="column-meta">GANT 분석 · {other.verification.kind}{#if other.kind !== "질문 검증"} · {other.kind}{/if}</div>
                    {#if other.verification.insight}<p class="relation-insight"><strong>{other.verification.insight}</strong></p>{/if}
                    <p class="relation-analysis">{other.verification.reason}</p>
                  {:else}
                    <div class="column-meta">{other.kind}</div>
                  {/if}
                  <a class="relation-source" href={columnHref(view,other.post_id)}><span>{other.title}</span><WorkspaceIcon name="chevron" size={15} /></a>
                  <time class="column-meta" datetime={other.published_at}>{columnDate(other.published_at)} 발행</time>
                  {#if other.verification}
                    <details class="relation-question">
                      <summary>{other.verification.direction === "outgoing" ? "이 글에서 출발한 질문" : "후속 글에서 출발한 질문"}</summary>
                      <p>{other.verification.question}</p>
                    </details>
                  {:else if other.kind === "근거 비교"}<p class="relation-analysis">{other.reason}</p>{/if}
                </li>
              {/each}
            </ul></section>
          {:else}<h2>함께 읽을 컬럼</h2><p class="column-state">이 글과 연결된 컬럼이 없습니다.</p>{/each}
        {:else}
          <h2>{bodyLabel}</h2>
          {#if article.text}
            {#each article.text.split(/\n\s*\n/).filter(Boolean) as paragraph}<p class="article-text">{paragraph}</p>{/each}
          {:else if article.summary_ko}<p>{article.summary_ko}</p>
          {:else if article.preview}<blockquote>{article.preview}</blockquote>
          {:else if agentSummary}<p>{agentSummary}</p>
          {:else}<p class="column-state">현재 공개된 본문과 요약이 없습니다.</p>{/if}
        {/if}
      </section>
      <aside aria-label="컬럼 출처">
        <details><summary>출처와 이용 정보</summary>
          <dl><dt>글쓴이</dt><dd>{article.author}</dd><dt>원문 발행</dt><dd>{columnDate(article.published_at,true)} KST</dd>
            <dt>출처</dt><dd>{#if article.url}<a href={article.url} target="_blank" rel="noopener noreferrer">네이버 블로그 원문</a>{:else}네이버 블로그{/if}</dd>
            {#if article.license_url}<dt>원문 이용허락</dt><dd><a href={article.license_url} target="_blank" rel="noopener noreferrer">{article.license_url.replace("https://creativecommons.org/licenses/", "CC ").replace(/\/$/,"").split("/").join(" ").toUpperCase()}</a></dd>{/if}
          </dl>
        </details>
      </aside>
    </div>
  {/if}
</div>

<style>
  .back { display:inline-flex; align-items:center; gap:8px; min-height:44px; color:var(--fl-accent); font-size:.9rem; font-weight:650; text-decoration:none; }
  .reader-head { padding:10px 0 21px; }
  .reader-head h1 { margin:0; font-size:clamp(1.7rem,3.4vw,2.55rem); line-height:1.3; max-width:34ch; letter-spacing:-.035em; word-break:keep-all; overflow-wrap:anywhere; }
  .reader-head p,.paper footer { display:flex; flex-wrap:wrap; column-gap:13px; row-gap:3px; }
  .reader-head p { margin:12px 0 0; }
  .reader-head a { color:inherit; text-underline-offset:3px; }
  .topics { display:flex; flex-wrap:wrap; align-items:center; gap:0 14px; margin:5px 0 0; padding:0; list-style:none; }
  .topics li { max-width:100%; color:var(--fl-muted); font-size:.88rem; overflow-wrap:anywhere; }
  .topics a,.topics span { display:inline-flex; align-items:center; gap:.35em; min-height:44px; max-width:100%; }
  .topics a { color:var(--fl-accent); text-decoration:none; }
  .topics small { white-space:nowrap; font-variant-numeric:tabular-nums; }
  .topics a:hover,.topics a:focus-visible { text-decoration:underline; }
  .reader-nav { display:flex; gap:clamp(6px,1.3vw,18px); border-bottom:1px solid var(--fl-line); }
  .reader-nav a { display:inline-flex; min-height:44px; align-items:center; gap:5px; color:var(--fl-muted); padding:0 8px; text-decoration:none; font-size:.92rem; border-bottom:2px solid transparent; font-weight:650; }
  .reader-nav a[aria-current] { color:var(--fl-accent); border-color:currentColor; }
  small { font-size:.73rem; }
  .reader-layout { display:grid; grid-template-columns:minmax(0,1fr) minmax(12rem,15rem); align-items:start; gap:clamp(15px,2.6vw,30px); margin-top:22px; }
  .paper { background:var(--fl-surface); border:1px solid var(--fl-line); border-radius:var(--fl-radius,16px); padding:clamp(18px,3.1vw,35px); min-width:0; }
  .paper h2,.paper h3 { margin:0 0 .65rem; line-height:1.4; letter-spacing:-.02em; }
  .paper h2 { font-size:1.25rem; }
  .paper h3 { font-size:1.03rem; margin-top:1.9rem; color:var(--fl-accent); }
  .paper p,.paper blockquote { font-size:1.01rem; margin:0 0 1em; line-height:1.85; max-width:70ch; word-break:keep-all; overflow-wrap:anywhere; }
  .paper p:last-child,.paper blockquote:last-child { margin-bottom:0; }
  .paper p.digest { padding-bottom:18px; border-bottom:1px solid var(--fl-line); margin-bottom:20px; }
  .consulted { padding-left:1.25rem; line-height:1.7; }
  .consulted a { color:var(--fl-accent); text-underline-offset:3px; }
  .article-text { white-space:pre-line; }
  .paper footer { padding-top:14px; margin-top:23px; border-top:1px solid var(--fl-line); }
  aside { min-width:0; color:var(--fl-muted); font-size:.85rem; }
  summary { padding:12px 0; min-height:44px; cursor:pointer; font-weight:650; color:var(--fl-ink); }
  dl { margin:.25rem 0; line-height:1.55; }
  dt { margin-top:12px; font-size:.78rem; }
  dd { margin:2px 0; color:var(--fl-ink); }
  dd a { color:var(--fl-accent); text-underline-offset:3px; }
  .relations { list-style:none; margin:0; padding:0; }
  .relation-group + .relation-group { margin-top:26px; }
  .relations li { padding:16px 0; }
  .relations li+li { border-top:1px solid var(--fl-line); }
  .relations li:last-child { padding-bottom:0; }
  .relations .column-meta { display:block; }
  .relations .relation-insight { margin:.45rem 0; color:var(--fl-ink); font-size:1.1rem; line-height:1.5; }
  .relations .relation-analysis { color:var(--fl-ink); margin:.35rem 0; line-height:1.7; }
  .relation-source { display:inline-flex; align-items:center; gap:.35rem; max-width:100%; min-height:44px; text-decoration:none;
    color:var(--fl-accent); font-size:.94rem; font-weight:650; line-height:1.5; word-break:keep-all; overflow-wrap:anywhere; }
  .relation-source :global(svg) { flex:none; }
  .relation-question { margin-top:4px; }
  .relation-question summary { width:fit-content; max-width:100%; color:var(--fl-muted); font-size:.86rem; }
  .relation-question p { margin:0; color:var(--fl-muted); font-size:.92rem; line-height:1.65; }
  .relation-source:hover,.relation-source:focus-visible,.back:hover { color:var(--fl-accent-hover); text-decoration:underline; text-underline-offset:4px; }
  @media(max-width:780px){.reader-layout { grid-template-columns:1fr; } aside { border-top:1px solid var(--fl-line); } }
</style>
