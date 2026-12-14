"""Lightweight Mach-O fixtures exercise the device/ABI checks without loading device code."""
from pathlib import Path
import struct
import tempfile
import unittest

from test_ci import obj
from native import validate_module
from inventory import MODULES
from prepare_testflight import framework_name


def dylib(name, platform=2, minimum=27):
    data = bytearray(obj(platform, minimum, 6))
    payload = (name+'\0').encode()
    size = 24 + ((len(payload)+7)//8)*8
    struct.pack_into('<2I', data, 16, 2, 24+size)
    return data+struct.pack('<6I', 12, size, 24, 0, 0, 0)+payload.ljust(size-24, b'\0')


class ModuleTests(unittest.TestCase):
    def setUp(self):
        cache = tempfile.TemporaryDirectory()
        self.addCleanup(cache.cleanup)
        self.path = Path(cache.name)/'module'
        self.pre = '@rpath/libpython3.13.dylib'
        self.post = '@rpath/python3.13.framework/python3.13'

    def validate(self, data, packaged=False, symbol='_PyInit__simd'):
        self.path.write_bytes(data)
        return validate_module(self.path, '27.0', '_core/_simd', lambda path: [symbol],
                               packaged=packaged)

    def test_correct_staging_and_packaged(self):
        self.validate(dylib(self.pre))
        self.validate(dylib(self.post), packaged=True)

    def test_bad_module(self):
        for data in [obj(kind=8), dylib(self.pre, 1), dylib(self.pre, 7), dylib(self.pre, minimum=28),
                     dylib(self.post), dylib('@rpath/libpython3.12.dylib')]:
            with self.assertRaises(ValueError):
                self.validate(data)
        with self.assertRaises(ValueError):
            self.validate(dylib(self.pre), symbol='_PyInit__wrong')

    def test_framework_naming_matches_packager(self):
        for module in MODULES:
            p = self.path/'site-packages/numpy'/(module+'.cpython-313-darwin.so')
            self.assertEqual(framework_name(p, self.path), 'numpy.'+module.replace('/', '.'))
        self.assertEqual(framework_name(self.path/'libpython3.13.dylib', self.path), 'python3.13')
