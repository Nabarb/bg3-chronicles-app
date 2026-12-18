<script lang="ts">
  // Save browser (M1-16): the game's saves as a grid, Honour Mode filter, which ones the open
  // campaign already holds, one-click import with a session label. Grid or compact list (M1-24),
  // the choice kept in localStorage. Zips dropped on the window
  // are handled by App (see imports.svelte.ts) and show up in the list of imports here.
  // A save already imported can be imported again: that regenerates its snapshot (M1-27).
  import { api, call, type Schemas } from '../lib/api/client'
  import ConfirmDialog from '../lib/components/ConfirmDialog.svelte'
  import JobCard from '../lib/components/JobCard.svelte'
  import PageHeader from '../lib/components/PageHeader.svelte'
  import Thumbnail from '../lib/components/Thumbnail.svelte'
  import { report } from '../lib/errors.svelte'
  import { i18n, t } from '../lib/i18n.svelte'
  import { importSave, imports } from '../lib/imports.svelte'
  import { captures, jobs, TERMINAL } from '../lib/jobs.svelte'
  import { href } from '../lib/router.svelte'

  type Filter = 'all' | 'honour' | 'normal'
  const filters: Filter[] = ['all', 'honour', 'normal']

  let saves = $state<Schemas['SaveItem'][] | null>(null)
  let campaign = $state<Schemas['CampaignInfo'] | null>(null)
  let filter = $state<Filter>('all')

  type Layout = 'grid' | 'list'
  const layouts: Layout[] = ['grid', 'list']
  const LAYOUT_KEY = 'bg3c.saves.layout'
  let layout = $state<Layout>(localStorage.getItem(LAYOUT_KEY) === 'list' ? 'list' : 'grid')
  function setLayout(value: Layout): void {
    layout = value
    localStorage.setItem(LAYOUT_KEY, value)
  }

  const shown = $derived(
    (saves ?? []).filter((s) => filter === 'all' || (filter === 'honour' ? s.honour === true : s.honour !== true)),
  )
  const recentImports = $derived(imports.items.filter((i) => i.zip).slice(0, 3))

  async function load(): Promise<void> {
    try {
      campaign = (await call(api.GET('/api/campaign'))) ?? null
      // with a campaign open, its own list says which saves it already holds (M3-06)
      saves = campaign?.id
        ? await call(api.GET('/api/campaigns/{campaign}/saves', { params: { path: { campaign: campaign.id } } }))
        : await call(api.GET('/api/saves'))
    } catch (err) {
      saves = saves ?? []
      report(err)
    }
  }

  function when(iso: string | null | undefined): string {
    return iso ? new Date(iso).toLocaleString(i18n.locale, { dateStyle: 'medium', timeStyle: 'short' }) : ''
  }

  function running(folder: string): boolean {
    const job = jobs.get(imports.jobFor(folder))
    return !!job && !TERMINAL.has(job.state)
  }

  let reimporting = $state<Schemas['SaveItem'] | null>(null)
  let asking = $state(false)
  function askReimport(save: Schemas['SaveItem']): void {
    reimporting = save
    asking = true
  }

  // first load, then again after every import (from here or from a dropped zip)
  $effect(() => {
    void imports.finished
    void captures.done
    void load()
  })
</script>

<PageHeader eyebrow={t('nav_saves')} title={t('saves_title')}>
  <button onclick={load}>{t('common_refresh')}</button>
</PageHeader>

<section class="card tools">
  <div class="field">
    <label for="session-label">{t('saves_session_label')}</label>
    <input id="session-label" bind:value={imports.label} placeholder={t('saves_session_placeholder')} />
  </div>
  <div class="field">
    <span class="caption" id="filter-label">{t('saves_filter')}</span>
    <div class="segmented" role="radiogroup" aria-labelledby="filter-label">
      {#each filters as f (f)}
        <button role="radio" aria-checked={filter === f} class:on={filter === f} onclick={() => (filter = f)}>
          {t(`saves_filter_${f}`)}
        </button>
      {/each}
    </div>
  </div>
  <div class="field">
    <span class="caption" id="layout-label">{t('saves_layout')}</span>
    <div class="segmented" role="radiogroup" aria-labelledby="layout-label">
      {#each layouts as l (l)}
        <button role="radio" aria-checked={layout === l} class:on={layout === l} title={t(`saves_layout_${l}`)} onclick={() => setLayout(l)}>
          <span aria-hidden="true">{l === 'grid' ? '▦' : '☰'}</span> {t(`saves_layout_${l}`)}
        </button>
      {/each}
    </div>
  </div>
  <p class="muted hint">
    {#if campaign}{t('saves_drop_hint')}{:else}{t('saves_no_campaign')} <a href={href('campaign')}>{t('saves_open_campaign')}</a>{/if}
  </p>
</section>

{#each imports.otherRuns as w (w.job)}
  <section class="card other-run" role="status">
    <p>
      {t('saves_other_run_imported', { source: w.source, leader: w.leader ?? '—', date: when(w.save_time) || '—' })}
    </p>
    <button onclick={() => imports.dismiss(w.job)}>{t('common_dismiss')}</button>
  </section>
{/each}

{#if recentImports.length}
  <section class="card imports">
    <h2>{t('saves_zip_imports')}</h2>
    {#each recentImports as item (item.job)}
      {#if jobs.get(item.job)}
        <div class="zip">
          <span class="muted">{item.source}</span>
          <JobCard job={jobs.get(item.job)!} />
        </div>
      {/if}
    {/each}
  </section>
{/if}

{#if saves === null}
  <p class="muted">{t('common_loading')}</p>
{:else if saves.length === 0}
  <p class="muted">{t('saves_empty')}</p>
{:else}
  <p class="muted">{t('saves_count', { count: shown.length })}</p>
  <div class={layout}>
    {#each shown as s (s.folder)}
      {@const job = jobs.get(imports.jobFor(s.folder))}
      <article class="save" class:imported={!!s.snapshot_id}>
        <div class="thumb">
          <Thumbnail save={s.folder} alt={s.name} wide={layout === 'grid'} />
          <div class="badges">
            {#if s.honour}<span class="pill honour">{t('saves_honour')}</span>{/if}
            {#if s.snapshot_id}<span class="pill good">{t('saves_imported')}</span>{/if}
            {#if s.other_run && s.campaign_name}<span class="pill other" title={t('saves_in_campaign_hint')}>{t('saves_in_campaign', { name: s.campaign_name })}</span>
            {:else if s.other_run}<span class="pill other" title={t('saves_other_run_hint')}>{t('saves_other_run')}</span>{/if}
          </div>
        </div>
        <div class="info">
          <div class="name" title={s.name}>{s.name}</div>
          <div class="muted small">{when(s.saved_at ?? s.modified)}</div>
          <div class="muted small">
            {#if s.party_level}{t('saves_level', { level: s.party_level })}{/if}
            {#if s.level}<span class="place">{s.level}</span>{/if}
          </div>
          {#if s.error}<span class="pill bad">{t(`save_error_${s.error}`)}</span>{/if}
        </div>
        {#if job && !TERMINAL.has(job.state)}
          <JobCard {job} />
        {:else}
          {#if s.snapshot_id}
            <button disabled={!campaign || running(s.folder)} onclick={() => askReimport(s)}>
              {t('saves_reimport')}
            </button>
          {:else if s.other_run && s.campaign}
            <button class="primary" disabled={!!s.error || running(s.folder)} onclick={() => importSave(s.folder, false, s.campaign ?? undefined)}>
              {t('saves_import_into', { name: s.campaign_name ?? '' })}
            </button>
            <button disabled={!campaign || !!s.error || running(s.folder)} onclick={() => importSave(s.folder)}>
              {t('saves_import_here')}
            </button>
          {:else}
            <button class="primary" disabled={!campaign || !!s.error || running(s.folder)} onclick={() => importSave(s.folder)}>
              {t('saves_import')}
            </button>
          {/if}
        {/if}
      </article>
    {/each}
  </div>
{/if}

<ConfirmDialog
  bind:open={asking}
  title={t('saves_reimport_title', { name: reimporting?.name ?? '' })}
  confirmLabel={t('snapshot_regenerate')}
  onconfirm={() => reimporting && importSave(reimporting.folder, true)}
>
  <p>{t('saves_reimport_body', { snapshot: reimporting?.snapshot_id ?? '' })}</p>
  <p class="muted">{t('saves_reimport_new')}</p>
</ConfirmDialog>

<style>
  .tools {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-end;
    gap: 16px 24px;
  }
  .field {
    display: flex;
    flex-direction: column;
    gap: 6px;
  }
  .field label,
  .caption {
    font-size: 12px;
    color: var(--muted);
  }
  .field input {
    width: 260px;
  }
  .hint {
    flex-basis: 100%;
    margin: 0;
    font-size: 13px;
  }
  .hint a {
    color: var(--gold);
  }
  .imports h2 {
    font-size: 16px;
    margin: 0 0 8px;
  }
  .zip {
    display: flex;
    flex-direction: column;
    gap: 4px;
    padding: 8px 0;
    border-top: 1px solid var(--line-soft);
  }
  .grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(230px, 1fr));
    gap: 16px;
  }
  .save {
    display: flex;
    flex-direction: column;
    gap: 10px;
    padding: 10px 10px 12px;
    background: var(--card);
    border: 1px solid var(--line);
    border-radius: var(--radius);
  }
  /* compact list: small thumbnail, details, button on one row */
  .list {
    display: flex;
    flex-direction: column;
    gap: 6px;
  }
  .list .save {
    flex-direction: row;
    align-items: center;
    gap: 14px;
    padding: 5px 10px 5px 5px;
  }
  .list .thumb {
    flex: 0 0 200px;
    display: flex;
    align-items: center;
    gap: 8px;
  }
  .list .thumb :global(img),
  .list .thumb :global(.blank) {
    width: 64px;
    height: 36px;
  }
  .list .badges {
    position: static;
    flex-direction: column;
    align-items: flex-start;
  }
  .list .info {
    flex-direction: row;
    align-items: baseline;
    gap: 16px;
  }
  .list .name {
    flex: 0 1 220px;
  }
  .list .small {
    white-space: nowrap;
  }
  .list .save > :last-child {
    flex: 0 0 auto;
  }
  .save.imported {
    border-color: var(--line-soft);
  }
  .thumb {
    position: relative;
  }
  .badges {
    position: absolute;
    top: 6px;
    left: 6px;
    display: flex;
    gap: 4px;
  }
  .badges .pill {
    background: color-mix(in srgb, var(--card) 88%, transparent);
  }
  .pill.honour {
    color: var(--bad);
  }
  .pill.other {
    color: var(--gold-strong);
  }
  .other-run {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    border-left: 3px solid var(--gold);
  }
  .other-run p {
    margin: 0;
  }
  .info {
    flex: 1;
    display: flex;
    flex-direction: column;
    gap: 2px;
    min-width: 0;
  }
  .name {
    font-weight: 600;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .small {
    font-size: 12px;
  }
  .place::before {
    content: ' · ';
  }
</style>
