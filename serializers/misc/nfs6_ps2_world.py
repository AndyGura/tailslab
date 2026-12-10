"""The NFS Hot Pursuit 2 (PS2) track viewer's export in the format of the Black Box worlds (serializers/blackbox_world.py),
drawn by `BlackBoxWorldMapEntity` (nfs-three-lib) as SLUS_203.62 draws the sceneries: a file per chunk (a scenery of the
track bundle: the objects it places), a file per mesh written when an object first draws it, textures by name hash.
"world_layout.json" has the visible zones (chunk 0x34106, `Nfs6Ps2VisibleZones`) the viewer loads the chunks by
(GrandSceneryCullInfo::WhatSectionsShouldWeDraw 0x150950); each object draws the level of detail of its projected size
(`min_pixel_sizes`), a facade turned towards the camera (ScenerySectionHeader::DrawAScenery 0x14fe18,
CreateFacadeMatrix 0x14fda8); each mesh part is drawn with its texture's GS settings (`nfs6_ps2_part_shading`)."""

import json
import os
from typing import Dict, List, Optional, Tuple

# the game of the export's files (`BlackBoxWorldGame` of nfs-three-lib)
NFS6_PS2_WORLD_GAME = 'nfs6_ps2'
# the format of the files; bump when it changes
NFS6_PS2_WORLD_FORMAT_VERSION = 1
# the sections drawn wherever the camera is, with its zone's (WhatSectionsShouldWeDraw: the loaded ones of 90..99)
NFS6_PS2_ALWAYS_SECTIONS = range(90, 100)
# the meshes drawn as the sky ("spherical.png"), not in the chunks
SKY_MESH_PREFIXES = ('SKYDOME',)
# GS ALPHA of a texture (`Nfs6Ps2TextureInfo.alpha_blend`) -> how NFSU's world effects blend (`NfsuObjectShading`)
_BLENDS = {0x0A: 'none', 0x44: 'alpha', 0x48: 'additive'}


def nfs6_ps2_visible_zones(bundle_data: dict) -> List[dict]:
    """The visible zones of a track bundle (chunk 0x34106): `number`, `sections` (the section numbers of its list, the
    negative ones left out), `points` ([x, y] of its polygon)"""
    zones = []
    for chunk in bundle_data.get('chunks', []):
        data = chunk['data']
        if not (isinstance(data, dict) and data.get('chunk_id') == 0x34106):
            continue
        for zone in data['zones']:
            zones.append(
                {
                    'number': zone['number'],
                    'sections': [s for s in zone['sections'][: zone['num_sections']] if s >= 0],
                    'points': [[float(p['x']), float(p['y'])] for p in zone['points'][: zone['num_points']]],
                }
            )
    return zones


def drawn_slot_meshes(world, info: Optional[dict]) -> list:
    """The mesh of each of the 3 slots of a scenery definition (`Nfs6Ps2SceneryInfo`), None for none: no mesh id, a
    mesh not in the world, an empty one or the sky dome (`SKY_MESH_PREFIXES`: the viewer's sky). The shadows (SHD_*,
    SHADOW*) are drawn: the game draws every instance with a mesh"""
    slots = []
    for mesh_id in info['mesh_ids'] if info else [0, 0, 0]:
        mesh = world.meshes.get(mesh_id) if mesh_id else None
        if mesh is not None and (not len(mesh.vertices) or mesh.name.upper().startswith(SKY_MESH_PREFIXES)):
            mesh = None
        slots.append(mesh)
    return slots


def _drawn_instances(world, infos: list, instances: list):
    """(instance index, instance, definition, slot meshes) of the instances drawing a mesh"""
    for i, instance in enumerate(instances):
        info = infos[instance['info_index']] if instance['info_index'] < len(infos) else None
        slots = drawn_slot_meshes(world, info)
        if any(m is not None for m in slots):
            yield i, instance, info, slots


def nfs6_ps2_world_chunks(world) -> Tuple[List[int], List[List[float]]]:
    """The chunks of the viewer's export: the sceneries with an instance drawing a mesh (their indexes in
    `world.sceneries`), and the centre of each (world axes, z up): of the boxes of those instances"""
    sceneries, pivots = [], []
    for k, (_, infos, instances) in enumerate(world.sceneries):
        boxes = [
            [instance[corner][axis] for corner in ('bounding_box_min', 'bounding_box_max') for axis in 'xyz']
            for _, instance, _, _ in _drawn_instances(world, infos, instances)
        ]
        if not boxes:
            continue
        sceneries.append(k)
        pivots.append(
            [(min(b[a] for b in boxes) + max(b[a + 3] for b in boxes)) / 2 for a in range(3)],
        )
    return sceneries, pivots


def mesh_key(mesh) -> str:
    """The key of a mesh in the export ("meshes/<key>.json"): its mesh id"""
    return f'{mesh.mesh_id:08x}'


def nfs6_ps2_world_layout(world, sceneries: List[int], pivots: List[List[float]], zones: List[dict]) -> dict:
    """ "world_layout.json": the Black Box worlds' layout (`BlackBoxWorldSerializer`; `chunks`: per chunk `name`
    "Section <n>", `number` (its section number), `section` (its index in the bundle's sceneries), `position`, `objects`;
    none of them drivable, without visible lists or boundaries) and the visible zones of the game: `zones` (`number`,
    `boundary` [x, y] points, `visible`: the chunks of the sections of its list), `always` (the chunks of the sections
    90..99, drawn in every zone) and `outside` (the chunks of the sections below 100, drawn with the camera in no
    zone)"""
    chunks_of_number: Dict[int, List[int]] = {}
    chunks = []
    for k, (scenery, pivot) in enumerate(zip(sceneries, pivots)):
        number, infos, instances = world.sceneries[scenery]
        chunks_of_number.setdefault(number, []).append(k)
        chunks.append(
            {
                'name': f'Section {number}',
                'number': number,
                'section': scenery,
                'holder': None,
                'position': [round(float(x), 3) for x in pivot],
                'drivable': False,
                'objects': sum(1 for _ in _drawn_instances(world, infos, instances)),
                'visible': [],
                'boundary': None,
            }
        )
    return {
        'format_version': NFS6_PS2_WORLD_FORMAT_VERSION,
        'game': NFS6_PS2_WORLD_GAME,
        'chunks': chunks,
        'always': [k for n in NFS6_PS2_ALWAYS_SECTIONS for k in chunks_of_number.get(n, [])],
        'outside': sorted(k for n, ks in chunks_of_number.items() if n < 100 for k in ks),
        'zones': [
            {
                'number': zone['number'],
                'boundary': [[round(x, 3), round(y, 3)] for x, y in zone['points']],
                'visible': [k for n in dict.fromkeys(zone['sections']) for k in chunks_of_number.get(n, [])],
            }
            for zone in zones
            if len(zone['points']) >= 3
        ],
    }


def nfs6_ps2_section_json(world, scenery: int, pivot: List[float]) -> dict:
    """ "section_<k>.json" of a chunk (`BlackBoxWorldSerializer`'s): its objects, each with `meshes` (the keys of its
    definition's 3 slots, null for none), `matrix` (the rows of the instance rotation), `position` and `center` (the
    instance position, relative to the chunk's), `box` (its bounding box, relative), `radius`, `flags`, `pixels`
    (`min_pixel_sizes`) and `facades` (per slot 1: turned towards the camera)"""
    number, infos, instances = world.sceneries[scenery]
    meshes = {}
    objects = []
    for i, instance, info, slots in _drawn_instances(world, infos, instances):
        for mesh in slots:
            if mesh is not None and mesh_key(mesh) not in meshes:
                meshes[mesh_key(mesh)] = {
                    'name': mesh.name,
                    'triangles': int(sum(len(t) for _, t in mesh.parts)),
                    'density': 0,
                }
        position = [round(float(instance['position'][axis]) - pivot[a], 4) for a, axis in enumerate('xyz')]
        objects.append(
            {
                'id': f'{scenery}/{i}',
                'name': next(m.name for m in slots if m is not None),
                'meshes': [mesh_key(m) if m is not None else None for m in slots],
                'matrix': [round(float(v), 6) for v in instance['rotation']],
                'position': position,
                'center': position,
                'box': [
                    round(instance[corner][axis] - pivot[a], 3)
                    for corner in ('bounding_box_min', 'bounding_box_max')
                    for a, axis in enumerate('xyz')
                ],
                'radius': float(info['radius']),
                'flags': instance['flags'],
                'pixels': list(info['min_pixel_sizes']),
                'facades': [1 if x else 0 for x in info['facades']],
            }
        )
    return {
        'format_version': NFS6_PS2_WORLD_FORMAT_VERSION,
        'name': f'Section {number}',
        'number': number,
        'position': [round(float(x), 4) for x in pivot],
        'meshes': meshes,
        'objects': objects,
    }


def nfs6_ps2_texture_name(world, texture_id: Optional[int]) -> Optional[str]:
    """The exported name of a texture ("textures/<name hash:08x>.png"), None when no texture pack read holds it"""
    return f'{texture_id:08x}' if texture_id is not None and texture_id in world.textures else None


def nfs6_ps2_part_shading(world, texture_id: Optional[int]) -> dict:
    """How SLUS_203.62 draws a mesh part of a scenery with its texture (`Nfs6Ps2TextureInfo`), as NFSU's world effects
    (`NfsuObjectShading` of nfs-three-lib, game "nfs6_ps2": texel x vertex colour / 128, the alpha too): `alpha_test`
    (texels of alpha below 0x30 not drawn), `blend` (GS ALPHA 0x0a none, 0x44 alpha, 0x48 additive), `clamp` (the
    texture clamped in u / v, else repeated), `render_order` 1 for a texture drawn after the others, sorted by depth
    (`drawn_late`, Solid_DrawGroups 0x10dd58), `animation` (`fps` and the exported textures of its frames, null for a
    frame no pack holds)"""
    from serializers.bitmaps import nfs6_ps2_texture_settings

    texture = world.textures.get(texture_id) if texture_id is not None else None
    if texture is None:
        return {'effect': 'world', 'alpha_test': False, 'blend': 'none'}
    info = texture[0]
    settings = nfs6_ps2_texture_settings(info)
    shading = {
        'effect': 'world',
        'alpha_test': settings['alpha_test'],
        'blend': _BLENDS.get(settings['alpha_blend'], 'none'),
        'clamp': [not settings['repeat'][0], not settings['repeat'][1]],
    }
    if info['drawn_late']:
        shading['render_order'] = 1
    if texture_id in world.animations:
        fps, frames = world.animations[texture_id]
        shading['animation'] = {'fps': fps, 'frames': [nfs6_ps2_texture_name(world, x) for x in frames]}
    return shading


def write_nfs6_ps2_meshes(world, path: str, keys: List[str]) -> List[str]:
    """ "meshes/<key>.bin" + ".json" of the meshes `keys` (`BlackBoxWorldSerializer._write_mesh`'s files): the vertices
    in the mesh's own coordinates (positions float32 x 3, texture coordinates float32 x 2 with V from the bottom,
    colours uint8 RGBA as stored: 0x80 the GS's 1.0), then the triangles of each part (uint32 x 3); the JSON `name`,
    `mesh_id`, `triangles`, `density`, `game`, `vertices`, `buffers`, `parts` (`object` "p<part>", `indices`, `texture`
    and `nfs6_ps2_part_shading`). Written when missing: a mesh changes with the world, whose change drops them"""
    import numpy as np
    from library.utils import path_join
    from library.utils.colors import rgba_channels

    folder = path_join(path, 'meshes')
    os.makedirs(folder, exist_ok=True)
    files = []
    for key in dict.fromkeys(keys):
        try:
            mesh = world.meshes.get(int(key, 16))
        except ValueError:
            mesh = None
        if mesh is None:
            continue
        bin_path, json_path = path_join(folder, f'{key}.bin'), path_join(folder, f'{key}.json')
        if os.path.isfile(bin_path) and os.path.isfile(json_path):
            files += [bin_path, json_path]
            continue
        count = len(mesh.vertices)
        arrays, buffers, offset = [], {}, 0

        def add(name: Optional[str], array: np.ndarray, components: int) -> int:
            nonlocal offset
            at = offset
            raw = array.tobytes()
            arrays.append(raw)
            offset += len(raw)
            if name:
                buffers[name] = [at, components]
            return at

        add('position', np.asarray(mesh.vertices, dtype='<f4').reshape(-1, 3), 3)
        uvs = np.asarray(mesh.uvs, dtype='<f4').reshape(-1, 2).copy()
        uvs[:, 1] = 1 - uvs[:, 1]
        add('uv', uvs, 2)
        colors = getattr(mesh, 'colors', None)
        if colors is None or len(colors) != count:
            colors = [world.default_vertex_color] * count
        add('color', rgba_channels(colors), 4)
        parts = []
        for part, (texture_id, triangles) in enumerate(mesh.parts):
            indices = np.asarray(triangles, dtype='<u4').reshape(-1, 3)
            indices = indices[(indices < count).all(axis=1)]
            if not len(indices):
                continue
            parts.append(
                {
                    'object': f'p{part}',
                    'indices': [add(None, indices, 1), int(indices.size)],
                    'texture': nfs6_ps2_texture_name(world, texture_id),
                    **nfs6_ps2_part_shading(world, texture_id),
                }
            )
        with open(bin_path, 'wb') as f:
            f.write(b''.join(arrays))
        with open(json_path, 'w') as f:
            json.dump(
                {
                    'format_version': NFS6_PS2_WORLD_FORMAT_VERSION,
                    'name': mesh.name,
                    'mesh_id': mesh.mesh_id,
                    'triangles': int(sum(len(t) for _, t in mesh.parts)),
                    'density': 0,
                    'game': NFS6_PS2_WORLD_GAME,
                    'vertices': count,
                    'buffers': buffers,
                    'parts': parts,
                },
                f,
                separators=(',', ':'),
            )
        files += [bin_path, json_path]
    return files
