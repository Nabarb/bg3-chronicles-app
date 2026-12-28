"""Capture of the Honour Mode slot (M3-03, ADR-018): the service started with the window, and its
status. Every verified copy becomes a ``capture`` job in the campaign that follows its playthrough,
so the shared jobs panel shows it with the campaign's name; the copy is imported like a save from
the browser, with ``origin: capture``, or ``capture_log`` when the log announced it (M4-03)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from bg3chronicles import library
from bg3chronicles.api.context import AppContext
from bg3chronicles.api.deps import Ctx
from bg3chronicles.api.models import CaptureStatus
from bg3chronicles.api.routers.snapshots import describer, extraction_inputs
from bg3chronicles.capture import CaptureService, Staged, pick_campaign
from bg3chronicles.jobs import Job
from bg3chronicles.save import read_summary

router = APIRouter(prefix="/capture", tags=["capture"])


def deliver(ctx: AppContext, staged: Staged) -> dict[str, Any]:
    """Import a verified copy into its campaign as a background job, which deletes the staging
    folder when it ends. ``unassigned`` (and the copy deleted) when no campaign takes it."""
    run_id = read_summary(staged.lsv).run_id
    for known in ctx.config.campaigns:  # playthroughs as their folders say now
        library.refresh(known)
    current = ctx.config.current if ctx.campaign is not None else None
    entry = pick_campaign(ctx.config.campaigns, run_id, current)
    if entry is None:
        staged.discard()
        return {"status": "unassigned", "detail": run_id}
    store = ctx.store_for(entry)
    inputs = extraction_inputs(ctx)

    def body(report: Any, token: Any) -> Any:
        try:
            return store.import_save(staged.lsv, progress=report, cancel=token,
                                     origin="capture_log" if staged.marked else "capture",
                                     **inputs)  # fmt: skip
        finally:
            staged.discard()

    job: Job[Any] = Job("capture", body)
    ctx.jobs.add(job, describe=describer(store), campaign=entry.id)
    return {"status": "importing", "campaign": entry.id, "job": job.id}


def start(ctx: AppContext) -> CaptureService:
    """The capture of a real run, started; it lives as long as the app."""

    def marker() -> float | None:
        return ctx.live.save_marker() if ctx.live else None  # the log, when there is one (M4-02)

    return CaptureService(ctx.savegames, lambda staged: deliver(ctx, staged), marker=marker).start()


def _event(ctx: AppContext, event: dict[str, Any]) -> dict[str, Any]:
    """An event with the outcome of its job once known (``imported``, ``duplicate``, ``error``)."""
    out = {k: event.get(k) for k in ("at", "slot", "status", "campaign", "job", "detail")}
    job = ctx.jobs.get(event["job"]) if event.get("job") else None
    if job is not None and job.state == "done" and job.result is not None:
        out["status"] = job.result.status
        out["snapshot_id"] = job.result.meta.get("snapshot_id")
    elif job is not None and job.state in ("failed", "cancelled"):
        out["status"], out["detail"] = "error", job.error
    return out


@router.get("", response_model=CaptureStatus)
def status(ctx: Ctx) -> dict[str, Any]:
    """Whether the capture runs, the slots it watches and its last outcomes."""
    service = ctx.capture
    folder = ctx.savegames()
    return {
        "running": bool(service and service.running),
        "savegames_dir": str(folder) if folder else None,
        "slots": service.watching if service else [],
        "events": [_event(ctx, e) for e in list(service.events)] if service else [],
    }
