<img src="docs/img/icon.png" alt="" width="96" align="right">

# BG3 Chronicles

*[Read in English](README.md)*

App desktop per Windows che legge i salvataggi di Baldur's Gate 3, tiene uno snapshot di ogni
sessione di gioco e mostra cosa è cambiato tra due snapshot: missioni, livelli, approvazione,
oggetti, flag, dialoghi e tiri. Può scrivere ogni snapshot come nota Markdown per un vault
Obsidian.

È pensata per le campagne in co-op giocate a sessioni, Modalità Onore compresa, ma funziona con
qualsiasi partita.

> Progetto amatoriale, non affiliato con Larian Studios né Wizards of the Coast, né approvato da
> loro. Baldur's Gate 3 è un marchio dei rispettivi proprietari.

![L'elenco dei salvataggi](docs/img/it-saves.jpg)

## Cosa fa

- **Salvataggi:** tutti i salvataggi del gioco, dal più recente, con miniatura, livello, luogo e
  indicazione della Modalità Onore. I salvataggi ricevuti da un amico si importano trascinando
  il loro zip sulla finestra.
- **Snapshot:** importare un salvataggio lo copia nella cartella della campagna e ne estrae lo
  stato: party (ritratti, classi, livelli, PF, caratteristiche), missioni, approvazione dei compagni,
  inventario, flag, dialoghi con i tiri, punti di viaggio rapido, giorni passati.
- **Confronto:** cosa è cambiato tra due snapshot, con un riepilogo in alto e un filtro.
- **Esportazione per Obsidian:** una nota per snapshot, in italiano o in inglese, con front
  matter e una sezione "cosa è cambiato".
- **Sessioni:** una serata di gioco legata agli snapshot prima e dopo, con la registrazione di
  Craig della chiamata su Discord.
- **Trascrizione sul tuo PC:** Whisper, su una scheda NVIDIA se ce l'hai; leggi e correggi tutta
  la conversazione con l'audio accanto.
- **Diario della sessione (facoltativo):** una cronaca in cui ogni punto cita la sua fonte e un
  capitolo comico, scritti dal modello linguistico che scegli (Claude, OpenAI, Ollama sul tuo PC
  o un pacchetto prompt per qualsiasi chat), rivisti affiancati ed esportati per Obsidian o
  Discord.
- **Riga di comando:** tutto il flusso senza finestra (`bg3c`), per gli script e per chi
  preferisce il terminale.
- Interfaccia in italiano e in inglese; testi del gioco in qualsiasi lingua il gioco installi.

| Snapshot | Confronto |
| --- | --- |
| ![Party dello snapshot](docs/img/it-snapshot.jpg) | ![Confronto](docs/img/it-compare.jpg) |

## Installazione

1. Scarica `BG3Chronicles-<versione>-setup.exe` dalla pagina
   [Releases](https://github.com/Nabarb/bg3-chronicles-app/releases).
2. Avvialo. Installa solo per il tuo utente e non chiede i permessi di amministratore.
3. Apri **BG3 Chronicles** dal menu Start. Una breve procedura guidata chiede la cartella del
   gioco (la trova da sola su Steam e GOG) e la lingua dei testi del gioco, costruisce le
   tabelle dei dati di gioco (qualche minuto, una volta per versione del gioco) e chiede una
   cartella per la campagna.

Accanto all'installer c'è anche uno zip portatile. Serve Windows 10 o 11 con WebView2 (già
presente sui sistemi aggiornati). La trascrizione è facoltativa e, quando la attivi, occupa circa
2 GB in più.

La [guida rapida](docs/guida.it.md) porta passo per passo dall'installazione al primo confronto,
con le domande frequenti.

## I tuoi salvataggi sono al sicuro

- Salvataggi e installazione del gioco sono **solo letti**. Un salvataggio viene copiato nella
  cartella della campagna prima di essere aperto, e tutto si estrae dalla copia.
- **Tutto resta sul tuo PC.** Niente account, niente telemetria, nessun controllo degli
  aggiornamenti in background. L'app va in rete solo quando glielo chiedi: per attivare la
  trascrizione (motore da PyPI, modello Whisper da Hugging Face, cuBLAS per le schede NVIDIA, tutto
  con versione fissa e SHA-256 controllato) e, con il diario, per mandare il materiale
  della sessione a Claude o OpenAI se hai scelto uno dei due. Con Ollama resta sul PC; oppure
  l'app scrive un pacchetto di prompt da incollare in qualsiasi chat. Le chiavi API stanno nel
  Gestore credenziali di Windows. La finestra parla solo con un server locale su `127.0.0.1`,
  protetto da un token.
- Eliminare uno snapshot ne manda i file nel Cestino; il salvataggio originale non viene mai
  toccato.

## Riga di comando

Il comando `bg3c` si usa da una copia di sviluppo (vedi Sviluppo più sotto) con `uv run bg3c`;
per ora l'app installata è solo la finestra. Negli esempi `bg3c` sta per `uv run bg3c`.

```powershell
bg3c setup --game "C:\Program Files (x86)\Steam\steamapps\common\Baldurs Gate 3" --game-language Italian
bg3c campaign "C:\Users\io\Documents\Campagna BG3"
bg3c saves --honour
bg3c snapshot import HonourMode --label "Sessione 05"
bg3c session new               # una sessione di gioco con gli ultimi due snapshot
bg3c session recording 2026-12-03_s04 craig.zip   # la sua registrazione Craig
bg3c engine install                               # attiva la trascrizione (motore e modello)
bg3c session transcribe 2026-12-03_s04            # trascritta su questo PC (Whisper)
bg3c session transcript 2026-12-03_s04            # tutta la conversazione, in ordine di tempo
bg3c session timeline 2026-12-03_s04              # con i salvataggi e i dialoghi del gioco
bg3c session replace 2026-12-03_s04 Lazel "Lae'zel"  # correggi un nome ovunque
bg3c llm use anthropic                            # chi scrive il diario
bg3c llm key anthropic                            # chiave API, nel Gestore credenziali
bg3c llm check                                    # prova della connessione, gratuita
bg3c session write 2026-12-03_s04                 # la cronaca e il capitolo
bg3c session drafts 2026-12-03_s04                # tutte le versioni scritte
bg3c session sources 2026-12-03_s04               # quali affermazioni citano le fonti
bg3c session rewrite 2026-12-03_s04 racconto.v001.md 3 --note "più breve"  # una sezione da capo
bg3c session export 2026-12-03_s04                # trascrizione, diario, HTML nel vault
bg3c diff                      # gli ultimi due snapshot
bg3c export --print            # la nota dell'ultimo snapshot
```

`bg3c --help` e `bg3c <comando> --help` elencano tutte le opzioni. La CLI usa la lingua
dell'interfaccia impostata nella configurazione.

## Dove stanno i dati

| Cosa | Dove |
| --- | --- |
| Configurazione | `%APPDATA%\BG3Chronicles\config.toml` |
| Tabelle dei dati di gioco | `%LOCALAPPDATA%\BG3Chronicles\lookup` |
| Snapshot e note | la cartella della campagna che scegli |

La disinstallazione rimuove solo il programma: configurazione, tabelle e campagne restano.

## Sviluppo

Windows o Linux, niente installato nel sistema: `uv`, Python e Node vivono dentro il
repository. Dalla radice del repository, in PowerShell:

```powershell
. .\scripts\dev.ps1          # da eseguire con il punto: mette nel PATH l'uv del repository
uv sync
uv run pytest
cd frontend; uv run npm ci; uv run npm run build; cd ..
uv run bg3c gui
```

In Git Bash: `source scripts/dev.sh`. `CONTRIBUTING.md` elenca tutti i comandi (lint, tipi, client API
tipizzato, test golden, pacchetto) e `docs/formats.md` descrive i file estratti.

Licenza: MIT.
