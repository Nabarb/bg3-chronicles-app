<script lang="ts">
  // A campaign of the library (M3-05): cover, name, what it holds and the actions on it.
  import type { Schemas } from '../api/client'
  import { authImage } from '../auth-image.svelte'
  import { i18n, t } from '../i18n.svelte'

  type Entry = Schemas['LibraryEntry']
  let {
    entry,
    current = false,
    busy = false,
    onopen,
    onarchive,
    onrestore,
    onremove,
    oncapture,
  }: {
    entry: Entry
    current?: boolean
    busy?: boolean
    onopen: () => void
    onarchive?: () => void
    onrestore?: () => void
    onremove: () => void
    oncapture?: (on: boolean) => void
  } = $props()

  const cover = authImage(() => (entry.has_cover ? `/api/library/${encodeURIComponent(entry.id)}/cover` : null))
  const when = (iso: string): string => new Date(iso).toLocaleString(i18n.locale, { dateStyle: 'medium', timeStyle: 'short' })
</script>

<article class="card campaign" class:current aria-current={current ? 'true' : undefined}>
  <div class="cover">
    {#if cover.url}
      <img src={cover.url} alt={t('library_cover_alt', { name: entry.name })} />
    {:else}
      <span class="initial" aria-hidden="true">{entry.name.slice(0, 1).toUpperCase()}</span>
    {/if}
    {#if current}<span class="pill good badge">{t('library_open_now')}</span>{/if}
    {#if entry.missing}<span class="pill bad badge">{t('library_missing')}</span>{/if}
  </div>
  <div class="body">
    <h3>{entry.name}</h3>
    {#if entry.missing}
      <p class="muted">{t('library_missing_hint')}</p>
    {:else}
      <p class="muted">
        {t('library_snapshots', { count: entry.snapshots ?? 0 })}{#if entry.last_save}{' · '}{t('library_last_save', { when: when(entry.last_save) })}{/if}
      </p>
    {/if}
    <p class="muted small">{entry.last_opened ? t('library_last_opened', { when: when(entry.last_opened) }) : t('library_never_opened')}</p>
    <p class="muted small path" title={entry.path}>{entry.path}</p>
    {#if oncapture}
      <label class="capture small" title={t('library_capture_hint')}>
        <input type="checkbox" checked={entry.capture} disabled={busy} onchange={(e) => oncapture(e.currentTarget.checked)} />
        {t('library_capture')}
      </label>
    {/if}
  </div>
  <div class="actions">
    {#if !current}
      <button class="primary" onclick={onopen} disabled={busy || entry.missing}>{t('library_open')}</button>
    {/if}
    {#if onrestore}<button onclick={onrestore} disabled={busy}>{t('library_restore')}</button>{/if}
    {#if onarchive}<button onclick={onarchive} disabled={busy}>{t('library_archive')}</button>{/if}
    <button class="danger" onclick={onremove} disabled={busy}>{t('library_remove')}</button>
  </div>
</article>

<style>
  .capture {
    display: flex;
    align-items: center;
    gap: 6px;
    margin-top: 4px;
    cursor: pointer;
  }
  .campaign {
    display: flex;
    flex-direction: column;
    gap: 12px;
    padding: 0 0 16px;
    overflow: hidden;
  }
  .campaign.current {
    border-color: var(--gold);
  }
  .cover {
    position: relative;
    aspect-ratio: 16 / 9;
    background: var(--hover);
    display: flex;
    align-items: center;
    justify-content: center;
  }
  .cover img {
    width: 100%;
    height: 100%;
    object-fit: cover;
  }
  .initial {
    font-family: var(--font-title);
    font-size: 56px;
    color: var(--gold);
  }
  .badge {
    position: absolute;
    top: 10px;
    left: 10px;
  }
  .badge.bad {
    left: auto;
    right: 10px;
  }
  .body,
  .actions {
    padding: 0 16px;
  }
  h3 {
    margin: 0 0 4px;
  }
  p {
    margin: 2px 0;
  }
  .small {
    font-size: 12px;
  }
  .path {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .actions {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    margin-top: auto;
  }
</style>
