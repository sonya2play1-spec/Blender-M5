#!/bin/bash
set -euo pipefail
base=(-project "$BUILD/Blender.xcodeproj" -configuration Release -sdk iphoneos
  CODE_SIGNING_ALLOWED=NO CODE_SIGNING_REQUIRED=NO CODE_SIGN_IDENTITY=)
case "$1" in
  configure)
    cmake -S "$BL" -B "$BUILD" -G Xcode \
      -DCMAKE_BUILD_TYPE=Release -DAPPLE_TARGET_DEVICE=ios -DCMAKE_SYSTEM_NAME=iOS \
      -DCMAKE_PREFIX_PATH="$LIB" -DCMAKE_OSX_ARCHITECTURES=arm64 \
      -DIOS_MIN_DEPLOYMENT_TARGET:STRING="$IOS_MIN" -DCMAKE_OSX_DEPLOYMENT_TARGET="$IOS_MIN" \
      -DCMAKE_XCODE_ATTRIBUTE_IPHONEOS_DEPLOYMENT_TARGET="$IOS_MIN" \
      -DCMAKE_XCODE_ATTRIBUTE_CODE_SIGNING_ALLOWED=NO \
      -DCMAKE_XCODE_ATTRIBUTE_CODE_SIGNING_REQUIRED=NO \
      -DCMAKE_INSTALL_PREFIX="$RUNNER_TEMP/stage" \
      -DOPENAL_LIBRARY="$OPENAL_LIBRARY" -DOPENAL_INCLUDE_DIR="$OPENAL_INCLUDE_DIR" \
      -DFFMPEG_X265_LIBRARY:FILEPATH="$LIB/x265/lib/libx265.a" \
      -DFFMPEG_AOM_LIBRARY:FILEPATH="$LIB/aom/lib/libaom.a" \
      -DPYTHON_LIBRARY:FILEPATH="$LIB/python/lib/libpython3.13.dylib" -DIOS_SHARED_PYTHON=ON \
      -DWITH_INSTALL_COPYRIGHT=ON
    cp "$BUILD/CMakeCache.txt" "$BUILD/ffmpeg-libraries.txt" "$LOG/"
    grep -E '^WITH_.*:(BOOL|STRING)=' "$BUILD/CMakeCache.txt" > "$LOG/features.txt"
    xcodebuild -list -project "$BUILD/Blender.xcodeproj" > "$LOG/targets.txt"
    xcodebuild "${base[@]}" -target blender -showBuildSettings > "$LOG/settings.log"
    grep -E ' (ARCHS|CODE_SIGNING_ALLOWED|SDKROOT|PLATFORM_NAME|IPHONEOS_DEPLOYMENT_TARGET|TARGETED_DEVICE_FAMILY) = ' "$LOG/settings.log"
    ;;
  host)
    xcodebuild "${base[@]}" -target blender_cross_tools_compile -jobs 2 build
    dir="$BUILD/build_darwin_tools/Release"
    for tool in makesdna makesrna msgfmt datatoc shader_tool; do
      test -x "$dir/bin/$tool"
      xcrun lipo -archs "$dir/bin/$tool" | grep -qw arm64
      xcrun vtool -show-build "$dir/bin/$tool" | grep -E 'platform[[:space:]]+MACOS([[:space:]]|$)'
    done
    cp "$dir/CMakeCache.txt" "$LOG/host-CMakeCache.txt"
    ;;
  compile)
    xcodebuild "${base[@]}" -target install -jobs 2 build
    python3 ci/verify.py compile
    cp "$BUILD/install_manifest.txt" "$LOG/"
    test -x "$RUNNER_TEMP/stage/Blender.app/Blender"
    ;;
  *) exit 2 ;;
esac
df -h .
