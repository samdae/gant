<script lang="ts">
  import { columnDate, columnHref, type ColumnLocation, type ColumnSeries } from "../lib/columns";
  import WorkspaceIcon from "./WorkspaceIcon.svelte";

  export let series: ColumnSeries;
  export let currentId: string;
  export let view: ColumnLocation;
  export let tab: string;
  $: currentChapter = series.entries.find(entry => entry.post_id === currentId);
</script>

<details class="series">
  <summary>
    <span class="bookmark" aria-hidden="true"><WorkspaceIcon name="columns" size={16} /></span>
    <span class="heading">
      <strong>연재 목차</strong>
      <span class="context">{series.title}{#if currentChapter}<span class="divider" aria-hidden="true"> · </span><span class="current">현재 {currentChapter.label}</span>{/if}</span>
    </span>
    <span class="action">
      <span class="show">전체 {series.entries.length}편 보기</span>
      <span class="hide">목차 접기</span>
      <span class="chevron"><WorkspaceIcon name="chevron" size={15} /></span>
    </span>
  </summary>
  <ol aria-label={series.title + " 연재 목차"}>
    {#each series.entries as entry (entry.post_id)}
      <li>
        <a href={columnHref(view, entry.post_id, tab)} aria-current={entry.post_id === currentId ? "page" : undefined}>
          <span class="chapter">{entry.label}</span>
          <span class="entry">
            <span>{entry.title}</span>
            <small><time datetime={entry.published_at}>{columnDate(entry.published_at)}</time>{#if entry.post_id === currentId}<span class="current">현재 글</span>{/if}</small>
          </span>
        </a>
      </li>
    {/each}
  </ol>
</details>

<style>
  .series { --bookmark:#86dfb8; margin:0 0 12px; border:1px solid #40534b; border-radius:16px;
    color:var(--fl-ink); background:linear-gradient(110deg,#181e1b,#101311); overflow:hidden; }
  .series summary { position:relative; display:grid; grid-template-columns:minmax(0,1fr) auto; align-items:center;
    gap:12px; min-height:78px; padding:12px 26px 12px 55px; cursor:pointer; list-style:none; }
  .series summary::-webkit-details-marker { display:none; }
  .series summary:focus-visible,.series a:focus-visible { outline-offset:-3px; }
  .bookmark { position:absolute; inset:0 auto auto 15px; display:flex; justify-content:center; align-items:flex-start;
    width:30px; height:42px; padding-top:10px; background:var(--bookmark); color:#142a20;
    clip-path:polygon(0 0,100% 0,100% 100%,50% 82%,0 100%); }
  .heading { display:grid; gap:3px; min-width:0; word-break:keep-all; overflow-wrap:anywhere; }
  .heading strong { font-size:1.18rem; line-height:1.35; font-weight:740; letter-spacing:-.025em; }
  .context { color:#c3cec9; font-size:.84rem; font-weight:560; line-height:1.45; }
  .divider { color:#85998f; }
  .action { display:inline-flex; align-items:center; gap:5px; color:#c8ecdb; font-size:.88rem; font-weight:680; white-space:nowrap; }
  .hide,.series[open] .show { display:none; }
  .series[open] .hide { display:inline; }
  .chevron { display:inline-flex; color:var(--bookmark); transform:rotate(90deg); }
  .series[open] .chevron { transform:rotate(-90deg); }
  ol { list-style:none; margin:0; padding:0 0 8px; }
  li { border-top:1px solid var(--fl-line); }
  a { display:grid; grid-template-columns:3em minmax(0,1fr); align-items:baseline; gap:12px; padding:10px 6px;
    min-height:44px; color:var(--fl-ink); text-decoration:none; line-height:1.55; font-size:.92rem; }
  a[aria-current] { background:var(--fl-surface-subtle); font-weight:650; }
  .chapter { font-size:.82rem; font-weight:650; color:var(--fl-accent); font-variant-numeric:tabular-nums; overflow-wrap:anywhere; }
  .entry { min-width:0; word-break:keep-all; overflow-wrap:anywhere; }
  small { display:flex; flex-wrap:wrap; align-items:baseline; gap:2px 9px; margin-top:2px; font-size:.78rem;
    font-weight:400; font-variant-numeric:tabular-nums; color:var(--fl-muted); }
  .current { font-weight:650; color:var(--fl-accent); }
  a:hover .entry>span,a:focus-visible .entry>span { text-decoration:underline; text-underline-offset:3px; }
  @media (max-width:355px) {
    .series summary { gap:7px; padding-inline:45px 11px; }
    .bookmark { left:10px; width:25px; }
  }
  @media (prefers-reduced-motion:no-preference) { .chevron { transition:transform 140ms ease-out; } }
</style>
