<script lang="ts">
  // Reviewing a session's journal (M2-11): the chronicle and the chapter side by side, any
  // version of each; a sources panel that shows the transcript lines and save facts a claim
  // cites, plays a line from its recording and opens it in the transcript; one section rewritten
  // by the model after showing the cost; edits saved as new versions. Nothing is overwritten.
  import { api, ApiError, call, type JobView, type Schemas } from '../lib/api/client'
  import { cid } from '../lib/campaign.svelte'
  import ConfirmDialog from '../lib/components/ConfirmDialog.svelte'
  import Highlights from '../lib/components/Highlights.svelte'
  import JobCard from '../lib/components/JobCard.svelte'
  import { ai } from '../lib/config.svelte'
  import NotePane, { type Pick } from '../lib/components/NotePane.svelte'
  import PageHeader from '../lib/components/PageHeader.svelte'
  import { report } from '../lib/errors.svelte'
  import { i18n, t } from '../lib/i18n.svelte'
  import { jobs, track } from '../lib/jobs.svelte'
  import { refKey } from '../lib/markdown'
  import { href, router } from '../lib/router.svelte'
  import { sessionTitle } from '../lib/session'

  type Kind = Schemas['Draft']['kind']
  type Line = Schemas['MergedLine']
  type Fact = Record<string, unknown> & { id: string; kind: string }

  let session = $state<Schemas['Session'] | null>(null)
  let status = $state<Schemas['JournalStatus'] | null>(null)
  let merged = $state<Schemas['MergedTranscript'] | null>(null)
  let files = $state<Partial<Record<Kind, string>>>({})
  let facts = $state<Partial<Record<Kind, Fact[]>>>({})
  let pick = $state<Pick | null>(null)

  async function refresh(id: string): Promise<void> {
    status = await call(api.GET('/api/campaigns/{campaign}/sessions/{session_id}/journal', { params: { path: { campaign: cid(), session_id: id } } }))
    const next = { ...files }
    for (const kind of ['cronaca', 'racconto'] as const) {
      const mine = status.drafts.filter((d) => d.kind === kind)
      if (!mine.some((d) => d.file === next[kind])) next[kind] = mine.at(-1)?.file
    }
    files = next
  }

  async function load(id: string): Promise<void> {
    session = status = merged = null
    files = {}
    pick = null
    try {
      session = await call(api.GET('/api/campaigns/{campaign}/sessions/{session_id}', { params: { path: { campaign: cid(), session_id: id } } }))
      await refresh(id)
      merged = await call(api.GET('/api/campaigns/{campaign}/sessions/{session_id}/transcript/merged', { params: { path: { campaign: cid(), session_id: id } } })).catch(() => null)
    } catch (err) {
      report(err)
    }
  }

  $effect(() => {
    if (router.param) void load(router.param)
  })

  const id = $derived(session?.session_id ?? '')
  const byKind = $derived({
    cronaca: status?.drafts.filter((d) => d.kind === 'cronaca') ?? [],
    racconto: status?.drafts.filter((d) => d.kind === 'racconto') ?? [],
  })
  const exporting = $derived(status?.plan?.provider === 'export')
  const canRewrite = $derived(ai.on && !!status?.plan && !exporting)
  const lines = $derived(new Map((merged?.lines ?? []).map((l) => [refKey(l.id), l])))
  const factMap = $derived(new Map((facts[pick?.kind ?? 'cronaca'] ?? []).map((f) => [refKey(f.id), f])))

  // the facts a note can cite come from the material of its version's run
  function loadFacts(kind: Kind, file: string | undefined): void {
    if (!id || !file) return
    call(api.GET('/api/campaigns/{campaign}/sessions/{session_id}/drafts/{file}/facts', { params: { path: { campaign: cid(), session_id: id, file } } }))
      .then((f) => (facts = { ...facts, [kind]: f as Fact[] }))
      .catch(report)
  }
  $effect(() => loadFacts('cronaca', files.cronaca))
  $effect(() => loadFacts('racconto', files.racconto))

  function saved(entry: Schemas['Draft']): void {
    files = { ...files, [entry.kind]: entry.file }
    pick = null
    void refresh(id).catch(report)
  }

  // the sources of a highlight: its facts belong to the chronicle it was proposed with
  function cite(refs: string[], draft: string | null): void {
    if (draft && byKind.cronaca.some((d) => d.file === draft)) files = { ...files, cronaca: draft }
    pick = { kind: 'cronaca', line: -1, refs, claim: null }
  }

  // ---------------------------------------------------------------- audio
  let audio = $state<HTMLAudioElement>()
  let playing = $state<number | null>(null)
  let audioError = $state(false)
  const urls = new Map<number, string>()

  async function play(line: Line): Promise<void> {
    if (!audio) return
    audioError = false
    try {
      if (playing !== line.track) {
        let url = urls.get(line.track)
        if (!url) {
          url = (await call(api.GET('/api/campaigns/{campaign}/sessions/{session_id}/recording/{number}/audio', { params: { path: { campaign: cid(), session_id: id, number: line.track } } }))).url
          urls.set(line.track, url)
        }
        const el = audio
        const ready = new Promise((resolve, reject) => {
          el.addEventListener('loadedmetadata', resolve, { once: true })
          el.addEventListener('error', () => reject(new DOMException('unsupported')), { once: true })
        })
        audio.src = url
        audio.load()
        playing = line.track
        await ready
      }
      audio.currentTime = line.start
      await audio.play()
    } catch (err) {
      if (err instanceof DOMException) audioError = true
      else report(err)
    }
  }

  function clock(seconds: number): string {
    const s = Math.floor(seconds)
    return `${Math.floor(s / 3600)}:${String(Math.floor((s % 3600) / 60)).padStart(2, '0')}:${String(s % 60).padStart(2, '0')}`
  }

  // the facts of the log (M4-06) have many numbers: each with its name
  function numbers(f: Fact): string {
    const value = (v: unknown): string => {
      if (Array.isArray(v)) return v.join(', ')
      if (v && typeof v === 'object') {
        const r = v as Record<string, unknown>
        if ('target' in r) return t('combat_hit', { who: String(r.who), dmg: String(r.damage), target: String(r.target) })
        if ('who' in r) return `${value(r.who)}${'count' in r ? ` (${r.count})` : ''}`
        return Object.entries(r)
          .map(([who, n]) => `${who} ${n}`)
          .join(', ')
      }
      return String(v)
    }
    return Object.entries(f)
      .filter(([k]) => k !== 'id' && k !== 'kind')
      .map(([k, v]) => (v === true ? t(`fact_field_${k}`) : `${t(`fact_field_${k}`)}: ${value(v)}`))
      .join(' · ')
  }

  // what a fact says, without its id and kind: values only, lists joined
  function describe(f: Fact): string {
    if (f.kind === 'combat' || f.kind === 'session_stats') return numbers(f)
    if (f.kind === 'log') return [f.at, f.text, ...(f.reloaded ? [t('fact_field_reloaded')] : [])].join(' · ')
    const value = (v: unknown): string => {
      if (Array.isArray(v)) return v.map(value).join(' · ')
      if (v && typeof v === 'object') {
        const r = v as Record<string, unknown>
        if ('success' in r) return `${r.who ?? ''} ${r.skill ?? ''} ${r.success ? '✓' : '✗'}`.trim()
        return Object.values(r).map(value).join(' ')
      }
      return String(v)
    }
    return Object.entries(f)
      .filter(([k]) => k !== 'id' && k !== 'kind')
      .map(([k, v]) => (k === 'between' ? (v as string[]).join('–') : value(v)))
      .join(' · ')
  }

  // ---------------------------------------------------------------- rewriting a section
  let target = $state<{ file: string; kind: Kind; section: Schemas['DraftSection'] } | null>(null)
  let ask = $state(false)
  let instruction = $state('')
  let plan = $state<Schemas['JournalPlan'] | null>(null)
  let job = $state<string>()
  let live = $state<Schemas['JournalPartial'] | null>(null)
  const running = $derived(!!job && ['pending', 'running'].includes(jobs.get(job)?.state ?? ''))

  function rewrite(file: string, section: Schemas['DraftSection']): void {
    const kind = status?.drafts.find((d) => d.file === file)?.kind
    if (!kind) return
    target = { file, kind, section }
    instruction = ''
    plan = null
    ask = true
    void estimate()
  }

  async function estimate(): Promise<void> {
    if (!target) return
    const { file, section } = target
    try {
      plan = await call(
        api.GET('/api/campaigns/{campaign}/sessions/{session_id}/drafts/{file}/sections/{index}/plan', {
          params: { path: { campaign: cid(), session_id: id, file, index: section.index }, query: { instruction: instruction.trim() || undefined } },
        }),
      )
    } catch (err) {
      ask = false
      report(err)
    }
  }

  // the estimate follows what the user writes, a little after they stop
  let timer: ReturnType<typeof setTimeout> | undefined
  function typed(): void {
    clearTimeout(timer)
    timer = setTimeout(() => void estimate(), 400)
  }

  async function start(): Promise<void> {
    if (!target) return
    const { file, kind, section } = target
    let view: JobView
    try {
      view = await call(
        api.POST('/api/campaigns/{campaign}/sessions/{session_id}/drafts/{file}/sections/{index}', {
          params: { path: { campaign: cid(), session_id: id, file, index: section.index } },
          body: { instruction: instruction.trim() || null, confirmed_cost: plan?.needs_confirmation ? (plan.cost_usd ?? 0) : null },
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
    if (end?.state === 'done') {
      files = { ...files, [kind]: undefined }
      pick = null
    }
    await refresh(id).catch(report)
  }

  $effect(() => {
    if (!running) return
    const tick = setInterval(async () => {
      try {
        live = await call(api.GET('/api/campaigns/{campaign}/sessions/{session_id}/journal/partial', { params: { path: { campaign: cid(), session_id: id } } }))
      } catch {
        // the next tick tries again
      }
    }, 1000)
    return () => clearInterval(tick)
  })

  function money(n: number | null | undefined): string {
    return n === null || n === undefined ? '?' : n.toLocaleString(i18n.locale, { minimumFractionDigits: 2, maximumFractionDigits: 2 })
  }
</script>

{#if session}
  <PageHeader eyebrow={sessionTitle(session)} title={t('review_page_title')}>
    <a class="button" href={href('sessions', session.session_id)}>{t('common_back')}</a>
  </PageHeader>

  {#if session && status}
    <Highlights sessionId={session.session_id} version={status.drafts.length} onrefs={cite} />
  {/if}
  {#if status && !status.drafts.length}
    <p class="muted">{t(ai.on ? 'review_none' : 'review_none_ai_off')}</p>
  {:else if status}
    {#if exporting}<p class="muted small">{t('review_rewrite_export')}</p>{/if}
    {#if job && jobs.get(job) && (running || jobs.get(job)?.state !== 'done')}
      <div class="card status">
        <JobCard job={jobs.get(job)!} />
        {#if running && live}<pre class="live">{live.text}</pre>{/if}
      </div>
    {/if}

    <div class="layout">
      <div class="notes">
        {#each ['cronaca', 'racconto'] as const as kind (kind)}
          <NotePane
            sessionId={id}
            {kind}
            entries={byKind[kind]}
            bind:file={files[kind]}
            {canRewrite}
            locked={running}
            selected={pick}
            onselect={(p) => (pick = p)}
            onrewrite={rewrite}
            onsaved={saved}
          />
        {/each}
      </div>

      <aside class="card sources" aria-label={t('review_sources_title')}>
        <h2>{t('review_sources_title')}</h2>
        <audio bind:this={audio} controls preload="none"></audio>
        {#if audioError}<p class="bad small" role="alert">{t('transcript_audio_error')}</p>{/if}
        {#if !pick}
          <p class="muted small">{t('review_sources_hint')}</p>
        {:else}
          {#if pick.claim}
            <p class="claim">{pick.claim.text}</p>
            {#if !pick.claim.refs.length}<p class="bad small">{t('review_claim_none')}</p>{/if}
          {/if}
          <ul class="refs">
            {#each pick.refs as ref (ref)}
              {@const line = ref.startsWith('L') ? lines.get(refKey(ref)) : undefined}
              {@const fact = !ref.startsWith('L') ? factMap.get(refKey(ref)) : undefined}
              <li>
                {#if line}
                  <div class="refhead">
                    <span class="num muted">{line.id}</span>
                    <button class="time num" onclick={() => play(line)} aria-label={t('review_play', { time: clock(line.start) })}>▶ {clock(line.start)}</button>
                    <strong>{line.player ?? line.username}</strong>
                  </div>
                  <p>{line.text}</p>
                  <a class="small" href={href('sessions', id, 'transcript', line.id)}>{t('review_line_open')}</a>
                {:else if fact}
                  <div class="refhead">
                    <span class="num muted">{fact.id}</span>
                    <strong>{t(`fact_kind_${fact.kind}`)}</strong>
                  </div>
                  <p>{describe(fact)}</p>
                {:else}
                  <p class="bad small">{t('review_ref_missing', { id: ref })}</p>
                {/if}
              </li>
            {/each}
          </ul>
        {/if}
      </aside>
    </div>
  {/if}

  <ConfirmDialog bind:open={ask} title={t('review_rewrite_title', { section: target?.section.title ?? '' })} confirmLabel={t('review_rewrite_ok')} onconfirm={start}>
    <p>{t('review_rewrite_intro')}</p>
    <label class="field">
      <span class="muted small">{t('review_instruction')}</span>
      <textarea bind:value={instruction} rows="3" maxlength="2000" placeholder={t('review_instruction_hint')} oninput={typed}></textarea>
    </label>
    {#if plan}
      <p class="small">
        {t('journal_with', { provider: t(`llm_provider_${plan.provider}`), model: plan.model ?? '—' })}<br />
        {t('journal_estimate', { input: plan.input_tokens.toLocaleString(i18n.locale), output: plan.output_tokens.toLocaleString(i18n.locale) })}
        · <strong>{plan.cost_usd === 0 ? t('journal_free') : plan.cost_usd !== null ? t('journal_cost', { cost: money(plan.cost_usd) }) : t('journal_cost_unknown')}</strong>
      </p>
      {#if plan.needs_confirmation}<p class="muted small">{t('journal_confirm_note', { date: plan.prices_checked })}</p>{/if}
    {/if}
  </ConfirmDialog>
{/if}

<style>
  .small {
    font-size: 12px;
  }
  .status {
    margin-bottom: 16px;
  }
  .live {
    white-space: pre-wrap;
    font-family: inherit;
    max-height: 200px;
    overflow: auto;
    margin: 8px 0 0;
  }
  .layout {
    display: grid;
    grid-template-columns: minmax(0, 1fr) 340px;
    gap: 16px;
    align-items: start;
  }
  .notes {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 16px;
    align-items: start;
  }
  @media (max-width: 1500px) {
    .notes {
      grid-template-columns: minmax(0, 1fr);
    }
  }
  @media (max-width: 1000px) {
    .layout {
      grid-template-columns: minmax(0, 1fr);
    }
  }
  .sources {
    position: sticky;
    top: 0;
    max-height: calc(100vh - 32px);
    overflow: auto;
    display: grid;
    gap: 8px;
  }
  .sources h2 {
    margin: 0;
  }
  audio {
    width: 100%;
    height: 36px;
  }
  .claim {
    margin: 0;
    padding: 6px 8px;
    border-left: 3px solid var(--gold);
    background: var(--hover);
    border-radius: 2px;
  }
  .refs {
    list-style: none;
    margin: 0;
    padding: 0;
    display: grid;
    gap: 10px;
  }
  .refs li {
    border-top: 1px solid var(--line-soft);
    padding-top: 8px;
  }
  .refs p {
    margin: 4px 0;
  }
  .refhead {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
  }
  .time {
    min-height: 0;
    padding: 2px 6px;
    font-size: 12px;
  }
  .field {
    display: grid;
    gap: 4px;
    margin: 8px 0;
  }
  .field textarea {
    width: 100%;
  }
</style>
