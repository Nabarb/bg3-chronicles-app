"""The highlights the model proposes with the chronicle (M4-09).

The chronicle's prompt asks for three to five moments after the note, in the same reply::

    <highlights>
    [{"title": "...", "tag": "funny", "text": "...", "sources": ["L0123", "F07"]}]
    </highlights>

:func:`split` takes them out of the reply, so the draft is the note alone; :func:`check` keeps
those that cite the material, like the chronicle's sources (M2-10): a moment without ids, or with
one the material does not have, was at least partly made up and is dropped. Its time is the one of
the first line it cites, else of the first fact that has one: a moment with no time has no place on
the timeline and is dropped too.

What is left are **proposals**, kept in the drafts index with the chronicle they came with. They
become highlights (:mod:`..sessions.highlights`) only when the user accepts them.
"""

from __future__ import annotations

import json
import re
from typing import Any

from bg3chronicles.sessions import SessionError, SessionStore, highlights, intervals, timeline
from bg3chronicles.sessions.highlights import HighlightError, Tag
from bg3chronicles.write import drafts, sources

MOST = 5
_BLOCK = re.compile(r"\s*(?:```\w*\s*)?<highlights>(.*?)(?:</highlights>\s*(?:```)?|\Z)", re.DOTALL)
_ID = re.compile(r"\b[LFE]\d+\b")


def split(reply: str) -> tuple[str, list[dict[str, Any]]]:
    """The note and the moments of a reply. The moments are read one by one: a reply cut short
    or with a mistake in one of them still gives the others."""
    found = _BLOCK.search(reply)
    if found is None:
        return reply, []
    note = (reply[: found.start()] + reply[found.end() :]).rstrip()
    body, moments, at = found.group(1), [], 0
    decoder = json.JSONDecoder()
    while (at := body.find("{", at)) >= 0:
        try:
            value, at = decoder.raw_decode(body, at)
        except ValueError:
            at += 1
            continue
        if isinstance(value, dict):
            moments.append(value)
    return note, moments


def times(store: SessionStore, session_id: str, material: dict[str, Any]) -> dict[Any, str]:
    """When each transcript line, fact and row of the log happened, by :func:`.sources.key`, in
    UTC."""
    facts = material.get("facts") or []
    dialogs = {(f.get("file"), f.get("t")): f["id"] for f in facts if f["kind"] == "dialog"}
    out: dict[Any, str] = {}
    try:
        events = timeline.build(store, session_id)["events"]
    except SessionError:  # no recording: the log's facts have their own time
        events = []
    for e in events:
        source = e["source"]
        ref = source.get("transcript") or dialogs.get((source.get("dialog"), source.get("t")))
        if ref:
            out[sources.key(ref)] = e["at"]
    for f in facts:
        when = intervals.parse(f["t"]) if f["kind"] == "combat" and f.get("t") else None
        if when:
            out[sources.key(f["id"])] = intervals.iso_ms(when)
    out |= {sources.key(r["id"]): r["at"] for r in material.get("log") or []}
    return out


def check(moments: list[dict[str, Any]], material: dict[str, Any],
          when: dict[Any, str]) -> list[dict[str, Any]]:  # fmt: skip
    """The moments worth proposing, at most :data:`MOST`, numbered from 1."""
    lines, facts = sources.material_ids(material)
    known = {sources.key(i) for i in [*lines, *facts]}
    out: list[dict[str, Any]] = []
    for m in moments:
        title, tag = str(m.get("title") or "").strip(), str(m.get("tag") or "").strip().lower()
        refs = list(dict.fromkeys(_ID.findall(json.dumps(m.get("sources")))))
        real = all(sources.key(r) in known for r in refs)
        # the lines before the facts: they are the moment itself
        timed = [when[k] for r in sorted(refs, key=lambda r: r[0] != "L")
                 if (k := sources.key(r)) in when]  # fmt: skip
        if not title or tag not in highlights.TAGS or not real or not timed:
            continue
        out.append({"n": len(out) + 1, "title": title[: highlights.MAX_TITLE], "tag": tag,
                    "text": str(m.get("text") or "").strip()[: highlights.MAX_TEXT],
                    "refs": refs, "at": timed[0]})  # fmt: skip
    return out[:MOST]


def extract(store: SessionStore, session_id: str, reply: str,
            material: dict[str, Any] | None) -> tuple[str, dict[str, Any]]:  # fmt: skip
    """The note of a chronicle's reply, and the field its proposals take in the drafts index."""
    note, moments = split(reply)
    if not moments or material is None:
        return note, {}
    when = times(store, session_id, material)
    found = check(moments, material, when)
    return note, {"highlights": found} if found else {}


def proposals(store: SessionStore, session_id: str) -> list[dict[str, Any]]:
    """The proposals of the latest chronicle that has some, still to be judged: not accepted,
    not dismissed, and not a moment already kept from an earlier chronicle."""
    entry = next((d for d in reversed(drafts.index(store, session_id)) if d.get("highlights")),
                 None)  # fmt: skip
    if entry is None:
        return []
    data = highlights.load(store, session_id)
    taken = {h["proposal"] for h in data["highlights"]} | set(data["dismissed"])
    kept = {_first_line(h["refs"]) for h in data["highlights"]} - {None}
    out = []
    for m in entry["highlights"]:
        p = {**m, "id": f"{entry['file']}#{m['n']}", "draft": entry["file"]}
        if p["id"] not in taken and _first_line(p["refs"]) not in kept:
            out.append(p)
    return out


def _first_line(refs: list[str]) -> tuple[str, int] | None:
    return next((sources.key(r) for r in refs if r.startswith("L")), None)


def _proposal(store: SessionStore, session_id: str, proposal_id: str) -> dict[str, Any]:
    for p in proposals(store, session_id):
        if p["id"] == proposal_id:
            return p
    raise HighlightError("highlight_proposal_not_found", id=proposal_id)


def accept(store: SessionStore, session_id: str, proposal_id: str, *, title: str | None = None,
           tag: Tag | None = None, text: str | None = None) -> dict[str, Any]:  # fmt: skip
    """Keep a proposal, with the user's words where they changed it."""
    p = _proposal(store, session_id, proposal_id)
    return highlights.add(store, session_id, at=p["at"], proposal=p, tag=tag or p["tag"],
                          title=p["title"] if title is None else title,
                          text=p["text"] if text is None else text)  # fmt: skip


def dismiss(store: SessionStore, session_id: str, proposal_id: str) -> None:
    highlights.dismiss(store, session_id, _proposal(store, session_id, proposal_id)["id"])
