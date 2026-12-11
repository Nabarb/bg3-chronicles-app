<script lang="ts">
  // First-run wizard (M1-14): language and disclaimer, game folder, language of the game texts,
  // lookup tables, campaign folder, transcription (optional download, M2-17). Every choice is saved as soon as it is made, so closing the
  // window halfway loses nothing; Settings reopens it.
  import { api, ApiError, call, type JobView, type Schemas } from '../lib/api/client'
  import { switched } from '../lib/campaign.svelte'
  import EngineCard from '../lib/components/EngineCard.svelte'
  import JobCard from '../lib/components/JobCard.svelte'
  import { completeSetup, loadStatus, setLanguage, setup, updateConfig } from '../lib/config.svelte'
  import { report } from '../lib/errors.svelte'
  import { i18n, t, type Locale } from '../lib/i18n.svelte'
  import { jobs, track } from '../lib/jobs.svelte'
  import { native, pickFolder } from '../lib/native.svelte'
  import { go } from '../lib/router.svelte'

  const steps = ['welcome', 'game', 'texts', 'lookup', 'campaign', 'transcription', 'done'] as const
  type Step = (typeof steps)[number]
  const locales: Locale[] = ['it', 'en']

  let step = $state<Step>('welcome')
  let busy = $state(false)
  let gamePath = $state('')
  let campaignPath = $state('')
  let campaign = $state<Schemas['CampaignInfo'] | null>(null)
  let known = $state<Schemas['LibraryEntry'][]>([]) // the library (M3-05)
  let lookupJob = $state<string>()
  let transcription = $state<Schemas['TranscriptionStatus'] | null>(null)

  const status = $derived(setup.status)
  const index = $derived(steps.indexOf(step))
  const lookupRunning = $derived(!!lookupJob && jobs.get(lookupJob)?.state === 'running')
  const canNext = $derived.by(() => {
    if (busy || !status) return false
    if (step === 'lookup') return !lookupRunning
    if (step === 'campaign') return campaign !== null
    return true
  })

  async function init(): Promise<void> {
    const s = setup.status ?? (await loadStatus())
    gamePath = s?.game?.root ?? s?.detected_game ?? ''
    campaignPath = s?.campaign ?? ''
    try {
      campaign = (await call(api.GET('/api/campaign'))) ?? null
      known = (await call(api.GET('/api/library'))).campaigns.filter((c) => !c.archived && !c.missing)
    } catch (err) {
      report(err)
    }
  }

  async function guarded(work: () => Promise<void>): Promise<boolean> {
    busy = true
    try {
      await work()
      return true
    } catch (err) {
      report(err)
      return false
    } finally {
      busy = false
    }
  }

  function move(delta: number): void {
    step = steps[Math.min(steps.length - 1, Math.max(0, index + delta))]
    if (step === 'transcription' || step === 'done') void loadTranscription()
  }

  async function loadTranscription(): Promise<void> {
    try {
      transcription = await call(api.GET('/api/transcription'))
    } catch (err) {
      report(err)
    }
  }

  async function saveGamePath(): Promise<void> {
    const wanted = gamePath.trim()
    const detected = status?.detected_game ?? ''
    // the detected folder needs no manual setting: Steam or GOG keep finding it after updates
    const ok = await guarded(async () => {
      await updateConfig({ game_path: wanted && wanted !== detected ? wanted : null })
    })
    if (ok) move(1)
  }

  async function browseGame(): Promise<void> {
    const chosen = await pickFolder(gamePath || null)
    if (chosen) gamePath = chosen
  }

  async function chooseTexts(language: string): Promise<void> {
    await guarded(async () => {
      await updateConfig({ game_language: language })
    })
  }

  async function buildLookup(): Promise<void> {
    let view: JobView
    try {
      view = await call(api.POST('/api/setup/lookup', { body: { language: status?.game_language } }))
    } catch (err) {
      report(err)
      return
    }
    lookupJob = view.id
    const end = await track(view).catch(() => null)
    if (end?.state === 'failed') report(new ApiError('job_failed', { error: end.error }))
    await loadStatus()
  }

  async function browseCampaign(): Promise<void> {
    const chosen = await pickFolder(campaignPath || null)
    if (chosen) campaignPath = chosen
  }

  async function openCampaign(root: string): Promise<void> {
    campaignPath = root
    await guarded(async () => {
      campaign = await call(api.POST('/api/campaign/open', { body: { root: root.trim() } }))
      await switched()
      await loadStatus()
    })
  }

  async function finish(): Promise<void> {
    if (await guarded(completeSetup)) go('saves')
  }

  function next(): void {
    if (step === 'game') void saveGamePath()
    else if (step === 'done') void finish()
    else move(1)
  }

  init()
</script>

<div class="wizard">
  <header>
    <div class="eyebrow">{t('setup_eyebrow')}</div>
    <h1>{t(`setup_${step}_title`)}</h1>
    <ol aria-label={t('setup_steps')}>
      {#each steps as s, i (s)}
        <li class:done={i < index} aria-current={s === step ? 'step' : undefined}>
          <span class="dot">{i + 1}</span><span class="name">{t(`setup_${s}_short`)}</span>
        </li>
      {/each}
    </ol>
  </header>

  <section class="card body">
    {#if !status}
      <p class="muted">{t('common_loading')}</p>
    {:else if step === 'welcome'}
      <p>{t('setup_welcome_intro')}</p>
      <div class="field">
        <label for="ui-lang">{t('settings_language')}</label>
        <select id="ui-lang" value={i18n.locale} onchange={(e) => setLanguage(e.currentTarget.value as Locale)}>
          {#each locales as l (l)}<option value={l}>{t(`language_${l}`)}</option>{/each}
        </select>
      </div>
      <aside class="notice">
        <strong>{t('setup_disclaimer_title')}</strong>
        <p>{t('setup_disclaimer_affiliation')}</p>
        <p>{t('setup_disclaimer_readonly')}</p>
        <p>{t('setup_disclaimer_local')}</p>
      </aside>
    {:else if step === 'game'}
      <p>{status.detected_game ? t('setup_game_detected') : t('setup_game_not_detected')}</p>
      <div class="field">
        <label for="game-path">{t('settings_game_folder')}</label>
        <div class="inline">
          <input id="game-path" bind:value={gamePath} placeholder={t('setup_game_placeholder')} spellcheck="false" />
          {#if native.available}<button onclick={browseGame}>{t('common_browse')}</button>{/if}
        </div>
      </div>
      {#if status.game}
        <p class="muted">
          <span class="pill good">{t(`game_source_${status.game.source}`)}</span>
          {t('setup_game_version', { version: status.game.version ?? '—' })}
        </p>
      {/if}
    {:else if step === 'texts'}
      {#if status.game}
        <p>{t('setup_texts_intro')}</p>
        <div class="choices" role="radiogroup" aria-label={t('setup_texts_short')}>
          {#each status.game.languages as language (language)}
            <button
              role="radio"
              aria-checked={status.game_language === language}
              class:chosen={status.game_language === language}
              disabled={busy}
              onclick={() => chooseTexts(language)}>{language}</button
            >
          {/each}
        </div>
      {:else}
        <p class="muted">{t('setup_needs_game')}</p>
      {/if}
    {:else if step === 'lookup'}
      {#if status.lookup}
        <p>{t('setup_lookup_intro')}</p>
        <div class="row">
          <span class="muted">{t('setup_lookup_for', { language: status.lookup.language, version: status.game?.version ?? '—' })}</span>
          <span class="pill {status.lookup.status === 'ready' ? 'good' : ''}">{t(`lookup_status_${status.lookup.status}`)}</span>
          {#if status.lookup.status !== 'ready'}
            <button class="primary" onclick={buildLookup} disabled={lookupRunning}>{t('settings_build_lookup')}</button>
          {/if}
        </div>
        {#if jobs.get(lookupJob)}<JobCard job={jobs.get(lookupJob)!} />{/if}
        {#if status.lookup.status !== 'ready' && !lookupRunning}<p class="muted">{t('setup_lookup_later')}</p>{/if}
      {:else}
        <p class="muted">{t('setup_needs_game')}</p>
      {/if}
    {:else if step === 'campaign'}
      <p>{t('setup_campaign_intro')}</p>
      <form
        class="field"
        onsubmit={(e) => {
          e.preventDefault()
          void openCampaign(campaignPath)
        }}
      >
        <label for="campaign-path">{t('campaign_folder_prompt')}</label>
        <div class="inline">
          <input id="campaign-path" bind:value={campaignPath} placeholder={t('campaign_folder_placeholder')} spellcheck="false" />
          {#if native.available}<button type="button" onclick={browseCampaign}>{t('common_browse')}</button>{/if}
          <button class="primary" disabled={busy || !campaignPath.trim()}>{t('campaign_open')}</button>
        </div>
      </form>
      {#if known.some((c) => c.id !== campaign?.id)}
        <div class="recent">
          <span class="muted">{t('setup_campaign_library')}</span>
          {#each known.filter((c) => c.id !== campaign?.id) as c (c.id)}
            <button class="link" title={c.path} onclick={() => openCampaign(c.path)} disabled={busy}>{c.name}</button>
          {/each}
        </div>
      {/if}
      {#if campaign}
        <p class="opened"><span class="pill good">{t('setup_campaign_open')}</span> {campaign.root} · {t('setup_campaign_snapshots', { count: campaign.snapshots })}</p>
      {/if}
    {:else if step === 'transcription'}
      <p>{t('setup_transcription_intro')}</p>
      {#if transcription}
        <EngineCard status={transcription} onchange={(s) => (s ? (transcription = s) : loadTranscription())} />
        {#if !transcription.engine.ready}<p class="muted">{t('setup_transcription_later')}</p>{/if}
      {:else}
        <p class="muted">{t('common_loading')}</p>
      {/if}
    {:else}
      <p>{t('setup_done_intro')}</p>
      <dl>
        <dt>{t('settings_language')}</dt><dd>{t(`language_${i18n.locale}`)}</dd>
        <dt>{t('settings_game_folder')}</dt><dd>{status.game?.root ?? t('settings_not_found')}</dd>
        <dt>{t('setup_texts_short')}</dt><dd>{status.game_language}</dd>
        <dt>{t('settings_lookup')}</dt><dd>{status.lookup ? t(`lookup_status_${status.lookup.status}`) : '—'}</dd>
        <dt>{t('campaign_folder')}</dt><dd>{campaign?.root ?? '—'}</dd>
        <dt>{t('settings_transcription')}</dt><dd>{transcription ? t(transcription.engine.ready ? 'engine_on' : 'engine_off') : '—'}</dd>
      </dl>
    {/if}
  </section>

  <footer>
    {#if index > 0}<button onclick={() => move(-1)} disabled={busy || lookupRunning}>{t('common_back')}</button>{/if}
    <div class="spacer"></div>
    <button class="primary" onclick={next} disabled={!canNext}>
      {step === 'done' ? t('setup_finish') : t('common_next')}
    </button>
  </footer>
</div>

<style>
  .wizard {
    width: min(760px, 100%);
    margin: 0 auto;
    display: flex;
    flex-direction: column;
    gap: 24px;
  }
  h1 {
    font-family: var(--font-title);
    font-size: 30px;
    margin: 6px 0 20px;
    color: var(--gold-strong);
  }
  ol {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    gap: 6px;
  }
  li {
    flex: 1;
    display: flex;
    align-items: center;
    gap: 8px;
    padding-top: 8px;
    border-top: 2px solid var(--line-soft);
    color: var(--muted);
    font-size: 12px;
  }
  li.done {
    border-color: var(--gold);
  }
  li[aria-current='step'] {
    border-color: var(--gold);
    color: var(--gold-strong);
    font-weight: 600;
  }
  .dot {
    width: 22px;
    height: 22px;
    flex: 0 0 22px;
    display: grid;
    place-items: center;
    border-radius: 50%;
    border: 1px solid var(--line);
    font-size: 11px;
  }
  li.done .dot,
  li[aria-current='step'] .dot {
    background: var(--gold);
    border-color: var(--gold);
    color: var(--on-gold);
  }
  .body {
    display: flex;
    flex-direction: column;
    gap: 16px;
    min-height: 280px;
  }
  .body p {
    margin: 0;
  }
  .field {
    display: flex;
    flex-direction: column;
    gap: 6px;
  }
  .field label {
    font-size: 12px;
    color: var(--muted);
  }
  .field select {
    width: 220px;
  }
  .inline {
    display: flex;
    gap: 8px;
  }
  .inline input {
    flex: 1;
    min-width: 0;
  }
  .notice {
    border-left: 2px solid var(--gold);
    background: var(--hover);
    padding: 12px 16px;
    border-radius: 0 4px 4px 0;
    display: flex;
    flex-direction: column;
    gap: 6px;
    font-size: 13px;
  }
  .choices {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
  }
  .choices .chosen {
    background: var(--selected);
    border-color: var(--gold);
    color: var(--gold-strong);
    font-weight: 600;
  }
  .recent {
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    gap: 2px;
    font-size: 13px;
  }
  button.link {
    min-height: 32px;
    padding: 0 6px;
    border: none;
    color: var(--gold);
    text-align: left;
  }
  dl {
    display: grid;
    grid-template-columns: 180px 1fr;
    gap: 8px 16px;
    margin: 0;
  }
  dt {
    color: var(--muted);
  }
  dd {
    margin: 0;
    overflow-wrap: anywhere;
  }
  footer {
    display: flex;
    gap: 12px;
  }
  .spacer {
    flex: 1;
  }
</style>
