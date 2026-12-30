<script lang="ts">
  // The styles the campaign's journal can be written in (M4-11): the app's, fixed, to use or
  // duplicate; the user's, made of options and a few words of their own. One is the campaign's;
  // a session can be written in another.
  import { onMount } from 'svelte'
  import { api, call, type Schemas } from '../api/client'
  import { cid } from '../campaign.svelte'
  import { report } from '../errors.svelte'
  import { t } from '../i18n.svelte'
  import { styleName } from '../styles'
  import ConfirmDialog from './ConfirmDialog.svelte'

  type Style = Schemas['JournalStyle']

  const CHOICES = { register: ['ironic', 'wry', 'epic', 'dry'], voice: ['narrator', 'witness'], length: ['short', 'medium', 'long'] } as const
  const FLAGS = ['quotes', 'swearing', 'callbacks', 'avoid_spoilers'] as const

  let data = $state<Schemas['JournalStyles'] | null>(null)
  let form = $state<{ id: string; name: string; options: Schemas['StyleOptions'] } | null>(null)
  let busy = $state(false)
  let removing = $state<Style | null>(null)
  let ask = $state(false)
  const path = $derived({ campaign: cid() })

  async function load(): Promise<void> {
    data = await call(api.GET('/api/campaigns/{campaign}/journal-styles', { params: { path } }))
  }
  onMount(() => void load().catch(report))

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

  function edit(s: Style): void {
    form = { id: s.id, name: styleName(s), options: { ...s.options } }
  }
  const choose = (s: Style) => run(() => call(api.PUT('/api/campaigns/{campaign}/journal-style', { params: { path }, body: { style: s.id } })))
  const duplicate = (s: Style) =>
    run(async () => edit(await call(api.POST('/api/campaigns/{campaign}/journal-styles', { params: { path }, body: { source: s.id, name: t('style_copy_of', { name: styleName(s) }).slice(0, 60) } }))))
  const save = () =>
    run(async () => {
      if (!form) return
      await call(api.PUT('/api/campaigns/{campaign}/journal-styles/{style_id}', { params: { path: { ...path, style_id: form.id } }, body: { name: form.name, options: form.options } }))
      form = null
    })
  const remove = () =>
    run(async () => {
      if (!removing) return
      await call(api.DELETE('/api/campaigns/{campaign}/journal-styles/{style_id}', { params: { path: { ...path, style_id: removing.id } } }))
      if (form?.id === removing.id) form = null
    })

  /** "Ironic · narrator · 1,500 to 2,500 words · no swearing" */
  function summary(o: Schemas['StyleOptions']): string {
    const parts = [t(`style_register_${o.register}`), t(`style_voice_${o.voice}`), t(`style_length_${o.length}`)]
    if (!o.quotes) parts.push(t('style_without_quotes'))
    if (!o.swearing) parts.push(t('style_without_swearing'))
    if (!o.callbacks) parts.push(t('style_without_callbacks'))
    if (o.avoid_spoilers) parts.push(t('style_without_spoilers'))
    if (o.extra) parts.push(t('style_with_extra'))
    return parts.join(' · ')
  }
</script>

{#if data}
  <section class="card" id="journal-styles">
    <h2>{t('styles_title')}</h2>
    <p class="muted small">{t('styles_intro')}</p>
    <ul>
      {#each data.styles as s (s.id)}
        <li>
          <div class="top">
            <div>
              <strong>{styleName(s)}</strong>
              {#if data.default === s.id}<span class="pill good">{t('style_in_use')}</span>{/if}
              <p class="muted small">{summary(s.options)}</p>
            </div>
            <div class="actions">
              {#if data.default !== s.id}<button disabled={busy} onclick={() => choose(s)}>{t('style_use')}</button>{/if}
              {#if !s.builtin && form?.id !== s.id}<button disabled={busy} onclick={() => edit(s)}>{t('style_edit')}</button>{/if}
              <button disabled={busy} onclick={() => duplicate(s)}>{t('style_duplicate')}</button>
              {#if !s.builtin}<button disabled={busy} onclick={() => ((removing = s), (ask = true))}>{t('style_delete')}</button>{/if}
            </div>
          </div>
          {#if form?.id === s.id}
            <form
              onsubmit={(e) => {
                e.preventDefault()
                void save()
              }}
            >
              <label>{t('style_name')}<input bind:value={form.name} required maxlength="60" /></label>
              <div class="choices">
                <label
                  >{t('style_register')}<select bind:value={form.options.register}>
                    {#each CHOICES.register as c (c)}<option value={c}>{t(`style_register_${c}`)}</option>{/each}
                  </select></label
                >
                <label
                  >{t('style_voice')}<select bind:value={form.options.voice}>
                    {#each CHOICES.voice as c (c)}<option value={c}>{t(`style_voice_${c}`)}</option>{/each}
                  </select></label
                >
                <label
                  >{t('style_length')}<select bind:value={form.options.length}>
                    {#each CHOICES.length as c (c)}<option value={c}>{t(`style_length_${c}`)}</option>{/each}
                  </select></label
                >
              </div>
              {#each FLAGS as f (f)}
                <label class="flag"><input type="checkbox" bind:checked={form.options[f]} />{t(`style_flag_${f}`)}</label>
              {/each}
              <label>{t('style_extra')}<textarea bind:value={form.options.extra} rows="4" maxlength="2000" placeholder={t('style_extra_example')}></textarea></label>
              <p class="muted small">{t('style_extra_hint')}</p>
              <div class="actions">
                <button class="primary" type="submit" disabled={busy || !form.name.trim()}>{t('style_save')}</button>
                <button type="button" onclick={() => (form = null)}>{t('common_cancel')}</button>
              </div>
            </form>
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
  form {
    display: grid;
    gap: 12px;
    margin-top: 12px;
    max-width: 720px;
  }
  label {
    display: flex;
    flex-direction: column;
    gap: 6px;
    font-size: 12px;
  }
  label input,
  label select,
  textarea {
    font-size: 14px;
  }
  .choices {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(190px, 1fr));
    gap: 12px;
  }
  .flag {
    flex-direction: row;
    align-items: center;
    gap: 8px;
    font-size: 14px;
  }
  .flag input {
    min-height: 0;
  }
  textarea {
    padding: 8px 12px;
    font-family: inherit;
    color: inherit;
    border: 1px solid var(--line);
    border-radius: 4px;
    background: var(--card);
    resize: vertical;
  }
</style>
