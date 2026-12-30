"""Installa OpenWrt sullo Zyxel PM5100 / PMG5100-T1 col solo cavo di rete, SENZA UART.

Uso (Windows):  doppio clic su installa.bat   oppure   python installa_openwrt.py

Solo controllo, non installa mai:  doppio clic su controlla.bat

Usa il Multiboot del bootloader Zyxel (formato zycast, bmork/zyxel-hacks).
Non serve nessuna libreria oltre a Python.

PROTEZIONE DEL FIRMWARE ORIGINALE
Il bootloader scrive sempre nello slot NON attivo: con OpenWrt gia' attivo
finirebbe sopra il firmware Zyxel. Percio':
1. si invia solo il primo pezzo; il bootloader risponde con la versione che sta
   nello slot attivo. Se non e' Zyxel, o se non risponde, ci si ferma;
2. quel primo pezzo non viene mai rimandato col resto del file. Se l'apparecchio
   si riavvia, il file resta incompleto e il bootloader non puo' scriverlo;
3. gira una sola copia del programma alla volta: una seconda, ferma al punto 1,
   rimanderebbe il primo pezzo mentre la prima sta installando.
Non togliere questi controlli.
"""
import ctypes
import hashlib
import json
import os
import re
import socket
import struct
import subprocess
import sys
import tempfile
import threading
import time
import traceback
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
VERSION = "1.1"
SAVED = os.path.join(HERE, "rete-da-ripristinare.json")
LOG = os.path.join(HERE, "installa.log")
IMAGE = "pm5100-openwrt-zyxel.bin"
SHA256 = "0da5e5d244f17d3aef9f362f767357fe55d488f28126578824235ff008138fd9"
MODEL = bytes.fromhex("04050f04")
GROUP, PORT = "225.0.0.0", 5631
STATUS_GROUP, STATUS_PORT = "225.0.0.1", 5632
CHUNK, RAS = 1024, 0x04
STOCK = re.compile(r"V5\.\d+\(ACOB\.\d+\)")     # firmware Zyxel di questo modello
PRODUCT = re.compile(r"PMG?5100")
PAUSE = 0.002       # secondi tra due pacchetti
OFF_TIME = 180      # attesa che venga tolta corrente
ASK_TIME = 120      # attesa della risposta del bootloader
SEND_TIME = 780     # il bootloader rinuncia da solo dopo 720 secondi
READ_AFTER = 4      # secondi di registrazione prima di rileggere la risposta
READ_FIRST = 35     # durante l'invio: prima lettura (il file ci mette circa 20 secondi)
READ_EVERY = 20     # durante l'invio: letture successive
BOOT_TIME = 240     # attesa del primo avvio di OpenWrt
ROUTER = "192.168.1.1"
RULE = "Installer OpenWrt PM5100 (temporanea)"


CHECK_ONLY = "controlla" in sys.argv[1:]    # si ferma sempre prima di inviare il file
RELAUNCHED = 10     # codice di uscita: il programma continua in un'altra finestra
writing = False     # True mentre il file viene inviato: togliere corrente e' pericoloso


class Stop(Exception):
    """Ci si ferma con una spiegazione per chi usa il programma."""


def log(text):
    """Diario per chi chiede aiuto. Se non si puo' scrivere, pazienza."""
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            # la cartella dell'utente contiene il suo nome: nel diario non serve
            for line in str(text).replace(os.path.expanduser("~"), "~").splitlines():
                f.write(time.strftime("%Y-%m-%d %H:%M:%S  ") + line + "\n")
    except OSError:
        pass


def say(text=""):
    log(text)
    try:
        print(text, flush=True)
    except UnicodeEncodeError:              # nomi di schede che la finestra non sa scrivere
        print(str(text).encode("ascii", "replace").decode(), flush=True)


def ask(text):
    try:
        answer = input(text).strip()
    except EOFError:
        raise Stop("Non posso leggere la tastiera: avvia il programma con installa.bat.") from None
    log(text.strip() + " " + answer)
    return answer


def title(text):
    say("\n" + "=" * 64 + "\n" + text + "\n" + "=" * 64)


def crc(data):
    return ~zlib.crc32(data) & 0xffffffff


def check_image(data):
    """Gli stessi controlli del bootloader, prima di toccare l'apparecchio."""
    if len(data) < 4096 or data[:4] != b"HDR2":
        return "non e' un file nel formato Zyxel"
    size, total, body = struct.unpack_from("<III", data, 4)
    head = data[:368] + bytes(4)
    if size != 372 or total != len(data) or total > 0x2000000:
        return "dimensioni sbagliate"
    if body != crc(data[372:]) or struct.unpack_from("<I", data, 368)[0] != crc(head):
        return "file rovinato (checksum)"
    if data[0x118:0x11c] != MODEL:
        return "file per un altro modello"
    if data[372:376] != b"\xd0\x0d\xfe\xed":
        return "manca il contenitore FIT"
    if any(name + b"\0" not in data for name in (b"fdt@1", b"kernel@1", b"filesystem@1")):
        return "mancano le parti che U-Boot cerca"
    return None


def packets(data, kind=RAS):
    out = []
    for n in range((len(data) + CHUNK - 1) // CHUNK):
        part = data[n * CHUNK:(n + 1) * CHUNK]
        s = sum(part)
        s = (s + (s >> 16)) & 0xffff
        out.append(struct.pack(">4sHIIIHBB2sB7s", b"zyx\0", s, n, len(part), len(data),
                               0, kind, kind, bytes(2), 0, bytes(7)) + part.ljust(CHUNK, b"\0"))
    return out


def parse_status(packet):
    """Messaggio del bootloader: esito (0 errore, 1 in corso, 2 riuscito) e versione."""
    if len(packet) != 128 or packet[:4] != b"zyx\0":
        return None

    def text(a, b):
        return packet[a:b].split(b"\0")[0].decode("latin1")
    return {"code": packet[100], "product": text(20, 52), "version": text(58, 90)}


def refuse(status):
    """Motivo per NON installare, o None se nello slot attivo c'e' il firmware Zyxel."""
    if status["code"] != 1:
        return "Il bootloader ha segnalato un errore."
    if not PRODUCT.match(status["product"]):
        return "Questo apparecchio non e' un PM5100 (%s)." % (status["product"] or "senza nome")
    if status["version"].startswith("OpenWrt"):
        return ("OpenWrt e' GIA' installato. Rifare l'installazione cancellerebbe il "
                "firmware Zyxel originale.")
    if not STOCK.match(status["version"]):
        return "Non riconosco il firmware attivo (%s)." % (status["version"] or "vuoto")
    return None


class Sender(threading.Thread):
    """Manda il file in cerchio finche' non viene fermato.

    Quando il PM5100 si spegne, Windows toglie l'indirizzo alla scheda: in quel
    caso riapre la rete e riprova, senza perdere i 5 secondi del bootloader.
    """

    def __init__(self, connect, pkts, pause=PAUSE):
        super().__init__(daemon=True)
        self.connect, self.pkts, self.pause = connect, pkts, pause
        self.halt, self.sent = threading.Event(), 0

    def run(self):
        sock, n, nxt = None, 0, time.perf_counter()
        while not self.halt.is_set():
            try:
                sock = sock or self.connect()
                sock.sendto(self.pkts[n], (GROUP, PORT))
            except OSError:
                if sock:
                    sock.close()
                sock = None
                time.sleep(0.05)
                continue
            self.sent += 1
            n = (n + 1) % len(self.pkts)
            nxt = max(nxt + self.pause, time.perf_counter() - 0.05)
            while time.perf_counter() < nxt:
                time.sleep(0)
        if sock:
            sock.close()


def open_sender(ip):
    tx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        tx.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(ip))
        tx.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)
        tx.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_LOOP, 0)
        tx.bind((ip, 0))
    except OSError:
        tx.close()
        raise
    return tx


class Listener:
    """Ascolta il bootloader. Riapre spesso, perche' la rete va e viene all'accensione."""

    def __init__(self, ip):
        self.ip, self.socks, self.last = ip, [], 0

    def poll(self):
        if time.monotonic() - self.last > 0.5:
            self.last = time.monotonic()
            rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                rx.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                rx.bind(("", STATUS_PORT))
                rx.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP,
                              socket.inet_aton(STATUS_GROUP) + socket.inet_aton(self.ip))
                rx.setblocking(False)
                self.socks.append(rx)
            except OSError:
                rx.close()
            if len(self.socks) > 8:
                self.socks.pop(0).close()
        found = []
        for rx in self.socks:
            try:
                while True:
                    st = parse_status(rx.recv(2048))
                    if st and st not in found:
                        found.append(st)
            except OSError:
                pass
        return found


def status_from_text(text):
    """Estrae i messaggi del bootloader dal testo esadecimale di pktmon."""
    found, frame = [], b""
    for line in text.splitlines() + ["\t0x0000:"]:
        m = re.match(r"\s*0x([0-9a-f]{4}):((?:\s+[0-9a-f]{2,4})*)\s*$", line)
        if not m:
            continue
        if m[1] == "0000":
            # Ethernet 14 + IP 20 + UDP 8
            if frame[12:14] == b"\x08\x00" and frame[36:38] == struct.pack(">H", STATUS_PORT):
                st = parse_status(frame[42:170])
                if st and st not in found:
                    found.append(st)
            frame = b""
        frame += bytes.fromhex(m[2].replace(" ", ""))
    return found


class Capture:
    """Legge le risposte col monitor di pacchetti di Windows (pktmon).

    Il bootloader risponde una volta sola, pochi millesimi di secondo dopo che il
    cavo si collega: Windows non e' ancora pronto e scarta il messaggio prima che
    arrivi al programma. pktmon lo vede perche' lavora sulla scheda di rete.
    """

    def __init__(self):
        self.dir, self.on, self.count = tempfile.mkdtemp(prefix="pm5100-"), False, 0

    def start(self):
        self.count += 1
        self.etl = os.path.join(self.dir, "%d.etl" % self.count)
        pktmon("filter", "add", RULE, "-t", "UDP", "-p", str(STATUS_PORT))
        self.on = pktmon("start", "--capture", "--comp", "nics", "--pkt-size", "0",
                         "--file-name", self.etl)
        self.since = time.monotonic()
        return self.on

    def stop(self):
        if self.on:
            self.on = False
            pktmon("stop")
            pktmon("filter", "remove")

    def take(self, again=True):
        """Chiude la registrazione, ne apre subito un'altra e legge quella chiusa."""
        if not self.on:
            return []
        etl, txt = self.etl, self.etl[:-3] + "txt"
        self.stop()
        if again:
            self.start()
        pktmon("etl2txt", etl, "--out", txt, "--hex")
        try:
            with open(txt, "rb") as f:
                raw = f.read()
        except OSError:
            return []
        utf16 = raw[:2] in (b"\xff\xfe", b"\xfe\xff")
        return status_from_text(raw.decode("utf-16" if utf16 else "utf-8", "replace"))


# ---------------------------------------------------------------- rete del PC

def run(args):
    r = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return r.returncode, r.stdout.strip()


def powershell(script):
    try:
        code, out = run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
                         "[Console]::OutputEncoding=[Text.Encoding]::UTF8;" + script])
        if not code and not out:
            return []
        data = json.loads(out)
    except (OSError, ValueError) as e:
        log("powershell: %r" % e)
        raise Stop("Windows non mi ha dato le informazioni sulla rete (PowerShell non risponde).\n"
                   "Riavvia il PC e riprova.") from e
    return data if isinstance(data, list) else [data]


def cards():
    """Schede Ethernet fisiche (niente Wi-Fi, Bluetooth o schede virtuali)."""
    return powershell(
        "Get-NetAdapter -Physical | Where-Object { $_.MediaType -eq '802.3' -and "
        "$_.InterfaceDescription -notmatch 'Bluetooth|Wi-Fi|Wireless' } | "
        "Select-Object Name,InterfaceDescription,ifIndex,Status | ConvertTo-Json -Compress")


def addresses():
    return powershell("Get-NetIPAddress -AddressFamily IPv4 | Select-Object IPAddress,"
                      "PrefixLength,ifIndex | ConvertTo-Json -Compress")


def read_config(index):
    got = powershell(
        "$i=Get-NetIPInterface -ifIndex %d -AddressFamily IPv4;"
        "$a=@(Get-NetIPAddress -ifIndex %d -AddressFamily IPv4 -PrefixOrigin Manual "
        "-ErrorAction SilentlyContinue | ForEach-Object { \"$($_.IPAddress)/$($_.PrefixLength)\" });"
        "$g=@(Get-NetRoute -ifIndex %d -DestinationPrefix 0.0.0.0/0 -ErrorAction SilentlyContinue"
        " | ForEach-Object { $_.NextHop });"
        "[pscustomobject]@{index=%d;dhcp=($i.Dhcp -eq 'Enabled');dad=[int]$i.DadTransmits;"
        "addr=$a;gw=$g} | ConvertTo-Json -Compress" % ((index,) * 4))
    if not got:
        raise Stop("Non riesco a leggere le impostazioni della scheda di rete.\n"
                   "Se usi macchine virtuali (Hyper-V), togli il ponte da questa scheda.")
    return got[0]


def pktmon(*args):
    try:
        return run(["pktmon"] + list(args))[0] == 0
    except OSError:
        return False


def netsh(*args):
    return run(["netsh"] + list(args))[0] == 0


def mask(prefix):
    return socket.inet_ntoa(struct.pack(">I", 0xffffffff << (32 - int(prefix)) & 0xffffffff))


def restore_commands(cfg):
    """Comandi per rimettere la scheda com'era."""
    name = "name=%d" % cfg["index"]
    out = [["interface", "ipv4", "set", "interface", "interface=%d" % cfg["index"],
            "dadtransmits=%d" % cfg["dad"], "store=active"]]
    if cfg["dhcp"] or not cfg["addr"]:
        out.append(["interface", "ipv4", "set", "address", name, "source=dhcp"])
    else:
        for n, a in enumerate(cfg["addr"]):
            ip, prefix = a.split("/")
            cmd = ["interface", "ipv4", "add" if n else "set", "address", name]
            cmd += [] if n else ["source=static"]
            cmd += ["address=" + ip, "mask=" + mask(prefix)]
            if not n and cfg["gw"]:
                cmd.append("gateway=" + cfg["gw"][0])
            out.append(cmd)
    out.append(["advfirewall", "firewall", "delete", "rule", "name=" + RULE])
    return out


def restore_network():
    if not os.path.exists(SAVED):
        return
    try:
        with open(SAVED, encoding="utf-8") as f:
            cfg = json.load(f)
        commands = restore_commands(cfg)
    except (ValueError, KeyError, TypeError) as e:
        log("rete salvata illeggibile: %r" % e)
        os.remove(SAVED)
        say("ATTENZIONE: non riesco a leggere le vecchie impostazioni di rete del PC.\n"
            "Se internet non va, metti la scheda Ethernet in automatico (DHCP).")
        return
    pktmon("stop")                      # solo se una prova si e' interrotta a meta'
    pktmon("filter", "remove")
    ok = [netsh(*c) for c in commands]
    if ok[1]:
        os.remove(SAVED)
        say("Rete del PC rimessa com'era.")
    else:
        say("ATTENZIONE: non sono riuscito a rimettere la rete del PC com'era.\n"
            "Rilancia il programma, oppure metti la scheda Ethernet in automatico (DHCP).")


def save_config(cfg):
    """Annota com'era la scheda, prima di cambiarla."""
    try:
        with open(SAVED, encoding="utf-8") as f:
            if json.load(f)["index"] == cfg["index"]:
                return      # ripristino precedente non riuscito: quelle buone sono le vecchie
    except (OSError, ValueError, KeyError, TypeError):
        pass
    with open(SAVED + ".tmp", "w", encoding="utf-8") as f:
        json.dump(cfg, f)
    os.replace(SAVED + ".tmp", SAVED)


def prepare_network(index, used):
    """Mette 192.168.1.x sulla scheda scelta. Ritorna l'indirizzo."""
    ip = next(("192.168.1.%d" % n for n in range(33, 60) if "192.168.1.%d" % n not in used), None)
    if not ip:
        raise Stop("Non trovo un indirizzo libero: spegni il Wi-Fi e le VPN, poi rilancia.")
    save_config(read_config(index))
    # senza la verifica dei doppioni l'indirizzo e' subito pronto: il bootloader
    # ascolta solo per 5 secondi
    netsh("interface", "ipv4", "set", "interface", "interface=%d" % index,
          "dadtransmits=0", "store=active")
    if not netsh("interface", "ipv4", "set", "address", "name=%d" % index, "source=static",
                 "address=" + ip, "mask=255.255.255.0"):
        raise Stop("Windows non mi ha lasciato impostare l'indirizzo sulla scheda di rete.")
    netsh("advfirewall", "firewall", "delete", "rule", "name=" + RULE)
    if not netsh("advfirewall", "firewall", "add", "rule", "name=" + RULE, "dir=in",
                 "action=allow", "protocol=UDP", "localport=%d" % STATUS_PORT):
        say("Nota: non ho potuto aprire la porta nel firewall. Se Windows chiede, consenti.")
    return ip


def link_up(index):
    """True se il cavo e' collegato a un apparecchio acceso (MIB_IF_ROW2)."""
    row = ctypes.create_string_buffer(1352)
    struct.pack_into("<I", row, 8, index)
    if ctypes.windll.iphlpapi.GetIfEntry2(row):
        return False
    return struct.unpack_from("<I", row, 1164)[0] == 1


# ------------------------------------------------------------- installazione

def wait_link(link, want, seconds):
    """Aspetta che il collegamento vada giu' (o su) e ci resti per 1 secondo."""
    end, since = time.monotonic() + seconds, None
    while time.monotonic() < end:
        if bool(link()) == want:
            since = since or time.monotonic()
            if time.monotonic() - since >= 1:
                return True
        else:
            since = None
        time.sleep(0.1)
    return False


def ask_active(listener, capture, link):
    """Aspetta che il bootloader dica cosa c'e' nello slot attivo."""
    end, up = time.monotonic() + ASK_TIME, None
    while time.monotonic() < end:
        found = listener.poll()
        if link():
            up = up or time.monotonic()
            # la risposta arriva subito dopo il collegamento: poi si rilegge ogni tanto
            if not found and time.monotonic() - max(up, capture.since) > READ_AFTER:
                found = capture.take()
        else:
            up = None
        if found:
            return found[0]
        time.sleep(0.005)
    raise Stop(
        "Il PM5100 non ha risposto. Per sicurezza NON ho inviato il firmware:\n"
        "non e' stato scritto nulla. Controlla che:\n"
        "  - il cavo vada direttamente dal PC al PM5100, senza switch in mezzo;\n"
        "  - tu abbia tolto la CORRENTE, non il cavo di rete;\n"
        "  - antivirus o firewall non blocchino Python.\n"
        "Poi togli e ridai corrente al PM5100 e rilancia.")


def install(connect, listener, capture, link, pkts):
    global writing
    title("PASSO 4 - TOGLI CORRENTE AL PM5100")
    say("Stacca l'alimentatore del PM5100. Lascia collegato il cavo di rete.\n"
        "Aspetto... (me ne accorgo da solo)")
    probe = Sender(connect, [pkts[0]], 0.02)    # solo il primo pezzo: non puo' scrivere
    probe.start()
    try:
        if not wait_link(link, False, OFF_TIME):
            raise Stop("Il PM5100 risulta ancora acceso. Non e' stato scritto nulla.")
        title("PASSO 5 - RIDAI CORRENTE AL PM5100")
        say("Aspetta 5 secondi, ricollega l'alimentatore UNA VOLTA SOLA e non toccare altro.\n"
            "Aspetto il bootloader...")
        status = ask_active(listener, capture, link)
    finally:
        probe.halt.set()
        probe.join(5)
    say("Trovato: %s, firmware attivo: %s" % (status["product"], status["version"] or "?"))
    why = refuse(status)
    if why:
        raise Stop(why + "\nMi fermo: NON e' stato scritto nulla.\n"
                         "Per far ripartire il PM5100 togli e ridai corrente.")
    if CHECK_ONLY:
        raise Stop("SOLO CONTROLLO: qui l'installazione sarebbe permessa.\n"
                   "Mi fermo comunque: NON e' stato scritto nulla.\n"
                   "Per far ripartire il PM5100 togli e ridai corrente.")
    title("PASSO 6 - INSTALLAZIONE IN CORSO: NON TOGLIERE CORRENTE")
    say("Non staccare il cavo e non chiudere questa finestra. Possono volerci alcuni minuti.")
    writing = True
    sender = Sender(connect, pkts[1:])          # mai il primo pezzo: vedi in cima
    sender.start()
    start = shown = time.monotonic()
    read = start + READ_FIRST
    try:
        while time.monotonic() - start < SEND_TIME:
            codes = [x["code"] for x in listener.poll()]
            if time.monotonic() > read:
                codes += [x["code"] for x in capture.take()]
                read = time.monotonic() + READ_EVERY
            if 2 in codes:
                writing = False
                say("SCRITTURA RIUSCITA.")
                return
            if 0 in codes:
                writing = False
                raise Stop("Il PM5100 ha rifiutato il file o non e' riuscito a scriverlo.\n"
                           "Il firmware Zyxel e' rimasto attivo: togli e ridai corrente.")
            if time.monotonic() - shown >= 15:
                shown = time.monotonic()
                say("  ...in corso da %d secondi, lascia tutto collegato" % (shown - start))
            time.sleep(0.01)
    finally:
        sender.halt.set()
        sender.join(5)
    raise Stop("Non ho ricevuto l'esito. Il bootloader a questo punto ha finito o ha rinunciato:\n"
               "aspetta ancora 5 minuti, poi togli e ridai corrente e apri http://%s\n"
               "Se non si apre OpenWrt puoi rilanciare: il programma ricontrolla prima di scrivere."
               % ROUTER)


def openwrt_answers(ip):
    try:
        with socket.create_connection((ROUTER, 80), 2, (ip, 0)) as s:
            s.sendall(b"GET / HTTP/1.0\r\nHost: 192.168.1.1\r\n\r\n")
            data = b""
            while len(data) < 20000:
                part = s.recv(4096)
                if not part:
                    break
                data += part
        return b"luci" in data.lower()
    except OSError:
        return False


def first_boot(link, answers):
    title("PASSO 7 - RIAVVIA IL PM5100")
    say("Stacca l'alimentatore del PM5100. Aspetto...")
    if not wait_link(link, False, OFF_TIME):
        raise Stop("OpenWrt e' installato, ma il PM5100 non e' stato spento:\n"
                   "togli e ridai corrente, aspetta 2 minuti e apri http://%s" % ROUTER)
    say("Ora ricollegalo. Aspetto l'avvio di OpenWrt (1-2 minuti)...")
    end = time.monotonic() + BOOT_TIME
    while time.monotonic() < end:
        if answers():
            return
        time.sleep(1)
    raise Stop("OpenWrt e' stato scritto ma la pagina non risponde ancora.\n"
               "Aspetta 2 minuti e prova ad aprire http://%s" % ROUTER)


def choose_card(found):
    if not found:
        raise Stop("Questo PC non ha una porta Ethernet utilizzabile.\n"
                   "Serve una porta di rete o un adattatore USB-Ethernet: il Wi-Fi non va bene.")
    if len(found) == 1:
        return found[0]
    say("Quale porta e' collegata al PM5100?")
    for n, c in enumerate(found, 1):
        say("  %d) %s - %s [%s]" % (n, c["Name"], c["InterfaceDescription"],
                                    "collegata" if c["Status"] == "Up" else "scollegata"))
    while True:
        a = ask("Scrivi il numero e premi Invio: ")
        if a.isdigit() and 1 <= int(a) <= len(found):
            return found[int(a) - 1]


INTRO = """
COSA FA
- Installa OpenWrt nello slot libero. Il firmware Zyxel resta nell'altro slot.
- Se OpenWrt e' gia' installato si ferma senza scrivere niente.

DA SAPERE PRIMA
- E' SPERIMENTALE: lo fai a tuo rischio.
- Le IMPOSTAZIONI Zyxel (configurazione, password cambiate) vengono cancellate.
- Per tornare al firmware Zyxel al momento serve la UART.
- Dopo l'installazione l'ONT non si collega da solo alla fibra: i dati del tuo
  vecchio ONT si mettono nella pagina web, in Rete -> Fibra.
- Se dimentichi la password di OpenWrt o cambi male l'IP, per ora serve la UART."""

INTRO_CHECK = """
Chiede al PM5100 quale firmware sta usando e ti dice se si puo' installare.
NON installa niente. Dovrai togliere e ridare corrente al PM5100."""

CHANGES = """
COSA CAMBIA SUL PC (alla fine rimette tutto com'era)
- Imposta un indirizzo IP sulla porta Ethernet.
- Apre nel firewall la porta UDP %d, per sentire la risposta del PM5100.
- Registra i pacchetti di quella sola porta col monitor di Windows (pktmon).""" % STATUS_PORT


def steps(pkts):
    title("SOLO CONTROLLO: NON INSTALLA NIENTE" if CHECK_ONLY else
          "INSTALLAZIONE DI OPENWRT SU ZYXEL PM5100 / PMG5100-T1")
    say((INTRO_CHECK if CHECK_ONLY else INTRO) + "\n" + CHANGES)
    word = "CONTROLLA" if CHECK_ONLY else "INSTALLA"
    if ask("\nPer continuare scrivi %s e premi Invio: " % word).upper() != word:
        raise Stop("Annullato. Non e' stato cambiato nulla.")

    title("PASSO 1 - STACCA LA FIBRA")
    ask("Togli il cavo della fibra dal PM5100, poi premi Invio: ")
    title("PASSO 2 - COLLEGA IL CAVO DI RETE")
    say("Collega il cavo DIRETTAMENTE dalla porta Ethernet del PC al PM5100.\n"
        "Non passare da router, modem o switch. Accendi il PM5100.")
    ask("Aspetta 1 minuto, poi premi Invio: ")
    card = choose_card(cards())
    index = card["ifIndex"]
    if not wait_link(lambda: link_up(index), True, 30):
        raise Stop("La porta '%s' risulta scollegata: controlla il cavo e che il PM5100 "
                   "sia acceso." % card["Name"])

    title("PASSO 3 - IMPOSTO L'INDIRIZZO IP DEL PC")
    here = addresses()
    ip = prepare_network(index, {a["IPAddress"] for a in here if a["ifIndex"] != index})
    say("Porta '%s': indirizzo %s impostato. Non devi fare niente." % (card["Name"], ip))
    same = any(a["IPAddress"].startswith("192.168.1.") and a["ifIndex"] != index for a in here)

    capture = Capture()
    if not capture.start():
        say("Nota: il monitor di pacchetti di Windows non parte; provo lo stesso.")
    try:
        install(lambda: open_sender(ip), Listener(ip), capture, lambda: link_up(index), pkts)
    finally:
        capture.stop()
    first_boot(lambda: link_up(index), lambda: openwrt_answers(ip))
    with open(SAVED, encoding="utf-8") as f:
        fixed = not json.load(f)["dhcp"]
    title("FATTO: OPENWRT E' INSTALLATO")
    say("""
1. Lascia il cavo collegato dal PC al PM5100 e aspetta 20 secondi.%s
2. Apri nel browser:  http://%s
3. Utente: root     Password: vuota (premi solo Accedi)%s

4. Metti subito una password: Sistema -> Amministrazione. Annotala, perche' se
   la dimentichi serve la UART.
5. Metti i dati del tuo vecchio ONT in Rete -> Fibra. I passaggi per
   collegarlo alla fibra sono in LEGGIMI.md.
""" % ("\n   Spegni il Wi-Fi del PC: la tua rete di casa usa gli stessi indirizzi." if same else "",
       ROUTER,
       "\n   La tua scheda usa un IP fisso: per aprire la pagina mettila in automatico (DHCP)."
       if fixed else ""))


def is_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except (AttributeError, OSError):
        return False


def only_copy():
    """False se il programma e' gia' aperto. Il blocco cade da solo alla chiusura."""
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.restype = ctypes.c_void_p
    handle = kernel.CreateMutexW(None, False, "Global\\pm5100-openwrt-installer")
    return bool(handle) and ctypes.get_last_error() != 183      # ERROR_ALREADY_EXISTS


def load_image():
    """Controlla i file prima di chiedere qualsiasi cosa all'utente."""
    try:
        with open(os.path.join(HERE, IMAGE), "rb") as f:
            data = f.read()
    except FileNotFoundError:
        raise Stop("Manca il file %s.\nEstrai tutto lo ZIP in una cartella e riprova da li'."
                   % IMAGE) from None
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise Stop("Il file %s e' rovinato o e' di un'altra versione: riscarica lo ZIP." % IMAGE)
    err = check_image(data)
    if err:
        raise Stop("File non valido: " + err)
    return data


def check_folder():
    """Le impostazioni di rete si salvano qui: senza, non si potrebbero rimettere."""
    try:
        with tempfile.TemporaryFile(dir=HERE) as f:
            f.write(b"ok")
    except OSError as e:
        raise Stop("Non posso scrivere in questa cartella:\n  %s\n"
                   "Sposta la cartella sul Desktop e riprova." % HERE) from e


def warn_power():
    if writing:
        say("\nL'INSTALLAZIONE ERA IN CORSO: NON togliere corrente al PM5100 per 15 minuti.\n"
            "Poi togli e ridai corrente e apri http://%s. Se non si apre OpenWrt, rilancia:\n"
            "il programma ricontrolla tutto prima di scrivere." % ROUTER)
    else:
        say("\nIl PM5100 non stava scrivendo: puoi togliere e ridare corrente.")


def main():
    if os.name != "nt":
        sys.exit("Per ora questo programma funziona solo su Windows.")
    if sys.version_info < (3, 8):
        sys.exit("Serve Python 3.8 o piu' nuovo: https://www.python.org/downloads/")
    if not is_admin():
        print("Per impostare l'indirizzo IP servono i permessi di amministratore.\n"
              "Rispondi SI alla finestra di Windows: il programma continua in una finestra nuova.")
        args = subprocess.list2cmdline([os.path.abspath(__file__)] + sys.argv[1:])
        if ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, args, HERE, 1) <= 32:
            sys.exit("Permesso negato: non e' stato cambiato nulla.")
        return RELAUNCHED
    if not only_copy():
        print("Il programma e' gia' aperto in un'altra finestra: usa quella.")
        input("\nPremi Invio per chiudere.")
        return 1
    log("=" * 40)
    log("versione %s, immagine %s, Python %s, Windows %s%s" % (
        VERSION, SHA256[:8], sys.version.split()[0], sys.getwindowsversion().build,
        ", solo controllo" if CHECK_ONLY else ""))
    code = 1
    try:
        check_folder()
        data = load_image()
        restore_network()               # se una prova precedente si e' interrotta
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)      # niente sospensione
        steps(packets(data))
        code = 0
    except Stop as e:
        log(traceback.format_exc())
        title("FERMATO")
        say(str(e))
    except KeyboardInterrupt:
        title("INTERROTTO DA TE")
        warn_power()
    except Exception as e:              # la finestra non deve chiudersi senza spiegare
        log(traceback.format_exc())
        title("ERRORE IMPREVISTO")
        say("%s: %s" % (type(e).__name__, e))
        warn_power()
    finally:
        try:
            restore_network()
        except Exception as e:
            log(traceback.format_exc())
            say("Non riesco a rimettere la rete com'era (%s).\n"
                "Metti la scheda Ethernet in automatico (DHCP)." % e)
        if code:
            say("\nSe chiedi aiuto, allega il file installa.log che trovi in questa cartella.")
        try:
            input("\nPremi Invio per chiudere.")
        except (EOFError, KeyboardInterrupt):
            pass
    return code


if __name__ == "__main__":
    sys.exit(main())
