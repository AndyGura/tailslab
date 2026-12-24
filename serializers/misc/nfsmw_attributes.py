"""The values NFS Most Wanted's car export reads from the attrib database `GLOBAL/attributes.bin` (speed.exe's
Attrib system; research notes in nfs-web `decomp/nfsmw/port-work/cars-render.md`, `cars-nos-damage.md`): a car's
wheels (`ecar` class: TireOffsets, TireSkidWidth, the body kits' width scales and track offsets, camber), its tyres'
physics radius (`tires` class) and the particle emitters of an emitter group (`emittergroup`, `emitterdata`: the
nitrous). Read from the file's bytes, only the collections asked for; not a format of the GUI"""

import os
import struct
from typing import Any, Dict, List, Optional, Tuple

# the export type of a collection, the classes read (`vlt_hash` of their names)
_COLLECTION = 0x8E112EB7
_ECAR = 0xA5B543B7
_TIRES = 0xBD38D1CA


def vlt_hash(text: str, init: int = 0xABCDEF00) -> int:
    """Attrib::StringHash32 (Bob Jenkins' lookup2): the keys of the attrib database's classes, collections and fields"""
    data = text.encode()
    m = 0xFFFFFFFF

    def mix(a: int, b: int, c: int) -> Tuple[int, int, int]:
        a = (a - b - c) & m
        a ^= c >> 13
        b = (b - c - a) & m
        b ^= (a << 8) & m
        c = (c - a - b) & m
        c ^= b >> 13
        a = (a - b - c) & m
        a ^= c >> 12
        b = (b - c - a) & m
        b ^= (a << 16) & m
        c = (c - a - b) & m
        c ^= b >> 5
        a = (a - b - c) & m
        a ^= c >> 3
        b = (b - c - a) & m
        b ^= (a << 10) & m
        c = (c - a - b) & m
        c ^= b >> 15
        return a, b, c

    a = b = 0x9E3779B9
    c = init
    i, n = 0, len(data)
    while n - i >= 12:
        a = (a + int.from_bytes(data[i : i + 4], 'little')) & m
        b = (b + int.from_bytes(data[i + 4 : i + 8], 'little')) & m
        c = (c + int.from_bytes(data[i + 8 : i + 12], 'little')) & m
        a, b, c = mix(a, b, c)
        i += 12
    c = (c + n) & m
    for j, byte in enumerate(data[i:]):
        if j < 4:
            a = (a + (byte << (8 * j))) & m
        elif j < 8:
            b = (b + (byte << (8 * (j - 4)))) & m
        else:
            c = (c + (byte << (8 * (j - 7)))) & m
    return mix(a, b, c)[2]


class NfsmwVault:
    """GLOBAL/attributes.bin: a VPAK (+0x20 the offset of its vlt part, chunks DepN StrN DatN ExpN PtrN; the bin part at
    0x80). ExpN: a count, then 20-byte exports {id, type, 0, size, offset from the vlt part}; a collection: key, class,
    parent, table reserve, 0, entry count, type count, layout pointer (+0x1c, fixed by PtrN: 12-byte entries {offset
    from the vlt part, flags, target}, flags 0x10003 a pointer to the bin part's 0x80 + target): its required fields"""

    def __init__(self, data: bytes):
        self.data = data
        vlt = struct.unpack_from('<I', data, 0x20)[0]
        chunks, offset = {}, vlt
        while offset + 8 <= len(data):
            length = struct.unpack_from('<I', data, offset + 4)[0]
            if not length:
                break
            chunks[data[offset : offset + 4][::-1].decode('latin-1')] = (offset + 8, offset + length)
            offset += length
        self.fixes: Dict[int, int] = {}
        start, end = chunks['PtrN']
        for p in range(start, end - 11, 12):
            at, flags, target = struct.unpack_from('<3I', data, p)
            if flags == 0x10003:
                self.fixes[vlt + at] = 0x80 + target
        start = chunks['ExpN'][0]
        self.collections: Dict[Tuple[int, int], int] = {}
        for k in range(struct.unpack_from('<I', data, start)[0]):
            _, kind, _, _, at = struct.unpack_from('<5I', data, start + 4 + 20 * k)
            if kind == _COLLECTION:
                key, cls = struct.unpack_from('<2I', data, vlt + at)
                self.collections[(cls, key)] = vlt + at

    def layout(self, cls: int, name: str) -> Optional[int]:
        """The offset of the layout (required fields) of the collection `name` of class `cls`, None for none"""
        return self.layout_of_key(cls, vlt_hash(name))

    def layout_of_key(self, cls: int, key: int) -> Optional[int]:
        """The offset of the layout of the collection of key `key` (its name's `vlt_hash`) of class `cls`"""
        at = self.collections.get((cls, key))
        return self.fixes.get(at + 0x1C) if at is not None else None

    def floats(self, at: int, count: int) -> List[float]:
        return list(struct.unpack_from(f'<{count}f', self.data, at))


_VAULTS: Dict[str, Tuple[tuple, Optional[NfsmwVault]]] = {}


def nfsmw_vault(path: Optional[str]) -> Optional[NfsmwVault]:
    """The attrib database of a file, cached until it changes; None for none, or a file it does not read (cached too:
    `NFSMW_CAR_ATTRIBUTES` checks the file on every look at the linked files panel; one that cannot be opened is read
    again next time)"""
    if not path or not os.path.isfile(path):
        return None
    stat = os.stat(path)
    key = (stat.st_mtime_ns, stat.st_size)
    cached = _VAULTS.get(path)
    if cached and cached[0] == key:
        return cached[1]
    try:
        with open(path, 'rb') as f:
            data = f.read()
    except OSError:
        return None
    try:
        vault = NfsmwVault(data)
    except Exception:
        vault = None
    _VAULTS[path] = (key, vault)
    return vault


def nfsmw_car_wheels(vault: NfsmwVault, base_model: str) -> Optional[Dict[str, Any]]:
    """A car's wheels (speed.exe 0x75f5d0 / 0x74d780, `ecar` of the lower-case base model name): `offsets` 4 x (x, y, z,
    radius) of the wheels front left, front right, rear right, rear left; `skid_widths` (the drawn tyre widths);
    `kit_width_scales` 7 x (front, rear) per body kit (0: the tyres not scaled); `front_track_mm` / `rear_track_mm` 6 per
    body kit (the wheels pushed outward); `camber` (front, rear): 7 x value degrees, the wheel lowered 0.03 x value;
    `mirror_left` (the left wheels mirrored instead of turned); `physics_radius` (front, rear) of the `tires` class
    (0x66bee0: (RIM_SIZE x 0.0254 + SECTION_WIDTH x 0.01 x ASPECT_RATIO x 0.002) / 2), None without. None without the
    collection"""
    name = base_model.lower()
    at = vault.layout(_ECAR, name)
    if at is None:
        return None
    data = vault.data
    wheels = {
        'offsets': [vault.floats(at + 0x10 + 16 * k, 4) for k in range(4)],
        'kit_width_scales': [vault.floats(at + 0x58 + 8 * k, 2) for k in range(7)],
        'skid_widths': vault.floats(at + 0xDC, 4),
        'camber': [vault.floats(at + 0xF0, 1)[0], vault.floats(at + 0xF8, 1)[0]],
        'rear_track_mm': list(data[at + 0x108 : at + 0x10E]),
        'front_track_mm': list(data[at + 0x116 : at + 0x11C]),
        'mirror_left': struct.unpack_from('<b', data, at + 0x11C)[0] < 0,
        'physics_radius': None,
    }
    tires = vault.layout(_TIRES, name)
    if tires is not None:
        radii = []
        for axle in range(2):
            aspect, rim, width = (vault.floats(tires + x + 4 * axle, 1)[0] for x in (0x28, 0x30, 0x40))
            radii.append((rim * 0.0254 + width * 0.01 * aspect * 0.002) / 2)
        wheels['physics_radius'] = radii
    return wheels


# emitterdata (layout 0x118 bytes, speed.exe spawn 0x509b30, update 0x508c30, curves 0x4fe5e0): offset -> (name,
# struct format); field names by `vlt_hash` where found (cars-nos-damage.md)
_EMITTERDATA = {
    0x20: ('relative_angle', '4f'),
    0x40: ('size', '4f'),
    0x50: ('key_positions', '4f'),
    0x60: ('volume_extent', '3f'),
    0x80: ('volume_center', '3f'),
    0x98: ('texture', 'I'),
    0xA4: ('angle_range', 'f'),
    0xA8: ('drag', 'f'),
    0xAC: ('color1', 'I'),
    0xB0: ('color3', 'I'),
    0xB4: ('color4', 'I'),
    0xBC: ('life', 'f'),
    0xC0: ('num_particles_variance', 'f'),
    0xC4: ('num_particles', 'f'),
    0xE0: ('motion_live', 'i'),
    0xE4: ('color2', 'I'),
    0xE8: ('life_variance', 'f'),
    0xEC: ('inherit_velocity', 'f'),
    0xF0: ('speed', 'f'),
    0xF8: ('spread_angle', 'f'),
    0x100: ('speed_variance', 'f'),
    0x104: ('inherit_variance', 'f'),
    0x108: ('gravity', 'f'),
    0x10C: ('spread_as_disc', 'i'),
    0x110: ('kill_alpha', 'b'),
}
_EMITTERGROUP = vlt_hash('emittergroup')
_EMITTERDATA_CLASS = vlt_hash('emitterdata')


def nfsmw_emitter_group(vault: NfsmwVault, name: str) -> List[Dict[str, Any]]:
    """The emitters of the emitter group `name` (`fxcar_nos`): its `Emitters` RefSpecs (layout +8, 12 bytes each:
    class, key, pointer), each emitterdata's values of `_EMITTERDATA` (colours as (R, G, B, A) of the u32 R << 24 | G
    << 16 | B << 8 | A, 0x4fe540) with its `key`"""
    at = vault.layout(_EMITTERGROUP, name)
    if at is None:
        return []
    count = struct.unpack_from('<H', vault.data, at + 2)[0]
    emitters = []
    for k in range(count):
        key = struct.unpack_from('<I', vault.data, at + 8 + 12 * k + 4)[0]
        layout = vault.layout_of_key(_EMITTERDATA_CLASS, key)
        if layout is None:
            continue
        values = {'key': key}
        for offset, (field, fmt) in _EMITTERDATA.items():
            value = struct.unpack_from('<' + fmt, vault.data, layout + offset)
            values[field] = list(value) if len(value) > 1 else value[0]
        for field in ('color1', 'color2', 'color3', 'color4'):
            v = values[field]
            values[field] = [(v >> 24) & 255, (v >> 16) & 255, (v >> 8) & 255, v & 255]
        emitters.append(values)
    return emitters
