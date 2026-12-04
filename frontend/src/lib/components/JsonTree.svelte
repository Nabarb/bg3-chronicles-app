<script lang="ts">
  // Navigable JSON: objects and arrays open on click, and their children are only rendered while
  // open, so a state.json with thousands of flags stays light. Long arrays show in pages.
  import { t } from '../i18n.svelte'
  import JsonTree from './JsonTree.svelte'

  let { value, name = null, open = false }: { value: unknown; name?: string | null; open?: boolean } = $props()

  const PAGE = 200
  let expanded = $state(false)
  let shown = $state(PAGE)
  $effect.pre(() => {
    expanded = open
  })

  const isArray = $derived(Array.isArray(value))
  const isObject = $derived(value !== null && typeof value === 'object')
  const entries = $derived(
    isObject ? (isArray ? (value as unknown[]).map((v, i) => [String(i), v] as const) : Object.entries(value as object)) : [],
  )
  const kind = $derived(value === null ? 'null' : typeof value)
</script>

{#if isObject}
  <div class="node">
    <button class="toggle" aria-expanded={expanded} onclick={() => (expanded = !expanded)}>
      <span class="caret">{expanded ? '▾' : '▸'}</span>
      {#if name !== null}<span class="key">{name}</span>{/if}
      <span class="muted">{isArray ? t('json_items', { count: entries.length }) : t('json_keys', { count: entries.length })}</span>
    </button>
    {#if expanded}
      <div class="children">
        {#each entries.slice(0, shown) as [k, v] (k)}
          <JsonTree value={v} name={k} />
        {/each}
        {#if entries.length > shown}
          <button class="more" onclick={() => (shown += PAGE)}>{t('json_more', { count: entries.length - shown })}</button>
        {/if}
      </div>
    {/if}
  </div>
{:else}
  <div class="leaf">
    {#if name !== null}<span class="key">{name}</span>{/if}
    <span class={kind}>{kind === 'string' ? JSON.stringify(value) : String(value)}</span>
  </div>
{/if}

<style>
  .node,
  .leaf {
    font-family: ui-monospace, 'Cascadia Mono', Consolas, monospace;
    font-size: 12.5px;
    line-height: 1.6;
  }
  .toggle {
    min-height: 0;
    padding: 0 4px;
    border: none;
    display: inline-flex;
    gap: 6px;
    align-items: baseline;
    font: inherit;
  }
  .caret {
    width: 10px;
    color: var(--gold);
  }
  .children {
    margin-left: 10px;
    padding-left: 12px;
    border-left: 1px solid var(--line-soft);
  }
  .leaf {
    padding-left: 20px;
    display: flex;
    gap: 6px;
    overflow-wrap: anywhere;
  }
  .key {
    color: var(--gold-strong);
  }
  .key::after {
    content: ':';
    color: var(--muted);
  }
  .string {
    color: var(--good);
  }
  .number {
    color: var(--bad);
  }
  .boolean,
  .null {
    color: var(--muted);
    font-style: italic;
  }
  .more {
    min-height: 28px;
    margin: 4px 0;
    font-size: 12px;
  }
</style>
