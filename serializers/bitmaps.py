from copy import deepcopy
from io import BytesIO
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image

from library.utils.colors import image_rgba, rgb_palette, rgba_image
from resources.blackbox.chunks import find_chunk
from resources.eac.bitmaps import EacPalette, ShpiText
from resources.eac.utils import TNFS_CONTROL_ART_PALETTE, determine_palette_for_8_bit_bitmap
from serializers import BaseFileSerializer
from serializers.base import PNG_UI, REVERSIBLE_PNG_UI, UiSerialization, current_resource, unique_name
from serializers.misc.path_utils import escaped_file_path


class ImageSerializer(BaseFileSerializer):
    ui = REVERSIBLE_PNG_UI
    linked_files = [TNFS_CONTROL_ART_PALETTE]

    def _transform_to_rgba(self, resource_id, data, palette_colors):
        if resource_id.startswith('8Bit'):
            bitmap = []
            for index in data:
                try:
                    bitmap.append(palette_colors[index])
                except IndexError:
                    bitmap.append(0)
            return bitmap
        elif resource_id.startswith('4Bit'):
            return [item for row in data for item in row]
        else:
            return data

    def _get_palette_colors(self, data: dict, block, id) -> List[int]:
        if not data['resource_id'].startswith('8Bit'):
            return []
        palette_colors = self._found_palette_colors(data, block, id)
        if palette_colors is None:
            return [0xFFFFFF00 | i for i in range(256)]
        return palette_colors

    @staticmethod
    def _found_palette_colors(data: dict, block, id) -> Optional[List[int]]:
        # the colors of the palette of an 8Bit bitmap as it is exported, None when it has none
        (_, palette_data) = determine_palette_for_8_bit_bitmap(block, data, id)
        if palette_data is None:
            return None
        palette_colors = [c for c in palette_data['colors']['data']]
        if id and '.CFM__' in id.upper():
            from serializers.misc.tnfs_car_colors import car_texture_palette

            # TNFS car textures: unique colors of the indices car_colors.json lists
            palette_colors = car_texture_palette(palette_colors)
        if palette_data['last_color_transparent']:
            palette_colors[255] = 0
        return palette_colors

    def to_image(self, data: dict, block=None, id=None, palette_colors=None) -> Image.Image:
        """The image as it is exported, always RGBA"""
        if palette_colors is None:
            palette_colors = self._get_palette_colors(data, block, id)
        bitmap = self._transform_to_rgba(data['resource_id'], data['bitmap'], palette_colors)
        return rgba_image(data['width'], data['height'], bitmap)

    def to_png_image(self, data: dict, block=None, id=None, palette_colors=None) -> Image.Image:
        """The image as it is saved to PNG: an 8Bit image is indexed (`indexed_image`), the others are `to_image`"""
        if palette_colors is None:
            palette_colors = self._get_palette_colors(data, block, id)
        if data['resource_id'].startswith('8Bit'):
            image = self.indexed_image(data['bitmap'], data['width'], data['height'], palette_colors)
            if image is not None:
                return image
        return self.to_image(data, palette_colors=palette_colors)

    @staticmethod
    def indexed_image(
        indexes: Sequence[int], width: int, height: int, palette_colors: List[int]
    ) -> Optional[Image.Image]:
        """8Bit pixels as an indexed (P) image which decodes to the RGBA of `to_image`, bytes under alpha 0 included:
        the pixels keep their indexes (duplicate palette colors are not merged), entry i is `palette_colors[i]`
        (transparent black past its end), RGB in PLTE, alpha in tRNS. The palette ends at the last index used, tRNS
        at the last entry not opaque (none when all are). None when an index is not 0..255"""
        try:
            pixels = bytes(indexes[: width * height])
        except ValueError, TypeError:
            return None
        if len(pixels) < width * height:
            return None
        count = max(pixels, default=0) + 1
        colors = list(palette_colors[:count]) + [0] * max(0, count - len(palette_colors))
        image = Image.frombytes('P', (width, height), pixels)
        image.putpalette(rgb_palette(colors), 'RGB')
        alpha = bytes(c & 0xFF for c in colors).rstrip(b'\xff')
        if alpha:
            image.info['transparency'] = alpha
        return image

    @staticmethod
    def save_png(image: Image.Image, file_path: str):
        """Saves an image made by `to_png_image`. Indexed images get the best zlib compression, they are small"""
        image.save(file_path, **({'compress_level': 9} if image.mode == 'P' else {}))

    def serialize(self, data: dict, path: str, id=None, block=None, **kwargs) -> List[str]:
        super().serialize(data, path, id=id, block=block)

        palette_colors = self._get_palette_colors(data, block, id)

        file_path = escaped_file_path(path, '.png')
        saved_files = [file_path]
        self.save_png(self.to_png_image(data, palette_colors=palette_colors), file_path)
        if data.get('mipmaps') and self.settings.images__save_mipmaps:
            from resources.eac.bitmaps import mipmap_level_dims

            is_8bit = data['resource_id'].startswith('8Bit')
            mipmaps_data = (
                data['mipmaps']
                if is_8bit
                else self._transform_to_rgba(data['resource_id'], data['mipmaps'], palette_colors)
            )
            offset = 0
            # every level down to 1x1, also for non-square images (64x128: 7 levels, the last 1x1)
            for mipmap_index, (width, height) in enumerate(mipmap_level_dims(data['width'], data['height'])):
                mipmap_path = f'{file_path[:-4]}_mm_{mipmap_index}.png'
                level = mipmaps_data[offset : offset + width * height]
                image = self.indexed_image(level, width, height, palette_colors) if is_8bit else None
                if image is None:
                    rgba = self._transform_to_rgba(data['resource_id'], level, palette_colors) if is_8bit else level
                    image = rgba_image(width, height, rgba)
                self.save_png(image, mipmap_path)
                saved_files.append(mipmap_path)
                offset += width * height
        if self.settings.images__save_embedded_palette:
            pal_serializer = PaletteSerializer()
            for i in range(1, 5):
                if i > 1:
                    pal_path = f'{file_path[:-4]}_pal{i}.pal.txt'
                    field_name = f'embedded_palette_{i}'
                else:
                    pal_path = f'{file_path[:-4]}_pal.pal.txt'
                    field_name = f'embedded_palette'
                if data.get(field_name):
                    pal_serializer.serialize(data[field_name], pal_path, block=EacPalette(), id=id + field_name)
                    saved_files.append(pal_path)
        if self.settings.images__save_texts and data.get('text'):
            text_serializer = ShpiTextSerializer()
            text_path = f'{file_path[:-4]}_extra'
            saved_files += text_serializer.serialize(data['text'], text_path, block=ShpiText(), id=id + '/text')
        return saved_files

    def deserialize(self, file_paths: List[str], id=None, block=None, **kwargs):
        """The image loaded under `id` with the pixels of the image file: format, position, hot spots, text and the
        other fields are kept, mipmaps are made again. Without such an image, a new 32-bit one"""
        if len(file_paths) == 0:
            raise Exception('No image file provided to ImageSerializer')
        if len(file_paths) != 1:
            raise Exception('ImageSerializer can only deserialize one file at once')
        current = self._current_image(id)
        if current is None:
            return self.new_image_data(file_paths[0], block)
        return self._with_pixels_of(current, file_paths[0], block, id)

    @staticmethod
    def new_image_data(file_path: str, block) -> dict:
        """A new 32-bit image with the pixels of the image file"""
        image = Image.open(file_path)
        data = block.new_data()
        data['resource_id'] = '32Bit color format bitmap'
        data['width'] = image.width
        data['height'] = image.height
        data['bitmap'] = image_rgba(image)
        return data

    @staticmethod
    def _current_image(id) -> Optional[dict]:
        # the image loaded under `id`, which the import replaces
        current = current_resource(id)
        return current if current is not None and 'bitmap' in current and 'resource_id' in current else None

    def _with_pixels_of(self, current: dict, file_path: str, block, id) -> dict:
        from library.utils.number_utils import is_power_of_two

        new_image = self.new_image_data(file_path, block)
        width, height, pixels = new_image['width'], new_image['height'], new_image['bitmap']
        color_format = current['resource_id']
        # the palette the image is exported with (without one in the file, the index in the alpha channel), looked
        # up before the change: the palette of an image is found by comparing the image data
        palette_colors = self._get_palette_colors(current, block, id)
        data = {k: (v if k in ('bitmap', 'mipmaps') else deepcopy(v)) for k, v in current.items()}
        data['width'], data['height'] = width, height
        if color_format == '8Bit':
            exact_only = []
            if id and '.CFM__' in id.upper():
                from serializers.misc.tnfs_car_colors import LIGHT_BAR_INDICES, TAIL_LIGHT_INDEX

                # the game recolors these: only pixels of exactly their color take them
                exact_only = LIGHT_BAR_INDICES + [TAIL_LIGHT_INDEX]
            data['bitmap'] = self.to_palette_indexes(pixels, palette_colors, exact_only)
            if (width, height) == (current['width'], current['height']):
                data['bitmap'] = self._keep_unchanged_indexes(data['bitmap'], current['bitmap'], pixels, palette_colors)
        elif color_format.startswith('4Bit'):
            # the exported 4Bit image is white with the 4-bit value in the alpha channel
            data['bitmap'] = block._convert_pixels_to_4bit(
                pixels, '32Bit color format bitmap', 'alpha', [(width, height)]
            )
        elif color_format != '32Bit color format bitmap':
            # the colors the format can hold, as the color model conversion does
            data['bitmap'] = block._native_to_internal(
                color_format, width, height, block._internal_to_native(color_format, width, height, pixels)
            )
        else:
            data['bitmap'] = pixels
        if current.get('mipmaps') is not None and data['bitmap'] != current['bitmap']:
            data['mipmaps'] = None
            if is_power_of_two(width) and is_power_of_two(height) and (width > 1 or height > 1):
                block.action_generate_mipmaps(data)
        return data

    @staticmethod
    def _keep_unchanged_indexes(indexes: List[int], current_indexes: List[int], pixels: List[int], palette: List[int]):
        # a pixel which still has the color of its index keeps that index: a palette can have one color several times
        colors = np.asarray(palette + [0], dtype=np.uint32)
        current = np.asarray(current_indexes, dtype=np.int64)
        current_colors = colors[np.where((current >= 0) & (current < len(palette)), current, len(palette))]
        unchanged = current_colors == np.asarray(pixels, dtype=np.uint32)
        return np.where(unchanged, current, np.asarray(indexes, dtype=np.int64)).tolist()

    @staticmethod
    def to_palette_indexes(pixels: List[int], palette: List[int], exact_only: Sequence[int] = ()) -> List[int]:
        """RGBA pixels -> indexes of the same palette color (the first one), else of the nearest one (a transparent
        pixel: of the nearest transparent entry when there is one, by its color: the grey levels of a mask kept). The
        `exact_only` indexes are taken by their exact color only"""
        if len(pixels) == 0:
            return []
        first_index = {}
        for i, color in enumerate(palette):
            first_index.setdefault(color, i)
        candidates = [i for i in range(len(palette)) if i not in exact_only] or list(range(len(palette)))
        transparent = [i for i in candidates if palette[i] & 0xFF == 0]

        def channels(colors):
            colors = np.asarray(colors, dtype=np.uint32)
            return np.stack([(colors >> shift) & 0xFF for shift in (24, 16, 8, 0)], axis=-1).astype(np.int32)

        def nearest(searched_pixels, among: List[int]) -> List[int]:
            among_channels = channels([palette[i] for i in among])
            searched = channels(searched_pixels)
            found = []
            for start in range(0, len(searched), 4096):
                chunk = searched[start : start + 4096]
                distances = ((chunk[:, None, :] - among_channels[None, :, :]) ** 2).sum(axis=-1)
                found.extend(np.asarray(among)[distances.argmin(axis=1)].tolist())
            return found

        unique_pixels, inverse = np.unique(np.asarray(pixels, dtype=np.uint32), return_inverse=True)
        unique_indexes = np.zeros(len(unique_pixels), dtype=np.int64)
        to_search, to_search_transparent = [], []
        for n, pixel in enumerate(unique_pixels.tolist()):
            if pixel in first_index:
                unique_indexes[n] = first_index[pixel]
            elif pixel & 0xFF == 0 and transparent:
                to_search_transparent.append(n)
            else:
                to_search.append(n)
        if to_search:
            unique_indexes[to_search] = nearest(unique_pixels[to_search], candidates)
        if to_search_transparent:
            unique_indexes[to_search_transparent] = nearest(unique_pixels[to_search_transparent], transparent)
        return unique_indexes[inverse.reshape(-1)].tolist()


class TargaImageSerializer(BaseFileSerializer):
    ui = REVERSIBLE_PNG_UI

    def serialize(self, data: bytes, path: str, id=None, block=None, **kwargs) -> List[str]:
        super().serialize(data, path, id=id, block=block)
        file_path = escaped_file_path(path, '.png')
        tga_image = Image.open(BytesIO(data))
        tga_image_rgba = tga_image.convert('RGBA')
        tga_image_rgba.save(file_path)
        return [file_path]

    def deserialize(self, file_paths: List[str], id=None, block=None, **kwargs):
        if len(file_paths) == 0:
            raise Exception('No image file provided to TargaImageSerializer')
        if len(file_paths) != 1:
            raise Exception('TargaImageSerializer can only deserialize one file at once')
        image = Image.open(file_paths[0])
        image_rgba = image.convert('RGBA')
        tga_buffer = BytesIO()
        image_rgba.save(tga_buffer, format='TGA')
        return tga_buffer.getvalue()


class PcxImageSerializer(TargaImageSerializer):
    """A PCX file (`PcxImage`) to PNG (RGBA) and back (an image saved as PCX by Pillow: 8-bit with a palette, or
    24-bit)"""

    def deserialize(self, file_paths: List[str], id=None, block=None, **kwargs):
        if len(file_paths) != 1:
            raise Exception('PcxImageSerializer takes one image file')
        image = Image.open(file_paths[0])
        if image.mode not in ('P', 'L', '1', 'RGB'):
            image = image.convert('RGB')
        buffer = BytesIO()
        image.save(buffer, format='PCX')
        return buffer.getvalue()


class PsxImageSerializer(BaseFileSerializer):
    """PNG of a PSX image (`PsxImage`) as the game shows it: a rotated image is turned back, a transposed one transposed
    back, 4-bit and 8-bit images are indexed PNGs with their CLUT colors (like PC 8Bit images,
    `ImageSerializer.indexed_image`), 16-bit ones RGBA. The PSX color 0x0000 is transparent, every other one opaque
    (`psx_color_to_rgba`). An image without pixels (0 x 0:
    `J018` of the Japanese disc's BNR32 `KBNR.PSH`, its CLUT all 0x0000) is a transparent 1 x 1 PNG: its polygons show
    nothing"""

    ui = PNG_UI

    @staticmethod
    def palette_colors(data: dict) -> Optional[List[int]]:
        """The CLUT colors as RGBA, None for a 16-bit image"""
        from resources.eac.psx_bitmaps import psx_colors_to_rgba

        if data['resource_id'] == '16Bit PSX' or data.get('clut') is None:
            return None
        return psx_colors_to_rgba(data['clut']['colors']).tolist()

    @staticmethod
    def pixel_values(data: dict) -> np.ndarray:
        """Pixels as stored (height x width): CLUT indexes, or PSX colors of a 16-bit image"""
        from resources.eac.psx_bitmaps import psx_row_bytes

        width, height, resource_id = data['width'], data['height'], data['resource_id']
        row_bytes = psx_row_bytes(resource_id, width)
        rows = np.frombuffer(bytes(data['bitmap'])[: row_bytes * height], dtype=np.uint8).reshape(height, row_bytes)
        if resource_id == '4Bit PSX':
            values = np.stack([rows & 0x0F, rows >> 4], axis=-1).reshape(height, row_bytes * 2)
        elif resource_id == '8Bit PSX':
            values = rows
        elif resource_id == '16Bit PSX':
            values = rows.view('<u2').reshape(height, row_bytes // 2)
        else:
            raise NotImplementedError(f'Unknown PSX image type {resource_id}')
        return values[:, :width]

    @staticmethod
    def _as_shown(image: Image.Image, data: dict) -> Image.Image:
        from resources.eac.psx_bitmaps import psx_image_is_rotated, psx_image_is_transposed

        if psx_image_is_rotated(data):
            # stored rotated: the left column, bottom to top, is the top row
            return image.transpose(Image.Transpose.ROTATE_270)
        if psx_image_is_transposed(data):
            # stored transposed: the left column, top to bottom, is the top row
            return image.transpose(Image.Transpose.TRANSPOSE)
        return image

    def to_image(self, data: dict, **kwargs) -> Image.Image:
        """The image as the game shows it, RGBA"""
        return self.to_png_image(data).convert('RGBA')

    def to_png_image(self, data: dict) -> Image.Image:
        from resources.eac.psx_bitmaps import psx_colors_to_rgba

        if data['width'] == 0 or data['height'] == 0:
            return Image.new('RGBA', (1, 1), (0, 0, 0, 0))
        values = self.pixel_values(data)
        palette = self.palette_colors(data)
        height, width = values.shape
        if palette is not None:
            image = ImageSerializer.indexed_image(values.astype(np.uint8).reshape(-1).tolist(), width, height, palette)
        else:
            image = rgba_image(width, height, psx_colors_to_rgba(values.reshape(-1)))
        return self._as_shown(image, data)

    def serialize(self, data: dict, path: str, id=None, block=None, **kwargs) -> List[str]:
        super().serialize(data, path, id=id, block=block)
        file_path = escaped_file_path(path, '.png')
        ImageSerializer.save_png(self.to_png_image(data), file_path)
        saved_files = [file_path]
        palette = self.palette_colors(data)
        if self.settings.images__save_embedded_palette and palette is not None:
            pal_path = f'{file_path[:-4]}_pal.pal.txt'
            with open(pal_path, 'w') as f:
                f.write('PsxClut\n')
                f.write('Color model: PSX 16-bit (exported as RGBA)\n')
                for i, (raw, color) in enumerate(zip(data['clut']['colors'], palette)):
                    f.write(f'\n{hex(i)}:\t#{hex(color)}\t(raw {hex(raw)})')
                f.write('\n')
            saved_files.append(pal_path)
        return saved_files


class PaletteSerializer(BaseFileSerializer):
    ui = UiSerialization('txt', suffix='.pal.txt', reversible=True)

    def serialize(self, data: dict, path: str, id=None, block=None, **kwargs) -> List[str]:
        if not path.endswith('.pal.txt'):
            path += '.pal.txt'
        super().serialize(data, path, id=id, block=block)
        with open(path, 'w') as f:
            f.write(f'{block.__class__.__name__}\n')
            f.write(f'Color model: {data["resource_id"]}\n')
            for i, color in enumerate(data['colors']['data']):
                f.write(f'\n{hex(i)}:\t#{hex(color)}')
            f.write('\n')
        return [path]

    def deserialize(self, file_paths: List[str], id=None, block=None, **kwargs):
        data = block.new_data()
        colors = []
        if len(file_paths) != 1:
            raise Exception('PaletteSerializer can only deserialize one file at once')
        with open(file_paths[0], 'r') as f:
            lines = f.readlines()
            if len(lines) > 1 and lines[1].startswith('Color model: '):
                new_resource_id = lines[1].strip().replace('Color model: ', '')
                if new_resource_id not in block.field_blocks_map['resource_id'].enum_name_map:
                    raise Exception(f'Invalid palette file format, unknown color model: "{new_resource_id}"')
            else:
                raise Exception('Invalid palette file format, missing color model line')
            try:
                for line in lines[1:]:
                    line = line.strip()
                    if line and ':' in line:
                        parts = line.split(':\t#')
                        if len(parts) == 2:
                            color_hex = parts[1].strip()
                            color = int(color_hex, 16)
                            colors.append(color)
            except Exception as e:
                raise Exception(f'Error while parsing palette file: {e}')

        data['resource_id'] = new_resource_id
        data['colors']['data'] = colors
        return data


class ShpiTextSerializer(BaseFileSerializer):
    def serialize(self, data: dict, path: str, id=None, block=None, **kwargs) -> List[str]:
        super().serialize(data, path)
        with open(f'{path}.txt', 'w') as file:
            file.write(data['text'])
        return [f'{path}.txt']


# Direct3D formats of NFS Underground textures
_NFSU_D3D_A8R8G8B8 = 0x15
_NFSU_D3D_P8 = 0x29
_NFSU_DXT_FOURCC = {int.from_bytes(x.encode(), 'little'): x for x in ['DXT1', 'DXT3', 'DXT5']}


def nfsu_texture_blob(data: bytes, entries: List[dict], entry: dict, size_key: str) -> bytes:
    """The stored data of a texture of a pack keeping its textures apart in the data chunk `data` (`entries`: the
    `NfsuTextureLocations` of an NFSU car pack, `size_key` "size", the `NfsuCompressedTextures` of an NFSU2 / NFSMW one,
    "compressed_size"): their offsets are absolute in the file, the first texture starts the data chunk payload"""
    start = entry['offset'] - min(e['offset'] for e in entries)
    return data[start : start + entry[size_key]]


def nfsu_texture_compression(blob: bytes):
    """The compression of the stored data of a texture by its magic (JDLZ, HUFF), None for data of no compression"""
    from resources.eac.compressions.huff import HuffCompression
    from resources.eac.compressions.jdlz import JdlzCompression

    algorithm = {b'JDLZ': JdlzCompression, b'HUFF': HuffCompression}.get(bytes(blob[:4]))
    return algorithm() if algorithm else None


def nfsu_uncompressed_texture(blob: bytes) -> Optional[bytes]:
    """The stored data of a texture uncompressed, None for data of no compression (`nfsu_texture_compression`)"""
    from io import BytesIO

    algorithm = nfsu_texture_compression(blob)
    return algorithm.uncompress(BytesIO(blob), len(blob)) if algorithm else None


def _nfsu_compressed_textures(compressed: dict, data: bytes, name_hashes: Optional[set] = None) -> List[tuple]:
    from resources.blackbox.bitmaps.nfsu import NfsuTextureFormat, NfsuTextureInfo

    entries = compressed['textures']
    res = []
    for e in entries:
        if name_hashes is not None and e['name_hash'] not in name_hashes:
            continue
        raw = nfsu_uncompressed_texture(nfsu_texture_blob(data, entries, e, 'compressed_size'))
        if raw is None:
            continue
        info = NfsuTextureInfo().unpack_from_bytes(raw[-156:-32])
        d3d_format = NfsuTextureFormat().unpack_from_bytes(raw[-32:])['format']
        res.append((_nfsu_info_from_start(info), d3d_format, raw[:-156]))
    return res


def _nfsu_info_from_start(info: dict) -> dict:
    """The info of a texture whose data starts its own bytes: its image at 0, its palette after it"""
    return {**info, 'image_placement': 0, 'palette_placement': info['palette_placement'] - info['image_placement']}


def nfsu_texture_pack_textures(tpk_data: dict, name_hashes: Optional[set] = None) -> List[tuple]:
    """Textures of NFS Underground texture pack (TPK chunk data): list of (texture info, Direct3D format, data
    bytes). Texture info offsets point into the data bytes: the data chunk of the pack, the uncompressed texture of
    an NFSU2 / NFSMW compressed pack (no infos chunk: info and format at the end of each texture) or of an NFSU car
    pack (its textures JDLZ-compressed apart, `NfsuTextureLocations` in the order of the infos, whose placements count
    in the textures uncompressed back to back). `name_hashes`: only the textures of these name hashes (the others not
    uncompressed)"""
    info_container = find_chunk(tpk_data['sub_chunks'], 0xB3310000)
    data_container = find_chunk(tpk_data['sub_chunks'], 0xB3320000)
    if info_container is None or data_container is None:
        return []
    infos = find_chunk(info_container['sub_chunks'], 0x33310004)
    formats = find_chunk(info_container['sub_chunks'], 0x33310005)
    compressed = find_chunk(info_container['sub_chunks'], 0x33310003)
    data_chunk = find_chunk(data_container['sub_chunks'], 0x33320002)
    if data_chunk is None:
        return []
    if infos is None:
        return _nfsu_compressed_textures(compressed, data_chunk['data'], name_hashes) if compressed else []
    format_values = [f['format'] for f in formats['formats']] if formats else []
    res = []
    for i, info in enumerate(infos['textures']):
        if name_hashes is not None and info['name_hash'] not in name_hashes:
            continue
        d3d_format = format_values[i] if i < len(format_values) else None
        located = compressed['textures'] if compressed and i < len(compressed['textures']) else None
        raw = (
            nfsu_uncompressed_texture(nfsu_texture_blob(data_chunk['data'], located, located[i], 'size'))
            if located
            else None
        )
        res.append(
            (info, d3d_format, data_chunk['data']) if raw is None else (_nfsu_info_from_start(info), d3d_format, raw)
        )
    return res


def nfsu_texture_to_image(info: dict, d3d_format: int, data: bytes, indexed: bool = False) -> Image.Image:
    """Full-size image of NFS Underground texture, RGBA. With `indexed`, a palettized (P8) texture is an indexed image
    (`ImageSerializer.indexed_image`) of the same RGBA, to save it to PNG"""
    import numpy as np
    from library.utils.dxt import decode_dxt, dxt_byte_len

    width, height = info['width'], info['height']
    offset = info['image_placement']
    if d3d_format in _NFSU_DXT_FOURCC:
        dxt_format = _NFSU_DXT_FOURCC[d3d_format]
        pixels = decode_dxt(dxt_format, width, height, data[offset : offset + dxt_byte_len(dxt_format, width, height)])
        return Image.frombytes('RGBA', (width, height), np.array(pixels, dtype='>u4').tobytes())
    if d3d_format == _NFSU_D3D_A8R8G8B8:
        return Image.frombytes('RGBA', (width, height), data[offset : offset + width * height * 4], 'raw', 'BGRA')
    if d3d_format == _NFSU_D3D_P8:
        indices = np.frombuffer(data[offset : offset + width * height], dtype=np.uint8)
        palette_offset = info['palette_placement']
        palette = np.frombuffer(data[palette_offset : palette_offset + 1024], dtype=np.uint8)
        palette = np.pad(palette, (0, 1024 - len(palette))).reshape(256, 4)[:, [2, 1, 0, 3]]
        if indexed and len(indices) == width * height:
            colors = np.frombuffer(np.ascontiguousarray(palette).tobytes(), dtype='>u4').tolist()
            return ImageSerializer.indexed_image(indices.tolist(), width, height, colors)
        return Image.frombytes('RGBA', (width, height), palette[indices].tobytes())
    raise NotImplementedError(f'Unsupported NFSU texture format {d3d_format}')


def texture_anim_pack_frames(data: dict) -> Dict[int, Tuple[int, List[int]]]:
    """The animations of a Black Box animated textures chunk (`TextureAnimPack` data, NFSU and NFS HP2 PS2): name hash of
    each frame's texture -> (frames per second, the frames' name hashes in the order the game shows them to a mesh
    drawing that texture: from it on, UpdateTextureAnimations SLUS_203.62 0x1abd80, Speed1.exe 0x545ea0). Animations
    of 0 frames per second (always frame 0) are left out"""
    records = find_chunk(data['sub_chunks'], 0x30300102)
    frames = find_chunk(data['sub_chunks'], 0x30300103)
    animations = {}
    if not records or not frames:
        return animations
    start = 0
    for record in records['animations']:
        hashes = [x['texture_hash'] for x in frames['frames'][start : start + record['num_frames']]]
        start += record['num_frames']
        if record['frames_per_second'] <= 0:
            continue
        for j, texture_hash in enumerate(hashes):
            animations.setdefault(texture_hash, (record['frames_per_second'], hashes[j:] + hashes[:j]))
    return animations


def nfs6_ps2_texture_pack_textures(tpk_data: dict) -> List[tuple]:
    """Textures of NFS Hot Pursuit 2 (PS2) texture pack (TPK chunk data): list of (texture info, data bytes of the
    pack). Texture info offsets point into the data bytes"""
    infos = find_chunk(tpk_data['sub_chunks'], 0x30300003)
    data_chunk = find_chunk(tpk_data['sub_chunks'], 0x30300004)
    if infos is None or data_chunk is None:
        return []
    return [(info, data_chunk['data']) for info in infos['textures']]


def nfs6_ps2_texture_indexes(info: dict, data: bytes) -> Tuple[bytes, List[int]]:
    """Palette indexes (a byte per pixel, row by row) and RGBA palette colors (0xRRGGBBAA, in index order) of the
    full-size image of an NFS Hot Pursuit 2 (PS2) texture. PS2 alpha 0x80 is opaque: doubled, up to 0xFF. The 256
    colours of an 8-bit palette are stored in CSM1 order (`csm1_index`)"""
    from library.utils.ps2 import csm1_index, unswizzle

    width, height, bits = info['width'], info['height'], info['bits_per_pixel']
    offset = info['image_placement']
    # a 4-bit level of an odd pixel count (a 1x1 mipmap) ends with its last pixel alone in its byte
    pixels = data[offset : offset + (width * height * bits + 7) // 8]
    if info['levels'][0]['swizzled']:
        indexes = unswizzle(pixels, width, height, bits)
    elif bits == 8:
        indexes = pixels
    else:
        packed = np.frombuffer(pixels, dtype=np.uint8)
        indexes = np.stack([packed & 15, packed >> 4], axis=1).tobytes()[: width * height]
    palette_bytes = data[info['palette_placement'] : info['palette_placement'] + info['palette_size']]
    stored = [
        (r << 24) | (g << 16) | (b << 8) | min(0xFF, a * 2)
        for r, g, b, a in (palette_bytes[i : i + 4] for i in range(0, len(palette_bytes) - 3, 4))
    ]
    if bits == 8 and len(stored) >= 256:
        stored = [stored[csm1_index(i)] for i in range(256)]
    return indexes, stored


def nfs6_ps2_texture_settings(info: dict) -> dict:
    """How SLUS_203.62 draws an NFS Hot Pursuit 2 (PS2) texture (`Nfs6Ps2TextureInfo`), as the exports write it (the
    cars' car.json `textures`, the tracks' textures.json): `alpha_blend` (GS ALPHA: 0x0a opaque, 0x44 alpha blended,
    0x48 added by alpha), `vertex_lit_env`, `alpha_test` (texels with texture alpha * vertex alpha / 0x80 below 0x30
    not drawn: not `vertex_lit_env` and not `no_alpha_test`), `repeat` ([in u, in v], else clamped)"""
    return {
        'alpha_blend': info['alpha_blend'],
        'vertex_lit_env': bool(info['vertex_lit_env']),
        'alpha_test': not info['vertex_lit_env'] and not info['no_alpha_test'],
        'repeat': [bool(info['repeat'] & 1), bool(info['repeat'] & 2)],
    }


def nfs6_ps2_texture_to_image(info: dict, data: bytes, indexed: bool = False) -> Image.Image:
    """Full-size image of NFS Hot Pursuit 2 (PS2) texture, RGBA, or with `indexed` an indexed image of the same RGBA
    (`ImageSerializer.indexed_image`), to save it to PNG. A 32-bit texture (PSMCT32, row by row: BKGBMP, RADIALBLUR,
    XE_SPARKSA of INGAMEB, the dashboards' DASHWINDOW) is RGBA with its alpha doubled, as a palette's"""
    import numpy as np

    width, height = info['width'], info['height']
    if info['bits_per_pixel'] == 32:
        offset = info['image_placement']
        rgba = np.frombuffer(data[offset : offset + width * height * 4], dtype=np.uint8).reshape(-1, 4).copy()
        rgba[:, 3] = np.minimum(255, rgba[:, 3].astype(np.uint16) * 2).astype(np.uint8)
        return Image.frombytes('RGBA', (width, height), rgba.tobytes())
    indexes, colors = nfs6_ps2_texture_indexes(info, data)
    if indexed:
        image = ImageSerializer.indexed_image(indexes, width, height, colors)
        if image is not None:
            return image
    palette = np.array(colors + [0] * (256 - len(colors)), dtype='>u4')
    rgba = palette[np.frombuffer(indexes, dtype=np.uint8)].astype('>u4').tobytes()
    return Image.frombytes('RGBA', (width, height), rgba)


class PackTextureSerializer(BaseFileSerializer):
    """A texture of a Black Box texture pack (its record: `NfsuTextureInfo`, `NfsuCompressedTexture`,
    `Nfs6Ps2TextureInfo`; `serializers/misc/pack_textures.py`): "<name>.png" (indexed for a palette texture) and, with
    `images__save_mipmaps`, its mipmaps "<name>_mm_<n>.png", as an `EacImage`'s; imported from an image of its size,
    encoded into its stored format, the mipmaps made again from it (the pack's data changed with it:
    `deserialize_related`)"""

    ui = REVERSIBLE_PNG_UI

    def serialize(self, data: dict, path: str, id=None, block=None, **kwargs) -> List[str]:
        from serializers.misc.pack_textures import pack_texture

        super().serialize(data, path, id=id, block=block)
        levels = pack_texture(id).png_levels(self.settings.images__save_mipmaps)
        file_path = escaped_file_path(path, '.png')
        ImageSerializer.save_png(levels[0], file_path)
        files = [file_path]
        if self.settings.images__save_mipmaps:
            for n, level in enumerate(levels[1:]):
                files.append(f'{file_path[:-4]}_mm_{n}.png')
                ImageSerializer.save_png(level, files[-1])
        return files

    def deserialize(self, file_paths: List[str], id=None, block=None, **kwargs):
        from serializers.misc.pack_textures import pack_texture

        if len(file_paths) != 1:
            raise Exception('A texture is imported from one image file')
        record, self.deserialize_related = pack_texture(id).encode(Image.open(file_paths[0]))
        return record


class NfsuTexturePackSerializer(BaseFileSerializer):
    """Texture pack: every texture as "<name>.png" (characters other than letters, digits, "_" and "-" as "_", the
    name hash `<hash:08x>` for an empty name; a name an earlier texture has, ignoring case, with 0, 1... appended:
    `unique_name`, the stored names are cut to 23 characters). `pack_textures(data)`: (info, ...) of every texture,
    `texture_image` its indexed image"""

    pack_textures = staticmethod(nfsu_texture_pack_textures)

    @staticmethod
    def texture_image(texture) -> Image.Image:
        return nfsu_texture_to_image(*texture, indexed=True)

    def __init__(self):
        super().__init__(is_dir=True)

    def serialize(self, data: dict, path: str, id=None, block=None, **kwargs) -> List[str]:
        import os
        import re
        import traceback

        super().serialize(data, path, id=id, block=block)
        os.makedirs(path, exist_ok=True)
        files = []
        taken = set()
        for texture in self.pack_textures(data):
            info = texture[0]
            name = unique_name(
                re.sub(r'[^0-9A-Za-z_-]', '_', info['name']) or f'{info["name_hash"]:08x}', taken, ignore_case=True
            )
            taken.add(name.lower())
            try:
                image = self.texture_image(texture)
            except Exception:
                traceback.print_exc()
                continue
            file_path = os.path.join(path, f'{name}.png')
            ImageSerializer.save_png(image, file_path)
            files.append(file_path)
        return files


class Nfs6Ps2TexturePackSerializer(NfsuTexturePackSerializer):
    """NFS Hot Pursuit 2 (PS2) texture pack: every texture as "<name>.png", named as in NFSU's"""

    pack_textures = staticmethod(nfs6_ps2_texture_pack_textures)

    @staticmethod
    def texture_image(texture) -> Image.Image:
        return nfs6_ps2_texture_to_image(*texture, indexed=True)
