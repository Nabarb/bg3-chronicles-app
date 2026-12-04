// `bg3c gui --selftest` opens the page with `?selftest=1`: check the API and a job over SSE
// from inside the real window, then report to the API, which writes the report file.
import { api, call } from './api/client'
import { followJob } from './api/sse'
import { whenNative } from './native.svelte'

export async function runSelftest(): Promise<void> {
  const checks: Record<string, unknown> = { user_agent: navigator.userAgent }
  const t0 = performance.now()
  try {
    const health = await call(api.GET('/api/health'))
    checks.health = health.status
    checks.frozen = health.frozen
    const job = await call(api.POST('/api/jobs/demo', { body: { steps: 3, delay_ms: 20 } }))
    let events = 0
    const end = await followJob(job.id, () => {
      events += 1
    })
    checks.sse_events = events
    checks.job_state = end.state
    checks.native_dialogs = await whenNative(10000)
  } catch (err) {
    checks.error = String(err)
  }
  checks.ms = Math.round(performance.now() - t0)
  await api.POST('/api/page-ready', { body: { checks } })
}
