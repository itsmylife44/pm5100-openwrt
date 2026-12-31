# Building the image

GitHub builds the kernel and the image after every change here, and checks the two source forks every 6 hours. Each build becomes a pre-release. Changes to documents alone don't start one.

The compiler and the compiled objects are kept in the GitHub cache, so only the first build starts from nothing. When the files that define the compiler change, it is built again.

## Offer a build to users

Install the pre-release on a PM5100 and use it for a few hours. If it works, edit the release on GitHub, clear **Set as a pre-release** and save. The update page then offers that same file. Nothing is built again.

## New kernel versions

A daily check opens an issue when kernel.org publishes a newer version of the series. Merging it is manual, because the fork carries backports that often conflict. Once the merge is pushed to the `pm5100-t1` branch, the build starts within 6 hours.

## Build it yourself

You need Linux, about 30 GB of free space and the [packages OpenWrt asks for](https://openwrt.org/docs/guide-developer/toolchain/install-buildsystem).

```sh
mkdir work
git clone --depth 1 -b pm5100-t1 https://github.com/itsmylife44/airoha_kernel.git work/linux
git clone --depth 1 -b pm5100-t1 https://github.com/itsmylife44/openwrt.git work/openwrt
git clone https://github.com/itsmylife44/pm5100-openwrt.git
pm5100-openwrt/build/build.sh 1.2.0 work out
```

The image, the installer ZIP and the checksums end up in `out`.

| File | Purpose |
|---|---|
| `build.sh` | Runs the whole build |
| `config` | OpenWrt configuration |
| `feeds.conf` | Package feeds, pinned to a commit |
| `luci.patch` | Changes to LuCI: theme, and the warning about lost settings hidden when they are being saved |
| `check_luci_patch.sh` | Checks that the patch matches the pinned LuCI |
| `make_image.py` | Writes the image in the format of the Zyxel bootloader |
| `package.py` | Creates the installer ZIP and `latest.json` |
| `firmware_branch.sh` | Updates the branch read by the update page |
