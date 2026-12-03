# BG3 Chronicles

Desktop app for Windows that reads Baldur's Gate 3 saves (read-only), keeps snapshots, shows what
changed between them and, in later milestones, writes a session journal from Discord recordings.

Status: early development (milestone M1, "Save Insight"). Not affiliated with Larian Studios or
Wizards of the Coast.

## Development

See `CLAUDE.md` for commands. In short (PowerShell, from the repository root):

```powershell
. .\scripts\dev.ps1          # dot-source: puts the repo-local uv on PATH for this shell
uv sync
uv run pytest
```

License: MIT.
