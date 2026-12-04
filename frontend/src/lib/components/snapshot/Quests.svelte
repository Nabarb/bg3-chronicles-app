<script lang="ts">
  import { t } from '../../i18n.svelte'
  import { matches, questViews, type State, type Texts } from '../../snapshot'

  let { save, texts }: { save: State; texts: Texts | null } = $props()

  type Filter = 'active' | 'completed' | 'all'
  const filters: Filter[] = ['active', 'completed', 'all']
  let filter = $state<Filter>('active')
  let query = $state('')

  const all = $derived(questViews(save, texts))
  const counts = $derived({
    active: all.filter((q) => !q.completed).length,
    completed: all.filter((q) => q.completed).length,
    all: all.length,
  })
  const shown = $derived(
    all
      .filter((q) => filter === 'all' || (filter === 'completed') === q.completed)
      .filter((q) => matches(query, q.title, q.id, ...q.steps.map((s) => s.text ?? s.id)))
      // untitled (internal, e.g. HIDDEN_*) quests after the named ones
      .sort((a, b) => Number(a.title === null) - Number(b.title === null) || (a.title ?? a.id).localeCompare(b.title ?? b.id)),
  )
</script>

<div class="toolbar">
  <div class="segmented" role="radiogroup" aria-label={t('snapshot_tab_quests')}>
    {#each filters as f (f)}
      <button role="radio" aria-checked={filter === f} class:on={filter === f} onclick={() => (filter = f)}>
        {t(`snapshot_quests_${f}`, { count: counts[f] })}
      </button>
    {/each}
  </div>
  <input type="search" bind:value={query} placeholder={t('snapshot_search')} aria-label={t('snapshot_search')} />
</div>

{#if shown.length === 0}
  <p class="muted">{t('snapshot_no_match')}</p>
{:else}
  {#each shown as q (q.id)}
    <details class="quest">
      <summary>
        <span class="title">{q.title ?? q.id}</span>
        {#if q.completed}<span class="pill good">{t('snapshot_quest_completed')}</span>{/if}
        {#if q.disabled}<span class="pill">{t('snapshot_quest_disabled')}</span>{/if}
        <span class="muted count">{t('snapshot_steps', { count: q.steps.length })}</span>
      </summary>
      <div class="body">
        <div class="muted id">{[q.id, q.category].filter(Boolean).join(" · ")}</div>
        <ol>
          {#each q.steps as s (s.id)}
            <li>
              {#if s.text}{s.text}{/if}
              <span class="id muted">{s.id}</span>
            </li>
          {/each}
        </ol>
      </div>
    </details>
  {/each}
{/if}
{#if !texts}<p class="muted note">{t('snapshot_no_texts')}</p>{/if}

<style>
  .toolbar {
    display: flex;
    flex-wrap: wrap;
    gap: 12px;
    justify-content: space-between;
    margin-bottom: 12px;
  }
  input[type='search'] {
    width: 260px;
  }
  .quest {
    border-top: 1px solid var(--line-soft);
  }
  summary {
    display: flex;
    align-items: center;
    gap: 10px;
    min-height: var(--touch);
    cursor: pointer;
  }
  .title {
    flex: 1;
  }
  .count {
    font-size: 12px;
  }
  .body {
    padding: 0 0 12px 18px;
  }
  .id {
    font-family: ui-monospace, Consolas, monospace;
    font-size: 11.5px;
  }
  ol {
    margin: 6px 0 0;
    padding-left: 20px;
    display: flex;
    flex-direction: column;
    gap: 6px;
  }
  li .id {
    display: block;
  }
  .note {
    font-size: 13px;
  }
</style>
