"""Write the API's OpenAPI schema to ``frontend/openapi.json``.

The typed client comes from it: ``cd frontend && uv run npm run gen:api`` rewrites
``src/lib/api/schema.d.ts``. ``tests/unit/test_openapi.py`` fails when the committed schema is
stale, and the frontend CI job fails when ``schema.d.ts`` does not match the schema.

Usage (repo root): ``uv run python scripts/gen_api.py``
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TARGET = ROOT / "frontend" / "openapi.json"


def schema_text() -> str:
    from bg3chronicles.api import AppContext, create_app

    app = create_app(AppContext(token="-", dev=True))
    return json.dumps(app.openapi(), indent=2, ensure_ascii=False, sort_keys=True) + "\n"


def main() -> None:
    TARGET.write_text(schema_text(), encoding="utf-8", newline="\n")
    print(TARGET.relative_to(ROOT), file=sys.stderr)


if __name__ == "__main__":
    main()
