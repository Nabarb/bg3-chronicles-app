# Guida rapida

*[English](guide.en.md)* · torna al [README](../README.it.md)

Dall'installazione di BG3 Chronicles al primo confronto tra due sessioni, in una decina di
minuti, poi la prima sessione di gioco con la registrazione, la trascrizione e il diario. Servono Windows 10 o 11 e Baldur's Gate 3 installato (Steam o GOG).

## 1. Installazione

1. Scarica `BG3Chronicles-<versione>-setup.exe` dalla pagina
   [Releases](https://github.com/Nabarb/bg3-chronicles-app/releases).
2. Avvialo. Installa solo per il tuo utente, senza permessi di amministratore. Windows
   SmartScreen può avvisare di un editore sconosciuto: scegli **Ulteriori informazioni** e poi
   **Esegui comunque**.
3. Alla fine lascia spuntato l'avvio di BG3 Chronicles, oppure aprilo più tardi dal menu Start.

## 2. Primo avvio

Una procedura guidata ti accompagna in cinque passi. Ogni scelta si cambia poi in
**Impostazioni**.

1. **Benvenuto:** cosa fa l'app e cosa non fa mai (non modifica mai i tuoi salvataggi).
2. **Gioco:** la cartella del gioco viene trovata da sola su Steam e GOG. Cambiala solo se giochi
   un'altra copia; la cartella scelta deve contenere `bin` e `Data`.
3. **Testi del gioco:** la lingua di titoli delle missioni, nomi degli oggetti e dialoghi. Può
   essere diversa da quella dell'interfaccia.
4. **Tabelle:** premi il pulsante per costruire le tabelle dei dati di gioco. Trasformano i
   codici dei salvataggi in nomi e richiedono qualche minuto, una volta per versione del gioco.
   Puoi saltare il passo e costruirle più tardi da Impostazioni: fino ad allora vedi i codici
   interni al posto dei nomi.
5. **Campagna:** scegli una cartella per questa campagna, per esempio
   `Documenti\Campagna BG3`. Una cartella vuota inizia una campagna nuova; se non esiste viene
   creata. Snapshot e note stanno lì.

Premi **Vai ai salvataggi**.

## 3. Il primo snapshot

La pagina **Salvataggi** elenca tutti i salvataggi del gioco, dal più recente.

1. In **Etichetta di sessione per le importazioni** scrivi un nome per quello che hai appena
   giocato, per esempio `Sessione 01`.
2. Premi **Importa** sul salvataggio che vuoi. L'app copia il salvataggio nella cartella della
   campagna e ne estrae lo stato dalla copia; una barra mostra l'avanzamento.
3. Alla fine il salvataggio è segnato **Importato** e lo snapshot si apre dalla pagina
   **Snapshot**.

![Salvataggi](img/it-saves.jpg)

Lo snapshot ha una scheda per argomento: party, missioni, approvazione, inventario, flag,
dialoghi (con i tiri), mondo, JSON grezzo ed esportazione.

![Snapshot](img/it-snapshot.jpg)

## 4. Il primo confronto

Servono due snapshot. Gioca una sessione (o scegli un salvataggio più vecchio), poi importa il
nuovo salvataggio con una nuova etichetta, per esempio `Sessione 02`.

Apri **Confronto**. Propone gli ultimi due snapshot; cambia **A (prima)** e **B (dopo)** se ne
vuoi altri, o scambiali con le frecce. In alto c'è il riepilogo (missioni completate, passaggi di
livello, oggetti, flag, morti, giorni passati), sotto ogni modifica raggruppata per argomento.
Scrivi nel filtro per trovare una missione, un oggetto o un personaggio.

![Confronto](img/it-compare.jpg)

Fatto. Dopo ogni sessione: importa l'ultimo salvataggio con l'etichetta della sessione, poi
confronta.

## 5. Facoltativo: note per Obsidian

In **Campagna** imposta una **Cartella di esportazione**, per esempio il tuo vault. In uno
snapshot, la scheda **Esporta** mostra l'anteprima della nota e la scrive con **Scrivi nel
vault**. I testi del gioco (descrizioni dei passi delle missioni) restano fuori di base, così la
nota può finire in un vault condiviso; spunta **Includi i testi del gioco** per un vault
privato. Con **Includi i ritratti** (attivo di base) i ritratti dei personaggi del party
vengono copiati accanto alla nota e mostrati sopra la tabella della compagnia.

## 6. Facoltativo: la prima sessione di gioco

Una **sessione** è una serata di gioco: lo snapshot prima, lo snapshot dopo, cosa è cambiato tra
i due e, se hai registrato la chiamata di Discord con il bot Craig, la registrazione e la sua
trascrizione.

1. Apri **Sessioni** e premi **Nuova sessione**. L'app propone gli snapshot prima e dopo;
   cambiali se serve.
2. Trascina lo zip di Craig sulla finestra (o importalo dalla pagina della sessione) e indica
   quale giocatore parla su ogni traccia.
3. Premi **Trascrivi**. La prima volta l'app chiede di attivare la trascrizione e scarica una
   volta sola quello che serve (vedi *Spazio su disco* sotto).
4. **Leggi e correggi** mostra tutta la conversazione con l'audio: lì sistemi nomi e righe.
5. Se vuoi, **Diario** scrive la cronaca e il capitolo con il modello linguistico scelto in
   **Impostazioni → Scrittura del diario**, dopo averti mostrato cosa invia e quanto può costare.
   **Rivedi e modifica** ti fa controllare ogni punto con la sua fonte.
6. **Esporta** scrive la trascrizione, il diario e la riga della sessione nel Registro della
   campagna nella cartella di esportazione.

Tutto tranne il punto 5 funziona senza un modello linguistico.

**Spazio su disco.** Attivare la trascrizione occupa circa 2 GB con il modello predefinito (il
motore, circa 90 MB; il modello Whisper, 1,6 GB; con una scheda NVIDIA anche cuBLAS, 530 MB). Le
tracce della registrazione vengono copiate nella cartella della campagna, quindi una sessione
occupa più o meno quanto lo zip di Craig; trascrizioni e diari occupano poco. Uno snapshot occupa
20–25 MB.

## Domande frequenti

**Funziona con la Modalità Onore?**
Sì. La Modalità Onore tiene un solo salvataggio, che il gioco sovrascrive a ogni salvataggio:
importalo alla fine di ogni sessione e lo snapshot ne conserva una copia propria. Gli snapshot
in Modalità Onore hanno l'indicazione **Onore**. Prima di eliminarne uno, l'app ricorda che la
sua copia potrebbe essere l'unica rimasta.

**Può danneggiare i miei salvataggi o il gioco?**
No. Salvataggi e installazione del gioco sono solo letti. Un salvataggio viene prima copiato e
tutto si legge dalla copia; l'app non scrive mai nelle cartelle del gioco. Eliminare uno
snapshot ne manda la copia nel Cestino e lascia stare il salvataggio originale.

**Manda qualcosa su internet?**
No. Non c'è un account né telemetria. L'app va in rete in un solo caso, quando glielo chiedi:
attivare la trascrizione scarica il motore di riconoscimento vocale da PyPI (circa 90 MB), il
modello Whisper da Hugging Face (1,6 GB per il modello predefinito) e, con una scheda video
NVIDIA, la libreria cuBLAS di NVIDIA da PyPI (530 MB), una volta sola. Registrazioni e
trascrizioni non lasciano mai il tuo PC, a meno che tu non scelga Claude o OpenAI per scrivere il
diario: allora, quando chiedi un diario, il materiale della sessione va a loro. La finestra parla
solo con un server interno all'app, su `127.0.0.1`, protetto da un token.

**Quale modello linguistico deve scrivere il diario?**
**Impostazioni → Scrittura del diario** offre quattro scelte. **Claude** (Anthropic) e **OpenAI**
scrivono il testo migliore e costano poco a sessione: le impostazioni mostrano il prezzo per
milione di token, e prima di inviare l'app ti dice quanto può costare. Serve una chiave API: dalla
Claude Console (platform.claude.com) o da platform.openai.com; incollala nelle impostazioni, resta
nel Gestore credenziali di Windows e non viene più mostrata. **Ollama** fa girare un modello sul
tuo PC (installalo da ollama.com, poi scarica un modello con `ollama pull` e scrivine il nome):
gratis e privato, ma più lento e meno scorrevole. **Pacchetto prompt** non richiede nulla: l'app
scrive istruzioni e materiale in una cartella, tu li incolli nella chat che preferisci e incolli
indietro la risposta. **Prova la connessione** controlla la chiave o l'indirizzo senza spendere
nulla.

**Come viene scritto il diario?**
Nella pagina della sessione, **Diario** mostra che cosa riceverà il modello (i fatti della
sessione presi dai salvataggi, la trascrizione, la cronaca della sessione prima), con chi verrà
scritto e quanto può costare al massimo; un modello a pagamento chiede conferma prima di inviare.
Scrive prima la **cronaca**, un resoconto dei fatti in cui ogni punto cita la riga della
trascrizione o il fatto del salvataggio da cui viene, poi il **capitolo**, un racconto comico in
prosa scritto a partire dalla cronaca. Ogni scrittura tiene una nuova versione: niente viene
sovrascritto. Leggendo una cronaca vedi quanti dei suoi punti citano le fonti (l'obiettivo è il
90 %), i punti che non ne hanno e gli id inventati dal modello. La lingua del diario è un'impostazione della campagna, separata da quella
dell'interfaccia. Una sessione lunga con un modello locale viene prima riassunta a blocchi. Con il
pacchetto prompt, **Prepara il pacchetto** apre una cartella: incolla i suoi file in qualsiasi
chat, incolla la risposta in `risposta.md` e scegli **Importa la risposta**.

**Come rivedo il diario?**
**Rivedi e modifica**, sotto le bozze, mostra la cronaca e il racconto affiancati, in qualsiasi
versione. Fai clic sul segno di un punto della cronaca (● con fonti, ○ senza) o su un id come
`L0123` o `F07`: il pannello a destra mostra la riga della trascrizione, chi l'ha detta e
quando, con un pulsante per ascoltarla e un link alla trascrizione, oppure il fatto dei
salvataggi. **Riscrivi**, accanto al titolo di una sezione, fa riscrivere al modello solo
quella sezione, se vuoi con cosa cambiare, dopo averne mostrato il costo; **Modifica** apre il
Markdown della nota. In entrambi i casi il risultato è una nuova versione: nulla viene
sovrascritto e le fonti della cronaca si ricontrollano. Con il pacchetto prompt le note si
modificano a mano.

**Come esporto una sessione?**
**Esporta**, in cima alla pagina della sessione, elenca cosa può andare nella cartella di
esportazione della campagna (si imposta in **Campagna**; un vault di Obsidian va benissimo): la
trascrizione corretta come nota e come sottotitoli, anche prima di scrivere il diario; la
cronaca, le cui fonti diventano link alle righe della trascrizione; il racconto; la nota del
salvataggio; una pagina HTML con cronaca e racconto per chi non c'era; la riga della
sessione nella tabella Sessioni del Registro della campagna, che lascia il resto del
registro come l'hai scritto. Ognuna mostra i suoi file
e un'anteprima prima di esportare; i file che esistono si sostituiscono solo se lo chiedi.
**Per Discord** taglia il racconto (o la cronaca, senza gli id delle fonti) in messaggi di al
massimo 2000 caratteri, ognuno con il suo pulsante per copiarlo.

**Come trascrivo una sessione?**
Registra la chiamata con il bot Craig su Discord, scarica il suo zip (qualsiasi formato) e
trascinalo sulla finestra, o importalo dalla pagina della sessione. Indica quale giocatore parla
su ogni traccia, poi premi **Trascrivi**. La prima volta attiva la trascrizione (nella
configurazione iniziale, in **Impostazioni** o direttamente nella pagina della sessione): scarica
una volta sola quello che serve. Con una scheda video NVIDIA una sessione di 3 ore e
mezza richiede circa un quarto d'ora; con il solo processore, un paio d'ore. Puoi interrompere e
continuare più tardi: le tracce finite restano. Modello, dispositivo e lingua dell'audio sono in
**Impostazioni**. Quando tutte le tracce sono pronte, **Leggi e correggi** apre tutta la
conversazione in ordine di tempo, ogni giocatore con un colore, senza le frasi che Whisper
inventa sul silenzio (elencate a parte, con il motivo).

**Come correggo la trascrizione?**
In **Leggi e correggi** fai clic sull'orario di una riga per ascoltarla da lì: la riga in
riproduzione si evidenzia e la pagina segue l'audio. **Sostituisci ovunque** cambia una parola o
un nome in tutte le righe (parole intere, maiuscole e minuscole uguali) e dice prima quante volte
compare; **Correggi**, accanto a ogni riga, ne cambia il testo. Il testo di Whisper resta: ogni
sostituzione si può annullare e una riga corretta può tornare a quello di Whisper. La linea
temporale e il diario usano il testo corretto.

**Whisper sbaglia i nomi: cosa posso fare?**
**Campagna → Glossario per la trascrizione** elenca i nomi che Whisper riceve: giocatori,
personaggi e le persone e i luoghi dell'ultimo snapshot. Aggiungi i nomi che sbaglia, togli
quelli che nessuno pronuncia (ne entrano circa 600 caratteri), poi trascrivi di nuovo.

**Come libero lo spazio occupato dalla trascrizione?**
**Impostazioni → Trascrizione → Rimuovi la trascrizione** cancella il motore, i modelli e le
librerie NVIDIA (circa 2 GB con il modello predefinito, di più con una GPU). Le trascrizioni già
fatte restano nella cartella della campagna. Disinstallare l'app lascia motore e modelli, come le
tabelle del gioco: rimuovi prima la trascrizione se vuoi liberare lo spazio.

**È uscita una patch del gioco. E adesso?**
In **Impostazioni** le tabelle risultano *Costruite per una versione precedente del gioco*.
Premi **Costruisci tabelle**, poi **Rigenera tutti** nella pagina **Snapshot** per estrarre di
nuovo ogni snapshot dalla sua copia. Nel frattempo gli snapshot presi prima della patch
continuano a funzionare.

**Vedo codici al posto dei nomi.**
Le tabelle non sono ancora costruite, o sono per un'altra lingua. Costruiscile in
**Impostazioni**, poi **Rigenera tutti**.

**La partita la ospita un amico. Posso fare lo snapshot del suo salvataggio?**
Chiedigli la cartella del salvataggio in uno zip e trascinalo in un punto qualsiasi della
finestra: viene importato nella campagna aperta con l'etichetta di sessione corrente.

**Un salvataggio ha il badge "Altra partita". Che vuol dire?**
Ogni partita di Baldur's Gate 3 ha un suo identificativo, uguale in tutti i suoi salvataggi. La
campagna ricorda quello della sua partita (**Campagna → Partita**, proposto dal primo snapshot):
i salvataggi di un'altra partita hanno il badge nel browser e, se li importi, un avviso con il
capo del gruppo e la data. L'importazione avviene comunque, ma quegli snapshot restano fuori
dalla proposta delle sessioni e dai confronti dell'esportazione. Se la campagna segue la partita
sbagliata, cambia l'identificativo in **Campagna → Partita**.

**Dove stanno i miei dati?**
La configurazione in `%APPDATA%\BG3Chronicles\config.toml`, le tabelle del gioco in
`%LOCALAPPDATA%\BG3Chronicles\lookup`, snapshot e note nella cartella della campagna. Fai il
backup della cartella della campagna per conservare la storia.

**Come si disinstalla?**
Da **Impostazioni > App** di Windows. La disinstallazione rimuove solo il programma:
configurazione, tabelle e cartelle delle campagne restano, così reinstallando riparti da dove
eri. Cancellale a mano se vuoi eliminarle.

**È fatta da Larian?**
No. BG3 Chronicles è un progetto amatoriale, non affiliato con Larian Studios né Wizards of the
Coast, né approvato da loro.
