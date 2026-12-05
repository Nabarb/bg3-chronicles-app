// Images from the API need the token header, so they are fetched as blobs and shown through an
// object URL, not loaded by <img src>. Call from a component's script: the URL follows `src`
// and is revoked when it changes or the component goes away.
import { authHeaders } from './api/client'

export function authImage(src: () => string | null): { readonly url: string | null } {
  let url = $state<string | null>(null)
  $effect(() => {
    const path = src()
    let objectUrl: string | null = null
    let alive = true
    url = null
    if (path) {
      fetch(path, { headers: authHeaders() })
        .then((r) => (r.ok ? r.blob() : null))
        .then((blob) => {
          if (blob && alive) url = objectUrl = URL.createObjectURL(blob)
        })
        .catch(() => {})
    }
    return () => {
      alive = false
      if (objectUrl) URL.revokeObjectURL(objectUrl)
    }
  })
  return {
    get url() {
      return url
    },
  }
}
