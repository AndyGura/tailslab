"""The Black Box games' textures as resources of the files holding them (library/texture_refs.py): a texture is found by
its name hash in the texture packs of chunk bundle files (`nfsu_bundle_texture_index`, the packs' hashes chunks), in
the first of the files holding it, as the game finds it in the packs it loaded first: its resource is the texture's
record in its pack (`PackTextureSerializer`, what the GUI's texture pack view selects)"""

import os
from typing import Dict, Iterable, List, Optional

from library.texture_refs import TextureRef
from library.utils.id import id_to_path, join_id


def blackbox_texture_refs(name_hashes: Iterable[Optional[int]], file_ids: Iterable[Optional[str]]) -> List[TextureRef]:
    """The textures of `name_hashes` (None: no texture), in order without repeats, each found in the first of the chunk
    bundle files `file_ids` (None: a file not found) holding it; `watch_id` its pack (an import writes the pack's data
    chunk)"""
    from serializers.misc.pack_textures import pack_texture_of_hash

    files = [x for x in dict.fromkeys(file_ids) if x]
    # per file: the ids of its packs, the packs holding each hash (None: every pack, a compressed file)
    indexes: Dict[str, tuple] = {}
    refs = []
    for name_hash in dict.fromkeys(x for x in name_hashes if x is not None):
        ref = None
        for file_id in files:
            if file_id not in indexes:
                indexes[file_id] = _pack_index(file_id)
            packs, index = indexes[file_id]
            if index is None:
                candidates = list(packs.values())
            else:
                candidates = [packs[index[name_hash]]] if name_hash in index else []
            for pack_id in candidates:
                try:
                    found = pack_texture_of_hash(pack_id, name_hash)
                except Exception:
                    found = None
                if found:
                    ref = TextureRef(found[1], join_id(pack_id, found[0]), watch_id=pack_id)
                    break
            if ref:
                break
        refs.append(ref or TextureRef(f'{name_hash:08x}', missing='In none of the texture packs read'))
    return refs


def blackbox_texture_packs(file_id: Optional[str]) -> List[str]:
    """The resource ids of the texture packs of a chunk bundle file (none for a file not found)"""
    return list(_pack_index(file_id)[0].values()) if file_id else []


def _pack_index(file_id: str) -> tuple:
    """({top-level chunk index: the resource id of the texture pack}, name hash -> top-level chunk index of the pack
    holding it) of a chunk bundle file, from the packs' hashes chunks (`nfsu_bundle_texture_index`); a compressed file
    (NFSU's JDLZ GLOBALB.LZC) has its packs listed without the hashes (None: each pack is searched)"""
    from library import require_file
    from serializers.geometries import nfsu_bundle_texture_index

    path = id_to_path(file_id)
    if not os.path.isfile(path) or not os.path.getsize(path):
        return {}, {}
    try:
        index = nfsu_bundle_texture_index(path)
        if index:
            return {top: join_id(file_id, f'chunks/{top}/data') for top in set(index.values())}, index
        _, _, data = require_file(path)
        if 'chunks' not in data and isinstance(data.get('data'), dict) and 'chunks' in data['data']:
            # a compressed bundle
            return {
                k: join_id(file_id, f'data/chunks/{k}/data')
                for k, chunk in enumerate(data['data']['chunks'])
                if isinstance(chunk['data'], dict) and chunk['data'].get('chunk_id') == 0xB3300000
            }, None
    except Exception:
        pass
    return {}, {}


def nfsu_mesh_texture_hashes(meshes: Iterable, parts: Optional[Dict[int, Iterable[int]]] = None) -> List[int]:
    """The name hashes of the textures meshes (`nfsu_geometry_meshes`) draw: their parts' and their NFSMW materials'
    maps; `parts`: only these parts of the mesh of that index"""
    from serializers.geometries import nfsmw_material_maps

    hashes = []
    for k, mesh in enumerate(meshes):
        wanted = None if parts is None else set(parts.get(k, ()))
        for part, (texture_id, _) in enumerate(mesh.parts):
            if wanted is not None and part not in wanted:
                continue
            hashes.append(texture_id)
            hashes.extend(nfsmw_material_maps(mesh, part).values())
    return hashes
