# SPDX-License-Identifier: GPL-3.0-or-later
"""Finds and repairs what goes wrong between Blender and a game engine. Changes nothing unless a repair is called."""

import os
from dataclasses import dataclass, field

import bmesh
import bpy
from mathutils import Matrix

BONES_PER_VERTEX = 4  # what Unity, Godot and glTF viewers use by default

TITLES = {
    "flipped": "Faces point the wrong way",
    "inside_out": "Part is inside out",
    "negative_scale": "Mirrored by a negative scale",
    "scale": "Scale is not applied",
    "size": "Unusual size",
    "no_uv": "Texture, but no UV map",
    "missing_image": "Image file is missing",
    "procedural": "Material will not survive the export",
    "unweighted": "Vertices follow no bone",
    "too_many_bones": "More than 4 bones on a vertex",
    "loose": "Loose vertices or edges",
    "flat": "Faces without area",
}

# Shown below the title: what one sees in the engine
EFFECTS = {
    "flipped": "They are invisible in the engine",
    "inside_out": "Fine for a room or a sky, wrong for anything else",
    "negative_scale": "Can turn inside out or light wrongly",
    "scale": "Physics, animations and child objects get the wrong size",
    "size": "Check the units",
    "no_uv": "The texture becomes a single color",
    "missing_image": "The model arrives pink or white",
    "procedural": "Only images are exported. Bake it to an image",
    "unweighted": "They stay behind when the character moves",
    "too_many_bones": "The engine drops the rest, and joints bend differently",
    "loose": "Nobody sees them, but they count and disturb colliders",
    "flat": "They cause black spots and bad light",
}


@dataclass
class Problem:
    kind: str
    object: str
    count: int = 0
    detail: str = ""
    faces: tuple = ()
    verts: tuple = ()
    broken: bool = True  # False: may be meant like this
    fixable: bool = False
    why_not: str = ""
    triangles: list = field(default_factory=list, repr=False)  # in the space of the object, to show them

    @property
    def title(self):
        return TITLES[self.kind]

    @property
    def amount(self):
        if self.detail:
            return self.detail
        unit = "face" if self.faces else "vertex" if self.verts else ""
        if not unit:
            return ""
        return f"{self.count} {unit}" if self.count == 1 else f"{self.count} {'faces' if self.faces else 'vertices'}"

    @property
    def effect(self):
        return EFFECTS[self.kind]


def _parts(bm):
    """Yields (faces, turned, closed) of every connected part. turned holds the faces against the first one."""
    seen = set()
    for start in bm.faces:
        if start in seen:
            continue
        seen.add(start)
        faces, turned, closed, sound = [start], set(), True, True
        for face in faces:
            for loop in face.loops:
                edge = loop.edge
                if len(edge.link_faces) != 2:
                    closed = False
                    continue
                other = edge.link_faces[0] if edge.link_faces[1] is face else edge.link_faces[1]
                if other is face:
                    continue
                other_turned = (face in turned) if edge.is_contiguous else (face not in turned)
                if other not in seen:
                    seen.add(other)
                    faces.append(other)
                    if other_turned:
                        turned.add(other)
                elif (other in turned) != other_turned:
                    sound = False  # like a Moebius strip, which has no outside
        if sound:
            yield faces, turned, closed


def _volume(faces, turned):
    origin = faces[0].verts[0].co
    volume = 0.0
    for face in faces:
        a = face.verts[0].co - origin
        part = 0.0
        for one, two in zip(face.verts[1:], face.verts[2:]):
            part += a.dot((one.co - origin).cross(two.co - origin))
        volume += -part if face in turned else part
    return volume / 6


def wrong_faces(bm):
    """Returns (flipped, inside_out): indices of single faces, and of parts that are inside out as a whole."""
    flipped, inside_out = [], []
    for faces, turned, closed in _parts(bm):
        others = [face for face in faces if face not in turned]
        if closed and len(faces) > 3:
            size = max((face.calc_center_median() - faces[0].calc_center_median()).length for face in faces)
            volume = _volume(faces, turned)
            if abs(volume) < 1e-9 * max(size, 1e-6) ** 3:
                continue
            wrong = turned if volume > 0 else others
        else:
            # Without an inside, only the majority can tell
            wrong = turned if len(turned) * 2 <= len(faces) else others
        if closed and len(wrong) == len(faces):
            inside_out.extend(face.index for face in wrong)
        else:
            flipped.extend(face.index for face in wrong)
    return sorted(flipped), sorted(inside_out)


def _triangles(bm, indices):
    bm.faces.ensure_lookup_table()
    points = []
    for index in indices:
        verts = bm.faces[index].verts
        for one, two in zip(verts[1:], verts[2:]):
            points += [verts[0].co.to_tuple(), one.co.to_tuple(), two.co.to_tuple()]
    return points


def _nodes(tree, seen=None):
    seen = set() if seen is None else seen
    if tree is None or tree in seen:
        return
    seen.add(tree)
    for node in tree.nodes:
        yield node
        if node.type == "GROUP":
            yield from _nodes(node.node_tree, seen)


def _upstream(socket, seen):
    for link in socket.links:
        node = link.from_node
        if node in seen:
            continue
        seen.add(node)
        yield node
        for other in node.inputs:
            yield from _upstream(other, seen)


def _materials(obj):
    return [slot.material for slot in obj.material_slots if slot.material and slot.material.node_tree]


def _has_file(image):
    if image.packed_file or image.packed_files or image.source not in {"FILE", "SEQUENCE", "MOVIE", "TILED"}:
        return True
    if not image.filepath:
        return False
    path = bpy.path.abspath(image.filepath, library=image.library)
    return os.path.exists(path.replace("<UDIM>", "1001"))


def _scale_obstacle(obj):
    """Why the scale cannot be applied without changing how the object looks or moves."""
    if obj.library or obj.data.library or obj.override_library:
        return "It is linked from another file"
    if obj.data.users > 1:
        return "Other objects share this mesh"
    if obj.children:
        return "Other objects hang on it"
    if any(modifier.type != "ARMATURE" for modifier in obj.modifiers):
        return "Its modifiers depend on the scale"
    if obj.parent and obj.parent.type == "ARMATURE" or any(m.type == "ARMATURE" for m in obj.modifiers):
        return "It belongs to a skeleton"
    if obj.animation_data and (obj.animation_data.action or obj.animation_data.drivers or obj.animation_data.nla_tracks):
        return "It is animated"
    if any(abs(value - 1) > 1e-6 for value in obj.delta_scale):
        return "It has a delta scale"
    return ""


def check(obj):
    """All problems of one mesh object, the worst first."""
    if obj.mode == "EDIT":
        obj.update_from_editmode()
    mesh = obj.data
    found = []
    editable = not (mesh.library or obj.library or obj.override_library or mesh.override_library)
    linked = "" if editable else "It is linked from another file"

    def add(kind, **values):
        problem = Problem(kind, obj.name, **values)
        if problem.fixable and linked:
            problem.fixable, problem.why_not = False, linked
        found.append(problem)

    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        bm.faces.ensure_lookup_table()
        flipped, inside_out = wrong_faces(bm)
        if flipped:
            add("flipped", count=len(flipped), faces=tuple(flipped), fixable=True, triangles=_triangles(bm, flipped))
        if inside_out:
            add("inside_out", count=len(inside_out), faces=tuple(inside_out), fixable=True, broken=False,
                triangles=_triangles(bm, inside_out))

        length = max((edge.calc_length() for edge in bm.edges), default=0)
        flat = [face.index for face in bm.faces if face.calc_area() <= 1e-10 * length * length]
        if flat:
            add("flat", count=len(flat), faces=tuple(flat), fixable=True)

        loose = {vert.index for vert in bm.verts if not vert.link_faces}
        if loose and bm.faces:
            add("loose", count=len(loose), verts=tuple(sorted(loose)), broken=False,
                fixable=not any(m.type in {"SKIN", "NODES", "SCREW"} for m in obj.modifiers))
    finally:
        bm.free()

    scale = obj.matrix_world.to_scale()
    if obj.matrix_world.determinant() < 0:
        obstacle = _scale_obstacle(obj)
        own = obj.scale.x * obj.scale.y * obj.scale.z < 0
        add("negative_scale", detail=_numbers(obj.scale), fixable=own and not obstacle,
            why_not=obstacle or ("" if own else "The scale comes from its parent"))
    elif any(abs(value - 1) > 1e-4 for value in obj.scale):
        obstacle = _scale_obstacle(obj)
        even = max(scale) - min(scale) < 1e-4 * max(scale)
        add("scale", detail=_numbers(obj.scale), broken=not even, fixable=not obstacle, why_not=obstacle)

    size = max(obj.dimensions) * bpy.context.scene.unit_settings.scale_length
    if mesh.polygons and (size < 0.005 or size > 2000):
        add("size", detail=f"{size * 1000:.2g} mm" if size < 0.005 else f"{size:,.0f} m", broken=False)

    for material in _materials(obj):
        images = [node for node in _nodes(material.node_tree) if node.type == "TEX_IMAGE" and node.image]
        missing = sorted({node.image.name for node in images if not _has_file(node.image)})
        if missing:
            add("missing_image", count=len(missing), detail=", ".join(missing))
        if images and not mesh.uv_layers:
            add("no_uv", detail=material.name)
        lost = set()
        for node in material.node_tree.nodes:
            if node.type != "BSDF_PRINCIPLED":
                continue
            for socket in node.inputs:
                if any(up.type.startswith("TEX_") and up.type not in {"TEX_IMAGE", "TEX_COORD"}
                       for up in _upstream(socket, set())):
                    lost.add(socket.name)
        if lost:
            add("procedural", detail=f"{material.name}: {', '.join(sorted(lost))}")

    armature = next((m.object for m in obj.modifiers if m.type == "ARMATURE" and m.object), None)
    if armature:
        bones = {bone.name for bone in armature.data.bones if bone.use_deform}
        groups = {group.index for group in obj.vertex_groups if group.name in bones}
        weights = [sum(1 for g in vert.groups if g.group in groups and g.weight > 0) for vert in mesh.vertices]
        none = tuple(i for i, n in enumerate(weights) if n == 0)
        many = tuple(i for i, n in enumerate(weights) if n > BONES_PER_VERTEX)
        if none:
            add("unweighted", count=len(none), verts=none)
        if many:
            add("too_many_bones", count=len(many), verts=many, broken=False, fixable=True)

    found.sort(key=lambda problem: not problem.broken)
    return found


def _numbers(values):
    return " × ".join(f"{value:.3g}" for value in values)


def _edit(mesh, work):
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        for sequence in (bm.verts, bm.edges, bm.faces):
            sequence.ensure_lookup_table()
        work(bm)
        bm.to_mesh(mesh)
    finally:
        bm.free()
    mesh.update()


def fix(obj, kind):
    """Repairs one kind of problem of an object. It is looked for again, so old results do no harm. True if something was done."""
    problem = next((p for p in check(obj) if p.kind == kind and p.fixable), None)
    if not problem:
        return False
    mesh = obj.data

    if kind in {"flipped", "inside_out"}:
        _edit(mesh, lambda bm: bmesh.ops.reverse_faces(bm, faces=[bm.faces[i] for i in problem.faces]))
    elif kind == "flat":
        def dissolve(bm):
            longest = max(edge.calc_length() for edge in bm.edges)
            bmesh.ops.dissolve_degenerate(bm, dist=longest * 1e-5, edges=bm.edges[:])
            left = [face for face in bm.faces if face.calc_area() <= 1e-10 * longest * longest]
            bmesh.ops.delete(bm, geom=left, context="FACES_ONLY")
        _edit(mesh, dissolve)
    elif kind == "loose":
        _edit(mesh, lambda bm: bmesh.ops.delete(bm, geom=[bm.verts[i] for i in problem.verts], context="VERTS"))
    elif kind in {"scale", "negative_scale"}:
        scale = obj.scale.copy()
        mirrored = scale.x * scale.y * scale.z < 0
        mesh.transform(Matrix.Diagonal(scale).to_4x4(), shape_keys=True)
        if mirrored:
            mesh.flip_normals()
        obj.scale = (1, 1, 1)
        mesh.update()
        bpy.context.view_layer.update()  # the matrix of the object is old until then
    elif kind == "too_many_bones":
        armature = next(m.object for m in obj.modifiers if m.type == "ARMATURE" and m.object)
        bones = {bone.name for bone in armature.data.bones if bone.use_deform}
        for index in problem.verts:
            used = sorted(((g.weight, obj.vertex_groups[g.group]) for g in mesh.vertices[index].groups
                           if g.weight > 0 and obj.vertex_groups[g.group].name in bones), key=lambda pair: -pair[0])
            kept = used[:BONES_PER_VERTEX]
            total = sum(weight for weight, _ in kept)
            for weight, group in kept:
                group.add([index], weight / total, "REPLACE")
            for _, group in used[BONES_PER_VERTEX:]:
                group.remove([index])
    return True
