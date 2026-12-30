"""The campaign's recap (M3-10): where the story stands and what happened last time, for the top of
the Campaign page. Nothing is written.

- ``snapshot``: the newest snapshot of the campaign's playthrough, with its save time, its game
  time and day, the area (the save's ``level``) and whether it has the save's screenshot. Its
  party and its open quests are read by the page from the snapshot's files, as in the snapshot
  view; ``quest_titles`` names them when the snapshot has no texts of its own.
- ``session``: the last session played (by start), with its snapshots before and after.
- ``previously``, "Previously on": from the newest *cronaca* of that session when there is one,
  the titles of the sections of its first part (the chronicle in order, without numbers, times
  and sources); otherwise its key events from the index, salience 3 first, then 2, in time order,
  composed by the page in the user's language. No language model. ``highlights`` are the moments
  the user kept from that session (M4-09), whatever the source.
"""

from __future__ import annotations

import re
from typing import Any

from bg3chronicles import atlas, campaign
from bg3chronicles import events as ev_mod
from bg3chronicles.sessions import SessionStore, highlights, intervals
from bg3chronicles.write import drafts

MAX_ITEMS = 12
MAX_EVENTS = 8
_H2 = re.compile(r"^##\s+(?!#)")
_H3 = re.compile(r"^###\s+(.*)$")
_NUMBER = re.compile(r"^\s*\d+[.)]\s*")  # "3. " or "3) "
_TIMES = re.compile(r"\s*\(\d{1,2}:\d{2}\s*[\u2013-]\s*\d{1,2}:\d{2}\)\s*$")  # "(00:21-00:44)"
_REFS = re.compile(r"\s*\[(?:[LFE]\d+[^\]]*)\]")  # "[L0001, F01]"


def headings(markdown: str) -> list[str]:
    """The ``###`` titles of the first ``##`` part of a cronaca, cleaned, at most 12."""
    out: list[str] = []
    seen_h2 = False
    for line in markdown.splitlines():
        if _H2.match(line):
            if seen_h2:
                break
            seen_h2 = True
            continue
        m = _H3.match(line)
        if seen_h2 and m:
            title = _REFS.sub("", _TIMES.sub("", _NUMBER.sub("", m.group(1)))).strip(" *_")
            if title:
                out.append(title)
    return out[:MAX_ITEMS]


def _last_session(store: SessionStore) -> dict[str, Any] | None:
    sessions = store.sessions()
    if not sessions:
        return None
    return max(sessions, key=lambda s: (atlas._bounds(s)[0], s["number"]))


def recap(store: SessionStore) -> dict[str, Any]:
    entries = store.snapshots.snapshots()
    ours = intervals.ours(entries, campaign.current_run(store.root, entries))
    snapshot = None
    if ours:
        e = ours[-1]
        sid = e["snapshot_id"]
        state = ev_mod._state(store, sid)
        snapshot = {
            "snapshot_id": sid, "save_time": e["save_time"], "label": e.get("session_label"),
            "level": state.get("level"), "game_day": state.get("game_day"),
            "game_time_s": state.get("game_time_s"),
            "has_thumbnail": (store.snapshots.path(sid) / "thumbnail.webp").is_file(),
        }  # fmt: skip

    last = _last_session(store)
    session = None
    previously: dict[str, Any] = {"source": "none", "items": [], "events": [], "draft": None}
    kept: list[dict[str, Any]] = []
    if last is not None:
        full = store.get(last["session_id"])
        session = {
            "session_id": full["session_id"], "number": full["number"],
            "label": full.get("label"), "played_on": full["played_on"],
            "snapshot_before": full.get("snapshot_before"),
            "snapshot_after": full.get("snapshot_after"),
        }  # fmt: skip
        kept = highlights.read(store, full["session_id"])
        text = drafts.latest_text(store, full["session_id"], "cronaca")
        items = headings(text) if text else []
        if items:
            draft = drafts.latest(store, full["session_id"], "cronaca")
            previously = {"source": "cronaca", "items": items, "events": [],
                          "draft": draft and draft["file"]}  # fmt: skip
        else:
            found = ev_mod.query(ev_mod.index(store), session=full["session_id"], min_salience=2)
            found = [e for e in found if not e.get("undone") and e["kind"] != "highlight"]
            key = sorted(found, key=lambda e: (-e["salience"], e["at"]))[:MAX_EVENTS]
            if key:
                previously = {"source": "events", "items": [], "draft": None,
                              "events": sorted(key, key=lambda e: (e["at"], e["id"]))}  # fmt: skip
    previously["highlights"] = [{k: h[k] for k in ("id", "title", "tag", "text")} for h in kept]
    titles = ev_mod.quest_titles(store)
    quests = {e["data"]["quest"] for e in previously["events"] if e["data"].get("quest")}
    if ours:  # and the newest save's quests: its own texts may be missing, an older save's not
        quests |= set(ev_mod._state(store, ours[-1]["snapshot_id"]).get("quests") or {})
    return {"snapshot": snapshot, "session": session, "previously": previously,
            "quest_titles": {q: titles[q] for q in sorted(quests) if titles.get(q)}}  # fmt: skip
