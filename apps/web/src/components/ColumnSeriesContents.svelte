<script lang="ts">
  import { columnDate, columnHref, type ColumnLocation, type ColumnSeries } from "../lib/columns";
  import WorkspaceIcon from "./WorkspaceIcon.svelte";

  export let series: ColumnSeries;
  export let currentId: string;
  export let view: ColumnLocation;
  export let tab: string;
</script>

<details class="series">
  <summary>
    <span class="label">연재 목차</span>
    <strong>{series.title}</strong>
    <span class="count">전체 {series.entries.length}편</span>
    <span class="chevron"><WorkspaceIcon name="chevron" size={16} /></span>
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
  .series { margin:0 0 12px; border-block:1px solid var(--fl-line); }
  summary { display:grid; grid-template-columns:auto 1fr auto auto; align-items:center; gap:10px; min-height:48px; padding-block:8px; cursor:pointer; }
  summary::-webkit-details-marker { display:none; }
  summary strong,.entry { min-width:0; overflow-wrap:anywhere; word-break:keep-all; }
  summary strong { font-size:.95rem; line-height:1.5; }
  .label,.chapter { font-size:.82rem; font-weight:650; color:var(--fl-accent); }
  .label,.count { white-space:nowrap; }
  .count,small { color:var(--fl-muted); font-size:.78rem; font-variant-numeric:tabular-nums; }
  .chevron { display:inline-flex; color:var(--fl-muted); transform:rotate(90deg); }
  .series[open] .chevron { transform:rotate(-90deg); }
  ol { list-style:none; margin:0; padding:0 0 8px; }
  li { border-top:1px solid var(--fl-line); }
  a { display:grid; grid-template-columns:minmax(3em,auto) 1fr; align-items:baseline; gap:12px; padding:10px 6px;
    min-height:44px; color:var(--fl-ink); text-decoration:none; line-height:1.55; font-size:.92rem; }
  a[aria-current] { background:var(--fl-surface-subtle); font-weight:650; }
  .chapter { white-space:nowrap; font-variant-numeric:tabular-nums; }
  small { display:flex; align-items:baseline; gap:9px; margin-top:2px; font-weight:400; }
  .current { font-weight:650; color:var(--fl-accent); }
  a:hover .entry>span,a:focus-visible .entry>span { text-decoration:underline; text-underline-offset:3px; }
  @media (prefers-reduced-motion:no-preference) { .chevron { transition:transform 140ms ease-out; } }
</style>
