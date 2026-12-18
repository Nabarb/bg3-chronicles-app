<script lang="ts">
  // One snapshot (M1-17): what the save holds, in tabs. Two clicks from the snapshot list reach
  // any datum: open the snapshot, pick the tab. The tab stays when moving between snapshots.
  // Regenerate and delete from the header (M1-26, M1-27).
  import { api, call, type Schemas } from '../lib/api/client'
  import { cid } from '../lib/campaign.svelte'
  import JobCard from '../lib/components/JobCard.svelte'
  import JsonTree from '../lib/components/JsonTree.svelte'
  import PageHeader from '../lib/components/PageHeader.svelte'
  import Approval from '../lib/components/snapshot/Approval.svelte'
  import Dialogs from '../lib/components/snapshot/Dialogs.svelte'
  import ExportPanel from '../lib/components/snapshot/ExportPanel.svelte'
  import Flags from '../lib/components/snapshot/Flags.svelte'
  import Inventory from '../lib/components/snapshot/Inventory.svelte'
  import Party from '../lib/components/snapshot/Party.svelte'
  import Quests from '../lib/components/snapshot/Quests.svelte'
  import SnapshotActions from '../lib/components/snapshot/SnapshotActions.svelte'
  import World from '../lib/components/snapshot/World.svelte'
  import { report } from '../lib/errors.svelte'
  import { i18n, t } from '../lib/i18n.svelte'
  import { go, href, router } from '../lib/router.svelte'
  import { snapshotJobs } from '../lib/snapshot-actions.svelte'
  import { tab, tabs, type Tab } from '../lib/snapshot-tab.svelte'
  import type { Dialog, Portraits, State, Texts } from '../lib/snapshot'

  let files = $state<Schemas['SnapshotFiles'] | null>(null)
  let failed = $state(false)

  const data = $derived((files?.state ?? null) as State | null)
  const texts = $derived((files?.texts ?? null) as Texts | null)
  const portraits = $derived((files?.portraits ?? null) as Portraits | null)
  const dialogs = $derived(((files?.dialogs as { dialogs?: Dialog[] } | null)?.dialogs ?? data?.dialogs ?? []) as Dialog[])
  const meta = $derived(files?.meta as Record<string, unknown> | undefined)

  function fetchFiles(id: string): void {
    call(api.GET('/api/campaigns/{campaign}/snapshots/{snapshot_id}/files', { params: { path: { campaign: cid(), snapshot_id: id } } }))
      .then((f) => {
        if (router.param === id) files = f
      })
      .catch((err) => {
        failed = true
        report(err)
      })
  }

  $effect(() => {
    const id = router.param
    if (!id) return
    files = null
    failed = false
    fetchFiles(id)
  })

  // after a regeneration of this snapshot (or of all), read the new outputs
  let seen = snapshotJobs.changed
  $effect(() => {
    const n = snapshotJobs.changed
    const id = router.param
    if (n === seen || !id) return
    seen = n
    if (!snapshotJobs.running(id) && !snapshotJobs.running()) fetchFiles(id)
  })

  // the job card shows while the regeneration runs; the reloaded tabs show its outcome
  const regenJob = $derived(
    snapshotJobs.running(router.param ?? undefined)
      ? snapshotJobs.job(router.param ?? undefined)
      : snapshotJobs.running()
        ? snapshotJobs.job()
        : undefined,
  )

  function when(iso: unknown): string {
    return typeof iso === 'string' ? new Date(iso).toLocaleString(i18n.locale, { dateStyle: 'long', timeStyle: 'short' }) : ''
  }

  const summary = $derived(
    [meta?.save_name as string | undefined, when(meta?.save_time), data?.level].filter(Boolean).join(' · '),
  )

  function select(next: Tab): void {
    tab.current = next
  }
</script>

<PageHeader
  eyebrow={t('nav_snapshots')}
  title={(meta?.session_label as string | undefined) ?? (meta?.save_name as string | undefined) ?? router.param ?? ''}
>
  <a class="back" href={href('snapshots')}>{t('snapshot_back')}</a>
  {#if files && router.param}
    <SnapshotActions
      id={router.param}
      label={(meta?.session_label as string | undefined) ?? (meta?.save_name as string | undefined) ?? router.param}
      honour={!!meta?.honour}
      ondeleted={() => go('snapshots')}
    />
  {/if}
</PageHeader>

{#if regenJob}
  <section class="card job"><JobCard job={regenJob} /></section>
{/if}

{#if failed}
  <p class="muted">{t('snapshot_unavailable')}</p>
{:else if !files}
  <p class="muted">{t('common_loading')}</p>
{:else}
  <p class="summary muted">
    {summary}
    {#if meta?.honour}<span class="pill honour">{t('saves_honour')}</span>{/if}
  </p>

  {#if !data}
    <section class="card"><p class="muted">{t('snapshot_not_extracted')}</p></section>
  {:else}
    <div class="tabs" role="tablist" aria-label={t('snapshot_tabs')}>
      {#each tabs as name (name)}
        <button
          role="tab"
          id="tab-{name}"
          aria-selected={tab.current === name}
          aria-controls="panel"
          class:on={tab.current === name}
          onclick={() => select(name)}>{t(`snapshot_tab_${name}`)}</button
        >
      {/each}
    </div>

    <div class="card panel" id="panel" role="tabpanel" aria-labelledby="tab-{tab.current}">
      {#if tab.current === 'party'}
        <Party save={data} snapshot={router.param ?? ''} {portraits} />
      {:else if tab.current === 'quests'}
        <Quests save={data} {texts} />
      {:else if tab.current === 'approval'}
        <Approval save={data} />
      {:else if tab.current === 'inventory'}
        <Inventory save={data} {texts} />
      {:else if tab.current === 'flags'}
        <Flags save={data} />
      {:else if tab.current === 'dialogs'}
        <Dialogs {dialogs} />
      {:else if tab.current === 'world'}
        <World save={data} />
      {:else if tab.current === 'export'}
        <ExportPanel snapshotId={String(meta?.snapshot_id ?? router.param)} />
      {:else}
        <JsonTree value={data} name="state.json" open />
      {/if}
    </div>

    {#if meta?.extraction && (meta.extraction as { lookup?: boolean }).lookup === false}
      <p class="muted note">{t('snapshot_no_lookup')}</p>
    {/if}
  {/if}
{/if}

<style>
  .back {
    color: var(--gold);
    align-self: center;
  }
  .job {
    margin-top: -8px;
  }
  .summary {
    margin: -12px 0 0;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
  }
  .pill.honour {
    color: var(--bad);
    background: var(--bad-bg);
  }
  .tabs {
    display: flex;
    flex-wrap: wrap;
    gap: 2px;
    border-bottom: 1px solid var(--line);
    margin-bottom: -24px;
  }
  .tabs button {
    border: none;
    border-bottom: 2px solid transparent;
    border-radius: 4px 4px 0 0;
    color: var(--muted);
    padding: 0 14px;
  }
  .tabs button.on {
    color: var(--gold-strong);
    border-bottom-color: var(--gold);
    font-weight: 600;
  }
  .panel {
    border-top-left-radius: 0;
    border-top-right-radius: 0;
    border-top: none;
  }
  .note {
    font-size: 13px;
    margin: 0;
  }
</style>
