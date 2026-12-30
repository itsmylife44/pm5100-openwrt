"""Wraps the OpenWrt build in the Zyxel HDR2 format, laid out as U-Boot expects.

Usage: make_image.py OPENWRT_DIR LINUX_DIR OUTPUT
"""
import os
import struct
import subprocess
import sys
import tempfile
import zlib

MODEL = bytes.fromhex("04050f04")
MAX = 24 * 1024 * 1024          # the last 8 MiB of the slot hold the settings
ITS = """/dts-v1/;
/ {
 description = "OpenWrt PM5100-T1"; #address-cells = <1>;
 images {
  fdt@1 { description = "OpenWrt PM5100-T1 device tree"; data = /incbin/("d.dtb"); type = "flat_dt"; arch = "arm"; compression = "none"; };
  kernel@1 { description = "OpenWrt Linux"; data = /incbin/("k.gz"); type = "kernel"; arch = "arm"; os = "linux"; compression = "gzip"; load = <0x80208000>; entry = <0x80208000>; hash@1 { algo = "sha1"; }; };
  filesystem@1 { description = "placeholder"; data = /incbin/("fs.bin"); type = "filesystem"; compression = "none"; };
 };
 configurations { default = "conf@1"; conf@1 { description = "Boot OpenWrt"; kernel = "kernel@1"; fdt = "fdt@1"; }; };
};
"""


def fit_data(b):
    """Returns the "data" property of every node in a FIT image."""
    def u(o):
        return struct.unpack(">I", b[o:o + 4])[0]
    p, names, path, data = u(8), u(12), [], {}
    while True:
        tag, p = u(p), p + 4
        if tag == 1:
            end = b.index(b"\0", p)
            path.append(b[p:end].decode())
            p = (end + 4) & ~3
        elif tag == 2:
            path.pop()
        elif tag == 3:
            size, name = u(p), names + u(p + 4)
            if b[name:b.index(b"\0", name)] == b"data":
                data[path[-1]] = b[p + 8:p + 8 + size]
            p = (p + 8 + size + 3) & ~3
        elif tag == 9:
            return data


def crc(d):
    return ~zlib.crc32(d) & 0xffffffff


def main():
    openwrt, linux, out = map(os.path.abspath, sys.argv[1:4])
    with open(openwrt + "/bin/targets/airoha/en7523/openwrt-airoha-en7523-"
              "zyxel_pm5100-t1-initramfs-kernel.bin", "rb") as f:
        parts = fit_data(f.read())
    kernel, dtb = parts["kernel-1"], parts["fdt-1"]
    # U-Boot wants a filesystem entry; the real one is inside the kernel
    rootfs = b"OpenWrt PM5100: the root filesystem is in the kernel\n".ljust(65536, b"\0")
    host = openwrt + "/staging_dir/host/bin"
    with tempfile.TemporaryDirectory() as tmp:
        for name, content in (("k.gz", kernel), ("d.dtb", dtb), ("fs.bin", rootfs), ("ras.its", ITS.encode())):
            with open(os.path.join(tmp, name), "wb") as f:
                f.write(content)
        env = dict(os.environ, PATH=os.pathsep.join([host, linux + "/scripts/dtc", os.environ["PATH"]]))
        subprocess.run([host + "/mkimage", "-f", "ras.its", "ras.itb"], cwd=tmp, env=env, check=True,
                       stdout=subprocess.DEVNULL)
        with open(os.path.join(tmp, "ras.itb"), "rb") as f:
            fit = f.read()
    h = bytearray(372)
    h[0:4] = b"HDR2"
    struct.pack_into("<III", h, 4, 372, 372 + len(fit), crc(fit))
    h[0x10:0x1a] = b"7.3.267.1\n"
    struct.pack_into("<II", h, 0x50, len(kernel), len(rootfs))
    h[0x100:0x106] = b"en7523"
    h[0x118:0x11c] = MODEL
    h[0x124:0x12b] = h[0x144:0x14b] = b"OpenWrt"        # version seen by the bootloader
    struct.pack_into("<II", h, 0x164, crc(kernel), crc(rootfs))
    struct.pack_into("<I", h, 368, crc(bytes(h)))
    if len(h) + len(fit) > MAX:
        sys.exit("The image is too large: %d bytes" % (len(h) + len(fit)))
    with open(out, "wb") as f:
        f.write(bytes(h) + fit)
    print("%s: %d bytes" % (out, len(h) + len(fit)))


if __name__ == "__main__":
    main()
