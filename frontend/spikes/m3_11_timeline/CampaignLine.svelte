<script lang="ts">
  // The campaign level of M3-12: one line of compressed real time (about a month in view),
  // sessions as bars, saves as diamonds and the most salient events (salience 3) as circles.
  // Buttons shift the window into the past or the future; every mark is placed on the same
  // scale, so everything moves together. Hover or keyboard focus highlights a mark and opens a
  // bubble with its details; a click (or Enter) opens the session's lanes (SessionLanes).
  import { scaleLinear } from 'd3-scale'
  import { flushSync, onMount } from 'svelte'
  import { GAME_DAY_S } from './axis'
  import { rendered } from './bench'
  import type { Campaign } from './data'
  import { KIND_LABEL, type Model } from './model'

  let {
    campaign,
    model,
    selected = null,
    onopen,
    onready,
  }: { campaign: Campaign; model: Model; selected?: number | null; onopen?: (i: number) => void; onready?: (ms: number) => void } = $props()
  const t0 = performance.now()

  const DAY = 24 * 3600_000
  const real = $derived(model.axis.mode === 'real')
  // window length and steps, in the axis' clock (real ms or game ms)
  const LEN = $derived(real ? 30 * DAY : 8 * GAME_DAY_S * 1000)
  const STEP = $derived(real ? 7 * DAY : 2 * GAME_DAY_S * 1000)
  const PAD = 24
  const H = 150
  const LINE_Y = 92
  const BAR_H = 26

  let width = $state(1200)
  let svg: SVGSVGElement
  // the visible window in u, animated between positions
  let win = $state<[number, number]>([0, 1])
  let clockStart = $state(0) // start of the window in clock units (target of the last move)

  const x = $derived(scaleLinear().domain(win).range([PAD, width - PAD]))
  const inView = (u0: number, u1 = u0): boolean => u1 >= win[0] - (win[1] - win[0]) * 0.05 && u0 <= win[1] + (win[1] - win[0]) * 0.05

  // items: every mark, in u order, for keyboard navigation
  type Item = { type: 'session' | 'save' | 'event'; i: number; u: number; session: number }
  const items = $derived(
    [
      ...model.sessions.map((s, i): Item => ({ type: 'session', i, u: s.u0, session: i })),
      ...model.snapshots.map((s, i): Item => ({ type: 'save', i, u: s.u, session: s.session })),
      ...model.key.map((k, i): Item => ({ type: 'event', i, u: k.u, session: k.session })),
    ].sort((a, b) => a.u - b.u || (a.type === 'session' ? -1 : 1)),
  )
  let hot = $state<Item | null>(null)
  let announce = $state('')

  // window moves ---------------------------------------------------------------------------------
  let anim = 0
  function moveTo(clock: number, animate = true): void {
    clock = Math.max(earliest(), Math.min(latest(), clock)) // never shift past the campaign's ends
    clockStart = clock
    const target: [number, number] = [model.axis.uOfClock(clock), model.axis.uOfClock(clock + LEN)]
    cancelAnimationFrame(anim)
    if (!animate) return void (win = target)
    const from = win
    const start = performance.now()
    const ease = (t: number): number => 1 - Math.pow(1 - t, 3)
    const step = (now: number): void => {
      const t = Math.min(1, (now - start) / 380)
      const e = ease(t)
      win = [from[0] + (target[0] - from[0]) * e, from[1] + (target[1] - from[1]) * e]
      if (t < 1) anim = requestAnimationFrame(step)
    }
    anim = requestAnimationFrame(step)
  }
  const shift = (d: number): void => moveTo(clockStart + d)
  const latest = (): number => {
    const s = campaign.sessions.at(-1)!
    return model.axis.clock(s.end, s.game_to) - LEN + (real ? DAY : 1800_000)
  }
  const earliest = (): number => {
    const s = campaign.sessions[0]
    return model.axis.clock(s.start, s.game_from) - (real ? DAY : 1800_000)
  }
  const atStart = $derived(clockStart <= earliest() + 1000)
  const atEnd = $derived(clockStart >= latest() - 1000)

  export function setWindow(u0: number, u1: number): void {
    cancelAnimationFrame(anim)
    win = [u0, u1]
  }
  export function flush(): void {
    flushSync()
  }

  // labels -------------------------------------------------------------------------------------
  const dfmt = (t: number, opts: Intl.DateTimeFormatOptions): string => new Date(t).toLocaleString('en', opts)
  const day = (t: number): string => dfmt(t, { weekday: 'short', day: 'numeric', month: 'short' })
  const hm = (t: number): string => dfmt(t, { hour: '2-digit', minute: '2-digit', hour12: false })
  const rangeLabel = $derived.by(() => {
    if (!real) return `${model.axis.label(clockStart, true)} – ${model.axis.label(clockStart + LEN, true)}`
    const f: Intl.DateTimeFormatOptions = { day: 'numeric', month: 'short', year: 'numeric' }
    return `${dfmt(clockStart, f)} – ${dfmt(clockStart + LEN, f)}`
  })
  function details(it: Item): { title: string; lines: string[] } {
    if (it.type === 'session') {
      const s = campaign.sessions[it.i]
      const mins = Math.round((s.end - s.start) / 60_000)
      const saves = model.snapshots.filter((x) => x.session === it.i)
      const key = model.key.filter((k) => k.session === it.i).length
      const days = saves.length ? `game days ${saves[0].game_day}–${saves.at(-1)!.game_day}` : ''
      return {
        title: `Session ${s.number}`,
        lines: [`${day(s.start)}, ${hm(s.start)}–${hm(s.end)} (${Math.floor(mins / 60)} h ${mins % 60} min)`, [`${saves.length} saves`, `${key} key events`, days].filter(Boolean).join(' · ')],
      }
    }
    const s = campaign.sessions[it.session]
    if (it.type === 'save') {
      const snap = model.snapshots[it.i]
      return { title: 'Save', lines: [`${day(snap.at)}, ${hm(snap.at)}`, `Game day ${snap.game_day} · Session ${s.number}`] }
    }
    const ev = model.key[it.i].ev
    return { title: KIND_LABEL[ev.kind] ?? ev.kind, lines: [`${day(ev.at)}, ${hm(ev.at)}`, `Game day ${ev.game_day} · Session ${s.number}`] }
  }
  // bubbles: events above the line; sessions and saves below, so the session's label stays visible
  const tip = $derived(hot ? { ...details(hot), x: x(hot.type === 'session' ? (model.sessions[hot.i].u0 + model.sessions[hot.i].u1) / 2 : hot.u), up: hot.type === 'event' } : null)
  const same = (a: Item | null, type: Item['type'], i: number): boolean => !!a && a.type === type && a.i === i

  // pointer: drag pans, wheel pans --------------------------------------------------------------------
  let drag: { x: number; win: [number, number]; moved: boolean } | null = null
  function down(e: PointerEvent): void {
    drag = { x: e.clientX, win, moved: false }
  }
  function move(e: PointerEvent): void {
    if (!drag) return
    const du = ((e.clientX - drag.x) / (width - 2 * PAD)) * (drag.win[1] - drag.win[0])
    if (!drag.moved && Math.abs(e.clientX - drag.x) > 3) {
      drag.moved = true // capture only once it is a drag, so clicks still reach the marks
      svg.setPointerCapture(e.pointerId)
    }
    if (!drag.moved) return
    setWindow(drag.win[0] - du, drag.win[1] - du)
  }
  function up(): void {
    if (drag?.moved) moveTo(clockAtU(win[0])) // settles back inside the campaign if dragged past an end
    drag = null
  }
  function wheel(e: WheelEvent): void {
    e.preventDefault()
    const d = (e.deltaX || e.deltaY) / (width - 2 * PAD)
    const du = d * (win[1] - win[0])
    const c = Math.max(earliest(), Math.min(latest(), clockAtU(win[0] + du)))
    clockStart = c
    setWindow(model.axis.uOfClock(c), model.axis.uOfClock(c + LEN))
  }
  // inverse of uOfClock, by bisection (monotonic): used after a drag to keep the buttons in step
  function clockAtU(u: number): number {
    let lo = earliest() - 400 * DAY
    let hi = latest() + 400 * DAY + LEN
    for (let k = 0; k < 60; k++) {
      const mid = (lo + hi) / 2
      if (model.axis.uOfClock(mid) < u) lo = mid
      else hi = mid
    }
    return lo
  }

  // keyboard ---------------------------------------------------------------------------------------
  function focusItem(it: Item): void {
    hot = it
    const u = it.type === 'session' ? model.sessions[it.i].u0 : it.u
    if (u < win[0] || u > win[1]) moveTo(clockAtU(u - (win[1] - win[0]) * 0.3))
    const d = details(it)
    announce = `${d.title}. ${d.lines.join('. ')}`
  }
  function onKey(e: KeyboardEvent): void {
    // the focused mark counts only while it is in view: after a shift, arrows restart from the window
    const idx = hot && inView(hot.u) ? items.findIndex((it) => it.type === hot!.type && it.i === hot!.i) : -1
    const firstVisible = (): number => Math.max(0, items.findIndex((it) => it.u >= win[0]))
    const k: Record<string, () => void> = {
      ArrowRight: () => focusItem(items[idx < 0 ? firstVisible() : Math.min(items.length - 1, idx + 1)]),
      ArrowLeft: () => focusItem(items[idx < 0 ? firstVisible() : Math.max(0, idx - 1)]),
      // sessions only
      ArrowDown: () => focusItem(items.find((it, j) => j > idx && it.type === 'session') ?? items[idx]),
      ArrowUp: () => focusItem(items.findLast((it, j) => j < idx && it.type === 'session') ?? items[idx]),
      PageDown: () => shift(e.shiftKey ? LEN : STEP),
      PageUp: () => shift(e.shiftKey ? -LEN : -STEP),
      Home: () => moveTo(earliest()),
      End: () => moveTo(latest()),
      Enter: () => hot && onopen?.(hot.session),
      Escape: () => (hot = null),
    }
    if (k[e.key]) {
      e.preventDefault()
      k[e.key]()
    }
  }

  onMount(() => {
    moveTo(latest(), false)
    onready?.(rendered({ flush }, svg, t0))
  })
</script>

<div class="campaign">
  <div class="bar">
    <div class="nav">
      <button disabled={atStart} onclick={() => shift(-LEN)} title={real ? 'Back one month' : 'Back 8 game days'}>«</button>
      <button disabled={atStart} onclick={() => shift(-STEP)} title={real ? 'Back one week' : 'Back 2 game days'}>‹</button>
      <button disabled={atEnd} onclick={() => moveTo(latest())}>Latest</button>
      <button disabled={atEnd} onclick={() => shift(STEP)} title={real ? 'Forward one week' : 'Forward 2 game days'}>›</button>
      <button disabled={atEnd} onclick={() => shift(LEN)} title={real ? 'Forward one month' : 'Forward 8 game days'}>»</button>
    </div>
    <span class="range">{rangeLabel}</span>
  </div>
  <!-- svelte-ignore a11y_no_noninteractive_tabindex, a11y_no_noninteractive_element_interactions -->
  <div
    class="plot"
    bind:clientWidth={width}
    role="application"
    aria-roledescription="campaign timeline"
    aria-label="Campaign timeline. Left and right arrows move between sessions, saves and key events, up and down between sessions, Page Up and Page Down shift by a week (with Shift, a month), Enter opens the session."
    tabindex="0"
    onkeydown={onKey}
  >
    <svg bind:this={svg} {width} height={H} onpointerdown={down} onpointermove={move} onpointerup={up} onwheel={wheel} aria-hidden="true">
      <line class="axis" x1={PAD} x2={width - PAD} y1={LINE_Y} y2={LINE_Y} />
      {#each model.axis.gaps as g (g.u0)}
        {#if inView(g.u0, g.u1)}
          <line class="gapline" x1={x(g.u0)} x2={x(g.u1)} y1={LINE_Y} y2={LINE_Y} />
          {#if real && x(g.u1) - x(g.u0) > 34}
            <text class="gaplabel" x={(x(g.u0) + x(g.u1)) / 2} y={LINE_Y + 30}>+{Math.round((g.to - g.from) / DAY)} d</text>
          {/if}
        {/if}
      {/each}
      {#each model.sessions as s, i (s.id)}
        {#if inView(s.u0, s.u1)}
          {@const src = campaign.sessions[i]}
          <g
            class="session"
            class:hot={same(hot, 'session', i) || hot?.session === i}
            class:selected={selected === i}
            onpointerenter={() => (hot = { type: 'session', i, u: s.u0, session: i })}
            onpointerleave={() => (hot = null)}
            onclick={() => onopen?.(i)}
            role="presentation"
          >
            <rect x={x(s.u0)} y={LINE_Y - BAR_H / 2} width={Math.max(3, x(s.u1) - x(s.u0))} height={BAR_H} rx="6" />
            {#if x(s.u1) - x(s.u0) > 40}
              <text class="num" x={x(s.u0) + 2} y={LINE_Y - BAR_H / 2 - 22}>S{String(s.number).padStart(2, '0')}</text>
              <text class="date" x={x(s.u0) + 2} y={LINE_Y - BAR_H / 2 - 8}>{real ? day(src.start) : model.axis.label(src.game_from * 1000, true)}</text>
            {/if}
          </g>
        {/if}
      {/each}
      {#each model.key as k, i (k.ev.id)}
        {#if inView(k.u)}
          <circle
            class="key {k.ev.kind.split('.')[0]}"
            class:hot={same(hot, 'event', i)}
            cx={x(k.u)}
            cy={LINE_Y - BAR_H / 2}
            r={same(hot, 'event', i) ? 7 : 5}
            onpointerenter={() => (hot = { type: 'event', i, u: k.u, session: k.session })}
            onpointerleave={() => (hot = null)}
            onclick={() => onopen?.(k.session)}
            role="presentation"
          />
        {/if}
      {/each}
      {#each model.snapshots as s, i (s.id)}
        {#if inView(s.u)}
          {@const r = same(hot, 'save', i) ? 8 : 6}
          <path
            class="save"
            class:hot={same(hot, 'save', i)}
            d="M{x(s.u)} {LINE_Y + BAR_H / 2 - r}l{r} {r}l{-r} {r}l{-r} {-r}Z"
            onpointerenter={() => (hot = { type: 'save', i, u: s.u, session: s.session })}
            onpointerleave={() => (hot = null)}
            onclick={() => onopen?.(s.session)}
            role="presentation"
          />
        {/if}
      {/each}
    </svg>
    {#if tip}
      <div class="tip" class:below={!tip.up} style:left="{tip.x}px" style:top="{tip.up ? LINE_Y - BAR_H / 2 - 12 : LINE_Y + BAR_H / 2 + 12}px">
        <strong>{tip.title}</strong>
        {#each tip.lines as l (l)}<span>{l}</span>{/each}
      </div>
    {/if}
    <div class="sr" aria-live="polite">{announce}</div>
  </div>
  <div class="legend" aria-hidden="true">
    <span><i class="lg-session"></i>session</span><span><i class="lg-save"></i>save</span><span><i class="lg-quest"></i>quest</span><span><i class="lg-level"></i>level up</span><span><i class="lg-death"></i>death</span>
  </div>
</div>

<style>
  .campaign {
    border: 1px solid var(--line);
    border-radius: var(--radius);
    background: var(--card);
    padding: 10px 0 8px;
  }
  .bar {
    display: flex;
    align-items: center;
    gap: 14px;
    padding: 0 16px;
  }
  .nav {
    display: flex;
    gap: 4px;
  }
  .nav button {
    min-width: 34px;
    height: 30px;
    border: 1px solid var(--line);
    border-radius: var(--radius);
    background: var(--bg);
    color: var(--text);
    cursor: pointer;
  }
  .nav button:disabled {
    opacity: 0.4;
    cursor: default;
  }
  .nav button:hover:not(:disabled) {
    background: var(--hover);
  }
  .range {
    font-family: var(--font-title);
    color: var(--text);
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
    touch-action: none;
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
    transition: fill 0.12s;
  }
  .session.hot rect {
    fill-opacity: 0.34;
    stroke: var(--gold-strong);
    stroke-width: 2;
  }
  .session.selected rect {
    stroke-width: 3;
    stroke: var(--gold-strong);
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
  .key {
    stroke: var(--card);
    stroke-width: 1.5;
    cursor: pointer;
  }
  .key.quest {
    fill: var(--gold);
  }
  .key.level {
    fill: var(--good);
  }
  .key.death {
    fill: var(--bad);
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
    white-space: nowrap;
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
  .legend {
    display: flex;
    gap: 16px;
    padding: 0 16px;
    font-size: 11px;
    color: var(--muted);
  }
  .legend i {
    display: inline-block;
    width: 10px;
    height: 10px;
    margin-right: 5px;
    vertical-align: -1px;
    border-radius: 50%;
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
  }
  .lg-quest {
    background: var(--gold);
  }
  .lg-level {
    background: var(--good);
  }
  .lg-death {
    background: var(--bad);
  }
  .sr {
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip-path: inset(50%);
  }
</style>
