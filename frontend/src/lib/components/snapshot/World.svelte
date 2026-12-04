<script lang="ts">
  // The save as a whole: time, place, leader, difficulty, supplies, deaths, mods, waypoints.
  import { i18n, t } from '../../i18n.svelte'
  import type { State } from '../../snapshot'

  let { save }: { save: State } = $props()
  const number = $derived(new Intl.NumberFormat(i18n.locale, { maximumFractionDigits: 1 }))
  const difficulty = $derived(Array.isArray(save.difficulty) ? save.difficulty.join(', ') : (save.difficulty ?? ''))
  const facts = $derived(
    [
      ['snapshot_game_day', save.game_day],
      ['snapshot_days_passed', save.ecs?.days_passed],
      ['snapshot_camp_supplies', save.ecs?.camp_supplies],
      ['snapshot_playtime', save.game_time_s != null ? t('snapshot_hours', { hours: number.format(save.game_time_s / 3600) }) : null],
      ['snapshot_place', save.level],
      ['snapshot_leader', save.leader],
      ['snapshot_difficulty', difficulty],
      ['snapshot_version', save.game_version],
      ['snapshot_save_time', save.save_time],
    ].filter(([, v]) => v != null && v !== '') as [string, string | number][],
  )
</script>

<dl class="facts">
  {#each facts as [key, value] (key)}
    <div><dt>{t(key)}</dt><dd>{typeof value === 'number' ? number.format(value) : value}</dd></div>
  {/each}
</dl>

<div class="lists">
  <section>
    <h3>{t('snapshot_dead', { count: save.ecs?.dead_globals?.length ?? 0 })}</h3>
    <ul>
      {#each save.ecs?.dead_globals ?? [] as d, i (i)}<li>{d.name}</li>{/each}
    </ul>
  </section>
  <section>
    <h3>{t('snapshot_mods', { count: save.mods?.length ?? 0 })}</h3>
    <ul>
      {#each save.mods ?? [] as m (m)}<li>{m}</li>{/each}
    </ul>
  </section>
  <section>
    <h3>{t('snapshot_waypoints', { count: save.waypoints?.length ?? 0 })}</h3>
    <p class="muted small">{t('snapshot_waypoints_hint')}</p>
    <ul class="mono">
      {#each save.waypoints ?? [] as w (w)}<li>{w}</li>{/each}
    </ul>
  </section>
</div>

<style>
  .facts {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
    gap: 12px;
    margin: 0 0 20px;
  }
  .facts div {
    border: 1px solid var(--line-soft);
    border-radius: var(--radius);
    padding: 10px 14px;
  }
  dt {
    font-size: 12px;
    color: var(--muted);
  }
  dd {
    margin: 2px 0 0;
    font-size: 16px;
    overflow-wrap: anywhere;
  }
  .lists {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(240px, 1fr));
    gap: 24px;
  }
  h3 {
    font-size: 15px;
    margin: 0 0 6px;
    color: var(--gold-strong);
  }
  ul {
    margin: 0;
    padding-left: 18px;
    font-size: 13px;
    max-height: 320px;
    overflow: auto;
  }
  .mono {
    font-family: ui-monospace, Consolas, monospace;
    font-size: 12px;
  }
  .small {
    font-size: 12px;
    margin: 0 0 6px;
  }
</style>
