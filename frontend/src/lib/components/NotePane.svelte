<script module lang="ts">
  import type { Schemas } from '../api/client'
  import { cid } from '../campaign.svelte'

  /** What the sources panel shows: a claim of a chronicle, or the ids clicked in a note. */
  export type Pick = { kind: Schemas['Draft']['kind']; line: number; refs: string[]; claim: Schemas['SourceClaim'] | null }
</script>

<script lang="ts">
  // One note of the journal in the review editor (M2-11): a version picker, the note rendered
  // with its sections (each can be rewritten by the model) and, in a chronicle, every claim
  // marked with whether it cites its sources; a click on a claim's marker or on an id shows its
  // sources. "Edit" opens the Markdown; saving adds a new version, the draft is never changed.
  import { api, call } from '../api/client'
  import { report } from '../errors.svelte'
  import { i18n, t } from '../i18n.svelte'
  import { styleName } from '../styles'
  import { blocks, type Inline } from '../markdown'

  type Draft = Schemas['Draft']
  type Kind = Draft['kind']
  type Claim = Schemas['SourceClaim']
  type Section = Schemas['DraftSection']

  let {
    sessionId,
    kind,
    entries,
    file = $bindable(),
    canRewrite,
    locked,
    selected,
    onselect,
    onrewrite,
    onsaved,
  }: {
    sessionId: string
    kind: Kind
    entries: Draft[]
    file: string | undefined
    canRewrite: boolean
    locked: boolean
    selected: Pick | null
    onselect: (pick: Pick) => void
    onrewrite: (file: string, section: Section) => void
    onsaved: (entry: Draft) => void
  } = $props()

  let text = $state('')
  let sections = $state<Section[]>([])
  let checked = $state<Schemas['SourceReport'] | null>(null)
  let editing = $state(false)
  let draft = $state('')
  let saving = $state(false)

  async function load(f: string): Promise<void> {
    try {
      const path = { campaign: cid(), session_id: sessionId, file: f }
      const [d, s, c] = await Promise.all([
        call(api.GET('/api/campaigns/{campaign}/sessions/{session_id}/drafts/{file}', { params: { path } })),
        call(api.GET('/api/campaigns/{campaign}/sessions/{session_id}/drafts/{file}/sections', { params: { path } })),
        kind === 'cronaca' ? call(api.GET('/api/campaigns/{campaign}/sessions/{session_id}/drafts/{file}/sources', { params: { path } })).catch(() => null) : null,
      ])
      text = d.text
      sections = s
      checked = c
    } catch (err) {
      report(err)
    }
  }

  $effect(() => {
    if (!file) return
    editing = false
    void load(file)
  })

  const entry = $derived(entries.find((e) => e.file === file))
  const parsed = $derived(blocks(text))
  const claims = $derived(new Map((checked?.items ?? []).map((c) => [c.line, c])))
  const heads = $derived(new Map(sections.map((s) => [s.line, s])))
  const unsourced = $derived(checked ? checked.claims - checked.sourced : 0)
  // checked now, with the validator of this version; the index keeps the count at writing time
  const score = $derived(checked ?? entry?.sources ?? null)

  function when(e: Draft): string {
    return new Date(e.created_at).toLocaleString(i18n.locale, { dateStyle: 'short', timeStyle: 'short' })
  }

  function who(e: Draft): string {
    return e.model ?? t(`llm_provider_${e.provider}`)
  }

  function version(f: string | null | undefined): number | string {
    return entries.find((e) => e.file === f)?.version ?? '?'
  }

  function origin(e: Draft): string {
    if (e.provider === 'edit') return t('review_edited_from', { version: version(e.based_on) })
    if (e.section) return t('review_section_from', { section: e.section, model: who(e), version: version(e.based_on) })
    return e.style ? t('review_written_style', { model: who(e), style: styleName(e.style) }) : t('review_written_by', { model: who(e) })
  }

  function percent(n: number): string {
    return `${n.toLocaleString(i18n.locale, { maximumFractionDigits: 1 })}%`
  }

  function edit(): void {
    draft = text
    editing = true
  }

  async function save(): Promise<void> {
    if (!file) return
    saving = true
    try {
      const saved = await call(
        api.POST('/api/campaigns/{campaign}/sessions/{session_id}/drafts/{file}/versions', { params: { path: { campaign: cid(), session_id: sessionId, file } }, body: { text: draft } }),
      )
      editing = false
      onsaved(saved)
    } catch (err) {
      report(err)
    } finally {
      saving = false
    }
  }
</script>

{#snippet run(items: Inline[], line: number)}
  {#each items as it, i (i)}
    {#if it.kind === 'bold'}<strong>{it.text}</strong>
    {:else if it.kind === 'italic'}<em>{it.text}</em>
    {:else if it.kind === 'link'}<span class="wikilink">{it.text}</span>
    {:else if it.kind === 'note'}<sup>{it.text}</sup>
    {:else if it.kind === 'ref'}<button
        class="ref num"
        class:on={selected?.kind === kind && selected.line === line && selected.refs.length === 1 && selected.refs[0] === it.text}
        onclick={() => onselect({ kind, line, refs: [it.text], claim: claims.get(line) ?? null })}>{it.text}</button
      >
    {:else}{it.text}{/if}
  {/each}
{/snippet}

<section class="card pane">
  <header>
    <h2>{t(`journal_kind_${kind}`)}</h2>
    {#if entries.length}
      <select bind:value={file} disabled={editing} aria-label={t('review_version', { note: t(`journal_kind_${kind}`) })}>
        {#each [...entries].reverse() as e (e.file)}
          <option value={e.file}>{t('review_version_label', { version: e.version, when: when(e), who: who(e) })}</option>
        {/each}
      </select>
      {#if score}
        <span class={['pill', score.percent >= (checked?.target ?? 90) ? 'good' : 'bad']} title={t('journal_sources_title', { sourced: score.sourced, claims: score.claims })}>
          {percent(score.percent)}
        </span>
      {/if}
      <span class="actions">
        {#if editing}
          <button class="primary" disabled={saving} onclick={save}>{t('review_save')}</button>
          <button onclick={() => (editing = false)}>{t('review_cancel')}</button>
        {:else}
          <button disabled={locked || !file} onclick={edit}>{t('review_edit')}</button>
        {/if}
      </span>
    {/if}
  </header>

  {#if !entries.length}
    <p class="muted">{t('review_no_note')}</p>
  {:else if entry}
    <p class="muted small">
      {origin(entry)}{#if entry.truncated} · <span class="pill bad">{t('journal_truncated')}</span>{/if}
      {#if unsourced}· {t('review_unsourced_count', { count: unsourced })}{/if}
    </p>
    {#if editing}
      <p class="muted small">{t('review_edit_hint')}</p>
      <textarea class="source" bind:value={draft} spellcheck="true" aria-label={t('review_edit_label', { note: t(`journal_kind_${kind}`) })}></textarea>
    {:else}
      <div class="note" lang={entry.language}>
        {#each parsed as b (b.line)}
          {@const claim = claims.get(b.line)}
          {@const head = heads.get(b.line)}
          {#if b.kind === 'front'}
            <div class="front">{b.raw}</div>
          {:else if b.kind === 'h1'}
            <h3 class="title">{@render run(b.inline, b.line)}</h3>
          {:else if b.kind === 'h2' || b.kind === 'h3'}
            <div class={['head', b.kind]}>
              <span>{@render run(b.inline, b.line)}</span>
              {#if head && canRewrite}
                <button class="link small" disabled={locked} onclick={() => file && onrewrite(file, head)}>{t('review_rewrite')}</button>
              {/if}
            </div>
          {:else if b.kind === 'blank'}
            <div class="gap"></div>
          {:else if b.kind === 'rule'}
            <hr />
          {:else}
            <div
              class={['line', b.kind, claim && 'claim', claim && !claim.sourced && 'unsourced', selected?.kind === kind && selected.line === b.line && 'selected']}
              style:--depth={b.depth}
            >
              {#if claim}
                <button
                  class="mark"
                  aria-label={t('review_claim_sources', { line: b.line })}
                  title={claim.sourced ? t('review_claim_sourced', { count: claim.refs.length }) : t('review_claim_none')}
                  onclick={() => onselect({ kind, line: b.line, refs: claim.refs, claim })}>{claim.sourced ? '●' : '○'}</button
                >
              {:else if b.kind === 'item'}
                <span class="bullet" aria-hidden="true">•</span>
              {/if}
              <span class="body">{@render run(b.inline, b.line)}</span>
            </div>
          {/if}
        {/each}
      </div>
    {/if}
  {/if}
</section>

<style>
  .pane {
    min-width: 0;
  }
  header {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px 12px;
  }
  header h2 {
    margin: 0;
  }
  header select {
    max-width: 100%;
    min-width: 0;
  }
  .actions {
    margin-left: auto;
    display: flex;
    gap: 8px;
  }
  .small {
    font-size: 12px;
  }
  .source {
    width: 100%;
    min-height: 70vh;
    font-family: ui-monospace, 'Cascadia Mono', Consolas, monospace;
    font-size: 13px;
    line-height: 1.5;
    resize: vertical;
  }
  .note {
    line-height: 1.55;
    overflow-wrap: anywhere;
  }
  .front {
    font-family: ui-monospace, 'Cascadia Mono', Consolas, monospace;
    font-size: 12px;
    color: var(--muted);
  }
  .title {
    font-family: var(--font-title);
    font-size: 18px;
    margin: 6px 0;
  }
  .head {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: 12px;
    font-weight: 600;
    margin-top: 10px;
    border-bottom: 1px solid var(--line-soft);
  }
  .head.h2 {
    font-size: 16px;
  }
  .head.h3 {
    font-size: 14px;
  }
  .head .link {
    flex: 0 0 auto;
    white-space: nowrap;
    opacity: 0.55;
    font-weight: normal;
  }
  .head:hover .link,
  .head .link:focus-visible {
    opacity: 1;
  }
  .gap {
    height: 6px;
  }
  hr {
    border: 0;
    border-top: 1px solid var(--line-soft);
  }
  .line {
    display: flex;
    gap: 6px;
    align-items: baseline;
    padding: 1px 4px 1px calc(4px + var(--depth, 0) * 18px);
    border-left: 3px solid transparent;
    border-radius: 2px;
  }
  .line.quote {
    color: var(--muted);
    font-style: italic;
  }
  .line.foot {
    color: var(--muted);
    font-size: 0.9em;
  }
  sup {
    line-height: 0;
    color: var(--gold);
  }
  .line.row {
    font-family: ui-monospace, 'Cascadia Mono', Consolas, monospace;
    font-size: 12px;
  }
  .line.unsourced {
    border-left-color: var(--bad);
  }
  .line.selected {
    background: var(--selected);
  }
  .bullet,
  .mark {
    flex: 0 0 auto;
    width: 1.1em;
    text-align: center;
  }
  .mark {
    min-height: 0;
    padding: 0;
    border: 0;
    background: none;
    color: var(--good);
    cursor: pointer;
    font-size: 11px;
  }
  .unsourced .mark {
    color: var(--bad);
  }
  .body {
    min-width: 0;
  }
  .ref {
    min-height: 0;
    padding: 0 3px;
    font-size: 0.85em;
    border: 1px solid var(--line);
    border-radius: 3px;
    background: none;
    color: var(--gold);
    cursor: pointer;
  }
  .ref.on,
  .ref:hover {
    background: var(--hover);
  }
  .wikilink {
    color: var(--gold);
  }
</style>
