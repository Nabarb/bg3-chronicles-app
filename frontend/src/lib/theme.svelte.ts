// Light and dark theme: `system` follows Windows; the choice is kept in
// config.toml (see config.svelte.ts), because the app window forgets localStorage when it closes.
export type ThemeMode = 'system' | 'light' | 'dark'

const media = window.matchMedia('(prefers-color-scheme: dark)')

let mode = $state<ThemeMode>('system')

function apply(): void {
  const dark = mode === 'dark' || (mode === 'system' && media.matches)
  document.documentElement.dataset.theme = dark ? 'dark' : 'light'
}

media.addEventListener('change', apply)
apply()

export const theme = {
  get mode(): ThemeMode {
    return mode
  },
  set mode(value: ThemeMode) {
    mode = value
    apply()
  },
}
