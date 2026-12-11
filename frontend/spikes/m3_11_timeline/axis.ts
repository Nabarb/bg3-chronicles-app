// The timeline's x coordinate `u`, independent of the drawing library.
//
// - `real`: compressed real time. Inside a session u advances 1:1 with real milliseconds; the
//   gap between two sessions (days) shrinks to `gapU` and is drawn as a dated mark.
// - `game`: game time, u = game_time_s × 1000. Game time stops while the game is closed, so
//   it is already compressed; sessions are only kept apart by a narrow separator.
// Piecewise linear, so a zoom is still a linear transform of u (d3-zoom, dataZoom, setWindow).
import type { Session } from './data'

export type AxisMode = 'real' | 'game'
export type Gap = { u0: number; u1: number; from: number; to: number }
export type Tick = { u: number; label: string; major: boolean }

const MIN = 60_000
export const GAP_U = 90 * MIN // wide enough on the campaign line for the gap's date
export const GAME_DAY_S = 9000 // synthetic: a long rest every 2.5 h of game time
const GAME_ORIGIN_S = 144_000

type Segment = { t0: number; t1: number; u0: number; u1: number }

export class Axis {
  readonly segments: Segment[] = []
  readonly gaps: Gap[] = []
  readonly uMax: number

  constructor(
    readonly mode: AxisMode,
    sessions: Session[],
    readonly locale = 'en',
    readonly gapU = GAP_U,
  ) {
    let u = 0
    for (const s of sessions) {
      const [t0, t1] = mode === 'real' ? [s.start, s.end] : [s.game_from * 1000, s.game_to * 1000]
      const prev = this.segments.at(-1)
      if (prev) {
        // game time barely moves between sessions: a narrower separator, so the bars stay apart
        const w = mode === 'real' ? gapU : gapU / 3
        this.gaps.push({ u0: u, u1: u + w, from: prev.t1, to: t0 })
        u += w
      }
      this.segments.push({ t0, t1, u0: u, u1: u + (t1 - t0) })
      u += t1 - t0
    }
    this.uMax = u
  }

  /** u of a real instant (ms) or a game time (s), by mode. Instants in a gap map into it proportionally. */
  toU(at: number, game_time_s: number): number {
    return this.uOfClock(this.mode === 'real' ? at : game_time_s * 1000)
  }

  /** The clock of an event: real ms, or game ms. */
  clock(at: number, game_time_s: number): number {
    return this.mode === 'real' ? at : game_time_s * 1000
  }

  /** u of a clock value (real ms or game ms); before the first session it extends backwards 1:1. */
  uOfClock(t: number): number {
    const segs = this.segments
    let lo = 0
    let hi = segs.length - 1
    while (lo < hi) {
      const mid = (lo + hi + 1) >> 1
      if (segs[mid].t0 <= t) lo = mid
      else hi = mid - 1
    }
    const s = segs[lo]
    if (t < s.t0) return (t - s.t0) * (this.mode === 'real' ? this.gapU / (7 * 24 * 60 * MIN) : 1) // before the campaign
    if (t <= s.t1) return s.u0 + (t - s.t0)
    if (lo === segs.length - 1) return s.u1 + (t - s.t1) * (this.mode === 'real' ? this.gapU / (7 * 24 * 60 * MIN) : 1) // after the last session
    const next = segs[lo + 1]
    return s.u1 + ((t - s.t1) / (next.t0 - s.t1)) * (next.u0 - s.u1)
  }

  /** The clock value (real ms or game ms) at u, or null inside a gap. */
  fromU(u: number): number | null {
    for (const s of this.segments) if (u >= s.u0 && u <= s.u1) return s.t0 + (u - s.u0)
    return null
  }

  ticks(u0: number, u1: number, widthPx: number, targetPx = 90): Tick[] {
    const msPerPx = (u1 - u0) / widthPx
    const steps = this.mode === 'real' ? [1, 2, 5, 10, 15, 30, 60, 120, 180].map((m) => m * MIN) : [1, 5, 10, 30, 60, 150].map((m) => m * MIN)
    const step = steps.find((s) => s / msPerPx >= targetPx)
    const out: Tick[] = []
    const tz = new Date().getTimezoneOffset() * MIN // align real ticks on local minutes/hours
    for (const s of this.segments) {
      if (s.u1 < u0 || s.u0 > u1) continue
      out.push({ u: s.u0, label: this.label(s.t0, true), major: true })
      if (!step) continue
      const a = s.t0 + Math.max(0, u0 - s.u0)
      const b = s.t0 + Math.min(s.u1, u1) - s.u0
      const off = this.mode === 'real' ? -tz : 0
      for (let t = Math.ceil((a + off) / step) * step - off; t <= b; t += step) {
        const u = s.u0 + (t - s.t0)
        // leave room for the session's dated label
        if ((u - s.u0) / msPerPx > targetPx * 1.6) out.push({ u, label: this.label(t, false), major: false })
      }
    }
    return out
  }

  label(t: number, major: boolean): string {
    if (this.mode === 'real') {
      const d = new Date(t)
      const hm = d.toLocaleTimeString(this.locale, { hour: '2-digit', minute: '2-digit' })
      return major ? `${d.toLocaleDateString(this.locale, { weekday: 'short', day: 'numeric', month: 'short' })} ${hm}` : hm
    }
    const s = t / 1000 - GAME_ORIGIN_S
    const day = 1 + Math.floor(s / GAME_DAY_S)
    const into = s - (day - 1) * GAME_DAY_S
    const h = Math.floor(into / 3600)
    const m = Math.floor((into % 3600) / 60)
    return major || into < 60 ? `D${day}` : `D${day} +${h}:${String(m).padStart(2, '0')}`
  }

  gapLabel(g: Gap): string {
    const days = Math.round((g.to - g.from) / (24 * 60 * MIN))
    return `${new Date(g.to).toLocaleDateString(this.locale, { day: 'numeric', month: 'short' })} · +${days}d`
  }
}

/** Level of detail (ADR-014, review point 2): salience 1 only at session scale or closer. */
export const SESSION_SCALE_U = 5 * 60 * MIN
export const LINES_SCALE_U = 30 * MIN // single transcript lines instead of density
export const minSalience = (span: number): 1 | 2 => (span <= SESSION_SCALE_U ? 1 : 2)

/** First index with key(xs[i]) >= x, xs sorted by key. */
export function lowerBound<T>(xs: T[], x: number, key: (v: T) => number): number {
  let lo = 0
  let hi = xs.length
  while (lo < hi) {
    const mid = (lo + hi) >> 1
    if (key(xs[mid]) < x) lo = mid + 1
    else hi = mid
  }
  return lo
}
