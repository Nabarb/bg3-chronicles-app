// The semantic diff (GET /api/diff, docs/formats.md "Semantic diff") as the compare view reads it,
// and the small pure helpers it needs: route parameter, JSON Pointer, side-by-side line diff.
import type { Roll } from './snapshot'

type Entry = { path: string; in: 'before' | 'after' }
type Change<T> = { before: T | null; after: T | null }
type NumberChange = Entry & { before: number | null; after: number | null; delta: number | null }
export type QuestEntry = Entry & {
  id: string
  title: string | null
  category: string | null
  steps?: { id: string; text: string | null; path: string }[]
  steps_new?: { id: string; text: string | null; path: string }[]
}
export type ItemEntry = Entry & { owner: string; item: string; name: string | null; count: number }
export type ApprovalEntry = Entry & {
  companion: string | null
  towards: string
  before: number | null
  after: number | null
  delta: number | null
}
export type MemberEntry = Entry & {
  name: string | null
  template?: string | null
  level?: number | null
  changes?: Partial<Record<'level' | 'xp' | 'hp' | 'classes', Change<unknown>>>
}
export type DialogEntry = Entry & {
  file: string
  day: number | null
  t: number | null
  speaker: string | null
  place: string | null
  rolls: Roll[]
}
export type Diff = {
  schema_version: number
  before: { save_time: string | null; game_day: number | null }
  after: { save_time: string | null; game_day: number | null }
  quests: { new: QuestEntry[]; updated: QuestEntry[]; completed: QuestEntry[] }
  flags: { added: (Entry & { flag: string; resolved: boolean })[]; removed: (Entry & { flag: string; resolved: boolean })[] }
  party: { changed: MemberEntry[]; joined: MemberEntry[]; left: MemberEntry[] }
  approval: ApprovalEntry[]
  inventory: { added: ItemEntry[]; removed: ItemEntry[] }
  deaths: (Entry & { name: string | null; internal: string | null })[]
  calendar: { days_passed: NumberChange; game_day: NumberChange }
  camp_supplies: NumberChange
  dialogs: DialogEntry[]
  waypoints: { new: (Entry & { id: string })[] }
  summary: Record<string, number | null>
}

/** `#/compare/<A>..<B>`: the two snapshot ids, or nulls. */
export function parsePair(param: string | null): [string | null, string | null] {
  if (!param) return [null, null]
  const i = param.indexOf('..')
  return i < 0 ? [param, null] : [param.slice(0, i) || null, param.slice(i + 2) || null]
}

export function pairParam(a: string, b: string): string {
  return `${a}..${b}`
}

/** The value at a JSON Pointer (RFC 6901), or undefined. */
export function resolve(doc: unknown, pointer: string): unknown {
  if (!pointer) return doc
  let cur: unknown = doc
  for (const raw of pointer.split('/').slice(1)) {
    const key = raw.replace(/~1/g, '/').replace(/~0/g, '~')
    if (cur === null || typeof cur !== 'object') return undefined
    cur = (cur as Record<string, unknown>)[key]
  }
  return cur
}

/** The pointer cut to its first `depth` segments (the section a change belongs to). */
export function truncate(pointer: string, depth: number): string {
  return pointer.split('/').slice(0, depth + 1).join('/')
}

/** One row of the side-by-side view: the same line on both sides, two different lines, or a line
 * that only one side has. */
export type Row = { a: string | null; b: string | null; changed: boolean }

/** A line without its trailing comma: an entry that stops being the last one has not changed. */
const lineKey = (line: string): string => (line.endsWith(',') ? line.slice(0, -1) : line)

/** `b` with the keys of its objects in the order of `a`, those only `b` has after them: the saves
 * list the same quests or owners in any order, which is no change. Lists keep their order. */
function inOrderOf(a: unknown, b: unknown): unknown {
  const isObject = (v: unknown): v is Record<string, unknown> => typeof v === 'object' && v !== null && !Array.isArray(v)
  if (!isObject(a) || !isObject(b)) return b
  const keys = Object.keys(a).filter((k) => Object.hasOwn(b, k))
  const rest = Object.keys(b).filter((k) => !Object.hasOwn(a, k))
  return Object.fromEntries([...keys, ...rest].map((k) => [k, inOrderOf(a[k], b[k])]))
}

/** The most line pairs compared one by one in a whole diff, to keep the page quick. */
const PAIRS = 8_000_000

/** Pretty-printed lines of both values, aligned: equal lines share a row and a side without one
 * has a blank. Lines that appear once on each side are the anchors (a patience diff); what is
 * left between two anchors is compared line by line, unless it is too long. */
export function alignLines(a: unknown, b: unknown): Row[] {
  const la = a === undefined ? [] : JSON.stringify(a, null, 1).split('\n')
  const lb = b === undefined ? [] : JSON.stringify(inOrderOf(a, b), null, 1).split('\n')
  const ka = la.map(lineKey)
  const kb = lb.map(lineKey)
  const rows: Row[] = []
  let budget = PAIRS

  const same = (i: number, j: number) => rows.push({ a: la[i], b: lb[j], changed: false })
  const differ = (a0: number, a1: number, b0: number, b1: number) => {
    for (let k = 0; k < Math.max(a1 - a0, b1 - b0); k++) {
      const i = a0 + k
      const j = b0 + k
      if (i < a1 && j < b1 && ka[i] === kb[j]) same(i, j)
      else rows.push({ a: i < a1 ? la[i] : null, b: j < b1 ? lb[j] : null, changed: true })
    }
  }

  /** Rows of the lines a0..a1 and b0..b1, given pairs of equal lines in order. */
  const between = (pairs: [number, number][], a0: number, a1: number, b0: number, b1: number, rest: typeof differ) => {
    let i = a0
    let j = b0
    for (const [x, y] of pairs) {
      rest(i, x, j, y)
      same(x, y)
      i = x + 1
      j = y + 1
    }
    rest(i, a1, j, b1)
  }

  const walk = (a0: number, a1: number, b0: number, b1: number): void => {
    while (a0 < a1 && b0 < b1 && ka[a0] === kb[b0]) same(a0++, b0++)
    let tail = 0
    while (a0 < a1 - tail && b0 < b1 - tail && ka[a1 - 1 - tail] === kb[b1 - 1 - tail]) tail++
    a1 -= tail
    b1 -= tail
    if (a0 === a1 || b0 === b1) differ(a0, a1, b0, b1)
    else {
      const anchors = uniquePairs(ka, kb, a0, a1, b0, b1)
      const size = (a1 - a0) * (b1 - b0)
      if (anchors.length) between(anchors, a0, a1, b0, b1, walk)
      else if (size <= budget) {
        budget -= size
        between(commonPairs(ka, kb, a0, a1, b0, b1), a0, a1, b0, b1, differ)
      } else differ(a0, a1, b0, b1)
    }
    for (let k = 0; k < tail; k++) same(a1 + k, b1 + k)
  }
  walk(0, la.length, 0, lb.length)
  return rows
}

/** The lines found once on each side, as the longest run of pairs in the same order. */
function uniquePairs(ka: string[], kb: string[], a0: number, a1: number, b0: number, b1: number): [number, number][] {
  const once = (keys: string[], from: number, to: number) => {
    const at = new Map<string, number>() // -1: more than once
    for (let i = from; i < to; i++) at.set(keys[i], at.has(keys[i]) ? -1 : i)
    return at
  }
  const inB = once(kb, b0, b1)
  const pairs: [number, number][] = []
  for (const [key, i] of once(ka, a0, a1)) {
    const j = inB.get(key) ?? -1
    if (i >= 0 && j >= 0) pairs.push([i, j])
  }
  // the pairs are in the order of a: keep the longest increasing run in b
  const ends: number[] = []
  const prev = new Array<number>(pairs.length)
  pairs.forEach(([, j], n) => {
    let lo = 0
    let hi = ends.length
    while (lo < hi) {
      const mid = (lo + hi) >> 1
      if (pairs[ends[mid]][1] < j) lo = mid + 1
      else hi = mid
    }
    prev[n] = lo ? ends[lo - 1] : -1
    ends[lo] = n
  })
  const out: [number, number][] = []
  for (let n = ends.at(-1) ?? -1; n >= 0; n = prev[n]) out.push(pairs[n])
  return out.reverse()
}

/** The longest common subsequence of two short ranges, as pairs of positions. */
function commonPairs(ka: string[], kb: string[], a0: number, a1: number, b0: number, b1: number): [number, number][] {
  const n = a1 - a0
  const m = b1 - b0
  const w = m + 1
  const len = new Uint32Array((n + 1) * w)
  for (let i = n - 1; i >= 0; i--)
    for (let j = m - 1; j >= 0; j--)
      len[i * w + j] = ka[a0 + i] === kb[b0 + j] ? len[(i + 1) * w + j + 1] + 1 : Math.max(len[(i + 1) * w + j], len[i * w + j + 1])
  const out: [number, number][] = []
  for (let i = 0, j = 0; i < n && j < m; ) {
    if (ka[a0 + i] === kb[b0 + j]) out.push([a0 + i++, b0 + j++])
    else if (len[(i + 1) * w + j] >= len[i * w + j + 1]) i++
    else j++
  }
  return out
}

/** Position of an approval value on a -100..100 track, as a percentage. */
export function approvalX(value: number | null): number {
  const v = Math.max(-100, Math.min(100, value ?? 0))
  return (v + 100) / 2
}

export function signed(n: number | null | undefined): string {
  if (n == null) return '—'
  return n > 0 ? `+${n}` : `${n}`
}
