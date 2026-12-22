# SPDX-License-Identifier: GPL-3.0-or-later
"""blender --factory-startup --window-geometry 0 0 1500 940 --python tests/picture.py -- FOLDER: takes pictures of the panel. Needs ImageMagick."""
import os
import subprocess
import sys
import traceback

import bpy
from mathutils import Euler

here = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [here, os.path.dirname(here)]
import exportproof
import scene

out = os.path.abspath(sys.argv[-1])
os.makedirs(out, exist_ok=True)
exportproof.register()
bpy.context.preferences.view.show_splash = False
scene.lighthouse()


def view():
    window = bpy.context.window_manager.windows[0]
    area = max((a for a in window.screen.areas if a.type == "VIEW_3D"), key=lambda a: a.width * a.height)
    return window, area, next(r for r in area.regions if r.type == "WINDOW")


def full():
    window, area, region = view()
    with bpy.context.temp_override(window=window, area=area, region=region):
        bpy.ops.screen.screen_full_area()


def prepare():
    window, area, region = view()
    space = area.spaces.active
    space.show_region_ui = True
    space.show_region_toolbar = False
    space.shading.color_type = "MATERIAL"
    space.shading.show_cavity = True
    space.overlay.show_floor = False
    space.overlay.show_axis_x = space.overlay.show_axis_y = False
    space.overlay.show_cursor = False
    space.region_3d.view_perspective = "PERSP"
    space.region_3d.view_rotation = Euler((1.32, 0, 0.12)).to_quaternion()
    space.region_3d.view_location = (1.0, 0, 2.6)
    space.region_3d.view_distance = 13


def tab():
    window, area, region = view()
    next(r for r in area.regions if r.type == "UI").active_panel_category = "Export Proof"


def shot(name):
    def take():
        # Blender cannot read its own screen without a graphics card
        path = os.path.join(out, name + ".png")
        subprocess.run(["import", "-window", "root", path], check=True)
        colors = int(subprocess.check_output(["identify", "-format", "%k", path]))
        assert colors > 100, f"the picture is empty, it has {colors} colors"
    return take


def call(work):
    def run():
        window, area, region = view()
        with bpy.context.temp_override(window=window, area=area, region=region):
            work()
    return run


steps = [full, prepare, tab, tab, shot("start"), call(lambda: bpy.ops.exportproof.check()), shot("found"),
         call(lambda: bpy.ops.exportproof.fix_all()), shot("fixed"), lambda: os._exit(0)]


def step():
    try:
        steps.pop(0)()
    except BaseException:
        traceback.print_exc()
        sys.stderr.flush()
        os._exit(1)
    return 0.7


bpy.app.timers.register(step, first_interval=2)
