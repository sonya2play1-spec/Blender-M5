"""Verify a packaging-only cache hit and reject modified or incomplete records."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from test_ci import obj
import stage


class Stage(unittest.TestCase):
    def setUp(self):
        td = tempfile.TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.root = Path(td.name).resolve()
        d = self.root
        self.app = d/'stage/Blender.app'
        self.app.mkdir(parents=True)
        self.logs = d/'log'
        self.logs.mkdir()
        (self.app/'Blender').write_bytes(obj(kind=2))
        (self.app/'Blender').chmod(0o755)
        env = dict(RUNNER_TEMP=str(d), LOG=str(self.logs), LIB=str(d/'ios'), IOS_MIN='27.0',
                   INPUT_DIGEST='inputs', GITHUB_SHA='first', GITHUB_OUTPUT=str(d/'result'))
        patches = patch.dict(os.environ, env)
        patches.start()
        self.addCleanup(patches.stop)
        link = (f'clang++ -target arm64-apple-ios27.0 libavcodec.a {d}/ios/x265/lib/libx265.a '
                f'{d}/ios/aom/lib/libaom.a {d}/ios/python/lib/libpython3.13.dylib '
                f'-o {self.app}/Blender')
        for file in stage.LOGS:
            (self.logs/file).write_text(link)
        stage.main('record')

    def test_roundtrip(self):
        os.environ['GITHUB_SHA'] = 'packaging-change'
        for file in stage.LOGS:
            (self.logs/file).unlink()
        stage.main('restore')
        self.assertEqual((self.logs/'compiled-from.txt').read_text(), 'first\n')
        self.assertTrue((self.logs/'compile.log').is_file())

    def test_extra_file(self):
        (self.app/'extra').write_text('unexpected')
        with self.assertRaises(ValueError):
            stage.main('restore')

    def test_corrupt_log(self):
        (self.root/'build-evidence/compile.log').write_text('not a real link')
        with self.assertRaises(ValueError):
            stage.main('restore')

    def test_different_configuration(self):
        os.environ['INPUT_DIGEST'] = 'changed'
        with self.assertRaises(ValueError):
            stage.main('restore')

    def test_symlink(self):
        (self.app/'debug').symlink_to(self.logs)
        with self.assertRaises(ValueError):
            stage.main('restore')
