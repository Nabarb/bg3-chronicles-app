<script lang="ts">
  import type { JobView } from '../api/client'
  import { t } from '../i18n.svelte'
  import { cancel, TERMINAL } from '../jobs.svelte'
  import ProgressBar from './ProgressBar.svelte'

  let { job }: { job: JobView } = $props()
  const p = $derived(job.progress)
  const running = $derived(!TERMINAL.has(job.state))
  const tone = $derived(job.state === 'done' ? 'good' : job.state === 'failed' ? 'bad' : '')
  // phases counted in bytes (downloads, copies) read better in MB with a percentage
  const BYTES = new Set(['engine', 'model', 'cuda', 'zip_hash', 'tracks'])
  const amount = $derived.by(() => {
    if (!p) return ''
    if (!BYTES.has(p.phase) || !p.total) return t('job_amount', { done: p.done, total: p.total })
    const mb = (n: number): string => (n / 2 ** 20).toFixed(0)
    return t('job_amount_mb', { done: mb(p.done), total: mb(p.total), percent: Math.floor((100 * p.done) / p.total) })
  })
</script>

<div class="job" aria-live="polite">
  <div class="head">
    <span>{t(`job_kind_${job.kind}`)}</span>
    {#if p}<span class="muted">{t(`job_phase_${p.phase}`)} · {amount}</span>{/if}
    <span class="pill {tone}">{t(`job_state_${job.state}`)}</span>
  </div>
  <ProgressBar done={p?.done} total={p?.total} label={t(`job_kind_${job.kind}`)} />
  {#if running}
    <button onclick={() => cancel(job.id)}>{t('job_cancel')}</button>
  {/if}
</div>

<style>
  .job {
    display: flex;
    flex-direction: column;
    gap: 10px;
  }
  .head {
    display: flex;
    align-items: center;
    gap: 12px;
  }
  .head .pill {
    margin-left: auto;
  }
  button {
    align-self: flex-start;
  }
</style>
