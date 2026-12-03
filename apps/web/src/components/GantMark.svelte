<script lang="ts">
  import { isV4Viewer } from "../lib/workspace";

  export let size = 30;
</script>

{#if isV4Viewer}
  <img class="v4-mark" src={import.meta.env.VITE_V4_MARK_URL} width={size} height={size} alt="" aria-hidden="true" />
{:else}
<span class="mark" style:width={size + "px"} style:height={size + "px"} aria-hidden="true">
  <svg viewBox="0 0 40 40" fill="none">
    <path d="M5 19 17 6h17l-4 5H19L10 21v7h8l6-7h-7l4-5h12l-1 7-11 11H5z" fill="currentColor" />
  </svg>
</span>
{/if}

<style>
  .mark {
    display: inline-grid;
    place-items: center;
    flex: none;
    border-radius: 30%;
    color: #fff6eb;
    background: linear-gradient(145deg, #aa7592 1%, #7c4266 46%, #422b43 100%);
    box-shadow: inset 0 1px 1px #d6a8bf, inset 0 -1px 1px #40263c;
  }
  .v4-mark { display: block; flex: none; }
  svg { width: 79%; height: 79%; }
</style>
