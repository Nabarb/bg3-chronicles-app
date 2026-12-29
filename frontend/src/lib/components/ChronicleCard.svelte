<script lang="ts">
  // The Chronicle logs of a session (M3-08): the sittings imported from the game's folder (only
  // read there), the ones of this evening still to import, the others, and the log in numbers.
  // Importing or removing one moves the session's interval, so the page reloads the session.
  import { api, call, type Schemas } from '../api/client'
  import { cid } from '../campaign.svelte'
  import { report } from '../errors.svelte'
  import { i18n, t } from '../i18n.svelte'
  import { href } from '../router.svelte'

  type Chronicle = Schemas['SessionChronicle']
  type Log = Schemas['ChronicleLog']

  let { session, onchange }: { session: Schemas['Session']; onchange: () => void } = $props()

  let data = $state<Chronicle | null>(null)
  let busy = $state(false)

  async function load(id: string): Promise<void> {
    try {
      data = await call(api.GET('/api/campaigns/{campaign}/sessions/{session_id}/chronicle', { params: { path: { campaign: cid(), session_id: id } } }))
    } catch (err) {
      report(err)
    }
  }

  $effect(() => {
    void load(session.session_id)
  })

  const mine = $derived(new Set(data?.logs.map((l) => l.log) ?? []))
  const proposed = $derived(data?.available.filter((a) => !a.session && a.proposed === session.session_id) ?? [])
  const others = $derived(data?.available.filter((a) => !mine.has(a.log) && !proposed.includes(a)) ?? [])

  function time(iso: string | null): string {
    return iso ? new Date(iso).toLocaleString(i18n.locale, { dateStyle: 'short', timeStyle: 'short' }) : '—'
  }

  function line(l: Log): string {
    const text = t('chronicle_log_line', { from: time(l.first), to: time(l.last), lines: l.lines, version: l.version ?? '?' })
    return l.game ? `${text} · ${t('chronicle_log_game', { version: l.game })}` : text
  }

  function total(counts: Record<string, number>): number {
    return Object.values(counts).reduce((a, b) => a + b, 0)
  }

  function list(counts: Record<string, number>): string {
    return Object.entries(counts)
      .map(([who, n]) => `${who} ${n}`)
      .join(', ')
  }

  async function run(action: () => Promise<Chronicle>): Promise<void> {
    busy = true
    try {
      data = await action()
      onchange()
    } catch (err) {
      report(err)
    } finally {
      busy = false
    }
  }

  const path = $derived({ path: { campaign: cid(), session_id: session.session_id } })

  function importLogs(logs: string[] | null): Promise<void> {
    return run(() => call(api.POST('/api/campaigns/{campaign}/sessions/{session_id}/chronicle', { params: path, body: { logs } })))
  }

  function remove(log: string): Promise<void> {
    return run(() =>
      call(api.DELETE('/api/campaigns/{campaign}/sessions/{session_id}/chronicle/{log}', { params: { path: { campaign: cid(), session_id: session.session_id, log } } })),
    )
  }
</script>

{#snippet versionNote(l: Log)}
  {#if l.version_status === 'newer'}
    <span class="warn small" data-testid="chronicle-version">{t('chronicle_version_newer')}</span>
  {:else if l.version_status === 'unknown'}
    <span class="warn small" data-testid="chronicle-version">{t('chronicle_version_unknown')}</span>
  {/if}
{/snippet}

{#if data}
  <section class="card">
    <h2>{t('chronicle_title')}</h2>
    <p class="muted">{t('chronicle_intro')}</p>

    {#if data.logs.length}
      <ul class="logs">
        {#each data.logs as l (l.log)}
          <li>
            <span class="num">{line(l)}</span>
            {@render versionNote(l)}
            <button class="link" disabled={busy} onclick={() => remove(l.log)}>{t('chronicle_remove')}</button>
          </li>
        {/each}
      </ul>
      {@const s = data.summary}
      <p data-testid="chronicle-summary">
        {t('chronicle_summary', { combats: s.combats.length, kills: total(s.kills), downed: total(s.downed), died: total(s.died) })}
      </p>
      {#if total(s.kills)}<p class="muted small">{t('chronicle_kills_by', { list: list(s.kills) })}</p>{/if}
      {#if s.levels.length}<p class="muted small">{t('chronicle_levels', { list: s.levels.map((l) => l.who).join(', ') })}</p>{/if}
    {:else}
      <p>{t('chronicle_none')}</p>
    {/if}

    {#if proposed.length}
      <p><button class="primary" disabled={busy} onclick={() => importLogs(null)}>{t('chronicle_import_proposed', { count: proposed.length })}</button></p>
    {/if}

    {#if others.length}
      <details>
        <summary>{t('chronicle_available')}</summary>
        <ul class="logs">
          {#each others as a (a.log)}
            <li>
              <span class="num">{line(a)}</span>
              {@render versionNote(a)}
              {#if a.session}
                <span class="muted">{t('chronicle_elsewhere', { session: a.session })}</span>
              {:else}
                <button class="link" disabled={busy} onclick={() => importLogs([a.log])}>{t('chronicle_import')}</button>
              {/if}
            </li>
          {/each}
        </ul>
      </details>
    {/if}

    <p class="muted small">{data.folder ? t('chronicle_folder', { folder: data.folder }) : t('chronicle_no_folder')} <a href={href('logger')}>{t('chronicle_setup')}</a></p>
  </section>
{/if}

<style>
  .logs {
    list-style: none;
    margin: 8px 0;
    padding: 0;
  }
  .logs li {
    display: flex;
    gap: 12px;
    align-items: center;
    padding: 4px 0;
    border-bottom: 1px solid var(--line);
  }
  .num {
    font-variant-numeric: tabular-nums;
  }
  .link {
    background: none;
    border: none;
    color: var(--accent);
    text-decoration: underline;
    cursor: pointer;
    min-height: 0;
    padding: 0;
  }
  .small {
    font-size: 12px;
  }
  .warn {
    color: var(--warn, var(--bad));
  }
</style>
