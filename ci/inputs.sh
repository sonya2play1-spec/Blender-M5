#!/bin/bash
set -euo pipefail
mkdir -p "$LOG" "$RUNNER_TEMP/lfs"
test "$(uname -m)" = arm64
test "$(uname -s)" = Darwin
{
  echo "Runner image ${ImageOS:-macOS} ${ImageVersion:-unknown}"
  sw_vers
  xcodebuild -version
  xcrun --sdk iphoneos clang++ --version
  xcrun --sdk iphoneos --show-sdk-version
  xcrun --sdk iphoneos --show-sdk-build-version
  xcrun --sdk macosx --show-sdk-version
  cmake --version
  ninja --version
  python3 -V
  git lfs version
  printf '%s\n' "$SOURCE_SHA" "$MAC_SHA" "$IOS_SHA" "iPhoneOS arm64 Release $IOS_MIN"
  shasum -a 256 patches/*.patch ci/*.patch ci/*.sh ci/*.cpp ci/*.txt ci/*.ini.in \
    ci/{inventory,macho,module_key,native,stage,verify}.py .github/workflows/blender-official.yml
} | tee "$LOG/environment.txt"
# Verify the actual target before downloading any LFS data. A macOS 26 fallback
# is unsafe when some of the pinned x265 archive members require iOS 27.
sdk=$(xcrun --sdk iphoneos --show-sdk-path)
sdk_version=$(xcrun --sdk iphoneos --show-sdk-version)
PYTHONPATH=ci python3 - "$sdk_version" "$IOS_MIN" <<'PYSDK'
import sys
from macho import check, parts
sdk, minimum = sys.argv[1:]
check(parts(sdk) >= parts(minimum), f'iPhoneOS SDK {sdk} is too old for {minimum}')
PYSDK
printf '%s\n' '#include <TargetConditionals.h>' \
  '#if !TARGET_OS_IOS || TARGET_OS_SIMULATOR || TARGET_OS_MACCATALYST || !defined(__arm64__)' \
  '#error Expected physical iOS arm64' '#endif' 'int main() {return 0;}' |
  xcrun --sdk iphoneos clang++ -isysroot "$sdk" -target "arm64-apple-ios$IOS_MIN" \
    -x c++ - -o "$RUNNER_TEMP/toolchain-test"
python3 ci/verify.py "$RUNNER_TEMP/toolchain-test"
# Record native host inputs independently of the NumPy/OIDN cache signature.
bash ci/host-openal.sh
echo "key=$(shasum -a 256 "$LOG/environment.txt" "$LOG/host-openal.txt" | shasum -a 256 | cut -d' ' -f1)" >> "$GITHUB_OUTPUT"
shasum -a 256 ci/{package,prepare_testflight}.py > "$LOG/packaging.txt"
echo "$GITHUB_SHA" > "$LOG/workflow-commit.txt"
df -h .
# Only ephemeral build caches on the hosted VM.
for p in "$HOME/Library/Caches/Homebrew" "$HOME/Library/Developer/Xcode/DerivedData"; do
  if [[ -d $p ]]; then rm -rf "$p"; fi
done
df -h .
