<script lang="ts">
  import PageHeader from '../lib/components/PageHeader.svelte'
  import { t } from '../lib/i18n.svelte'
</script>

<PageHeader eyebrow={t('compare_eyebrow')} title={t('nav_compare')} />

<section class="card">
  <p class="muted">{t('compare_soon')}</p>
</section>
