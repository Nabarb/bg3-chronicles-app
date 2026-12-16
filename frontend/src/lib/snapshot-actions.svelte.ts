// Deleting and regenerating snapshots (M1-26, M1-27). The jobs are kept by snapshot id so the
// snapshot list and the snapshot view show the same progress; `changed` grows when one ends, so
// views can reload.
import { api, ApiError, call, type JobView } from './api/client'
import { report } from './errors.svelte'
import { cid, onSwitch } from './campaign.svelte'
import { TERMINAL, jobs, track } from './jobs.svelte'

const ALL = '*'
let byId = $state<Record<string, string>>({})
let changed = $state(0)
onSwitch(() => (byId = {})) // the snapshot ids are another campaign's

export const snapshotJobs = {
  /** The regeneration job of one snapshot, or of all of them with no id. */
  job(id?: string): JobView | undefined {
    return jobs.get(byId[id ?? ALL])
  },
  running(id?: string): boolean {
    const job = this.job(id)
    return !!job && !TERMINAL.has(job.state)
  },
  get changed(): number {
    return changed
  },
}

async function follow(key: string, view: JobView): Promise<JobView | null> {
  byId = { ...byId, [key]: view.id }
  const end = await track(view).catch(() => null)
  if (end?.state === 'failed') report(new ApiError('job_failed', { error: end.error }))
  changed += 1
  return end
}

export async function regenerate(id: string): Promise<void> {
  try {
    const view = await call(api.POST('/api/campaigns/{campaign}/snapshots/{snapshot_id}/regenerate', { params: { path: { campaign: cid(), snapshot_id: id } } }))
    await follow(id, view)
  } catch (err) {
    report(err)
  }
}

/** Regenerate every snapshot; the result lists the ones that failed. */
export async function regenerateAll(): Promise<{ regenerated: number; failed: { snapshot_id: string; code: string }[] } | null> {
  try {
    const end = await follow(ALL, await call(api.POST('/api/campaigns/{campaign}/snapshots/regenerate', { params: { path: { campaign: cid() } } })))
    return (end?.result as { regenerated: number; failed: { snapshot_id: string; code: string }[] } | null) ?? null
  } catch (err) {
    report(err)
    return null
  }
}

/** Delete a snapshot; true when it went to the recycle bin, null on error. */
export async function deleteSnapshot(id: string): Promise<boolean | null> {
  try {
    const res = await call(api.DELETE('/api/campaigns/{campaign}/snapshots/{snapshot_id}', { params: { path: { campaign: cid(), snapshot_id: id } } }))
    changed += 1
    return res.trashed
  } catch (err) {
    report(err)
    return null
  }
}
