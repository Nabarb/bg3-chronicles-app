<script lang="ts">
  // Markdown export of one snapshot (M1-19): preview the note, see where it goes, write it.
  import { api, call, type Schemas } from '../../api/client'
  import { cid } from '../../campaign.svelte'
  import { report } from '../../errors.svelte'
  import { i18n, t } from '../../i18n.svelte'
  import { href } from '../../router.svelte'

  let { snapshotId }: { snapshotId: string } = $props()

  let lang = $state<'en' | 'it'>(i18n.locale === 'it' ? 'it' : 'en')
  let includeTexts = $state(false)
  let includePortraits = $state(true)
  let overwrite = $state(false)
  let preview = $state<Schemas['ExportPreview'] | null>(null)
  let loading = $state(false)
  let writing = $state(false)
  let written = $state<Schemas['ExportResult'] | null>(null)

  const exists = $derived(!!preview && (preview.note.exists || preview.data.exists))
  const canWrite = $derived(!!preview?.export_dir && !writing && (!exists || overwrite))

  async function load(id: string, language: 'en' | 'it', texts: boolean, portraits: boolean): Promise<void> {
    loading = true
    try {
      const body = { snapshot_id: id, lang: language, include_texts: texts, include_portraits: portraits }
      const p = await call(api.POST('/api/campaigns/{campaign}/export/preview', { params: { path: { campaign: cid() } }, body }))
      if (id === snapshotId && language === lang && texts === includeTexts && portraits === includePortraits) preview = p
    } catch (err) {
      report(err)
    } finally {
      loading = false
    }
  }

  $effect(() => {
    written = null
    void load(snapshotId, lang, includeTexts, includePortraits)
  })

  async function write(): Promise<void> {
    writing = true
    try {
      const body = {
        snapshot_id: snapshotId,
        lang,
        include_texts: includeTexts,
        include_portraits: includePortraits,
        overwrite,
      }
      written = await call(api.POST('/api/campaigns/{campaign}/export', { params: { path: { campaign: cid() } }, body }))
      overwrite = false
      await load(snapshotId, lang, includeTexts, includePortraits)
    } catch (err) {
      report(err)
    } finally {
      writing = false
    }
  }
</script>

<div class="options">
  <label class="field">
    <span class="muted">{t('export_language')}</span>
    <select bind:value={lang}>
      <option value="it">{t('language_it')}</option>
      <option value="en">{t('language_en')}</option>
    </select>
  </label>
  <label class="check">
    <input type="checkbox" bind:checked={includeTexts} />
    <span>{t('export_include_texts')}</span>
  </label>
  <label class="check">
    <input type="checkbox" bind:checked={includePortraits} />
    <span>{t('export_include_portraits')}</span>
  </label>
</div>
<p class="muted small">{t('export_texts_hint')}</p>

{#if preview}
  {#if !preview.export_dir}
    <p class="warn">
      {t('export_no_dir')}
      <a href={href('campaign')}>{t('export_set_dir')}</a>
    </p>
  {/if}
  <ul class="targets">
    {#each [preview.note, preview.data] as target (target.relative)}
      <li>
        <code>{target.path ?? target.relative}</code>
        {#if target.exists}<span class="pill exists">{t('export_exists')}</span>{/if}
      </li>
    {/each}
  </ul>

  {#if preview.export_dir}
    <div class="actions">
      {#if exists}
        <label class="check">
          <input type="checkbox" bind:checked={overwrite} />
          <span>{t('export_overwrite')}</span>
        </label>
      {/if}
      <button class="primary" disabled={!canWrite} onclick={write}>
        {writing ? t('export_writing') : t('export_write')}
      </button>
      {#if written}<span class="done">{t('export_written')}</span>{/if}
    </div>
  {/if}

  <h3>{t('export_preview')}</h3>
  <pre class="markdown" class:stale={loading}>{preview.markdown}</pre>
{:else}
  <p class="muted">{t('common_loading')}</p>
{/if}

<style>
  .options {
    display: flex;
    flex-wrap: wrap;
    align-items: end;
    gap: 16px;
  }
  .field {
    display: flex;
    flex-direction: column;
    gap: 4px;
    font-size: 13px;
  }
  .check {
    display: flex;
    align-items: center;
    gap: 6px;
    font-size: 14px;
  }
  .small {
    font-size: 12px;
    margin: 6px 0 12px;
  }
  .warn {
    color: var(--warn, var(--bad));
  }
  .warn a {
    color: var(--gold);
  }
  .targets {
    list-style: none;
    padding: 0;
    margin: 0 0 12px;
    display: flex;
    flex-direction: column;
    gap: 4px;
    font-size: 13px;
  }
  .targets code {
    word-break: break-all;
  }
  .pill.exists {
    margin-left: 6px;
    color: var(--bad);
    background: var(--bad-bg);
  }
  .actions {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 12px;
  }
  .done {
    color: var(--good);
    font-size: 14px;
  }
  h3 {
    font-size: 14px;
    margin: 20px 0 8px;
  }
  .markdown {
    margin: 0;
    padding: 12px 14px;
    max-height: 70vh;
    overflow: auto;
    border: 1px solid var(--line-soft);
    border-radius: 4px;
    font-family: ui-monospace, 'Cascadia Mono', Consolas, monospace;
    font-size: 12px;
    line-height: 1.5;
    white-space: pre-wrap;
  }
  .stale {
    opacity: 0.6;
  }
</style>
