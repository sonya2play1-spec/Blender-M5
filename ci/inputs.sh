#!/bin/bash
set -euo pipefail
mkdir -p "$LOG" "$RUNNER_TEMP/lfs"
test "$(uname -m)" = arm64
test "$(uname -s)" = Darwin
{
  sw_vers
  xcodebuild -version
  xcrun --sdk iphoneos --show-sdk-version
  xcrun --sdk iphoneos --show-sdk-build-version
  xcrun --sdk macosx --show-sdk-version
  cmake --version
  ninja --version
  python3 -V
  git lfs version
  printf '%s\n' "$SOURCE_SHA" "$MAC_SHA" "$IOS_SHA" "iPhoneOS arm64 Release $IOS_MIN"
  shasum -a 256 patches/*.patch ci/*.patch ci/*.sh ci/*.cpp ci/*.txt ci/*.ini.in \
    ci/{inventory,macho,native,stage,verify}.py .github/workflows/blender-official.yml
} | tee "$LOG/environment.txt"
echo "key=$(shasum -a 256 "$LOG/environment.txt" | cut -d' ' -f1)" >> "$GITHUB_OUTPUT"
shasum -a 256 ci/{package,prepare_testflight}.py > "$LOG/packaging.txt"
echo "$GITHUB_SHA" > "$LOG/workflow-commit.txt"
df -h .
# Only ephemeral build caches on the hosted VM.
for p in "$HOME/Library/Caches/Homebrew" "$HOME/Library/Developer/Xcode/DerivedData"; do
  if [[ -d $p ]]; then rm -rf "$p"; fi
done
df -h .
