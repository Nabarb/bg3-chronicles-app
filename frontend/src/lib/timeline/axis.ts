// The timeline's x coordinate `u` (ADR-015), independent of the drawing.
//
// - `real`: compressed real time. Inside a session u advances 1:1 with real milliseconds; the
//   gap between two sessions (days) shrinks to `GAP_U` and is drawn as a break with the days.
// - `game`: game time in milliseconds (`game_s` × 1000, estimated from the saves by the API).
//   Game time stops while the game is closed, so it is already compressed; sessions are only
//   kept apart by a narrow separator.
// Piecewise linear, so a move of the window is a linear transform of u.

export type AxisMode = 'real' | 'game'
export type Span = { t0: number; t1: number } // a session on the axis' clock (real ms or game ms)
export type Gap = { u0: number; u1: number; from: number; to: number }

export const MIN = 60_000
export const HOUR = 60 * MIN
export const DAY = 24 * HOUR
export const GAP_U = 90 * MIN // wide enough on the line for the days of the gap
const OUTSIDE = GAP_U / (7 * DAY) // before the first and after the last session: a week per gap

type Segment = Span & { u0: number; u1: number }

export class Axis {
  readonly segments: Segment[] = []
  readonly gaps: Gap[] = []
  readonly uMax: number

  constructor(
    readonly mode: AxisMode,
    spans: Span[],
  ) {
    let u = 0
    for (const s of [...spans].sort((a, b) => a.t0 - b.t0)) {
      const prev = this.segments.at(-1)
      const t0 = prev ? Math.max(s.t0, prev.t1) : s.t0 // overlapping sessions share the stretch
      const t1 = Math.max(t0, s.t1)
      if (prev) {
        // game time barely moves between sessions: a narrower separator keeps the bars apart
        const w = mode === 'real' ? GAP_U : GAP_U / 3
        this.gaps.push({ u0: u, u1: u + w, from: prev.t1, to: t0 })
        u += w
      }
      this.segments.push({ t0, t1, u0: u, u1: u + (t1 - t0) })
      u += t1 - t0
    }
    this.uMax = u
  }

  /** u of a clock value (real ms or game ms). Inside a gap proportionally; outside the sessions
   * compressed like a gap (real) or 1:1 (game). */
  u(t: number): number {
    const segs = this.segments
    if (!segs.length) return t
    let lo = 0
    let hi = segs.length - 1
    while (lo < hi) {
      const mid = (lo + hi + 1) >> 1
      if (segs[mid].t0 <= t) lo = mid
      else hi = mid - 1
    }
    const s = segs[lo]
    const rate = this.mode === 'real' ? OUTSIDE : 1
    if (t < s.t0) return s.u0 - (s.t0 - t) * rate
    if (t <= s.t1) return s.u0 + (t - s.t0)
    if (lo === segs.length - 1) return s.u1 + (t - s.t1) * rate
    const next = segs[lo + 1]
    return next.t0 === s.t1 ? s.u1 : s.u1 + ((t - s.t1) / (next.t0 - s.t1)) * (next.u0 - s.u1)
  }

  /** The clock value at u (the inverse of `u`, by bisection: u is monotonic). */
  t(u: number): number {
    const first = this.segments[0]
    const last = this.segments.at(-1)
    if (!first || !last) return u
    let lo = first.t0 - 3650 * DAY
    let hi = last.t1 + 3650 * DAY
    for (let k = 0; k < 64; k++) {
      const mid = (lo + hi) / 2
      if (this.u(mid) < u) lo = mid
      else hi = mid
    }
    return lo
  }
}

