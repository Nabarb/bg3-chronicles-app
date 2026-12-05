"""Markdown export of a snapshot (M1-19): the note "Save state after Session NN" for Obsidian.

The note follows the hand-written one of 27/11/2026: frontmatter, header line with a link to the
session chronicle, mods, the party, notable equipment, what changed since the previous snapshot,
quests in progress and completed, the dialog log with its rolls, approval, notes on the data.
It is rendered from a Jinja template per language (``templates/save_note.<locale>.md.j2``).

Game texts stay out by default: quest step texts are written only with ``include_texts``. Quest
titles and item names are short labels that ``state.json`` already holds (``quest_titles``,
``inventory_names``), so they are always used.

An export writes two files under the campaign's export folder (``campaign.toml``):
``<journal>/<saves>/<date> <note>.md`` and a copy of the snapshot's ``state.json`` in
``<journal>/<data>/<snapshot id>/state.json``; the folder names follow the note's language.
With ``include_portraits`` the party's portraits (M1-28) are copied next to it, in
``portraits/``, and shown above the party table through relative links.
"""

from __future__ import annotations

import datetime
import json
import os
import posixpath
import re
import shutil
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import quote

import jinja2

from bg3chronicles.campaign import CampaignConfig
from bg3chronicles.diff import semantic_diff
from bg3chronicles.i18n import Locale, format_date, format_number, t
from bg3chronicles.migrations import upgrade_state_text
from bg3chronicles.save import PORTRAITS_INDEX
from bg3chronicles.snapshots import SnapshotStore

TEMPLATES = Path(__file__).resolve().parent / "templates"
COMPLETED = "CompletedQuests"
HIDDEN = "HIDDEN_"  # bookkeeping quests the journal never shows
TIMES = "\u00d7"  # multiplication sign before a count
# item id prefixes of common loot, consumables and junk: left out of "notable equipment"
COMMON_ITEMS = ("OBJ_", "ALCH_", "CONS_", "LOOT_", "SCL_", "Toy_")


class ExportError(ValueError):
    """An export that cannot be done; ``code`` and ``params`` in the API's error format."""

    def __init__(self, code: str, **params: Any) -> None:
        super().__init__(code, params)
        self.code = code
        self.params = params


@dataclass
class Rendered:
    markdown: str
    note: str  # relative to the export folder, "/" separated
    data: str
    # portraits to copy: (file in the snapshot folder, destination in the export folder)
    portraits: list[tuple[str, str]] = field(default_factory=list)


# ----------------------------------------------------------------------------- paths


def session_label(meta: dict[str, Any]) -> str:
    return str(meta.get("session_label") or meta.get("save_name") or meta.get("snapshot_id") or "")


def session_number(label: str) -> int | None:
    m = re.search(r"(\d+)\s*$", label)
    return int(m.group(1)) if m else None


def local_save_time(meta: dict[str, Any]) -> datetime.datetime | None:
    """The save time in this computer's time zone (snapshots keep UTC)."""
    raw = meta.get("save_time")
    if not raw:
        return None
    return datetime.datetime.fromisoformat(str(raw).replace("Z", "+00:00")).astimezone()


def note_paths(meta: dict[str, Any], locale: Locale) -> tuple[str, str]:
    """Where an export of this snapshot writes, relative to the export folder."""
    journal = t("export_folder_journal", locale)
    when = local_save_time(meta)
    prefix = f"{when:%Y-%m-%d} " if when else ""
    name = t("export_save_note", locale, session=session_label(meta))
    note = f"{journal}/{t('export_folder_saves', locale)}/{prefix}{_safe_name(name)}.md"
    data = f"{journal}/{t('export_folder_data', locale)}/{meta.get('snapshot_id')}/state.json"
    return note, data


def _safe_name(name: str) -> str:
    """A file name Windows accepts: reserved characters become spaces."""
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', " ", name).strip(" .") or "note"


def find_chronicle(export_dir: str | None, label: str, skip: str) -> str | None:
    """The name of a note in the export folder whose name contains the session label (the
    chronicle of that session), for the link in the header; None if there is none."""
    if not export_dir or not label or not Path(export_dir).is_dir():
        return None
    want = label.casefold()
    found = sorted(
        p.stem
        for p in Path(export_dir).rglob("*.md")
        if want in p.stem.casefold() and skip.casefold() not in p.stem.casefold()
    )
    return found[0] if found else None


# ----------------------------------------------------------------------------- context


def _cell(value: Any) -> str:
    """Text safe inside a Markdown table cell."""
    return str(value if value is not None else "—").replace("|", "\\|").replace("\n", " ")


def _pretty(internal: str | None) -> str:
    return (internal or "—").replace("_", " ")


def _title(qid: str, state: dict[str, Any], texts: dict[str, Any] | None) -> str | None:
    title = ((texts or {}).get("quests") or {}).get(qid, {}).get("title")
    title = title or (state.get("quest_titles") or {}).get(qid)
    return title if title and not str(title).startswith("%%%") else None


def _step_text(qid: str, step: str, texts: dict[str, Any] | None) -> str | None:
    steps = ((texts or {}).get("quests") or {}).get(qid, {}).get("steps") or []
    return next((s.get("text") for s in steps if s.get("id") == step), None)


def _classes(sheet: dict[str, Any] | None, member: dict[str, Any]) -> str:
    rows = (sheet or {}).get("classes") or []
    if rows:
        return " / ".join(
            f"{c.get('cls') or '?'} {c.get('level') or ''}".strip()
            + (f" ({c['sub']})" if c.get("sub") else "")
            for c in rows
        )
    sub = member.get("sub")
    return f"{member.get('cls') or '?'}" + (f" ({sub})" if sub else "")


def _skill(roll: dict[str, Any], locale: Locale) -> str:
    skill, ability = roll.get("skill"), roll.get("ability")
    if isinstance(skill, str) and skill != "check":
        key = f"skill_{skill.lower()}"
        text = t(key, locale)
        name = skill if text == key else text
    elif isinstance(ability, str) and ability != "None":
        key = f"ability_{ability.lower()}"
        text = t(key, locale)
        name = ability if text == key else text
    else:
        name = "?"
    success = roll.get("success")
    mark = {True: " ✓", False: " ✗"}.get(success, "") if isinstance(success, bool) else ""
    return f"{name}{' P' if roll.get('passive') else ''}{mark}"


def _item(item_id: str, names: dict[str, str]) -> str:
    name = names.get(item_id)
    return name if name and name != item_id else f"`{item_id}`"


def _sheet(member: dict[str, Any], sheets: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The ECS sheet of a ``state.json`` party member: by name, by origin (companions have no
    name in ``party``), then by first class."""
    for key in ("name", "origin"):
        found = next((s for s in sheets if member.get(key) and s.get("name") == member[key]), None)
        if found:
            return found
    return next(
        (s for s in sheets if ((s.get("classes") or [{}])[0]).get("cls") == member.get("cls")),
        None,
    )


def _party(
    state: dict[str, Any], cfg: CampaignConfig | None, locale: Locale
) -> tuple[list[dict[str, Any]], set[str]]:
    sheets = list((state.get("ecs") or {}).get("party") or [])
    chars = {c.template: c for c in cfg.characters} if cfg else {}
    rows, templates = [], set()
    for m in state.get("party") or []:
        sheet = _sheet(m, sheets)
        template = (sheet or {}).get("template")
        if template:
            templates.add(template)
        configured = chars.get(template) if template else None
        # the legacy extraction writes "<player> (compagno)" for a companion
        raw = str(m.get("player") or "")
        player = re.sub(r"\s*\(.*\)$", "", raw).strip(" ?")
        guided = "(" in raw
        if configured:
            player = configured.player or player
            guided = configured.kind != "player"
        if player and guided:
            player = t("export_guided_by", locale, player=player)
        rows.append(
            {
                "name": (configured.name if configured else None)
                or m.get("name")
                or (sheet or {}).get("name")
                or m.get("origin")
                or "?",
                "player": player or "—",
                "classes": _classes(sheet, m),
                "race": _pretty(m.get("race")),
                "level": (sheet or {}).get("level") or m.get("level"),
                "xp": format_number(xp, locale)
                if isinstance(xp := (sheet or {}).get("xp") or m.get("xp"), int)
                else "—",
                "owner": m.get("cls"),
                "template": template,
            }
        )
    return rows, templates


def _camp(
    state: dict[str, Any], cfg: CampaignConfig | None, party: set[str], names: set[str]
) -> list[dict[str, str]]:
    if cfg:
        return [
            {"name": c.name, "kind": c.kind, "player": c.player or ""}
            for c in cfg.characters
            if c.kind != "player" and c.template not in party
        ]
    return [
        {"name": a["companion"], "kind": "companion", "player": ""}
        for a in (state.get("ecs") or {}).get("approval") or []
        if a.get("companion") and a["companion"] not in names
    ]


def _equipment(
    state: dict[str, Any], party: list[dict[str, Any]], names: dict[str, str]
) -> list[dict[str, Any]]:
    out = []
    inventory = state.get("inventory") or {}
    for p in party:
        items = inventory.get(p["owner"]) or []
        notable = Counter(i for i in items if not i.startswith(COMMON_ITEMS))
        listed = sorted(
            (_item(i, names) + (f" {TIMES}{n}" if n > 1 else "") for i, n in notable.items()),
            key=lambda s: s.strip("`").casefold(),
        )
        out.append(
            {"name": p["name"], "items": listed, "others": len(items) - sum(notable.values())}
        )
    return out


def _rolls(state: dict[str, Any], locale: Locale) -> list[dict[str, Any]]:
    dialogs = [d for d in state.get("dialogs") or [] if d.get("rolls")]
    dialogs.sort(key=lambda d: (d.get("day") or 0, d.get("t") or 0))
    rows = []
    for d in dialogs:
        who = list(dict.fromkeys(r.get("who") or "?" for r in d["rolls"]))
        rows.append(
            {
                "day": d.get("day") if d.get("day") is not None else "—",
                "dialog": _cell(d.get("speaker") or d.get("file")),
                "who": _cell(", ".join(who)),
                "rolls": _cell(", ".join(_skill(r, locale) for r in d["rolls"])),
            }
        )
    return rows


def _shown(quest: dict[str, Any]) -> bool:
    return not str(quest["id"]).startswith(HIDDEN)


def _quest(quest: dict[str, Any]) -> str:
    title = quest.get("title")
    return title if title and not str(title).startswith("%%%") else f"`{quest['id']}`"


def same_run(
    before: tuple[dict[str, Any], dict[str, Any]], after: tuple[dict[str, Any], dict[str, Any]]
) -> bool:
    """Whether the earlier snapshot can be from the same playthrough as the later one: same
    Honour Mode setting and no less play time. A campaign folder may hold saves of other runs."""
    (b_meta, b_state), (a_meta, a_state) = before, after
    return bool(b_meta.get("honour")) == bool(a_meta.get("honour")) and (
        b_state.get("game_time_s") or 0
    ) <= (a_state.get("game_time_s") or 0)


def _changes(
    diff: dict[str, Any], party: list[dict[str, Any]], names: dict[str, str]
) -> dict[str, Any]:
    owners = {p["owner"]: p["name"] for p in party}
    added: dict[str, list[str]] = {}
    for e in diff["inventory"]["added"]:
        if e["item"].startswith(COMMON_ITEMS):
            continue
        label = _item(e["item"], names) + (f" {TIMES}{e['count']}" if e["count"] > 1 else "")
        added.setdefault(owners.get(e["owner"]) or e["owner"], []).append(label)
    rolls = [r for d in diff["dialogs"] for r in d["rolls"]]
    return {
        "completed": [_quest(q) for q in diff["quests"]["completed"] if _shown(q)],
        "new": [_quest(q) for q in diff["quests"]["new"] if _shown(q)],
        "levels": [
            {"name": m["name"], **m["changes"]["level"]}
            for m in diff["party"]["changed"]
            if "level" in m["changes"]
        ],
        "joined": [m["name"] for m in diff["party"]["joined"]],
        "left": [m["name"] for m in diff["party"]["left"]],
        "approval": diff["approval"],
        "items": sorted(added.items()),
        "deaths": [d["name"] or d["internal"] for d in diff["deaths"]],
        "days": diff["calendar"]["days_passed"]["delta"],
        "rolls": len(rolls),
        "rolls_passed": sum(1 for r in rolls if r.get("success") is True),
    }


def build_context(
    *,
    meta: dict[str, Any],
    state: dict[str, Any],
    texts: dict[str, Any] | None,
    previous: tuple[dict[str, Any], dict[str, Any], dict[str, Any] | None] | None,
    cfg: CampaignConfig | None,
    locale: Locale,
    include_texts: bool,
    chronicle: str | None,
    today: datetime.date | None = None,
    portraits: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Everything the template shows. ``previous`` is (meta, state, texts) of the snapshot saved
    before this one, for "what changed"; ``portraits`` the party's images (name, link)."""
    names: dict[str, str] = (texts or {}).get("items") or {}
    party, templates = _party(state, cfg, locale)
    label = session_label(meta)
    when = local_save_time(meta)
    places = [d for d in state.get("dialogs") or [] if d.get("place")]
    places.sort(key=lambda d: (d.get("day") or 0, d.get("t") or 0))
    quests = state.get("quests") or {}
    active = []
    for qid, q in quests.items():
        if q.get("category") == COMPLETED or q.get("disabled") is True or qid.startswith(HIDDEN):
            continue
        last = (q.get("steps") or [None])[-1]
        active.append(
            {
                "id": qid,
                "title": _title(qid, state, texts),
                "step": last,
                "text": _step_text(qid, last, texts) if include_texts and last else None,
            }
        )
    active.sort(key=lambda q: (q["title"] is None, (q["title"] or q["id"]).casefold()))
    completed = sorted(
        (_title(qid, state, texts) or f"`{qid}`" for qid, q in quests.items()
         if q.get("category") == COMPLETED),
        key=lambda s: s.strip("`").casefold(),
    )  # fmt: skip
    changes = None
    if previous:
        p_meta, p_state, p_texts = previous
        diff = semantic_diff(p_state, state, texts, p_texts)
        changes = {"since": session_label(p_meta), **_changes(diff, party, names)}
    ecs = state.get("ecs") or {}
    difficulty = state.get("difficulty")
    return {
        "label": label,
        "number": session_number(label),
        "save_name": meta.get("save_name") or "",
        "date": format_date(when.date(), locale, "long") if when else "—",
        "time": f"{when:%H:%M}" if when else "",
        "stamp": f"{when:%Y-%m-%d %H:%M}" if when else "",
        "level": state.get("level") or "—",
        "region": places[-1]["place"] if places else None,
        "game_day": state.get("game_day"),
        "hours": round((state.get("game_time_s") or 0) / 3600),
        "version": state.get("game_version") or "—",
        "difficulty": ", ".join(difficulty) if isinstance(difficulty, list) else difficulty,
        "honour": bool(meta.get("honour")),
        "leader": state.get("leader") or "—",
        "mods": state.get("mods") or [],
        "chronicle": chronicle,
        "party": party,
        "camp": _camp(state, cfg, templates, {p["name"] for p in party}),
        "equipment": _equipment(state, party, names),
        "changes": changes,
        "active": active,
        "completed": completed,
        "rolls": _rolls(state, locale),
        "approval": [
            {"companion": a.get("companion") or "?", "towards": a.get("towards") or {}}
            for a in ecs.get("approval") or []
        ],
        "flags": len(state.get("flags_true") or []),
        "flags_unresolved": state.get("flags_unresolved") or 0,
        "dialogs": len(state.get("dialogs") or []),
        "include_texts": include_texts,
        "has_texts": texts is not None,
        "portraits": portraits or [],
        "snapshot_id": meta.get("snapshot_id"),
        "today": format_date(today or datetime.date.today(), locale, "long"),
    }


# ----------------------------------------------------------------------------- render, write


def _env() -> jinja2.Environment:
    env = jinja2.Environment(
        loader=jinja2.FileSystemLoader(TEMPLATES),
        autoescape=False,  # Markdown, not HTML
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
        undefined=jinja2.StrictUndefined,
    )
    env.filters["cell"] = _cell
    env.filters["signed"] = lambda n: "—" if n is None else (f"+{n}" if n > 0 else str(n))
    return env


def render(context: dict[str, Any], locale: Locale) -> str:
    text = _env().get_template(f"save_note.{locale}.md.j2").render(**context)
    return re.sub(r"\n{3,}", "\n\n", text)


def _read(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def render_note(
    store: SnapshotStore,
    snapshot_id: str,
    cfg: CampaignConfig | None,
    locale: Locale,
    include_texts: bool = False,
    today: datetime.date | None = None,
    include_portraits: bool = False,
) -> Rendered:
    """The note of one snapshot and where it would be written."""
    entries = store.snapshots()
    index = next((i for i, e in enumerate(entries) if e["snapshot_id"] == snapshot_id), None)
    if index is None:
        raise ExportError("snapshot_not_found", id=snapshot_id)
    folder = store.path(snapshot_id)
    meta = store.meta(snapshot_id)
    state = _read(folder / "state.json")
    if state is None:
        raise ExportError("snapshot_not_extracted", id=snapshot_id)
    texts = _read(folder / "state_text.json")
    texts = upgrade_state_text(texts) if texts is not None else None
    previous = None
    if index > 0:
        prev_id = entries[index - 1]["snapshot_id"]
        p_state = _read(store.path(prev_id) / "state.json")
        if p_state is not None and same_run((store.meta(prev_id), p_state), (meta, state)):
            p_texts = _read(store.path(prev_id) / "state_text.json")
            p_texts = upgrade_state_text(p_texts) if p_texts is not None else None
            previous = (store.meta(prev_id), p_state, p_texts)
    note, data = note_paths(meta, locale)
    chronicle = find_chronicle(
        cfg.export_dir if cfg else None, session_label(meta), t("export_folder_saves", locale)
    )
    shown, copies = (
        _portraits(folder, state, cfg, locale, note, data) if include_portraits else ([], [])
    )
    context = build_context(
        meta=meta,
        state=state,
        texts=texts,
        previous=previous,
        cfg=cfg,
        locale=locale,
        include_texts=include_texts,
        chronicle=chronicle,
        today=today,
        portraits=shown,
    )
    return Rendered(render(context, locale), note, data, copies)


def _portraits(
    folder: Path,
    state: dict[str, Any],
    cfg: CampaignConfig | None,
    locale: Locale,
    note: str,
    data: str,
) -> tuple[list[dict[str, str]], list[tuple[str, str]]]:
    """The party's portraits in party order, by template, else by name: what the note shows
    (name, link relative to the note) and the files to copy next to the ``state.json`` copy."""
    index = _read(folder / PORTRAITS_INDEX) or {}
    images = [p for p in index.get("portraits") or [] if (folder / str(p.get("file"))).is_file()]
    shown: list[dict[str, str]] = []
    copies: list[tuple[str, str]] = []
    for row in _party(state, cfg, locale)[0]:
        by_template = (p for p in images if row["template"] and p["template"] == row["template"])
        by_name = (p for p in images if p.get("name") == row["name"])
        found = next(by_template, None) or next(by_name, None)
        if not found or found["file"] in (c[0] for c in copies):
            continue
        dest = posixpath.join(posixpath.dirname(data), found["file"])
        link = posixpath.relpath(dest, posixpath.dirname(note))
        shown.append({"name": row["name"], "link": quote(link)})
        copies.append((found["file"], dest))
    return shown, copies


def write_note(
    store: SnapshotStore,
    snapshot_id: str,
    cfg: CampaignConfig | None,
    locale: Locale,
    include_texts: bool = False,
    overwrite: bool = False,
    include_portraits: bool = False,
) -> dict[str, Path]:
    """Write the note and the copy of ``state.json`` (and of the portraits) under the export
    folder."""
    if not cfg or not cfg.export_dir:
        raise ExportError("no_export_dir")
    rendered = render_note(
        store, snapshot_id, cfg, locale, include_texts, include_portraits=include_portraits
    )
    root = Path(cfg.export_dir)
    note, data = root / rendered.note, root / rendered.data
    existing = [str(p) for p in (note, data) if p.exists()]
    if existing and not overwrite:
        raise ExportError("export_exists", path=existing[0])
    for path in (note, data):
        path.parent.mkdir(parents=True, exist_ok=True)
    tmp = note.with_name(note.name + ".tmp")
    tmp.write_bytes(rendered.markdown.encode("utf-8"))
    os.replace(tmp, note)
    shutil.copyfile(store.path(snapshot_id) / "state.json", data)
    for src, dest in rendered.portraits:
        (root / dest).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(store.path(snapshot_id) / src, root / dest)
    return {"note": note, "data": data}
