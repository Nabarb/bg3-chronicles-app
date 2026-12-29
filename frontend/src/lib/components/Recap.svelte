<script lang="ts">
  // The recap (M3-10), at the top of the Campaign page: the newest save's screenshot with its area,
  // game day and game time; the party; "Previously on" from the last session's cronaca (its
  // section titles) or, without one, its key events; the open quests; shortcuts to the session,
  // the comparison of its saves, its export and the snapshot. No language model.
  import { api, call } from '../api/client'
  import { campaignUrl, cid } from '../campaign.svelte'
  import type { components } from '../api/schema'
  import { authImage } from '../auth-image.svelte'
  import { pairParam } from '../compare'
  import { highlights } from '../highlights.svelte'
  import { has, i18n, t } from '../i18n.svelte'
  import { captures } from '../jobs.svelte'
  import { href } from '../router.svelte'
  import { isGuid, partyCards, questViews, type Portraits, type State, type Texts } from '../snapshot'
  import { eventText } from '../timeline/model'
  import Portrait from './snapshot/Portrait.svelte'

  type Recap = components['schemas']['Recap']
  type Files = components['schemas']['SnapshotFiles']
  const MAX_QUESTS = 8

  let recap = $state<Recap | null>(null)
  let files = $state<Files | null>(null)
  let failed = $state(false)

  const snap = $derived(recap?.snapshot ?? null)
  const session = $derived(recap?.session ?? null)
  const save = $derived((files?.state ?? null) as State | null)
  const cards = $derived(save ? partyCards(save, (files?.portraits ?? null) as Portraits | null) : [])
  const quests = $derived(save ? questViews(save, (files?.texts ?? null) as Texts | null).filter((q) => !q.completed && !q.disabled && !q.id.startsWith('HIDDEN_')) : [])
  const image = authImage(() => (snap?.has_thumbnail ? campaignUrl(`/snapshots/${encodeURIComponent(snap.snapshot_id)}/thumbnail`) : null))

  async function load(): Promise<void> {
    try {
      recap = await call(api.GET('/api/campaigns/{campaign}/recap', { params: { path: { campaign: cid() } } }))
      if (recap.snapshot) files = await call(api.GET('/api/campaigns/{campaign}/snapshots/{snapshot_id}/files', { params: { path: { campaign: cid(), snapshot_id: recap.snapshot.snapshot_id } } }))
    } catch {
      failed = true
    }
  }
  // first load, then again when a save of the slot was captured (M3-03) or a highlight changed
  $effect(() => {
    void captures.done
    void highlights.changes
    void load()
  })

  const label = (v: string | null | undefined): string => (!v || isGuid(v) ? '?' : v.replace(/_/g, ' '))
  function area(level: string | null | undefined): string | null {
    if (!level) return null
    const key = 'recap_level_' + level // the game's main areas; the others by their code
    return has(key) ? t(key) : level
  }
  function playTime(seconds: number): string {
    const m = Math.floor(seconds / 60)
    return t('recap_game_time', { hours: Math.floor(m / 60), minutes: m % 60 })
  }
  const saved = $derived(snap ? new Date(Date.parse(snap.save_time)).toLocaleString(i18n.locale, { weekday: 'long', day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit' }) : '')
  const sessionName = $derived(session ? t('timeline_session', { number: session.number }) + (session.label ? ` · ${session.label}` : '') : '')
  const lastStep = (q: (typeof quests)[number]): string | null => q.steps.at(-1)?.text ?? null
</script>

{#if failed}
  <section class="card"><p class="muted">{t('recap_failed')}</p></section>
{:else if recap && (snap || session)}
  <section class="card recap">
    <div class="hero">
      {#if image.url}<img src={image.url} alt={t('recap_screenshot')} />{:else}<div class="blank"></div>{/if}
      {#if snap}
        <div class="caption">
          {#if area(snap.level)}<strong>{area(snap.level)}</strong>{/if}
          <span>
            {[snap.game_day != null ? t('timeline_game_day', { day: snap.game_day }) : '', snap.game_time_s != null ? playTime(snap.game_time_s) : ''].filter(Boolean).join(' · ')}
          </span>
          <span class="muted">{t('recap_saved', { when: saved })}</span>
        </div>
      {/if}
    </div>

    <div class="body">
      {#if cards.length}
        <div class="party" aria-label={t('recap_party')}>
          {#each cards as c, i (i)}
            <div class="member">
              {#if c.portrait && snap}<Portrait snapshot={snap.snapshot_id} template={c.portrait} alt={t('snapshot_portrait_of', { name: c.name })} size={52} />{/if}
              <div>
                <strong>{c.name}</strong>
                <span class="muted small">
                  {[(c.sheet?.level ?? c.member?.level) != null ? t('snapshot_level_short', { level: c.sheet?.level ?? c.member?.level }) : '', c.member?.cls ? label(c.member.cls) + (c.member.sub ? ` (${label(c.member.sub)})` : '') : ''].filter(Boolean).join(' · ')}
                </span>
              </div>
            </div>
          {/each}
        </div>
      {/if}

      <div class="cols">
        <div>
          <h2>{t('recap_previously')}</h2>
          {#if session}<p class="muted small">{sessionName} · {new Date(session.played_on).toLocaleDateString(i18n.locale, { day: 'numeric', month: 'long' })}</p>{/if}
          {#if recap.previously.source === 'cronaca'}
            <ol class="story">
              {#each recap.previously.items as item, i (i)}<li>{item}</li>{/each}
            </ol>
            {#if session}<a class="small" href={href('sessions', session.session_id, 'journal')}>{t('recap_read_cronaca')}</a>{/if}
          {:else if recap.previously.source === 'events'}
            <ul class="story">
              {#each recap.previously.events as ev (ev.id)}<li>{eventText(ev, recap.quest_titles)}</li>{/each}
            </ul>
            <p class="muted small">{t('recap_from_events')}</p>
          {:else}
            {#if !recap.previously.highlights.length}<p class="muted">{t('recap_nothing')}</p>{/if}
          {/if}
          {#if recap.previously.highlights.length}
            <h3>{t('highlights_title')}</h3>
            <ul class="story">
              {#each recap.previously.highlights as h (h.id)}
                <li><strong>{h.title}</strong> <span class="muted small">{t(`highlight_tag_${h.tag}`)}</span>{#if h.text}<br />{h.text}{/if}</li>
              {/each}
            </ul>
          {/if}
        </div>
        <div>
          <h2>{t('recap_quests')}</h2>
          {#if quests.length}
            <ul class="quests">
              {#each quests.slice(0, MAX_QUESTS) as q (q.id)}
                <li>
                  <strong>{q.title ?? recap.quest_titles[q.id] ?? q.id}</strong>
                  {#if lastStep(q)}<span class="muted small">{lastStep(q)}</span>{/if}
                </li>
              {/each}
            </ul>
            {#if quests.length > MAX_QUESTS && snap}<a class="small" href={href('snapshots', snap.snapshot_id)}>{t('recap_more_quests', { count: quests.length - MAX_QUESTS })}</a>{/if}
          {:else}
            <p class="muted">{t(save ? 'recap_no_quests' : 'recap_no_snapshot')}</p>
          {/if}
        </div>
      </div>

      <div class="shortcuts">
        {#if session}
          <a class="button" href={href('sessions', session.session_id)}>{t('recap_open_session', { session: sessionName })}</a>
          {#if session.snapshot_before && session.snapshot_after}<a class="button" href={href('compare', pairParam(session.snapshot_before, session.snapshot_after))}>{t('recap_compare')}</a>{/if}
          <a class="button" href={href('sessions', session.session_id, 'export')}>{t('recap_export')}</a>
        {/if}
        {#if snap}<a class="button" href={href('snapshots', snap.snapshot_id)}>{t('recap_snapshot')}</a>{/if}
      </div>
    </div>
  </section>
{/if}

<style>
  .recap {
    flex: none; /* in the page's column: overflow hidden would let it shrink to nothing */
    padding: 0;
    overflow: hidden;
  }
  .hero {
    position: relative;
  }
  .hero img,
  .blank {
    display: block;
    width: 100%;
    aspect-ratio: 16 / 9;
    max-height: 420px;
    object-fit: cover;
    background: var(--track);
  }
  .caption {
    position: absolute;
    left: 0;
    right: 0;
    bottom: 0;
    display: flex;
    flex-wrap: wrap;
    align-items: baseline;
    gap: 6px 14px;
    padding: 28px 20px 14px;
    background: linear-gradient(transparent, rgba(0, 0, 0, 0.78));
    color: #f3ead6;
    font-size: 14px;
  }
  .caption strong {
    font-size: 20px;
  }
  .caption .muted {
    color: #d8ccb4;
  }
  .body {
    padding: 16px 20px 18px;
    display: flex;
    flex-direction: column;
    gap: 16px;
  }
  .party {
    display: flex;
    flex-wrap: wrap;
    gap: 12px 22px;
  }
  .member {
    display: flex;
    align-items: center;
    gap: 10px;
  }
  .member div {
    display: flex;
    flex-direction: column;
  }
  .cols {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
    gap: 20px;
  }
  h2 {
    margin: 0 0 4px;
  }
  .story,
  .quests {
    margin: 6px 0 8px;
    padding-left: 20px;
    display: flex;
    flex-direction: column;
    gap: 4px;
  }
  .quests li span {
    display: block;
  }
  .shortcuts {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
  }
</style>
