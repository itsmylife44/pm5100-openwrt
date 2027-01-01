# Instructions for coding agents

OpenWrt for the Zyxel PM5100-T1, a GPON ONT with an EN7523 chip. The code is in three repositories of `itsmylife44`:

| Repository | Branch | Contents |
|---|---|---|
| `pm5100-openwrt` | `main` | Guide, installer, tests, build files, workflows |
| `openwrt` | `pm5100-t1` | OpenWrt. Web pages and device scripts are in `package/utils/airoha/pm5100-support` |
| `airoha_kernel` | `pm5100-t1` | Kernel |

Run `git pull --ff-only` before you start: the owner works from more than one computer.

## Before every push

Run the checks for what you changed. Do not push if one fails.

| Changed | Check |
|---|---|
| `build/luci.patch` | `build/check_luci_patch.sh` |
| `installer/` | `python3 -B tests/test_unix.py` (needs Linux or Mac, see the start of the file) |
| A `.js` page | Copy it to the device and open it, see below |
| A `.json` file | `python3 -m json.tool FILE` |

`README.it.md` is the Italian copy of `README.md`: change both together. Names of menus, buttons and messages stay in English.

Changes to `.md` files alone do not start a build, in any of the three repositories.

After a push that starts a build, follow the build to the end. If it fails, read the log, find the cause and fix it before doing anything else. A successful build only means that the code compiles.

## Changing LuCI itself

`build/luci.patch` changes files of LuCI, for example the theme. LuCI is pinned to one commit in `build/feeds.conf`, and the patch must match that commit exactly. Files copied from the device, from the LuCI master branch or from another OpenWrt version are different.

1. `build/check_luci_patch.sh /tmp/luci` downloads the right files and applies the current patch.
2. Edit the files in `/tmp/luci`.
3. Compare them with the originals of the pinned commit to make the new patch. Never edit the context lines by hand.
4. Run `build/check_luci_patch.sh` again, without a folder.

Keep the `pm5100-config.on` condition in `header.ut`: the build stops without it.

## Changing the web pages

- The `Makefile` of `pm5100-support` shows where each file goes on the device. A new file needs a line there.
- `pm5100-ui.js` is installed as `/www/luci-static/resources/pm5100/ui.js`.
- `fiber.js`, `fiber-status.js`, `05_pm5100.js` and `menu.js` use the functions of `pm5100-ui.js`. If you rename one, change all of them.
- `theme.css` is the look of all LuCI pages and `menu.js` builds the sidebar. `header.ut` and `footer.ut` in `build/luci.patch` load them.
- Pages must work on phones and in the light and dark themes, and must not load anything from the internet.
- To try a page, copy it with `scp -O FILE root@192.168.1.1:PATH` and open it in a private window. A reboot brings the original back. Ask the owner before copying.

## Never do this

- Never write to the `tclinux` slot, the original Zyxel firmware. OpenWrt lives in `tclinux_slave`, whose last 8 MB hold the saved settings.
- Never weaken the checks that protect that slot, in the installer, `pm5100-slot.c`, the sysupgrade code or `make_image.py`.
- Never write to the flash of a device yourself: no `mtd`, `sysupgrade`, `firstboot` or `fw_setenv`.
- Never remove the SHA-256 check or `sysupgrade --test` from `update.js`, and never force an upgrade.
- Never reboot the device or change its network or fiber settings without asking. It carries the owner's internet connection.
- Never put serial numbers, passwords, MAC addresses or public IP addresses in code, commits or releases.
- Never clear "pre-release" on a release. The owner does it after testing, because it offers the build to every user.

## Commits

- Author and committer are only `itsmylife44`. No `Co-Authored-By`, no "Generated with", no other signatures.
- Commit and push only when the owner says so. Never force-push.
- Plain English in code, commits and pages. One change per commit; say what changes and why.
- When several repositories change, push `pm5100-openwrt` last: its push starts the build. For the other two alone, run `gh workflow run build.yml -R itsmylife44/pm5100-openwrt`.

## Kernel

- Some file names differ only by case. Clone it on a case-sensitive disk: Linux, WSL, or a case-sensitive disk image on a Mac.
- Do not merge a new kernel version unless asked. The fork carries backports that often conflict.
