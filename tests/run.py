# SPDX-License-Identifier: GPL-3.0-or-later
"""blender --background --factory-startup --python-exit-code 1 --python tests/run.py"""
import os
import sys
import tempfile
import unittest

import bmesh
import bpy
from mathutils import Vector

here = os.path.dirname(os.path.abspath(__file__))
sys.path[:0] = [here, os.path.dirname(here)]
import exportproof
import scene
from exportproof import checks


def kinds(obj):
    bpy.context.view_layer.update()
    return {problem.kind for problem in checks.check(obj)}


def world(obj):
    """Where every corner is, and where every face looks."""
    bpy.context.view_layer.update()
    turn = obj.matrix_world.to_3x3().inverted().transposed()
    points = [obj.matrix_world @ vert.co for vert in obj.data.vertices]
    return points, [(turn @ face.normal).normalized() for face in obj.data.polygons]


class Test(unittest.TestCase):
    def setUp(self):
        for data in (bpy.data.objects, bpy.data.meshes, bpy.data.materials, bpy.data.images, bpy.data.armatures):
            for item in list(data):
                data.remove(item)
        self.gray = scene.material("Gray", (0.5, 0.5, 0.5))

    def box(self, name="Box", size=(1, 1, 1), location=(0, 0, 0)):
        return scene.box(name, size, location, self.gray)

    def test_a_good_model_has_no_problems(self):
        for obj in scene.lighthouse(spoil=False).values():
            self.assertEqual(kinds(obj), set(), obj.name)

    def test_flipped_faces(self):
        obj = self.box()
        before = world(obj)
        obj.data.polygons[2].flip()
        obj.data.polygons[4].flip()
        obj.data.update()
        problem, = checks.check(obj)
        self.assertEqual((problem.kind, problem.faces, problem.broken), ("flipped", (2, 4), True))
        self.assertEqual(len(problem.triangles), 12)
        self.assertEqual(problem.amount, "2 faces")
        self.assertTrue(checks.fix(obj, "flipped"))
        self.assertEqual(kinds(obj), set())
        for one, two in zip(before[1], world(obj)[1]):
            self.assertGreater(one.dot(two), 0.99)

    def test_most_faces_flipped(self):
        obj = self.box()
        for index in range(5):
            obj.data.polygons[index].flip()
        self.assertEqual(checks.check(obj)[0].faces, (0, 1, 2, 3, 4))

    def test_far_from_the_origin(self):
        obj = scene.solid("Pole", [(0.1, 0), (0.1, 3)], 8)
        for vert in obj.data.vertices:
            vert.co += Vector((500, -300, 0))
        self.assertEqual(kinds(obj), set())

    def test_a_room_may_be_inside_out(self):
        obj = self.box(size=(8, 8, 3))
        obj.data.flip_normals()
        problem, = checks.check(obj)
        self.assertEqual((problem.kind, problem.broken), ("inside_out", False))
        self.assertTrue(checks.fix(obj, "inside_out"))
        self.assertEqual(kinds(obj), set())

    def test_open_surface(self):
        bm = bmesh.new()
        bmesh.ops.create_grid(bm, x_segments=4, y_segments=4, size=1)
        mesh = bpy.data.meshes.new("Plane")
        bm.to_mesh(mesh)
        bm.free()
        obj = bpy.data.objects.new("Plane", mesh)
        bpy.context.collection.objects.link(obj)
        self.assertEqual(kinds(obj), set())
        mesh.polygons[5].flip()
        self.assertEqual(checks.check(obj)[0].faces, (5,))

    def test_moebius_strip_has_no_outside(self):
        import math
        bm = bmesh.new()
        pairs = []
        for i in range(24):
            a = 2 * math.pi * i / 24
            pairs.append([bm.verts.new(((2 + s * math.cos(a / 2)) * math.cos(a), (2 + s * math.cos(a / 2)) * math.sin(a),
                                        s * math.sin(a / 2))) for s in (-0.5, 0.5)])
        for (a, b), (c, d) in zip(pairs, pairs[1:]):
            bm.faces.new((a, b, d, c))
        bm.faces.new((*pairs[-1], *pairs[0]))
        mesh = bpy.data.meshes.new("Strip")
        bm.to_mesh(mesh)
        bm.free()
        obj = bpy.data.objects.new("Strip", mesh)
        bpy.context.collection.objects.link(obj)
        self.assertEqual(kinds(obj), set())

    def test_applying_scale_moves_nothing(self):
        for scale, kind in (((2, 1, 0.5), "scale"), ((-1, 2, 1), "negative_scale"), ((-1, -1, -1), "negative_scale")):
            obj = self.box("Scaled", (1, 2, 3), (4, 5, 6))
            obj.rotation_euler = (0.3, 0.6, 0.9)
            obj.scale = scale
            before = world(obj)
            self.assertEqual(kinds(obj), {kind})
            self.assertTrue(checks.fix(obj, kind))
            self.assertEqual(kinds(obj), set())
            after = world(obj)
            for one, two in zip(before[0], after[0]):
                self.assertLess((one - two).length, 1e-4)
            for one, two in zip(before[1], after[1]):
                self.assertGreater(one.dot(two), 0.99)

    def test_even_scale_is_no_error(self):
        obj = self.box()
        obj.scale = (2, 2, 2)
        bpy.context.view_layer.update()
        self.assertFalse(checks.check(obj)[0].broken)

    def test_scale_that_must_stay(self):
        shared, other = self.box(), self.box("Other")
        other.data = shared.data
        parent, child = self.box("Parent"), self.box("Child")
        child.parent = parent
        moved, bevel = self.box("Moved"), self.box("Bevel")
        moved.keyframe_insert("scale", frame=1)
        bevel.modifiers.new("Bevel", "BEVEL")
        for obj in (shared, parent, moved, bevel):
            obj.scale = (1, 2, 3)
            bpy.context.view_layer.update()
            problem = next(p for p in checks.check(obj) if p.kind == "scale")
            self.assertFalse(problem.fixable, obj.name)
            self.assertTrue(problem.why_not)
            self.assertFalse(checks.fix(obj, "scale"))
            self.assertEqual(tuple(obj.scale), (1, 2, 3))

    def test_size(self):
        self.assertEqual(kinds(self.box(size=(0.001, 0.001, 0.002))), {"size"})
        self.assertEqual(kinds(self.box(size=(3000, 1, 1))), {"size"})

    def test_materials(self):
        tree = self.gray.node_tree
        shader = next(n for n in tree.nodes if n.type == "BSDF_PRINCIPLED")
        obj = self.box()
        ramp, noise = tree.nodes.new("ShaderNodeValToRGB"), tree.nodes.new("ShaderNodeTexNoise")
        self.assertEqual(kinds(obj), set(), "a node that is not connected does no harm")
        tree.links.new(noise.outputs[0], ramp.inputs[0])
        tree.links.new(ramp.outputs[0], shader.inputs["Base Color"])
        problem, = checks.check(obj)
        self.assertEqual((problem.kind, problem.detail), ("procedural", "Gray: Base Color"))

        picture = tree.nodes.new("ShaderNodeTexImage")
        tree.links.new(picture.outputs[0], shader.inputs["Base Color"])
        picture.image = bpy.data.images.new("made", 4, 4)
        self.assertEqual(kinds(obj), {"no_uv"})
        obj.data.uv_layers.new()
        self.assertEqual(kinds(obj), set())

        path = os.path.join(tempfile.mkdtemp(), "wood.png")
        picture.image.filepath_raw, picture.image.file_format = path, "PNG"
        picture.image.save()
        picture.image = bpy.data.images.load(path)
        self.assertEqual(kinds(obj), set())
        os.remove(path)
        self.assertEqual(kinds(obj), {"missing_image"})

    def test_skeleton(self):
        obj = self.box()
        armature = bpy.data.armatures.new("Rig")
        rig = bpy.data.objects.new("Rig", armature)
        bpy.context.collection.objects.link(rig)
        bpy.context.view_layer.objects.active = rig
        bpy.ops.object.mode_set(mode="EDIT")
        for i in range(6):
            armature.edit_bones.new(f"Bone{i}").tail = (0, 0, i + 1)
        bpy.ops.object.mode_set(mode="OBJECT")
        obj.modifiers.new("Armature", "ARMATURE").object = rig
        for i in range(6):
            obj.vertex_groups.new(name=f"Bone{i}").add(range(7) if i else range(6), 0.1 * (i + 1), "REPLACE")
        obj.vertex_groups.new(name="Not a bone").add(range(8), 1, "REPLACE")
        found = {problem.kind: problem for problem in checks.check(obj)}
        self.assertEqual(found["unweighted"].verts, (7,))
        self.assertEqual(found["too_many_bones"].count, 7)
        self.assertTrue(checks.fix(obj, "too_many_bones"))
        self.assertEqual(kinds(obj), {"unweighted"})
        weights = {obj.vertex_groups[g.group].name: g.weight for g in obj.data.vertices[0].groups}
        self.assertEqual(set(weights), {"Bone2", "Bone3", "Bone4", "Bone5", "Not a bone"})
        self.assertAlmostEqual(sum(w for name, w in weights.items() if name != "Not a bone"), 1, 4)
        self.assertAlmostEqual(weights["Not a bone"], 1)

    def test_loose_and_flat(self):
        obj = self.box()
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        bm.verts.new((5, 5, 5))
        bm.faces.new([bm.verts.new((x, 3, 0)) for x in (0, 1, 2)])
        bm.to_mesh(obj.data)
        bm.free()
        self.assertEqual(kinds(obj), {"loose", "flat"})
        checks.fix(obj, "flat")
        checks.fix(obj, "loose")
        self.assertEqual(kinds(obj), set())
        self.assertEqual((len(obj.data.vertices), len(obj.data.polygons)), (8, 6))

    def test_nothing_changes_while_checking(self):
        def state():
            return [(o.name, tuple(o.scale), [tuple(v.co) for v in o.data.vertices],
                     [tuple(p.vertices) for p in o.data.polygons]) for o in bpy.context.scene.objects]
        scene.lighthouse()
        before = state()
        bpy.ops.exportproof.check()
        self.assertEqual(state(), before)

    def test_buttons_and_export(self):
        parts = scene.lighthouse()
        self.assertEqual(bpy.ops.exportproof.check(), {"FINISHED"})
        self.assertEqual({(p.object, p.kind) for p in exportproof.problems},
                         {("Tower", "flipped"), ("Roof", "scale"), ("Door", "negative_scale"), ("Rock", "procedural")})
        index = next(i for i, p in enumerate(exportproof.problems) if p.kind == "flipped")
        bpy.ops.exportproof.go(index=index)
        self.assertEqual(sum(face.select for face in parts["Tower"].data.polygons), 28)
        bpy.ops.exportproof.fix(object="Roof", kind="scale")
        bpy.ops.exportproof.fix_all()
        self.assertEqual([(p.object, p.kind) for p in exportproof.problems], [("Rock", "procedural")])

        path = os.path.join(tempfile.mkdtemp(), "lighthouse.glb")
        bpy.ops.export_scene.gltf(filepath=path)
        for obj in list(bpy.data.objects):
            bpy.data.objects.remove(obj)
        bpy.ops.import_scene.gltf(filepath=path)
        # The importer splits corners. Join them again to see what is inside and outside
        for obj in [o for o in bpy.context.scene.objects if o.type == "MESH"]:
            bm = bmesh.new()
            bm.from_mesh(obj.data)
            bmesh.ops.remove_doubles(bm, verts=bm.verts[:], dist=1e-4)
            bm.faces.ensure_lookup_table()
            bm.faces.index_update()
            self.assertEqual(checks.wrong_faces(bm), ([], []), obj.name)
            bm.free()


exportproof.register()
result = unittest.main(argv=["run"], exit=False, verbosity=2).result
exportproof.unregister()
exportproof.register()  # switching it off and on again has to work
exportproof.unregister()
if not result.wasSuccessful():
    raise SystemExit(1)
