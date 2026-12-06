# BG3 Chronicles

App desktop Windows (Python + FastAPI + Svelte + pywebview) che estrae lo stato dei salvataggi di Baldur's Gate 3, li confronta tra snapshot e, nelle milestone successive, genera il diario di sessione dalle registrazioni Discord.

## Piano e stato
Vault Obsidian: `C:\Users\fedba\Documents\obsidian\Gaming and Handhelds\BG3\BG3 Chronicles App\`.
Leggi prima: `01 Visione e scope.md`, `02 Architettura.md`, `03 Piano delle milestone.md`, `05 Decisioni (ADR).md`, `08 Definition of Ready e of Done.md`, `Kanban.md`.
Aggiorna Kanban, diario e ADR seguendo `07 Handoff per Claude Code.md`. La Kanban è l'unica fonte di verità sullo stato delle task.
Mockup della GUI: https://claude.ai/artifact/TdfNWAdqW4Z31cFEGSyWAm

## Strumenti locali
Nulla è installato nel sistema: `uv`, Python 3.12 gestito e la cache di uv stanno in `.tools/` (ignorata da git), Node.js e npm arrivano dalla dipendenza dev `nodejs-wheel` nel `.venv` (`uv run node`, `uv run npm`).
Prima dei comandi, in ogni shell: `. .\scripts\dev.ps1` (PowerShell) o `source scripts/dev.sh` (Git Bash). Lo script crea `.tools/` se manca, mette `uv` nel PATH e imposta `UV_PYTHON_INSTALL_DIR`, `UV_PYTHON_BIN_DIR` e la cache di npm dentro il repo. Senza lo script uv e npm scrivono in `%LOCALAPPDATA%\uv`, `%LOCALAPPDATA%\npm-cache` e `~\.local\bin`: da evitare.

## Comandi (dopo M1-01)
- Setup: `uv sync` · Test: `uv run pytest` · Lint: `uv run ruff check . && uv run ruff format --check .`
- Tipi: `uv run mypy src/bg3chronicles`
- Golden sintetici: `tests/synth` costruisce un salvataggio inventato; `tests/fixtures/golden/synthetic-*` sono gli output attesi. Si rigenerano con `BG3C_UPDATE_GOLDEN=1 uv run pytest tests/golden/test_synthetic_save.py`, spiegando nel commit perché l'output cambia.
- Frontend: `cd frontend && uv run npm ci && uv run npm run dev` (Vite su 5173, proxy di `/api` verso 127.0.0.1:8765) · `uv run npm run check` · `uv run npm run build` scrive in `src/bg3chronicles/web/` (ignorata da git).
- Motore di trascrizione (M2-17, ADR-013): faster-whisper e av sono nel gruppo `dev`, non nel pacchetto. Dopo ogni modifica a `uv.lock` che li tocca, `uv run python scripts/gen_engine_lock.py` (scrive `src/bg3chronicles/transcribe/engine_lock.py`, controllato da un test). Una build locale come quella di rilascio va fatta da un ambiente senza dev: `UV_PROJECT_ENVIRONMENT=build/venv-rel uv run --no-dev --group packaging python packaging/build.py --skip-web`; poi `BG3Chronicles.exe engine install --engine-only`.
- Client API tipizzato: dopo ogni modifica a modelli o route, `uv run python scripts/gen_api.py` (scrive `frontend/openapi.json`) e `cd frontend && uv run npm run gen:api` (scrive `src/lib/api/schema.d.ts`). Un test e la CI falliscono se sono vecchi.
- CI: `.github/workflows/ci.yml` (Windows e Linux: ruff, mypy, pytest, build frontend); `release.yml` su tag `v*` (e sulle PR che toccano `packaging/`) crea lo zip PyInstaller da un ambiente `--no-dev` e l'installer Inno Setup (`packaging/installer.iss`, per utente, senza amministratore), poi installa, prova con `--selftest`, disinstalla e verifica che configurazione, cache e campagne restino.
- CLI senza GUI (M1-12): `uv run bg3c setup | campaign <cartella> | saves | snapshot list|import|regenerate|delete | diff [A B] | export [ID] [--print]`; usa solo il core, l'API la carica soltanto `gui`.
- App in sviluppo: `uv run bg3c gui --dev` (API su 8765, finestra sul server Vite) · `uv run bg3c gui --selftest report.json` apre la finestra, verifica pagina, SSE e 401, scrive il report ed esce · Build: `uv run --group packaging python packaging/build.py` (`--skip-web` riusa la pagina già costruita, `--installer` crea anche l'installer con Inno Setup 6, se c'è `ISCC.exe`)
- Icona: `packaging/icon/bg3c_icon_512.png` → `src/bg3chronicles/assets/bg3chronicles.ico` con `uv run --no-project --with pillow python scripts/make_icon.py` (finestra, exe e installer usano lo stesso file); i loghi della barra laterale sono `frontend/src/assets/logo-{dark,light}.svg`.
- Testi (ADR-009): GUI con Paraglide JS da `frontend/messages/{en,it}.json` (chiavi `snake_case`, `t('chiave')` in `src/lib/i18n.svelte.ts`, cambio lingua senza ricaricare la pagina); Python da `src/bg3chronicles/i18n/{en,it}.json` (`t(chiave, lingua)`, `system_language()`, date e numeri con Babel). `uv run python scripts/check_i18n.py` (anche in `pytest`) segnala chiavi o segnaposto diversi tra le lingue, chiavi sconosciute e testo letterale nei `.svelte`.
- API: `src/bg3chronicles/api/` (un router per area, errori come `{"error": {"code", "params"}}`, token Bearer su tutto `/api`). Il core non la importa; `cli.py` la carica solo per `gui`.

## Percorsi locali
- Sorgenti di partenza: `legacy/` (vedi `legacy/README.md`). Solo riferimento: il codice nuovo vive in `src/bg3chronicles/`.
- Fixture private: `BG3C_PRIVATE_FIXTURES=C:\Users\fedba\Hobbies\projects\bg3-chronicles\fixtures` (salvataggio dopo la Sessione 03 con `state.json`, `state_text.json`, `dialogs_text.json` di riferimento).
- Test sui dati reali (marcati `private`, saltati senza variabili): `BG3C_PRIVATE_FIXTURES` come sopra; `BG3C_PRIVATE_GAMEDATA=C:\Users\fedba\Hobbies\projects\bg3-chronicles\dati-gioco` (`Localization\English.pak` e `lookup\`); `BG3C_GAME_DATA` = cartella `Data` del gioco per il confronto delle tabelle di lookup (`BG3C_LOOKUP_PHASES=all` per tutte le fasi). `tests/legacy_oracle.py` esegue il codice legacy come oracolo. `BG3C_PRIVATE_SAVES=C:\Users\fedba\Hobbies\projects\bg3-chronicles\salvataggi` confronta il diff semantico con i `diff.json` legacy delle cartelle consecutive. `BG3C_CHECK_LOCAL_INSTALL=1` verifica rilevamento del gioco e velocità dell'elenco salvataggi su questo PC (sola lettura). `BG3C_PRIVATE_CRAIG` = uno zip di Craig (es. `registrazioni\2026-12-03 Sessione 04.zip`) e `BG3C_WHISPER_ROOT` = cartella con `models\large-v3-turbo` già scaricato (predefinita `%LOCALAPPDATA%\BG3Chronicles`): trascrive 60 secondi veri (M2-03).
- Materiale della campagna: `C:\Users\fedba\Hobbies\projects\bg3-chronicles` (registrazioni Craig, trascrizioni, salvataggi, `dati-gioco\lookup` con le tabelle già costruite, `dati-gioco\Localization\English.pak`). Solo lettura.
- Container di trascrizione: `C:\Users\fedba\Hobbies\projects\bg3-whisper` (riferimento per M2-04).
- Gioco: `C:\Program Files (x86)\Steam\steamapps\common\Baldurs Gate 3`; salvataggi in `%LOCALAPPDATA%\Larian Studios\Baldur's Gate 3\PlayerProfiles\Public\Savegames\Story`.

## Regole
- Il core (`src/bg3chronicles`) non importa nulla da `api/` né dal frontend.
- Ogni artefatto JSON ha `schema_version`; cambiare uno schema richiede una migrazione e un test.
- Sola lettura su salvataggi, installazione del gioco e cartella `bg3-chronicles`. Copia prima, lavora sulla copia.
- Mai committare `.lsv`, `.pak`, tabelle di lookup, trascrizioni, audio, testi del gioco. Fixture reali solo via `BG3C_PRIVATE_FIXTURES`.
- I test golden non si aggiornano senza spiegare nel commit perché l'output è cambiato.
- Ogni testo visibile (GUI, CLI, errori, esportazioni) passa dai cataloghi `en` e `it`: mai stringhe nel codice. Aggiungi la chiave in entrambi i file nello stesso commit; l'inglese è la lingua di riferimento delle chiavi (ADR-009).
- Commit e PR citano l'ID della task: `M1-05: porta il parser nel pacchetto`.
- Chiedi prima di decisioni che contraddicono un ADR accettato; quando uno spike chiude un ADR, aggiorna l'ADR prima di procedere.
