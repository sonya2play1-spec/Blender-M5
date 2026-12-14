#!/bin/bash
set -euo pipefail
export LC_ALL=C
sdk=$(xcrun --sdk iphoneos --show-sdk-path)
cc=(xcrun --sdk iphoneos clang++ -target "arm64-apple-ios$IOS_MIN" -isysroot "$sdk" -std=c++17)
aom="$LIB/aom/lib/libaom.a"
x265="$LIB/x265/lib/libx265.a"
av="$LIB/ffmpeg/lib/libavcodec.a"
if [[ $1 == archives ]]; then
  (cd "$LIB" && shasum -a 256 -c "$GITHUB_WORKSPACE/ci/codec-sha256.txt")
  python3 ci/macho.py "$LIB" | tee "$LOG/platforms.txt"
  python3 ci/native.py original
  for path in "$aom" "$x265" "$av"; do
    file "$path"
    test "$(xcrun lipo -archs "$path")" = arm64
    stem=$(basename "$path")
    xcrun nm -gU "$path" > "$LOG/$stem.definitions.txt"
    xcrun nm -gu "$path" > "$LOG/$stem.references.txt"
  done
  grep -E '[[:space:]]T[[:space:]]+_aom_codec_build_config$' "$LOG/libaom.a.definitions.txt"
  grep -E '[[:space:]]T[[:space:]]+_x265_api_get_209$' "$LOG/libx265.a.definitions.txt"
  for sym in _aom_codec_build_config _x265_api_get_209; do
    grep -E "(^|[[:space:]])$sym$" "$LOG/libavcodec.a.references.txt"
  done
  "${cc[@]}" ci/codecs.cpp "$x265" "$aom" -o "$RUNNER_TEMP/codec-test"
  exe="$RUNNER_TEMP/codec-test"
elif [[ $1 == ffmpeg ]]; then
  python3 ci/verify.py configure
  exe="$RUNNER_TEMP/ffmpeg-test"
  "${cc[@]}" -DPROBE_FFMPEG -I"$LIB/ffmpeg/include" ci/codecs.cpp @"$LOG/ffmpeg.args" \
    "$LIB/openjpeg/lib/libopenjp2.a" "$LIB/zlib/lib/libz.dylib" -liconv -lbz2 -llzma \
    -framework CoreFoundation -framework CoreMedia -framework CoreVideo -framework AudioToolbox \
    -framework VideoToolbox -framework Security -framework Foundation -o "$exe"
else
  exit 2
fi
xcrun vtool -show-build "$exe"
xcrun otool -L "$exe"
python3 ci/verify.py "$exe"
