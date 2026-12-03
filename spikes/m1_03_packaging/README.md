# M1-03 · Spike packaging (PyInstaller + pywebview + FastAPI + zstd/lz4)

Throwaway code that closes ADR-002 and ADR-004. The real app shell starts in M1-13.

- `app.py`: FastAPI on `127.0.0.1` (random port, bearer token generated at start and passed to
  the page in the URL fragment), static Vite build mounted at `/`, pywebview window (WebView2).
  `/api/spike/decompress` decompresses a zstd and an lz4 block with the `zstandard` and `lz4`
  wheels and checks the SHA-256.
- `web-src/`: Svelte 5 + Vite + TypeScript page that calls the API and reports back.
- `build.py`: `npm run build` then PyInstaller `--onedir --windowed`.

```powershell
. .\scripts\dev.ps1
uv run --group packaging python spikes/m1_03_packaging/build.py
.\build\spike\dist\bg3c-spike\bg3c-spike.exe --selftest $env:TEMP\spike.json
```

## Results (2026-12-03, Windows 11 Home, WebView2 158, Python 3.12.16, PyInstaller 6.22.3)

| Measure | Value |
|---|---|
| One-folder size | 40.9 MB, 197 files from the dev env; 37.3 MB, 122 files from a `--no-dev` env (as in CI) |
| PyInstaller build time | 60 s |
| Server ready (from Python start) | 0.8 s warm, 1.4 s cold |
| Page loaded and `/api/health` called | 2.9 s warm, 4.2 s cold |
| Process wall time incl. window close | 7.3 s warm, 9.7 s cold |
| Request without token | 401 |
| zstd and lz4 blocks | decompressed, hashes match |

Run with a stripped environment (`PATH` = Windows folders only, no Python variables).
Not run: Windows Sandbox, not available on Windows 11 Home. The clean-machine check runs on the
CI runner instead: `.github/workflows/release.yml` (M1-02) builds from a `--no-dev` env with
`build.py --skip-web` and runs `--selftest` on a fresh `windows-latest` VM; M1-20 repeats it
for the installer.

Findings for M1-13/M1-20:
- `uvicorn.Config(log_config=None)` is required in a windowed build (`sys.stdout` is `None`).
- About 2.2 s of start-up is WebView2 initialisation through pythonnet; show a splash or keep it.
- Runtime prerequisites outside the bundle: WebView2 Evergreen (preinstalled on Windows 11,
  the installer should bootstrap it on Windows 10) and .NET Framework 4.7.2+ for pythonnet
  (built into Windows 10 1803+ and 11).
