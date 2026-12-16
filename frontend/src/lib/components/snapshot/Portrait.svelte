<script lang="ts">
  // A character portrait of one snapshot (M1-28); nothing while it loads or when it is missing.
  import { authImage } from '../../auth-image.svelte'
  import { campaignUrl } from '../../campaign.svelte'

  let { snapshot, template, alt, size = 64 }: { snapshot: string; template: string; alt: string; size?: number } =
    $props()
  const image = authImage(
    () => campaignUrl(`/snapshots/${encodeURIComponent(snapshot)}/portraits/${encodeURIComponent(template)}`),
  )
</script>

{#if image.url}<img src={image.url} {alt} style:width="{size}px" style:height="{size}px" />{/if}

<style>
  img {
    flex: none;
    object-fit: cover;
    border-radius: var(--radius);
    border: 1px solid var(--line-soft);
    background: var(--track);
  }
</style>
