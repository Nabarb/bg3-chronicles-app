<script lang="ts">
  // The exports of a session (M2-12): the corrected transcript (an Obsidian note with a block per
  // line, and subtitles), the chronicle with its sources linked to the transcript, the chapter,
  // the save note, a standalone HTML page, each previewed before it is written into the
  // campaign's export folder; the chapter or the chronicle as Discord posts of 2000 characters.
  import { api, call, type Schemas } from '../lib/api/client'
  import { cid } from '../lib/campaign.svelte'
  import PageHeader from '../lib/components/PageHeader.svelte'
  import { report } from '../lib/errors.svelte'
  import { i18n, t } from '../lib/i18n.svelte'
  import { href, router } from '../lib/router.svelte'
  import { sessionTitle } from '../lib/session'

  type Item = Schemas['SessionExport']['item']
  type Kind = Schemas['Draft']['kind']

  let session = $state<Schemas['Session'] | null>(null)
  let drafts = $state<Schemas['Draft'][]>([])
  let data = $state<Schemas['SessionExports'] | null>(null)
  let picked = $state<Partial<Record<Kind, string>>>({})
  let chosen = $state<Partial<Record<Item, boolean>>>({})
  let open = $state<Item | null>(null)
  let overwrite = $state(false)
  let writing = $state(false)
  let written = $state<string[] | null>(null)
  let post = $state<Kind>('racconto')
  let copied = $state<number | null>(null)

  async function load(id: string): Promise<void> {
    try {
      session = await call(api.GET('/api/campaigns/{campaign}/sessions/{session_id}', { params: { path: { campaign: cid(), session_id: id } } }))
      drafts = (await call(api.GET('/api/campaigns/{campaign}/sessions/{session_id}/journal', { params: { path: { campaign: cid(), session_id: id } } }))).drafts
      await refresh()
    } catch (err) {
      report(err)
    }
  }

  async function refresh(): Promise<void> {
    if (!session) return
    const query = { cronaca: picked.cronaca, racconto: picked.racconto }
    data = await call(api.GET('/api/campaigns/{campaign}/sessions/{session_id}/export', { params: { path: { campaign: cid(), session_id: session.session_id }, query } }))
    // what can be made is chosen, unless the user said otherwise
    const next = { ...chosen }
    for (const ex of data.items) if (next[ex.item] === undefined || !ex.available) next[ex.item] = ex.available
    chosen = next
    if (!data.discord[post]) post = data.discord.racconto ? 'racconto' : 'cronaca'
  }

  $effect(() => {
    if (router.param) void load(router.param)
  })

  const items = $derived(data?.items ?? [])
  const selected = $derived(items.filter((ex) => ex.available && chosen[ex.item]))
  const exists = $derived(selected.some((ex) => ex.files.some((f) => f.exists && !f.merge)))
  const canWrite = $derived(!!data?.export_dir && selected.length > 0 && !writing && (!exists || overwrite))
  const posts = $derived(data?.discord[post] ?? [])

  async function pick(kind: Kind, file: string): Promise<void> {
    picked = { ...picked, [kind]: file }
    written = null
    await refresh().catch(report)
  }

  async function write(): Promise<void> {
    if (!session) return
    writing = true
    try {
      const body = { items: selected.map((ex) => ex.item), overwrite, cronaca: picked.cronaca ?? null, racconto: picked.racconto ?? null }
      written = (await call(api.POST('/api/campaigns/{campaign}/sessions/{session_id}/export', { params: { path: { campaign: cid(), session_id: session.session_id } }, body }))).written
      overwrite = false
      await refresh()
    } catch (err) {
      report(err)
    } finally {
      writing = false
    }
  }

  async function copy(i: number, text: string): Promise<void> {
    try {
      await navigator.clipboard.writeText(text)
      copied = i
      setTimeout(() => copied === i && (copied = null), 2000)
    } catch (err) {
      report(err)
    }
  }
</script>

{#if session}
  <PageHeader eyebrow={sessionTitle(session)} title={t('export_page_title')}>
    <a class="button" href={href('sessions', session.session_id)}>{t('common_back')}</a>
  </PageHeader>

  {#if data}
    <section class="card">
      <h2>{t('export_obsidian_title')}</h2>
      {#if data.export_dir}
        <p class="muted">{t('export_obsidian_where', { folder: data.export_dir })}</p>
      {:else}
        <p class="bad" role="alert">{t('error_no_export_dir')} <a href={href('campaign')}>{t('export_set_folder')}</a></p>
      {/if}
      <p class="muted small">{t('sexport_language', { language: t(`journal_language_${data.language}`) })}</p>

      {#if drafts.length}
        <div class="versions">
          {#each ['cronaca', 'racconto'] as const as kind (kind)}
            {@const mine = drafts.filter((d) => d.kind === kind)}
            {#if mine.length}
              <label>
                <span class="muted small">{t(`journal_kind_${kind}`)}</span>
                <select value={data.drafts[kind]} onchange={(e) => pick(kind, e.currentTarget.value)}>
                  {#each [...mine].reverse() as d (d.file)}
                    <option value={d.file}>{t('review_version_label', { version: d.version, when: new Date(d.created_at).toLocaleString(i18n.locale, { dateStyle: 'short', timeStyle: 'short' }), who: d.model ?? t(`llm_provider_${d.provider}`) })}</option>
                  {/each}
                </select>
              </label>
            {/if}
          {/each}
        </div>
      {/if}

      <ul class="items">
        {#each items as ex (ex.item)}
          <li class:off={!ex.available}>
            <label class="check">
              <input type="checkbox" disabled={!ex.available} bind:checked={chosen[ex.item]} />
              <span>
                <strong>{t(`export_item_${ex.item}`)}</strong>
                <span class="muted small">{t(`export_item_${ex.item}_hint`)}</span>
              </span>
            </label>
            {#if ex.available}
              <ul class="files small">
                {#each ex.files as f (f.relative)}
                  <li><code>{f.relative}</code>{#if f.merge}{#if ex.change} <span class="pill">{t(`export_change_${ex.change}`)}</span>{/if}{:else if f.exists} <span class="pill bad">{t('export_file_exists')}</span>{/if}</li>
                {/each}
              </ul>
              <button class="link small" aria-expanded={open === ex.item} onclick={() => (open = open === ex.item ? null : ex.item)}>
                {t(open === ex.item ? 'export_preview_hide' : 'export_preview_show')}
              </button>
              {#if open === ex.item}
                {#if ex.item === 'html'}
                  <iframe class="preview" sandbox="" srcdoc={ex.preview} title={t('export_item_html')}></iframe>
                {:else}
                  <pre class="preview">{ex.preview}</pre>
                {/if}
              {/if}
            {:else}
              <p class="muted small">{t(`error_${ex.missing}`, {})}</p>
            {/if}
          </li>
        {/each}
      </ul>

      <div class="row">
        <button class="primary" disabled={!canWrite} onclick={write}>{t('sexport_write', { count: selected.length })}</button>
        {#if exists}
          <label class="check small"><input type="checkbox" bind:checked={overwrite} /> {t('sexport_overwrite')}</label>
        {/if}
      </div>
      {#if written}
        <div class="done" role="status">
          <p>{t('sexport_written', { count: written.length })}</p>
          <ul class="files small">{#each written as w (w)}<li><code>{w}</code></li>{/each}</ul>
        </div>
      {/if}
    </section>

    <section class="card">
      <h2>{t('export_discord_title')}</h2>
      {#if !Object.keys(data.discord).length}
        <p class="muted">{t('export_discord_none')}</p>
      {:else}
        <div class="row">
          {#each ['racconto', 'cronaca'] as const as kind (kind)}
            {#if data.discord[kind]}
              <label class="check"><input type="radio" name="post" value={kind} bind:group={post} /> {t(`journal_kind_${kind}`)}</label>
            {/if}
          {/each}
        </div>
        <p class="muted small">{t('export_discord_hint', { count: posts.length })}</p>
        <ol class="posts">
          {#each posts as text, i (i)}
            <li>
              <div class="posthead">
                <span class="muted small num">{t('export_discord_part', { n: i + 1, total: posts.length, chars: text.length })}</span>
                <button onclick={() => copy(i, text)}>{copied === i ? t('export_copied') : t('export_copy')}</button>
              </div>
              <pre>{text}</pre>
            </li>
          {/each}
        </ol>
      {/if}
    </section>
  {/if}
{/if}

<style>
  .small {
    font-size: 12px;
  }
  .versions,
  .row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 12px 20px;
    margin: 12px 0;
  }
  .versions label {
    display: grid;
    gap: 4px;
  }
  .items {
    list-style: none;
    margin: 12px 0;
    padding: 0;
    display: grid;
    gap: 12px;
  }
  .items > li {
    padding: 10px 12px;
    border: 1px solid var(--line-soft);
    border-radius: var(--radius);
  }
  .items > li.off {
    opacity: 0.7;
  }
  .check {
    display: inline-flex;
    align-items: flex-start;
    gap: 8px;
  }
  .check span {
    display: grid;
    gap: 2px;
  }
  .files {
    margin: 6px 0 4px 26px;
    padding: 0;
    list-style: none;
    overflow-wrap: anywhere;
  }
  .items .link {
    margin-left: 26px;
  }
  .preview {
    display: block;
    width: 100%;
    margin-top: 8px;
    border: 1px solid var(--line-soft);
    border-radius: var(--radius);
  }
  pre {
    white-space: pre-wrap;
    font-family: inherit;
    margin: 0;
    max-height: 420px;
    overflow: auto;
    padding: 8px;
  }
  iframe.preview {
    height: 520px;
    background: white;
  }
  .done {
    margin-top: 8px;
  }
  .posts {
    list-style: none;
    margin: 0;
    padding: 0;
    display: grid;
    gap: 12px;
  }
  .posts li {
    border: 1px solid var(--line-soft);
    border-radius: var(--radius);
  }
  .posthead {
    display: flex;
    justify-content: space-between;
    align-items: center;
    padding: 6px 8px;
    border-bottom: 1px solid var(--line-soft);
  }
  .posts pre {
    max-height: 200px;
  }
</style>
