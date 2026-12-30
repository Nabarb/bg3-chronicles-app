// Craig recordings (M2-02): recognise a Craig zip in the browser from its central directory
// (without reading the audio), upload it into a session as a job, and remember a zip dropped
// elsewhere until its session page opens. The consent reminder is shown before the first import.
import { ApiError, authHeaders, errorFromResponse, type JobView } from './api/client'
import { campaignUrl, onSwitch } from './campaign.svelte'
import { setup, updateConfig } from './config.svelte'
import { report } from './errors.svelte'
import { track } from './jobs.svelte'

const TRACK = /^\d{1,3}-[^/\\:]{1,80}\.(aac|flac|ogg|opus|wav|m4a)$/i
const MAX_CENTRAL = 4 << 20 // a Craig zip lists a handful of files

/** Names of the files inside a zip, read from its central directory (zip64 included). */
export async function zipNames(file: Blob): Promise<string[]> {
  const tailSize = Math.min(file.size, 65536 + 22)
  const tail = new DataView(await file.slice(file.size - tailSize).arrayBuffer())
  let eocd = -1
  for (let i = tailSize - 22; i >= 0; i--) {
    if (tail.getUint32(i, true) === 0x06054b50) {
      eocd = i
      break
    }
  }
  if (eocd < 0) return []
  let size = tail.getUint32(eocd + 12, true)
  let offset = tail.getUint32(eocd + 16, true)
  if ((offset === 0xffffffff || size === 0xffffffff) && eocd >= 20 && tail.getUint32(eocd - 20, true) === 0x07064b50) {
    const at = Number(tail.getBigUint64(eocd - 12, true))
    const rec = new DataView(await file.slice(at, at + 56).arrayBuffer())
    if (rec.byteLength < 56 || rec.getUint32(0, true) !== 0x06064b50) return []
    size = Number(rec.getBigUint64(40, true))
    offset = Number(rec.getBigUint64(48, true))
  }
  if (size > MAX_CENTRAL || offset + size > file.size) return []
  const cd = new DataView(await file.slice(offset, offset + size).arrayBuffer())
  const names: string[] = []
  const decoder = new TextDecoder()
  let p = 0
  while (p + 46 <= cd.byteLength && cd.getUint32(p, true) === 0x02014b50) {
    const nameLen = cd.getUint16(p + 28, true)
    const extra = cd.getUint16(p + 30, true)
    const comment = cd.getUint16(p + 32, true)
    names.push(decoder.decode(new Uint8Array(cd.buffer, cd.byteOffset + p + 46, nameLen)))
    p += 46 + nameLen + extra + comment
  }
  return names
}

/** A Craig zip has `info.txt` and numbered tracks such as `1-name.aac` at its top level. */
export async function isCraigZip(file: File): Promise<boolean> {
  try {
    const names = await zipNames(file)
    return names.includes('info.txt') && names.some((n) => TRACK.test(n))
  } catch {
    return false
  }
}

export const consent = {
  get given(): boolean {
    return setup.status?.recording_consent ?? false
  },
  give(): void {
    updateConfig({ recording_consent: true }).catch(report)
  },
}

// a Craig zip dropped on another page, waiting for its session page; `created` when the session
// was made for it (and is removed again if the import does not go through)
export type Dropped = { session: string; file: File; created: boolean }
let pending = $state<Dropped | null>(null)
onSwitch(() => (pending = null)) // its session is in the campaign left behind

export const dropped = {
  get pending(): Dropped | null {
    return pending
  },
  set(session: string, file: File, created: boolean): void {
    pending = { session, file, created }
  },
  /** The zip waiting for `session`, removed from the queue. */
  take(session: string): Dropped | null {
    if (pending?.session !== session) return null
    const d = pending
    pending = null
    return d
  },
}

/** Upload a Craig zip as the recording of a session; resolves with the final job view (or null
 * when the upload was refused, the error already reported). */
export async function importRecording(
  session: string,
  file: File,
  replace: boolean,
  onStart: (view: JobView) => void,
): Promise<JobView | null> {
  let view: JobView
  try {
    const query = replace ? '?replace=true' : ''
    const res = await fetch(campaignUrl(`/sessions/${encodeURIComponent(session)}/recording${query}`), {
      method: 'POST',
      headers: { ...authHeaders(), 'Content-Type': 'application/zip' },
      body: file,
    })
    if (!res.ok) throw await errorFromResponse(res)
    view = (await res.json()) as JobView
  } catch (err) {
    report(err instanceof ApiError ? err : new ApiError('network'))
    return null
  }
  onStart(view)
  const end = await track(view).catch(() => null)
  if (end?.state === 'failed') {
    report(end.error_code ? new ApiError(end.error_code, end.error_params ?? {}) : new ApiError('job_failed', { error: end.error }))
  }
  return end
}
