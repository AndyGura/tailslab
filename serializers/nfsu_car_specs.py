import json
import os
from typing import List, Optional

from library.utils import path_join
from resources.blackbox.chunks import find_chunk_index
from serializers.json import ReversibleJsonSerializer
from serializers.misc.json_utils import convert_bytes

# NFSU / NFSU2 / NFSMW car spec data of a chunk bundle (GLOBAL/GLOBALB.BUN): the car types table (chunk 0x34600) and
# NFSU's paints (chunk 0x34601), every parsed value of every entry, bytes as {"$bytes": [...]}: file name -> (chunk id,
# the chunk's list field)
CAR_TYPES_JSON = 'car_types.json'
CAR_SKINS_JSON = 'car_skins.json'
CAR_SPEC_CHUNKS = {CAR_TYPES_JSON: (0x00034600, 'car_types'), CAR_SKINS_JSON: (0x00034601, 'skins')}


def nfsu_car_types_json(car_types: list) -> dict:
    """car_types.json of car types (`NfsuCarTypeInfo`, `Nfsu2CarTypeInfo`, `NfsmwCarTypeInfo` data)"""
    return {'car_types': convert_bytes(car_types)}


def write_nfsu_car_spec_json(data: dict, path: str) -> List[str]:
    """`car_types.json` and `car_skins.json` of the car spec chunks of the chunk bundle `data` (`NfsuChunkBundle`) in
    the folder `path`, nothing for a bundle without them. A chunk not loaded yet is parsed for it and unloaded again"""
    from library.lazy import edit_count, is_loaded, unload_unedited

    chunks = data.get('chunks', [])
    written = []
    for file_name, (chunk_id, key) in CAR_SPEC_CHUNKS.items():
        index = find_chunk_index(chunks, chunk_id)
        if index is None:
            continue
        chunk = chunks[index]['data']
        edits = edit_count()
        loaded = is_loaded(chunk)
        entries = chunk.get(key)
        value = {key: convert_bytes(entries)} if entries is not None else None
        if not loaded:
            unload_unedited([chunk], edits)
        if value is None:
            # a chunk of a layout none of the blocks reads (raw bytes: NFSU2's 0x34601)
            continue
        os.makedirs(path, exist_ok=True)
        out = path_join(path, file_name)
        with open(out, 'w') as f:
            json.dump(value, f, indent=2)
        written.append(out)
    return written


def write_nfsu_car_type_json(car_types: dict, car: str, path: str) -> Optional[str]:
    """`car_types.json` next to a car's car.json: the car types (`NfsuCarData.car_types`, by name) of the car `car` (its
    folder name), None when GLOBALB has none of that name"""
    entries = [x for name, x in car_types.items() if name.upper() == car.upper()]
    if not entries:
        return None
    out = path_join(path, CAR_TYPES_JSON)
    with open(out, 'w') as f:
        json.dump(nfsu_car_types_json(entries), f, indent=2)
    return out


class NfsuCarSpecsSerializer(ReversibleJsonSerializer):
    """A car spec chunk of NFSU / NFSU2 / NFSMW GLOBALB: the car types (`NfsuCarTypeInfos`, `Nfsu2CarTypeInfos`,
    `NfsmwCarTypeInfos`, chunk 0x34600) or NFSU's paints (`NfsuCarSkins`, chunk 0x34601): `<name>.json` with every
    field of every entry, as GLOBALB's conversion writes them (`car_types.json`: {"car_types": [...]},
    `car_skins.json`: {"skins": [...]}). The import puts the file's values over the loaded chunk (keys a file lacks
    keep theirs): an unchanged file writes the chunk back byte-exact"""

    def json_value(self, data, block):
        key = next(key for _, key in CAR_SPEC_CHUNKS.values() if key in data)
        return {key: convert_bytes(data[key])}
