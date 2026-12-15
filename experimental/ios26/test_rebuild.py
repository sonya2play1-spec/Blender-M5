"""Run next to a scratch reconstruction. Does not write into either library tree."""
from pathlib import Path
import subprocess as sp
import sys
from rebuild_x265 import ORIGINALS, check_assembly, read_archive, digest, check


def exports(path):
    command = ['xcrun', 'nm'] if sys.platform == 'darwin' else ['llvm-nm']
    lines = sp.check_output([*command, '-gU', '-j', path], text=True).splitlines()
    return sorted(line for line in lines if line.startswith('_'))


def verify(lib, out):
    for key in ORIGINALS:
        pinned = lib/key/'lib/libx265.a'
        rebuilt = out/(key+'.a')
        check(digest(pinned) == ORIGINALS[key], f'Input changed {pinned}')
        old = exports(pinned)
        check(old and old == exports(rebuilt), f'Changed exports in {key}')
        if key == 'x265':
            check('_x265_api_get_209' in old, 'Missing x265 API 209')
            for ns in ('x265', 'x265_10bit', 'x265_12bit'):
                check('_'+ns+'_pixel_sad_16x16_neon' in old, f'Missing NEON in {ns}')
        print(key, len(old), 'external definitions matched')
        first = read_archive(pinned)[59][1]
        second = read_archive(rebuilt)[59][1]
        check_assembly(first, second, key)
        for invalid in [first, second[:-1], second[:-1]+bytes([second[-1] ^ 1])]:
            try:
                check_assembly(first, invalid, key)
            except ValueError:
                continue
            raise ValueError(f'Corruption or wrong deployment accepted in {key}')


if __name__ == '__main__':
    verify(*(Path(p).resolve() for p in sys.argv[1:]))
