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

export type Line = { text: string; changed: boolean }

/** Pretty-printed lines of both values, each marked when the other side lacks it. Lines in the
 * common head and tail are kept unmarked; in between, a line is unchanged only while the other
 * side has a copy of it left (a multiset match), which is cheap and reads well for JSON. */
export function lineDiff(a: unknown, b: unknown): { before: Line[]; after: Line[] } {
  const la = a === undefined ? [] : JSON.stringify(a, null, 1).split('\n')
  const lb = b === undefined ? [] : JSON.stringify(b, null, 1).split('\n')
  let head = 0
  while (head < la.length && head < lb.length && la[head] === lb[head]) head++
  let tail = 0
  while (tail < la.length - head && tail < lb.length - head && la[la.length - 1 - tail] === lb[lb.length - 1 - tail]) tail++
  const mark = (lines: string[], other: string[]): Line[] => {
    const left = new Map<string, number>()
    for (const l of other.slice(head, other.length - tail)) left.set(l, (left.get(l) ?? 0) + 1)
    return lines.map((text, i) => {
      if (i < head || i >= lines.length - tail) return { text, changed: false }
      const n = left.get(text) ?? 0
      if (n > 0) left.set(text, n - 1)
      return { text, changed: n === 0 }
    })
  }
  return { before: mark(la, lb), after: mark(lb, la) }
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
