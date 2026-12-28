<script lang="ts">
  // One play session (M2-01): number, title, day, when it was played and the snapshots before
  // and after (derived from the times since M3-01, ADR-014; the selects choose an override, with
  // "automatic" first), the link to their comparison, the recording (M2-02), transcript, drafts,
  // the stages of the journal and delete.
  import { api, call, type Schemas } from '../lib/api/client'
  import { cid } from '../lib/campaign.svelte'
  import ChronicleCard from '../lib/components/ChronicleCard.svelte'
  import ConfirmDialog from '../lib/components/ConfirmDialog.svelte'
  import JournalCard from '../lib/components/JournalCard.svelte'
  import PageHeader from '../lib/components/PageHeader.svelte'
  import RecordingCard from '../lib/components/RecordingCard.svelte'
  import SessionBoundsCard from '../lib/components/SessionBoundsCard.svelte'
  import TranscriptCard from '../lib/components/TranscriptCard.svelte'
  import { pairParam } from '../lib/compare'
  import { report } from '../lib/errors.svelte'
  import { i18n, t } from '../lib/i18n.svelte'
  import { go, href, router } from '../lib/router.svelte'
  import { ai } from '../lib/config.svelte'
  import { playedFromTo, playedOn, sessionTitle, shownStages } from '../lib/session'

  type Session = Schemas['Session']
  type Snap = Schemas['SnapshotEntry']

  let session = $state<Session | null>(null)
  let snaps = $state<Snap[]>([])
  let number = $state(1)
  let label = $state('')
  let day = $state('')
  let before = $state('')
  let after = $state('')
  let busy = $state(false)
  let justSaved = $state(false)
  let asking = $state(false)

  function fill(s: Session): void {
    session = s
    number = s.number
    label = s.label ?? ''
    day = s.played_on
    before = s.overrides.snapshot_before ?? ''
    after = s.overrides.snapshot_after ?? ''
  }

  const dirty = $derived(
    session !== null &&
      (number !== session.number ||
        label.trim() !== (session.label ?? '') ||
        day !== session.played_on ||
        before !== (session.overrides.snapshot_before ?? '') ||
        after !== (session.overrides.snapshot_after ?? '')),
  )

  async function load(id: string): Promise<void> {
    session = null
    try {
      const [s, list] = await Promise.all([
        call(api.GET('/api/campaigns/{campaign}/sessions/{session_id}', { params: { path: { campaign: cid(), session_id: id } } })),
        call(api.GET('/api/campaigns/{campaign}/snapshots', { params: { path: { campaign: cid() } } })),
      ])
      snaps = list
      fill(s)
    } catch (err) {
      report(err)
    }
  }

  $effect(() => {
    if (router.param) void load(router.param)
  })

  /** After the recording changed: new stages, the edits in the form kept. */
  async function refresh(): Promise<void> {
    if (!session) return
    try {
      const s = await call(api.GET('/api/campaigns/{campaign}/sessions/{session_id}', { params: { path: { campaign: cid(), session_id: session.session_id } } }))
      // a new recording moves the interval and so the derived snapshots
      const { recording, stages, interval, derived, snapshots_inside, snapshot_before, snapshot_after } = s
      session = { ...session, recording, stages, interval, derived, snapshots_inside, snapshot_before, snapshot_after }
    } catch (err) {
      report(err)
    }
  }

  async function save(e: SubmitEvent): Promise<void> {
    e.preventDefault()
    if (!session) return
    busy = true
    try {
      const body = {
        number,
        label: label.trim() || null,
        played_on: day,
        snapshot_before: before || null,
        snapshot_after: after || null,
      }
      fill(await call(api.PATCH('/api/campaigns/{campaign}/sessions/{session_id}', { params: { path: { campaign: cid(), session_id: session.session_id } }, body })))
      justSaved = true
      setTimeout(() => (justSaved = false), 2500)
    } catch (err) {
      report(err)
    } finally {
      busy = false
    }
  }

  async function remove(): Promise<void> {
    if (!session) return
    try {
      await call(api.DELETE('/api/campaigns/{campaign}/sessions/{session_id}', { params: { path: { campaign: cid(), session_id: session.session_id } } }))
      go('sessions')
    } catch (err) {
      report(err)
    }
  }

  function snapLabel(s: Snap): string {
    const when = s.save_time ? new Date(s.save_time).toLocaleString(i18n.locale, { dateStyle: 'medium', timeStyle: 'short' }) : ''
    return [s.session_label || s.save_name || s.snapshot_id, when].filter(Boolean).join(' · ')
  }

  /** The first option of a select: the snapshot the rules give, or none. */
  function automatic(id: string | null): string {
    const snap = snaps.find((s) => s.snapshot_id === id)
    return t('session_automatic', { snapshot: snap ? snapLabel(snap) : id ?? t('session_no_snapshot') })
  }

  const interval = $derived(session ? playedFromTo(session.interval) : null)
</script>

{#if session}
  <PageHeader eyebrow={t('nav_sessions')} title={sessionTitle(session)}>
    <a class="button" href={href('sessions')}>{t('common_back')}</a>
    <a class="button" href={href('sessions', session.session_id, 'export')}>{t('export_open')}</a>
    <button class="danger" onclick={() => (asking = true)}>{t('session_delete')}</button>
  </PageHeader>
  <p class="muted">{playedOn(session.played_on)}</p>

  <form class="card" onsubmit={save}>
    <h2>{t('session_details')}</h2>
    <div class="grid">
      <label class="field">
        <span class="muted">{t('session_number')}</span>
        <input type="number" min="1" step="1" bind:value={number} required />
      </label>
      <label class="field">
        <span class="muted">{t('session_played_on')}</span>
        <input type="date" bind:value={day} required />
      </label>
      <label class="field wide">
        <span class="muted">{t('session_label')}</span>
        <input bind:value={label} maxlength="80" placeholder={t('session_label_placeholder')} />
      </label>
      <p class="wide muted" data-testid="interval">{interval ?? t('session_interval_day')}</p>
      <label class="field">
        <span class="muted">{t('session_before')}{#if before} <span class="pill">{t('session_forced')}</span>{/if}</span>
        <select bind:value={before}>
          <option value="">{automatic(session.derived.snapshot_before)}</option>
          {#each snaps as s (s.snapshot_id)}<option value={s.snapshot_id}>{snapLabel(s)}</option>{/each}
        </select>
      </label>
      <label class="field">
        <span class="muted">{t('session_after')}{#if after} <span class="pill">{t('session_forced')}</span>{/if}</span>
        <select bind:value={after}>
          <option value="">{automatic(session.derived.snapshot_after)}</option>
          {#each snaps as s (s.snapshot_id)}<option value={s.snapshot_id}>{snapLabel(s)}</option>{/each}
        </select>
      </label>
    </div>
    {#each session.missing as id (id)}
      <p class="bad" role="alert">{t('session_snapshot_missing', { id })}</p>
    {/each}
    <div class="buttons">
      <button class="primary" type="submit" disabled={!dirty || busy}>{t('session_save')}</button>
      {#if justSaved}<span class="muted" role="status">{t('session_saved')}</span>{/if}
      {#if session.snapshot_before && session.snapshot_after && session.stages.snapshots}
        <a href={href('compare', pairParam(session.snapshot_before, session.snapshot_after))}>{t('session_compare')}</a>
      {/if}
    </div>
  </form>

  {#key session.session_id}
    <RecordingCard {session} onchange={refresh} />
    <ChronicleCard {session} onchange={refresh} />
    <TranscriptCard {session} onchange={refresh} />
    <JournalCard {session} onchange={refresh} />
    <SessionBoundsCard {session} onchange={() => session && load(session.session_id)} />
  {/key}

  <section class="card">
    <h2>{t('session_stages')}</h2>
    <ol class="stages">
      {#each shownStages(session, ai.on) as stage (stage)}
        <li class="row">
          <span class="pill" class:good={session.stages[stage]}>
            {t(session.stages[stage] ? 'session_stage_done' : 'session_stage_todo')}
          </span>
          <span class="name">{t(`session_stage_${stage}`)}</span>
          <span class="muted small">{t(`session_stage_${stage}_hint`)}</span>
        </li>
      {/each}
    </ol>
  </section>

  <ConfirmDialog bind:open={asking} title={t('session_delete_title', { title: sessionTitle(session) })} confirmLabel={t('session_delete')} danger onconfirm={remove}>
    <p>{t('session_delete_what')}</p>
    <p class="muted">{t('session_delete_snapshots')}</p>
  </ConfirmDialog>
{:else}
  <p class="muted">{t('common_loading')}</p>
{/if}

<style>
  .grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
    gap: 16px;
    margin: 12px 0 16px;
  }
  .wide {
    grid-column: 1 / -1;
  }
  .field {
    display: flex;
    flex-direction: column;
    gap: 6px;
    font-size: 12px;
  }
  .buttons {
    display: flex;
    align-items: center;
    gap: 16px;
    flex-wrap: wrap;
  }
  .stages {
    list-style: none;
    margin: 8px 0 0;
    padding: 0;
  }
  .name {
    font-weight: 600;
    min-width: 120px;
  }
  .small {
    font-size: 12px;
  }
  .bad {
    color: var(--bad);
  }
  .button {
    display: inline-flex;
    align-items: center;
    min-height: var(--touch);
    padding: 0 14px;
    border: 1px solid var(--line);
    border-radius: 4px;
    color: inherit;
    text-decoration: none;
  }
</style>
