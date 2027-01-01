"""The journal of a session (M2-09): what writing it would send and cost, writing it as a job
with the language model of the settings, the drafts, and the prompt package round trip; the
review (M2-11): edited versions, one section rewritten, the facts a draft can cite; the
session's exports (M2-12)."""

from __future__ import annotations

import os
import sys
from typing import Any

from fastapi import APIRouter
from starlette.concurrency import run_in_threadpool

from bg3chronicles import campaign as campaign_cfg
from bg3chronicles.api.deps import AI, CampaignScope, Ctx, Scope
from bg3chronicles.api.errors import ApiError
from bg3chronicles.api.models import (
    Draft,
    DraftEdit,
    DraftKind,
    DraftSection,
    DraftText,
    JobView,
    JournalKind,
    JournalLanguageUpdate,
    JournalPackage,
    JournalPackageRequest,
    JournalPartial,
    JournalPlan,
    JournalPrompt,
    JournalRequest,
    JournalStatus,
    SectionRequest,
    SessionExportResult,
    SessionExports,
    SessionExportWrite,
    SourceReport,
)
from bg3chronicles.api.routers.llm import error as llm_error
from bg3chronicles.api.routers.sessions import _error as session_error
from bg3chronicles.export import ExportError
from bg3chronicles.export import session as session_export
from bg3chronicles.i18n import normalize
from bg3chronicles.sessions import SessionError, SessionStore
from bg3chronicles.write import ai, drafts, journal, llm, material, review, styles

router = APIRouter(tags=["journal"])

_STATUS = {
    "journal_no_package": 404,
    "journal_reply_empty": 422,
    "sources_chronicle_only": 422,
    "sources_no_material": 404,
    "review_empty": 422,
    "review_unchanged": 422,
    "review_section_not_found": 404,
    "review_section_export": 409,
    "review_instruction_too_long": 422,
}


def style_error(err: styles.StyleError) -> ApiError:
    status = {"style_not_found": 404, "styles_unreadable": 409, "style_builtin": 409}
    return ApiError(status.get(err.code, 422), err.code, **err.params)


def _journal_error(err: journal.JournalError | review.ReviewError) -> ApiError:
    return ApiError(_STATUS.get(err.code, 409), err.code, **err.params)


def _style(ctx: Ctx, store: SessionStore, style_id: str | None) -> styles.Style:
    try:
        return ctx.styles.resolve(store.root, style_id)
    except styles.StyleError as err:
        raise style_error(err) from err


def _campaign(store: SessionStore) -> campaign_cfg.CampaignConfig | None:
    try:
        return campaign_cfg.load(store.root)
    except campaign_cfg.CampaignConfigError as err:
        raise ApiError(422, err.code, **err.params) from err


def _session(scope: Scope, session_id: str) -> tuple[SessionStore, dict[str, Any]]:
    store = scope.sessions()
    try:
        return store, store.get(session_id)
    except SessionError as err:
        raise session_error(err) from err


def _language(ctx: Ctx, cfg: campaign_cfg.CampaignConfig | None) -> journal.Language:
    return journal.language_for(cfg, normalize(ctx.config.ui_language))


def _material(store: SessionStore, session_id: str,
              cfg: campaign_cfg.CampaignConfig | None) -> material.Material:  # fmt: skip
    try:
        return material.build(store, session_id, cfg)
    except journal.JournalError as err:
        raise _journal_error(err) from err


def running(ctx: Ctx, scope: Scope, session_id: str) -> bool:
    """A journal job of this session of this campaign is under way (M3-06: by its labels)."""
    return any(j.kind == "journal" and j.finished is None and j.campaign == scope.id
               and j.session == session_id for j in ctx.jobs.all())  # fmt: skip


def _status(ctx: Ctx, scope: Scope, session_id: str, style_id: str | None) -> dict[str, Any]:
    store, _ = _session(scope, session_id)
    cfg = _campaign(store)
    language = _language(ctx, cfg)
    out: dict[str, Any] = {
        "language": language,
        "language_set": bool(cfg and cfg.journal_language),
        "drafts": drafts.index(store, session_id),
        "has_transcript": False,
        "facts": 0,
        "previous": False,
        "plan": None,
        "plan_error": None,
        "packages": {
            k: (str(p) if (p := journal.latest_package(store, session_id, k)) else None)
            for k in drafts.KINDS
        },
    }
    if not ai.enabled(ctx.config):  # only the drafts already written (M4-10)
        return out
    try:
        style = ctx.styles.resolve(store.root, style_id)
        m = material.build(store, session_id, cfg)
    except (journal.JournalError, styles.StyleError) as err:
        out["plan_error"] = {"code": err.code, "params": err.params}
        return out
    out.update(has_transcript=m.has_transcript, facts=len(m.facts), previous=m.previous is not None)
    provider, model, _ = llm.chosen(ctx.config)
    out["plan"] = journal.plan(m, provider, model, language, style=style).to_json()
    return out


@router.get("/sessions/{session_id}/journal", response_model=JournalStatus)
async def status(
    session_id: str, ctx: Ctx, scope: CampaignScope, style: str | None = None
) -> dict[str, Any]:
    """The drafts and what writing both notes now would send and cost (an estimate: the
    tokens are counted from the characters), in ``style`` or else the campaign's. With the AI
    features off (M4-10), the drafts only."""
    return await run_in_threadpool(_status, ctx, scope, session_id, style)


@router.get("/sessions/{session_id}/journal/prompt", response_model=JournalPrompt, dependencies=AI)
async def prompt(
    session_id: str, kind: DraftKind, ctx: Ctx, scope: CampaignScope, style: str | None = None
) -> dict[str, Any]:
    """The whole prompt writing a note would send, to read or copy before spending (M4-11). The
    chapter's has the latest chronicle, which a new one would replace."""
    store, _ = _session(scope, session_id)
    cfg = _campaign(store)

    def run() -> dict[str, Any]:
        chosen = _style(ctx, store, style)
        m = _material(store, session_id, cfg)
        provider, model, _ = llm.chosen(ctx.config)
        chronicle = drafts.latest_text(store, session_id, "cronaca") if kind == "racconto" else None
        return journal.preview(m, provider, model, _language(ctx, cfg), kind, chronicle, chosen)

    return await run_in_threadpool(run)


@router.post(
    "/sessions/{session_id}/journal", response_model=JobView, status_code=202, dependencies=AI
)
async def write(
    session_id: str, req: JournalRequest, ctx: Ctx, scope: CampaignScope
) -> dict[str, Any]:
    """Write the chronicle and/or the chapter as a job. A run that can cost money needs
    ``confirmed_cost`` at least as high as the current estimate (409 ``journal_not_confirmed``
    with the estimate otherwise). The prompt package backend has its own endpoints."""
    store, _ = _session(scope, session_id)
    if running(ctx, scope, session_id):
        raise ApiError(409, "journal_running")
    cfg = _campaign(store)

    def prepare() -> tuple[material.Material, journal.Plan, llm.LLMBackend]:
        style = _style(ctx, store, req.style)
        m = _material(store, session_id, cfg)
        provider, model, _ = llm.chosen(ctx.config)
        kinds = tuple(k for k in drafts.KINDS if k in req.kinds)
        chronicle = None if "cronaca" in kinds else drafts.latest_text(store, session_id,
                                                                       "cronaca")  # fmt: skip
        if not kinds or ("cronaca" not in kinds and chronicle is None):
            raise ApiError(409, "journal_no_chronicle")
        p = journal.plan(m, provider, model, _language(ctx, cfg), kinds, chronicle,
                         style)  # fmt: skip
        cost = p.cost_usd
        if p.needs_confirmation and (
            req.confirmed_cost is None or (cost is not None and req.confirmed_cost < cost)
        ):
            raise ApiError(409, "journal_not_confirmed", cost=cost)
        try:
            return m, p, llm.from_config(ctx.config)
        except llm.LLMError as err:
            raise llm_error(err) from err

    m, p, backend = await run_in_threadpool(prepare)
    job = journal.job(store, session_id, m, p, backend)
    ctx.jobs.add(job, describe=lambda r: {"drafts": r}, campaign=scope.id, session=session_id)
    return ctx.jobs.view(job)


@router.get("/sessions/{session_id}/journal/partial", response_model=JournalPartial | None)
def partial(session_id: str, scope: CampaignScope) -> dict[str, Any] | None:
    """What the job writing this session's journal has received so far; null when none
    runs."""
    return journal.partial(scope.sessions(), session_id)


@router.get("/sessions/{session_id}/drafts/{file}", response_model=DraftText)
def draft(session_id: str, file: str, ctx: Ctx, scope: CampaignScope) -> dict[str, Any]:
    store, _ = _session(scope, session_id)
    try:
        return {"file": file, "text": drafts.read(store, session_id, file)}
    except OSError as err:
        raise ApiError(404, "draft_not_found", file=file) from err


@router.get("/sessions/{session_id}/drafts/{file}/sources", response_model=SourceReport)
def draft_sources(session_id: str, file: str, ctx: Ctx, scope: CampaignScope) -> dict[str, Any]:
    """The claims of a chronicle draft and the sources they cite, checked against the material
    of its run (M2-10)."""
    store, _ = _session(scope, session_id)
    try:
        return journal.report(store, session_id, file).to_json()
    except journal.JournalError as err:
        raise _journal_error(err) from err
    except OSError as err:
        raise ApiError(404, "draft_not_found", file=file) from err


@router.post(
    "/sessions/{session_id}/journal/package", response_model=JournalPackage, dependencies=AI
)
async def write_package(
    session_id: str, req: JournalPackageRequest, ctx: Ctx, scope: CampaignScope
) -> dict[str, Any]:
    """Write the prompt package of one note into ``drafts/``, to paste into any chat; the
    chapter needs a chronicle first."""
    store, _ = _session(scope, session_id)
    cfg = _campaign(store)

    def run() -> dict[str, Any]:
        style = _style(ctx, store, req.style)
        m = _material(store, session_id, cfg)
        ui = journal.language_for(None, normalize(ctx.config.ui_language))
        try:
            return journal.write_package(store, session_id, m, req.kind, _language(ctx, cfg), ui,
                                         style)  # fmt: skip
        except journal.JournalError as err:
            raise _journal_error(err) from err

    return await run_in_threadpool(run)


@router.post("/sessions/{session_id}/journal/package/open", status_code=204, dependencies=AI)
def open_package(session_id: str, req: JournalKind, ctx: Ctx, scope: CampaignScope) -> None:
    """Show the latest package of ``kind`` in Explorer."""
    store, _ = _session(scope, session_id)
    folder = journal.latest_package(store, session_id, req.kind)
    if folder is None:
        raise ApiError(404, "journal_no_package", kind=req.kind)
    if sys.platform == "win32":  # pragma: no cover - opens a window
        os.startfile(folder)


@router.post(
    "/sessions/{session_id}/journal/import", response_model=dict[str, Any], dependencies=AI
)
def import_reply(
    session_id: str, req: JournalKind, ctx: Ctx, scope: CampaignScope
) -> dict[str, Any]:
    """Save the reply pasted into the latest package of ``kind`` as a new draft."""
    store, _ = _session(scope, session_id)
    language = _language(ctx, _campaign(store))
    try:
        return journal.import_reply(store, session_id, req.kind, language)
    except journal.JournalError as err:
        raise _journal_error(err) from err


@router.put("/journal-language", response_model=JournalLanguageUpdate)
def set_language(req: JournalLanguageUpdate, ctx: Ctx, scope: CampaignScope) -> dict[str, Any]:
    """The language of the campaign's journal (null: the interface's)."""
    root = scope.store.root
    try:
        cfg = campaign_cfg.load(root) or campaign_cfg.CampaignConfig(name=root.name)
        cfg.journal_language = req.language
        campaign_cfg.save(cfg, root)
    except campaign_cfg.CampaignConfigError as err:
        raise ApiError(422, err.code, **err.params) from err
    except OSError as err:
        raise ApiError(422, "folder_not_writable", path=str(root), detail=repr(err)) from err
    return {"language": req.language}


# ----------------------------------------------------------------------------- review (M2-11)


def _text(store: SessionStore, session_id: str, file: str) -> str:
    try:
        return drafts.read(store, session_id, file)
    except OSError as err:
        raise ApiError(404, "draft_not_found", file=file) from err


@router.post("/sessions/{session_id}/drafts/{file}/versions", response_model=Draft, status_code=201)
def save_version(
    session_id: str, file: str, req: DraftEdit, ctx: Ctx, scope: CampaignScope
) -> dict[str, Any]:
    """Save the edited text of a draft as the next version of its note; the draft itself is
    never changed. A chronicle's sources are checked again."""
    store, _ = _session(scope, session_id)
    _text(store, session_id, file)
    try:
        return review.save_edit(store, session_id, file, req.text)
    except review.ReviewError as err:
        raise _journal_error(err) from err


@router.get("/sessions/{session_id}/drafts/{file}/sections", response_model=list[DraftSection])
def draft_sections(
    session_id: str, file: str, ctx: Ctx, scope: CampaignScope
) -> list[dict[str, Any]]:
    """The sections of a draft, each of which can be rewritten on its own."""
    store, _ = _session(scope, session_id)
    return [s.to_json() for s in review.sections(_text(store, session_id, file))]


@router.get("/sessions/{session_id}/drafts/{file}/facts", response_model=list[dict[str, Any]])
def draft_facts(session_id: str, file: str, ctx: Ctx, scope: CampaignScope) -> list[dict[str, Any]]:
    """The facts from the saves a draft can cite (``F01``...), from the material of its run."""
    store, _ = _session(scope, session_id)
    try:
        return review.facts(store, session_id, file)
    except FileNotFoundError as err:
        raise ApiError(404, "draft_not_found", file=file) from err


def _section_plan(
    ctx: Ctx, scope: Scope, session_id: str, file: str, index: int, instruction: str | None
) -> tuple[SessionStore, material.Material, journal.Plan]:
    store, _ = _session(scope, session_id)
    note = _text(store, session_id, file)
    cfg = _campaign(store)
    m = _material(store, session_id, cfg)
    try:
        entry = review.entry_of(store, session_id, file)
        kind = entry["kind"]
        chronicle = drafts.latest_text(store, session_id, "cronaca") if kind == "racconto" else None
        provider, model, _ = llm.chosen(ctx.config)
        p = review.plan(m, provider, model, entry["language"], kind, note, index, instruction,
                        chronicle, styles.recorded(entry.get("style")))  # fmt: skip
    except review.ReviewError as err:
        raise _journal_error(err) from err
    except FileNotFoundError as err:
        raise ApiError(404, "draft_not_found", file=file) from err
    return store, m, p


@router.get(
    "/sessions/{session_id}/drafts/{file}/sections/{index}/plan",
    response_model=JournalPlan,
    dependencies=AI,
)
async def section_plan(
    session_id: str,
    file: str,
    index: int,
    ctx: Ctx,
    scope: CampaignScope,
    instruction: str | None = None,
) -> dict[str, Any]:
    """What rewriting one section with the model of the settings sends and the most it can
    cost (409 ``review_section_export`` with the prompt package)."""
    _, _, p = await run_in_threadpool(_section_plan, ctx, scope, session_id, file, index,
                                         instruction)  # fmt: skip
    return p.to_json()


@router.post(
    "/sessions/{session_id}/drafts/{file}/sections/{index}",
    response_model=JobView,
    status_code=202,
    dependencies=AI,
)
async def rewrite_section(
    session_id: str, file: str, index: int, req: SectionRequest, ctx: Ctx, scope: CampaignScope
) -> dict[str, Any]:
    """Rewrite one section of a draft as a job; the result is a new version of the note. A
    paid run needs ``confirmed_cost`` as for the whole journal."""
    if running(ctx, scope, session_id):
        raise ApiError(409, "journal_running")

    def prepare() -> tuple[SessionStore, material.Material, journal.Plan, llm.LLMBackend]:
        store, m, p = _section_plan(ctx, scope, session_id, file, index, req.instruction)
        cost = p.cost_usd
        if p.needs_confirmation and (
            req.confirmed_cost is None or (cost is not None and req.confirmed_cost < cost)
        ):
            raise ApiError(409, "journal_not_confirmed", cost=cost)
        try:
            return store, m, p, llm.from_config(ctx.config)
        except llm.LLMError as err:
            raise llm_error(err) from err

    store, m, p, backend = await run_in_threadpool(prepare)
    job = review.job(store, session_id, file, index, req.instruction, m, p, backend)
    ctx.jobs.add(job, describe=lambda r: {"drafts": [r]}, campaign=scope.id, session=session_id)
    return ctx.jobs.view(job)


# ----------------------------------------------------------------------------- exports (M2-12)

_EXPORT_STATUS = {"export_exists": 409, "draft_not_found": 404, "no_export_dir": 409,
                  "registry_unreadable": 422}  # fmt: skip


def _export_error(err: ExportError) -> ApiError:
    return ApiError(_EXPORT_STATUS.get(err.code, 422), err.code, **err.params)


@router.get("/sessions/{session_id}/export", response_model=SessionExports)
async def exports(
    session_id: str,
    ctx: Ctx,
    scope: CampaignScope,
    cronaca: str | None = None,
    racconto: str | None = None,
) -> dict[str, Any]:
    """Every export of the session with its files and text, and the Discord posts; the
    drafts are the latest unless chosen."""
    store, _ = _session(scope, session_id)
    cfg = _campaign(store)
    language = _language(ctx, cfg)
    picked = {k: v for k, v in (("cronaca", cronaca), ("racconto", racconto)) if v}

    def run() -> dict[str, Any]:
        try:
            built = session_export.build(store, session_id, cfg, language, picked)
            posts = {
                k: session_export.discord_posts(store, session_id, k, picked.get(k))
                for k in drafts.KINDS
                if picked.get(k) or drafts.latest(store, session_id, k)
            }
        except ExportError as err:
            raise _export_error(err) from err
        root = cfg.export_dir if cfg else None
        return {
            "export_dir": root,
            "language": language,
            "drafts": {
                k: picked.get(k) or (drafts.latest(store, session_id, k) or {}).get("file")
                for k in drafts.KINDS
            },
            "items": [
                {
                    "item": ex.item,
                    "available": ex.available,
                    "missing": ex.missing,
                    "files": session_export.targets(root, ex),
                    "preview": ex.preview,
                    "change": ex.change,
                }
                for ex in built.values()
            ],
            "discord": posts,
        }

    return await run_in_threadpool(run)


@router.post("/sessions/{session_id}/export", response_model=SessionExportResult)
async def write_exports(
    session_id: str, req: SessionExportWrite, ctx: Ctx, scope: CampaignScope
) -> dict[str, Any]:
    """Write the chosen exports under the campaign's export folder (409 ``export_exists``
    unless ``overwrite``, ``no_export_dir``; 422 ``export_unavailable``)."""
    store, _ = _session(scope, session_id)
    cfg = _campaign(store)
    language = _language(ctx, cfg)
    picked: dict[str, str] = {k: v for k in drafts.KINDS if (v := getattr(req, k))}

    def run() -> dict[str, Any]:
        try:
            written = session_export.write(store, session_id, cfg, language, list(req.items),
                                           overwrite=req.overwrite, picked=picked)  # fmt: skip
        except ExportError as err:
            raise _export_error(err) from err
        except OSError as err:
            root = cfg.export_dir if cfg else ""
            raise ApiError(422, "folder_not_writable", path=str(root), detail=repr(err)) from err
        return {"written": [str(p) for p in written]}

    return await run_in_threadpool(run)
