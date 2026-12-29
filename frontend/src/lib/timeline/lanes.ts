// The session lanes' view model (M3-13, ADR-015): one session from GET /api/events/sessions/{id}, in
// seconds from its start, split into lanes of sorted marks for the drawing (binary search on `t`).
import type { components } from '../api/schema'

export type SessionLanes = components['schemas']['SessionLanes']
export type LaneEvent = components['schemas']['LaneEvent']
export type LaneSave = components['schemas']['LaneSave']
export type LaneLine = components['schemas']['LaneLine']

/** The lanes under the speech: what each kind of event is drawn in. */
export const EVENT_LANES = ['highlight', 'dialog', 'combat', 'quest', 'saves'] as const
export type EventLane = (typeof EVENT_LANES)[number]
const LANE_OF: Record<string, EventLane> = {
  highlight: 'highlight',
  dialog: 'dialog',
  roll: 'dialog',
  combat: 'combat',
  kill: 'combat',
  downed: 'combat',
  death: 'combat',
  resurrect: 'combat',
  crime: 'combat',
  'quest.new': 'quest',
  'quest.step': 'quest',
  'quest.done': 'quest',
  'level.up': 'quest',
  'party.join': 'quest',
  'party.leave': 'quest',
  approval: 'quest',
  area: 'quest',
  item: 'quest',
  'rest.long': 'saves',
  'rest.short': 'saves',
}
export const laneOf = (kind: string): EventLane => LANE_OF[kind] ?? 'quest'

/** A mark: a tick at `t`, or a window from `t` to `end` (combats and dialogs). */
export type Mark = { t: number; end: number | null; ev: LaneEvent }
export type SpeechLane = { track: number; name: string; lines: LaneLine[] }
export type LanesModel = {
  duration: number
  speech: SpeechLane[]
  lanes: Record<EventLane, Mark[]>
  saves: LaneSave[]
  /** what N and P step through: events of salience 2 and 3 and the saves, by time */
  stops: { t: number; ev: LaneEvent | null; save: LaneSave | null }[]
  longest: number // the longest window, to look back for windows that started before the view
}

export function buildLanes(d: SessionLanes): LanesModel {
  const tracks = d.recording?.tracks ?? []
  const speech = tracks
    .map((tr) => ({ track: tr.number, name: tr.player ?? tr.username.replace(/#0$/, ''), lines: d.speech.filter((l) => l.track === tr.number) }))
    .filter((s, i) => s.lines.length || tracks[i].player) // a player's track plays even before its transcript
  const lanes = { highlight: [], dialog: [], combat: [], quest: [], saves: [] } as Record<EventLane, Mark[]>
  let longest = 0
  for (const ev of d.events) {
    // a combat or dialog whose end is unknown (the log stopped, a reload) is drawn as a short window
    const end = ev.kind === 'combat' || ev.kind === 'dialog' ? (ev.t_end ?? ev.t + 30) : null
    if (end !== null) longest = Math.max(longest, end - ev.t)
    lanes[laneOf(ev.kind)].push({ t: ev.t, end, ev })
  }
  for (const l of EVENT_LANES) lanes[l].sort((a, b) => a.t - b.t)
  const stops = [
    ...d.events.filter((ev) => ev.salience >= 2).map((ev) => ({ t: ev.t, ev, save: null })),
    ...d.saves.map((save) => ({ t: save.t, ev: null, save })),
  ].sort((a, b) => a.t - b.t)
  const last = Math.max(d.duration_s, ...d.saves.map((s) => s.t), ...d.events.map((e) => e.t_end ?? e.t))
  return { duration: Math.max(60, last), speech, lanes, saves: d.saves, stops, longest }
}

/** The first index whose key is at least `v` (arrays sorted by key). */
export function lowerBound<T>(a: T[], v: number, key: (x: T) => number): number {
  let lo = 0
  let hi = a.length
  while (lo < hi) {
    const mid = (lo + hi) >> 1
    if (key(a[mid]) < v) lo = mid + 1
    else hi = mid
  }
  return lo
}

/** Ticks every 1, 2, 5, 10, 15, 30 minutes or 1, 2 hours: the finest at least `minPx` apart. */
const STEPS = [10, 30, 60, 120, 300, 600, 900, 1800, 3600, 7200]
export function ticks(t0: number, t1: number, px: number, minPx = 70): { t: number; major: boolean }[] {
  const perPx = (t1 - t0) / Math.max(1, px)
  const step = STEPS.find((s) => s / perPx >= minPx) ?? 7200
  const out = []
  for (let t = Math.ceil(t0 / step) * step; t <= t1; t += step) out.push({ t, major: t % 3600 === 0 })
  return out
}

/** Elapsed time from the start of the session: `1:05` (h:mm), `12:30` (m:ss) under a minute's steps. */
export function elapsed(t: number, seconds = false): string {
  const s = Math.max(0, Math.round(t))
  const h = Math.floor(s / 3600)
  const m = Math.floor((s % 3600) / 60)
  if (!seconds) return `${h}:${String(m).padStart(2, '0')}`
  return `${h}:${String(m).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`
}
