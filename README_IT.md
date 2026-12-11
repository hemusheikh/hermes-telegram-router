# Telegram Router for Hermes Agent · 4.2.0

Plugin in sola libreria standard che instrada il testo dei DM Telegram autorizzati verso un modello e un effort configurati, per un solo turno, tramite il cambio nativo di Hermes. Le route premium chiedono una conferma per ogni attività. Non sceglie modelli in assenza di configurazione. Non affiliato a Nous Research né a Telegram.

Compatibilità con Hermes verificata solo con test offline; esegui --verify-host prima dell'installazione.

## Requisiti

- Python 3.9 o successivo. I test offline passano con Python 3.9, 3.10, 3.13 e 3.14. Sia l'interprete dei test sia il runtime gestito da Hermes devono rispettare questo requisito.
- Bash e `shasum`. Installer destinato a macOS e Linux; i test offline (`--test`) sono stati eseguiti su macOS 15 e Linux.
- Installazione Hermes Agent esistente, con i metodi privati attesi del gateway e il cambio OpenRouter nativo per un solo turno. Autorizzazione DM Telegram e accesso al provider si configurano separatamente nell'host.

## Verifica, configurazione e installazione

1. Estrai l'intero ZIP. Esegui `bash install.sh --check` per hash e sintassi shell e `bash install.sh --test` per i test offline. Nessun plugin viene installato e nessun servizio contattato.
2. Copia `config/routes.example.json` in `plugin/hermes-telegram-router/routes.json`. Sostituisci **ogni** `REPLACE_ME` con un modello supportato dal tuo provider e verifica effort e costi. In alternativa imposta `HERMES_TG_ROUTER_CONFIG` con un percorso assoluto, sia nella shell di verifica sia nel processo del gateway.
3. Esegui `bash install.sh --verify-host`. Importa i moduli locali di Hermes e controlla i metodi richiesti e il parser per le route configurate. Non chiama il modello e non invia messaggi. Se il rilevamento richiede indicazioni, usa `HERMES_ROUTER_SOURCE_ROOT` e/o `HERMES_ROUTER_PYTHON` con percorsi assoluti.
4. Solo dopo esito positivo, se vuoi procedere, esegui `bash install.sh --install`. Crea un backup e abilita il plugin senza riavviare Hermes e senza sovrascrivere una precedente installazione con lo stesso nome. Se non hai specificato un file esterno, viene copiato anche il `routes.json` locale.
5. Riavvia il gateway manualmente quando è inattivo. Prova una route nota in un DM di testo autorizzato, con un tetto impostato a livello del provider. `--disable` disabilita il plugin; `--restore` non rimuove un plugin modificato e conserva la configurazione dell'host modificata separatamente.

## Schema JSON e regole

- `routes`: oggetto non vuoto indicizzato per nome; ogni route ha `model` (un identificatore) ed `effort` (un identificatore minuscolo), da scegliere fra quelli supportati da Hermes. `premium` è un booleano JSON: se assente vale **true**.
- `/<nome> <attività>` è un comando esplicito. I nomi rispettano `^[a-z][a-z0-9-]{1,20}$`. Vietati: `model`, `help`, `start`, `stop`, `new`, `reset`, `status`, più `approve`, `deny` e `cancel` per non intercettare le approvazioni dell'host. I comandi non riconosciuti passano invariati.
- `keywords` sono stringhe letterali cercate ai confini di parola, senza distinzione di maiuscole. `contains` è un elenco facoltativo di sottostringhe; `pattern` è una regex facoltativa entro gli stessi confini. Usa solo espressioni regolari fidate. `match_order` indica la precedenza; se omesso vale l'ordine di dichiarazione. Una route esclusa da `match_order` resta disponibile come comando esplicito.
- `fallback` può indicare una route esistente oppure essere null. Con null il testo non riconosciuto è inoltrato a Hermes. Per riusare l'ultima route su un seguito altrimenti non riconosciuto, configura un fallback. I seguiti premium richiedono comunque una nuova conferma.
- Il file viene letto all'avvio: dopo le modifiche riavvia il gateway. Un file assente, illeggibile, con JSON non valido o configurazione non valida rende il router inattivo, con avviso nel log e messaggi invariati. Sono rifiutati i file con chiavi duplicate o superiori a 256 KiB. L'esempio non è attivo finché non viene compilato; la fixture legacy serve ai test, non all'installazione.

## Compatibilità e limiti

- Solo testo di DM Telegram autorizzati; nessun instradamento per voce, allegati o gruppi.
- La conferma premium è legata a mittente, conversazione e attività originaria e scade dopo cinque minuti. **Nessun tetto in dollari**: impostalo nel provider.
- Se Hermes omette il callback o ne cattura il fallimento, il percorso può essere **fail-open**. Il plugin non è una barriera indipendente di sicurezza o di spesa. Ripristino del cambio per un turno e compatibilità dipendono dai contratti privati dell'host.
- Non sono stati verificati un host Hermes reale, la consegna Telegram, disponibilità modelli o fatturazione. Un controllo statico non è prova di compatibilità end-to-end.
