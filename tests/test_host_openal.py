"""Exercise provider selection without requiring an Apple SDK or Homebrew."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / 'ci/host-openal.sh'


class HostOpenALTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.sdk = self.root / 'MacOSX.sdk'
        self.framework = self.sdk / 'System/Library/Frameworks/OpenAL.framework'
        self.prefix = self.root / 'openal-soft'
        self.framework.mkdir(parents=True)
        for path in (self.framework / 'Headers', self.prefix / 'include/AL',
                     self.prefix / 'lib', self.root / 'bin', self.root / 'logs'):
            path.mkdir(parents=True)
        for path in (self.framework / 'OpenAL.tbd', self.prefix / 'lib/libopenal.dylib'):
            path.write_text('fixture')
        for folder in (self.framework / 'Headers', self.prefix / 'include/AL'):
            for name in ('al.h', 'alc.h'):
                (folder / name).write_text('fixture')
        self.env = dict(os.environ, PATH=str(self.root / 'bin') + os.pathsep + os.environ['PATH'],
                        RUNNER_TEMP=str(self.root), LOG=str(self.root / 'logs'),
                        GITHUB_ENV=str(self.root / 'env'), MOCK_SDK=str(self.sdk),
                        MOCK_PREFIX=str(self.prefix), MOCK_PLATFORM='MACOS')
        self.command('xcrun', '''#!/bin/bash
set -eu
if [[ $1 == --sdk && $2 == macosx ]]; then
  shift 2
  if [[ $1 == --show-sdk-path ]]; then printf '%s\\n' "$MOCK_SDK"; exit; fi
  [[ $1 == clang ]]; cat >/dev/null
  [[ "$*" == *"-isysroot $MOCK_SDK"* && "$*" != *iPhoneOS* ]]
  if [[ ${MOCK_SDK_FAIL:-0} == 1 && "$*" == *OpenAL.tbd* ]]; then exit 1; fi
  [[ "${@: -2:1}" == -o ]]; touch "${@: -1}"
elif [[ $1 == lipo ]]; then echo arm64
elif [[ $1 == vtool ]]; then echo "platform $MOCK_PLATFORM"
else exit 2
fi
''')
        self.command('brew', '''#!/bin/bash
set -eu
case "$1" in
  list) echo 'openal-soft 1.25.2';;
  --prefix) printf '%s\\n' "$MOCK_PREFIX";;
  *) exit 2;;
esac
''')

    def command(self, name, content):
        path = self.root / 'bin' / name
        path.write_text(content)
        path.chmod(0o755)

    def invoke(self):
        return subprocess.run(['bash', str(SCRIPT)], env=self.env,
                              text=True, capture_output=True)

    def assert_provider(self, provider, library):
        result = self.invoke()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn(provider, (self.root / 'logs/host-openal.txt').read_text())
        exported = (self.root / 'env').read_text()
        self.assertIn(f'M5_HOST_OPENAL_LIBRARY={library}\n', exported)
        self.assertIn(f'M5_HOST_SDK={self.sdk}\n', exported)
        self.assertNotIn('\nOPENAL_LIBRARY=', exported)

    def test_native_sdk(self):
        self.assert_provider('macOS-SDK', self.framework / 'OpenAL.tbd')

    def test_missing_sdk_library_uses_host_soft(self):
        (self.framework / 'OpenAL.tbd').unlink()
        self.assert_provider('Homebrew-openal-soft', self.prefix / 'lib/libopenal.dylib')

    def test_unlinkable_sdk_uses_host_soft(self):
        self.env['MOCK_SDK_FAIL'] = '1'
        self.assert_provider('Homebrew-openal-soft', self.prefix / 'lib/libopenal.dylib')

    def test_reject_device_binary(self):
        self.env['MOCK_PLATFORM'] = 'IOS'
        self.assertNotEqual(self.invoke().returncode, 0)
        self.assertFalse((self.root / 'env').exists())

    def test_missing_fallback_headers(self):
        (self.framework / 'OpenAL.tbd').unlink()
        (self.prefix / 'include/AL/al.h').unlink()
        self.assertNotEqual(self.invoke().returncode, 0)
        self.assertFalse((self.root / 'env').exists())
