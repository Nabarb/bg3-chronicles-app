# Contributing

BG3 Chronicles is a Windows desktop app (Python, FastAPI, Svelte, pywebview). The code lives in
`src/bg3chronicles` (core and API) and `frontend` (Svelte page); `legacy/` is reference only.

## Local tools
Nothing is installed system-wide: `uv`, a managed Python 3.12 and the uv cache live in `.tools/`
(ignored by git); Node.js and npm come from the `nodejs-wheel` dev dependency in `.venv`
(`uv run node`, `uv run npm`).

Before running commands, in every shell: `. .\scripts\dev.ps1` (PowerShell) or
`source scripts/dev.sh` (Git Bash). The script creates `.tools/` if missing, puts `uv` on `PATH`
and keeps uv's Python installs and npm's cache inside the repository.

## Commands
- Setup: `uv sync` · Tests: `uv run pytest` · Lint: `uv run ruff check . && uv run ruff format --check .`
- Types: `uv run mypy src/bg3chronicles`
- Synthetic golden tests: `tests/synth` builds an invented save; `tests/fixtures/golden/synthetic-*`
  are the expected outputs. Regenerate with
  `BG3C_UPDATE_GOLDEN=1 uv run pytest tests/golden/test_synthetic_save.py`, and say in the commit
  why the output changed.
- Frontend: `cd frontend && uv run npm ci && uv run npm run dev` (Vite on 5173, `/api` proxied to
  127.0.0.1:8765) · `uv run npm run check` · `uv run npm run build` writes
  `src/bg3chronicles/web/` (ignored by git).
- Typed API client: after any change to models or routes, `uv run python scripts/gen_api.py`
  (writes `frontend/openapi.json`) and `cd frontend && uv run npm run gen:api` (writes
  `src/lib/api/schema.d.ts`). A test and CI fail when they are stale.
- Transcription engine (ADR-013): faster-whisper and av are dev dependencies, not in the app
  package. After a `uv.lock` change that touches them, `uv run python scripts/gen_engine_lock.py`
  (writes `src/bg3chronicles/transcribe/engine_lock.py`, checked by a test).
- App in development: `uv run bg3c gui --dev` (API on 8765, window on the Vite server) ·
  `uv run bg3c gui --selftest report.json` opens the window, checks page, SSE and token, writes
  the report and exits.
- Build: `uv run --group packaging python packaging/build.py` (`--skip-web` reuses the built
  page, `--installer` also builds the Inno Setup installer). A build like the release one comes
  from an environment without dev dependencies:
  `UV_PROJECT_ENVIRONMENT=build/venv-rel uv run --no-dev --group packaging python packaging/build.py --skip-web`,
  then `BG3Chronicles.exe engine install --engine-only`.
- CLI without the GUI: `uv run bg3c --help`.
- Texts (ADR-009): the GUI uses Paraglide JS with `frontend/messages/{en,it}.json`; Python uses
  `src/bg3chronicles/i18n/{en,it}.json`. `uv run python scripts/check_i18n.py` (also run by
  pytest) reports keys or placeholders that differ between languages and literal text in
  `.svelte` files.
- CI: `.github/workflows/ci.yml` (Windows and Linux: ruff, mypy, pytest, frontend build);
  `release.yml` on `v*` tags (and on PRs touching `packaging/`) builds, installs, self-tests and
  uninstalls the app.

## Tests on real data
Tests marked `private` read real saves, game files or recordings from folders named by
environment variables (`BG3C_PRIVATE_FIXTURES`, `BG3C_PRIVATE_GAMEDATA`, `BG3C_GAME_DATA`,
`BG3C_PRIVATE_SAVES`, `BG3C_PRIVATE_CRAIG`, `BG3C_WHISPER_ROOT`, `BG3C_CHECK_LOCAL_INSTALL`) and
are skipped without them.

## Rules
- The core (`src/bg3chronicles`) never imports the API (`api/`) or the frontend.
- Every JSON artefact has `schema_version`; changing a schema needs a migration and a test.
- Saves, the game installation and campaign material are read only: copy first, work on the copy.
- Never commit `.lsv`, `.pak`, lookup tables, transcripts, audio or game texts. Real fixtures only
  through the environment variables above.
- Golden tests are not updated without saying in the commit why the output changed.
- Every visible text (GUI, CLI, errors, exports) goes through the `en` and `it` catalogs; add the
  key to both files in the same commit. English is the reference language of the keys.
- Commits and PRs cite the task ID, e.g. `M1-05: port the parser into the package`.
