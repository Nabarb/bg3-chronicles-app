<script lang="ts">
  // Reading and correcting a session's transcript (M2-06): every track merged in time, each player
  // with a colour; a player for the tracks, synchronised with the text (a click on a time plays
  // from that line, the line playing is highlighted); search; replacement everywhere (whole word,
  // case ignored) with the count first; the text of one line. Corrections go to corrections.json:
  // what Whisper wrote is kept and every correction can be undone.
  import { tick } from 'svelte'
  import { api, ApiError, call, type Schemas } from '../lib/api/client'
  import { cid } from '../lib/campaign.svelte'
  import PageHeader from '../lib/components/PageHeader.svelte'
  import { report } from '../lib/errors.svelte'
  import { t } from '../lib/i18n.svelte'
  import { href, router } from '../lib/router.svelte'
  import { sessionTitle } from '../lib/session'

  type Line = Schemas['MergedLine']

  let session = $state<Schemas['Session'] | null>(null)
  let merged = $state<Schemas['MergedTranscript'] | null>(null)
  let fixes = $state<Schemas['Corrections'] | null>(null)
  let missing = $state(false)

  async function load(id: string): Promise<void> {
    session = merged = fixes = null
    missing = false
    try {
      session = await call(api.GET('/api/campaigns/{campaign}/sessions/{session_id}', { params: { path: { campaign: cid(), session_id: id } } }))
      ;[merged, fixes] = await Promise.all([
        call(api.GET('/api/campaigns/{campaign}/sessions/{session_id}/transcript/merged', { params: { path: { campaign: cid(), session_id: id } } })),
        call(api.GET('/api/campaigns/{campaign}/sessions/{session_id}/transcript/corrections', { params: { path: { campaign: cid(), session_id: id } } })),
      ])
    } catch (err) {
      if (err instanceof ApiError && err.code === 'merged_missing') missing = true
      else report(err)
    }
  }

  $effect(() => {
    if (router.param) void load(router.param)
  })

  // a line named in the address (`.../transcript/L0123`, from the journal's sources): shown at
  // the centre and marked
  const target = $derived(router.item)
  $effect(() => {
    if (!merged || !target) return
    void tick().then(() => document.getElementById(`line-${target}`)?.scrollIntoView({ block: 'center' }))
  })

  const id = $derived(session?.session_id ?? '')
  const lines = $derived(merged?.lines ?? [])
  const tracks = $derived([...new Set(lines.map((l) => l.track))].sort((a, b) => a - b))
  const names = $derived(new Map(lines.map((l) => [l.track, l.player ?? l.username])))
  const byTrack = $derived.by(() => {
    const out = new Map<number, Line[]>()
    for (const l of lines) out.set(l.track, [...(out.get(l.track) ?? []), l])
    return out
  })
  const edited = $derived(lines.filter((l) => l.original != null).length)
  const handEdits = $derived(merged?.corrections?.edits ?? 0)
  const stale = $derived(merged?.corrections?.stale ?? [])

  async function saved(next: Schemas['MergedTranscript']): Promise<void> {
    merged = next
    fixes = await call(api.GET('/api/campaigns/{campaign}/sessions/{session_id}/transcript/corrections', { params: { path: { campaign: cid(), session_id: id } } }))
  }

  // ---------------------------------------------------------------- audio
  let audio = $state<HTMLAudioElement>()
  let playing = $state<number | null>(null)
  let now = $state(0)
  let follow = $state(true)
  let audioError = $state(false)
  const urls = new Map<number, string>()

  async function trackUrl(n: number): Promise<string> {
    const known = urls.get(n)
    if (known) return known
    const res = await call(api.GET('/api/campaigns/{campaign}/sessions/{session_id}/recording/{number}/audio', { params: { path: { campaign: cid(), session_id: id, number: n } } }))
    urls.set(n, res.url)
    return res.url
  }

  async function play(line: Line): Promise<void> {
    if (!audio) return
    audioError = false
    try {
      if (playing !== line.track) {
        const url = await trackUrl(line.track)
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

  // the line of the playing track at the current time: the last one started
  const active = $derived.by(() => {
    if (playing === null) return null
    const list = byTrack.get(playing) ?? []
    let lo = 0
    let hi = list.length - 1
    let found: Line | null = null
    while (lo <= hi) {
      const mid = (lo + hi) >> 1
      if (list[mid].start <= now + 0.05) {
        found = list[mid]
        lo = mid + 1
      } else hi = mid - 1
    }
    return found && now <= found.end + 2 ? found.id : null
  })

  $effect(() => {
    if (follow && active && audio && !audio.paused) {
      document.getElementById(`line-${active}`)?.scrollIntoView({ block: 'nearest' })
    }
  })

  // ---------------------------------------------------------------- search
  let query = $state('')
  let at = $state(0)
  const needle = $derived(query.trim().toLowerCase())
  const matches = $derived(needle ? lines.filter((l) => l.text.toLowerCase().includes(needle)).map((l) => l.id) : [])

  async function jump(step: number): Promise<void> {
    if (!matches.length) return
    at = (at + step + matches.length) % matches.length
    await tick()
    document.getElementById(`line-${matches[at]}`)?.scrollIntoView({ block: 'center' })
  }

  function parts(text: string): { text: string; hit: boolean }[] {
    if (!needle) return [{ text, hit: false }]
    const out: { text: string; hit: boolean }[] = []
    const low = text.toLowerCase()
    let i = 0
    for (let j = low.indexOf(needle); j >= 0; j = low.indexOf(needle, j + needle.length)) {
      if (j > i) out.push({ text: text.slice(i, j), hit: false })
      out.push({ text: text.slice(j, j + needle.length), hit: true })
      i = j + needle.length
    }
    if (i < text.length) out.push({ text: text.slice(i), hit: false })
    return out
  }

  // ---------------------------------------------------------------- replace
  let find = $state('')
  let replacement = $state('')
  let count = $state<number | null>(null)
  let busy = $state(false)

  $effect(() => {
    const word = find.trim()
    const session_id = id
    count = null
    if (!word || !session_id) return
    const timer = setTimeout(async () => {
      try {
        const res = await call(api.GET('/api/campaigns/{campaign}/sessions/{session_id}/transcript/occurrences', { params: { path: { campaign: cid(), session_id }, query: { find: word } } }))
        if (find.trim() === word) count = res.count
      } catch (err) {
        report(err)
      }
    }, 250)
    return () => clearTimeout(timer)
  })

  async function replaceAll(e: SubmitEvent): Promise<void> {
    e.preventDefault()
    if (!count) return
    busy = true
    try {
      await saved(await call(api.POST('/api/campaigns/{campaign}/sessions/{session_id}/transcript/replacements', { params: { path: { campaign: cid(), session_id: id } }, body: { find: find.trim(), replace: replacement } })))
      find = replacement = ''
    } catch (err) {
      report(err)
    } finally {
      busy = false
    }
  }

  async function undo(index: number): Promise<void> {
    busy = true
    try {
      await saved(await call(api.DELETE('/api/campaigns/{campaign}/sessions/{session_id}/transcript/replacements/{index}', { params: { path: { campaign: cid(), session_id: id, index } } })))
    } catch (err) {
      report(err)
    } finally {
      busy = false
    }
  }

  // ---------------------------------------------------------------- one line
  let editing = $state<string | null>(null)
  let draft = $state('')

  async function edit(line: Line): Promise<void> {
    editing = line.id
    draft = line.text
    await tick()
    document.getElementById(`edit-${line.id}`)?.focus()
  }

  async function save(line: Line, text: string): Promise<void> {
    busy = true
    try {
      await saved(await call(api.PUT('/api/campaigns/{campaign}/sessions/{session_id}/transcript/lines/{line_id}', { params: { path: { campaign: cid(), session_id: id, line_id: line.id } }, body: { text } })))
      editing = null
    } catch (err) {
      report(err)
    } finally {
      busy = false
    }
  }

  function keys(e: KeyboardEvent, line: Line): void {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      void save(line, draft)
    } else if (e.key === 'Escape') {
      editing = null
    }
  }

  function clock(seconds: number): string {
    const s = Math.round(seconds)
    const h = Math.floor(s / 3600)
    const m = Math.floor((s % 3600) / 60)
    const ss = String(s % 60).padStart(2, '0')
    return `${h}:${String(m).padStart(2, '0')}:${ss}`
  }
</script>

{#if session}
  <PageHeader eyebrow={sessionTitle(session)} title={t('transcript_page_title')}>
    <a class="button" href={href('sessions', session.session_id)}>{t('common_back')}</a>
  </PageHeader>

  {#if missing}
    <p class="muted">{t('error_merged_missing')}</p>
  {:else if merged}
    <div class="bar card">
      <div class="player">
        <audio
          bind:this={audio}
          controls
          preload="none"
          ontimeupdate={() => (now = audio?.currentTime ?? 0)}
          onerror={() => playing !== null && (audioError = true)}
        ></audio>
        <span class="muted small">
          {playing === null ? t('transcript_player_hint') : t('transcript_player_track', { player: names.get(playing) ?? playing })}
        </span>
        <label class="check small"><input type="checkbox" bind:checked={follow} /> {t('transcript_follow')}</label>
      </div>
      {#if audioError}<p class="bad small" role="alert">{t('transcript_audio_error')}</p>{/if}
      <div class="search">
        <input type="search" bind:value={query} placeholder={t('transcript_search')} aria-label={t('transcript_search')} oninput={() => (at = 0)} />
        {#if needle}
          <span class="muted small num" role="status">{matches.length ? t('transcript_search_count', { at: at + 1, count: matches.length }) : t('transcript_search_none')}</span>
          <button disabled={!matches.length} onclick={() => jump(-1)} aria-label={t('transcript_search_prev')}>↑</button>
          <button disabled={!matches.length} onclick={() => jump(1)} aria-label={t('transcript_search_next')}>↓</button>
        {/if}
      </div>
      <div class="legend small">
        {#each tracks as n (n)}<span><i class="dot p{(n - 1) % 6}"></i>{names.get(n)}</span>{/each}
      </div>
    </div>

    <section class="card">
      <h2>{t('transcript_replace_title')}</h2>
      <form class="replace" onsubmit={replaceAll}>
        <label class="field">
          <span class="muted small">{t('transcript_replace_find')}</span>
          <input bind:value={find} maxlength="200" />
        </label>
        <label class="field">
          <span class="muted small">{t('transcript_replace_with')}</span>
          <input bind:value={replacement} maxlength="200" />
        </label>
        <button class="primary" type="submit" disabled={busy || !count}>
          {count ? t('transcript_replace_do', { count }) : t('transcript_replace_button')}
        </button>
      </form>
      <p class="muted small" role="status">
        {#if find.trim() && count === 0}{t('transcript_replace_none')}{:else}{t('transcript_replace_hint')}{/if}
      </p>
      {#if fixes?.replacements.length}
        <ul class="fixes">
          {#each fixes.replacements as r, i (i)}
            <li>
              <span>«{r.find}» → «{r.replace}»</span>
              <button class="link" disabled={busy} onclick={() => undo(i)}>{t('transcript_replace_undo')}</button>
            </li>
          {/each}
        </ul>
      {/if}
      <p class="muted small">
        {t('transcript_corrections_summary', { lines: edited, edits: handEdits })}
      </p>
      {#if stale.length}
        <p class="bad small" role="alert">{t('transcript_corrections_stale', { count: stale.length })}</p>
      {/if}
    </section>

    <section class="card">
      <ol class="lines">
        {#each lines as line (line.id)}
          <li
            id="line-{line.id}"
            class="p{(line.track - 1) % 6}"
            class:active={active === line.id}
            class:found={needle && matches[at] === line.id}
            class:target={target === line.id}
          >
            <button class="time num" onclick={() => play(line)} aria-label={t('transcript_play_from', { time: clock(line.start) })}>{clock(line.start)}</button>
            <strong class="who">{line.player ?? line.username}</strong>
            {#if editing === line.id}
              <span class="editor">
                <textarea id="edit-{line.id}" bind:value={draft} rows="2" onkeydown={(e) => keys(e, line)} aria-label={t('transcript_edit_label', { id: line.id })}></textarea>
                <span class="row">
                  <button class="primary" disabled={busy} onclick={() => save(line, draft)}>{t('transcript_edit_save')}</button>
                  <button onclick={() => (editing = null)}>{t('transcript_edit_cancel')}</button>
                  {#if line.original != null}
                    <button class="link" disabled={busy} onclick={() => save(line, line.original ?? '')}>{t('transcript_edit_restore')}</button>
                  {/if}
                </span>
                {#if line.original != null}<span class="muted small">{t('transcript_edit_original', { text: line.original })}</span>{/if}
              </span>
            {:else}
              <span class="text">
                {#each parts(line.text) as p, i (i)}{#if p.hit}<mark>{p.text}</mark>{:else}{p.text}{/if}{/each}
                {#if line.original != null}<span class="pill small" title={line.original}>{t('transcript_edited')}</span>{/if}
              </span>
              <button class="edit link" onclick={() => edit(line)} aria-label={t('transcript_edit_label', { id: line.id })}>{t('transcript_edit')}</button>
            {/if}
          </li>
        {/each}
      </ol>
      {#if merged.dropped.length}
        <details>
          <summary class="muted small">{t('transcript_dropped', { count: merged.dropped.length })}</summary>
          <ul class="dropped small">
            {#each merged.dropped as d, i (i)}
              <li><span class="muted num">{clock(d.start)}</span> {d.text} <span class="muted">· {t(`transcript_reason_${d.reason}`)}</span></li>
            {/each}
          </ul>
        </details>
      {/if}
    </section>
  {/if}
{/if}

<style>
  /* one hue per track, readable on both themes; names stay in the text colour */
  .p0 { --who: light-dark(#1f7a8c, #6cc3d6); }
  .p1 { --who: light-dark(#b5541c, #f0a070); }
  .p2 { --who: light-dark(#6a4c9c, #b9a0e8); }
  .p3 { --who: light-dark(#3d7a2a, #8fd07a); }
  .p4 { --who: light-dark(#a3306a, #f08cbc); }
  .p5 { --who: light-dark(#7a6a1c, #d8c060); }
  .bar {
    position: sticky;
    top: 0;
    z-index: 2;
    display: grid;
    gap: 10px;
  }
  .player,
  .search,
  .legend,
  .row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 12px;
  }
  audio {
    height: 36px;
    min-width: 280px;
    flex: 1;
  }
  .check {
    display: inline-flex;
    align-items: center;
    gap: 6px;
  }
  .search input {
    flex: 1;
    min-width: 200px;
  }
  .legend span {
    display: inline-flex;
    align-items: center;
    gap: 6px;
  }
  .dot {
    width: 10px;
    height: 10px;
    border-radius: 50%;
    background: var(--who);
  }
  .replace {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-end;
    gap: 12px;
  }
  .field {
    display: grid;
    gap: 4px;
  }
  .fixes {
    margin: 8px 0;
    padding-left: 18px;
  }
  .fixes li {
    display: flex;
    gap: 12px;
    align-items: baseline;
  }
  .lines {
    list-style: none;
    margin: 0;
    padding: 0;
  }
  .lines li {
    display: grid;
    grid-template-columns: auto 9em 1fr auto;
    gap: 10px;
    align-items: baseline;
    padding: 4px 6px;
    border-left: 3px solid var(--who);
    border-radius: 2px;
    scroll-margin: 190px 0 24px; /* below the sticky player */
  }
  .lines li + li {
    margin-top: 2px;
  }
  .lines li.active {
    background: var(--selected);
  }
  .lines li.found,
  .lines li.target {
    outline: 2px solid var(--gold);
  }
  .time {
    min-height: 0;
    padding: 2px 6px;
    font-size: 12px;
  }
  .who {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .text .pill {
    margin-left: 6px;
  }
  .edit {
    opacity: 0;
  }
  .lines li:hover .edit,
  .edit:focus-visible {
    opacity: 1;
  }
  .editor {
    display: grid;
    gap: 6px;
    grid-column: 3 / 5;
  }
  textarea {
    width: 100%;
    font: inherit;
  }
  mark {
    background: var(--gold);
    color: var(--on-gold);
    border-radius: 2px;
  }
  .link {
    background: none;
    border: none;
    color: var(--gold);
    text-decoration: underline;
    cursor: pointer;
    min-height: 0;
    padding: 0;
  }
  .num {
    font-variant-numeric: tabular-nums;
  }
  .small {
    font-size: 12px;
  }
  .bad {
    color: var(--bad);
  }
  .dropped {
    margin: 6px 0;
    padding-left: 16px;
  }
</style>
