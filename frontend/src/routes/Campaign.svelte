<script lang="ts">
  // The open campaign: its timeline (M3-12), its folder and its settings. Opening, creating and switching campaigns
  // happen in the library (M3-05).
  import CampaignConfig from '../lib/components/CampaignConfig.svelte'
  import PageHeader from '../lib/components/PageHeader.svelte'
  import { loadCampaign, openCampaign } from '../lib/campaign.svelte'
  import { t } from '../lib/i18n.svelte'
  import { href } from '../lib/router.svelte'

  const campaign = $derived(openCampaign.info)
  loadCampaign()
</script>

<PageHeader eyebrow={t('nav_campaign')} title={campaign ? campaign.name : t('campaign_title_none')}>
  <a class="button" href={href('library')}>{t(campaign ? 'campaign_switch' : 'campaign_to_library')}</a>
</PageHeader>

{#if openCampaign.loaded}
  {#if campaign}
    <!-- d3 and the line load only here (ADR-015) -->
    {#key campaign.root}{#await import('../lib/components/CampaignLine.svelte') then line}<line.default />{/await}{/key}
  {/if}
  <section class="card">
    {#if campaign}
      <div class="row"><span class="muted label">{t('campaign_folder')}</span><span>{campaign.root}</span></div>
      <div class="row"><span class="muted label">{t('campaign_snapshots')}</span><span>{campaign.snapshots}</span></div>
    {:else}
      <p class="muted">{t('campaign_none')}</p>
    {/if}
  </section>
  {#if campaign}
    {#key campaign.root}<CampaignConfig onsaved={loadCampaign} />{/key}
  {/if}
{/if}

<style>
  .label {
    width: 160px;
  }
</style>
