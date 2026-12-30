#!/bin/bash
# Builds the kernel, the OpenWrt image and the installer ZIP.
# Usage: build/build.sh VERSION WORK_DIR OUTPUT_DIR
# WORK_DIR must contain the "linux" and "openwrt" checkouts (branch pm5100-t1).
# USE_CCACHE=1 keeps compiled objects in openwrt/.ccache. TOOLCHAIN_READY=1 uses the
# host tools and the two compilers already in openwrt/staging_dir instead of building them.
set -euo pipefail

version=$1 work=$(realpath "$2") out=$(mkdir -p "$3" && realpath "$3")
here=$(dirname "$(realpath "$0")")
jobs=${JOBS:-$(nproc)}
kernel=$(sed -n 's/^\(VERSION\|PATCHLEVEL\|SUBLEVEL\) = //p' "$work/linux/Makefile" | head -n 3 | paste -sd.)

cd "$work/openwrt"
cp "$here/feeds.conf" feeds.conf
./scripts/feeds update -a
if git -C feeds/luci apply --check "$here/luci.patch" 2>/dev/null; then
	git -C feeds/luci apply "$here/luci.patch"
fi
grep -q pm5100-config.on feeds/luci/themes/luci-theme-bootstrap/ucode/template/themes/bootstrap/header.ut
./scripts/feeds install -a

# read by the update page
mkdir -p files/etc
printf '{"version":"%s","kernel":"%s"}\n' "$version" "$kernel" > files/etc/pm5100-release

sed "s#^CONFIG_EXTERNAL_KERNEL_TREE=.*#CONFIG_EXTERNAL_KERNEL_TREE=\"$work/linux\"#" "$here/config" > .config
if [ -n "${USE_CCACHE:-}" ]; then
	echo CONFIG_CCACHE=y >> .config
fi
make defconfig
if [ -n "${USE_CCACHE:-}" ]; then
	grep -q '^CONFIG_CCACHE=y' .config
fi
if [ -n "${TOOLCHAIN_READY:-}" ]; then
	ls staging_dir/host/bin/ccache staging_dir/toolchain-arm*/bin/*-gcc
	sed -i 's# $(tool[a-z]*/stamp-compile)##g' Makefile
	# the second compiler, for the firmware of the packet engine
	sed -i '\#/package-toolchain/%/compile:#{s#: .*#:#;n;s#.*#\t@test -x $(TOPDIR)/staging_dir/toolchain-$*/bin/*-gcc#}' toolchain/Makefile
	if grep ' $(tool[a-z]*/stamp-compile)' Makefile || ! grep -q '@test -x .*toolchain-' toolchain/Makefile; then
		exit 1
	fi
fi
grep -q '^CONFIG_PACKAGE_pm5100-support=y' .config
make download -j8
if ! make -j"$jobs"; then
	echo "Build failed, running again with one job to show the error"
	make -j1 V=s 2>&1 | tail -n 200
	exit 1
fi

python3 "$here/make_image.py" "$work/openwrt" "$work/linux" "$out/pm5100-openwrt-zyxel.bin"
python3 "$here/package.py" "$version" "$kernel" "$out"
