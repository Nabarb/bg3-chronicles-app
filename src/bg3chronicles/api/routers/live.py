"""The sitting being played (M4-02): the reader of the Chronicle log started with the window, and
what a campaign's page shows of it."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from fastapi import APIRouter

from bg3chronicles import campaign as campaign_cfg
from bg3chronicles import library
from bg3chronicles import live as live_mod
from bg3chronicles.api.context import AppContext
from bg3chronicles.api.deps import CampaignScope, Ctx
from bg3chronicles.api.models import LiveView
from bg3chronicles.sessions import SessionStore

log = logging.getLogger(__name__)

router = APIRouter(prefix="/live", tags=["live"])


def _campaign(root: Path) -> campaign_cfg.CampaignConfig | None:
    try:
        return campaign_cfg.load(root)
    except campaign_cfg.CampaignConfigError:
        return None  # the log is read all the same, without players


def grown(ctx: AppContext, tail: live_mod.Tail) -> None:
    """The sitting has new lines: bring the session it was imported into up to date, in
    whichever campaign that is."""
    for entry in ctx.config.campaigns:
        if not Path(entry.path).is_dir():
            continue
        try:
            store = SessionStore.open(ctx.store_for(entry))
            if live_mod.refresh_sessions(store, tail, _campaign(store.root)) is not None:
                return
        except (OSError, ValueError):
            log.exception("live log: campaign %s not updated", entry.id)


def start(ctx: AppContext) -> live_mod.LiveLog:
    """The reader of a real run, started; it lives as long as the app."""
    return live_mod.LiveLog(ctx.chronicle_root, lambda tail: grown(ctx, tail)).start()


@router.get("", response_model=LiveView | None)
def live(ctx: Ctx, scope: CampaignScope) -> dict[str, Any] | None:
    """What the game is writing now, for this campaign: null when nothing was written in the last
    ten minutes, or when the sitting belongs to another campaign of the library."""
    tail = ctx.live.current() if ctx.live else None
    if tail is None:
        return None
    others = [library.snapshots_index(Path(e.path)) for e in ctx.config.campaigns
              if e.id != scope.id]  # fmt: skip
    store = scope.sessions()
    return live_mod.view(store, tail, _campaign(store.root), others)
