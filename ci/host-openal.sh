#!/bin/bash
set -euo pipefail
# Host generators run on macOS. Never reuse the iPhoneOS library or headers.
host_sdk=$(xcrun --sdk macosx --show-sdk-path)
test -d "$host_sdk"
framework="$host_sdk/System/Library/Frameworks/OpenAL.framework"
probe="$RUNNER_TEMP/host-openal-link"
probe_source() {
  printf '%s\n' '#include <al.h>' 'int main(void) { return alGetError() == AL_NO_ERROR ? 0 : 1; }'
}
link_probe() {
  test -f "$host_lib" && test -f "$host_inc/al.h" &&
    probe_source | xcrun --sdk macosx clang -arch arm64 -isysroot "$host_sdk" \
      -Wno-deprecated-declarations -I"$host_inc" -x c - -x none "$host_lib" -o "$probe"
}
provider=macOS-SDK
host_lib="$framework/OpenAL.tbd"
host_inc="$framework/Headers"
if [[ ! -f $host_lib && -f $framework/Versions/A/OpenAL.tbd ]]; then
  host_lib="$framework/Versions/A/OpenAL.tbd"
fi
if [[ ! -f $host_inc/al.h && -f $framework/Versions/A/Headers/al.h ]]; then
  host_inc="$framework/Versions/A/Headers"
fi
if ! link_probe; then
  # OpenAL is deprecated on macOS. Use the runner's native OpenAL Soft bottle
  # only when the macOS SDK cannot provide a linkable library. Never package it.
  provider=Homebrew-openal-soft
  if ! brew list --versions openal-soft | grep -q '^openal-soft '; then
    HOMEBREW_NO_AUTO_UPDATE=1 HOMEBREW_NO_INSTALL_CLEANUP=1 HOMEBREW_NO_ANALYTICS=1 \
      brew install openal-soft
  fi
  prefix=$(brew --prefix openal-soft)
  host_lib="$prefix/lib/libopenal.dylib"
  host_inc="$prefix/include/AL"
  xcrun lipo -archs "$host_lib" | grep -qw arm64
  xcrun vtool -arch arm64 -show-build "$host_lib" | grep -E 'platform[[:space:]]+MACOS([[:space:]]|$)'
  link_probe
fi
# Link, but do not execute: these generators do not open audio hardware.
test "$(xcrun lipo -archs "$probe")" = arm64
xcrun vtool -show-build "$probe" | grep -E 'platform[[:space:]]+MACOS([[:space:]]|$)'
{
  printf '%s\n' "$provider" "$host_sdk" "$host_lib" "$host_inc"
  if [[ $provider == Homebrew-openal-soft ]]; then brew list --versions openal-soft; fi
  shasum -a 256 "$host_lib" "$host_inc/al.h" "$host_inc/alc.h"
  if [[ -f $host_inc/alext.h ]]; then shasum -a 256 "$host_inc/alext.h"; fi
} > "$LOG/host-openal.txt"
cat "$LOG/host-openal.txt"
{
  printf 'M5_HOST_SDK=%s\nM5_HOST_OPENAL_LIBRARY=%s\nM5_HOST_OPENAL_INCLUDE_DIR=%s\n' \
    "$host_sdk" "$host_lib" "$host_inc"
} >> "$GITHUB_ENV"
