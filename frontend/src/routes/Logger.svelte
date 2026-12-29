<script lang="ts">
  // The logger's install assistant (M4-05): the five steps with what this PC already has. The app
  // writes two files, each on its own click and never while the game runs; Script Extender comes
  // from its official page. Checked again when the window gets the focus back.
  import { api, call, type Schemas } from '../lib/api/client'
  import PageHeader from '../lib/components/PageHeader.svelte'
  import { setup as app, updateConfig } from '../lib/config.svelte'
  import { report } from '../lib/errors.svelte'
  import { t } from '../lib/i18n.svelte'
  import { href } from '../lib/router.svelte'

  type Written = Schemas['LoggerWritten']
  type Step = 'game' | 'extender' | 'script' | 'console'

  let setup = $state<Schemas['LoggerSetup'] | null>(null)
  let busy = $state(false)
  let copied = $state<string | null>(null)
  let written = $state<{ step: Step; done: Written } | null>(null)

  async function load(): Promise<void> {
    try {
      setup = await call(api.GET('/api/logger/setup'))
    } catch (err) {
      report(err)
    }
  }

  async function run(step: Step, request: () => Promise<Written>): Promise<void> {
    busy = true
    written = null
    try {
      const done = await request()
      setup = done.setup
      written = { step, done }
    } catch (err) {
      report(err)
      await load()
    } finally {
      busy = false
    }
  }

  const installScript = (): Promise<void> => run('script', () => call(api.POST('/api/logger/setup/script')))
  const enableConsole = (): Promise<void> => run('console', () => call(api.POST('/api/logger/setup/console')))

  async function copy(text: string): Promise<void> {
    try {
      await navigator.clipboard.writeText(text)
      copied = text
      setTimeout(() => copied === text && (copied = null), 2000)
    } catch (err) {
      report(err)
    }
  }

  const manual = $derived(app.status?.logger_manual ?? false)

  async function choose(byHand: boolean): Promise<void> {
    written = null
    try {
      await updateConfig({ logger_manual: byHand })
    } catch (err) {
      report(err)
    }
  }

  async function open(what: Schemas['LoggerFolder']['what']): Promise<void> {
    try {
      await call(api.POST('/api/logger/setup/open', { body: { what } }))
    } catch (err) {
      report(err)
    }
  }

  // what goes in the settings file: all of it when there is none, else one line
  const setting = $derived(setup?.console === 'missing' ? '{ "CreateConsole": true }' : '"CreateConsole": true')

  const locked = $derived(busy || !setup || setup.game_running)
  // the first step still to do; the console is only recommended, so it never holds the user back
  const next = $derived<Step | 'start' | null>(
    !setup
      ? null
      : !setup.game
        ? 'game'
        : setup.extender !== 'present'
          ? 'extender'
          : setup.script === 'missing' || setup.script === 'outdated'
            ? 'script'
            : setup.console !== 'on'
              ? 'console'
              : 'start',
  )
  const scriptPill = $derived(
    { missing: 'todo', outdated: 'update', different: 'check', newer: 'ok', current: 'ok' }[setup?.script ?? 'missing'],
  )
  const scriptAction = $derived(
    { missing: 'install', outdated: 'update', different: 'replace', newer: 'replace', current: null }[setup?.script ?? 'missing'],
  )

  load()
</script>

<svelte:window onfocus={() => !busy && load()} />

{#snippet pill(kind: string)}
  <span class={['pill', kind === 'ok' && 'good', (kind === 'error' || kind === 'update') && 'bad']}>{t(`logger_setup_pill_${kind}`)}</span>
{/snippet}

{#snippet result(step: Step)}
  {#if written?.step === step && written.done.changed}
    <p class="small" role="status">
      {t('logger_setup_written', { path: written.done.path })}
      {#if written.done.backup}<br />{t('logger_setup_backup', { path: written.done.backup })}{/if}
    </p>
  {/if}
{/snippet}

<PageHeader eyebrow={t('nav_settings')} title={t('logger_setup_title')}>
  <a class="button" href={href('settings')}>{t('common_back')}</a>
  <button onclick={load} disabled={busy}>{t('logger_setup_recheck')}</button>
</PageHeader>

<p class="muted intro">{t('logger_setup_intro')}</p>

<div class="choice">
  <div class="segmented" role="group" aria-label={t('logger_setup_choice')}>
    <button class:on={!manual} aria-pressed={!manual} onclick={() => choose(false)}>{t('logger_setup_auto')}</button>
    <button class:on={manual} aria-pressed={manual} onclick={() => choose(true)}>{t('logger_setup_manual')}</button>
  </div>
  <p class="muted small">{t(manual ? 'logger_setup_manual_about' : 'logger_setup_auto_about')}</p>
</div>

{#if setup}
  {#if setup.game_running}
    <p class="banner bad" role="status">{t(manual ? 'logger_setup_running_manual' : 'logger_setup_running')}</p>
  {/if}
  <p class={['banner', setup.ready && 'good']} role="status" data-testid="logger-summary">
    {t(!setup.ready ? 'logger_setup_todo' : setup.console === 'on' ? 'logger_setup_done' : 'logger_setup_almost')}
  </p>

  <section class={['card', next === 'game' && 'next']} data-testid="step-game">
    <div class="head"><h2>{t('logger_setup_game')}</h2>{@render pill(setup.game ? 'ok' : 'todo')}</div>
    {#if setup.game}
      <code>{setup.game}</code>
    {:else}
      <p>{t('logger_setup_game_missing')}</p>
      <a class="button" href={href('setup')}>{t('settings_reopen_wizard')}</a>
    {/if}
  </section>

  <section class={['card', next === 'extender' && 'next']} data-testid="step-extender">
    <div class="head"><h2>{t('logger_setup_extender')}</h2>{@render pill(setup.extender === 'present' ? 'ok' : setup.extender === 'other' ? 'check' : 'todo')}</div>
    {#if setup.extender === 'present'}
      <p>{t('logger_setup_extender_present')}</p>
    {:else}
      <p>{t('logger_setup_extender_about')}</p>
      {#if setup.extender === 'other'}<p class="warn">{t('logger_setup_extender_other')}</p>{/if}
      <ol>
        <li>{t('logger_setup_extender_1')}</li>
        <li>
          {t('logger_setup_extender_2')}
          {#if setup.bin}
            <div class="line"><code>{setup.bin}</code><button onclick={() => copy(setup!.bin!)}>{t(copied === setup.bin ? 'logger_setup_copied' : 'logger_setup_copy_folder')}</button></div>
          {:else}
            <code>{'Baldurs Gate 3\\bin'}</code>
          {/if}
        </li>
        <li>{t('logger_setup_extender_3')}</li>
      </ol>
      <a class={['button', next === 'extender' && 'primary']} href={setup.extender_url} target="_blank" rel="noreferrer">{t('logger_setup_extender_link')}</a>
    {/if}
  </section>

  <section class={['card', next === 'script' && 'next']} data-testid="step-script">
    <div class="head"><h2>{t('logger_setup_script')}</h2>{@render pill(scriptPill)}</div>
    <p>{t(`logger_setup_script_${setup.script}`, { version: setup.script_version ?? '?', shipped: setup.shipped_version ?? '?' })}</p>
    {#if setup.script_path}<code>{setup.script_path}</code>{/if}
    {#if scriptAction && manual}
      <ol data-testid="manual-script">
        <li>{t('logger_setup_manual_script_1')}</li>
        <li>{t('logger_setup_manual_script_2')}</li>
        {#if setup.script !== 'missing'}<li>{t('logger_setup_manual_script_3')}</li>{/if}
      </ol>
      <div class="actions">
        <button class:primary={scriptAction !== 'replace'} onclick={() => open('shipped')}>{t('logger_setup_manual_from')}</button>
        <button onclick={() => open('script')} disabled={!setup.script_path}>{t('logger_setup_manual_to')}</button>
        {#if setup.script_folder}<button onclick={() => copy(setup!.script_folder!)}>{t(copied === setup.script_folder ? 'logger_setup_copied' : 'logger_setup_copy_folder')}</button>{/if}
      </div>
    {:else if scriptAction}
      <div class="actions">
        <button class:primary={scriptAction !== 'replace'} disabled={locked} onclick={installScript}>{t(`logger_setup_script_${scriptAction}`)}</button>
      </div>
    {/if}
    {@render result('script')}
  </section>

  <section class={['card', next === 'console' && 'next']} data-testid="step-console">
    <div class="head"><h2>{t('logger_setup_console')}</h2>{@render pill(setup.console === 'on' ? 'ok' : setup.console === 'broken' ? 'error' : 'optional')}</div>
    {#if setup.console === 'on'}
      <p>{t('logger_setup_console_on')}</p>
    {:else if setup.console === 'broken'}
      <p class="warn" role="alert">{t('logger_setup_console_broken', { detail: setup.settings_error ?? '' })}</p>
      <code>{setup.settings_path}</code>
    {:else}
      <p>{t('logger_setup_console_off')}</p>
      {#if setup.settings_path}
        {#if !manual}<p class="muted small">{t('logger_setup_console_writes')}</p>{/if}
        <code>{setup.settings_path}</code>
      {/if}
      {#if manual}
        <p>{t(setup.console === 'missing' ? 'logger_setup_manual_console_new' : 'logger_setup_manual_console_edit')}</p>
        <div class="line"><code>{setting}</code><button onclick={() => copy(setting)}>{t(copied === setting ? 'logger_setup_copied' : 'logger_setup_manual_copy')}</button></div>
        <div class="actions"><button disabled={!setup.game} onclick={() => open('settings')}>{t('logger_setup_manual_open')}</button></div>
      {:else}
      <div class="actions">
        <button class={next === 'console' ? 'primary' : ''} disabled={locked || !setup.game} onclick={enableConsole}>{t('logger_setup_console_enable')}</button>
      </div>
      {/if}
    {/if}
    {@render result('console')}
  </section>

  <section class={['card', next === 'start' && 'next']} data-testid="step-start">
    <h2>{t('logger_setup_start')}</h2>
    <p>{t('logger_setup_start_about')}</p>
    <ol>
      <li>{t('logger_setup_start_1')}</li>
      <li>{t('logger_setup_start_2')}</li>
      <li>
        {t('logger_setup_start_3')}
        <div class="line"><code>{setup.bootstrap}</code><button class:primary={setup.ready} onclick={() => copy(setup!.bootstrap)}>{t(copied === setup.bootstrap ? 'logger_setup_copied' : 'logger_setup_copy')}</button></div>
      </li>
      <li>{t('logger_setup_start_4')}</li>
    </ol>
  </section>

  <section class="card">
    <h2>{t('logger_setup_crossplay')}</h2>
    <ul>
      <li>{t('logger_setup_crossplay_host')}</li>
      <li>{t('logger_setup_crossplay_friends')}</li>
      <li>{t('logger_setup_crossplay_mods')}</li>
      <li>{t('logger_setup_crossplay_honour')}</li>
      <li>{t('logger_setup_crossplay_patch')}</li>
    </ul>
  </section>
{:else}
  <p class="muted">{t('common_loading')}</p>
{/if}

<style>
  h2 {
    font-size: 18px;
  }
  .card {
    flex: none;
  }
  .card.next {
    border-color: var(--gold);
  }
  .head {
    display: flex;
    align-items: center;
    gap: 12px;
  }
  p {
    margin: 8px 0;
  }
  .intro {
    margin: 0;
  }
  .banner {
    flex: none;
    margin: 0;
    padding: 10px 14px;
    border: 1px solid var(--line);
    border-radius: var(--radius);
  }
  .banner.good {
    background: var(--good-bg);
  }
  .banner.bad {
    border-color: var(--bad);
    background: var(--bad-bg);
  }
  .warn {
    color: var(--bad);
  }
  .small {
    font-size: 12px;
  }
  .small,
  code {
    overflow-wrap: anywhere;
  }
  code {
    user-select: all;
  }
  ol,
  ul {
    margin: 8px 0;
    padding-left: 22px;
  }
  li {
    margin: 6px 0;
  }
  .line {
    display: flex;
    align-items: center;
    gap: 12px;
    margin: 6px 0;
  }
  .line code {
    flex: 0 1 auto;
    padding: 8px 10px;
    border-radius: 4px;
    background: var(--hover);
  }
  .line button {
    flex: none;
  }
  .choice {
    flex: none;
  }
  .actions {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    margin-top: 12px;
  }
</style>
