// The campaign line's view model (M3-12): sessions, saves and events of GET /api/events/timeline
// placed on the axis' `u`, sorted. Library-independent, like the axis.
import type { components } from '../api/schema'
import type { Tag } from '../highlights.svelte'
import { t } from '../i18n.svelte'
import { Axis, type AxisMode } from './axis'

export type Atlas = components['schemas']['Atlas']
export type AtlasSession = components['schemas']['AtlasSession']
export type AtlasSnapshot = components['schemas']['AtlasSnapshot']
export type AtlasEvent = components['schemas']['AtlasEvent']

/** Kinds grouped for the filters and the colors of the marks. */
export const GROUPS = {
  highlight: ['highlight'],
  quest: ['quest.new', 'quest.step', 'quest.done'],
  level: ['level.up'],
  death: ['death', 'downed', 'resurrect'],
  party: ['party.join', 'party.leave', 'approval'],
  combat: ['combat', 'kill', 'crime'],
  rest: ['rest.long', 'roll', 'area'],
} as const
export type Group = keyof typeof GROUPS
export const groupOf = (kind: string): Group =>
  (Object.keys(GROUPS) as Group[]).find((g) => (GROUPS[g] as readonly string[]).includes(kind)) ?? 'rest'

export type Filters = { groups: Set<Group>; tags: Set<Tag>; salience: 2 | 3; undone: boolean }

export type PlacedSession = { s: AtlasSession; u0: number; u1: number }
export type PlacedSave = { x: AtlasSnapshot; u: number; session: number }
export type PlacedEvent = { ev: AtlasEvent; u: number; session: number }
export type Model = {
  axis: Axis
  sessions: PlacedSession[]
  saves: PlacedSave[]
  events: PlacedEvent[]
  first: number // clock of the earliest mark
  last: number // clock of the latest mark
  gameDay: number // game ms in a game day, on average (a day ends with a long rest)
}

const ms = (iso: string): number => Date.parse(iso)

export function buildModel(a: Atlas, mode: AxisMode, f: Filters): Model {
  const game = mode === 'game'
  // the clock of an instant on this axis: real ms, or game ms (null: no game time known)
  const clock = (at: string, game_s: number | null | undefined): number => (game ? (game_s ?? 0) * 1000 : ms(at))
  const spans = a.sessions.map((s) => (game ? { t0: (s.game_from ?? 0) * 1000, t1: (s.game_to ?? 0) * 1000 } : { t0: ms(s.start), t1: ms(s.end) }))
  const axis = new Axis(mode, spans)
  const index = new Map(a.sessions.map((s, i) => [s.session_id, i]))
  const sessions = a.sessions.map((s, i) => ({ s, u0: axis.u(spans[i].t0), u1: axis.u(spans[i].t1) }))
  const saves = a.snapshots.map((x) => ({ x, u: axis.u(clock(x.at, x.game_s)), session: index.get(x.session_id ?? '') ?? -1 }))
  const events = a.events
    .filter((ev) => ev.salience >= f.salience && f.groups.has(groupOf(ev.kind)) && (f.undone || !ev.undone) && (ev.kind !== 'highlight' || f.tags.has(ev.data.tag as Tag)))
    .map((ev) => ({ ev, u: axis.u(clock(ev.at, ev.game_s)), session: index.get(ev.session_id ?? '') ?? -1 }))
  const clocks = [...spans.flatMap((s) => [s.t0, s.t1]), ...a.snapshots.map((x) => clock(x.at, x.game_s))]
  return { axis, sessions, saves, events, first: Math.min(...clocks), last: Math.max(...clocks), gameDay: gameDay(a.snapshots) }
}

/** Game ms per game day from the saves that know both (an hour when they cannot tell). */
function gameDay(saves: AtlasSnapshot[]): number {
  const known = saves.filter((x) => x.game_day != null && x.game_s != null)
  const a = known[0]
  const b = known.at(-1)
  if (!a || !b || b.game_day! <= a.game_day!) return 3600_000
  return ((b.game_s! - a.game_s!) * 1000) / (b.game_day! - a.game_day!)
}

/** One event in the interface language, composed from its kind and data (ADR-014: no sentences
 * on disk). The same messages as the command line's `bg3c events list`. */
export function eventText(ev: Pick<AtlasEvent, 'kind' | 'data' | 'actors'>, titles: Record<string, string>): string {
  const data = ev.data as Record<string, unknown>
  const str = (v: unknown): string => (typeof v === 'string' && v ? v : '—')
  const num = (v: unknown): number => (typeof v === 'number' ? v : 0)
  const names = ev.actors.map((x) => x.character ?? x.name)
  let detail = ''
  if (data.before != null && data.after != null) detail = `${data.before} → ${data.after}`
  else if (typeof data.delta === 'number') detail = (data.delta > 0 ? '+' : '') + data.delta
  else if (num(data.count) > 1) detail = `×${data.count}`
  const quest = typeof data.quest === 'string' ? (titles[data.quest] ?? data.quest) : '—'
  const result = t(data.success ? 'timeline_roll_passed' : 'timeline_roll_failed')
  const key = 'timeline_event_' + ev.kind.replace('.', '_') // one message per kind of the index
  const tag = 'highlight_tag_' + str(data.tag)
  return t(key, {
    title: str(data.title),
    tag: ev.kind === 'highlight' ? t(tag) : '',
    who: (ev.kind === 'kill' ? names.slice(0, 1) : names).join(', ') || '—',
    target: names[1] ?? '—',
    quest,
    step: str(data.step),
    detail,
    companion: str(data.companion),
    towards: str(data.towards),
    skill: str(data.skill ?? data.ability),
    result,
    rounds: num(data.rounds),
    kills: num(data.kills),
    downed: num(data.downed),
    crime: str(data.crime),
    area: str(data.area),
    dialog: str(data.dialog),
    item: str(data.item),
  })
}
