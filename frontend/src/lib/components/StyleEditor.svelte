<script lang="ts">
  // One style of the journal (M4-15): its options, and the instructions of the two notes as one
  // document whose passages can be rewritten. What the app needs (sources, structure of the
  // chronicle) is shown and locked. With `readonly` it only shows one of the app's styles.
  import { untrack } from 'svelte'
  import { api, call, type Schemas } from '../api/client'
  import { report } from '../errors.svelte'
  import { t } from '../i18n.svelte'
  import { styleName } from '../styles'
  import ConfirmDialog from './ConfirmDialog.svelte'

  type Style = Schemas['JournalStyle']
  type Options = Schemas['StyleOptions']
  type Passage = Schemas['StylePassage']
  type Kind = (typeof KINDS)[number]

  let { style, language, onsaved, onclose }: { style: Style; language: 'it' | 'en'; onsaved: () => void; onclose: () => void } = $props()

  const KINDS = ['racconto', 'cronaca'] as const
  const CHOICES = { register: ['ironic', 'wry', 'volo', 'epic', 'dry'], voice: ['narrator', 'witness'], length: ['short', 'medium', 'long'] } as const
  const FLAGS = ['quotes', 'swearing', 'callbacks', 'avoid_spoilers'] as const
  // written in a text, they become the campaign's name and the chapter's number
  const NAMES = { it: { campaign: '{campagna}', chapter: '{capitolo}' }, en: { campaign: '{campaign}', chapter: '{chapter}' } } as const
  const uid = $props.id()

  const start = untrack(() => $state.snapshot(style) as Style)
  const readonly = start.builtin
  let name = $state(styleName(start))
  let options = $state<Options>({ ...start.options })
  let lang = $state<'it' | 'en'>(start.language ?? untrack(() => language))
  let texts = $state<Record<Kind, Record<string, string>>>({ racconto: { ...start.texts.racconto }, cronaca: { ...start.texts.cronaca } })
  let kind = $state<Kind>('racconto')
  let doc = $state<Schemas['StyleDocument'] | null>(null)
  let busy = $state(false)
  let pending = $state<{ lost: [Kind, string][]; apply: () => void } | null>(null)
  let ask = $state(false)

  // the document follows the options; the instructions have a field of their own
  const asked = $derived(JSON.stringify({ ...options, extra: '' }))
  $effect(() => {
    const body = { options: JSON.parse(asked) as Options, language: lang, style: start.id }
    let current = true
    call(api.POST('/api/journal-styles/document', { body }))
      .then((d) => {
        if (current) doc = d
      })
      .catch(report)
    return () => (current = false)
  })

  /** The rewritten passages an option chooses. */
  function rewritten(option: string): [Kind, string][] {
    if (!doc) return []
    const d = doc
    return KINDS.flatMap((k) => d[k].filter((p) => p.key && p.key in texts[k] && p.options.includes(option)).map((p): [Kind, string] => [k, p.key!]))
  }

  function replace(lost: [Kind, string][], apply: () => void): void {
    const go = (): void => {
      for (const [k, key] of lost) delete texts[k][key]
      apply()
    }
    if (!lost.length) return go()
    pending = { lost, apply: go }
    ask = true
  }

  function setLang(next: 'it' | 'en'): void {
    replace(KINDS.flatMap((k) => Object.keys(texts[k]).map((key): [Kind, string] => [k, key])), () => (lang = next))
  }

  function write(k: Kind, p: Passage, text: string): void {
    if (text === p.text) delete texts[k][p.key!]
    else texts[k][p.key!] = text
  }

  async function save(): Promise<void> {
    busy = true
    try {
      const body = { name, options: $state.snapshot(options), language: lang, texts: $state.snapshot(texts) }
      await call(api.PUT('/api/journal-styles/{style_id}', { params: { path: { style_id: start.id } }, body }))
      onsaved()
    } catch (err) {
      report(err)
    } finally {
      busy = false
    }
  }
</script>

<form
  onsubmit={(e) => {
    e.preventDefault()
    void save()
  }}
>
  {#if !readonly}
    <div class="choices">
      <label>{t('style_name')}<input bind:value={name} required maxlength="60" /></label>
      <label
        >{t('style_language')}<select value={lang} onchange={(e) => { const next = e.currentTarget.value as 'it' | 'en'; e.currentTarget.value = lang; setLang(next) }}>
          <option value="it">{t('journal_language_it')}</option>
          <option value="en">{t('journal_language_en')}</option>
        </select></label
      >
    </div>
    <div class="choices">
      {#each ['register', 'voice', 'length'] as const as o (o)}
        {@const own = rewritten(o)}
        {@const unused = !!doc?.unused.includes(o)}
        <label
          >{t(`style_${o}`)}<select
            disabled={unused}
            value={own.length ? 'custom' : options[o]}
            onchange={(e) => {
              const next = e.currentTarget.value
              e.currentTarget.value = own.length ? 'custom' : options[o]
              replace(own, () => (options = { ...options, [o]: next }))
            }}
          >
            {#if own.length}<option value="custom" disabled>{t('style_custom')}</option>{/if}
            {#each CHOICES[o] as c (c)}<option value={c}>{t(`style_${o}_${c}`)}</option>{/each}
          </select>{#if unused}<span class="muted">{t('style_unused')}</span>{/if}</label
        >
      {/each}
    </div>
    <div>
      {#each FLAGS as f (f)}
        {@const own = rewritten(f)}
        <label class="flag"
          ><input
            type="checkbox"
            checked={!own.length && options[f]}
            disabled={!!doc?.unused.includes(f)}
            onchange={(e) => {
              const next = e.currentTarget.checked
              e.currentTarget.checked = !own.length && options[f]
              replace(own, () => (options = { ...options, [f]: next }))
            }}
          />{t(`style_flag_${f}`)}{#if own.length}<span class="pill">{t('style_custom')}</span>{/if}</label
        >
      {/each}
    </div>
    <label>{t('style_extra')}<textarea class="extra" bind:value={options.extra} rows="3" maxlength="2000" placeholder={t('style_extra_example')}></textarea></label>
  {/if}

  <div class="bar">
    <div class="segmented" role="group" aria-label={t('journal_col_note')}>
      {#each KINDS as k (k)}<button type="button" class:on={kind === k} aria-pressed={kind === k} onclick={() => (kind = k)}>{t(`journal_kind_${k}`)}</button>{/each}
    </div>
    <p class="muted small">{t(readonly ? 'style_text_readonly' : `style_text_${kind}`, NAMES[lang])}</p>
  </div>
  {#if doc}
    <div class="doc">
      {#each doc[kind] as p, i (`${kind}-${p.key ?? i}`)}
        {#if p.key}
          {@const key = p.key}
          {@const changed = key in texts[kind]}
          <div class="passage" class:changed>
            <div class="tag">
              <label for="{uid}-{kind}-{key}">{t(`passage_${key}`)}</label>
              {#if changed}
                <span class="pill">{t('style_text_yours')}</span>
                <button type="button" class="link" onclick={() => delete texts[kind][key]}>{t('style_text_restore')}</button>
              {/if}
              {#if changed && p.outdated}<span class="muted">{t('style_text_outdated')}</span>{/if}
            </div>
            <textarea id="{uid}-{kind}-{key}" {readonly} maxlength="8000" rows={Math.max(1, Math.ceil((texts[kind][key] ?? p.text).length / 110))} value={texts[kind][key] ?? p.text} oninput={(e) => write(kind, p, e.currentTarget.value)}
            ></textarea>
          </div>
        {:else}
          <div class="locked">
            <div class="tag"><span>{t('style_text_locked')}</span></div>
            <pre>{p.text}</pre>
          </div>
        {/if}
      {/each}
    </div>
  {:else}
    <p class="muted">{t('common_loading')}</p>
  {/if}

  <div class="actions">
    {#if readonly}
      <button type="button" onclick={onclose}>{t('prompt_close')}</button>
    {:else}
      <button class="primary" type="submit" disabled={busy || !name.trim()}>{t('style_save')}</button>
      <button type="button" onclick={onclose}>{t('common_cancel')}</button>
    {/if}
  </div>
</form>

<ConfirmDialog bind:open={ask} title={t('style_replace_title')} confirmLabel={t('style_replace')} onconfirm={() => pending?.apply()}>
  <p>{t('style_replace_text')}</p>
  <ul>{#each pending?.lost ?? [] as [k, key] (`${k}-${key}`)}<li>{t(`passage_${key}`)} ({t(`journal_kind_${k}`)})</li>{/each}</ul>
</ConfirmDialog>

<style>
  form {
    display: grid;
    gap: 14px;
    margin-top: 12px;
  }
  label {
    display: flex;
    flex-direction: column;
    gap: 6px;
    font-size: 12px;
  }
  input,
  select,
  .extra {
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
  .small {
    font-size: 12px;
    margin: 0;
  }
  .bar,
  .tag,
  .actions {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px 12px;
  }
  .doc {
    border: 1px solid var(--line);
    border-radius: 4px;
    max-height: 70vh;
    overflow: auto;
  }
  .passage,
  .locked {
    padding: 8px 14px 10px;
    border-left: 3px solid transparent;
  }
  .passage + .passage,
  .passage + .locked,
  .locked + .passage {
    border-top: 1px solid var(--line-soft);
  }
  .changed {
    border-left-color: var(--gold);
  }
  .locked {
    color: var(--muted);
    background: color-mix(in srgb, var(--line-soft) 45%, transparent);
  }
  .tag {
    min-height: 24px;
    font-size: 12px;
    color: var(--muted);
  }
  .link {
    min-height: 0;
    padding: 0;
    border: 0;
    background: none;
    color: inherit;
    text-decoration: underline;
    font-size: 12px;
  }
  textarea {
    width: 100%;
    font-family: inherit;
    color: inherit;
    line-height: 1.5;
  }
  .extra {
    padding: 8px 12px;
    border: 1px solid var(--line);
    border-radius: 4px;
    background: var(--card);
    resize: vertical;
  }
  .doc textarea,
  pre {
    margin: 0;
    padding: 4px 6px;
    font-size: 14px;
  }
  .doc textarea {
    /* grows with its text; `rows` where the browser can't */
    field-sizing: content;
    border: 0;
    border-radius: 4px;
    background: none;
    resize: none;
  }
  pre {
    white-space: pre-wrap;
    overflow-wrap: anywhere;
    font-family: inherit;
    line-height: 1.5;
  }
</style>
