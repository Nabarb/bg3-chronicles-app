<script lang="ts">
  // The dialogs the game keeps (the last 100), newest first: who spoke, where, the rolls, and the
  // lines with who chose them when dialogs_text.json exists.
  import { t } from '../../i18n.svelte'
  import { matches, skillName, type Dialog, type Roll } from '../../snapshot'

  let { dialogs }: { dialogs: Dialog[] } = $props()
  let query = $state('')
  let rollsOnly = $state(false)

  function rollText(r: Roll): string {
    const passive = r.passive ? ` (${t('snapshot_passive')})` : ''
    const mark = r.success === true ? ' ✓' : r.success === false ? ' ✗' : ''
    return `${r.who}: ${skillName(r)}${passive}${mark}`
  }

  const ordered = $derived(
    dialogs
      .map((d, i) => ({ d, i }))
      .sort((a, b) => (b.d.day ?? -1) - (a.d.day ?? -1) || (b.d.t ?? -1) - (a.d.t ?? -1) || b.i - a.i)
      .map((x) => x.d),
  )
  const shown = $derived(
    ordered.filter(
      (d) =>
        (!rollsOnly || d.rolls.length > 0) &&
        matches(query, d.speaker, d.place, d.file, ...d.rolls.map((r) => r.who), ...(d.lines ?? []).map((l) => l.text)),
    ),
  )
</script>

<div class="toolbar">
  <label class="check"><input type="checkbox" bind:checked={rollsOnly} /> {t('snapshot_dialogs_rolls_only')}</label>
  <input type="search" bind:value={query} placeholder={t('snapshot_search')} aria-label={t('snapshot_search')} />
</div>

{#if shown.length === 0}
  <p class="muted">{t('snapshot_no_match')}</p>
{/if}
{#each shown as d, i (`${d.file}-${d.t}-${i}`)}
  <details class="dialog">
    <summary>
      <span class="day muted">{d.day != null ? t('snapshot_day', { day: d.day }) : ''}</span>
      <span class="main">
        <strong>{d.speaker || d.file}</strong>
        {#if d.place}<span class="muted">{d.place}</span>{/if}
      </span>
      <span class="rolls">
        {#each d.rolls as r, j (j)}
          <span class="roll" class:ok={r.success === true} class:ko={r.success === false} title={r.after_line ?? ''}>
            {rollText(r)}
          </span>
        {/each}
      </span>
    </summary>
    <div class="body">
      <div class="id muted">{d.file}</div>
      {#if d.lines?.length}
        {#each d.lines as l, k (k)}
          <p><span class="who">{l.who}</span> {l.text}</p>
        {/each}
      {:else}
        <p class="muted">{t('snapshot_no_lines')}</p>
      {/if}
    </div>
  </details>
{/each}

<style>
  .toolbar {
    display: flex;
    flex-wrap: wrap;
    gap: 12px;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 8px;
  }
  .check {
    display: flex;
    align-items: center;
    gap: 8px;
    font-size: 13px;
  }
  input[type='search'] {
    width: 260px;
  }
  .dialog {
    border-top: 1px solid var(--line-soft);
  }
  summary {
    display: grid;
    grid-template-columns: 76px 1fr auto;
    align-items: center;
    gap: 12px;
    min-height: var(--touch);
    padding: 6px 0;
    cursor: pointer;
  }
  .day {
    font-size: 12px;
  }
  .main {
    display: flex;
    flex-direction: column;
    font-size: 13px;
    min-width: 0;
  }
  .rolls {
    display: flex;
    flex-wrap: wrap;
    justify-content: flex-end;
    gap: 4px;
    max-width: 420px;
  }
  .roll {
    font-size: 11.5px;
    padding: 2px 6px;
    border-radius: 3px;
    background: var(--hover);
  }
  .roll.ok {
    background: var(--good-bg);
    color: var(--good);
  }
  .roll.ko {
    background: var(--bad-bg);
    color: var(--bad);
  }
  .body {
    padding: 0 0 12px 88px;
    font-size: 13px;
  }
  .body p {
    margin: 4px 0;
  }
  .who {
    color: var(--gold-strong);
    font-weight: 600;
  }
  .who::after {
    content: ':';
  }
  .id {
    font-family: ui-monospace, Consolas, monospace;
    font-size: 11px;
  }
</style>
