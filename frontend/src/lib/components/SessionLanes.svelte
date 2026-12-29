<script lang="ts">
  // The session lanes (M3-13, ADR-015), under the campaign line: one session in minutes from its
  // start. Lanes: speech per player (density, single lines under 30 minutes in view), highlights
  // (M4-09), dialogs and rolls, combats, quests and progress, saves and rests; salience 1 shows here (ADR-014). Custom
  // SVG: one <path> per lane and style, rebuilt from the visible slice of sorted arrays, so the DOM
  // stays at a few dozen nodes. Drag pans, Ctrl + wheel (or a pinch) zooms, the horizontal wheel or
  // Shift + wheel pans; the vertical wheel is the page's. A click sets the cursor, where the audio
  // of the players' tracks plays from, in step, and opens the inspector of that instant below
  // (M3-14): on an event or a save, at its time; elsewhere, at the point of the axis.
  import { scaleLinear } from 'd3-scale'
  import { select } from 'd3-selection'
  import { zoom, zoomIdentity, type ZoomBehavior, type ZoomTransform } from 'd3-zoom'
  import { onMount, tick as settle } from 'svelte'
  import { api, call } from '../api/client'
  import { cid } from '../campaign.svelte'
  import { highlights } from '../highlights.svelte'
  import { i18n, t } from '../i18n.svelte'
  import { href } from '../router.svelte'
  import { buildLanes, elapsed, EVENT_LANES, laneOf, lowerBound, ticks, type EventLane, type LaneEvent, type LaneSave, type Mark, type SessionLanes } from '../timeline/lanes'
  import { eventText } from '../timeline/model'
  import InstantPanel from './InstantPanel.svelte'

  let { sessionId, at = null }: { sessionId: string; at?: number | null } = $props()

  let data = $state<SessionLanes | null>(null)
  let failed = $state(false)
  const model = $derived(data ? buildLanes(data) : null)

  const LABEL_W = 150
  const AXIS_H = 24
  const LANE_H = 28
  const MIN_SPAN = 60 // seconds: the deepest zoom
  const LINES_SPAN = 30 * 60 // single lines of speech under 30 minutes in view
  type Row = { key: string; label: string; track?: number; lane?: EventLane }
  const rows = $derived<Row[]>(
    model
      ? [
          ...model.speech.map((s) => ({ key: `speech:${s.track}`, label: s.name, track: s.track })),
          ...EVENT_LANES.map((l) => {
            const key = 'lanes_lane_' + l // one message per lane
            return { key: l, label: t(key), lane: l }
          }),
        ]
      : [],
  )
  const height = $derived(AXIS_H + rows.length * LANE_H + 6)
  const rowY = (i: number): number => AXIS_H + i * LANE_H
  const laneRow = (l: EventLane): number => (model?.speech.length ?? 0) + EVENT_LANES.indexOf(l)

  let width = $state(1000)
  let svg = $state<SVGSVGElement>()
  let transform = $state<ZoomTransform>(zoomIdentity)
  let zoomer: ZoomBehavior<SVGSVGElement, unknown> | null = null
  const plotW = $derived(Math.max(100, width - LABEL_W))
  const range = $derived<[number, number]>(model ? [-model.duration * 0.01, model.duration * 1.01] : [0, 1])
  const base = $derived(scaleLinear().domain(range).range([0, plotW]))
  const x = $derived(transform.rescaleX(base))
  const dom = $derived(x.domain() as [number, number])
  const span = $derived(dom[1] - dom[0])

  // drawing: one path per lane and style ------------------------------------------------------------
  type Paths = { win: string; s1: string; s2: string; s3: string; fail: string; undone: string }
  function lanePaths(marks: Mark[], y: number, longest: number): Paths {
    const p: Paths = { win: '', s1: '', s2: '', s3: '', fail: '', undone: '' }
    const [t0, t1] = dom
    const k = plotW / span
    const last: Record<string, number> = {}
    for (let i = lowerBound(marks, t0 - longest, (m) => m.t); i < marks.length && marks[i].t <= t1; i++) {
      const m = marks[i]
      if (m.end !== null) {
        if (m.end < t0) continue
        const a = Math.max(0, (m.t - t0) * k)
        const w = Math.max(2, Math.min(plotW, (m.end - t0) * k) - a)
        const pad = m.ev.kind === 'dialog' ? 9 : 5
        const shape = `M${a.toFixed(1)} ${y + pad}h${w.toFixed(1)}v${LANE_H - 2 * pad}h${(-w).toFixed(1)}Z`
        if (m.ev.undone) p.undone += shape
        else p.win += shape
        continue
      }
      if (m.t < t0) continue
      const px = Math.round((m.t - t0) * k)
      const cls = m.ev.undone ? 'undone' : m.ev.data.success === false ? 'fail' : (`s${m.ev.salience}` as 's1' | 's2' | 's3')
      if (last[cls] === px) continue // same pixel, same style: drawn once
      last[cls] = px
      const h = m.ev.salience === 3 ? LANE_H - 6 : m.ev.salience === 2 ? LANE_H - 12 : LANE_H - 18
      p[cls] += `M${px - 1} ${y + (LANE_H - h) / 2}h3v${h}h-3Z`
    }
    return p
  }
  function speechPath(lines: { t: number; end: number }[], y: number): string {
    const [t0, t1] = dom
    const k = plotW / span
    let i = lowerBound(lines, t0 - 60, (l) => l.t)
    let d = ''
    if (span <= LINES_SPAN) {
      for (; i < lines.length && lines[i].t <= t1; i++) {
        if (lines[i].end < t0) continue
        const a = Math.max(0, (lines[i].t - t0) * k)
        const w = Math.max(1, Math.min(plotW, (lines[i].end - t0) * k) - a)
        d += `M${a.toFixed(1)} ${y + 7}h${w.toFixed(1)}v${LANE_H - 14}h${(-w).toFixed(1)}Z`
      }
      return d
    }
    const BIN = 4 // density: the share of each 4 px spent talking
    const bins = new Float32Array(Math.ceil(plotW / BIN) + 1)
    for (; i < lines.length && lines[i].t <= t1; i++) {
      const a = Math.max(0, (lines[i].t - t0) * k)
      const b = Math.min(plotW, (lines[i].end - t0) * k)
      if (b > a) bins[Math.floor(a / BIN)] += (b - a) / BIN
    }
    const maxH = LANE_H - 6
    for (let b = 0; b < bins.length; b++) {
      if (!bins[b]) continue
      const h = Math.max(2, Math.min(1, bins[b] * 2.5) * maxH)
      d += `M${b * BIN} ${y + LANE_H - 3 - h}h${BIN - 1}v${h}h${1 - BIN}Z`
    }
    return d
  }
  const speech = $derived(model ? model.speech.map((s, i) => ({ track: s.track, d: speechPath(s.lines, rowY(i)) })) : [])
  const paths = $derived(model ? EVENT_LANES.map((l) => ({ lane: l, ...lanePaths(model.lanes[l], rowY(laneRow(l)), model.longest) })) : [])
  const saveMarks = $derived.by(() => {
    const out = { snap: '', log: '', undone: '' }
    if (!model) return out
    const y = rowY(laneRow('saves')) + LANE_H / 2
    for (const s of model.saves) {
      if (s.t < dom[0] || s.t > dom[1]) continue
      const d = `M${x(s.t).toFixed(1)} ${y - 7}l7 7l-7 7l-7 -7Z`
      out[s.undone ? 'undone' : s.snapshot_id ? 'snap' : 'log'] += d
    }
    return out
  })
  const tickList = $derived(ticks(dom[0], dom[1], plotW))

  // window ------------------------------------------------------------------------------------------
  function setWindow(t0: number, t1: number): void {
    if (!svg || !zoomer) return
    const k = (range[1] - range[0]) / Math.max(MIN_SPAN, t1 - t0)
    select(svg).call(zoomer.transform, zoomIdentity.scale(k).translate(-base(t0), 0))
  }
  const zoomAround = (factor: number, centre = cursor ?? (dom[0] + dom[1]) / 2): void => {
    const s = span / factor
    setWindow(centre - s / 2, centre + s / 2)
  }
  const pan = (dt: number): void => setWindow(dom[0] + dt, dom[1] + dt)
  const whole = (): void => setWindow(...range)

  // cursor and audio --------------------------------------------------------------------------------
  let cursor = $state<number | null>(null)
  let playing = $state(false)
  let audioError = $state(false)
  let muted = $state(new Set<number>())
  const players = new Map<number, HTMLAudioElement>()
  let frame = 0
  let lastSync = 0

  async function element(track: number): Promise<HTMLAudioElement> {
    let el = players.get(track)
    if (!el) {
      const res = await call(api.GET('/api/campaigns/{campaign}/sessions/{session_id}/recording/{number}/audio', { params: { path: { campaign: cid(), session_id: sessionId, number: track } } }))
      el = new Audio(res.url)
      el.preload = 'auto'
      players.set(track, el)
    }
    el.muted = muted.has(track)
    return el
  }
  const recOffset = (): number => data?.recording?.offset_s ?? 0
  async function play(): Promise<void> {
    if (!model || !data?.recording || playing) return
    audioError = false
    const from = cursor ?? Math.max(0, dom[0])
    cursor = from
    // the tracks that play: a track whose audio is missing stays silent, the others go on
    const started = await Promise.allSettled(
      model.speech.map(async (s) => {
        const el = await element(s.track)
        el.currentTime = Math.max(0, from - recOffset())
        await el.play()
      }),
    )
    const ok = started.filter((r) => r.status === 'fulfilled').length
    audioError = ok < started.length
    if (!ok) return pause()
    playing = true
    frame = requestAnimationFrame(tick)
  }
  function pause(): void {
    for (const el of players.values()) el.pause()
    playing = false
    cancelAnimationFrame(frame)
  }
  function tick(now: number): void {
    const els = [...players.values()].filter((el) => !el.paused && !el.ended)
    const master = els[0]
    if (!master) return pause()
    cursor = master.currentTime + recOffset()
    if (now - lastSync > 1000) {
      lastSync = now // tracks drift apart a little: bring them back to the first one
      for (const el of els) if (el !== master && Math.abs(el.currentTime - master.currentTime) > 0.3) el.currentTime = master.currentTime
    }
    if (cursor > dom[1] - span * 0.05 || cursor < dom[0]) pan(cursor - span * 0.1 - dom[0]) // the view follows the cursor
    frame = requestAnimationFrame(tick)
  }
  function seek(tt: number): void {
    cursor = Math.max(0, Math.min(model?.duration ?? tt, tt))
    if (playing) for (const el of players.values()) el.currentTime = Math.max(0, cursor - recOffset())
  }
  function toggleMute(track: number): void {
    const next = new Set(muted)
    if (next.has(track)) next.delete(track)
    else next.add(track)
    muted = next
    const el = players.get(track)
    if (el) el.muted = next.has(track)
  }

  // labels ------------------------------------------------------------------------------------------
  const startMs = $derived(data ? Date.parse(data.start) : 0)
  const clock = (tt: number, seconds = false): string =>
    new Date(startMs + tt * 1000).toLocaleTimeString(i18n.locale, { hour: '2-digit', minute: '2-digit', ...(seconds ? { second: '2-digit' } : {}) })
  const when = (tt: number): string => `${elapsed(tt, span < 600)} · ${clock(tt, span < 600)}`
  function describe(ev: LaneEvent): { title: string; lines: string[] } {
    const lines = [ev.time_quality === 'estimated' ? t('timeline_estimated', { time: when(ev.t) }) : ev.t_from != null ? t('timeline_window', { from: when(ev.t_from), to: when(ev.t) }) : when(ev.t)]
    if (ev.t_end != null) lines[0] += ` – ${when(ev.t_end)}`
    if (typeof ev.data.text === 'string' && ev.data.text) lines.unshift(ev.data.text)
    if (ev.undone) lines.push(t('timeline_undone_note'))
    return { title: eventText(ev, data?.quest_titles ?? {}), lines }
  }
  function describeSave(s: LaneSave): { title: string; lines: string[] } {
    const lines = [when(s.t)]
    if (s.game_day != null) lines.push(t('timeline_game_day', { day: s.game_day }))
    lines.push(t(s.snapshot_id ? 'lanes_save_snapshot' : 'lanes_save_log_only'))
    if (s.undone) lines.push(t('timeline_undone_note'))
    return { title: s.label ? `${t('timeline_save')} · ${s.label}` : t('timeline_save'), lines }
  }

  // the inspector of an instant (M3-14) --------------------------------------------------------------
  let inspecting = $state<number | null>(null)
  let plot = $state<HTMLDivElement>()
  function inspectAt(tt: number): void {
    seek(tt)
    inspecting = cursor
    announce = t('instant_opened', { time: when(cursor ?? tt) })
  }
  async function closeInspector(): Promise<void> {
    inspecting = null
    announce = t('instant_closed')
    await settle()
    plot?.focus()
  }
  function playFrom(tt: number): void {
    pause()
    seek(tt)
    if (cursor != null && (cursor < dom[0] || cursor > dom[1])) setWindow(cursor - span / 2, cursor + span / 2)
    void play()
  }
  function inspectEvent(tt: number): void {
    inspectAt(tt)
    if (tt < dom[0] || tt > dom[1]) setWindow(tt - span / 2, tt + span / 2)
  }

  // hover, click and focus ---------------------------------------------------------------------------
  type Target = { t: number; ev?: LaneEvent; save?: LaneSave; text?: string; who?: string; row: number }
  let hot = $state<Target | null>(null)
  let focused = $state<Target | null>(null)
  let pointer = $state<{ x: number; y: number } | null>(null)
  let announce = $state('')

  function targetAt(px: number, py: number): Target | null {
    if (!model) return null
    const row = Math.floor((py - AXIS_H) / LANE_H)
    const r = rows[row]
    if (!r) return null
    const tt = x.invert(px)
    const tol = 5 * (span / plotW)
    if (r.track !== undefined) {
      if (span > LINES_SPAN) return null
      const lines = model.speech[row].lines
      for (let i = lowerBound(lines, tt - 60, (l) => l.t); i < lines.length && lines[i].t <= tt + tol; i++) {
        if (lines[i].end >= tt - tol) return { t: lines[i].t, text: lines[i].text, who: r.label, row }
      }
      return null
    }
    const lane = r.lane!
    if (lane === 'saves') {
      const s = model.saves.filter((s) => Math.abs(s.t - tt) <= tol * 1.5).sort((a, b) => Math.abs(a.t - tt) - Math.abs(b.t - tt))[0]
      if (s) return { t: s.t, save: s, row }
    }
    const marks = model.lanes[lane]
    let best: Mark | null = null
    let inside: Mark | null = null
    for (let i = lowerBound(marks, tt - Math.max(tol, model.longest), (m) => m.t); i < marks.length && marks[i].t <= tt + tol; i++) {
      const m = marks[i]
      if (m.end !== null) {
        if (m.t - tol <= tt && tt <= m.end + tol && (!inside || m.t > inside.t)) inside = m
      } else if (Math.abs(m.t - tt) <= tol && (!best || m.ev.salience > best.ev.salience)) best = m
    }
    const m = best ?? inside
    return m ? { t: m.t, ev: m.ev, row } : null
  }
  function onMove(e: PointerEvent): void {
    if (!svg || e.buttons) return
    const r = svg.getBoundingClientRect()
    pointer = { x: e.clientX - r.left, y: e.clientY - r.top }
    hot = targetAt(pointer.x, pointer.y)
  }
  let downAt: { x: number; y: number } | null = null
  function onDown(e: PointerEvent): void {
    downAt = { x: e.clientX, y: e.clientY }
  }
  function onClick(e: MouseEvent): void {
    if (!svg || !downAt || Math.hypot(e.clientX - downAt.x, e.clientY - downAt.y) > 3) return // a drag
    const r = svg.getBoundingClientRect()
    const target = targetAt(e.clientX - r.left, e.clientY - r.top)
    inspectAt(target ? target.t : x.invert(e.clientX - r.left))
  }
  function onWheel(e: WheelEvent): void {
    // Ctrl + wheel (a pinch) is d3-zoom's; the horizontal wheel or Shift + wheel pans; the rest scrolls the page
    if (e.ctrlKey) return
    const d = Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.shiftKey ? e.deltaY : 0
    if (!d) return
    e.preventDefault()
    pan((d / plotW) * span)
  }
  function focusStop(dir: 1 | -1): void {
    if (!model) return
    const stops = model.stops
    const from = focused ? focused.t : dir > 0 ? dom[0] - 1 : dom[1] + 1
    const s = dir > 0 ? stops.find((s) => s.t > from + 0.001) : stops.findLast((s) => s.t < from - 0.001)
    if (!s) return
    const row = laneRow(s.ev ? laneOf(s.ev.kind) : 'saves')
    focused = { t: s.t, ev: s.ev ?? undefined, save: s.save ?? undefined, row }
    if (s.t < dom[0] || s.t > dom[1]) setWindow(s.t - span / 2, s.t + span / 2)
    const d = s.save ? describeSave(s.save) : describe(s.ev!)
    announce = `${d.title}. ${d.lines.join('. ')}`
  }
  function onKey(e: KeyboardEvent): void {
    const step = e.shiftKey ? 0.5 : 0.125
    const keys: Record<string, () => void> = {
      ArrowLeft: () => pan(-span * step),
      ArrowRight: () => pan(span * step),
      ArrowUp: () => zoomAround(1.5, focused?.t),
      ArrowDown: () => zoomAround(1 / 1.5, focused?.t),
      '+': () => zoomAround(1.5, focused?.t),
      '=': () => zoomAround(1.5, focused?.t),
      '-': () => zoomAround(1 / 1.5, focused?.t),
      Home: whole,
      n: () => focusStop(1),
      N: () => focusStop(1),
      p: () => focusStop(-1),
      P: () => focusStop(-1),
      ' ': () => (playing ? pause() : void play()),
      Enter: () => {
        if (focused) inspectAt(focused.t)
        else if (cursor != null) inspectAt(cursor)
      },
      Escape: () => {
        if (inspecting != null) closeInspector()
        else focused = null
      },
    }
    if (keys[e.key]) {
      e.preventDefault()
      hot = null // the keyboard's mark, not the mouse's
      keys[e.key]()
    }
  }
  const shown = $derived(hot ?? focused)
  const tip = $derived.by(() => {
    if (!shown) return null
    const d = shown.save ? describeSave(shown.save) : shown.ev ? describe(shown.ev) : { title: shown.who ?? '', lines: [shown.text ?? '', when(shown.t)] }
    const px = hot && pointer ? pointer.x : x(shown.t)
    return { ...d, left: LABEL_W + Math.max(110, Math.min(plotW - 110, px)), top: rowY(shown.row) + LANE_H + 4 }
  })

  // load and zoom set-up ------------------------------------------------------------------------------
  async function load(): Promise<void> {
    try {
      data = await call(api.GET('/api/campaigns/{campaign}/events/sessions/{session_id}', { params: { path: { campaign: cid(), session_id: sessionId } } }))
    } catch {
      failed = true
    }
  }
  $effect(() => {
    if (!svg || !model || zoomer) return
    zoomer = zoom<SVGSVGElement, unknown>()
      .filter((e: Event) => (e.type === 'wheel' ? (e as WheelEvent).ctrlKey : !(e as MouseEvent).button))
      .scaleExtent([1, (range[1] - range[0]) / MIN_SPAN])
      .on('zoom', (e: { transform: ZoomTransform }) => ((transform = e.transform), (hot = null)))
    select(svg).call(zoomer).on('dblclick.zoom', null)
    ready = true
  })
  // opened at an instant (an event of the campaign line): ten minutes around it, the cursor on it
  let ready = $state(false)
  let applied: number | null = null
  $effect(() => {
    const a = at
    if (!ready || a == null || a === applied) return
    applied = a
    cursor = a
    setWindow(a - 300, a + 300)
  })
  // keep the zoom's extents in step with the width
  $effect(() => {
    const ext: [[number, number], [number, number]] = [
      [0, 0],
      [plotW, height],
    ]
    zoomer?.extent(ext).translateExtent(ext)
  })
  // first load, then again when a highlight was kept, changed or removed
  $effect(() => {
    void highlights.changes
    void load()
  })
  onMount(() => {
    return () => {
      pause()
      for (const el of players.values()) el.src = ''
    }
  })
</script>

<section class="card lanes">
  <div class="head">
    <h2>
      {data ? t('timeline_session', { number: data.number }) + (data.label ? ` · ${data.label}` : '') : t('lanes_title')}
      {#if data && !data.nominal}<span class="muted when">{new Date(startMs).toLocaleDateString(i18n.locale, { weekday: 'short', day: 'numeric', month: 'short' })}, {clock(0)}–{clock(data.duration_s)}</span>{/if}
    </h2>
    <div class="actions">
      <a class="button" href={href('sessions', sessionId)}>{t('lanes_open_session')}</a>
      <a class="button" href={href('campaign')} aria-label={t('lanes_close')} title={t('lanes_close')}>✕</a>
    </div>
  </div>
  {#if failed}
    <p class="muted pad">{t('lanes_failed')}</p>
  {:else if model && data}
    <div class="bar">
      {#if data.recording && model.speech.length}
        <button class="primary" onclick={() => (playing ? pause() : void play())}>{playing ? t('lanes_pause') : t('lanes_play')}</button>
      {/if}
      <span class="time" aria-live="off">{cursor != null ? t('lanes_cursor', { time: when(cursor) }) : t('lanes_no_cursor')}</span>
      <span class="grow"></span>
      <button onclick={() => zoomAround(1 / 2)} aria-label={t('lanes_zoom_out')} title={t('lanes_zoom_out')}>−</button>
      <button onclick={() => zoomAround(2)} aria-label={t('lanes_zoom_in')} title={t('lanes_zoom_in')}>+</button>
      <button onclick={whole}>{t('lanes_whole')}</button>
    </div>
    {#if audioError}<p class="bad small pad" role="alert">{t('lanes_audio_error')}</p>{/if}
    <!-- the lanes are one focusable widget with their own keys (role application) -->
    <!-- svelte-ignore a11y_no_noninteractive_tabindex, a11y_no_noninteractive_element_interactions -->
    <div class="plot" bind:this={plot} bind:clientWidth={width} role="application" aria-roledescription={t('lanes_roledescription')} aria-label={t('lanes_aria')} tabindex="0" onkeydown={onKey}>
      <div class="labels" style:width="{LABEL_W}px">
        <div style:height="{AXIS_H}px"></div>
        {#each rows as r (r.key)}
          <div class="lab" class:speech={r.track !== undefined} style:height="{LANE_H}px">
            {#if r.track !== undefined}
              {@const off = muted.has(r.track)}
              <button class="mute" class:off aria-pressed={off} title={t(off ? 'lanes_unmute' : 'lanes_mute', { name: r.label })} aria-label={t(off ? 'lanes_unmute' : 'lanes_mute', { name: r.label })} onclick={() => toggleMute(r.track!)}>{off ? '🔇' : '🔊'}</button>
            {/if}
            <span>{r.label}</span>
          </div>
        {/each}
      </div>
      <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
      <svg bind:this={svg} width={plotW} {height} onpointermove={onMove} onpointerleave={() => ((hot = null), (pointer = null))} onpointerdown={onDown} onclick={onClick} onwheel={onWheel} aria-hidden="true">
        {#each rows as r, i (r.key)}<rect class="lane" class:odd={i % 2} x="0" y={rowY(i)} width={plotW} height={LANE_H} />{/each}
        {#each tickList as tk (tk.t)}
          <line class="tick" class:major={tk.major} x1={x(tk.t)} x2={x(tk.t)} y1={AXIS_H - 5} y2={height} />
          {#if x(tk.t) < plotW - 34}<text class="ticklabel" class:major={tk.major} x={x(tk.t) + 3} y={AXIS_H - 8}>{elapsed(tk.t, span < 600)}</text>{/if}
        {/each}
        <rect class="outside" x="0" y={AXIS_H} width={Math.max(0, x(0))} height={height - AXIS_H} />
        <rect class="outside" x={Math.min(plotW, x(data.duration_s))} y={AXIS_H} width={Math.max(0, plotW - x(data.duration_s))} height={height - AXIS_H} />
        {#each speech as s (s.track)}<path class="speech" class:off={muted.has(s.track)} d={s.d} />{/each}
        {#each paths as p (p.lane)}
          <path class="win {p.lane}" d={p.win} />
          <path class="s1" d={p.s1} />
          <path class="s2" d={p.s2} />
          <path class="fail" d={p.fail} />
          <path class="s3 {p.lane}" d={p.s3} />
          <path class="undone" d={p.undone} />
        {/each}
        <path class="save" d={saveMarks.snap} />
        <path class="save log" d={saveMarks.log} />
        <path class="save undone" d={saveMarks.undone} />
        {#if focused && focused.t >= dom[0] && focused.t <= dom[1]}
          <rect class="focus" x={x(focused.t) - 6} y={rowY(focused.row) + 1} width="12" height={LANE_H - 2} rx="3" />
        {/if}
        {#if cursor != null && cursor >= dom[0] && cursor <= dom[1]}
          <line class="cursor" x1={x(cursor)} x2={x(cursor)} y1={AXIS_H - 4} y2={height} />
        {/if}
      </svg>
      {#if tip}
        <div class="tip" style:left="{tip.left}px" style:top="{tip.top}px">
          <strong>{tip.title}</strong>
          {#each tip.lines as l, i (i)}<span>{l}</span>{/each}
        </div>
      {/if}
      <div class="sr" aria-live="polite">{announce}</div>
    </div>
    <p class="muted small pad hint">
      {t('lanes_hint')}
      {#if !data.recording}· {t('lanes_no_recording')}{:else if !data.speech.length}· {t('lanes_no_transcript')}{/if}
      {#if !data.has_log}· {t('lanes_no_log')}{/if}
    </p>
    {#if inspecting != null}
      <InstantPanel {sessionId} at={inspecting} iso={new Date(startMs + inspecting * 1000).toISOString()} when={(tt) => `${elapsed(tt, true)} · ${clock(tt, true)}`} canPlay={!!data.recording && model.speech.length > 0} onplay={playFrom} oninspect={inspectEvent} onclose={() => void closeInspector()} />
    {/if}
  {/if}
</section>

<style>
  .lanes {
    padding: 14px 0 8px;
  }
  .head,
  .bar {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 10px;
    padding: 0 16px;
  }
  .head {
    justify-content: space-between;
  }
  .head h2 {
    display: flex;
    align-items: baseline;
    gap: 10px;
    margin: 0;
  }
  .when {
    font-size: 13px;
    font-weight: 400;
  }
  .actions {
    display: flex;
    gap: 8px;
  }
  .bar {
    margin: 10px 0 8px;
  }
  .grow {
    flex: 1;
  }
  .time {
    font-variant-numeric: tabular-nums;
    font-size: 13px;
  }
  .pad {
    padding: 0 16px;
  }
  .hint {
    margin: 8px 0 0;
  }
  .plot {
    position: relative;
    display: flex;
    border-top: 1px solid var(--line);
    border-bottom: 1px solid var(--line);
    user-select: none;
    outline: none;
  }
  .plot:focus-visible {
    box-shadow: inset 0 0 0 2px var(--gold);
  }
  .labels {
    flex: none;
    border-right: 1px solid var(--line);
    font-size: 12px;
    color: var(--muted);
  }
  .lab {
    display: flex;
    align-items: center;
    gap: 4px;
    padding: 0 10px;
    white-space: nowrap;
    overflow: hidden;
  }
  .lab.speech {
    color: var(--text);
    padding-left: 4px;
  }
  .mute {
    border: none;
    background: none;
    padding: 0 2px;
    font-size: 12px;
    cursor: pointer;
  }
  .mute.off {
    opacity: 0.5;
  }
  svg {
    display: block;
    cursor: grab;
    touch-action: none;
  }
  .lane {
    fill: transparent;
  }
  .lane.odd {
    fill: var(--line-soft);
    opacity: 0.5;
  }
  .outside {
    fill: var(--track);
    opacity: 0.6;
  }
  .tick {
    stroke: var(--line-soft);
  }
  .tick.major {
    stroke: var(--line);
  }
  .ticklabel {
    fill: var(--muted);
    font-size: 11px;
  }
  .ticklabel.major {
    fill: var(--text);
    font-weight: 600;
  }
  .speech {
    fill: var(--good);
    opacity: 0.6;
  }
  .speech.off {
    opacity: 0.25;
  }
  .win {
    fill: var(--selected);
    stroke: var(--line);
    stroke-width: 0.5;
  }
  .win.combat {
    fill: var(--bad-bg);
    stroke: var(--bad);
  }
  .s1 {
    fill: var(--muted);
    opacity: 0.6;
  }
  .s2 {
    fill: var(--text);
  }
  .s3 {
    fill: var(--gold);
  }
  .s3.highlight {
    fill: var(--highlight);
  }
  .fail {
    fill: var(--bad);
  }
  .undone {
    fill: var(--muted);
    opacity: 0.35;
  }
  .save {
    fill: var(--gold);
    stroke: var(--card);
  }
  .save.log {
    fill: var(--card);
    stroke: var(--gold);
    stroke-width: 1.5;
  }
  .save.undone {
    fill: none;
    stroke: var(--muted);
    stroke-dasharray: 2 2;
  }
  .focus {
    fill: none;
    stroke: var(--gold-strong);
    stroke-width: 2;
  }
  .cursor {
    stroke: var(--gold-strong);
    stroke-width: 1.5;
  }
  .tip {
    position: absolute;
    transform: translateX(-50%);
    z-index: 2;
    display: flex;
    flex-direction: column;
    gap: 2px;
    max-width: 420px;
    pointer-events: none;
    background: var(--sidebar);
    border: 1px solid var(--line);
    border-radius: 6px;
    padding: 6px 9px;
    font-size: 12px;
  }
  .sr {
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip-path: inset(50%);
  }
</style>
