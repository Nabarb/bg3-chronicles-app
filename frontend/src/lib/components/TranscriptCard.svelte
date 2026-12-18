<script lang="ts">
  // The transcript of a session's recording (M2-03): each track's state, transcribe the tracks
  // not done yet (a stopped job resumes where it was), the text of one track. Without the engine
  // it offers to turn transcription on (M2-17). Once every track is done, a link to the page that
  // reads and corrects the whole conversation with the audio (M2-06). A transcription still
  // running when the page opens is followed again, so it can be stopped (M3-18).
  import { api, ApiError, call, type JobView, type Schemas } from '../api/client'
  import { cid } from '../campaign.svelte'
  import { report } from '../errors.svelte'
  import { t } from '../i18n.svelte'
  import { jobs, track } from '../jobs.svelte'
  import { href } from '../router.svelte'
  import ConfirmDialog from './ConfirmDialog.svelte'
  import EngineCard from './EngineCard.svelte'
  import JobCard from './JobCard.svelte'

  type Status = Schemas['TranscriptStatus']

  let { session, onchange }: { session: Schemas['Session']; onchange: () => void } = $props()

  let status = $state<Status | null>(null)
  let settings = $state<Schemas['TranscriptionStatus'] | null>(null)
  let job = $state<string>()
  let open = $state<number | null>(null)
  let text = $state<Schemas['TrackTranscript'] | null>(null)
  let askRedo = $state(false)

  async function load(id: string): Promise<void> {
    try {
      ;[status, settings] = await Promise.all([
        call(api.GET('/api/campaigns/{campaign}/sessions/{session_id}/transcript', { params: { path: { campaign: cid(), session_id: id } } })),
        call(api.GET('/api/transcription')),
      ])
      if (status.job && status.job !== job) {
        const view = await call(api.GET('/api/jobs/{job_id}', { params: { path: { job_id: status.job } } }))
        void follow(view)
      }
    } catch (err) {
      report(err)
    }
  }

  // reload when the recording changes (new import, players)
  $effect(() => {
    // without a recording there is nothing to ask (the API answers 404 recording_missing)
    if (session.recording) void load(session.session_id)
    else status = null
  })

  const running = $derived(!!job && ['pending', 'running'].includes(jobs.get(job)?.state ?? ''))
  const done = $derived(status?.tracks.filter((tr) => tr.done).length ?? 0)
  const total = $derived(status?.tracks.length ?? 0)
  const model = $derived(settings?.models.find((m) => m.name === settings?.settings.model))
  const ready = $derived(settings?.engine.ready ?? false)

  async function start(redo: boolean): Promise<void> {
    let view: JobView
    try {
      view = await call(
        api.POST('/api/campaigns/{campaign}/sessions/{session_id}/transcript', { params: { path: { campaign: cid(), session_id: session.session_id }, query: { redo } } }),
      )
    } catch (err) {
      report(err)
      return
    }
    await follow(view)
  }

  async function follow(view: JobView): Promise<void> {
    job = view.id
    const end = await track(view).catch(() => null)
    if (end?.state === 'failed') {
      report(end.error_code ? new ApiError(end.error_code, end.error_params ?? {}) : new ApiError('job_failed', { error: end.error }))
    }
    await load(session.session_id)
    if (end?.state === 'done') onchange()
  }

  async function show(number: number): Promise<void> {
    if (open === number) {
      open = null
      return
    }
    try {
      text = await call(
        api.GET('/api/campaigns/{campaign}/sessions/{session_id}/transcript/{number}', { params: { path: { campaign: cid(), session_id: session.session_id, number } } }),
      )
      open = number
    } catch (err) {
      report(err)
    }
  }

  function clock(seconds: number): string {
    const s = Math.round(seconds)
    const h = Math.floor(s / 3600)
    const m = Math.floor((s % 3600) / 60)
    const ss = String(s % 60).padStart(2, '0')
    return h ? `${h}:${String(m).padStart(2, '0')}:${ss}` : `${m}:${ss}`
  }
</script>

{#if session.recording && status}
  <section class="card">
    <div class="head">
      <h2>{t('transcript_title')}</h2>
      {#if !ready}
        <!-- turned on below -->
      {:else if done < total}
        <button class="primary" disabled={running} onclick={() => start(false)}>
          {t(done ? 'transcript_resume' : 'transcript_start')}
        </button>
      {:else}
        <button disabled={running} onclick={() => (askRedo = true)}>{t('transcript_redo')}</button>
      {/if}
    </div>
    {#if settings && !ready}
      <EngineCard status={settings} onchange={(s) => (s ? (settings = s) : load(session.session_id))} />
    {:else if settings && model}
      <p class="muted">
        {t('transcript_with', { model: t(`transcription_model_${model.name.replaceAll('-', '_')}`), device: t(`transcription_device_${settings.settings.device}`) })}
        · <a href={href('settings')}>{t('transcript_change_settings')}</a>
      </p>
      {#if !model.installed}<p class="muted">{t('transcript_first_download', { size: (model.size / 1e9).toFixed(1) })}</p>{/if}
    {/if}
    <!-- a cancelled transcription leaves the card as it was before -->
    {#if jobs.get(job) && (running || jobs.get(job)?.state === 'failed')}
      <div class="job">
        <JobCard
          job={jobs.get(job)!}
          confirmCancel={{ title: t('transcript_cancel_title'), text: t('transcript_cancel_text'), ok: t('transcript_cancel_ok') }}
        />
      </div>
    {/if}
    {#if status.summary?.warnings.includes('cuda_failed')}
      <p class="warn" role="alert">{t('transcript_cuda_failed')}</p>
    {/if}
    <table>
      <thead>
        <tr>
          <th>#</th>
          <th>{t('recording_col_player')}</th>
          <th>{t('transcript_col_state')}</th>
          <th>{t('transcript_col_segments')}</th>
          <th></th>
        </tr>
      </thead>
      <tbody>
        {#each status.tracks as tr (tr.number)}
          <tr>
            <td>{tr.number}</td>
            <td>{tr.player ?? tr.username}</td>
            <td><span class="pill" class:good={tr.done}>{t(tr.done ? 'session_stage_done' : 'session_stage_todo')}</span></td>
            <td class="num">{tr.done ? tr.segments : '—'}</td>
            <td>
              {#if tr.done}
                <button class="link" aria-expanded={open === tr.number} onclick={() => show(tr.number)}>
                  {t(open === tr.number ? 'transcript_hide' : 'transcript_show')}
                </button>
              {/if}
            </td>
          </tr>
          {#if open === tr.number && text}
            <tr class="text">
              <td colspan="5">
                <ol>
                  {#each text.segments as s, i (i)}
                    <li><span class="muted num">{clock(s.start)}</span> {s.text}</li>
                  {/each}
                </ol>
              </td>
            </tr>
          {/if}
        {/each}
      </tbody>
    </table>
    {#if total && done === total}
      <p><a class="button primary" href={href('sessions', session.session_id, 'transcript')}>{t('transcript_open')}</a></p>
    {/if}
    <p class="muted small">{t('transcript_local')}</p>
  </section>

  <ConfirmDialog bind:open={askRedo} title={t('transcript_redo_title')} confirmLabel={t('transcript_redo_ok')} onconfirm={() => start(true)}>
    <p>{t('transcript_redo_text')}</p>
  </ConfirmDialog>
{/if}

<style>
  .head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
  }
  .job {
    margin: 12px 0;
  }
  table {
    width: 100%;
    border-collapse: collapse;
    margin: 8px 0;
  }
  th,
  td {
    text-align: left;
    padding: 6px 8px;
    border-bottom: 1px solid var(--line);
  }
  th {
    font-size: 12px;
    font-weight: 600;
    color: var(--muted);
  }
  .num {
    font-variant-numeric: tabular-nums;
  }
  .text ol {
    list-style: none;
    margin: 0;
    padding: 0;
    max-height: 320px;
    overflow: auto;
  }
  .text li {
    padding: 2px 0;
  }
  .link {
    background: none;
    border: none;
    color: var(--accent);
    text-decoration: underline;
    cursor: pointer;
    min-height: 0;
    padding: 0;
  }
  .warn {
    color: var(--warn, var(--bad));
  }
  .small {
    font-size: 12px;
  }
</style>
