<script lang="ts">
  // The jobs of the whole app (M3-06), in the sidebar: a job started in one campaign keeps
  // working there when another is opened, so each row names its campaign and, for a session's
  // job, the session. Running jobs can be cancelled here; the last finished ones stay a while.
  import { onMount } from 'svelte'
  import { api, call } from '../api/client'
  import { openCampaign } from '../campaign.svelte'
  import { t } from '../i18n.svelte'
  import { cancel, jobs, refreshJobs, TERMINAL } from '../jobs.svelte'
  import { href } from '../router.svelte'
  import ProgressBar from './ProgressBar.svelte'

  const REFRESH_MS = 3000
  const FINISHED_SHOWN = 3

  let names = $state<Record<string, string>>({})

  async function loadNames(): Promise<void> {
    try {
      const lib = await call(api.GET('/api/library'))
      names = Object.fromEntries(lib.campaigns.map((c) => [c.id, c.name]))
    } catch {
      // the rows show the id until the next try
    }
  }

  onMount(() => {
    void refreshJobs()
    void loadNames()
    const timer = setInterval(() => void refreshJobs(), REFRESH_MS)
    return () => clearInterval(timer)
  })

  const running = $derived(jobs.all.filter((j) => !TERMINAL.has(j.state)))
  const finished = $derived(jobs.all.filter((j) => TERMINAL.has(j.state)).slice(0, FINISHED_SHOWN))
  const shown = $derived([...running, ...finished])

  // a campaign added since the names were read
  $effect(() => {
    if (shown.some((j) => j.campaign && !(j.campaign in names))) void loadNames()
  })

  function kindLabel(kind: string): string {
    const key = `job_kind_${kind}`
    return t(key)
  }
  function stateLabel(state: string): string {
    const key = `job_state_${state}`
    return t(key)
  }
  function campaignName(id: string | null | undefined): string {
    return id ? (names[id] ?? id) : ''
  }
</script>

{#if shown.length}
  <section class="jobs" aria-label={t('jobs_panel_title')}>
    <div class="eyebrow">{t('jobs_panel_title')}</div>
    <ul>
      {#each shown as job (job.id)}
        {@const p = job.progress}
        {@const here = !!job.campaign && job.campaign === openCampaign.info?.id}
        <li class:done={TERMINAL.has(job.state)}>
          <div class="head">
            <span class="kind">{kindLabel(job.kind)}</span>
            <span class="pill {job.state === 'failed' ? 'bad' : job.state === 'done' ? 'good' : ''}">{stateLabel(job.state)}</span>
          </div>
          {#if job.campaign}
            <div class="where muted">
              <span class:current={here}>{campaignName(job.campaign)}</span>
              {#if job.session}
                ·
                {#if here}<a href={href('sessions', job.session)}>{job.session}</a>{:else}{job.session}{/if}
              {/if}
            </div>
          {/if}
          {#if !TERMINAL.has(job.state)}
            <ProgressBar done={p?.done} total={p?.total} label={kindLabel(job.kind)} />
            <button class="cancel" onclick={() => cancel(job.id)}>{t('job_cancel')}</button>
          {/if}
        </li>
      {/each}
    </ul>
  </section>
{/if}

<style>
  .jobs {
    margin: 12px 0 4px;
    padding: 12px 10px 0;
    border-top: 1px solid var(--line);
  }
  .eyebrow {
    font-size: 11px;
    letter-spacing: 0.08em;
    text-transform: uppercase;
    color: var(--muted);
    margin-bottom: 8px;
  }
  ul {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
    gap: 10px;
  }
  li {
    display: flex;
    flex-direction: column;
    gap: 4px;
    font-size: 13px;
  }
  li.done {
    opacity: 0.75;
  }
  .head {
    display: flex;
    align-items: center;
    gap: 6px;
  }
  .kind {
    flex: 1;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .where {
    font-size: 12px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .where .current {
    color: var(--gold);
  }
  .cancel {
    align-self: flex-start;
    font-size: 12px;
    padding: 2px 8px;
  }
</style>
