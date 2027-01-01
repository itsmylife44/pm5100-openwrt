# OpenWrt for the Zyxel PM5100-T1

**English** · [Italiano](README.it.md)

OpenWrt for this GPON ONT. You install it from a Windows, Mac or Linux computer over the network cable, without opening the case or using a serial adapter.

<picture>
  <source media="(prefers-color-scheme: light)" srcset="docs/images/fiber-light.png">
  <img src="docs/images/fiber-dark.png" width="100%" alt="Fiber status page: connection to the provider, download and upload speed, signal, temperatures and traffic charts">
</picture>

[Download](../../releases/latest) · [Install](#install) · [Connect the fiber](#connect-the-fiber) · [Update](#update) · [If it stops](#if-it-stops)

**This is experimental, use it at your own risk.** So far it runs on one device, which had Zyxel firmware V5.42(ACOB.0)b4 and was installed from Windows. The Mac and Linux installers have been tested only with a simulated device.

## Before you start

- The Zyxel settings and passwords are erased. The Zyxel firmware stays in the other slot, but going back to it needs a UART.
- You also need a UART if you forget the password or set a wrong IP address. Write both down.
- The ONT doesn't connect to the fiber until you set it up. Don't do this on the only ONT that gives you internet.
- Changes are saved after about 20 seconds. Don't cut the power before then.

## Install

You need:

- A computer with Windows 11, macOS or Linux. An up-to-date Windows 10 may work.
- An Ethernet port or a USB-Ethernet adapter, and a cable straight to the ONT, with no router or switch in between. Wi-Fi doesn't work.
- [Python 3.8 or newer](https://www.python.org/downloads/).
- The ZIP from the [latest release](../../releases/latest), extracted.

Start the program:

- Windows: double-click `install.bat` in the extracted folder and answer Yes when Windows asks for permission. Don't use WSL, it can't reach the network port.
- Mac: open Terminal, type `cd` and a space, drag the extracted folder onto the window and press Enter. Then run `python3 install_openwrt.py`. If macOS offers the developer tools, install them and run it again. Allow access to the folder if asked.
- Linux: open a terminal in the extracted folder and run `python3 install_openwrt.py`.

On Mac and Linux, type your computer's password if asked. Nothing appears while you type.

Then:

1. Read the warnings, type `INSTALL` and press Enter.
2. Unplug the fiber from the ONT and press Enter.
3. Connect the network cable, turn the ONT on, wait 1 minute and press Enter.
4. When the program asks, unplug the ONT's power supply.
5. When it asks again, wait 5 seconds and plug the power back in, once.
6. During step 6 on the screen, **don't remove the power or the cable**.
7. Restart the ONT when the program asks, and wait until it finds OpenWrt.
8. Open `http://192.168.1.1`, log in as `root` with an empty password and set one in System > Administration.

The program puts the computer's network settings back at the end. If you close it halfway, it does that the next time you start it.

## Connect the fiber

You need the GPON serial number of your old ONT and, if you know them, its model, hardware version and software version. Use only the details of your own ONT, on your own line.

1. In Fiber settings, fill in the details and tick Enable the fiber.
2. Press Save & Apply and wait 30 seconds.
3. Unplug the fiber from the old ONT and leave it unplugged. Two ONTs with the same serial number interfere with each other.
4. Plug the fiber into the PM5100 and connect its network port to the WAN port of the router. VLAN, PPPoE and DHCP stay on the router, as before.

The state should become O5. If it doesn't, or if there is no internet, and the old ONT was a ZTE, try Other details > Pad the model with zeros.

## IP address

| Connected to | Address |
|---|---|
| A computer, fiber disabled | `192.168.1.1`; the computer gets its own address |
| A LAN port of the router, fiber disabled | Assigned by the router within 1 or 2 minutes; look for `PM5100` in its device list |
| The WAN port of the router, fiber enabled | `192.168.1.1`, fixed, with no DHCP server |

If you can't open the page through the router, connect a PC directly and give it a fixed IP such as `192.168.1.33`.

If you enable the fiber while the ONT is on a LAN port, it starts only when you move the cable. Once the fiber is enabled, don't power the ONT on while it is connected to a LAN port. You can turn off the automatic address in Fiber settings, on the Other details tab.

## Charts and speed

The Fiber page shows traffic, signal and temperatures for the last 5 minutes, hour or day. A reboot clears the data. The CPU temperature is an estimate.

<img src="docs/images/fiber-phone.png" width="240" alt="Fiber status page on a phone, in the dark theme">

Speed tests on a 2.5 Gbit/s FiberCop line:

| Hardware acceleration | Download | Upload |
|---|---|---|
| On (default) | 1.4 to 2.1 Gbit/s | About 1 Gbit/s |
| Off | 0.6 Gbit/s | 0.4 Gbit/s |

## Update

Update installs the latest release and keeps your settings. The PM5100 has no internet access of its own, so your browser downloads the file and copies it over. Keep the PC online and the page open. The connection drops for a few minutes.

<img src="docs/images/update.png" width="100%" alt="Update page with the installed version, the latest version and the Check again button">

The page checks the SHA-256 of the copied file, and the PM5100 checks the format and model before writing. Only the OpenWrt slot is written.

Versions 1.0 and 1.1 don't have this page. Download `pm5100-openwrt-zyxel.bin` from the [latest release](../../releases/latest) and upload it in System > Backup / Flash Firmware. Never tick the option that forces the upgrade.

## Running the installer twice

The bootloader always writes to the inactive slot, so a second installation would overwrite the Zyxel firmware. To prevent that, the installer asks the bootloader which firmware is active and continues only if it is Zyxel's. Other Multiboot tools can still overwrite it.

To check without installing, use `check.bat` on Windows or `python3 install_openwrt.py check` on Mac and Linux. You have to unplug the power here too.

## If it stops

| Message | What to do |
|---|---|
| Some files are missing | Extract the ZIP and start again from the extracted folder. |
| Python is not installed or too old, or `python3` is not found | Install it from the link above and start again. |
| The program is already open | Use the other window. |
| This computer has no usable Ethernet port | Connect the USB-Ethernet adapter and start again. |
| The file is damaged | Download the ZIP again. |
| The PM5100 did not answer | Use a direct cable, remove the power and not the cable, check antivirus and firewall, then start again. |
| OpenWrt is already installed | Nothing to fix. Power-cycle the ONT. |
| The active firmware is not one this program knows | This version is not supported yet. Nothing was written. |
| No result was received | Wait 5 minutes, power-cycle the ONT and try `http://192.168.1.1`. |

If you close the window while it is installing, **leave the power on for 15 minutes**. Then power-cycle the ONT and try `http://192.168.1.1`.

When you ask for help, attach `install.log` from the program's folder. It contains no passwords and no ONT serial number.

## Source code

- [Kernel](https://github.com/itsmylife44/airoha_kernel/tree/pm5100-t1)
- [OpenWrt](https://github.com/itsmylife44/openwrt/tree/pm5100-t1), with the device support and web pages
- [How to build the image](https://github.com/itsmylife44/pm5100-openwrt/tree/main/build)

Both forks start from the work of [Sirherobrine23](https://github.com/Sirherobrine23), who wrote the GPON and OMCI support. The charts follow the look of [Peter-Pon](https://github.com/metal-stress/peter-pon-openwrt-falcon).

## License

GPL-2.0, except where a file says otherwise.
