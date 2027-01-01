<script lang="ts">
  import { api, ApiError, call, type JobView, type Schemas } from '../lib/api/client'
  import JobCard from '../lib/components/JobCard.svelte'
  import PageHeader from '../lib/components/PageHeader.svelte'
  import JournalStyles from '../lib/components/JournalStyles.svelte'
  import LlmSettings from '../lib/components/LlmSettings.svelte'
  import TranscriptionSettings from '../lib/components/TranscriptionSettings.svelte'
  import { ai, setLanguage, setTheme, setup, updateConfig } from '../lib/config.svelte'
  import { report } from '../lib/errors.svelte'
  import { i18n, t, type Locale } from '../lib/i18n.svelte'
  import { jobs, track } from '../lib/jobs.svelte'
  import { href } from '../lib/router.svelte'
  import { theme, type ThemeMode } from '../lib/theme.svelte'

  let status = $state<Schemas['SetupStatus'] | null>(null)
  let version = $state<string | null>(null)
  let lookupJob = $state<string>()
  let demoJob = $state<string>()
  const modes: ThemeMode[] = ['system', 'light', 'dark']
  const locales: Locale[] = ['it', 'en']

  async function load(): Promise<void> {
    try {
      status = await call(api.GET('/api/setup/status'))
    } catch (err) {
      report(err)
    }
  }

  async function start(request: Promise<JobView>, set: (id: string) => void): Promise<void> {
    let view: JobView
    try {
      view = await request
    } catch (err) {
      report(err)
      return
    }
    set(view.id)
    const end = await track(view).catch(() => null)
    if (end?.state === 'failed') report(new ApiError('job_failed', { error: end.error }))
    await load()
  }

  async function setWatch(on: boolean): Promise<void> {
    try {
      await updateConfig({ logger_watch: on })
    } catch (err) {
      report(err)
    }
  }

  function buildLookup(): void {
    void start(call(api.POST('/api/setup/lookup', { body: {} })), (id) => (lookupJob = id))
  }

  function runDemo(): void {
    void start(call(api.POST('/api/jobs/demo', { body: { steps: 40, delay_ms: 75 } })), (id) => (demoJob = id))
  }

  load()
  call(api.GET('/api/health'))
    .then((h) => (version = h.version))
    .catch(report)
</script>

<PageHeader eyebrow={t('nav_settings')} title={t('settings_title')} />

<section class="card">
  <h2>{t('settings_appearance')}</h2>
  <div class="row">
    <label class="label" for="theme">{t('settings_theme')}</label>
    <select id="theme" value={theme.mode} onchange={(e) => setTheme(e.currentTarget.value as ThemeMode)}>
      {#each modes as m (m)}<option value={m}>{t(`theme_${m}`)}</option>{/each}
    </select>
  </div>
  <div class="row">
    <label class="label" for="lang">{t('settings_language')}</label>
    <select id="lang" value={i18n.locale} onchange={(e) => setLanguage(e.currentTarget.value as Locale)}>
      {#each locales as l (l)}<option value={l}>{t(`language_${l}`)}</option>{/each}
    </select>
  </div>
</section>

<section class="card">
  <h2>{t('settings_game')}</h2>
  {#if status}
    <div class="row">
      <span class="label muted">{t('settings_game_folder')}</span>
      <span>{status.game ? status.game.root : t('settings_not_found')}</span>
    </div>
    {#if status.game}
      <div class="row">
        <span class="label muted">{t('settings_game_version')}</span><span>{status.game.version ?? '—'}</span>
      </div>
    {/if}
    <div class="row">
      <span class="label muted">{t('settings_saves_folder')}</span>
      <span>{status.savegames_dir ?? t('settings_not_found')}</span>
    </div>
    {#if status.lookup}
      <div class="row">
        <span class="label muted">{t('settings_lookup')}</span>
        <span class="pill {status.lookup.status === 'ready' ? 'good' : ''}">{t(`lookup_status_${status.lookup.status}`)}</span>
        <button onclick={buildLookup} disabled={!!lookupJob && jobs.get(lookupJob)?.state === 'running'}>
          {t('settings_build_lookup')}
        </button>
      </div>
    {/if}
    {#if jobs.get(lookupJob)}<JobCard job={jobs.get(lookupJob)!} />{/if}
    <label class="watch"><input type="checkbox" checked={setup.status?.logger_watch ?? true} onchange={(e) => setWatch(e.currentTarget.checked)} /> {t('settings_logger_watch')}</label>
    <div class="row">
      <span class="label muted">{t('settings_wizard_hint')}</span>
      <a class="button" href={href('setup')}>{t('settings_reopen_wizard')}</a>
    </div>
    <div class="row">
      <span class="label muted">{t('logger_setup_settings')}</span>
      <a class="button" href={href('logger')}>{t('logger_setup_open')}</a>
    </div>
  {:else}
    <p class="muted">{t('common_loading')}</p>
  {/if}
</section>

<TranscriptionSettings />

<LlmSettings />
{#if ai.on}<JournalStyles />{/if}

<section class="card">
  <h2>{t('settings_diagnostics')}</h2>
  <p class="muted">{t('settings_demo_hint')}</p>
  <button class="primary" onclick={runDemo}>{t('settings_demo')}</button>
  {#if jobs.get(demoJob)}<div class="job"><JobCard job={jobs.get(demoJob)!} /></div>{/if}
</section>

<section class="card about">
  <h2>{t('settings_about')}</h2>
  <p>{t('settings_about_version', { version: version ?? '…' })}</p>
  <p>{t('setup_disclaimer_affiliation')}</p>
  <p>{t('setup_disclaimer_readonly')} {t('setup_disclaimer_local')}</p>
  <p class="muted">{t('settings_about_trademarks')}</p>
  <p class="muted">{t('settings_about_guide')}</p>
</section>

<style>
  h2 {
    font-size: 18px;
    margin-bottom: 8px;
  }
  .label {
    width: 200px;
  }
  .watch {
    display: flex;
    align-items: center;
    gap: 10px;
    min-height: var(--touch);
  }
  .job {
    margin-top: 16px;
  }
  p {
    margin: 0 0 12px;
  }
  a.button {
    display: inline-flex;
    align-items: center;
    min-height: var(--touch);
    padding: 0 18px;
    border-radius: 4px;
    border: 1px solid var(--line);
    color: inherit;
    text-decoration: none;
  }
  a.button:hover {
    background: var(--hover);
  }
</style>
