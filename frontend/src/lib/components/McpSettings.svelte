<script lang="ts">
  // AI clients (M4-13, ADR-020): the campaigns read by an assistant the user already has, through
  // the MCP server. A switch of its own under the AI features', saying what leaves this PC and to
  // whom before it is turned on; then how to connect a client.
  import { api, call, type Schemas } from '../api/client'
  import { setup, updateConfig } from '../config.svelte'
  import { report } from '../errors.svelte'
  import { t } from '../i18n.svelte'

  let how = $state<Schemas['McpSetup'] | null>(null)
  let copied = $state<string | null>(null)
  const on = $derived(setup.status?.mcp_enabled ?? false)

  async function turn(box: HTMLInputElement): Promise<void> {
    try {
      await updateConfig({ mcp_enabled: box.checked })
    } catch (err) {
      box.checked = on
      report(err)
    }
  }

  async function copy(text: string): Promise<void> {
    try {
      await navigator.clipboard.writeText(text)
      copied = text
    } catch (err) {
      report(err)
    }
  }

  $effect(() => {
    if (on && !how)
      call(api.GET('/api/setup/mcp'))
        .then((found) => (how = found))
        .catch(report)
  })
</script>

{#snippet command(text: string)}
  <div class="code">
    <pre>{text}</pre>
    <button onclick={() => copy(text)}>{t(copied === text ? 'mcp_copied' : 'mcp_copy')}</button>
  </div>
{/snippet}

<h3>{t('mcp_title')}</h3>
<p>{t('mcp_intro')}</p>
<ul>
  <li>{t('mcp_leaves')}</li>
  <li>{t('mcp_writes')}</li>
  <li>{t('mcp_spoilers')}</li>
</ul>
<label class="switch"><input type="checkbox" checked={on} onchange={(e) => turn(e.currentTarget)} /> {t('mcp_switch')}</label>
{#if on && how}
  <h4>{t('mcp_connect')}</h4>
  <p>{t('mcp_connect_desktop')}</p>
  {@render command(how.config)}
  <p>{t('mcp_connect_code')}</p>
  {@render command(how.claude_code)}
  <p class="muted">{t('mcp_connect_other')} {t('mcp_connect_update')}</p>
{/if}

<style>
  h3 {
    margin: 24px 0 4px;
  }
  h4 {
    margin: 16px 0 4px;
  }
  p {
    margin: 0 0 8px;
  }
  ul {
    margin: 0 0 8px;
    padding-left: 20px;
  }
  .switch {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    min-height: var(--touch);
  }
  .code {
    display: flex;
    align-items: flex-start;
    gap: 8px;
    margin: 0 0 12px;
  }
  pre {
    flex: 1;
    min-width: 0;
    margin: 0;
    padding: 8px 12px;
    border: 1px solid var(--line);
    border-radius: 4px;
    font-size: 12px;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
    user-select: text;
  }
</style>
