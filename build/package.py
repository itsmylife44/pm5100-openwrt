"""Builds the installer ZIP, latest.json and SHA256SUMS next to the image.

Usage: package.py VERSION KERNEL_VERSION OUTPUT_DIR
"""
import datetime
import hashlib
import json
import os
import re
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IMAGE = "pm5100-openwrt-zyxel.bin"


def read(*path):
    with open(os.path.join(*path), "rb") as f:
        return f.read()


def fill(source, name, value):
    text, n = re.subn(r"(?m)^%s = .*$" % name, '%s = "%s"' % (name, value), source)
    if n != 1:
        sys.exit("%s not found in the installer" % name)
    return text


def main():
    version, kernel, out = sys.argv[1:4]
    image = read(out, IMAGE)
    digest = hashlib.sha256(image).hexdigest()
    installer = read(ROOT, "installer", "install_openwrt.py").decode("utf-8").replace("\r\n", "\n")
    installer = fill(fill(installer, "VERSION", version), "SHA256", digest)
    folder = "pm5100-openwrt-" + version
    files = {
        IMAGE: image,
        "install_openwrt.py": installer.encode("utf-8"),
        "README.md": read(ROOT, "README.md"),
        "README.it.md": read(ROOT, "README.it.md"),
        "LICENSE": read(ROOT, "LICENSE"),
    }
    for bat in ("install.bat", "check.bat"):
        # cmd.exe needs CRLF to find its labels
        files[bat] = read(ROOT, "installer", bat).replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    with zipfile.ZipFile(os.path.join(out, folder + ".zip"), "w", zipfile.ZIP_DEFLATED) as z:
        for name in sorted(files):
            z.writestr(folder + "/" + name, files[name])
    latest = {"version": version, "kernel": kernel, "date": datetime.date.today().isoformat(),
              "file": folder + ".bin", "size": len(image), "sha256": digest}
    with open(os.path.join(out, "latest.json"), "w", newline="\n") as f:
        json.dump(latest, f, indent=1)
        f.write("\n")
    with open(os.path.join(out, "SHA256SUMS"), "w", newline="\n") as f:
        for name in (folder + ".zip", IMAGE, "latest.json"):
            f.write("%s  %s\n" % (hashlib.sha256(read(out, name)).hexdigest(), name))
    print(json.dumps(latest))


if __name__ == "__main__":
    main()
