"""Input unit tests use the patched implementation and synthetic events. No hardware simulation."""
from pathlib import Path
import subprocess as sp
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import Mock, patch

folder = Path(__file__).resolve().parent
path = folder.parent/'patches/0007-pencil.patch'
if not path.is_file():
    path = folder/'0007-pencil.patch'
added = '\n'.join(line[1:] for line in path.read_text().splitlines()
                  if line.startswith(('+', ' ')) and not line.startswith('+++'))


def event(kind='MOUSEMOVE', value='NOTHING', pressure=0.0, tablet=True, sensor=True):
    return NS(type=kind, value=value, pressure=pressure, is_tablet=tablet, has_tablet_pressure=sensor, tilt=(0.4, -0.5))


class Pencil(unittest.TestCase):
    def setUp(self):
        bpy = NS(types=NS(Operator=object), app=NS(translations=NS(locale='ru_RU')))
        context = {'bpy': bpy}
        body = added[added.index('class WM_OT_'):added.index('class TOPBAR_MT_help')]
        exec(compile(body, str(path), 'exec'), context)
        self.op = context['WM_OT_m5_pencil_test']()
        self.op.report = Mock()
        self.ctx = NS(window=None, window_manager=Mock(), workspace=Mock())
        self.assertEqual(self.op.invoke(self.ctx, event()), {'RUNNING_MODAL'})

    def push(self, *args, **kwargs):
        return self.op.modal(self.ctx, event(*args, **kwargs))

    def clean(self):
        self.ctx.workspace.status_text_set.assert_called_with(None)
        wm = self.ctx.window_manager
        wm.event_timer_remove.assert_called_once_with(wm.event_timer_add.return_value)

    def test_pressures_and_hover(self):
        self.push(pressure=1.0)
        for value in (0.12, 0.41, 0.94):
            self.push('LEFTMOUSE', 'PRESS', 0.01)
            self.push('INBETWEEN_MOUSEMOVE', pressure=value)
            self.push(pressure=1.0, tablet=False)
            self.push(pressure=value/2)
            result = self.push('LEFTMOUSE', 'RELEASE')
        self.assertEqual(result, {'FINISHED'})
        message = self.op.report.call_args[0][1]
        self.assertIn('0.120  /  0.410  /  0.940', message)
        self.assertIn('0.500', message)
        self.assertIn('Замеров  9', message)
        self.ctx.window_manager.popup_menu.assert_called_once()
        self.clean()

    def test_finger(self):
        self.assertEqual(self.push('LEFTMOUSE', 'PRESS', tablet=False), {'CANCELLED'})
        self.clean()

    def test_ramp_and_no_pressure_mode(self):
        for _stroke in range(3):
            self.push('LEFTMOUSE', 'PRESS', 0.1)
            for value in (0.4, 0.9, 0.2):
                self.push('INBETWEEN_MOUSEMOVE', pressure=value)
            result = self.push('LEFTMOUSE', 'RELEASE')
        self.assertEqual(result, {'FINISHED'})
        self.assertEqual(self.op._profiles, ['0.100 → 0.400 → 0.900 → 0.200'] * 3)
        self.clean()

    def test_no_sensor(self):
        self.assertEqual(self.push('LEFTMOUSE', 'PRESS', sensor=False), {'CANCELLED'})
        self.assertIn('без физического нажима', self.op.report.call_args[0][1])
        self.assertEqual(self.op._count, 0)
        self.clean()

    def test_interruption(self):
        self.push('LEFTMOUSE', 'PRESS', 0.1)
        self.assertEqual(self.push('WINDOW_DEACTIVATE'), {'CANCELLED'})
        self.clean()

    def test_timeout(self):
        with patch('time.monotonic', return_value=self.op._deadline + 1):
            self.assertEqual(self.push('TIMER'), {'CANCELLED'})
        self.clean()

    def test_pressure_math(self):
        source = added[added.index('static float ios_normalized_pressure'):added.index('- (void)emitPencilSample:')]
        program = '#include <algorithm>\n#include <cmath>\n#include <cassert>\n' + source + """
int main() {
  assert(ios_normalized_pressure(3, 0) == 0);
  assert(ios_normalized_pressure(3, -1) == 0);
  assert(ios_normalized_pressure(1, NAN) == 0);
  assert(ios_normalized_pressure(INFINITY, 2) == 0);
  assert(ios_normalized_pressure(-1, 4) == 0);
  assert(ios_normalized_pressure(1, 4) == 0.25f);
  assert(ios_normalized_pressure(3, 4) == 0.75f);
  assert(ios_normalized_pressure(7, 4) == 1);
}
"""
        with tempfile.TemporaryDirectory() as d:
            exe = Path(d)/'check'
            sp.run(['c++', '-std=c++17', '-Wall', '-Werror', '-x', 'c++', '-', '-o', exe],
                   input=program, text=True, check=True)
            sp.run([exe], check=True)
