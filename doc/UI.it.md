# FabOMatic backend: manuale utente (versione 1.2.0)

**[English](UI.md)** | **Italiano**

Questo manuale descrive l'interfaccia web del backend FabOMatic. Riguarda la versione 1.2.0 (vedere [Note di rilascio](#note-di-rilascio)). Le schermate mostrano un database dimostrativo.

## Contenuti

- [Autenticazione](#autenticazione)
- [Menu](#menu)
- [Stato macchine (pagina iniziale)](#stato-macchine-pagina-iniziale)
- [Utenti](#utenti)
- [Macchine](#macchine)
- [Storico](#storico)
- [Abilitazioni](#abilitazioni)
- [Manutenzione](#manutenzione)
- [Interventi](#interventi)
- [Ruoli](#ruoli)
- [Tipologie di macchine](#tipologie-di-macchine)
- [Pagina Sistema](#pagina-sistema)
- [Aggiornamento firmware delle schede](#aggiornamento-firmware-delle-schede)
- [Editor di configurazione](#editor-di-configurazione)
- [Email di riepilogo settimanale](#email-di-riepilogo-settimanale)
- [Esportazione Excel](#esportazione-excel)
- [Uso da telefono](#uso-da-telefono)
- [Note di rilascio](#note-di-rilascio)
- [Dettagli tecnici](#dettagli-tecnici)

# Autenticazione

L'applicazione si raggiunge all'indirizzo `https://HOSTNAME:23336/`. La pagina di stato delle macchine è pubblica; tutte le altre pagine richiedono il login.

![Pagina di login](media/IT_login.png)

Chi può effettuare il login:

-   L'utente deve avere un indirizzo email e una password.
-   Il ruolo dell'utente deve avere il flag « Amministratore back-end »: questi utenti possono aprire tutte le pagine.
-   Gli utenti il cui ruolo ha solo il flag « Autorizza tutto » possono effettuare il login, ma vedono solo la pagina di stato delle macchine. Le pagine di amministrazione rispondono con l'errore 403.
-   Gli utenti disabilitati o cancellati non possono effettuare il login. Se sono collegati quando vengono disabilitati, la loro sessione termina alla pagina successiva.

Le due bandiere in alto a destra cambiano la lingua dell'interfaccia (inglese o italiano).

## Primo login

Dopo l'installazione viene creato un account amministratore predefinito con l'indirizzo email del file di configurazione (`settings.toml`, chiave `web.default_admin_email`).

-   **Email**: `admin@fablab.org` (o l'email configurata in `settings.toml`)
-   **Password**: `admin`

**Importante**: cambiare la password predefinita subito dopo il primo login. Per farlo, usare « Password dimenticata? » nella pagina di login, oppure il pulsante con la chiave nella pagina Utenti.

## Reset della password

Cliccare su « Password dimenticata? » nella pagina di login e inserire il proprio indirizzo email. Si riceve un'email con un link per scegliere una nuova password, di almeno 8 caratteri. Il link è valido per 30 minuti e funziona una sola volta. Punta all'**URL di base** della configurazione, o al nome del server se l'URL di base non è impostato. Sono necessarie impostazioni email funzionanti (vedere [Editor di configurazione](#editor-di-configurazione)).

![Richiesta di reset della password](media/IT_forgot_password.png)

Un amministratore può anche inviare questa email a un altro utente con il pulsante con la chiave nella pagina Utenti.

# Menu

Il menu è visualizzato in alto in tutte le pagine. Per un amministratore contiene: Utenti, Macchine, Storico, Abilitazioni, Manutenzione, Interventi, Ruoli, Tipologie, Sistema e Logout.

-   Cliccando su **FabOMatic** o su **Home** si apre la pagina di stato delle macchine.
-   Un avviso « MQTT » appare accanto al nome quando il backend non è connesso al broker MQTT. In questo caso le schede non possono comunicare con il backend.
-   Su uno schermo stretto il menu è raccolto in un pulsante in alto nella pagina.

# Stato macchine (pagina iniziale)

La pagina iniziale presenta una vista in tempo reale delle macchine. Si aggiorna da sola ogni 30 secondi.

![Stato macchine](media/IT_dashboard.png)

La prima riga conta le macchine in ogni stato. Ogni macchina ha poi la sua scheda. Una macchina ha un solo stato, scelto in questo ordine:

-   **IN USO** = c'è un record di utilizzo aperto (manuale o automatico) su questa macchina
-   **BLOCCATA** = la macchina è stata contrassegnata come « Bloccata »
-   **MANUTENZIONE RICHIESTA** = la macchina è libera ma una manutenzione è scaduta secondo il suo piano
-   **FUORI LINEA** = la scheda non ha contattato il backend da più di 90 secondi
-   **LIBERA** = la macchina è inattiva e in attesa di utenti

Il nome dell'utente corrente e l'indirizzo IP della scheda sono visibili solo agli utenti autenticati. Senza login, la pagina mostra solo lo stato di ogni macchina:

![Stato macchine senza login](media/IT_dashboard_public.png)

Per un amministratore, il nome di una macchina è un link al suo storico di utilizzo.

# Utenti

Gli utenti sono identificati dall'ID della loro tessera RFID. Non c'è autenticazione forte delle tessere RFID sulla scheda, viene letto solo l'ID del chip. Questa è una limitazione del lettore MFRC522 usato dal PCB Fab-O-Matic.

## Visualizzazione

![Lista utenti](media/IT_users_list.png)

La lista può essere cercata per nome, cognome, email o ID tessera, e filtrata per ruolo e stato. I pulsanti di ogni riga sono:

-   **Modifica** (matita): modifica l'utente.
-   **Cancella** (cestino): dopo una conferma, l'utente è rimosso dalla lista, non può usare le macchine e non può effettuare il login. Gli utilizzi passati dell'utente sono conservati.
-   **Reimposta password** (chiave): dopo una conferma, invia all'utente l'email di reset della password. Il pulsante è visibile solo per gli utenti con un indirizzo email.

La seconda tabella elenca le ultime 20 tessere RFID rifiutate da una scheda perché sconosciute. « Registra come nuovo utente » apre la pagina di nuovo utente con l'ID della tessera già compilato. Questo semplifica la registrazione iniziale dei soci del FabLab. Una volta creato l'utente, i record di rifiuto di questa tessera vengono rimossi.

## Aggiungere o modificare un utente

Questa pagina si raggiunge con il pulsante « Nuovo utente... », con il pulsante « Registra come nuovo utente » o con il pulsante Modifica.

![Nuovo utente](media/IT_users_add.png)

-   **Nome** e **Cognome**
-   **Ruoli**: vedere [Ruoli](#ruoli)
-   **Tessera UUID**: 8 caratteri esadecimali, oppure vuoto. L'UUID è visualizzato sul display LCD della scheda quando si avvicina una tessera sconosciuta.
-   **Email**: richiesta per gli amministratori del backend, per il reset della password e per le email di riepilogo settimanale
-   **Disabilitato?**: un utente disabilitato non può usare le macchine e non può effettuare il login
-   **Ricevi email riepilogo settimanale**: vedere [Email di riepilogo settimanale](#email-di-riepilogo-settimanale)

# Macchine

Ogni macchina ha un ID unico. Una scheda Fab-O-Matic è collegata a una macchina tramite questo ID.

## Visualizzare le macchine

![Lista macchine](media/IT_machines_list.png)

La lista può essere cercata per nome o tipologia, e filtrata per stato e manutenzione.

-   **Utilizzo**: ore cumulate di utilizzo da parte degli utenti. Non viene azzerato dalla manutenzione.
-   **Stato**: Attivo o Bloccata.
-   **Manutenzione**: il piano di manutenzione della macchina. Per ogni manutenzione la lista mostra le ore di utilizzo dall'ultimo intervento e il periodo. L'etichetta è OK o SCADUTA.
-   **Ultimo contatto**: quando una scheda ha trasmesso per l'ultima volta lo stato della macchina.
-   **Remoto**: il pulsante verde avvia la macchina da remoto e il pulsante rosso la ferma, dopo una conferma. Serve per le macchine collegate al cloud come le stampanti BambuLab. La macchina deve essere in linea e il proprio utente deve avere una tessera UUID, perché l'utilizzo è registrato a proprio nome.
-   **Azioni**: visualizzare lo storico della macchina, modificare la macchina, cancellare la macchina.

## Aggiungere o modificare una macchina

![Aggiungi macchina](media/IT_machines_add.png)

-   **Nome macchina**: la scheda legge il nome dal backend e lo aggiorna entro un minuto.
-   **Tipologia**: vedere [Tipologie di macchine](#tipologie-di-macchine)
-   **Ore di funzionamento**: ore cumulate di utilizzo, come numero decimale (1.5 per 1 ora e 30 minuti)
-   **Bloccata**: nessuno può usare una macchina bloccata, tranne gli utenti il cui ruolo ha il flag « Autorizza tutto ».

## Storico di una macchina

Il pulsante con il grafico apre gli utilizzi più recenti di una macchina (fino a 500 record), con esportazione Excel.

![Storico di una macchina](media/IT_machines_history.png)

# Storico

## Visualizzazione

Questa pagina mostra gli ultimi utilizzi di tutte le macchine (fino a 500 record). Usare i filtri per utente, macchina e ora di inizio per trovare i record più vecchi.

![Storico](media/IT_uses_list.png)

-   Le righe delle macchine attualmente in uso sono evidenziate e mostrano « Ancora in uso ».
-   Un'icona con l'orologio accanto all'ora di inizio indica che la scheda ha registrato l'utilizzo mentre era fuori linea e lo ha inviato in seguito.
-   « Cancella » rimuove un record di utilizzo dopo una conferma.

## Registrazione manuale

Registra l'utilizzo di una macchina da parte di un utente, per esempio per tracciare le ore macchina quando la scheda non funzionava.

![Registrazione manuale](media/IT_uses_add.png)

# Abilitazioni

Le abilitazioni associano gli utenti alle macchine. Sono ignorate in due casi: il ruolo dell'utente ha il flag « Autorizza tutto », oppure la tipologia della macchina non richiede abilitazione (vedere [Tipologie di macchine](#tipologie-di-macchine)).

## Visualizzare le abilitazioni

La lista può essere filtrata per macchina e per utente.

![Lista abilitazioni](media/IT_authorizations_list.png)

-   **Aggiungi abilitazione**: aggiunge un utente su una macchina
-   **Aggiunta massiva**: aggiunge molti utenti su una macchina
-   **Modifica** e **Cancella** su ogni riga

## Aggiungere un'abilitazione

![Aggiungi abilitazione](media/IT_authorizations_add.png)

## Aggiunta massiva

Selezionare la macchina, poi spuntare gli utenti oppure cliccare « Abilita tutti gli utenti... ». Vengono aggiunti solo gli utenti spuntati. Gli utenti non spuntati mantengono le loro abilitazioni attuali. Per rimuovere un'abilitazione, usare il pulsante Cancella della lista.

![Aggiunta massiva di abilitazioni](media/IT_authorizations_bulkadd.png)

# Manutenzione

Una manutenzione è un'operazione regolare che scade ogni X ore di utilizzo di una macchina.

## Visualizzazione

La lista può essere filtrata per macchina e per descrizione.

![Lista manutenzioni](media/IT_maintenances_list.png)

## Aggiungere o modificare una manutenzione

![Aggiungi manutenzione](media/IT_maintenances_add.png)

-   **Descrizione operazione**: cosa deve essere fatto
-   **Messaggio LCD**: il testo visualizzato sul display LCD della scheda quando la manutenzione è scaduta
-   **Ore macchina per scatto procedura**: ore di utilizzo tra due interventi, come numero decimale
-   **URL istruzioni**: link facoltativo alle istruzioni, per esempio del produttore
-   **Macchina da mantenere**

# Interventi

Un intervento registra che una manutenzione è stata eseguita, da chi e quando.

## Visualizzazione

![Lista interventi](media/IT_interventions_list.png)

La lista mostra fino a 500 record e può essere filtrata per macchina e per utente.

## Registrare manualmente

Gli interventi vengono creati automaticamente quando un manutentore avvicina la tessera alla scheda della macchina. Possono essere aggiunti manualmente se la manutenzione è stata fatta mentre la scheda era fuori linea.

![Aggiungi intervento](media/IT_interventions_add.png)

# Ruoli

I ruoli configurano i livelli di privilegio degli utenti.

## Visualizzazione

![Lista ruoli](media/IT_roles_list.png)

-   **Autorizza tutto**: l'utente può usare qualsiasi macchina in qualsiasi stato, anche le macchine bloccate. Le abilitazioni sono ignorate. Può essere utile in una fase iniziale in cui tutti gli utenti del FabLab possono usare tutte le macchine.
-   **Manutentore** (« Manutentore macchine »): l'utente può eseguire una manutenzione avvicinando la tessera alla scheda.
-   **Amministratore back-end**: l'utente può effettuare il login a questa interfaccia web con un indirizzo email. Per il primo accesso, un amministratore invia l'email della password con il pulsante con la chiave nella pagina Utenti.
-   **Riservato**: ruoli che non possono essere cancellati.

Il ruolo Anonymous è usato per gli utenti anonimizzati, per limitare la conservazione dei dati personali nel sistema.

## Aggiungere o modificare un ruolo

![Aggiungi ruolo](media/IT_roles_add.png)

# Tipologie di macchine

## Visualizzazione

![Lista tipologie di macchine](media/IT_machine_types_list.png)

-   **Log-off automatico dopo**: se un utente rimane collegato a una macchina più a lungo di questo ritardo in minuti, la scheda lo scollega. Con 0 non c'è log-off automatico.
-   **Spegnimento automatico dopo**: quando l'utente si scollega, la macchina viene spenta dopo questo periodo di attesa in minuti. Con 0 la macchina viene spenta subito. Questo riduce i cicli di accensione dell'attrezzatura.
-   **Verifica abilitazioni**: gli utenti hanno bisogno di un'abilitazione per le macchine di questa tipologia, oppure nessuna abilitazione è richiesta.

## Aggiungere o modificare una tipologia

![Aggiungi tipologia](media/IT_machine_types_add.png)

# Pagina Sistema

Questa pagina fornisce una panoramica del server host, funzioni di manutenzione e la lista delle schede che si sono annunciate sul broker MQTT.

![Pagina Sistema](media/IT_system_info.png)

Database

-   **Scarica database**: scarica il database SQLite, per i backup.
-   **Ripristina database**: carica un file di database che sostituisce quello attuale. Il file deve avere l'estensione `.sqldb` ed essere un database di questa applicazione, di questa versione o di una precedente: ogni altro file è rifiutato e il database attuale è mantenuto. Il database precedente è conservato accanto con l'estensione `.bak`.

Info sistema

-   **Stato MQTT**: Connesso o Disconnesso
-   **Informazioni server**, **Spazio disco disponibile**, **RAM disponibile**: informazioni sull'host (in questo esempio, un Raspberry Pi)
-   **Scarica log**: scarica il file di log dell'applicazione
-   **Riavvia host**: riavvia l'host, dopo una conferma

Info applicativo

-   **Versione installata** e **Versione disponibile**: l'ultima versione è letta dal repository PyPI. Senza accesso a internet è indicata come « sconosciuta (offline) ».
-   **Modifica configurazione**: apre l'[Editor di configurazione](#editor-di-configurazione)
-   **Aggiorna applicativo (pip)**: esegue `pip install --upgrade` e riavvia l'applicazione, dopo una conferma
-   **Riavvio applicativo**: riavvia il servizio systemd `FabOMatic`, dopo una conferma

Elenco boards

-   **Serial number**: il numero di serie della scheda
-   **Macchina**: l'ID della macchina che la scheda annuncia
-   **Indirizzo IP**: l'indirizzo IP della scheda
-   **Versione firmware**: la versione git del firmware annunciata dalla scheda
-   **Heap libero**: la memoria libera annunciata dalla scheda
-   **Ultimo contatto**: quando la scheda si è annunciata per l'ultima volta. Gli annunci sono indipendenti dagli altri messaggi della scheda.
-   **Aggiornamento firmware**: apre l'[Aggiornamento firmware delle schede](#aggiornamento-firmware-delle-schede)

Schede da configurare

Questo elenco compare sopra l'elenco delle schede solo quando una scheda richiede attenzione:

-   una scheda a cui non è ancora stata assegnata una macchina (« Nessuna macchina »). Una scheda nuova, o una scheda dopo un ripristino di fabbrica, tiene bloccata la sua macchina per tutti e mostra « Non configurata » con il proprio numero di serie sul display;
-   una scheda che annuncia una macchina sconosciuta al backend (« Macchina sconosciuta »), per esempio una macchina eliminata;
-   due schede che annunciano la stessa macchina (« Dichiarata da più schede »): a una delle due è stata assegnata la macchina sbagliata.

Per assegnare una macchina a una scheda, cercare il suo numero di serie nell'elenco, scegliere la macchina in **Assegna alla macchina** e premere « Assegna ». La scheda salva la macchina nella propria memoria e si riavvia: entro un minuto esce da questo elenco e compare nell'elenco delle schede sotto la sua macchina. In quel momento la scheda deve essere accesa e online. Una macchina che ha già una scheda online non può essere assegnata a un'altra scheda: spegnere l'altra scheda, o assegnarle prima un'altra macchina.

Una scheda che ha già una macchina può essere spostata su un'altra allo stesso modo, dalla colonna **Assegna alla macchina** dell'elenco delle schede. La colonna mostra « Fuori linea » per una scheda che non si è annunciata negli ultimi minuti: una scheda si annuncia ogni due minuti, quindi una scheda appena accesa può richiedere questo tempo prima di essere proposta.

La macchina è salvata nella scheda, non nell'immagine firmware: viene mantenuta dopo gli aggiornamenti del firmware, e la scheda continua a funzionare con essa quando il backend è offline. La macchina si può anche inserire nel campo **ID della macchina** del portale di configurazione WiFi della scheda.

# Aggiornamento firmware delle schede

Questa pagina carica una nuova immagine firmware sulle schede tramite la rete (OTA), senza collegare un cavo a ogni scheda. Si apre con il pulsante « Aggiornamento firmware » sotto l'elenco delle schede della pagina Sistema.

Per aggiornare le schede:

1.  Scegliere l'**Immagine firmware**: il file `firmware.bin` generato da PlatformIO per l'hardware delle schede (`.pio/build/<ambiente>/firmware.bin`).
2.  Inserire la **Password OTA**: la `ota_password` compilata nel firmware in esecuzione sulle schede (`conf/secrets.hpp`). Lasciare vuoto per usare la password salvata nell'[Editor di configurazione](#editor-di-configurazione).
3.  Spuntare le schede da aggiornare, poi premere « Aggiorna le schede selezionate » e confermare.

Le schede vengono aggiornate una dopo l'altra; ogni caricamento richiede da uno a due minuti. L'ultima colonna mostra l'avanzamento, poi « Caricato, la scheda si riavvia » oppure « Fallito » con il motivo, per esempio una password OTA errata. La pagina può essere chiusa durante l'aggiornamento: il risultato dell'ultimo aggiornamento resta visualizzato fino al riavvio dell'applicazione. Dopo il caricamento la scheda si riavvia da sola, e la nuova versione appare nella colonna **Versione firmware** quando la scheda si annuncia di nuovo. L'ultima colonna indica poi che cosa ha fatto la scheda: « Aggiornata, la scheda è di nuovo online » quando si è annunciata di nuovo sotto la stessa macchina, « La scheda è tornata senza macchina » o « come un'altra macchina » quando il nuovo firmware non ha la stessa macchina (assegnarla di nuovo dalla pagina Sistema), oppure « La scheda non è tornata online dopo l'aggiornamento » dopo cinque minuti di silenzio: controllare la scheda sul posto.

Protezioni:

-   Si possono selezionare solo le schede in linea, e solo quando la loro macchina non è in uso: durante il caricamento la scheda non sorveglia la macchina.
-   L'immagine deve essere la stessa build del firmware (hardware e lingua, per esempio `hardware-rev0-it_IT`) di quella in esecuzione sulla scheda. Per cambiare build, o per aggiornare una scheda con un firmware vecchio che non annuncia la propria build, spuntare « Carica l'immagine anche se è una build diversa... ». Un'immagine compilata per un altro hardware può rendere la scheda inutilizzabile finché non viene riprogrammata con un cavo.
-   Una scheda rifiuta un'immagine danneggiata durante il trasferimento, e continua a eseguire il firmware attuale.

Il backend deve essere raggiungibile dalle schede: durante l'aggiornamento ogni scheda apre una connessione TCP verso l'host del backend. Consentire le connessioni in ingresso dalle schede se l'host usa un firewall.

# Editor di configurazione

L'editor di configurazione modifica le impostazioni di FabOMatic dall'interfaccia web, senza accesso SSH o modifica manuale dei file. Si apre con il pulsante « Modifica configurazione » della pagina Sistema.

![Editor di configurazione](media/IT_settings.png)

## Posizioni del file di configurazione

FabOMatic cerca il file di configurazione in questo ordine:

1.  `~/.config/FabOMatic/settings.toml` (raccomandato: specifico dell'utente, conservato dagli aggiornamenti pip)
2.  `/etc/FabOMatic/settings.toml` (a livello di sistema, richiede accesso root)
3.  `~/FabOMatic/settings.toml` (posizione utente alternativa)
4.  La directory del pacchetto (solo per retrocompatibilità)

Il percorso del file attivo è visualizzato in cima all'editor. Quando non esiste alcun file, ne viene creato uno dall'esempio in `~/.config/FabOMatic/`.

## Impostazioni

Impostazioni database

-   **URL database**: stringa di connessione del database, per esempio `sqlite:///database.sqldb`
-   **Nome database**: nome logico del database

Impostazioni MQTT

-   **Broker MQTT**: hostname o indirizzo IP del broker MQTT (per esempio `localhost`)
-   **Porta MQTT**: porta del broker (predefinita `1883`)
-   **ID client**: identificatore unico di questo backend sul broker
-   **Topic macchine**: topic base delle macchine (per esempio `machine`)
-   **Subtopic risposte**: subtopic per le risposte del backend alle schede (per esempio `/reply`)
-   **Topic statistiche**: topic dove il backend pubblica le sue statistiche (per esempio `stats`)
-   **Utente MQTT**: nome utente sul broker, vuoto se non usato

Impostazioni applicazione web

-   **Chiave segreta**: chiave che firma le sessioni e i link di reimpostazione della password. Una chiave casuale è creata al primo avvio. Non viene mai mostrata: lasciarla vuota per mantenere quella attuale. Una nuova chiave disconnette tutti gli utenti.
-   **Email amministratore predefinito**: email dell'amministratore predefinito, usata per il primo login e alla creazione del database
-   **URL di base**: indirizzo esterno dell'applicazione, usato per i link nelle email (reimpostazione della password, riepilogo settimanale), per esempio `fabpi.local:23336`. Se vuoto, viene usato il nome del server

Impostazioni email

-   **Server SMTP** e **Porta SMTP** (tipicamente `587` con TLS)
-   **Usa TLS**
-   **Nome utente** e **Password**: la password non viene mai mostrata, lasciarla vuota per mantenere quella attuale
-   **Email mittente**: indirizzo usato come mittente delle email

Impostazioni riepilogo settimanale

-   **Abilita email di riepilogo settimanale**
-   **Lingua delle email**: inglese o italiano

Impostazioni aggiornamento firmware

-   **Password OTA**: la password compilata nel firmware delle schede, usata dall'[Aggiornamento firmware delle schede](#aggiornamento-firmware-delle-schede). Non viene mai visualizzata: lasciare vuoto per mantenere quella attuale
-   **Porta OTA**: porta del servizio di aggiornamento delle schede (predefinita `3232`)

## Salvare le modifiche

1.  Modificare le impostazioni nel modulo.
2.  Cliccare « Salva configurazione ». Le impostazioni vengono verificate, il file precedente è conservato con l'estensione `.bak` e il nuovo file viene scritto.
3.  Cliccare « Riavvio applicativo ». Le modifiche hanno effetto solo dopo un riavvio.

Note:

-   Le voci non valide sono rifiutate con un messaggio di errore e nulla viene salvato.
-   La password email è memorizzata in chiaro nel file di configurazione. Limitare i permessi di questo file.

# Email di riepilogo settimanale

FabOMatic può inviare per email un riepilogo settimanale delle attività. L'email contiene:

-   il tempo trascorso su ogni macchina durante la settimana passata
-   le macchine con una manutenzione scaduta
-   le tessere RFID rifiutate perché sconosciute

Per usare questa funzione:

1.  Compilare le impostazioni email e l'URL di base nell'[Editor di configurazione](#editor-di-configurazione), e abilitare il riepilogo settimanale.
2.  Per ogni destinatario, inserire un indirizzo email e spuntare « Ricevi email riepilogo settimanale » nella pagina dell'utente.
3.  Pianificare il comando `python -m FabOMatic --weekly-summary` una volta alla settimana, per esempio con cron.

# Esportazione Excel

La maggior parte delle liste ha un pulsante « Esporta in Excel » o « Esporta tabella » sotto la tabella. Esporta le tabelle del database sottostanti come file Excel. Le password non sono esportate.

# Uso da telefono

L'interfaccia si adatta a telefoni e tablet. Il menu è raccolto in un pulsante, le schede delle macchine sono impilate e le tabelle larghe scorrono in orizzontale.

![Stato macchine su un telefono](media/IT_dashboard_mobile.png)

# Note di rilascio

## 1.2.0 (dicembre 2026)

Versione di sicurezza: correzioni dell'audit di dicembre 2026.

-   Ogni installazione ha la propria chiave segreta, creata al primo avvio. Se le impostazioni contenevano ancora la chiave pubblicata, tutti devono accedere di nuovo dopo l'aggiornamento.
-   I link inviati per email (reimpostazione password, riepilogo settimanale) usano l'indirizzo impostato in `web.base_url` di `settings.toml`, per impostazione predefinita il nome dell'host. Impostarlo quando il backend è raggiunto con un altro nome. Un link di reimpostazione password funziona una sola volta.
-   I moduli inviati da un altro sito vengono rifiutati. Una pagina rimasta aperta durante l'aggiornamento risponde « Questo modulo è scaduto »: ricaricarla.
-   Un database da ripristinare viene controllato prima di sostituire il database in uso.
-   La pagina delle impostazioni non mostra più la chiave segreta e le password (un campo vuoto mantiene il valore), e le esportazioni non contengono più gli hash delle password.
-   Un solo utente per indirizzo email e per tessera. Un amministratore connesso non può eliminare, disabilitare o declassare se stesso.
-   Un tipo di macchina che ha ancora delle macchine non può essere eliminato.
-   Il backend continua a funzionare quando una macchina viene eliminata mentre la sua scheda è accesa, o quando un giro del ciclo principale fallisce.

## 1.1.3 (dicembre 2026)

-   Una macchina può essere assegnata a qualsiasi scheda online dall'elenco delle schede della pagina Sistema, anche a una scheda che ne ha già una.
-   Una scheda resta online tra due dei suoi annunci: veniva mostrata fuori linea, e non poteva ricevere una macchina, per una parte del tempo.

## 1.1.2 (dicembre 2026)

-   Prima configurazione delle schede dalla pagina Sistema: le schede senza macchina, con una macchina sconosciuta o che dichiarano la stessa macchina sono elencate, e la macchina viene assegnata a una scheda tramite il suo numero di serie.

## 1.1.1 (dicembre 2026)

-   Aggiornamento firmware delle schede dall'interfaccia web (OTA).

## 1.1.0 (dicembre 2026)

-   **È richiesto Python 3.12 o successivo.**
-   L'interfaccia è utilizzabile da telefono: nuova pagina di login, tabelle responsive, menu a scomparsa.
-   Viene chiesta una conferma prima di riavvio, aggiornamento, e avvio o arresto remoto di una macchina.
-   La traduzione italiana è completa.
-   La pagina pubblica di stato delle macchine non mostra più i nomi degli utenti e gli indirizzi IP delle schede.
-   Corretto: gli utenti cancellati o disabilitati potevano ancora effettuare il login.
-   Corretto: le ore macchina venivano contate due volte quando una scheda inviava di nuovo un utilizzo.
-   Corretto: un messaggio MQTT malformato poteva fermare la ricezione di tutti i messaggi.
-   Corretto: il ripristino del database accettava file di qualsiasi tipo.
-   Corretto: il server non rispondeva più dopo molte pagine caricate.
-   Corretto: diverse pagine restituivano un errore.
-   Librerie aggiornate: Bootstrap 5.3.9, paho-mqtt 2.2, SQLAlchemy 2.1.

## 1.0.6 e 1.0.7 (settembre 2026)

-   Sicurezza: ogni pagina di amministrazione richiede ora un ruolo con il flag « Amministratore back-end ». Gli utenti con solo « Autorizza tutto » vedono soltanto la pagina di stato delle macchine.
-   Sicurezza: modalità debug disattivata, una credenziale esposta rimossa dal repository.
-   La 1.0.7 ha corretto un errore su ogni pagina di amministrazione introdotto dalla 1.0.6.

## 1.0.1 (ottobre 2025)

-   Email di riepilogo settimanale.
-   Casella « Ricevi email riepilogo settimanale » nella pagina dell'utente.
-   Corretto: i link nelle email erano visualizzati come testo.

## 1.0.0 (ottobre 2025)

-   Nuova interfaccia: nuovi colori, icone, breadcrumb, pagina corrente evidenziata.
-   Ricerca e filtri sulle liste.
-   Pagina di stato delle macchine con contatori per stato e aggiornamento automatico.
-   Le email sono inviate in background con un timeout: un problema del server di posta non blocca più l'interfaccia.
-   Corretto: il contatore delle macchine libere poteva essere negativo.

## 0.7.3 e 0.7.4 (2024)

-   Editor di configurazione nella pagina Sistema.
-   Corretto: l'applicazione poteva bloccarsi durante l'invio di un'email.

# Dettagli tecnici

-   <https://github.com/fablab-bergamo/rfid-backend>
-   Applicazione Python 3.12 Flask con un client MQTT e un database SQLite
