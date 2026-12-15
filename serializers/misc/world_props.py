"""The props of a world export (the Black Box worlds of serializers/blackbox_world.py, NFS Hot Pursuit 2 PS2's tracks of
serializers/misc/nfs6_ps2_world.py, the bundles of models): every mesh once, in its own coordinates, as
"props/<name>/geometry.obj" + "material.mtl" + "model.json", placed by the dummies of the sections. The OBJ has the
positions, the vertex colours (RGB / 255 as stored, 4 decimals: three.js OBJLoader and Blender read them as sRGB), the
texture coordinates (V from the bottom), the normals and an object per part ("p<part>", its texture's material);
"model.json" what an OBJ can't hold: the parts' shading, the vertex alpha, the second texture coordinates."""

import json
import re
from typing import Callable, Dict, List, Optional

from library.utils import path_join

# the format of a prop's files; bump when it changes
WORLD_PROP_FORMAT_VERSION = 1
# the folder of the props in an export, of the textures they draw (their MTL's paths go up from a prop's folder)
PROPS_FOLDER = 'props'
TEXTURES_FOLDER = 'textures'
# the material of a part without a texture
UNTEXTURED = 'untextured'


def prop_folder_name(name: str) -> str:
    """A mesh name made a folder name: characters other than letters, digits, "_", "-" and "." made "_" """
    return re.sub(r'[^A-Za-z0-9_.-]', '_', name or '').strip('.') or 'mesh'


def prop_names(names: Dict[str, str]) -> Dict[str, str]:
    """The folder names of meshes (key -> mesh name): the mesh's name (`prop_folder_name`), "<name>__<key>" for each of
    several meshes of one name (copies of a mesh in two packs, two meshes named alike)"""
    folders = {key: prop_folder_name(name) for key, name in names.items()}
    count: Dict[str, int] = {}
    for folder in folders.values():
        count[folder.lower()] = count.get(folder.lower(), 0) + 1
    return {key: folder if count[folder.lower()] == 1 else f'{folder}__{key}' for key, folder in folders.items()}


def _rows(prefix: str, values, decimals: int) -> List[str]:
    import numpy as np

    rows = np.round(np.asarray(values, dtype=np.float64), decimals).tolist()
    return [f'{prefix} ' + ' '.join(map(str, row)) for row in rows]


def prop_obj(positions, uvs, parts: List[dict], normals=None, colors=None) -> str:
    """The OBJ of a prop: `positions` (n, 3), `uvs` (n, 2, V from the top as the games store them), `normals` (n, 3) or
    None, `colors` (n, 4) uint8 RGBA or None (the RGB written), `parts` with `object`, `material` and `triangles` (m, 3)
    of vertex indexes; every vertex shared by the parts (an OBJ's indices are the file's)"""
    import numpy as np

    positions = np.asarray(positions, dtype=np.float64).reshape(-1, 3)
    lines = ['mtllib material.mtl']
    if colors is not None:
        rgb = np.asarray(colors, dtype=np.float64).reshape(-1, 4)[:, :3] / 255
        lines += _rows('v', np.hstack([positions, rgb]), 4)
    else:
        lines += _rows('v', positions, 4)
    flipped = np.asarray(uvs, dtype=np.float64).reshape(-1, 2).copy()
    flipped[:, 1] = 1 - flipped[:, 1]
    lines += _rows('vt', flipped, 5)
    if normals is not None:
        lines += _rows('vn', normals, 4)
    corner = '{0}/{0}/{0}' if normals is not None else '{0}/{0}'
    for part in parts:
        lines += [f'o {part["object"]}', f'usemtl {part["material"]}']
        for triangle in np.asarray(part['triangles'], dtype=np.int64).reshape(-1, 3).tolist():
            lines.append('f ' + ' '.join(corner.format(i + 1) for i in triangle))
    return '\n'.join(lines) + '\n'


def prop_mtl(materials: List[str], texture_path: Callable[[str], str], exists: Callable[[str], bool] = None) -> str:
    """The MTL of a prop: a textured material per name of `materials` (`texture_path` of it), white without a texture:
    "untextured", or one whose image `exists` says is not there (an NFSU race's own texture: in the race's export)"""
    from serializers.common.three_d.scenes import MTL_ENTRY_TEMPLATE

    text = ''
    for material in sorted(set(materials)):
        if material == UNTEXTURED or (exists is not None and not exists(texture_path(material))):
            text += (
                f'\n\nnewmtl {material}\nKa 1.000000 1.000000 1.000000\nKd 1.000000 1.000000 1.000000\n'
                'Ks 0.000000 0.000000 0.000000\nillum 1\nNs 0.000000'
            )
        else:
            text += MTL_ENTRY_TEMPLATE.substitute({'texture_name': material, 'texture_path': texture_path(material)})
    return text.lstrip('\n') + '\n'


def vertex_alpha(colors) -> Optional[object]:
    """The alpha of the vertex colours for "model.json": None when every one is 255 (or no colours), one value when
    they are all alike, else a value per vertex"""
    import numpy as np

    if colors is None:
        return None
    alpha = np.asarray(colors, dtype=np.uint8).reshape(-1, 4)[:, 3]
    if not len(alpha) or (alpha == 255).all():
        return None
    return int(alpha[0]) if (alpha == alpha[0]).all() else alpha.tolist()


def write_prop(
    path: str,
    name: str,
    info: dict,
    positions,
    uvs,
    parts: List[dict],
    normals=None,
    colors=None,
    uv1=None,
    texture_path: Callable[[str], str] = lambda texture: f'../../{TEXTURES_FOLDER}/{texture}.png',
) -> List[str]:
    """ "props/<name>/" of an export at `path`: "geometry.obj" (`prop_obj`), "material.mtl" (`prop_mtl`) and
    "model.json": `info` (the mesh's name, game...), `format_version`, `vertices`, `parts` (each part's `object`,
    `texture` and shading: its keys but `triangles`), `vertex_alpha` (`vertex_alpha`), `uv1` (second texture
    coordinates, V from the bottom). A part's `texture` None is drawn untextured. Each file written at once (the GUI never
    reads one half written)"""
    import os
    import numpy as np
    from serializers.blackbox_world import _write_atomically, write_json_atomically

    folder = path_join(path, PROPS_FOLDER, name)
    os.makedirs(folder, exist_ok=True)
    obj_parts = [{**part, 'material': part.get('texture') or UNTEXTURED} for part in parts]
    count = len(np.asarray(positions).reshape(-1, 3))
    model = {
        'format_version': WORLD_PROP_FORMAT_VERSION,
        **info,
        'vertices': count,
        'parts': [{k: v for k, v in part.items() if k != 'triangles'} for part in parts],
    }
    alpha = vertex_alpha(colors)
    if alpha is not None:
        model['vertex_alpha'] = alpha
    if uv1 is not None:
        flipped = np.asarray(uv1, dtype=np.float64).reshape(-1, 2).copy()
        flipped[:, 1] = 1 - flipped[:, 1]
        model['uv1'] = np.round(flipped, 5).ravel().tolist()

    def text(value: str):
        def write(temporary: str):
            with open(temporary, 'w') as f:
                f.write(value)

        return write

    files = [
        _write_atomically(
            path_join(folder, 'geometry.obj'), text(prop_obj(positions, uvs, obj_parts, normals, colors))
        ),
        _write_atomically(
            path_join(folder, 'material.mtl'),
            text(
                prop_mtl(
                    [p['material'] for p in obj_parts],
                    texture_path,
                    lambda relative: os.path.isfile(os.path.normpath(path_join(folder, relative))),
                )
            ),
        ),
        write_json_atomically(path_join(folder, 'model.json'), model),
    ]
    return files


def prop_written(path: str, name: str) -> bool:
    """Whether the files of a prop are all there"""
    import os

    folder = path_join(path, PROPS_FOLDER, name)
    return all(os.path.isfile(path_join(folder, x)) for x in ('geometry.obj', 'material.mtl', 'model.json'))


def read_prop_obj(file_path: str):
    """The OBJ of a prop as `prop_obj` writes it: (positions (n, 3), colours (n, 3) or None, uvs (n, 2), normals (n, 3)
    or None, parts: (object, material, triangles (m, 3) of 0-based vertex indexes))"""
    import numpy as np

    positions, colors, uvs, normals, parts = [], [], [], [], []
    with open(file_path) as f:
        for line in f:
            values = line.split()
            if not values:
                continue
            keyword = values[0]
            if keyword == 'v':
                positions.append(values[1:4])
                if len(values) >= 7:
                    colors.append(values[4:7])
            elif keyword == 'vt':
                uvs.append(values[1:3])
            elif keyword == 'vn':
                normals.append(values[1:4])
            elif keyword == 'o':
                parts.append([values[1], None, []])
            elif keyword == 'usemtl' and parts:
                parts[-1][1] = values[1]
            elif keyword == 'f' and parts:
                parts[-1][2].append([int(corner.split('/')[0]) - 1 for corner in values[1:4]])
    as_array = lambda rows, width: np.asarray(rows, dtype=np.float64).reshape(-1, width)
    return (
        as_array(positions, 3),
        as_array(colors, 3) if colors and len(colors) == len(positions) else None,
        as_array(uvs, 2),
        as_array(normals, 3) if normals and len(normals) == len(positions) else None,
        [(name, material, np.asarray(triangles, dtype=np.int64).reshape(-1, 3)) for name, material, triangles in parts],
    )


def write_placed_props_obj(path: str, sections: List[dict]) -> List[str]:
    """ "map.obj" + "map.mtl" of an export at `path` with its props written: every dummy of the `sections` (their
    JSONs) with its first prop (the full detail one, else the first slot with one) placed in the world (world = v.x row0
    + v.y row1 + v.z row2 + the section's position + the dummy's), an object "<section>_<i>_<prop>_<part>" per part of
    it, the textures of "textures/". For an editor that reads one model of the world (Blender)"""
    import numpy as np

    cache = {}
    map_path, mtl_path = path_join(path, 'map.obj'), path_join(path, 'map.mtl')
    materials = set()
    offset = 0
    with open(map_path, 'w') as f:
        f.write('mtllib map.mtl\n')
        for section in sections:
            origin = np.asarray(section['position'], dtype=np.float64)
            for i, dummy in enumerate(section['objects']):
                name = next((x for x in dummy['props'] if x), None)
                if name is None:
                    continue
                if name not in cache:
                    file_path = path_join(path, PROPS_FOLDER, name, 'geometry.obj')
                    cache[name] = read_prop_obj(file_path) if prop_written(path, name) else None
                prop = cache[name]
                if prop is None or not len(prop[0]):
                    continue
                positions, colors, uvs, normals, parts = prop
                rows = np.asarray(dummy['matrix'], dtype=np.float64).reshape(3, 3)
                placed = positions @ rows + origin + np.asarray(dummy['position'], dtype=np.float64)
                lines = _rows('v', np.hstack([placed, colors]) if colors is not None else placed, 4)
                lines += _rows('vt', uvs, 5)
                if normals is not None:
                    turned = normals @ rows
                    length = np.linalg.norm(turned, axis=1, keepdims=True)
                    lines += _rows('vn', turned / np.where(length > 0, length, 1), 4)
                corner = '{0}/{0}/{0}' if normals is not None else '{0}/{0}'
                for part_name, material, triangles in parts:
                    lines += [f'o {section["name"].replace(" ", "_")}_{i}_{name}_{part_name}', f'usemtl {material}']
                    materials.add(material)
                    lines += [
                        'f ' + ' '.join(corner.format(v + offset + 1) for v in triangle)
                        for triangle in triangles.tolist()
                    ]
                f.write('\n'.join(lines) + '\n')
                offset += len(positions)
    with open(mtl_path, 'w') as f:
        f.write(prop_mtl(sorted(x for x in materials if x), lambda texture: f'{TEXTURES_FOLDER}/{texture}.png'))
    return [map_path, mtl_path]
