<script lang="ts">
  import { insightPages, workspaceHref } from "../lib/workspaceNavigation";
  import WorkspaceIcon from "./WorkspaceIcon.svelte";
  export let section: "columns" | "market";
  $: currentRoute = section === "columns" ? "/columns" : "/market-insights";
</script>

<nav class="insight-tabs" aria-label="인사이트 지면">
  {#each insightPages as page}
    <a href={workspaceHref(page.route)} aria-current={page.route === currentRoute ? "page" : undefined}>
      <WorkspaceIcon name={page.route.slice(1)} size={17}/>{page.label}
    </a>
  {/each}
</nav>

<style>
  .insight-tabs { display:flex; gap:clamp(18px,3vw,32px); margin:0 0 20px; border-bottom:1px solid var(--fl-line); }
  .insight-tabs a { display:inline-flex; align-items:center; gap:6px; min-height:44px; margin-bottom:-1px; border-bottom:2px solid transparent; color:var(--fl-muted); text-decoration:none; font-size:.95rem; font-weight:600; white-space:nowrap; }
  .insight-tabs a[aria-current] { color:var(--fl-accent); border-bottom-color:currentColor; }
  .insight-tabs a:hover { color:var(--fl-ink); }
  .insight-tabs a:focus-visible { outline:2px solid var(--fl-accent); outline-offset:2px; }
</style>
