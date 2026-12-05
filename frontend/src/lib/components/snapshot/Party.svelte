<script lang="ts">
  import { i18n, t } from '../../i18n.svelte'
  import { ABILITIES, abilityName, isGuid, modifier, partyCards, type Portraits, type State } from '../../snapshot'
  import Portrait from './Portrait.svelte'

  let { save, snapshot, portraits = null }: { save: State; snapshot: string; portraits?: Portraits | null } = $props()
  const cards = $derived(partyCards(save, portraits))
  const number = $derived(new Intl.NumberFormat(i18n.locale))

  function label(value: string | null | undefined): string {
    if (!value || isGuid(value)) return '?'
    return value.replace(/_/g, ' ')
  }

  function withSub(cls: string | null | undefined, sub: string | null | undefined): string {
    return sub ? `${label(cls)} (${label(sub)})` : label(cls)
  }
</script>

{#if cards.length === 0}
  <p class="muted">{t('snapshot_empty_section')}</p>
{:else}
  <div class="cards">
    {#each cards as c, i (i)}
      {@const m = c.member}
      {@const s = c.sheet}
      <article class="member">
        <header>
          {#if c.portrait}<Portrait {snapshot} template={c.portrait} alt={t('snapshot_portrait_of', { name: c.name })} />{/if}
          <div class="who">
            <h3>{c.name}</h3>
            {#if m?.player && m.player !== '?'}<span class="muted">{m.player}</span>{/if}
          </div>
        </header>
        <dl>
          {#if m?.race}<dt>{t('snapshot_race')}</dt><dd>{label(m.race)}</dd>{/if}
          {#if s?.classes?.length}
            <dt>{t('snapshot_classes')}</dt>
            <dd>
              {#each s.classes as k, j (j)}
                <div title={isGuid(k.cls) ? k.cls ?? '' : ''}>
                  {withSub(k.cls, k.sub)} · {t('snapshot_level_short', { level: k.level })}
                </div>
              {/each}
            </dd>
          {:else if m?.cls}
            <dt>{t('snapshot_classes')}</dt><dd>{withSub(m.cls, m.sub)}</dd>
          {/if}
          {#if (s?.level ?? m?.level) != null}<dt>{t('snapshot_level')}</dt><dd>{s?.level ?? m?.level}</dd>{/if}
          {#if (s?.xp ?? m?.xp) != null}<dt>{t('snapshot_xp')}</dt><dd>{number.format((s?.xp ?? m?.xp) as number)}</dd>{/if}
          {#if s?.hp}
            <dt>{t('snapshot_hp')}</dt>
            <dd>
              <div class="hp" title={t('snapshot_hp_of', { hp: s.hp[0], max: s.hp[1] })}>
                <div class="bar" style:width="{s.hp[1] ? Math.max(0, Math.min(100, (100 * s.hp[0]) / s.hp[1])) : 0}%"></div>
              </div>
              <span class="muted">{t('snapshot_hp_of', { hp: s.hp[0], max: s.hp[1] })}</span>
            </dd>
          {/if}
        </dl>
        {#if s?.abilities}
          <div class="abilities">
            {#each ABILITIES as a (a)}
              {#if s.abilities[a] != null}
                <div class="ability" title={abilityName(a)}>
                  <span class="abbr">{a}</span>
                  <strong>{s.abilities[a]}</strong>
                  <span class="muted">{modifier(s.abilities[a])}</span>
                </div>
              {/if}
            {/each}
          </div>
        {/if}
      </article>
    {/each}
  </div>
{/if}

<style>
  .cards {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
    gap: 16px;
  }
  .member {
    border: 1px solid var(--line-soft);
    border-radius: var(--radius);
    padding: 14px 16px;
    display: flex;
    flex-direction: column;
    gap: 10px;
  }
  header {
    display: flex;
    align-items: center;
    gap: 12px;
  }
  .who {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 4px 8px;
    flex: 1;
    min-width: 0;
  }
  h3 {
    margin: 0;
    font-family: var(--font-title);
    font-size: 18px;
    color: var(--gold-strong);
  }
  dl {
    display: grid;
    grid-template-columns: 90px 1fr;
    gap: 4px 10px;
    margin: 0;
    font-size: 13px;
  }
  dt {
    color: var(--muted);
  }
  dd {
    margin: 0;
  }
  .hp {
    height: 6px;
    border-radius: 3px;
    background: var(--track);
    overflow: hidden;
    margin: 6px 0 2px;
  }
  .bar {
    height: 100%;
    background: var(--good);
  }
  .abilities {
    display: grid;
    grid-template-columns: repeat(6, 1fr);
    gap: 4px;
  }
  .ability {
    display: flex;
    flex-direction: column;
    align-items: center;
    padding: 4px 0;
    border: 1px solid var(--line-soft);
    border-radius: 4px;
    font-size: 12px;
  }
  .abbr {
    font-size: 10px;
    letter-spacing: 0.08em;
    color: var(--gold);
  }
  .ability strong {
    font-size: 15px;
  }
</style>
