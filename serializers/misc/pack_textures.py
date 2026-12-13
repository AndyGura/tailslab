"""One texture of a Black Box texture pack (TPK) as a resource of its own: the record of the texture in the pack (NFSU /
NFSU2 / NFSMW `NfsuTextureInfo`, the compressed packs' `NfsuCompressedTexture`, NFS HP2 PS2 `Nfs6Ps2TextureInfo`;
`PackTextureSerializer`, the GUI's texture pack view). `pack_texture(id)` gives its levels (the full-size image and
its mipmaps) and encodes an image of its size into its stored format, the mipmaps made again from it (box filter), as
the new data of the pack's chunks; `texture_pack_entries(pack_id)` lists the textures of a pack for the GUI.

Level layouts, checked on every texture of the games' packs: NFSU keeps `num_mipmap_levels` levels (the full-size
image counted) back to back from `image_placement`; NFS HP2 PS2 keeps `num_mipmaps` + 1 levels, level n > 0 at
`levels[n - 1].next_level_offset` 256-byte blocks from `image_placement`, swizzled when `levels[n].swizzled`. An
NFSU2 / NFSMW compressed texture is JDLZ or HUFF data of its levels, its palette, its info (124 bytes) and format (32
bytes) at a 0x40-aligned file offset in the data chunk (leftover bytes between them), an NFSU car pack's texture JDLZ
data of its levels, back to back: the new data takes the old one's place, the textures after it moved by a multiple
of 0x80 when it does not fit"""

import re
from io import BytesIO
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PIL import Image

from library.utils.id import join_id, split_id

# the path of a texture record in its pack: PS2 sub_chunks/<infos>/data/textures/<i>, NFSU
# sub_chunks/<info container>/data/sub_chunks/<infos or compressed textures>/data/textures/<i>
_RECORD_PATHS = [re.compile(r'(?:(.*)/)?((?:sub_chunks/\d+/data/){%d}textures/(\d+))' % depth) for depth in (1, 2)]
# the shift of the textures stored apart after a texture whose new data is longer: keeps the 0x40 alignment of NFSU2's
# and the 0x80 of the chunks after the data chunk
_COMPRESSED_SHIFT = 0x80


def _sub_chunk(parent: dict, chunk_id: int) -> Tuple[Optional[int], Optional[dict]]:
    """Index and data of the first sub-chunk `chunk_id` of a chunk (the id of an unloaded one read without parsing it)"""
    for i, x in enumerate(parent['sub_chunks']):
        if isinstance(x['data'], dict) and x['data'].get('chunk_id') == chunk_id:
            return i, x['data']
    return None, None


def _mip_images(image: Image.Image, sizes: List[Tuple[int, int]]) -> List[Image.Image]:
    """The image and its mipmaps of `sizes` (the first one: the image's), box filtered from it"""
    return [image] + [image.resize(size, Image.Resampling.BOX) for size in sizes[1:]]


def _level_sizes(width: int, height: int, count: int) -> List[Tuple[int, int]]:
    return [(max(1, width >> n), max(1, height >> n)) for n in range(count)]


class PackTexture:
    """A texture of a pack: `name`, `width`, `height`, `format` (a label), `level_sizes` (the full-size image first),
    `png_levels()` its images as exported (indexed for a palette texture), `encode(image)` the new data"""

    name: str
    width: int
    height: int
    format: str
    level_sizes: List[Tuple[int, int]]

    def __init__(self, pack_id: str, pack: dict, record_path: str, index: int):
        self.pack_id = pack_id
        self.pack = pack
        self.record_path = record_path
        self.index = index

    def png_levels(self, mipmaps: bool = True) -> List[Image.Image]:
        """The full-size image and, with `mipmaps`, its mipmaps"""
        raise NotImplementedError

    def encoded(self, levels: List[Image.Image]) -> Tuple[dict, Dict[str, dict]]:
        """The new data of the record and of the other chunks (by resource id) for the RGBA images of every level"""
        raise NotImplementedError

    def entry(self) -> Dict[str, Any]:
        """The texture for the GUI's list"""
        return {
            'name': self.name,
            'path': self.record_path,
            'format': self.format,
            'width': self.width,
            'height': self.height,
            'mipmaps': len(self.level_sizes) - 1,
        }

    def encode(self, image: Image.Image) -> Tuple[dict, Dict[str, dict]]:
        """The new data of the record and of the other chunks the texture is stored in (by resource id) for `image`, of
        the texture's size: nothing changed for the image the texture shows (an import of an export)"""
        image = image.convert('RGBA')
        if image.size != (self.width, self.height):
            raise ValueError(f'The texture is {self.width}x{self.height}: import an image of that size')
        if image.tobytes() == self.png_levels(mipmaps=False)[0].convert('RGBA').tobytes():
            return dict(self.record), {}
        return self.encoded(_mip_images(image, self.level_sizes))

    def resource_id(self, *path) -> str:
        return join_id(self.pack_id, *[str(x) for x in path])


class NfsuPackTexture(PackTexture):
    """A texture of an NFSU / NFSU2 / NFSMW pack: its levels and palette in the data chunk (`NfsuTextureInfos`), or
    in its own compressed data in the data chunk, at the offset of an entry (`stored`): an NFSU car pack's
    `NfsuTextureLocations` (in the order of the infos), an NFSU2 / NFSMW pack's `NfsuCompressedTextures` (no infos:
    the info and format end the uncompressed data)"""

    def __init__(self, pack_id: str, pack: dict, record_path: str, index: int):
        from resources.blackbox.bitmaps.nfsu import NfsuTextureFormat, NfsuTextureInfo
        from serializers.bitmaps import (
            _NFSU_D3D_A8R8G8B8,
            _NFSU_D3D_P8,
            _NFSU_DXT_FOURCC,
            _nfsu_info_from_start,
            nfsu_texture_blob,
            nfsu_texture_compression,
        )

        super().__init__(pack_id, pack, record_path, index)
        self.info_index, info_container = _sub_chunk(pack, 0xB3310000)
        self.data_container_index, data_container = _sub_chunk(pack, 0xB3320000)
        self.data_index, self.data_chunk = _sub_chunk(data_container, 0x33320002)
        _, infos = _sub_chunk(info_container, 0x33310004)
        # the entries of the textures stored apart, the key of their stored size
        self.entries_index, entries = _sub_chunk(info_container, 0x33310003)
        self.size_key = 'size' if infos else 'compressed_size'
        self.entries = entries['textures'] if entries else None
        self.stored = self.entries[index] if self.entries and index < len(self.entries) else None
        blob = (
            nfsu_texture_blob(self.data_chunk['data'], self.entries, self.stored, self.size_key) if self.stored else b''
        )
        self.algorithm = nfsu_texture_compression(blob)
        self.tail = b''
        if infos:
            self.record = self.info = infos['textures'][index]
            _, formats = _sub_chunk(info_container, 0x33310005)
            self.d3d_format = formats['formats'][index]['format'] if formats else None
        else:
            self.record = self.stored
        if self.algorithm is None:
            self.stored = None
            self.buffer = self.data_chunk['data']
        else:
            raw = self.algorithm.uncompress(BytesIO(blob), len(blob))
            if not infos:
                self.info = NfsuTextureInfo().unpack_from_bytes(raw[-156:-32])
                self.d3d_format = NfsuTextureFormat().unpack_from_bytes(raw[-32:])['format']
                raw, self.tail = raw[:-156], raw[-156:]
            self.info = _nfsu_info_from_start(self.info)
            self.buffer = raw
        self.image_offset, self.palette_offset = self.info['image_placement'], self.info['palette_placement']
        self.name = self.info['name']
        self.width, self.height = self.info['width'], self.info['height']
        self.level_sizes = _level_sizes(self.width, self.height, max(1, self.info['num_mipmap_levels']))
        self.dxt = _NFSU_DXT_FOURCC.get(self.d3d_format)
        self.palettized = self.d3d_format == _NFSU_D3D_P8
        if self.dxt is None and not self.palettized and self.d3d_format != _NFSU_D3D_A8R8G8B8:
            raise NotImplementedError(f'Unsupported NFSU texture format {self.d3d_format}')
        self.format = self.dxt or ('8-bit, 256 colours' if self.palettized else '32-bit')
        if self.algorithm is not None:
            self.format += f' · {bytes(blob[:4]).decode()} compressed'

    def _level_offsets(self) -> List[int]:
        from library.utils.dxt import dxt_byte_len

        offsets, offset = [], self.image_offset
        for width, height in self.level_sizes:
            offsets.append(offset)
            if self.dxt:
                offset += dxt_byte_len(self.dxt, width, height)
            else:
                offset += width * height * (1 if self.palettized else 4)
        return offsets

    def png_levels(self, mipmaps: bool = True) -> List[Image.Image]:
        from serializers.bitmaps import nfsu_texture_to_image

        return [
            nfsu_texture_to_image(
                {**self.info, 'width': w, 'height': h, 'image_placement': offset},
                self.d3d_format,
                self.buffer,
                indexed=True,
            )
            for (w, h), offset in zip(self.level_sizes[: None if mipmaps else 1], self._level_offsets())
        ]

    def encoded(self, levels: List[Image.Image]) -> Tuple[dict, Dict[str, dict]]:
        from library.utils.colors import image_rgba
        from library.utils.dxt import encode_dxt
        from resources.eac.utils import quantize_images_to_8bit

        buffer = bytearray(self.buffer)
        if self.palettized:
            # stored B, G, R, A; kept when it holds the image's colours (the vinyls' weights and masks)
            stored = np.frombuffer(self.buffer, np.uint8, 1024, self.palette_offset).reshape(256, 4)
            hint = [int(b) << 8 | int(g) << 16 | int(r) << 24 | int(a) for b, g, r, a in stored.tolist()]
            indexes, palette = quantize_images_to_8bit(levels, 256, keep_alpha=True, palette_hint=hint)
            colors = np.array(palette + [0] * (256 - len(palette)), dtype='>u4').view(np.uint8).reshape(256, 4)
            # stored B, G, R, A
            buffer[self.palette_offset : self.palette_offset + 1024] = colors[:, [2, 1, 0, 3]].tobytes()
            pixels = [bytes(x) for x in indexes]
        elif self.dxt:
            pixels = [encode_dxt(self.dxt, level.width, level.height, image_rgba(level)) for level in levels]
        else:
            pixels = [level.tobytes('raw', 'BGRA') for level in levels]
        for offset, level in zip(self._level_offsets(), pixels):
            buffer[offset : offset + len(level)] = level
        data_id = self.resource_id(
            'sub_chunks', self.data_container_index, 'data', 'sub_chunks', self.data_index, 'data'
        )
        if self.stored is None:
            return dict(self.record), {data_id: {**self.data_chunk, 'data': bytes(buffer)}}
        return self._relaid(bytes(buffer) + self.tail, data_id)

    def _relaid(self, raw: bytes, data_id: str) -> Tuple[dict, Dict[str, dict]]:
        """The compressed data of uncompressed data `raw` in place of the texture's, the textures after it moved by a
        multiple of 0x80 when it is longer than the room up to the next one"""
        blob = self.algorithm.compress(BytesIO(raw), len(raw))
        base, data = min(e['offset'] for e in self.entries), self.data_chunk['data']
        start = self.stored['offset'] - base
        after = sorted(e['offset'] - base for e in self.entries if e['offset'] > self.stored['offset'])
        room = (after[0] if after else len(data)) - start
        shift = 0
        if len(blob) > room:
            shift = -(-(len(blob) - room) // _COMPRESSED_SHIFT) * _COMPRESSED_SHIFT
        new_data = data[:start] + blob + bytes(room + shift - len(blob)) + data[start + room :]
        entries = [
            {
                **e,
                'offset': e['offset'] + shift if e['offset'] > self.stored['offset'] else e['offset'],
                self.size_key: len(blob) if e is self.stored else e[self.size_key],
            }
            for e in self.entries
        ]
        entries_id = self.resource_id('sub_chunks', self.info_index, 'data', 'sub_chunks', self.entries_index, 'data')
        _, entries_chunk = _sub_chunk(_sub_chunk(self.pack, 0xB3310000)[1], 0x33310003)
        record = dict(self.record) if self.record is not self.stored else entries[self.index]
        return record, {
            entries_id: {**entries_chunk, 'textures': entries},
            data_id: {**self.data_chunk, 'data': new_data},
        }


class Nfs6Ps2PackTexture(PackTexture):
    """A texture of an NFS HP2 PS2 pack (`Nfs6Ps2TextureInfos`): 4 / 8-bit palette indexes (swizzled or row by row) or
    32-bit pixels and the palette in the data chunk, alpha 0x80 opaque (doubled when decoded, halved when encoded)"""

    def __init__(self, pack_id: str, pack: dict, record_path: str, index: int):
        super().__init__(pack_id, pack, record_path, index)
        _, infos = _sub_chunk(pack, 0x30300003)
        self.data_index, self.data_chunk = _sub_chunk(pack, 0x30300004)
        self.record = self.info = infos['textures'][index]
        self.name = self.info['name']
        self.width, self.height = self.info['width'], self.info['height']
        self.bits = self.info['bits_per_pixel']
        self.level_sizes = _level_sizes(self.width, self.height, self.info['num_mipmaps'] + 1)
        swizzled = self.info['levels'][0]['swizzled']
        colours = {4: '4-bit, 16 colours', 8: '8-bit, 256 colours', 32: '32-bit'}.get(self.bits, f'{self.bits}-bit')
        self.format = colours + (' · swizzled' if swizzled else '')

    def _level_offsets(self) -> List[int]:
        start = self.info['image_placement']
        return [start] + [
            start + self.info['levels'][n]['next_level_offset'] * 256 for n in range(len(self.level_sizes) - 1)
        ]

    def _level(self, n: int) -> dict:
        # six level records (the GS's): a seventh level (6 mipmaps: W_MOUNTVERS1 of TEX11LOCATION) is small, unswizzled
        levels = self.info['levels']
        return levels[n] if n < len(levels) else {**levels[-1], 'swizzled': 0}

    def _level_info(self, n: int) -> dict:
        width, height = self.level_sizes[n]
        offset = self._level_offsets()[n]
        return {
            **self.info,
            'width': width,
            'height': height,
            'image_placement': offset,
            'levels': [self._level(n)],
        }

    def _held_levels(self) -> int:
        """The number of levels the data chunk holds: a last mipmap may lie past it (12 textures of the games' packs:
        TEX41LOCATION.BIN's WOOD_SHNGLS1A)"""
        length = len(self.data_chunk['data'])
        for n, ((width, height), offset) in enumerate(zip(self.level_sizes, self._level_offsets())):
            if offset + width * height * self.bits // 8 > length:
                return max(1, n)
        return len(self.level_sizes)

    def png_levels(self, mipmaps: bool = True) -> List[Image.Image]:
        """The full-size image and, with `mipmaps`, the mipmaps the data chunk holds"""
        from serializers.bitmaps import nfs6_ps2_texture_to_image

        return [
            nfs6_ps2_texture_to_image(self._level_info(n), self.data_chunk['data'], indexed=True)
            for n in range(self._held_levels() if mipmaps else 1)
        ]

    def encoded(self, levels: List[Image.Image]) -> Tuple[dict, Dict[str, dict]]:
        from library.utils.ps2 import csm1_index, swizzle
        from resources.eac.utils import quantize_images_to_8bit

        def stored(rgba: np.ndarray) -> np.ndarray:
            rgba = rgba.reshape(-1, 4).copy()
            rgba[:, 3] = (rgba[:, 3].astype(np.uint16) + 1) // 2
            return rgba

        data = bytearray(self.data_chunk['data'])
        if self.bits == 32:
            pixels = [stored(np.frombuffer(level.tobytes(), dtype=np.uint8)).tobytes() for level in levels]
        else:
            num_colors = self.info['palette_size'] // 4
            indexes, palette = quantize_images_to_8bit(levels, num_colors, keep_alpha=True)
            colors = stored(np.array(palette + [0] * (num_colors - len(palette)), dtype='>u4').view(np.uint8))
            if self.bits == 8:
                colors = colors[[csm1_index(i) for i in range(num_colors)]]
            offset = self.info['palette_placement']
            data[offset : offset + len(colors) * 4] = colors.tobytes()
            pixels = []
            for n, level in enumerate(indexes):
                width, height = self.level_sizes[n]
                level = bytes(level)
                if self._level(n)['swizzled']:
                    pixels.append(swizzle(level, width, height, self.bits))
                elif self.bits == 8:
                    pixels.append(level)
                else:
                    # two pixels a byte, the last one of an odd count (a 1x1 mipmap) alone in its byte
                    values = np.frombuffer(level + bytes(len(level) % 2), dtype=np.uint8).reshape(-1, 2)
                    pixels.append((values[:, 0] | (values[:, 1] << 4)).astype(np.uint8).tobytes())
        for offset, level in zip(self._level_offsets()[: self._held_levels()], pixels):
            data[offset : offset + len(level)] = level
        data_id = self.resource_id('sub_chunks', self.data_index, 'data')
        return dict(self.record), {data_id: {**self.data_chunk, 'data': bytes(data)}}


def _pack_class(block):
    from resources.blackbox.bitmaps.nfs6_ps2 import Nfs6Ps2TexturePack
    from resources.blackbox.bitmaps.nfsu import NfsuTexturePack

    if isinstance(block, Nfs6Ps2TexturePack):
        return Nfs6Ps2PackTexture
    if isinstance(block, NfsuTexturePack):
        return NfsuPackTexture
    return None


def pack_texture(id: str) -> PackTexture:
    """The texture whose record has the resource id `id`"""
    from library import require_resource

    file_id, path = split_id(id)
    for pattern in _RECORD_PATHS:
        match = pattern.fullmatch(path or '')
        if match is None:
            continue
        pack_path, record_path, index = match.groups()
        (pack_id, block, pack), _ = require_resource(join_id(file_id, *pack_path.split('/')) if pack_path else file_id)
        texture_class = _pack_class(block)
        if texture_class is not None:
            return texture_class(pack_id, pack, record_path, int(index))
    raise ValueError(f'{id} is no texture of a texture pack')


def _pack_table(pack_id: str):
    """(pack id, the texture class, the path of the table of texture records in the pack, the table) of the pack
    `pack_id`; a table None for a pack without one"""
    from library import require_resource

    (pack_id, block, pack), _ = require_resource(pack_id)
    texture_class = _pack_class(block)
    if texture_class is NfsuPackTexture:
        info_index, info_container = _sub_chunk(pack, 0xB3310000)
        table_index, table = _sub_chunk(info_container, 0x33310004) if info_container else (None, None)
        if table is None and info_container:
            table_index, table = _sub_chunk(info_container, 0x33310003)
        prefix = f'sub_chunks/{info_index}/data/sub_chunks/{table_index}/data/textures'
    elif texture_class is Nfs6Ps2PackTexture:
        table_index, table = _sub_chunk(pack, 0x30300003)
        prefix = f'sub_chunks/{table_index}/data/textures'
    else:
        return pack_id, None, None, None
    return pack_id, texture_class, prefix, table


def texture_pack_entries(pack_id: str) -> List[Dict[str, Any]]:
    """The textures of the pack `pack_id` (`PackTexture.entry`: name, record path in the pack, format, size, mipmaps)"""
    pack_id, texture_class, prefix, table = _pack_table(pack_id)
    if table is None:
        return []
    from library import require_resource

    (_, _, pack), _ = require_resource(pack_id)
    entries = []
    for i in range(len(table['textures'])):
        try:
            entries.append(texture_class(pack_id, pack, f'{prefix}/{i}', i).entry())
        except NotImplementedError as e:
            entries.append({'name': f'#{i}', 'path': f'{prefix}/{i}', 'error': str(e)})
    return entries


def pack_texture_of_hash(pack_id: str, name_hash: int) -> Optional[Tuple[str, str]]:
    """(record path in the pack, name) of the texture of the name hash `name_hash` in the pack `pack_id`, None when the
    pack holds none"""
    pack_id, texture_class, prefix, table = _pack_table(pack_id)
    if table is None:
        return None
    from library import require_resource

    (_, _, pack), _ = require_resource(pack_id)
    for i, record in enumerate(table['textures']):
        if isinstance(record, dict) and record.get('name_hash') == name_hash:
            try:
                name = texture_class(pack_id, pack, f'{prefix}/{i}', i).name
            except Exception:
                name = record.get('name') or f'{name_hash:08x}'
            return f'{prefix}/{i}', name
    return None
