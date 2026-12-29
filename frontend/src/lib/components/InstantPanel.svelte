<script lang="ts">
  // The inspector of an instant (M3-14), under the session lanes: one second of a session, from
  // GET /api/events/sessions/{id}/instant. The nearest snapshot and what changed since the one
  // before it, the events within five minutes, a minute of transcript either side with its audio
  // (played by the lanes, all tracks in step), and links to the snapshot, the comparison, the
  // journal and the transcript lines the cronaca cites. A plain region of headings, lists, links
  // and buttons after the lanes' widget (ADR-015): Tab reaches it, Escape closes it.
  import { api, call } from '../api/client'
  import { cid } from '../campaign.svelte'
  import type { components } from '../api/schema'
  import { pairParam } from '../compare'
  import { t } from '../i18n.svelte'
  import { report } from '../errors.svelte'
  import { highlights, type Tag } from '../highlights.svelte'
  import { href } from '../router.svelte'
  import { elapsed } from '../timeline/lanes'
  import { eventText } from '../timeline/model'

  import HighlightForm from './HighlightForm.svelte'

  type Instant = components['schemas']['Instant']

  let {
    sessionId,
    at,
    iso,
    when,
    canPlay,
    onplay,
    oninspect,
    onclose,
  }: {
    sessionId: string
    at: number
    iso: string // the instant in UTC
    when: (t: number) => string
    canPlay: boolean
    onplay: (t: number) => void
    oninspect: (t: number) => void
    onclose: () => void
  } = $props()

  let data = $state<Instant | null>(null)
  let failed = $state(false)
  let asked = 0
  $effect(() => {
    const t0 = at
    void highlights.changes
    const mine = ++asked
    failed = false
    call(api.GET('/api/campaigns/{campaign}/events/sessions/{session_id}/instant', { params: { path: { campaign: cid(), session_id: sessionId }, query: { t: t0 } } }))
      .then((d) => {
        if (mine === asked) data = d
      })
      .catch(() => {
        if (mine === asked) failed = true
      })
  })

  // a highlight written by hand on this instant (M4-09): no language model needed
  let form = $state<{ title: string; tag: Tag; text: string } | null>(null)
  let saving = $state(false)
  async function keep(): Promise<void> {
    if (!form) return
    saving = true
    try {
      await call(api.POST('/api/campaigns/{campaign}/sessions/{session_id}/highlights', { params: { path: { campaign: cid(), session_id: sessionId } }, body: { ...form, at: iso } }))
      form = null
      highlights.changed()
    } catch (err) {
      report(err)
    } finally {
      saving = false
    }
  }

  /** "4 min", "2 h", "3 days": how far from the instant. */
  function distance(s: number): string {
    const a = Math.abs(s)
    if (a < 90) return t('instant_dur_s', { n: Math.round(a) })
    if (a < 90 * 60) return t('instant_dur_min', { n: Math.round(a / 60) })
    if (a < 48 * 3600) return t('instant_dur_h', { n: Math.round(a / 3600) })
    return t('instant_dur_d', { n: Math.round(a / 86400) })
  }
  function savedWhen(snapT: number): string {
    const d = snapT - at
    if (Math.abs(d) < 1) return t('instant_snap_same')
    return t(d < 0 ? 'instant_snap_before' : 'instant_snap_after', { span: distance(d) })
  }
  const time = (s: number): string => (s < 0 ? `−${elapsed(-s, true)}` : elapsed(s, true))
  const who = (line: Instant['speech'][number]): string => line.player ?? line.username ?? `#${line.track}`

  type Row = { key: string; text: string }
  const changes = $derived.by<Row[]>(() => {
    const c = data?.changes
    if (!c) return []
    const rows: Row[] = []
    const add = (key: string, values: string[]): void => {
      if (values.length) rows.push({ key, text: t(key, { list: values.join(', ') }) })
    }
    const name = (v: string | null): string => v ?? '—'
    add('instant_quests_completed', c.quests_completed)
    add('instant_quests_new', c.quests_new)
    add('instant_level_ups', c.level_ups.map((l) => `${name(l.name)} ${l.level ?? ''}`.trim()))
    add('instant_joined', c.joined.map(name))
    add('instant_left', c.left.map(name))
    const dead = c.summary.deaths ?? c.deaths.length
    if (c.deaths.length) add('instant_deaths', dead > c.deaths.length ? [...c.deaths, t('instant_more', { n: dead - c.deaths.length })] : c.deaths)
    else if (dead) rows.push({ key: 'instant_deaths_count', text: t('instant_deaths_count', { n: dead }) })
    const items = c.items.map((i) => (i.count > 1 ? `${i.name} ×${i.count}` : i.name))
    if (c.items_more) items.push(t('instant_more', { n: c.items_more }))
    add('instant_items', items)
    add('instant_approval', c.approval.map((a) => `${name(a.companion)} → ${a.towards} ${a.delta > 0 ? '+' : ''}${a.delta}`))
    const days = c.summary.days_passed
    if (days) rows.push({ key: 'instant_days', text: t('instant_days', { n: days }) })
    return rows
  })
  // the cronaca's claims citing these lines, once each, with the lines they cite
  type Claim = { line: number; section: string | null; text: string; ids: string[] }
  const claims = $derived.by<Claim[]>(() => {
    const out = new Map<number, Claim>()
    for (const l of data?.speech ?? [])
      for (const c of l.cited) {
        const claim = out.get(c.line) ?? { ...c, ids: [] }
        claim.ids.push(l.id)
        out.set(c.line, claim)
      }
    return [...out.values()].sort((a, b) => a.line - b.line)
  })
  // the line nearest the instant: where the transcript opens
  const nearest = $derived(data?.speech.length ? data.speech.reduce((a, b) => (Math.abs(b.t - at) < Math.abs(a.t - at) ? b : a)) : null)

  function onKey(e: KeyboardEvent): void {
    if (e.key === 'Escape') {
      e.preventDefault()
      onclose()
    }
  }
</script>

<!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
<section class="inspector" aria-labelledby="instant-title" onkeydown={onKey}>
  <div class="head">
    <h3 id="instant-title">{t('instant_title', { time: when(at) })}</h3>
    <button onclick={onclose} aria-label={t('instant_close')} title={t('instant_close')}>✕</button>
  </div>
  <div class="new">
    {#if form}
      <HighlightForm bind:title={form.title} bind:tag={form.tag} bind:text={form.text} save={t('highlight_save')} busy={saving} onsave={() => void keep()}>
        <button type="button" onclick={() => (form = null)}>{t('common_cancel')}</button>
      </HighlightForm>
    {:else}
      <button onclick={() => (form = { title: '', tag: 'funny', text: '' })}>{t('highlight_add')}</button>
    {/if}
  </div>
  {#if failed}
    <p class="muted">{t('instant_failed')}</p>
  {:else if !data}
    <p class="muted">{t('common_loading')}</p>
  {:else}
    <div class="grid">
      <div class="col">
        <h4>{t('instant_state')}</h4>
        {#if data.snapshot}
          {@const s = data.snapshot}
          <p>
            <strong>{s.label ?? s.snapshot_id}</strong>
            <span class="muted">· {savedWhen(s.t) + (s.game_day != null ? ` · ${t('timeline_game_day', { day: s.game_day })}` : '')}</span>
          </p>
          <p class="links">
            <a class="button" href={href('snapshots', s.snapshot_id)}>{t('instant_open_snapshot')}</a>
            {#if data.previous}<a class="button" href={href('compare', pairParam(data.previous.snapshot_id, s.snapshot_id))}>{t('instant_open_compare')}</a>{/if}
          </p>
          <h4>{t('instant_changes')}</h4>
          {#if !data.previous}
            <p class="muted small">{t('instant_first_snapshot')}</p>
          {:else if !data.changes}
            <p class="muted small">{t('instant_no_diff')}</p>
          {:else if !changes.length}
            <p class="muted small">{t('instant_no_changes', { name: data.previous.label ?? data.previous.snapshot_id })}</p>
          {:else}
            <p class="muted small">{t('instant_since', { name: data.previous.label ?? data.previous.snapshot_id })}</p>
            <ul class="changes">
              {#each changes as r (r.key)}<li>{r.text}</li>{/each}
            </ul>
          {/if}
        {:else}
          <p class="muted small">{t('instant_no_snapshot')}</p>
        {/if}

        <h4>{t('instant_events')}</h4>
        {#if data.events.length}
          <ul class="events">
            {#each data.events as ev (ev.id)}
              <li class:undone={ev.undone}>
                <button class="link" onclick={() => oninspect(ev.t)} title={t('instant_inspect_here')}>
                  <span class="at">{time(ev.t)}</span>
                  <span>{eventText(ev, data.quest_titles)}</span>
                </button>
              </li>
            {/each}
          </ul>
        {:else}
          <p class="muted small">{t('instant_no_events')}</p>
        {/if}
      </div>

      <div class="col">
        <div class="row">
          <h4>{t('instant_speech')}</h4>
          {#if canPlay && data.speech.length}
            <button class="primary" onclick={() => onplay(at - 60)}>{t('instant_play_minute')}</button>
          {/if}
        </div>
        {#if !data.has_recording}
          <p class="muted small">{t('lanes_no_recording')}</p>
        {:else if !data.speech.length}
          <p class="muted small">{t('instant_no_speech')}</p>
        {:else}
          <ol class="speech">
            {#each data.speech as line (line.id)}
              <li class:here={line === nearest} class:cited={line.cited.length > 0}>
                {#if canPlay}
                  <button class="play" onclick={() => onplay(line.t)} aria-label={t('instant_play_line', { time: time(line.t) })} title={t('instant_play_line', { time: time(line.t) })}>▶</button>
                {/if}
                <span class="at">{time(line.t)}</span>
                <span class="who">{who(line)}</span>
                <span class="text">{line.text}</span>
                <a class="small" href={href('sessions', sessionId, 'transcript', line.id)}>{line.id}</a>
              </li>
            {/each}
          </ol>
        {/if}

        <h4>{t('instant_cronaca')}</h4>
        {#if !data.cronaca}
          <p class="muted small">{t('instant_no_cronaca')}</p>
        {:else if !claims.length}
          <p class="muted small">{t('instant_not_cited')}</p>
        {:else}
          <ul class="claims">
            {#each claims as c (c.line)}
              <li>
                <blockquote>{c.text}</blockquote>
                <span class="muted small">{c.section ? `${c.section} · ` : ''}{t('instant_cites', { ids: c.ids.join(', ') })}</span>
              </li>
            {/each}
          </ul>
        {/if}
        <p class="links">
          <a class="button" href={href('sessions', sessionId, 'journal')}>{t('instant_open_journal')}</a>
          {#if nearest}<a class="button" href={href('sessions', sessionId, 'transcript', nearest.id)}>{t('instant_open_transcript')}</a>{/if}
        </p>
      </div>
    </div>
  {/if}
</section>

<style>
  .inspector {
    border-top: 1px solid var(--line);
    margin-top: 8px;
    padding: 10px 16px 4px;
  }
  .head,
  .row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
  }
  .new {
    margin-top: 8px;
    max-width: 640px;
  }
  h3 {
    margin: 0;
    font-size: 15px;
  }
  h4 {
    margin: 14px 0 6px;
    font-size: 13px;
    color: var(--muted);
    text-transform: uppercase;
    letter-spacing: 0.03em;
  }
  .row h4 {
    margin-bottom: 6px;
  }
  .grid {
    display: grid;
    grid-template-columns: minmax(0, 1fr) minmax(0, 1.3fr);
    gap: 24px;
  }
  @media (max-width: 900px) {
    .grid {
      grid-template-columns: minmax(0, 1fr);
    }
  }
  p {
    margin: 4px 0;
  }
  .links {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    margin-top: 8px;
  }
  ul,
  ol {
    list-style: none;
    margin: 0;
    padding: 0;
  }
  .changes li {
    padding: 2px 0;
    font-size: 13px;
  }
  .events li.undone {
    opacity: 0.55;
  }
  .link {
    display: flex;
    gap: 8px;
    width: 100%;
    text-align: left;
    border: none;
    background: none;
    padding: 3px 4px;
    border-radius: 4px;
    font-size: 13px;
    cursor: pointer;
    color: var(--text);
  }
  .link:hover,
  .link:focus-visible {
    background: var(--selected);
  }
  .at {
    flex: none;
    font-variant-numeric: tabular-nums;
    color: var(--muted);
    font-size: 12px;
  }
  .speech {
    max-height: 340px;
    overflow-y: auto;
  }
  .speech li {
    display: grid;
    grid-template-columns: auto auto auto minmax(0, 1fr) auto;
    align-items: baseline;
    gap: 8px;
    padding: 3px 4px;
    font-size: 13px;
    border-left: 3px solid transparent;
  }
  .speech li.here {
    background: var(--selected);
  }
  .speech li.cited {
    border-left-color: var(--gold);
  }
  .who {
    font-weight: 600;
  }
  .play {
    border: none;
    background: none;
    padding: 0 2px;
    font-size: 11px;
    cursor: pointer;
  }
  .claims li {
    margin-bottom: 8px;
  }
  blockquote {
    margin: 0 0 2px;
    padding-left: 8px;
    border-left: 3px solid var(--gold);
    font-size: 13px;
  }
</style>
