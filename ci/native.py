"""Build the pure device replacements used by the framework packager."""
import os
from pathlib import Path
import re
import shutil
import subprocess as sp
from macho import check, inspect, parts
from inventory import device_modules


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
    for module in modules:
        folder = built/module.parent.relative_to(installed)
        matches = list(folder.glob(module.name.split('.')[0]+'.*.so'))
        check(len(matches) == 1, f'Missing or ambiguous rebuilt module {module.name}')
        path = matches[0]
        meta = inspect(path.read_bytes(), path, parts(minimum), (6,))
        check('@rpath/libpython3.13.dylib' in meta['libraries'], f'Unbound Python {path}')
        init = '_PyInit_'+module.name.split('.')[0]
        check(init in command('xcrun', 'nm', '-gU', '-j', path).splitlines(), f'No {init}')
        print(module.relative_to(installed), init, meta['min'], 'arm64 iOS')
        shutil.copy2(path, out/module.name)
    print('Rebuilt', len(modules), 'NumPy extensions with a shared iOS interpreter.')


if __name__ == '__main__':
    build_replacements()
