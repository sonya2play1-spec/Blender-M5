from pathlib import Path
import struct
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'ci'))
from macho import ARM64, inspect, members, parts
from verify import baseline, libraries, linker, settings
from package import installed, zip_check, check_paths

MIN = parts('27.0')


def obj(platform=2, minimum=27, kind=1, cpu=ARM64):
    return struct.pack('<14I', 0xFEEDFACF, cpu, 0, kind, 1, 24, 0, 0, 0x32, 24,
                       platform, minimum << 16, 27 << 16, 0)


class Tests(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name).resolve()
        files = []
        for n in ('avcodec', 'avformat', 'avutil', 'x264', 'x265', 'aom'):
            f = self.root/('ffmpeg' if n.startswith('av') else n)/'lib'/f'lib{n}.a'
            f.parent.mkdir(parents=True, exist_ok=True)
            f.touch()
            files.append(str(f))
        self.files = files
        self.link_inputs = ' '.join(files + [str(self.root/'python/lib/libpython3.13.dylib')])

    def test_baseline_requires_even_unlisted_features(self):
        cache = dict(line.replace(':BOOL', '').split('=', 1) for line in
                     (Path(__file__).parents[1]/'ci/features-49321977722.txt').read_text().splitlines())
        baseline(cache)
        cache['WITH_FREESTYLE'] = 'OFF'
        with self.assertRaisesRegex(ValueError, 'WITH_FREESTYLE'):
            baseline(cache)

    def test_device(self):
        self.assertEqual(inspect(obj(), 'dev', MIN, (1,))['min'], MIN)
        self.assertEqual(parts('27.00'), MIN)

    def test_mismatch(self):
        for data in (obj(1), obj(6), obj(7), obj(2, 28), obj(cpu=0x1000007), obj(kind=6),
                     obj()[:-2], b'version https://git-lfs.github.com/spec/v1'):
            with self.assertRaises(ValueError):
                inspect(data, 'invalid', MIN, (1,))

    def test_ar(self):
        item = b'test.o\0\0'+obj()
        ar = b'!<arch>\n' + b'#1/8'.ljust(48) + str(len(item)).encode().ljust(10)+b'\x60\n'+item
        for label, data in members(memoryview(ar), 'test.a'):
            self.assertIn('test.o', label)
            inspect(data, label, MIN, (1,))
        for data in [ar[:-1], b'!<arch>\n', b'version https://git-lfs.github.com/spec/v1']:
            with self.assertRaises(ValueError):
                list(members(memoryview(data), 'test.a'))

    def test_link_order(self):
        libraries(';'.join(self.files), self.root)
        for group in [self.files[:-1], self.files[::-1], self.files+self.files[-1:]]:
            with self.assertRaises(ValueError):
                libraries(';'.join(group), self.root)

    def test_link_command(self):
        line = 'clang++ -target arm64-apple-ios27.0 '+self.link_inputs+' -o /tmp/Blender.app/Blender'
        self.assertEqual(linker([line], '27.0', self.root), line)
        for bad in [line.replace('27.0', '16.0'), line.replace('x265', 'x265_12'),
                    line.replace('3.13.dylib','3.13.a'),
                    line+' -undefined dynamic_lookup', line+' /lib/macos_arm64/libaom.a']:
            with self.assertRaises(ValueError):
                linker([bad], '27.0', self.root)

    def test_settings(self):
        log = ('    PLATFORM_NAME = iphoneos\n    ARCHS = arm64\n    CODE_SIGNING_ALLOWED = NO\n'
               '    TARGETED_DEVICE_FAMILY = 2\n    IPHONEOS_DEPLOYMENT_TARGET = 27.0\n'
               '    OTHER_LDFLAGS = '+self.link_inputs)
        settings(log, '27.0', self.root)
        with self.assertRaises(ValueError):
            settings(log.replace('iphoneos','iphonesimulator'), '27.0', self.root)

    def test_manifest(self):
        app = self.root/'Blender.app'
        app.mkdir()
        manifest = self.root/'install_manifest.txt'
        manifest.write_text(str(app/'Info.plist'))
        self.assertEqual(installed(manifest, self.root), app)
        (app/'outside').symlink_to(manifest)
        with self.assertRaises(ValueError):
            check_paths(app)

    def test_zip(self):
        archive = self.root/'bad.zip'
        for name in ('Payload/Blender.app/../../etc', '/etc', 'Payload/Blender.app/Blender'):
            with zipfile.ZipFile(archive, 'w') as z:
                z.writestr(name, 'not executable')
            with self.assertRaises(ValueError):
                zip_check(archive, self.root/'Payload/Blender.app')
