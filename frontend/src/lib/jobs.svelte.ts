// Jobs, followed live over SSE. The list is one for the whole app (M3-06): a job keeps working
// in the campaign it started in when another one is opened, and the panel in the sidebar shows
// every job with its campaign.
import { api, call, type JobView } from './api/client'
import { followJob } from './api/sse'
import { openCampaign } from './campaign.svelte'
import { report } from './errors.svelte'

let views = $state<Record<string, JobView>>({})
let capturesDone = $state(0)
let order = $state<string[]>([]) // ids, oldest first, as the API lists them
const followed = new Set<string>()

export const jobs = {
  get(id: string | undefined): JobView | undefined {
    return id ? views[id] : undefined
  },
  /** Every job known in this run of the page, newest first. */
  get all(): JobView[] {
    return order
      .map((id) => views[id])
      .filter((v): v is JobView => !!v)
      .reverse()
  },
}

/** Captures of the Honour Mode slot (M3-03) finished in the open campaign: views showing its
 * snapshots read this to reload. */
export const captures = {
  get done(): number {
    return capturesDone
  },
}

function remember(view: JobView): void {
  const before = views[view.id]
  if (view.kind === 'capture' && view.state === 'done' && before?.state !== 'done' && view.campaign === openCampaign.info?.id) capturesDone += 1
  views[view.id] = view
  if (!order.includes(view.id)) order = [...order, view.id]
}

/** Follow a running job not started here (another view, before a reload); errors stay quiet. */
function follow(view: JobView): void {
  if (followed.has(view.id) || TERMINAL.has(view.state)) return
  followed.add(view.id)
  followJob(view.id, remember).catch(() => followed.delete(view.id))
}

/** Read the API's list of jobs: started elsewhere, or before the page was loaded. */
export async function refreshJobs(): Promise<void> {
  try {
    const listed = await call(api.GET('/api/jobs'))
    for (const view of listed) {
      const known = views[view.id]
      if (!known || !TERMINAL.has(known.state)) remember(view)
      follow(view)
    }
  } catch {
    // the panel tries again at the next refresh
  }
}

export const TERMINAL = new Set(['done', 'failed', 'cancelled'])

/** Track a job the API just started; resolves with its final view. If another campaign was
 * opened meanwhile it never settles: the view that started the job is gone, and what it would
 * do next (reload, report) belongs to the old campaign. The job goes on, in the panel. */
export async function track(view: JobView): Promise<JobView> {
  remember(view)
  followed.add(view.id)
  const epoch = openCampaign.epoch
  let end: JobView
  try {
    end = await followJob(view.id, remember)
  } catch (err) {
    if (epoch !== openCampaign.epoch) return new Promise<JobView>(() => {})
    report(err)
    throw err
  }
  if (epoch !== openCampaign.epoch) return new Promise<JobView>(() => {})
  return end
}

export async function cancel(id: string): Promise<void> {
  try {
    views[id] = await call(api.POST('/api/jobs/{job_id}/cancel', { params: { path: { job_id: id } } }))
  } catch (err) {
    report(err)
  }
}
