<script lang="ts">
  // A modal question before an action that cannot be undone or that takes a while (M1-26,
  // M1-27). Escape or "Cancel" closes it without doing anything.
  import type { Snippet } from 'svelte'
  import { t } from '../i18n.svelte'

  let {
    open = $bindable(false),
    title,
    confirmLabel,
    danger = false,
    onconfirm,
    children,
  }: {
    open?: boolean
    title: string
    confirmLabel: string
    danger?: boolean
    onconfirm: () => void
    children: Snippet
  } = $props()

  const uid = $props.id()
  let dialog = $state<HTMLDialogElement>()

  $effect(() => {
    if (!dialog) return
    if (open && !dialog.open) dialog.showModal()
    if (!open && dialog.open) dialog.close()
  })

  function confirm(): void {
    open = false
    onconfirm()
  }
</script>

<dialog bind:this={dialog} onclose={() => (open = false)} aria-labelledby="{uid}-title">
  <h2 id="{uid}-title">{title}</h2>
  <div class="body">{@render children()}</div>
  <div class="buttons">
    <button onclick={() => (open = false)}>{t('common_cancel')}</button>
    <button class={danger ? 'danger solid' : 'primary'} onclick={confirm}>{confirmLabel}</button>
  </div>
</dialog>

<style>
  dialog {
    max-width: 520px;
    border: 1px solid var(--line);
    border-radius: var(--radius);
    background: var(--card);
    color: inherit;
    padding: 22px 24px;
  }
  dialog::backdrop {
    background: rgba(0, 0, 0, 0.45);
  }
  h2 {
    margin: 0 0 12px;
    font-size: 18px;
  }
  .body {
    font-size: 14px;
    line-height: 1.5;
  }
  .body :global(ul) {
    margin: 8px 0;
    padding-left: 20px;
  }
  .buttons {
    display: flex;
    justify-content: flex-end;
    gap: 10px;
    margin-top: 18px;
  }
</style>
