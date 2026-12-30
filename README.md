# OpenWrt su Zyxel PM5100 / PMG5100-T1 senza UART

*OpenWrt for the Zyxel PM5100-T1 GPON ONT, installed over Ethernet without opening the case. The guide is in Italian.*

Installa OpenWrt usando solo il cavo di rete e un PC Windows. Non si apre l'ONT e non serve la seriale.

**Stato: sperimentale.** Installato con successo finora su un solo apparecchio, che aveva il firmware Zyxel V5.42(ACOB.0)b4. Lo usi a tuo rischio.

## Prima di iniziare

- Le impostazioni Zyxel (configurazione, password cambiate) vengono cancellate.
- Il firmware Zyxel resta nell'altro slot. Per tornare indietro, al momento, serve comunque la UART.
- Dopo l'installazione l'ONT non si collega da solo alla fibra: non farlo sull'unico ONT che ti dà internet.
- Le modifiche fatte nella pagina web restano dopo il riavvio. Vengono salvate circa 20 secondi dopo, quindi non togliere corrente subito.
- Se dimentichi la password o sbagli l'IP di OpenWrt, per ora serve la UART: annotali.

## Cosa serve

- PC con Windows 11 e porta Ethernet (Windows 10 aggiornato potrebbe andare; va bene anche un adattatore USB).
- [Python 3.8 o più nuovo](https://www.python.org/downloads/). Non servono librerie aggiuntive.
- Un cavo di rete collegato **direttamente** dal PC all'ONT, senza router o switch in mezzo.
- Lo ZIP dell'ultima versione, dalla pagina [Releases](../../releases/latest).
- Una porta Ethernet libera: il Wi-Fi non va bene.

## Passaggi

1. Fai clic destro sullo ZIP, scegli **Estrai tutto**, apri la cartella estratta e fai doppio clic su `installa.bat`. Non aprirlo da dentro lo ZIP.
2. Rispondi **Sì** quando Windows chiede i permessi: servono per impostare l'indirizzo IP. Il programma continua in una finestra nuova.
3. Leggi le avvertenze, scrivi `INSTALLA` e premi Invio.
4. Togli la fibra dall'ONT e premi Invio.
5. Collega il cavo di rete, accendi l'ONT, aspetta 1 minuto e premi Invio. Il programma imposta da solo l'IP del PC.
6. Quando lo chiede, stacca l'alimentatore dell'ONT. Se ne accorge da solo.
7. Quando lo chiede, aspetta 5 secondi e ricollega l'alimentatore, una volta sola.
8. Durante il passo 6 **non togliere corrente e non staccare il cavo**.
9. Alla fine il programma ti fa spegnere e riaccendere l'ONT, poi controlla che OpenWrt risponda.
10. Apri `http://192.168.1.1`, utente `root`, password vuota.
11. Metti subito una password in **Sistema → Amministrazione** e annotala.

Alla fine il programma rimette la rete del PC com'era. Se chiudi la finestra a metà, lo fa al lancio successivo.

## Che indirizzo IP ha

| Com'è collegato | Indirizzo |
|---|---|
| Al PC, fibra disattivata | `192.168.1.1`, il PC prende l'IP da solo |
| A una porta LAN del router, fibra disattivata | Lo riceve dal router, anche dopo 1 o 2 minuti: cerca `PM5100` tra i suoi dispositivi |
| Alla WAN del router, fibra attiva | `192.168.1.1` fisso, non assegna indirizzi |

Se attivi la fibra mentre è collegato a una LAN, resta in attesa e parte solo quando sposti il cavo. Non riaccenderlo collegato a una LAN dopo aver attivato la fibra. L'IP automatico si spegne in **Rete → Fibra → Altri dati**.

## Collegarlo alla fibra

Ti servono i dati del vecchio ONT: seriale GPON e, se li conosci, modello, versione hardware e versione software.

1. Apri `http://192.168.1.1`, poi **Rete → Fibra**.
2. Scrivi i dati e spunta **Attiva la fibra**.
3. Premi **Salva & Applica** e aspetta 30 secondi.
4. Stacca la fibra dal vecchio ONT e lasciala staccata: due ONT con lo stesso seriale si disturbano.
5. Collega la fibra al PM5100 e il cavo di rete alla porta WAN del router. VLAN, PPPoE o DHCP si impostano sul router, come prima.

Lo stato deve diventare **O5**. Con la fibra attiva il PM5100 non assegna più indirizzi: per riaprire la pagina metti sul PC un IP fisso, per esempio `192.168.1.33`.

Se lo stato non arriva a O5 oppure ci arriva ma internet non va, e il vecchio ONT è uno ZTE, prova **Altri dati → Completa il modello con zeri**.

Usa solo i dati del tuo ONT, sulla tua linea.

## Grafici e velocità

**Stato → Fibra** mostra traffico, segnale e temperature degli ultimi 5 minuti, dell'ultima ora o delle ultime 24 ore. I dati stanno in memoria e ripartono da zero a ogni riavvio. La temperatura del processore è una stima: su alcuni esemplari manca la taratura del sensore.

L'accelerazione hardware è accesa di norma. Su una linea FiberCop da 2,5 Gbit/s ha dato 2,1 Gbit/s in download e 1 in upload, contro 0,6 e 0,4 senza. Si spegne da **Rete → Fibra → Altri dati**.

La pagina riprende lo stile di [Peter-Pon](https://github.com/metal-stress/peter-pon-openwrt-falcon).

## Aggiornare OpenWrt

Da **Sistema → Backup / Flash firmware**, caricando il nuovo `pm5100-openwrt-zyxel.bin`. Scrive solo nello slot di OpenWrt e le impostazioni restano. Non spuntare mai l'opzione che forza l'aggiornamento.

Se dopo l'aggiornamento la pagina Fibra sembra quella vecchia, è il browser: aprila in una finestra anonima o cancella i dati del sito `192.168.1.1`.

## Se lo lancio due volte?

Si ferma senza scrivere niente. Il bootloader scrive sempre nello slot non attivo, quindi una seconda installazione finirebbe sopra il firmware Zyxel. Per evitarlo il programma chiede prima al bootloader quale firmware è attivo, e invia il file solo se è quello Zyxel. Se non riceve risposta, si ferma.

Per vedere cosa risponderebbe senza installare niente, usa `controlla.bat`: ti fa scrivere `CONTROLLA`, chiede al PM5100 quale firmware usa e si ferma sempre prima di inviare il file. Anche qui bisogna togliere e ridare corrente.

Il controllo sta in questo programma: con altri strumenti Multiboot puoi ancora sovrascrivere il firmware originale.

## Se si ferma

| Messaggio | Cosa fare |
|---|---|
| Mancano dei file | Hai aperto lo ZIP senza estrarlo: **Estrai tutto** e riprova. |
| Python non è installato, oppure è troppo vecchio | Installalo dal link qui sopra e rilancia. |
| Il programma è già aperto | Usa l'altra finestra: due copie insieme non sono permesse. |
| Il file è rovinato | Riscarica lo ZIP. |
| Il PM5100 non ha risposto | Cavo diretto, togli la corrente e non il cavo, controlla antivirus e firewall, poi rilancia. |
| OpenWrt è già installato | È già a posto. Togli e ridai corrente. |
| Non riconosco il firmware attivo | Non è una versione prevista. Non è stato scritto nulla. |
| Non ho ricevuto l'esito | Aspetta 5 minuti, togli e ridai corrente, prova `http://192.168.1.1`. |

Se chiudi la finestra durante il passo 6, **non togliere corrente per 15 minuti**. Poi togli e ridai corrente e prova `http://192.168.1.1`.

Il programma scrive quello che fa in `installa.log`, nella sua cartella. Se chiedi aiuto, allega quel file: non contiene password né il seriale dell'ONT.

## Sorgenti

- [airoha_kernel, ramo `pm5100-t1`](https://github.com/itsmylife44/airoha_kernel/tree/pm5100-t1): Linux 6.18.71 con le modifiche per l'EN7523.
- [openwrt, ramo `pm5100-t1`](https://github.com/itsmylife44/openwrt/tree/pm5100-t1): supporto per il PM5100, salvataggio delle impostazioni e pagine LuCI.
- [Come compilare](compila/COMPILARE.md).

I due rami partono dal lavoro di [Sirherobrine23](https://github.com/Sirherobrine23), che ha scritto il supporto GPON e OMCI usato qui. La grafica riprende lo stile di Peter-Pon.

## Licenza

GPL-2.0, salvo dove i singoli file indicano altro.
