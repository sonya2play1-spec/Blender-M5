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
        self.numpy = self.root/'python/lib/python3.13/site-packages/numpy'
        for module in MODULES:
            p = self.numpy/module
            p.parent.mkdir(parents=True, exist_ok=True)
            (self.numpy/(module+SUFFIX)).touch()
            (self.numpy/(module+'.fwork')).touch()
            (self.root/(p.name+SUFFIX)).touch()
        (self.root/CORE).touch()

    def test_pinned_inventory(self):
        self.assertEqual(len(device_modules(self.numpy)), 19)
        self.assertEqual(len(framework_markers(self.root)), 19)
        self.assertEqual(len(replacements(self.root)), 20)

    def test_renamed_module_same_total_fails(self):
        original = self.numpy/('_core/_multiarray_umath'+SUFFIX)
        original.rename(self.numpy/('unknown'+SUFFIX))
        with self.assertRaises(ValueError):
            device_modules(self.numpy)

    def test_missing_runtime_and_wrong_marker(self):
        (self.root/CORE).unlink()
        with self.assertRaises(ValueError):
            replacements(self.root)
        (self.numpy/'random/mtrand.fwork').rename(self.numpy/'mtrand.fwork')
        with self.assertRaises(ValueError):
            framework_markers(self.root)
