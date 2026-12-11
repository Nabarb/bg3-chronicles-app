// Uniform error handling: every failure becomes a code with parameters, shown by ErrorBanner.
import { ApiError } from './api/client'
import { has, t } from './i18n.svelte'

export type Shown = { id: number; code: string; params: Record<string, unknown> }

let next = 1
let list = $state<Shown[]>([])

export const errors = {
  get list(): Shown[] {
    return list
  },
}

export function report(err: unknown): void {
  if (err instanceof DOMException && err.name === 'AbortError') return
  const e = err instanceof ApiError ? err : new ApiError('unexpected', { detail: String(err) })
  list = [...list.filter((x) => x.code !== e.code), { id: next++, code: e.code, params: e.params }]
}

/** Forget every error shown (another campaign was opened: they were about the old one). */
export function clearErrors(): void {
  list = []
}

export function dismiss(id: number): void {
  list = list.filter((x) => x.id !== id)
}

/** The text for an error code: `error_<code>`, or the generic message for unknown codes. */
export function describe(e: { code: string; params: Record<string, unknown> }): string {
  const key = `error_${e.code}`
  return has(key) ? t(key, e.params) : t('error_unknown', { code: e.code })
}

window.addEventListener('unhandledrejection', (ev) => report(ev.reason))
