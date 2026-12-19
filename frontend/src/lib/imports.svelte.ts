// Imports into the open campaign (M1-16): from the game's save folder with one click, or from a
// zip dropped anywhere on the window. The session label typed in the save browser applies to
// both. `finished` grows when an import ends, so views showing saves or snapshots can reload.
import { api, ApiError, authHeaders, call, errorFromResponse, type JobView } from './api/client'
import { report } from './errors.svelte'
import { campaignUrl, cid, onSwitch, openCampaign } from './campaign.svelte'
import { track } from './jobs.svelte'

export type ImportItem = { job: string; source: string; zip: boolean }
/** A save imported from another playthrough than the campaign's (M2-16): a warning only. */
export type OtherRun = { job: string; source: string; leader: string | null; save_time: string | null }

let label = $state('')
let items = $state<ImportItem[]>([])
let bySave = $state<Record<string, string>>({})
let finished = $state(0)
let otherRuns = $state<OtherRun[]>([])

export const imports = {
  get label(): string {
    return label
  },
  set label(value: string) {
    label = value
  },
  get items(): ImportItem[] {
    return items
  },
  /** The job importing save folder `folder`, if one was started in this session. */
  jobFor(folder: string): string | undefined {
    return bySave[folder]
  },
  get finished(): number {
    return finished
  },
  /** Imports that turned out to be of another playthrough, newest first. */
  get otherRuns(): OtherRun[] {
    return otherRuns
  },
  dismiss(job: string): void {
    otherRuns = otherRuns.filter((w) => w.job !== job)
  },
}

// another campaign (M3-05): its imports and warnings are not this one's
onSwitch(() => {
  items = []
  bySave = {}
  otherRuns = []
  label = ''
})

function sessionLabel(): string | undefined {
  return label.trim() || undefined
}

async function follow(view: JobView, source: string, zip: boolean): Promise<void> {
  const epoch = openCampaign.epoch
  items = [{ job: view.id, source, zip }, ...items.filter((i) => i.job !== view.id)]
  if (!zip) bySave = { ...bySave, [source]: view.id }
  const end = await track(view).catch(() => null)
  if (end?.state === 'failed') report(new ApiError('job_failed', { error: end.error }))
  const other = end?.state === 'done' ? (end.result?.other_run as Omit<OtherRun, 'job' | 'source'> | null) : null
  if (other && epoch === openCampaign.epoch) otherRuns = [{ job: view.id, source, leader: other.leader, save_time: other.save_time }, ...otherRuns]
  finished += 1
}

/** Import a save; with `regenerate`, a save already in the campaign regenerates its snapshot
 * (M1-27). `campaign` imports into another campaign of the library than the open one: the one
 * following the save's playthrough (M3-07). */
export async function importSave(folder: string, regenerate = false, campaign?: string): Promise<void> {
  let view: JobView
  try {
    view = await call(
      api.POST('/api/campaigns/{campaign}/snapshots/import', { params: { path: { campaign: campaign ?? cid() } }, body: { save: folder, session_label: sessionLabel(), regenerate } }),
    )
  } catch (err) {
    report(err)
    return
  }
  await follow(view, folder, false)
}

/** Send a zip as the request body (streamed by the API to a temporary file). */
export async function importZip(file: File): Promise<void> {
  const query = new URLSearchParams()
  const l = sessionLabel()
  if (l) query.set('session_label', l)
  let view: JobView
  try {
    const res = await fetch(campaignUrl(`/snapshots/import-zip?${query}`), {
      method: 'POST',
      headers: { ...authHeaders(), 'Content-Type': 'application/zip' },
      body: file,
    })
    if (!res.ok) throw await errorFromResponse(res)
    view = (await res.json()) as JobView
  } catch (err) {
    report(err instanceof ApiError ? err : new ApiError('network'))
    return
  }
  await follow(view, file.name, true)
}

/** The zip files among dropped files (a save folder sent by a friend). */
export function zipsIn(files: FileList | null | undefined): File[] {
  return Array.from(files ?? []).filter((f) => f.name.toLowerCase().endsWith('.zip'))
}
