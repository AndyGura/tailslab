"""NFS Underground car export (`NfsuBinGeometrySerializer`, CARS/<car>/GEOMETRY.BIN), from Speed1.exe v1.4 (nfs-web
`decomp/nfsu`): the car's parts by slot (the part database of GLOBAL/GLOBALB, `NfsuCarPartDatabase`), the shading of
each object (its light material, `NfsuLightMaterial`, as 0x40fae0 sets the car effect's parameters), the wheels of the
car type (`NfsuCarTypeInfo`), the lights and exhausts at the markers, and the car skin: the run time texture
`<CAR>_SKIN1` of the painted meshes, composited from the paint, the vinyls and the door lines (`nfsu_car_skin`)"""

import os
import traceback
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from resources.blackbox.nfsu_cars import NFSU_CAR_PART_ATTRIBUTES, NFSU_CAR_PART_SLOTS, nfsu_car_part_name

# the slots of geometry (`NFSU_CAR_PART_SLOTS` 0..29, the rest are paints, vinyls...)
NFSU_CAR_GEOMETRY_SLOTS = NFSU_CAR_PART_SLOTS[:30]
# the slots a wide body kit hides (Speed1.exe 0x57ea80; it shows the WIDEBODY_DECAL ones)
NFSU_WIDE_BODY_HIDDEN_SLOTS = [
    'BODY',
    'FRONT_BUMPER',
    'REAR_BUMPER',
    'SKIRT',
    'DECAL_LEFT_DOOR',
    'DECAL_RIGHT_DOOR',
    'DECAL_LEFT_QUARTER',
    'DECAL_RIGHT_QUARTER',
]
# the vinyl groups by a vinyl part's `index` (Speed1.exe 0x68d1d0 hashes them into 0x746918)
NFSU_VINYL_GROUPS = [
    'TEAR',
    'TEAR_HOOD',
    'STRIPES',
    'STRIPES_HOOD',
    'SPLASH',
    'MODERN',
    'MODERN_HOOD',
    'FLAMES',
    'FLAMES_HOOD',
    'LIGHTNING',
    'LIGHTNING_HOOD',
    'FLAGS',
    'TRIBAL',
    'TRIBAL_HOOD',
    'WILD',
    'UNIQUES',
    'AEM',
    'BODY_VINYL',
    'MANUFACTURAR_LOGO',
]
# the categories of the paints (`NfsuCarPart.brand` of BASE_PAINT parts)
NFSU_PAINT_CATEGORIES = ['GLOSS', 'METAL', 'PEARL', 'VINYL', 'CALIPER', 'MUFFLER', 'RIMS', 'HOSES']
# the diffuse alphas (min, max) Speed1.exe 0x40c4b0 gives some light materials at load, by name hash (0x702a54..78)
NFSU_LIGHT_MATERIAL_ALPHAS = {
    **{h: (0.3, 1.0) for h in (0x89F23A14, 0x89946400, 0x3ED70C43, 0x12C9453C, 0x471A1DCA)},
    **{
        h: (0.5, 1.0)
        for h in (
            0x2388DD82,
            0x23E6A3F4,
            0x23E6B396,
            0x6CF41096,
            0x8062E2C0,
            0x8CB61DCD,
            0x8CB694ED,
            0x8CB95E6B,
            0x8CBC02EC,
            0x8CBE3497,
            0xC9D2B801,
            0xB3645F81,
        )
    },
    **{h: (0.4, 0.8) for h in (0x33A26CB6, 0xA6348EE3)},
    **{h: (0.4, 1.0) for h in (0x8050CA3F, 0x8A616C4C, 0xD68EA0C1, 0xD6EC76D5)},
}
# the colours of the swatches of DUMMY_SKIN1 (ARGB) and the paint slots filling them (0x5a9ce0), else the body's
NFSU_SKIN_SWATCHES = [
    (0xBFFF0000, 'PAINT_ENGINE'),
    (0xBF00FF00, 'PAINT_SPOILER'),
    (0xBF0000FF, 'PAINT_BRAKE'),
    (0xBFFF00FF, 'PAINT_EXHAUST'),
]


class NfsuCarData:
    """The car data of a GLOBALB bundle (`NfsuChunkBundle` data, also inside its JDLZ wrapper): light materials by name
    hash, car types by name, parts (`NfsuCarPart` fields, `name` the shown name, `attributes` by attribute name or
    hash)"""

    def __init__(self, bundle: dict):
        from serializers.geometries import bin_hash

        attribute_names = {bin_hash(x): x for x in NFSU_CAR_PART_ATTRIBUTES}
        self.light_materials: Dict[int, dict] = {}
        self.car_types: Dict[str, dict] = {}
        self.parts: List[dict] = []
        self.names = b''
        for chunk in bundle.get('chunks', []):
            data = chunk['data']
            chunk_id = data.get('chunk_id') if isinstance(data, dict) else None
            if chunk_id == 0x00135200 and 'name_hash' in data:
                self.light_materials[data['name_hash']] = data
            elif chunk_id == 0x00034600 and 'car_types' in data:
                self.car_types.update({x['name']: x for x in data['car_types']})
            elif chunk_id == 0x80034602 and 'sub_chunks' in data:
                subs = {x['data'].get('chunk_id'): x['data'] for x in data['sub_chunks']}
                self.names = subs[0x34606]['names']
                attributes = subs[0x34605]['attributes']
                for part in subs[0x34604]['parts']:
                    first, count = part['attributes_index'], part['num_attributes']
                    self.parts.append(
                        {
                            **part,
                            'name': nfsu_car_part_name(self.names, part['name_offset']),
                            'attributes': {
                                attribute_names.get(x['key'], f'0x{x["key"]:08X}'): x['value']
                                for x in attributes[first : first + count]
                            },
                        }
                    )

    def text(self, offset: int) -> Optional[str]:
        return nfsu_car_part_name(self.names, offset)


_CAR_DATA: Dict[str, Tuple[tuple, NfsuCarData]] = {}


def nfsu_car_data(path: Optional[str]) -> Optional[NfsuCarData]:
    """The car data of GLOBALB (`NfsuCarData`), cached until the file changes; None for none"""
    from library import require_file

    if not path or not os.path.isfile(path):
        return None
    stat = os.stat(path)
    key = (stat.st_mtime_ns, stat.st_size)
    cached = _CAR_DATA.get(path)
    if cached and cached[0] == key:
        return cached[1]
    try:
        (_, _, data) = require_file(path)
        if 'chunks' not in data and isinstance(data.get('data'), dict):
            data = data['data']
        car_data = NfsuCarData(data)
    except Exception:
        traceback.print_exc()
        return None
    _CAR_DATA[path] = (key, car_data)
    return car_data


def nfsu_light_material_params(material: dict, flags: int) -> Dict[str, Any]:
    """The car effect's parameters for a light material (`NfsuLightMaterial` fields) and the flags of the mesh
    material drawing with it (Speed1.exe 0x40fae0, the diffuse alphas of 0x40c4b0): the environment map terms 0
    without flag 0x100, only they with 0x100 without 0x80"""
    alpha_min, alpha_max = NFSU_LIGHT_MATERIAL_ALPHAS.get(
        material['name_hash'], (material['diffuse_min_alpha'], material['diffuse_max_alpha'])
    )

    def scaled(key: str, factor: float = 1.0) -> List[float]:
        return [material[f'{key}_scale'] * x * factor for x in material[key]]

    def minus(a: List[float], b: List[float]) -> List[float]:
        return [x - y for x, y in zip(a, b)]

    diffuse_min, specular_min, envmap_min = scaled('diffuse_min'), scaled('specular_min'), scaled('envmap_min', 0.5)
    params = {
        'diffuse_min': diffuse_min + [alpha_min],
        'diffuse_range': minus(scaled('diffuse_max'), diffuse_min) + [alpha_max - alpha_min],
        'specular_min': specular_min,
        'specular_range': minus(scaled('specular_max'), specular_min),
        'envmap_min': envmap_min,
        'envmap_range': minus(scaled('envmap_max', 0.5), envmap_min),
        'specular_power': 1.1 * material['specular_power'],
        'envmap_power': material['envmap_power'],
    }
    if not flags & 0x100:
        params['envmap_min'] = params['envmap_range'] = [0.0, 0.0, 0.0]
    elif not flags & 0x80:
        for key in ('diffuse_min', 'diffuse_range'):
            params[key] = [0.0] * 4
        for key in ('specular_min', 'specular_range'):
            params[key] = [0.0] * 3
    return {k: [round(x, 6) for x in v] if isinstance(v, list) else round(v, 6) for k, v in params.items()}


def nfsu_paint(part: dict) -> Dict[str, Any]:
    """A paint part's shown values: `name`, `part` (its hash, hex), `category`, `color` (R, G, B), `gloss`"""
    from serializers.geometries import bin_hash

    categories = {bin_hash(x): x for x in NFSU_PAINT_CATEGORIES}
    attributes = part['attributes']
    return {
        'name': part['name'],
        'part': f'{part["part"]:08X}',
        'category': categories.get(part['brand'], f'{part["brand"]:08X}'),
        'color': [attributes.get(x, 0) for x in ('RED', 'GREEN', 'BLUE')],
        'gloss': attributes.get('GLOSS', 0),
    }


def _paint_rgba(paint: Optional[dict], default: Tuple[int, int, int, int]) -> np.ndarray:
    """R, G, B and the gloss as alpha of a paint part (`nfsu_paint` values), `default` without one"""
    if paint is None:
        return np.array(default, dtype=np.int64)
    return np.array([*paint['color'], paint['gloss']], dtype=np.int64) & 0xFF


_K255 = np.float32(1 / 255)
_K128 = np.float32(1 / 128)


def _blend(colours: List[np.ndarray], weights: List[np.ndarray], max_alpha: bool) -> np.ndarray:
    """Speed1.exe 0x5a8640: per colour of a weight above 1/255, its channels x the weight (float32) truncated and
    summed, the alpha summed or the largest; clamped to 255. Colours and result: (n, 4) RGBA"""
    out = np.zeros((len(weights[0]), 4), dtype=np.int64)
    for colour, weight in zip(colours, weights):
        terms = np.trunc(colour.astype(np.float32) * weight[:, None]).astype(np.int64)
        terms[~(weight > _K255)] = 0
        out[:, :3] += terms[:, :3]
        out[:, 3] = np.maximum(out[:, 3], terms[:, 3] & 0xFF) if max_alpha else out[:, 3] + terms[:, 3]
    return np.minimum(out, 255)


def nfsu_car_skin(
    dummy: np.ndarray,
    paint: Optional[dict],
    layers: List[Tuple[np.ndarray, np.ndarray, bool, List[Optional[dict]]]],
    swatch_paints: Dict[str, Optional[dict]],
) -> np.ndarray:
    """The car skin (Speed1.exe 0x5a9ce0 -> 0x5a8a50, the 32-bit composite the PC files take): RGBA of the size of
    `dummy` (DUMMY_SKIN1's texels, (h, w, 4) RGBA), the alpha the gloss. The body paint (`nfsu_paint` values: colour,
    gloss as alpha) fills it, then each layer (texels of a colour texture and of its mask, (h, w, 4) RGBA; `remap`;
    its colours: 3 paints) in order, the vinyls and the door lines last: with a mask's blue m > 0, a remapped texel is
    first the sum of the 3 colours weighted by its R, G, B / 255 (the alpha their largest gloss, an empty colour pure
    red, green or blue of gloss 0); then m >= 128 puts the texel, a lesser m blends it with m / 128. The swatches of
    DUMMY_SKIN1 (`NFSU_SKIN_SWATCHES`, where the spoiler, engine... meshes map) take their paint, else the body's"""
    shape = dummy.shape
    dummy_argb = (dummy[..., 3].astype(np.int64) << 24) | (dummy[..., 0].astype(np.int64) << 16)
    dummy_argb |= (dummy[..., 1].astype(np.int64) << 8) | dummy[..., 2].astype(np.int64)
    dummy_argb = dummy_argb.reshape(-1)
    n = len(dummy_argb)
    body = _paint_rgba(paint, (0, 0, 0, 0))
    skin = np.broadcast_to(body, (n, 4)).copy()
    defaults = [(255, 0, 0, 0), (0, 255, 0, 0), (0, 0, 255, 0)]
    for colour, mask, remap, colours in layers:
        colour = colour.reshape(-1, 4).astype(np.int64)
        m = mask.reshape(-1, 4)[:, 2].astype(np.int64)
        if remap:
            weights = [colour[:, c].astype(np.float32) * _K255 for c in range(3)]
            paints = [
                np.broadcast_to(_paint_rgba(colours[i] if i < len(colours) else None, defaults[i]), (n, 4))
                for i in range(3)
            ]
            colour = np.where((m > 0)[:, None], _blend(paints, weights, True), colour)
        t = np.minimum(m.astype(np.float32) * _K128, np.float32(1))
        mixed = _blend([colour, skin], [t, np.float32(1) - t], False)
        skin = np.where((m > 0x7F)[:, None], colour, np.where((m > 0)[:, None], mixed, skin))
    for argb, slot in NFSU_SKIN_SWATCHES:
        skin[dummy_argb == argb] = _paint_rgba(swatch_paints.get(slot), tuple(body))
    return skin.astype(np.uint8).reshape(shape[0], shape[1], 4)


_TEXELS: Dict[Tuple[str, int], Tuple[bytes, np.ndarray]] = {}
_TEXELS_KEPT = 48


def nfsu_file_texels(path: Optional[str], name_hashes: set) -> Dict[int, np.ndarray]:
    """RGBA texels ((h, w, 4) uint8, the full-size level) of the textures of `name_hashes` in the texture packs of a
    file (a chunk bundle, raw or JDLZ-compressed, as loaded: with the GUI's edits), only those uncompressed; the last
    ones read kept while their pack's data is the same"""
    from library import require_file
    from serializers.bitmaps import nfsu_texture_pack_textures, nfsu_texture_to_image
    from resources.blackbox.chunks import find_chunk

    if not path or not name_hashes:
        return {}
    try:
        (_, _, data) = require_file(path)
    except Exception:
        traceback.print_exc()
        return {}
    if 'chunks' not in data and isinstance(data.get('data'), dict):
        data = data['data']
    found = {}
    for chunk in data.get('chunks', []):
        pack = chunk['data']
        if pack.get('chunk_id') != 0xB3300000 or len(found) == len(name_hashes):
            continue
        data_container = find_chunk(pack['sub_chunks'], 0xB3320000)
        data_chunk = find_chunk(data_container['sub_chunks'], 0x33320002) if data_container else None
        stored = data_chunk['data'] if data_chunk else None
        missing = set()
        for name_hash in name_hashes - set(found):
            cached = _TEXELS.get((path, name_hash))
            if cached and cached[0] is stored:
                found[name_hash] = cached[1]
            else:
                missing.add(name_hash)
        if not missing:
            continue
        for info, d3d_format, image_data in nfsu_texture_pack_textures(pack, missing):
            texels = np.asarray(nfsu_texture_to_image(info, d3d_format, image_data).convert('RGBA'))
            found[info['name_hash']] = texels
            _TEXELS[(path, info['name_hash'])] = (stored, texels)
            while len(_TEXELS) > _TEXELS_KEPT:
                del _TEXELS[next(iter(_TEXELS))]
    return found


def nfsu_car_parts(car_data: NfsuCarData, car: str) -> List[dict]:
    """The parts of the car `car` (by its name hash), in the database's order"""
    from serializers.geometries import bin_hash

    car_hash = bin_hash(car)
    return [x for x in car_data.parts if x['car'] == car_hash]


def nfsu_part_by_hash(car_data: Optional[NfsuCarData], slot: str, part_hex: Optional[str]) -> Optional[dict]:
    """The part of `slot` whose hash is `part_hex` (hex digits), None for none"""
    if not car_data or not part_hex:
        return None
    slot_index = NFSU_CAR_PART_SLOTS.index(slot)
    part_hash = int(part_hex, 16)
    return next((x for x in car_data.parts if x['slot'] == slot_index and x['part'] == part_hash), None)


def nfsu_car_door_line(car: str, kit: str = '') -> Tuple[str, str]:
    """Names of the door lines texture and mask drawn over the vinyls (Speed1.exe 0x5a96b0): `kit` "wide_body" with a
    wide body kit, "kit" with a front or rear bumper or a body above level 0, else ''"""
    name = f'{car}_DOORLINE' + {'wide_body': '_WIDEBODY', 'kit': '_KIT'}.get(kit, '')
    return name, f'{name}_MASK'


def nfsu_car_skin_image(
    car: str,
    car_data: Optional[NfsuCarData],
    car_textures_path: Optional[str],
    shared_textures_path: Optional[str],
    vinyls_path: Optional[str],
    options: Dict[str, Any],
):
    """The car skin (`nfsu_car_skin`) as a PIL RGBA image for the preview's choices `options`: `paint` (hash hex of a
    BASE_PAINT part; none: the car type's default), `layers` (up to 4 of {`vinyl`: hash hex of a VINYL_LAYER0 part,
    `colors`: 3 hashes hex of paints or None}), `swatches` (slot name -> paint hash hex: PAINT_ENGINE...), `door_line`
    (`nfsu_car_door_line` kit). A vinyl whose textures VINYLS.BIN lacks is left out, as by the game; None without
    DUMMY_SKIN1"""
    from PIL import Image

    from serializers.geometries import bin_hash

    dummy = nfsu_file_texels(shared_textures_path, {bin_hash('DUMMY_SKIN1')}).get(bin_hash('DUMMY_SKIN1'))
    if dummy is None:
        return None
    paint_hex = options.get('paint')
    if not paint_hex and car_data and car in car_data.car_types:
        paint_hex = f'{car_data.car_types[car]["default_paint"]:08X}'
    paint = nfsu_part_by_hash(car_data, 'BASE_PAINT', paint_hex)
    layers, used = [], []
    vinyl_textures = {}
    for layer in options.get('layers', [])[:4]:
        vinyl = nfsu_part_by_hash(car_data, 'VINYL_LAYER0', layer.get('vinyl'))
        if vinyl is None or any(vinyl is x for x in used):
            continue
        used.append(vinyl)
        texture = car_data.text(vinyl['attributes'].get('TEXTURE', -1)) if car_data else None
        if texture:
            names = (bin_hash(f'{car}_{texture}'), bin_hash(f'{car}_{texture}_MASK'))
            vinyl_textures.update(nfsu_file_texels(vinyls_path, set(names)))
            if all(x in vinyl_textures for x in names):
                colours = [nfsu_part_by_hash(car_data, 'BASE_PAINT', x) for x in (layer.get('colors') or [])[:3]]
                remap = bool(vinyl['attributes'].get('REMAP', 0))
                layers.append((vinyl_textures[names[0]], vinyl_textures[names[1]], remap, colours))
    door_line = [bin_hash(x) for x in nfsu_car_door_line(car, options.get('door_line', ''))]
    door_textures = nfsu_file_texels(car_textures_path, set(door_line))
    if all(x in door_textures for x in door_line):
        layers.append((door_textures[door_line[0]], door_textures[door_line[1]], False, []))
    swatches = {k: nfsu_part_by_hash(car_data, 'BASE_PAINT', v) for k, v in (options.get('swatches') or {}).items()}
    paint_values = nfsu_paint(paint) if paint else None
    skin = nfsu_car_skin(
        dummy,
        paint_values,
        [(c, m, r, [nfsu_paint(x) if x else None for x in colours]) for c, m, r, colours in layers],
        {k: nfsu_paint(v) if v else None for k, v in swatches.items()},
    )
    return Image.fromarray(skin, 'RGBA')


# the light slots of the meshes' texture lists (Speed1.exe 0x580b00, 0x56cae0): `<base>[_GLASS]_<side>` drawn with
# `<base>[_GLASS]_ON` (headlights: always) or `_OFF` (brake lights, `_ON` while braking); `<base>` the light part's
# name (its TEXTURE_NAME)
NFSU_LIGHT_SIDES = ('LEFT', 'RIGHT', 'CENTRE')


def nfsu_light_slots(mesh_names: List[str]) -> Dict[int, Tuple[str, str, str]]:
    """Name hash of a light slot texture -> (the texture shown in it by default, the one of the other state, kind
    "headlight" / "brakelight"), for the light meshes of `mesh_names`"""
    from serializers.geometries import bin_hash

    slots = {}
    for mesh_name in mesh_names:
        base = mesh_name.rsplit('_', 1)[0]
        kind = 'headlight' if base.endswith('_HEADLIGHT') else 'brakelight' if base.endswith('_BRAKELIGHT') else None
        if kind is None:
            continue
        for glass in ('', '_GLASS'):
            on, off = f'{base}{glass}_ON', f'{base}{glass}_OFF'
            for side in NFSU_LIGHT_SIDES:
                slots[bin_hash(f'{base}{glass}_{side}')] = (on, off, kind) if kind == 'headlight' else (off, on, kind)
    return slots


# the window slots of the meshes' texture lists (the car's render info, Speed1.exe 0x56a776): `<window>_<side>` drawn
# with `<window>` while the window is whole (`<window>_DAMAGE0..2` broken, not done)
NFSU_WINDOW_SLOTS = {
    f'{window}_{side}': window
    for window in ('WINDOW', 'WINDOW2')
    for side in ('FRONT', 'REAR', 'LEFT_FRONT', 'LEFT_REAR', 'RIGHT_FRONT', 'RIGHT_REAR')
}


# the light flares (Speed1.exe 0x56d8d0, 0x5447c0 / 0x5443f0): per layer the texture of GLOBALB, the size from s0 to
# s1 by the intensity t = facing ^ exponent x intensity (pixels, x metres per pixel clamped, x 1.5), RGBA x t
NFSU_LIGHT_FLARES = {
    'headlight': [
        {
            'texture': 'HEADLIGHTFLAREINNER',
            'size': [0, 64],
            'color': [100, 120, 170, 80],
            'exponent': 1.45,
            'clamp': [0.01, 0.015],
        },
        {
            'texture': 'HEADLIGHTFLAREOUTER',
            'size': [28, 28],
            'color': [100, 120, 140, 20],
            'exponent': 3.0,
            'clamp': [0.01, 0.015],
        },
    ],
    'brakelight': [
        {
            'texture': 'HEADLIGHTGLOW',
            'size': [20, 30],
            'color': [128, 0, 0, 80],
            'exponent': 1.0,
            'clamp': [0.01, 0.02],
        },
    ],
}


def nfsu_envmap_mode(flags: int) -> str:
    """The environment map terms of a mesh material of these flags (Speed1.exe 0x40fae0): "both", "none" (no 0x100),
    "only" (0x100 without 0x80: no diffuse and specular terms)"""
    return 'none' if not flags & 0x100 else 'both' if flags & 0x80 else 'only'


def nfsu_split_by_light_material(meshes: list, light_materials: Dict[int, dict]) -> list:
    """The meshes split by the light material and environment map terms of their parts (one exported object holds the
    triangles of one texture of one shading): copies holding the parts of each, their `object_suffix`
    "__<light material>" (`nfsu_light_material_name`), "__<envmap mode>" added for a mode other than "both" """
    import copy

    split = []
    for mesh in meshes:
        groups: Dict[str, List[int]] = {}
        for k in range(len(mesh.parts)):
            material = nfsu_light_material_name(mesh.part_light_materials[k], light_materials)
            mode = nfsu_envmap_mode(mesh.part_flags[k])
            groups.setdefault(f'__{material}' + ('' if mode == 'both' else f'__{mode}'), []).append(k)
        for suffix, parts in groups.items():
            part = copy.copy(mesh)
            part.parts = [mesh.parts[k] for k in parts]
            part.part_flags = [mesh.part_flags[k] for k in parts]
            part.part_light_materials = [mesh.part_light_materials[k] for k in parts]
            part.object_suffix = suffix
            split.append(part)
    return split


def nfsu_render_order(info: Optional[dict]) -> int:
    """The bucket a texture's triangles are drawn in (Speed1.exe 0x40f0f0): `rendering_order` 0..7, those with
    `apply_alpha_sorting` in a second set after all the others (the windows after the driver's silhouette)"""
    if not info:
        return 0
    return info['rendering_order'] + (8 if info['apply_alpha_sorting'] else 0)


def nfsu_light_material_name(name_hash: Optional[int], light_materials: Dict[int, dict]) -> str:
    """The name of a mesh material's light material: CARSKIN (the paint's), else the material of GLOBALB, else
    DEFAULT"""
    from serializers.geometries import bin_hash

    if name_hash == bin_hash('CARSKIN'):
        return 'CARSKIN'
    material = light_materials.get(name_hash)
    return material['name'] if material else 'DEFAULT'


def nfsu_car_export(data: dict, path: str, id: str, settings, paths: Dict[str, Optional[str]]) -> List[str]:
    """The export of an NFS Underground car GEOMETRY.BIN (`data`) to `path`, reading the files of `paths` (keys
    `car_textures`, `shared_textures`, `global`, `vinyls`): geometry.obj (`nfsu_meshes_export`, the meshes under their
    full names `nfsu_car_mesh_names`, normals; light and window slots drawn with their default textures,
    `nfsu_light_slots`, `NFSU_WINDOW_SLOTS`; `<CAR>_SKIN1` the car skin of the default paint without vinyls) and car.json (`nfsu_car_json`)"""
    import json

    from library.utils import path_join
    from library.utils.id import id_to_path
    from resources.blackbox.geometries.nfsu import nfsu_car_mesh_names
    from serializers.geometries import (
        bin_hash,
        find_nfsu_car_textures,
        nfsu_bundle_texture_index,
        nfsu_geometry_meshes,
        nfsu_meshes_export,
    )

    car = os.path.basename(os.path.dirname(id_to_path(id))).upper()
    meshes = nfsu_geometry_meshes(data)
    names = nfsu_car_mesh_names(data)
    for mesh in meshes:
        mesh.name = names.get(mesh.mesh_id, mesh.name)
    textures = find_nfsu_car_textures('', [paths.get(x) for x in ('car_textures', 'shared_textures', 'global')])
    car_data = nfsu_car_data(paths.get('global'))
    light_slots = nfsu_light_slots([x.name for x in meshes])
    by_name = {}
    for texture_id, (info, _, _) in textures.items():
        by_name.setdefault(info['name'], texture_id)

    windows = {bin_hash(slot): bin_hash(window) for slot, window in NFSU_WINDOW_SLOTS.items()}

    def runtime_texture(texture_id, mesh):
        if texture_id in light_slots:
            shown, other, _ = light_slots[texture_id]
            return next((bin_hash(x) for x in (shown, other) if bin_hash(x) in textures), texture_id)
        return windows.get(texture_id, texture_id)

    meshes = nfsu_split_by_light_material(meshes, car_data.light_materials if car_data else {})
    # traffic cars have a `<CAR>_SKIN1` texture: the game composites none for them (0x580b00)
    composited = bin_hash(f'{car}_SKIN1') not in textures
    skin = (
        nfsu_car_skin_image(
            car, car_data, paths.get('car_textures'), paths.get('shared_textures'), paths.get('vinyls'), {}
        )
        if composited
        else None
    )
    images = {}
    if skin is not None:
        images = {bin_hash(f'{car}_SKIN1'): (f'{car}_SKIN1', skin, 'opaque')}
        images[bin_hash('GLOBAL_SKIN1')] = images[bin_hash(f'{car}_SKIN1')]
    others = [bin_hash(other) for _, other, _ in light_slots.values() if bin_hash(other) in textures]
    flares = [bin_hash(x['texture']) for layers in NFSU_LIGHT_FLARES.values() for x in layers]
    written, exported = nfsu_meshes_export(
        meshes,
        textures,
        path,
        settings,
        normals=True,
        runtime_texture=runtime_texture,
        images=images,
        also=others + [x for x in flares if x in textures],
        texture_names={bin_hash(x): x for names in light_slots.values() for x in names[:2]},
    )
    vinyls = paths.get('vinyls')
    vinyl_hashes = set(nfsu_bundle_texture_index(vinyls)) if vinyls and os.path.isfile(vinyls) else set()
    info = nfsu_car_json(
        car, data, meshes, textures, exported, car_data, light_slots, vinyl_hashes, runtime_texture, skin is not None
    )
    info_path = path_join(path, 'car.json')
    with open(info_path, 'w') as f:
        json.dump(info, f)
    return written + [info_path]


def nfsu_car_json(
    car, data, meshes, textures, exported, car_data, light_slots, vinyl_hashes, runtime_texture, composited
) -> Dict[str, Any]:
    """car.json of an NFS Underground car export (format_version 1), for the GUI's `NfsuCarMeshController`:
    - `objects`: exported object name ("<mesh>__<texture>__<light material>[__<envmap>]", `nfsu_split_by_light_material`)
      -> `effect`, `alpha_test`, `blend` (`nfsu_texture_shading`), `light_material` (a name of `light_materials`,
      CARSKIN: the paint's), `envmap` (`nfsu_envmap_mode`), `render_order` (`nfsu_render_order`);
    - `light_materials`: name -> the car effect's parameters (`nfsu_light_material_params` of flags 0x180);
    - `slots`: the geometry slots of the car's parts, each `slot`, `stock` (the index of the part of the stock car:
      the first of level 0, Speed1.exe 0x57d340; none for WIDE_BODY, ENGINE, a slot without one) and `parts` (`name`,
      `part` hash hex, `level`, `index`, `meshes`: exported mesh names of levels of detail A..D or null, `hides`: the
      slots of its EXCLUDEDECAL); only parts with meshes in the file;
    - `composited_skin`: whether the painted meshes show the composited car skin `<CAR>_SKIN1` (the paint, vinyls and
      door lines; traffic cars: no, their own texture of that name);
    - `paints` (the BASE_PAINT parts: `nfsu_paint` and `light_material`), `default_paint` (hash hex, the car type's);
    - `vinyls`: the VINYL_LAYER0 parts whose textures the car's VINYLS.BIN holds (`vinyl_hashes`): `name`, `part`, `group`
      (`NFSU_VINYL_GROUPS`), `remap`, `colors` (NUMREMAPCOLOURS);
    - `wheels`: the car type's (`NfsuCarTypeWheel`); `markers`: every marker of the meshes (the dummies, in their
      order): `name`, `mesh`, `matrix`; `light_textures`: `kind`, `off` / `on` (exported texture names) of the brake
      lights; `flares`: `NFSU_LIGHT_FLARES` with the exported texture names; `mesh_chunks`: exported mesh name -> the
      index of its descriptor among the pack's chunks (the GUI asks for the edit handles of the meshes it draws);
      `texture_names`: name hash -> exported texture name (the polygon properties)"""
    from resources.blackbox.geometries.nfsu import nfsu_car_mesh_names, nfsu_car_markers
    from serializers.geometries import (
        bin_hash,
        nfsu_car_marker_name,
        nfsu_object_effect,
        nfsu_texture_shading,
    )

    light_materials = car_data.light_materials if car_data else {}
    materials_by_name = {x['name']: x for x in light_materials.values()}
    default_material = materials_by_name.get('DEFAULT')
    used_materials = {}

    objects = {}
    for mesh in meshes:
        for k, (texture_id, _) in enumerate(mesh.parts):
            if texture_id not in exported:
                texture_id = runtime_texture(texture_id, mesh)
            name = exported.get(texture_id, 'untextured')
            info = textures[texture_id][0] if texture_id in textures else None
            material = nfsu_light_material_name(mesh.part_light_materials[k], light_materials)
            if material in materials_by_name:
                used_materials[material] = materials_by_name[material]
            objects[f'{mesh.name}__{name}{mesh.object_suffix}'] = {
                'effect': nfsu_object_effect(mesh, k),
                **nfsu_texture_shading(info, mesh.game),
                'light_material': material,
                'envmap': nfsu_envmap_mode(mesh.part_flags[k]),
                'render_order': nfsu_render_order(info),
            }
    if default_material:
        used_materials['DEFAULT'] = default_material

    mesh_names = nfsu_car_mesh_names(data)
    slots, paints, vinyls = [], [], []
    default_paint = None
    if car_data:
        car_parts = [x for x in nfsu_car_parts(car_data, car) if x['slot'] < len(NFSU_CAR_GEOMETRY_SLOTS)]
        for slot_index, slot in enumerate(NFSU_CAR_GEOMETRY_SLOTS):
            parts = []
            for part in car_parts:
                if part['slot'] != slot_index:
                    continue
                part_meshes = [mesh_names.get(x) if x else None for x in part['meshes']]
                if not any(part_meshes):
                    continue
                hidden = part['attributes'].get('EXCLUDEDECAL')
                parts.append(
                    {
                        'name': part['name'],
                        'part': f'{part["part"]:08X}',
                        'level': part['level'],
                        'index': part['index'],
                        'meshes': part_meshes,
                        'hides': [x for x in NFSU_CAR_PART_SLOTS if hidden is not None and bin_hash(x) == hidden],
                    }
                )
            if parts:
                stock = next((i for i, x in enumerate(parts) if x['level'] == 0), None)
                slots.append(
                    {'slot': slot, 'stock': None if slot in ('WIDE_BODY', 'ENGINE') else stock, 'parts': parts}
                )
        for part in car_data.parts:
            if part['slot'] == NFSU_CAR_PART_SLOTS.index('BASE_PAINT'):
                material = light_materials.get(part['attributes'].get('LIGHT_MATERIAL_NAME'), default_material)
                if material is not None:
                    used_materials[material['name']] = material
                paints.append({**nfsu_paint(part), 'light_material': material['name'] if material else None})
        if car in car_data.car_types:
            default_paint = f'{car_data.car_types[car]["default_paint"]:08X}'
        for part in car_data.parts:
            if part['slot'] != NFSU_CAR_PART_SLOTS.index('VINYL_LAYER0'):
                continue
            texture = car_data.text(part['attributes'].get('TEXTURE', -1))
            if not texture or not {bin_hash(f'{car}_{texture}'), bin_hash(f'{car}_{texture}_MASK')} <= vinyl_hashes:
                continue
            vinyls.append(
                {
                    'name': part['name'],
                    'part': f'{part["part"]:08X}',
                    'group': NFSU_VINYL_GROUPS[part['index']] if part['index'] < len(NFSU_VINYL_GROUPS) else None,
                    'remap': bool(part['attributes'].get('REMAP', 0)),
                    'colors': part['attributes'].get('NUMREMAPCOLOURS', 0),
                }
            )
    wheels = []
    if car_data and car in car_data.car_types:
        wheels = [
            {k: v for k, v in x.items() if k not in ('unused', 'unused_w')} for x in car_data.car_types[car]['wheels']
        ]
    markers = [
        {'name': nfsu_car_marker_name(marker['name_hash']), 'mesh': mesh_names.get(mesh_id), 'matrix': marker['matrix']}
        for _, mesh_id, marker in nfsu_car_markers(data)
    ]
    light_textures = []
    for shown, other, kind in sorted(set(light_slots.values())):
        if kind == 'brakelight' and bin_hash(shown) in exported and bin_hash(other) in exported:
            light_textures.append({'kind': kind, 'off': exported[bin_hash(shown)], 'on': exported[bin_hash(other)]})
    flares = {
        kind: [
            {**layer, 'texture': exported.get(bin_hash(layer['texture']))}
            for layer in layers
            if bin_hash(layer['texture']) in exported
        ]
        for kind, layers in NFSU_LIGHT_FLARES.items()
    }
    mesh_chunks = {}
    for i, chunk in enumerate(data['chunks']):
        descriptor = chunk['data']
        if isinstance(descriptor, dict) and descriptor.get('chunk_id') == 0x80134010:
            header = next(
                (x['data'] for x in descriptor['sub_chunks'] if x['data'].get('chunk_id') == 0x00134011), None
            )
            if header and header['mesh_id'] in mesh_names:
                mesh_chunks[mesh_names[header['mesh_id']]] = i
    return {
        'format_version': 1,
        'game': 'nfsu',
        'car': car,
        'mesh_chunks': mesh_chunks,
        'texture_names': {str(texture_id): name for texture_id, name in exported.items() if name != 'untextured'},
        'composited_skin': composited,
        'objects': objects,
        'light_materials': {name: nfsu_light_material_params(x, 0x180) for name, x in sorted(used_materials.items())},
        'slots': slots,
        'paints': paints,
        'default_paint': default_paint,
        'vinyls': vinyls,
        'wheels': wheels,
        'markers': markers,
        'light_textures': light_textures,
        'flares': flares,
    }
