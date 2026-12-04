<script lang="ts">
  import { api, ApiError, call, type Schemas } from '../lib/api/client'
  import PageHeader from '../lib/components/PageHeader.svelte'
  import { report } from '../lib/errors.svelte'
  import { t } from '../lib/i18n.svelte'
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

  load()
</script>

<PageHeader eyebrow={t('nav.snapshots')} title={t('snapshots.title')} />

<section class="card">
  {#if noCampaign}
    <p class="muted">{t('snapshots.no_campaign')} <a href={href('campaign')}>{t('nav.campaign')}</a></p>
  {:else if list === null}
    <p class="muted">{t('common.loading')}</p>
  {:else if list.length === 0}
    <p class="muted">{t('snapshots.empty')}</p>
  {:else}
    {#each list as s (s.snapshot_id)}
      <div class="row">
        <span class="label">{s.session_label ?? s.save_name}</span>
        <span class="muted">{s.snapshot_id}</span>
      </div>
    {/each}
  {/if}
</section>

<style>
  .label {
    flex: 1;
  }
</style>
