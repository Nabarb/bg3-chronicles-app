"""MCP server over stdio (M4-13, ADR-020): :mod:`.mcp_tools` for the AI client the user chose. The
client starts it (``BG3Chronicles.exe mcp``); it opens no port and calls no model."""

from __future__ import annotations

import json
import os
import sys
from io import TextIOWrapper
from pathlib import Path
from typing import Any, TextIO

import anyio
import mcp_types as types
from mcp.server.lowlevel import Server
from mcp.server.stdio import stdio_server

import bg3chronicles
from bg3chronicles import mcp_tools
from bg3chronicles.facts import FactsError
from bg3chronicles.sessions import SessionError
from bg3chronicles.snapshots import SnapshotError


def _stream(fd: int, mode: str) -> TextIO | None:
    try:
        os.fstat(fd)
        return TextIOWrapper(open(fd, mode + "b", closefd=False), encoding="utf-8")
    except OSError:
        return None


def ensure_streams() -> bool:
    """The packaged app is a windowed program: Python may start it without ``sys.stdin`` and
    ``sys.stdout`` even when the client gave it pipes. False when there are none."""
    if sys.stdin is None:
        sys.stdin = _stream(0, "r")
    if sys.stdout is None:
        sys.stdout = _stream(1, "w")
    return sys.stdin is not None and sys.stdout is not None


def command() -> list[str]:
    """How a client starts this server: the packaged program, or this Python from the source."""
    program = [] if getattr(sys, "frozen", False) else ["-m", "bg3chronicles.cli"]
    return [sys.executable, *program, "mcp"]


def build(config_path: Path, root: Path | None = None) -> Server[Any]:
    """The server over :data:`.mcp_tools.TOOLS`. The tools are listed also while the access is
    off: a client asks once, and the refusal of a call says what to turn on."""

    async def list_tools(ctx: Any, params: Any) -> types.ListToolsResult:
        return types.ListToolsResult(
            tools=[
                types.Tool(
                    name=name,
                    description=m.tool.description,
                    input_schema=m.schema,
                    annotations=types.ToolAnnotations(
                        read_only_hint=not m.writes, destructive_hint=False, open_world_hint=False
                    ),
                )
                for name, m in mcp_tools.TOOLS.items()
            ]
        )

    def answer(name: str, args: dict[str, Any] | None) -> tuple[dict[str, Any], bool]:
        try:
            return mcp_tools.call(config_path, root, name, args), False
        except FactsError as err:
            return mcp_tools.refusal(config_path, err), True
        except (SessionError, SnapshotError) as err:
            return mcp_tools.refusal(config_path, FactsError(err.code, **err.params)), True
        except OSError as err:  # without its text, which has a path of this PC
            code = FactsError("mcp_unreadable", detail=type(err).__name__)
            return mcp_tools.refusal(config_path, code), True

    async def call_tool(ctx: Any, params: types.CallToolRequestParams) -> types.CallToolResult:
        found, failed = await anyio.to_thread.run_sync(answer, params.name, params.arguments)
        text = json.dumps(found, ensure_ascii=False)
        return types.CallToolResult(
            content=[types.TextContent(type="text", text=text)], is_error=failed
        )

    return Server(
        "bg3-chronicles",
        version=bg3chronicles.__version__,
        instructions=mcp_tools.INSTRUCTIONS,
        on_list_tools=list_tools,
        on_call_tool=call_tool,
    )


def run(config_path: Path, root: Path | None = None) -> int:
    if not ensure_streams():
        return 2
    server = build(config_path, root)

    async def main() -> None:
        async with stdio_server() as (read, write):
            await server.run(read, write, server.create_initialization_options())

    anyio.run(main)
    return 0
