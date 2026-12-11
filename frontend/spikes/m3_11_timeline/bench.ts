// Frame-time benchmark shared by the three prototypes: the same zoom path, driven through each
// library's own "set the visible window" call, one step per animation frame.
export type Windowed = { setWindow(u0: number, u1: number): void; flush(): void }
export type BenchResult = { frames: number; mean: number; p95: number; max: number; over16: number }

/** From [lo, hi] down to `minSpan` around `focusU` and back, geometric (equal zoom factor per step). */
export function zoomPath(lo: number, hi: number, focusU: number, minSpan = 5 * 60_000, steps = 90): [number, number][] {
  const path: [number, number][] = []
  const full = hi - lo
  for (let i = 0; i <= steps; i++) {
    const span = full * Math.pow(minSpan / full, i / steps)
    const f = 1 - span / full // slide the centre from the middle to the focus
    const centre = (lo + hi) / 2 + (focusU - (lo + hi) / 2) * f
    path.push([centre - span / 2, centre + span / 2])
  }
  return [...path, ...path.slice().reverse()]
}

/** A window of fixed width sliding over [lo, hi]: the campaign line's shift buttons and drag. */
export function panPath(lo: number, hi: number, span: number, steps = 180): [number, number][] {
  const path: [number, number][] = []
  for (let i = 0; i <= steps; i++) {
    const a = lo + ((hi - span - lo) * i) / steps
    path.push([a, a + span])
  }
  return path
}

/** Frame deltas with requestAnimationFrame: valid only while the page is on screen. */
export async function zoomBench(target: Windowed, all: [number, number][]): Promise<BenchResult> {
  const deltas: number[] = []
  await new Promise<void>((done) => {
    let i = 0
    let last = 0
    const frame = (ts: number): void => {
      if (last) deltas.push(ts - last)
      last = ts
      if (i >= all.length) return done()
      target.setWindow(...all[i++])
      requestAnimationFrame(frame)
    }
    requestAnimationFrame(frame)
  })
  return stats(deltas)
}

/**
 * Work per zoom step, independent of the display: set the window, make the library render now
 * (`flush`), force style and layout. Paint and composite are not included.
 */
export function workBench(target: Windowed, all: [number, number][], el: Element): BenchResult {
  const deltas: number[] = []
  for (const w of all) {
    const t = performance.now()
    target.setWindow(...w)
    target.flush()
    el.getBoundingClientRect()
    void (el as HTMLElement).offsetHeight
    deltas.push(performance.now() - t)
  }
  return stats(deltas)
}

function stats(deltas: number[]): BenchResult {
  const sorted = deltas.slice().sort((a, b) => a - b)
  const mean = deltas.reduce((a, b) => a + b, 0) / deltas.length
  return {
    frames: deltas.length,
    mean: round(mean),
    p95: round(sorted[Math.floor(sorted.length * 0.95)]),
    max: round(sorted.at(-1) ?? 0),
    over16: deltas.filter((d) => d > 17.5).length,
  }
}

const round = (x: number): number => Math.round(x * 10) / 10

/** Time to a complete first render: flush the library, force layout. */
export function rendered(target: { flush(): void }, el: Element, t0: number): number {
  target.flush()
  el.getBoundingClientRect()
  void (el as HTMLElement).offsetHeight
  return performance.now() - t0
}
