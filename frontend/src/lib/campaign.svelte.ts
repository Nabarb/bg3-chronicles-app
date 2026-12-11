// The open campaign (M3-05, ADR-017). Switching campaign happens in the library: the API swaps
// the campaign every route reads, then `switched()` bumps `epoch`, which remounts the page on
// screen (so it reloads its data) and clears what other modules keep about the old campaign.
import { api, call, type Schemas } from './api/client'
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
