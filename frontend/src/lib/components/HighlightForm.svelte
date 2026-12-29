<script lang="ts">
  // Title, tag and sentence of a highlight (M4-09): written by hand, or a proposal retitled.
  import type { Snippet } from 'svelte'
  import { TAGS, type Tag } from '../highlights.svelte'
  import { t } from '../i18n.svelte'

  let {
    title = $bindable(''),
    tag = $bindable('funny'),
    text = $bindable(''),
    save,
    busy = false,
    onsave,
    children,
  }: {
    title?: string
    tag?: Tag
    text?: string
    save: string
    busy?: boolean
    onsave: () => void
    children?: Snippet
  } = $props()

  function submit(e: SubmitEvent): void {
    e.preventDefault()
    onsave()
  }
</script>

<form onsubmit={submit}>
  <div class="line">
    <input class="title" bind:value={title} required maxlength="120" aria-label={t('highlight_title')} placeholder={t('highlight_title')} />
    <select bind:value={tag} aria-label={t('highlight_tag')}>
      {#each TAGS as k (k)}
        {@const label = 'highlight_tag_' + k}
        <option value={k}>{t(label)}</option>
      {/each}
    </select>
  </div>
  <textarea bind:value={text} rows="2" maxlength="500" aria-label={t('highlight_text')} placeholder={t('highlight_text')}></textarea>
  <div class="line">
    <button class="primary" type="submit" disabled={busy || !title.trim()}>{save}</button>
    {@render children?.()}
  </div>
</form>

<style>
  form {
    display: grid;
    gap: 6px;
  }
  .line {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
  }
  .title {
    flex: 1 1 220px;
    min-width: 0;
  }
  textarea {
    width: 100%;
    resize: vertical;
    padding: 8px 12px;
    font: inherit;
    color: inherit;
    border: 1px solid var(--line);
    border-radius: 4px;
    background: var(--card);
  }
</style>
