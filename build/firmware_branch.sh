#!/bin/bash
# Replaces files on the "firmware" branch, which the update page reads.
# The branch always has a single commit, so old images do not pile up.
# Usage: build/firmware_branch.sh MESSAGE FILE...
set -euo pipefail
message=$1; shift
tmp=$(mktemp -d)
url="https://x-access-token:$GH_TOKEN@github.com/$GITHUB_REPOSITORY.git"
if git ls-remote --exit-code "$url" refs/heads/firmware > /dev/null; then
	git clone -q --depth 1 -b firmware "$url" "$tmp"
else
	git init -q -b firmware "$tmp"
	git -C "$tmp" remote add origin "$url"
fi
for f in "$@"; do
	case "$f" in *.bin) rm -f "$tmp"/*.bin;; esac
	cp "$f" "$tmp/"
done
cd "$tmp"
git checkout -q --orphan new
git add -A
git -c user.name="$GITHUB_REPOSITORY_OWNER" \
	-c user.email="$GITHUB_REPOSITORY_OWNER_ID+$GITHUB_REPOSITORY_OWNER@users.noreply.github.com" \
	commit -q -m "$message"
git push -q --force origin HEAD:firmware
