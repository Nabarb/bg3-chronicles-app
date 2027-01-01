# Guida rapida

*[English](guide.en.md)* · torna al [README](../README.it.md)

Dall'installazione di BG3 Chronicles al primo confronto tra due sessioni, in una decina di
minuti. Servono Windows 10 o 11 e Baldur's Gate 3 installato (Steam o GOG).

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
   creata. Snapshot e note stanno lì. Le campagne che hai già compaiono sotto il campo.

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

**Cattura in Modalità Onore.** Se l'app resta aperta mentre giochi, ogni salvataggio della
Modalità Onore diventa da solo uno snapshot della campagna che segue quella partita: compare
nel riquadro dei lavori come **Cattura del salvataggio**. Una campagna nuova prende il primo
salvataggio se è quella aperta. Si spegne campagna per campagna dalla scheda nella pagina delle
campagne. Gli snapshot catturati non si cancellano mai da soli: circa 25 MB l'uno, 4–5 a sessione.

**Partite senza campagna.** La pagina delle campagne propone le partite della cartella dei
salvataggi che nessuna campagna segue, con capo del gruppo, date e copertina: le dai una
campagna nuova, o una che non ha ancora una partita, e il suo salvataggio più recente diventa il
primo snapshot; oppure la scarti. Nella pagina **Salvataggi** un salvataggio della partita di
un'altra campagna mostra quella campagna e si importa lì con un clic.

![Snapshot](img/it-snapshot.jpg)

## 4. Il primo confronto

Servono due snapshot. Gioca una sessione (o scegli un salvataggio più vecchio), poi importa il
nuovo salvataggio con una nuova etichetta, per esempio `Sessione 02`.

Apri **Confronto**. Propone gli ultimi due snapshot; cambia **A (prima)** e **B (dopo)** se ne
vuoi altri, o scambiali con le frecce. In alto c'è il riepilogo (missioni completate, passaggi di
livello, oggetti, flag, morti, giorni passati), sotto ogni modifica raggruppata per argomento.
Scrivi nel filtro per trovare una missione, un oggetto o un personaggio. In fondo, **JSON
affiancato** mostra i dati grezzi dei due salvataggi con le righe uguali alla stessa altezza; togli
la spunta a **Scorri insieme** per muovere ogni lato da solo.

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

## 6. Facoltativo: il logger degli eventi

Il logger annota combattimenti, uccisioni, livelli e salvataggi mentre giocate. Serve solo a chi
**ospita** la partita, su PC; gli amici non installano niente, nemmeno su PS5, e la lista delle mod
non cambia.

**Impostazioni → Prepara il logger** mostra i passi e cosa c'è già sul tuo PC:

1. **Il gioco** lo trova l'app.
2. **Lo Script Extender** (di Norbyte) si prende dalla sua
   [pagina ufficiale](https://github.com/Norbyte/bg3se/releases): a gioco chiuso copia `DWrite.dll`
   dallo zip nella cartella `bin` del gioco, poi avvia il gioco una volta. L'app non lo scarica.
3. **Installa lo script** copia `Chronicle.lua` nella cartella dello Script Extender. Quando una
   versione nuova dell'app porta uno script più recente, lo stesso pulsante lo aggiorna.
4. **Aprila con il gioco** attiva la console dello Script Extender (`CreateConsole` in
   `ScriptExtenderSettings.json`; le altre impostazioni restano). Senza, la console si apre con
   Ctrl+F12.
5. **Dopo ogni caricamento**, nella console: Invio, `server`, Invio, poi incolla la riga presa con
   **Copia la riga** e premi Invio. Se compare `[Chronicle]` con la versione, sta scrivendo.

Se preferisci che l'app non scriva nelle cartelle del gioco, scegli **Faccio da me** in cima alla
pagina: apre le cartelle e dice che cosa copiare, poi controlla il risultato.

Altrimenti l'app scrive solo quando premi un pulsante, mai con il gioco aperto, e tiene il file sostituito
accanto al nuovo (`.bak`). Per annullare tutto, togli `DWrite.dll` dalla cartella `bin`.

## Domande frequenti

**Funziona con la Modalità Onore?**
Sì. La Modalità Onore tiene un solo salvataggio, che il gioco sovrascrive a ogni salvataggio:
importalo alla fine di ogni sessione e lo snapshot ne conserva una copia propria. Gli snapshot
in Modalità Onore hanno l'indicazione **Onore**. Prima di eliminarne uno, l'app ricorda che la
sua copia potrebbe essere l'unica rimasta.

**Può danneggiare i miei salvataggi o il gioco?**
No. Salvataggi e installazione del gioco sono solo letti (l'unica eccezione, se lo chiedi tu, è
[preparare il logger degli eventi](#6-facoltativo-il-logger-degli-eventi): due file, mai un salvataggio). Un salvataggio viene prima copiato e
tutto si legge dalla copia; l'app non scrive mai nelle cartelle del gioco. Eliminare uno
snapshot ne manda la copia nel Cestino e lascia stare il salvataggio originale.

**Manda qualcosa su internet?**
No. Non c'è un account né telemetria. L'app va in rete in un solo caso, quando glielo chiedi:
attivare la trascrizione scarica il motore di riconoscimento vocale da PyPI (circa 90 MB), il
modello Whisper da Hugging Face (1,6 GB per il modello predefinito) e, con una scheda video
NVIDIA, la libreria cuBLAS di NVIDIA da PyPI (530 MB), una volta sola. Registrazioni e
trascrizioni non lasciano mai il tuo PC, a meno che tu non scelga Claude o OpenAI per scrivere il
diario: allora, quando chiedi un diario, il materiale della sessione va a loro. Lo stesso vale per un
client IA, se lo permetti: quello che legge va all'azienda del suo modello. La finestra parla
solo con un server interno all'app, su `127.0.0.1`, protetto da un token.

**Quale modello linguistico deve scrivere il diario?**
Le funzioni che usano un modello linguistico sono spente finché non le accendi in **Impostazioni
→ Funzioni IA**; se ne usavi già uno restano accese. Da spente, l'app non chiama nessun modello e
nasconde ciò che lo userebbe, mentre impostazioni, chiavi e diari restano; la trascrizione
funziona in ogni caso. Una volta accese, la stessa pagina offre quattro scelte. **Claude** (Anthropic) e **OpenAI**
scrivono il testo migliore e costano poco a sessione: le impostazioni mostrano il prezzo per
milione di token, e prima di inviare l'app ti dice quanto può costare. Serve una chiave API: dalla
Claude Console (platform.claude.com) o da platform.openai.com; incollala nelle impostazioni, resta
nel Gestore credenziali di Windows e non viene più mostrata. **Ollama** fa girare un modello sul
tuo PC (installalo da ollama.com, poi scarica un modello con `ollama pull` e scrivine il nome):
gratis e privato, ma più lento e meno scorrevole. **Pacchetto prompt** non richiede nulla: l'app
scrive istruzioni e materiale in una cartella, tu li incolli nella chat che preferisci e incolli
indietro la risposta. **Prova la connessione** controlla la chiave o l'indirizzo senza spendere
nulla.

**Posso usare l'assistente che pago già?**
Sì, se supporta i server MCP sul tuo PC, come Claude Desktop e Claude Code. In **Impostazioni →
Funzioni IA → Client IA** permettilo e segui le istruzioni per collegarlo. Poi chiedi, per esempio, chi
ha più approvazione con Shadowheart e da quando, o di scrivere il diario di una sessione: la bozza
compare nella revisione della sessione con le citazioni controllate. Il client può leggere tutte le
campagne della libreria, trascrizioni comprese, e quello che legge va all'azienda del suo modello. Può
scrivere solo nuove bozze. Gli si chiede di non fare spoiler, ma un modello può comunque conoscere il
gioco. Chiudi il client prima di aggiornare l'app.

**Come viene scritto il diario?**
Nella pagina della sessione, **Diario** mostra che cosa riceverà il modello (i fatti della
sessione presi dai salvataggi e dal log del gioco, la trascrizione, la cronaca della sessione prima), con chi verrà
scritto e quanto può costare al massimo; un modello a pagamento chiede conferma prima di inviare.
Scrive prima la **cronaca**, un resoconto dei fatti in cui ogni punto cita la riga della
trascrizione, il fatto del salvataggio o la riga del log da cui viene, poi il **racconto**, la sessione narrata
in prosa, scritto a partire dalla cronaca. Ogni scrittura tiene una nuova versione: niente viene
sovrascritto. Leggendo una cronaca vedi quanti dei suoi punti citano le fonti (l'obiettivo è il
90 %), i punti che non ne hanno e gli id inventati dal modello. La lingua del diario è un'impostazione della campagna, separata da quella
dell'interfaccia. Una sessione lunga con un modello locale viene prima riassunta a blocchi. Con il
pacchetto prompt, **Prepara il pacchetto** apre una cartella: incolla i suoi file in qualsiasi
chat, incolla la risposta in `risposta.md` e scegli **Importa la risposta**.

**Come rivedo il diario?**
**Rivedi e modifica**, sotto le bozze, mostra la cronaca e il racconto affiancati, in qualsiasi
versione. Fai clic sul segno di un punto della cronaca (● con fonti, ○ senza) o su un id come
`L0123`, `F07` o `E042`: il pannello a destra mostra la riga della trascrizione, chi l'ha detta e
quando, con un pulsante per ascoltarla e un link alla trascrizione, oppure il fatto dei
salvataggi o del log del gioco. **Riscrivi**, accanto al titolo di una sezione, fa riscrivere al modello solo
quella sezione, se vuoi con cosa cambiare, dopo averne mostrato il costo; **Modifica** apre il
Markdown della nota. In entrambi i casi il risultato è una nuova versione: nulla viene
sovrascritto e le fonti della cronaca si ricontrollano. Con il pacchetto prompt le note si
modificano a mano.

**Quali istantanee usa una sessione?**
Una sessione sa quando è stata giocata: dalla registrazione o, senza, dai salvataggi di quella
sera (la pagina della sessione mostra gli orari). "Dopo" è l'ultimo salvataggio fatto mentre si
giocava, o entro 15 minuti dalla fine; "prima" l'ultimo salvato prima. Si aggiornano da soli
quando aggiungi una registrazione o importi un salvataggio. Per usare un'altra istantanea
sceglila nella pagina della sessione (viene segnata *scelto a mano*); **Automatico** torna alle
regole.

**Cos'è il log di Chronicle?**
Se l'host gioca con il [logger degli eventi](#6-facoltativo-il-logger-degli-eventi) (Script Extender), il gioco annota combattimenti, colpi,
uccisioni, livelli e salvataggi mentre giocate. Nella pagina della sessione, **Log di Chronicle**
importa i log di quella serata dalla cartella del gioco (li legge soltanto); la sessione mostra
allora la serata in numeri (MVP, tra uccisioni, danni e cure, colpo più forte, chi è caduto di più, una tabella per personaggio,
ogni combattimento), e gli orari dei log dicono quando è cominciata e finita. Mentre
giocate, la pagina Campagna mostra una scheda **In gioco** che segue il log, sul PC di chi ospita. Se il gioco è aperto e il
logger non registra, l'app lo dice in cima a ogni pagina, con la riga da incollare; l'avviso si
spegne in **Impostazioni**. Quei numeri arrivano anche al diario: la cronaca ha una sezione sui
combattimenti, con le fonti.

**Cosa sono i momenti salienti?**
I momenti della serata da ricordare. Quando scrive la cronaca, il modello ne propone fino a cinque,
ognuno con un'etichetta (divertente, epico, drammatico, disastro) e le sue fonti: nella pagina di
revisione del diario li tieni, li rititoli o li scarti. Puoi anche aggiungerne di tuoi, pure senza
l'IA: clicca su un istante della linea del tempo della sessione, poi **Aggiungi un momento saliente
qui**. Quelli che tieni sono stelle sulla linea del tempo e tornano nel riepilogo e nel diario della
sessione successiva.

**Posso cambiare il modo in cui è scritto il diario?**
Sì. In **Impostazioni → Stili del diario** trovi gli stili dell'app, tra cui Volo con le note di
Elminster, e i tuoi, uguali per tutte le campagne. Duplicane uno o creane uno nuovo: puoi cambiare tono,
narratore, lunghezza, citazioni, parolacce, tormentoni e anticipazioni, e riscrivere le istruzioni date
al modello. Quelle del racconto si possono cambiare tutte; nella cronaca restano bloccate le parti che
servono a controllare le fonti. Se riscrivi un passaggio, la sua opzione dice **Personalizzato**:
sceglierla di nuovo rimette il testo dell'app. Nella pagina di una sessione scegli lo stile della
prossima bozza, o di tutta la campagna, e leggi il prompt in anteprima.

**Il gioco è stato aggiornato: il logger funziona ancora?**
Aggiorna lo Script Extender, carica la campagna e salva una volta, poi lancia
`bg3c logger check-signatures` con il nome della cartella di quel salvataggio (`bg3c saves` li
elenca). Dice quali eventi il gioco non ha più, o ha cambiato, e che cosa perde il log senza.

**Devo creare ogni sessione a mano?**
No. La pagina Sessioni elenca le **serate senza sessione**: salvataggi e log di Chronicle a meno
di tre ore l'uno dall'altro fanno una serata. **Crea la sessione** la trasforma in una sessione
con i suoi log. Se due serate sono finite in una sessione, o una serata in due, usa **Unisci o
dividi** nella pagina della sessione: unire sposta i log e l'orario dell'altra sessione in questa
e manda l'altra nel cestino (si può unire solo una sessione senza registrazione, trascrizione o
diario); dividere a un'ora crea una nuova sessione con quello che è venuto dopo.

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

**Come gioco due campagne, per esempio una in Modalità Onore e una normale?**
Apri **Biblioteca**, in cima al menu. Ogni campagna è una scheda con lo screenshot del suo ultimo
salvataggio; quella aperta è segnata e il suo nome sta sotto il logo. Per iniziare un'altra
campagna scegli una cartella vuota e un nome in **Campagna nuova o esistente**; per riprendere
una campagna che hai già, scegli la sua cartella. **Apri** porta tutta l'app su quella campagna
senza riavviare: salvataggi, snapshot, sessioni e confronti mostrano solo i suoi dati. Un job
già avviato (un'importazione, una trascrizione) finisce nella campagna in cui è partito.
**Archivia** sposta una campagna che non giochi più nella sezione **Archiviate**; **Togli dalla
lista** la dimentica. In entrambi i casi la sua cartella resta sul disco, intatta, e puoi
aggiungerla di nuovo quando vuoi. All'avvio l'app riapre l'ultima campagna; se la sua cartella è
stata spostata o il disco non è collegato, parte dalla biblioteca, che la mostra come **Cartella
non trovata**.

**Dove stanno i miei dati?**
La configurazione (con la biblioteca delle campagne) in `%APPDATA%\BG3Chronicles\config.toml`, le tabelle del gioco in
`%LOCALAPPDATA%\BG3Chronicles\lookup`, snapshot e note nella cartella della campagna. Fai il
backup della cartella della campagna per conservare la storia.

**Come si disinstalla?**
Da **Impostazioni > App** di Windows. La disinstallazione rimuove solo il programma:
configurazione, tabelle e cartelle delle campagne restano, così reinstallando riparti da dove
eri. Cancellale a mano se vuoi eliminarle.

**È fatta da Larian?**
No. BG3 Chronicles è un progetto amatoriale, non affiliato con Larian Studios né Wizards of the
Coast, né approvato da loro.
