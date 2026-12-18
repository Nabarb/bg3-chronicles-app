<script lang="ts">
  // Merge or split a session by hand (M3-04), when the evenings worked out from the saves and the
  // logs are wrong. Merging moves another session's logs and time into this one and sends the
  // other to the recycle bin (only one without recording, transcript or drafts); splitting at a
  // time makes a new session, the next number, with what came after.
  import { api, call, type Schemas } from '../api/client'
  import { cid } from '../campaign.svelte'
  import { report } from '../errors.svelte'
  import { t } from '../i18n.svelte'
  import { go } from '../router.svelte'
  import { sessionTitle } from '../session'
  import ConfirmDialog from './ConfirmDialog.svelte'

  let { session, onchange }: { session: Schemas['Session']; onchange: () => void } = $props()

  let others = $state<Schemas['SessionEntry'][]>([])
  let other = $state('')
  let at = $state('')
  let busy = $state(false)
  let asking = $state(false)

  $effect(() => {
    void session.session_id
    call(api.GET('/api/campaigns/{campaign}/sessions', { params: { path: { campaign: cid() } } }))
      .then((list) => (others = list.filter((s) => s.session_id !== session.session_id)))
      .catch(report)
  })

  const otherTitle = $derived(others.find((s) => s.session_id === other))

  async function merge(): Promise<void> {
    busy = true
    try {
      await call(api.POST('/api/campaigns/{campaign}/sessions/{session_id}/merge', { params: { path: { campaign: cid(), session_id: session.session_id } }, body: { other } }))
      other = ''
      onchange()
    } catch (err) {
      report(err)
    } finally {
      busy = false
    }
  }

  async function split(): Promise<void> {
    busy = true
    try {
      // the input gives local time without a zone: Date reads it as local, ISO sends UTC
      const body = { at: new Date(at).toISOString() }
      const s = await call(api.POST('/api/campaigns/{campaign}/sessions/{session_id}/split', { params: { path: { campaign: cid(), session_id: session.session_id } }, body }))
      go('sessions', s.session_id)
    } catch (err) {
      report(err)
    } finally {
      busy = false
    }
  }
</script>

<section class="card">
  <h2>{t('session_bounds')}</h2>
  <p class="muted">{t('session_bounds_intro')}</p>
  <div class="grid">
    <label class="field">
      <span class="muted">{t('session_merge_with')}</span>
      <select bind:value={other}>
        <option value="">{t('session_none_selected')}</option>
        {#each others as s (s.session_id)}<option value={s.session_id}>{sessionTitle(s)} · {s.played_on}</option>{/each}
      </select>
    </label>
    <button disabled={!other || busy} onclick={() => (asking = true)}>{t('session_merge')}</button>
    <label class="field">
      <span class="muted">{t('session_split_at')}</span>
      <input type="datetime-local" bind:value={at} />
    </label>
    <button disabled={!at || busy} onclick={split}>{t('session_split')}</button>
  </div>
</section>

<ConfirmDialog bind:open={asking} title={t('session_merge_confirm_title')} confirmLabel={t('session_merge')} onconfirm={merge}>
  <p>{t('session_merge_confirm_text', { other: otherTitle ? sessionTitle(otherTitle) : other })}</p>
</ConfirmDialog>

<style>
  .grid {
    display: grid;
    grid-template-columns: minmax(200px, 1fr) auto;
    gap: 12px 16px;
    align-items: end;
    margin-top: 12px;
  }
  .field {
    display: flex;
    flex-direction: column;
    gap: 6px;
    font-size: 12px;
  }
</style>
