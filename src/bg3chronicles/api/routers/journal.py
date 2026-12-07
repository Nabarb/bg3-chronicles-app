"""The journal of a session (M2-09): what writing it would send and cost, writing it as a job
with the language model of the settings, the drafts, and the prompt package round trip."""

from __future__ import annotations

import os
import sys
from typing import Any

from fastapi import APIRouter
from starlette.concurrency import run_in_threadpool

from bg3chronicles import campaign as campaign_cfg
from bg3chronicles.api.deps import Ctx, campaign_or_409
from bg3chronicles.api.errors import ApiError
from bg3chronicles.api.models import (
    DraftText,
    JobView,
    JournalKind,
    JournalLanguageUpdate,
    JournalPackage,
    JournalPartial,
    JournalRequest,
    JournalStatus,
    SourceReport,
)
from bg3chronicles.api.routers.llm import error as llm_error
from bg3chronicles.api.routers.sessions import _error as session_error
from bg3chronicles.api.routers.sessions import sessions_or_409
from bg3chronicles.i18n import normalize
from bg3chronicles.sessions import SessionError, SessionStore
from bg3chronicles.write import drafts, journal, llm, material

router = APIRouter(tags=["journal"])

_STATUS = {
    "journal_no_package": 404,
    "journal_reply_empty": 422,
    "sources_chronicle_only": 422,
    "sources_no_material": 404,
}


def _journal_error(err: journal.JournalError) -> ApiError:
    return ApiError(_STATUS.get(err.code, 409), err.code, **err.params)


def _campaign(store: SessionStore) -> campaign_cfg.CampaignConfig | None:
    try:
        return campaign_cfg.load(store.root)
    except campaign_cfg.CampaignConfigError as err:
        raise ApiError(422, err.code, **err.params) from err


def _session(ctx: Ctx, session_id: str) -> tuple[SessionStore, dict[str, Any]]:
    store = sessions_or_409(ctx)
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


_sessions: dict[str, str] = {}  # journal job id -> session id


def running(ctx: Ctx, session_id: str) -> bool:
    return any(j.kind == "journal" and j.finished is None and _sessions.get(j.id) == session_id
               for j in ctx.jobs.all())  # fmt: skip


def _status(ctx: Ctx, session_id: str) -> dict[str, Any]:
    store, _ = _session(ctx, session_id)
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
    try:
        m = material.build(store, session_id, cfg)
    except journal.JournalError as err:
        out["plan_error"] = {"code": err.code, "params": err.params}
        return out
    out.update(has_transcript=m.has_transcript, facts=len(m.facts), previous=m.previous is not None)
    provider, model, _ = llm.chosen(ctx.config)
    out["plan"] = journal.plan(m, provider, model, language).to_json()
    return out


@router.get("/sessions/{session_id}/journal", response_model=JournalStatus)
async def status(session_id: str, ctx: Ctx) -> dict[str, Any]:
    """The drafts and what writing both notes now would send and cost (an estimate: the
    tokens are counted from the characters)."""
    return await run_in_threadpool(_status, ctx, session_id)


@router.post("/sessions/{session_id}/journal", response_model=JobView, status_code=202)
async def write(session_id: str, req: JournalRequest, ctx: Ctx) -> dict[str, Any]:
    """Write the chronicle and/or the chapter as a job. A run that can cost money needs
    ``confirmed_cost`` at least as high as the current estimate (409 ``journal_not_confirmed``
    with the estimate otherwise). The prompt package backend has its own endpoints."""
    store, _ = _session(ctx, session_id)
    if running(ctx, session_id):
        raise ApiError(409, "journal_running")
    cfg = _campaign(store)

    def prepare() -> tuple[material.Material, journal.Plan, llm.LLMBackend]:
        m = _material(store, session_id, cfg)
        provider, model, _ = llm.chosen(ctx.config)
        kinds = tuple(k for k in drafts.KINDS if k in req.kinds)
        chronicle = None if "cronaca" in kinds else drafts.latest_text(store, session_id,
                                                                       "cronaca")  # fmt: skip
        if not kinds or ("cronaca" not in kinds and chronicle is None):
            raise ApiError(409, "journal_no_chronicle")
        p = journal.plan(m, provider, model, _language(ctx, cfg), kinds, chronicle)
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
    _sessions[job.id] = session_id
    ctx.jobs.add(job, describe=lambda r: {"drafts": r})
    return ctx.jobs.view(job)


@router.get("/sessions/{session_id}/journal/partial", response_model=JournalPartial | None)
def partial(session_id: str) -> dict[str, Any] | None:
    """What the job writing this session's journal has received so far; null when none
    runs."""
    return journal.partial(session_id)


@router.get("/sessions/{session_id}/drafts/{file}", response_model=DraftText)
def draft(session_id: str, file: str, ctx: Ctx) -> dict[str, Any]:
    store, _ = _session(ctx, session_id)
    try:
        return {"file": file, "text": drafts.read(store, session_id, file)}
    except OSError as err:
        raise ApiError(404, "draft_not_found", file=file) from err


@router.get("/sessions/{session_id}/drafts/{file}/sources", response_model=SourceReport)
def draft_sources(session_id: str, file: str, ctx: Ctx) -> dict[str, Any]:
    """The claims of a chronicle draft and the sources they cite, checked against the material
    of its run (M2-10)."""
    store, _ = _session(ctx, session_id)
    try:
        return journal.report(store, session_id, file).to_json()
    except journal.JournalError as err:
        raise _journal_error(err) from err
    except OSError as err:
        raise ApiError(404, "draft_not_found", file=file) from err


@router.post("/sessions/{session_id}/journal/package", response_model=JournalPackage)
async def write_package(session_id: str, req: JournalKind, ctx: Ctx) -> dict[str, Any]:
    """Write the prompt package of one note into ``drafts/``, to paste into any chat; the
    chapter needs a chronicle first."""
    store, _ = _session(ctx, session_id)
    cfg = _campaign(store)

    def run() -> dict[str, Any]:
        m = _material(store, session_id, cfg)
        ui = journal.language_for(None, normalize(ctx.config.ui_language))
        try:
            return journal.write_package(store, session_id, m, req.kind, _language(ctx, cfg), ui)
        except journal.JournalError as err:
            raise _journal_error(err) from err

    return await run_in_threadpool(run)


@router.post("/sessions/{session_id}/journal/package/open", status_code=204)
def open_package(session_id: str, req: JournalKind, ctx: Ctx) -> None:
    """Show the latest package of ``kind`` in Explorer."""
    store, _ = _session(ctx, session_id)
    folder = journal.latest_package(store, session_id, req.kind)
    if folder is None:
        raise ApiError(404, "journal_no_package", kind=req.kind)
    if sys.platform == "win32":  # pragma: no cover - opens a window
        os.startfile(folder)


@router.post("/sessions/{session_id}/journal/import", response_model=dict[str, Any])
def import_reply(session_id: str, req: JournalKind, ctx: Ctx) -> dict[str, Any]:
    """Save the reply pasted into the latest package of ``kind`` as a new draft."""
    store, _ = _session(ctx, session_id)
    language = _language(ctx, _campaign(store))
    try:
        return journal.import_reply(store, session_id, req.kind, language)
    except journal.JournalError as err:
        raise _journal_error(err) from err


@router.put("/campaign/journal-language", response_model=JournalLanguageUpdate)
def set_language(req: JournalLanguageUpdate, ctx: Ctx) -> dict[str, Any]:
    """The language of the campaign's journal (null: the interface's)."""
    root = campaign_or_409(ctx).root
    try:
        cfg = campaign_cfg.load(root) or campaign_cfg.CampaignConfig(name=root.name)
        cfg.journal_language = req.language
        campaign_cfg.save(cfg, root)
    except campaign_cfg.CampaignConfigError as err:
        raise ApiError(422, err.code, **err.params) from err
    except OSError as err:
        raise ApiError(422, "folder_not_writable", path=str(root), detail=repr(err)) from err
    return {"language": req.language}
