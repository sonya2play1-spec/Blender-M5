#!/bin/bash
set -euo pipefail
host="$BL/lib/macos_arm64/python/lib/python3.13/site-packages"
target="$LIB/python/lib/python3.13/site-packages"
info=certifi-2025.4.26.dist-info
grep -qx 'Root-Is-Purelib: true' "$host/$info/WHEEL"
grep -qx 'Tag: py3-none-any' "$host/$info/WHEEL"
test -s "$host/$info/licenses/LICENSE"
mkdir -p "$target/certifi"
for f in __init__.py __main__.py core.py py.typed cacert.pem; do
  cp "$host/certifi/$f" "$target/certifi/$f"
done
cp -R "$host/$info" "$target/"
echo "2b7b1026f18a297e2148189ca0cbe7d3e7f9efc36f7231ccc2820a404feb5596  $target/certifi/cacert.pem" | shasum -a 256 -c -
python3 - "$target/certifi/cacert.pem" <<'PY'
import ssl, sys
ctx = ssl.create_default_context(cafile=sys.argv[1])
if not ctx.check_hostname or ctx.verify_mode != ssl.CERT_REQUIRED or not ctx.get_ca_certs():
    raise RuntimeError('invalid certifi roots')
print('Host TLS root parsing only', ctx.cert_store_stats())
PY
# Link the pinned iOS CPython once. NumPy's frameworks and Blender use this same
# image, with all Python references resolved at link time.
sdk=$(xcrun --sdk iphoneos --show-sdk-path)
out="$LIB/python/lib/libpython3.13.dylib"
xcrun --sdk iphoneos clang++ -target "arm64-apple-ios$IOS_MIN" -isysroot "$sdk" \
  -dynamiclib -Wl,-headerpad_max_install_names -Wl,-install_name,@rpath/libpython3.13.dylib \
  -Wl,-force_load,"$LIB/python/lib/libpython3.13.a" \
  "$LIB/ssl/lib/libssl.a" "$LIB/ssl/lib/libcrypto.a" "$LIB/ffi/lib/libffi.a" \
  "$LIB/sqlite/lib/libsqlite3.a" "$LIB/lzma/lib/liblzma.a" "$LIB/bzip2/lib/libbz2.a" \
  "$LIB/zlib/lib/libz.dylib" -framework CoreFoundation -framework Security -o "$out"
xcrun vtool -show-build "$out"
xcrun otool -L "$out"
xcrun nm -gU "$out" > "$LOG/python-exports.txt"
grep -E ' T _Py_InitializeFromConfig$' "$LOG/python-exports.txt"
grep -E ' T _PyInit__ssl$' "$LOG/python-exports.txt"
shasum -a 256 "$out" "$target/certifi/cacert.pem" >> "$LOG/dependencies.txt"
