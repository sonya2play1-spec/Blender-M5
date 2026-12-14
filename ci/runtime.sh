#!/bin/bash
set -euo pipefail
fetch_src() {
  local name=$1 sha=$2 url=$3
  curl --proto '=https' --proto-redir '=https' -fsSL --retry 3 "$url" -o "$RUNNER_TEMP/$name.tar.gz"
  echo "$sha  $RUNNER_TEMP/$name.tar.gz" | shasum -a 256 -c -
  echo "$name $sha $url" >> "$LOG/dependencies.txt"
  tar -xzf "$RUNNER_TEMP/$name.tar.gz" -C "$RUNNER_TEMP"
}
fetch_src numpy a7d018bfedb375a8d979ac758b120ba846a7fe764911a64465fd87b8729f4a6a \
  https://github.com/numpy/numpy/releases/download/v2.3.4/numpy-2.3.4.tar.gz
python3 ci/native.py
fetch_src oidn 9c7c77ae0d57e004479cddb7aaafd405c2cc745153bed4805413c21be610e17b \
  https://github.com/RenderKit/oidn/releases/download/v2.4.1/oidn-2.4.1.src.tar.gz
src="$RUNNER_TEMP/oidn-2.4.1"
git -C "$src" apply "$BL/build_files/build_environment/patches/oidn.diff"
git -C "$src" apply "$GITHUB_WORKSPACE/ci/oidn-frameworks.patch"
# Respect our device minimum in the bundled 2.4.1 toolchain.
sed -i '' "s/set(CMAKE_OSX_DEPLOYMENT_TARGET 14.0)/set(CMAKE_OSX_DEPLOYMENT_TARGET $IOS_MIN)/" "$src/cmake/oidn_platform.cmake"
cmake -S "$src" -B "$RUNNER_TEMP/oidn-build" -G Ninja \
  -DCMAKE_BUILD_TYPE=Release -DCMAKE_SYSTEM_NAME=iOS -DCMAKE_OSX_ARCHITECTURES=arm64 \
  -DCMAKE_OSX_DEPLOYMENT_TARGET="$IOS_MIN" -DCMAKE_OSX_SYSROOT="$(xcrun --sdk iphoneos --show-sdk-path)" \
  -DCMAKE_TRY_COMPILE_TARGET_TYPE=STATIC_LIBRARY -DCMAKE_SHARED_LINKER_FLAGS=-Wl,-headerpad_max_install_names \
  -DPython_EXECUTABLE="$(command -v python3)" -DOIDN_APPS=OFF -DOIDN_DEVICE_METAL=ON \
  -DOIDN_DEVICE_CPU=OFF -DOIDN_FILTER_RTLIGHTMAP=OFF
# Only core has a changed loader. Keep the matching shipped Metal module and API.
cmake --build "$RUNNER_TEMP/oidn-build" --target OpenImageDenoise_core --parallel 2
name=libOpenImageDenoise_core.2.4.1.dylib
core=$(find "$RUNNER_TEMP/oidn-build" -type f -name "$name" -print -quit)
test -s "$core"
cp "$core" "$RUNNER_TEMP/runtime/$name"
xcrun nm -gjU "$core" > "$LOG/oidn-exports.txt"
xcrun nm -gju "$LIB"/openimagedenoise/lib/libOpenImageDenoise{,_device_metal}.2.4.1.dylib > "$LOG/oidn-imports.txt"
python3 - "$LOG" <<'PY'
from pathlib import Path
import sys
d=Path(sys.argv[1])
used={s for s in (d/'oidn-imports.txt').read_text().splitlines() if 'oidn' in s.lower() and s.startswith('_')}
missing=used-set((d/'oidn-exports.txt').read_text().splitlines())
if not used or missing:
    raise RuntimeError(f'OIDN core ABI check failed, imports={len(used)}, missing={sorted(missing)}')
PY
cp "$RUNNER_TEMP/numpy-2.3.4"/LICENSE*.txt "$RUNNER_TEMP/runtime/"
cp "$src/LICENSE.txt" "$RUNNER_TEMP/runtime/OIDN-LICENSE.txt"
(cd "$RUNNER_TEMP/runtime" && shasum -a 256 ./* > SHA256SUMS)
