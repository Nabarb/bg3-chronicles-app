# legacy

Copia di riferimento degli strumenti usati finora per il diario, presa il 2026-12-03 da `C:\Users\fedba\Hobbies\projects\bg3-chronicles`. Non si modifica: serve per il port (M1-05) e come oracolo nei test golden (stesso input, stesso output).

- `bg3save/`: parser dei salvataggi in puro Python (LSPK, LSF, LSMF/ECS, localizzazione) e costruzione delle tabelle di lookup. Versione del 2026-11-27, verificata sul gioco 4.1.1. Carica zstd e lz4 con ctypes: da sostituire con le wheel (ADR-004). Uso in `bg3save/README.md`.
- `BG3Chronicle/`: logger Lua per lo Script Extender (`Chronicle.lua`, `console_bootstrap.lua`), variante pak in `Mods/`, riepilogo degli eventi in `chronicle_events.py`, piano in `PIANO.md`. Versione del 2026-12-01. Serve in M3.

Non presente qui: le istruzioni della skill `bg3-session-journal` (claude.ai), da portare nei template di M2-09.
