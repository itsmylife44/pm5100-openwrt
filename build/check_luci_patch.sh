#!/bin/bash
# Checks that luci.patch applies to the LuCI version pinned in feeds.conf.
# Works on Linux and Mac. With a folder as argument, leaves the patched files there.
set -euo pipefail

here=$(cd "$(dirname "$0")" && pwd)
commit=$(sed -n 's#^src-git luci .*luci\.git^##p' "$here/feeds.conf")
dir=${1:-$(mktemp -d)}
mkdir -p "$dir"
cd "$dir"
sed -n 's#^+++ b/\([^[:space:]]*\).*#\1#p' "$here/luci.patch" | while read -r file; do
	mkdir -p "$(dirname "$file")"
	curl -fsSL --retry 3 -o "$file" "https://raw.githubusercontent.com/openwrt/luci/$commit/$file"
done
if ! GIT_CEILING_DIRECTORIES=$(dirname "$PWD") git apply -v "$here/luci.patch"; then
	echo "build/luci.patch does not match LuCI $commit."
	echo "Make the patch again from the files of that commit, not from the device or another LuCI version."
	exit 1
fi
echo "luci.patch applies to LuCI $commit"
