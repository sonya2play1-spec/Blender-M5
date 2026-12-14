#!/bin/bash
set -euo pipefail
sdk=$(xcrun --sdk iphoneos --show-sdk-path)
fw="$sdk/System/Library/Frameworks/OpenAL.framework"
root="$RUNNER_TEMP/blender/lib/ios_arm64"
if [ -f "$fw/Headers/al.h" ] && [ -f "$fw/OpenAL.tbd" ]; then
  lib="$fw/OpenAL.tbd"
  inc="$fw/Headers"
  echo "Using Apple iPhoneOS SDK OpenAL framework"
else
  prefix="$root/openal"
  git clone --depth 1 --branch 1.24.3 https://github.com/kcat/openal-soft.git "$RUNNER_TEMP/openal-src"
  cmake -S "$RUNNER_TEMP/openal-src" -B "$RUNNER_TEMP/openal-build" -G Ninja \
    -DCMAKE_SYSTEM_NAME=iOS -DCMAKE_OSX_SYSROOT="$sdk" -DCMAKE_OSX_ARCHITECTURES=arm64 \
    -DCMAKE_OSX_DEPLOYMENT_TARGET="$IOS_MIN" -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="$prefix" \
    -DCMAKE_TRY_COMPILE_TARGET_TYPE=STATIC_LIBRARY -DCMAKE_POSITION_INDEPENDENT_CODE=ON \
    -DLIBTYPE=STATIC -DALSOFT_UTILS=OFF -DALSOFT_EXAMPLES=OFF -DALSOFT_TESTS=OFF \
    -DALSOFT_REQUIRE_COREAUDIO=ON -DALSOFT_BACKEND_COREAUDIO=ON -DALSOFT_UPDATE_BUILD_VERSION=OFF \
    -DALSOFT_BACKEND_JACK=OFF -DALSOFT_BACKEND_PORTAUDIO=OFF -DALSOFT_BACKEND_PIPEWIRE=OFF \
    -DALSOFT_BACKEND_PULSEAUDIO=OFF -DALSOFT_BACKEND_SDL2=OFF -DALSOFT_BACKEND_SDL3=OFF \
    2>&1 | tee "$LOG/openal-configure.log"
  cmake --build "$RUNNER_TEMP/openal-build" --parallel 2 2>&1 | tee "$LOG/openal-build.log"
  cmake --install "$RUNNER_TEMP/openal-build"
  lib=$(find "$prefix/lib" -name 'libopenal.a' -print -quit)
  test -n "$lib"
  inc="$prefix/include/AL"
  test -f "$inc/al.h"
  ln -sfn AL "$prefix/include/OpenAL"
  xcrun lipo -archs "$lib" | grep -qw arm64
  echo "Using OpenAL Soft built for iPhoneOS"
fi
test -f "$lib"
test -f "$inc/al.h"
printf 'OPENAL_LIBRARY=%s\nOPENAL_INCLUDE_DIR=%s\n' "$lib" "$inc" >> "$GITHUB_ENV"
df -h .
