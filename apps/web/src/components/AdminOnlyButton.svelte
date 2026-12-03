<script lang="ts">
  import { isPublicViewer, isV4Viewer } from "../lib/workspace";

  export let label: string;
</script>

{#if isV4Viewer && isPublicViewer}
  <button type="button" class="btn btn-ghost"
    on:click={() => window.alert(`${label} 기능은 관리자 모드에서만 사용할 수 있습니다.`)}
  >{label}</button>
{/if}
