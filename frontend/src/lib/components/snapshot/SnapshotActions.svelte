<script lang="ts">
  // "Regenerate" and "Delete" for one snapshot (M1-26, M1-27), in the snapshot view and in the
  // snapshot list. Deleting asks first and says what goes away.
  import { t } from '../../i18n.svelte'
  import { deleteSnapshot, regenerate, snapshotJobs } from '../../snapshot-actions.svelte'
  import ConfirmDialog from '../ConfirmDialog.svelte'

  let {
    id,
    label,
    honour = false,
    ondeleted,
  }: { id: string; label: string; honour?: boolean; ondeleted?: (trashed: boolean) => void } = $props()

  let asking = $state(false)
  let deleting = $state(false)
  const busy = $derived(snapshotJobs.running(id) || snapshotJobs.running() || deleting)

  async function remove(): Promise<void> {
    deleting = true
    const trashed = await deleteSnapshot(id)
    deleting = false
    if (trashed !== null) ondeleted?.(trashed)
  }
</script>

<div class="actions">
  <button disabled={busy} onclick={() => regenerate(id)} title={t('snapshot_regenerate_hint')}>
    {t('snapshot_regenerate')}
  </button>
  <button class="danger" disabled={busy} onclick={() => (asking = true)}>{t('snapshot_delete')}</button>
</div>

<ConfirmDialog bind:open={asking} title={t('snapshot_delete_title', { label })} confirmLabel={t('snapshot_delete')} danger onconfirm={remove}>
  <p>{t('snapshot_delete_what')}</p>
  <ul>
    <li>{t('snapshot_delete_copy')}</li>
    <li>{t('snapshot_delete_state')}</li>
    <li>{t('snapshot_delete_thumbnail')}</li>
  </ul>
  <p>{t('snapshot_delete_undo')}</p>
  <p class="muted">{t('snapshot_delete_original')}</p>
  {#if honour}<p class="warn">{t('snapshot_delete_honour')}</p>{/if}
</ConfirmDialog>

<style>
  .actions {
    display: flex;
    gap: 8px;
    flex-wrap: wrap;
  }
  .warn {
    color: var(--bad);
    font-weight: 600;
  }
</style>
