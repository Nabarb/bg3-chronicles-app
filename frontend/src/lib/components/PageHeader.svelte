<script lang="ts">
  import type { Snippet } from 'svelte'

  let { eyebrow, title, children }: { eyebrow: string; title: string; children?: Snippet } = $props()
</script>

<header>
  <div>
    <div class="eyebrow">{eyebrow}</div>
    <h1>{title}</h1>
  </div>
  {#if children}<div class="actions">{@render children()}</div>{/if}
</header>

<style>
  header {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-end;
    justify-content: space-between;
    gap: 20px;
  }
  h1 {
    margin-top: 6px;
    font-size: 30px;
    font-weight: 700;
  }
  .actions {
    display: flex;
    gap: 12px;
    align-items: flex-end;
  }
</style>
