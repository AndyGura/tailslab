import os

from library.linked_files import LinkedFile, SHPI_IMAGES
from library.utils.id import id_to_path, parse_item_id, path_to_name
from resources.eac.archives import ShpiBlock, WwwwBlock
from resources.eac.bitmaps import EacPalette


# names of the palette item of a SHPI, in the order they are looked up: some TNFS track FAM SHPIs have !PAL (some both),
# NFS2 SE car models, dash hud and render/pc have 0000
SHPI_PALETTE_NAMES = ['!pal', '!PAL', '0000']


def _get_palette_from_shpi(shpi_block, shpi_data: dict):
    child_possible_blocks = shpi_block.field_blocks_map['children'].child.field_blocks_map['item'].possible_blocks
    for name in SHPI_PALETTE_NAMES:
        try:
            idx = next(i for i, x in enumerate(shpi_data['children']) if x['alias'] == name)
            block = child_possible_blocks[shpi_data['children'][idx]['item']['choice_index']]
            if block and isinstance(block, EacPalette):
                return block, shpi_data['children'][idx]['item']['data']
        except StopIteration:
            pass
    return None, None


def _get_palette_from_wwww(wwww_id, wwww_block: WwwwBlock, wwww_data, max_index=-1, skip_parent_check=False):
    if max_index == -1:
        max_index = len(wwww_data['children'])
    palette_block = None
    palette_data = None
    for i in range(max_index - 1, -1, -1):
        block = wwww_block.item_block.possible_blocks[wwww_data['children'][i]['item']['choice_index']]
        data = wwww_data['children'][i]['item']['data']
        if isinstance(block, ShpiBlock):
            (palette_block, palette_data) = _get_palette_from_shpi(block, data)
            if palette_block:
                break
        elif isinstance(block, WwwwBlock):
            palette_block, palette_data = _get_palette_from_wwww(None, block, data, skip_parent_check=True)
            if palette_block:
                break
    item = None if skip_parent_check else parse_item_id(wwww_id)
    if not palette_block and item:
        from library import require_resource

        # the items before it in the archive holding it
        (parent_id, parent_block, parent_data), _ = require_resource(item[0])
        return _get_palette_from_wwww(parent_id, parent_block, parent_data, max_index=item[1])
    return palette_block, palette_data


def _shpi_id_of_image(id: str) -> str:
    """The id of the SHPI holding the image `id` (an archive item's data)"""
    return parse_item_id(id)[0]


def _uses_tnfs_control_art_palette(id: str) -> bool:
    """Whether the image `id` is an 8-bit image of TNFS `ART/CONTROL` without a palette of its own or of its archive"""
    from library import require_resource

    if 'ART/CONTROL/' not in id:
        return False
    (_, _, data), _ = require_resource(id)
    if not isinstance(data, dict) or data.get('resource_id') != '8Bit' or data.get('embedded_palette'):
        return False
    (_, shpi_block, shpi_data), _ = require_resource(_shpi_id_of_image(id))
    return isinstance(shpi_block, ShpiBlock) and _get_palette_from_shpi(shpi_block, shpi_data)[0] is None


def _tnfs_control_art_palette_path(id: str):
    from library.utils.file_utils import find_file_case_insensitive

    return find_file_case_insensitive(f'{os.path.dirname(id_to_path(id)) or "."}/CENTRAL.QFS')


# TNFS has QFS files without palette in ART/CONTROL, and 7C bitmap resource data seems to not differ in this case :(
TNFS_CONTROL_ART_PALETTE = LinkedFile(
    'tnfs_control_art_palette',
    'Palette',
    '`CENTRAL.QFS` in the folder of a TNFS `ART/CONTROL` archive without a palette: its `!pal` colours the 8-bit '
    'images',
    _tnfs_control_art_palette_path,
    applies=_uses_tnfs_control_art_palette,
    formats=SHPI_IMAGES,
)


def determine_palette_for_8_bit_bitmap(block, data: dict, id: str):
    from library import require_resource

    # not an archive item: not a SHPI's image
    if parse_item_id(id) is None:
        if data.get('embedded_palette'):
            return EacPalette(), data['embedded_palette']
        return None, None

    shpi_id = _shpi_id_of_image(id)
    (_, shpi_block, shpi_data), _ = require_resource(shpi_id)
    shpi_child = next(x for x in shpi_data['children'] if x['item']['data'] == data)
    if data.get('embedded_palette') and not (shpi_child['alias'] == 'ga00' and 'TR2_001.FAM' in id):
        return EacPalette(), data['embedded_palette']

    # try to use !pal from shpi
    palette_block, palette_data = _get_palette_from_shpi(shpi_block, shpi_data)
    # need to find the palette, it is a tricky part
    # For textures in FAM files, inline palettes appear to be almost the same as parent palette,
    # sometimes better, sometimes worse, the difference is not much noticeable.
    # In case of Autumn Valley fence texture, it totally breaks the picture.
    # If ignore inline palettes in LN32 SHPI, DASH FSH will be broken ¯\_(ツ)_/¯
    # If ignore inline palette in all FAM textures, the train in alpine track will be broken ¯\_(ツ)_/¯
    # autumn valley fence texture broken only in ETRACKFM and NTRACKFM
    # TNFS track FAM files contain WWWW directories with SHPI entries, some of them do not have palette,
    # use previous available !pal. The hot spots (0x7C) after bitmaps do not tell it either :(
    shpi_item = parse_item_id(shpi_id)
    if not palette_block and '.FAM' in id and shpi_item is not None:
        (parent_id, parent_block, parent_data), _ = require_resource(shpi_item[0])
        (palette_block, palette_data) = _get_palette_from_wwww(parent_id, parent_block, parent_data, shpi_item[1])
    if palette_block is None and 'ART/CONTROL/' in id:
        from library import require_resource_as

        palette_path = TNFS_CONTROL_ART_PALETTE.path(id)
        shpi = require_resource_as(path_to_name(palette_path), ShpiBlock) if palette_path else None
        if shpi is not None:
            (palette_block, palette_data) = _get_palette_from_shpi(shpi[1], shpi[2])

    return palette_block, palette_data


def rotate_list(l, n):
    return l[n:] + l[:n]


def _quantize_images_with_alpha(images, num_colors, palette_hint=None):
    """`quantize_images_to_8bit` keeping partial alpha (glow textures), for palettes which hold it (32-bit). The colors
    of the images are kept as they are when there are no more than `num_colors` of them, else those of the first image
    when they are few enough (the full-size level of a texture: its mipmaps blend them), the other images taking the
    nearest ones; `palette_hint` (a palette of the texture) is kept, in its order, when it holds them"""
    from PIL import Image

    from library.utils.colors import image_rgba
    from serializers.bitmaps import ImageSerializer

    pixels_per_image = [image_rgba(img) for img in images]
    colors = list(dict.fromkeys(p for pixels in pixels_per_image for p in pixels))
    if len(colors) > num_colors:
        colors = list(dict.fromkeys(pixels_per_image[0]))
    if len(colors) <= num_colors:
        if palette_hint is not None and len(palette_hint) <= num_colors and set(colors) <= set(palette_hint):
            palette = list(palette_hint)
        else:
            palette = colors
        return [ImageSerializer.to_palette_indexes(pixels, palette) for pixels in pixels_per_image], palette
    master = Image.new('RGBA', (max(img.width for img in images), sum(img.height for img in images)), (0, 0, 0, 0))
    current_y = 0
    for img in images:
        master.paste(img.convert('RGBA'), (0, current_y))
        current_y += img.height
    rgba = master.quantize(colors=num_colors, method=Image.Quantize.FASTOCTREE).getpalette('RGBA')[: num_colors * 4]
    palette = [rgba[i] << 24 | rgba[i + 1] << 16 | rgba[i + 2] << 8 | rgba[i + 3] for i in range(0, len(rgba), 4)]
    if any(p & 0xFF == 0 for pixels in pixels_per_image for p in pixels) and not any(c & 0xFF == 0 for c in palette):
        # a fully transparent entry for the transparent pixels
        palette = (palette + [0])[:num_colors] if len(palette) < num_colors else palette[:-1] + [0]
    return [ImageSerializer.to_palette_indexes(pixels, palette) for pixels in pixels_per_image], palette


def quantize_images_to_8bit(images, num_colors=256, keep_alpha=False, palette_hint=None):
    """Quantizes one or more RGBA `PIL.Image`s onto a single shared up-to-`num_colors` palette
    (pass a single image to build a palette for just that one). Alpha-0 pixels collapse onto one
    reserved, genuinely-transparent entry; partial alpha is blended towards black and quantized as
    opaque.

    Returns `(indices_per_image, packed_palette_colors)`: per-image 8-bit index lists, and the
    palette as packed internal RGBA ints (`red<<24|green<<16|blue<<8|alpha`) ready for
    `EacPalette`'s `colors.data`. With `keep_alpha`, partial alpha is quantized too (for 32-bit palettes), the colors
    kept as they are when they fit (`_quantize_images_with_alpha`, `palette_hint`)."""
    from PIL import Image

    if keep_alpha:
        return _quantize_images_with_alpha(images, num_colors, palette_hint)

    max_width = max(img.width for img in images)
    total_height = sum(img.height for img in images)
    master_image = Image.new('RGB', (max_width, total_height), (0, 0, 0))
    current_y = 0
    contain_transparency = False
    for img in images:
        rgb = Image.new('RGB', img.size, (0, 0, 0))
        rgb.paste(img.convert('RGB'), mask=img.getchannel('A'))
        master_image.paste(rgb, (0, current_y))
        current_y += img.height
        if not contain_transparency:
            contain_transparency = img.getextrema()[3][0] < 255

    reserved_colors = 1 if contain_transparency else 0

    reference_palette_img = master_image.quantize(colors=256 - reserved_colors, method=Image.Quantize.FASTOCTREE)
    rgba_palette_data = reference_palette_img.getpalette('RGBA')[: (num_colors - reserved_colors) * 4]
    if contain_transparency:
        rgba_palette_data += [0, 255, 0, 0]
    rgb_palette_data = []
    for i in range(0, len(rgba_palette_data), 4):
        rgb_palette_data.extend(rgba_palette_data[i : i + 3])
    dummy_palette_img = Image.new('P', (1, 1))
    dummy_palette_img.putpalette(rgb_palette_data, 'RGB')

    indices_per_image = []
    for img in images:
        alpha = img.getchannel('A')
        rgb = Image.new('RGB', img.size, (0, 0, 0))
        rgb.paste(img.convert('RGB'), mask=alpha)
        q_img = rgb.quantize(palette=dummy_palette_img)
        data = bytearray(q_img.tobytes())
        if contain_transparency:
            alpha_data = alpha.load()
            w, h = img.size
            k = 0
            for y in range(h):
                for x in range(w):
                    if alpha_data[x, y] == 0:
                        data[k] = 255
                    k += 1
        q_img = Image.frombytes('P', img.size, bytes(data))
        q_img.putpalette(rgba_palette_data, 'RGBA')
        indices_per_image.append(list(q_img.get_flattened_data()))

    packed_palette_colors = [
        (rgba_palette_data[i] << 24)
        | (rgba_palette_data[i + 1] << 16)
        | (rgba_palette_data[i + 2] << 8)
        | rgba_palette_data[i + 3]
        for i in range(0, len(rgba_palette_data), 4)
    ]
    return indices_per_image, packed_palette_colors


def build_8bit_palette(packed_palette_colors, palette_type, id):
    """Builds an `EacPalette` dict from packed colors (see `quantize_images_to_8bit`), converting
    to `palette_type` if it isn't the native 32-bit format the quantizer produces."""
    pal = EacPalette().new_data()
    pal['resource_id'] = '32Bit color format palette'
    pal['colors']['data'] = packed_palette_colors
    if palette_type != '32Bit color format palette':
        EacPalette().action_convert_format(pal, palette_type, id=id)
    return pal
