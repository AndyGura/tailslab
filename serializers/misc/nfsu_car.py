"""NFS Underground car export (`NfsuBinGeometrySerializer`, CARS/<car>/GEOMETRY.BIN), from Speed1.exe v1.4 (nfs-web
`decomp/nfsu`): the car's parts by slot (the part database of GLOBAL/GLOBALB, `NfsuCarPartDatabase`), the shading of
each object (its light material, `NfsuLightMaterial`, as 0x40fae0 sets the car effect's parameters), the wheels of the
car type (`NfsuCarTypeInfo`), the lights and exhausts at the markers, and the car skin: the run time texture
`<CAR>_SKIN1` of the painted meshes, composited from the paint, the vinyls and the door lines (`nfsu_car_skin`)"""

import os
import re
import traceback
from typing import Any, Dict, List, Optional, Set, Tuple

import numpy as np

from serializers.misc.nfsmw_attributes import nfsmw_car_wheels, nfsmw_vault
from resources.blackbox.nfsu_cars import (
    NFSMW_CAR_PART_GROUPS,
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
NFSU_PAINT_CATEGORIES = [
    'GLOSS',
    'METAL',
    'PEARL',
    'VINYL',
    'CALIPER',
    'MUFFLER',
    'RIMS',
    'HOSES',
    'RIM',
    'HOSE',
    'COP',
    'TRAFFIC',
]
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
# NFSMW's vinyl groups by a vinyl part's `index` (speed.exe 0x7a6540, the shop's categories; 8 not offered: the
# Blacklist rivals')
NFSMW_VINYL_GROUPS = ['Flame', 'Tribal', 'Stripe', 'Race flag', 'National flag', 'Body', 'Unique', 'Contest', 'Other']
# the colours NFSMW's vinyl layer starts with (speed.exe 0x7594a0: VINYL_L2_COLOR11 is no part, the slot stays empty)
NFSMW_DEFAULT_VINYL_COLORS = ['VINYL_L1_COLOR01', 'VINYL_L1_COLOR03', 'VINYL_L2_COLOR11']
# the colours a vinyl layer starts with (speed2.exe 0x637040; the 4th is never used)
NFSU2_DEFAULT_VINYL_COLORS = ['VINYL_L1_COLOR09', 'VINYL_L1_COLOR02', 'VINYL_L2_COLOR11']


class NfsuCarData:
    """The car data of a GLOBALB bundle (`NfsuChunkBundle` data, also inside its JDLZ wrapper): light materials by name
    hash, car types by name, parts (`NfsuCarPart` fields, `name` the shown name, `attributes` by attribute name or
    hash). NFSU2's and NFSMW's part database (`Nfsu2CarPartDatabase`) gives its parts in the same form: `car` the hash
    of the car or group, `car_name` its name, `level` and `index` (the group) of `level_group`, `model_entry` its model
    table entry (the meshes' names: `nfsu2_part_mesh_names`; no `meshes`); `game` "nfsu", "nfsu2" or "nfsmw" """

    def __init__(self, bundle: dict):
        from resources.blackbox.chunks import find_chunks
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

        chunks = bundle.get('chunks', [])
        for data in find_chunks(chunks, 0x00135200):
            if 'name_hash' in data:
                self.light_materials[data['name_hash']] = data
        for data in find_chunks(chunks, 0x00034600):
            self.car_types.update({x['name']: x for x in data.get('car_types', [])})
        databases = [
            {x['data'].get('chunk_id'): x['data'] for x in data['sub_chunks']}
            for data in find_chunks(chunks, 0x80034602)
            if 'sub_chunks' in data
        ]
        for data in find_chunks(chunks, 0x00034607):
            if 'groups' in data:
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
            # NFSMW's model entries have one mesh of 5 levels of detail
            models = subs[0x3460A]['models']
            self.game = 'nfsmw' if models and len(models[0]['values']) == 5 else 'nfsu2'
            self.name_scale = 4
            lists = subs[0x3460C]['values']
            car_hashes = subs[0x3460B]['hashes']
            names_by_hash = {bin_hash(x): x for x in [*self.car_types, *NFSU2_CAR_PART_GROUPS, *NFSMW_CAR_PART_GROUPS]}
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
                    }
                )

    def text(self, offset: int) -> Optional[str]:
        return nfsu_car_part_name(self.names, offset * self.name_scale)


def nfsu2_lod_letter(model: dict, index: int) -> str:
    """The level of detail letter of value `index` of a model table entry: NFSU2's 2 meshes x A..D, NFSMW's A..E"""
    return 'ABCDE'[index] if len(model['values']) == 5 else 'ABCD'[index % 4]


_CAR_DATA: Dict[str, Tuple[dict, int, NfsuCarData]] = {}


def nfsu_car_data(path: Optional[str]) -> Optional[NfsuCarData]:
    """The car data of GLOBALB (`NfsuCarData`) as its tree in the file cache has it (a GLOBALB open in a tab: with its
    unsaved changes), cached until that tree or a change of the files' trees (`ChangeExecutor.revision`) is another;
    None for none"""
    from library import require_file
    from library.changes_service import ChangeExecutor

    if not path or not os.path.isfile(path):
        return None
    try:
        (_, _, tree) = require_file(path)
        cached = _CAR_DATA.get(path)
        if cached and cached[0] is tree and cached[1] == ChangeExecutor.revision:
            return cached[2]
        data = tree['data'] if 'chunks' not in tree and isinstance(tree.get('data'), dict) else tree
        car_data = NfsuCarData(data)
    except Exception:
        traceback.print_exc()
        return None
    _CAR_DATA[path] = (tree, ChangeExecutor.revision, car_data)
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
    from resources.blackbox.chunks import find_chunk, find_chunks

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
    for pack in find_chunks(data.get('chunks', []), 0xB3300000):
        if len(found) == len(name_hashes):
            break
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
    """The parts of the car `car` (by its name hash), in the database's order; NFSU2's and NFSMW's named by `car` (their
    meshes templated by it) when the database has no car type of that name"""
    from serializers.geometries import bin_hash

    car_hash = bin_hash(car)
    parts = []
    for part in car_data.parts:
        if part['car'] != car_hash:
            continue
        if car_data.game in ('nfsu2', 'nfsmw') and part['car_name'] is None:
            part = {**part, 'car_name': car}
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
    if car_data.game in ('nfsu2', 'nfsmw'):
        part_slots = nfsu2_slot_tables(car_data.game)[1]
        slot_index = part_slots.index(_NFSU2_PART_SLOT_ALIASES.get(slot, slot))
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
# the car slots NFSMW's GUI offers parts of (speed.exe: the shop 0x7af4f0) and the geometry slots following them (the
# damage zones and decal places by the body kit, 0x756e90; the cops' DAMAGE_* bodies; trailers' and the helicopter's
# attachments)
NFSMW_OFFERED_SLOTS = ['BODY', 'SPOILER', 'ROOF', 'HOOD', 'FRONT_WHEEL']
NFSMW_BODY_KIT_SLOTS = [
    *[f'DAMAGE0_{x}' for x in ('FRONT', 'FRONTLEFT', 'FRONTRIGHT', 'REAR', 'REARLEFT', 'REARRIGHT')],
    *[f'DECAL_{x}_RECT_MEDIUM' for x in ('LEFT_DOOR', 'RIGHT_DOOR', 'LEFT_QUARTER', 'RIGHT_QUARTER')],
]
NFSMW_FOLLOWING_SLOTS = [
    'BASE',
    *[
        f'DAMAGE_{x}'
        for x in (
            'FRONT_WINDOW',
            'BODY',
            'COP_LIGHTS',
            'COP_SPOILER',
            'FRONT_WHEEL',
            'LEFT_BRAKELIGHT',
            'RIGHT_BRAKELIGHT',
            'LEFT_HEADLIGHT',
            'RIGHT_HEADLIGHT',
            'HOOD',
            'BUSHGUARD',
            'FRONT_BUMPER',
            'RIGHT_DOOR',
            'RIGHT_REAR_DOOR',
            'TRUNK',
            'REAR_BUMPER',
            'REAR_LEFT_WINDOW',
            'FRONT_LEFT_WINDOW',
            'FRONT_RIGHT_WINDOW',
            'REAR_RIGHT_WINDOW',
            'LEFT_DOOR',
            'LEFT_REAR_DOOR',
        )
    ],
    'FRONT_BRAKE',
    'REAR_BRAKE',
    'FRONT_LEFT_WINDOW',
    'FRONT_RIGHT_WINDOW',
    'FRONT_WINDOW',
    'REAR_LEFT_WINDOW',
    'REAR_RIGHT_WINDOW',
    'REAR_WINDOW',
    'INTERIOR',
    'LEFT_BRAKELIGHT',
    'LEFT_BRAKELIGHT_GLASS',
    'LEFT_HEADLIGHT',
    'LEFT_HEADLIGHT_GLASS',
    'RIGHT_BRAKELIGHT',
    'RIGHT_BRAKELIGHT_GLASS',
    'RIGHT_HEADLIGHT',
    'RIGHT_HEADLIGHT_GLASS',
    'LEFT_SIDE_MIRROR',
    'RIGHT_SIDE_MIRROR',
    'DRIVER',
    'UNIVERSAL_SPOILER_BASE',
    *[f'ATTACHMENT{n}' for n in range(10)],
    'DECAL_FRONT_WINDOW_WIDE_MEDIUM',
    'DECAL_REAR_WINDOW_WIDE_MEDIUM',
    *NFSMW_BODY_KIT_SLOTS,
]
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
    """The full mesh names of a car geometry file (`nfsu_car_mesh_names`; its folders and name in any letter case) by
    mesh id, cached until the file or an edit of it in the GUI changes; empty for none"""
    from library import require_file
    from library.changes_service import ChangeExecutor
    from library.utils.file_utils import find_file_case_insensitive
    from resources.blackbox.geometries.nfsu import nfsu_car_mesh_names

    path = find_file_case_insensitive(path) if path else None
    if not path:
        return {}
    stat = os.stat(path)
    key = (stat.st_mtime_ns, stat.st_size, ChangeExecutor.revision)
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


def nfsu2_slot_tables(game: str) -> Tuple[List[str], List[str], List[int]]:
    """The car slots, part slots and part slot of each car slot of a game of the version 6 part database: NFSU2's
    (`NFSU2_CAR_SLOTS`...), NFSMW's (`NFSMW_CAR_SLOTS`...)"""
    from resources.blackbox.nfsu_cars import (
        NFSMW_CAR_PART_SLOTS,
        NFSMW_CAR_SLOT_PART_SLOTS,
        NFSMW_CAR_SLOTS,
        NFSU2_CAR_PART_SLOTS,
        NFSU2_CAR_SLOT_PART_SLOTS,
        NFSU2_CAR_SLOTS,
    )

    if game == 'nfsmw':
        return NFSMW_CAR_SLOTS, NFSMW_CAR_PART_SLOTS, NFSMW_CAR_SLOT_PART_SLOTS
    return NFSU2_CAR_SLOTS, NFSU2_CAR_PART_SLOTS, NFSU2_CAR_SLOT_PART_SLOTS


def nfsu2_slot_groups(car_data: NfsuCarData, car: str, slot: str) -> List[int]:
    """The hashes of the part groups an NFSU2 / NFSMW car slot offers parts of, in order (speed2.exe 0x6101e0, speed.exe
    0x7399f0): the car's own (its name's hash) and a shared one (SPOILER, WHEELS...), or the override of a car (the
    hatchbacks' spoilers...)"""
    from serializers.geometries import bin_hash

    index = nfsu2_slot_tables(car_data.game)[0].index(slot)
    car_hash = bin_hash(car)
    groups = car_data.slot_group_overrides.get((car_hash, index))
    if groups is None:
        groups = car_data.slot_groups[index] if index < len(car_data.slot_groups) else [0xFFFFFFFF, 0]
    return [car_hash if x == 0xFFFFFFFF else x for x in groups if x]


def nfsu2_slot_parts(car_data: NfsuCarData, car: str, slot: str, shop: bool = True) -> List[dict]:
    """The parts an NFSU2 car slot offers for the car (speed2.exe 0x61b980 / 0x61b670): those of its part slot in its
    groups, in the database's order, but the car's own parts with EXCLUDE_UG1 on a car of NFSU's, EXCLUDE_UG2 on one
    new in NFSU2, EXCLUDE_SUV on an SUV; the rims (WHEEL) those fitting the car type's tyre and rim sizes (0x632de0).
    A traffic car (car type `kind` 2) has its own parts only (no shop) when `shop` (the geometry slots; its paint is a
    PAINT part). NFSMW (speed.exe 0x747c40): no exclusions, every rim (scaled to the car's tyres); its cops (kind 1)
    their own parts only too"""
    from resources.blackbox.nfsu_cars import NFSU2_SUV_CARS, NFSU2_UG1_CARS, NFSU2_UG2_CARS
    from serializers.geometries import bin_hash

    car_slots, part_slots, slot_map = nfsu2_slot_tables(car_data.game)
    part_slot = slot_map[car_slots.index(slot)]
    nfsu2 = car_data.game == 'nfsu2'
    car_hash = bin_hash(car)
    excluded = {
        'EXCLUDE_UG1': nfsu2 and car in NFSU2_UG1_CARS,
        'EXCLUDE_UG2': nfsu2 and car in NFSU2_UG2_CARS,
        'EXCLUDE_SUV': nfsu2 and car in NFSU2_SUV_CARS,
    }
    car_type = car_data.car_types.get(car)
    # NFSMW's cops (kind 1) are no shop cars either
    traffic = shop and bool(car_type) and car_type['kind'] in ((1, 2) if car_data.game == 'nfsmw' else (2,))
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
            if nfsu2 and part_slot == part_slots.index('WHEEL') and group != car_hash and car_type:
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

    manufacturer = nfsu2_slot_tables(car_data.game)[1].index('WHEEL_MANUFACTURER')
    return {bin_hash(x['name']): x['name'] for x in car_data.parts if x['slot'] == manufacturer and x['name']}


def nfsu2_part_file(car_data: NfsuCarData, car: str, part: dict) -> Optional[str]:
    """The file of a shared NFSU2 / NFSMW part's meshes relative to the CARS folder (`SPOILER/GEOMETRY.BIN`, NFSU2's rims
    `WHEELS/GEOMETRY_<brand>.BIN`, NFSMW's all in `WHEELS/GEOMETRY.BIN`), None for the car's own"""
    from resources.blackbox.nfsu_cars import NFSMW_CAR_PART_GROUPS, NFSU2_CAR_PART_GROUPS
    from serializers.geometries import bin_hash

    if part['car'] == bin_hash(car):
        return None
    if car_data.game == 'nfsu2' and part['slot'] == nfsu2_slot_tables('nfsu2')[1].index('WHEEL'):
        brand = nfsu2_wheel_brands(car_data).get(part['attributes'].get('BRAND_NAME'))
        return f'WHEELS/GEOMETRY_{brand}.BIN' if brand else None
    groups = NFSMW_CAR_PART_GROUPS if car_data.game == 'nfsmw' else NFSU2_CAR_PART_GROUPS
    group = next((x for x in groups if bin_hash(x) == part['car']), None)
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
            result.append(f'{prefix}{middle or ""}{car_data.text(value) or ""}_{nfsu2_lod_letter(model, i)}')
        else:
            result.append(names.get(value))
    return result


# NFSMW: the slots whose shop parts the game draws at a marker of the BASE mesh (speed.exe 0x74e160; without it in car
# space, at the car's origin: inside the body)
NFSMW_MARKER_SLOTS = {'SPOILER': 'SPOILER', 'ROOF': 'ROOF_SCOOP'}


def nfsu2_car_slots(
    car_data: NfsuCarData,
    car: str,
    mesh_names: Dict[int, str],
    cars_folder: Optional[str],
    base_markers: Optional[Set[str]] = None,
) -> List[dict]:
    """car.json `slots` of an NFSU2 / NFSMW car: the offered slots (`NFSU2_OFFERED_SLOTS`, `NFSMW_OFFERED_SLOTS`: the
    body kit, spoiler, roof scoop, hood, rims) and those following them (NFSMW: a body kit sets its damage zones and
    decal places, its `kit` number moves the wheels; a spoiler of `marker2`), each
    `slot` (car slot), `stock` (the first part of level 0, speed2.exe 0x637040; the wide body kit "NO WIDEBODY"), `offered`,
    `parts` (`name`, `part`, `level`, `index` (the per-slot number), `meshes`: mesh names of mesh groups 0 and 1 x
    levels of detail A..D, `file` (the shared ones', relative to the CARS folder), `brand` and `size` (rims), `carbon`
    (a carbon fibre copy), `sets` (slot ->
    part index: the wide body kit's doors, the hood's hood under), `hides` (slots)). Parts with no meshes in the files
    are left out, but those of level 0 (no roof scoop, no wide body). NFSMW: a slot of `NFSMW_MARKER_SLOTS` whose
    marker the car's BASE mesh lacks (`base_markers`, the marker names; BMWM3GTRE46) keeps its stock part only, not
    offered: its shop parts would be drawn inside the body"""
    from serializers.geometries import bin_hash

    from library.utils import path_join

    nfsmw = car_data.game == 'nfsmw'
    offered = NFSMW_OFFERED_SLOTS if nfsmw else NFSU2_OFFERED_SLOTS
    wheel = nfsu2_slot_tables(car_data.game)[1].index('WHEEL')
    brands = nfsu2_wheel_brands(car_data)
    slots = []
    for slot in offered + (NFSMW_FOLLOWING_SLOTS if nfsmw else NFSU2_FOLLOWING_SLOTS):
        parts = []
        unplaced = nfsmw and base_markers is not None and NFSMW_MARKER_SLOTS.get(slot, '') not in base_markers | {''}
        for part in nfsu2_slot_parts(car_data, car, slot):
            if unplaced and part['level'] != 0:
                continue
            file = nfsu2_part_file(car_data, car, part)
            if file is None:
                names = mesh_names
            else:
                names = nfsu_file_mesh_names(cars_folder and path_join(cars_folder, *file.split('/')))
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
                    **({'brand': brands.get(part['attributes'].get('BRAND_NAME'))} if part['slot'] == wheel else {}),
                    **(
                        {
                            'size': [part['attributes'].get('INNER_RADIUS'), part['attributes'].get('OUTER_RADIUS')],
                        }
                        # NFSMW's rim names have their sizes
                        if part['slot'] == wheel and not nfsmw
                        else {}
                    ),
                    # NFSMW: a spoiler drawn at the BASE marker SPOILER2
                    **({'marker2': True} if nfsmw and part['attributes'].get('USEMARKER2') else {}),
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
        slots.append({'slot': slot, 'stock': stock, 'offered': slot in offered and not unplaced, 'parts': parts})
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
    # NFSMW (speed.exe 0x756e90): a body kit's damage zones and decal places, `<CAR>_KITnn_<slot>` of its KITNUMBER
    for part in by_slot.get('BODY', {}).get('parts', []) if nfsmw else []:
        kit = part['attributes'].get('KITNUMBER', 0)
        part['sets'] = {
            slot: index_of(slot, bin_hash(f'{car}_KIT{kit:02d}_{slot}'))
            for slot in NFSMW_BODY_KIT_SLOTS
            if slot in by_slot
        }
        part['kit'] = kit
    for part in by_slot.get('HOOD', {}).get('parts', []) if not nfsmw else []:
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
    the mask's green, its swatches; NFSMW (speed.exe 0x749520 -> 0x73b010) alike without door lines, its 4 swatches the
    body paint's"""
    from PIL import Image

    from serializers.geometries import bin_hash

    dummy = nfsu_file_texels(shared_textures_path, {bin_hash('DUMMY_SKIN1')}).get(bin_hash('DUMMY_SKIN1'))
    if dummy is None:
        return None
    paint_hex = options.get('paint')
    if not paint_hex and car_data and car in car_data.car_types:
        paint_hex = f'{car_data.car_types[car]["default_paint"]:08X}'
    paint = nfsu_part_by_hash(car_data, 'BASE_PAINT', paint_hex)
    game = car_data.game if car_data else 'nfsu'
    nfsu2 = game in ('nfsu2', 'nfsmw')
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
    # NFSMW has no door lines (speed.exe 0x749520)
    door_line = [bin_hash(x) for x in nfsu_car_door_line(car, options.get('door_line', ''))]
    door_textures = nfsu_file_texels(car_textures_path, set(door_line)) if game != 'nfsmw' else {}
    if door_textures and all(x in door_textures for x in door_line):
        layers.append((door_textures[door_line[0]], door_textures[door_line[1]], False, []))
    swatches = {k: nfsu_part_by_hash(car_data, 'BASE_PAINT', v) for k, v in (options.get('swatches') or {}).items()}
    paint_values = nfsu_paint(paint) if paint else None
    skin = nfsu_car_skin(
        dummy,
        paint_values,
        [(c, m, r, [nfsu_paint(x) if x else None for x in colours]) for c, m, r, colours in layers],
        {k: nfsu_paint(v) if v else None for k, v in swatches.items()},
        mask_channel=1 if nfsu2 else 2,
        swatches=NFSU2_SKIN_SWATCHES if game == 'nfsu2' else NFSU_SKIN_SWATCHES,
    )
    return Image.fromarray(skin, 'RGBA')


# the light slots of the meshes' texture lists (Speed1.exe 0x580b00 hashes them, 0x56a130 fills the car's texture
# replacement table, 0x56cae0 sets it each frame, Model_ReplaceTextures 0x53f540 swaps them in by hash whether or not a
# pack holds a texture of the slot's name): `<base>[_GLASS]_<side>` drawn with `<base>[_GLASS]_ON` (headlights, LEFT
# and RIGHT: always) or `_OFF` (brake lights: LEFT and RIGHT `_ON` while the brake is above 0.05, CENTRE always
# `_OFF`); `<base>` the light part's name (its TEXTURE_NAME); a mesh drawing `<base>_OFF` itself never changes
NFSU_LIGHT_SIDES = ('LEFT', 'RIGHT', 'CENTRE')


def nfsu_light_slots(mesh_names: List[str]) -> Dict[int, Tuple[str, str, Optional[str], str]]:
    """Name hash of a light slot texture -> (the slot's name, the texture the game shows in it, the one shown while
    braking (None: none), kind "headlight" / "brakelight"), for the light meshes of `mesh_names`"""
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
                slot = f'{base}{glass}_{side}'
                if kind == 'headlight':
                    # the replacement table has no headlight CENTRE
                    if side != 'CENTRE':
                        slots[bin_hash(slot)] = (slot, on, None, kind)
                else:
                    slots[bin_hash(slot)] = (slot, off, on if side != 'CENTRE' else None, kind)
    return slots


# the window slots of the meshes' texture lists (the car's render info, Speed1.exe 0x56a776): `<window>_<side>` drawn
# with `<window>` while the window is whole (`<window>_DAMAGE0..2` broken, not done)
NFSU_WINDOW_SLOTS = {
    f'{window}_{side}': window
    for window in ('WINDOW', 'WINDOW2')
    for side in ('FRONT', 'REAR', 'LEFT_FRONT', 'LEFT_REAR', 'RIGHT_FRONT', 'RIGHT_REAR')
}


# the damage zones of an NFSU / NFSU2 car (Speed1.exe table 0x6f0400, speed2.exe 0x8036fc), car.json `damage_zones`:
# `name`, `marker` (a zone whose marker is on none of the car's meshes never changes), `thresholds` (the damage values
# of levels 1..3: a zone's level counts those its damage reaches; the viewer's damage is the same for every zone),
# `effect` (the CARFX group fired once on a level change, amounts 0.1 / 0.4 / 1.0 for levels 1..3), `windows` (window
# texture slot -> the texture shown at levels 0..3: `WINDOW_<side>` WINDOW_DAMAGE0..2, NFSU's `WINDOW2_<side>`
# WINDOW2_DAMAGE0..2 (Speed1.exe 0x56ca60), NFSU2's REAR_DEFROSTER with the rear window (speed2.exe 0x615280); the
# exported objects of a window slot are named by it), `hides` (NFSU: part slot -> the level it is not drawn from:
# the side mirrors, the license plate at the REAR_LICENSE_PLATE markers, 0x56dc30 / 0x56f8a7), NFSMW's `shows` (slot ->
# the level it is drawn from), `damaged_parts` (slots taking their next part, the DAMAGE1 one, from level 1)
_NFSU_DAMAGE_WINDOWS = ('FRONT', 'REAR', 'LEFT_FRONT', 'LEFT_REAR', 'RIGHT_FRONT', 'RIGHT_REAR')


def nfsu_damage_zones(game: str, textures: dict) -> List[dict]:
    from serializers.geometries import bin_hash

    def windows(side: str) -> Dict[str, List[str]]:
        result = {}
        for window in ('WINDOW', 'WINDOW2') if game == 'nfsu' else ('WINDOW',):
            damaged = [f'{window}_DAMAGE{n}' for n in range(3)]
            if all(bin_hash(x) in textures for x in damaged):
                result[f'{window}_{side}'] = [f'{window}_{side}', *damaged]
                if game == 'nfsu2' and window == 'WINDOW' and side == 'REAR':
                    result['REAR_DEFROSTER'] = ['REAR_DEFROSTER', *damaged]
        return result

    window = [0.25, 0.5, 0.75] if game == 'nfsu' else [0.05, 0.1, 0.15]
    zones = [
        {'marker': 'LEFT_SIDE_MIRROR', 'thresholds': [0.25, 0.5, 0.75], 'effect': 'CARFX_BREAK_SIDE_MIRROR_LEFT'},
        {'marker': 'RIGHT_SIDE_MIRROR', 'thresholds': [0.25, 0.5, 0.75], 'effect': 'CARFX_BREAK_SIDE_MIRROR_RIGHT'},
        {'marker': 'FRONT_LICENSE_PLATE', 'thresholds': [0.25, 0.5, 0.75], 'effect': 'CARFX_BREAK_LICENSE_PLATE_FRONT'},
        {'marker': 'REAR_LICENSE_PLATE', 'thresholds': [0.25, 0.5, 0.75], 'effect': 'CARFX_BREAK_LICENSE_PLATE_RIGHT'},
        {'marker': 'LEFT_HEADLIGHT', 'thresholds': [0.25, 0.35, 0.5], 'effect': 'CARFX_BREAK_HEADLIGHT_LEFT'},
        {'marker': 'RIGHT_HEADLIGHT', 'thresholds': [0.25, 0.35, 0.5], 'effect': 'CARFX_BREAK_HEADLIGHT_RIGHT'},
        {'marker': 'LEFT_BRAKELIGHT', 'thresholds': [0.25, 0.45, 0.65], 'effect': 'CARFX_BREAK_BRAKELIGHT_LEFT'},
        {'marker': 'RIGHT_BRAKELIGHT', 'thresholds': [0.25, 0.45, 0.65], 'effect': 'CARFX_BREAK_BRAKELIGHT_RIGHT'},
        *[
            {
                'marker': f'{side}_WINDOW',
                'thresholds': [0.15, 0.3, 0.45] if game == 'nfsu2' and side == 'FRONT' else window,
                'effect': 'CARFX_BREAK_WINDSHIELD' if side == 'FRONT' else f'CARFX_BREAK_WINDOW_{side}',
                'windows': windows(side),
            }
            for side in _NFSU_DAMAGE_WINDOWS
        ],
        {'marker': 'RADIATOR', 'thresholds': [0.7, 0.85, 0.95], 'effect': 'CARFX_DAM_RADIATOR'},
    ]
    for zone in zones:
        zone['name'] = zone['marker']
    if game == 'nfsu':
        zones[0]['hides'] = {'LEFT_SIDE_MIRROR': 2}
        zones[1]['hides'] = {'RIGHT_SIDE_MIRROR': 2}
        zones[3]['hides'] = {'LICENSE_PLATE': 2}
    return zones


# the car effects' emitter groups of the viewer (GLOBALB's emitter library, `resources/blackbox/effects.py`): the
# nitrous flames at the exhausts, NFSU's NOS blow-off smoke at the front axle (Speed1.exe 0x4286a0), the breaking glass
# of the damage zones; NFSU2's NOS purge groups are its NOS_PURGE parts' (`nfsu2_nos_purges`)
NFSU_CAR_EFFECT_GROUPS = [
    'CARFX_NITRO',
    'CARFX_NOS_BLOWOFF',
    'CARFX_BREAK_HEADLIGHT_LEFT',
    'CARFX_BREAK_HEADLIGHT_RIGHT',
    'CARFX_BREAK_BRAKELIGHT_LEFT',
    'CARFX_BREAK_BRAKELIGHT_RIGHT',
    'CARFX_BREAK_WINDSHIELD',
    *[f'CARFX_BREAK_WINDOW_{side}' for side in _NFSU_DAMAGE_WINDOWS[1:]],
]


def nfsu_emitter_library(global_path: Optional[str]) -> List[dict]:
    """The emitters of GLOBALB's library (chunk 0x35021 with the instances of 0x35020): `definition` and `matrix`
    (the instance's) each"""
    from library import require_file
    from resources.blackbox.chunks import find_chunk

    if not global_path or not os.path.isfile(global_path):
        return []
    (_, _, data) = require_file(global_path)
    if 'chunks' not in data and isinstance(data.get('data'), dict):
        data = data['data']
    definitions = find_chunk(data.get('chunks', []), 0x35021)
    instances = find_chunk(data.get('chunks', []), 0x35020)
    if not definitions or not instances or 'definitions' not in definitions:
        return []
    matrices = {x['definition_hash']: x['matrix'] for x in instances['instances']}
    return [
        {'definition': x, 'matrix': matrices[x['head']['name_hash']]}
        for x in definitions['definitions']
        if x['head']['name_hash'] in matrices
    ]


def nfsu_alpha_test(info: Optional[dict], game: str) -> Optional[int]:
    """The alpha test of a particle texture (its `alpha_usage_type` 1), the reference a pixel's alpha (0..255) must
    exceed: NFSU 0xAA (Speed1.exe 0x40f436, the device's ALPHAFUNC GREATER at 0x408b62), NFSU2 / NFSMW 0x5f (their
    world rule); None for none"""
    if not info or info.get('alpha_usage_type') != 1:
        return None
    return 0xAA if game == 'nfsu' else 0x5F


def nfsu_emitter_json(emitter: dict, textures: dict, recolor: Optional[Tuple[float, float, float]] = None) -> dict:
    """An emitter of `nfsu_emitter_library` as the viewer's `NfsuCarEmitter` (`nfsu-car-particles.ts`): ranges of
    the values with their random fractions, the blend of its texture's `alpha_blend_type` (0 none, 1 alpha, 2 added),
    the size cubic's column 0, the instance's axes; `recolor`: NFSU2's NOS purge HSL shift of the colour keys
    (speed2.exe 0x48b920), the colour cubic made through them again (it passes through the keys at their times)"""
    import colorsys

    import numpy as np

    from serializers.geometries import bin_hash

    d = emitter['definition']
    head, tail = d['head'], d['tail']
    info = textures.get(bin_hash(tail['texture_name']))
    blend = {0: 'none', 1: 'alpha', 2: 'additive'}.get(info[0]['alpha_blend_type'] if info else 1, 'alpha')
    nfsu2 = 'aspect' in d

    def span(value: float, fraction: float) -> List[float]:
        return [value * (1 - fraction), value]

    color = list(tail['color_cubic'])
    if recolor:
        keys = np.array(tail['color_keys'], dtype=float).reshape(4, 4)
        hue, sat, lum = recolor
        for key in keys:
            h, l, s_ = colorsys.rgb_to_hls(*(np.clip(key[:3], 0, 255) / 255))
            h = (h + min(max(hue, -1), 1)) % 1.0
            s_ = min(max(s_ + min(max(sat, -1), 1), 0), 1)
            l = min(max(l + lum, 0), 1)
            key[:3] = np.array(colorsys.hls_to_rgb(h, l, s_)) * 255
        times = np.array(tail['key_times'], dtype=float) / 3
        # least squares: keys at repeated times make the system singular, which must not stop the export
        color = np.linalg.lstsq(np.vander(times, 4), keys, rcond=None)[0].reshape(-1).tolist()
    return {
        'name': tail['name'],
        'texture': tail['texture_name'],
        'blend': blend,
        'atlas': [1 << head['atlas_columns_log2'], 1 << head['atlas_rows_log2']],
        'fps': head['frames_per_second'],
        'random_frame': bool(head['random_frame']),
        'rate': d['rate'],
        'life': span(min(d['life'], 60), d['life_fraction']),
        'speed': span(d['speed'], d['speed_fraction']),
        'owner_velocity': span(d['owner_velocity'], d['owner_velocity_fraction']),
        'spread': d['spread'],
        'circle': bool(head['circle']),
        'carried': bool(head['carried']),
        'offset': list(tail['spawn_offset']),
        'box': list(tail['spawn_box']),
        'gravity': tail['gravity'],
        'drag': tail['drag'],
        'color': [round(x, 4) for x in color],
        # NFSU: fx\\world.efx texel x vertex colour x 2, the vertex alpha A x 0.5 (0x404640; skipped when it is 0);
        # NFSU2: texel x vertex colour, alpha <= 20 skipped (0x5bb430)
        'color_scale': [1, 1] if nfsu2 else [2, 1],
        'min_alpha': 21 if nfsu2 else 1,
        'alpha_test': nfsu_alpha_test(info[0] if info else None, 'nfsu2' if nfsu2 else 'nfsu'),
        'size': [round(tail['size_cubic'][row * 4], 5) for row in range(4)],
        'axes': [round(x, 5) for x in emitter['matrix'][:3] + emitter['matrix'][4:7] + emitter['matrix'][8:11]],
        'position': d['position_kind'],
    }


def nfsu_float_attribute(value: int) -> float:
    """A part attribute stored as a float's bits"""
    import struct

    return struct.unpack('<f', struct.pack('<I', value & 0xFFFFFFFF))[0]


def nfsu2_nos_purges(car_data: NfsuCarData, car: str, library: List[dict], textures: dict) -> List[dict]:
    """car.json `nos_purges` of an NFSU2 car: its NOS_PURGE parts (speed2.exe 0x634800), each `name`, `part`, `level`,
    `nozzles` (`hood_left`, `hood_right`, `wheel_left`, `wheel_right`: HOODLEFT...), `hood` / `wheel` (the emitters
    of the HOODEMITTER / WHEELEMITTER groups, recoloured by HOODHUE / HOODSAT / HOODLUM, TIREHUE...)"""
    from serializers.geometries import bin_hash

    by_group = {}
    for emitter in library:
        by_group.setdefault(bin_hash(emitter['definition']['tail']['group_name']), []).append(emitter)
    result = []
    for part in nfsu2_slot_parts(car_data, car, 'NOS_PURGE', shop=False):
        a = part['attributes']

        def recolor(prefix: str):
            values = [a.get(f'{prefix}{x}') for x in ('HUE', 'SAT', 'LUM')]
            return tuple(nfsu_float_attribute(x or 0) for x in values) if any(x is not None for x in values) else None

        result.append(
            {
                'name': (part['name'] or '').strip(),
                'part': f'{part["part"]:08X}',
                'level': part['level'],
                'nozzles': {
                    'hood_left': bool(a.get('HOODLEFT')),
                    'hood_right': bool(a.get('HOODRIGHT')),
                    'wheel_left': bool(a.get('WHEELLEFT')),
                    'wheel_right': bool(a.get('WHEELRIGHT')),
                },
                'hood': [
                    nfsu_emitter_json(x, textures, recolor('HOOD')) for x in by_group.get(a.get('HOODEMITTER'), [])
                ],
                'wheel': [
                    nfsu_emitter_json(x, textures, recolor('TIRE')) for x in by_group.get(a.get('WHEELEMITTER'), [])
                ],
            }
        )
    return result


def nfsu_car_effects(car_data: Optional[NfsuCarData], car: str, global_path: Optional[str], textures: dict) -> dict:
    """car.json's effects of an NFSU / NFSU2 car: `effects` (group -> `NfsuCarEmitter`s, `NFSU_CAR_EFFECT_GROUPS`),
    `damage_zones` (`nfsu_damage_zones`), NFSU2's `nos_purges` (`nfsu2_nos_purges`); empty for NFSMW
    (`nfsmw_car_effects`)"""
    game = car_data.game if car_data else 'nfsu'
    if game == 'nfsmw':
        return {}
    library = nfsu_emitter_library(global_path)
    effects = {}
    for emitter in library:
        group = emitter['definition']['tail']['group_name']
        if group in NFSU_CAR_EFFECT_GROUPS:
            effects.setdefault(group, []).append(nfsu_emitter_json(emitter, textures))
    result = {'effects': effects, 'damage_zones': nfsu_damage_zones(game, textures)}
    if game == 'nfsu2' and car_data:
        result['nos_purges'] = nfsu2_nos_purges(car_data, car, library, textures)
    return result


def nfsmw_emitter_json(emitter: dict, textures: dict) -> dict:
    """An emitter of `nfsmw_emitter_group` as the viewer's `NfsuCarEmitter` (speed.exe 0x509b30 / 0x508c30 / 0x503d00):
    `per_second` (NumParticles x (1 - variance) x intensity per second), the colour, size (the quad's width) and angle
    (RelativeAngle, degrees) cubics through the keys at KeyPositions / 3 (0x45ea70), drawn 2 x texel x colour (alpha
    too, IDI_PARTICLES_FX), dying at alpha <= `kill_alpha`, vector drag, along the marker's axes (`marker_axes`),
    staying where they were spawned (MotionLive: no car velocity)"""
    import numpy as np

    texture = textures.get(emitter['texture'])
    blend = {0: 'none', 1: 'alpha', 2: 'additive'}.get(texture[0]['alpha_blend_type'] if texture else 1, 'alpha')
    alpha_test = nfsu_alpha_test(texture[0] if texture else None, 'nfsmw')
    times = np.vander(np.array(emitter['key_positions'], dtype=float) / 3, 4)

    def cubic(keys) -> List[float]:
        # least squares: keys at repeated times make the system singular, which must not stop the export
        solved = np.linalg.lstsq(times, np.array(keys, dtype=float), rcond=None)[0]
        return [round(x, 5) for x in solved.reshape(-1).tolist()]

    def span(value: float, fraction: float) -> List[float]:
        return [value * (1 - fraction), value]

    inherit = 0.0 if emitter['motion_live'] else emitter['inherit_velocity']
    return {
        'name': f'{emitter["key"]:08X}',
        'texture': texture[0]['name'] if texture else f'{emitter["texture"]:08X}',
        'blend': blend,
        'atlas': [1, 1],
        'fps': 0,
        'random_frame': False,
        'rate': emitter['num_particles'] * (1 - emitter['num_particles_variance']),
        'per_second': True,
        'life': span(min(emitter['life'], 60), emitter['life_variance']),
        'speed': span(emitter['speed'], emitter['speed_variance']),
        'owner_velocity': [min(max(inherit * (1 - emitter['inherit_variance']), 0), 1), min(max(inherit, 0), 1)],
        'spread': emitter['spread_angle'],
        'circle': bool(emitter['spread_as_disc']),
        'carried': False,
        'offset': emitter['volume_center'],
        'box': emitter['volume_extent'],
        'gravity': emitter['gravity'],
        'drag': emitter['drag'],
        'drag_vector': True,
        'color': cubic([emitter[f'color{n}'] for n in range(1, 5)]),
        'color_scale': [2, 2],
        'min_alpha': 0,
        'alpha_test': alpha_test,
        'kill_alpha': emitter['kill_alpha'],
        'size': cubic(emitter['size']),
        'angle': cubic(emitter['relative_angle']),
        'angle_range': emitter['angle_range'],
        'axes': [1, 0, 0, 0, 1, 0, 0, 0, 1],
        'marker_axes': True,
        'position': 10,
    }


# NFSMW's damage (speed.exe 0x742680, racers and traffic): per zone the DAMAGE0 scratch meshes shown from level 1
# (`shows`) and the window texture slots WINDOW_DAMAGE0 from level 2 (`windows`); the cops (damage object 0x75f0a0)
# take the DAMAGE1 part of every DAMAGE_* slot from level 1 (`damaged_parts`), their windows WINDOW_DAMAGE0. The zone
# levels come from the game's simulation: the viewer's damage reaches levels 1 and 2 at `NFSMW_DAMAGE_THRESHOLDS`
NFSMW_DAMAGE_THRESHOLDS = [0.25, 0.6, 2.0]
_NFSMW_DAMAGE_ZONES = [
    ('FRONT', 'DAMAGE0_FRONT', ['WINDOW_FRONT']),
    ('REAR', 'DAMAGE0_REAR', ['WINDOW_REAR', 'REAR_DEFROSTER']),
    ('LFRONT', 'DAMAGE0_FRONTLEFT', ['WINDOW_LEFT_FRONT']),
    ('RFRONT', 'DAMAGE0_FRONTRIGHT', ['WINDOW_RIGHT_FRONT']),
    ('LREAR', 'DAMAGE0_REARLEFT', ['WINDOW_LEFT_REAR']),
    ('RREAR', 'DAMAGE0_REARRIGHT', ['WINDOW_RIGHT_REAR']),
]


def nfsmw_damage_zones(cop: bool, slots: List[dict]) -> List[dict]:
    """car.json `damage_zones` of an NFSMW car (`nfsu_damage_zones`' keys)"""
    if cop:
        windows = [slot for _, _, slots_ in _NFSMW_DAMAGE_ZONES for slot in slots_]
        damaged = [x['slot'] for x in slots if x['slot'].startswith('DAMAGE_') and len(x['parts']) > 1]
        return [
            {
                'name': 'DZ_ALL',
                'thresholds': NFSMW_DAMAGE_THRESHOLDS,
                'windows': {x: [x, 'WINDOW_DAMAGE0', 'WINDOW_DAMAGE0', 'WINDOW_DAMAGE0'] for x in windows},
                'damaged_parts': damaged,
            }
        ]
    return [
        {
            'name': f'DZ_{zone}',
            'thresholds': NFSMW_DAMAGE_THRESHOLDS,
            'shows': {shown: 1},
            'windows': {x: [x, x, 'WINDOW_DAMAGE0', 'WINDOW_DAMAGE0'] for x in windows},
        }
        for zone, shown, windows in _NFSMW_DAMAGE_ZONES
    ]


def nfsmw_car_effects(vault, cop: bool, slots: List[dict], textures: dict) -> dict:
    """car.json's effects of an NFSMW car: `effects` CARFX_NITRO (the emitter group `fxcar_nos` of the attrib
    database: `emcar_nos_fire`, `emcar_nos_glow`, at the exhaust markers while the nitrous is on, 0x7561c0),
    `damage_zones` (`nfsmw_damage_zones`)"""
    from serializers.misc.nfsmw_attributes import nfsmw_emitter_group

    emitters = nfsmw_emitter_group(vault, 'fxcar_nos') if vault else []
    return {
        'effects': {'CARFX_NITRO': [nfsmw_emitter_json(x, textures) for x in emitters]} if emitters else {},
        'damage_zones': nfsmw_damage_zones(cop, slots),
    }


def nfsu_car_effect_textures(effects: dict) -> List[str]:
    """The names of the textures the effects of `nfsu_car_effects` draw (exported with the car)"""
    emitters = [x for group in effects.get('effects', {}).values() for x in group]
    emitters += [x for purge in effects.get('nos_purges', []) for x in purge['hood'] + purge['wheel']]
    windows = [
        x for zone in effects.get('damage_zones', []) for levels in zone.get('windows', {}).values() for x in levels[1:]
    ]
    return sorted({x['texture'] for x in emitters} | set(windows))


# the light flares (Speed1.exe 0x56d8d0, 0x5447c0 / 0x5443f0, layers 0x6f3ef8 of the table 0x6f4150): per layer the
# texture of GLOBALB, the size from s0 to s1 by the intensity t = facing ^ exponent x intensity (pixels, x metres per
# pixel clamped, x 1.5), RGBA from 0 to the layer's by t, the metres it moves to the camera
NFSU_LIGHT_FLARES = {
    'headlight': [
        {
            'texture': 'HEADLIGHTFLAREINNER',
            'size': [0, 64],
            'color': [100, 120, 170, 80],
            'exponent': 1.45,
            'clamp': [0.01, 0.015],
            'offset': 0.8,
        },
        {
            'texture': 'HEADLIGHTFLAREOUTER',
            'size': [28, 28],
            'color': [100, 120, 140, 20],
            'exponent': 3.0,
            'clamp': [0.01, 0.015],
            'offset': 0.8,
        },
    ],
    'brakelight': [
        {
            'texture': 'HEADLIGHTGLOW',
            'size': [20, 30],
            'color': [128, 0, 0, 80],
            'exponent': 1.0,
            'clamp': [0.01, 0.02],
            'offset': 0.2,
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


# NFSMW's run-time texture slots of a car's meshes (speed.exe 0x751860, 0x737e30): the skin `<CAR>_SKIN1` (`_SKIN1B`
# shows nothing), the window slots `NFSMW_WINDOW_SLOTS` WINDOW_FRONT, the lights the KIT00 ones whatever the kit
# (headlights on, brake lights off; `_ON` while braking: `NFSMW_BRAKE_LIGHT_TEXTURES`), the traffic cars' tyres
# TRAFFIC_TIRE
NFSMW_SKIN_SLOTS = ['GLOBAL_SKIN1', 'CARSKIN_CARBONFIBRE', 'CARSKIN_GLOBALCARBONFIBRE', 'SPOILER_SKIN1', 'ROOF_SKIN']
NFSMW_LIGHT_TEXTURES = {
    **{f'HEADLIGHT_{side}': '{car}_KIT00_HEADLIGHT_ON' for side in ('LEFT', 'RIGHT')},
    **{f'HEADLIGHT_GLASS_{side}': '{car}_KIT00_HEADLIGHT_GLASS_ON' for side in ('LEFT', 'RIGHT')},
    **{f'BRAKELIGHT_{side}': '{car}_KIT00_BRAKELIGHT_OFF' for side in ('LEFT', 'RIGHT', 'CENTRE')},
    **{f'BRAKELIGHT_GLASS_{side}': '{car}_KIT00_BRAKELIGHT_GLASS_OFF' for side in ('LEFT', 'RIGHT', 'CENTRE')},
}
NFSMW_BRAKE_LIGHT_TEXTURES = [
    ('{car}_KIT00_BRAKELIGHT_OFF', '{car}_KIT00_BRAKELIGHT_ON'),
    ('{car}_KIT00_BRAKELIGHT_GLASS_OFF', '{car}_KIT00_BRAKELIGHT_GLASS_ON'),
]
NFSMW_WINDOW_SLOTS = {
    f'WINDOW_{side}': 'WINDOW_FRONT'
    for side in ('FRONT', 'REAR', 'LEFT_FRONT', 'LEFT_REAR', 'RIGHT_FRONT', 'RIGHT_REAR')
}


def nfsmw_runtime_textures(car: str) -> Dict[int, int]:
    """NFSMW's run-time texture slots of a car (`NFSMW_SKIN_SLOTS`, `NFSMW_LIGHT_TEXTURES`, the tyres, the driver's
    DRIVER_PLAYER: DRIVER_CUTOUT; the windows' `NFSMW_WINDOW_SLOTS` are aliased by `NfsuCarRendering`): slot hash ->
    the texture shown, by name hash"""
    from serializers.geometries import bin_hash

    skin = bin_hash(f'{car}_SKIN1')
    return {
        **{bin_hash(x): skin for x in NFSMW_SKIN_SLOTS},
        **{bin_hash(slot): bin_hash(texture.format(car=car)) for slot, texture in NFSMW_LIGHT_TEXTURES.items()},
        bin_hash(f'{car}_TIRE'): bin_hash('TRAFFIC_TIRE'),
        bin_hash('DRIVER_PLAYER'): bin_hash('DRIVER_CUTOUT'),
    }


def nfsmw_light_material_params(material: dict) -> Dict[str, Any]:
    """NFSMW's car effect parameters of a light material (speed.exe 0x6c76e0, sunny CarSpecScale 1): NFSU's
    (`nfsu_light_material_params`) with the alpha range x 0.25, the environment map x 1 (NFSU x 0.5), the specular power
    x 1 (NFSU x 1.1), every material's environment term (no mesh flag test); the shader takes the environment's red"""
    params = nfsu_light_material_params(material, 0x180)
    envmap = nfsu_light_material_params(
        {
            **material,
            'envmap_min_scale': material['envmap_min_scale'] * 2,
            'envmap_max_scale': material['envmap_max_scale'] * 2,
        },
        0x180,
    )
    params['diffuse_range'][3] = round(params['diffuse_range'][3] * 0.25, 6)
    params['envmap_min'], params['envmap_range'] = envmap['envmap_min'], envmap['envmap_range']
    params['specular_power'] = round(material['specular_power'], 6)
    return params


def nfsu_car_light_material_params(game: str, material: dict) -> Dict[str, Any]:
    """car.json's and part.json's car effect parameters of a light material in game `game` (the meshes' game):
    `nfsmw_light_material_params` for NFSMW, else `nfsu_light_material_params` of flags 0x180"""
    return nfsmw_light_material_params(material) if game == 'nfsmw' else nfsu_light_material_params(material, 0x180)


# NFSMW's light flares (speed.exe 0x74df10, 0x742950, 0x505380; layers of table 0x8f2868): the head and brake lights
# NFSU2's without a bulb, the reverse lights, the cop lights (not weighted by facing: `facing` false)
NFSMW_LIGHT_FLARES = {
    'reverse': [
        {
            'texture': 'HEADLIGHTGLOW',
            'size': [20, 20],
            'color': [255, 255, 255, 128],
            'exponent': 1.2,
            'clamp': [0.005, 0.01],
            'offset': 0.2,
            'span': 2,
            'alpha': 2,
        },
    ],
    **{
        kind: [
            {
                'texture': 'HEADLIGHTFLAREINNER',
                'size': size,
                'color': color,
                'exponent': 1,
                'clamp': clamp,
                'offset': 1.0,
                'span': 2,
                'alpha': 2,
                'facing': False,
            }
        ]
        for kind, size, color, clamp in (
            ('cop_red', [40, 50], [100, 20, 20, 150], [0.02, 0.04]),
            ('cop_blue', [40, 50], [12, 12, 150, 180], [0.03, 0.04]),
            ('cop_white', [30, 40], [100, 100, 100, 128], [0.01, 0.02]),
            ('cop_bright_red', [40, 50], [128, 0, 0, 150], [0.01, 0.02]),
            ('cop_bright_blue', [40, 50], [0, 0, 128, 150], [0.01, 0.02]),
            ('cop_orange', [30, 40], [128, 128, 128, 128], [0.01, 0.02]),
        )
    },
}


def nfsu_car_flares(game: str) -> Dict[str, List[dict]]:
    """The light flares of an NFSU2 car (`NFSU2_LIGHT_FLARES`) or an NFSMW one (its head and brake lights NFSU2's
    without the bulb's colour, `NFSMW_LIGHT_FLARES`)"""
    if game != 'nfsmw':
        return NFSU2_LIGHT_FLARES
    no_bulb = {kind: [{**x, 'bulb': False} for x in layers] for kind, layers in NFSU2_LIGHT_FLARES.items()}
    return {**no_bulb, **NFSMW_LIGHT_FLARES}


# the gap between NFSMW's tyres and the top of their arches the viewer leaves (the wheels' rest height is the
# simulation's, not in the files: `nfsmw_wheels`)
NFSMW_ARCH_GAP = 0.015


def nfsmw_body_vertices(meshes: list, slots: Optional[List[dict]]) -> List[tuple]:
    """The vertices of an NFSMW car's stock body of level of detail A (the BODY part's, a cop's DAMAGE_BODY part's)"""
    names = set()
    for slot in slots or []:
        if slot['slot'] in ('BODY', 'DAMAGE_BODY') and slot['stock'] is not None:
            names.add(slot['parts'][slot['stock']]['meshes'][0])
    return [v for mesh in meshes if mesh.name in names for v in mesh.vertices]


def nfsmw_wheels(attributes: Dict[str, Any], body: List[tuple]) -> Tuple[List[dict], Dict[str, Any]]:
    """car.json `wheels` and `wheel_rig` of an NFSMW car from its `ecar` attributes (`nfsmw_car_wheels`): per wheel
    (front left, front right, rear right, rear left) `position` (x, the outer edge y, the centre's height), `radius`
    (TireOffsets.w), `width` (TireSkidWidth), `index` (0..3), `outer_edge` / `wide_body_outer_edge` (TireOffsets.y);
    `wheel_rig`: the body kits' track offsets (mm) and width scales, the camber, the left wheels mirrored. The centre's
    height is the simulation's at rest (speed.exe 0x746750: TireOffsets.z + radius - the tyres' physics radius + the
    vehicle's suspension offset, not in the files): here the top of the stock body's arch over the wheel less the radius
    and `NFSMW_ARCH_GAP`, else the first terms"""
    import numpy as np

    vertices = np.array(body, dtype=np.float32).reshape(-1, 3)
    wheels = []
    for k, (x, y, z, radius) in enumerate(attributes['offsets']):
        rear = k >= 2
        physics = attributes['physics_radius'][1 if rear else 0] if attributes['physics_radius'] else radius
        centre = z + radius - physics
        side = vertices[(vertices[:, 1] * np.sign(y) > abs(y) - 0.2) & (np.abs(vertices[:, 0] - x) < 0.04)]
        above = side[side[:, 2] > z + radius - physics + radius * 0.9]
        if len(above):
            centre = float(above[:, 2].min()) - radius - NFSMW_ARCH_GAP
        wheels.append(
            {
                'position': [x, y, round(centre, 4)],
                'radius': radius,
                'width': attributes['skid_widths'][k],
                'index': k,
                'outer_edge': y,
                'wide_body_outer_edge': y,
            }
        )
    # both sides of an axle at the same height
    for a, b in ((0, 1), (2, 3)):
        height = min(wheels[a]['position'][2], wheels[b]['position'][2])
        wheels[a]['position'][2] = wheels[b]['position'][2] = height
    rig = {
        'front_track_mm': attributes['front_track_mm'],
        'rear_track_mm': attributes['rear_track_mm'],
        'kit_width_scales': attributes['kit_width_scales'],
        'camber': attributes['camber'],
        'mirror_left': attributes['mirror_left'],
    }
    return wheels, rig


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
    """car.json's paints and lights of an NFSU2 / NFSMW car (`nfsu_car_json`; NFSMW: no swatch paints, bulbs, one
    vinyl layer `vinyl_layers`, `NFSMW_VINYL_GROUPS`): `paints` (the PAINT parts of the body paint's,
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

    nfsmw = car_data.game == 'nfsmw'
    car_slots = nfsu2_slot_tables(car_data.game)[0]
    paints, seen = [], set()
    for slot in ('BASE_PAINT', 'PAINT_BRAKE', 'PAINT_RIM', 'VINYL_COLOUR0_0'):
        for part in nfsu2_slot_parts(car_data, car, slot, shop=False) if slot in car_slots else []:
            if part['part'] not in seen:
                seen.add(part['part'])
                paints.append({**nfsu_paint(part), 'light_material': material_of(part)})
    car_type = car_data.car_types.get(car)
    by_name = {x['name']: x['part'] for x in paints}
    vinyls = []
    groups = NFSMW_VINYL_GROUPS if nfsmw else NFSU2_VINYL_GROUPS
    for part in nfsu2_slot_parts(car_data, car, 'VINYL_LAYER0', shop=False):
        texture = car_data.text(part['attributes'].get('TEXTURE', -1))
        if not texture or not {bin_hash(f'{car}_{texture}'), bin_hash(f'{car}_{texture}_MASK')} <= vinyl_hashes:
            continue
        vinyls.append(
            {
                'name': part['name'],
                'part': f'{part["part"]:08X}',
                'group': groups[part['index']] if part['index'] < len(groups) else None,
                'remap': bool(part['attributes'].get('REMAP', 0)),
                'colors': part['attributes'].get('NUMREMAPCOLOURS', 0),
            }
        )
    tints = nfsu2_slot_parts(car_data, car, 'WINDOW_TINT', shop=False)
    bulbs = nfsu2_slot_parts(car_data, car, 'HEADLIGHT_BULB') if 'HEADLIGHT_BULB' in car_slots else []
    default_colors = NFSMW_DEFAULT_VINYL_COLORS if nfsmw else NFSU2_DEFAULT_VINYL_COLORS
    return {
        'paints': paints,
        'default_paint': f'{car_type["default_paint"]:08X}' if car_type else None,
        'default_vinyl_colors': [by_name.get(x) for x in default_colors],
        # NFSMW: one vinyl layer (speed.exe 0x749520)
        'vinyl_layers': 1 if nfsmw else 4,
        'vinyls': vinyls,
        'swatch_paints': {} if nfsmw else NFSU2_SWATCH_PAINTS,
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
        **({} if nfsmw else {'no_bulb_color': NFSU2_NO_BULB_COLOR}),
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
            part.part_materials = [mesh.part_materials[k] for k in parts]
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


# the endings of NFSU2's and NFSMW's car texture names cut to 23 characters in the packs (the light textures)
NFSU2_TEXTURE_ENDINGS = [
    f'{light}{glass}_{state}'
    for light in ('HEADLIGHT', 'BRAKELIGHT')
    for glass in ('', '_GLASS')
    for state in ('OFF', 'ON')
]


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


# the folder of a car export's textures (the import reads them back from it)
NFSU_CAR_ASSETS = 'assets'


class NfsuCarRendering:
    """What the exports of a car's meshes (`nfsu_car_export`, the shared parts' `nfsu2_shared_part_export`) draw in
    place of the run-time textures: the light slots shown with their default textures (`nfsu_light_slots`), the window
    slots (`NFSU_WINDOW_SLOTS`, `NFSMW_WINDOW_SLOTS`), the car skin `<CAR>_SKIN1` / `GLOBAL_SKIN1` composited for the
    default paint without vinyls (`nfsu_car_skin_image`; none for a traffic car having its own `<CAR>_SKIN1`)"""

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
        # NFSU's light slots drawn with the texture the game shows in them under the slot's name (as the game, in place
        # of any texture of the slot's name a pack holds): the brake lights' LEFT / RIGHT objects are the ones the
        # viewer swaps while braking (car.json `light_textures`), CENTRE and `_OFF` drawn by a mesh itself never
        self.light_slot_names = {}
        for slot_id, (slot, shown, _, _) in self.light_slots.items():
            if bin_hash(shown) in textures:
                textures[slot_id] = textures[bin_hash(shown)]
                self.light_slot_names[slot_id] = slot
        # the window slots drawn with their window's texture under their own names (`<mesh>__WINDOW_REAR...`: the
        # viewer shows their damage textures by slot, `nfsu_damage_zones`, `nfsmw_damage_zones`)
        self.windows = {}
        self.window_names = {}
        for slot, window in (NFSMW_WINDOW_SLOTS if self.game == 'nfsmw' else NFSU_WINDOW_SLOTS).items():
            if bin_hash(window) in textures and bin_hash(slot) not in textures:
                textures[bin_hash(slot)] = textures[bin_hash(window)]
                self.window_names[bin_hash(slot)] = slot
        if self.game == 'nfsu2':
            skin = bin_hash(f'{car}_SKIN1')
            self.windows.update({bin_hash(x.format(car=car)): skin for x in NFSU2_SKIN_SLOTS})
        elif self.game == 'nfsmw':
            self.windows = nfsmw_runtime_textures(car)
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
            _, shown, braking, _ = self.light_slots[texture_id]
            return next((bin_hash(x) for x in (shown, braking) if x and bin_hash(x) in self.textures), texture_id)
        if self.nfsu2_lights:
            lights = self.nfsu2_lights.get(mesh.name, self.nfsu2_lights[None])
            if texture_id in lights:
                return lights[texture_id]
        return self.windows.get(texture_id, texture_id)

    def export(
        self, meshes: list, path: str, settings, also: List[int] = (), objects: Optional[dict] = None
    ) -> Tuple[List[str], Dict[int, str]]:
        """`nfsu_meshes_export` of the meshes (split by light material) with the run-time textures, normals, the textures
        in `NFSU_CAR_ASSETS`; `objects`: filled with the exported objects (`NfsuExportedObject`)"""
        from serializers.geometries import bin_hash, nfsu_meshes_export

        others = [
            bin_hash(braking)
            for _, _, braking, _ in self.light_slots.values()
            if braking and bin_hash(braking) in self.textures
        ]
        paths, exporter = nfsu_meshes_export(
            meshes,
            self.textures,
            path,
            settings,
            normals=True,
            runtime_texture=self.runtime_texture,
            images=self.images,
            also=others + list(also),
            texture_names={
                # the full names of the lights' `_ON` / `_OFF` textures (a mesh may draw one itself)
                **{
                    bin_hash(f'{slot.rsplit("_", 1)[0]}{state}'): f'{slot.rsplit("_", 1)[0]}{state}'
                    for slot, _, _, _ in self.light_slots.values()
                    for state in ('_ON', '_OFF')
                },
                **self.light_slot_names,
                **nfsu_texture_full_names(
                    self.textures, NFSU2_TEXTURE_ENDINGS if self.game in ('nfsu2', 'nfsmw') else []
                ),
                **self.window_names,
            },
            texture_folder=NFSU_CAR_ASSETS,
            objects=objects,
        )
        return paths, exporter.names


def nfsu_car_export(
    data: dict,
    path: str,
    id: str,
    settings,
    paths: Dict[str, Optional[str]],
    objects: Optional[dict] = None,
    exported: Optional[dict] = None,
) -> List[str]:
    """The export of an NFS Underground / NFSU2 car GEOMETRY.BIN (`data`) to `path`, reading the files of `paths` (keys
    `car_textures`, `shared_textures`, `global`, `vinyls`): geometry.obj (`NfsuCarRendering`, the meshes under their
    full names `nfsu_car_mesh_names`, split by light material), the textures in "assets/", car.json
    (`nfsu_car_json`) and car_types.json (the car's car type of GLOBALB, `write_nfsu_car_type_json`). For the import (`serializers/misc/nfsu_car_import.py`): `objects` is filled with the exported
    objects (`NfsuExportedObject`), `exported` with the textures (`textures`: name hash -> (texture info, ...) of the
    packs read, with the slots' aliases; `names`: name hash -> exported name; `images`: the hashes of the images made
    by the export, the car skin)"""
    import json

    from library.utils import path_join
    from library.utils.id import id_to_path
    from resources.blackbox.geometries.nfsu import nfsu_car_markers, nfsu_car_mesh_names
    from serializers.nfsu_car_specs import write_nfsu_car_type_json
    from serializers.geometries import (
        bin_hash,
        find_nfsu_car_textures,
        nfsu_bundle_texture_index,
        nfsu_car_marker_name,
        nfsu_geometry_meshes,
    )

    car = os.path.basename(os.path.dirname(id_to_path(id))).upper()
    meshes = nfsu_geometry_meshes(data)
    names = nfsu_car_mesh_names(data)
    for mesh in meshes:
        mesh.name = names.get(mesh.mesh_id, mesh.name)
    textures = find_nfsu_car_textures(
        '', [paths.get(x) for x in ('car_textures', 'shared_textures', 'global', 'effects')]
    )
    car_data = nfsu_car_data(paths.get('global'))
    cars_folder = paths.get('cars_folder')
    base_markers = {
        nfsu_car_marker_name(marker['name_hash'])
        for _, mesh_id, marker in nfsu_car_markers(data)
        if (names.get(mesh_id) or '').endswith('_BASE_A')
    }
    slots = (
        nfsu2_car_slots(car_data, car, names, cars_folder, base_markers)
        if car_data and car_data.game in ('nfsu2', 'nfsmw') and meshes and meshes[0].game == car_data.game
        else None
    )
    rendering = NfsuCarRendering(car, [x.name for x in meshes], paths, textures, slots)
    meshes = nfsu_split_by_light_material(meshes, rendering.light_materials)
    game = car_data.game if car_data else 'nfsu'
    vault = nfsmw_vault(paths.get('attributes')) if game == 'nfsmw' else None
    if game == 'nfsmw':
        car_type = car_data.car_types.get(car) if car_data else None
        effects = nfsmw_car_effects(vault, bool(car_type) and car_type['kind'] == 1, slots or [], textures)
    else:
        effects = nfsu_car_effects(car_data, car, paths.get('global'), textures)
    flare_table = nfsu_car_flares(game) if slots is not None else NFSU_LIGHT_FLARES
    flares = [bin_hash(x['texture']) for layers in flare_table.values() for x in layers]
    # NFSMW: the brake lights' `_ON` textures shown while braking
    flares += [bin_hash(on.format(car=car)) for _, on in NFSMW_BRAKE_LIGHT_TEXTURES] if game == 'nfsmw' else []
    # the textures of the nitrous, glass and damaged windows
    flares += [bin_hash(x) for x in nfsu_car_effect_textures(effects)]
    written, exported_names = rendering.export(
        meshes, path, settings, also=[x for x in flares if x in textures], objects=objects
    )
    if exported is not None:
        exported.update({'textures': textures, 'names': exported_names, 'images': set(rendering.images)})
    vinyls = paths.get('vinyls')
    vinyl_hashes = set(nfsu_bundle_texture_index(vinyls)) if vinyls and os.path.isfile(vinyls) else set()
    info = nfsu_car_json(
        car,
        data,
        meshes,
        textures,
        exported_names,
        rendering.car_data,
        rendering.light_slots,
        vinyl_hashes,
        rendering.runtime_texture,
        rendering.skin is not None,
        cars_folder,
        slots,
        vault,
    )
    info.update(effects)
    info_path = path_join(path, 'car.json')
    with open(info_path, 'w') as f:
        json.dump(info, f)
    car_types_path = write_nfsu_car_type_json(car_data.car_types, car, path) if car_data else None
    return written + [info_path] + ([car_types_path] if car_types_path else [])


# a shared part file of NFSU2 (relative to the CARS folder: `SPOILER/GEOMETRY.BIN`, `WHEELS/GEOMETRY_BBS.BIN`)
_NFSU2_SHARED_PART_FILE = re.compile(r'[A-Z0-9_]+/GEOMETRY(_[A-Z0-9]+)?\.BIN', re.IGNORECASE)


def nfsu2_shared_part_export(
    car: str,
    cars_folder: Optional[str],
    file: str,
    meshes_wanted: List[str],
    path: str,
    settings,
    paths: Dict[str, Optional[str]],
) -> List[str]:
    """The export of the meshes `meshes_wanted` (full names) of a shared NFSU2 part file `file` (relative to the CARS
    folder `cars_folder`, `nfsu2_part_file`; its folders and name in any letter case) to `path`, the car's files
    `paths`: geometry.obj as the car's (`NfsuCarRendering`, textures also of `rim_textures`, `NFSU2_RIM_TEXTURES`) and
    part.json (`objects` and `light_materials` as car.json's, `markers`: those of the meshes, as car.json's)"""
    import json

    from library import require_file
    from library.utils import path_join
    from library.utils.file_utils import find_file_case_insensitive
    from resources.blackbox.geometries.nfsu import nfsu_car_markers, nfsu_car_mesh_names
    from serializers.geometries import find_nfsu_car_textures, nfsu_car_marker_name, nfsu_geometry_meshes

    if not _NFSU2_SHARED_PART_FILE.fullmatch(file):
        raise ValueError(f'No shared part file {file}')
    found = cars_folder and find_file_case_insensitive(path_join(cars_folder, *file.split('/')))
    if not found:
        return []
    (_, _, data) = require_file(found)
    names = nfsu_car_mesh_names(data)
    wanted = set(meshes_wanted)
    meshes = []
    for mesh in nfsu_geometry_meshes(data):
        mesh.name = names.get(mesh.mesh_id, mesh.name)
        if mesh.name in wanted:
            meshes.append(mesh)
    texture_paths = [paths.get(x) for x in ('car_textures', 'shared_textures', 'rim_textures', 'global')]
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
        'light_materials': {
            name: nfsu_car_light_material_params(meshes[0].game if meshes else 'nfsu', x)
            for name, x in sorted(used_materials.items())
        },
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
    vault=None,
) -> Dict[str, Any]:
    """car.json of an NFS Underground car export (format_version 1), for the GUI's `NfsuCarMeshController`:
    - `objects`: exported object name ("<mesh>__<texture>__<light material>[__<envmap>]", `nfsu_split_by_light_material`)
      -> `effect`, `alpha_test`, `blend` (`nfsu_texture_shading`), `light_material` (a name of `light_materials`,
      CARSKIN: the paint's), `envmap` (`nfsu_envmap_mode`), `render_order` (`nfsu_render_order`);
    - `light_materials`: name -> the car effect's parameters (`nfsu_car_light_material_params` of the game);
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
      lights the game swaps while braking (NFSU: `off` a LEFT / RIGHT slot's, `nfsu_light_slots`); `flares`:
      `NFSU_LIGHT_FLARES` with the exported texture names; `mesh_chunks`: exported mesh name -> the index of its
      descriptor among the pack's chunks (the GUI asks for the edit handles of the meshes it draws);
      `texture_names`: name hash -> exported texture name (the polygon properties)"""
    from resources.blackbox.chunks import find_chunk, find_chunk_indices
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
    if car_data and car_data.game in ('nfsu2', 'nfsmw'):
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
    wheels, wheel_rig = [], None
    game = car_data.game if car_data else 'nfsu'
    if game == 'nfsmw':
        attributes = (
            nfsmw_car_wheels(vault, car_data.car_types[car]['base_model_name'])
            if vault and car in car_data.car_types
            else None
        )
        if attributes:
            wheels, wheel_rig = nfsmw_wheels(attributes, nfsmw_body_vertices(meshes, slots))
    elif car_data and car in car_data.car_types:
        wheels = [
            {k: v for k, v in x.items() if k not in ('unused', 'unused_w')} for x in car_data.car_types[car]['wheels']
        ]
    markers = [
        {'name': nfsu_car_marker_name(marker['name_hash']), 'mesh': mesh_names.get(mesh_id), 'matrix': marker['matrix']}
        for _, mesh_id, marker in nfsu_car_markers(data)
    ]
    light_textures = []
    # NFSU: the brake lights' LEFT / RIGHT slots (exported under their names), the texture shown in them while braking
    pairs = sorted({(slot_id, bin_hash(braking)) for slot_id, (_, _, braking, _) in light_slots.items() if braking})
    if game == 'nfsmw':
        pairs = [
            (bin_hash(off.format(car=car)), bin_hash(on.format(car=car))) for off, on in NFSMW_BRAKE_LIGHT_TEXTURES
        ]
    for off, on in pairs:
        if off in exported and on in exported:
            light_textures.append({'kind': 'brakelight', 'off': exported[off], 'on': exported[on]})
    flares = {
        kind: [
            {**layer, 'texture': exported.get(bin_hash(layer['texture']))}
            for layer in layers
            if bin_hash(layer['texture']) in exported
        ]
        for kind, layers in (nfsu_car_flares(game) if nfsu2 else NFSU_LIGHT_FLARES).items()
    }
    mesh_chunks = {}
    for i in find_chunk_indices(data['chunks'], 0x80134010):
        header = find_chunk(data['chunks'][i]['data'].get('sub_chunks', []), 0x00134011)
        if header and header.get('mesh_id') in mesh_names:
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
        'light_materials': {
            name: nfsu_car_light_material_params(game, x) for name, x in sorted(used_materials.items())
        },
        'slots': slots,
        'paints': paints,
        'default_paint': default_paint,
        'vinyls': vinyls,
        'wheels': wheels,
        # NFSMW: the wheels' body kit values and camber (`nfsmw_wheels`)
        **({'wheel_rig': wheel_rig} if wheel_rig else {}),
        'markers': markers,
        'light_textures': light_textures,
        'flares': flares,
        **nfsu2,
    }
