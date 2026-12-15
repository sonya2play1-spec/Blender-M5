from pathlib import Path
import plistlib
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'ci'))
from module_key import INPUTS, signature
from package import audio_imports, pencil_settings


class CandidateChecks(unittest.TestCase):
    def test_device_audio_imports(self):
        symbols = ['_CMAudioClockCreate', '_CMTimebaseCreateWithSourceClock',
                   '_AudioOutputUnitStart', '_OBJC_CLASS_$_AVAudioSession']
        with patch('package.sp.check_output', return_value='\n'.join(symbols)):
            audio_imports(Path('Blender'))
        for invalid in [symbols[:i]+symbols[i+1:] for i in range(len(symbols))] + [symbols+['_CAClockNew']]:
            with self.subTest(invalid=invalid), patch('package.sp.check_output', return_value='\n'.join(invalid)):
                with self.assertRaises(ValueError):
                    audio_imports(Path('Blender'))

    def test_device_settings(self):
        keys = ('M5PencilWithoutPressure', 'M5DisableFingerBrush')
        with tempfile.TemporaryDirectory() as temp:
            bundle = Path(temp)
            settings = [{'Type': 'PSToggleSwitchSpecifier', 'Key': k, 'DefaultValue': False} for k in keys]
            def save():
                (bundle/'Root.plist').write_bytes(plistlib.dumps({'PreferenceSpecifiers': settings}))
            save()
            for lang in ('ru', 'en'):
                path = bundle/(lang+'.lproj')/'Root.strings'
                path.parent.mkdir()
                path.write_text('"NO_PRESSURE" = "Test";')
            pencil_settings(bundle)
            settings[0]['DefaultValue'] = True
            save()
            with self.assertRaises(ValueError):
                pencil_settings(bundle)
            settings[0]['DefaultValue'] = False
            save()
            path.unlink()
            with self.assertRaises(ValueError):
                pencil_settings(bundle)

    def test_cache_inputs(self):
        report = 'Xcode version\n' + ''.join('a'*64+'  '+p+'\n' for p in (*INPUTS, 'ci/audio.sh'))
        key = signature(report, b'oidn')
        self.assertEqual(key, signature(report.replace('a'*64+'  ci/audio.sh', 'b'*64+'  ci/audio.sh'), b'oidn'))
        for changed in [report.replace('Xcode', 'new Xcode')] + [
                report.replace('a'*64+'  '+path, 'b'*64+'  '+path) for path in INPUTS]:
            self.assertNotEqual(key, signature(changed, b'oidn'))
        self.assertNotEqual(key, signature(report, b'changed upstream patch'))
