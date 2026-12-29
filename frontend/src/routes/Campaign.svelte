<script lang="ts">
  // The open campaign: the game being played (M4-02), its recap (M3-10), its timeline (M3-12) with the lanes of a session (M3-13, `#/campaign/<session id>`,
  // `…/at/<second>` to open them at an instant), its folder and its settings. Opening, creating and switching campaigns
  // happen in the library (M3-05).
  import CampaignConfig from '../lib/components/CampaignConfig.svelte'
  import JournalStyles from '../lib/components/JournalStyles.svelte'
  import LiveCard from '../lib/components/LiveCard.svelte'
  import PageHeader from '../lib/components/PageHeader.svelte'
  import Recap from '../lib/components/Recap.svelte'
  import { loadCampaign, openCampaign } from '../lib/campaign.svelte'
  import { ai } from '../lib/config.svelte'
  import { t } from '../lib/i18n.svelte'
  import { href, router } from '../lib/router.svelte'

  const campaign = $derived(openCampaign.info)
  loadCampaign()
  const selected = $derived(router.param)
  const at = $derived(router.sub === 'at' && router.item ? Number(router.item) : null)
  function select(sessionId: string, second?: number): void {
    location.hash = second != null ? href('campaign', sessionId, 'at', String(Math.round(second))) : href('campaign', sessionId)
  }
</script>

<PageHeader eyebrow={t('nav_campaign')} title={campaign ? campaign.name : t('campaign_title_none')}>
  <a class="button" href={href('library')}>{t(campaign ? 'campaign_switch' : 'campaign_to_library')}</a>
</PageHeader>

{#if openCampaign.loaded}
  {#if campaign}
    {#key campaign.root}<LiveCard />{/key}
    {#key campaign.root}<Recap />{/key}
    <!-- d3 and the line load only here (ADR-015) -->
    {#key campaign.root}{#await import('../lib/components/CampaignLine.svelte') then line}<line.default {selected} onselect={select} />{/await}{/key}
    {#if selected}
      {#key `${campaign.root}|${selected}`}{#await import('../lib/components/SessionLanes.svelte') then lanes}<lanes.default sessionId={selected} {at} />{/await}{/key}
    {/if}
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
    {#if ai.on}{#key campaign.root}<JournalStyles />{/key}{/if}
    {#key campaign.root}<CampaignConfig onsaved={loadCampaign} />{/key}
  {/if}
{/if}

<style>
  .label {
    width: 160px;
  }
</style>
