// Jobs started from the GUI, followed live over SSE.
import { api, call, type JobView } from './api/client'
import { followJob } from './api/sse'
import { report } from './errors.svelte'

let views = $state<Record<string, JobView>>({})

export const jobs = {
  get(id: string | undefined): JobView | undefined {
    return id ? views[id] : undefined
  },
}

export const TERMINAL = new Set(['done', 'failed', 'cancelled'])

/** Track a job the API just started; resolves with its final view. */
export async function track(view: JobView): Promise<JobView> {
  views[view.id] = view
  try {
    return await followJob(view.id, (v) => {
      views[v.id] = v
    })
  } catch (err) {
    report(err)
    throw err
  }
}

export async function cancel(id: string): Promise<void> {
  try {
    views[id] = await call(api.POST('/api/jobs/{job_id}/cancel', { params: { path: { job_id: id } } }))
  } catch (err) {
    report(err)
  }
}
