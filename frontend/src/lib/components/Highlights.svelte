<script lang="ts">
  // The highlights of a session in the review page (M4-09): the moments the model proposed with
  // the chronicle, to keep (retitled if one likes) or discard, and those already kept, to change
  // or remove. A click on the ids shows the sources. Nothing is kept without a click.
  import { api, call, type Schemas } from '../api/client'
  import { cid } from '../campaign.svelte'
  import { report } from '../errors.svelte'
  import { highlights, type Tag } from '../highlights.svelte'
  import { t } from '../i18n.svelte'
  import { elapsed } from '../timeline/lanes'
  import HighlightForm from './HighlightForm.svelte'

  type Proposal = Schemas['HighlightProposal']
  type Highlight = Schemas['Highlight']

  let { sessionId, version, onrefs }: { sessionId: string; version: unknown; onrefs: (refs: string[], draft: string | null) => void } = $props()

  const at = $derived({ campaign: cid(), session_id: sessionId })
  let data = $state<Schemas['Highlights'] | null>(null)
  let form = $state<{ id: string; title: string; tag: Tag; text: string } | null>(null)
  let busy = $state(false)

  async function load(): Promise<void> {
    data = await call(api.GET('/api/campaigns/{campaign}/sessions/{session_id}/highlights', { params: { path: at } }))
  }
  // again when the session's drafts change: a new chronicle brings new proposals
  $effect(() => {
    void version
    void load().catch(report)
  })

  async function run(action: () => Promise<unknown>): Promise<void> {
    busy = true
    try {
      await action()
      form = null
      highlights.changed()
      await load()
    } catch (err) {
      report(err)
    } finally {
      busy = false
    }
  }
  const words = (m: Proposal) => (form?.id === m.id ? { title: form.title, tag: form.tag, text: form.text } : { title: m.title, tag: m.tag, text: m.text })
  const accept = (p: Proposal) => run(() => call(api.POST('/api/campaigns/{campaign}/sessions/{session_id}/highlights/accept', { params: { path: at }, body: { proposal: p.id, ...words(p) } })))
  const dismiss = (p: Proposal) => run(() => call(api.POST('/api/campaigns/{campaign}/sessions/{session_id}/highlights/dismiss', { params: { path: at }, body: { proposal: p.id } })))
  const change = (h: Highlight) => run(() => call(api.PUT('/api/campaigns/{campaign}/sessions/{session_id}/highlights/{highlight_id}', { params: { path: { ...at, highlight_id: h.id } }, body: words(h) })))
  const remove = (h: Highlight) => run(() => call(api.DELETE('/api/campaigns/{campaign}/sessions/{session_id}/highlights/{highlight_id}', { params: { path: { ...at, highlight_id: h.id } } })))

  const edit = (m: Proposal): void => void (form = { id: m.id, title: m.title, tag: m.tag, text: m.text })
  function clock(m: Proposal): string {
    const s = data ? (Date.parse(m.at) - Date.parse(data.start)) / 1000 : 0
    return s < 0 ? `−${elapsed(-s, true)}` : elapsed(s, true)
  }
</script>

{#snippet moment(m: Proposal)}
  <div class="top">
    <span class="muted num">{clock(m)}</span>
    <strong>{m.title}</strong>
    <span class="pill tag">{t(`highlight_tag_${m.tag}`)}</span>
    {#if m.refs.length}<button class="refs num" onclick={() => onrefs(m.refs, m.draft)} title={t('highlight_sources')}>{m.refs.join(', ')}</button>{/if}
  </div>
  {#if m.text}<p>{m.text}</p>{/if}
{/snippet}

{#if data && (data.proposals.length || data.highlights.length)}
  <section class="card highlights">
    <h2>{t('highlights_title')}</h2>
    {#if data.proposals.length}
      <h3>{t('highlights_proposed')}</h3>
      <p class="muted small">{t('highlights_proposed_hint')}</p>
      <ul data-testid="highlight-proposals">
        {#each data.proposals as p (p.id)}
          <li>
            {#if form?.id === p.id}
              <HighlightForm bind:title={form.title} bind:tag={form.tag} bind:text={form.text} save={t('highlight_accept')} {busy} onsave={() => accept(p)}>
                <button type="button" onclick={() => (form = null)}>{t('common_cancel')}</button>
              </HighlightForm>
            {:else}
              {@render moment(p)}
              <div class="actions">
                <button class="primary" disabled={busy} onclick={() => accept(p)}>{t('highlight_accept')}</button>
                <button disabled={busy} onclick={() => edit(p)}>{t('highlight_edit')}</button>
                <button disabled={busy} onclick={() => dismiss(p)}>{t('highlight_dismiss')}</button>
              </div>
            {/if}
          </li>
        {/each}
      </ul>
    {/if}
    {#if data.highlights.length}
      <h3>{t('highlights_kept')}</h3>
      <ul data-testid="highlight-kept">
        {#each data.highlights as h (h.id)}
          <li>
            {#if form?.id === h.id}
              <HighlightForm bind:title={form.title} bind:tag={form.tag} bind:text={form.text} save={t('highlight_save')} {busy} onsave={() => change(h)}>
                <button type="button" onclick={() => (form = null)}>{t('common_cancel')}</button>
              </HighlightForm>
            {:else}
              {@render moment(h)}
              <div class="actions">
                <button disabled={busy} onclick={() => edit(h)}>{t('highlight_edit')}</button>
                <button disabled={busy} onclick={() => remove(h)}>{t('highlight_remove')}</button>
              </div>
            {/if}
          </li>
        {/each}
      </ul>
    {/if}
  </section>
{/if}

<style>
  .highlights {
    margin-bottom: 16px;
  }
  h2 {
    margin: 0;
  }
  h3 {
    margin: 12px 0 4px;
    font-size: 13px;
    color: var(--muted);
  }
  ul {
    list-style: none;
    margin: 0;
    padding: 0;
  }
  li {
    padding: 10px 0;
    border-top: 1px solid var(--line-soft);
    display: grid;
    gap: 6px;
  }
  p {
    margin: 0;
  }
  .small {
    font-size: 12px;
    margin-bottom: 6px;
  }
  .top,
  .actions {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
  }
  .num {
    font-variant-numeric: tabular-nums;
    font-size: 12px;
  }
  .tag {
    color: var(--highlight);
    border: 1px solid var(--highlight);
  }
  .refs {
    border: none;
    background: none;
    min-height: 0;
    padding: 2px 4px;
    color: var(--gold-strong);
    text-decoration: underline;
    cursor: pointer;
  }
</style>
