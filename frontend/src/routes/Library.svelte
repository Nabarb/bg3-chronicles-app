<script lang="ts">
  // The campaign library (M3-05, ADR-017): the start page. Each campaign is a folder; the
  // library only lists them. Opening one switches the whole app to it; archiving hides it;
  // removing takes it off the list and leaves its folder as it is.
  import { api, call, type Schemas } from '../lib/api/client'
  import CampaignCard from '../lib/components/CampaignCard.svelte'
  import ConfirmDialog from '../lib/components/ConfirmDialog.svelte'
  import PageHeader from '../lib/components/PageHeader.svelte'
  import PlaythroughProposals from '../lib/components/PlaythroughProposals.svelte'
  import { switched } from '../lib/campaign.svelte'
  import { report } from '../lib/errors.svelte'
  import { t } from '../lib/i18n.svelte'
  import { native, pickFolder } from '../lib/native.svelte'
  import { go } from '../lib/router.svelte'

  type Entry = Schemas['LibraryEntry']

  let library = $state<Schemas['LibraryView'] | null>(null)
  let busy = $state(false)
  let folder = $state('')
  let name = $state('')
  let removing = $state<Entry | null>(null)
  let confirmRemove = $state(false)

  const active = $derived(library?.campaigns.filter((c) => !c.archived) ?? [])
  const archived = $derived(library?.campaigns.filter((c) => c.archived) ?? [])

  async function load(): Promise<void> {
    try {
      library = await call(api.GET('/api/library'))
    } catch (err) {
      report(err)
    }
  }

  /** Run a library action; when it changed the open campaign, reload the app's views. */
  async function act(work: () => Promise<Schemas['LibraryView']>, thenOpen = false): Promise<boolean> {
    busy = true
    const before = library?.current ?? null
    try {
      library = await work()
      if (library.current !== before || thenOpen) await switched()
      if (thenOpen) go('campaign')
      return true
    } catch (err) {
      report(err)
      return false
    } finally {
      busy = false
    }
  }

  const path = (id: string) => ({ params: { path: { campaign_id: id } } })
  const open = (e: Entry) => act(() => call(api.POST('/api/library/{campaign_id}/open', path(e.id))), true)
  const archive = (e: Entry, archived: boolean) =>
    act(() => call(api.PATCH('/api/library/{campaign_id}', { ...path(e.id), body: { archived } })))
  const setCapture = (e: Entry, capture: boolean) =>
    act(() => call(api.PATCH('/api/library/{campaign_id}', { ...path(e.id), body: { capture } })))
  const remove = (e: Entry) => act(() => call(api.DELETE('/api/library/{campaign_id}', path(e.id))))

  function askRemove(e: Entry): void {
    removing = e
    confirmRemove = true
  }

  async function add(ev: SubmitEvent): Promise<void> {
    ev.preventDefault()
    if (await act(() => call(api.POST('/api/library', { body: { root: folder.trim(), name: name.trim() } })), true)) {
      folder = ''
      name = ''
    }
  }

  async function browse(): Promise<void> {
    const chosen = await pickFolder(folder || null)
    if (chosen) folder = chosen
  }

  /** A playthrough got a campaign (M3-07): a new one opens at once. */
  async function accepted(next: Schemas['LibraryView']): Promise<void> {
    const before = library?.current ?? null
    library = next
    if (next.current !== before) await switched()
  }

  load()
</script>

<PageHeader eyebrow={t('nav_library')} title={t('library_title')} />

{#if library}
  {#if active.length}
    <div class="grid">
      {#each active as entry (entry.id)}
        <CampaignCard
          {entry}
          current={entry.id === library.current}
          {busy}
          onopen={() => open(entry)}
          onarchive={() => archive(entry, true)}
          onremove={() => askRemove(entry)}
          oncapture={(on) => setCapture(entry, on)}
        />
      {/each}
    </div>
  {:else}
    <p class="muted">{t('library_empty')}</p>
  {/if}

  <PlaythroughProposals campaigns={library.campaigns} {busy} onaccepted={accepted} />

  <section class="card">
    <h3>{t('library_add_title')}</h3>
    <p class="muted">{t('library_add_intro')}</p>
    <form onsubmit={add}>
      <label>
        <span class="muted">{t('campaign_folder_prompt')}</span>
        <span class="inline">
          <input bind:value={folder} required placeholder={t('campaign_folder_placeholder')} spellcheck="false" />
          {#if native.available}<button type="button" onclick={browse}>{t('common_browse')}</button>{/if}
        </span>
      </label>
      <label>
        <span class="muted">{t('library_name_prompt')}</span>
        <input bind:value={name} maxlength="200" placeholder={t('library_name_placeholder')} />
      </label>
      <button class="primary" disabled={busy || !folder.trim()}>{t('library_add')}</button>
    </form>
  </section>

  {#if archived.length}
    <details class="card">
      <summary>{t('library_archived', { count: archived.length })}</summary>
      <div class="grid">
        {#each archived as entry (entry.id)}
          <CampaignCard {entry} {busy} onopen={() => open(entry)} onrestore={() => archive(entry, false)} onremove={() => askRemove(entry)} />
        {/each}
      </div>
    </details>
  {/if}
{:else}
  <p class="muted">{t('common_loading')}</p>
{/if}

<ConfirmDialog
  bind:open={confirmRemove}
  title={t('library_remove_title', { name: removing?.name ?? '' })}
  confirmLabel={t('library_remove')}
  danger
  onconfirm={() => removing && remove(removing)}
>
  <p class="wrap">{t('library_remove_body', { path: removing?.path ?? '' })}</p>
</ConfirmDialog>

<style>
  .grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(260px, 1fr));
    gap: 20px;
  }
  details .grid {
    margin-top: 16px;
  }
  summary {
    cursor: pointer;
    font-weight: 600;
  }
  h3 {
    margin-top: 0;
  }
  form {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-end;
    gap: 12px;
  }
  label {
    flex: 1 1 260px;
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
  .wrap {
    overflow-wrap: anywhere; /* long folder paths */
  }
</style>
