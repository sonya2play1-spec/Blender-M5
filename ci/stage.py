"""Preserve an installed, unmodified device build for packaging-only retries."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import sys
from macho import check, inspect, parts
from verify import linker


LOGS = ('compile.log', 'host.log', 'install_manifest.txt', 'link-invocation.txt',
        'link.txt', 'host-CMakeCache.txt')


def fingerprint(folder):
    root = folder.resolve(strict=True)
    records = {}
    total = 0
    for p in sorted(folder.rglob('*')):
        name = str(p.relative_to(folder))
        mode = p.lstat().st_mode
        if stat.S_ISLNK(mode):
            dest = os.readlink(p)
            check(not os.path.isabs(dest) and root in p.resolve(strict=True).parents,
                  f'Unsafe cache symlink: {p}')
            records[name] = ['symlink', dest]
        elif p.is_dir():
            records[name] = ['directory']
        else:
            check(stat.S_ISREG(mode), f'Unsupported file: {p}')
            total += p.stat().st_size
            h = hashlib.sha256()
            with p.open('rb') as f:
                for block in iter(lambda: f.read(1024 * 1024), b''):
                    h.update(block)
            records[name] = ['file', mode & 0o111, h.hexdigest()]
    check(records, 'Empty stage')
    return records, total


def main(operation):
    d = Path(os.environ['RUNNER_TEMP'])
    log = Path(os.environ['LOG'])
    app = d/'stage/Blender.app'
    proof = d/'build-evidence'
    check(not app.is_symlink() and app.resolve().parent == (d/'stage').resolve(), 'Bad stage')
    exe = app/'Blender'
    check(exe.is_file() and not exe.is_symlink() and os.access(exe, os.X_OK), 'No Blender')
    minimum = parts(os.environ['IOS_MIN'])
    check(inspect(exe.read_bytes(), exe, minimum, (2,))['min'] == minimum, 'Wrong app target')
    index = d/'stage-manifest.json'
    if operation == 'record':
        proof.mkdir()
        for name in LOGS:
            shutil.copyfile(log/name, proof/name)
        (proof/'compiled-from.txt').write_text(os.environ['GITHUB_SHA'] + '\n')
    files, size = fingerprint(app)
    evidence, more = fingerprint(proof)
    entry = dict(key=os.environ['INPUT_DIGEST'], app=files, logs=evidence)
    if operation == 'record':
        index.write_text(json.dumps(entry, sort_keys=True))
        with open(os.environ['GITHUB_OUTPUT'], 'a') as f:
            print('cacheable=' + ('true' if size+more <= 1536 * 1024**2 else 'false'), file=f)
    elif operation == 'restore':
        check(json.loads(index.read_bytes()) == entry, 'Invalid stage or build evidence')
        for name in LOGS:
            shutil.copyfile(proof/name, log/name)
        # Recheck the actual linker command from the cached build on every use.
        with (log/'compile.log').open(errors='replace') as f:
            linker(f, os.environ['IOS_MIN'], Path(os.environ['LIB']).resolve())
    else:
        raise ValueError(operation)
    shutil.copyfile(proof/'compiled-from.txt', log/'compiled-from.txt')
    print(operation, len(files), 'installed paths, bytes', size+more,
          'compiled at', (log/'compiled-from.txt').read_text().strip())


if __name__ == '__main__':
    main(sys.argv[1])
