// Library-independent view model: every mark placed on u, grouped by lane, sorted by u.
import { Axis, type AxisMode } from './axis'
import { LANES, type Campaign, type LaneId, type TimelineEvent, type TranscriptLine } from './data'

export type Mark = { u: number; u0?: number; ev: TimelineEvent }
export type LineMark = { u: number; u1: number; line: TranscriptLine }
export type Model = {
  axis: Axis
  lanes: Record<LaneId, Mark[]>
  speech: LineMark[][] // per player
  sessions: { id: string; number: number; u0: number; u1: number }[]
  snapshots: { id: string; u: number }[]
}

export function buildModel(c: Campaign, mode: AxisMode, locale = 'en'): Model {
  const axis = new Axis(mode, c.sessions, locale)
  const lanes = Object.fromEntries(LANES.map((l) => [l, [] as Mark[]])) as Record<LaneId, Mark[]>
  for (const ev of c.events) {
    const u = axis.toU(ev.at, ev.game_time_s)
    const span = ev.at_from !== undefined ? ev.at - ev.at_from : 0
    // a window (combat) is drawn from at_from to at; game time: same length scaled by the session's rate
    lanes[ev.lane].push(span ? { u, u0: u - span * (mode === 'game' ? 0.85 : 1), ev } : { u, ev })
  }
  const speech: LineMark[][] = c.players.map(() => [])
  for (const line of c.lines) {
    const u = axis.toU(line.at, line.game_time_s)
    speech[line.player].push({ u, u1: u + (line.end - line.at) * (mode === 'game' ? 0.85 : 1), line })
  }
  const sessions = c.sessions.map((s) => ({ id: s.id, number: s.number, u0: axis.toU(s.start, s.game_from), u1: axis.toU(s.end, s.game_to) }))
  const snapshots = c.snapshots.map((s) => ({ id: s.id, u: axis.toU(s.at, s.game_time_s) }))
  return { axis, lanes, speech, sessions, snapshots }
}

export const LANE_LABEL: Record<LaneId, string> = {
  'speech:0': 'Player A',
  'speech:1': 'Player B',
  'speech:2': 'Player C',
  'speech:3': 'Player D',
  dialog: 'Dialogs & rolls',
  combat: 'Combat',
  quest: 'Quests',
  save: 'Saves & rests',
}
