<script lang="ts">
  import { api, call, type Schemas } from '../lib/api/client'
  import CampaignConfig from '../lib/components/CampaignConfig.svelte'
  import PageHeader from '../lib/components/PageHeader.svelte'
  import { report } from '../lib/errors.svelte'
  import { t } from '../lib/i18n.svelte'

  let campaign = $state<Schemas['CampaignInfo'] | null>(null)
  let loaded = $state(false)
  let folder = $state('')
  let busy = $state(false)

  async function load(): Promise<void> {
    try {
      campaign = (await call(api.GET('/api/campaign'))) ?? null
    } catch (err) {
      report(err)
    } finally {
      loaded = true
    }
  }

  async function open(ev: SubmitEvent): Promise<void> {
    ev.preventDefault()
    busy = true
    try {
      campaign = await call(api.POST('/api/campaign/open', { body: { root: folder.trim() } }))
    } catch (err) {
      report(err)
    } finally {
      busy = false
    }
  }

  load()
</script>

<PageHeader eyebrow={t('nav_campaign')} title={campaign ? t('campaign_title_open') : t('campaign_title_none')} />

{#if loaded}
  <section class="card">
    {#if campaign}
      <div class="row"><span class="muted label">{t('campaign_folder')}</span><span>{campaign.root}</span></div>
      <div class="row"><span class="muted label">{t('campaign_snapshots')}</span><span>{campaign.snapshots}</span></div>
    {:else}
      <p class="muted">{t('campaign_none')}</p>
    {/if}
    <form onsubmit={open}>
      <label>
        <span class="muted">{t('campaign_folder_prompt')}</span>
        <input bind:value={folder} required placeholder={t('campaign_folder_placeholder')} />
      </label>
      <button class="primary" disabled={busy || !folder.trim()}>{t('campaign_open')}</button>
    </form>
  </section>
  {#if campaign}
    {#key campaign.root}<CampaignConfig />{/key}
  {/if}
{/if}

<style>
  .label {
    width: 160px;
  }
  form {
    display: flex;
    align-items: flex-end;
    gap: 12px;
    margin-top: 16px;
  }
  label {
    flex: 1;
    display: flex;
    flex-direction: column;
    gap: 6px;
    font-size: 12px;
  }
</style>
