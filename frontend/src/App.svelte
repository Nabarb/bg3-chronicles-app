<script lang="ts">
  import ErrorBanner from './lib/components/ErrorBanner.svelte'
  import { i18n, t, type Locale } from './lib/i18n.svelte'
  import { href, router, type Route } from './lib/router.svelte'
  import Campaign from './routes/Campaign.svelte'
  import Compare from './routes/Compare.svelte'
  import Saves from './routes/Saves.svelte'
  import Settings from './routes/Settings.svelte'
  import Snapshots from './routes/Snapshots.svelte'

  const main: Route[] = ['campaign', 'saves', 'snapshots', 'compare']
  const views = { campaign: Campaign, saves: Saves, snapshots: Snapshots, compare: Compare, settings: Settings }
  const View = $derived(views[router.route])
  const locales: Locale[] = ['it', 'en']
</script>

<div class="shell">
  <nav aria-label={t('nav.label')}>
    <div class="brand">
      <svg width="34" height="34" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.4" aria-hidden="true">
        <path d="M12 2l9 5v10l-9 5-9-5V7z" /><path d="M12 2l4.5 13h-9z" /><path d="M3 7l4.5 8M21 7l-4.5 8M7.5 15L12 22l4.5-7" />
      </svg>
      <div>
        <div class="name">{t('app.name')}</div>
        <div class="tag">{t('app.tagline')}</div>
      </div>
    </div>
    {#each main as route (route)}
      <a class="nav" href={href(route)} aria-current={router.route === route ? 'page' : undefined}>{t(`nav.${route}`)}</a>
    {/each}
    <div class="spacer"></div>
    <a class="nav" href={href('settings')} aria-current={router.route === 'settings' ? 'page' : undefined}>{t('nav.settings')}</a>
    <div class="langs" role="group" aria-label={t('settings.language')}>
      {#each locales as loc (loc)}
        <button aria-pressed={i18n.locale === loc} onclick={() => (i18n.locale = loc)}>{t(`language.${loc}`)}</button>
      {/each}
    </div>
  </nav>

  <main>
    <ErrorBanner />
    <View />
  </main>
</div>

<style>
  .shell {
    min-height: 100vh;
    display: flex;
  }
  nav {
    flex: 0 0 240px;
    padding: 28px 16px;
    display: flex;
    flex-direction: column;
    gap: 4px;
    border-right: 1px solid var(--line);
    background: var(--sidebar);
  }
  .brand {
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 0 10px 24px;
    color: var(--gold);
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
  .langs {
    display: flex;
    margin: 12px 10px 0;
    border: 1px solid var(--line);
    border-radius: 4px;
    overflow: hidden;
  }
  .langs button {
    flex: 1;
    border: 0;
    border-radius: 0;
    padding: 0;
  }
  .langs button[aria-pressed='true'] {
    background: var(--gold);
    color: var(--on-gold);
    font-weight: 600;
  }
  main {
    flex: 1;
    min-width: 0;
    padding: 32px 40px 48px;
    display: flex;
    flex-direction: column;
    gap: 24px;
  }
</style>
