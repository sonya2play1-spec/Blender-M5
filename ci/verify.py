"""Fail before the long Blender compile on a bad SDK, archive, or linker input."""
import os
from pathlib import Path
import re
import sys
from macho import check, parts, inspect

MANDATORY = 'BLENDER AUDASPACE CODEC_SNDFILE RUBBERBAND FFTW3 APPLE_CROSSPLATFORM METAL_BACKEND CYCLES CYCLES_DEVICE_METAL PYTHON PYTHON_SECURITY PYTHON_INSTALL PYTHON_NUMPY PYTHON_INSTALL_NUMPY CODEC_FFMPEG OPENAL COREAUDIO OPENIMAGEDENOISE OPENSUBDIV ALEMBIC OPENVDB MATERIALX BULLET MOD_FLUID MOD_OCEANSIM IO_GREASE_PENCIL IO_FBX IO_WAVEFRONT_OBJ IO_PLY IO_STL INTERNATIONAL'.split()


def libraries(text, root):
    files = [Path(p) for p in text.strip().split(';')]
    for p in files:
        check(p.is_absolute() and p.is_file() and root in p.resolve().parents,
              f'Non-device or missing FFmpeg library: {p}')
    for name in ('avcodec', 'avformat', 'avutil', 'x264', 'x265', 'aom'):
        hits = [p for p in files if p.name == f'lib{name}.a']
        check(len(hits) == 1, f'Missing or ambiguous FFmpeg component {name}')
        if name in ('aom', 'x265'):
            check(hits[0].resolve() == (root/name/'lib'/f'lib{name}.a').resolve(),
                  f'Wrong archive {hits[0]}')
            check(files.index(hits[0]) > files.index(root/'ffmpeg/lib/libavcodec.a'),
                  f'Wrong codec link order {hits[0]}')
    return files


def settings(log, minimum, root):
    cfg = dict(re.findall(r'^\s*([A-Z0-9_]+) = (.+)$', log, re.M))
    for k, expected in [('PLATFORM_NAME', 'iphoneos'), ('ARCHS', 'arm64'),
                        ('CODE_SIGNING_ALLOWED', 'NO'), ('TARGETED_DEVICE_FAMILY', '2')]:
        check(cfg.get(k, '').strip() == expected, f'{k}={cfg.get(k)} expected {expected}')
    check(parts(cfg['IPHONEOS_DEPLOYMENT_TARGET']) == parts(minimum), 'Xcode deployment target drift')
    flags = cfg.get('OTHER_LDFLAGS', '')
    check(str(root/'python/lib/libpython3.13.dylib') in flags and 'libpython3.13.a' not in flags,
          'Expected one shared iOS Python interpreter in Xcode')
    check('dynamic_lookup' not in flags, 'Undefined symbol suppression')
    check('/macos_arm64/' not in flags, 'Host library in iOS linker flags')
    for codec in ('aom', 'x265'):
        target = str(root/codec/'lib'/f'lib{codec}.a')
        check(target in flags and 0 <= flags.index(target) > flags.find('libavcodec.a') >= 0,
              f'Missing or misplaced {target} in Xcode OTHER_LDFLAGS')


def baseline(cache):
    # All settings previously ON are retained, including settings outside the
    # hand-written minimum. Do not equate any flag with a working feature.
    prior = dict(line.split('=', 1) for line in
                 Path(__file__).with_name('features-49321977722.txt').read_text().splitlines())
    lost = [key.split(':')[0] for key, value in prior.items()
            if value == 'ON' and cache.get(key.split(':')[0]) != 'ON']
    check(not lost, f'Lost baseline settings: {lost}')


def configure(log, root, minimum):
    cache = dict(re.findall(r'^([^#:/\n]+):[^=]+=(.*)$', (log/'CMakeCache.txt').read_text(), re.M))
    for key in ('CMAKE_OSX_DEPLOYMENT_TARGET', 'IOS_MIN_DEPLOYMENT_TARGET'):
        check(parts(cache[key]) == parts(minimum), f'Unexpected {key}: {cache[key]}')
    baseline(cache)
    for feature in MANDATORY:
        check(cache.get('WITH_'+feature) == 'ON', f'Lost required feature WITH_{feature}')
    check(cache.get('APPLE_TARGET_DEVICE') == 'ios', 'CMake did not select device')
    check(Path(cache['PYTHON_LIBRARY']).resolve() == (root/'python/lib/libpython3.13.dylib').resolve(),
          'Wrong interpreter library')
    check((root/'python/lib/python3.13/site-packages/certifi/cacert.pem').is_file(), 'No certifi')
    check('will not be able to use bundled certificates' not in (log/'configure.log').read_text(),
          'TLS certificates not detected')
    libs = libraries((log/'ffmpeg-libraries.txt').read_text(), root)
    settings((log/'settings.log').read_text(), minimum, root)
    (log/'ffmpeg.args').write_text(''.join(f'"{p}"\n' for p in libs))
    print('Verified CMake features, deployment target, Python, FFmpeg and Xcode flags.')


def linker(lines, minimum, root):
    links = [line for line in lines if 'clang++ ' in line and ' -o ' in line
             and '.app/Blender' in line.partition(' -o ')[2] and ' -target arm64-apple-ios' in line]
    check(links, 'No device Blender clang++ link command')
    link = links[-1]
    check(parts(re.search(r'-target arm64-apple-ios([\d.]+)\b', link).group(1)) == parts(minimum),
          'Actual link targets wrong iOS version')
    check(str(root/'python/lib/libpython3.13.dylib') in link and 'libpython3.13.a' not in link,
          'Wrong interpreter at link time')
    check('/macos_arm64/' not in link and 'dynamic_lookup' not in link, 'Unsafe link inputs')
    for codec in ('aom', 'x265'):
        target = str(root/codec/'lib'/f'lib{codec}.a')
        check(link.find(target) > link.find('libavcodec.a') >= 0, f'Wrong device link for {codec}')
    return link


if __name__ == '__main__':
    d = Path(os.environ['LOG'])
    root = Path(os.environ['LIB']).resolve()
    minimum = os.environ['IOS_MIN']
    if sys.argv[1] == 'configure':
        configure(d, root, minimum)
    elif sys.argv[1] == 'compile':
        with (d/'compile.log').open(errors='replace') as f:
            (d/'link.txt').write_text(linker(f, minimum, root))
    else:
        p = Path(sys.argv[1])
        meta = inspect(p.read_bytes(), p, parts(minimum), (2,))
        check(meta['min'] == parts(minimum), f'{p} deployment drift')
        print(p, meta)
