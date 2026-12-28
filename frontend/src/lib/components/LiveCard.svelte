<script lang="ts">
  // "In game" (M4-02): what the Chronicle log says while the game writes it: the combat under way,
  // the sitting in numbers, the latest events. Shown only when the logger wrote in the last ten
  // minutes; asked again every few seconds, and not at all while the window is hidden.
  import { api, call, type Schemas } from '../api/client'
  import { cid } from '../campaign.svelte'
  import { i18n, t } from '../i18n.svelte'
  import { href } from '../router.svelte'
  import { eventText, groupOf } from '../timeline/model'

  const EVERY_MS = 4000

  let live = $state<Schemas['LiveView'] | null>(null)

  $effect(() => {
    const campaign = cid()
    let stopped = false
    let timer: ReturnType<typeof setTimeout> | undefined
    async function poll(): Promise<void> {
      if (!document.hidden) {
        try {
          const got = await call(api.GET('/api/campaigns/{campaign}/live', { params: { path: { campaign } } }))
          if (!stopped) live = got
        } catch {
          // quiet: the next turn asks again
        }
      }
      if (!stopped) timer = setTimeout(poll, EVERY_MS)
    }
    void poll()
    return () => {
      stopped = true
      clearTimeout(timer)
    }
  })

  const clock = (iso: string | null | undefined): string => (iso ? new Date(iso).toLocaleTimeString(i18n.locale, { timeStyle: 'short' }) : '—')
  const num = (v: unknown): number => (typeof v === 'number' ? v : 0)
</script>

{#if live}
  <section class="card" data-testid="live">
    <div class="head">
      <h2>{t('live_title')}</h2>
      <span class={['pill', !live.ended && 'good']} role="status">{t(live.ended ? 'live_ended' : live.saving ? 'live_saving' : 'live_now')}</span>
    </div>
    <p class="muted">
      {live.ended ? t('live_ended_at', { last: clock(live.last) }) : t('live_since', { start: clock(live.started), last: clock(live.last) })}
    </p>
    {#if live.combat && !live.ended}
      <p class="fight"><strong>{t('live_fighting', { start: clock(live.combat.at), rounds: num(live.combat.data.rounds), kills: num(live.combat.data.kills), downed: num(live.combat.data.downed) })}</strong></p>
    {/if}
    <p class="muted small">
      {t('live_counts', { ...live.counts, saves: live.saves })}{#if live.last_save}{' · '}{t('live_last_save', { time: clock(live.last_save) })}{/if}
    </p>

    <h3>{t('live_events')}</h3>
    {#if live.events.length}
      <ol class="events">
        {#each live.events as ev (ev.id)}
          <li class={groupOf(ev.kind)}>
            <time class="num muted" datetime={ev.at}>{clock(ev.at)}</time>
            <span>{eventText(ev, live.quest_titles)}</span>
          </li>
        {/each}
      </ol>
    {:else}
      <p class="muted">{t('live_no_events')}</p>
    {/if}

    {#if live.session_id}
      <p class="small">{t('live_in_session')} <a href={href('sessions', live.session_id)}>{t('live_open_session')}</a></p>
    {/if}
    {#if !live.ended}<p class="muted small">{t('live_delay')}</p>{/if}
  </section>
{/if}

<style>
  .card {
    flex: none;
  }
  .head {
    display: flex;
    align-items: center;
    gap: 12px;
  }
  h3 {
    margin: 12px 0 4px;
  }
  .small {
    font-size: 12px;
  }
  .fight {
    margin: 8px 0;
  }
  .events {
    list-style: none;
    margin: 0;
    padding: 0;
  }
  .events li {
    display: flex;
    gap: 12px;
    padding: 3px 0;
  }
  time {
    flex: 0 0 72px;
  }
</style>
