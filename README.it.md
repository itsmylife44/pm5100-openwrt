# OpenWrt per lo Zyxel PM5100-T1

[English](README.md) · **Italiano**

OpenWrt per questo ONT GPON. Si installa da un computer Windows, Mac o Linux con il cavo di rete, senza aprire l'apparecchio e senza adattatore seriale.

<picture>
  <source media="(prefers-color-scheme: light)" srcset="docs/images/fiber-light.png">
  <img src="docs/images/fiber-dark.png" width="100%" alt="Pagina Fiber: collegamento al provider, velocità di download e upload, segnale, temperature e grafici del traffico">
</picture>

[Scarica](../../releases/latest) · [Installa](#installa) · [Collega la fibra](#collega-la-fibra) · [Aggiorna](#aggiorna) · [Se si blocca](#se-si-blocca)

**È un progetto sperimentale, lo usi a tuo rischio.** Finora funziona su un solo apparecchio, che aveva il firmware Zyxel V5.42(ACOB.0)b4 ed è stato installato da Windows. I programmi di installazione per Mac e Linux sono stati provati solo con un apparecchio simulato.

Il programma e le pagine web sono in inglese. In questa guida i nomi di menu, pulsanti e messaggi sono quelli che vedi sullo schermo.

## Prima di iniziare

- Le impostazioni e le password Zyxel vengono cancellate. Il firmware Zyxel resta nell'altro slot, ma per tornare indietro serve una UART (il collegamento seriale sulla scheda).
- La UART serve anche se dimentichi la password o imposti un indirizzo IP sbagliato. Annotali entrambi.
- L'ONT non si collega alla fibra finché non lo configuri. Non fare l'installazione sull'unico ONT che ti dà internet.
- Le modifiche vengono salvate dopo circa 20 secondi. Non togliere la corrente prima.

## Installa

Ti servono:

- Un computer con Windows 11, macOS o Linux. Un Windows 10 aggiornato potrebbe funzionare.
- Una porta Ethernet o un adattatore USB-Ethernet, e un cavo collegato direttamente all'ONT, senza router o switch in mezzo. Il Wi-Fi non va bene.
- [Python 3.8 o più recente](https://www.python.org/downloads/).
- Il file ZIP dell'[ultima versione](../../releases/latest), estratto.

Avvia il programma:

- Windows: fai doppio clic su `install.bat` nella cartella estratta e rispondi Sì quando Windows chiede il permesso. Non usare WSL, perché non può raggiungere la porta di rete.
- Mac: apri Terminale, scrivi `cd` e uno spazio, trascina la cartella estratta nella finestra e premi Invio. Poi esegui `python3 install_openwrt.py`. Se macOS propone gli strumenti per sviluppatori, installali ed esegui di nuovo il comando. Se chiede l'accesso alla cartella, consentilo.
- Linux: apri un terminale nella cartella estratta ed esegui `python3 install_openwrt.py`.

Su Mac e Linux, se richiesta, scrivi la password del computer. Mentre scrivi non compare nulla.

Poi:

1. Leggi gli avvisi, scrivi `INSTALL` e premi Invio.
2. Scollega la fibra dall'ONT e premi Invio.
3. Collega il cavo di rete, accendi l'ONT, aspetta 1 minuto e premi Invio.
4. Quando il programma lo chiede, scollega l'alimentatore dell'ONT.
5. Quando lo chiede di nuovo, aspetta 5 secondi e ricollega l'alimentatore, una volta sola.
6. Durante il passo 6 sullo schermo, **non togliere la corrente né il cavo**.
7. Riavvia l'ONT quando il programma lo chiede e aspetta che trovi OpenWrt.
8. Apri `http://192.168.1.1`, accedi come `root` con la password vuota e impostane una in System > Administration.

Alla fine il programma ripristina le impostazioni di rete del computer. Se lo chiudi a metà, lo fa al prossimo avvio.

## Collega la fibra

Ti serve il numero di serie GPON del tuo vecchio ONT e, se li conosci, il modello, la versione hardware e la versione software. Usa solo i dati del tuo ONT, sulla tua linea.

1. In Fiber settings, inserisci i dati e spunta Enable the fiber.
2. Premi Save & Apply e aspetta 30 secondi.
3. Scollega la fibra dal vecchio ONT e lasciala scollegata. Due ONT con lo stesso numero di serie si disturbano a vicenda.
4. Collega la fibra al PM5100 e la sua porta di rete alla porta WAN del router. VLAN, PPPoE e DHCP restano sul router, come prima.

Lo stato dovrebbe diventare O5. Se non succede, o se internet non funziona, e il vecchio ONT era uno ZTE, prova Other details > Pad the model with zeros.

## Indirizzo IP

| Collegato a | Indirizzo |
|---|---|
| Un computer, fibra disattivata | `192.168.1.1`; il computer riceve il suo indirizzo da solo |
| Una porta LAN del router, fibra disattivata | Assegnato dal router entro 1 o 2 minuti; cerca `PM5100` nell'elenco dei dispositivi |
| La porta WAN del router, fibra attivata | `192.168.1.1`, fisso, senza server DHCP |

Se non riesci ad aprire la pagina attraverso il router, collega direttamente un PC e dagli un IP fisso, per esempio `192.168.1.33`.

Se attivi la fibra mentre l'ONT è su una porta LAN, parte solo quando sposti il cavo. Con la fibra attivata, non accendere l'ONT mentre è collegato a una porta LAN. Puoi disattivare l'indirizzo automatico in Fiber settings, nella scheda Other details.

## Grafici e velocità

La pagina Fiber mostra traffico, segnale e temperature degli ultimi 5 minuti, dell'ultima ora o dell'ultimo giorno. Un riavvio cancella i dati. La temperatura della CPU è una stima.

<img src="docs/images/fiber-phone.png" width="240" alt="Pagina Fiber su un telefono, con il tema scuro">

Test di velocità su una linea FiberCop da 2,5 Gbit/s:

| Accelerazione hardware | Download | Upload |
|---|---|---|
| Attiva (predefinita) | Da 1,4 a 2,1 Gbit/s | Circa 1 Gbit/s |
| Disattivata | 0,6 Gbit/s | 0,4 Gbit/s |

## Aggiorna

La pagina Update installa l'ultima versione e mantiene le impostazioni. Il PM5100 non ha un proprio accesso a internet, quindi è il browser a scaricare il file e a copiarlo. Tieni il PC collegato a internet e la pagina aperta. La connessione cade per qualche minuto.

<img src="docs/images/update.png" width="100%" alt="Pagina Update con la versione installata, l'ultima versione e il pulsante Check again">

La pagina controlla lo SHA-256 del file copiato, e il PM5100 controlla il formato e il modello prima di scrivere. Viene scritto solo lo slot di OpenWrt.

Le versioni 1.0 e 1.1 non hanno questa pagina. Scarica `pm5100-openwrt-zyxel.bin` dall'[ultima versione](../../releases/latest) e caricalo in System > Backup / Flash Firmware. Non spuntare mai l'opzione che forza l'aggiornamento.

## Eseguire l'installazione due volte

Il bootloader scrive sempre nello slot non attivo, quindi una seconda installazione sovrascriverebbe il firmware Zyxel. Per evitarlo, il programma chiede al bootloader quale firmware è attivo e continua solo se è quello Zyxel. Altri strumenti Multiboot possono comunque sovrascriverlo.

Per controllare senza installare, usa `check.bat` su Windows o `python3 install_openwrt.py check` su Mac e Linux. Anche in questo caso devi scollegare la corrente.

## Se si blocca

| Messaggio | Cosa fare |
|---|---|
| Some files are missing (mancano dei file) | Estrai lo ZIP e riparti dalla cartella estratta. |
| Python is not installed or too old (Python manca o è troppo vecchio), oppure `python3` non viene trovato | Installalo dal link qui sopra e riprova. |
| The program is already open (il programma è già aperto) | Usa l'altra finestra. |
| This computer has no usable Ethernet port (nessuna porta Ethernet utilizzabile) | Collega l'adattatore USB-Ethernet e riprova. |
| The file is damaged (il file è danneggiato) | Scarica di nuovo lo ZIP. |
| The PM5100 did not answer (il PM5100 non ha risposto) | Usa un cavo diretto, togli la corrente e non il cavo, controlla antivirus e firewall, poi riprova. |
| OpenWrt is already installed (OpenWrt è già installato) | Non c'è nulla da sistemare. Spegni e riaccendi l'ONT. |
| The active firmware is not one this program knows (il programma non conosce il firmware attivo) | Questa versione non è ancora supportata. Non è stato scritto nulla. |
| No result was received (nessun risultato ricevuto) | Aspetta 5 minuti, spegni e riaccendi l'ONT e prova `http://192.168.1.1`. |

Se chiudi la finestra durante l'installazione, **lascia la corrente collegata per 15 minuti**. Poi spegni e riaccendi l'ONT e prova `http://192.168.1.1`.

Quando chiedi aiuto, allega `install.log` dalla cartella del programma. Non contiene password né il numero di serie dell'ONT.

## Codice sorgente

- [Kernel](https://github.com/itsmylife44/airoha_kernel/tree/pm5100-t1)
- [OpenWrt](https://github.com/itsmylife44/openwrt/tree/pm5100-t1), con il supporto per l'apparecchio e le pagine web
- [Come compilare l'immagine](https://github.com/itsmylife44/pm5100-openwrt/tree/main/build) (in inglese)

Entrambi i fork partono dal lavoro di [Sirherobrine23](https://github.com/Sirherobrine23), che ha scritto il supporto GPON e OMCI. I grafici riprendono l'aspetto di [Peter-Pon](https://github.com/metal-stress/peter-pon-openwrt-falcon).

## Licenza

GPL-2.0, salvo dove un file indica diversamente.
