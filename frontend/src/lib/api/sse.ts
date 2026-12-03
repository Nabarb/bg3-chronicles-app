// Job progress over Server-Sent Events, read with fetch so the token travels in a header
// (EventSource cannot set one, and the token must never appear in a URL).
import { ApiError, authHeaders, errorFromResponse, type JobView } from './client'

export async function followJob(
  id: string,
  onView: (view: JobView) => void,
  signal?: AbortSignal,
): Promise<JobView> {
  const res = await fetch(`/api/jobs/${encodeURIComponent(id)}/events`, {
    headers: authHeaders(),
    signal,
  })
  if (!res.ok || !res.body) throw await errorFromResponse(res)
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader()
  let buffer = ''
  let last: JobView | undefined
  for (;;) {
    const { value, done } = await reader.read()
    if (done) break
    buffer += value
    let end: number
    while ((end = buffer.indexOf('\n\n')) >= 0) {
      const block = buffer.slice(0, end)
      buffer = buffer.slice(end + 2)
      const data = block
        .split('\n')
        .filter((line) => line.startsWith('data: '))
        .map((line) => line.slice(6))
        .join('\n')
      if (data) {
        last = JSON.parse(data) as JobView
        onView(last)
      }
    }
  }
  if (!last) throw new ApiError('stream_ended')
  return last
}
