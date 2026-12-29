"""The recap (M3-10): the newest snapshot, the last session, "previously on" from the cronaca or
the key events; the snapshot's screenshot; quest titles from ``state_text.json``."""

from __future__ import annotations

import json
from pathlib import Path

from bg3chronicles import events as E
from bg3chronicles import recap
from bg3chronicles.schemas import DRAFTS_SCHEMA_VERSION
from bg3chronicles.sessions import SessionStore
from bg3chronicles.snapshots import SnapshotStore
from bg3chronicles.write import drafts
from tests.unit.test_api import AUTH, make
from tests.unit.test_events import store as store

CRONACA = """---
tags: [bg3]
---
# Sessione 05 — La crèche

**Data:** 10 dicembre

## Cronaca della sessione

### 1. Ritorno alla crèche (00:00\u201300:09)

- Un punto [L0001, F01]

### 2) **Operazione uovo** [L0112]

### Stato della compagnia a fine sessione

## Bottino e oggetti chiave

### Oggetti di missione
"""


def write_cronaca(store: SessionStore, session_id: str, text: str = CRONACA) -> None:
    folder = drafts.folder(store, session_id)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "cronaca.v001.md").write_text(text, "utf-8")
    index = {"schema_version": DRAFTS_SCHEMA_VERSION,
             "drafts": [{"kind": "cronaca", "version": 1, "file": "cronaca.v001.md"}]}  # fmt: skip
    (folder / drafts.INDEX).write_text(json.dumps(index), "utf-8")


def test_headings() -> None:
    assert recap.headings(CRONACA) == [
        "Ritorno alla crèche",
        "Operazione uovo",
        "Stato della compagnia a fine sessione",
    ]
    assert recap.headings("# Title\n\n### Before any part\n") == []
    many = "## Part\n" + "".join(f"### {i}. Step {i}\n" for i in range(20))
    assert len(recap.headings(many)) == recap.MAX_ITEMS


def test_recap_from_the_events(store: SessionStore) -> None:
    r = recap.recap(store)
    snap = r["snapshot"]
    assert snap["snapshot_id"] == "s05" and snap["game_time_s"] == 40
    assert snap["has_thumbnail"] is False and snap["level"] is None
    s = r["session"]
    assert (s["number"], s["snapshot_before"], s["snapshot_after"]) == (5, "s04", "s05")
    prev = r["previously"]
    assert prev["source"] == "events" and prev["items"] == [] and prev["draft"] is None
    assert prev["events"] and all(e["session_id"] == s["session_id"] for e in prev["events"])
    assert [e["at"] for e in prev["events"]] == sorted(e["at"] for e in prev["events"])
    assert len(prev["events"]) <= recap.MAX_EVENTS and not any(
        e.get("undone") for e in prev["events"]
    )
    assert r["quest_titles"]["Q4"] == "Fourth" and "Q2" in r["quest_titles"]


def test_recap_from_the_cronaca(store: SessionStore) -> None:
    sid = recap.recap(store)["session"]["session_id"]
    write_cronaca(store, sid)
    prev = recap.recap(store)["previously"]
    assert prev["source"] == "cronaca" and prev["draft"] == "cronaca.v001.md"
    assert prev["items"][:2] == ["Ritorno alla crèche", "Operazione uovo"] and prev["events"] == []
    write_cronaca(store, sid, "# Nothing in parts\n")  # no sections: the key events again
    assert recap.recap(store)["previously"]["source"] == "events"


def test_empty_campaign(tmp_path: Path) -> None:
    store = SessionStore.open(SnapshotStore.open(tmp_path / "campaign"))
    r = recap.recap(store)
    assert r["snapshot"] is None and r["session"] is None
    assert r["previously"] == {"source": "none", "items": [], "events": [], "draft": None,
                               "highlights": []}  # fmt: skip
    store.create(number=1, played_on="2026-11-19")  # a session with nothing in it
    assert recap.recap(store)["previously"]["source"] == "none"


def test_quest_titles_from_the_texts(store: SessionStore) -> None:
    texts = {"schema_version": 2, "items": {},
             "quests": {"Q1": {"title": "First", "steps": []}, "Q9": {"title": "%%% EMPTY"},
                        "Q4": {"title": "Fourth, from the texts"}, "Bad": "x"}}  # fmt: skip
    (store.snapshots.path("s04") / "state_text.json").write_text(json.dumps(texts), "utf-8")
    titles = E.quest_titles(store)
    assert titles["Q1"] == "First" and titles["Q4"] == "Fourth, from the texts"
    assert "Q9" not in titles and "Bad" not in titles and titles["Q2"] == "La seconda missione"


def test_api(store: SessionStore, tmp_path: Path) -> None:
    c, _ = make(tmp_path / "app", campaign=store.snapshots)
    r = c.get("/c/recap", headers=AUTH)
    assert r.status_code == 200 and r.json()["snapshot"]["snapshot_id"] == "s05"
    r = c.get("/c/snapshots/s05/thumbnail", headers=AUTH)
    assert r.status_code == 404 and r.json()["error"]["code"] == "thumbnail_not_found"
    (store.snapshots.path("s05") / "thumbnail.webp").write_bytes(b"RIFF....WEBP")
    r = c.get("/c/snapshots/s05/thumbnail", headers=AUTH)
    assert r.status_code == 200 and r.headers["content-type"] == "image/webp"
    assert r.content == b"RIFF....WEBP"
    assert c.get("/c/recap", headers=AUTH).json()["snapshot"]["has_thumbnail"] is True
