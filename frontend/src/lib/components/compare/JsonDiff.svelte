<script lang="ts">
  // The two state.json side by side at one JSON Pointer, lines missing on the other side marked
  // (M1-18). Long values show in pages so the flags list does not freeze the page.
  import { lineDiff, resolve } from '../../compare'
  import { t } from '../../i18n.svelte'

  let { before, after, pointer }: { before: unknown; after: unknown; pointer: string } = $props()

  const PAGE = 400
  let shown = $state(PAGE)
  $effect.pre(() => {
    void pointer
    shown = PAGE
  })

  const diff = $derived(lineDiff(resolve(before, pointer), resolve(after, pointer)))
  const changes = $derived(diff.before.filter((l) => l.changed).length + diff.after.filter((l) => l.changed).length)
  const longest = $derived(Math.max(diff.before.length, diff.after.length))
</script>

<p class="muted small">{changes ? t('compare_json_changes', { count: changes }) : t('compare_json_same')}</p>
<div class="sides">
  {#each [['a', diff.before], ['b', diff.after]] as const as [side, lines] (side)}
    <div class="side">
      <div class="head muted">{side === 'a' ? t('compare_side_a') : t('compare_side_b')}</div>
      {#if lines.length}
        <pre>{#each lines.slice(0, shown) as l, i (i)}<span class:del={l.changed && side === 'a'} class:add={l.changed && side === 'b'}>{l.text || ' '}</span>{/each}</pre>
      {:else}
        <p class="muted small">{t('compare_json_missing')}</p>
      {/if}
    </div>
  {/each}
</div>
{#if longest > shown}
  <button class="more" onclick={() => (shown += PAGE)}>{t('json_more', { count: longest - shown })}</button>
{/if}

<style>
  .sides {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 12px;
  }
  .side {
    min-width: 0;
    border: 1px solid var(--line-soft);
    border-radius: 4px;
    overflow: auto;
    max-height: 70vh;
  }
  .head {
    position: sticky;
    top: 0;
    padding: 4px 10px;
    font-size: 12px;
    background: var(--card);
    border-bottom: 1px solid var(--line-soft);
  }
  pre {
    margin: 0;
    padding: 6px 0;
    font-family: ui-monospace, 'Cascadia Mono', Consolas, monospace;
    font-size: 12px;
    line-height: 1.5;
  }
  pre span {
    display: block;
    padding: 0 10px;
    white-space: pre;
  }
  .del {
    background: var(--bad-bg);
    color: var(--bad);
  }
  .add {
    background: var(--good-bg);
    color: var(--good);
  }
  .small {
    font-size: 12px;
  }
  .more {
    margin-top: 8px;
  }
</style>
