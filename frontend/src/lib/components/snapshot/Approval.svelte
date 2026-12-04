<script lang="ts">
  // Approval per companion and per character it is felt towards; the game's range is -100..100.
  import { t } from '../../i18n.svelte'
  import { isGuid, type State } from '../../snapshot'

  let { save }: { save: State } = $props()
  const rows = $derived(
    (save.ecs?.approval ?? []).map((a) => ({
      companion: a.companion,
      towards: Object.entries(a.towards).sort((x, y) => y[1] - x[1]),
    })),
  )

  function width(v: number): number {
    return Math.min(50, (Math.abs(v) / 100) * 50)
  }
</script>

{#if rows.length === 0}
  <p class="muted">{t('snapshot_empty_section')}</p>
{:else}
  <div class="cards">
    {#each rows as r (r.companion)}
      <article>
        <h3>{r.companion}</h3>
        {#each r.towards as [who, value] (who)}
          <div class="row">
            <span class="who" title={isGuid(who) ? who : ''}>{isGuid(who) ? t('snapshot_unknown_character') : who}</span>
            <div class="scale" aria-hidden="true">
              <div class="bar" class:neg={value < 0} style:width="{width(value)}%" style:left={value < 0 ? `${50 - width(value)}%` : '50%'}></div>
            </div>
            <span class="value" class:neg={value < 0}>{value > 0 ? `+${value}` : value}</span>
          </div>
        {/each}
      </article>
    {/each}
  </div>
{/if}

<style>
  .cards {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(320px, 1fr));
    gap: 16px;
  }
  article {
    border: 1px solid var(--line-soft);
    border-radius: var(--radius);
    padding: 12px 16px;
  }
  h3 {
    margin: 0 0 6px;
    font-family: var(--font-title);
    font-size: 17px;
    color: var(--gold-strong);
  }
  .row {
    display: grid;
    grid-template-columns: 1fr 120px 42px;
    align-items: center;
    gap: 10px;
    padding: 4px 0;
    font-size: 13px;
  }
  .who {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .scale {
    position: relative;
    height: 8px;
    background: var(--track);
    border-radius: 4px;
  }
  .scale::after {
    content: '';
    position: absolute;
    left: 50%;
    top: -2px;
    bottom: -2px;
    width: 1px;
    background: var(--muted);
  }
  .bar {
    position: absolute;
    top: 0;
    bottom: 0;
    background: var(--good);
    border-radius: 4px;
  }
  .bar.neg {
    background: var(--bad);
  }
  .value {
    text-align: right;
    font-variant-numeric: tabular-nums;
    color: var(--good);
  }
  .value.neg {
    color: var(--bad);
  }
</style>
