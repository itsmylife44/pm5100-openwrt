# OpenWrt for the Zyxel PM5100-T1 / PMG5100-T1

OpenWrt for this GPON ONT, installed from a Windows PC over the network cable. You don't open the case and you don't need a serial adapter.

**Status: experimental.** So far it runs on one device, which had Zyxel firmware V5.42(ACOB.0)b4. Use it at your own risk.

## Before you start

- The Zyxel settings, including changed passwords, are erased.
- The Zyxel firmware stays in the other slot. Going back to it still needs a UART.
- After the installation the ONT does not connect to the fiber by itself. Don't do this on the only ONT that gives you internet.
- OpenWrt saves changes about 20 seconds after you make them, so don't cut the power right away.
- If you forget the password or set a wrong IP address, you need a UART. Write both down.

## What you need

- A PC with Windows 11 and an Ethernet port. An up-to-date Windows 10 may work, and so does a USB-Ethernet adapter. Wi-Fi does not.
- [Python 3.8 or newer](https://www.python.org/downloads/), with no extra libraries.
- A network cable that goes straight from the PC to the ONT, with no router or switch in between.
- The ZIP from the [latest release](../../releases/latest).

## Install

1. Right-click the ZIP, choose **Extract all**, open the new folder and double-click `install.bat`. Don't start it from inside the ZIP.
2. Answer **Yes** when Windows asks for permission, which the program needs to set the PC's IP address. It continues in a new window.
3. Read the warnings, type `INSTALL` and press Enter.
4. Unplug the fiber from the ONT and press Enter.
5. Connect the network cable, turn the ONT on, wait 1 minute and press Enter. The program sets the PC's IP address.
6. When it asks, unplug the ONT's power supply. The program notices by itself.
7. When it asks, wait 5 seconds and plug the power back in, once.
8. During step 6 on the screen, **don't remove the power or the cable**.
9. At the end the program asks you to restart the ONT, then checks that OpenWrt answers.
10. Open `http://192.168.1.1` and log in as `root` with an empty password.
11. Set a password in **System > Administration**.

The program then puts the PC's network settings back. If you close the window halfway, it does that the next time you start it.

## IP address

| Connected to | Address |
|---|---|
| A PC, fiber disabled | `192.168.1.1`; the PC gets its own address |
| A LAN port of the router, fiber disabled | Assigned by the router within 1 or 2 minutes; look for `PM5100` in its device list |
| The WAN port of the router, fiber enabled | `192.168.1.1`, fixed, with no DHCP server |

If you enable the fiber while the ONT is on a LAN port, it waits and starts only when you move the cable. Once the fiber is enabled, don't power it on while it is connected to a LAN port. You can turn off the automatic address in **Network > Fiber > Other details**.

## Connect the fiber

You need the details of your old ONT: the GPON serial number and, if you know them, the model, hardware version and software version.

1. Open `http://192.168.1.1`, then **Network > Fiber**.
2. Fill in the details and tick **Enable the fiber**.
3. Press **Save & Apply** and wait 30 seconds.
4. Unplug the fiber from the old ONT and leave it unplugged. Two ONTs with the same serial number interfere with each other.
5. Plug the fiber into the PM5100 and connect its network port to the WAN port of the router. VLAN, PPPoE and DHCP stay configured on the router, as before.

The state should become **O5**. If it doesn't, or if it does but there is no internet, and the old ONT was a ZTE, try **Other details > Pad the model with zeros**.

With the fiber enabled the PM5100 no longer assigns addresses. If you can't open its page through the router, connect a PC directly and give it a fixed IP such as `192.168.1.33`.

Use only the details of your own ONT, on your own line.

## Charts and speed

**Status > Fiber** shows traffic, signal and temperatures for the last 5 minutes, hour or day. The data is kept in memory and starts again after a reboot. The CPU temperature is an estimate.

Hardware acceleration is on by default. On a 2.5 Gbit/s FiberCop line, speed tests gave between 1.4 and 2.1 Gbit/s down and about 1 Gbit/s up. Without acceleration the same line gave 0.6 and 0.4.

## Update

**System > GitHub Update** compares your version with the latest release and installs it. The PM5100 has no internet access of its own, so your browser downloads the file and copies it over. Keep the PC online while the page is open. The connection drops for a few minutes during the update.

The page checks the SHA-256 of the copied file, and the PM5100 checks the format and model before writing. Only the OpenWrt slot is written, and the settings stay.

Versions 1.0 and 1.1 don't have this page. From those, download `pm5100-openwrt-zyxel.bin` from the [latest release](../../releases/latest) and upload it in **System > Backup / Flash Firmware**. Never tick the option that forces the upgrade.

## Running the installer twice

It stops without writing anything. The bootloader always writes to the inactive slot, so a second installation would overwrite the Zyxel firmware. The program asks the bootloader which firmware is active and continues only if it is Zyxel's.

To see the answer without installing, use `check.bat`. It asks the same question and always stops before sending the file. You have to unplug the power here too.

This check is in the installer. Other Multiboot tools can still overwrite the original firmware.

## If it stops

| Message | What to do |
|---|---|
| Some files are missing | The ZIP was opened without extracting it. Choose **Extract all** and try again. |
| Python is not installed, or it is too old | Install it from the link above and start again. |
| The program is already open | Use the other window. |
| The file is damaged | Download the ZIP again. |
| The PM5100 did not answer | Use a direct cable, remove the power and not the cable, check antivirus and firewall, then start again. |
| OpenWrt is already installed | Nothing to fix. Power-cycle the ONT. |
| The active firmware is not one this program knows | This version is not supported yet. Nothing was written. |
| No result was received | Wait 5 minutes, power-cycle the ONT and try `http://192.168.1.1`. |

If you close the window while it is installing, **leave the power on for 15 minutes**. Then power-cycle the ONT and try `http://192.168.1.1`.

The program writes a log to `install.log` in its own folder. Attach it when you ask for help. It contains no passwords and no ONT serial number.

## Source code

- [Kernel, branch `pm5100-t1`](https://github.com/itsmylife44/airoha_kernel/tree/pm5100-t1)
- [OpenWrt, branch `pm5100-t1`](https://github.com/itsmylife44/openwrt/tree/pm5100-t1), with the device support, saved settings and web pages
- [How to build the image](https://github.com/itsmylife44/pm5100-openwrt/tree/main/build)

Both branches start from the work of [Sirherobrine23](https://github.com/Sirherobrine23), who wrote the GPON and OMCI support used here. The charts follow the look of [Peter-Pon](https://github.com/metal-stress/peter-pon-openwrt-falcon).

## License

GPL-2.0, except where a file says otherwise.
