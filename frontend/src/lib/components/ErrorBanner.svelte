<script lang="ts">
  import { describe, dismiss, errors } from '../errors.svelte'
  import { t } from '../i18n.svelte'
</script>

{#if errors.list.length}
  <div class="errors" role="alert">
    {#each errors.list as e (e.id)}
      <div class="error">
        <span>{describe(e)}</span>
        <button onclick={() => dismiss(e.id)} aria-label={t('error.dismiss')}>×</button>
      </div>
    {/each}
  </div>
{/if}

<style>
  .errors {
    display: flex;
    flex-direction: column;
    gap: 8px;
  }
  .error {
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 4px 4px 4px 16px;
    border: 1px solid var(--bad);
    border-radius: var(--radius);
    background: var(--bad-bg);
  }
  .error span {
    flex: 1;
  }
  .error button {
    border: 0;
    font-size: 20px;
    padding: 0 14px;
  }
</style>
