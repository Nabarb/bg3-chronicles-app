<script lang="ts">
  // The game is running and the logger is not recording (M4-04): said on every page, with the line
  // to type in the Script Extender console. Hidden until something changes, or turned off for good.
  import { api, call, type Schemas } from '../api/client'
  import { setup, updateConfig } from '../config.svelte'
  import { report } from '../errors.svelte'
  import { i18n, t } from '../i18n.svelte'
  import { href } from '../router.svelte'

  const EVERY_MS = 10_000

  let health = $state<Schemas['LoggerHealth'] | null>(null)
  let hidden = $state('')
  let copied = $state(false)

  const watch = $derived(setup.status?.logger_watch ?? false)
  const key = $derived(health?.problem ? `${health.problem} ${health.since ?? ''} ${health.log ?? ''}` : '')
  const since = $derived(health?.since ? new Date(health.since).toLocaleTimeString(i18n.locale, { timeStyle: 'short' }) : '—')

  $effect(() => {
    if (!watch) {
      health = null
      return
    }
    let stopped = false
    let timer: ReturnType<typeof setTimeout> | undefined
    async function poll(): Promise<void> {
      try {
        const got = await call(api.GET('/api/logger/health'))
        if (!stopped) health = got
      } catch {
        // quiet: the next turn asks again
      }
      if (!stopped) timer = setTimeout(poll, EVERY_MS)
    }
    void poll()
    return () => {
      stopped = true
      clearTimeout(timer)
    }
  })

  async function copy(text: string): Promise<void> {
    try {
      await navigator.clipboard.writeText(text)
      copied = true
      setTimeout(() => (copied = false), 2000)
    } catch (err) {
      report(err)
    }
  }

  async function turnOff(): Promise<void> {
    try {
      await updateConfig({ logger_watch: false })
    } catch (err) {
      report(err)
    }
  }
</script>

{#if health?.problem && key !== hidden}
  <div class="notice" role="status" data-testid="logger-notice">
    <strong>{t(`logger_${health.problem}`)}</strong>
    <span>{t(`logger_${health.problem}_hint`, { since, version: health.version ?? '—', latest: health.latest })}</span>
    {#if health.problem === 'not_started' || health.problem === 'stopped'}
      <span class="muted">{t('logger_how')}</span>
      <code>{health.bootstrap}</code>
    {/if}
    <div class="actions">
      {#if health.problem === 'not_started' || health.problem === 'stopped'}
        <button class="primary" onclick={() => copy(health!.bootstrap)}>{t(copied ? 'logger_copied' : 'logger_copy')}</button>
      {/if}
      {#if health.problem === 'missing' || health.problem === 'outdated'}
        <a class="button" href={href('logger')}>{t('logger_setup_open')}</a>
      {/if}
      <button onclick={() => (hidden = key)}>{t('logger_hide')}</button>
      <button onclick={turnOff}>{t('logger_never')}</button>
    </div>
  </div>
{/if}

<style>
  .notice {
    flex: none;
    display: flex;
    flex-direction: column;
    gap: 8px;
    padding: 12px 16px;
    border: 1px solid var(--bad);
    border-radius: var(--radius);
    background: var(--bad-bg);
  }
  code {
    overflow-wrap: anywhere;
    user-select: all;
  }
  .actions {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
  }
</style>
