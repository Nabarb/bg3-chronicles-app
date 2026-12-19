<script lang="ts">
  // Playthroughs in the game's save folder that no campaign follows (M3-07): each can get a new
  // campaign (leader, date and cover from its saves), go to a campaign that has no playthrough
  // yet, or be dismissed. Accepting imports its newest save into the campaign.
  import { api, call, type Schemas } from '../api/client'
  import { report } from '../errors.svelte'
  import { i18n, t } from '../i18n.svelte'
  import { track } from '../jobs.svelte'
  import { native, pickFolder } from '../native.svelte'
  import Thumbnail from './Thumbnail.svelte'

  type Playthrough = Schemas['Playthrough']
  type Entry = Schemas['LibraryEntry']
  let {
    campaigns,
    busy = false,
    onaccepted,
  }: {
    campaigns: Entry[]
    busy?: boolean
    onaccepted: (library: Schemas['LibraryView']) => Promise<void> | void
  } = $props()

  let found = $state<Playthrough[]>([])
  let dismissed = $state<Playthrough[]>([])
  let working = $state(false)
  let open = $state<string | null>(null) // run_id whose form is shown
  let folder = $state('')
  let name = $state('')
  let target = $state('') // library id of a campaign without playthrough; '' = new campaign

  const free = $derived(campaigns.filter((c) => !c.run_id && !c.missing && !c.archived))
  const day = (iso: string): string => new Date(iso).toLocaleDateString(i18n.locale, { dateStyle: 'medium' })

  async function load(): Promise<void> {
    try {
      found = await call(api.GET('/api/playthroughs'))
      dismissed = await call(api.GET('/api/playthroughs/dismissed'))
    } catch {
      // no save folder yet, or the API restarting: nothing to propose
      found = []
      dismissed = []
    }
  }

  function start(p: Playthrough): void {
    open = p.run_id
    name = p.name
    folder = ''
    target = ''
  }

  async function act(work: () => Promise<unknown>): Promise<void> {
    working = true
    try {
      await work()
    } catch (err) {
      report(err)
    } finally {
      working = false
      await load()
    }
  }

  const path = (run_id: string) => ({ params: { path: { run_id } } })

  async function accept(ev: SubmitEvent, p: Playthrough): Promise<void> {
    ev.preventDefault()
    await act(async () => {
      const body = target ? { campaign: target, name: '' } : { root: folder.trim(), name: name.trim() }
      const done = await call(api.POST('/api/playthroughs/{run_id}/campaign', { ...path(p.run_id), body }))
      open = null
      await onaccepted(done.library)
      if (done.job) void track(done.job).catch(() => null)
    })
  }

  const dismiss = (p: Playthrough) => act(() => call(api.POST('/api/playthroughs/{run_id}/dismiss', path(p.run_id))))
  const restore = (p: Playthrough) => act(() => call(api.DELETE('/api/playthroughs/dismissed/{run_id}', path(p.run_id))))

  async function browse(): Promise<void> {
    const chosen = await pickFolder(folder || null)
    if (chosen) folder = chosen
  }

  load()
</script>

{#if found.length || dismissed.length}
  <section class="card">
    <h3>{t('playthroughs_title')}</h3>
    <p class="muted">{t('playthroughs_intro')}</p>
    {#each found as p (p.run_id)}
      <article class="run">
        {#if p.cover}<Thumbnail save={p.cover} alt={p.name} />{/if}
        <div class="info">
          <strong>{p.leader ?? '—'}</strong>
          {#if p.honour}<span class="pill honour">{t('saves_honour')}</span>{/if}
          <div class="muted small">{t('playthroughs_span', { first: day(p.first_save), last: day(p.last_save), count: p.saves })}</div>
        </div>
        {#if open !== p.run_id}
          <div class="actions">
            <button class="primary" disabled={busy || working} onclick={() => start(p)}>{t('playthroughs_give')}</button>
            <button disabled={busy || working} onclick={() => dismiss(p)}>{t('playthroughs_dismiss')}</button>
          </div>
        {:else}
          <form class="give" onsubmit={(ev) => accept(ev, p)}>
            {#if free.length}
              <label>
                <span class="muted">{t('playthroughs_target')}</span>
                <select bind:value={target}>
                  <option value="">{t('playthroughs_target_new')}</option>
                  {#each free as c (c.id)}<option value={c.id}>{c.name}</option>{/each}
                </select>
              </label>
            {/if}
            {#if !target}
              <label>
                <span class="muted">{t('campaign_folder_prompt')}</span>
                <span class="inline">
                  <input bind:value={folder} required placeholder={t('campaign_folder_placeholder')} spellcheck="false" />
                  {#if native.available}<button type="button" onclick={browse}>{t('common_browse')}</button>{/if}
                </span>
              </label>
              <label>
                <span class="muted">{t('library_name_prompt')}</span>
                <input bind:value={name} maxlength="200" />
              </label>
            {/if}
            <div class="actions">
              <button class="primary" disabled={busy || working || (!target && !folder.trim())}>{t('playthroughs_confirm')}</button>
              <button type="button" onclick={() => (open = null)}>{t('common_cancel')}</button>
            </div>
          </form>
        {/if}
      </article>
    {/each}
    {#if dismissed.length}
      <details>
        <summary class="muted">{t('playthroughs_dismissed', { count: dismissed.length })}</summary>
        {#each dismissed as p (p.run_id)}
          <div class="run small">
            <span>{p.leader ?? '—'} · {t('playthroughs_span', { first: day(p.first_save), last: day(p.last_save), count: p.saves })}</span>
            <button disabled={working} onclick={() => restore(p)}>{t('playthroughs_restore')}</button>
          </div>
        {/each}
      </details>
    {/if}
  </section>
{/if}

<style>
  h3 {
    margin-top: 0;
  }
  .run {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 12px;
    padding: 10px 0;
    border-top: 1px solid var(--line);
  }
  .info {
    flex: 1 1 200px;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 4px 8px;
  }
  .info .small {
    flex-basis: 100%;
  }
  .actions {
    display: flex;
    gap: 8px;
  }
  .give {
    flex-basis: 100%;
    display: flex;
    flex-wrap: wrap;
    align-items: flex-end;
    gap: 12px;
  }
  label {
    flex: 1 1 220px;
    display: flex;
    flex-direction: column;
    gap: 6px;
    font-size: 12px;
  }
  .inline {
    display: flex;
    gap: 8px;
  }
  .inline input {
    flex: 1;
  }
  .pill.honour {
    font-size: 11px;
  }
  details {
    margin-top: 8px;
  }
  summary {
    cursor: pointer;
  }
</style>
