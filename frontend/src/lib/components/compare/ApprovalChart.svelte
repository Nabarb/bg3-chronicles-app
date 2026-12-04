<script lang="ts">
  // Approval A -> B (M1-18): one row per companion and player whose value changed, on one shared
  // -100..100 scale. Hollow dot = A, filled dot = B, the line between them is the change; the
  // numbers are written next to it, so the chart never relies on color alone.
  import { approvalX, signed, type ApprovalEntry } from '../../compare'
  import { t } from '../../i18n.svelte'

  let { entries }: { entries: ApprovalEntry[] } = $props()

  const rows = $derived(
    [...entries].sort(
      (x, y) => (x.companion ?? '').localeCompare(y.companion ?? '') || Math.abs(y.delta ?? 0) - Math.abs(x.delta ?? 0),
    ),
  )
  const ticks = [-100, -50, 0, 50, 100]

  function tip(e: ApprovalEntry): string {
    return t('compare_approval_tip', {
      companion: e.companion ?? '?',
      towards: e.towards,
      before: e.before ?? '—',
      after: e.after ?? '—',
      delta: signed(e.delta),
    })
  }
</script>

<div class="legend muted" aria-hidden="true">
  <span><span class="dot hollow"></span> {t('compare_side_a')}</span>
  <span><span class="dot"></span> {t('compare_side_b')}</span>
</div>
<div class="chart" role="table" aria-label={t('compare_approval')}>
  <div class="row axis" aria-hidden="true">
    <span></span>
    <span class="track">
      {#each ticks as tick (tick)}<span class="tick" style:left="{approvalX(tick)}%">{tick}</span>{/each}
    </span>
    <span></span>
  </div>
  {#each rows as e (e.path)}
    {@const a = approvalX(e.before)}
    {@const b = approvalX(e.after)}
    <div class="row" role="row" title={tip(e)}>
      <span class="who" role="cell"><strong>{e.companion ?? '?'}</strong> <span class="muted">→ {e.towards}</span></span>
      <span class="track" role="cell" aria-label={tip(e)}>
        <span class="zero"></span>
        <span class="span" style:left="{Math.min(a, b)}%" style:width="{Math.abs(b - a)}%"></span>
        {#if e.before != null}<span class="dot hollow" style:left="{a}%"></span>{/if}
        <span class="dot" style:left="{b}%"></span>
      </span>
      <span class="num" role="cell">{e.before ?? '—'} → {e.after ?? '—'} <strong>{signed(e.delta)}</strong></span>
    </div>
  {/each}
</div>

<style>
  .legend {
    display: flex;
    gap: 16px;
    font-size: 12px;
    margin-bottom: 6px;
  }
  .legend .dot {
    position: static;
    display: inline-block;
    transform: none;
    vertical-align: middle;
  }
  .chart {
    display: grid;
    grid-template-columns: minmax(160px, 1fr) minmax(200px, 3fr) auto;
  }
  .row {
    display: contents;
  }
  .row > span {
    padding: 6px 8px;
    border-top: 1px solid var(--line-soft);
    display: flex;
    align-items: center;
  }
  .row:hover > span {
    background: var(--hover);
  }
  .axis > span {
    border-top: none;
    padding-bottom: 0;
  }
  .track {
    position: relative;
    min-height: 22px;
  }
  .tick {
    position: absolute;
    transform: translateX(-50%);
    font-size: 11px;
    color: var(--muted);
  }
  .zero {
    position: absolute;
    left: 50%;
    top: 4px;
    bottom: 4px;
    width: 1px;
    background: var(--line);
  }
  .span {
    position: absolute;
    height: 2px;
    background: var(--gold);
  }
  .dot {
    position: absolute;
    width: 10px;
    height: 10px;
    border-radius: 50%;
    background: var(--gold-strong);
    box-shadow: 0 0 0 2px var(--card);
    transform: translateX(-50%);
  }
  .dot.hollow {
    background: var(--card);
    border: 2px solid var(--muted);
    width: 8px;
    height: 8px;
  }
  .who {
    gap: 6px;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .num {
    gap: 8px;
    white-space: nowrap;
    font-variant-numeric: tabular-nums;
    justify-content: flex-end;
  }
</style>
