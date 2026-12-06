"""Write ``src/bg3chronicles/transcribe/engine_lock.py`` from ``uv.lock`` (M2-17, ADR-013).

The transcription engine (faster-whisper and what it needs) is not in the app package: the app
downloads these wheels when the user turns transcription on. This script picks, for every
package faster-whisper needs and the app does not already have, the wheel for CPython 3.12 on
64-bit Windows, with URL, size and SHA-256 from the lock. The packages both need ("shared") stay
in the package, whole, at the version of the lock.

Usage (repo root): ``uv run python scripts/gen_engine_lock.py`` (``--check`` exits 1 when the
file is out of date; a test does the same).
"""

from __future__ import annotations

import hashlib
import sys
import tomllib
from importlib.metadata import packages_distributions
from pathlib import Path

from packaging.markers import Marker
from packaging.tags import compatible_tags, cpython_tags
from packaging.utils import canonicalize_name, parse_wheel_filename

ROOT = Path(__file__).resolve().parent.parent
LOCK = ROOT / "uv.lock"
OUT = ROOT / "src" / "bg3chronicles" / "transcribe" / "engine_lock.py"
APP = "bg3chronicles"
ENGINE = ("faster-whisper",)
# not needed by the engine as the app uses it (local model folders, no Hub downloads)
SKIP = {"hf-xet"}
PYTHON = (3, 12)
PLATFORM = "win_amd64"
ENV = {
    "sys_platform": "win32", "platform_system": "Windows", "os_name": "nt",
    "platform_machine": "AMD64", "python_version": "3.12", "python_full_version": "3.12.0",
    "implementation_name": "cpython", "platform_python_implementation": "CPython", "extra": "",
}  # fmt: skip
TAGS = [
    *cpython_tags(PYTHON, abis=["cp312"], platforms=[PLATFORM]),
    *compatible_tags(PYTHON, "cp312", [PLATFORM]),
]


def packages() -> dict[str, dict]:
    lock = tomllib.loads(LOCK.read_text(encoding="utf-8"))
    return {canonicalize_name(p["name"]): p for p in lock["package"]}


def deps(pkg: dict) -> list[str]:
    out = []
    for d in pkg.get("dependencies", []):
        if "marker" in d and not Marker(d["marker"]).evaluate(ENV):
            continue
        out.append(canonicalize_name(d["name"]))
    return out


def closure(pkgs: dict[str, dict], roots: list[str], prune: set[str]) -> set[str]:
    seen: set[str] = set()
    todo = [r for r in roots if r not in prune]
    while todo:
        name = todo.pop()
        if name in seen or name in prune:
            continue
        seen.add(name)
        todo.extend(deps(pkgs[name]))
    return seen


def wheel(pkg: dict) -> dict:
    best = None
    for w in pkg.get("wheels", []):
        filename = w["url"].rsplit("/", 1)[1]
        tags = parse_wheel_filename(filename)[3]
        rank = min((TAGS.index(t) for t in tags if t in TAGS), default=None)
        if rank is not None and (best is None or rank < best[0]):
            best = (rank, w, filename)
    if best is None:
        sys.exit(f"no wheel for {pkg['name']} {pkg['version']} on cp312 {PLATFORM}")
    _, w, filename = best
    return {
        "name": pkg["name"], "version": pkg["version"], "file": filename, "url": w["url"],
        "size": w["size"], "sha256": w["hash"].removeprefix("sha256:"),
    }  # fmt: skip


def modules(dists: set[str]) -> list[str]:
    """Top-level import names of the given distributions, from the environment."""
    found = {
        mod
        for mod, owners in packages_distributions().items()
        if any(canonicalize_name(o) in dists for o in owners) and not mod.startswith("_")
    }
    names = {canonicalize_name(o) for owners in packages_distributions().values() for o in owners}
    if missing := dists - names:
        sys.exit(f"not installed here, run uv sync: {sorted(missing)}")
    return sorted(found)


def render() -> str:
    pkgs = packages()
    app_roots = [d for d in deps(pkgs[APP]) if d not in ENGINE]
    app = closure(pkgs, app_roots, set())
    needed = closure(pkgs, list(ENGINE), SKIP)
    engine = sorted(needed - app)
    shared = needed & app
    wheels = [wheel(pkgs[n]) for n in engine]
    digest = hashlib.sha256("\n".join(w["sha256"] for w in wheels).encode()).hexdigest()[:12]
    lines = [
        '"""The transcription engine\'s wheels (M2-17, ADR-013): written by',
        "``scripts/gen_engine_lock.py`` from ``uv.lock``, do not edit.",
        '"""',
        "",
        "from bg3chronicles.transcribe.download import Pinned",
        "",
        f'PLATFORM = "cp312-{PLATFORM}"',
        "# changes whenever a wheel changes: the engine folder is engine/<VERSION>",
        f'VERSION = "{digest}"',
        "# name, version, file, (url, size, sha256)",
        "# fmt: off",
        "WHEELS: tuple[tuple[str, str, str, Pinned], ...] = (",
    ]
    for w in wheels:
        lines += [
            f'    ("{w["name"]}", "{w["version"]}", "{w["file"]}", Pinned(',
            f'        "{w["url"]}",',
            f'        {w["size"]}, "{w["sha256"]}",',
            "    )),",
        ]
    lines += [
        ")",
        "# fmt: on",
        "# packages the engine needs that the app already has: packaging/build.py bundles them",
        "# whole, so the engine finds every submodule",
        "SHARED_MODULES = (",
        *(f'    "{m}",' for m in modules(shared)),
        ")",
        "",
    ]
    return "\n".join(lines)


def main() -> None:
    text = render()
    if "--check" in sys.argv:
        current = OUT.read_text(encoding="utf-8") if OUT.is_file() else ""
        if current != text:
            sys.exit(f"{OUT.relative_to(ROOT)} is out of date: run scripts/gen_engine_lock.py")
        return
    OUT.write_bytes(text.encode())
    print(f"wrote {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
