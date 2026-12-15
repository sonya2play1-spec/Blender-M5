"""Inventory derived from the tracked files in lib-ios_arm64 at 8013132e."""
from pathlib import Path
from macho import check

MODULES = tuple(Path(__file__).with_name('numpy-modules.txt').read_text().splitlines())
SUFFIX = '.cpython-313-darwin.so'
CORE = 'libOpenImageDenoise_core.2.4.1.dylib'


def verify_files(actual, wanted, label):
    check(actual == wanted,
          f'{label} inventory drift, missing={sorted(wanted-actual)}, extra={sorted(actual-wanted)}')


def native_files(root):
    paths = {}
    check(root.is_dir() and not root.is_symlink(), f'Invalid native directory {root}')
    for path in root.rglob('*'):
        check(not path.is_symlink(), f'Unexpected link in module tree {path}')
        if path.suffix.lower() not in ('.so', '.dylib', '.bundle', '.pyd'):
            continue
        check(path.is_file(), f'Not a regular module {path}')
        paths[path.relative_to(root).as_posix()] = path
    return paths


def device_modules(root):
    names = {path + SUFFIX for path in MODULES}
    verify_files(set(native_files(root)), names, 'NumPy in lib-ios')
    return [root/name for name in sorted(names)]


def replacements(runtime):
    names = {Path(path).name+SUFFIX for path in MODULES}
    check(len(names) == len(MODULES), 'Duplicate NumPy module basenames')
    files = native_files(runtime)
    verify_files(set(files), names | {CORE}, 'Runtime')
    return files


def framework_markers(version):
    root = version/'python/lib/python3.13/site-packages/numpy'
    names = {root/(path + '.fwork') for path in MODULES}
    verify_files(set(version.rglob('*.fwork')), names, 'NumPy markers')
    return sorted(names)
