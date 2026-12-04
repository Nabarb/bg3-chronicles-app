"""The committed OpenAPI schema (source of the frontend's typed client) matches the API."""

from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def test_committed_schema_is_current() -> None:
    spec = importlib.util.spec_from_file_location("gen_api", ROOT / "scripts" / "gen_api.py")
    assert spec and spec.loader
    gen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gen)
    committed = gen.TARGET.read_text(encoding="utf-8")
    assert committed == gen.schema_text(), (
        "run: uv run python scripts/gen_api.py, then npm run gen:api"
    )
