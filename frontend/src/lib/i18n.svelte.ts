// Minimal catalogs (ADR-009): every visible string comes from messages/en.json and it.json.
// M1-23 replaces this helper with Paraglide JS and adds the parity checks.
import en from '../../messages/en.json'
import it from '../../messages/it.json'

export type Locale = 'en' | 'it'
export type Key = keyof typeof en

const catalogs: Record<Locale, Record<string, string>> = { en, it }
const STORAGE = 'bg3c.locale'

function initial(): Locale {
  const saved = localStorage.getItem(STORAGE)
  if (saved === 'en' || saved === 'it') return saved
  return navigator.language.toLowerCase().startsWith('it') ? 'it' : 'en'
}

let current = $state<Locale>(initial())
document.documentElement.lang = current

export const i18n = {
  get locale(): Locale {
    return current
  },
  set locale(value: Locale) {
    current = value
    localStorage.setItem(STORAGE, value)
    document.documentElement.lang = value
  },
}

/** Translate `key`, replacing `{name}` with `params.name`. Unknown keys fall back to English,
 * then to the key itself (so a missing translation is visible, never blank). */
export function t(key: Key | (string & {}), params: Record<string, unknown> = {}): string {
  const text = catalogs[current][key] ?? catalogs.en[key] ?? key
  return text.replace(/\{(\w+)\}/g, (_, name: string) =>
    name in params ? String(params[name]) : `{${name}}`,
  )
}

/** Whether a key exists (used to pick a generic message for unknown error codes). */
export function has(key: string): boolean {
  return key in catalogs.en
}
