"""Transcription settings and models (M2-03, ADR-012): which Whisper model, device and audio
language; which models are on this PC; download a model ahead of the first transcription. The
engine itself is downloaded when the user turns transcription on, and can be removed (M2-17,
ADR-013)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter
from starlette.concurrency import run_in_threadpool

from bg3chronicles.api.deps import Ctx
from bg3chronicles.api.errors import ApiError
from bg3chronicles.api.models import (
    JobView,
    TranscriptionSettingsUpdate,
    TranscriptionStatus,
)
from bg3chronicles.jobs import CancelToken, Job, ProgressFn
from bg3chronicles.transcribe import models, runtime

router = APIRouter(prefix="/transcription", tags=["transcription"])


def settings(ctx: Ctx) -> dict[str, Any]:
    cfg = ctx.config
    return {
        "model": cfg.transcription_model if cfg.transcription_model in models.MODELS
        else models.DEFAULT_MODEL,
        "device": cfg.transcription_device or "auto",
        "language": cfg.audio_language,
    }  # fmt: skip


def running(ctx: Ctx) -> bool:
    """A transcription or a download is under way: only one at a time (memory, GPU)."""
    kinds = ("transcript", "model", "engine")
    return any(j.kind in kinds and j.finished is None for j in ctx.jobs.all())


@router.get("", response_model=TranscriptionStatus)
async def status(ctx: Ctx) -> dict[str, Any]:
    root = ctx.data_root
    ready = await run_in_threadpool(runtime.ready, root)
    gpus = await run_in_threadpool(ctx.gpus) if ready else 0
    return {
        "settings": settings(ctx),
        "engine": {
            "ready": ready, "installed": runtime.installed(root), "size": runtime.size(),
            "restart_needed": bool(runtime.pending(root)),
        },
        "models": [
            {"name": m.name, "size": m.size,
             "installed": models.model_installed(m.name, ctx.data_root),
             "gpu_only": m.gpu_only, "default": m.name == models.DEFAULT_MODEL}
            for m in models.MODELS.values()
        ],
        "gpus": gpus,
        "cublas_installed": models.cublas_installed(ctx.data_root),
        "cublas_size": models.CUBLAS.size,
    }  # fmt: skip


@router.put("/settings", response_model=TranscriptionStatus)
async def update_settings(req: TranscriptionSettingsUpdate, ctx: Ctx) -> dict[str, Any]:
    cfg = ctx.config
    sent = req.model_fields_set
    if "model" in sent:
        if req.model is not None and req.model not in models.MODELS:
            raise ApiError(422, "unknown_model", model=req.model)
        cfg.transcription_model = req.model
    if "device" in sent:
        cfg.transcription_device = None if req.device in (None, "auto") else req.device
    if "language" in sent:
        cfg.audio_language = req.language
    ctx.save_config()
    return await status(ctx)


@router.post("/engine", response_model=JobView, status_code=202)
def enable(ctx: Ctx) -> dict[str, Any]:
    """Turn transcription on (job ``engine``): download the engine, cuBLAS when an NVIDIA GPU
    will be used, and the chosen model."""
    if running(ctx):
        raise ApiError(409, "transcription_running")
    root, chosen = ctx.data_root, settings(ctx)

    def body(report: ProgressFn, token: CancelToken) -> dict[str, Any]:
        return runtime.enable(root, chosen["model"], chosen["device"], report, token,
                              gpus=ctx.gpus)  # fmt: skip

    job = Job("engine", body)
    ctx.jobs.add(job, describe=lambda r: r)
    return ctx.jobs.view(job)


@router.delete("/engine", response_model=TranscriptionStatus)
async def remove(ctx: Ctx) -> dict[str, Any]:
    """Remove the engine, the models and cuBLAS; files in use go when the app restarts."""
    if running(ctx):
        raise ApiError(409, "transcription_running")
    ctx.unload()
    await run_in_threadpool(runtime.remove, ctx.data_root)
    return await status(ctx)


@router.post("/models/{name}", response_model=JobView, status_code=202)
def download_model(name: str, ctx: Ctx) -> dict[str, Any]:
    """Download a model now (job ``model``), so the first transcription starts at once."""
    if name not in models.MODELS:
        raise ApiError(404, "unknown_model", model=name)
    if running(ctx):
        raise ApiError(409, "transcription_running")
    root = ctx.data_root

    def body(report: ProgressFn, token: CancelToken) -> dict[str, Any]:
        folder = models.download_model(name, root, report, token)
        return {"model": name, "path": str(folder)}

    job = Job("model", body)
    ctx.jobs.add(job, describe=lambda r: r)
    return ctx.jobs.view(job)
