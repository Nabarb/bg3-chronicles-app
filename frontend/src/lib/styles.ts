// The styles of the journal (M4-11): the app's are named by the interface, the user's by them.
import type { Schemas } from './api/client'
import { t } from './i18n.svelte'

export function styleName(s: Pick<Schemas['DraftStyle'], 'id' | 'name'>): string {
  return s.name ?? t(`style_${s.id}`)
}
