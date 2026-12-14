"""Inventory derived from the tracked files in lib-ios_arm64 at 8013132e."""
from pathlib import Path
from macho import check

MODULES = tuple(Path(__file__).with_name('numpy-modules.txt').read_text().splitlines())
SUFFIX = '.cpython-313-darwin.so'
CORE = 'libOpenImageDenoise_core.2.4.1.dylib'


def verify_files(actual, wanted, label):
    check(actual == wanted,
          f'{label} inventory drift, missing={sorted(wanted-actual)}, extra={sorted(actual-wanted)}')


def device_modules(root):
    names = {path + SUFFIX for path in MODULES}
    verify_files({str(p.relative_to(root)) for p in root.rglob('*.so')}, names, 'NumPy in lib-ios')
    return [root/name for name in sorted(names)]


def replacements(runtime):
    names = {Path(path).name+SUFFIX for path in MODULES}
    check(len(names) == len(MODULES), 'Duplicate NumPy module basenames')
    files = {f.name: f for f in runtime.iterdir() if f.suffix in ('.so', '.dylib')}
    verify_files(set(files), names | {CORE}, 'Runtime')
    return files


def framework_markers(version):
    root = version/'python/lib/python3.13/site-packages/numpy'
    names = {root/(path + '.fwork') for path in MODULES}
    verify_files(set(version.rglob('*.fwork')), names, 'NumPy markers')
    return sorted(names)
