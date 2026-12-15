"""The NFS Hot Pursuit 2 (PS2) track's export in the format of the Black Box worlds (serializers/blackbox_world.py),
drawn by `BlackBoxWorldMapEntity` (nfs-three-lib) as SLUS_203.62 draws the sceneries: "world.json" and a file per
section (a scenery of the track bundle: the objects it places, "sections/<name>.json"), a prop per mesh
("props/<name>/": `write_nfs6_ps2_props`), textures by name hash. "world_layout.json" has the visible zones (chunk
0x34106, `Nfs6Ps2VisibleZones`) the viewer loads the chunks by (GrandSceneryCullInfo::WhatSectionsShouldWeDraw
0x150950); each object draws the level of detail of its projected size (`min_pixel_sizes`), a facade turned towards
the camera (ScenerySectionHeader::DrawAScenery 0x14fe18, CreateFacadeMatrix 0x14fda8); each mesh part is drawn with
its texture's GS settings (`nfs6_ps2_part_shading`) and the VU1 passes of its draw groups (`nfs6_ps2_part_passes`:
the roads' specular pass, the objects' environment map)."""

import json
from typing import Dict, List, Optional, Tuple

from resources.blackbox.chunks import find_chunks

# the game of the export's files (`BlackBoxWorldGame` of nfs-three-lib)
NFS6_PS2_WORLD_GAME = 'nfs6_ps2'
# the format of the files; bump when it changes
NFS6_PS2_WORLD_FORMAT_VERSION = 3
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
    for data in find_chunks(bundle_data.get('chunks', []), 0x34106):
        for zone in data.get('zones', []):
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
    """The key of a mesh in the export (its prop's "model.json" `key`): its mesh id"""
    return f'{mesh.mesh_id:08x}'


def nfs6_ps2_prop_names(world) -> Dict[str, str]:
    """The props of the world's meshes by key (`mesh_key`): their names (`prop_names`)"""
    from serializers.misc.world_props import prop_names

    return prop_names({mesh_key(mesh): mesh.name for mesh in world.meshes.values()})


def nfs6_ps2_section_files(world, sceneries: List[int]) -> List[str]:
    """The files of the chunks' sections, "sections/Section_<number>.json" (`section_files`)"""
    from serializers.blackbox_world import section_files

    return section_files([f'Section {world.sceneries[k][0]}' for k in sceneries])


def nfs6_ps2_world_layout(world, sceneries: List[int], pivots: List[List[float]], zones: List[dict]) -> dict:
    """ "world_layout.json": the Black Box worlds' layout (`BlackBoxWorldSerializer`; `geometry` "": the sections and
    props in the same folder; `chunks`: per chunk `name` "Section <n>", `number` (its section number), `file` (its
    section's), `section` (its index in the bundle's sceneries), `position`, `objects`;
    none of them drivable, without visible lists or boundaries) and the visible zones of the game: `zones` (`number`,
    `boundary` [x, y] points, `visible`: the chunks of the sections of its list), `always` (the chunks of the sections
    90..99, drawn in every zone) and `outside` (the chunks of the sections below 100, drawn with the camera in no
    zone)"""
    chunks_of_number: Dict[int, List[int]] = {}
    chunks = []
    files = nfs6_ps2_section_files(world, sceneries)
    for k, (scenery, pivot) in enumerate(zip(sceneries, pivots)):
        number, infos, instances = world.sceneries[scenery]
        chunks_of_number.setdefault(number, []).append(k)
        chunks.append(
            {
                'name': f'Section {number}',
                'number': number,
                'file': files[k],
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
        # the geometry in the same folder
        'geometry': '',
        'textures': [],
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


def nfs6_ps2_section_json(world, scenery: int, pivot: List[float], names: Dict[str, str]) -> dict:
    """ "sections/<name>.json" of a chunk (`BlackBoxWorldSerializer`'s): `props` (prop name -> `key`, `name`,
    `triangles`, `density` of every mesh its objects draw) and its objects, each with `props` (the props of its
    definition's 3 slots, null for none; `names`: `nfs6_ps2_prop_names`), `matrix` (the rows of the instance rotation),
    `position` and `center` (the instance position, relative to the chunk's), `box` (its bounding box, relative),
    `radius`, `flags`, `pixels` (`min_pixel_sizes`) and `facades` (per slot 1: turned towards the camera)"""
    number, infos, instances = world.sceneries[scenery]
    props = {}
    objects = []
    for i, instance, info, slots in _drawn_instances(world, infos, instances):
        for mesh in slots:
            if mesh is not None and names[mesh_key(mesh)] not in props:
                props[names[mesh_key(mesh)]] = {
                    'key': mesh_key(mesh),
                    'name': mesh.name,
                    'triangles': int(sum(len(t) for _, t in mesh.parts)),
                    'density': 0,
                }
        position = [round(float(instance['position'][axis]) - pivot[a], 4) for a, axis in enumerate('xyz')]
        objects.append(
            {
                'id': f'{scenery}/{i}',
                'name': next(m.name for m in slots if m is not None),
                'props': [names[mesh_key(m)] if m is not None else None for m in slots],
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
        'props': props,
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


def write_nfs6_ps2_props(world, path: str, names: List[str], written_only: bool = True) -> List[str]:
    """ "props/<name>/" of the props `names` (`write_prop`; `nfs6_ps2_prop_names`): the vertices in the mesh's own
    coordinates, colours as stored (0x80 the GS's 1.0), with a part of VU1 passes the game normals (the signed bytes /
    127, not normalized), a part per texture and set of passes (with their lighting material), in draw order;
    "model.json" `name`, `key` (`mesh_key`), `mesh_id`, `triangles`, `density`, `game`, `road` (a mesh of the road
    surface, `road_part_prefixes`), `parts` (`object` "p<part>", `texture`, `nfs6_ps2_part_shading` and `ps2`:
    `nfs6_ps2_part_passes`). `written_only`: a prop whose files are there is not written again (the GUI: a prop
    changes with the world, whose change drops them)"""
    import numpy as np
    from library.utils import path_join
    from library.utils.colors import rgba_channels
    from serializers.blackbox_world import part_triangles
    from serializers.misc.world_props import PROPS_FOLDER, prop_written, write_prop

    names_of = nfs6_ps2_prop_names_of(world)
    meshes = {names_of[mesh_key(mesh)]: mesh for mesh in world.meshes.values() if mesh_key(mesh) in names_of}
    files = []
    for name in dict.fromkeys(names):
        mesh = meshes.get(name)
        if mesh is None:
            continue
        if written_only and prop_written(path, name):
            folder = path_join(path, PROPS_FOLDER, name)
            files += [path_join(folder, x) for x in ('geometry.obj', 'material.mtl', 'model.json')]
            continue
        count = len(mesh.vertices)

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

        colors = getattr(mesh, 'colors', None)
        if colors is None or len(colors) != count:
            colors = [world.default_vertex_color] * count
        normals = getattr(mesh, 'normals', None)
        if any(passes_of.values()) and normals is not None and len(normals) == count:
            normals = np.array([n if n is not None else (0, 0, 0) for n in normals], dtype=np.float64) / 127
        else:
            normals = None
        parts = []
        for part, (part_key, triangles) in enumerate(by_part.items()):
            texture_id = part_key[0]
            kept = part_triangles(triangles, count)
            if not len(kept):
                continue
            entry = {
                'object': f'p{part}',
                'triangles': kept,
                'texture': nfs6_ps2_texture_name(world, texture_id),
                **nfs6_ps2_part_shading(world, texture_id),
            }
            passes = passes_of[part_key]
            if passes and normals is not None:
                entry['ps2'] = passes
            parts.append(entry)
        info = {
            'name': mesh.name,
            'key': mesh_key(mesh),
            'mesh_id': mesh.mesh_id,
            'triangles': int(sum(len(t) for _, t in mesh.parts)),
            'density': 0,
            'game': NFS6_PS2_WORLD_GAME,
        }
        if mesh.name.upper().startswith(tuple(world.road_part_prefixes or ())):
            info['road'] = True
        files += write_prop(
            path, name, info, mesh.vertices, mesh.uvs, parts, normals=normals, colors=rgba_channels(colors)
        )
    return files


def nfs6_ps2_prop_names_of(world) -> Dict[str, str]:
    """`nfs6_ps2_prop_names` of a world, made again when its meshes are others (the linked packs read again: another
    pack of as many meshes)"""
    key = frozenset(world.meshes)
    cached = getattr(world, '_prop_names', None)
    if cached is None or cached[0] != key:
        cached = world._prop_names = (key, nfs6_ps2_prop_names(world))
    return cached[1]
