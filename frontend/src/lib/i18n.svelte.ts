// Interface language (ADR-009): messages compiled by Paraglide JS from messages/en.json and
// it.json (English is the reference). The locale comes from the user's choice (localStorage),
// else from the Windows language (navigator.languages in WebView2), else English.
//
// Switching language never reloads the page (a reload would drop jobs being followed): `t()`
// passes the reactive locale to every message, so Svelte re-renders what depends on it.
import { m } from './paraglide/messages.js'
import { getLocale, locales, setLocale, type Locale } from './paraglide/runtime.js'

export { locales, type Locale }
export type Key = keyof typeof m

type Message = (inputs: Record<string, unknown>, options: { locale: Locale }) => string
const messages = m as unknown as Record<string, Message>

let current = $state<Locale>(getLocale())
document.documentElement.lang = current

export const i18n = {
  get locale(): Locale {
    return current
  },
  set locale(value: Locale) {
    setLocale(value, { reload: false })
    current = value
    document.documentElement.lang = value
  },
}

/** The message `key` in the current language. Keys built at run time (error codes, job phases)
 * that have no message come back as the key itself, so a gap is visible, never blank. */
export function t(key: Key | (string & {}), params: Record<string, unknown> = {}): string {
  const message = messages[key]
  return message ? message(params, { locale: current }) : key
}

/** Whether a message exists (used to pick a generic text for unknown error codes). */
export function has(key: string): boolean {
  return key in messages
}
