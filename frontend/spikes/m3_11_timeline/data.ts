// Synthetic campaign for spike M3-11: no game or user data. Shapes follow ADR-014
// (`events/index.jsonl` plus the session sources that only the zoom reads).
// Seeded, so every run and every library sees exactly the same data.

export type LaneId = 'speech:0' | 'speech:1' | 'speech:2' | 'speech:3' | 'dialog' | 'combat' | 'quest' | 'save'

export type TimelineEvent = {
  id: string
  kind: string
  at: number // UTC ms
  at_from?: number // windows only (combat: start of the fight)
  time_quality: 'exact' | 'estimated' | 'window'
  game_time_s: number
  game_day: number
  session_id: string
  salience: 1 | 2 | 3
  lane: LaneId
  ok?: boolean // rolls
}

export type TranscriptLine = { id: string; session_id: string; at: number; end: number; player: number; game_time_s: number }
export type Session = { id: string; number: number; start: number; end: number; game_from: number; game_to: number }
export type Snapshot = { id: string; at: number; game_time_s: number; game_day: number; session_id: string }

export type Campaign = {
  sessions: Session[]
  events: TimelineEvent[] // sorted by `at`
  lines: TranscriptLine[] // sorted by `at`
  snapshots: Snapshot[]
  players: string[]
}

export const LANES: LaneId[] = ['speech:0', 'speech:1', 'speech:2', 'speech:3', 'dialog', 'combat', 'quest', 'save']

function rng(seed: number): () => number {
  // mulberry32
  return () => {
    seed |= 0
    seed = (seed + 0x6d2b79f5) | 0
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed)
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

const MIN = 60_000
const HOUR = 60 * MIN
const DAY = 24 * HOUR

export function makeCampaign(nEvents = 5000, nLines = 3000, nSessions = 14): Campaign {
  const r = rng(11)
  const pick = <T>(xs: T[]): T => xs[Math.floor(r() * xs.length)]
  const sessions: Session[] = []
  let day = Date.UTC(2026, 8, 18, 19, 30) // an evening in September
  let game = 144_000 // game seconds at the start of the first session
  for (let i = 0; i < nSessions; i++) {
    const start = day + Math.floor(r() * 40) * MIN
    const end = start + (3 * HOUR + Math.floor(r() * 100) * MIN)
    const game_to = game + Math.round(((end - start) / 1000) * (0.75 + r() * 0.2))
    sessions.push({ id: `S${String(i + 1).padStart(2, '0')}`, number: i + 1, start, end, game_from: game, game_to })
    game = game_to + 30
    day += (4 + Math.floor(r() * 6)) * DAY
  }
  // real time → game time inside a session (an estimate, as ADR-014 says)
  const gameAt = (s: Session, at: number): number => s.game_from + ((at - s.start) / (s.end - s.start)) * (s.game_to - s.game_from)
  // game days: a long rest every ~2.5 h of game time
  const gameDay = (g: number): number => 1 + Math.floor((g - 144_000) / 9000)

  const events: TimelineEvent[] = []
  // share of a total for session i, so that the shares add up exactly
  const share = (total: number, i: number): number => Math.floor(((i + 1) * total) / nSessions) - Math.floor((i * total) / nSessions)
  let n = 0
  for (const [si, s] of sessions.entries()) {
    const len = s.end - s.start
    // fights: 6–9 per session, each 4–15 minutes
    const fights = 6 + Math.floor(r() * 4)
    const fightSpans: [number, number][] = []
    for (let f = 0; f < fights; f++) {
      const a = s.start + Math.floor(((f + 0.2 + r() * 0.5) / fights) * len)
      fightSpans.push([a, a + (4 + Math.floor(r() * 11)) * MIN])
    }
    const push = (e: Omit<TimelineEvent, 'id' | 'game_time_s' | 'game_day' | 'session_id' | 'time_quality'>, q: TimelineEvent['time_quality'] = 'exact'): void => {
      const g = gameAt(s, e.at)
      events.push({ id: `e${n++}`, session_id: s.id, game_time_s: Math.round(g), game_day: gameDay(g), time_quality: q, ...e })
    }
    for (const [a, b] of fightSpans) push({ kind: 'combat', at: b, at_from: a, salience: 2, lane: 'combat' }, 'window')
    let left = share(nEvents, si) - fights
    // quests and levels: rare, salient
    for (let k = 0; k < 14 && left; k++, left--) {
      const kind = pick(['quest.new', 'quest.step', 'quest.step', 'quest.step', 'quest.done', 'level.up'])
      push({ kind, at: s.start + Math.floor(r() * len), salience: kind === 'quest.step' ? 2 : 3, lane: 'quest' })
    }
    // saves (also become snapshots below) and long rests
    for (let k = 0; k < 4 && left; k++, left--) push({ kind: 'save', at: s.start + Math.floor(((k + 1) / 4) * len) - 2 * MIN, salience: 2, lane: 'save' })
    for (let k = 0; k < 2 && left; k++, left--) push({ kind: 'rest.long', at: s.start + Math.floor(r() * len), salience: 2, lane: 'save' })
    // inside fights: kills, downs, many hits (salience 1)
    for (; left > 180; left--) {
      const [a, b] = pick(fightSpans)
      const at = a + Math.floor(r() * (b - a))
      const x = r()
      if (x < 0.1) push({ kind: 'kill', at, salience: 2, lane: 'combat' })
      else if (x < 0.13) push({ kind: 'downed', at, salience: 2, lane: 'combat' })
      else if (x < 0.135) push({ kind: 'death', at, salience: 3, lane: 'combat' })
      else push({ kind: 'hit', at, salience: 1, lane: 'combat' })
    }
    // dialogs and rolls outside fights
    for (; left > 0; left--) {
      const at = s.start + Math.floor(r() * len)
      const x = r()
      if (x < 0.25) push({ kind: 'roll', at, salience: 2, lane: 'dialog', ok: r() < 0.6 })
      else if (x < 0.35) push({ kind: 'approval', at, salience: r() < 0.3 ? 2 : 1, lane: 'dialog' })
      else push({ kind: 'dialog', at, salience: 1, lane: 'dialog' }, 'estimated')
    }
  }
  events.sort((a, b) => a.at - b.at)

  // transcript: bursts of conversation, four players
  const lines: TranscriptLine[] = []
  for (const [si, s] of sessions.entries()) {
    let at = s.start + 30_000
    for (let k = 0; k < share(nLines, si); k++) {
      at += r() < 0.15 ? Math.floor(r() * 4 * MIN) : 3000 + Math.floor(r() * 30_000)
      if (at > s.end - 10_000) at = s.start + Math.floor(r() * (s.end - s.start - 20_000))
      const dur = 1500 + Math.floor(r() * 7000)
      lines.push({ id: `L${String(lines.length + 1).padStart(4, '0')}`, session_id: s.id, at, end: at + dur, player: Math.floor(r() * 4), game_time_s: Math.round(gameAt(s, at)) })
    }
  }
  lines.sort((a, b) => a.at - b.at)

  const snapshots: Snapshot[] = events
    .filter((e) => e.kind === 'save')
    .map((e, i) => ({ id: `snap${i}`, at: e.at, game_time_s: e.game_time_s, game_day: e.game_day, session_id: e.session_id }))

  return { sessions, events, lines, snapshots, players: ['Player A', 'Player B', 'Player C', 'Player D'] }
}
