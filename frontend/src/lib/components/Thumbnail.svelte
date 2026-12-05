<script lang="ts">
  import { authImage } from '../auth-image.svelte'

  let { save, alt, wide = false }: { save: string; alt: string; wide?: boolean } = $props()
  const image = authImage(() => `/api/saves/${encodeURIComponent(save)}/thumbnail`)
</script>

{#if image.url}<img src={image.url} {alt} class:wide />{:else}<div class="blank" class:wide></div>{/if}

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
  .wide {
    width: 100%;
    height: auto;
    aspect-ratio: 16 / 9;
    display: block;
  }
</style>
