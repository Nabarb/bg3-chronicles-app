// Shared by the Sessions list and the session page (M2-01).
import type { Schemas } from './api/client'
import { i18n, t } from './i18n.svelte'

export type SessionEntry = Schemas['SessionEntry']
export type SessionStage = keyof SessionEntry['stages']
const stages: SessionStage[] = ['snapshots', 'recording', 'transcript', 'drafts']

/** The stages to show: with the AI features off the journal only where one exists (M4-10). */
export function shownStages(s: Pick<SessionEntry, 'stages'>, ai: boolean): SessionStage[] {
  return stages.filter((stage) => stage !== 'drafts' || ai || s.stages.drafts)
}

export function sessionTitle(s: { number: number; label: string | null }): string {
  return s.label ? t('session_title_label', { number: s.number, label: s.label }) : t('session_title', { number: s.number })
}

/** When a session was played (ADR-014): "21:25 → 00:10 · from the recording", or null when only
 * the day is known. */
export function playedFromTo(iv: SessionEntry['interval']): string | null {
  if (!iv.start || !iv.end) return null
  const time = (iso: string) => new Date(iso).toLocaleTimeString(i18n.locale, { timeStyle: 'short' })
  const measured = ['recording', 'log'].filter((s) => iv.sources.includes(s as never)).join('_')
  const source = iv.sources.includes('manual') ? 'manual' : measured || 'saves'
  return t('session_interval', { start: time(iv.start), end: time(iv.end), source: t(`session_interval_${source}`) })
}

export function playedOn(day: string): string {
  // a calendar day, not an instant: format it at noon so no time zone moves it
  return new Date(`${day}T12:00:00`).toLocaleDateString(i18n.locale, { dateStyle: 'long' })
}
