"""Compile the selected production functions from the patched official Blender checkout.

UIKit dispatch, curve evaluation, view projection and drawing persistence still need a device.
"""
from pathlib import Path
import subprocess as sp
import sys
import tempfile


def declaration(text, signature, ending='\n}'):
    start = text.index(signature)
    stop = text.index(ending, start) + len(ending)
    return text[start:stop] + '\n'


def verify(root):
    read = lambda rel: (root / rel).read_text()
    window = read('intern/ghost/intern/GHOST_WindowIOS.mm')
    ghost = read('intern/ghost/GHOST_Types.hh')
    wm = read('source/blender/windowmanager/intern/wm_event_system.cc')
    query = read('source/blender/windowmanager/intern/wm_event_query.cc')
    stroke = read('source/blender/editors/sculpt_paint/paint_stroke.cc')
    gp = read('source/blender/editors/grease_pencil/intern/grease_pencil_utils.cc')
    brush = read('source/blender/blenkernel/intern/brush.cc')
    types = read('source/blender/windowmanager/WM_types.hh')
    template = Path(__file__).with_name('brush_math.cc.in').read_text()
    at = template.index('struct wmEvent')
    template = (template[:at] + declaration(ghost,'enum GHOST_TTabletMode {','\n};')
                + declaration(ghost,'struct GHOST_TabletData {','\n};')
                + declaration(types,'struct wmTabletData {','\n};') + template[at:])
    funcs = [window[window.index('enum class IOSPencilAction'):window.index('- (void)emitPencilSample:')],
             declaration(window,'static double ios_drawable_coord('),
             declaration(query,'float wm_pressure_curve('),
             declaration(wm,'constexpr wmTabletData wm_event_tablet_data_default('),
             declaration(wm,'void wm_tablet_data_from_ghost('),
             declaration(query,'float WM_event_tablet_data('),
             declaration(stroke,'void PaintStroke::add_sample('),
             declaration(stroke,'void PaintStroke::calc_average_sample('),
             declaration(brush,'bool BKE_brush_use_size_pressure('),
             declaration(brush,'bool BKE_brush_use_alpha_pressure('),
             declaration(gp,'float radius_from_input_sample('),
             declaration(gp,'float opacity_from_input_sample(')]
    code = template.replace('/* PRODUCTION_FUNCTIONS */', '\n'.join(funcs))
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp)/'brush'
        sp.run(['c++','-std=c++17','-Wall','-Wextra','-Werror','-x','c++','-','-o',exe],
               input=code, text=True, check=True)
        sp.run([exe], check=True)


if __name__ == '__main__':
    verify(Path(sys.argv[1]))
