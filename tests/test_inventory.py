from pathlib import Path
import tempfile
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'ci'))
from inventory import CORE, MODULES, SUFFIX, device_modules, framework_markers, replacements


class Inventory(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name)
        self.runtime = self.root/'runtime'
        self.runtime.mkdir()
        self.numpy = self.root/'python/lib/python3.13/site-packages/numpy'
        for module in MODULES:
            p = self.numpy/module
            p.parent.mkdir(parents=True, exist_ok=True)
            (self.numpy/(module+SUFFIX)).touch()
            (self.numpy/(module+'.fwork')).touch()
            (self.runtime/(p.name+SUFFIX)).touch()
        (self.runtime/CORE).touch()

    def test_pinned_inventory(self):
        self.assertEqual(len(device_modules(self.numpy)), 19)
        self.assertEqual(len(framework_markers(self.root)), 19)
        self.assertEqual(len(replacements(self.runtime)), 20)

    def test_renamed_module_same_total_fails(self):
        original = self.numpy/('_core/_multiarray_umath'+SUFFIX)
        original.rename(self.numpy/('unknown'+SUFFIX))
        with self.assertRaises(ValueError):
            device_modules(self.numpy)

    def test_missing_runtime_and_wrong_marker(self):
        (self.runtime/CORE).unlink()
        with self.assertRaises(ValueError):
            replacements(self.runtime)
        (self.numpy/'random/mtrand.fwork').rename(self.numpy/'mtrand.fwork')
        with self.assertRaises(ValueError):
            framework_markers(self.root)

    def test_missing_original_module(self):
        (self.numpy/('random/_common'+SUFFIX)).unlink()
        with self.assertRaises(ValueError):
            device_modules(self.numpy)

    def test_wrong_abi(self):
        src = self.numpy/('linalg/lapack_lite'+SUFFIX)
        src.rename(src.with_name('lapack_lite.cpython-312-darwin.so'))
        with self.assertRaises(ValueError):
            device_modules(self.numpy)

    def test_extra_native_artifact(self):
        for suffix in ['.dylib', '.so', '.bundle']:
            with self.subTest(suffix=suffix):
                extra = self.numpy/('host'+suffix)
                extra.touch()
                with self.assertRaises(ValueError):
                    device_modules(self.numpy)
                extra.unlink()

    def test_nested_runtime_artifact(self):
        nested = self.runtime/'cache'
        nested.mkdir()
        (nested/('_simd'+SUFFIX)).touch()
        with self.assertRaises(ValueError):
            replacements(self.runtime)
