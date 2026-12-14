#!/bin/bash
set -euo pipefail
fetch_pinned() {
  local name=$1 dir=$2 url=$3 sha=$4
  git init -q "$dir"
  git -C "$dir" remote add origin "$url"
  git -C "$dir" lfs install --local
  git -C "$dir" config lfs.storage "$RUNNER_TEMP/lfs/$name"
  git -C "$dir" fetch --no-tags --depth=1 origin "$sha"
  GIT_LFS_SKIP_SMUDGE=1 git -C "$dir" checkout --detach FETCH_HEAD
  test "$(git -C "$dir" rev-parse HEAD)" = "$sha"
  git -C "$dir" lfs pull
  git -C "$dir" lfs fsck --objects HEAD
  git -C "$dir" lfs ls-files | awk '$2 == "-" {print; bad=1} END {exit bad}'
  printf '%s %s %s\n' "$name" "$sha" "$url" | tee -a "$LOG/dependencies.txt"
}
fetch_pinned blender "$BL" https://projects.blender.org/blender/blender.git "$SOURCE_SHA"
git -C "$BL" rev-parse HEAD > "$LOG/source-commit.txt"
test "$(git -C "$BL" rev-parse HEAD:lib/macos_arm64)" = "$MAC_SHA"
grep -E '^#define BLENDER_VERSION' "$BL/source/blender/blenkernel/BKE_blender_version.h"
fetch_pinned mac "$BL/lib/macos_arm64" https://projects.blender.org/blender/lib-macos_arm64.git "$MAC_SHA"
fetch_pinned ios "$LIB" https://projects.blender.org/WilliamReynish/lib-ios_arm64.git "$IOS_SHA"
shasum -a 256 -c patches/SHA256SUMS
cp patches/SHA256SUMS "$LOG/patches.txt"
for patch in "$GITHUB_WORKSPACE"/patches/*.patch; do
  git -C "$BL" apply --check "$patch"
  git -C "$BL" apply "$patch"
done
git -C "$BL" diff --check
git -C "$BL" diff --stat | tee "$LOG/source-diff.txt"
test -f "$LIB/python/include/python3.13/Python.h"
test -f "$LIB/python/lib/libpython3.13.a"
test -f "$LIB/python/lib/python3.13/site-packages/numpy/_core/include/numpy/arrayobject.h"
df -h .
PYTHONPATH=ci python3 - "$LIB/python/lib/python3.13/site-packages/numpy" <<'PYINV'
from pathlib import Path
import sys
from inventory import device_modules
print('Pinned NumPy extensions', len(device_modules(Path(sys.argv[1]))))
PYINV
