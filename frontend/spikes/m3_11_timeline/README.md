# M3-11 · Spike: timeline library (ADR-015)

Prototype of the campaign timeline (M3-12) and session zoom (M3-13) on **custom SVG with
`d3-scale` and `d3-zoom`**, the candidate chosen in ADR-015. Two levels:

- **Campaign line**: one line of compressed real time, about a month in view. Sessions are bars;
  the pause between two sessions is a break in the line with the days elapsed. Saves are diamonds
  and salience-3 events are circles. Buttons shift the window by a month or a week, with
  animation; drag and wheel also slide it, and it stops at the campaign's ends. Hover or keyboard
  focus highlights a mark and opens a bubble with its details; a click or Enter opens the session.
- **Session lanes**, under the line for the open session: speech per player, dialogs and rolls,
  combat, quests, saves and rests; zoom and pan stay inside the session, down to minutes.
 Synthetic data only. Dev only: it
is not part of the app build (Vite builds `frontend/index.html`) and sits outside `src/`, so the
i18n check does not apply; M3-12 moves the useful parts into `src/` with catalog texts.

```powershell
. .\scripts\dev.ps1
cd frontend
uv run npm run dev        # then http://localhost:5173/spikes/m3_11_timeline/?axis=real&theme=dark&session=12
uv run npx svelte-check --tsconfig ./spikes/m3_11_timeline/tsconfig.json
# production build and preview, for measurements (add &bench to the URL)
uv run npx vite build -c spikes/m3_11_timeline/vite.config.ts
uv run npx vite preview -c spikes/m3_11_timeline/vite.config.ts --port 5180
```

## Files

| File | What | For M3-12 |
|---|---|---|
| `data.ts` | seeded synthetic campaign: 14 sessions, 5000 events shaped like ADR-014 (`at`, `at_from`, `time_quality`, `game_time_s`, `game_day`, `salience`, `kind`), 3000 transcript lines, snapshots | test fixture |
| `axis.ts` | the x coordinate `u`: compressed real time (each gap between sessions becomes 90 min wide, with a dated mark) or game time; clock ↔ `u`; ticks; level-of-detail thresholds | keep, library-independent |
| `model.ts` | events, lines, sessions, snapshots and salience-3 events placed on `u`, per lane, sorted | keep |
| `CampaignLine.svelte` | the campaign line: d3-scale, own window animation, drag and wheel, hover and focus bubbles, keyboard and live region | starting point for M3-12 |
| `SessionLanes.svelte` | one session's lanes: one `<path>` per lane and style, rebuilt from the visible slice (binary search) on every zoom step; speech as density bars, single lines below 30 min; d3-zoom limited to the session; keyboard and live region | starting point for M3-13 |
| `bench.ts`, `Spike.svelte` | benchmarks and shell | throwaway |

## Results (2026-12-11, Chromium 156 in the desktop app's browser pane, 1600×1000, 22 threads)

### Library comparison

Run on the first version of the prototype, where the lanes spanned the whole campaign (the
heaviest case: every event in view), with 10 sessions. Same data, same zoom path (whole campaign
→ 5 minutes inside session 5 and back, 182 steps).
"Work per step" = set the window, make the library render synchronously, force layout; paint is
not included. requestAnimationFrame timings were not usable: the pane was not on screen and the
browser throttled it to ~2.5 fps.

| | SVG + d3-scale/d3-zoom | ECharts 6.1 (tree-shaken, canvas) | vis-timeline 8.6 (standalone) |
|---|---|---|---|
| Library, min / gzip | 63.4 / 21.7 kB | ≈ 545 / 184 kB (estimate: chunk minus component) | ≈ 555 / 160 kB + 3.6 kB CSS (estimate) |
| Prototype chunk, min / gzip | 71.5 / 24.9 kB | 553.9 / 186.8 kB | 563.6 / 162.9 kB |
| First render | 26–53 ms | 210–297 ms | 1.7–2.4 s (13.9 s on one cold run) |
| Work per zoom step, mean / p95 / max | 2.5 / 4.2 / 8.0 ms (game axis 1.3 / 2.8 / 9.9) | 26–28 / 47–86 / 106–136 ms | 90 / 93 / 8463 ms (the level-of-detail switch) |
| Compressed axis | own scale, ticks at local times | value axis, ticks at even `u`, labels in gaps | native `hiddenDates`, labels overlap |
| Level of detail | free (per frame) | swap series data on `datazoom` | DataView filter; adds thousands of DOM nodes |
| Keyboard / screen reader | own keys + live region | none built in (`aria` generates a description only) | none built in |

### The two-level prototype (SVG + d3)

| | First render | Work per step, mean / p95 / max |
|---|---|---|
| Campaign line, a month-wide window sliding over the whole campaign (181 steps) | 20–42 ms | 1.9–3.5 / 3–6 / 9–24 ms |
| Session lanes, whole session → 5 minutes and back (182 steps) | 17–40 ms | 1.6–3.3 / 2.7–5.9 / 4.9–14.7 ms |

Whole spike page (Svelte, data, d3, components): 140 kB, 51.5 kB gzip.

The main app bundle does not change until M3-12 imports the timeline (366 kB / 105 kB gzip today).
