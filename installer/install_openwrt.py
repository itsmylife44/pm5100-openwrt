"""Install OpenWrt on the Zyxel PM5100 / PMG5100-T1 over Ethernet, WITHOUT a UART.

Windows:       double-click install.bat
Mac and Linux: python3 install_openwrt.py

Check only, never installs: check.bat, or python3 install_openwrt.py check

It uses the Multiboot feature of the Zyxel bootloader (zycast format,
bmork/zyxel-hacks). Python is the only requirement.

HOW THE ORIGINAL FIRMWARE IS PROTECTED
The bootloader always writes to the slot that is NOT active. With OpenWrt already
active it would overwrite the Zyxel firmware. So:
1. only the first piece is sent, and the bootloader answers with the version in
   the active slot. If that is not Zyxel, or there is no answer, we stop;
2. that first piece is never sent again with the rest of the file. If the device
   restarts, the file stays incomplete and the bootloader cannot write it;
3. only one copy of this program can run at a time: a second one waiting at
   point 1 would send the first piece again while the first copy is installing.
Do not remove these checks.
"""
import ctypes
import errno
import hashlib
import json
import os
import platform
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

if os.name != "nt":
    import fcntl

WINDOWS, MAC = os.name == "nt", sys.platform == "darwin"
HERE = os.path.dirname(os.path.abspath(__file__))
VERSION = "dev"        # filled in by build/package.py
SAVED = os.path.join(HERE, "network-to-restore.json")
LOG = os.path.join(HERE, "install.log")
IMAGE = "pm5100-openwrt-zyxel.bin"
SHA256 = ""            # filled in by build/package.py
MODEL = bytes.fromhex("04050f04")
GROUP, PORT = "225.0.0.0", 5631
STATUS_GROUP, STATUS_PORT = "225.0.0.1", 5632
CHUNK, RAS = 1024, 0x04
STOCK = re.compile(r"V5\.\d+\(ACOB\.\d+\)")     # Zyxel firmware for this model
PRODUCT = re.compile(r"PMG?5100")
PAUSE = 0.002       # seconds between two packets
OFF_TIME = 180      # wait for the power to be removed
ASK_TIME = 120      # wait for the bootloader to answer
SEND_TIME = 780     # the bootloader gives up by itself after 720 seconds
READ_AFTER = 4      # seconds of capture before reading the answer again
READ_FIRST = 35     # while sending: first read (the file takes about 20 seconds)
READ_EVERY = 20     # while sending: later reads
BOOT_TIME = 240     # wait for the first OpenWrt boot
ROUTER = "192.168.1.1"
RULE = "PM5100 OpenWrt installer (temporary)"


CHECK_ONLY = "check" in sys.argv[1:]        # always stops before sending the file
RELAUNCHED = 10     # exit code: the program continues in another window
writing = False     # True while the file is being sent: removing power is dangerous


class Stop(Exception):
    """Stop, with an explanation for the user."""


def log(text):
    """Log for people who ask for help. A write failure is not fatal."""
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            # the home folder contains the user's name: keep it out of the log
            home = os.path.expanduser("~" + os.environ.get("SUDO_USER", ""))
            for line in str(text).replace(home, "~").splitlines():
                f.write(time.strftime("%Y-%m-%d %H:%M:%S  ") + line + "\n")
    except OSError:
        pass


def say(text=""):
    log(text)
    try:
        print(text, flush=True)
    except UnicodeEncodeError:              # adapter names this console cannot print
        print(str(text).encode("ascii", "replace").decode(), flush=True)


def ask(text):
    try:
        answer = input(text).strip()
    except EOFError:
        raise Stop("Cannot read the keyboard: start the program with %s."
                   % ("install.bat" if WINDOWS else "python3 install_openwrt.py")) from None
    log(text.strip() + " " + answer)
    return answer


def title(text):
    say("\n" + "=" * 64 + "\n" + text + "\n" + "=" * 64)


def crc(data):
    return ~zlib.crc32(data) & 0xffffffff


def check_image(data):
    """The bootloader's own checks, before touching the device."""
    if len(data) < 4096 or data[:4] != b"HDR2":
        return "not a Zyxel format file"
    size, total, body = struct.unpack_from("<III", data, 4)
    head = data[:368] + bytes(4)
    if size != 372 or total != len(data) or total > 0x2000000:
        return "wrong size"
    if body != crc(data[372:]) or struct.unpack_from("<I", data, 368)[0] != crc(head):
        return "damaged file (checksum)"
    if data[0x118:0x11c] != MODEL:
        return "file for another model"
    if data[372:376] != b"\xd0\x0d\xfe\xed":
        return "the FIT container is missing"
    if any(name + b"\0" not in data for name in (b"fdt@1", b"kernel@1", b"filesystem@1")):
        return "parts that U-Boot looks for are missing"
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
    """Bootloader message: result (0 error, 1 in progress, 2 success) and version."""
    if len(packet) != 128 or packet[:4] != b"zyx\0":
        return None

    def text(a, b):
        return packet[a:b].split(b"\0")[0].decode("latin1")
    return {"code": packet[100], "product": text(20, 52), "version": text(58, 90)}


def status_from_frame(frame):
    """The same message, inside an Ethernet frame (Ethernet 14 + IP 20 + UDP 8)."""
    if frame[12:14] != b"\x08\x00" or frame[36:38] != struct.pack(">H", STATUS_PORT):
        return None
    return parse_status(frame[42:170])


def refuse(status):
    """Why NOT to install, or None if the active slot holds the Zyxel firmware."""
    if status["code"] != 1:
        return "The bootloader reported an error."
    if not PRODUCT.match(status["product"]):
        return "This device is not a PM5100 (%s)." % (status["product"] or "no name")
    if status["version"].startswith("OpenWrt"):
        return ("OpenWrt is ALREADY installed. Installing it again would erase the "
                "original Zyxel firmware.")
    if not STOCK.match(status["version"]):
        return "The active firmware is not one this program knows (%s)." % (status["version"] or "empty")
    return None


class Sender(threading.Thread):
    """Sends the file in a loop until it is told to stop.

    When the PM5100 powers off, Windows removes the address from the adapter. It
    then reopens the socket and retries, to stay inside the bootloader's 5 seconds.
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


def open_sender(ip, _index):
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
    """Listens to the bootloader. Reopens often, because the link comes and goes at power-on."""

    def __init__(self, ip, _index):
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
    """Extracts the bootloader messages from the hex text written by pktmon."""
    found, frame = [], b""
    for line in text.splitlines() + ["\t0x0000:"]:
        m = re.match(r"\s*0x([0-9a-f]{4}):((?:\s+[0-9a-f]{2,4})*)\s*$", line)
        if not m:
            continue
        if m[1] == "0000":
            st = status_from_frame(frame)
            if st and st not in found:
                found.append(st)
            frame = b""
        frame += bytes.fromhex(m[2].replace(" ", ""))
    return found


class Capture:
    """Reads the answers with the Windows packet monitor (pktmon).

    The bootloader answers once, a few milliseconds after the link comes up.
    Windows is not ready yet and drops the message before it reaches this
    program. pktmon sees it because it works at the network adapter.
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
        """Closes the capture, starts a new one at once and reads the closed one."""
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


# ---------------------------------------------------------------- PC network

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
        raise Stop("Windows did not return the network details (PowerShell is not answering).\n"
                   "Restart the PC and try again.") from e
    return data if isinstance(data, list) else [data]


def cards():
    """Physical Ethernet adapters (no Wi-Fi, Bluetooth or virtual adapters)."""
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
        raise Stop("Cannot read the settings of the network adapter.\n"
                   "If you use virtual machines (Hyper-V), remove the bridge from this adapter.")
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
    """Commands that put the adapter back as it was."""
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


def undo_network(cfg):
    commands = restore_commands(cfg)
    pktmon("stop")                      # only matters if an earlier run was interrupted
    pktmon("filter", "remove")
    return [netsh(*c) for c in commands][1]


def restore_network():
    if not os.path.exists(SAVED):
        return
    try:
        with open(SAVED, encoding="utf-8") as f:
            ok = undo_network(json.load(f))
    except (ValueError, KeyError, TypeError) as e:
        log("saved network settings unreadable: %r" % e)
        os.remove(SAVED)
        say("WARNING: cannot read the PC's old network settings.\n"
            "If the internet does not work, set the Ethernet adapter to automatic (DHCP).")
        return
    if ok:
        os.remove(SAVED)
        say("PC network settings restored.")
    else:
        say("WARNING: could not restore the PC's network settings.\n"
            "Run the program again, or set the Ethernet adapter to automatic (DHCP).")


def save_config(cfg):
    """Records the adapter settings before changing them."""
    try:
        with open(SAVED, encoding="utf-8") as f:
            if json.load(f)["index"] == cfg["index"]:
                return      # an earlier restore failed: the old values are the good ones
    except (OSError, ValueError, KeyError, TypeError):
        pass
    with open(SAVED + ".tmp", "w", encoding="utf-8") as f:
        json.dump(cfg, f)
    os.replace(SAVED + ".tmp", SAVED)


def free_address(used):
    ip = next(("192.168.1.%d" % n for n in range(33, 60) if "192.168.1.%d" % n not in used), None)
    if not ip:
        raise Stop("No free address found: turn off Wi-Fi and any VPN, then run this again.")
    return ip


def prepare_network(index, used):
    """Sets 192.168.1.x on the chosen adapter. Returns the address."""
    ip = free_address(used)
    save_config(read_config(index))
    # without duplicate detection the address is ready at once: the bootloader
    # listens for only 5 seconds
    netsh("interface", "ipv4", "set", "interface", "interface=%d" % index,
          "dadtransmits=0", "store=active")
    if not netsh("interface", "ipv4", "set", "address", "name=%d" % index, "source=static",
                 "address=" + ip, "mask=255.255.255.0"):
        raise Stop("Windows did not allow setting the address on the network adapter.")
    netsh("advfirewall", "firewall", "delete", "rule", "name=" + RULE)
    if not netsh("advfirewall", "firewall", "add", "rule", "name=" + RULE, "dir=in",
                 "action=allow", "protocol=UDP", "localport=%d" % STATUS_PORT):
        say("Note: could not open the firewall port. If Windows asks, allow access.")
    return ip


def link_up(index):
    """True if the cable is connected to a powered device (MIB_IF_ROW2)."""
    row = ctypes.create_string_buffer(1352)
    struct.pack_into("<I", row, 8, index)
    if ctypes.windll.iphlpapi.GetIfEntry2(row):
        return False
    return struct.unpack_from("<I", row, 1164)[0] == 1


def is_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except (AttributeError, OSError):
        return False


def become_admin():
    print("Setting the IP address needs administrator rights.\n"
          "Answer YES to the Windows prompt: the program continues in a new window.")
    args = subprocess.list2cmdline([os.path.abspath(__file__)] + sys.argv[1:])
    if ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, args, HERE, 1) <= 32:
        sys.exit("Permission denied: nothing was changed.")
    return RELAUNCHED


def only_copy():
    """False if the program is already open. The lock goes away when it exits."""
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateMutexW.restype = ctypes.c_void_p
    handle = kernel.CreateMutexW(None, False, "Global\\pm5100-openwrt-installer")
    return bool(handle) and ctypes.get_last_error() != 183      # ERROR_ALREADY_EXISTS


def stay_awake():
    ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)


def connect_router(ip, _index):
    return socket.create_connection((ROUTER, 80), 2, (ip, 0))


# ----------------------------------------------------------- Mac and Linux
#
# Here the program talks to the network adapter directly, with whole Ethernet
# frames. It needs no IP address and no open firewall port, and it works from the
# first millisecond of link. The address is only added at the end, to see whether
# the OpenWrt page answers. The adapter is identified by its name.

def inet_sum(data):
    s = sum(struct.unpack(">%dH" % ((len(data) + 1) // 2), data + bytes(len(data) % 2)))
    while s >> 16:
        s = (s & 0xffff) + (s >> 16)
    return ~s & 0xffff


def frame(mac, ip, packet):
    """Ethernet, IP and UDP headers for a packet to the bootloader's multicast group."""
    src, dst = socket.inet_aton(ip), socket.inet_aton(GROUP)
    size = 8 + len(packet)
    udp = struct.pack(">HHHH", 50631, PORT, size, 0) + packet
    udp_sum = inet_sum(src + dst + struct.pack(">HH", 17, size) + udp) or 0xffff
    head = struct.pack(">BBHHHBBH", 0x45, 0, 20 + size, 0, 0, 1, 17, 0) + src + dst
    head = head[:10] + struct.pack(">H", inet_sum(head)) + head[12:]
    return (b"\x01\x00\x5e" + bytes([dst[1] & 0x7f]) + dst[2:] + mac + b"\x08\x00"
            + head + udp[:6] + struct.pack(">H", udp_sum) + packet)


def split_bpf(data):
    """Frames in a buffer read from a Mac /dev/bpf device."""
    out, at = [], 0
    while at + 18 <= len(data):
        size, _, head = struct.unpack_from("=IIH", data, at + 8)
        out.append(data[at + head:at + head + size])
        at += (head + size + 3) & ~3
    return out


class LinuxPort:
    """Raw access to a network adapter."""

    def __init__(self, name):
        self.sock = socket.socket(socket.AF_PACKET, socket.SOCK_RAW)
        try:
            self.sock.bind((name, 0x0800))
            # SOL_PACKET, PACKET_ADD_MEMBERSHIP, PACKET_MR_PROMISC
            self.sock.setsockopt(263, 1, struct.pack("IHH8s", socket.if_nametoindex(name), 1, 0, b""))
            self.sock.setblocking(False)
        except OSError:
            self.sock.close()
            raise

    def send(self, data):
        try:
            self.sock.send(data)
        except BlockingIOError:
            pass                        # queue full: the file is sent in a loop anyway

    def receive(self):
        try:
            return [self.sock.recv(2048)]
        except BlockingIOError:
            return []

    def close(self):
        self.sock.close()


class MacPort:
    """Raw access to a network adapter."""

    def __init__(self, name):
        for n in range(256):
            try:
                self.fd = os.open("/dev/bpf%d" % n, os.O_RDWR | os.O_NONBLOCK)
                break
            except OSError as e:
                if e.errno != errno.EBUSY:      # used by another program
                    raise
        else:
            raise OSError("no free /dev/bpf device")
        try:
            fcntl.ioctl(self.fd, 0x8020426c, struct.pack("16s16x", name.encode()))  # BIOCSETIF
            for request in (0x80044270, 0x80044275):        # BIOCIMMEDIATE, BIOCSHDRCMPLT
                fcntl.ioctl(self.fd, request, struct.pack("I", 1))
            fcntl.ioctl(self.fd, 0x80044277, struct.pack("I", 0))                   # BIOCSSEESENT
            fcntl.ioctl(self.fd, 0x20004269)                                        # BIOCPROMISC
            self.size = struct.unpack("I", fcntl.ioctl(self.fd, 0x40044266, bytes(4)))[0]
        except OSError:
            os.close(self.fd)
            raise

    def send(self, data):
        os.write(self.fd, data)

    def receive(self):
        try:
            return split_bpf(os.read(self.fd, self.size))
        except BlockingIOError:
            return []

    def close(self):
        os.close(self.fd)


def command(*args):
    """Output of a system command, or None if it failed."""
    try:
        r = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, encoding="utf-8",
                           errors="replace", env=dict(os.environ, LC_ALL="C"))
    except OSError as e:
        log("%s: %r" % (args[0], e))
        return None
    if r.returncode:
        log("%s: %s" % (" ".join(args), r.stderr.strip()))
        return None
    return r.stdout


def sysfs(name, item):
    try:
        with open("/sys/class/net/%s/%s" % (name, item)) as f:
            return f.read().strip()
    except OSError:                     # "carrier" cannot be read while the adapter is off
        return ""


def mac_cards(ports):
    """Ethernet adapters in the output of networksetup -listallhardwareports."""
    return [(name, dev) for name, dev in re.findall(r"Hardware Port: (.*)\nDevice: (en\d+)", ports)
            if not re.match(r"Wi-Fi|AirPort|Bluetooth|iPhone|iPad|Thunderbolt (\d|Bridge)", name)]


if not WINDOWS:
    class UnixSender:
        def __init__(self, ip, name):
            self.ip = ip
            self.mac = bytes.fromhex(hardware_address(name).replace(":", ""))
            self.port = (MacPort if MAC else LinuxPort)(name)

        def sendto(self, packet, _address):
            self.port.send(frame(self.mac, self.ip, packet))

        def close(self):
            self.port.close()

    open_sender = UnixSender

    class Listener:
        """Listens to the bootloader. The port stays open while the link comes and goes."""

        def __init__(self, _ip, name):
            self.name, self.port = name, None
            self.poll()

        def poll(self):
            found = []
            try:
                self.port = self.port or (MacPort if MAC else LinuxPort)(self.name)
                while True:
                    frames = self.port.receive()
                    if not frames:
                        break
                    for f in frames:
                        st = status_from_frame(f)
                        if st and st not in found:
                            found.append(st)
            except OSError as e:
                # Linux reports "network is down" once and goes on; a USB adapter may be gone
                if self.port and e.errno != errno.ENETDOWN:
                    self.port.close()
                    self.port = None
            return found

    class Capture:
        """Not needed here: Listener already sees every frame."""
        since = 0

        def start(self):
            return True

        def stop(self):
            pass

        def take(self, again=True):
            return []

    def hardware_address(name):
        if not MAC:
            return sysfs(name, "address")
        m = re.search(r"\bether ([0-9a-f:]{17})", command("ifconfig", name) or "")
        if not m:
            raise OSError("no hardware address for " + name)
        return m[1]

    def cards():
        """Physical Ethernet adapters (no Wi-Fi, Bluetooth or virtual adapters)."""
        if MAC:
            found = mac_cards(command("networksetup", "-listallhardwareports") or "")
        else:
            found = []
            for name in sorted(os.listdir("/sys/class/net")):
                base = "/sys/class/net/%s/" % name
                kind = re.search(r"DEVTYPE=(\w+)", sysfs(name, "uevent"))
                if (os.path.exists(base + "device") and sysfs(name, "type") == "1"
                        and not os.path.exists(base + "phy80211") and not kind):
                    driver = os.path.basename(os.path.realpath(base + "device/driver"))
                    found.append((driver, name))
        for _, name in found:           # an adapter that is off never shows a link
            command(*(("ifconfig", name, "up") if MAC else ("ip", "link", "set", name, "up")))
        return [{"Name": name, "InterfaceDescription": text, "ifIndex": name,
                 "Status": "Up" if link_up(name) else "Down"} for text, name in found]

    def addresses():
        if MAC:
            out, name = [], ""
            for line in (command("ifconfig") or "").splitlines():
                m = re.match(r"(\w+): ", line)
                name = m[1] if m else name
                m = re.match(r"\s+inet (\S+)", line)
                if m:
                    out.append({"IPAddress": m[1], "ifIndex": name})
            return out
        found = re.findall(r"^\d+: (\S+)\s+inet ([\d.]+)", command("ip", "-o", "-4", "addr") or "", re.M)
        return [{"IPAddress": ip, "ifIndex": name} for name, ip in found]

    def link_up(name):
        """True if the cable is connected to a powered device."""
        if MAC:
            return "status: active" in (command("ifconfig", name) or "")
        return sysfs(name, "carrier") == "1"

    def prepare_network(name, used):
        """Chooses the address. It is added to the adapter only by connect_router."""
        ip = free_address(used | {a["IPAddress"] for a in addresses()})
        save_config({"index": name, "ip": ip, "dhcp": True})
        return ip

    def undo_network(cfg):
        name, ip = cfg["index"], cfg["ip"]
        if {"IPAddress": ip, "ifIndex": name} not in addresses():
            return True
        return command(*(("ifconfig", name, "inet", ip, "-alias") if MAC else
                         ("ip", "addr", "del", ip + "/24", "dev", name))) is not None

    def connect_router(ip, name):
        # every time, because the system may remove it when the link drops
        command(*(("ifconfig", name, "inet", ip, "netmask", "255.255.255.0", "alias") if MAC else
                  ("ip", "addr", "replace", ip + "/24", "dev", name)))
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        try:
            # only through this adapter: Wi-Fi may use the same addresses
            if MAC:
                s.setsockopt(socket.IPPROTO_IP, 25, socket.if_nametoindex(name))    # IP_BOUND_IF
            else:
                s.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, name.encode())
            s.settimeout(2)
            s.bind((ip, 0))
            s.connect((ROUTER, 80))
        except OSError:
            s.close()
            raise
        return s

    def is_admin():
        return os.geteuid() == 0

    def become_admin():
        print("Using the network adapter directly needs administrator rights.\n"
              "Type the password of this computer if asked. Nothing appears while you type.", flush=True)
        try:
            os.execvp("sudo", ["sudo", sys.executable, os.path.abspath(__file__)] + sys.argv[1:])
        except OSError:
            sys.exit("sudo is missing: run this program as root.")

    def only_copy():
        """False if the program is already open. The lock goes away when it exits."""
        only_copy.file = open("/var/run/pm5100-openwrt-installer.lock", "w")
        try:
            fcntl.flock(only_copy.file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return False
        return True

    def stay_awake():
        pid = str(os.getpid())
        args = ["caffeinate", "-i", "-w", pid] if MAC else [
            "systemd-inhibit", "--what=idle:sleep", "--why=Installing OpenWrt",
            "tail", "--pid=" + pid, "-f", "/dev/null"]
        try:
            subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
        except OSError:
            pass


# ------------------------------------------------------------- installation

def wait_link(link, want, seconds):
    """Waits for the link to go down (or up) and stay there for 1 second."""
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
    """Waits for the bootloader to say what the active slot holds."""
    end, up = time.monotonic() + ASK_TIME, None
    while time.monotonic() < end:
        found = listener.poll()
        if link():
            up = up or time.monotonic()
            # the answer comes right after the link: after that, read again now and then
            if not found and time.monotonic() - max(up, capture.since) > READ_AFTER:
                found = capture.take()
        else:
            up = None
        if found:
            return found[0]
        time.sleep(0.005)
    raise Stop(
        "The PM5100 did not answer. To be safe, the firmware was NOT sent\n"
        "and nothing was written. Check that:\n"
        "  - the cable goes straight from the PC to the PM5100, with no switch between;\n"
        "  - you removed the POWER, not the network cable;\n"
        "  - no antivirus or firewall is blocking Python.\n"
        "Then power-cycle the PM5100 and run this again.")


def install(connect, listener, capture, link, pkts):
    global writing
    title("STEP 4 - UNPLUG THE PM5100")
    say("Unplug the power supply of the PM5100. Leave the network cable connected.\n"
        "Waiting... (this is detected automatically)")
    probe = Sender(connect, [pkts[0]], 0.02)    # first piece only: it cannot write
    probe.start()
    try:
        if not wait_link(link, False, OFF_TIME):
            raise Stop("The PM5100 still seems to be on. Nothing was written.")
        title("STEP 5 - PLUG THE PM5100 BACK IN")
        say("Wait 5 seconds, plug the power back in ONCE and touch nothing else.\n"
            "Waiting for the bootloader...")
        status = ask_active(listener, capture, link)
    finally:
        probe.halt.set()
        probe.join(5)
    say("Found: %s, active firmware: %s" % (status["product"], status["version"] or "?"))
    why = refuse(status)
    if why:
        raise Stop(why + "\nStopping: NOTHING was written.\n"
                         "Power-cycle the PM5100 to start it again.")
    if CHECK_ONLY:
        raise Stop("CHECK ONLY: the installation would be allowed here.\n"
                   "Stopping anyway: NOTHING was written.\n"
                   "Power-cycle the PM5100 to start it again.")
    title("STEP 6 - INSTALLING: DO NOT REMOVE POWER")
    say("Do not unplug the cable or close this window. This can take a few minutes.")
    writing = True
    sender = Sender(connect, pkts[1:])          # never the first piece: see the top of this file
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
                say("WRITTEN SUCCESSFULLY.")
                return
            if 0 in codes:
                writing = False
                raise Stop("The PM5100 refused the file or could not write it.\n"
                           "The Zyxel firmware is still active: power-cycle the device.")
            if time.monotonic() - shown >= 15:
                shown = time.monotonic()
                say("  ...running for %d seconds, leave everything connected" % (shown - start))
            time.sleep(0.01)
    finally:
        sender.halt.set()
        sender.join(5)
    raise Stop("No result was received. By now the bootloader has finished or given up:\n"
               "wait 5 more minutes, then power-cycle the device and open http://%s\n"
               "If OpenWrt does not open you can run this again: it checks before writing."
               % ROUTER)


def openwrt_answers(ip, index):
    try:
        with connect_router(ip, index) as s:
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
    title("STEP 7 - RESTART THE PM5100")
    say("Unplug the power supply of the PM5100. Waiting...")
    if not wait_link(link, False, OFF_TIME):
        raise Stop("OpenWrt is installed, but the PM5100 was not powered off:\n"
                   "power-cycle it, wait 2 minutes and open http://%s" % ROUTER)
    say("Now plug it back in. Waiting for OpenWrt to start (1-2 minutes)...")
    end = time.monotonic() + BOOT_TIME
    while time.monotonic() < end:
        if answers():
            return
        time.sleep(1)
    raise Stop("OpenWrt was written, but its page does not answer yet.\n"
               "Wait 2 minutes and try opening http://%s" % ROUTER)


def choose_card(found):
    if not found:
        raise Stop("This computer has no usable Ethernet port.\n"
                   "You need a network port or a USB-Ethernet adapter: Wi-Fi does not work.")
    if len(found) == 1:
        return found[0]
    say("Which port is connected to the PM5100?")
    for n, c in enumerate(found, 1):
        say("  %d) %s - %s [%s]" % (n, c["Name"], c["InterfaceDescription"],
                                    "connected" if c["Status"] == "Up" else "not connected"))
    while True:
        a = ask("Type the number and press Enter: ")
        if a.isdigit() and 1 <= int(a) <= len(found):
            return found[int(a) - 1]


INTRO = """
WHAT IT DOES
- Installs OpenWrt in the free slot. The Zyxel firmware stays in the other slot.
- If OpenWrt is already installed, it stops without writing anything.

BEFORE YOU START
- This is EXPERIMENTAL: you do it at your own risk.
- The Zyxel SETTINGS (configuration, changed passwords) are erased.
- Going back to the Zyxel firmware needs a UART for now.
- After the installation the ONT does not connect to the fiber by itself: enter
  the details of your old ONT in the web page, under Network -> Fiber.
- If you forget the OpenWrt password or set a wrong IP, you need a UART for now."""

INTRO_CHECK = """
Asks the PM5100 which firmware it is running and tells you if you can install.
It does NOT install anything. You will have to power-cycle the PM5100."""

CHANGES = ("""
WHAT CHANGES ON THE PC (everything is put back at the end)
- Sets an IP address on the Ethernet port.
- Opens UDP port %d in the firewall, to hear the answer of the PM5100.
- Captures the packets of that port only, with the Windows monitor (pktmon).""" % STATUS_PORT
           if WINDOWS else """
WHAT CHANGES ON THE COMPUTER (it is put back at the end)
- Adds an IP address to the Ethernet port, to see if OpenWrt answers.""")


def steps(pkts):
    title("CHECK ONLY: INSTALLS NOTHING" if CHECK_ONLY else
          "INSTALLING OPENWRT ON THE ZYXEL PM5100 / PMG5100-T1")
    say((INTRO_CHECK if CHECK_ONLY else INTRO) + "\n" + CHANGES)
    word = "CHECK" if CHECK_ONLY else "INSTALL"
    if ask("\nTo continue, type %s and press Enter: " % word).upper() != word:
        raise Stop("Cancelled. Nothing was changed.")

    title("STEP 1 - UNPLUG THE FIBER")
    ask("Remove the fiber cable from the PM5100, then press Enter: ")
    title("STEP 2 - CONNECT THE NETWORK CABLE")
    say("Run the cable DIRECTLY from the PC's Ethernet port to the PM5100.\n"
        "No router, modem or switch in between. Turn the PM5100 on.")
    ask("Wait 1 minute, then press Enter: ")
    card = choose_card(cards())
    index = card["ifIndex"]
    if not wait_link(lambda: link_up(index), True, 30):
        raise Stop("Port '%s' has no link: check the cable and that the PM5100 "
                   "is on." % card["Name"])

    title("STEP 3 - SETTING THE PC'S IP ADDRESS" if WINDOWS else "STEP 3 - PREPARING THE NETWORK PORT")
    here = addresses()
    ip = prepare_network(index, {a["IPAddress"] for a in here if a["ifIndex"] != index})
    say(("Port '%s': address %s set. You do not need to do anything." if WINDOWS else
         "Port '%s' ready (address %s). You do not need to do anything.") % (card["Name"], ip))
    same = any(a["IPAddress"].startswith("192.168.1.") and a["ifIndex"] != index for a in here)

    capture = Capture()
    if not capture.start():
        say("Note: the Windows packet monitor did not start; trying anyway.")
    try:
        install(lambda: open_sender(ip, index), Listener(ip, index), capture, lambda: link_up(index), pkts)
    finally:
        capture.stop()
    first_boot(lambda: link_up(index), lambda: openwrt_answers(ip, index))
    with open(SAVED, encoding="utf-8") as f:
        fixed = not json.load(f)["dhcp"]
    title("DONE: OPENWRT IS INSTALLED")
    say("""
1. Leave the cable connected from the PC to the PM5100 and wait 20 seconds.%s
2. Open this address in the browser:  http://%s
3. User: root     Password: empty (just press Log in)%s

4. Set a password now: System -> Administration. Write it down, because if you
   forget it you need a UART.
5. Enter the details of your old ONT in Network -> Fiber. README.md explains how
   to connect the fiber.
""" % ("\n   Turn off the PC's Wi-Fi: your home network uses the same addresses." if same else "",
       ROUTER,
       "\n   Your adapter has a fixed IP: set it to automatic (DHCP) to open the page."
       if fixed else "" if WINDOWS else
       "\n   If the page does not open, set the Ethernet port to automatic (DHCP)."))


def load_image():
    """Checks the files before asking the user anything."""
    try:
        with open(os.path.join(HERE, IMAGE), "rb") as f:
            data = f.read()
    except FileNotFoundError:
        raise Stop("The file %s is missing.\nDownload the ZIP from the Releases page, extract all of it and try again."
                   % IMAGE) from None
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise Stop("The file %s is damaged or from another version: download the ZIP again." % IMAGE)
    err = check_image(data)
    if err:
        raise Stop("Invalid file: " + err)
    return data


def check_folder():
    """The network settings are saved here: without them they could not be restored."""
    try:
        with tempfile.TemporaryFile(dir=HERE) as f:
            f.write(b"ok")
    except OSError as e:
        raise Stop("Cannot write to this folder:\n  %s\n"
                   "Move the folder to the Desktop and try again." % HERE) from e


def warn_power():
    if writing:
        say("\nTHE INSTALLATION WAS RUNNING: do NOT remove power from the PM5100 for 15 minutes.\n"
            "Then power-cycle it and open http://%s. If OpenWrt does not open, run this again:\n"
            "it checks everything before writing." % ROUTER)
    else:
        say("\nThe PM5100 was not writing: you can power-cycle it.")


def main():
    if not (WINDOWS or MAC or sys.platform.startswith("linux")):
        sys.exit("This program works on Windows, Mac and Linux.")
    if "microsoft" in platform.release().lower():
        sys.exit("This is Linux inside Windows, which cannot use the network port: start install.bat.")
    if sys.version_info < (3, 8):
        sys.exit("Python 3.8 or newer is required: https://www.python.org/downloads/")
    if not is_admin():
        return become_admin()
    if not only_copy():
        print("The program is already open in another window: use that one.")
        input("\nPress Enter to close.")
        return 1
    log("=" * 40)
    log("version %s, image %s, Python %s, %s%s" % (
        VERSION, SHA256[:8], sys.version.split()[0], platform.platform(),
        ", check only" if CHECK_ONLY else ""))
    code = 1
    try:
        check_folder()
        data = load_image()
        restore_network()               # in case an earlier run was interrupted
        stay_awake()
        steps(packets(data))
        code = 0
    except Stop as e:
        log(traceback.format_exc())
        title("STOPPED")
        say(str(e))
    except KeyboardInterrupt:
        title("INTERRUPTED BY YOU")
        warn_power()
    except Exception as e:              # the window must not close without an explanation
        log(traceback.format_exc())
        title("UNEXPECTED ERROR")
        say("%s: %s" % (type(e).__name__, e))
        warn_power()
    finally:
        try:
            restore_network()
        except Exception as e:
            log(traceback.format_exc())
            say("Cannot restore the network settings (%s).\n"
                "Set the Ethernet adapter to automatic (DHCP)." % e)
        if code:
            say("\nIf you ask for help, attach the file install.log from this folder.")
        try:
            input("\nPress Enter to close.")
        except (EOFError, KeyboardInterrupt):
            pass
    return code


if __name__ == "__main__":
    sys.exit(main())
