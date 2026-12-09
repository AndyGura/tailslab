"""NFS Underground car export (`NfsuBinGeometrySerializer`, CARS/<car>/GEOMETRY.BIN), from Speed1.exe v1.4 (nfs-web
`decomp/nfsu`): the car's parts by slot (the part database of GLOBAL/GLOBALB, `NfsuCarPartDatabase`), the shading of
each object (its light material, `NfsuLightMaterial`, as 0x40fae0 sets the car effect's parameters), the wheels of the
car type (`NfsuCarTypeInfo`), the lights and exhausts at the markers, and the car skin: the run time texture
`<CAR>_SKIN1` of the painted meshes, composited from the paint, the vinyls and the door lines (`nfsu_car_skin`)"""

import os
import re
import traceback
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from resources.blackbox.nfsu_cars import (
    NFSU2_CAR_PART_ATTRIBUTES,
    NFSU2_CAR_PART_GROUPS,
    NFSU_CAR_PART_ATTRIBUTES,
    NFSU_CAR_PART_SLOTS,
    nfsu_car_part_name,
)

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
NFSU_PAINT_CATEGORIES = ['GLOSS', 'METAL', 'PEARL', 'VINYL', 'CALIPER', 'MUFFLER', 'RIMS', 'HOSES', 'RIM', 'HOSE']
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
# NFSU2's (speed2.exe 0x611f10): 4 x 4 blocks in the bottom row of DUMMY_SKIN1..6, where the shared parts' and the
# engine's meshes map; PAINT_AUDIO is the body paint but with a trunk audio layout of level 3
NFSU2_SKIN_SWATCHES = [
    *NFSU_SKIN_SWATCHES,
    (0xBF00FFFF, 'PAINT_AUDIO'),
    (0xBFFFFF00, 'PAINT_ROOF'),
    (0xBFFFFFFF, 'PAINT_MIRROR'),
]
# NFSU2's vinyl groups by a vinyl part's `index` (speed2.exe 0x546030, the shop's names)
NFSU2_VINYL_GROUPS = [
    'Tear',
    'Tear Set',
    'Stripes',
    'Stripe Set',
    'Splash',
    'Splash Set',
    'Modern',
    'Modern Set',
    'Flames',
    'Flames Set',
    'Lightning',
    'Lightning Set',
    'Racing',
    'Racing Set',
    'Flag',
    'Flag Set',
    'Tribal',
    'Tribal Set',
    'Wild',
    'Wild Set',
    'Hoods',
    'After Market',
    'Sponsor',
    'Body',
    'Unique',
    'Top Layer',
    'Art Factory',
    'Contest',
    'Debug',
]
# the colours a vinyl layer starts with (speed2.exe 0x637040; the 4th is never used)
NFSU2_DEFAULT_VINYL_COLORS = ['VINYL_L1_COLOR09', 'VINYL_L1_COLOR02', 'VINYL_L2_COLOR11']


class NfsuCarData:
    """The car data of a GLOBALB bundle (`NfsuChunkBundle` data, also inside its JDLZ wrapper): light materials by name
    hash, car types by name, parts (`NfsuCarPart` fields, `name` the shown name, `attributes` by attribute name or
    hash). NFSU2's part database (`Nfsu2CarPartDatabase`) gives its parts in the same form: `car` the hash of the car or
    group, `level` and `index` (the group) of `level_group`, `meshes` the mesh ids of its 2 meshes x levels of detail
    A..D (`nfsu2_part_meshes`); `game` "nfsu" or "nfsu2" """

    def __init__(self, bundle: dict):
        from serializers.geometries import bin_hash

        attribute_names = {bin_hash(x): x for x in [*NFSU_CAR_PART_ATTRIBUTES, *NFSU2_CAR_PART_ATTRIBUTES]}
        self.game = 'nfsu'
        self.light_materials: Dict[int, dict] = {}
        self.car_types: Dict[str, dict] = {}
        self.parts: List[dict] = []
        self.names = b''
        # the texts of the names chunk are found by offset / 4 in NFSU2's database
        self.name_scale = 1
        # NFSU2: per car slot the hashes of its two part groups, and those of some cars' slots (car hash, slot)
        self.slot_groups: List[List[int]] = []
        self.slot_group_overrides: Dict[Tuple[int, int], List[int]] = {}

        def attribute_values(items):
            return {attribute_names.get(x['key'], f'0x{x["key"]:08X}'): x['value'] for x in items}

        databases = []
        for chunk in bundle.get('chunks', []):
            data = chunk['data']
            chunk_id = data.get('chunk_id') if isinstance(data, dict) else None
            if chunk_id == 0x00135200 and 'name_hash' in data:
                self.light_materials[data['name_hash']] = data
            elif chunk_id == 0x00034600 and 'car_types' in data:
                self.car_types.update({x['name']: x for x in data['car_types']})
            elif chunk_id == 0x80034602 and 'sub_chunks' in data:
                databases.append({x['data'].get('chunk_id'): x['data'] for x in data['sub_chunks']})
            elif chunk_id == 0x00034607 and 'groups' in data:
                self.slot_groups = data['groups']
                self.slot_group_overrides = {(x['car'], x['slot']): x['groups'] for x in data['overrides']}
        for subs in databases:
            self.names = subs[0x34606]['names']
            attributes = subs[0x34605]['attributes']
            if 0x3460A not in subs:
                for part in subs[0x34604]['parts']:
                    first, count = part['attributes_index'], part['num_attributes']
                    self.parts.append(
                        {
                            **part,
                            'name': nfsu_car_part_name(self.names, part['name_offset']),
                            'attributes': attribute_values(attributes[first : first + count]),
                        }
                    )
                continue
            self.game = 'nfsu2'
            self.name_scale = 4
            lists = subs[0x3460C]['values']
            car_hashes = subs[0x3460B]['hashes']
            names_by_hash = {bin_hash(x): x for x in [*self.car_types, *NFSU2_CAR_PART_GROUPS]}
            for part in subs[0x34604]['parts']:
                car_hash = car_hashes[part['car']] if part['car'] < len(car_hashes) else 0
                own = []
                if part['attributes'] != 0xFFFF and part['attributes'] < len(lists):
                    count = lists[part['attributes']]
                    own = [attributes[i] for i in lists[part['attributes'] + 1 : part['attributes'] + 1 + count]]
                model = subs[0x3460A]['models'][part['model']] if part['model'] != 0xFFFF else None
                self.parts.append(
                    {
                        **part,
                        'car': car_hash,
                        'car_name': names_by_hash.get(car_hash),
                        'level': part['level_group'] >> 5,
                        'index': part['level_group'] & 0x1F,
                        'name': self.text(part['name_offset']),
                        'attributes': attribute_values(own),
                        'model_entry': model,
                        'meshes': nfsu2_part_meshes(self, part, model, names_by_hash.get(car_hash)),
                    }
                )

    def text(self, offset: int) -> Optional[str]:
        return nfsu_car_part_name(self.names, offset * self.name_scale)


def nfsu2_part_meshes(car_data: NfsuCarData, part: dict, model: Optional[dict], car: Optional[str]) -> List[int]:
    """The mesh ids of an NFSU2 part (`Nfsu2CarPart`) by its model table entry (`Nfsu2CarPartModel`): 2 meshes x
    levels of detail A..D, 0 for none; templated: `bin_hash` of `<car>` (the part's `templated`) + the entry's `base`
    text + the value's text + `_<letter>`"""
    from serializers.geometries import bin_hash

    if model is None:
        return [0] * 8
    meshes = []
    for i, value in enumerate(model['values']):
        if value == 0xFFFFFFFF:
            meshes.append(0)
        elif model['templated']:
            prefix = (car or '') if part['templated'] else ''
            base, end = car_data.text(model['base']) or '', car_data.text(value & 0xFFFF) or ''
            meshes.append(bin_hash(f'{prefix}{base}{end}_{"ABCD"[i % 4]}'))
        else:
            meshes.append(value)
    return meshes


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
    # NFSU2: the category is the BRAND_NAME attribute
    brand = part['brand'] if 'brand' in part else attributes.get('BRAND_NAME', 0)
    return {
        'name': part['name'],
        'part': f'{part["part"]:08X}',
        'category': categories.get(brand, f'{brand:08X}'),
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
    mask_channel: int = 2,
    swatches: List[Tuple[int, str]] = NFSU_SKIN_SWATCHES,
) -> np.ndarray:
    """The car skin (Speed1.exe 0x5a9ce0 -> 0x5a8a50, the 32-bit composite the PC files take): RGBA of the size of
    `dummy` (DUMMY_SKIN1's texels, (h, w, 4) RGBA), the alpha the gloss. The body paint (`nfsu_paint` values: colour,
    gloss as alpha) fills it, then each layer (texels of a colour texture and of its mask, (h, w, 4) RGBA; `remap`;
    its colours: 3 paints) in order, the vinyls and the door lines last: with a mask's blue m > 0, a remapped texel is
    first the sum of the 3 colours weighted by its R, G, B / 255 (the alpha their largest gloss, an empty colour pure
    red, green or blue of gloss 0); then m >= 128 puts the texel, a lesser m blends it with m / 128. The swatches of
    DUMMY_SKIN1 (`NFSU_SKIN_SWATCHES`, where the spoiler, engine... meshes map) take their paint, else the body's.
    NFSU2 (speed2.exe 0x61d790 -> 0x611f10, the same blend 0x611b00): the mask's green (`mask_channel` 1), the 7 swatches
    `NFSU2_SKIN_SWATCHES`"""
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
        m = mask.reshape(-1, 4)[:, mask_channel].astype(np.int64)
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
    for argb, slot in swatches:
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
    """The parts of the car `car` (by its name hash), in the database's order; NFSU2's templated by `car` when the
    database has no car type of that name"""
    from serializers.geometries import bin_hash

    car_hash = bin_hash(car)
    parts = []
    for part in car_data.parts:
        if part['car'] != car_hash:
            continue
        if car_data.game == 'nfsu2' and part['car_name'] is None:
            part = {**part, 'car_name': car, 'meshes': nfsu2_part_meshes(car_data, part, part['model_entry'], car)}
        parts.append(part)
    return parts


# NFSU2's part slots of NFSU's paint and vinyl slots (`NFSU2_CAR_PART_SLOTS`)
_NFSU2_PART_SLOT_ALIASES = {'BASE_PAINT': 'PAINT', 'VINYL_LAYER0': 'VINYL'}


def nfsu_part_by_hash(car_data: Optional[NfsuCarData], slot: str, part_hex: Optional[str]) -> Optional[dict]:
    """The part of `slot` (a part slot of the database's game; NFSU's BASE_PAINT and VINYL_LAYER0 are NFSU2's PAINT and
    VINYL) whose hash is `part_hex` (hex digits), None for none"""
    from resources.blackbox.nfsu_cars import NFSU2_CAR_PART_SLOTS

    if not car_data or not part_hex:
        return None
    if car_data.game == 'nfsu2':
        slot_index = NFSU2_CAR_PART_SLOTS.index(_NFSU2_PART_SLOT_ALIASES.get(slot, slot))
    else:
        slot_index = NFSU_CAR_PART_SLOTS.index(slot)
    part_hash = int(part_hex, 16)
    return next((x for x in car_data.parts if x['slot'] == slot_index and x['part'] == part_hash), None)


# the car slots NFSU2's GUI offers parts of (speed2.exe 0x620ae0 draws them; the rear brakes and wheels follow the front
# ones, the doors, door panels and sills, hood under and wide body decals the wide body kit and hood, 0x61bcd0)
NFSU2_OFFERED_SLOTS = [
    'FRONT_BUMPER',
    'REAR_BUMPER',
    'SKIRT',
    'WIDE_BODY',
    'HOOD',
    'ROOF',
    'SPOILER',
    'WING_MIRROR',
    'HEADLIGHT',
    'BRAKELIGHT',
    'EXHAUST',
    'FRONT_WHEEL',
    'FRONT_BRAKE',
    'ENGINE',
    'LICENSE_PLATE',
]
# the car slots of geometry drawn as the stock car has them (one part) or set by other slots' parts
NFSU2_FOLLOWING_SLOTS = [
    'BASE',
    'BODY',
    'TOP',
    'TRUNK',
    'DOOR_LEFT',
    'DOOR_RIGHT',
    'DOOR_PANEL_LEFT',
    'DOOR_PANEL_RIGHT',
    'DOOR_SILL_LEFT',
    'DOOR_SILL_RIGHT',
    'HOOD_UNDER',
    'TRUNK_UNDER',
    'DECAL_HOOD',
    'DECAL_FRONT_WINDOW',
    'DECAL_REAR_WINDOW',
    'DECAL_LEFT_DOOR',
    'DECAL_RIGHT_DOOR',
    'DECAL_LEFT_QUARTER',
    'DECAL_RIGHT_QUARTER',
    'WIDEBODY_DECAL_LEFT_DOOR',
    'WIDEBODY_DECAL_RIGHT_DOOR',
    'WIDEBODY_DECAL_LEFT_QUARTER',
    'WIDEBODY_DECAL_RIGHT_QUARTER',
]
# the NFSU2 cars whose TOP draws its FULLROOF meshes instead of the ROOF ones with a roof scoop (speed2.exe 0x60c850)
NFSU2_FULL_ROOF_CARS = ['240SX', 'CIVIC', 'RSX', 'G35']
# the slots a wide body kit sets to its own parts (`<CAR>_KITW0<n>_<slot>`, the decals `<CAR>_WIDE<n>_DECAL_<place>_RECT_
# MEDIUM`) and hides (speed2.exe 0x61bcd0)
NFSU2_WIDE_BODY_SET_SLOTS = [
    'DOOR_LEFT',
    'DOOR_RIGHT',
    'DOOR_PANEL_LEFT',
    'DOOR_PANEL_RIGHT',
    'DOOR_SILL_LEFT',
    'DOOR_SILL_RIGHT',
]
NFSU2_WIDE_BODY_DECAL_SLOTS = [
    'WIDEBODY_DECAL_LEFT_DOOR',
    'WIDEBODY_DECAL_RIGHT_DOOR',
    'WIDEBODY_DECAL_LEFT_QUARTER',
    'WIDEBODY_DECAL_RIGHT_QUARTER',
]
NFSU2_WIDE_BODY_HIDDEN_SLOTS = [
    'FRONT_BUMPER',
    'REAR_BUMPER',
    'SKIRT',
    'BODY',
    'DECAL_LEFT_DOOR',
    'DECAL_RIGHT_DOOR',
    'DECAL_LEFT_QUARTER',
    'DECAL_RIGHT_QUARTER',
]

_SHARED_MESH_NAMES: Dict[str, Tuple[tuple, Dict[int, str]]] = {}


def nfsu_file_mesh_names(path: str) -> Dict[int, str]:
    """The full mesh names of a car geometry file (`nfsu_car_mesh_names`) by mesh id, cached until the file changes;
    empty for none"""
    from library import require_file
    from resources.blackbox.geometries.nfsu import nfsu_car_mesh_names

    if not path or not os.path.isfile(path):
        return {}
    stat = os.stat(path)
    key = (stat.st_mtime_ns, stat.st_size)
    cached = _SHARED_MESH_NAMES.get(path)
    if cached and cached[0] == key:
        return cached[1]
    try:
        (_, _, data) = require_file(path)
        names = nfsu_car_mesh_names(data) if 'chunks' in data else {}
    except Exception:
        traceback.print_exc()
        names = {}
    _SHARED_MESH_NAMES[path] = (key, names)
    return names


def nfsu2_slot_groups(car_data: NfsuCarData, car: str, slot: str) -> List[int]:
    """The hashes of the part groups an NFSU2 car slot offers parts of, in order (speed2.exe 0x6101e0): the car's own
    (its name's hash) and a shared one (SPOILER, WHEELS...), or the override of a car (the hatchbacks' spoilers...)"""
    from resources.blackbox.nfsu_cars import NFSU2_CAR_SLOTS
    from serializers.geometries import bin_hash

    index = NFSU2_CAR_SLOTS.index(slot)
    car_hash = bin_hash(car)
    groups = car_data.slot_group_overrides.get((car_hash, index))
    if groups is None:
        groups = car_data.slot_groups[index] if index < len(car_data.slot_groups) else [0xFFFFFFFF, 0]
    return [car_hash if x == 0xFFFFFFFF else x for x in groups if x]


def nfsu2_slot_parts(car_data: NfsuCarData, car: str, slot: str) -> List[dict]:
    """The parts an NFSU2 car slot offers for the car (speed2.exe 0x61b980 / 0x61b670): those of its part slot in its
    groups, in the database's order, but the car's own parts with EXCLUDE_UG1 on a car of NFSU's, EXCLUDE_UG2 on one
    new in NFSU2, EXCLUDE_SUV on an SUV; the rims (WHEEL) those fitting the car type's tyre and rim sizes (0x632de0).
    A traffic car (car type `kind` 2) has its own parts only (no shop)"""
    from resources.blackbox.nfsu_cars import (
        NFSU2_CAR_SLOTS,
        NFSU2_CAR_SLOT_PART_SLOTS,
        NFSU2_SUV_CARS,
        NFSU2_UG1_CARS,
        NFSU2_UG2_CARS,
    )
    from serializers.geometries import bin_hash

    part_slot = NFSU2_CAR_SLOT_PART_SLOTS[NFSU2_CAR_SLOTS.index(slot)]
    car_hash = bin_hash(car)
    excluded = {
        'EXCLUDE_UG1': car in NFSU2_UG1_CARS,
        'EXCLUDE_UG2': car in NFSU2_UG2_CARS,
        'EXCLUDE_SUV': car in NFSU2_SUV_CARS,
    }
    car_type = car_data.car_types.get(car)
    traffic = bool(car_type) and car_type['kind'] == 2
    parts = []
    for group in nfsu2_slot_groups(car_data, car, slot):
        if traffic and group != car_hash:
            continue
        for part in nfsu_car_parts_of_group(car_data, group, car if group == car_hash else None):
            if part['slot'] != part_slot:
                continue
            attributes = part['attributes']
            if group == car_hash and any(attributes.get(k) and v for k, v in excluded.items()):
                continue
            if part_slot == 28 and group != car_hash and car_type:
                size, inner = attributes.get('OUTER_RADIUS'), attributes.get('INNER_RADIUS', 0)
                if size != car_type['tyre_size'] or not car_type['min_rim_size'] <= inner <= car_type['max_rim_size']:
                    continue
            parts.append(part)
    return parts


def nfsu_car_parts_of_group(car_data: NfsuCarData, group: int, car: Optional[str]) -> List[dict]:
    """The parts of a group (a car's when `car` names it: `nfsu_car_parts`) in the database's order"""
    if car is not None:
        return nfsu_car_parts(car_data, car)
    return [x for x in car_data.parts if x['car'] == group]


def nfsu2_wheel_brands(car_data: NfsuCarData) -> Dict[int, str]:
    """The rim brands (WHEEL_MANUFACTURER parts: BBS, ENKEI...) by name hash: a rim's BRAND_NAME, the start of its mesh
    names and of its file CARS/WHEELS/GEOMETRY_<brand>.BIN"""
    from serializers.geometries import bin_hash

    return {bin_hash(x['name']): x['name'] for x in car_data.parts if x['slot'] == 67 and x['name']}


def nfsu2_part_file(car_data: NfsuCarData, car: str, part: dict) -> Optional[str]:
    """The file of a shared NFSU2 part's meshes relative to the CARS folder (`SPOILER/GEOMETRY.BIN`, the rims
    `WHEELS/GEOMETRY_<brand>.BIN`), None for the car's own"""
    from resources.blackbox.nfsu_cars import NFSU2_CAR_PART_GROUPS
    from serializers.geometries import bin_hash

    if part['car'] == bin_hash(car):
        return None
    if part['slot'] == 28:
        brand = nfsu2_wheel_brands(car_data).get(part['attributes'].get('BRAND_NAME'))
        return f'WHEELS/GEOMETRY_{brand}.BIN' if brand else None
    group = next((x for x in NFSU2_CAR_PART_GROUPS if bin_hash(x) == part['car']), None)
    return f'{group}/GEOMETRY.BIN' if group else None


def nfsu2_part_mesh_names(car_data: NfsuCarData, part: dict, names: Dict[int, str]) -> List[Optional[str]]:
    """The mesh names of an NFSU2 part's 2 mesh groups x levels of detail A..D (None for none): the templated names
    (the group's name or the rim's brand, the model table's texts, the letter), else those of `names` (mesh id ->
    name of the file holding them)"""
    model = part.get('model_entry')
    if model is None:
        return [None] * 8
    result = []
    for i, value in enumerate(model['values']):
        if value == 0xFFFFFFFF:
            result.append(None)
        elif model['templated']:
            prefix = ''
            if part['templated'] == 1:
                prefix = part['car_name'] or ''
            elif part['templated'] == 2:
                prefix = nfsu2_wheel_brands(car_data).get(part['attributes'].get('BRAND_NAME'), '')
            middle = car_data.text(model['base']) if model['base'] != 0xFFFF else ''
            result.append(f'{prefix}{middle or ""}{car_data.text(value) or ""}_{"ABCD"[i % 4]}')
        else:
            result.append(names.get(value))
    return result


def nfsu2_car_slots(car_data: NfsuCarData, car: str, mesh_names: Dict[int, str], cars_folder: str) -> List[dict]:
    """car.json `slots` of an NFSU2 car: the offered slots (`NFSU2_OFFERED_SLOTS`) and those following them, each
    `slot` (car slot), `stock` (the first part of level 0, speed2.exe 0x637040; the wide body kit "NO WIDEBODY"), `offered`,
    `parts` (`name`, `part`, `level`, `index` (the per-slot number), `meshes`: mesh names of mesh groups 0 and 1 x
    levels of detail A..D, `file` (the shared ones', relative to the CARS folder), `brand` and `size` (rims), `carbon`
    (a carbon fibre copy), `sets` (slot ->
    part index: the wide body kit's doors, the hood's hood under), `hides` (slots)). Parts with no meshes in the files
    are left out, but those of level 0 (no roof scoop, no wide body)"""
    from serializers.geometries import bin_hash

    from library.utils import path_join

    brands = nfsu2_wheel_brands(car_data)
    slots = []
    for slot in NFSU2_OFFERED_SLOTS + NFSU2_FOLLOWING_SLOTS:
        parts = []
        for part in nfsu2_slot_parts(car_data, car, slot):
            file = nfsu2_part_file(car_data, car, part)
            names = mesh_names if file is None else nfsu_file_mesh_names(path_join(cars_folder, *file.split('/')))
            meshes = nfsu2_part_mesh_names(car_data, part, names)
            known = set(names.values())
            meshes = [x if x in known else None for x in meshes]
            if not any(meshes) and part['level'] != 0:
                continue
            parts.append(
                {
                    'name': (part['name'] or '').strip(),
                    'part': f'{part["part"]:08X}',
                    'level': part['level'],
                    'index': part['index'],
                    'meshes': meshes,
                    'file': file,
                    **({'brand': brands.get(part['attributes'].get('BRAND_NAME'))} if part['slot'] == 28 else {}),
                    **(
                        {
                            'size': [part['attributes'].get('INNER_RADIUS'), part['attributes'].get('OUTER_RADIUS')],
                        }
                        if part['slot'] == 28
                        else {}
                    ),
                    'hides': [],
                    'sets': {},
                    # a carbon fibre copy (the hoods, spoilers, roof scoops, mirrors of the shop's carbon choice)
                    **({'carbon': True} if part['attributes'].get('CARBONFIBRE') else {}),
                    **(
                        {'texture_name': part['attributes'].get('TEXTURE_NAME')}
                        if slot in NFSU2_LIGHT_SLOTS and part['attributes'].get('TEXTURE_NAME')
                        else {}
                    ),
                    'part_hash': part['part'],
                    'attributes': part['attributes'],
                }
            )
        if not parts:
            continue
        stock = next((i for i, x in enumerate(parts) if x['level'] == 0), None)
        slots.append({'slot': slot, 'stock': stock, 'offered': slot in NFSU2_OFFERED_SLOTS, 'parts': parts})
    by_slot = {x['slot']: x for x in slots}

    def index_of(slot: str, part_hash: int) -> Optional[int]:
        parts = by_slot[slot]['parts'] if slot in by_slot else []
        return next((i for i, x in enumerate(parts) if x['part_hash'] == part_hash), None)

    for part in by_slot.get('WIDE_BODY', {}).get('parts', []):
        n = part['index']
        if part['level'] > 0:
            part['sets'] = {
                slot: index_of(slot, bin_hash(f'{car}_KITW0{n}_{slot}'))
                for slot in NFSU2_WIDE_BODY_SET_SLOTS
                if slot in by_slot
            }
            for slot in NFSU2_WIDE_BODY_DECAL_SLOTS:
                place = slot[len('WIDEBODY_DECAL_') :]
                if slot in by_slot:
                    part['sets'][slot] = index_of(slot, bin_hash(f'{car}_WIDE{n}_DECAL_{place}_RECT_MEDIUM'))
            part['hides'] = list(NFSU2_WIDE_BODY_HIDDEN_SLOTS)
        else:
            part['sets'] = {slot: 0 for slot in NFSU2_WIDE_BODY_SET_SLOTS if slot in by_slot}
            part['hides'] = ['WIDE_BODY', *NFSU2_WIDE_BODY_DECAL_SLOTS]
    for part in by_slot.get('HOOD', {}).get('parts', []):
        under = part['attributes'].get('HOODUNDER')
        if 'HOOD_UNDER' in by_slot:
            part['sets'] = {'HOOD_UNDER': index_of('HOOD_UNDER', under) if under else 0}
    for slot in slots:
        for part in slot['parts']:
            del part['part_hash'], part['attributes']
    return slots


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
    DUMMY_SKIN1. NFSU2 (the database's game): its paints, vinyls and vinyl colours (PAINT, VINYL, VINYL_PAINT parts),
    the mask's green, its swatches"""
    from PIL import Image

    from serializers.geometries import bin_hash

    dummy = nfsu_file_texels(shared_textures_path, {bin_hash('DUMMY_SKIN1')}).get(bin_hash('DUMMY_SKIN1'))
    if dummy is None:
        return None
    paint_hex = options.get('paint')
    if not paint_hex and car_data and car in car_data.car_types:
        paint_hex = f'{car_data.car_types[car]["default_paint"]:08X}'
    paint = nfsu_part_by_hash(car_data, 'BASE_PAINT', paint_hex)
    nfsu2 = bool(car_data) and car_data.game == 'nfsu2'
    colour_slot = 'VINYL_PAINT' if nfsu2 else 'BASE_PAINT'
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
                colours = [nfsu_part_by_hash(car_data, colour_slot, x) for x in (layer.get('colors') or [])[:3]]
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
        mask_channel=1 if nfsu2 else 2,
        swatches=NFSU2_SKIN_SWATCHES if nfsu2 else NFSU_SKIN_SWATCHES,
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


# NFSU2's light slots of the meshes' texture lists (speed2.exe 0x631e20 / 0x60c940): `<light>_<side>` shows
# `<H>_OFF`, `<light>_GLASS_<side>` `<H>_GLASS_OFF`, `<H>` the TEXTURE_NAME of the HEADLIGHT / BRAKELIGHT part drawing
# it (a hash continued with the ending; HEADLIGHT / BRAKELIGHT without one), braking or not (no `_ON` textures in the
# PC files); the centre brake light `<CAR>_CENTRE_BRAKELIGHT_OFF`
NFSU2_LIGHT_SLOTS = {
    'HEADLIGHT': ('LEFT', 'RIGHT'),
    'BRAKELIGHT': ('LEFT', 'RIGHT'),
}


def nfsu2_light_textures(car: str, slots: List[dict]) -> Dict[Optional[str], Dict[int, int]]:
    """The textures NFSU2's light slots show (`NFSU2_LIGHT_SLOTS`) by mesh name (those of the light parts of `slots`,
    `nfsu2_car_slots`; None: the meshes of no light part, with the stock parts' textures): slot hash -> texture hash"""
    from serializers.geometries import bin_hash

    def slot_textures(light: str, base: int) -> Dict[int, int]:
        textures = {}
        for side in NFSU2_LIGHT_SLOTS[light]:
            textures[bin_hash(f'{light}_{side}')] = bin_hash('_OFF', base)
            textures[bin_hash(f'{light}_GLASS_{side}')] = bin_hash('_GLASS_OFF', base)
        return textures

    centre = bin_hash(f'{car}_CENTRE_BRAKELIGHT_OFF')
    stock = {bin_hash('BRAKELIGHT_CENTRE'): centre, bin_hash('BRAKELIGHT_GLASS_CENTRE'): centre}
    by_mesh: Dict[Optional[str], Dict[int, int]] = {}
    for slot in slots:
        light = slot['slot']
        if light not in NFSU2_LIGHT_SLOTS:
            continue
        for i, part in enumerate(slot['parts']):
            textures = slot_textures(light, part.get('texture_name') or bin_hash(light))
            if i == slot['stock']:
                stock.update(textures)
            for mesh in part['meshes']:
                if mesh:
                    by_mesh[mesh] = textures
    for light in NFSU2_LIGHT_SLOTS:
        if not any(x['slot'] == light for x in slots):
            stock.update(slot_textures(light, bin_hash(light)))
    by_mesh[None] = stock
    return {mesh: {**stock, **textures} for mesh, textures in by_mesh.items()}


# NFSU2's run-time textures showing the car skin `<CAR>_SKIN1` (speed2.exe 0x636840: the painted panels'
# CARSKIN_GLOBALCARBONFIBRE, the skirts' and wide bodies' CARSKIN_CARBONFIBRE, the shared parts' GLOBAL_SKIN1, the
# roof scoops' and spoilers' ROOF_SKIN / SPOILER_SKIN; the carbon fibre ones CARBONFIBRE on a carbon kit, not done)
NFSU2_SKIN_SLOTS = [
    '{car}_SKIN1B',
    'CARSKIN_GLOBALCARBONFIBRE',
    'CARSKIN_CARBONFIBRE',
    'GLOBAL_SKIN1',
    'ROOF_SKIN',
    'SPOILER_SKIN',
]


def nfsu2_runtime_slot_names(car: str) -> List[str]:
    """The names of NFSU2's run-time texture slots of a car's meshes: the skin (`NFSU2_SKIN_SLOTS`, `<CAR>_SKIN1`), the
    lights (`NFSU2_LIGHT_SLOTS`, the centre brake light), the windows (`NFSU_WINDOW_SLOTS`)"""
    lights = [
        f'{light}{glass}_{side}'
        for light, sides in NFSU2_LIGHT_SLOTS.items()
        for glass in ('', '_GLASS')
        for side in (*sides, 'CENTRE')
    ]
    return [f'{car}_SKIN1', *[x.format(car=car) for x in NFSU2_SKIN_SLOTS], *lights, *NFSU_WINDOW_SLOTS]


# NFSU2's light flares (speed2.exe 0x6204d0, 0x490920; layers of table 0x7f3cc8): as NFSU's, with `offset` (metres
# the flare moves to the camera), `span` (the sprite's width: 2 x the size), `alpha` (the alpha's factor: 2 x t x A),
# `bulb` (the RGB of the HEADLIGHT_BULB part instead of t x the layer's)
NFSU2_LIGHT_FLARES = {
    'headlight': [
        {
            'texture': 'HEADLIGHTFLAREINNER',
            'size': [0, 64],
            'color': [100, 120, 170, 80],
            'exponent': 1.45,
            'clamp': [0.01, 0.048],
            'offset': 0.8,
            'span': 2,
            'alpha': 2,
            'bulb': True,
        },
        {
            'texture': 'HEADLIGHTFLAREOUTER',
            'size': [28, 28],
            'color': [100, 120, 140, 20],
            'exponent': 3.0,
            'clamp': [0.01, 0.015],
            'offset': 0.8,
            'span': 2,
            'alpha': 2,
            'bulb': True,
        },
    ],
    'brakelight': [
        {
            'texture': 'HEADLIGHTGLOW',
            'size': [20, 30],
            'color': [128, 25, 25, 120],
            'exponent': 0.45,
            'clamp': [0.01, 0.03],
            'offset': 0.2,
            'span': 2,
            'alpha': 2,
            'bulb': False,
        },
    ],
}
# the headlight flares' RGB without a HEADLIGHT_BULB part (speed2.exe 0x6204d0)
NFSU2_NO_BULB_COLOR = [144, 170, 144]
# the paints the GUI offers for NFSU2's swatch slots (the shop's: the spoiler, roof and mirror in the body paints, the
# exhaust in the muffler ones, the engine in the hose ones, the brakes in the calipers)
NFSU2_SWATCH_PAINTS = {
    'PAINT_SPOILER': ['GLOSS', 'METAL', 'PEARL'],
    'PAINT_ROOF': ['GLOSS', 'METAL', 'PEARL'],
    'PAINT_MIRROR': ['GLOSS', 'METAL', 'PEARL'],
    'PAINT_EXHAUST': ['MUFFLER'],
    'PAINT_ENGINE': ['HOSE'],
    'PAINT_BRAKE': ['CALIPER'],
}


def nfsu2_car_choices(car_data: NfsuCarData, car: str, vinyl_hashes: set) -> Dict[str, Any]:
    """car.json's paints and lights of an NFSU2 car (`nfsu_car_json`): `paints` (the PAINT parts of the body paint's,
    the brakes' and rims' groups and the vinyl colours: `nfsu_paint` and `light_material`), `default_paint` (the car
    type's), `default_vinyl_colors` (`NFSU2_DEFAULT_VINYL_COLORS`), `vinyls` (as NFSU's, groups `NFSU2_VINYL_GROUPS`),
    `swatch_paints` (`NFSU2_SWATCH_PAINTS`), `window_tints` (`name`, `part`, `light_material`: the windshield's),
    `default_window_tint`, `bulbs` (the HEADLIGHT_BULB parts: `name`, `part`, `color`), `default_bulb`,
    `no_bulb_color`; `light_material_names` the light materials they name"""
    from serializers.geometries import bin_hash

    light_materials = car_data.light_materials
    material_names = set()

    def material_of(part: dict) -> Optional[str]:
        material = light_materials.get(part['attributes'].get('LIGHT_MATERIAL_NAME'))
        if material is None:
            return None
        material_names.add(material['name'])
        return material['name']

    def first_stock(parts: List[dict]) -> Optional[str]:
        return next((f'{x["part"]:08X}' for x in parts if x['level'] == 0), None)

    paints, seen = [], set()
    for slot in ('BASE_PAINT', 'PAINT_BRAKE', 'PAINT_RIM', 'VINYL_COLOUR0_0'):
        for part in nfsu2_slot_parts(car_data, car, slot):
            if part['part'] not in seen:
                seen.add(part['part'])
                paints.append({**nfsu_paint(part), 'light_material': material_of(part)})
    car_type = car_data.car_types.get(car)
    by_name = {x['name']: x['part'] for x in paints}
    vinyls = []
    for part in nfsu2_slot_parts(car_data, car, 'VINYL_LAYER0'):
        texture = car_data.text(part['attributes'].get('TEXTURE', -1))
        if not texture or not {bin_hash(f'{car}_{texture}'), bin_hash(f'{car}_{texture}_MASK')} <= vinyl_hashes:
            continue
        vinyls.append(
            {
                'name': part['name'],
                'part': f'{part["part"]:08X}',
                'group': NFSU2_VINYL_GROUPS[part['index']] if part['index'] < len(NFSU2_VINYL_GROUPS) else None,
                'remap': bool(part['attributes'].get('REMAP', 0)),
                'colors': part['attributes'].get('NUMREMAPCOLOURS', 0),
            }
        )
    tints = nfsu2_slot_parts(car_data, car, 'WINDOW_TINT')
    bulbs = nfsu2_slot_parts(car_data, car, 'HEADLIGHT_BULB')
    return {
        'paints': paints,
        'default_paint': f'{car_type["default_paint"]:08X}' if car_type else None,
        'default_vinyl_colors': [by_name.get(x) for x in NFSU2_DEFAULT_VINYL_COLORS],
        'vinyls': vinyls,
        'swatch_paints': NFSU2_SWATCH_PAINTS,
        'window_tints': [
            {'name': x['name'], 'part': f'{x["part"]:08X}', 'light_material': material_of(x)} for x in tints
        ],
        'default_window_tint': first_stock(tints),
        'bulbs': [
            {
                'name': x['name'],
                'part': f'{x["part"]:08X}',
                'color': [x['attributes'].get(k, 0) for k in ('RED', 'GREEN', 'BLUE')],
            }
            for x in bulbs
        ],
        'default_bulb': first_stock(bulbs),
        'no_bulb_color': NFSU2_NO_BULB_COLOR,
        'light_material_names': material_names,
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

    # NFSU2's CARSKIN_CARBONFIBRE is the paint's too but on a carbon fibre kit (speed2.exe 0x638190)
    if name_hash in (bin_hash('CARSKIN'), bin_hash('CARSKIN_CARBONFIBRE')):
        return 'CARSKIN'
    material = light_materials.get(name_hash)
    return material['name'] if material else 'DEFAULT'


# the endings of NFSU2's car texture names cut to 23 characters in the packs (the light textures)
NFSU2_TEXTURE_ENDINGS = ['HEADLIGHT_OFF', 'HEADLIGHT_GLASS_OFF', 'BRAKELIGHT_OFF', 'BRAKELIGHT_GLASS_OFF']


def nfsu_texture_full_names(textures: dict, endings: List[str]) -> Dict[int, str]:
    """The full names of the textures (name hash -> (info, ...)) whose stored name is cut: completed by the end of one of
    `endings` overlapping it, checked against the hash"""
    from serializers.geometries import bin_hash

    names = {}
    for texture_id, (info, *_) in textures.items():
        name = info['name']
        if not endings or bin_hash(name) == texture_id:
            continue
        full = next(
            (
                name + ending[k:]
                for ending in endings
                for k in range(1, len(ending))
                if name.endswith(ending[:k]) and bin_hash(name + ending[k:]) == texture_id
            ),
            None,
        )
        if full:
            names[texture_id] = full
    return names


class NfsuCarRendering:
    """What the exports of a car's meshes (`nfsu_car_export`, the shared parts' `nfsu2_shared_part_export`) draw in
    place of the run-time textures: the light slots shown with their default textures (`nfsu_light_slots`), the window
    slots (`NFSU_WINDOW_SLOTS`), the car skin `<CAR>_SKIN1` / `GLOBAL_SKIN1` composited for the default paint without
    vinyls (`nfsu_car_skin_image`; none for a traffic car having its own `<CAR>_SKIN1`)"""

    def __init__(
        self,
        car: str,
        mesh_names: List[str],
        paths: Dict[str, Optional[str]],
        textures: dict,
        slots: Optional[List[dict]] = None,
    ):
        from serializers.geometries import bin_hash

        self.car = car
        self.textures = textures
        self.car_data = nfsu_car_data(paths.get('global'))
        self.game = self.car_data.game if self.car_data else 'nfsu'
        # NFSU2: the light slots' textures by mesh (`nfsu2_light_textures` of the car's slots)
        self.nfsu2_lights = nfsu2_light_textures(car, slots or []) if self.game == 'nfsu2' else {}
        self.light_slots = nfsu_light_slots(mesh_names) if self.game == 'nfsu' else {}
        self.windows = {bin_hash(slot): bin_hash(window) for slot, window in NFSU_WINDOW_SLOTS.items()}
        if self.game == 'nfsu2':
            skin = bin_hash(f'{car}_SKIN1')
            self.windows.update({bin_hash(x.format(car=car)): skin for x in NFSU2_SKIN_SLOTS})
        # traffic cars have a `<CAR>_SKIN1` texture: the game composites none for them (0x580b00)
        self.composited = bin_hash(f'{car}_SKIN1') not in textures
        self.skin = (
            nfsu_car_skin_image(
                car,
                self.car_data,
                paths.get('car_textures'),
                paths.get('shared_textures'),
                paths.get('vinyls'),
                {},
            )
            if self.composited
            else None
        )
        self.images = {}
        if self.skin is not None:
            self.images = {bin_hash(f'{car}_SKIN1'): (f'{car}_SKIN1', self.skin, 'opaque')}
            self.images[bin_hash('GLOBAL_SKIN1')] = self.images[bin_hash(f'{car}_SKIN1')]

    @property
    def light_materials(self) -> Dict[int, dict]:
        return self.car_data.light_materials if self.car_data else {}

    def runtime_texture(self, texture_id: int, mesh) -> int:
        from serializers.geometries import bin_hash

        if texture_id in self.light_slots:
            shown, other, _ = self.light_slots[texture_id]
            return next((bin_hash(x) for x in (shown, other) if bin_hash(x) in self.textures), texture_id)
        if self.nfsu2_lights:
            lights = self.nfsu2_lights.get(mesh.name, self.nfsu2_lights[None])
            if texture_id in lights:
                return lights[texture_id]
        return self.windows.get(texture_id, texture_id)

    def export(self, meshes: list, path: str, settings, also: List[int] = ()) -> Tuple[List[str], Dict[int, str]]:
        """`nfsu_meshes_export` of the meshes (split by light material) with the run-time textures, normals"""
        from serializers.geometries import bin_hash, nfsu_meshes_export

        others = [bin_hash(other) for _, other, _ in self.light_slots.values() if bin_hash(other) in self.textures]
        return nfsu_meshes_export(
            meshes,
            self.textures,
            path,
            settings,
            normals=True,
            runtime_texture=self.runtime_texture,
            images=self.images,
            also=others + list(also),
            texture_names={
                **{bin_hash(x): x for names in self.light_slots.values() for x in names[:2]},
                **nfsu_texture_full_names(self.textures, NFSU2_TEXTURE_ENDINGS if self.game == 'nfsu2' else []),
            },
        )


def nfsu_car_export(data: dict, path: str, id: str, settings, paths: Dict[str, Optional[str]]) -> List[str]:
    """The export of an NFS Underground / NFSU2 car GEOMETRY.BIN (`data`) to `path`, reading the files of `paths` (keys
    `car_textures`, `shared_textures`, `global`, `vinyls`): geometry.obj (`NfsuCarRendering`, the meshes under their
    full names `nfsu_car_mesh_names`, split by light material) and car.json (`nfsu_car_json`)"""
    import json

    from library.utils import path_join
    from library.utils.id import id_to_path
    from resources.blackbox.geometries.nfsu import nfsu_car_mesh_names
    from serializers.geometries import bin_hash, find_nfsu_car_textures, nfsu_bundle_texture_index, nfsu_geometry_meshes

    car = os.path.basename(os.path.dirname(id_to_path(id))).upper()
    meshes = nfsu_geometry_meshes(data)
    names = nfsu_car_mesh_names(data)
    for mesh in meshes:
        mesh.name = names.get(mesh.mesh_id, mesh.name)
    textures = find_nfsu_car_textures('', [paths.get(x) for x in ('car_textures', 'shared_textures', 'global')])
    car_data = nfsu_car_data(paths.get('global'))
    cars_folder = os.path.dirname(os.path.dirname(id_to_path(id)))
    slots = (
        nfsu2_car_slots(car_data, car, names, cars_folder)
        if car_data and car_data.game == 'nfsu2' and meshes and meshes[0].game == 'nfsu2'
        else None
    )
    rendering = NfsuCarRendering(car, [x.name for x in meshes], paths, textures, slots)
    meshes = nfsu_split_by_light_material(meshes, rendering.light_materials)
    flare_table = NFSU2_LIGHT_FLARES if slots is not None else NFSU_LIGHT_FLARES
    flares = [bin_hash(x['texture']) for layers in flare_table.values() for x in layers]
    written, exported = rendering.export(meshes, path, settings, also=[x for x in flares if x in textures])
    vinyls = paths.get('vinyls')
    vinyl_hashes = set(nfsu_bundle_texture_index(vinyls)) if vinyls and os.path.isfile(vinyls) else set()
    info = nfsu_car_json(
        car,
        data,
        meshes,
        textures,
        exported,
        rendering.car_data,
        rendering.light_slots,
        vinyl_hashes,
        rendering.runtime_texture,
        rendering.skin is not None,
        cars_folder,
        slots,
    )
    info_path = path_join(path, 'car.json')
    with open(info_path, 'w') as f:
        json.dump(info, f)
    return written + [info_path]


# a shared part file of NFSU2 (relative to the CARS folder: `SPOILER/GEOMETRY.BIN`, `WHEELS/GEOMETRY_BBS.BIN`)
_NFSU2_SHARED_PART_FILE = re.compile(r'[A-Z0-9_]+/GEOMETRY(_[A-Z0-9]+)?\.BIN', re.IGNORECASE)


def nfsu2_shared_part_export(
    car: str,
    cars_folder: str,
    file: str,
    meshes_wanted: List[str],
    path: str,
    settings,
    paths: Dict[str, Optional[str]],
) -> List[str]:
    """The export of the meshes `meshes_wanted` (full names) of a shared NFSU2 part file `file` (relative to the CARS
    folder `cars_folder`, `nfsu2_part_file`) to `path`, the car's files `paths`: geometry.obj as the car's (`NfsuCarRendering`, textures
    also of the TEXTURES.BIN next to the file: the rims') and part.json (`objects` and `light_materials` as car.json's,
    `markers`: those of the meshes, as car.json's)"""
    import json

    from library import require_file
    from library.utils import path_join
    from library.utils.file_utils import find_files_case_insensitive
    from resources.blackbox.geometries.nfsu import nfsu_car_markers, nfsu_car_mesh_names
    from serializers.geometries import find_nfsu_car_textures, nfsu_car_marker_name, nfsu_geometry_meshes

    if not _NFSU2_SHARED_PART_FILE.fullmatch(file):
        raise ValueError(f'No shared part file {file}')
    found = find_files_case_insensitive([path_join(cars_folder, *file.split('/'))])
    if not found:
        return []
    (_, _, data) = require_file(found[0])
    names = nfsu_car_mesh_names(data)
    wanted = set(meshes_wanted)
    meshes = []
    for mesh in nfsu_geometry_meshes(data):
        mesh.name = names.get(mesh.mesh_id, mesh.name)
        if mesh.name in wanted:
            meshes.append(mesh)
    # most shared folders have an empty TEXTURES.BIN (their textures are in CARS/TEXTURES.BIN), WHEELS the rims'
    folder_textures = find_files_case_insensitive([path_join(os.path.dirname(found[0]), 'TEXTURES.BIN')])
    texture_paths = [paths.get('car_textures'), paths.get('shared_textures'), *folder_textures, paths.get('global')]
    textures = find_nfsu_car_textures('', texture_paths)
    rendering = NfsuCarRendering(car, [x.name for x in meshes], paths, textures)
    meshes = nfsu_split_by_light_material(meshes, rendering.light_materials)
    written, exported = rendering.export(meshes, path, settings)
    objects, used_materials = nfsu_car_objects(
        meshes, textures, exported, rendering.light_materials, rendering.runtime_texture
    )
    markers = [
        {'name': nfsu_car_marker_name(marker['name_hash']), 'mesh': names.get(mesh_id), 'matrix': marker['matrix']}
        for _, mesh_id, marker in nfsu_car_markers(data)
        if names.get(mesh_id) in wanted
    ]
    info = {
        'objects': objects,
        'light_materials': {name: nfsu_light_material_params(x, 0x180) for name, x in sorted(used_materials.items())},
        'markers': markers,
    }
    info_path = path_join(path, 'part.json')
    with open(info_path, 'w') as f:
        json.dump(info, f)
    return written + [info_path]


def nfsu_car_objects(
    meshes: list, textures: dict, exported: Dict[int, str], light_materials: Dict[int, dict], runtime_texture
) -> Tuple[Dict[str, dict], Dict[str, dict]]:
    """car.json `objects` of exported meshes (`nfsu_car_json`) and the light materials they use by name (DEFAULT too)"""
    from serializers.geometries import nfsu_object_effect, nfsu_texture_shading

    materials_by_name = {x['name']: x for x in light_materials.values()}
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
    if 'DEFAULT' in materials_by_name:
        used_materials['DEFAULT'] = materials_by_name['DEFAULT']
    return objects, used_materials


def nfsu_car_json(
    car,
    data,
    meshes,
    textures,
    exported,
    car_data,
    light_slots,
    vinyl_hashes,
    runtime_texture,
    composited,
    cars_folder: Optional[str] = None,
    nfsu2_slots: Optional[List[dict]] = None,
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
    from serializers.geometries import bin_hash, nfsu_car_marker_name

    light_materials = car_data.light_materials if car_data else {}
    materials_by_name = {x['name']: x for x in light_materials.values()}
    default_material = materials_by_name.get('DEFAULT')
    objects, used_materials = nfsu_car_objects(meshes, textures, exported, light_materials, runtime_texture)

    mesh_names = nfsu_car_mesh_names(data)
    slots, paints, vinyls = [], [], []
    default_paint = None
    nfsu2 = {}
    if car_data and car_data.game == 'nfsu2':
        slots = nfsu2_slots if nfsu2_slots is not None else []
        nfsu2 = nfsu2_car_choices(car_data, car, vinyl_hashes)
        for name in nfsu2.pop('light_material_names'):
            if name in materials_by_name:
                used_materials[name] = materials_by_name[name]
        paints, vinyls, default_paint = nfsu2.pop('paints'), nfsu2.pop('vinyls'), nfsu2.pop('default_paint')
    elif car_data:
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
    if car_data and car_data.game == 'nfsu':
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
        for kind, layers in (NFSU2_LIGHT_FLARES if nfsu2 else NFSU_LIGHT_FLARES).items()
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
    game = meshes[0].game if meshes else 'nfsu'
    return {
        'format_version': 1,
        'game': game,
        'car': car,
        # NFSU2: the cars drawing the TOP's FULLROOF meshes with a roof scoop (speed2.exe 0x60c850)
        **({'full_roof': car in NFSU2_FULL_ROOF_CARS} if game == 'nfsu2' else {}),
        'mesh_chunks': mesh_chunks,
        'texture_names': {
            # NFSU2: the run-time slots' names too (they are no texture of the files)
            **({str(bin_hash(x)): x for x in nfsu2_runtime_slot_names(car)} if game == 'nfsu2' else {}),
            **{str(texture_id): name for texture_id, name in exported.items() if name != 'untextured'},
        },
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
        **nfsu2,
    }
