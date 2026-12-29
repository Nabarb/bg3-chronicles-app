<script lang="ts">
  // The AI features (M4-10): one switch and, only while it is on, who writes the journal (M2-08):
  // Claude, OpenAI, a local Ollama or a prompt package; the model, the API key (kept in the
  // Windows Credential Manager, never shown again) and a free connection test.
  import { api, call, type Schemas } from '../api/client'
  import { ai, updateConfig } from '../config.svelte'
  import { report } from '../errors.svelte'
  import { i18n, t } from '../i18n.svelte'
  import McpSettings from './McpSettings.svelte'

  type Status = Schemas['LlmStatus']
  type ProviderId = Schemas['LlmSettings']['provider']

  let status = $state<Status | null>(null)
  let keyText = $state('')
  let other = $state(false)
  let checking = $state(false)
  let checked = $state<Schemas['LlmCheck'] | null>(null)

  async function load(): Promise<void> {
    try {
      status = await call(api.GET('/api/llm'))
    } catch (err) {
      report(err)
    }
  }

  async function turn(box: HTMLInputElement): Promise<void> {
    try {
      await updateConfig({ ai_enabled: box.checked })
    } catch (err) {
      box.checked = ai.on
      report(err)
    }
  }

  async function change(body: Schemas['LlmSettingsUpdate']): Promise<void> {
    checked = null
    try {
      status = await call(api.PUT('/api/llm/settings', { body }))
    } catch (err) {
      report(err)
    }
  }

  async function saveKey(): Promise<void> {
    if (!provider) return
    try {
      status = await call(api.PUT('/api/llm/keys/{provider}', { params: { path: { provider: provider.id } }, body: { key: keyText } }))
      keyText = ''
    } catch (err) {
      report(err)
    }
  }

  async function removeKey(): Promise<void> {
    if (!provider) return
    try {
      status = await call(api.DELETE('/api/llm/keys/{provider}', { params: { path: { provider: provider.id } } }))
    } catch (err) {
      report(err)
    }
  }

  async function check(): Promise<void> {
    checking = true
    checked = null
    try {
      checked = await call(api.POST('/api/llm/check'))
    } catch (err) {
      report(err)
    } finally {
      checking = false
    }
  }

  function money(n: number): string {
    return n.toLocaleString(i18n.locale, { maximumFractionDigits: 2, minimumFractionDigits: 2 })
  }

  const provider = $derived(status?.providers.find((p) => p.id === status?.settings.provider))
  const listed = $derived(provider?.models.find((m) => m.id === status?.settings.model))
  const custom = $derived(other || (!!status?.settings.model && !listed))
  const installed = $derived((checked?.detail?.installed as string[] | undefined) ?? [])

  $effect(() => {
    if (ai.on) void load()
  })
</script>

<section class="card">
  <h2>{t('settings_ai')}</h2>
  <label class="switch"><input type="checkbox" checked={ai.on} onchange={(e) => turn(e.currentTarget)} /> {t('ai_switch')}</label>
  <p class="muted small">{t(ai.on ? 'ai_on_about' : 'ai_off_about')}</p>
  {#if ai.on}
  <h3>{t('settings_llm')}</h3>
  {#if status && provider}
    <p class="muted">{t('llm_intro')}</p>
    <div class="row">
      <label class="label" for="llm-provider">{t('llm_provider')}</label>
      <select
        id="llm-provider"
        value={provider.id}
        onchange={(e) => {
          other = false
          change({ provider: e.currentTarget.value as ProviderId })
        }}
      >
        {#each status.providers as p (p.id)}<option value={p.id}>{t(`llm_provider_${p.id}`)}</option>{/each}
      </select>
    </div>
    <p class="about">{t(`llm_about_${provider.id}`)}</p>

    {#if provider.id !== 'export'}
      <div class="row">
        <label class="label" for="llm-model">{t('llm_model')}</label>
        {#if provider.models.length}
          <select
            id="llm-model"
            value={custom ? '' : status.settings.model}
            onchange={(e) => {
              other = e.currentTarget.value === ''
              if (!other) change({ model: e.currentTarget.value })
            }}
          >
            {#each provider.models as m (m.id)}<option value={m.id}>{m.id}</option>{/each}
            <option value="">{t('llm_model_other')}</option>
          </select>
        {/if}
        {#if custom || !provider.models.length}
          <input
            id={provider.models.length ? 'llm-model-custom' : 'llm-model'}
            list="llm-installed"
            placeholder={t('llm_model_placeholder')}
            value={listed ? '' : (status.settings.model ?? '')}
            onchange={(e) => change({ model: e.currentTarget.value })}
          />
          <datalist id="llm-installed">{#each installed as m (m)}<option value={m}></option>{/each}</datalist>
        {/if}
      </div>
      {#if provider.id !== 'ollama'}
        <p class="muted small price">
          {#if listed && listed.input !== null && listed.output !== null}
            {t('llm_model_price', { input: money(listed.input), output: money(listed.output) })}
            {#if listed.long_from && listed.long_input !== null && listed.long_output !== null}
              · {t('llm_model_price_long', { from: listed.long_from.toLocaleString(i18n.locale), input: money(listed.long_input), output: money(listed.long_output) })}
            {/if}
          {:else}
            {t('llm_model_no_price')}
          {/if}
        </p>
      {/if}
    {/if}

    {#if provider.needs_key}
      <div class="row">
        <label class="label" for="llm-key">{t('llm_key')}</label>
        <input id="llm-key" type="password" autocomplete="off" spellcheck="false" placeholder={t('llm_key_placeholder')} bind:value={keyText} />
        <button class="primary" disabled={!keyText.trim()} onclick={saveKey}>{t('llm_key_save')}</button>
      </div>
      <div class="row">
        <span class="label"></span>
        <span class="pill {provider.key_stored ? 'good' : ''}">{t(provider.key_stored ? 'llm_key_stored' : 'llm_key_none')}</span>
        {#if provider.key_stored}<button onclick={removeKey}>{t('llm_key_remove')}</button>{/if}
      </div>
    {/if}

    {#if provider.id === 'ollama'}
      <div class="row">
        <label class="label" for="llm-url">{t('llm_url')}</label>
        <input id="llm-url" value={status.settings.ollama_url} onchange={(e) => change({ ollama_url: e.currentTarget.value })} />
      </div>
    {/if}

    {#if provider.id !== 'export'}
      <div class="row">
        <span class="label"></span>
        <button disabled={checking} onclick={check}>{t('llm_check')}</button>
        <span class="muted small">{t('llm_check_free')}</span>
      </div>
      {#if checked}
        <p class="ok" role="status">{t('llm_check_ok', { model: checked.model })}</p>
        {#if installed.length}<p class="muted small">{t('llm_check_installed', { models: installed.join(', ') })}</p>{/if}
      {/if}
    {/if}

    {#if provider.pricing_url}
      <p class="muted small">{t('llm_prices', { date: status.prices_checked, url: provider.pricing_url })}</p>
    {/if}
  {:else}
    <p class="muted">{t('common_loading')}</p>
  {/if}
  <McpSettings />
  {/if}
</section>

<style>
  h2 {
    font-size: 18px;
    margin-bottom: 8px;
  }
  h3 {
    margin: 16px 0 4px;
  }
  .switch {
    display: inline-flex;
    align-items: center;
    gap: 8px;
  }
  .label {
    width: 200px;
    flex-shrink: 0;
  }
  .about {
    margin: 4px 0 12px;
  }
  .price {
    margin: -4px 0 8px 216px;
  }
  .small {
    font-size: 12px;
  }
  .ok {
    color: var(--good);
    margin: 4px 0 0 216px;
  }
  input:not([type='password']):not([type='checkbox']) {
    min-width: 260px;
  }
  input[type='password'] {
    min-width: 320px;
  }
  button {
    white-space: nowrap;
  }
</style>
