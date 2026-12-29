<script lang="ts">
  // The whole prompt writing a note would send (M4-11), to read or copy before spending.
  import { api, call, type Schemas } from '../api/client'
  import { cid } from '../campaign.svelte'
  import { report } from '../errors.svelte'
  import { i18n, t } from '../i18n.svelte'

  let { open = $bindable(false), sessionId, style }: { open?: boolean; sessionId: string; style: string | null } = $props()

  const KINDS = ['cronaca', 'racconto'] as const
  const uid = $props.id()
  let dialog = $state<HTMLDialogElement>()
  let kind = $state<(typeof KINDS)[number]>('racconto')
  let prompt = $state<Schemas['JournalPrompt'] | null>(null)
  let copied = $state(false)
  const text = $derived(prompt ? `${prompt.system}\n\n---\n\n${prompt.user}` : '')

  $effect(() => {
    if (!dialog) return
    if (open && !dialog.open) dialog.showModal()
    if (!open && dialog.open) dialog.close()
  })
  $effect(() => {
    if (!open) return
    const query = { kind, style: style ?? undefined }
    let current = true
    prompt = null
    copied = false
    call(api.GET('/api/campaigns/{campaign}/sessions/{session_id}/journal/prompt', { params: { path: { campaign: cid(), session_id: sessionId }, query } }))
      .then((p) => {
        if (current) prompt = p
      })
      .catch((err: unknown) => {
        open = false
        report(err)
      })
    return () => (current = false)
  })

  async function copy(): Promise<void> {
    try {
      await navigator.clipboard.writeText(text)
      copied = true
    } catch (err) {
      report(err)
    }
  }
</script>

<dialog bind:this={dialog} onclose={() => (open = false)} aria-labelledby="{uid}-title">
  <header>
    <h2 id="{uid}-title">{t('prompt_title')}</h2>
    <div class="segmented" role="group" aria-label={t('journal_col_note')}>
      {#each KINDS as k (k)}<button class:on={kind === k} aria-pressed={kind === k} onclick={() => (kind = k)}>{t(`journal_kind_${k}`)}</button>{/each}
    </div>
  </header>
  {#if prompt}
    <p class="muted small">
      {t('prompt_size', { tokens: prompt.input_tokens.toLocaleString(i18n.locale) })}
      {#if kind === 'racconto'}{t(prompt.pending.includes('chronicle') ? 'prompt_chronicle_pending' : 'prompt_chronicle_latest')}{/if}
      {#if prompt.pending.includes('summaries')}{t('prompt_summaries_pending')}{/if}
    </p>
    <pre>{text}</pre>
  {:else}
    <p class="muted">{t('common_loading')}</p>
  {/if}
  <footer>
    <button disabled={!prompt} onclick={copy}>{t(copied ? 'prompt_copied' : 'prompt_copy')}</button>
    <button class="primary" onclick={() => (open = false)}>{t('prompt_close')}</button>
  </footer>
</dialog>

<style>
  dialog {
    width: min(900px, 92vw);
    border: 1px solid var(--line);
    border-radius: var(--radius);
    background: var(--card);
    color: inherit;
    padding: 22px 24px;
  }
  dialog::backdrop {
    background: rgba(0, 0, 0, 0.45);
  }
  header,
  footer {
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
  }
  footer {
    justify-content: flex-end;
    margin-top: 12px;
  }
  h2 {
    margin: 0;
  }
  .small {
    font-size: 12px;
  }
  pre {
    height: 55vh;
    margin: 0;
    padding: 12px;
    overflow: auto;
    white-space: pre-wrap;
    font-size: 12px;
    border: 1px solid var(--line-soft);
  }
</style>
