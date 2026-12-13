import json
import os
import traceback
from dataclasses import replace
from os.path import isdir
import re
from typing import Dict, List, Optional

import config
from library.exceptions import DataIntegrityException
from library.utils.eac_horizon_to_spherical import EAC_SKY_SETTINGS, EAC_SKY_TEXTURES
from library.utils import format_exception, path_join
from library.utils.id import is_file_id, join_id
from resources.eac.archives import ShpiBlock
from resources.eac.bitmaps import EacImage, EacPalette
from resources.eac.geometries import OripGeometry
from serializers import BaseFileSerializer
from serializers.base import (
    UiSerialization,
    current_resource,
    export_child,
    exported_item,
    unique_name,
    write_skipped,
)
from serializers.misc.path_utils import escape_chars

general_config = config.general_config()


def entry_alias(file_name: str, length: Optional[int]) -> str:
    """Archive entry name for a file added from disk: its name without extension, 1 byte per character (other
    characters become "_"), cut to `length`"""
    alias = ''.join(c if ' ' <= c <= '~' else '_' for c in os.path.splitext(file_name)[0])
    return alias[:length] if length else alias


class ShpiArchiveSerializer(BaseFileSerializer):
    ui = UiSerialization(
        'PNG-s directory',
        is_directory=True,
        reversible=True,
        settings_patch={
            'images__save_image_positions': False,
            'images__save_palettes': False,
            'images__save_mipmaps': False,
            'images__save_embedded_palette': False,
            'images__save_texts': False,
        },
    )
    # the sky of a track's texture archive (`serialize_sky`)
    linked_files = [EAC_SKY_SETTINGS, EAC_SKY_TEXTURES]

    def __init__(self):
        super().__init__(is_dir=True)

    @staticmethod
    def items(data: dict, block) -> list:
        """(alias, data, block) of every item of SHPI `data`, in order"""
        return [
            (x['alias'], x['item']['data'], block.item_block.possible_blocks[x['item']['choice_index']])
            for x in data['children']
        ]

    def serialize(self, data: dict, path: str, id=None, block=None, **kwargs) -> List[str]:
        super().serialize(data, path)
        items = self.items(data, block)
        skipped_resources = []
        output = []
        # textures of a TNFS car model: !xxx (often typed as a bitmap) goes to car_colors.json only
        is_tnfs_car = bool(id) and '.CFM__' in id.upper()
        file_names = self.export_file_names(items, self.settings.images__save_palettes, is_tnfs_car)
        for i, (name, item_data, item_block) in enumerate(items):
            if isinstance(item_data, Exception):
                skipped_resources.append((name, format_exception(item_data)))
                continue
            if i not in file_names:
                continue
            item_id = join_id(id, 'children', str(i), 'item', 'data')
            export_child(
                output, skipped_resources, item_block, item_data, path_join(path, file_names[i]), name, item_id
            )
        if is_tnfs_car:
            from serializers.misc.tnfs_car_colors import tnfs_car_colors

            colors = tnfs_car_colors(id, items)
            with open(path_join(path, 'car_colors.json'), 'w') as f:
                json.dump(colors, f, indent=2)
            output.append(path_join(path, 'car_colors.json'))
        if self.settings.images__save_image_positions:
            with open(path_join(path, 'positions.txt'), 'w') as f:
                for name, item in [(name, data) for name, data, block in items if isinstance(block, EacImage)]:
                    f.write(f'{name}: {item["position"]["x"]}, {item["position"]["y"]}\n')
            output.append(path_join(path, 'positions.txt'))
        if self.settings.maps__save_spherical_skybox_texture:
            output.extend(self.serialize_sky(items, path, id))

        output += write_skipped(path, skipped_resources)
        return output

    def exported_resource(self, data, block, id: str, path: List[str]) -> Optional[str]:
        items = self.items(data, block)
        is_tnfs_car = bool(id) and '.CFM__' in id.upper()
        names = self.export_file_names(items, self.settings.images__save_palettes, is_tnfs_car)
        # a name the export gave with the palettes saved, which take names too
        return exported_item(items, names, id, path, ignore_case=True) or exported_item(
            items, self.export_file_names(items, True, is_tnfs_car), id, path, ignore_case=True
        )

    def serialize_sky(self, items, path: str, id) -> List[str]:
        """Sky sphere texture `spherical.png` of the horizon of a TNFS FAM (`horz`), an NFS2 / NFS2 SE (`TRACKS/PC`
        and `TRACKS/SE`) / NFS3 / NFS4 / NFS5 / NFS6 track, made from the exported images. Nothing when the archive
        has no horizon"""
        from library.utils.eac_horizon_to_spherical import horizon_archive_kind, serialize_horizon_sky
        from library.utils.nfs5_sky_to_spherical import is_nfs5_sky_archive, serialize_nfs5_sky
        from library.utils.nfs6_sky_to_spherical import is_nfs6_sky_archive, serialize_nfs6_sky

        for is_sky, serialize in [
            # NFS2 (TRACKS/PC/TR<nn>0.QFS + TR<nn>.HRZ), NFS2 SE 3D (TRACKS/SE/TR<nn>0.QFS + 3TR<nn>.HRZ), NFS3
            # (TRK<nnn>/TR<nn>0.QFS + 3TR<nn>.HRZ), NFS4 (sky.qfs + Tr.ini)
            (horizon_archive_kind, serialize_horizon_sky),
            (is_nfs6_sky_archive, serialize_nfs6_sky),  # NFS6 persist.viv: sky.fsh + skyg.o
            (is_nfs5_sky_archive, serialize_nfs5_sky),  # NFS5 GameData/Track/Sky/<track>.fsh + .txt + .bin
        ]:
            if is_sky(id):
                try:
                    return serialize(items, path, id)
                except Exception:
                    traceback.print_exc()
                    return []
        output = []
        try:
            if '.FAM__' in id:
                # build TNFS horizon texture
                horz = next(x for name, x, _ in items if name == 'horz')
                from library.loader import id_to_path
                from library.utils.nfs1_panorama_to_spherical import nfs1_panorama_to_spherical

                nfs1_panorama_to_spherical(
                    id_to_path(id),
                    path_join(path, 'horz.png'),
                    path_join(path, 'spherical.png'),
                    horz['pivot']['y'],
                )
                output.append(path_join(path, 'spherical.png'))
        except:
            pass
        return output

    @staticmethod
    def export_file_names(items, save_palettes: bool, is_tnfs_car: bool = False) -> Dict[int, str]:
        """File name (without extension) of every exported item by its index: the escaped item name, with 0, 1...
        appended to a name already taken, ignoring case (Windows and macOS file systems: "AUDI" and "audi" are one
        file). Palettes are exported only with `save_palettes`. The NFS2-NFS4 track serializers name the textures of
        their polygons with it (`shpi_texture_names`, serializers/maps.py): the polygons pick images by index"""
        names = {}
        taken = set()
        for i, (name, item_data, item_block) in enumerate(items):
            if name is None:
                raise Exception(f'No alias for SHPI resource at index {i}')
            if is_tnfs_car and name == '!xxx':
                continue
            if isinstance(item_data, Exception) or (isinstance(item_block, EacPalette) and not save_palettes):
                continue
            file_name = unique_name(escape_chars(name).replace('/', '_'), taken, ignore_case=True)
            taken.add(file_name.lower())
            names[i] = file_name
        return names

    def deserialize(self, file_paths: List[str], id=None, block=None, **kwargs) -> dict:
        """The SHPI loaded under `id` merged with the files of the folder, matched to its items by the names the export
        gives them: an image file replaces the pixels of its image (`ImageSerializer.deserialize`), a `.pal.txt` file
        its palette, an image file of no item becomes a new 32-bit image at the end. Items without a file stay as
        they are, other files are ignored. The summary is left in `deserialize_report`"""
        if not file_paths or not isdir(file_paths[0]):
            raise Exception('A directory must be selected for ShpiArchiveSerializer')
        path = file_paths[0]
        if '.CFM__' in (id or '').upper():
            from serializers.misc.tnfs_car_colors import deserialize_tnfs_car_textures

            # textures of a TNFS car model: 8-bit on one palette, with the special colors of car_colors.json
            return deserialize_tnfs_car_textures(path, id, block)
        from PIL import Image, UnidentifiedImageError
        from serializers.bitmaps import ImageSerializer, PaletteSerializer

        current = self._current_shpi(id)
        shpi = dict(current) if current is not None else block.new_data()
        children = list(shpi['children'])
        items = self.items(shpi, block)
        image_files = {
            name: i for i, name in self.export_file_names(items, False).items() if isinstance(items[i][2], EacImage)
        }
        palette_files = {
            name: i for i, name in self.export_file_names(items, True).items() if isinstance(items[i][2], EacPalette)
        }
        image_choice = block.item_block.get_choice_index_by_class_name('EacImage')
        alias_length = block.field_blocks_map['children'].child.field_blocks_map['alias']._get_static_length()
        replaced, added, ignored = [], [], []

        def replace_item(i, data):
            child = children[i]
            children[i] = {**{k: child[k] for k in child}, 'item': {**child['item'], 'data': data}}
            replaced.append(child['alias'])

        for file_name in sorted(os.listdir(path)):
            file_path = path_join(path, file_name)
            stem = os.path.splitext(file_name)[0]
            if isdir(file_path):
                ignored.append(file_name)
            elif file_name.endswith('.pal.txt') and file_name[: -len('.pal.txt')] in palette_files:
                i = palette_files[file_name[: -len('.pal.txt')]]
                replace_item(i, PaletteSerializer().deserialize([file_path], block=items[i][2]))
            else:
                try:
                    Image.open(file_path).close()
                except UnidentifiedImageError, OSError:
                    ignored.append(file_name)
                    continue
                mipmap_of = re.match(r'^(.*)_mm_\d+$', stem)
                if stem in image_files:
                    i = image_files[stem]
                    image_id = join_id(id, 'children', str(i), 'item', 'data') if current is not None else None
                    replace_item(i, ImageSerializer()._with_pixels_of(items[i][1], file_path, items[i][2], image_id))
                elif file_name == 'spherical.png' or (mipmap_of and mipmap_of.group(1) in image_files):
                    # made by the export from the items: the horizon panorama, mipmap levels
                    ignored.append(file_name)
                else:
                    image_block = block.item_block.possible_blocks[image_choice]
                    children.append(
                        {
                            'post_offset_payload': b'',
                            'alias': entry_alias(file_name, alias_length),
                            'item': {
                                'choice_index': image_choice,
                                'data': ImageSerializer.new_image_data(file_path, image_block),
                            },
                        }
                    )
                    added.append(children[-1]['alias'])
        shpi['children'] = children
        report = f'{len(replaced)} replaced, {len(added)} added'
        if ignored:
            report += f'. Ignored: {", ".join(ignored)}'
        self.deserialize_report = report
        return shpi

    @staticmethod
    def _current_shpi(id) -> Optional[dict]:
        # the SHPI loaded under `id`, which the import merges into
        current = current_resource(id)
        return current if current is not None and 'children' in current else None


class ShppArchiveSerializer(ShpiArchiveSerializer):
    """PSX SHPP (`.PSH`): a PNG per image (`PsxImageSerializer`), `car_colors.json` for the textures of a car model
    (a PSH of a `.VSM` / `.WSM` car archive, `tnfs_psx_car_colors`), and for the track textures of a time of day
    (`Z<track><time>.PSH` with `hrz0`..`hrz7` and the `.INF` next to it) the sky sphere texture `spherical.png`, as
    the PC FAM export makes it. The tyre images of the Japanese disc's cars (SLPS-01024), `Tir1`..`Tir4`, are named
    `tyr1`..`tyr4`, as the US disc's (`tnfs_tyre_texture_file_name`)"""

    ui = replace(ShpiArchiveSerializer.ui, reversible=False, settings_patch={})

    @staticmethod
    def items(data: dict, block) -> list:
        """(exported name, data, block) of every item of SHPP `data`, in order"""
        from serializers.geometries import tnfs_tyre_texture_file_name

        return [
            (tnfs_tyre_texture_file_name(name) if name else name, item_data, item_block)
            for name, item_data, item_block in ShpiArchiveSerializer.items(data, block)
        ]

    def serialize(self, data: dict, path: str, id=None, block=None, **kwargs) -> List[str]:
        output = super().serialize(data, path, id=id, block=block, **kwargs)
        if id and any(x in id.upper() for x in ('.VSM__', '.WSM__')):
            # textures of a car model
            from serializers.misc.tnfs_psx_car_colors import tnfs_psx_car_colors

            with open(path_join(path, 'car_colors.json'), 'w') as f:
                json.dump(tnfs_psx_car_colors(self.items(data, block)), f, indent=2)
            output.append(path_join(path, 'car_colors.json'))
        return output

    def serialize_sky(self, items, path: str, id) -> List[str]:
        from library.loader import id_to_path
        from library.utils.tnfs_psx_horizon_to_spherical import (
            SECTOR_IMAGES,
            horizon_info_path,
            read_horizon_settings,
            tnfs_psx_horizon_to_spherical,
        )
        from serializers.bitmaps import PsxImageSerializer

        sectors = {}
        for name, item_data, item_block in items:
            if name in [f'hrz{i}' for i in range(SECTOR_IMAGES)] and name not in sectors:
                if isinstance(item_data, Exception) or item_block.__class__.__name__ != 'PsxImage':
                    return []
                sectors[name] = item_data
        if len(sectors) < SECTOR_IMAGES or not id or not is_file_id(id):
            # the settings file is found next to the PSH file
            return []
        info_path = horizon_info_path(id_to_path(id))
        settings = read_horizon_settings(info_path) if info_path else None
        if settings is None or settings.height_far == 0:
            # no settings, or the game draws no horizon
            return []
        images = [PsxImageSerializer().to_image(sectors[f'hrz{i}']) for i in range(SECTOR_IMAGES)]
        out_path = path_join(path, 'spherical.png')
        tnfs_psx_horizon_to_spherical(images, settings, out_path)
        return [out_path]

    def deserialize(self, file_paths: List[str], id=None, block=None, **kwargs) -> dict:
        raise NotImplementedError('Importing PSX images is not supported')


class WwwwArchiveSerializer(BaseFileSerializer):
    ui = UiSerialization(None, is_directory=True)

    def __init__(self):
        super().__init__(is_dir=True)

    @staticmethod
    def child_names(data: dict, id: str) -> List[str]:
        """The folder names of the items in the export: a TNFS car's CFM and track's FAM name theirs"""
        if id.endswith('.CFM') and data['num_items'] == 4:
            # car CFM file
            return ['high-poly', 'high-poly-assets', 'low-poly', 'low-poly-assets']
        if id.endswith('.FAM') and data['num_items'] == 4:
            # track FAM file
            return ['background', 'foreground', 'skybox', 'props']
        return [str(i) for i in range(data['num_items'])]

    def exported_resource(self, data, block, id: str, path: List[str]) -> Optional[str]:
        from serializers import get_serializer

        if not path:
            return id
        names = self.child_names(data, id)
        if path[0] not in names:
            return None
        i = names.index(path[0])
        item = data['children'][i]['item']
        if item is None or isinstance(item['data'], Exception):
            return None
        item_block = block.item_block.possible_blocks[item['choice_index']]
        if isinstance(item_block, OripGeometry) and path[1:2] == ['assets'] and i + 1 < len(names):
            # an ORIP model exports the SHPI after it as its textures folder "assets"
            return self.exported_resource(data, block, id, [names[i + 1], *path[2:]])
        item_id = join_id(id, 'children', str(i), 'item', 'data')
        return get_serializer(item_block, item['data']).exported_resource(item['data'], item_block, item_id, path[1:])

    def serialize(self, data: dict, path: str, id=None, block=None, **kwargs) -> List[str]:
        super().serialize(data, path)
        names = self.child_names(data, id)
        children = list(zip(names, data['children']))
        skipped_resources = []
        # after orip skip shpi block. It will be exported by orip serializer
        skip_next_shpi = False
        output = []
        for i, (name, child) in enumerate(children):
            item = child['item']
            if item is None:
                continue
            item_block = block.item_block.possible_blocks[item['choice_index']]
            item_data = item['data']
            if isinstance(item_data, Exception):
                skipped_resources.append((name, format_exception(item_data)))
                continue
            if skip_next_shpi:
                assert isinstance(item_block, ShpiBlock), DataIntegrityException(
                    'After ORIP geometry in wwww archive only SHPI directory expected!'
                )
                skip_next_shpi = False
                continue
            if isinstance(item_block, OripGeometry):
                skip_next_shpi = True
            item_id = join_id(id, 'children', str(i), 'item', 'data')
            export_child(output, skipped_resources, item_block, item_data, path_join(path, name), name, item_id)
        output += write_skipped(path, skipped_resources)
        return output


class SoundBankSerializer(BaseFileSerializer):
    def __init__(self):
        super().__init__(is_dir=True)

    def serialize(self, data: dict, path: str, id=None, block=None, **kwargs) -> List[str]:
        super().serialize(data, path)
        if (id.endswith('SW.BNK') or id.endswith('TRAFFC.BNK') or id.endswith('TESTBANK.BNK')) and len(
            data['children']
        ) == 4:
            # car soundbanks
            names = ['engine_on', 'engine_off', 'honk', 'gear']
        else:
            names = [hex(i) for i in block.item_indices(data)]
        items = zip(names, data['children'])
        skipped_resources = []
        item_block = block.field_blocks_map['children'].child
        output = []
        for i, (name, item) in enumerate(items):
            entry = data['items'][i]
            meta = {
                'bend_range_semitones': entry['bend_range_semitones'],
                'volume': entry['volume'],
                'pan': entry['pan'],
                'priority': entry['priority'],
                'random_range': entry['random_range'],
                'unknown_0x16': entry['unk4'],
            }
            item_id = join_id(id, 'children', str(i))
            export_child(output, skipped_resources, item_block, item, path_join(path, name), name, item_id, meta=meta)
        output += write_skipped(path, skipped_resources)
        return output


class BigfArchiveSerializer(BaseFileSerializer):
    def __init__(self):
        super().__init__(is_dir=True)

    def exported_resource(self, data, block, id: str, path: List[str]) -> Optional[str]:
        items = [
            (child['alias'], child['item']['data'], block.item_block.possible_blocks[child['item']['choice_index']])
            for child in data['children']
        ]
        names, taken = {}, set()
        for i, (name, item_data, _) in enumerate(items):
            if not isinstance(item_data, Exception):
                names[i] = unique_name(escape_chars(name).replace('/', '_'), taken)
                taken.add(names[i])
        return exported_item(items, names, id, path)

    def serialize(self, data: dict, path: str, id=None, block=None, **kwargs) -> List[str]:
        super().serialize(data, path)
        items = [
            (child['alias'], child['item']['data'], block.item_block.possible_blocks[child['item']['choice_index']])
            for child in data['children']
        ]
        skipped_resources = []
        # file names taken by the items read, letter case kept
        taken = set()
        output = []
        for i, (name, item_data, item_block) in enumerate(items):
            if isinstance(item_data, Exception):
                skipped_resources.append((name, format_exception(item_data)))
                continue
            file_name = unique_name(escape_chars(name).replace('/', '_'), taken)
            # taken whether its export works or not, as `exported_resource` names the items
            taken.add(file_name)
            item_id = join_id(id, 'children', str(i), 'item', 'data')
            export_child(output, skipped_resources, item_block, item_data, path_join(path, file_name), name, item_id)
        output += write_skipped(path, skipped_resources)
        return output
