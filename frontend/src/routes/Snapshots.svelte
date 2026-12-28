<script lang="ts">
  // The campaign's snapshots, newest first, each with regenerate and delete (M1-26, M1-27);
  // "Regenerate all" re-extracts every snapshot with the current parser and tables.
  import { api, ApiError, call, type Schemas } from '../lib/api/client'
  import { cid } from '../lib/campaign.svelte'
  import JobCard from '../lib/components/JobCard.svelte'
  import PageHeader from '../lib/components/PageHeader.svelte'
  import SnapshotActions from '../lib/components/snapshot/SnapshotActions.svelte'
  import { report } from '../lib/errors.svelte'
  import { i18n, t } from '../lib/i18n.svelte'
  import { captures } from '../lib/jobs.svelte'
  import { href } from '../lib/router.svelte'
  import { regenerateAll, snapshotJobs } from '../lib/snapshot-actions.svelte'

  let list = $state<Schemas['SnapshotEntry'][] | null>(null)
  let noCampaign = $state(false)

  async function load(): Promise<void> {
    try {
      list = await call(api.GET('/api/campaigns/{campaign}/snapshots', { params: { path: { campaign: cid() } } }))
    } catch (err) {
      if (err instanceof ApiError && err.code === 'no_campaign') noCampaign = true
      else report(err)
      list = []
    }
  }

  function when(iso: string | null): string {
    return iso ? new Date(iso).toLocaleString(i18n.locale, { dateStyle: 'medium', timeStyle: 'short' }) : ''
  }

  let outcome = $state<{ regenerated: number; failed: { snapshot_id: string; code: string }[] } | null>(null)
  let trashedNote = $state<boolean | null>(null)

  async function all(): Promise<void> {
    outcome = null
    outcome = await regenerateAll()
  }

  // first load, then again after every delete, regeneration or capture
  $effect(() => {
    void snapshotJobs.changed
    void captures.done
    void load()
  })
</script>

<PageHeader eyebrow={t('nav_snapshots')} title={t('snapshots_title')}>
  {#if list?.length}
    <button disabled={snapshotJobs.running()} onclick={all} title={t('snapshots_regenerate_all_hint')}>
      {t('snapshots_regenerate_all')}
    </button>
  {/if}
</PageHeader>

{#if snapshotJobs.running() && snapshotJobs.job()}
  <section class="card"><JobCard job={snapshotJobs.job()!} /></section>
{:else if outcome}
  <p class="muted" role="status">
    {t('snapshots_regenerated', { count: outcome.regenerated })}
    {#each outcome.failed as f (f.snapshot_id)}
      <br /><span class="bad">{f.snapshot_id}: {t(`error_${f.code}`, { id: f.snapshot_id })}</span>
    {/each}
  </p>
{/if}
{#if trashedNote !== null}
  <p class="muted" role="status">{trashedNote ? t('snapshot_deleted_trash') : t('snapshot_deleted_gone')}</p>
{/if}

<section class="card">
  {#if noCampaign}
    <p class="muted">{t('snapshots_no_campaign')} <a href={href('campaign')}>{t('nav_campaign')}</a></p>
  {:else if list === null}
    <p class="muted">{t('common_loading')}</p>
  {:else if list.length === 0}
    <p class="muted">{t('snapshots_empty')}</p>
  {:else}
    {#each [...list].reverse() as s (s.snapshot_id)}
      <div class="row">
        <a class="link" href={href('snapshots', s.snapshot_id)}>
          <span class="label">
            <strong>{s.session_label ?? s.save_name}</strong>
            <span class="muted small">{s.save_name} · {when(s.save_time)}</span>
          </span>
          {#if s.honour}<span class="pill honour">{t('saves_honour')}</span>{/if}
          {#if s.origin === 'capture' || s.origin === 'capture_log'}<span class="pill" title={t('snapshots_captured_hint')}>{t('snapshots_captured')}</span>{/if}
          {#if s.party_level}<span class="muted">{t('saves_level', { level: s.party_level })}</span>{/if}
          <span class="go" aria-hidden="true">›</span>
        </a>
        <SnapshotActions
          id={s.snapshot_id}
          label={s.session_label ?? s.save_name ?? s.snapshot_id}
          honour={!!s.honour}
          ondeleted={(trashed) => (trashedNote = trashed)}
        />
      </div>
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
    flex: 1;
    min-width: 0;
    display: flex;
    align-items: center;
    gap: 12px;
    min-height: var(--touch);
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
  .bad {
    color: var(--bad);
  }
  .go {
    color: var(--gold);
    font-size: 20px;
  }
</style>
