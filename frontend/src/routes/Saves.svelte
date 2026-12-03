<script lang="ts">
  import { api, call, type Schemas } from '../lib/api/client'
  import PageHeader from '../lib/components/PageHeader.svelte'
  import Thumbnail from '../lib/components/Thumbnail.svelte'
  import { report } from '../lib/errors.svelte'
  import { i18n, t } from '../lib/i18n.svelte'

  let saves = $state<Schemas['SaveItem'][] | null>(null)

  async function load(): Promise<void> {
    try {
      saves = await call(api.GET('/api/saves'))
    } catch (err) {
      saves = []
      report(err)
    }
  }

  function when(iso: string | null | undefined): string {
    return iso ? new Date(iso).toLocaleString(i18n.locale, { dateStyle: 'medium', timeStyle: 'short' }) : ''
  }

  load()
</script>

<PageHeader eyebrow={t('nav.saves')} title={t('saves.title')}>
  <button onclick={load}>{t('common.refresh')}</button>
</PageHeader>

<section class="card">
  {#if saves === null}
    <p class="muted">{t('common.loading')}</p>
  {:else if saves.length === 0}
    <p class="muted">{t('saves.empty')}</p>
  {:else}
    <p class="muted">{t('saves.count', { count: saves.length })}</p>
    {#each saves as s (s.folder)}
      <div class="row">
        <Thumbnail save={s.folder} alt={s.name} />
        <div class="main">
          <div>{s.name}</div>
          <div class="muted small">{when(s.saved_at ?? s.modified)}{#if s.level} · {s.level}{/if}</div>
        </div>
        {#if s.error}<span class="pill bad">{t(`save.error.${s.error}`)}</span>{/if}
        {#if s.honour}<span class="pill">{t('saves.honour')}</span>{/if}
        {#if s.party_level}<span class="muted">{t('saves.level', { level: s.party_level })}</span>{/if}
      </div>
    {/each}
  {/if}
</section>

<style>
  .main {
    flex: 1;
    min-width: 0;
  }
  .small {
    font-size: 12px;
  }
</style>
