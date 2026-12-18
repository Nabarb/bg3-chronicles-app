<script lang="ts">
  // Compare two snapshots (M1-18): A and B (default: second-to-last and last), summary on top,
  // expandable sections of the semantic diff with a text filter, approval chart A -> B, and the
  // two state.json side by side at any section. `#/compare/<A>..<B>` links to a comparison.
  import { tick } from 'svelte'
  import { api, call, type Schemas } from '../lib/api/client'
  import { cid } from '../lib/campaign.svelte'
  import ApprovalChart from '../lib/components/compare/ApprovalChart.svelte'
  import JsonDiff from '../lib/components/compare/JsonDiff.svelte'
  import PageHeader from '../lib/components/PageHeader.svelte'
  import { pairParam, parsePair, signed, truncate, type Diff } from '../lib/compare'
  import { report } from '../lib/errors.svelte'
  import { i18n, t } from '../lib/i18n.svelte'
  import { go, href, router } from '../lib/router.svelte'
  import { matches, rollText } from '../lib/snapshot'

  type Snap = Schemas['SnapshotEntry']

  let snaps = $state<Snap[] | null>(null)
  let diff = $state<Diff | null>(null)
  let loading = $state(false)
  let query = $state('')
  let states = $state<{ key: string; a: unknown; b: unknown } | null>(null)
  let pointer = $state('/party')
  let jsonOpen = $state(false)
  let jsonSection = $state<HTMLElement>()
  let scrollPending = false
  const FLAGS_PAGE = 200
  let flagsShown = $state(FLAGS_PAGE)

  const pair = $derived(parsePair(router.param))
  const ids = $derived((snaps ?? []).map((s) => s.snapshot_id))
  const a = $derived(pair[0] && ids.includes(pair[0]) ? pair[0] : (ids.at(-2) ?? null))
  const b = $derived(pair[1] && ids.includes(pair[1]) ? pair[1] : (ids.at(-1) ?? null))

  function label(id: string | null): string {
    const s = snaps?.find((x) => x.snapshot_id === id)
    if (!s) return id ?? '—'
    const when = s.save_time ? new Date(s.save_time).toLocaleString(i18n.locale, { dateStyle: 'medium', timeStyle: 'short' }) : ''
    return [s.session_label || s.save_name || s.snapshot_id, when].filter(Boolean).join(' · ')
  }

  function choose(nextA: string | null, nextB: string | null): void {
    if (nextA && nextB) go('compare', pairParam(nextA, nextB))
  }

  async function loadSnaps(): Promise<void> {
    try {
      snaps = await call(api.GET('/api/campaigns/{campaign}/snapshots', { params: { path: { campaign: cid() } } }))
    } catch (err) {
      snaps = []
      report(err)
    }
  }

  // the diff follows the pair; the two state.json are fetched only when the JSON view is open
  $effect(() => {
    const before = a
    const after = b
    diff = null
    states = null
    flagsShown = FLAGS_PAGE
    if (!before || !after || before === after) return
    loading = true
    call(api.GET('/api/campaigns/{campaign}/diff', { params: { path: { campaign: cid() }, query: { before, after } } }))
      .then((d) => {
        if (a === before && b === after) diff = d as unknown as Diff
      })
      .catch(report)
      .finally(() => (loading = false))
  })

  $effect(() => {
    const key = `${a}..${b}`
    if (!jsonOpen || !a || !b || states?.key === key) return
    const get = (id: string) => call(api.GET('/api/campaigns/{campaign}/snapshots/{snapshot_id}/files', { params: { path: { campaign: cid(), snapshot_id: id } } }))
    Promise.all([get(a), get(b)])
      .then(async ([fa, fb]) => {
        states = { key, a: fa.state, b: fb.state }
        if (scrollPending) {
          scrollPending = false
          await tick()
          jsonSection?.scrollIntoView({ block: 'start' })
        }
      })
      .catch(report)
  })

  async function showJson(path: string, depth = 2): Promise<void> {
    pointer = truncate(path, depth)
    jsonOpen = true
    scrollPending = !states
    await tick()
    jsonSection?.scrollIntoView({ block: 'start' })
  }

  const topKeys = $derived.by(() => {
    if (!states) return []
    const keys = new Set([...Object.keys((states.a as object) ?? {}), ...Object.keys((states.b as object) ?? {})])
    return [...keys].filter((k) => k !== 'schema_version').map((k) => `/${k}`)
  })

  // filtered sections
  const q = $derived(query)
  const quests = $derived.by(() => {
    const d = diff?.quests
    if (!d) return null
    const keep = (e: { id: string; title: string | null }) => matches(q, e.title, e.id)
    return { completed: d.completed.filter(keep), new: d.new.filter(keep), updated: d.updated.filter(keep) }
  })
  const party = $derived.by(() => {
    const d = diff?.party
    if (!d) return null
    const keep = (e: { name: string | null }) => matches(q, e.name)
    return { changed: d.changed.filter(keep), joined: d.joined.filter(keep), left: d.left.filter(keep) }
  })
  const approval = $derived((diff?.approval ?? []).filter((e) => matches(q, e.companion, e.towards)))
  const inventory = $derived.by(() => {
    const d = diff?.inventory
    if (!d) return null
    const keep = (e: { owner: string; item: string; name: string | null }) => matches(q, e.name, e.item, e.owner)
    return { added: d.added.filter(keep), removed: d.removed.filter(keep) }
  })
  const dialogs = $derived(
    (diff?.dialogs ?? []).filter((d) => matches(q, d.speaker, d.place, d.file, ...d.rolls.map((r) => r.who))),
  )
  const deaths = $derived((diff?.deaths ?? []).filter((d) => matches(q, d.name, d.internal)))
  const waypoints = $derived((diff?.waypoints.new ?? []).filter((w) => matches(q, w.id)))
  const flags = $derived.by(() => {
    const d = diff?.flags
    if (!d) return null
    const keep = (e: { flag: string }) => matches(q, e.flag)
    return { added: d.added.filter(keep), removed: d.removed.filter(keep) }
  })

  const tiles = $derived.by(() => {
    const s = diff?.summary
    if (!s) return []
    return [
      { key: 'quests_completed', value: s.quests_completed },
      { key: 'quests_new', value: s.quests_new },
      { key: 'level_ups', value: s.level_ups },
      { key: 'items_added', value: s.items_added },
      { key: 'flags_added', value: s.flags_added },
      { key: 'deaths', value: s.deaths },
      { key: 'rolls', value: s.rolls ? `${s.rolls_passed}/${s.rolls}` : 0 },
      { key: 'days_passed', value: s.days_passed ?? '—' },
    ]
  })

  function change(c: { before: unknown; after: unknown } | undefined): string {
    if (!c) return ''
    const fmt = (v: unknown) => (v == null ? '—' : Array.isArray(v) ? v.join('/') : String(v))
    return `${fmt(c.before)} → ${fmt(c.after)}`
  }

  function delta(c: { before: unknown; after: unknown } | undefined): string {
    return c && typeof c.before === 'number' && typeof c.after === 'number' ? ` (${signed(c.after - c.before)})` : ''
  }

  function classes(v: unknown): string {
    if (!Array.isArray(v)) return '—'
    return v.map((c: { cls?: string; level?: number }) => `${c.cls ?? '?'} ${c.level ?? ''}`.trim()).join(' / ')
  }

  function count(n: number): string {
    return n > 1 ? ` ×${n}` : ''
  }

  loadSnaps()
</script>

<PageHeader eyebrow={t('compare_eyebrow')} title={t('nav_compare')} />

{#if snaps === null}
  <p class="muted">{t('common_loading')}</p>
{:else if snaps.length < 2}
  <section class="card"><p class="muted">{t('compare_need_two')} <a href={href('saves')}>{t('compare_go_saves')}</a></p></section>
{:else}
  <section class="card pick">
    <label class="field">
      <span class="muted">{t('compare_side_a')}</span>
      <select value={a} onchange={(e) => choose(e.currentTarget.value, b)}>
        {#each [...snaps].reverse() as s (s.snapshot_id)}<option value={s.snapshot_id}>{label(s.snapshot_id)}</option>{/each}
      </select>
    </label>
    <button class="swap" title={t('compare_swap')} aria-label={t('compare_swap')} onclick={() => choose(b, a)}>⇄</button>
    <label class="field">
      <span class="muted">{t('compare_side_b')}</span>
      <select value={b} onchange={(e) => choose(a, e.currentTarget.value)}>
        {#each [...snaps].reverse() as s (s.snapshot_id)}<option value={s.snapshot_id}>{label(s.snapshot_id)}</option>{/each}
      </select>
    </label>
    <input class="filter" type="search" bind:value={query} placeholder={t('compare_filter')} aria-label={t('compare_filter')} />
  </section>

  {#if a === b}
    <p class="muted">{t('compare_same')}</p>
  {:else if loading && !diff}
    <p class="muted">{t('common_loading')}</p>
  {:else if diff}
    <div class="tiles">
      {#each tiles as tile (tile.key)}
        <div class="tile card"><span class="value">{tile.value}</span><span class="muted">{t(`compare_tile_${tile.key}`)}</span></div>
      {/each}
    </div>

    {#if quests}
      {@const n = quests.completed.length + quests.new.length + quests.updated.length}
      <details class="card" open={n > 0}>
        <summary><h2>{t('compare_quests')}</h2><span class="pill">{n}</span></summary>
        {#if quests.completed.length}
          <h3>{t('compare_quests_completed')}</h3>
          {#each quests.completed as e (e.path)}
            <div class="row"><span class="pill good">✓</span><span class="grow">{e.title ?? e.id}</span><button class="link" onclick={() => showJson(e.path)}>{t('compare_show_json')}</button></div>
          {/each}
        {/if}
        {#if quests.new.length}
          <h3>{t('compare_quests_new')}</h3>
          {#each quests.new as e (e.path)}
            <div class="row top">
              <span class="grow"><strong>{e.title ?? e.id}</strong>
                {#if e.steps?.length}<ul>{#each e.steps as s (s.id)}<li>{s.text ?? s.id}</li>{/each}</ul>{/if}
              </span>
              <button class="link" onclick={() => showJson(e.path)}>{t('compare_show_json')}</button>
            </div>
          {/each}
        {/if}
        {#if quests.updated.length}
          <h3>{t('compare_quests_updated')}</h3>
          {#each quests.updated as e (e.path)}
            <div class="row top">
              <span class="grow"><strong>{e.title ?? e.id}</strong>
                <ul>{#each e.steps_new ?? [] as s (s.id)}<li>{s.text ?? s.id}</li>{/each}</ul>
              </span>
              <button class="link" onclick={() => showJson(e.path)}>{t('compare_show_json')}</button>
            </div>
          {/each}
        {/if}
        {#if !n}<p class="muted">{t('compare_nothing')}</p>{/if}
      </details>
    {/if}

    {#if party}
      {@const n = party.changed.length + party.joined.length + party.left.length}
      <details class="card" open={n > 0}>
        <summary><h2>{t('compare_party')}</h2><span class="pill">{n}</span></summary>
        {#each party.changed as m (m.path)}
          <div class="row top">
            <strong class="name">{m.name ?? '?'}</strong>
            <span class="grow changes">
              {#if m.changes?.level}<span>{t('compare_level')} {change(m.changes.level)}</span>{/if}
              {#if m.changes?.xp}<span>{t('compare_xp')} {change(m.changes.xp)}{delta(m.changes.xp)}</span>{/if}
              {#if m.changes?.hp}<span>{t('compare_hp')} {change(m.changes.hp)}</span>{/if}
              {#if m.changes?.classes}<span>{classes(m.changes.classes.before)} → {classes(m.changes.classes.after)}</span>{/if}
            </span>
            <button class="link" onclick={() => showJson(m.path, 3)}>{t('compare_show_json')}</button>
          </div>
        {/each}
        {#each party.joined as m (m.path)}<div class="row"><span class="pill good">{t('compare_joined')}</span><span class="grow">{m.name ?? '?'}</span></div>{/each}
        {#each party.left as m (m.path)}<div class="row"><span class="pill bad">{t('compare_left')}</span><span class="grow">{m.name ?? '?'}</span></div>{/each}
        {#if !n}<p class="muted">{t('compare_nothing')}</p>{/if}
      </details>
    {/if}

    <details class="card" open={approval.length > 0}>
      <summary><h2>{t('compare_approval')}</h2><span class="pill">{approval.length}</span></summary>
      {#if approval.length}<ApprovalChart entries={approval} />{:else}<p class="muted">{t('compare_nothing')}</p>{/if}
    </details>

    {#if inventory}
      {@const n = inventory.added.length + inventory.removed.length}
      <details class="card" open={n > 0}>
        <summary><h2>{t('compare_inventory')}</h2><span class="pill">{n}</span></summary>
        <div class="two">
          <div>
            <h3>{t('compare_items_added')}</h3>
            {#each inventory.added as e (e.path)}<div class="row"><span class="grow">{e.name ?? e.item}{count(e.count)}</span><span class="muted">{e.owner}</span></div>{/each}
            {#if !inventory.added.length}<p class="muted">{t('compare_nothing')}</p>{/if}
          </div>
          <div>
            <h3>{t('compare_items_removed')}</h3>
            {#each inventory.removed as e (e.path)}<div class="row"><span class="grow">{e.name ?? e.item}{count(e.count)}</span><span class="muted">{e.owner}</span></div>{/each}
            {#if !inventory.removed.length}<p class="muted">{t('compare_nothing')}</p>{/if}
          </div>
        </div>
      </details>
    {/if}

    <details class="card" open={dialogs.length > 0}>
      <summary><h2>{t('compare_dialogs')}</h2><span class="pill">{dialogs.length}</span></summary>
      {#each dialogs as d (d.path)}
        <div class="row top">
          <span class="day muted">{d.day != null ? t('compare_day', { day: d.day }) : ''}</span>
          <span class="grow"><strong>{d.speaker || d.file}</strong>{#if d.place}<span class="muted">{` · ${d.place}`}</span>{/if}
            {#if d.rolls.length}<span class="rolls">{#each d.rolls as r, i (i)}<span class="pill" class:good={r.success === true} class:bad={r.success === false}>{rollText(r)}</span>{/each}</span>{/if}
          </span>
        </div>
      {/each}
      {#if !dialogs.length}<p class="muted">{t('compare_nothing')}</p>{/if}
    </details>

    <details class="card">
      <summary><h2>{t('compare_world')}</h2></summary>
      <div class="row"><span class="grow">{t('compare_days_passed')}</span><span>{change(diff.calendar.days_passed)}{delta(diff.calendar.days_passed)}</span></div>
      <div class="row"><span class="grow">{t('compare_game_day')}</span><span>{change(diff.calendar.game_day)}</span></div>
      <div class="row"><span class="grow">{t('compare_camp_supplies')}</span><span>{change(diff.camp_supplies)}{delta(diff.camp_supplies)}</span></div>
      <h3>{t('compare_deaths')}</h3>
      {#each deaths as d (d.path)}<div class="row"><span class="grow">{d.name ?? d.internal ?? '?'}</span><span class="muted">{d.internal ?? ''}</span></div>{/each}
      {#if !deaths.length}<p class="muted">{t('compare_nothing')}</p>{/if}
      <h3>{t('compare_waypoints')}</h3>
      {#each waypoints as w (w.path)}<div class="row"><span class="grow">{w.id}</span></div>{/each}
      {#if !waypoints.length}<p class="muted">{t('compare_nothing')}</p>{/if}
    </details>

    {#if flags}
      <details class="card">
        <summary><h2>{t('compare_flags')}</h2><span class="pill">+{flags.added.length} −{flags.removed.length}</span></summary>
        <div class="two">
          {#each [['added', flags.added], ['removed', flags.removed]] as const as [kind, list] (kind)}
            <div>
              <h3>{t(`compare_flags_${kind}`)}</h3>
              {#each list.slice(0, flagsShown) as f (f.path)}<div class="row mono" class:muted={!f.resolved}>{f.flag}</div>{/each}
              {#if !list.length}<p class="muted">{t('compare_nothing')}</p>{/if}
            </div>
          {/each}
        </div>
        {#if Math.max(flags.added.length, flags.removed.length) > flagsShown}
          <button onclick={() => (flagsShown += FLAGS_PAGE)}>{t('json_more', { count: Math.max(flags.added.length, flags.removed.length) - flagsShown })}</button>
        {/if}
      </details>
    {/if}

    <details class="card" bind:open={jsonOpen} bind:this={jsonSection}>
      <summary><h2>{t('compare_json')}</h2></summary>
      {#if states}
        <label class="field inline">
          <span class="muted">{t('compare_json_at')}</span>
          <select bind:value={pointer}>
            {#if !topKeys.includes(pointer)}<option value={pointer}>{pointer}</option>{/if}
            {#each topKeys as k (k)}<option value={k}>{k}</option>{/each}
          </select>
        </label>
        <JsonDiff before={states.a} after={states.b} {pointer} />
      {:else}
        <p class="muted">{t('common_loading')}</p>
      {/if}
    </details>
  {/if}
{/if}

<style>
  .pick {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-end;
    gap: 12px;
  }
  .field {
    display: flex;
    flex-direction: column;
    gap: 6px;
    font-size: 12px;
  }
  .field select {
    min-width: 260px;
  }
  .field.inline {
    flex-direction: row;
    align-items: center;
    margin-bottom: 8px;
  }
  .swap {
    padding: 0 14px;
  }
  .filter {
    flex: 1;
    min-width: 200px;
  }
  .tiles {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(140px, 1fr));
    gap: 12px;
  }
  .tile {
    display: flex;
    flex-direction: column;
    gap: 2px;
    padding: 14px 16px;
  }
  .value {
    font-family: var(--font-title);
    font-size: 26px;
    color: var(--gold-strong);
    font-variant-numeric: tabular-nums;
  }
  .tile .muted {
    font-size: 12px;
  }
  summary {
    display: flex;
    align-items: center;
    gap: 10px;
    cursor: pointer;
    list-style: none;
  }
  summary::before {
    content: '▸';
    color: var(--gold);
  }
  details[open] > summary::before {
    content: '▾';
  }
  summary h2 {
    font-size: 16px;
  }
  details[open] > summary {
    margin-bottom: 8px;
  }
  h3 {
    font-size: 13px;
    margin: 14px 0 4px;
    color: var(--muted);
    font-family: var(--font-body);
    letter-spacing: 0.06em;
    text-transform: uppercase;
  }
  .row.top {
    align-items: flex-start;
  }
  .grow {
    flex: 1;
    min-width: 0;
  }
  .grow ul {
    margin: 4px 0 0;
    padding-left: 18px;
    color: var(--muted);
  }
  .name {
    width: 140px;
  }
  .changes {
    display: flex;
    flex-wrap: wrap;
    gap: 4px 16px;
  }
  .day {
    width: 72px;
    font-size: 12px;
  }
  .rolls {
    display: flex;
    flex-wrap: wrap;
    gap: 4px;
    margin-top: 4px;
  }
  .rolls .pill {
    text-transform: none;
    letter-spacing: 0;
  }
  .two {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 24px;
  }
  .mono {
    font-family: ui-monospace, 'Cascadia Mono', Consolas, monospace;
    font-size: 12px;
    overflow-wrap: anywhere;
    padding: 4px 0;
  }
  .link {
    min-height: 0;
    padding: 2px 8px;
    font-size: 11px;
    color: var(--gold);
  }
</style>
