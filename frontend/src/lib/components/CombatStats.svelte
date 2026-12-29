<script lang="ts">
  // The session's log in numbers (M4-06): MVP, strongest hit and most downs, a table per
  // character, and the fights one by one. A fight lived again after a reload is marked and is
  // not in the totals.
  import type { Schemas } from '../api/client'
  import { i18n, t } from '../i18n.svelte'

  let { summary: s }: { summary: Schemas['ChronicleSummary'] } = $props()

  type Counts = Record<string, number>
  const COLUMNS = ['kills', 'dealt', 'healed', 'taken', 'misses', 'downed', 'died', 'friendly'] as const

  const people = $derived(
    [...new Set(COLUMNS.flatMap((c) => Object.keys(s[c])))].sort(
      (a, b) => (s.dealt[b] ?? 0) - (s.dealt[a] ?? 0) || a.localeCompare(b),
    ),
  )
  // a column nobody has a number in says nothing
  const columns = $derived(COLUMNS.filter((c) => Object.values(s[c]).some((n) => n > 0)))

  function num(n: number): string {
    return n.toLocaleString(i18n.locale)
  }

  function time(iso: string): string {
    return new Date(iso).toLocaleTimeString(i18n.locale, { timeStyle: 'short' })
  }

  function names(counts: Counts): string {
    return Object.entries(counts)
      .map(([who, n]) => (n > 1 ? `${who} ×${n}` : who))
      .join(', ')
  }

  function tally(list: string[]): string {
    const counts: Counts = {}
    for (const who of list) counts[who] = (counts[who] ?? 0) + 1
    return names(counts)
  }
</script>

<ul class="best" data-testid="combat-best">
  {#if s.mvp}
    <li><strong>{t('combat_mvp')}</strong> <span>{t('combat_mvp_text', { who: s.mvp.who, share: Math.round(s.mvp.share * 100) })}</span></li>
  {/if}
  {#if s.strongest}
    <li><strong>{t('combat_strongest')}:</strong> <span>{t('combat_hit', { who: s.strongest.who, dmg: num(s.strongest.dmg), target: s.strongest.target })}</span></li>
  {/if}
  {#if s.most_downed}
    <li><strong>{t('combat_most_downed')}</strong> <span>{s.most_downed.who.join(', ')} ({num(s.most_downed.count)})</span></li>
  {/if}
</ul>

{#if people.length && columns.length}
  <div class="scroll">
    <table data-testid="combat-table">
      <thead>
        <tr>
          <th scope="col">{t('combat_character')}</th>
          {#each columns as c (c)}<th scope="col" class="n">{t(`combat_col_${c}`)}</th>{/each}
        </tr>
      </thead>
      <tbody>
        {#each people as who (who)}
          <tr>
            <th scope="row">{who}</th>
            {#each columns as c (c)}<td class="n" class:zero={!s[c][who]}>{num(s[c][who] ?? 0)}</td>{/each}
          </tr>
        {/each}
      </tbody>
    </table>
  </div>
{/if}

{#if s.combats.length}
  <details>
    <summary>{t('combat_list', { count: s.combats.length })}</summary>
    <ol class="fights" data-testid="combat-list">
      {#each s.combats as f (`${f.log}-${f.n}`)}
        <li>
          <div>
            <span class="time">{time(f.start)}</span>
            <strong>{names(f.foes) || t('combat_no_foes')}</strong>
            {#if f.undone}<span class="pill">{t('combat_undone')}</span>{/if}
          </div>
          <div class="muted small">
            {[
              t('combat_length', { minutes: Math.max(1, Math.round(f.seconds / 60)), rounds: f.rounds }),
              f.kills ? t('combat_kills', { list: names(f.killers) }) : '',
              f.downed.length ? t('combat_downed', { list: tally(f.downed) }) : '',
              f.died.length ? t('combat_died', { list: tally(f.died) }) : '',
              f.strongest ? `${t('combat_strongest')}: ${t('combat_hit', { who: f.strongest.who, dmg: num(f.strongest.dmg), target: f.strongest.target })}` : '',
            ]
              .filter(Boolean)
              .join(' · ')}
          </div>
        </li>
      {/each}
    </ol>
    {#if s.combats.some((f) => f.undone)}<p class="muted small">{t('combat_undone_hint')}</p>{/if}
  </details>
{/if}

<style>
  .best,
  .fights {
    list-style: none;
    margin: 8px 0;
    padding: 0;
  }
  .best li {
    padding: 2px 0;
  }
  .scroll {
    overflow-x: auto;
  }
  table {
    border-collapse: collapse;
    margin: 8px 0;
  }
  th,
  td {
    padding: 4px 12px 4px 0;
    text-align: left;
    border-bottom: 1px solid var(--line);
  }
  thead th {
    font-size: 12px;
    color: var(--muted);
    font-weight: normal;
  }
  .n {
    text-align: right;
    font-variant-numeric: tabular-nums;
  }
  .zero {
    color: var(--muted);
  }
  .fights li {
    padding: 6px 0;
    border-bottom: 1px solid var(--line);
  }
  .time {
    font-variant-numeric: tabular-nums;
    margin-right: 6px;
  }
  .small {
    font-size: 12px;
  }
</style>
