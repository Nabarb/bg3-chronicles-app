<script lang="ts">
  // The journal of a session (M2-09): the chronicle and the chapter written by the language
  // model of the settings, after showing what will be sent and the most it can cost; with the
  // prompt package, a folder to paste into any chat and its reply imported back. The drafts are
  // read here and reviewed on their own page (M2-11). With the AI features off (M4-10) only the
  // drafts already written are shown, and nothing when there are none.
  import { api, ApiError, call, type JobView, type Schemas } from '../api/client'
  import { cid } from '../campaign.svelte'
  import { ai } from '../config.svelte'
  import { report } from '../errors.svelte'
  import { i18n, t } from '../i18n.svelte'
  import { jobs, track } from '../jobs.svelte'
  import { href } from '../router.svelte'
  import { styleName } from '../styles'
  import ConfirmDialog from './ConfirmDialog.svelte'
  import JobCard from './JobCard.svelte'
  import PromptPreview from './PromptPreview.svelte'

  type Status = Schemas['JournalStatus']
  type Kind = Schemas['Draft']['kind']

  let { session, onchange }: { session: Schemas['Session']; onchange: () => void } = $props()

  let status = $state<Status | null>(null)
  let job = $state<string>()
  let ask = $state(false)
  let styles = $state<Schemas['JournalStyles'] | null>(null)
  let style = $state<string | null>(null) // for what is written next; null: the campaign's (M4-11)
  let preview = $state(false)
  let only = $state<Kind | null>(null)
  let live = $state<Schemas['JournalPartial'] | null>(null)
  let open = $state<string | null>(null)
  let text = $state('')
  let checked = $state<Schemas['SourceReport'] | null>(null)
  let packaged = $state<Partial<Record<Kind, string>>>({})

  async function load(id: string): Promise<void> {
    try {
      status = await call(api.GET('/api/campaigns/{campaign}/sessions/{session_id}/journal', { params: { path: { campaign: cid(), session_id: id }, query: { style: style ?? undefined } } }))
      if (ai.on && !styles) styles = await call(api.GET('/api/campaigns/{campaign}/journal-styles', { params: { path: { campaign: cid() } } }))
    } catch (err) {
      report(err)
    }
  }

  $effect(() => {
    void session.transcript
    void session.snapshot_after
    void load(session.session_id)
  })

  const chosen = $derived(styles?.styles.find((s) => s.id === (style ?? styles?.default)))

  async function makeDefault(id: string): Promise<void> {
    try {
      await call(api.PUT('/api/campaigns/{campaign}/journal-style', { params: { path: { campaign: cid() } }, body: { style: id } }))
      if (styles) styles.default = id
      style = null
    } catch (err) {
      report(err)
    }
  }

  const running = $derived(!!job && ['pending', 'running'].includes(jobs.get(job)?.state ?? ''))
  const plan = $derived(status?.plan ?? null)
  const exporting = $derived(plan?.provider === 'export')
  const chronicles = $derived(status?.drafts.filter((d) => d.kind === 'cronaca') ?? [])

  // while the job runs, show what the model has written so far
  $effect(() => {
    if (!running) return
    const timer = setInterval(async () => {
      try {
        live = await call(api.GET('/api/campaigns/{campaign}/sessions/{session_id}/journal/partial', { params: { path: { campaign: cid(), session_id: session.session_id } } }))
      } catch {
        // the next tick tries again
      }
    }, 1000)
    return () => clearInterval(timer)
  })

  function money(n: number | null | undefined): string {
    return n === null || n === undefined ? '?' : n.toLocaleString(i18n.locale, { minimumFractionDigits: 2, maximumFractionDigits: 2 })
  }

  const TARGET = 90 // percent of claims with sources a chronicle should reach (M2-10)

  function percent(n: number): string {
    return `${n.toLocaleString(i18n.locale, { maximumFractionDigits: 1 })}%`
  }

  function begin(kind: Kind | null): void {
    only = kind
    if (plan?.needs_confirmation) ask = true
    else void start()
  }

  async function start(): Promise<void> {
    const kinds: Kind[] = only ? [only] : ['cronaca', 'racconto']
    let view: JobView
    try {
      view = await call(
        api.POST('/api/campaigns/{campaign}/sessions/{session_id}/journal', {
          params: { path: { campaign: cid(), session_id: session.session_id } },
          body: { kinds, confirmed_cost: plan?.needs_confirmation ? (plan.cost_usd ?? 0) : null, style },
        }),
      )
    } catch (err) {
      report(err)
      return
    }
    job = view.id
    live = null
    const end = await track(view).catch(() => null)
    live = null
    if (end?.state === 'failed') {
      report(end.error_code ? new ApiError(end.error_code, end.error_params ?? {}) : new ApiError('job_failed', { error: end.error }))
    }
    await load(session.session_id)
    if (end?.state === 'done') onchange()
  }

  async function show(file: string): Promise<void> {
    if (open === file) {
      open = null
      return
    }
    try {
      const path = { campaign: cid(), session_id: session.session_id, file }
      text = (await call(api.GET('/api/campaigns/{campaign}/sessions/{session_id}/drafts/{file}', { params: { path } }))).text
      // a chronicle shows which of its claims cite their sources (M2-10)
      checked = file.startsWith('cronaca.') ? await call(api.GET('/api/campaigns/{campaign}/sessions/{session_id}/drafts/{file}/sources', { params: { path } })) : null
      open = file
    } catch (err) {
      report(err)
    }
  }

  async function makePackage(kind: Kind): Promise<void> {
    try {
      const pkg = await call(api.POST('/api/campaigns/{campaign}/sessions/{session_id}/journal/package', { params: { path: { campaign: cid(), session_id: session.session_id } }, body: { kind, style } }))
      packaged = { ...packaged, [kind]: pkg.folder }
      await openPackage(kind)
      await load(session.session_id)
    } catch (err) {
      report(err)
    }
  }

  async function openPackage(kind: Kind): Promise<void> {
    try {
      await call(api.POST('/api/campaigns/{campaign}/sessions/{session_id}/journal/package/open', { params: { path: { campaign: cid(), session_id: session.session_id } }, body: { kind } }))
    } catch (err) {
      report(err)
    }
  }

  async function importReply(kind: Kind): Promise<void> {
    try {
      await call(api.POST('/api/campaigns/{campaign}/sessions/{session_id}/journal/import', { params: { path: { campaign: cid(), session_id: session.session_id } }, body: { kind } }))
      await load(session.session_id)
      onchange()
    } catch (err) {
      report(err)
    }
  }

  async function setLanguage(language: 'it' | 'en'): Promise<void> {
    try {
      await call(api.PUT('/api/campaigns/{campaign}/journal-language', { params: { path: { campaign: cid() } }, body: { language } }))
      await load(session.session_id)
    } catch (err) {
      report(err)
    }
  }
</script>

{#if status && (ai.on || status.drafts.length)}
  <section class="card">
    <div class="head">
      <h2>{t('journal_title')}</h2>
      {#if plan && !exporting}
        <button class="primary" disabled={running} onclick={() => begin(null)}>
          {t(chronicles.length ? 'journal_rewrite' : 'journal_write')}
        </button>
      {/if}
    </div>

    {#if status.plan_error}
      <p class="muted">{t(`error_${status.plan_error.code}`, (status.plan_error.params ?? {}) as Record<string, unknown>)}</p>
    {:else if plan}
      <div class="row">
        <label class="label" for="journal-language">{t('journal_language')}</label>
        <select id="journal-language" value={status.language} onchange={(e) => setLanguage(e.currentTarget.value as 'it' | 'en')}>
          <option value="it">{t('journal_language_it')}</option>
          <option value="en">{t('journal_language_en')}</option>
        </select>
        <span class="muted small">{t('journal_language_campaign')}</span>
      </div>
      {#if styles}
        <div class="row">
          <label class="label" for="journal-style">{t('journal_style')}</label>
          <select id="journal-style" value={style ?? styles.default} onchange={(e) => ((style = e.currentTarget.value), void load(session.session_id))}>
            {#each styles.styles as s (s.id)}<option value={s.id}>{styleName(s)}</option>{/each}
          </select>
          <button onclick={() => (preview = true)}>{t('prompt_open')}</button>
        </div>
        <div class="row">
          <span class="label"></span>
          <span class="muted small">{#if style && style !== styles.default}{t('journal_style_draft')}{:else}{t('journal_style_campaign')}{/if} <a href={href('settings', 'styles')}>{t('journal_style_edit')}</a></span>
          {#if style && style !== styles.default}<button onclick={() => makeDefault(style!)}>{t('style_use')}</button>{/if}
        </div>
        {#if chosen?.language && chosen.language !== status.language && Object.keys(chosen.texts).length}
          <p class="small" role="note">{t('journal_style_language', { language: t(`journal_language_${chosen.language}`) })}</p>
        {/if}
      {/if}
      <p class="muted">
        {exporting ? t('journal_with_package') : t('journal_with', { provider: t(`llm_provider_${plan.provider}`), model: plan.model ?? '—' })}
        · <a href={href('settings')}>{t('journal_change_settings')}</a>
      </p>
      <p class="muted small">
        {t('journal_material', { facts: status.facts })}
        {#if status.has_transcript}· {t('journal_material_transcript')}{:else}· <strong>{t('journal_no_transcript')}</strong>{/if}
        {#if status.previous}· {t('journal_material_previous')}{/if}
      </p>
      {#if !exporting}
        <p class="muted small">
          {t('journal_estimate', { input: plan.input_tokens.toLocaleString(i18n.locale), output: plan.output_tokens.toLocaleString(i18n.locale) })}
          {#if plan.cost_usd === 0}· {t('journal_free')}{:else if plan.cost_usd !== null}· {t('journal_cost', { cost: money(plan.cost_usd) })}{:else}· {t('journal_cost_unknown')}{/if}
          {#if plan.blocks}· {t('journal_blocks', { blocks: plan.blocks })}{/if}
        </p>
      {:else}
        <p>{t('journal_export_intro')}</p>
        {#each ['cronaca', 'racconto'] as const as kind (kind)}
          <div class="row">
            <span class="label">{t(`journal_kind_${kind}`)}</span>
            <button disabled={kind === 'racconto' && !chronicles.length} onclick={() => makePackage(kind)}>{t('journal_package_make')}</button>
            {#if status.packages[kind] || packaged[kind]}
              <button onclick={() => openPackage(kind)}>{t('journal_package_open')}</button>
              <button class="primary" onclick={() => importReply(kind)}>{t('journal_package_import')}</button>
            {/if}
          </div>
        {/each}
        {#if !chronicles.length}<p class="muted small">{t('journal_export_chronicle_first')}</p>{/if}
      {/if}
    {/if}

    {#if jobs.get(job) && (running || jobs.get(job)?.state !== 'done')}
      <div class="job"><JobCard job={jobs.get(job)!} /></div>
    {/if}
    {#if running && live}
      <div class="live" aria-live="off">
        <p class="muted small">{t(`job_phase_${live.step}`)}</p>
        <pre>{live.text}</pre>
      </div>
    {/if}

    {#if status.drafts.length}
      <div class="head">
        <h3>{t('journal_drafts')}</h3>
        <a class="button primary" href={href('sessions', session.session_id, 'journal')}>{t('review_open')}</a>
      </div>
      <table>
        <thead>
          <tr>
            <th>{t('journal_col_note')}</th>
            <th>{t('journal_col_version')}</th>
            <th>{t('journal_col_when')}</th>
            <th>{t('journal_col_model')}</th>
            <th>{t('journal_col_cost')}</th>
            <th>{t('journal_col_sources')}</th>
            <th></th>
          </tr>
        </thead>
        <tbody>
          {#each [...status.drafts].reverse() as d (d.file)}
            <tr>
              <td>{t(`journal_kind_${d.kind}`)}{#if d.truncated} <span class="pill bad">{t('journal_truncated')}</span>{/if}</td>
              <td class="num">{d.version}</td>
              <td>{new Date(d.created_at).toLocaleString(i18n.locale, { dateStyle: 'medium', timeStyle: 'short' })}</td>
              <td>{d.model ?? t(`llm_provider_${d.provider}`)}{#if d.style}<br /><span class="muted small">{styleName(d.style)}</span>{/if}</td>
              <td class="num">{d.cost_usd === null ? '—' : `${money(d.cost_usd)} $`}</td>
              <td class="num">
                {#if d.sources}
                  <span class={['pill', d.sources.percent >= TARGET ? 'good' : 'bad']} title={t('journal_sources_title', { sourced: d.sources.sourced, claims: d.sources.claims })}>{percent(d.sources.percent)}</span>
                {:else}—{/if}
              </td>
              <td><button class="link" aria-expanded={open === d.file} onclick={() => show(d.file)}>{t(open === d.file ? 'journal_hide' : 'journal_show')}</button></td>
            </tr>
            {#if open === d.file}
              <tr class="text">
                <td colspan="7">
                  {#if checked}
                    <div class="sources">
                      <p>{t('journal_sources_summary', { sourced: checked.sourced, claims: checked.claims, percent: percent(checked.percent), target: percent(checked.target) })}</p>
                      {#if checked.sourced < checked.claims}
                        <p class="muted small">{t('journal_sources_missing')}</p>
                        <ul>
                          {#each checked.items.filter((c) => !c.sourced) as c (c.line)}
                            <li><span class="muted">{t('journal_sources_line', { line: c.line })}</span> {c.text}</li>
                          {/each}
                        </ul>
                      {/if}
                      {#if checked.unknown_refs.length}
                        <p class="muted small">{t('journal_sources_unknown', { ids: checked.unknown_refs.join(', ') })}</p>
                      {/if}
                    </div>
                  {/if}
                  <pre>{text}</pre>
                </td>
              </tr>
            {/if}
          {/each}
        </tbody>
      </table>
      {#if chronicles.length && plan && !exporting}
        <button class="link" disabled={running} onclick={() => begin('racconto')}>{t('journal_only_chapter')}</button>
      {/if}
    {/if}
    {#if ai.on}<p class="muted small">{t(exporting || plan?.provider === 'ollama' ? 'journal_local' : 'journal_online')}</p>{/if}
  </section>

  <PromptPreview bind:open={preview} sessionId={session.session_id} {style} />

  <ConfirmDialog bind:open={ask} title={t('journal_confirm_title')} confirmLabel={t('journal_confirm_ok')} onconfirm={start}>
    {#if plan}
      <p>{t('journal_confirm_text', { provider: t(`llm_provider_${plan.provider}`), model: plan.model ?? '—' })}</p>
      <p>
        {t('journal_estimate', { input: plan.input_tokens.toLocaleString(i18n.locale), output: plan.output_tokens.toLocaleString(i18n.locale) })}
        <br /><strong>{plan.cost_usd !== null ? t('journal_cost', { cost: money(plan.cost_usd) }) : t('journal_cost_unknown')}</strong>
      </p>
      <p class="muted small">{t('journal_confirm_note', { date: plan.prices_checked })}</p>
    {/if}
  </ConfirmDialog>
{/if}

<style>
  .head {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
  }
  .label {
    width: 160px;
    flex-shrink: 0;
  }
  .small {
    font-size: 12px;
  }
  .job {
    margin: 12px 0;
  }
  pre {
    white-space: pre-wrap;
    font-family: inherit;
    max-height: 480px;
    overflow: auto;
    margin: 0;
  }
  .live pre {
    max-height: 240px;
  }
  table {
    width: 100%;
    margin-bottom: 8px;
  }
  .sources {
    margin: 0 0 12px;
    padding: 8px 12px;
    border-left: 2px solid var(--line-soft);
  }
  .sources p,
  .sources ul {
    margin: 4px 0;
  }
  h3 {
    margin: 16px 0 8px;
    font-size: 15px;
  }
  button {
    white-space: nowrap;
  }
</style>
