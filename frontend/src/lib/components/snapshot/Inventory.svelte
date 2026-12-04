<script lang="ts">
  // Inventories per owner (the extraction keys them by class, e.g. "Barbarian": the party member
  // with that class is shown next to it), with a search across all of them.
  import { t } from '../../i18n.svelte'
  import { inventoryRows, matches, type State, type Texts } from '../../snapshot'

  let { save, texts }: { save: State; texts: Texts | null } = $props()
  let query = $state('')
  let owner = $state<string | null>(null)

  const owners = $derived(Object.keys(save.inventory ?? {}))
  const groups = $derived(
    owners
      .filter((o) => owner === null || o === owner)
      .map((o) => ({ owner: o, rows: inventoryRows(save, texts, o).filter((r) => matches(query, r.name, r.id)) }))
      .filter((g) => g.rows.length > 0),
  )

  function who(o: string): string {
    const m = (save.party ?? []).find((p) => p.cls === o && p.name)
    return m?.name ? `${m.name} · ${o}` : o
  }
</script>

{#if owners.length === 0}
  <p class="muted">{t('snapshot_empty_section')}</p>
{:else}
  <div class="toolbar">
    <div class="segmented" role="radiogroup" aria-label={t('snapshot_inventory_owner')}>
      <button role="radio" aria-checked={owner === null} class:on={owner === null} onclick={() => (owner = null)}>{t('snapshot_inventory_all')}</button>
      {#each owners as o (o)}
        <button role="radio" aria-checked={owner === o} class:on={owner === o} onclick={() => (owner = o)}>{who(o)}</button>
      {/each}
    </div>
    <input type="search" bind:value={query} placeholder={t('snapshot_search')} aria-label={t('snapshot_search')} />
  </div>
  {#if groups.length === 0}
    <p class="muted">{t('snapshot_no_match')}</p>
  {/if}
  {#each groups as g (g.owner)}
    <h3>{who(g.owner)} <span class="muted">{t('snapshot_items', { count: g.rows.reduce((n, r) => n + r.count, 0) })}</span></h3>
    <ul>
      {#each g.rows as r (r.id)}
        <li>
          <span>{r.name}{#if r.count > 1}<span class="muted times">{t('snapshot_times', { count: r.count })}</span>{/if}</span>
          {#if r.name !== r.id}<span class="id muted">{r.id}</span>{/if}
        </li>
      {/each}
    </ul>
  {/each}
  {#if !texts?.items || Object.keys(texts.items).length === 0}<p class="muted note">{t('snapshot_no_lookup')}</p>{/if}
{/if}

<style>
  .toolbar {
    display: flex;
    flex-wrap: wrap;
    gap: 12px;
    justify-content: space-between;
    margin-bottom: 8px;
  }
  .segmented {
    flex-wrap: wrap;
  }
  input[type='search'] {
    width: 260px;
  }
  h3 {
    font-size: 15px;
    margin: 18px 0 6px;
    color: var(--gold-strong);
  }
  ul {
    list-style: none;
    margin: 0;
    padding: 0;
    columns: 2 300px;
    column-gap: 24px;
  }
  li {
    break-inside: avoid;
    display: flex;
    justify-content: space-between;
    gap: 8px;
    padding: 4px 0;
    border-top: 1px solid var(--line-soft);
    font-size: 13px;
  }
  .id {
    font-family: ui-monospace, Consolas, monospace;
    font-size: 11px;
    text-align: right;
    overflow-wrap: anywhere;
  }
  .times {
    margin-left: 6px;
  }
  .note {
    font-size: 13px;
  }
</style>
