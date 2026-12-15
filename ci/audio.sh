#!/bin/bash
set -euo pipefail
export LC_ALL=C
xcodebuild -project "$BUILD/Blender.xcodeproj" -configuration Release -sdk iphoneos \
  -target audaspace -jobs 2 CODE_SIGNING_ALLOWED=NO CODE_SIGNING_REQUIRED=NO CODE_SIGN_IDENTITY= build
generated="$BUILD/extern/audaspace"
for plugin in CoreAudioDevice OpenALDevice FFMPEG SndFile; do
  grep -F "STATIC_PLUGIN_REGISTER($plugin)" "$generated/PluginManager.cpp"
done
lib=$(python3 - "$BUILD" <<'PY'
from pathlib import Path
import sys
files = [p for p in Path(sys.argv[1]).rglob('libaudaspace.a')
         if 'build_darwin_tools' not in p.parts and p.is_file()]
if len(files) != 1:
    raise SystemExit(f'Expected one device Audaspace archive: {files}')
print(files[0])
PY
)
sdk=$(xcrun --sdk iphoneos --show-sdk-path)
out="$RUNNER_TEMP/audio-probe"
xcrun --sdk iphoneos clang++ -isysroot "$sdk" -target "arm64-apple-ios$IOS_MIN" -std=c++17 \
  -I"$BL/extern/audaspace/include" -I"$generated" ci/audio-probe.cpp "$lib" \
  "$LIB/rubberband/lib/librubberband.a" "$LIB/sndfile/lib/libsndfile.a" "$LIB/flac/lib/libFLAC.a" \
  @"$LOG/ffmpeg.args" "$LIB/fftw3/lib/libfftw3.a" "$LIB/fftw3/lib/libfftw3f.a" \
  "$LIB/openjpeg/lib/libopenjp2.a" "$LIB/zlib/lib/libz.dylib" "$OPENAL_LIBRARY" \
  -liconv -lbz2 -llzma -framework CoreFoundation -framework CoreMedia -framework CoreVideo \
  -framework AudioToolbox -framework CoreAudio -framework AVFAudio -framework VideoToolbox \
  -framework Security -framework Foundation -framework Accelerate -o "$out"
python3 ci/verify.py "$out"
xcrun otool -L "$out"
python3 ci/package.py audio-imports "$out"
