"""The NFS Hot Pursuit 2 (PS2) track viewer's export in the format of the Black Box worlds (serializers/blackbox_world.py),
drawn by `BlackBoxWorldMapEntity` (nfs-three-lib) as SLUS_203.62 draws the sceneries: a file per chunk (a scenery of the
track bundle: the objects it places), a file per mesh written when an object first draws it, textures by name hash.
"world_layout.json" has the visible zones (chunk 0x34106, `Nfs6Ps2VisibleZones`) the viewer loads the chunks by
(GrandSceneryCullInfo::WhatSectionsShouldWeDraw 0x150950); each object draws the level of detail of its projected size
(`min_pixel_sizes`), a facade turned towards the camera (ScenerySectionHeader::DrawAScenery 0x14fe18,
CreateFacadeMatrix 0x14fda8); each mesh part is drawn with its texture's GS settings (`nfs6_ps2_part_shading`) and
the VU1 passes of its draw groups (`nfs6_ps2_part_passes`: the roads' specular pass, the objects' environment map)."""

import json
import os
from typing import Dict, List, Optional, Tuple

# the game of the export's files (`BlackBoxWorldGame` of nfs-three-lib)
NFS6_PS2_WORLD_GAME = 'nfs6_ps2'
# the format of the files; bump when it changes
NFS6_PS2_WORLD_FORMAT_VERSION = 2
# VU1 flags of a draw group (`Nfs6Ps2MeshDrawGroup.vu_flags`) the viewer draws a pass of (SLUS_203.62 .vutext 0x3d):
# 0x40 the specular pass (0xc3, GIF tag 0x320: the roads), 0x100 the environment map pass (0x42b, GIF tag 0x318);
# 0x80 lights the vertex colours (0x333), on no scenery of the game's tracks (the helicopter's only, not a scenery)
NFS6_PS2_SPECULAR_PASS = 0x40
NFS6_PS2_ENVIRONMENT_PASS = 0x100
# the texture of the specular pass, View_UploadVuState 0x10ac50 (GIF tag 0x320: TEX0_1 of the texture eFixUpTables
# 0x103e68 finds by the name hash 0x184d1f8: SPECULARFALLOFF of TEX<track>TRACK.BIN)
NFS6_PS2_SPECULAR_TEXTURE = 0x0184D1F8
# the lighting material of a draw group without one of its mesh (Solid_DrawGroups 0x10dd58: elGetDefaultLightMaterial)
NFS6_PS2_DEFAULT_LIGHTING = 0x2C420D64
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


def nfs6_ps2_part_passes(world, vu_flags: int, material_hash: Optional[int]) -> Optional[dict]:
    """The VU1 passes SLUS_203.62 draws a draw group with besides its main pass, as the viewer draws them (the part's
    `ps2`, None without): `specular` (`vu_flags` 0x40, .vutext 0xc3: the main pass's vertex alpha is paint_alpha +
    (paint_alpha_specular - paint_alpha) x S, S the paint power of the reflected eye ray towards light 0, the sun; the
    GIF tag 0x320 then draws the same strips with SPECULARFALLOFF (`specular_texture`) added by the destination alpha,
    ALPHA 0x58: Cs x Ad + Cd), `environment` (0x100, .vutext 0x42b: the sphere map of the surroundings, TEX0_2 of the
    GIF tag 0x318, added by q1.w + q2.w x the reflection's z in the environment map view, ALPHA_2 0x48: Cs x As + Cd);
    `vectors` the 4 VU1 vectors of the draw group's lighting material, its race set (`nfs6_ps2_lighting_vectors`; a
    name hash GLOBALB lacks takes "Default", eSolid::FixLightMaterialTable 0x10c458)"""
    from serializers.geometries import nfs6_ps2_lighting_vectors

    specular = bool(vu_flags & NFS6_PS2_SPECULAR_PASS)
    environment = bool(vu_flags & NFS6_PS2_ENVIRONMENT_PASS)
    if not specular and not environment:
        return None
    materials = getattr(world, 'lighting_materials', {}) or {}
    material = materials.get(material_hash) or materials.get(NFS6_PS2_DEFAULT_LIGHTING)
    if material is None:
        return None
    passes = {
        'specular': specular,
        'environment': environment,
        'vectors': [round(float(x), 6) for x in nfs6_ps2_lighting_vectors(material['race'])],
    }
    if specular:
        passes['specular_texture'] = nfs6_ps2_texture_name(world, NFS6_PS2_SPECULAR_TEXTURE)
    return passes


def write_nfs6_ps2_meshes(world, path: str, keys: List[str]) -> List[str]:
    """ "meshes/<key>.bin" + ".json" of the meshes `keys` (`BlackBoxWorldSerializer._write_mesh`'s files): the vertices
    in the mesh's own coordinates (positions float32 x 3, texture coordinates float32 x 2 with V from the bottom,
    colours uint8 RGBA as stored: 0x80 the GS's 1.0, with a part of VU1 passes the game normals float32 x 3: the signed
    bytes / 127, not normalized), then the triangles of each part (uint32 x 3); the JSON `name`, `mesh_id`,
    `triangles`, `density`, `game`, `vertices`, `buffers`, `parts` (`object` "p<part>", `indices`, `texture`,
    `nfs6_ps2_part_shading` and `ps2`: `nfs6_ps2_part_passes`). A part is the triangles of one texture and one set of
    passes (with their lighting material). Written when missing: a mesh changes with the world, whose change drops
    them"""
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

        # the triangles by texture and passes, in draw order
        by_part: Dict[tuple, list] = {}
        passes_of: Dict[tuple, Optional[dict]] = {}
        groups = getattr(mesh, 'draw_groups', None) or []
        vertex_groups = getattr(mesh, 'vertex_groups', None) or []
        triangles_of = getattr(mesh, 'triangles', None)
        if groups and triangles_of is not None and len(vertex_groups) == count:
            for t in triangles_of:
                group = groups[vertex_groups[t[0]]]
                passes = nfs6_ps2_part_passes(world, group['vu_flags'], group['material_hash'])
                part_key = (group['texture_id'], json.dumps(passes, sort_keys=True) if passes else None)
                passes_of[part_key] = passes
                by_part.setdefault(part_key, []).append(t)
        else:
            for texture_id, triangles in mesh.parts:
                by_part[(texture_id, None)] = list(triangles)
                passes_of[(texture_id, None)] = None

        add('position', np.asarray(mesh.vertices, dtype='<f4').reshape(-1, 3), 3)
        uvs = np.asarray(mesh.uvs, dtype='<f4').reshape(-1, 2).copy()
        uvs[:, 1] = 1 - uvs[:, 1]
        add('uv', uvs, 2)
        colors = getattr(mesh, 'colors', None)
        if colors is None or len(colors) != count:
            colors = [world.default_vertex_color] * count
        add('color', rgba_channels(colors), 4)
        normals = getattr(mesh, 'normals', None)
        if any(passes_of.values()) and normals is not None and len(normals) == count:
            add('normal', np.array([n if n is not None else (0, 0, 0) for n in normals], dtype='<f4') / 127, 3)
        parts = []
        for part, (part_key, triangles) in enumerate(by_part.items()):
            texture_id = part_key[0]
            indices = np.asarray(triangles, dtype='<u4').reshape(-1, 3)
            indices = indices[(indices < count).all(axis=1)]
            if not len(indices):
                continue
            entry = {
                'object': f'p{part}',
                'indices': [add(None, indices, 1), int(indices.size)],
                'texture': nfs6_ps2_texture_name(world, texture_id),
                **nfs6_ps2_part_shading(world, texture_id),
            }
            passes = passes_of[part_key]
            if passes and 'normal' in buffers:
                entry['ps2'] = passes
            parts.append(entry)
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
