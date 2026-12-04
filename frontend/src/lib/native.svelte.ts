// Native dialogs of the desktop window (pywebview's js_api, `WindowApi` in api/gui.py). In a
// plain browser (`npm run dev` without the window) they are missing and the views hide them.
type PywebviewApi = { pick_folder(start: string | null): Promise<string | null> }
type WithPywebview = Window & { pywebview?: { api?: Partial<PywebviewApi> } }

const host = window as WithPywebview
let ready = $state(typeof host.pywebview?.api?.pick_folder === 'function')
window.addEventListener('pywebviewready', () => {
  ready = typeof host.pywebview?.api?.pick_folder === 'function'
})

export const native = {
  get available(): boolean {
    return ready
  },
}

/** The folder chosen in the system dialog, or null if cancelled or unavailable. */
export async function pickFolder(start: string | null = null): Promise<string | null> {
  const pick = host.pywebview?.api?.pick_folder
  return pick ? await pick(start) : null
}

/** Resolves true once the native dialogs are there, false after `ms` (used by the selftest). */
export function whenNative(ms: number): Promise<boolean> {
  if (ready) return Promise.resolve(true)
  return new Promise((resolve) => {
    const timer = setTimeout(() => resolve(false), ms)
    window.addEventListener('pywebviewready', () => {
      clearTimeout(timer)
      resolve(typeof host.pywebview?.api?.pick_folder === 'function')
    })
  })
}
