# bg3save: estrazione dello stato dai salvataggi BG3

Parser in puro Python (zstd e lz4 via le librerie di sistema con ctypes), nessuna dipendenza da installare.

1. Ricrea `lspk.py`, `lsf.py`, `loca.py`, `lsmf.py`, `ecs.py`, `bg3save.py` (e `build_lookup.py` se servono nuove tabelle) nella stessa cartella.
2. Estrai lo zip del salvataggio in una cartella vuota.
3. `python3 -I bg3save.py <cartella>/HonourMode.lsv <out> --prev <stato_precedente.json> --loca <English.pak> --lookup <dati-gioco/lookup>`
4. Ottieni:
   - `state.json`: party, missioni, flag globali, inventari, dialoghi con chi ha tirato cosa. Va archiviato in `journal/salvataggi/dati/AAAA-MM-GG state.json`.
   - `diff.json` (con `--prev`): flag nuovi, passi di missione nuovi, missioni completate, oggetti nuovi.
   - con `--lookup`: in `state.json` anche titoli delle missioni, nomi degli oggetti, flag risolti e il blocco `ecs` (schede dei personaggi, approvazione dei compagni per ciascun giocatore, personaggi globali morti, giorni passati, provviste del campo); `state_text.json` con i testi dei passi di missione (testo del gioco, solo locale).
   - `dialogs_text.json` (con `--loca`): gli ultimi 100 dialoghi con il testo di ogni battuta e chi l'ha scelta. Testo del gioco: si usa per scrivere le note (parafrasando), non si archivia.

## Localizzazione
`English.pak` non sta nel progetto (13,6 MB binari, testo protetto del gioco). È sul PC di Federico, nella cartella del gioco: di solito
`C:\Program Files (x86)\Steam\steamapps\common\Baldurs Gate 3\Data\Localization\English.pak`.
Si prende con device_stage_files dopo aver chiesto l'accesso alla cartella `Localization`, oppure Federico lo allega. Va riletto dopo ogni patch del gioco.

## Personaggi
GUID dei personaggi (campo `CustomIconImg` nelle battute): 7c237c1b = Nab (nabarb, barbaro), 1ac052fd = Annie (Calcalaida, stregona), 932480d0 = Condorello (bardo), d61d12ad = Varanna Sunblossom (mercenaria di Withers, usata da nabarb). Mappa completa in `CHARS` di bg3save.py.
Codici delle prove: abilità 0–17 (Inganno … Sopravvivenza), 18 = prova di caratteristica pura.

## Tabelle di consultazione (`dati-gioco/lookup`, solo locale)
Costruite una volta con `build_lookup.py <cartella con Gustav.pak e Shared.pak> <English.pak> <out>` (fasi: quests, flags, templates, chars, stats, allstats, misc). Circa 11 MB di JSON al posto di 13 GB di pak: missioni e passi, 26.580 flag, template di oggetti e personaggi, personaggi piazzati nei livelli e globali, statistiche di oggetti, incantesimi e passive, classi, origini, waypoint, reazioni di approvazione. Vanno rifatte solo dopo una patch che aggiunge contenuti.

## Blocco NewAge (ECS)
`lsmf.py` legge il formato LSMF (spunto: LennardF1989/BG3-ImHex-Patterns, `lsmf.pat`), `ecs.py` decodifica i componenti. Ogni componente ha righe di dimensione fissa; `core.v0.Level` dice a quale entità appartiene ogni riga. Gli identificatori delle entità cambiano a ogni salvataggio: si riconoscono dal template (`game.templates.v0.TemplateComponent`). Decodificati: template, nome, livello, PE, PF, caratteristiche, classi, approvazione, morti, calendario, provviste. Da fare: oro, inventari per entità, incantesimi preparati, stato del girino.
