<script lang="ts">
  // The two state.json side by side at one JSON Pointer (M1-18), equal lines on the same row, a
  // blank where a side lacks the line. The sides scroll together unless the user turns it off
  // (M4-14). Long values show in pages so the flags list does not freeze the page.
  import { alignLines, resolve } from '../../compare'
  import { setup, updateConfig } from '../../config.svelte'
  import { report } from '../../errors.svelte'
  import { t } from '../../i18n.svelte'

  let { before, after, pointer }: { before: unknown; after: unknown; pointer: string } = $props()

  const PAGE = 400
  let shown = $state(PAGE)
  $effect.pre(() => {
    void pointer
    shown = PAGE
  })

  const values = $derived({ a: resolve(before, pointer), b: resolve(after, pointer) })
  const rows = $derived(alignLines(values.a, values.b))
  const changes = $derived(rows.reduce((n, r) => n + (r.changed ? Number(r.a !== null) + Number(r.b !== null) : 0), 0))
  // both sides as wide as the longest line, so they reach the same end
  const width = $derived(rows.reduce((n, r) => Math.max(n, r.a?.length ?? 0, r.b?.length ?? 0), 0))

  const together = $derived(setup.status?.compare_sync ?? true)
  type Side = 'a' | 'b'
  const panes = $state<Record<Side, HTMLElement | undefined>>({ a: undefined, b: undefined })
  // where the other side was last put: its own scroll event must not move the first one back
  const placed: Partial<Record<Side, { top: number; left: number }>> = {}

  function follow(side: Side): void {
    const from = panes[side]
    const other = side === 'a' ? 'b' : 'a'
    const to = panes[other]
    if (!together || !from || !to) return
    const echo = placed[side]
    delete placed[side]
    if (echo && echo.top === from.scrollTop && echo.left === from.scrollLeft) return
    if (to.scrollTop === from.scrollTop && to.scrollLeft === from.scrollLeft) return
    const was = { top: to.scrollTop, left: to.scrollLeft }
    to.scrollTo({ top: from.scrollTop, left: from.scrollLeft, behavior: 'instant' })
    const now = { top: to.scrollTop, left: to.scrollLeft }
    if (now.top !== was.top || now.left !== was.left) placed[other] = now
  }

  async function toggle(box: HTMLInputElement): Promise<void> {
    try {
      await updateConfig({ compare_sync: box.checked })
      delete placed.a
      delete placed.b
      follow('a')
    } catch (err) {
      box.checked = together
      report(err)
    }
  }
</script>

<div class="bar">
  <span class="muted">{changes ? t('compare_json_changes', { count: changes }) : t('compare_json_same')}</span>
  <label><input type="checkbox" checked={together} onchange={(e) => toggle(e.currentTarget)} />{t('compare_json_sync')}</label>
</div>
<div class="sides">
  {#each ['a', 'b'] as const as side (side)}
    {@const name = side === 'a' ? t('compare_side_a') : t('compare_side_b')}
    <!-- svelte-ignore a11y_no_noninteractive_tabindex (scrolled with the keyboard) -->
    <div class="side" role="region" aria-label={name} tabindex="0" bind:this={panes[side]} onscroll={() => follow(side)}>
      <div class="head muted">{name}</div>
      {#if values[side] !== undefined}
        <pre style:--width="{width}ch">{#each rows.slice(0, shown) as r, i (i)}<span class:gap={r[side] === null} class:del={r.changed && side === 'a' && r.a !== null} class:add={r.changed && side === 'b' && r.b !== null}>{r[side] || ' '}</span>{/each}</pre>
      {:else}
        <p class="muted small">{t('compare_json_missing')}</p>
      {/if}
    </div>
  {/each}
</div>
{#if rows.length > shown}
  <button class="more" onclick={() => (shown += PAGE)}>{t('json_more', { count: rows.length - shown })}</button>
{/if}

<style>
  .bar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 4px 16px;
    margin-bottom: 8px;
    font-size: 12px;
  }
  .bar label {
    display: flex;
    align-items: center;
    gap: 6px;
  }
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
    left: 0;
    padding: 4px 10px;
    font-size: 12px;
    background: var(--card);
    border-bottom: 1px solid var(--line-soft);
  }
  pre {
    box-sizing: content-box;
    width: max-content;
    min-width: max(100%, calc(var(--width) + 20px));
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
  .gap {
    background: var(--line-soft);
    opacity: 0.4;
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
