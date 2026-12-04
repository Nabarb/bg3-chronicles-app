<script lang="ts">
  import { api, ApiError, call, type Schemas } from '../lib/api/client'
  import PageHeader from '../lib/components/PageHeader.svelte'
  import { report } from '../lib/errors.svelte'
  import { i18n, t } from '../lib/i18n.svelte'
  import { href } from '../lib/router.svelte'

  let list = $state<Schemas['SnapshotEntry'][] | null>(null)
  let noCampaign = $state(false)

  async function load(): Promise<void> {
    try {
      list = await call(api.GET('/api/snapshots'))
    } catch (err) {
      if (err instanceof ApiError && err.code === 'no_campaign') noCampaign = true
      else report(err)
      list = []
    }
  }

  function when(iso: string | null): string {
    return iso ? new Date(iso).toLocaleString(i18n.locale, { dateStyle: 'medium', timeStyle: 'short' }) : ''
  }

  load()
</script>

<PageHeader eyebrow={t('nav_snapshots')} title={t('snapshots_title')} />

<section class="card">
  {#if noCampaign}
    <p class="muted">{t('snapshots_no_campaign')} <a href={href('campaign')}>{t('nav_campaign')}</a></p>
  {:else if list === null}
    <p class="muted">{t('common_loading')}</p>
  {:else if list.length === 0}
    <p class="muted">{t('snapshots_empty')}</p>
  {:else}
    {#each [...list].reverse() as s (s.snapshot_id)}
      <a class="row link" href={href('snapshots', s.snapshot_id)}>
        <span class="label">
          <strong>{s.session_label ?? s.save_name}</strong>
          <span class="muted small">{s.save_name} · {when(s.save_time)}</span>
        </span>
        {#if s.honour}<span class="pill honour">{t('saves_honour')}</span>{/if}
        {#if s.party_level}<span class="muted">{t('saves_level', { level: s.party_level })}</span>{/if}
        <span class="go" aria-hidden="true">›</span>
      </a>
    {/each}
  {/if}
</section>

<style>
  .label {
    flex: 1;
    display: flex;
    flex-direction: column;
  }
  .link {
    color: inherit;
    text-decoration: none;
    border-radius: 4px;
    padding-left: 8px;
    padding-right: 8px;
  }
  .link:hover {
    background: var(--hover);
  }
  .small {
    font-size: 12px;
  }
  .pill.honour {
    color: var(--bad);
    background: var(--bad-bg);
  }
  .go {
    color: var(--gold);
    font-size: 20px;
  }
</style>
