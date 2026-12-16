"""Background jobs: list, inspect, cancel, follow with Server-Sent Events, and a demo job. The
list is one for the whole app (M3-06): each job carries the campaign it works in, and keeps
working there when another campaign is opened."""

from __future__ import annotations

import asyncio
import contextlib
import json
import time
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from bg3chronicles.api.context import AppContext
from bg3chronicles.api.deps import Ctx
from bg3chronicles.api.errors import ApiError
from bg3chronicles.api.models import DemoRequest, JobView
from bg3chronicles.jobs import CancelToken, Job, ProgressFn

router = APIRouter(prefix="/jobs", tags=["jobs"])

TERMINAL = frozenset({"done", "failed", "cancelled"})
# At most this many events per second per stream: a lookup build reports every file.
MIN_INTERVAL_S = 0.05
HEARTBEAT_S = 15.0


def _job(ctx: AppContext, job_id: str) -> Job[Any]:
    job = ctx.jobs.get(job_id)
    if job is None:
        raise ApiError(404, "job_not_found", id=job_id)
    return job


@router.get("", response_model=list[JobView])
def list_jobs(ctx: Ctx) -> list[dict[str, Any]]:
    return [ctx.jobs.view(j) for j in ctx.jobs.all()]


@router.get("/{job_id}", response_model=JobView)
def get_job(job_id: str, ctx: Ctx) -> dict[str, Any]:
    return ctx.jobs.view(_job(ctx, job_id))


@router.post("/{job_id}/cancel", response_model=JobView)
def cancel_job(job_id: str, ctx: Ctx) -> dict[str, Any]:
    job = _job(ctx, job_id)
    job.cancel()
    return ctx.jobs.view(job)


async def job_events(ctx: AppContext, job: Job[Any]) -> AsyncIterator[str]:
    """One ``job`` event with the current view, then one per change (coalesced), until the job
    ends. A quiet job gets the view again every ``HEARTBEAT_S`` to keep the stream alive."""
    loop = asyncio.get_running_loop()
    wake = asyncio.Event()

    def listener(_: Job[Any]) -> None:
        with contextlib.suppress(RuntimeError):  # loop closed: the client went away
            loop.call_soon_threadsafe(wake.set)

    job.subscribe(listener)
    try:
        while True:
            view = ctx.jobs.view(job)
            yield f"event: job\ndata: {json.dumps(view)}\n\n"
            if view["state"] in TERMINAL:
                return
            await asyncio.sleep(MIN_INTERVAL_S)
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(wake.wait(), timeout=HEARTBEAT_S)
            wake.clear()
    finally:
        job.unsubscribe(listener)


@router.get(
    "/{job_id}/events",
    response_class=StreamingResponse,
    responses={200: {"content": {"text/event-stream": {}}, "description": "JobView events"}},
)
def follow_job(job_id: str, ctx: Ctx) -> StreamingResponse:
    job = _job(ctx, job_id)
    return StreamingResponse(
        job_events(ctx, job),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


def demo_body(req: DemoRequest) -> Any:
    def body(report: ProgressFn, token: CancelToken) -> dict[str, Any]:
        report("demo", 0, req.steps)
        for i in range(1, req.steps + 1):
            token.check()
            time.sleep(req.delay_ms / 1000)
            if req.fail_at == i:
                raise RuntimeError("demo failure")
            report("demo", i, req.steps)
        return {"steps": req.steps}

    return body


@router.post("/demo", response_model=JobView, status_code=202)
def start_demo(ctx: Ctx, req: DemoRequest | None = None) -> dict[str, Any]:
    """A fake job that only counts: shows the progress bar end to end (M1-13 acceptance)."""
    req = req or DemoRequest()
    job: Job[dict[str, Any]] = Job("demo", demo_body(req))
    ctx.jobs.add(job, describe=lambda r: r, campaign=req.campaign)
    return ctx.jobs.view(job)
