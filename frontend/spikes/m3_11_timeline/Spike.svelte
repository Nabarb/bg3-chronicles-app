<script lang="ts">
  // Shell of the spike: synthetic campaign, axis and theme switches, benchmarks.
  // Query: ?axis=real|game&theme=light|dark&bench (runs the benchmarks after the first render;
  // &nofps skips the requestAnimationFrame one, meaningless when the page is not on screen).
  import type { AxisMode } from './axis'
  import { workBench, zoomBench, zoomPath, type BenchResult } from './bench'
  import D3Timeline from './D3Timeline.svelte'
  import { makeCampaign } from './data'
  import { buildModel } from './model'

  const q = new URLSearchParams(location.search)
  let mode = $state<AxisMode>((q.get('axis') as AxisMode) ?? 'real')
  let theme = $state(q.get('theme') ?? 'light')
  $effect(() => {
    document.documentElement.dataset.theme = theme
  })

  const t0 = performance.now()
  const campaign = makeCampaign()
  const dataMs = performance.now() - t0
  const model = $derived(buildModel(campaign, mode))

  let renderMs = $state(0)
  let fps = $state<BenchResult | null>(null)
  let work = $state<BenchResult | null>(null)
  let running = $state(false)
  let inst = $state<ReturnType<typeof D3Timeline>>()

  async function run(): Promise<void> {
    if (!inst) return
    running = true
    const s = model.sessions[4]
    const path = zoomPath(model.axis.uMax, s.u0 + (s.u1 - s.u0) * 0.4)
    work = workBench(inst, path, document.querySelector('main')!)
    inst.setWindow(0, model.axis.uMax)
    if (!q.has('nofps')) fps = await zoomBench(inst, path)
    inst.setWindow(0, model.axis.uMax)
    running = false
    ;(window as unknown as { __bench: unknown }).__bench = { mode, renderMs, work, fps }
  }
  const ready = (ms: number): void => {
    renderMs = Math.round(ms)
    if (q.has('bench')) setTimeout(run, 300)
  }
</script>

<main>
  <header>
    <h1>Spike M3-11 · timeline</h1>
    <label>Axis <select bind:value={mode}><option value="real">real time (compressed)</option><option value="game">game time</option></select></label>
    <label>Theme <select bind:value={theme}><option value="light">light</option><option value="dark">dark</option></select></label>
    <button onclick={run} disabled={running}>Run zoom benchmark</button>
  </header>
  <p class="stats">
    {campaign.events.length} events, {campaign.lines.length} transcript lines, {campaign.sessions.length} sessions · data {Math.round(dataMs)} ms · first render {renderMs} ms
    {#if work}· work per zoom step: mean {work.mean} ms, p95 {work.p95} ms, max {work.max} ms{/if}
    {#if fps}· rAF frames: mean {fps.mean} ms, p95 {fps.p95} ms, max {fps.max} ms, {fps.over16} over 16.7 ms{/if}
  </p>
  {#key mode}
    <D3Timeline bind:this={inst} {campaign} {model} onready={ready} />
  {/key}
  <p class="help">Wheel / drag to zoom and pan. Keyboard (focus the timeline): ← → pan (Shift: half a screen), ↑ ↓ + − zoom, Home everything, Page Up/Down sessions, N/P events, Esc clears the focus.</p>
</main>

<style>
  main {
    padding: 16px 20px;
    color: var(--text);
    font-family: var(--font-body);
  }
  header {
    display: flex;
    gap: 16px;
    align-items: center;
    flex-wrap: wrap;
  }
  h1 {
    font-family: var(--font-title);
    font-size: 20px;
    margin: 0 12px 0 0;
  }
  .stats,
  .help {
    color: var(--muted);
    font-size: 13px;
  }
</style>
