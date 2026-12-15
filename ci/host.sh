#!/bin/bash
set -euo pipefail
# No DerivedData or credentials. All file names are fixed, including for verification.
host="$RUNNER_TEMP/host-tools"
tools=(bin/makesdna bin/makesrna bin/msgfmt bin/datatoc bin/shader_tool)
case "$1" in
  record)
    source_dir="$BUILD/build_darwin_tools/Release"
    mkdir -p "$host/bin"
    for f in "${tools[@]}" CMakeCache.txt; do cp -p "$source_dir/$f" "$host/$f"; done
    printf '%s\n' "$INPUT_DIGEST" "$RUNNER_TEMP" > "$host/key"
    (cd "$host" && shasum -a 256 "${tools[@]}" CMakeCache.txt key > SHA256SUMS)
    ;;
  restore) ;;
  *) exit 2 ;;
esac
test ! -L "$host"
test ! -L "$host/bin"
(cd "$host" && shasum -a 256 "${tools[@]}" CMakeCache.txt key) | cmp - "$host/SHA256SUMS"
printf '%s\n' "$INPUT_DIGEST" "$RUNNER_TEMP" | cmp - "$host/key"
# Verify the host configure consumed the resolved native library and retained audio.
grep -Fx "OPENAL_LIBRARY:FILEPATH=$M5_HOST_OPENAL_LIBRARY" "$host/CMakeCache.txt"
grep -Fx "OPENAL_INCLUDE_DIR:PATH=$M5_HOST_OPENAL_INCLUDE_DIR" "$host/CMakeCache.txt"
grep -Fx "WITH_OPENAL:BOOL=ON" "$host/CMakeCache.txt"
grep -Fx "WITH_AUDASPACE:BOOL=ON" "$host/CMakeCache.txt"
# Target feature flags are checked separately after device configure by verify.py.
for f in "${tools[@]}"; do
  file="$host/$f"
  test -x "$file"
  test -f "$file"
  test ! -L "$file"
  test "$(xcrun lipo -archs "$file")" = arm64
  xcrun vtool -show-build "$file" | grep -E 'platform[[:space:]]+MACOS([[:space:]]|$)'
  xcrun otool -L "$file"
done
cp "$host/CMakeCache.txt" "$LOG/host-CMakeCache.txt"
cp "$host/SHA256SUMS" "$LOG/host-tools.sha256"
if [[ $1 == record ]] && (( $(du -sk "$host" | awk '{print $1}') <= 262144 )); then
  echo 'cacheable=true' >> "$GITHUB_OUTPUT"
fi
