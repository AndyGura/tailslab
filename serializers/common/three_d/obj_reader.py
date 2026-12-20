"""Reader of Wavefront OBJ / MTL files: the meshes `export_scenes` writes, and what 3D editors write (Blender...)"""

import os
import re
from typing import Dict, List, Optional, Tuple


class ObjFace:
    def __init__(
        self,
        vertices: List[Tuple[float, float, float]],
        uvs: Optional[List[Tuple[float, float]]],
        material,
        position_indices: List[int] = None,
        normals: Optional[List[Tuple[float, float, float]]] = None,
        colors: Optional[List[Tuple[float, float, float]]] = None,
    ):
        # positions of the corners, in file order
        self.vertices = vertices
        # texture coordinates (vt) of the corners, None when the face has none
        self.uvs = uvs
        # name of the "usemtl" material, None without one
        self.material = material
        # the "v" of each corner, 0-based in the file: corners of one vertex share it
        self.position_indices = position_indices or []
        # normals (vn) of the corners, None when the face has none
        self.normals = normals
        # the colours of the corners' positions (`v x y z r g b`, 0..1), None when one of them has none
        self.colors = colors


class ObjObject:
    def __init__(self, name: str):
        self.name = name
        self.faces: List[ObjFace] = []


class ObjMaterial:
    def __init__(self, name: str):
        self.name = name
        # absolute path of the "map_Kd" texture, None without one
        self.texture_path: Optional[str] = None
        # "Kd" diffuse color, 0..1 per component, None without one
        self.diffuse: Optional[Tuple[float, float, float]] = None


def _resolve_index(value: str, count: int) -> int:
    index = int(value)
    return index - 1 if index > 0 else count + index


def read_obj(path: str) -> Tuple[List[ObjObject], Dict[str, ObjMaterial]]:
    """Objects ("o" / "g", faces before any of them go to an object named after the file) with their faces, and the
    materials of the "mtllib" files (missing ones are skipped). "usemtl" applies to the faces after it, also across
    objects, as the format says. Lines, points and smoothing groups are ignored"""
    positions, colors, uvs, normals = [], [], [], []
    objects: List[ObjObject] = []
    material_libraries = []
    current = None
    material = None
    with open(path, encoding='utf-8', errors='replace') as f:
        for line in f:
            parts = line.split('#', 1)[0].split()
            if not parts:
                continue
            keyword, args = parts[0], parts[1:]
            if keyword == 'v':
                positions.append((float(args[0]), float(args[1]), float(args[2])))
                colors.append((float(args[3]), float(args[4]), float(args[5])) if len(args) >= 6 else None)
            elif keyword == 'vt':
                uvs.append((float(args[0]), float(args[1]) if len(args) > 1 else 0.0))
            elif keyword == 'vn':
                normals.append((float(args[0]), float(args[1]), float(args[2])))
            elif keyword in ('o', 'g'):
                name = ' '.join(args) or 'default'
                # "g" right after "o" (or the other way round) names the same mesh
                if current is not None and not current.faces:
                    current.name = name
                else:
                    current = ObjObject(name)
                    objects.append(current)
            elif keyword == 'usemtl':
                material = ' '.join(args) or None
            elif keyword == 'mtllib':
                material_libraries.append(line.split('#', 1)[0].strip()[len('mtllib') :].strip())
            elif keyword == 'f':
                corners = [arg.split('/') for arg in args]
                position_indices = [_resolve_index(c[0], len(positions)) for c in corners]
                face_positions = [positions[i] for i in position_indices]
                face_uvs = None
                if all(len(c) > 1 and c[1] for c in corners):
                    face_uvs = [uvs[_resolve_index(c[1], len(uvs))] for c in corners]
                face_normals = None
                if all(len(c) > 2 and c[2] for c in corners):
                    face_normals = [normals[_resolve_index(c[2], len(normals))] for c in corners]
                face_colors = [colors[i] for i in position_indices]
                if current is None:
                    current = ObjObject(os.path.splitext(os.path.basename(path))[0])
                    objects.append(current)
                current.faces.append(
                    ObjFace(
                        face_positions,
                        face_uvs,
                        material,
                        position_indices,
                        face_normals,
                        face_colors if all(c is not None for c in face_colors) else None,
                    )
                )
    materials = {}
    for library in material_libraries:
        library_path = os.path.join(os.path.dirname(path), library)
        if os.path.isfile(library_path):
            materials.update(read_mtl(library_path))
    return [o for o in objects if o.faces], materials


def read_mtl(path: str) -> Dict[str, ObjMaterial]:
    materials = {}
    material = None
    with open(path, encoding='utf-8', errors='replace') as f:
        for line in f:
            parts = line.split('#', 1)[0].split()
            if not parts:
                continue
            keyword, args = parts[0], parts[1:]
            if keyword == 'newmtl':
                material = ObjMaterial(' '.join(args))
                materials[material.name] = material
            elif material is None:
                continue
            elif keyword == 'Kd' and len(args) >= 3:
                material.diffuse = (float(args[0]), float(args[1]), float(args[2]))
            elif keyword == 'map_Kd' and args:
                # options (-s 1 1 1, -bm 0.5...) come before the file name, which can have spaces
                texture = line.split('#', 1)[0].strip()[len('map_Kd') :].strip()
                tokens = texture.split(' ')
                while tokens and tokens[0].startswith('-'):
                    option = tokens.pop(0)
                    arg_count = {'-s': 3, '-o': 3, '-t': 3, '-mm': 2}.get(option, 1)
                    tokens = tokens[arg_count:]
                texture = ' '.join(tokens)
                if texture:
                    material.texture_path = os.path.normpath(os.path.join(os.path.dirname(path), texture))
    return materials


def _close(a, b, tolerance: float) -> bool:
    return all(abs(x - y) <= tolerance for x, y in zip(a, b))


class ObjMesh:
    """OBJ objects as one mesh (an import's): its vertices (the `v` its faces use, in file order), the faces on them,
    per corner the texture coordinates (OBJ's, V up), normal and colour (`v` colours), per face its `usemtl` (a 3D
    editor's `.001` of a copied material aside)"""

    def __init__(self, objects: List[ObjObject]):
        used = sorted({i for o in objects for f in o.faces for i in f.position_indices})
        local = {g: k for k, g in enumerate(used)}
        self.positions: List[Optional[Tuple[float, float, float]]] = [None] * len(used)
        self.faces: List[Tuple[int, ...]] = []
        self.uvs: List[Optional[list]] = []
        self.normals: List[Optional[list]] = []
        self.colors: List[Optional[list]] = []
        self.materials: List[Optional[str]] = []
        for o in objects:
            for f in o.faces:
                corners = tuple(local[g] for g in f.position_indices)
                for k, position in zip(corners, f.vertices):
                    self.positions[k] = position
                self.faces.append(corners)
                self.uvs.append(f.uvs)
                self.normals.append(f.normals)
                self.colors.append(f.colors)
                self.materials.append(re.sub(r'\.\d{3}$', '', f.material) if f.material else f.material)

    @property
    def num_corners(self) -> int:
        return sum(len(f) for f in self.faces)

    def vertex_values(self, values: List[Optional[list]], tolerance: float) -> Optional[List[Optional[tuple]]]:
        """The value (texture coordinates, normal or colour) of each vertex from its corners' (`values`: per face, None
        for none); None when the corners of a vertex differ"""
        result: List[Optional[tuple]] = [None] * len(self.positions)
        seen = [False] * len(self.positions)
        for face, face_values in zip(self.faces, values):
            for k, vertex in enumerate(face):
                value = face_values[k] if face_values is not None else None
                if not seen[vertex]:
                    seen[vertex] = True
                    result[vertex] = value
                elif (value is None) != (result[vertex] is None) or (
                    value is not None and not _close(value, result[vertex], tolerance)
                ):
                    return None
        return result
