<script lang="ts">
  import PageHeader from '../lib/components/PageHeader.svelte'
  import { t } from '../lib/i18n.svelte'
</script>

<PageHeader eyebrow={t('compare.eyebrow')} title={t('nav.compare')} />

<section class="card">
  <p class="muted">{t('compare.soon')}</p>
</section>
