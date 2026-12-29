<script lang="ts">
  // The campaign line (M3-12, ADR-015): one line of compressed real time (about a month in view)
  // or of game time. Sessions are bars, saves diamonds, events circles (salience 3 by default,
  // 2 and 3 on request); events of an attempt undone by a reload hang above the line on a dashed
  // branch. Buttons, drag and the horizontal wheel (or Shift + wheel: the page keeps the vertical
  // one) slide the window; it stops at the campaign's ends. Hover or keyboard focus highlights a
  // mark and opens a bubble; a click or Enter opens the session's lanes below (M3-13), at the event
  // for an event, or the save's snapshot.
  import { scaleLinear } from 'd3-scale'
  import { onMount } from 'svelte'
  import { api, call } from '../api/client'
  import { cid } from '../campaign.svelte'
  import { highlights, TAGS, type Tag } from '../highlights.svelte'
  import { i18n, t } from '../i18n.svelte'
  import { href } from '../router.svelte'
  import { DAY, HOUR, type AxisMode } from '../timeline/axis'
  import { buildModel, eventText, GROUPS, groupOf, type Atlas, type Filters, type Group } from '../timeline/model'

  // selected: the session whose lanes are open; onselect opens a session's lanes, at a second from its start
  let { selected = null, onselect }: { selected?: string | null; onselect?: (sessionId: string, at?: number) => void } = $props()

  let atlas = $state<Atlas | null>(null)
  let failed = $state(false)
  let mode = $state<AxisMode>('real')
  let salience = $state<2 | 3>(3)
  let groups = $state(new Set(Object.keys(GROUPS) as Group[]))
  let tags = $state(new Set<Tag>(TAGS))
  let undone = $state(true)
  const filters = $derived<Filters>({ groups, tags, salience, undone })
  const model = $derived(atlas && atlas.sessions.length + atlas.snapshots.length ? buildModel(atlas, mode, filters) : null)

  const real = $derived(mode === 'real')
  // window length and steps, on the axis' clock (real ms or game ms)
  const LEN = $derived(real ? 30 * DAY : 8 * (model?.gameDay ?? HOUR)) // a month, or 8 game days (ADR-015)
  const STEP = $derived(real ? 7 * DAY : 2 * (model?.gameDay ?? HOUR))
  const PAD = 28
  const H = 168
  const LINE_Y = 104
  const BAR_H = 26
  const BRANCH_Y = LINE_Y - BAR_H / 2 - 30

  let width = $state(900)
  let svg = $state<SVGSVGElement>()
  let win = $state<[number, number]>([0, 1]) // the visible window in u, animated between positions
  let clockStart = $state(0) // start of the window on the clock (target of the last move)

  const x = $derived(scaleLinear().domain(win).range([PAD, width - PAD]))
  const inView = (u0: number, u1 = u0): boolean => u1 >= win[0] - (win[1] - win[0]) * 0.05 && u0 <= win[1] + (win[1] - win[0]) * 0.05

  type Item = { type: 'session' | 'save' | 'event'; i: number; u: number; session: number }
  const items = $derived(
    model
      ? [
          ...model.sessions.map((s, i): Item => ({ type: 'session', i, u: s.u0, session: i })),
          ...model.saves.map((s, i): Item => ({ type: 'save', i, u: s.u, session: s.session })),
          ...model.events.map((e, i): Item => ({ type: 'event', i, u: e.u, session: e.session })),
        ].sort((a, b) => a.u - b.u || (a.type === 'session' ? -1 : 1))
      : [],
  )
  let hot = $state<Item | null>(null)
  let announce = $state('')

  async function load(): Promise<void> {
    try {
      atlas = await call(api.GET('/api/campaigns/{campaign}/events/timeline', { params: { path: { campaign: cid() } } }))
    } catch {
      failed = true
    }
  }

  // window moves -----------------------------------------------------------------------------------
  const margin = $derived(real ? DAY : HOUR / 2)
  const earliest = (): number => (model ? model.first - margin : 0)
  const latest = (): number => (model ? Math.max(earliest(), model.last - LEN + margin) : 0)
  let anim = 0
  function moveTo(clock: number, animate = true): void {
    if (!model) return
    clock = Math.max(earliest(), Math.min(latest(), clock)) // never past the campaign's ends
    clockStart = clock
    const target: [number, number] = [model.axis.u(clock), model.axis.u(clock + LEN)]
    cancelAnimationFrame(anim)
    if (!animate || matchMedia('(prefers-reduced-motion: reduce)').matches) return void (win = target)
    const from = win
    const start = performance.now()
    const step = (now: number): void => {
      const k = Math.min(1, (now - start) / 380)
      const e = 1 - Math.pow(1 - k, 3)
      win = [from[0] + (target[0] - from[0]) * e, from[1] + (target[1] - from[1]) * e]
      if (k < 1) anim = requestAnimationFrame(step)
    }
    anim = requestAnimationFrame(step)
  }
  const shift = (d: number): void => moveTo(clockStart + d)
  const atStart = $derived(clockStart <= earliest() + 1000)
  const atEnd = $derived(clockStart >= latest() - 1000)

  // a new model (axis or filters) keeps the window on the same clock; the first one shows the latest
  let shown: AxisMode | null = null
  $effect(() => {
    if (!model) return
    if (shown === mode) {
      win = [model.axis.u(clockStart), model.axis.u(clockStart + LEN)]
      return
    }
    shown = mode
    hot = null
    // the selected session, else the latest
    const sel = model.sessions.find((p) => p.s.session_id === selected)
    moveTo(sel ? model.axis.t((sel.u0 + sel.u1) / 2) - LEN / 2 : latest(), false)
  })

  // labels ------------------------------------------------------------------------------------------
  const fmt = (ms: number, o: Intl.DateTimeFormatOptions): string => new Date(ms).toLocaleString(i18n.locale, o)
  const day = (ms: number): string => fmt(ms, { weekday: 'short', day: 'numeric', month: 'short' })
  const hm = (ms: number): string => fmt(ms, { hour: '2-digit', minute: '2-digit' })
  const gameClock = (ms: number): string => `${Math.floor(ms / HOUR)}:${String(Math.floor((ms % HOUR) / 60_000)).padStart(2, '0')}`
  const rangeLabel = $derived.by(() => {
    if (!real) return t('timeline_range_game', { from: gameClock(clockStart), to: gameClock(clockStart + LEN) })
    const o: Intl.DateTimeFormatOptions = { day: 'numeric', month: 'short', year: 'numeric' }
    return `${fmt(clockStart, o)} – ${fmt(clockStart + LEN, o)}`
  })
  const sessionName = (i: number): string => (model && i >= 0 ? t('timeline_session', { number: model.sessions[i].s.number }) : t('timeline_outside'))
  function when(at: string, quality: string, from?: string | null): string {
    const ms = Date.parse(at)
    if (quality === 'window' && from) return t('timeline_window', { from: `${day(Date.parse(from))}, ${hm(Date.parse(from))}`, to: `${day(ms)}, ${hm(ms)}` })
    const text = `${day(ms)}, ${hm(ms)}`
    return quality === 'estimated' ? t('timeline_estimated', { time: text }) : text
  }
  function details(it: Item): { title: string; lines: string[] } {
    if (!model || !atlas) return { title: '', lines: [] }
    if (it.type === 'session') {
      const s = model.sessions[it.i].s
      const a = Date.parse(s.start)
      const mins = Math.round((Date.parse(s.end) - a) / 60_000)
      const key = model.events.filter((e) => e.session === it.i && e.ev.salience === 3).length
      const times = s.nominal ? t('timeline_session_nominal', { day: day(a) }) : t('timeline_session_times', { day: day(a), from: hm(a), to: hm(Date.parse(s.end)), hours: Math.floor(mins / 60), minutes: mins % 60 })
      const [d0, d1] = s.game_days ?? [null, null]
      const days = d0 == null ? '' : d0 === d1 ? t('timeline_game_day', { day: d0 }) : t('timeline_game_days', { from: d0, to: d1 })
      const counts = t('timeline_session_counts', { saves: s.snapshots.length, events: key })
      return { title: s.label ? `${sessionName(it.i)} · ${s.label}` : sessionName(it.i), lines: [times, [counts, days].filter(Boolean).join(' · ')] }
    }
    if (it.type === 'save') {
      const x = model.saves[it.i].x
      const game = [x.game_day != null ? t('timeline_game_day', { day: x.game_day }) : '', x.party_level != null ? t('timeline_party_level', { level: x.party_level }) : '']
      return { title: x.label ? `${t('timeline_save')} · ${x.label}` : t('timeline_save'), lines: [when(x.at, 'exact'), [...game, sessionName(it.session)].filter(Boolean).join(' · ')] }
    }
    const ev = model.events[it.i].ev
    const lines = [when(ev.at, ev.time_quality, ev.at_from), [ev.game_day != null ? t('timeline_game_day', { day: ev.game_day }) : '', sessionName(it.session)].filter(Boolean).join(' · ')]
    if (typeof ev.data.text === 'string' && ev.data.text) lines.unshift(ev.data.text)
    if (ev.undone) lines.push(t('timeline_undone_note'))
    return { title: eventText(ev, atlas.quest_titles), lines }
  }
  const centre = (it: Item): number => (model && it.type === 'session' ? (model.sessions[it.i].u0 + model.sessions[it.i].u1) / 2 : it.u)
  // events' bubbles above the line, sessions' and saves' below, so the session's label stays visible
  const tip = $derived(hot && model ? { ...details(hot), x: Math.max(PAD + 90, Math.min(width - PAD - 90, x(centre(hot)))), up: hot.type === 'event' } : null)
  const same = (a: Item | null, type: Item['type'], i: number): boolean => !!a && a.type === type && a.i === i
  function open(it: Item): void {
    if (!model) return
    if (it.type === 'save') return void (location.hash = href('snapshots', model.saves[it.i].x.snapshot_id))
    if (it.session < 0) return
    const s = model.sessions[it.session].s
    const at = it.type === 'event' ? Math.max(0, (Date.parse(model.events[it.i].ev.at) - Date.parse(s.start)) / 1000) : undefined
    if (onselect) onselect(s.session_id, at)
    else location.hash = href('sessions', s.session_id)
  }

  // pointer: drag and wheel slide the window -------------------------------------------------------
  let drag: { x: number; win: [number, number]; moved: boolean } | null = null
  function down(e: PointerEvent): void {
    drag = { x: e.clientX, win, moved: false }
  }
  function move(e: PointerEvent): void {
    if (!drag || !svg) return
    if (!drag.moved && Math.abs(e.clientX - drag.x) > 3) {
      drag.moved = true // capture only once it is a drag, so clicks still reach the marks
      svg.setPointerCapture(e.pointerId)
      hot = null
    }
    if (!drag.moved) return
    const du = ((e.clientX - drag.x) / (width - 2 * PAD)) * (drag.win[1] - drag.win[0])
    cancelAnimationFrame(anim)
    win = [drag.win[0] - du, drag.win[1] - du]
  }
  function up(): void {
    if (drag?.moved && model) moveTo(model.axis.t(win[0])) // settles back inside the campaign
    drag = null
  }
  function wheel(e: WheelEvent): void {
    // the page scrolls with the vertical wheel; the line takes the horizontal one, or Shift + wheel
    const d = Math.abs(e.deltaX) > Math.abs(e.deltaY) ? e.deltaX : e.shiftKey ? e.deltaY : 0
    if (!d || !model) return
    e.preventDefault()
    const c = Math.max(earliest(), Math.min(latest(), model.axis.t(win[0] + (d / (width - 2 * PAD)) * (win[1] - win[0]))))
    cancelAnimationFrame(anim)
    clockStart = c
    win = [model.axis.u(c), model.axis.u(c + LEN)]
  }

  // keyboard -------------------------------------------------------------------------------------------
  function focusItem(it: Item | undefined): void {
    if (!it || !model) return
    hot = it
    if (it.u < win[0] || it.u > win[1]) moveTo(model.axis.t(it.u - (win[1] - win[0]) * 0.3))
    const d = details(it)
    announce = `${d.title}. ${d.lines.join('. ')}`
  }
  function onKey(e: KeyboardEvent): void {
    // the focused mark counts only while it is in view: after a shift, arrows restart from the window
    const idx = hot && inView(hot.u) ? items.findIndex((it) => it.type === hot!.type && it.i === hot!.i) : -1
    const firstVisible = (): number => Math.max(0, items.findIndex((it) => it.u >= win[0]))
    const keys: Record<string, () => void> = {
      ArrowRight: () => focusItem(items[idx < 0 ? firstVisible() : Math.min(items.length - 1, idx + 1)]),
      ArrowLeft: () => focusItem(items[idx < 0 ? firstVisible() : Math.max(0, idx - 1)]),
      ArrowDown: () => focusItem(items.find((it, j) => j > idx && it.type === 'session') ?? items[idx]),
      ArrowUp: () => focusItem(items.findLast((it, j) => j < idx && it.type === 'session') ?? items[idx]),
      PageDown: () => shift(e.shiftKey ? LEN : STEP),
      PageUp: () => shift(e.shiftKey ? -LEN : -STEP),
      Home: () => moveTo(earliest()),
      End: () => moveTo(latest()),
      Enter: () => hot && open(hot),
      Escape: () => (hot = null),
    }
    if (keys[e.key]) {
      e.preventDefault()
      keys[e.key]()
    }
  }
  function toggle(g: Group): void {
    const next = new Set(groups)
    if (next.has(g)) next.delete(g)
    else next.add(g)
    groups = next
  }

  function toggleTag(tag: Tag): void {
    const next = new Set(tags)
    if (!next.delete(tag)) next.add(tag)
    tags = next
  }
  const hasHighlights = $derived(atlas?.events.some((e) => e.kind === 'highlight') ?? false)
  const disc = (cx: number, cy: number, r: number): string => `M${cx - r} ${cy}a${r} ${r} 0 1 0 ${2 * r} 0a${r} ${r} 0 1 0 ${-2 * r} 0Z`
  /** A five-pointed star: a highlight is told by its shape too, not only by its color. */
  function star(cx: number, cy: number, r: number): string {
    const points = Array.from({ length: 10 }, (_, i) => {
      const a = (Math.PI * i) / 5 - Math.PI / 2
      const d = i % 2 ? r * 0.45 : r
      return `${(cx + d * Math.cos(a)).toFixed(1)} ${(cy + d * Math.sin(a)).toFixed(1)}`
    })
    return `M${points.join('L')}Z`
  }

  // first load, then again when a highlight was kept, changed or removed (M4-09)
  $effect(() => {
    void highlights.changes
    void load()
  })
  onMount(() => () => cancelAnimationFrame(anim))
</script>

<section class="card campaign-line">
  <div class="head">
    <h2>{t('timeline_title')}</h2>
    {#if model}
      <div class="seg" role="group" aria-label={t('timeline_axis')}>
        <button class:on={real} aria-pressed={real} onclick={() => (mode = 'real')}>{t('timeline_axis_real')}</button>
        <button class:on={!real} aria-pressed={!real} disabled={!atlas?.game_time} title={atlas?.game_time ? undefined : t('timeline_axis_game_none')} onclick={() => (mode = 'game')}>{t('timeline_axis_game')}</button>
      </div>
    {/if}
  </div>
  {#if failed}
    <p class="muted">{t('timeline_failed')}</p>
  {:else if atlas && !model}
    <p class="muted">{t('timeline_empty')}</p>
  {:else if model}
    <div class="bar">
      <div class="nav">
        <button disabled={atStart} onclick={() => shift(-LEN)} title={t(real ? 'timeline_back_month' : 'timeline_back_game_far')} aria-label={t(real ? 'timeline_back_month' : 'timeline_back_game_far')}>«</button>
        <button disabled={atStart} onclick={() => shift(-STEP)} title={t(real ? 'timeline_back_week' : 'timeline_back_game')} aria-label={t(real ? 'timeline_back_week' : 'timeline_back_game')}>‹</button>
        <button disabled={atEnd} onclick={() => moveTo(latest())}>{t('timeline_latest')}</button>
        <button disabled={atEnd} onclick={() => shift(STEP)} title={t(real ? 'timeline_forward_week' : 'timeline_forward_game')} aria-label={t(real ? 'timeline_forward_week' : 'timeline_forward_game')}>›</button>
        <button disabled={atEnd} onclick={() => shift(LEN)} title={t(real ? 'timeline_forward_month' : 'timeline_forward_game_far')} aria-label={t(real ? 'timeline_forward_month' : 'timeline_forward_game_far')}>»</button>
      </div>
      <span class="range">{rangeLabel}</span>
    </div>
    <!-- svelte-ignore a11y_no_noninteractive_tabindex, a11y_no_noninteractive_element_interactions -->
    <div class="plot" bind:clientWidth={width} role="application" aria-roledescription={t('timeline_roledescription')} aria-label={t('timeline_aria')} tabindex="0" onkeydown={onKey}>
      <svg bind:this={svg} {width} height={H} onpointerdown={down} onpointermove={move} onpointerup={up} onpointercancel={up} onwheel={wheel} aria-hidden="true">
        <line class="axis" x1={PAD} x2={width - PAD} y1={LINE_Y} y2={LINE_Y} />
        {#each model.axis.gaps as g (g.u0)}
          {#if inView(g.u0, g.u1)}
            <line class="gapline" x1={x(g.u0)} x2={x(g.u1)} y1={LINE_Y} y2={LINE_Y} />
            {#if real && x(g.u1) - x(g.u0) > 34}
              <text class="gaplabel" x={(x(g.u0) + x(g.u1)) / 2} y={LINE_Y + 34}>{t('timeline_gap', { days: Math.round((g.to - g.from) / DAY) })}</text>
            {/if}
          {/if}
        {/each}
        {#each model.sessions as p, i (p.s.session_id)}
          {#if inView(p.u0, p.u1)}
            <!-- svelte-ignore a11y_click_events_have_key_events -->
            <g
              class="session"
              class:hot={same(hot, 'session', i) || hot?.session === i}
              class:selected={p.s.session_id === selected}
              class:nominal={p.s.nominal}
              onpointerenter={() => (hot = { type: 'session', i, u: p.u0, session: i })}
              onpointerleave={() => (hot = null)}
              onclick={() => open({ type: 'session', i, u: p.u0, session: i })}
              role="presentation"
            >
              <rect x={x(p.u0)} y={LINE_Y - BAR_H / 2} width={Math.max(4, x(p.u1) - x(p.u0))} height={BAR_H} rx="6" />
              {#if x(p.u1) - x(p.u0) > 40 || i === model.sessions.length - 1 || x(model.sessions[i + 1]?.u0 ?? Infinity) - x(p.u0) > 70}
                <text class="num" x={x(p.u0) + 2} y={LINE_Y + BAR_H / 2 + 16}>{t('timeline_session_short', { number: String(p.s.number).padStart(2, '0') })}</text>
                <text class="date" x={x(p.u0) + 2} y={LINE_Y + BAR_H / 2 + 30}>{real ? day(Date.parse(p.s.start)) : p.s.game_days ? t('timeline_game_day', { day: p.s.game_days[0] }) : ''}</text>
              {/if}
            </g>
          {/if}
        {/each}
        {#each model.events as e, i (e.ev.id)}
          {#if inView(e.u)}
            {@const cx = x(e.u)}
            {@const cy = e.ev.undone ? BRANCH_Y : e.ev.salience === 3 ? LINE_Y - BAR_H / 2 : LINE_Y}
            {#if e.ev.undone}<line class="branch" x1={cx} x2={cx} y1={LINE_Y - BAR_H / 2} y2={cy} />{/if}
            <!-- svelte-ignore a11y_click_events_have_key_events -->
            <path
              class="key {groupOf(e.ev.kind)}"
              class:minor={e.ev.salience < 3}
              class:undone={e.ev.undone}
              class:hot={same(hot, 'event', i)}
              d={e.ev.kind === 'highlight' ? star(cx, cy, same(hot, 'event', i) ? 11 : 9) : disc(cx, cy, (e.ev.salience === 3 ? 5 : 3.5) + (same(hot, 'event', i) ? 2 : 0))}
              onpointerenter={() => (hot = { type: 'event', i, u: e.u, session: e.session })}
              onpointerleave={() => (hot = null)}
              onclick={() => open({ type: 'event', i, u: e.u, session: e.session })}
              role="presentation"
            />
          {/if}
        {/each}
        {#each model.saves as s, i (s.x.snapshot_id)}
          {#if inView(s.u)}
            {@const r = same(hot, 'save', i) ? 8 : 6}
            <!-- svelte-ignore a11y_click_events_have_key_events -->
            <path
              class="save"
              class:hot={same(hot, 'save', i)}
              d="M{x(s.u)} {LINE_Y + BAR_H / 2 - r}l{r} {r}l{-r} {r}l{-r} {-r}Z"
              onpointerenter={() => (hot = { type: 'save', i, u: s.u, session: s.session })}
              onpointerleave={() => (hot = null)}
              onclick={() => open({ type: 'save', i, u: s.u, session: s.session })}
              role="presentation"
            />
          {/if}
        {/each}
      </svg>
      {#if tip}
        <div class="tip" class:below={!tip.up} style:left="{tip.x}px" style:top="{tip.up ? BRANCH_Y - 10 : LINE_Y + BAR_H / 2 + 14}px">
          <strong>{tip.title}</strong>
          {#each tip.lines as l (l)}<span>{l}</span>{/each}
        </div>
      {/if}
      <div class="sr" aria-live="polite">{announce}</div>
    </div>
    <div class="filters">
      <div class="seg" role="group" aria-label={t('timeline_salience')}>
        <button class:on={salience === 3} aria-pressed={salience === 3} onclick={() => (salience = 3)}>{t('timeline_salience_key')}</button>
        <button class:on={salience === 2} aria-pressed={salience === 2} onclick={() => (salience = 2)}>{t('timeline_salience_all')}</button>
      </div>
      {#each Object.keys(GROUPS) as Group[] as g (g)}
        {@const label = 'timeline_group_' + g}
        <label class="chip"><input type="checkbox" checked={groups.has(g)} onchange={() => toggle(g)} /><i class="dot {g}"></i>{t(label)}</label>
      {/each}
      {#if hasHighlights && groups.has('highlight')}
        <span class="tags" role="group" aria-label={t('timeline_tags')}>
          {t('timeline_tags')}:
          {#each TAGS as tag (tag)}
            {@const label = 'highlight_tag_' + tag}
            <label class="chip"><input type="checkbox" checked={tags.has(tag)} onchange={() => toggleTag(tag)} />{t(label)}</label>
          {/each}
        </span>
      {/if}
      <label class="chip"><input type="checkbox" bind:checked={undone} /><i class="dot undone"></i>{t('timeline_group_undone')}</label>
      <span class="legend" aria-hidden="true"><i class="lg-session"></i>{t('timeline_legend_session')}<i class="lg-save"></i>{t('timeline_legend_save')}</span>
    </div>
  {/if}
</section>

<style>
  .campaign-line {
    padding: 14px 0 10px;
  }
  .head,
  .bar,
  .filters {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 12px;
    padding: 0 16px;
  }
  .head {
    justify-content: space-between;
  }
  h2 {
    margin: 0;
    font-size: 1.05rem;
  }
  .bar {
    margin-top: 8px;
  }
  .nav,
  .seg {
    display: flex;
    gap: 4px;
  }
  .nav button,
  .seg button {
    min-width: 34px;
    height: 30px;
    padding: 0 10px;
    border: 1px solid var(--line);
    border-radius: var(--radius);
    background: var(--bg);
    color: var(--text);
    cursor: pointer;
  }
  .seg button.on {
    background: var(--selected);
    border-color: var(--gold);
  }
  button:disabled {
    opacity: 0.4;
    cursor: default;
  }
  .nav button:hover:not(:disabled),
  .seg button:hover:not(:disabled) {
    background: var(--hover);
  }
  .range {
    font-family: var(--font-title);
  }
  .plot {
    position: relative;
    outline: none;
  }
  .plot:focus-visible {
    box-shadow: inset 0 0 0 2px var(--gold);
  }
  svg {
    display: block;
    cursor: grab;
    touch-action: pan-y;
    user-select: none;
  }
  .axis {
    stroke: var(--line);
    stroke-width: 2;
  }
  .gapline {
    stroke: var(--card);
    stroke-width: 3;
    stroke-dasharray: 2 5;
  }
  .gaplabel {
    fill: var(--muted);
    font-size: 11px;
    text-anchor: middle;
  }
  .session rect {
    fill: var(--gold);
    fill-opacity: 0.18;
    stroke: var(--gold);
    cursor: pointer;
  }
  .session.nominal rect {
    stroke-dasharray: 4 3;
  }
  .session.selected rect {
    fill-opacity: 0.45;
    stroke: var(--gold-strong);
    stroke-width: 2;
  }
  .session.hot rect {
    fill-opacity: 0.34;
    stroke: var(--gold-strong);
    stroke-width: 2;
  }
  .num {
    fill: var(--text);
    font-size: 12px;
    font-weight: 700;
  }
  .date {
    fill: var(--muted);
    font-size: 11px;
  }
  .branch {
    stroke: var(--muted);
    stroke-dasharray: 3 3;
  }
  .key {
    stroke: var(--card);
    stroke-width: 1.5;
    cursor: pointer;
    fill: var(--muted);
  }
  .key.quest,
  .dot.quest {
    fill: var(--gold);
    background: var(--gold);
  }
  .key.highlight,
  .dot.highlight {
    fill: var(--highlight);
    background: var(--highlight);
  }
  .key.level,
  .dot.level {
    fill: var(--good);
    background: var(--good);
  }
  .key.death,
  .dot.death {
    fill: var(--bad);
    background: var(--bad);
  }
  .key.party,
  .dot.party {
    fill: var(--text);
    background: var(--text);
  }
  .dot.combat,
  .dot.rest {
    background: var(--muted);
  }
  .key.undone {
    fill: var(--card);
    stroke: var(--muted);
    stroke-dasharray: 2 2;
  }
  .save {
    fill: var(--text);
    stroke: var(--card);
    stroke-width: 1.5;
    cursor: pointer;
  }
  .key.hot,
  .save.hot {
    stroke: var(--gold-strong);
    stroke-width: 2.5;
    stroke-dasharray: none;
  }
  .tip {
    position: absolute;
    transform: translate(-50%, -100%);
    display: flex;
    flex-direction: column;
    gap: 2px;
    pointer-events: none;
    background: var(--sidebar);
    border: 1px solid var(--gold);
    border-radius: 8px;
    padding: 6px 10px;
    font-size: 12px;
    color: var(--muted);
    width: max-content;
    max-width: 420px;
    box-shadow: 0 4px 14px rgba(0, 0, 0, 0.18);
    z-index: 2;
  }
  .tip.below {
    transform: translate(-50%, 0);
  }
  .tip strong {
    color: var(--text);
    font-size: 13px;
  }
  .filters {
    margin-top: 6px;
    font-size: 12px;
    color: var(--muted);
  }
  .tags {
    display: inline-flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 8px;
  }
  .chip {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    cursor: pointer;
  }
  .dot,
  .legend i {
    display: inline-block;
    width: 10px;
    height: 10px;
    border-radius: 50%;
  }
  .dot.undone {
    border: 1px dashed var(--muted);
  }
  .legend {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    margin-left: auto;
  }
  .lg-session {
    border-radius: 3px !important;
    width: 18px !important;
    background: color-mix(in srgb, var(--gold) 18%, transparent);
    border: 1px solid var(--gold);
  }
  .lg-save {
    background: var(--text);
    border-radius: 0 !important;
    transform: rotate(45deg) scale(0.8);
    margin-left: 8px;
  }
  .sr {
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip-path: inset(50%);
  }
</style>
