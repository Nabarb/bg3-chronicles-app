<script lang="ts">
  let { done = 0, total = 0, label }: { done?: number; total?: number; label: string } = $props()
  const pct = $derived(total > 0 ? Math.min(100, Math.round((done / total) * 100)) : 0)
</script>

<div
  class="track"
  role="progressbar"
  aria-label={label}
  aria-valuemin="0"
  aria-valuemax="100"
  aria-valuenow={pct}
>
  <div class="fill" style:width="{pct}%"></div>
</div>

<style>
  .track {
    height: 10px;
    border-radius: 5px;
    background: var(--track);
    overflow: hidden;
  }
  .fill {
    height: 100%;
    background: var(--gold);
    transition: width 120ms linear;
  }
</style>
