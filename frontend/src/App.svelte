<script lang="ts">
  import logoDark from './assets/logo-dark.svg'
  import logoLight from './assets/logo-light.svg'
  import ErrorBanner from './lib/components/ErrorBanner.svelte'
  import JobsPanel from './lib/components/JobsPanel.svelte'
  import LoggerNotice from './lib/components/LoggerNotice.svelte'
  import { cid, loadCampaign, openCampaign } from './lib/campaign.svelte'
  import { loadStatus } from './lib/config.svelte'
  import { report } from './lib/errors.svelte'
  import { t } from './lib/i18n.svelte'
  import { importZip, zipsIn } from './lib/imports.svelte'
  import { api, ApiError, call } from './lib/api/client'
  import { dropped, isCraigZip } from './lib/recording.svelte'
  import { go, href, router, type Route } from './lib/router.svelte'
  import Campaign from './routes/Campaign.svelte'
  import Compare from './routes/Compare.svelte'
  import Library from './routes/Library.svelte'
  import Saves from './routes/Saves.svelte'
  import Session from './routes/Session.svelte'
  import Sessions from './routes/Sessions.svelte'
  import Settings from './routes/Settings.svelte'
  import Setup from './routes/Setup.svelte'
  import Logger from './routes/Logger.svelte'
  import Snapshot from './routes/Snapshot.svelte'
  import Snapshots from './routes/Snapshots.svelte'
  import Review from './routes/Review.svelte'
  import SessionExport from './routes/SessionExport.svelte'
  import Transcript from './routes/Transcript.svelte'

  const main: Route[] = ['campaign', 'saves', 'snapshots', 'sessions', 'compare']
  const views = { library: Library, campaign: Campaign, saves: Saves, snapshots: Snapshots, sessions: Sessions, compare: Compare, settings: Settings, logger: Logger, setup: Setup }
  const View = $derived(
    router.param && router.route === 'snapshots'
      ? Snapshot
      : router.param && router.route === 'sessions'
        ? router.sub === 'transcript'
          ? Transcript
          : router.sub === 'journal'
            ? Review
            : router.sub === 'export'
              ? SessionExport
              : Session
        : views[router.route],
  )

  // only the main area scrolls (M1-25): a new page starts at its top
  let scroller = $state<HTMLElement>()
  $effect(() => {
    void router.route
    void router.param
    void router.sub
    scroller?.scrollTo(0, 0)
  })

  // The first start (no configuration yet), or one left halfway, goes to the wizard; with no
  // campaign open (none yet, or its folder is missing) the app starts from the library (M3-05).
  Promise.all([loadStatus(), loadCampaign()]).then(([status, campaign]) => {
    if (status && !status.setup_done) go('setup')
    else if (status && !campaign && router.route === 'campaign') go('library')
  })

  // A zip dropped anywhere is imported into the open campaign (M1-16). Without these handlers
  // the window would navigate to the dropped file.
  let dragDepth = $state(0)
  const hasFiles = (e: DragEvent): boolean => !!e.dataTransfer?.types.includes('Files')

  function onDragEnter(e: DragEvent): void {
    if (!hasFiles(e)) return
    e.preventDefault()
    dragDepth += 1
  }
  function onDragOver(e: DragEvent): void {
    if (!hasFiles(e)) return
    e.preventDefault()
    if (e.dataTransfer) e.dataTransfer.dropEffect = router.route === 'setup' ? 'none' : 'copy'
  }
  function onDragLeave(e: DragEvent): void {
    if (hasFiles(e)) dragDepth = Math.max(0, dragDepth - 1)
  }
  function onDrop(e: DragEvent): void {
    if (!hasFiles(e)) return
    e.preventDefault()
    dragDepth = 0
    if (router.route === 'setup') return
    const zips = zipsIn(e.dataTransfer?.files)
    if (zips.length === 0) {
      report(new ApiError('drop_not_zip'))
      return
    }
    void route(zips)
  }

  // A Craig zip (M2-02) becomes the recording of the session open on screen, else of a new
  // session; any other zip is a save.
  async function route(zips: File[]): Promise<void> {
    const kinds = await Promise.all(zips.map(isCraigZip))
    const saves = zips.filter((_, i) => !kinds[i])
    const craig = zips.find((_, i) => kinds[i])
    if (zips.filter((_, i) => kinds[i]).length > 1) report(new ApiError('drop_many_recordings'))
    if (craig) {
      let session = router.route === 'sessions' ? router.param : null
      const created = !session
      if (!session) {
        try {
          session = (await call(api.POST('/api/campaigns/{campaign}/sessions', { params: { path: { campaign: cid() } }, body: {} }))).session_id
        } catch (err) {
          report(err)
          return
        }
      }
      dropped.set(session, craig, created)
      go('sessions', session)
    } else if (saves.length) {
      go('saves')
    }
    for (const zip of saves) void importZip(zip)
  }
</script>

<svelte:window ondragenter={onDragEnter} ondragover={onDragOver} ondragleave={onDragLeave} ondrop={onDrop} />

{#if dragDepth > 0 && router.route !== 'setup'}
  <div class="drop" aria-hidden="true">
    <div>{t('drop_zip_title')}</div>
    <div class="muted">{t('drop_zip_hint')}</div>
    <div class="muted">{t('drop_zip_craig')}</div>
  </div>
{/if}

{#if router.route === 'setup'}
  <main class="alone">
    <ErrorBanner />
    <View />
  </main>
{:else}
<div class="shell">
  <nav aria-label={t('nav_label')}>
    <div class="brand">
      <!-- the dark variant has the feather's outline in the dark theme's colour, and vice versa -->
      <img class="logo dark" src={logoDark} alt="" width="64" height="64" />
      <img class="logo light" src={logoLight} alt="" width="64" height="64" />
      <div>
        <div class="name">{t('app_name')}</div>
        <div class="tag">{t('app_tagline')}</div>
      </div>
    </div>
    <a class="nav" href={href('library')} aria-current={router.route === 'library' ? 'page' : undefined}>{t('nav_library')}</a>
    {#if openCampaign.info}
      <div class="current" title={openCampaign.info.root}>
        <span class="eyebrow">{t('nav_current_campaign')}</span>
        <span class="current-name">{openCampaign.info.name}</span>
      </div>
    {/if}
    {#each main as route (route)}
      <a class="nav" href={href(route)} aria-current={router.route === route ? 'page' : undefined}>{t(`nav_${route}`)}</a>
    {/each}
    <JobsPanel />
    <div class="spacer"></div>
    <a class="nav" href={href('settings')} aria-current={router.route === 'settings' || router.route === 'logger' ? 'page' : undefined}>{t('nav_settings')}</a>
  </nav>

  <main bind:this={scroller}>
    <ErrorBanner />
    <LoggerNotice />
    <!-- another campaign opened: every view mounts again and reloads its data. A view waits for
         the open campaign: its routes carry the campaign's id (M3-06) -->
    {#key openCampaign.epoch}{#if openCampaign.loaded}<View />{/if}{/key}
  </main>
</div>
{/if}

<style>
  /* M1-25: the window does not scroll; the sidebar stays put and only the main area scrolls */
  .shell {
    height: 100vh;
    display: flex;
    overflow: hidden;
  }
  nav {
    flex: 0 0 240px;
    overflow-y: auto;
    padding: 28px 16px;
    display: flex;
    flex-direction: column;
    gap: 4px;
    border-right: 1px solid var(--line);
    background: var(--sidebar);
  }
  .brand {
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    gap: 8px;
    padding: 0 10px 24px;
    color: var(--gold);
  }
  .logo {
    flex: none;
  }
  :global([data-theme='light']) .logo.dark,
  :global([data-theme='dark']) .logo.light {
    display: none;
  }
  .name {
    font-family: var(--font-title);
    font-size: 17px;
    font-weight: 700;
    color: var(--gold-strong);
  }
  .tag {
    font-size: 11px;
    color: var(--muted);
    letter-spacing: 0.12em;
    text-transform: uppercase;
  }
  .nav {
    display: flex;
    align-items: center;
    min-height: var(--touch);
    padding: 0 14px;
    border-radius: 4px;
    color: var(--muted);
    text-decoration: none;
  }
  .nav:hover {
    background: var(--hover);
    color: var(--text);
  }
  .nav[aria-current='page'] {
    background: var(--selected);
    color: var(--gold-strong);
    box-shadow: inset 2px 0 0 var(--gold);
  }
  .spacer {
    flex: 1;
  }
  .current {
    display: flex;
    flex-direction: column;
    gap: 2px;
    margin: 12px 0 8px;
    padding: 10px 14px;
    border-top: 1px solid var(--line);
  }
  .current .eyebrow {
    font-size: 10px;
  }
  .current-name {
    font-family: var(--font-title);
    color: var(--gold-strong);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  main {
    flex: 1;
    min-width: 0;
    overflow-y: auto;
    padding: 32px 40px 48px;
    display: flex;
    flex-direction: column;
    gap: 24px;
  }
  .drop {
    position: fixed;
    inset: 12px;
    z-index: 10;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 8px;
    border: 2px dashed var(--gold);
    border-radius: var(--radius);
    background: color-mix(in srgb, var(--bg) 88%, transparent);
    font-family: var(--font-title);
    font-size: 24px;
    color: var(--gold-strong);
    pointer-events: none;
  }
  .drop .muted {
    font-family: var(--font-body);
    font-size: 14px;
  }
  main.alone {
    min-height: 100vh;
    padding: 48px 40px;
  }
</style>
