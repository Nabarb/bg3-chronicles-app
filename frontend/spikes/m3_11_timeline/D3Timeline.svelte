<script lang="ts">
  // Candidate 1: custom SVG, d3-scale for the x scale and d3-zoom for wheel, drag and pinch.
  // One <path> per lane and style, rebuilt each frame from the visible slice of sorted arrays
  // (binary search): the DOM stays at a few dozen nodes whatever the number of events.
  import { scaleLinear } from 'd3-scale'
  import { select } from 'd3-selection'
  import { zoom, zoomIdentity, type ZoomBehavior, type ZoomTransform } from 'd3-zoom'
  import { flushSync, onMount } from 'svelte'
  import { LINES_SCALE_U, lowerBound, minSalience } from './axis'
  import { rendered } from './bench'
  import { LANES, type Campaign, type LaneId, type TimelineEvent } from './data'
  import { LANE_LABEL, type Mark, type Model } from './model'

  let { campaign, model, onready }: { campaign: Campaign; model: Model; onready?: (ms: number) => void } = $props()
  const t0 = performance.now() // first render: from the component's setup to a complete render

  const LABEL_W = 132
  const AXIS_H = 26
  const BAND_H = 30
  const LANE_H = 30
  const height = AXIS_H + BAND_H + LANES.length * LANE_H + 8
  const MIN = 60_000

  let width = $state(1200)
  let svg: SVGSVGElement
  let transform = $state<ZoomTransform>(zoomIdentity)
  let zoomer: ZoomBehavior<SVGSVGElement, unknown>
  let focused = $state<TimelineEvent | null>(null)
  let announce = $state('')
  let hover = $state<{ x: number; y: number; text: string } | null>(null)

  const plotW = $derived(Math.max(100, width - LABEL_W))
  const base = $derived(scaleLinear().domain([0, model.axis.uMax]).range([0, plotW]))
  const x = $derived(transform.rescaleX(base))
  const dom = $derived(x.domain() as [number, number])
  const span = $derived(dom[1] - dom[0])
  const minSal = $derived(minSalience(span))
  const laneY = (l: LaneId): number => AXIS_H + BAND_H + LANES.indexOf(l) * LANE_H

  // path builders ------------------------------------------------------------------------------
  type Paths = { sal1: string; sal2: string; sal3: string; fail: string; windows: string }
  function lanePaths(marks: Mark[], y: number): Paths {
    const p: Paths = { sal1: '', sal2: '', sal3: '', fail: '', windows: '' }
    const [u0, u1] = dom
    const k = plotW / span
    // windows (combat) can start before u0: look back by the longest fight
    let i = lowerBound(marks, u0 - 20 * MIN, (m) => m.u)
    let lastPx = { sal1: -9, sal2: -9, sal3: -9, fail: -9 }
    for (; i < marks.length && marks[i].u <= u1 + 20 * MIN; i++) {
      const m = marks[i]
      if (m.ev.salience < minSal) continue
      if (m.u0 !== undefined) {
        const a = Math.max(0, (m.u0 - u0) * k)
        const b = Math.min(plotW, (m.u - u0) * k)
        if (b > a) p.windows += `M${a.toFixed(1)} ${y + 6}h${Math.max(1.5, b - a).toFixed(1)}v${LANE_H - 12}h${-Math.max(1.5, b - a).toFixed(1)}Z`
        continue
      }
      if (m.u < u0 || m.u > u1) continue
      const px = Math.round((m.u - u0) * k)
      const cls = m.ev.ok === false ? 'fail' : (`sal${m.ev.salience}` as 'sal1' | 'sal2' | 'sal3')
      if (px === lastPx[cls]) continue // same pixel, same style: drawn once
      lastPx[cls] = px
      const h = m.ev.salience === 3 ? LANE_H - 6 : m.ev.salience === 2 ? LANE_H - 12 : LANE_H - 18
      p[cls] += `M${px} ${y + (LANE_H - h) / 2}h2v${h}h-2Z`
    }
    return p
  }

  function speechPath(player: number, y: number): string {
    const lines = model.speech[player]
    const [u0, u1] = dom
    const k = plotW / span
    let i = lowerBound(lines, u0 - 10_000, (m) => m.u)
    let d = ''
    if (span <= LINES_SCALE_U) {
      for (; i < lines.length && lines[i].u <= u1; i++) {
        const a = Math.max(0, (lines[i].u - u0) * k)
        const w = Math.max(1, Math.min(plotW, (lines[i].u1 - u0) * k) - a)
        d += `M${a.toFixed(1)} ${y + 8}h${w.toFixed(1)}v${LANE_H - 16}h${(-w).toFixed(1)}Z`
      }
      return d
    }
    // density: share of each 4 px bin spent talking
    const BIN = 4
    const bins = new Float32Array(Math.ceil(plotW / BIN) + 1)
    for (; i < lines.length && lines[i].u <= u1; i++) {
      const a = (lines[i].u - u0) * k
      const b = (lines[i].u1 - u0) * k
      if (b < 0) continue
      bins[Math.max(0, Math.floor(a / BIN))] += (b - a) / BIN
    }
    const maxH = LANE_H - 6
    for (let b = 0; b < bins.length; b++) {
      if (!bins[b]) continue
      const h = Math.max(2, Math.min(1, bins[b] * 3) * maxH)
      d += `M${b * BIN} ${y + LANE_H - 3 - h}h${BIN - 1}v${h}h${1 - BIN}Z`
    }
    return d
  }

  const paths = $derived(LANES.filter((l) => !l.startsWith('speech')).map((l) => ({ lane: l, ...lanePaths(model.lanes[l], laneY(l)) })))
  const speech = $derived(model.speech.map((_, p) => speechPath(p, laneY(`speech:${p}` as LaneId))))
  const ticks = $derived(model.axis.ticks(dom[0], dom[1], plotW))
  const diamonds = $derived(
    model.snapshots
      .filter((s) => s.u >= dom[0] && s.u <= dom[1])
      .map((s) => {
        const px = x(s.u)
        const y = AXIS_H + BAND_H / 2
        return `M${px} ${y - 6}l6 6l-6 6l-6 -6Z`
      })
      .join(''),
  )

  // window control -----------------------------------------------------------------------------
  export function setWindow(u0: number, u1: number): void {
    const k = model.axis.uMax / Math.max(MIN, u1 - u0)
    select(svg).call(zoomer.transform, zoomIdentity.scale(k).translate(-base(u0), 0))
  }
  export function flush(): void {
    flushSync()
  }
  const zoomAround = (factor: number, centre = (dom[0] + dom[1]) / 2): void => {
    const s = span / factor
    setWindow(centre - s / 2, centre + s / 2)
  }

  // keyboard (the focusable timeline) ---------------------------------------------------------------
  const fmt = (t: number): string => new Date(t).toLocaleString('en', { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })
  function focusEvent(dir: 1 | -1): void {
    const evs = campaign.events
    const from = focused ? evs.indexOf(focused) : lowerBound(evs, dom[0], (e) => model.axis.toU(e.at, e.game_time_s)) - (dir > 0 ? 1 : 0)
    for (let i = from + dir; i >= 0 && i < evs.length; i += dir) {
      if (evs[i].salience >= minSal && !evs[i].lane.startsWith('speech')) {
        focused = evs[i]
        const u = model.axis.toU(focused.at, focused.game_time_s)
        if (u < dom[0] || u > dom[1]) setWindow(u - span / 2, u + span / 2)
        announce = `${focused.kind}, ${fmt(focused.at)}, salience ${focused.salience}${focused.ok === false ? ', failed' : ''}`
        return
      }
    }
  }
  function focusSession(dir: 1 | -1): void {
    const c = (dom[0] + dom[1]) / 2
    const ss = model.sessions
    const cur = ss.findIndex((s) => c >= s.u0 && c <= s.u1 + 60 * MIN)
    const i = cur === -1 ? (dir > 0 ? ss.findIndex((s) => s.u0 > c) : ss.findLastIndex((s) => s.u1 < c)) : cur + dir
    if (i >= 0 && i < ss.length) openSession(i)
  }
  function openSession(i: number): void {
    const s = model.sessions[i]
    const pad = (s.u1 - s.u0) * 0.04
    setWindow(s.u0 - pad, s.u1 + pad)
    const src = campaign.sessions[i]
    announce = `Session ${s.number}, ${fmt(src.start)} to ${new Date(src.end).toLocaleTimeString('en', { hour: '2-digit', minute: '2-digit' })}`
  }
  function onKey(e: KeyboardEvent): void {
    const step = e.shiftKey ? 0.5 : 0.125
    const k: Record<string, () => void> = {
      ArrowLeft: () => setWindow(dom[0] - span * step, dom[1] - span * step),
      ArrowRight: () => setWindow(dom[0] + span * step, dom[1] + span * step),
      ArrowUp: () => zoomAround(1.5, focused ? model.axis.toU(focused.at, focused.game_time_s) : undefined),
      ArrowDown: () => zoomAround(1 / 1.5),
      '+': () => zoomAround(1.5),
      '=': () => zoomAround(1.5),
      '-': () => zoomAround(1 / 1.5),
      Home: () => setWindow(0, model.axis.uMax),
      PageDown: () => focusSession(1),
      PageUp: () => focusSession(-1),
      n: () => focusEvent(1),
      p: () => focusEvent(-1),
      Escape: () => (focused = null),
    }
    const f = k[e.key]
    if (f) {
      e.preventDefault()
      f()
    }
  }

  // hover --------------------------------------------------------------------------------------
  function onMove(e: MouseEvent): void {
    const r = svg.getBoundingClientRect()
    const px = e.clientX - r.left
    const py = e.clientY - r.top
    const lane = LANES[Math.floor((py - AXIS_H - BAND_H) / LANE_H)]
    if (!lane || lane.startsWith('speech')) return void (hover = null)
    const u = x.invert(px)
    const tol = 4 * (span / plotW)
    const marks = model.lanes[lane]
    let best: Mark | null = null
    for (let i = lowerBound(marks, u - tol, (m) => m.u); i < marks.length && marks[i].u <= u + tol; i++) {
      if (marks[i].ev.salience >= minSal && (!best || marks[i].ev.salience > best.ev.salience)) best = marks[i]
    }
    hover = best ? { x: px + LABEL_W, y: py, text: `${best.ev.kind} · ${fmt(best.ev.at)}` } : null
  }

  onMount(() => {
    zoomer = zoom<SVGSVGElement, unknown>()
      .scaleExtent([1, model.axis.uMax / MIN])
      .translateExtent([
        [0, 0],
        [plotW, height],
      ])
      .extent([
        [0, 0],
        [plotW, height],
      ])
      .on('zoom', (e: { transform: ZoomTransform }) => (transform = e.transform))
    select(svg).call(zoomer)
    onready?.(rendered({ flush }, svg, t0))
  })
  // keep the zoom extents in step with the width
  $effect(() => {
    zoomer
      ?.translateExtent([
        [0, 0],
        [plotW, height],
      ])
      .extent([
        [0, 0],
        [plotW, height],
      ])
  })
  const focusedU = $derived(focused ? model.axis.toU(focused.at, focused.game_time_s) : null)
</script>

<!-- the timeline is one focusable widget with its own keys (role application); the sessions are
     also reachable with Page Up/Down, so their click handler is a pointer shortcut -->
<!-- svelte-ignore a11y_no_noninteractive_tabindex, a11y_no_noninteractive_element_interactions -->
<div
  class="tl"
  bind:clientWidth={width}
  role="application"
  aria-roledescription="timeline"
  aria-label="Campaign timeline. Arrows pan and zoom, Page Up and Page Down move between sessions, N and P between events, Home shows everything."
  tabindex="0"
  onkeydown={onKey}
>
  <div class="labels" style:width="{LABEL_W}px">
    <div style:height="{AXIS_H}px"></div>
    <div class="lab band" style:height="{BAND_H}px">Sessions</div>
    {#each LANES as l (l)}<div class="lab" style:height="{LANE_H}px">{LANE_LABEL[l]}</div>{/each}
  </div>
  <svg bind:this={svg} width={plotW} {height} onmousemove={onMove} onmouseleave={() => (hover = null)} aria-hidden="true">
    {#each LANES as l, i (l)}<rect class="lane" class:odd={i % 2} x="0" y={laneY(l)} width={plotW} height={LANE_H} />{/each}
    {#each model.axis.gaps as g (g.u0)}
      {#if x(g.u1) > 0 && x(g.u0) < plotW}
        <rect class="gap" x={x(g.u0)} y={AXIS_H} width={Math.max(1, x(g.u1) - x(g.u0))} height={height - AXIS_H} />
        {#if x(g.u1) - x(g.u0) > 40}<text class="gaplabel" x={(x(g.u0) + x(g.u1)) / 2} y={AXIS_H + BAND_H + 12}>{model.axis.gapLabel(g)}</text>{/if}
      {/if}
    {/each}
    {#each ticks as t (t.u)}
      <line class="tick" class:major={t.major} x1={x(t.u)} x2={x(t.u)} y1={AXIS_H - 6} y2={height} />
      <text class="ticklabel" class:major={t.major} x={x(t.u) + 3} y={AXIS_H - 9}>{t.label}</text>
    {/each}
    {#each model.sessions as s, i (s.id)}
      {#if x(s.u1) > 0 && x(s.u0) < plotW}
        <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
        <rect class="session" x={Math.max(0, x(s.u0))} y={AXIS_H + 4} width={Math.max(2, Math.min(plotW, x(s.u1)) - Math.max(0, x(s.u0)))} height={BAND_H - 8} rx="3" onclick={() => openSession(i)} />
        {#if x(s.u1) - x(s.u0) > 28}<text class="sesslabel" x={Math.max(4, x(s.u0) + 4)} y={AXIS_H + BAND_H / 2 + 4}>S{String(s.number).padStart(2, '0')}</text>{/if}
      {/if}
    {/each}
    <path class="diamond" d={diamonds} />
    {#each speech as d, p (p)}<path class="speech" {d} />{/each}
    {#each paths as p (p.lane)}
      <path class="win" d={p.windows} />
      <path class="s1" d={p.sal1} />
      <path class="s2" d={p.sal2} />
      <path class="fail" d={p.fail} />
      <path class="s3" d={p.sal3} />
    {/each}
    {#if focusedU !== null && focused}
      <rect class="focus" x={x(focusedU) - 4} y={laneY(focused.lane) + 1} width="10" height={LANE_H - 2} rx="2" />
    {/if}
  </svg>
  {#if hover}<div class="tip" style:left="{hover.x + 10}px" style:top="{hover.y + 10}px">{hover.text}</div>{/if}
  <div class="sr" aria-live="polite">{announce}</div>
</div>

<style>
  .tl {
    position: relative;
    display: flex;
    border: 1px solid var(--line);
    border-radius: var(--radius);
    background: var(--card);
    user-select: none;
    outline: none;
  }
  .tl:focus-visible {
    box-shadow: 0 0 0 2px var(--gold);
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
    padding: 0 10px;
  }
  .lab.band {
    color: var(--text);
    font-weight: 600;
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
  .gap {
    fill: var(--track);
    opacity: 0.7;
  }
  .gaplabel {
    fill: var(--muted);
    font-size: 11px;
    text-anchor: middle;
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
  .session {
    fill: var(--selected);
    stroke: var(--gold);
    cursor: pointer;
  }
  .sesslabel {
    fill: var(--text);
    font-size: 11px;
    font-weight: 600;
    pointer-events: none;
  }
  .diamond {
    fill: var(--gold);
    stroke: var(--card);
  }
  .speech {
    fill: var(--good);
    opacity: 0.55;
  }
  .win {
    fill: var(--bad-bg);
    stroke: var(--bad);
    stroke-width: 0.5;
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
  .fail {
    fill: var(--bad);
  }
  .focus {
    fill: none;
    stroke: var(--gold-strong);
    stroke-width: 2;
  }
  .tip {
    position: absolute;
    pointer-events: none;
    background: var(--sidebar);
    border: 1px solid var(--line);
    border-radius: 4px;
    padding: 3px 7px;
    font-size: 12px;
    white-space: nowrap;
  }
  .sr {
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip-path: inset(50%);
  }
</style>
