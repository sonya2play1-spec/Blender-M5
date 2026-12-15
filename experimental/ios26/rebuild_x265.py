"""Reassemble only the pinned 8/10/12-bit AArch64 sources that target iOS 27.

Blender build_files/build_environment/cmake/x265.cmake at a1de44dd and
x265 source/common/CMakeLists.txt at 3cf6c1e5 supply the flags and order.
No edits to input archives or Mach-O load commands. Outputs are separate.
"""
from pathlib import Path
import hashlib
import os
import struct
import subprocess as sp
import sys
import tarfile
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'ci'))
from macho import check, inspect, members

SOURCE = '40d12016192cdc740132cb00dd6cc80ead094ff91a1a897181256def2011342e'
ORIGINALS = {
    'x265': 'cf309a06c913b2a0c9fd2cd7d638da47148a6f4c2dddbc8c7de6704ecdcf197e',
    'x265_10': 'ab3b141fa7205efbbb109e95573918314331ecf17e7856b500226ae0892ba225',
    'x265_12': '21393963c06ded730ad6423f87ccb2a9433100b2508bb3c7dcee7bb34b543dc1',
}
ASM = ('asm mc-a mc-a-common sad-a sad-a-common pixel-util pixel-util-common p2s p2s-common '
       'ipfilter ipfilter-common blockcopy8 blockcopy8-common ssd-a ssd-a-common').split()


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def read_archive(path):
    objs = members(memoryview(path.read_bytes()), path)
    return [(label.rsplit('(', 1)[-1][:-1], bytes(data)) for label, data in objs]


def check_assembly(old, new, name):
    """Check all bytes except the separately validated assembler OS/SDK fields."""
    a = inspect(old, name, (27, 0, 0), (1,))
    b = inspect(new, name, (26, 0, 0), (1,))
    check(a['min'] == (27, 0, 0) and b['min'] == (26, 0, 0), f'Unexpected minimum {name}')
    offset = 32
    for _ in range(struct.unpack_from('<I', old, 16)[0]):
        cmd, size = struct.unpack_from('<II', old, offset)
        if cmd == 0x32:
            check(old[:offset+12] == new[:offset+12] and old[offset+20:] == new[offset+20:],
                  f'Object code, data, symbols or relocations changed: {name}')
            return
        offset += size
    raise ValueError(f'No LC_BUILD_VERSION on {name}')


def build(tar, lib, out):
    check(not out.exists(), f'Use an empty output path: {out}')
    check(digest(tar) == SOURCE, 'Wrong source archive')
    originals = {}
    for key, sha in ORIGINALS.items():
        p = lib/key/'lib/libx265.a'
        check(digest(p) == sha, f'Wrong pinned input {p}')
        originals[key] = read_archive(p)
    all_objs = originals['x265']
    check(len(all_objs) == 219 and all_objs[73:146] == originals['x265_10']
          and all_objs[146:] == originals['x265_12'], 'Incorrect merged depth order')
    env = dict(os.environ, ZERO_AR_DATE='1')
    if sys.platform == 'darwin':
        sdk = sp.check_output(['xcrun', '--sdk', 'iphoneos', '--show-sdk-path'], text=True).strip()
        cc = ['xcrun', '--sdk', 'iphoneos', 'clang++', '-isysroot', sdk]
        libtool = ['xcrun', 'libtool']
    else:
        cc, libtool = ['clang++'], ['llvm-libtool-darwin']
    out.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out.parent) as temp:
        d = Path(temp)
        with tarfile.open(tar, 'r:gz') as archive:
            archive.extractall(d, filter='data')
        src, = d.glob('*/source')
        check((src/'x265.h').read_bytes() == (lib/'x265/include/x265.h').read_bytes(), 'x265.h changed')
        check('set(X265_BUILD 209)' in (src/'CMakeLists.txt').read_text(), 'Not API 209')
        combined, expected = [], {}
        for i, depth in enumerate((8, 10, 12)):
            folder = d/str(depth)
            folder.mkdir()
            ns = 'x265' if depth == 8 else f'x265_{depth}bit'
            objects = all_objs[i*73:(i+1)*73]
            check([n for n, _ in objects[58:]] == [a+'.S.o' for a in ASM], 'Wrong assembler sources')
            paths = []
            for name, old in objects:
                target = folder/name
                check(target.parent == folder and not target.exists(), f'Unexpected member {name}')
                if name.endswith('.S.o'):
                    source = src/'common/aarch64'/name[:-2]
                    sp.run([*cc, '-target', 'arm64-apple-ios26.0', '-fPIC', '-flax-vector-conversions',
                            '-DPIC', f'-DHIGH_BIT_DEPTH={int(depth != 8)}', f'-DBIT_DEPTH={depth}',
                            f'-DX265_NS={ns}', '-c', source, '-o', target], check=True, env=env)
                    check_assembly(old, target.read_bytes(), name)
                else:
                    inspect(old, name, (26, 0, 0), (1,))
                    target.write_bytes(old)
                paths.append(target)
            combined.extend(paths)
            if depth != 8:
                expected[f'x265_{depth}'] = paths
            print(f'{depth}-bit: 58 unchanged objects, 15 reassembled and compared', flush=True)
        expected['x265'] = combined
        stage = d/'out'
        stage.mkdir()
        for key, paths in expected.items():
            dest = stage/(key+'.a')
            sp.run([*libtool, '-static', '-o', dest, *paths], check=True, env=env)
            check(read_archive(dest) == [(p.name, p.read_bytes()) for p in paths],
                  f'Archive changed members: {key}')
            print(digest(dest), dest.name)
        stage.rename(out)


if __name__ == '__main__':
    build(*(Path(p).resolve() for p in sys.argv[1:]))
