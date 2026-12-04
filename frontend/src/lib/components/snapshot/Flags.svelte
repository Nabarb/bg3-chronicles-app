<script lang="ts">
  // Story flags, searched by name. Thousands of them: only the first matches are drawn.
  import { t } from '../../i18n.svelte'
  import { isGuid, matches, type State } from '../../snapshot'

  let { save }: { save: State } = $props()
  const LIMIT = 300
  let query = $state('')
  let which = $state<'true' | 'false'>('true')

  const all = $derived(which === 'true' ? (save.flags_true ?? []) : (save.flags_false ?? []))
  const found = $derived(all.filter((f) => matches(query, f)))
</script>

<div class="toolbar">
  <div class="segmented" role="radiogroup" aria-label={t('snapshot_tab_flags')}>
    <button role="radio" aria-checked={which === 'true'} class:on={which === 'true'} onclick={() => (which = 'true')}>
      {t('snapshot_flags_true', { count: save.flags_true?.length ?? 0 })}
    </button>
    <button role="radio" aria-checked={which === 'false'} class:on={which === 'false'} onclick={() => (which = 'false')}>
      {t('snapshot_flags_false', { count: save.flags_false?.length ?? 0 })}
    </button>
  </div>
  <input type="search" bind:value={query} placeholder={t('snapshot_search')} aria-label={t('snapshot_search')} />
</div>

<p class="muted small">
  {t('snapshot_flags_found', { count: found.length })}
  {#if save.flags_unresolved}· {t('snapshot_flags_unresolved', { count: save.flags_unresolved })}{/if}
</p>
<ul>
  {#each found.slice(0, LIMIT) as f (f)}
    <li class:guid={isGuid(f)}>{f}</li>
  {/each}
</ul>
{#if found.length > LIMIT}<p class="muted small">{t('snapshot_flags_more', { count: found.length - LIMIT })}</p>{/if}

<style>
  .toolbar {
    display: flex;
    flex-wrap: wrap;
    gap: 12px;
    justify-content: space-between;
  }
  input[type='search'] {
    width: 260px;
  }
  .small {
    font-size: 13px;
  }
  ul {
    list-style: none;
    margin: 0;
    padding: 0;
    columns: 2 320px;
    column-gap: 24px;
  }
  li {
    break-inside: avoid;
    padding: 3px 0;
    font-family: ui-monospace, Consolas, monospace;
    font-size: 12px;
    overflow-wrap: anywhere;
  }
  li.guid {
    color: var(--muted);
  }
</style>
