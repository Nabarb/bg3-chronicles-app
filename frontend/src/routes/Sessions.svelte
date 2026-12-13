<script lang="ts">
  // Play sessions of the campaign (M2-01), newest first, with the stages each one has done.
  // "New session" creates one from the latest saves, as before, and opens it. Below,
  // the evenings worked out from the saves and the Chronicle logs that no session holds (M3-04):
  // each one becomes a session with a click.
  import { api, ApiError, call, type Schemas } from '../lib/api/client'
  import PageHeader from '../lib/components/PageHeader.svelte'
  import { report } from '../lib/errors.svelte'
  import { i18n, t } from '../lib/i18n.svelte'
  import { go, href } from '../lib/router.svelte'
  import { playedOn, sessionTitle, stages, type SessionEntry } from '../lib/session'

  let list = $state<SessionEntry[] | null>(null)
  let evenings = $state<Schemas['SessionEvening'][]>([])
  let noCampaign = $state(false)
  let busy = $state(false)

  async function load(): Promise<void> {
    try {
      list = await call(api.GET('/api/sessions'))
      evenings = await call(api.GET('/api/sessions/proposals'))
    } catch (err) {
      if (err instanceof ApiError && err.code === 'no_campaign') noCampaign = true
      else report(err)
      list = []
    }
  }

  async function create(): Promise<void> {
    busy = true
    try {
      const s = await call(api.POST('/api/sessions', { body: {} }))
      go('sessions', s.session_id)
    } catch (err) {
      report(err)
    } finally {
      busy = false
    }
  }

  async function accept(key: string): Promise<void> {
    busy = true
    try {
      const s = await call(api.POST('/api/sessions/proposals/{key}', { params: { path: { key } }, body: {} }))
      go('sessions', s.session_id)
    } catch (err) {
      report(err)
    } finally {
      busy = false
    }
  }

  function time(iso: string): string {
    return new Date(iso).toLocaleTimeString(i18n.locale, { timeStyle: 'short' })
  }

  void load()
</script>

<PageHeader eyebrow={t('nav_sessions')} title={t('sessions_title')}>
  {#if !noCampaign}
    <button class="primary" disabled={busy || list === null} onclick={create}>{t('sessions_new')}</button>
  {/if}
</PageHeader>

<section class="card">
  {#if noCampaign}
    <p class="muted">{t('snapshots_no_campaign')} <a href={href('campaign')}>{t('nav_campaign')}</a></p>
  {:else if list === null}
    <p class="muted">{t('common_loading')}</p>
  {:else if list.length === 0}
    <p class="muted">{t('sessions_empty')}</p>
  {:else}
    {#each [...list].reverse() as s (s.session_id)}
      <a class="row link" href={href('sessions', s.session_id)}>
        <span class="label">
          <strong>{sessionTitle(s)}</strong>
          <span class="muted small">{playedOn(s.played_on)}</span>
        </span>
        <span class="stages" aria-label={t('session_stages')}>
          {#each stages as stage (stage)}
            <span class="pill" class:good={s.stages[stage]} title={t(s.stages[stage] ? 'session_stage_done' : 'session_stage_todo')}>
              {t(`session_stage_${stage}`)}
            </span>
          {/each}
        </span>
        {#if s.missing.length}<span class="pill bad">{t('session_snapshot_missing_short')}</span>{/if}
        <span class="go" aria-hidden="true">›</span>
      </a>
    {/each}
  {/if}
</section>

{#if evenings.length}
  <section class="card">
    <h2>{t('sessions_evenings')}</h2>
    <p class="muted">{t('sessions_evenings_intro')}</p>
    {#each [...evenings].reverse() as e (e.key)}
      <div class="row">
        <span class="label">
          <strong>{t('sessions_evening', { day: playedOn(e.played_on), from: time(e.start), to: time(e.end) })}</strong>
          <span class="muted small">{t('sessions_evening_counts', { snapshots: e.snapshots.length, logs: e.logs.length })}</span>
        </span>
        <button disabled={busy} onclick={() => accept(e.key)}>{t('sessions_evening_create', { number: e.number })}</button>
      </div>
    {/each}
  </section>
{/if}

<style>
  .link {
    color: inherit;
    text-decoration: none;
    min-height: var(--touch);
    padding-left: 8px;
    padding-right: 8px;
    border-radius: 4px;
  }
  .link:hover {
    background: var(--hover);
  }
  .label {
    flex: 1;
    display: flex;
    flex-direction: column;
  }
  .small {
    font-size: 12px;
  }
  .stages {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
  }
  .go {
    color: var(--gold);
    font-size: 20px;
  }
</style>
