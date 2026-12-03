<script lang="ts">
  import InsightTabs from "../components/InsightTabs.svelte";
  import SelectMenu from "../components/SelectMenu.svelte";
  import WorkspaceIcon from "../components/WorkspaceIcon.svelte";
  import { columnDate } from "../lib/columns";
  import { marketInsightEdition, marketInsightHref } from "../lib/marketInsights";
  import { workspaceHref } from "../lib/workspaceNavigation";

  export let params: { edition?: string; topic?: string } = {};

  const { topics, date } = marketInsightEdition;
  const [year, month] = date.split("-");
  const issueLabel = `${year.slice(-2)}년 ${Number(month)}월 호`;
  const topicOptions = topics.map(topic => ({ value: topic.slug, label: topic.sector }));
  $: editionAvailable = !params?.edition || params.edition === date;
  $: article = !editionAvailable ? undefined
    : params?.topic ? topics.find(topic => topic.slug === params.topic) : topics[0];
</script>

<svelte:head>
  <title>{article ? article.title + " · " : ""}인사이트 · GANT</title>
</svelte:head>

<div class="column-page market-page">
  <InsightTabs section="market" />
  <header class="column-heading">
    <h1>인사이트</h1>
    {#if editionAvailable}
      <time datetime={date}>{columnDate(date)} 기준 · {topics.length}편</time>
    {/if}
  </header>

  {#if !article}
    <p class="missing">{editionAvailable ? "이 발행본에 없는 주제입니다." : "이 날짜의 인사이트를 찾을 수 없습니다."}
      <a href={marketInsightHref()}>최근 발행본 보기</a></p>
  {:else}
    <div class="mobile-topics">
      <label for="market-topic">{issueLabel}</label>
      <SelectMenu id="market-topic" value={article.slug} options={topicOptions} ariaLabel={issueLabel + " 주제 선택"}
        panelAlign="end" on:change={event => window.location.assign(marketInsightHref(event.detail))} />
    </div>

    <div class="reading-layout">
      {#key article.slug}
        <article aria-labelledby="market-headline">
          <h2 id="market-headline">{article.title}</h2>
          <p class="intro">{article.intro}</p>
          <figure>
            <figcaption>{article.feature.title}
              {#if article.feature.type === "bars"}<small>{article.feature.unit}</small>{/if}
            </figcaption>
            {#if article.feature.type === "bars"}
              {@const chart = article.feature}
              <dl class="bars">
                {#each chart.points as point}
                  <div>
                    <dt>{point.label}</dt>
                    <dd>
                      <span class="track" aria-hidden="true"><span style:width={100 * point.value / chart.scaleMax + "%"}></span></span>
                      <b>+{point.value}%</b>
                    </dd>
                  </div>
                {/each}
              </dl>
              <p class="chart-note">{chart.caption}</p>
            {:else}
              <dl class="timeline">
                {#each article.feature.points as point}
                  <div><dt>{point.label}</dt><dd>{point.description}</dd></div>
                {/each}
              </dl>
            {/if}
          </figure>

          {#each article.sections as section}
            <section><h3>{section.heading}</h3><p>{section.body}</p></section>
          {/each}

          <details class="sources">
            <summary>
              <WorkspaceIcon name="columns" size={18}/>
              <span>인용한 자료 <b>{article.sources.length}</b></span>
              <span class="chevron"><WorkspaceIcon name="chevron" size={16}/></span>
            </summary>
            {#if article.sourceNote}<p class="source-note">{article.sourceNote}</p>{/if}
            <ul>
              {#each article.sources as source}
                <li>
                  <small>{source.label}</small>
                  <a href={source.href.startsWith("#/") ? workspaceHref(source.href.slice(1)) : source.href} target={source.external ? "_blank" : undefined}
                    rel={source.external ? "noopener noreferrer" : undefined}>{source.title}</a>
                  {#if source.excerpt}
                    <figure class="source-excerpt">
                      <figcaption>{source.excerpt.basis}</figcaption>
                      <blockquote>{source.excerpt.text}</blockquote>
                      <small>발행 당시 발췌입니다. 리포트 화면에서 열 수 있는 회차는 최근 기록에 따라 달라집니다.</small>
                    </figure>
                  {/if}
                </li>
              {/each}
            </ul>
          </details>
        </article>
      {/key}
      <aside>
        <h2>{issueLabel}</h2>
        <nav aria-label={issueLabel + " 주제"}>
          {#each topics as topic}
            <a href={marketInsightHref(topic.slug)} aria-current={article.slug === topic.slug ? "page" : undefined}>
              <span>{topic.sector}<small>{topic.subtitle}</small></span>
              <WorkspaceIcon name="arrow" size={17}/>
            </a>
          {/each}
        </nav>
      </aside>
    </div>
  {/if}
</div>

<style>
  .market-page { word-break:keep-all; overflow-wrap:anywhere; }
  .column-heading { padding-bottom:17px; margin-bottom:0; border-bottom:2px solid var(--fl-muted); }
  time, .chart-note, small { color:var(--fl-muted); font-size:.8125rem; font-weight:400; }
  .reading-layout { display:grid; grid-template-columns:minmax(0,1fr) minmax(185px,24%); gap:clamp(32px,5vw,76px); align-items:start; padding-top:clamp(24px,3vw,40px); }
  article { min-width:0; }
  article :is(h2,h3,p,figure,dl,dd), aside h2 { margin:0; }
  article h2 { font:760 clamp(2.05rem,3.9vw,3.25rem)/1.24 var(--fl-display); letter-spacing:-.04em; text-wrap:balance; }
  article h3, aside h2 { font-size:1.2rem; letter-spacing:-.025em; }
  article p { font-size:1rem; line-height:1.82; }
  article .intro { margin:17px 0 24px; font-size:clamp(1.05rem,1.45vw,1.2rem); line-height:1.7; }
  figure { background:var(--fl-feature); border:1px solid var(--fl-line); border-radius:12px; padding:clamp(16px,2vw,24px); }
  figcaption { display:flex; align-items:baseline; justify-content:space-between; flex-wrap:wrap; gap:4px 10px; font-weight:680; }
  .bars, .timeline { margin-top:15px; }
  .bars { display:grid; gap:9px; }
  .bars > div, .bars dd { display:flex; align-items:center; gap:14px; }
  .bars dt { font-size:.875rem; color:var(--fl-muted); }
  .bars dd, .track { flex:1; }
  .track { display:block; height:8px; background:var(--fl-line); border-radius:2px; overflow:hidden; }
  .track span { display:block; height:100%; background:var(--fl-muted); }
  .bars b { min-width:4ch; text-align:end; }
  .bars > div:last-child b { color:var(--fl-accent); }
  .bars > div:last-child .track span { background:var(--fl-accent); }
  article .chart-note { margin-top:13px; font-size:.8125rem; line-height:1.5; }
  .timeline div { display:grid; grid-template-columns:minmax(90px,.32fr) 1fr; gap:14px; padding:10px 0; border-top:1px solid var(--fl-line); }
  .timeline div:last-child { padding-bottom:0; }
  .timeline dt { color:var(--fl-accent); font-size:.85rem; font-weight:650; }
  .timeline dd { font-size:.95rem; line-height:1.6; }
  article section { margin-top:25px; }
  article h3 { margin-bottom:6px; }
  .sources b, .missing a { color:var(--fl-accent); }
  .sources { margin-top:25px; border-block:1px solid var(--fl-line); }
  summary { display:flex; align-items:center; gap:9px; padding:14px 0; min-height:44px; cursor:pointer; list-style:none; }
  summary::-webkit-details-marker { display:none; }
  .chevron { display:inline-flex; margin-left:auto; transform:rotate(90deg); }
  .sources[open] .chevron { transform:rotate(-90deg); }
  .sources ul { margin:0; padding:0 0 13px; list-style:none; }
  .sources .source-note { margin:0 0 12px; color:var(--fl-muted); font-size:.9rem; }
  .sources li { padding:8px 0; }
  .sources small, aside small { display:block; }
  .sources a { display:inline-block; margin-top:3px; text-decoration:underline; text-underline-offset:3px; }
  .sources .source-excerpt { margin-top:10px; padding:12px 14px; }
  .source-excerpt figcaption { color:var(--fl-muted); font-size:.82rem; }
  .source-excerpt blockquote { margin:6px 0; font-size:.94rem; line-height:1.7; }
  .sources a:hover, aside a:hover { color:var(--fl-accent); }
  aside { position:sticky; top:85px; }
  aside h2 { padding-bottom:14px; border-bottom:1px solid var(--fl-line); font-size:1.08rem; white-space:nowrap; }
  aside a { display:flex; justify-content:space-between; align-items:center; gap:10px; padding:13px; color:var(--fl-ink); border-bottom:1px solid var(--fl-line); font-size:1rem; font-weight:650; text-decoration:none; }
  aside small { margin-top:3px; }
  aside a :global(svg) { visibility:hidden; flex:none; }
  aside a[aria-current] { color:var(--fl-accent); background:var(--fl-surface-subtle); }
  aside a:is([aria-current],:hover,:focus-visible) :global(svg) { visibility:visible; }
  .mobile-topics { display:none; }
  .missing { line-height:1.75; }
  @media (max-width:760px) {
    .column-heading { padding-bottom:12px; }
    time { font-size:.76rem; }
    .reading-layout { display:block; padding-top:21px; }
    aside { display:none; }
    .mobile-topics { display:grid; grid-template-columns:minmax(0,1fr); align-items:start; gap:7px; padding:15px 0 16px; border-bottom:1px solid var(--fl-line); }
    .mobile-topics label { color:var(--fl-muted); font-size:.85rem; line-height:1.4; font-weight:600; white-space:nowrap; }
    .mobile-topics :global(.select-menu) { justify-self:stretch; width:100%; min-width:0; max-width:100%; }
    .mobile-topics :global(#market-topic) { box-sizing:border-box; width:100%; min-height:44px; justify-content:space-between; padding-inline:13px; }
    article h2 { font-size:clamp(1.65rem,6.9vw,2.4rem); line-height:1.32; }
    article .intro { font-size:1rem; margin:13px 0 18px; }
    figure { padding:15px 16px; }
    .bars { gap:7px; }
    article section { margin-top:21px; }
    article h3 { font-size:1.1rem; }
    .timeline div { display:block; }
    .timeline dd { margin-top:3px; }
  }
</style>
