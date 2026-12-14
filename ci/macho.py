"""Read all arm64 Mach-O load commands including members of BSD ar archives."""
import collections
import os
from pathlib import Path
import struct
import sys

ARM64 = 0x0100000C
MAGIC = b'\xcf\xfa\xed\xfe'


def check(ok, message):
    if not ok:
        raise ValueError(message)


def version(number):
    return (number >> 16, (number >> 8) & 255, number & 255)


def parts(text):
    return tuple((list(map(int, text.split('.'))) + [0, 0])[:3])


def fmt(v):
    return '.'.join(map(str, v[:3 if v[2] else 2]))


def members(data, path):
    check(data[:8] == b'!<arch>\n', f'{path}: invalid archive or unexpanded Git LFS pointer')
    offset, count = 8, 0
    while offset < len(data):
        header = data[offset:offset+60].tobytes()
        check(len(header) == 60 and header.endswith(b'\x60\n'), f'{path}: bad ar header at {offset}')
        n = int(header[48:58])
        start = offset + 60
        end = start + n
        check(n >= 0 and end <= len(data), f'{path}: short member')
        name = header[:16].strip()
        if name.startswith(b'#1/'):
            length = int(name[3:])
            check(0 < length <= n, f'{path}: bad extended filename')
            name = data[start:start+length].tobytes().rstrip(b'\0')
            start += length
        offset = end + n % 2
        if name in (b'/', b'//', b'/SYM64/') or name.startswith(b'__.SYMDEF'):
            continue
        count += 1
        yield f'{path}({name.decode(errors="replace")})', data[start:end]
    check(count, f'{path}: empty archive')


def inspect(data, label, ceiling, kinds):
    check(len(data) >= 32 and data[:4] == MAGIC, f'{label}: not thin little-endian Mach-O64')
    cpu, subtype, kind, ncmds, size = struct.unpack_from('<5I', data, 4)
    check(cpu == ARM64 and (subtype & 0xFFFFFF) == 0 and kind in kinds,
          f'{label}: wrong CPU/subtype/filetype {cpu:#x}/{subtype}/{kind}')
    offset, end = 32, 32 + size
    check(end <= len(data), f'{label}: truncated load commands')
    result = {'type': kind, 'rpaths': [], 'libraries': [], 'id': []}
    builds = []
    for _ in range(ncmds):
        check(offset+8 <= end, f'{label}: missing command')
        cmd, n = struct.unpack_from('<II', data, offset)
        check(n >= 8 and n % 8 == 0 and offset+n <= end, f'{label}: malformed command')
        code = cmd & 0x7FFFFFFF
        if code == 0x32:
            check(n >= 24, f'{label}: short LC_BUILD_VERSION')
            platform, minimum = struct.unpack_from('<II', data, offset+8)
            check(platform == 2, f'{label}: platform {platform}, expected iOS device (2)')
            builds.append(version(minimum))
        elif code in (0x24, 0x25, 0x2F, 0x30):
            # LC_VERSION_MIN_IPHONEOS is a legacy command for pre-arm64 simulator SDKs.
            check(code == 0x25 and n >= 16, f'{label}: wrong legacy platform')
            builds.append(version(struct.unpack_from('<I', data, offset+8)[0]))
        elif code in (0x0C, 0x0D, 0x18, 0x1C, 0x1F, 0x20, 0x23):
            check(n >= 12, f'{label}: truncated string command')
            pos = struct.unpack_from('<I', data, offset+8)[0]
            check(12 <= pos < n, f'{label}: invalid name')
            name = bytes(data[offset+pos:offset+n]).split(b'\0', 1)[0].decode()
            result[{0x1C: 'rpaths', 0x0D: 'id'}.get(code, 'libraries')].append(name)
        offset += n
    check(offset == end and len(builds) == 1, f'{label}: ambiguous or missing platform')
    check((0, 0, 0) < builds[0] <= ceiling,
          f'{label}: iOS {fmt(builds[0])} incompatible with {fmt(ceiling)}')
    result['min'] = builds[0]
    return result


def audit(root, ceiling):
    total = collections.Counter()
    seen = set()
    for path in sorted(root.rglob('*')):
        if path.suffix not in ('.a', '.dylib', '.so') or not path.is_file():
            continue
        actual = path.resolve(strict=True)
        check(root in actual.parents, f'{path}: link outside dependencies')
        if actual in seen:
            continue
        seen.add(actual)
        data = memoryview(actual.read_bytes())
        rel = actual.relative_to(root)
        group = collections.Counter()
        if actual.suffix == '.a':
            for label, obj in members(data, rel):
                group[inspect(obj, label, ceiling, (1,))['min']] += 1
        else:
            group[inspect(data, rel, ceiling, (6, 8))['min']] += 1
        total.update(group)
        print(rel, 'arm64 iOS', {fmt(v): count for v, count in sorted(group.items())})
    check(total, 'No binaries in libdir')
    print('TOTAL', len(seen), sum(total.values()), 'maximum iOS', fmt(max(total)))


if __name__ == '__main__':
    audit(Path(sys.argv[1]).resolve(), parts(os.environ['IOS_MIN']))
