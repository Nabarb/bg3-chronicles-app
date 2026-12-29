# BG3Chronicle: registro degli eventi di gioco

Obiettivo: un file JSONL per sessione con combattimenti, colpi, uccisioni, cadute, resurrezioni, incantesimi, approvazione, livelli, oro e oggetti, con l'ora reale di ogni evento, per allinearlo alla registrazione di Craig e arricchire cronaca e racconto.

## Il vincolo: Riccardo gioca su PS5

- In crossplay tutti i giocatori devono avere la **stessa lista di mod**, e una console può avere solo mod da mod.io marcate per console. Una mod che richiede lo Script Extender non arriva mai su PS5.
- Lo Script Extender in sé è una DLL (`DWrite.dll` in `bin`), non una voce della lista mod. Party Limit Begone dichiara che la sua versione senza SE (pak più patch dell'eseguibile) funziona con giocatori console se ospita un PC: il controllo all'ingresso guarda la lista mod, non i binari dell'host.
- La logica Lua lato server gira solo sull'host: lo SE crea il contesto server solo su chi ospita.
- Quindi l'unica strada compatibile con la PS5 è: **SE installato solo sull'host, nessuna mod in più nella lista, script caricato dalla console dello SE**. Non l'ha documentato nessuno per il crossplay: va provato.
- Honour Mode e obiettivi: lo SE riattiva gli obiettivi anche con mod attive (impostazione predefinita). HonourX è già nella lista mod.

## Due varianti del caricamento

| | Variante console (consigliata) | Variante pak |
|---|---|---|
| Lista mod | invariata | + BG3Chronicle |
| PS5 può entrare | probabile, da provare (T2) | no |
| Cosa serve ogni sessione | una riga nella console SE dopo aver caricato | niente |
| File | `console_bootstrap.lua` + `Chronicle.lua` | `Mods/BG3Chronicle/` impacchettato |

Il codice è lo stesso (`Chronicle.lua`); cambia solo come parte.

## Fase 0: prove di fattibilità (30–45 minuti, una partita di prova, non la campagna)

- **T0 Stato attuale.** Controllare se in `...\Baldurs Gate 3\bin` c'è già `DWrite.dll` (se sì, avete già giocato in crossplay con lo SE e T1 è superata).
- **T1 SE e PS5.** Installare lo SE solo sul PC di nabarb (BG3 Mod Manager, Tools > Download & Extract the Script Extender). Stessa lista mod di sempre. Nuova partita crossplay di prova, Riccardo entra dalla PS5. Esito: entra / non entra / entra e viene espulso.
- **T2 Iniezione da console.** `ScriptExtenderSettings.json` con `"CreateConsole": true`. Copiare `Chronicle.lua` in `%LOCALAPPDATA%\Larian Studios\Baldur's Gate 3\Script Extender\chronicle\`. Caricare la partita di prova, nella console: `server`, poi la riga di `console_bootstrap.lua`. Deve stampare `[Chronicle] v0.1.0 logging to ...`. Combattere un po', fare un riposo lungo, controllare che compaiano i `part-*.jsonl`. Poi far entrare Riccardo e rifare un combattimento.
- **T3 Honour Mode.** Caricare la campagna vera con lo SE attivo: deve restare Honour, salvataggio unico, obiettivi attivi (`EnableAchievements: true`). Solo lettura: nessun evento scritto nel salvataggio.
- **T4 Ripiego.** Se T1 fallisce: niente SE in crossplay. Si resta su salvataggio + OBS (OCR del registro di combattimento) e si rivaluta se un giorno tutti fossero su PC.

## Fase 1: il logger (iniziata)

`Chronicle.lua`, solo contesto server, ascoltatori Osiris con firme verificate sul salvataggio della campagna (gioco 4.1.1):
- combattimento: `CombatStarted/Ended`, `CombatRoundStarted`, `EnteredCombat`, `TurnStarted/Ended` con PF;
- danni e morti: `AttackedBy` (danno, tipo, causa, PF residui), `KilledBy`, `Downed`, `Dying`, `Died`, `Resurrected`;
- azioni: `UsingSpellOnTarget`, `UsingSpellAtPosition`, `CastedSpell`, `ReactionInterruptUsed`, `StatusApplied` filtrato (rabbia, paura, prono, controllo mentale…);
- storia: `RollResult`, `DialogStarted/Ended`, `ApprovalRatingChanged`, `QuestUpdateUnlocked`, `CrimeIsRegistered`;
- progressi: `LeveledUp`, `LongRestFinished`, `ShortRested`, ingresso/uscita dal party, `GoldChanged`, `TemplateAddedTo` (solo party), cambio livello.
Ogni riga: tipo, ora Unix e leggibile, millisecondi monotoni, contatore. Scrittura a blocchi (25 eventi o 20 s) in file numerati, perché lo SE sa solo sovrascrivere. Ogni ascoltatore è protetto: un errore diventa una riga `error`, non un crash.

**Limite noto:** il valore del d20 negli attacchi e nei tiri salvezza non è esposto dagli eventi Osiris (lo conferma anche bg3-agent-harness, che registra solo esito e tiratore per quei tiri). Sapremo chi ha colpito chi e per quanto, non il numero sul dado. Da esplorare in Fase 3 con i componenti ECS (`RequestedRoll`, risultati dei colpi).

## Fase 2: integrazione nel diario

- `chronicle_events.py` (scritto, provato su dati sintetici): riassunto per combattimento (durata, round, uccisioni con orario, danni inflitti e subiti, cadute, colpo più forte, incantesimi) e per sessione (approvazione, livelli, oro, oggetti, missioni).
- I log vanno in `bg3-chronicles\registro-eventi\AAAA-MM-GG Sessione NN\`.
- La skill del diario li legge dopo trascrizione e salvataggio: sezione «Combattimenti» nella cronaca, orari per ancorare le battute della trascrizione, statistiche di sessione nel Registro (MVP, chi è caduto di più, colpo più forte).

## Fase 3: rifinitura

- Mappare ogni personaggio al giocatore che lo controlla in quel momento (utile per Lae'zel e i compagni).
- Tiri di attacco e salvezza dai componenti ECS, se si trovano.
- Comando console `!chronicle` per stato, flush e marcatori manuali («inizio sessione»).
- Dopo ogni patch: verificare le firme Osiris con `bg3c logger check-signatures <salvataggio>` (M4-07; procedura in `docs/formats.md`).

## Rischi

- Lo SE va aggiornato a ogni patch: per qualche giorno dopo un aggiornamento il logger può non partire. Il gioco funziona comunque.
- Se T1 va bene ma un hotfix futuro blocca il crossplay con lo SE, basta togliere `DWrite.dll`.
- L'iniezione da console va rifatta a ogni caricamento: dimenticarla significa perdere il log di quella sessione, non altro.
