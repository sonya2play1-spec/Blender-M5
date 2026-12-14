"""Build the pure device replacements used by the framework packager."""
import os
from pathlib import Path
import re
import shutil
import subprocess as sp
from macho import check, inspect, parts
from inventory import CORE, MODULES, SUFFIX, device_modules, replacements


def command(*args):
    return sp.check_output(args, text=True).strip()


def numpy_config(directory, source, lib, host, sdk, minimum):
    tools = {k: command('xcrun', '--sdk', 'iphoneos', '--find', name)
             for k, name in [('CMAKE_C_COMPILER', 'clang'), ('CMAKE_CXX_COMPILER', 'clang++'),
                             ('CMAKE_AR', 'ar'), ('CMAKE_STRIP', 'strip')]}
    tools.update(PYTHON_BINARY=host, CMAKE_OSX_SYSROOT=sdk, LIBDIR=lib,
                 APPLE_OS_MINVERSION_CFLAG='-miphoneos-version-min='+minimum,
                 PYTHON_SHORT_VERSION='3.13')
    for kind in ('cross', 'native'):
        template = Path(__file__).with_name(f'numpy_apple_{kind}.ini.in').read_text()
        text = re.sub(r'@([A-Z_]+)@', lambda m: str(tools[m[1]]), template)
        if kind == 'cross':
            # Meson's AppleDynamicLinker uses -dynamiclib and strict resolution for ios.
            text = text.replace("system = 'darwin'", "system = 'ios'")
            text = re.sub(r"(_link_args = \[.*)\]$",
                          rf"\1, '{lib}/python/lib/libpython3.13.dylib', '-Wl,-headerpad_max_install_names']",
                          text, flags=re.M)
        (directory/f'{kind}.ini').write_text(text)
    sp.run([host, '-c', 'import Cython, sys; print(sys.version, Cython.__version__)'], check=True)
    env = dict(os.environ, PKG_CONFIG_LIBDIR=str(directory/'pkgconfig'), PKG_CONFIG_PATH='')
    pc = directory/'pkgconfig'
    pc.mkdir()
    for path in (lib/'python/lib/pkgconfig').glob('*.pc'):
        (pc/path.name).write_text(re.sub(r'^prefix=.*$', f'prefix={lib}/python',
                                        path.read_text(), flags=re.M))
    cross = directory/'cross.ini'
    cross.write_text(cross.read_text().replace(str(lib/'python/lib/pkgconfig'), str(pc)))
    build = directory/'numpy-build'
    sp.run([host, source/'vendored-meson/meson/meson.py', 'setup', build, source,
            '--cross-file', cross, '--native-file', directory/'native.ini', '--buildtype=release',
            '-Dblas=none', '-Dlapack=none', '-Dpython.platlibdir=lib/python3.13/site-packages',
            '-Dpython.purelibdir=lib/python3.13/site-packages'], env=env, check=True)
    rules = (build/'build.ninja').read_text()
    check('dynamic_lookup' not in rules and '-dynamiclib' in rules, 'Unsafe Python link flags')
    sp.run(['ninja', '-C', build, '-j2'], env=env, check=True)
    return build/'numpy'


def build_replacements():
    d = Path(os.environ['RUNNER_TEMP'])
    lib = Path(os.environ['LIB'])
    minimum = os.environ['IOS_MIN']
    out = d/'runtime'
    out.mkdir(exist_ok=True)
    host = Path(os.environ['BL'])/'lib/macos_arm64/python/bin/python3.13'
    sdk = command('xcrun', '--sdk', 'iphoneos', '--show-sdk-path')
    src = d/'numpy-2.3.4'
    installed = lib/'python/lib/python3.13/site-packages/numpy'
    modules = device_modules(installed)
    built = numpy_config(d, src, lib, host, sdk, minimum)
    # Never rename an arbitrary host ABI to the target suffix.
    expected = [m.relative_to(installed) for m in modules]
    actual = sorted(p.relative_to(built) for p in built.rglob('*.so') if p.is_file())
    check(sorted(expected) == actual, f'Meson ABI or inventory drift: {actual}')
    for rel in expected:
        check(not (built/rel).is_symlink(), f'Unexpected Meson link {rel}')
        shutil.copy2(built/rel, out/rel.name)
    validate_numpy(out, minimum)
    print('Rebuilt', len(modules), 'NumPy extensions with a shared iOS interpreter.')


def validate_module(path, minimum, module, export_reader, packaged=False, original=False):
    meta = inspect(path.read_bytes(), path, parts(minimum), (8,) if original else (6,))
    if not original:
        dep = '@rpath/python3.13.framework/python3.13' if packaged else '@rpath/libpython3.13.dylib'
        py = [v for v in meta['libraries'] if 'python' in v.lower()]
        check(py == [dep], f'Unexpected interpreter binding {path}: {py}')
    init = '_PyInit_' + Path(module).name
    check(init in export_reader(path), f'No {init} in {path}')
    return f"{module} {init} {meta['min']} arm64 iOS {meta['type']}"


def exports(path):
    return command('xcrun', 'nm', '-gU', '-j', path).splitlines()


def validate_numpy(out, minimum, original=False):
    for module in MODULES:
        name = module if original else Path(module).name
        print(validate_module(out/(name + SUFFIX), minimum, module, exports, original=original))


def validate_runtime():
    lib = Path(os.environ['LIB'])
    out = Path(os.environ['RUNNER_TEMP'])/'runtime'
    minimum = os.environ['IOS_MIN']
    core = replacements(out)[CORE]
    validate_numpy(out, minimum)
    data = core.read_bytes()
    inspect(data, core, parts(minimum), (6,))
    check(b'.framework/' in data, 'OIDN core lacks the iOS sibling framework loader')
    plugins = lib/'openimagedenoise/lib'
    used = set()
    for name in ('OpenImageDenoise', 'OpenImageDenoise_device_metal'):
        module = plugins/('lib'+name+'.2.4.1.dylib')
        imports = command('xcrun', 'nm', '-gu', '-j', module).splitlines()
        used.update(sym for sym in imports if sym.startswith('_') and 'oidn' in sym.lower())
    defined = set(exports(core))
    logs = Path(os.environ['LOG'])
    (logs/'oidn-imports.txt').write_text('\n'.join(sorted(used))+'\n')
    (logs/'oidn-exports.txt').write_text('\n'.join(sorted(defined))+'\n')
    check(used and used <= defined, f'OIDN missing symbols {sorted(used-defined)}')
    print('OIDN core', len(used), 'required exports verified')


if __name__ == '__main__':
    import sys
    if sys.argv[1:] == ['verify']:
        validate_runtime()
    elif sys.argv[1:] == ['original']:
        root = Path(os.environ['LIB'])/'python/lib/python3.13/site-packages/numpy'
        device_modules(root)
        check('version = "2.3.4"' in (root/'version.py').read_text().splitlines(), 'Unexpected NumPy version')
        validate_numpy(root, os.environ['IOS_MIN'], original=True)
    else:
        check(len(sys.argv) == 1, 'Unknown operation')
        build_replacements()
