# SPDX-License-Identifier: GPL-3.0-or-later
"""A small lighthouse, for the pictures and the tests. With spoil=True it has the mistakes that people really make."""
import math

import bmesh
import bpy


def material(name, color, roughness=0.6):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    node = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    node.inputs["Base Color"].default_value = (*color, 1)
    node.inputs["Roughness"].default_value = roughness
    m.diffuse_color = (*color, 1)
    return m


def solid(name, rings, segments=32, colors=None, location=(0, 0, 0)):
    """Turns a line of (radius, height) around the z axis."""
    bm = bmesh.new()
    circles = [[bm.verts.new((r * math.cos(a), r * math.sin(a), z))
                for a in (2 * math.pi * i / segments for i in range(segments))] for r, z in rings]
    for level, (low, high) in enumerate(zip(circles, circles[1:])):
        for i in range(segments):
            j = (i + 1) % segments
            bm.faces.new((low[i], low[j], high[j], high[i])).material_index = level % len(colors) if colors else 0
    bm.faces.new(reversed(circles[0]))
    bm.faces.new(circles[-1])
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    for m in colors or ():
        mesh.materials.append(m)
    obj = bpy.data.objects.new(name, mesh)
    obj.location = location
    bpy.context.collection.objects.link(obj)
    return obj


def box(name, size, location, color):
    bm = bmesh.new()
    bmesh.ops.create_cube(bm, size=1)
    for vert in bm.verts:
        vert.co = [a * b for a, b in zip(vert.co, size)]
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    mesh.materials.append(color)
    obj = bpy.data.objects.new(name, mesh)
    obj.location = location
    bpy.context.collection.objects.link(obj)
    return obj


def lighthouse(spoil=True):
    for obj in list(bpy.data.objects):
        bpy.data.objects.remove(obj)
    teal, white = material("Teal", (0.02, 0.3, 0.32)), material("White", (0.9, 0.86, 0.76))
    navy, glow = material("Navy", (0.02, 0.05, 0.16)), material("Lamp", (1.0, 0.62, 0.1))
    rock = material("Rock", (0.18, 0.2, 0.22), 0.95)
    solid("Rock", [(2.6, -0.9), (2.9, -0.4), (2.3, 0.0), (1.7, 0.12)], 11, [rock])
    tower = solid("Tower", [(1.1 - 0.075 * i, 0.12 + 0.62 * i) for i in range(8)], 32, [teal, white])
    solid("Gallery", [(0.62, 4.46), (0.95, 4.58), (0.95, 4.7), (0.62, 4.7)], 32, [navy])
    solid("Lamp", [(0.4, 4.7), (0.4, 5.35)], 16, [glow])
    roof = solid("Roof", [(0.62, 5.35), (0.34, 5.72), (0.05, 5.95), (0.05, 6.2)], 32, [teal])
    door = box("Door", (0.5, 0.12, 0.9), (0, -1.05, 0.58), navy)
    if spoil:
        mesh = tower.data
        for index in [32 * level + side for level in range(2, 6) for side in range(19, 26)]:
            mesh.polygons[index].flip()
        mesh.update()
        roof.scale = (1.15, 1.0, 1.0)
        door.scale = (-1, 1, 1)
        noise = rock.node_tree.nodes.new("ShaderNodeTexNoise")
        node = next(n for n in rock.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        rock.node_tree.links.new(noise.outputs[0], node.inputs["Base Color"])
    bpy.context.view_layer.update()
    return {obj.name: obj for obj in bpy.context.scene.objects}
