"""Runs the whole installer on Mac or Linux against a simulated PM5100.

Usage: sudo python3 tests/test_unix.py

The two ends of a virtual network cable stand for the computer and the device.
The simulated device uses ordinary sockets, so the operating system checks the
frames that the installer builds by hand.
"""
import builtins
import faulthandler
import hashlib
import http.server
import json
import os
import select
import socket
import socketserver
import struct
import subprocess
import sys
import tempfile
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "installer"))
sys.dont_write_bytecode = True
import install_openwrt as I

PC, ONT = ("feth71", "feth72") if I.MAC else ("pmtest0", "pmtest1")
STOCK = "V5.42(ACOB.0)b4"


def sh(*args):
    subprocess.run(args, check=True)


def sample_image():
    names = b"fdt@1\0kernel@1\0filesystem@1\0"
    body = b"\xd0\x0d\xfe\xed" + names + os.urandom(1000000)
    h = bytearray(372)
    h[:4] = b"HDR2"
    struct.pack_into("<III", h, 4, 372, 372 + len(body), I.crc(body))
    h[0x118:0x11c] = I.MODEL
    struct.pack_into("<I", h, 368, I.crc(bytes(h)))
    return bytes(h) + body


# ------------------------------------------------------------------- device

class Page(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"<a href=/cgi-bin/luci>LuCI</a>")

    def log_message(self, *_args):
        pass


def mac_page():
    """A separate computer with a one-page web server, made of single frames.

    On a Mac both ends of the cable belong to the same system, which would keep the
    connection to itself instead of using the cable.
    """
    sh("ifconfig", ONT, "inet", I.ROUTER, "-alias")
    port, here = I.MacPort(ONT), socket.inet_aton(I.ROUTER)
    mac = bytes.fromhex(I.hardware_address(ONT).replace(":", ""))
    text = b"HTTP/1.0 200 OK\r\n\r\n<a href=/cgi-bin/luci>LuCI</a>"
    while True:
        for f in port.receive():
            if f[12:14] == b"\x08\x06" and f[20:22] == b"\0\1" and f[38:42] == here:
                port.send((f[6:12] + mac + f[12:20] + b"\0\2" + mac + here + f[22:32]).ljust(60, b"\0"))
            if f[12:14] != b"\x08\0" or f[23] != 6 or f[30:34] != here:
                continue
            tcp = f[34:14 + struct.unpack(">H", f[16:18])[0]]
            src, dst, seq, ack, head, flags = struct.unpack(">HHIIBB", tcp[:14])
            size = len(tcp) - (head >> 4) * 4
            if flags & 2:                       # SYN: accept
                reply = struct.pack(">HHIIBBHHH", dst, src, 1000, seq + 1, 0x50, 0x12, 8192, 0, 0)
            elif size:                          # the request: send the page and close
                reply = struct.pack(">HHIIBBHHH", dst, src, ack, seq + size, 0x50, 0x19, 8192, 0, 0) + text
            elif flags & 1:                     # FIN: confirm
                reply = struct.pack(">HHIIBBHHH", dst, src, ack, seq + 1, 0x50, 0x10, 8192, 0, 0)
            else:
                continue
            check = I.inet_sum(here + f[26:30] + struct.pack(">HH", 6, len(reply)) + reply)
            reply = reply[:16] + struct.pack(">H", check) + reply[18:]
            ip = struct.pack(">BBHHHBBH", 0x45, 0, 20 + len(reply), 0, 0x4000, 64, 6, 0) + here + f[26:30]
            ip = ip[:10] + struct.pack(">H", I.inet_sum(ip)) + ip[12:]
            port.send((f[6:12] + mac + b"\x08\0" + ip + reply).ljust(60, b"\0"))
        time.sleep(0.002)


def device(version, silent):
    """Reads "on", "off" and "quit" from the keyboard and prints what it received."""
    end = time.monotonic() + 10
    while time.monotonic() < end:
        try:
            socket.if_nametoindex(ONT)
            break
        except OSError:
            time.sleep(0.05)
    sh("ifconfig", ONT, "inet", I.ROUTER, "netmask", "255.255.255.0", "up") if I.MAC else (
        sh("ip", "addr", "add", I.ROUTER + "/24", "dev", ONT), sh("ip", "link", "set", ONT, "up"))
    print("ready", flush=True)
    boots, rx, parts, seen = 0, None, {}, {"pieces": 0, "first_after_answer": 0, "written": []}
    answered = 0

    def answer(code):
        p = bytearray(128)
        p[:4] = b"zyx\0"
        p[20:29] = b"PM5100-T0"
        p[58:58 + len(version)] = version.encode()
        p[100] = code
        rx.sendto(bytes(p), (I.STATUS_GROUP, I.STATUS_PORT))

    while True:
        ready = select.select([sys.stdin] + ([rx] if rx else []), [], [])[0]
        if sys.stdin in ready:
            word = sys.stdin.readline().strip()
            if word == "off":
                if rx:
                    rx.close()
                rx = None
                sh("ifconfig", ONT, "-peer") if I.MAC else sh("ip", "link", "set", ONT, "down")
            elif word == "on":
                boots, parts, answered = boots + 1, {}, 0
                sh("ifconfig", ONT, "peer", PC) if I.MAC else sh("ip", "link", "set", ONT, "up")
                if seen["written"]:
                    page = mac_page if I.MAC else socketserver.TCPServer(("", 80), Page).serve_forever
                    threading.Thread(target=page, daemon=True).start()
                    continue
                here = socket.inet_aton(I.ROUTER)
                rx = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                rx.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 1 << 20)
                rx.bind(("", I.PORT))
                rx.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, socket.inet_aton(I.GROUP) + here)
                rx.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, here)
            else:
                print(json.dumps(seen), flush=True)
                return
        elif rx:
            p = rx.recv(4096)
            n, size, total = struct.unpack_from(">III", p, 6)
            seen["pieces"] = max(seen["pieces"], n + 1)
            # the first piece may still be on its way while the answer travels
            if n == 0 and answered and time.monotonic() - answered > 1:
                seen["first_after_answer"] += 1
            parts[n] = p[32:32 + size]
            if silent:
                continue
            if not answered:
                answered = time.monotonic()
                answer(1)
            if sum(map(len, parts.values())) == total and not seen["written"]:
                data = b"".join(parts[k] for k in sorted(parts))
                seen["written"].append(hashlib.sha256(data).hexdigest())
                answer(2)


# ----------------------------------------------------------------- computer

def scenario(name, image, version=STOCK, silent=False, check=False):
    if I.MAC:
        sh("ifconfig", PC, "create")
        sh("ifconfig", ONT, "create")
        sh("ifconfig", PC, "peer", ONT)
        sh("ifconfig", PC, "up")
    else:
        sh("ip", "link", "add", PC, "type", "veth", "peer", "name", ONT)
        sh("ip", "link", "set", PC, "up")
    args = [sys.executable, os.path.abspath(__file__), "device", version, "1" if silent else ""]
    ont = subprocess.Popen(args if I.MAC else ["unshare", "-n"] + args, stdin=subprocess.PIPE,
                           stdout=subprocess.PIPE, universal_newlines=True)
    shown = []

    def power(word):
        ont.stdin.write(word + "\n")
        ont.stdin.flush()

    def say(text=""):
        shown.append(str(text))
        print("   |", str(text).strip().replace("\n", "\n   | "), flush=True)
        for sign, word in (("STEP 4", "off"), ("STEP 5", "on"), ("STEP 7", "off"), ("Now plug", "on")):
            if sign in str(text):
                threading.Timer(1.5, power, [word]).start()

    try:
        if not I.MAC:
            time.sleep(0.5)             # let unshare finish
            sh("ip", "link", "set", ONT, "netns", str(ont.pid))
        assert ont.stdout.readline().strip() == "ready"
        I.say, I.CHECK_ONLY, I.writing = say, check, False
        I.SHA256 = hashlib.sha256(image).hexdigest()
        I.HERE = tempfile.mkdtemp()
        I.SAVED, I.LOG = os.path.join(I.HERE, "saved.json"), os.path.join(I.HERE, "install.log")
        with open(os.path.join(I.HERE, I.IMAGE), "wb") as f:
            f.write(image)
        I.cards = lambda: [{"Name": PC, "InterfaceDescription": "test", "ifIndex": PC, "Status": "Up"}]
        I.ASK_TIME, I.BOOT_TIME, I.OFF_TIME = 6 if silent else 30, 30, 20
        answers = iter(["CHECK" if check else "INSTALL"])
        builtins.input = lambda _text="": next(answers, "")
        code = I.main()
        left = [a for a in I.addresses() if a["ifIndex"] == PC]
        power("quit")
        seen = json.loads(ont.stdout.readline())
    finally:
        ont.kill()
        ont.wait()
        for port in (PC, ONT) if I.MAC else (PC,):
            subprocess.run(["ifconfig", port, "destroy"] if I.MAC else ["ip", "link", "del", port],
                           stderr=subprocess.DEVNULL)
        time.sleep(0.5)
    print(name, code, seen, flush=True)
    assert not left and not os.path.exists(I.SAVED), "the network was not restored"
    assert not seen["first_after_answer"], "the first piece was sent again"
    return code, seen, "\n".join(shown)


def main():
    I.platform.release = lambda: "test"     # the installer refuses to run in WSL
    ports = ("Hardware Port: Ethernet\nDevice: en0\nEthernet Address: x\n\n"
             "Hardware Port: Wi-Fi\nDevice: en1\n\nHardware Port: Thunderbolt 1\nDevice: en2\n\n"
             "Hardware Port: Thunderbolt Bridge\nDevice: bridge0\n\n"
             "Hardware Port: USB 10/100/1000 LAN\nDevice: en7\n\n"
             "Hardware Port: Thunderbolt Ethernet Slot 1\nDevice: en8\n")
    assert [d for _, d in I.mac_cards(ports)] == ["en0", "en7", "en8"]
    real = I.cards()
    print("adapters:", real, "addresses:", len(I.addresses()))
    if os.environ.get("CI"):
        assert real and I.addresses()
    if os.access("/var/run", os.W_OK):
        assert I.only_copy()
        again = "import sys; sys.path.insert(0, %r); import install_openwrt as I; sys.exit(I.only_copy())" % (
            os.path.join(ROOT, "installer"))
        assert subprocess.run([sys.executable, "-B", "-c", again]).returncode == 0
        I.only_copy.file.close()
    else:
        I.only_copy = lambda: True      # unprivileged test on a developer's computer

    image = sample_image()
    code, seen, text = scenario("install", image)
    assert code == 0 and seen["written"] == [I.SHA256] and "DONE: OPENWRT IS INSTALLED" in text
    code, seen, text = scenario("already installed", image, version="OpenWrt")
    assert code == 1 and seen["pieces"] == 1 and not seen["written"] and "ALREADY installed" in text
    code, seen, text = scenario("check only", image, check=True)
    assert code == 1 and seen["pieces"] == 1 and "would be allowed" in text
    code, seen, text = scenario("no answer", image, silent=True)
    assert code == 1 and seen["pieces"] == 1 and "did not answer" in text
    print("ALL OK")


if __name__ == "__main__":
    if sys.argv[1:2] == ["device"]:
        device(sys.argv[2], bool(sys.argv[3]))
    else:
        faulthandler.dump_traceback_later(150, exit=True)
        main()
