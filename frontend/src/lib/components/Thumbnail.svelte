<script lang="ts">
  // Thumbnails need the token header, so they are fetched as blobs, not loaded by <img src>.
  import { authHeaders } from '../api/client'

  let { save, alt }: { save: string; alt: string } = $props()
  let url = $state<string | null>(null)

  $effect(() => {
    let objectUrl: string | null = null
    let alive = true
    fetch(`/api/saves/${encodeURIComponent(save)}/thumbnail`, { headers: authHeaders() })
      .then((r) => (r.ok ? r.blob() : null))
      .then((blob) => {
        if (blob && alive) url = objectUrl = URL.createObjectURL(blob)
      })
      .catch(() => {})
    return () => {
      alive = false
      if (objectUrl) URL.revokeObjectURL(objectUrl)
    }
  })
</script>

{#if url}<img src={url} {alt} />{:else}<div class="blank"></div>{/if}

<style>
  img,
  .blank {
    width: 96px;
    height: 54px;
    object-fit: cover;
    border-radius: 4px;
    background: var(--track);
    flex: none;
  }
</style>
