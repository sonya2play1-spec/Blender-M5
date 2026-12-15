"""Select native module caches using the actual toolchain, sources and build recipes."""
import hashlib
import re
import sys
from pathlib import Path


INPUTS = (
    'ci/runtime.sh', 'ci/interpreter.sh', 'ci/oidn-frameworks.patch',
    'ci/native.py', 'ci/macho.py', 'ci/inventory.py', 'ci/numpy-modules.txt',
    'ci/numpy_apple_cross.ini.in', 'ci/numpy_apple_native.ini.in',
)
BUILD7_SIGNATURE = '1b4abca38ab1e92a0b78836644b4b5303780e81d234238e79be30431659081b0'
BUILD7_CACHE = 'modules-macOS-ARM64-iphoneos-f415d086b07b2a814544c9123dfae8453fc8e247560ce461fa9435a5868fb64a'


def signature(report, upstream_patch):
    first = re.search(r'^[0-9a-f]{64}  ', report, re.M)
    if first is None:
        raise ValueError('Missing hashed inputs in toolchain report')
    entries = {p: h for h, p in re.findall(r'^([0-9a-f]{64})  (.+)$', report, re.M)}
    digest = hashlib.sha256(report[:first.start()].encode())
    for name in INPUTS:
        digest.update((name + '\0' + entries[name] + '\n').encode())
    digest.update(upstream_patch)
    return digest.hexdigest()


if __name__ == '__main__':
    report, patch = (Path(p) for p in sys.argv[1:])
    key = signature(report.read_text(), patch.read_bytes())
    print('key=' + key)
    print('legacy=' + (BUILD7_CACHE if key == BUILD7_SIGNATURE else ''))
