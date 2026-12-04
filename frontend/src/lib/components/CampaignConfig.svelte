<script lang="ts">
  // campaign.toml of the open campaign (M1-15): name, players, characters proposed from the
  // latest snapshot, Obsidian export folder with a preview of the files an export writes.
  import { api, call, type Schemas } from '../api/client'
  import { report } from '../errors.svelte'
  import { i18n, t } from '../i18n.svelte'
  import { native, pickFolder } from '../native.svelte'
  import { isGuid } from '../snapshot'

  type Candidate = Schemas['CampaignCandidate']
  type Kind = Schemas['CampaignCharacter']['kind']
  type Player = { nickname: string; discord: string }
  type Row = Candidate & { kind: Kind }

  const kinds: Kind[] = ['player', 'companion', 'hireling']

  let view = $state<Schemas['CampaignConfigView'] | null>(null)
  let name = $state('')
  let exportDir = $state('')
  let players = $state<Player[]>([])
  let rows = $state<Row[]>([])
  let saved = $state('')
  let busy = $state(false)
  let justSaved = $state(false)

  function settings(): Schemas['CampaignSettings'] {
    return {
      name: name.trim(),
      export_dir: exportDir.trim() || null,
      players: players.map((p) => ({ nickname: p.nickname.trim(), discord: p.discord.trim() })),
      characters: rows.map((r) => ({ template: r.template, name: r.name.trim(), kind: r.kind, player: r.player || null })),
    }
  }

  const dirty = $derived(view !== null && (!view.exists || JSON.stringify(settings()) !== saved))

  function fill(v: Schemas['CampaignConfigView']): void {
    view = v
    name = v.settings.name ?? ''
    exportDir = v.settings.export_dir ?? ''
    players = (v.settings.players ?? []).map((p) => ({ nickname: p.nickname, discord: p.discord ?? '' }))
    rows = v.candidates.map((c) => ({ ...c, kind: c.kind ?? 'player', player: c.player ?? null }))
    saved = JSON.stringify(settings())
  }

  async function load(): Promise<void> {
    try {
      fill(await call(api.GET('/api/campaign/config', { params: { query: { lang: i18n.locale } } })))
    } catch (err) {
      report(err)
    }
  }

  // the export preview follows the interface language without touching the form
  let shownLocale = i18n.locale
  $effect(() => {
    const locale = i18n.locale
    if (locale === shownLocale || !view) return
    shownLocale = locale
    call(api.GET('/api/campaign/config', { params: { query: { lang: locale } } }))
      .then((v) => {
        if (view) view.export_preview = v.export_preview
      })
      .catch(report)
  })

  async function save(ev: SubmitEvent): Promise<void> {
    ev.preventDefault()
    busy = true
    try {
      fill(await call(api.PUT('/api/campaign/config', { body: settings(), params: { query: { lang: i18n.locale } } })))
      justSaved = true
      setTimeout(() => (justSaved = false), 2500)
    } catch (err) {
      report(err)
    } finally {
      busy = false
    }
  }

  function renamePlayer(i: number, value: string): void {
    const old = players[i].nickname
    players[i].nickname = value
    for (const r of rows) if (r.player && r.player === old) r.player = value
  }

  function removePlayer(i: number): void {
    const [gone] = players.splice(i, 1)
    for (const r of rows) if (r.player === gone.nickname) r.player = null
  }

  async function browse(): Promise<void> {
    const chosen = await pickFolder(exportDir.trim() || null)
    if (chosen) exportDir = chosen
  }

  function classes(c: Candidate): string {
    const parts = (c.classes ?? []).filter((x) => x.cls && !isGuid(x.cls)).map((x) => `${x.cls} ${x.level ?? ''}`.trim())
    return parts.join(' / ')
  }

  function details(c: Candidate): string {
    const level = c.level != null ? t('campaign_character_level', { level: c.level }) : ''
    return [level, classes(c)].filter(Boolean).join(' · ')
  }

  /** The preview paths as an indented tree: one line per folder or file. */
  const tree = $derived.by(() => {
    const lines: { depth: number; name: string; folder: boolean }[] = []
    const seen = new Set<string>()
    for (const path of view?.export_preview ?? []) {
      const parts = path.split('/')
      parts.forEach((part, depth) => {
        const key = parts.slice(0, depth + 1).join('/')
        if (seen.has(key)) return
        seen.add(key)
        lines.push({ depth: depth + 1, name: part, folder: depth < parts.length - 1 })
      })
    }
    return lines
  })

  load()
</script>

{#if view}
  <form class="config" onsubmit={save}>
    <section class="card">
      <h2>{t('campaign_config_title')}</h2>
      {#if !view.exists}<p class="muted">{t('campaign_not_saved_yet')}</p>{/if}
      <label class="field">
        <span class="muted">{t('campaign_name')}</span>
        <input bind:value={name} />
      </label>
    </section>

    <section class="card">
      <h2>{t('campaign_players')}</h2>
      <p class="muted">{t('campaign_players_intro')}</p>
      {#each players as p, i (i)}
        <div class="row">
          <input aria-label={t('campaign_player_nickname')} placeholder={t('campaign_player_nickname')} value={p.nickname} oninput={(e) => renamePlayer(i, e.currentTarget.value)} required />
          <input aria-label={t('campaign_player_discord')} placeholder={t('campaign_player_discord')} bind:value={p.discord} />
          <button type="button" class="icon" aria-label={t('campaign_player_remove', { name: p.nickname })} title={t('campaign_player_remove', { name: p.nickname })} onclick={() => removePlayer(i)}>✕</button>
        </div>
      {/each}
      <button type="button" class="add" onclick={() => players.push({ nickname: '', discord: '' })}>{t('campaign_player_add')}</button>
    </section>

    <section class="card">
      <h2>{t('campaign_characters')}</h2>
      {#if rows.length}
        <p class="muted">{view.snapshot_id ? t('campaign_characters_intro', { snapshot: view.snapshot_id }) : t('campaign_characters_intro_none')}</p>
        <div class="table" role="table" aria-label={t('campaign_characters')}>
          <div class="thead" role="row">
            <span role="columnheader">{t('campaign_character_name')}</span>
            <span role="columnheader">{t('campaign_character_kind')}</span>
            <span role="columnheader">{t('campaign_character_player')}</span>
            <span role="columnheader"></span>
          </div>
          {#each rows as r, i (r.template)}
            <div class="tr" role="row">
              <span role="cell" class="who">
                <input aria-label={t('campaign_character_name')} bind:value={r.name} required />
                <small class="muted">
                  {details(r)}
                  {#if !r.configured}<span class="pill good">{t('campaign_character_new')}</span>{/if}
                  {#if !r.in_snapshot}<span class="pill">{t('campaign_character_missing')}</span>{/if}
                </small>
              </span>
              <span role="cell">
                <select aria-label={t('campaign_character_kind')} bind:value={r.kind}>
                  {#each kinds as k (k)}<option value={k}>{t(`campaign_kind_${k}`)}</option>{/each}
                </select>
              </span>
              <span role="cell">
                <select aria-label={t('campaign_character_player')} bind:value={r.player}>
                  <option value={null}>{t('campaign_unassigned')}</option>
                  {#each players.filter((p) => p.nickname.trim()) as p (p.nickname)}<option value={p.nickname}>{p.nickname}</option>{/each}
                </select>
              </span>
              <span role="cell">
                <button type="button" class="icon" aria-label={t('campaign_character_remove', { name: r.name })} title={t('campaign_character_remove', { name: r.name })} onclick={() => rows.splice(i, 1)}>✕</button>
              </span>
            </div>
          {/each}
        </div>
      {:else}
        <p class="muted">{t('campaign_characters_none')}</p>
      {/if}
    </section>

    <section class="card">
      <h2>{t('campaign_export')}</h2>
      <label class="field" for="export-dir"><span class="muted">{t('campaign_export_dir')}</span></label>
      <div class="inline">
        <input id="export-dir" bind:value={exportDir} placeholder={t('campaign_export_placeholder')} spellcheck="false" />
        {#if native.available}<button type="button" onclick={browse}>{t('common_browse')}</button>{/if}
      </div>
      <p class="muted">{t('campaign_export_preview')}</p>
      <ul class="tree">
        <li class="folder">{exportDir.trim() || t('campaign_export_root')}</li>
        {#each tree as line (line.depth + line.name)}
          <li class:folder={line.folder} style:padding-left="{line.depth * 18}px">{line.folder ? `${line.name}/` : line.name}</li>
        {/each}
      </ul>
    </section>

    <div class="actions">
      {#if justSaved}<span class="pill good">{t('campaign_saved')}</span>{:else if dirty}<span class="muted">{t('campaign_unsaved')}</span>{/if}
      <button class="primary" disabled={busy || !dirty}>{t('campaign_save')}</button>
    </div>
  </form>
{/if}

<style>
  .config {
    display: flex;
    flex-direction: column;
    gap: 16px;
    margin-top: 16px;
  }
  h2 {
    font-size: 16px;
    margin-bottom: 8px;
  }
  .field {
    display: flex;
    flex-direction: column;
    gap: 6px;
    font-size: 12px;
  }
  .row input {
    flex: 1;
  }
  .inline {
    display: flex;
    gap: 8px;
  }
  .inline input {
    flex: 1;
  }
  .icon {
    padding: 0 12px;
  }
  .add {
    margin-top: 8px;
  }
  .table {
    display: grid;
    grid-template-columns: minmax(220px, 2fr) minmax(150px, 1fr) minmax(150px, 1fr) auto;
  }
  .thead,
  .tr {
    display: contents;
  }
  .thead span {
    font-size: 12px;
    color: var(--muted);
    padding: 6px 8px 6px 0;
  }
  .tr span {
    padding: 8px 8px 8px 0;
    border-top: 1px solid var(--line-soft);
  }
  .tr select {
    width: 100%;
  }
  .who {
    display: flex;
    flex-direction: column;
    gap: 4px;
  }
  .who small {
    display: flex;
    gap: 6px;
    align-items: center;
    flex-wrap: wrap;
  }
  .tree {
    list-style: none;
    margin: 0;
    padding: 10px 12px;
    border: 1px solid var(--line-soft);
    border-radius: 4px;
    font-family: ui-monospace, 'Cascadia Mono', Consolas, monospace;
    font-size: 12.5px;
    overflow-wrap: anywhere;
  }
  .tree .folder {
    color: var(--gold-strong);
  }
  .actions {
    display: flex;
    justify-content: flex-end;
    align-items: center;
    gap: 12px;
    position: sticky;
    bottom: 0;
    padding: 12px 0;
    background: linear-gradient(transparent, var(--bg) 40%);
  }
</style>
