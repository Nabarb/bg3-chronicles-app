<script lang="ts">
  // The styles of the journal (M4-11, M4-15), the same for every campaign: the app's, fixed, to
  // read or duplicate; the user's, to make, change and delete. The campaign and its sessions
  // choose among them on the session page.
  import { onMount, tick } from 'svelte'
  import { api, call, type Schemas } from '../api/client'
  import { report } from '../errors.svelte'
  import { i18n, t } from '../i18n.svelte'
  import { router } from '../router.svelte'
  import { styleName } from '../styles'
  import ConfirmDialog from './ConfirmDialog.svelte'
  import StyleEditor from './StyleEditor.svelte'

  type Style = Schemas['JournalStyle']

  let data = $state<Schemas['StyleLibrary'] | null>(null)
  let opened = $state<string | null>(null)
  let busy = $state(false)
  let removing = $state<Style | null>(null)
  let ask = $state(false)
  let card = $state<HTMLElement>()

  async function load(): Promise<void> {
    data = await call(api.GET('/api/journal-styles'))
  }
  onMount(() => {
    load()
      .then(tick)
      .then(() => {
        if (router.param === 'styles') card?.scrollIntoView() // from a session's page
      })
      .catch(report)
  })

  async function run(action: () => Promise<unknown>): Promise<void> {
    busy = true
    try {
      await action()
      await load()
    } catch (err) {
      report(err)
    } finally {
      busy = false
    }
  }

  const create = (source: string | null, name: string) =>
    run(async () => {
      const made = await call(api.POST('/api/journal-styles', { body: { source, name: name.slice(0, 60), language: i18n.locale } }))
      opened = made.id
    })
  const remove = () =>
    run(async () => {
      if (!removing) return
      await call(api.DELETE('/api/journal-styles/{style_id}', { params: { path: { style_id: removing.id } } }))
      if (opened === removing.id) opened = null
    })

  /** "Ironic · narrator · 1,500 to 2,500 words · no swearing" */
  function summary(s: Style): string {
    const o = s.options
    const parts = [t(`style_register_${o.register}`), ...(o.register === 'volo' ? [] : [t(`style_voice_${o.voice}`)]), t(`style_length_${o.length}`)]
    if (!o.quotes) parts.push(t('style_without_quotes'))
    if (!o.swearing) parts.push(t('style_without_swearing'))
    if (!o.callbacks) parts.push(t('style_without_callbacks'))
    if (o.avoid_spoilers) parts.push(t('style_without_spoilers'))
    if (o.extra) parts.push(t('style_with_extra'))
    if (Object.keys(s.texts).length) parts.push(t('style_with_texts'))
    return parts.join(' · ')
  }
</script>

{#if data}
  <section class="card" bind:this={card}>
    <div class="top">
      <h2>{t('styles_title')}</h2>
      <button disabled={busy || opened !== null} onclick={() => create(null, t('style_new_name'))}>{t('style_new')}</button>
    </div>
    <p class="muted small">{t('styles_intro')}</p>
    {#if data.unread.length}<p class="small" role="alert">{t('styles_unread', { names: data.unread.join(', ') })}</p>{/if}
    <ul>
      {#each data.styles as s (s.id)}
        <li>
          <div class="top">
            <div>
              <strong>{styleName(s)}</strong>
              {#if !s.builtin}<span class="pill">{t('style_yours')}</span>{/if}
              <p class="muted small">{summary(s)}</p>
            </div>
            <div class="actions">
              {#if opened !== s.id}<button disabled={busy || opened !== null} onclick={() => (opened = s.id)}>{t(s.builtin ? 'style_view' : 'style_edit')}</button>{/if}
              <button disabled={busy || opened !== null} onclick={() => create(s.id, t('style_copy_of', { name: styleName(s) }))}>{t('style_duplicate')}</button>
              {#if !s.builtin}<button disabled={busy} onclick={() => ((removing = s), (ask = true))}>{t('style_delete')}</button>{/if}
            </div>
          </div>
          {#if opened === s.id}
            <StyleEditor style={s} language={i18n.locale} onsaved={() => ((opened = null), void load().catch(report))} onclose={() => (opened = null)} />
          {/if}
        </li>
      {/each}
    </ul>
  </section>

  <ConfirmDialog bind:open={ask} title={t('style_delete_title')} confirmLabel={t('style_delete')} danger onconfirm={() => void remove()}>
    <p>{t('style_delete_text', { name: removing ? styleName(removing) : '' })}</p>
  </ConfirmDialog>
{/if}

<style>
  h2 {
    margin: 0 0 4px;
    font-size: 16px;
  }
  .small {
    font-size: 12px;
    margin: 2px 0;
  }
  ul {
    list-style: none;
    margin: 8px 0 0;
    padding: 0;
  }
  li {
    padding: 12px 0;
    border-top: 1px solid var(--line-soft);
  }
  .top {
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: center;
    gap: 8px 16px;
  }
  .top > div:first-child {
    flex: 1 1 260px;
  }
  .actions {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
  }
</style>
