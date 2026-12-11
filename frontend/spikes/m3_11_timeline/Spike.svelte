<script lang="ts">
  // Shell of the spike: the campaign line (M3-12) and, under it, the lanes of the open session
  // (M3-13). Synthetic data. Query: ?axis=real|game&theme=light|dark&session=N&bench
  // (&bench runs the benchmarks after the first render; &nofps skips the requestAnimationFrame one,
  // meaningless when the page is not on screen).
  import type { AxisMode } from './axis'
  import { panPath, workBench, zoomBench, zoomPath, type BenchResult } from './bench'
  import CampaignLine from './CampaignLine.svelte'
  import { makeCampaign } from './data'
  import { buildModel } from './model'
  import SessionLanes from './SessionLanes.svelte'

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
  let open = $state<number | null>(q.has('session') ? Number(q.get('session')) - 1 : null)

  let lineMs = $state(0)
  let lanesMs = $state(0)
  let pan = $state<BenchResult | null>(null)
  let zoom = $state<BenchResult | null>(null)
  let fps = $state<BenchResult | null>(null)
  let running = $state(false)
  let line = $state<ReturnType<typeof CampaignLine>>()
  let lanes = $state<ReturnType<typeof SessionLanes>>()

  async function run(): Promise<void> {
    if (!line) return
    running = true
    const main = document.querySelector('main')!
    // campaign line: a month-wide window sliding over the whole campaign
    const monthU = model.axis.uOfClock(campaign.sessions[0].start + 30 * 86_400_000) - model.axis.uOfClock(campaign.sessions[0].start)
    pan = workBench(line, panPath(0, model.axis.uMax, mode === 'real' ? monthU : model.axis.uMax / 4), main)
    if (lanes && open !== null) {
      const s = model.sessions[open]
      const path = zoomPath(s.u0, s.u1, s.u0 + (s.u1 - s.u0) * 0.4)
      zoom = workBench(lanes, path, main)
      if (!q.has('nofps')) fps = await zoomBench(lanes, path)
      lanes.setWindow(s.u0, s.u1)
    }
    running = false
    ;(window as unknown as { __bench: unknown }).__bench = { mode, lineMs, lanesMs, pan, zoom, fps }
  }
  const lineReady = (ms: number): void => {
    lineMs = Math.round(ms)
    if (q.has('bench') && open === null) setTimeout(run, 300)
  }
  const lanesReady = (ms: number): void => {
    lanesMs = Math.round(ms)
    if (q.has('bench')) setTimeout(run, 300)
  }
</script>

<main>
  <header>
    <h1>Spike M3-11 · timeline</h1>
    <label>Axis <select bind:value={mode}><option value="real">real time (compressed)</option><option value="game">game time</option></select></label>
    <label>Theme <select bind:value={theme}><option value="light">light</option><option value="dark">dark</option></select></label>
    <button onclick={run} disabled={running}>Run benchmarks</button>
  </header>
  <p class="stats">
    {campaign.events.length} events, {campaign.lines.length} transcript lines, {campaign.sessions.length} sessions · data {Math.round(dataMs)} ms · line {lineMs} ms{#if open !== null}, lanes {lanesMs} ms{/if}
    {#if pan}· line pan per step: mean {pan.mean}, p95 {pan.p95}, max {pan.max} ms{/if}
    {#if zoom}· lanes zoom per step: mean {zoom.mean}, p95 {zoom.p95}, max {zoom.max} ms{/if}
    {#if fps}· rAF frames: mean {fps.mean}, p95 {fps.p95}, max {fps.max} ms{/if}
  </p>
  {#key mode}
    <CampaignLine bind:this={line} {campaign} {model} selected={open} onopen={(i) => (open = i)} onready={lineReady} />
    {#if open !== null}
      <section class="session">
        <div class="head">
          <h2>Session {campaign.sessions[open].number}</h2>
          <button onclick={() => (open = null)}>Close</button>
        </div>
        {#key open}
          <SessionLanes bind:this={lanes} {campaign} {model} session={open} onready={lanesReady} />
        {/key}
      </section>
    {/if}
  {/key}
  <p class="help">
    Campaign line: hover a session, save or key event for its details; drag or scroll to slide; « ‹ › » shift by a month or a week; click opens the session. Keyboard: ← → marks, ↑ ↓ sessions, Page Up/Down a week (Shift: a month), Home/End, Enter opens.
    <br />Session lanes: wheel / drag to zoom and pan; ← → pan, ↑ ↓ + − zoom, Home the whole session, N/P events, Esc.
  </p>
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
  .session {
    margin-top: 16px;
  }
  .head {
    display: flex;
    align-items: center;
    gap: 12px;
    margin-bottom: 8px;
  }
  h2 {
    font-family: var(--font-title);
    font-size: 16px;
    margin: 0;
  }
  .stats,
  .help {
    color: var(--muted);
    font-size: 13px;
  }
</style>
