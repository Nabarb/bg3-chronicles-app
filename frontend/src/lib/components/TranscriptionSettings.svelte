<script lang="ts">
  // Transcription settings (M2-03, ADR-012): turn transcription on or off (M2-17, ADR-013),
  // Whisper model, device and audio language, which models are on this PC, and a download ahead
  // of the first transcription.
  import { api, call, type JobView, type Schemas } from '../api/client'
  import { report } from '../errors.svelte'
  import { t } from '../i18n.svelte'
  import { jobs, track } from '../jobs.svelte'
  import EngineCard from './EngineCard.svelte'
  import JobCard from './JobCard.svelte'
  import { ApiError } from '../api/client'

  type Status = Schemas['TranscriptionStatus']
  type Device = Schemas['TranscriptionSettings']['device']

  // the languages Whisper knows best, plus "detect"; any other code works from the CLI
  const LANGUAGES = ['it', 'en', 'de', 'fr', 'es', 'pt', 'nl', 'pl', 'ru', 'uk', 'ja', 'zh', 'ko']
  const devices: Device[] = ['auto', 'cuda', 'cpu']

  let status = $state<Status | null>(null)
  let job = $state<string>()

  async function load(): Promise<void> {
    try {
      status = await call(api.GET('/api/transcription'))
    } catch (err) {
      report(err)
    }
  }

  async function change(body: Schemas['TranscriptionSettingsUpdate']): Promise<void> {
    try {
      status = await call(api.PUT('/api/transcription/settings', { body }))
    } catch (err) {
      report(err)
    }
  }

  async function download(name: string): Promise<void> {
    let view: JobView
    try {
      view = await call(api.POST('/api/transcription/models/{name}', { params: { path: { name } } }))
    } catch (err) {
      report(err)
      return
    }
    job = view.id
    const end = await track(view).catch(() => null)
    if (end?.state === 'failed') report(end.error_code ? new ApiError(end.error_code, end.error_params ?? {}) : new ApiError('job_failed', { error: end.error }))
    await load()
  }

  function gb(bytes: number): string {
    return (bytes / 1e9).toFixed(1)
  }

  const current = $derived(status?.models.find((m) => m.name === status?.settings.model))
  const busy = $derived(!!job && ['pending', 'running'].includes(jobs.get(job)?.state ?? ''))
  const cpuOnly = $derived(status !== null && (status.settings.device === 'cpu' || status.gpus === 0))

  load()
</script>

<section class="card">
  <h2>{t('settings_transcription')}</h2>
  {#if status}
    <p class="muted">{t('transcription_intro')}</p>
    <div class="engine"><EngineCard {status} removable onchange={(s) => (s ? (status = s) : load())} /></div>
    <div class="row">
      <label class="label" for="tx-model">{t('transcription_model')}</label>
      <select id="tx-model" value={status.settings.model} onchange={(e) => change({ model: e.currentTarget.value })}>
        {#each status.models as m (m.name)}
          <option value={m.name}>
            {t(m.installed ? 'transcription_model_option_installed' : 'transcription_model_option', {
              name: t(`transcription_model_${m.name.replaceAll('-', '_')}`),
              size: gb(m.size),
            })}
          </option>
        {/each}
      </select>
      {#if current && !current.installed && status.engine.ready}
        <button disabled={busy} onclick={() => download(current.name)}>{t('transcription_download', { size: gb(current.size) })}</button>
      {/if}
    </div>
    {#if current?.gpu_only && cpuOnly && status.engine.ready}
      <p class="warn" role="alert">{t('transcription_needs_gpu')}</p>
    {/if}
    <div class="row">
      <label class="label" for="tx-device">{t('transcription_device')}</label>
      <select id="tx-device" value={status.settings.device} onchange={(e) => change({ device: e.currentTarget.value as Device })}>
        {#each devices as d (d)}<option value={d}>{t(`transcription_device_${d}`)}</option>{/each}
      </select>
      <span class="muted">
        {#if !status.engine.ready}{t('engine_gpu_later')}{:else}{status.gpus > 0 ? t('transcription_gpu_found') : t('transcription_gpu_none')}{/if}
        {#if status.engine.ready && status.gpus > 0 && !status.cublas_installed && status.settings.device !== 'cpu'}
          · {t('transcription_cublas_note', { size: gb(status.cublas_size) })}
        {/if}
      </span>
    </div>
    <div class="row">
      <label class="label" for="tx-lang">{t('transcription_language')}</label>
      <select id="tx-lang" value={status.settings.language ?? ''} onchange={(e) => change({ language: e.currentTarget.value || null })}>
        <option value="">{t('transcription_language_detect')}</option>
        {#each LANGUAGES as l (l)}<option value={l}>{t(`audio_language_${l}`)}</option>{/each}
      </select>
    </div>
    {#if jobs.get(job)}<div class="job"><JobCard job={jobs.get(job)!} /></div>{/if}
    <p class="muted small">{t('transcription_network')}</p>
  {:else}
    <p class="muted">{t('common_loading')}</p>
  {/if}
</section>

<style>
  h2 {
    font-size: 18px;
    margin-bottom: 8px;
  }
  .label {
    width: 200px;
    flex-shrink: 0;
  }
  .warn {
    color: var(--warn, var(--bad));
  }
  .small {
    font-size: 12px;
  }
  .job {
    margin-top: 12px;
  }
  .engine {
    margin: 12px 0 16px;
  }
</style>
