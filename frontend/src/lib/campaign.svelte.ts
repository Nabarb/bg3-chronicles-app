// The open campaign (M3-05, ADR-017). Switching campaign happens in the library: the API opens
// another campaign, then `switched()` bumps `epoch`, which remounts the page on screen (so it
// reloads its data) and clears what other modules keep about the old campaign. The routes of a
// campaign carry its library id (`/api/campaigns/{campaign}/…`, M3-06): `cid()` gives it.
import { api, ApiError, call, type Schemas } from './api/client'
import { clearErrors, report } from './errors.svelte'

export type CampaignInfo = Schemas['CampaignInfo']

let info = $state<CampaignInfo | null>(null)
let loaded = $state(false)
let epoch = $state(0)
const resets: (() => void)[] = []

export const openCampaign = {
  get info(): CampaignInfo | null {
    return info
  },
  get loaded(): boolean {
    return loaded
  },
  /** Grows at every switch; a job that ends after it belongs to another campaign. */
  get epoch(): number {
    return epoch
  },
}

/** The library id of the open campaign, for `params.path.campaign`; `no_campaign` without one. */
export function cid(): string {
  const id = info?.id
  if (!id) throw new ApiError('no_campaign')
  return id
}

/** An address under the open campaign's routes, for a raw `fetch` or an image: `rest` starts with `/`. */
export function campaignUrl(rest: string): string {
  return `/api/campaigns/${encodeURIComponent(cid())}${rest}`
}

/** Register what to forget when the open campaign changes. */
export function onSwitch(reset: () => void): void {
  resets.push(reset)
}

export async function loadCampaign(): Promise<CampaignInfo | null> {
  try {
    info = (await call(api.GET('/api/campaign'))) ?? null
  } catch (err) {
    report(err)
  } finally {
    loaded = true
  }
  return info
}

/** The API has opened another campaign (or closed it): reload everything that depends on it. */
export async function switched(): Promise<CampaignInfo | null> {
  epoch += 1
  clearErrors()
  for (const reset of resets) reset()
  return loadCampaign()
}
