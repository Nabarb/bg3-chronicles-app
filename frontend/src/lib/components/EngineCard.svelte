<script lang="ts">
  // Turn transcription on or off (M2-17, ADR-013): the engine, the chosen model and, with an
  // NVIDIA GPU, cuBLAS are downloaded in one job; removing deletes them all. Used in Settings,
  // in the first-run wizard and on a session's transcript card.
  import { api, ApiError, call, type JobView, type Schemas } from '../api/client'
  import { report } from '../errors.svelte'
  import { t } from '../i18n.svelte'
  import { jobs, track } from '../jobs.svelte'
  import ConfirmDialog from './ConfirmDialog.svelte'
  import JobCard from './JobCard.svelte'

  type Status = Schemas['TranscriptionStatus']

  let {
    status,
    onchange,
    removable = false,
  }: { status: Status; onchange: (status: Status | null) => void; removable?: boolean } = $props()

  let job = $state<string>()
  let askRemove = $state(false)

  const busy = $derived(!!job && ['pending', 'running'].includes(jobs.get(job)?.state ?? ''))
  const model = $derived(status.models.find((m) => m.name === status.settings.model))
  const gb = (bytes: number): string => (bytes / 1e9).toFixed(1)

  async function enable(): Promise<void> {
    let view: JobView
    try {
      view = await call(api.POST('/api/transcription/engine'))
    } catch (err) {
      report(err)
      return
    }
    job = view.id
    const end = await track(view).catch(() => null)
    if (end?.state === 'failed') {
      report(end.error_code ? new ApiError(end.error_code, end.error_params ?? {}) : new ApiError('job_failed', { error: end.error }))
    }
    onchange(null)
  }

  async function remove(): Promise<void> {
    try {
      onchange(await call(api.DELETE('/api/transcription/engine')))
    } catch (err) {
      report(err)
    }
  }
</script>

{#if status.engine.restart_needed}
  <p class="muted" role="status">{t('engine_restart')}</p>
{/if}
{#if status.engine.ready}
  {#if removable}
    <div class="row">
      <span class="pill good">{t('engine_on')}</span>
      <button disabled={busy} onclick={() => (askRemove = true)}>{t('engine_remove')}</button>
    </div>
  {/if}
{:else}
  {#if model}
    <p>
      {t('engine_download', {
        engine: Math.round(status.engine.size / 2 ** 20), // MB as in the job card
        size: gb(model.size),
        cuda: gb(status.cublas_size),
      })}
    </p>
  {/if}
  <div class="row">
    <span class="pill">{t('engine_off')}</span>
    <button class="primary" disabled={busy} onclick={enable}>{t('engine_enable')}</button>
  </div>
{/if}
{#if jobs.get(job) && (busy || jobs.get(job)?.state !== 'done')}
  <div class="job"><JobCard job={jobs.get(job)!} /></div>
{/if}

<ConfirmDialog bind:open={askRemove} title={t('engine_remove_title')} confirmLabel={t('engine_remove_ok')} danger onconfirm={remove}>
  <p>{t('engine_remove_text')}</p>
</ConfirmDialog>

<style>
  .job {
    margin-top: 12px;
  }
</style>
