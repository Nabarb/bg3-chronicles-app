"""The highlights (M4-09): the moments proposed with a chronicle, checked like its sources; those
the user keeps or writes, on the timeline whatever is rebuilt; the recap and the next prompt."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from bg3chronicles import atlas, events, recap
from bg3chronicles.jobs import CancelToken
from bg3chronicles.sessions import SessionStore, highlights, timeline
from bg3chronicles.write import drafts, journal, material, moments, package, review
from bg3chronicles.write.llm import Prompt, Reply
from tests.unit import test_journal as TJ
from tests.unit.test_api import AUTH, make
from tests.unit.test_chronicle import rec, write_sitting

NOTE = "# Session 04\n\n## The session\n\n- They met. [L0001]"


def moment(title: str, *sources: str, tag: str = "funny", text: str = "It happened.") -> dict:  # type: ignore[type-arg]
    return {"title": title, "tag": tag, "text": text, "sources": list(sources)}


def reply(*found: dict[str, Any], note: str = NOTE) -> str:
    return f"{note}\n\n<highlights>\n{json.dumps(list(found))}\n</highlights>\n"


class Backend(TJ.FakeBackend):
    def __init__(self, *replies: str) -> None:
        super().__init__()
        self.replies = list(replies)

    def write(self, prompt: Prompt, on_text: Any, token: CancelToken) -> Reply:
        self.prompts.append(prompt)
        text = self.replies.pop(0)
        on_text(text)
        return Reply(text, self.model, 1_000, 200, truncated=False, seconds=1.0)


def write(store: SessionStore, sid: str, *found: dict[str, Any]) -> dict[str, Any]:
    m = material.build(store, sid, None)
    p = journal.plan(m, "anthropic", "claude-opus-5-5", "en", ("cronaca",))
    return journal.run(store, sid, m, p, Backend(reply(*found)))[0]


# --------------------------------------------------------------------------- the reply


def test_split() -> None:
    assert moments.split(NOTE) == (NOTE, [])
    a, b = moment("A", "L0001"), moment("B {odd}", "F01")
    assert moments.split(reply(a, b)) == (NOTE, [a, b])
    fenced = f"{NOTE}\n\n```json\n<highlights>\n{json.dumps([a])}\n</highlights>\n```\n"
    assert moments.split(fenced) == (NOTE, [a])
    # a mistake in one, and a reply cut short in the last: the others are still there
    broken = f'{NOTE}\n<highlights>[{{"title": bad}}, {json.dumps(b)}, {{"title": "cut'
    assert moments.split(broken) == (NOTE, [b])
    assert moments.split(f"{NOTE}\n<highlights>\nnone\n</highlights>") == (NOTE, [])


def test_check() -> None:
    """Only moments with a title, a known tag, an id of the material and a time."""
    data = {"lines": ["L0001", "L0002"], "facts": [{"id": "F01"}, {"id": "F02"}]}
    when = {("L", 1): "t1", ("L", 2): "t2", ("F", 1): "f1"}
    got = moments.check([
        moment("made up", "L0009"),
        moment("partly made up", "L0001", "L0009"),
        moment("no source"),
        moment("", "L0001"),
        moment("odd tag", "L0001", tag="sad"),
        moment("no time", "F02"),
        {"title": "no fields"},
        moment("fact", "F01", tag=" EPIC "),
        moment("line first", "F01", "L2", "L0001", "L2"),
    ], data, when)  # fmt: skip
    assert got == [
        {"n": 1, "title": "fact", "tag": "epic", "text": "It happened.", "refs": ["F01"],
         "at": "f1"},
        {"n": 2, "title": "line first", "tag": "funny", "text": "It happened.",
         "refs": ["F01", "L2", "L0001"], "at": "t2"},
    ]  # fmt: skip
    assert len(moments.check([moment(str(i), "L0001") for i in range(9)], data, when)) == 5


def test_proposed_with_the_chronicle(tmp_path: Path) -> None:
    store, sid = TJ.session(tmp_path)
    m = material.build(store, sid, None)
    backend = Backend(
        reply(moment("First words", "L0002"), moment("Nothing", "L9999")), "# Chapter"
    )
    p = journal.plan(m, "anthropic", "claude-opus-5-5", "en")
    entry, chapter = journal.run(store, sid, m, p, backend)
    assert "<highlights>" in backend.prompts[0].system
    # the note is the note: not in the draft, its sources or the chapter's prompt
    assert drafts.read(store, sid, entry["file"]) == NOTE + "\n"
    assert entry["sources"]["claims"] == 1 and "highlights" not in chapter
    assert "First words" not in backend.prompts[1].user
    (found,) = moments.proposals(store, sid)
    line = next(e for e in timeline.build(store, sid)["events"]
                if e["source"].get("transcript") == "L0002")  # fmt: skip
    assert found["at"] == line["at"] and found["id"] == "cronaca.v001.md#1"
    assert highlights.read(store, sid) == []  # nothing is kept without the user
    # one section written again does not ask for moments
    cfg = review.prompt(m, "anthropic", "en", "cronaca", NOTE, 0, None, None)
    assert "<highlights>" not in cfg.system


def test_partial_shows_the_note_alone(tmp_path: Path) -> None:
    store, sid = TJ.session(tmp_path)
    m = material.build(store, sid, None)
    seen: list[str] = []

    def on_text(step: str, text: str) -> None:
        now = journal.partial(store, sid)
        assert now is not None
        seen.append(now["text"])

    p = journal.plan(m, "anthropic", "claude-opus-5-5", "en", ("cronaca",))
    journal.run(store, sid, m, p, Backend(reply(moment("A", "L0001"))), on_text=on_text)
    assert [s.strip() for s in seen] == [NOTE]


def test_from_the_prompt_package(tmp_path: Path) -> None:
    store, sid = TJ.session(tmp_path)
    m = material.build(store, sid, None)
    pkg = journal.write_package(store, sid, m, "cronaca", "it", "it")
    text = reply(moment("Un inizio", "L0001"))
    (Path(pkg["folder"]) / package.REPLY).write_text(text, "utf-8")
    entry = journal.import_reply(store, sid, "cronaca", "it")
    assert drafts.read(store, sid, entry["file"]) == NOTE + "\n"
    assert [p["title"] for p in moments.proposals(store, sid)] == ["Un inizio"]


def test_times_without_a_recording(tmp_path: Path) -> None:
    """The fights of the log have their own time; other facts have none."""
    store, _ = TJ.session(tmp_path)
    bare = store.create(number=9, played_on="2026-12-20")["session_id"]
    found = {"facts": [{"id": "F01", "kind": "combat", "t": "2026-12-20T21:00:00.000Z"},
                       {"id": "F02", "kind": "level_up"}],
             "log": [{"id": "E001", "at": "2026-12-20T21:00:05.000Z"}]}  # fmt: skip
    assert moments.times(store, bare, found) == {
        ("F", 1): "2026-12-20T21:00:00.000Z", ("E", 1): "2026-12-20T21:00:05.000Z",
    }  # fmt: skip
    assert moments.extract(store, bare, reply(moment("A", "F01")), None) == (NOTE, {})


# --------------------------------------------------------------------------- what the user keeps


def test_kept_ones_outlive_everything(tmp_path: Path) -> None:
    store, sid = TJ.session(tmp_path)
    write(store, sid, moment("One", "L0001"), moment("Two", "L0002", tag="epic"),
          moment("Three", "L0003"))  # fmt: skip
    one, two, three = moments.proposals(store, sid)
    kept = moments.accept(store, sid, one["id"], title="  My  words ", tag="fail")
    assert (kept["title"], kept["tag"], kept["text"]) == ("My words", "fail", "It happened.")
    assert (kept["origin"], kept["refs"], kept["at"]) == ("llm", ["L0001"], one["at"])
    moments.dismiss(store, sid, two["id"])
    assert [p["id"] for p in moments.proposals(store, sid)] == [three["id"]]
    with pytest.raises(highlights.HighlightError, match="highlight_proposal_not_found"):
        moments.accept(store, sid, two["id"])
    hand = highlights.add(store, sid, title="By hand", tag="drama", text="", at=three["at"])
    assert hand["origin"] == "manual" and hand["refs"] == []

    file = highlights.path(store, sid)
    before = file.read_bytes()
    assert json.loads(before)["schema_version"] == 1

    def on_timeline() -> list[tuple[str, int, str]]:
        found = events.query(events.index(store), kinds=["highlight"])
        assert all(e["session_id"] == sid and e["time_quality"] == "exact" for e in found)
        return [(e["data"]["title"], e["salience"], e["data"]["tag"]) for e in found]

    expected = [("My words", 3, "fail"), ("By hand", 3, "drama")]
    assert on_timeline() == expected
    events.rebuild(store)
    # the chronicle again: the moment already kept is not proposed twice
    write(store, sid, moment("One again", "L0001"), moment("New", "L0004"))
    assert on_timeline() == expected and file.read_bytes() == before
    assert [p["title"] for p in moments.proposals(store, sid)] == ["New"]
    lanes = [e for e in atlas.lanes(store, sid)["events"] if e["kind"] == "highlight"]
    assert [e["data"]["title"] for e in lanes] == ["My words", "By hand"]
    # changed and removed, the index follows
    highlights.update(store, sid, hand["id"], title="Better", tag="epic", text="So.")
    highlights.remove(store, sid, kept["id"])
    assert on_timeline() == [("Better", 3, "epic")]
    with pytest.raises(highlights.HighlightError, match="highlight_not_found"):
        highlights.remove(store, sid, kept["id"])
    with pytest.raises(highlights.HighlightError, match="highlight_not_found"):
        highlights.update(store, sid, "x", title="a", tag="epic", text="")


@pytest.mark.parametrize("text", ['{"schema_version": 99}', "not json", "[]"])
def test_a_file_it_cannot_read_is_never_written_over(tmp_path: Path, text: str) -> None:
    store, sid = TJ.session(tmp_path)
    file = highlights.path(store, sid)
    file.write_text(text, "utf-8")
    with pytest.raises(highlights.HighlightError, match="highlights_unreadable"):
        highlights.add(store, sid, title="A", tag="epic", text="", at="2026-12-03T21:00:00Z")
    assert highlights.read(store, sid) == [] and file.read_text("utf-8") == text
    c, _ = make(tmp_path, campaign=store.snapshots)
    got = c.get(f"/c/sessions/{sid}/highlights", headers=AUTH)
    assert got.status_code == 409 and got.json()["error"]["code"] == "highlights_unreadable"


def test_recap_and_next_prompt(tmp_path: Path) -> None:
    store, sid = TJ.session(tmp_path)
    highlights.add(store, sid, title="The pike", tag="epic", text="It came back.",
                   at="2026-12-03T21:00:00Z")  # fmt: skip
    prev = recap.recap(store)["previously"]
    assert [(h["title"], h["tag"]) for h in prev["highlights"]] == [("The pike", "epic")]
    assert all(e["kind"] != "highlight" for e in prev["events"])  # not told twice
    m = material.build(store, sid, None)
    assert m.previous_highlights == []
    assert material.previous_session(store, {"number": 99}) == sid
    m.previous_highlights = highlights.read(store, sid)
    for lang in journal.LANGUAGES:
        for step in ("cronaca", "racconto"):
            user = journal.render(step, lang, m, chronicle="x").user  # type: ignore[arg-type]
            assert "- **The pike** (epic): It came back." in user


# --------------------------------------------------------------------------- API


def test_api(tmp_path: Path) -> None:
    store, sid = TJ.session(tmp_path)
    write(store, sid, moment("One", "L0001"), moment("Two", "L0002"))
    c, _ = make(tmp_path, campaign=store.snapshots)
    url = f"/c/sessions/{sid}/highlights"
    got = c.get(url, headers=AUTH).json()
    assert got["highlights"] == [] and [p["title"] for p in got["proposals"]] == ["One", "Two"]
    assert got["start"] == store.get(sid)["recording"]["start_time"]
    one, two = (p["id"] for p in got["proposals"])
    words = {"title": "Uno", "tag": "epic", "text": ""}
    kept = c.post(f"{url}/accept", json={"proposal": one, **words}, headers=AUTH)
    assert kept.status_code == 201 and (kept.json()["title"], kept.json()["text"]) == ("Uno", "")
    assert c.post(f"{url}/dismiss", json={"proposal": two}, headers=AUTH).status_code == 204
    again = c.post(f"{url}/dismiss", json={"proposal": two}, headers=AUTH)
    assert again.json()["error"]["code"] == "highlight_proposal_not_found"
    assert c.post(f"{url}/accept", json={"proposal": two, **words}, headers=AUTH).status_code == 404

    hand = c.post(url, json={**words, "at": "2026-12-03T21:00:00Z"}, headers=AUTH)
    assert hand.status_code == 201 and hand.json()["origin"] == "manual"
    edited = c.put(f"{url}/{hand.json()['id']}", json={**words, "title": "Due"}, headers=AUTH)
    assert edited.json()["title"] == "Due"
    assert c.delete(f"{url}/{hand.json()['id']}", headers=AUTH).status_code == 204
    assert c.delete(f"{url}/{hand.json()['id']}", headers=AUTH).status_code == 404
    assert c.put(f"{url}/x", json=words, headers=AUTH).status_code == 404
    bad = c.post(url, json={**words, "at": "yesterday"}, headers=AUTH)
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "highlight_bad_time"
    blank = c.post(url, json={**words, "title": " ", "at": "2026-12-03T21:00:00Z"}, headers=AUTH)
    assert blank.json()["error"]["code"] == "highlight_no_title"
    assert c.post(url, json={**words, "tag": "sad", "at": "x"}, headers=AUTH).status_code == 422
    assert c.get("/c/sessions/nope/highlights", headers=AUTH).status_code == 404
    timeline_ = c.get("/c/events/timeline", headers=AUTH).json()
    assert [e["data"]["title"] for e in timeline_["events"] if e["kind"] == "highlight"] == ["Uno"]


def test_a_fight_can_be_a_moment(tmp_path: Path) -> None:
    from bg3chronicles.sessions import chronicle as C
    from tests.unit.test_combats import GHOUL, NAB

    store, sid = TJ.session(tmp_path)
    start = store.get(sid)["recording"]["start_time"]
    day, clock = start[:10], start[11:16]
    name = day.replace("-", "") + "210000"
    write_sitting(tmp_path / "logs", name, [
        rec(0, f"{day} {clock}:30", "session_start", version="0.4.0"),
        rec(1, f"{day} {clock}:31", "combat_start", combat="a"),
        rec(2, f"{day} {clock}:32", "kill", by=NAB, target=GHOUL),
    ])  # fmt: skip
    C.import_logs(store, sid, tmp_path / "logs", [name])
    fight = next(f for f in material.build(store, sid, None).facts if f["kind"] == "combat")
    write(store, sid, moment("The ghoul", fight["id"], tag="epic"))
    (p,) = moments.proposals(store, sid)
    assert p["at"] == fight["t"]
