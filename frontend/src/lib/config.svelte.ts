// Global configuration (config.toml, kept by the API): the wizard's choices and Settings.
// The interface language saved there wins over the browser's memory, so it survives a new
// WebView2 profile; "null" in the file means "follow Windows".
import { api, call, type Schemas } from './api/client'
import { report } from './errors.svelte'
import { i18n, type Locale } from './i18n.svelte'
import { theme, type ThemeMode } from './theme.svelte'

export type SetupStatus = Schemas['SetupStatus']
export type ConfigUpdate = Schemas['ConfigUpdate']

let current = $state<SetupStatus | null>(null)

export const setup = {
  get status(): SetupStatus | null {
    return current
  },
}

/** The features that use a language model are on (M4-10); off until the configuration is read. */
export const ai = {
  get on(): boolean {
    return current?.ai_enabled ?? false
  },
}

function apply(status: SetupStatus): SetupStatus {
  current = status
  const lang = status.ui_language ?? status.system_language
  if (lang !== i18n.locale) i18n.locale = lang
  const mode = status.theme ?? 'system'
  if (mode !== theme.mode) theme.mode = mode
  return status
}

/** Reload what the API knows (game, lookup cache, configuration). */
export async function loadStatus(): Promise<SetupStatus | null> {
  try {
    return apply(await call(api.GET('/api/setup/status')))
  } catch (err) {
    report(err)
    return null
  }
}

/** Save some fields of the configuration; errors are thrown to the caller. */
export async function updateConfig(body: ConfigUpdate): Promise<SetupStatus> {
  return apply(await call(api.PUT('/api/setup/config', { body })))
}

/** Change the interface language at once and remember it in the configuration. */
export async function setLanguage(locale: Locale): Promise<void> {
  i18n.locale = locale
  try {
    await updateConfig({ ui_language: locale })
  } catch (err) {
    report(err)
  }
}

/** Change the theme at once and remember it in the configuration. */
export async function setTheme(mode: ThemeMode): Promise<void> {
  theme.mode = mode
  try {
    await updateConfig({ theme: mode === 'system' ? null : mode })
  } catch (err) {
    report(err)
  }
}

export async function completeSetup(): Promise<void> {
  apply(await call(api.POST('/api/setup/complete')))
}
