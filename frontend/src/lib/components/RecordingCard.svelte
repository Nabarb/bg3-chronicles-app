<script lang="ts">
  // The Craig recording of a session (M2-02): import the zip (a file picker, or a zip dropped on
  // the window), see its tracks and say which player speaks on each. A track matches a player by
  // the Discord name in campaign.toml; "remember" writes the names chosen here back to it.
  import { api, call, type JobView, type Schemas } from '../api/client'
  import { cid } from '../campaign.svelte'
  import { report } from '../errors.svelte'
  import { i18n, t } from '../i18n.svelte'
  import { consent, dropped, importRecording } from '../recording.svelte'
  import ConfirmDialog from './ConfirmDialog.svelte'
  import JobCard from './JobCard.svelte'
  import { jobs } from '../jobs.svelte'
  import { go } from '../router.svelte'

  type Recording = Schemas['Recording']

  let { session, onchange }: { session: Schemas['Session']; onchange: () => void } = $props()

  let rec = $state<Recording | null>(null)
  let players = $state<string[]>([])
  let chosen = $state<Record<number, string>>({})
  let remember = $state(true)
  let busy = $state(false)
  let justSaved = $state(false)
  let job = $state<string | undefined>()
  let picker = $state<HTMLInputElement>()
  // a zip waiting for the consent reminder or for "replace?"
  let waiting = $state<File | null>(null)
  // the session was created for the dropped zip: removed again if the import fails or is dropped
  let made = false
  let askConsent = $state(false)
  let askReplace = $state(false)

  const running = $derived(job !== undefined && !['done', 'failed', 'cancelled'].includes(jobs.get(job)?.state ?? 'done'))
  const dirty = $derived(rec !== null && rec.tracks.some((tr) => (chosen[tr.number] ?? '') !== (tr.player ?? '')))

  function fill(r: Recording | null): void {
    rec = r
    chosen = Object.fromEntries((r?.tracks ?? []).map((tr) => [tr.number, tr.player ?? '']))
  }

  async function load(id: string, hasRecording: boolean): Promise<void> {
    try {
      const cfg = await call(api.GET('/api/campaigns/{campaign}/config', { params: { path: { campaign: cid() }, query: { lang: i18n.locale } } }))
      players = cfg.settings.players.map((p) => p.nickname)
      fill(hasRecording ? await call(api.GET('/api/campaigns/{campaign}/sessions/{session_id}/recording', { params: { path: { campaign: cid(), session_id: id } } })) : null)
    } catch (err) {
      report(err)
    }
  }

  $effect(() => {
    void load(session.session_id, session.recording !== null)
  })

  // a Craig zip dropped on the window for this session
  $effect(() => {
    const d = dropped.pending?.session === session.session_id ? dropped.take(session.session_id) : null
    if (d) {
      made = d.created
      start(d.file)
    }
  })

  // a question cancelled: the zip is not imported
  $effect(() => {
    if (!askConsent && !askReplace && waiting) {
      waiting = null
      void undo()
    }
  })

  function start(file: File): void {
    waiting = file
    if (!consent.given) askConsent = true
    else if (rec || session.recording) askReplace = true
    else void upload()
  }

  function consented(): void {
    consent.give()
    if (rec || session.recording) askReplace = true
    else void upload()
  }

  async function upload(): Promise<void> {
    const file = waiting
    waiting = null
    if (!file) return
    const end = await importRecording(session.session_id, file, rec !== null || session.recording !== null, (v: JobView) => (job = v.id))
    if (end?.state === 'done' && end.result) {
      made = false
      fill(end.result as unknown as Recording)
      onchange()
    } else await undo()
  }

  /** Remove the session made for a dropped zip whose import did not happen. */
  async function undo(): Promise<void> {
    if (!made) return
    made = false
    try {
      await call(api.DELETE('/api/campaigns/{campaign}/sessions/{session_id}', { params: { path: { campaign: cid(), session_id: session.session_id } } }))
      go('sessions')
    } catch (err) {
      report(err)
    }
  }

  function picked(e: Event): void {
    const input = e.currentTarget as HTMLInputElement
    const file = input.files?.[0]
    input.value = ''
    if (file) start(file)
  }

  async function save(): Promise<void> {
    if (!rec) return
    busy = true
    try {
      const tracks = Object.fromEntries(rec.tracks.map((tr) => [String(tr.number), chosen[tr.number] || null]))
      fill(
        await call(
          api.PATCH('/api/campaigns/{campaign}/sessions/{session_id}/recording', {
            params: { path: { campaign: cid(), session_id: session.session_id } },
            body: { tracks, remember },
          }),
        ),
      )
      justSaved = true
      setTimeout(() => (justSaved = false), 2500)
      onchange()
    } catch (err) {
      report(err)
    } finally {
      busy = false
    }
  }

  function length(seconds: number | null | undefined): string {
    if (seconds == null) return '—'
    seconds = Math.round(seconds)
    const h = Math.floor(seconds / 3600)
    const m = Math.floor((seconds % 3600) / 60)
    const s = Math.floor(seconds % 60)
    return h ? `${h}:${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}` : `${m}:${String(s).padStart(2, '0')}`
  }

  const longest = $derived(rec ? Math.max(0, ...rec.tracks.map((tr) => tr.duration_s ?? 0)) : 0)
  const started = $derived(
    rec?.start_time ? new Date(rec.start_time).toLocaleString(i18n.locale, { dateStyle: 'medium', timeStyle: 'short' }) : '',
  )
</script>

<section class="card">
  <div class="head">
    <h2>{t('recording_title')}</h2>
    <input bind:this={picker} type="file" accept=".zip,application/zip" hidden onchange={picked} />
    <button class={rec ? '' : 'primary'} disabled={running} onclick={() => picker?.click()}>
      {t(rec ? 'recording_replace' : 'recording_import')}
    </button>
  </div>

  {#if job && jobs.get(job) && (running || jobs.get(job)?.state !== 'done')}
    <div class="job"><JobCard job={jobs.get(job)!} /></div>
  {/if}

  {#if rec}
    <p class="muted">
      {t('recording_summary', { tracks: rec.tracks.length, length: length(longest), start: started })}
      {#if rec.channel}· {rec.channel}{/if}
    </p>
    {#if players.length === 0}
      <p class="muted">{t('recording_no_players')}</p>
    {/if}
    <table>
      <thead>
        <tr>
          <th>#</th>
          <th>{t('recording_col_discord')}</th>
          <th>{t('recording_col_length')}</th>
          <th>{t('recording_col_player')}</th>
        </tr>
      </thead>
      <tbody>
        {#each rec.tracks as tr (tr.number)}
          <tr>
            <td>{tr.number}</td>
            <td>{tr.username}</td>
            <td class="num">{length(tr.duration_s)}</td>
            <td>
              <select bind:value={chosen[tr.number]} aria-label={t('recording_player_of', { name: tr.username })}>
                <option value="">{t('recording_nobody')}</option>
                {#each players as p (p)}<option value={p}>{p}</option>{/each}
              </select>
            </td>
          </tr>
        {/each}
      </tbody>
    </table>
    <div class="buttons">
      <button class="primary" disabled={!dirty || busy} onclick={save}>{t('recording_save')}</button>
      <label class="check"><input type="checkbox" bind:checked={remember} /> {t('recording_remember')}</label>
      {#if justSaved}<span class="muted" role="status">{t('session_saved')}</span>{/if}
    </div>
  {:else if !running}
    <p class="muted">{t('recording_empty')}</p>
  {/if}
</section>

<ConfirmDialog bind:open={askConsent} title={t('recording_consent_title')} confirmLabel={t('recording_consent_ok')} onconfirm={consented}>
  <p>{t('recording_consent_text')}</p>
  <p class="muted">{t('recording_consent_local')}</p>
</ConfirmDialog>

<ConfirmDialog bind:open={askReplace} title={t('recording_replace_title')} confirmLabel={t('recording_replace_ok')} danger onconfirm={upload}>
  <p>{t('recording_replace_text')}</p>
</ConfirmDialog>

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
    margin: 8px 0 16px;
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
  .buttons {
    display: flex;
    align-items: center;
    gap: 16px;
    flex-wrap: wrap;
  }
  .check {
    display: inline-flex;
    align-items: center;
    gap: 6px;
  }
</style>
