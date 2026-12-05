// Shared by the Sessions list and the session page (M2-01).
import type { Schemas } from './api/client'
import { i18n, t } from './i18n.svelte'

export type SessionEntry = Schemas['SessionEntry']
export type SessionStage = keyof SessionEntry['stages']
export const stages: SessionStage[] = ['snapshots', 'recording', 'transcript', 'drafts']

export function sessionTitle(s: { number: number; label: string | null }): string {
  return s.label ? t('session_title_label', { number: s.number, label: s.label }) : t('session_title', { number: s.number })
}

export function playedOn(day: string): string {
  // a calendar day, not an instant: format it at noon so no time zone moves it
  return new Date(`${day}T12:00:00`).toLocaleDateString(i18n.locale, { dateStyle: 'long' })
}
