"""The NFS Hot Pursuit 2 PC track viewer's meshes (`Nfs6AiPathsSerializer.serialize_chunks`), drawn by
`Nfs6TrackMapEntity` (nfs-three-lib) as NFSHP2.exe draws a level: a compartment "compNN.o" per chunk, the location's
sky ("skyg.o" of "persist.viv") and its persistent model ("trackg.o"), each render method a part with every texture
and texture coordinate set its microcode reads (the shaders of `EAGL/eaglrm.o`), its vertex colours as stored and its
state group and place in the model's draw list (`EaglMesh.group`, `draw_order`), and the fog of the compartment's
node of the level's "drvpath.ini".

What NFSHP2.exe does (the microcodes' technique 0, ps.1.1, read by EaglEtt_ReadObject 0x5688f0; decompiled functions
and the shader listings in nfs-web `decomp/nfs6/port-work/track-look/`):
- every microcode multiplies its textures by the vertex colour (no doubling): NamedTexture, Mirror (its slot 0),
  ScrollTexture (the coordinates moved by `scroll` x the race seconds) one texture, NamedGouraud the colour alone;
  ShadowTexture / TwoShadows the textures' product (the first ones shadow maps of their own coordinates);
  BlendedOverlay the second texture blended into the first by the third's alpha (a mask), BlendedWithShadow the
  same of the second and third by the fourth's alpha, x the first (a shadow map);
- the compartments' states ("State::opaque::State"... of every model, GifState_Apply 0x5538e0) blend SRCALPHA /
  INVSRCALPHA, alpha test GREATER 16, z test LESSEQUAL with z writes, no culling; the multi-texture microcodes set
  their own: no alpha test, ONE / ZERO (opaque);
- the fog: the vertex shaders' 2^-(c16.w x the eye depth), c16.w = density x 1.2011224 (fog mode 2, 0x567bed), the
  density FogDensity x 0.01 (at most 1) of the camera's node (Nfs6Fog_Apply 0x436640 with the node's
  `[effectsN]`, 0x43a780), the sky's SunFogSkyDensity x SunFogDensity x 0.04, the pixel blended towards the colour.
"""

import json
from typing import Dict, List, Optional, Sequence, Tuple

from library.utils import path_join

# the format of the files; bump when it changes
NFS6_TRACK_MESH_FORMAT = 1


class MeshBuffers:
    """The vertex attributes and triangles of a "<key>.bin": little endian arrays one after another, `buffers`
    attribute -> [byte offset, components] (the GUI's `Nfs6TrackMapEntity`)"""

    def __init__(self):
        self.arrays: List[bytes] = []
        self.buffers: Dict[str, list] = {}
        self.size = 0

    def add(self, name: Optional[str], array, components: int) -> int:
        """`array` appended, under `name` in `buffers` (None: not an attribute); its byte offset"""
        at = self.size
        raw = array.tobytes()
        self.arrays.append(raw)
        self.size += len(raw)
        if name:
            self.buffers[name] = [at, components]
        return at

    def add_uvs(self, name: Optional[str], uvs) -> int:
        """Texture coordinates float32 x 2 with V from the bottom, as an OBJ's"""
        import numpy as np

        uvs = np.asarray(uvs, dtype='<f4').reshape(-1, 2).copy()
        uvs[:, 1] = 1 - uvs[:, 1]
        return self.add(name, uvs, 2)

    def add_triangles(self, triangles, vertices: int) -> Optional[list]:
        """A part's triangles (uint32 x 3; those of a vertex past `vertices` left out): its `indices` [byte offset,
        count], None without one"""
        import numpy as np

        indices = np.asarray(triangles, dtype='<u4').reshape(-1, 3)
        indices = indices[(indices < vertices).all(axis=1)]
        return [self.add(None, indices, 1), int(indices.size)] if len(indices) else None

    def write(self, folder: str, key: str, info: dict) -> List[str]:
        """ "<key>.bin" of the arrays and "<key>.json" of `info` (its `buffers` these), both written at once"""
        import os
        from serializers.blackbox_world import _write_atomically, write_json_atomically

        os.makedirs(folder, exist_ok=True)
        bin_path = path_join(folder, f'{key}.bin')

        def write(temporary: str):
            with open(temporary, 'wb') as f:
                f.write(b''.join(self.arrays))

        _write_atomically(bin_path, write)
        return [bin_path, write_json_atomically(path_join(folder, f'{key}.json'), info)]


# what NFSHP2.exe reads for a missing fog key of `[effectsN]` (0x4389b0)
_FOG_DEFAULTS = {
    'SunFogDensity': 0.07,
    'SunFogSkyDensity': 0.004,
    'SunFogColorR': 133,
    'SunFogColorG': 131,
    'SunFogColorB': 123,
}


def _to_viewer(vertices) -> 'np.ndarray':
    """Positions in the export's axes: `eagl_to_export` of the columns"""
    import numpy as np

    from resources.eac.geometries.nfs6 import eagl_to_export

    v = np.asarray(vertices, dtype='<f4').reshape(-1, 3)
    return np.ascontiguousarray(np.stack(eagl_to_export(v.T), axis=1))


def nfs6_node_fog(drvpath: Optional[dict], node: int) -> dict:
    """The fog of a node of a level's "drvpath.ini" (`Nfs6DrvPathIni` data): its `[effects<node>]` Sun* keys (the base
    fog is read but never drawn: 0x43a780 passes the sun's), the game's defaults for missing ones: `density` and
    `sky_density` as stored, `color` [r, g, b] 0..255"""
    section = next(
        (
            e
            for e in (drvpath or {}).get('effects') or []
            if (e.get('section') or '').lower() == f'effects{node}'.lower()
        ),
        {},
    )
    value = {k: section.get(k) if section.get(k) is not None else default for k, default in _FOG_DEFAULTS.items()}
    return {
        'density': float(value['SunFogDensity']),
        'sky_density': float(value['SunFogSkyDensity']),
        'color': [int(value[f'SunFogColor{c}']) & 0xFF for c in 'RGB'],
    }


def nfs6_compartment_fogs(drvpath: Optional[dict]) -> Dict[int, dict]:
    """The fog of each compartment of a level's chain: its first node's (`nfs6_node_fog`)"""
    fogs = {}
    for node, entry in enumerate((drvpath or {}).get('nodes') or []):
        compartment = entry.get('compartmentId')
        if compartment is not None and compartment not in fogs:
            fogs[compartment] = nfs6_node_fog(drvpath, node)
    return fogs


def nfs6_mesh_textures(meshes) -> set:
    """Every texture (FSH alias) the meshes' render methods read"""
    return {t for m in meshes for t in m.textures if t}


def write_nfs6_meshes(
    folder: str,
    key: str,
    meshes,
    texture_names: Dict[str, str],
    info: dict,
    name_prefix: str = '',
) -> List[str]:
    """ "<key>.bin" + "<key>.json" of EAGL meshes (`EaglMesh`), positions in the model's coordinates (a compartment's:
    the world's) in the export's axes (`_to_viewer`), triangles in the export's corner order (`eagl_export_triangle`).
    Each render method with triangles is a part: `name`, `shader` (the microcode), `group` and `order` (its state group
    and place in the model's draw list), `vertices`, `buffers` (attribute -> [byte offset, components] of the ".bin":
    `position` float32, `color` uint8 RGBA as stored, `uv<i>` float32 the coordinates of texture i, V from the bottom
    as an OBJ's), `indices` ([byte offset, count] of uint32 triangles), `textures` (the file name of each texture in
    "textures/", null for one not exported), `scroll` (a ScrollTexture's coordinates per second, V from the bottom).
    The JSON has `format_version`, `box` (the least and most x, y, z of the positions) and `info`'s keys"""
    import numpy as np

    from resources.eac.geometries.nfs6 import eagl_export_triangle

    buffers = MeshBuffers()
    parts = []
    low, high = None, None
    for i, mesh in enumerate(meshes):
        if not mesh.triangles or not mesh.vertices:
            continue
        positions = _to_viewer(mesh.vertices)
        low = positions.min(axis=0) if low is None else np.minimum(low, positions.min(axis=0))
        high = positions.max(axis=0) if high is None else np.maximum(high, positions.max(axis=0))
        count = len(positions)
        part_buffers = {'position': [buffers.add(None, positions, 3), 3]}
        if mesh.colors:
            rgba = np.asarray(mesh.colors, dtype='>u4').view('u1').reshape(-1, 4)
            part_buffers['color'] = [buffers.add(None, np.ascontiguousarray(rgba), 4), 4]
        textures = mesh.textures
        for t in range(len(textures)):
            # texture t reads the coordinate set n - 1 - t (the vertex shaders' oT of each stage)
            uv_set = max(0, min(len(mesh.uv_sets) - 1, len(textures) - 1 - t))
            uvs = mesh.uv_sets[uv_set] if mesh.uv_sets else [(0.0, 0.0)] * count
            part_buffers[f'uv{t}'] = [buffers.add_uvs(None, uvs), 2]
        indices = buffers.add_triangles([eagl_export_triangle(t) for t in mesh.triangles], count)
        if indices is None:
            continue
        part = {
            'name': f'{name_prefix}{i}',
            'shader': mesh.shader,
            'group': mesh.group,
            'order': mesh.draw_order if mesh.draw_order is not None else i,
            'vertices': count,
            'buffers': part_buffers,
            'indices': indices,
            'textures': [texture_names.get(t) for t in textures],
        }
        if mesh.scroll is not None:
            part['scroll'] = [float(mesh.scroll[0]), -float(mesh.scroll[1])]
        parts.append(part)
    box = [float(x) for x in (*low, *high)] if low is not None else None
    return buffers.write(folder, key, {'format_version': NFS6_TRACK_MESH_FORMAT, 'box': box, **info, 'parts': parts})


def nfs6_persist_models(persist: Optional[str]) -> Dict[str, Tuple[str, list, Optional[tuple]]]:
    """The models of a location's "persist.viv" (the path `persist`, `NFS6_TRACK_PERSIST`): "sky" (skyg.o, drawn around the camera 12.4 below the eye,
    Nfs6Persist_DrawSkyAndTrack 0x4387d0) and "persistent" (trackg.o, drawn after it wherever the camera is): their
    resource id, meshes and texture archive (`find_eagl_texture_archive`), those the folder has"""
    import traceback
    from library import require_resource
    from library.utils.id import path_to_name
    from resources.eac.geometries.nfs6 import read_eagl_meshes
    from serializers.geometries import _find_bigf_child, find_eagl_texture_archive

    if not persist:
        return {}
    models = {}
    for key, alias in (('sky', 'skyg.o'), ('persistent', 'trackg.o')):
        try:
            model_id = _find_bigf_child(path_to_name(persist), alias)
            if model_id is None:
                continue
            (model_id, _, model_data), _ = require_resource(model_id)
            models[key] = (model_id, read_eagl_meshes(model_data), find_eagl_texture_archive(model_id))
        except Exception:
            traceback.print_exc()
    return models


def nfs6_model_files(folder: str, models: Dict[str, Tuple[str, list, Optional[tuple]]]) -> List[str]:
    """The persist.viv models (`nfs6_persist_models`) as "<key>.bin" / ".json" (`write_nfs6_meshes`) with their textures
    ("textures/", sky.fsh's prefixed "s", track.fsh's "t")"""
    from serializers.geometries import export_fsh_textures

    files = []
    for key, (model_id, meshes, archive) in models.items():
        prefix = 's' if key == 'sky' else 't'
        names, _ = export_fsh_textures(archive, nfs6_mesh_textures(meshes), folder, prefix)
        files += write_nfs6_meshes(folder, key, meshes, names, {}, f'{key}_')
        files += [path_join(folder, f'textures/{name}.png') for name in names.values()]
    return files


def write_nfs6_chunk_extra(folder: str, key: str, dummies: Sequence[dict]) -> Optional[str]:
    """ "<key>_extra.json" of a chunk's props (the dummies of `_nfs6_prop_dummy`), as the OBJ chunks' extra JSON; None
    without props"""
    if not dummies:
        return None
    file_path = path_join(folder, f'{key}_extra.json')
    with open(file_path, 'w') as f:
        json.dump({'dummies': list(dummies), 'curves': []}, f)
    return file_path
