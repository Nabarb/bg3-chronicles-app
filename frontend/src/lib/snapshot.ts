// Shapes of the extraction outputs (docs/formats.md) as the snapshot view reads them, and the
// small transformations it needs. Everything is optional: older or partial extractions (no
// lookup tables, no game texts, no ECS block) must still render.
import { has, t } from './i18n.svelte'

export type Roll = {
  who: string
  skill: string | number
  ability: string | number
  success: boolean | null
  passive: boolean
  after_line?: string
}
export type Dialog = {
  file: string
  day: number | null
  t: number | null
  rolls: Roll[]
  speaker: string
  place: string
  lines?: { who: string; text: string }[]
}
export type Member = {
  name: string | null
  cls: string | null
  sub: string | null
  race: string | null
  origin: string | null
  level: number | null
  xp: number | null
  player: string | null
}
export type Sheet = {
  template: string
  name: string | null
  internal?: string | null
  level: number | null
  xp: number | null
  hp: [number, number] | null
  abilities: Record<string, number> | null
  classes: { cls: string | null; sub: string | null; level: number }[] | null
}
export type Quest = { category: string; objective: string | null; steps: string[]; disabled: boolean | null }
export type State = {
  save_time?: string
  level?: string
  game_version?: string
  difficulty?: string | string[]
  leader?: string
  mods?: string[]
  game_time_s?: number
  game_day?: number
  party?: Member[]
  quests?: Record<string, Quest>
  quest_titles?: Record<string, string | null>
  dialogs?: Dialog[]
  waypoints?: string[]
  flags_true?: string[]
  flags_false?: string[]
  flags_unresolved?: number
  inventory?: Record<string, string[]>
  inventory_names?: Record<string, string[]>
  ecs?: {
    party?: Sheet[]
    players?: Sheet[]
    approval?: { companion: string; internal?: string; towards: Record<string, number> }[]
    dead_globals?: { name: string; internal?: string }[]
    days_passed?: number
    camp_supplies?: number
  }
}
export type Texts = {
  quests?: Record<string, { title: string | null; steps: { id: string; text?: string }[] }>
  /** item id -> name (state_text.json 2+); `inventory_names` is sorted apart from the ids */
  items?: Record<string, string>
}

export const ABILITIES = ['STR', 'DEX', 'CON', 'INT', 'WIS', 'CHA'] as const
const GUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i

export function isGuid(value: string | null | undefined): boolean {
  return !!value && GUID.test(value)
}

/** portraits.json (M1-28): one image per character, by template. */
export type Portrait = { template: string; name: string | null; internal: string | null; file: string }
export type Portraits = { portraits?: Portrait[] }

/** A party member with its ECS sheet (HP, abilities, multiclass), matched by name, or by origin
 * for companions (the legacy `party` gives them no name); `portrait` is the template of its
 * portrait, matched by the sheet's template, else by name. */
export type PartyCard = { member: Member | null; sheet: Sheet | null; name: string; portrait: string | null }

export function partyCards(state: State, portraits: Portraits | null = null): PartyCard[] {
  const sheets = [...(state.ecs?.party ?? [])]
  const images = portraits?.portraits ?? []
  const portraitOf = (sheet: Sheet | null, name: string): string | null =>
    (images.find((p) => sheet?.template && p.template === sheet.template) ?? images.find((p) => p.name === name))
      ?.template ?? null
  const cards: PartyCard[] = (state.party ?? []).map((member) => {
    const key = member.name ?? member.origin
    const i = sheets.findIndex((s) => s.name && s.name === key)
    const sheet = i >= 0 ? sheets.splice(i, 1)[0] : null
    const name = member.name ?? sheet?.name ?? member.origin ?? '?'
    return { member, sheet, name, portrait: portraitOf(sheet, name) }
  })
  for (const sheet of sheets) {
    const name = sheet.name ?? '?'
    cards.push({ member: null, sheet, name, portrait: portraitOf(sheet, name) })
  }
  return cards
}

export type QuestView = {
  id: string
  title: string | null
  category: string
  completed: boolean
  disabled: boolean
  steps: { id: string; text: string | null }[]
}

export function questViews(state: State, texts: Texts | null): QuestView[] {
  return Object.entries(state.quests ?? {}).map(([id, q]) => {
    const local = texts?.quests?.[id]
    const stepText = new Map((local?.steps ?? []).map((s) => [s.id, s.text ?? null]))
    const title = local?.title ?? state.quest_titles?.[id] ?? null
    return {
      id,
      // "%%% EMPTY" and the like are the game's placeholders for untitled quests
      title: title && !title.startsWith('%%%') ? title : null,
      category: q.category,
      completed: q.category === 'CompletedQuests',
      disabled: q.disabled === true,
      steps: q.steps.map((s) => ({ id: s, text: stepText.get(s) ?? null })),
    }
  })
}

/** Items of one owner, grouped: resolved name, internal id, count. */
export type ItemRow = { id: string; name: string; count: number }

export function inventoryRows(state: State, texts: Texts | null, owner: string): ItemRow[] {
  const names = texts?.items ?? {}
  const rows = new Map<string, ItemRow>()
  for (const id of state.inventory?.[owner] ?? []) {
    const row = rows.get(id)
    if (row) row.count += 1
    else rows.set(id, { id, name: names[id] ?? id, count: 1 })
  }
  return [...rows.values()].sort((a, b) => a.name.localeCompare(b.name))
}

/** Skill of a roll in the interface language ("check" is a plain ability check). */
export function skillName(roll: Roll): string {
  if (typeof roll.skill === 'string' && roll.skill !== 'check') {
    const key = `skill_${roll.skill.toLowerCase()}`
    return has(key) ? t(key) : roll.skill
  }
  return abilityName(roll.ability)
}

/** "Who: skill (passive) ✓" for one roll. */
export function rollText(r: Roll): string {
  const passive = r.passive ? ` (${t('snapshot_passive')})` : ''
  const mark = r.success === true ? ' ✓' : r.success === false ? ' ✗' : ''
  return `${r.who}: ${skillName(r)}${passive}${mark}`
}

export function abilityName(ability: string | number | null | undefined): string {
  if (typeof ability !== 'string' || ability === 'None') return '?'
  const key = `ability_${ability.toLowerCase()}`
  return has(key) ? t(key) : ability
}

export function modifier(score: number): string {
  const m = Math.floor((score - 10) / 2)
  return m >= 0 ? `+${m}` : `${m}`
}

/** Case-insensitive match on any of the given texts. */
export function matches(query: string, ...texts: (string | null | undefined)[]): boolean {
  const q = query.trim().toLowerCase()
  return !q || texts.some((x) => x?.toLowerCase().includes(q))
}
