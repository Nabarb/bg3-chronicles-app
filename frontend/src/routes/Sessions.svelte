<script lang="ts">
  // Play sessions of the campaign (M2-01), newest first, with the stages each one has done.
  // "New session" creates one from the proposal (latest snapshot and the one before) and opens it.
  import { api, ApiError, call } from '../lib/api/client'
  import PageHeader from '../lib/components/PageHeader.svelte'
  import { report } from '../lib/errors.svelte'
  import { t } from '../lib/i18n.svelte'
  import { go, href } from '../lib/router.svelte'
  import { playedOn, sessionTitle, stages, type SessionEntry } from '../lib/session'

  let list = $state<SessionEntry[] | null>(null)
  let noCampaign = $state(false)
  let busy = $state(false)

  async function load(): Promise<void> {
    try {
      list = await call(api.GET('/api/sessions'))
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
