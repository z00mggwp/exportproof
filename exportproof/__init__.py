# SPDX-License-Identifier: GPL-3.0-or-later
"""The panel, its buttons, and the red faces in the viewport."""

import bpy
import gpu
from bpy.props import BoolProperty, IntProperty, PointerProperty, StringProperty
from gpu_extras.batch import batch_for_shader

from . import checks

problems = []
checked = 0  # objects of the last check, 0 before the first one
_batches = None
_handler = None


def objects(context):
    source = context.selected_objects if context.scene.exportproof.selected_only else context.view_layer.objects
    return [obj for obj in source if obj.type == "MESH" and obj.visible_get()]


def run(context):
    global checked, _batches
    context.view_layer.update()
    problems.clear()
    meshes = objects(context)
    for obj in meshes:
        problems.extend(checks.check(obj))
    problems.sort(key=lambda problem: not problem.broken)
    checked = len(meshes)
    _batches = None
    redraw(context)


def redraw(context):
    for window in context.window_manager.windows:
        for area in window.screen.areas:
            if area.type == "VIEW_3D":
                area.tag_redraw()


def draw():
    """Paints wrong faces, also those behind others."""
    global _batches
    context = bpy.context
    if not problems or not context.scene.exportproof.show or context.mode != "OBJECT":
        return
    shader = gpu.shader.from_builtin("UNIFORM_COLOR")
    if _batches is None:
        _batches = [(p.object, p.broken, batch_for_shader(shader, "TRIS", {"pos": p.triangles}))
                    for p in problems if p.triangles]
    gpu.state.blend_set("ALPHA")
    gpu.state.depth_test_set("NONE")
    shader.bind()
    for name, broken, batch in _batches:
        obj = context.scene.objects.get(name)
        if not obj or not obj.visible_get():
            continue
        shader.uniform_float("color", (1.0, 0.16, 0.1, 0.6) if broken else (1.0, 0.7, 0.05, 0.4))
        with gpu.matrix.push_pop():
            gpu.matrix.multiply_matrix(obj.matrix_world)
            batch.draw(shader)
    gpu.state.blend_set("NONE")


class Settings(bpy.types.PropertyGroup):
    selected_only: BoolProperty(name="Only selected", description="Check only the selected objects", default=False)
    show: BoolProperty(name="Show wrong faces", description="Paint faces that point the wrong way, also through others",
                       default=True, update=lambda self, context: redraw(context))


class EXPORTPROOF_OT_check(bpy.types.Operator):
    bl_idname = "exportproof.check"
    bl_label = "Check"
    bl_description = "Look for everything that breaks in a game engine. Changes nothing"

    def execute(self, context):
        run(context)
        broken = sum(problem.broken for problem in problems)
        self.report({"WARNING"} if broken else {"INFO"},
                    f"{len(problems)} problems in {checked} objects" if problems else f"{checked} objects are ready")
        return {"FINISHED"}


class EXPORTPROOF_OT_fix(bpy.types.Operator):
    bl_idname = "exportproof.fix"
    bl_label = "Fix"
    bl_description = "Repair this. Ctrl Z takes it back"
    bl_options = {"REGISTER", "UNDO"}

    object: StringProperty(options={"HIDDEN"})
    kind: StringProperty(options={"HIDDEN"})

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT"

    def execute(self, context):
        obj = context.scene.objects.get(self.object)
        done = bool(obj) and checks.fix(obj, self.kind)
        run(context)
        if not done:
            self.report({"INFO"}, "It is no longer there")
        return {"FINISHED"}


class EXPORTPROOF_OT_fix_all(bpy.types.Operator):
    bl_idname = "exportproof.fix_all"
    bl_label = "Fix all"
    bl_description = "Repair everything that is surely wrong. What may be meant like this stays. Ctrl Z takes it back"
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return context.mode == "OBJECT"

    def execute(self, context):
        run(context)
        done = 0
        for problem in [p for p in problems if p.fixable and p.broken]:
            done += checks.fix(context.scene.objects[problem.object], problem.kind)
        run(context)
        self.report({"INFO"}, f"{done} repaired, {len(problems)} left")
        return {"FINISHED"}


class EXPORTPROOF_OT_go(bpy.types.Operator):
    bl_idname = "exportproof.go"
    bl_label = "Show"
    bl_description = "Select the object with its wrong faces or vertices, and look at it"
    bl_options = {"REGISTER", "UNDO"}

    index: IntProperty(options={"HIDDEN"})

    def execute(self, context):
        if not 0 <= self.index < len(problems):
            return {"CANCELLED"}
        problem = problems[self.index]
        obj = context.view_layer.objects.get(problem.object)
        if not obj:
            self.report({"INFO"}, "The object is no longer there")
            return {"CANCELLED"}
        if context.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        for other in context.selected_objects:
            other.select_set(False)
        obj.select_set(True)
        context.view_layer.objects.active = obj
        mesh = obj.data
        if (problem.faces and max(problem.faces) < len(mesh.polygons)) or (
                problem.verts and max(problem.verts) < len(mesh.vertices)):
            faces, verts = set(problem.faces), set(problem.verts)
            for vert in mesh.vertices:
                vert.select = vert.index in verts
            for edge in mesh.edges:
                edge.select = False
            for face in mesh.polygons:
                face.select = face.index in faces
            context.tool_settings.mesh_select_mode = (bool(verts), False, bool(faces))
        if context.area and context.area.type == "VIEW_3D" and context.region:
            region = next((r for r in context.area.regions if r.type == "WINDOW"), None)
            with context.temp_override(region=region):
                bpy.ops.view3d.view_selected()
        return {"FINISHED"}


class EXPORTPROOF_PT_panel(bpy.types.Panel):
    bl_idname = "EXPORTPROOF_PT_panel"
    bl_label = "Export Proof"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Export Proof"

    def draw(self, context):
        layout = self.layout
        settings = context.scene.exportproof

        row = layout.row()
        row.scale_y = 1.5
        row.operator("exportproof.check", text="Check again" if checked else "Check", icon="VIEWZOOM")
        layout.prop(settings, "selected_only")

        if not checked:
            column = layout.column(align=True)
            column.scale_y = 0.85
            for line in ("Finds invisible faces, wrong", "sizes, lost textures and bad", "weights before you export."):
                column.label(text=line)
            return

        broken = [problem for problem in problems if problem.broken]
        if not problems:
            layout.label(text="Ready to export", icon="CHECKMARK")
            return
        layout.label(text=f"{len(broken)} to repair" if broken else "Ready, but look at these",
                     icon="ERROR" if broken else "CHECKMARK")
        if any(problem.fixable for problem in broken):
            layout.operator("exportproof.fix_all", icon="TOOL_SETTINGS")
        if any(problem.triangles for problem in problems):
            layout.prop(settings, "show")

        for name in dict.fromkeys(problem.object for problem in problems):
            box = layout.box()
            box.label(text=name, icon="OUTLINER_OB_MESH")
            for index, problem in enumerate(problems):
                if problem.object != name:
                    continue
                column = box.column(align=True)
                row = column.row(align=True)
                title = f"{problem.title} ({problem.count})" if problem.count else problem.title
                row.operator("exportproof.go", text=title, emboss=False,
                             icon="CANCEL" if problem.broken else "QUESTION").index = index
                if problem.fixable:
                    button = row.row()
                    button.ui_units_x = 2.4
                    fix = button.operator("exportproof.fix", text="Fix")
                    fix.object, fix.kind = problem.object, problem.kind
                notes = column.column(align=True)
                notes.scale_y = 0.75
                notes.active = False
                for note in (problem.detail, problem.effect, problem.why_not and f"By hand: {problem.why_not.lower()}"):
                    if note:
                        for line in wrap(note, context.region.width):
                            notes.label(text=line)


def wrap(text, width):
    """Labels of Blender do not wrap."""
    most = max(16, int(width / (7.2 * bpy.context.preferences.system.ui_scale)) - 4)
    lines = [""]
    for word in text.split(" "):
        if lines[-1] and len(lines[-1]) + len(word) + 1 > most:
            lines.append("")
        lines[-1] = f"{lines[-1]} {word}".strip()
    return lines


@bpy.app.handlers.persistent
def forget(*_):
    global checked, _batches
    problems.clear()
    checked, _batches = 0, None


classes = (Settings, EXPORTPROOF_OT_check, EXPORTPROOF_OT_fix, EXPORTPROOF_OT_fix_all, EXPORTPROOF_OT_go,
           EXPORTPROOF_PT_panel)


def register():
    global _handler
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Scene.exportproof = PointerProperty(type=Settings)
    bpy.app.handlers.load_post.append(forget)
    if not bpy.app.background:
        _handler = bpy.types.SpaceView3D.draw_handler_add(draw, (), "WINDOW", "POST_VIEW")


def unregister():
    global _handler
    if _handler:
        bpy.types.SpaceView3D.draw_handler_remove(_handler, "WINDOW")
        _handler = None
    bpy.app.handlers.load_post.remove(forget)
    del bpy.types.Scene.exportproof
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
    forget()
