// Light and dark theme: `system` follows Windows; the choice is kept in localStorage.
export type ThemeMode = 'system' | 'light' | 'dark'

const STORAGE = 'bg3c.theme'
const media = window.matchMedia('(prefers-color-scheme: dark)')

function initial(): ThemeMode {
  const saved = localStorage.getItem(STORAGE)
  return saved === 'light' || saved === 'dark' ? saved : 'system'
}

let mode = $state<ThemeMode>(initial())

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
    if (value === 'system') localStorage.removeItem(STORAGE)
    else localStorage.setItem(STORAGE, value)
    apply()
  },
}
