import gzip
import logging
import math
import mmap
import json
import os
import re
import struct
import traceback
from collections import defaultdict
from configparser import ConfigParser, Error as ConfigParserError
from typing import Any, Callable, List, Tuple, Dict, Optional

from PIL import Image

from library import require_resource, require_resource_as
from library.exceptions import DataIntegrityException
from library.utils import path_join
from library.utils.colors import decode_colors, rgba_floats
from library.utils.file_utils import (
    find_file_case_insensitive,
    find_files_case_insensitive,
    find_folder_case_insensitive,
)
from library.linked_files import (
    LinkedFile,
    BLACKBOX_BUNDLES,
    NFS6_PS2_BUNDLES,
    SHPI_IMAGES,
    linked_texture_pack_applies,
)
from library.utils.id import id_to_path, is_file_id, join_id, parse_item_id, path_to_name, split_id
from resources.blackbox.chunks import find_chunk, find_chunks
from resources.eac.archives import ShpiBlock, ShppBlock
from resources.eac.bitmaps import EacImage
from resources.eac.ini import IniFile, IniLookup, parse_porsche_ini
from serializers import BaseFileSerializer
from serializers.base import DIRECTORY_UI, MODEL_UI, UiSerialization, current_resource
from serializers.bitmaps import nfs6_ps2_texture_settings
from serializers.common.three_d import SubMesh, Mesh, export_scenes, Scene, terrain_chunk_scene
from serializers.misc.nfs5_car_model import (
    NFS5_CAR_GLOBAL_FILES,
    NFS5_GLARE_TEXTURES,
    NFS5_MODEL_TEXTURES_FOLDER,
    NFS5_PAGE_LAYERS_FILE,
    NFS5_SPECULAR_TEXTURES,
    nfs5_car_article_info,
    nfs5_car_material,
    nfs5_car_model_info,
    nfs5_damage_zones,
    nfs5_image_rule,
    nfs5_image_rule_passes,
    nfs5_page_files,
    nfs5_race_slots,
    nfs5_render_methods,
)
from serializers.misc.nfs5_track_shading import (
    nfs5_render_method_blocks,
    nfs5_track_fog,
    nfs5_track_material_shading,
)
from serializers.misc.nfs5_track_chunks import (
    nfs5_article_transform,
    nfs5_track_chunks,
    nfs5_track_spline,
    nfs5_transform_point,
)
from resources.eac.geometries.nfs5 import crp_primitive_triangles, crp_stream_indices, crp_transform_normals
from resources.eac.geometries.nfs6 import eagl_texture_file_name, eagl_to_export, is_eagl_car_model
from serializers.misc.path_utils import escape_chars


# conversion settings of a GUI export written as OBJ + MTL only
OBJ_EXPORT_SETTINGS = {
    'geometry__save_obj': True,
    'geometry__save_blend': False,
    'geometry__export_to_gg_web_engine': False,
}


def _next_archive_item_id(id: str) -> Optional[str]:
    """The id of the item after the archive item `id` in its archive (`<archive>__children/<i + 1>/item/data`), None
    for the id of no archive item"""
    item = parse_item_id(id)
    return join_id(item[0], 'children', str(item[1] + 1), 'item', 'data') if item else None


class OripGeometrySerializer(BaseFileSerializer):
    default_uvs = [(0, 0), (1, 0), (1, 1), (0, 1)]
    ui = UiSerialization(
        'OBJ + MTL directory',
        is_directory=True,
        reversible=True,
        settings_patch=OBJ_EXPORT_SETTINGS,
        # the GUI shows its OBJ import guide (rules of the import) before the folder is picked
        import_guide='orip_obj',
    )

    def __init__(self):
        super().__init__(is_dir=True)

    def _setup_vertex(
        self,
        model: SubMesh,
        block_data,
        vertices_file_indices_map,
        index_3D,
        index_2D,
        index_in_polygon,
        textures_shpi_data,
        back_face=False,
        polygon_index=None,
    ):
        # the back face of a two-sided polygon gets vertices of its own: Blender drops a face on the vertices of another
        values = self._vertex_values(polygon_index, index_in_polygon) if polygon_index is not None else None
        # corners with other values of the vertex attributes are other vertices
        key = (index_3D, back_face) if values is None else (index_3D, back_face, tuple(sorted(values.items())))
        try:
            return vertices_file_indices_map[model][key]
        except KeyError:
            pass
        # new vertex creation
        vertex = block_data['vertices']['data'][block_data['vmap'][index_3D]]
        model.vertices.append([vertex['x'], vertex['y'], vertex['z']])
        vertices_file_indices_map[model][key] = len(model.vertices) - 1
        for name, value in (values or {}).items():
            model.vertex_byte_attributes.setdefault(name, []).append(list(value))
        # setup texture coordinate
        if index_2D is None:
            model.vertex_uvs.append([self.default_uvs[index_in_polygon][0], self.default_uvs[index_in_polygon][1]])
        else:
            u_multiplier, v_multiplier = 1, 1
            texture = orip_material_texture(model.texture_id or '')
            if texture:
                try:
                    c = next(x for x in textures_shpi_data['children'] if x['alias'] == texture)
                    width, height = self._texture_size(c['item']['data'])
                    u_multiplier, v_multiplier = (1 / width, 1 / height)

                except StopIteration, ValueError, ZeroDivisionError:
                    pass
                except TypeError:
                    print()
            model.vertex_uvs.append(
                [
                    block_data['vertex_uvs'][block_data['vmap'][index_2D]]['u'] * u_multiplier,
                    block_data['vertex_uvs'][block_data['vmap'][index_2D]]['v'] * v_multiplier,
                ]
            )
        return vertices_file_indices_map[model][key]

    def _texture_size(self, image_data: dict) -> Tuple[int, int]:
        """Width and height in texels of a texture of the archive next to the model, as the UVs count them"""
        return image_data['width'], image_data['height']

    def _vertex_values(self, polygon_index: int, index_in_polygon: int) -> Optional[Dict[str, tuple]]:
        """Values of the vertex attributes of a polygon corner (`SubMesh.vertex_byte_attributes`: glTF attribute name
        -> unsigned bytes), None without any: given for every corner or none"""
        return None

    def _material_names(self, data: dict, texture_names: List[str]) -> List[str]:
        """Exported material name of each polygon"""
        return orip_material_names(data, texture_names)

    def require_shpi(self, id):
        # shpi is always next block
        from library import require_resource

        shpi_id = _next_archive_item_id(id)
        if shpi_id is None:
            raise DataIntegrityException('Cannot find SHPI archive for ORIP geometry')
        (shpi_id, textures_shpi_block, textures_shpi_data), _ = require_resource(shpi_id)
        if not textures_shpi_data or not isinstance(textures_shpi_block, ShpiBlock):
            raise DataIntegrityException('Cannot find SHPI archive for ORIP geometry')
        return (shpi_id, textures_shpi_block, textures_shpi_data)

    def build_mesh(self, data: dict, id=None):
        """Sub-meshes by label, texture and partition (`orip_sub_mesh_names`), with the morphs of their vertices as
        `morph_targets` (`orip_morph_deltas`). Fills `self.mesh_partitions` (mesh name -> partition) for the meshes
        with a partition and `self.source_faces` (mesh name -> what the import needs of the first face of each polygon:
        corner positions as exported, polygon index, position in the list of its partition, written reversed)"""
        (shpi_id, textures_shpi_block, textures_shpi_data) = self.require_shpi(id)
        vertices_file_indices_map = defaultdict(lambda: dict())
        sub_models = defaultdict(SubMesh)
        fsh_names = [x['alias'] for x in textures_shpi_data['children']]
        material_names = self._material_names(data, fsh_names)
        sub_model_names, partitions = orip_sub_mesh_names(data, fsh_names, material_names)
        self.mesh_partitions = {}
        # sub-mesh -> (index in its polygons, ORIP polygon index, written reversed) of the first face of each polygon
        source_faces = defaultdict(list)
        # position of each polygon in the list of its drawn partition
        draw_order = {}
        for partition in data['partitions']:
            if partition['name'].lower() in ORIP_DRAWN_PARTITIONS:
                for k in range(partition['num_polygons']):
                    draw_order.setdefault(data['vmap'][partition['polygons_start'] + k], k)

        for pi, polygon in enumerate(data['polygons']):
            polygon_type = polygon['polygon_type']
            mapping = polygon['mapping']
            texture_id = material_names[pi]
            sub_model_id = sub_model_names[pi]
            sub_model = sub_models[sub_model_id]
            if not sub_model.name:
                sub_model.name = sub_model_id
                sub_model.texture_id = texture_id
                if partitions[pi]:
                    self.mesh_partitions[sub_model_id] = partitions[pi]
            offset_3D = polygon['offset_3d']
            offset_2D = polygon['offset_2d']

            def _setup_polygon(offsets, first_face=True):
                if first_face:
                    source_faces[sub_model].append((len(sub_model.polygons), pi, offsets[0] == 1))
                sub_model.polygons.append(
                    [
                        self._setup_vertex(
                            sub_model,
                            data,
                            vertices_file_indices_map,
                            offset_3D + offset,
                            (offset_2D + offset) if mapping['use_uv'] else None,
                            offset,
                            textures_shpi_data,
                            back_face=not first_face,
                            polygon_index=pi,
                        )
                        for offset in offsets
                    ]
                )

            # a quad is one face, split by Blender / three.js / the game along the same 0-2 diagonal. The other side
            # (`flip_normal`, the back of a two-sided one) is the reverse starting at the second corner: the game sorts
            # polygons by the depth of their first two corners, which stay the first two
            if (polygon_type & (0xFF >> 5)) == 3:
                # triangle
                if mapping['two_sided'] or not mapping['flip_normal']:
                    _setup_polygon([0, 1, 2])
                if mapping['two_sided'] or mapping['flip_normal']:
                    _setup_polygon([1, 0, 2], not mapping['two_sided'])
            elif (polygon_type & (0xFF >> 5)) == 4:
                # quad
                if mapping['two_sided'] or not mapping['flip_normal']:
                    _setup_polygon([0, 1, 2, 3])
                if mapping['two_sided'] or mapping['flip_normal']:
                    _setup_polygon([1, 0, 3, 2], not mapping['two_sided'])
            elif polygon_type == 2:  # a line (TR6 mine prop). Looks good without it
                continue
            else:
                raise NotImplementedError(f'Unknown polygon: {polygon_type}')
        morph_deltas = orip_morph_deltas(data)
        for sub_model in sub_models.values():
            vertex_indices = [None] * len(sub_model.vertices)
            for key, index in vertices_file_indices_map[sub_model].items():
                vertex_indices[index] = data['vmap'][key[0]]
            for name, deltas in morph_deltas.items():
                if any(i in deltas for i in vertex_indices):
                    sub_model.morph_targets[name] = [deltas.get(i, [0, 0, 0]) for i in vertex_indices]
        # not sure why, but seems like Z should be inverted in all geometries
        for sub_model in sub_models.values():
            sub_model.change_axes(new_z='y', new_y='z')
        self.source_faces = {
            sub_model.name: [
                {
                    'corners': [sub_model.vertices[i] for i in sub_model.polygons[face]],
                    'polygon': polygon_index,
                    'draw_order': draw_order.get(polygon_index),
                    'reversed': is_reversed,
                }
                for face, polygon_index, is_reversed in faces
            ]
            for sub_model, faces in source_faces.items()
        }
        return shpi_id, textures_shpi_block, textures_shpi_data, sub_models

    def serialize(self, data: dict, path: str, id=None, block=None, **kwargs) -> List[str]:
        super().serialize(data, path)
        shpi_id, textures_shpi_block, textures_shpi_data, sub_models = self.build_mesh(data, id)

        scene = Scene()
        scene.sub_meshes = [sm for sm in sub_models.values()]
        scene.dummies = orip_fx_dummies(data)
        scene.object_properties = {name: {'partition': p} for name, p in self.mesh_partitions.items()}
        # the ORIP polygon of each face, its place in the list of its partition and whether it is written reversed
        # (`flip_normal`), by mesh: the import puts the faces it finds back in order, with their corners and flag
        scene.extras['orip_faces'] = self.source_faces
        scene.name = 'body'
        scene.obj_name = 'geometry'
        scene.mtl_name = 'material'
        for _, c, _, _ in textures_shpi_block.items(textures_shpi_data, EacImage):
            # "!..." items are no textures (the game skips them too), a CFM's !xxx is a palette typed as a bitmap
            if not c['alias'].startswith('!'):
                scene.mtl_texture_names.append(c['alias'])
        scene.mtl_texture_path_func = lambda name: f'assets/{orip_material_texture(name)}.png'
        for sub_model in sub_models.values():
            if not sub_model.texture_id:
                continue
            if orip_material_texture(sub_model.texture_id) is None:
                color = int(sub_model.texture_id[len(ORIP_FLAT_MATERIAL_PREFIX) :], 16)
                scene.mtl_flat_colors[sub_model.texture_id] = ((color >> 16) & 0xFF, (color >> 8) & 0xFF, color & 0xFF)
            elif sub_model.texture_id != orip_material_texture(sub_model.texture_id):
                # "<bitmap>__cutout" / "<bitmap>__opaque": the bitmap with the polygons' colour key in the name
                scene.mtl_texture_names.append(sub_model.texture_id)
        # nfs-web draws TNFS models unlit. The vertices of an ORIP read from a CFM (a car) are the first choice
        scene.export_normals = False
        tnfs_material_look(scene, sub_models.values(), is_car=data['vertices']['choice_index'] == 0)

        from serializers import ShpiArchiveSerializer

        textures = ShpiArchiveSerializer().serialize(
            textures_shpi_data, path_join(path, 'assets/'), shpi_id, textures_shpi_block
        )
        return textures + export_scenes([scene], path, self.settings)

    def deserialize(self, file_paths: List[str], id=None, block=None, **kwargs) -> dict:
        """The ORIP loaded under `id` with the geometry of an OBJ + MTL (a folder holding one OBJ, "geometry.obj"
        among several, or the OBJ file), see `serializers/misc/orip_import.py`. The textures it uses (`map_Kd` files,
        the "assets" folder of the export) go to the SHPI next to the ORIP when they differ from it: that SHPI is left
        in `deserialize_related` ({id: data}), applied with the ORIP. The summary is left in `deserialize_report`"""
        from io import BytesIO
        from library.context import ReadContext
        from serializers.misc.orip_import import orip_from_obj

        obj_path = self._find_obj(file_paths)
        current = current_resource(id)
        if current is None or current.get('resource_id') != 'ORIP':
            raise DataIntegrityException(f'No ORIP geometry loaded under {id}')
        self.deserialize_related = {}
        texture_report = None
        try:
            shpi_id, shpi_block, shpi_data = self.require_shpi(id)
        except Exception:
            shpi_id, shpi_data = None, {'children': []}
        if shpi_id is not None:
            new_shpi, texture_report = self._import_textures(obj_path, shpi_id, shpi_block, shpi_data)
            if new_shpi is not None:
                self.deserialize_related[shpi_id] = new_shpi
                shpi_data = new_shpi
        shpi_textures = {
            c['alias']: (c['item']['data']['width'], c['item']['data']['height'])
            for c in shpi_data['children']
            if isinstance(c['item']['data'], dict) and 'width' in c['item']['data']
        }
        is_car = current['vertices']['choice_index'] == 0
        data, report = orip_from_obj(obj_path, current, shpi_textures, fraction_bits=7 if is_car else 4)
        # read back what will be saved: pointers and counts as written, and the check that it can be written
        buffer = BytesIO(block.pack(data))
        buffer.name = 'ORIP.CFM' if is_car else 'ORIP.FAM'
        data = block.unpack(ReadContext(buffer), read_bytes_amount=len(buffer.getvalue()))
        self.deserialize_report = report + (f'. Textures: {texture_report}' if texture_report else '')
        return data

    @staticmethod
    def _import_textures(obj_path: str, shpi_id: str, shpi_block, shpi_data) -> Tuple[Optional[dict], Optional[str]]:
        """(SHPI with the textures of the OBJ folder, summary), or (None, None) when they are the ones of the SHPI. The
        folder imported into the SHPI is its own export, with the "assets" files of the OBJ folder and the `map_Kd`
        images (as "<bitmap name>.png") over it: a CFM's SHPI is made again from all of its textures"""
        import shutil
        import tempfile
        from PIL import Image
        from serializers import ShpiArchiveSerializer
        from serializers.misc.orip_import import obj_texture_files

        texture_files = obj_texture_files(obj_path, [x['alias'] for x in shpi_data['children']])
        assets_path = path_join(os.path.dirname(obj_path), 'assets')
        if not texture_files and not os.path.isdir(assets_path):
            return None, None
        shpi_serializer = ShpiArchiveSerializer()
        is_car = '.CFM__' in shpi_id.upper()
        items = [
            (x['alias'], x['item']['data'], shpi_block.item_block.possible_blocks[x['item']['choice_index']])
            for x in shpi_data['children']
        ]
        file_names = {items[i][0]: name for i, name in shpi_serializer.export_file_names(items, False, is_car).items()}

        def is_texture_file(name):
            # what the SHPI import reads
            return name.lower().endswith('.png') or name.endswith('.pal.txt') or name == 'car_colors.json'

        with tempfile.TemporaryDirectory() as tmp:
            current_path, new_path = path_join(tmp, 'current'), path_join(tmp, 'new')
            shpi_serializer.serialize(shpi_data, current_path + '/', shpi_id, shpi_block)
            shutil.copytree(current_path, new_path)
            if os.path.isdir(assets_path):
                for name in os.listdir(assets_path):
                    if is_texture_file(name) and os.path.isfile(path_join(assets_path, name)):
                        shutil.copyfile(path_join(assets_path, name), path_join(new_path, name))
            for alias, source in texture_files.items():
                target = path_join(new_path, file_names.get(alias, escape_chars(alias).replace('/', '_')) + '.png')
                if os.path.abspath(source) != os.path.abspath(target):
                    with Image.open(source) as image:
                        image.save(target, 'PNG')

            def content(path):
                if path.lower().endswith('.png'):
                    with Image.open(path) as image:
                        return image.size, image.convert('RGBA').tobytes()
                with open(path, 'rb') as f:
                    return f.read()

            changed = sorted(
                name
                for name in os.listdir(new_path)
                if is_texture_file(name)
                and name != 'spherical.png'
                and (
                    not os.path.isfile(path_join(current_path, name))
                    or content(path_join(new_path, name)) != content(path_join(current_path, name))
                )
            )
            if not changed:
                return None, None
            new_shpi = shpi_serializer.deserialize([new_path], shpi_id, shpi_block)
        return new_shpi, f'{", ".join(changed)} imported'

    @staticmethod
    def _find_obj(file_paths: List[str]) -> str:
        if not file_paths:
            raise DataIntegrityException('Select the folder of the OBJ file')
        path = file_paths[0]
        if os.path.isfile(path):
            return path
        obj_files = sorted(x for x in os.listdir(path) if x.lower().endswith('.obj'))
        if len(obj_files) > 1 and 'geometry.obj' in obj_files:
            obj_files = ['geometry.obj']
        if len(obj_files) != 1:
            raise DataIntegrityException(f'Expected one OBJ file (or "geometry.obj") in {path}, found {len(obj_files)}')
        return path_join(path, obj_files[0])


# partitions the game draws, in this order (the others, like NON-SORT, are not drawn by the car code)
ORIP_DRAWN_PARTITIONS = ('inside', 'surface', 'outside')
# full names of the morphs: the files hold the first 8 characters only
ORIP_MORPH_NAMES = {'left_tur': 'left_turn', 'right_tu': 'right_turn'}
# exported material (and mesh) name of polygons the game fills with one colour: "flat_<rrggbb>"
ORIP_FLAT_MATERIAL_PREFIX = 'flat_'
# exported material name suffix of a texture that polygons use both with and without the colour key (polygon type bit
# 0x08: pixels of the transparent colour are skipped), by the bit
ORIP_COLOR_KEY_SUFFIXES = {True: '__cutout', False: '__opaque'}
# materials the game puts the tyre textures on (looked up by name)
ORIP_TYRE_MATERIAL_NAMES = (b'frntires', b'rertires')


def orip_polygon_is_textured(data: dict, polygon: dict, fsh_names=None) -> bool:
    """Whether the game draws an ORIP polygon with a texture, not filled with the colour of its material. `fsh_names`:
    the bitmap names of the FSH next to the ORIP, None to take every bitmap name as found"""
    material = data['materials'][polygon['material_index']]
    if material['name'].rstrip(b'\0') in ORIP_TYRE_MATERIAL_NAMES:
        # the tyre materials get their textures at run time
        return bool(polygon['polygon_type'] & 0x80)
    # the game finds no texture without a bitmap name, or one the FSH lacks (LDIABLO's low-poly "ack", "de"), and
    # fills the polygon with the colour
    found = bool(material['file_name']) and (fsh_names is None or material['file_name'] in fsh_names)
    return bool(polygon['polygon_type'] & 0x80) and found


def orip_material_names(data: dict, fsh_names=None) -> List[str]:
    """Exported material name of each ORIP polygon. A polygon without the textured bit 0x80 of `polygon_type`, or
    without a bitmap of the FSH (`orip_polygon_is_textured`), is filled with the colour of its material (EA's
    `orip_draw_poly`, DOS 0x98482): "flat_<rrggbb>". A textured one: the FSH bitmap name of its material (`file_name`), with "__cutout" /
    "__opaque" appended when the bitmap is used by polygons with and without the colour key bit 0x08"""
    color_keys = defaultdict(set)
    for polygon in data['polygons']:
        if orip_polygon_is_textured(data, polygon, fsh_names):
            texture = data['materials'][polygon['material_index']]['file_name']
            color_keys[texture].add(bool(polygon['polygon_type'] & 0x08))
    names = []
    for polygon in data['polygons']:
        material = data['materials'][polygon['material_index']]
        if not orip_polygon_is_textured(data, polygon, fsh_names):
            names.append(f'{ORIP_FLAT_MATERIAL_PREFIX}{material["color"]:06x}')
        elif material['file_name'] and len(color_keys[material['file_name']]) > 1:
            names.append(material['file_name'] + ORIP_COLOR_KEY_SUFFIXES[bool(polygon['polygon_type'] & 0x08)])
        else:
            names.append(material['file_name'])
    return names


def orip_material_texture(material_name: str) -> Optional[str]:
    """FSH bitmap name of an exported ORIP material (`orip_material_names`), None for a flat colour one"""
    if material_name.startswith(ORIP_FLAT_MATERIAL_PREFIX):
        return None
    for suffix in ORIP_COLOR_KEY_SUFFIXES.values():
        if material_name.endswith(suffix):
            return material_name[: -len(suffix)]
    return material_name


def tnfs_material_look(scene: Scene, sub_meshes, is_car: bool):
    """The materials of a TNFS model (PC, 3DO, PSX, Saturn, Skyline Memorial) or an NFS2 car as nfs-web draws them
    (`Scene.unlit`): unlit, texels unfiltered and clamped on both axes, textured materials cut out, a car's at alpha 1.0
    (opaque texels only) but its shadow (mesh "shad") blended, a track prop's at 0.5"""
    scene.unlit = True
    scene.texture_filter = 'nearest'
    scene.texture_wraps = ('clamp', 'clamp')
    shadow = {sm.texture_id for sm in sub_meshes if sm.name == 'shad' and sm.texture_id} if is_car else set()
    for name in scene.mtl_texture_names:
        if name in shadow:
            scene.mtl_texture_alpha_modes[name] = 'blend'
        else:
            scene.mtl_texture_alpha_modes[name] = 'cutout'
            scene.mtl_alpha_cutoffs[name] = 1.0 if is_car else 0.5


def orip_polygon_partitions(data: dict) -> List[Optional[str]]:
    """Partition of each ORIP polygon among `ORIP_DRAWN_PARTITIONS`, or None"""
    result = [None] * len(data['polygons'])
    for partition in data['partitions']:
        name = partition['name'].lower()
        if name not in ORIP_DRAWN_PARTITIONS:
            continue
        for i in range(partition['num_polygons']):
            polygon_index = data['vmap'][partition['polygons_start'] + i]
            if 0 <= polygon_index < len(result) and result[polygon_index] is None:
                result[polygon_index] = name
    return result


def is_orip_name(name: str) -> bool:
    """An ORIP label / fx name made of printable ASCII: the others are garbage (DVIPER's bytes 80 02, LDIABL's e0 01),
    read with bytes which are not UTF-8 kept as U+DC80..U+DCFF, so they cannot be written to the exported files"""
    return bool(name) and all(0x20 < ord(c) < 0x7F for c in name)


def orip_sub_mesh_names(data: dict, fsh_names=None, material_names=None) -> Tuple[List[str], List[Optional[str]]]:
    """Name of the exported mesh of each ORIP polygon, and the partition of each polygon (`orip_polygon_partitions`).
    Polygons are grouped by label and material (`material_names`, by default `orip_material_names` with the FSH bitmap
    names `fsh_names`): "lbl__<label>__<material>", "lbl__<label>" or
    "<material>", labels with a
    garbage name (`is_orip_name`) left out. A mesh
    holds polygons of one partition only: when a group spans several, the partition with the most of its polygons
    (on a tie, the one of its first polygon) keeps the name, the others get "__<partition>" ("__none" without one)"""
    partitions = orip_polygon_partitions(data)
    if material_names is None:
        material_names = orip_material_names(data, fsh_names)
    base_names = []
    for pi, polygon in enumerate(data['polygons']):
        texture_id = material_names[pi]
        label = ([x['name'] for x in data['labels'] if x['index'] == pi and is_orip_name(x['name'])] or [None])[0]
        parts = []
        if label:
            parts.append('lbl__' + label)
        if texture_id:
            parts.append(texture_id)
        base_names.append('__'.join(parts))
    counts = defaultdict(lambda: defaultdict(int))
    for base_name, partition in zip(base_names, partitions):
        counts[base_name][partition] += 1
    # dicts keep insertion order: max() takes the first partition met among the ones with the most polygons
    main_partition = {name: max(c, key=lambda p: c[p]) for name, c in counts.items()}
    names = [
        base_name if partition == main_partition[base_name] else f'{base_name}__{partition or "none"}'
        for base_name, partition in zip(base_names, partitions)
    ]
    return names, partitions


def orip_morph_deltas(data: dict) -> Dict[str, Dict[int, List[float]]]:
    """ORIP morphs: full morph name (`ORIP_MORPH_NAMES`) -> {index of a moved vertex: its delta vector [x, y, z]}"""
    vertices = data['vertices']['data']
    result = {}
    for morph in data['morphs']:
        deltas = result.setdefault(ORIP_MORPH_NAMES.get(morph['name'], morph['name']), {})
        for i in range(morph['num_vertices']):
            delta = vertices[morph['first_delta'] + i]
            deltas[data['vmap'][morph['vmap_offset'] + i]] = [delta['x'], delta['y'], delta['z']]
    return result


def orip_fx_dummies(data: dict) -> List[dict]:
    """Dummies of ORIP `fx_polys` (named vertices: wheel ground points FL0..RR1, engine point smok...): one per entry,
    named "fx_<name>" (with "_<n>" suffix for repeated names), at the vertex in the space of the exported meshes (y and z
    swapped, like `OripGeometrySerializer.build_mesh` does), with properties "fx" (name as in the file) and "vertex"
    (vertex index). Entries with a non-printable name (garbage, like DVIPER's "\\x02") are skipped"""
    vertices = data['vertices']['data']
    dummies = []
    names = set()
    for entry in data['fx_polys']:
        fx_name, index = entry['name'], entry['index']
        if not is_orip_name(fx_name) or index >= len(vertices):
            continue
        name = f'fx_{fx_name}'
        suffix = 1
        while name in names:
            name = f'fx_{fx_name}_{suffix}'
            suffix += 1
        names.add(name)
        vertex = vertices[index]
        dummies.append(
            {
                'name': name,
                'position': [vertex['x'], vertex['z'], vertex['y']],
                'rotation': [0, 0, 0],
                'properties': {'fx': fx_name, 'vertex': index},
            }
        )
    return dummies


# the tyre texture the PSX game puts on the wheel quads of a car at load: the texture of material `tire4` (car model
# setup 0x8004ea54), `tyr4` in the US disc, `Tir4` in the Japanese one (SLPS-01024); this one without such a material
ORIX_TYRE_TEXTURE = 'tyr4'
ORIX_TYRE_TEXTURE_MATERIAL = b'tire4'

# tyre textures `Tir1`..`Tir4` (Japanese PSX disc SLPS-01024, Sega Saturn; `Tyr1`..`Tyr4` in the Saturn PGC10) are
# exported as `tyr1`..`tyr4`, the names of the PC and US PSX exports, which nfs-web's TnfsCarMeshController loads
_TNFS_TYRE_TEXTURE_NAME = re.compile(r'^t[iy]r([1-4])$', re.IGNORECASE)


def tnfs_tyre_texture_file_name(name: str) -> str:
    """Exported (PNG, GLB image, material) name of a TNFS car texture: `tyr<n>` for a tyre texture, else the name"""
    match = _TNFS_TYRE_TEXTURE_NAME.match(name)
    return f'tyr{match.group(1)}' if match else name


def orix_polygon_textures(data: dict, psh_names=None) -> List[Optional[str]]:
    """PSH image name of each ORIX polygon, as the PSX game assigns them (`orisetdefaulmaterialtextures` 0x80081e28):
    a material with `per_polygon_textures` gives its `polygon_textures` items to the polygons they name, another one
    its `file_name` to all of its polygons; the wheel materials `frntires` / `rertires` without an image get the
    texture of material `tire4` at run time (`tyr4` without one). None for a polygon left without an image of the PSH
    (`psh_names`, None to take every name as found): none in the US game files, the untextured polygons (`window`,
    draw types 10 and 3) of the Japanese disc's high-poly cars"""
    own = {}
    tyre_texture = ORIX_TYRE_TEXTURE
    for material in data['materials']:
        textures = material['textures']
        if textures['per_polygon_textures']:
            first = textures['first_polygon_texture']
            for entry in data['polygon_textures'][first : first + textures['num_polygon_textures']]:
                own[entry['polygon_index']] = entry['file_name']
        elif material['name'].rstrip(b'\0') == ORIX_TYRE_TEXTURE_MATERIAL and (material['file_name'] or '').rstrip(
            '\0'
        ):
            tyre_texture = material['file_name'].rstrip('\0')
    result = []
    for pi, polygon in enumerate(data['polygons']):
        material = data['materials'][polygon['material_index']]
        if pi in own:
            name = own[pi]
        elif material['textures']['per_polygon_textures']:
            name = None
        else:
            name = material['file_name']
        name = (name or '').rstrip('\0')
        if (not name or (psh_names is not None and name not in psh_names)) and (
            material['name'].rstrip(b'\0') in ORIP_TYRE_MATERIAL_NAMES
        ):
            name = tyre_texture
        result.append(name if name and (psh_names is None or name in psh_names) else None)
    return result


def orix_wheel_labels_on_tyres(data: dict) -> Tuple[dict, List[Tuple[str, int, int]]]:
    """The model with each wheel label (`lt_frnt`, `rt_frnt`, `lt_rear`, `rt_rear`) on a polygon of the tyre material of
    its axle (`frntires` / `rertires`): a label on another polygon moves to the nearest tyre polygon of its axle which
    has no wheel label. A converter choice: the Japanese disc's KDR30 labels the inner `circ` quad of its left rear
    wheel `lt_rear` (polygon 81, the tyre quad is 82), nfs-web turns the labelled polygon as the wheel. Returns (data,
    [(label, polygon in the file, new polygon)] of the labels it moved); data is the given dict when nothing changes"""
    wheel_labels = {'lt_frnt': b'frntires', 'rt_frnt': b'frntires', 'lt_rear': b'rertires', 'rt_rear': b'rertires'}
    polygons, materials, vertices = data['polygons'], data['materials'], data['vertices']['data']

    def material_name(pi):
        return materials[polygons[pi]['material_index']]['name'].rstrip(b'\0')

    def centre(pi):
        polygon = polygons[pi]
        corners = [vertices[data['vmap'][polygon['offset_3d'] + k]] for k in range(polygon['polygon_type'] & 7)]
        return [sum(c[a] for c in corners) / max(1, len(corners)) for a in 'xyz']

    labelled = {x['index'] for x in data['labels'] if x['name'] in wheel_labels}
    moved = []
    labels = []
    for label in data['labels']:
        tyre_material = wheel_labels.get(label['name'])
        if tyre_material and label['index'] < len(polygons) and material_name(label['index']) != tyre_material:
            candidates = [
                pi for pi in range(len(polygons)) if material_name(pi) == tyre_material and pi not in labelled
            ]
            if candidates:
                position = centre(label['index'])
                nearest = min(candidates, key=lambda pi: sum((a - b) ** 2 for a, b in zip(centre(pi), position)))
                moved.append((label['name'], label['index'], nearest))
                labelled.add(nearest)
                label = {**label, 'index': nearest}
        labels.append(label)
    if not moved:
        return data, []
    return {**data, 'labels': labels}, moved


# the corner colour of a PSX polygon drawn with its texture as it is (the GPU multiplies texel and colour / 128)
PSX_NEUTRAL_COLOR = 0x80
# GLB vertex attribute of the corner colours of a model with Gouraud colours (three.js: `_psx_gouraud`), see
# `OrixGeometrySerializer._vertex_values`
PSX_GOURAUD_ATTRIBUTE = '_PSX_GOURAUD'


def orix_obj_corner_values(sub_mesh: SubMesh, values: List[list]) -> str:
    """The vertex values of a sub-mesh per corner of the triangles three.js OBJLoader makes of its OBJ faces (a fan from
    the first corner, in face order: its geometry attributes), as hex (the bytes of each corner one after the other)"""
    result = bytearray()
    for polygon in sub_mesh.polygons:
        for j in range(1, len(polygon) - 1):
            for vertex in (polygon[0], polygon[j], polygon[j + 1]):
                result.extend(values[vertex])
    return result.hex()


def orix_gouraud_polygons(data: dict, gouraud_records: Optional[Dict[int, list]]) -> List[Optional[dict]]:
    """How the Japanese disc's game draws each polygon of a model with Gouraud colours (`<car>.GRO`), None for a
    polygon drawn without: its `oriload` (SLPS_010.24 FUN_8007f358) gives every polygon with `mapping` bit 0x40, or of
    draw type 10, the draw type 8 (a triangle: POLY_G3, untextured), 15 (draw type below 12: POLY_G4, untextured) or 16
    (POLY_GT4); FUN_80084944 fills their packets with the colours of the first `<car>.GRO` record of the polygon, the
    colour of its material (`color`) on every corner without one. {'colors': [(r, g, b)] in the order of the polygon's
    vertices, 'textured'}. All None without a GRO (`gouraud_records` None): the US disc's loader converts nothing"""
    if gouraud_records is None:
        return [None] * len(data['polygons'])
    result = []
    for pi, polygon in enumerate(data['polygons']):
        draw_type = polygon['draw_type'] & 0xFF
        if not polygon['mapping'].get('6') and draw_type != 10:
            result.append(None)
            continue
        corners = polygon['polygon_type'] & 7
        record = gouraud_records.get(pi)
        if record is not None:
            colors = [(c['r'], c['g'], c['b']) for c in record[:corners]]
        else:
            color = data['materials'][polygon['material_index']].get('color') or 0
            colors = [((color >> 16) & 0xFF, (color >> 8) & 0xFF, color & 0xFF)] * corners
        result.append({'colors': colors, 'textured': corners == 4 and draw_type >= 12})
    return result


def _is_tnfs_psx_prop(id: str) -> bool:
    return split_id(id)[0].upper().endswith('_POR.FAM')


def _tnfs_psx_prop_textures_path(id: str) -> Optional[str]:
    path = id_to_path(id)
    return find_file_case_insensitive(f'{path[:-7]}PSH{path[-4:]}')


TNFS_PSX_PROP_TEXTURES = LinkedFile(
    'tnfs_psx_prop_textures',
    'Textures',
    "`Z<track>_PSH.FAM` next to the props: the PSH of the same item index holds the prop's images",
    _tnfs_psx_prop_textures_path,
    applies=_is_tnfs_psx_prop,
    formats=('WwwwBlock',),
)


class OrixGeometrySerializer(OripGeometrySerializer):
    """PSX TNFS geometry (`OrixGeometry`: car models of `.VSM` / `.WSM`, track props of `_POR.FAM`), exported like the
    PC one (`OripGeometrySerializer`: mesh names by label, texture and partition, fx dummies, steering morphs), with
    the images of the PSH next to it as textures: most polygons have an image of their own"""

    ui = UiSerialization('OBJ + MTL directory', is_directory=True, settings_patch=OBJ_EXPORT_SETTINGS)
    linked_files = [TNFS_PSX_PROP_TEXTURES]

    def deserialize(self, file_paths: List[str], id=None, block=None, **kwargs) -> dict:
        raise NotImplementedError('Importing PSX geometry is not supported')

    def require_shpi(self, id):
        """The PSH of the model: the item of a car archive named as the model with the extension `.psh` (the item
        after the model without one), the item of the same index of `Z<track>_PSH.FAM` (`TNFS_PSX_PROP_TEXTURES`) for
        a prop of `Z<track>_POR.FAM`"""
        from library import require_resource

        if _is_tnfs_psx_prop(id):
            psh_path = TNFS_PSX_PROP_TEXTURES.path(id)
            if psh_path is None:
                raise DataIntegrityException('Cannot find Z<track>_PSH.FAM of the props')
            psh_id = join_id(path_to_name(psh_path), split_id(id)[1])
        else:
            psh_id = self._archive_sibling_id(id, '.psh') or _next_archive_item_id(id)
            if psh_id is None:
                raise DataIntegrityException('Cannot find PSH archive for ORIX geometry')
        (psh_id, psh_block, psh_data), _ = require_resource(psh_id)
        if not psh_data or not isinstance(psh_block, ShppBlock):
            raise DataIntegrityException('Cannot find PSH archive for ORIX geometry')
        return psh_id, psh_block, psh_data

    @staticmethod
    def _archive_sibling_id(id: str, extension: str) -> Optional[str]:
        """Id of the item of the model's archive named as the model with another extension (`<car>.por` ->
        `<car>.psh`), ignoring case as the game does (SLUS_002.04 0x800aef68: an archive item by its name); the
        archives of the Japanese disc are in no particular order (`KHGCL.POR` is followed by `KHGC.PBS`). None
        without such an item, or for a model which is no archive item"""
        from library import require_resource

        item = parse_item_id(id)
        if item is None:
            return None
        archive_id, index = item
        (_, _, archive_data), _ = require_resource(archive_id)
        children = (archive_data.get('children') if isinstance(archive_data, dict) else None) or []
        alias = children[index].get('alias') if index < len(children) else None
        if not alias:
            return None
        sibling_name = f'{alias.rsplit(".", 1)[0]}{extension}'.lower()
        for i, child in enumerate(children):
            if (child.get('alias') or '').lower() == sibling_name:
                return join_id(archive_id, 'children', str(i), 'item', 'data')
        return None

    def require_gouraud_colors(self, id) -> Optional[Dict[int, list]]:
        """Corner colours by polygon index of the model's `<car>.GRO` (`TnfsPsxGouraudColors`, high-poly models of
        the Japanese disc's car archives), None without one"""
        from library import require_resource

        gro_id = self._archive_sibling_id(id, '.gro') if id else None
        if gro_id is None:
            return None
        (_, gro_block, gro_data), _ = require_resource(gro_id)
        if gro_block is None or gro_block.__class__.__name__ != 'TnfsPsxGouraudColors' or not gro_data:
            return None
        colors = {}
        for record in gro_data['records']:
            # the game takes the first record of a polygon
            colors.setdefault(record['polygon_index'], record['colors'])
        return colors

    def _texture_size(self, image_data: dict) -> Tuple[int, int]:
        from resources.eac.psx_bitmaps import psx_image_shown_size

        # UVs are in texels of the image as shown: one stored rotated or transposed has width and height exchanged
        return psx_image_shown_size(image_data)

    def _material_names(self, data: dict, texture_names: List[str]) -> List[str]:
        """The image of each polygon (`orix_polygon_textures`); a polygon the game draws untextured with Gouraud colours
        (`orix_gouraud_polygons`: the windows of the Japanese disc's cars) gets a `flat_<rrggbb>` material of the mean
        of its corner colours, the fallback of viewers without the colours of `_PSX_GOURAUD` (their
        `TnfsSkylineMemorialCarMeshController` draws the colours), another one without an image black (none in the
        game files)"""
        gouraud = getattr(self, 'gouraud_polygons', None) or [None] * len(data['polygons'])
        result = []
        for name, shading in zip(orix_polygon_textures(data, texture_names), gouraud):
            if shading and not shading['textured']:
                colors = shading['colors']
                mean = [round(sum(c[k] for c in colors) / len(colors)) for k in range(3)]
                result.append(f'{ORIP_FLAT_MATERIAL_PREFIX}{mean[0]:02x}{mean[1]:02x}{mean[2]:02x}')
            else:
                result.append(name or f'{ORIP_FLAT_MATERIAL_PREFIX}000000')
        return result

    def _vertex_values(self, polygon_index: int, index_in_polygon: int) -> Optional[Dict[str, tuple]]:
        """`_PSX_GOURAUD` of a model with Gouraud colours: the corner's colour (r, g, b, 255) on a polygon the game
        draws with them, (0x80, 0x80, 0x80, 0) on the others (alpha 0: no Gouraud colour, the texture as it is)"""
        gouraud = getattr(self, 'gouraud_polygons', None)
        if gouraud is None or not any(gouraud):
            return None
        shading = gouraud[polygon_index]
        if shading is None:
            return {PSX_GOURAUD_ATTRIBUTE: (PSX_NEUTRAL_COLOR,) * 3 + (0,)}
        return {PSX_GOURAUD_ATTRIBUTE: tuple(shading['colors'][index_in_polygon]) + (0xFF,)}

    def serialize(self, data: dict, path: str, id=None, block=None, **kwargs) -> List[str]:
        BaseFileSerializer.serialize(self, data, path)
        data, moved = orix_wheel_labels_on_tyres(data)
        for label, polygon, new_polygon in moved:
            logging.info(f'{id}: wheel label "{label}" of polygon {polygon} exported on the tyre polygon {new_polygon}')
        self.gouraud_polygons = orix_gouraud_polygons(data, self.require_gouraud_colors(id))
        psh_id, psh_block, psh_data, sub_models = self.build_mesh(data, id)
        for sub_model in sub_models.values():
            # the colours of a mesh with a polygon drawn with Gouraud colours
            values = sub_model.vertex_byte_attributes.get(PSX_GOURAUD_ATTRIBUTE)
            if values is not None and not any(v[3] for v in values):
                del sub_model.vertex_byte_attributes[PSX_GOURAUD_ATTRIBUTE]
        # the tyre textures are exported as `tyr1`..`tyr4` (the PSH export, `ShppArchiveSerializer.items`), in the
        # texture and mesh names too: renamed after `build_mesh`, which finds the images (their sizes) by their names
        renamed = {}
        for sub_model in sub_models.values():
            renamed[sub_model.name] = '__'.join(tnfs_tyre_texture_file_name(x) for x in sub_model.name.split('__'))
            sub_model.name = renamed[sub_model.name]
            if sub_model.texture_id:
                sub_model.texture_id = tnfs_tyre_texture_file_name(sub_model.texture_id)

        scene = Scene()
        scene.sub_meshes = [sm for sm in sub_models.values()]
        scene.dummies = orip_fx_dummies(data)
        scene.object_properties = {
            renamed.get(name, name): {'partition': p} for name, p in self.mesh_partitions.items()
        }
        gouraud_meshes = {
            sm.name: orix_obj_corner_values(sm, sm.vertex_byte_attributes[PSX_GOURAUD_ATTRIBUTE])
            for sm in sub_models.values()
            if PSX_GOURAUD_ATTRIBUTE in sm.vertex_byte_attributes
        }
        if gouraud_meshes:
            # the OBJ cannot hold them: for the GUI's preview, by mesh
            scene.extras['psx_gouraud'] = gouraud_meshes
        scene.name = 'body'
        scene.obj_name = 'geometry'
        scene.mtl_name = 'material'
        for c in psh_data['children']:
            if isinstance(c['item']['data'], dict) and 'width' in c['item']['data']:
                texture_name = tnfs_tyre_texture_file_name(c['alias'])
                scene.mtl_texture_names.append(texture_name)
                # texels of colour 0x0000 are not drawn, every other one is opaque
                scene.mtl_texture_alpha_modes[texture_name] = 'cutout'
        scene.mtl_texture_path_func = lambda name: f'assets/{name}.png'
        for sub_model in sub_models.values():
            if (sub_model.texture_id or '').startswith(ORIP_FLAT_MATERIAL_PREFIX):
                color = int(sub_model.texture_id[len(ORIP_FLAT_MATERIAL_PREFIX) :], 16)
                scene.mtl_flat_colors[sub_model.texture_id] = ((color >> 16) & 0xFF, (color >> 8) & 0xFF, color & 0xFF)
        # as the PC models: nfs-web draws TNFS models unlit
        scene.export_normals = False
        tnfs_material_look(scene, sub_models.values(), is_car=not _is_tnfs_psx_prop(id or ''))

        from serializers import ShppArchiveSerializer

        textures = ShppArchiveSerializer().serialize(psh_data, path_join(path, 'assets/'), psh_id, psh_block)
        return textures + export_scenes([scene], path, self.settings)


def _nfs2_geo_textures_path(id: str) -> Optional[str]:
    """`<model>.QFS` next to NFS2 `<model>.GEO`; for an NFS2 SE model of `CARDATA.VIV`, `CARMODEL/PC/<model>.QFS` two
    folders up from the archive"""
    from library import require_resource

    item = parse_item_id(id)
    if item and is_file_id(item[0]) and os.path.basename(id_to_path(item[0])).upper() == 'CARDATA.VIV':
        archive_id, index = item
        (_, _, viv_data), _ = require_resource(archive_id)
        name = os.path.splitext(viv_data['children'][index]['alias'])[0]
        folder = os.path.dirname(id_to_path(archive_id)) or '.'
        return find_file_case_insensitive(
            os.path.normpath(path_join(folder, '..', '..', 'CARMODEL', 'PC', f'{name}.QFS'))
        )
    return find_file_case_insensitive(f'{os.path.splitext(id_to_path(id))[0]}.QFS')


NFS2_GEO_TEXTURES = LinkedFile(
    'nfs2_geo_textures',
    'Textures',
    'The QFS named as the model: `<model>.QFS` next to an NFS2 `.GEO`, `CARMODEL/PC/<model>.QFS` for a model of NFS2 '
    "SE's `CARDATA.VIV`",
    _nfs2_geo_textures_path,
    formats=SHPI_IMAGES,
)


class GeoGeometrySerializer(BaseFileSerializer):
    ui = MODEL_UI

    def __init__(self):
        super().__init__(is_dir=True)

    linked_files = [NFS2_GEO_TEXTURES]

    def serialize(self, data: dict, path: str, id=None, block=None, **kwargs) -> List[str]:
        qfs_path = NFS2_GEO_TEXTURES.path(id)
        shpi = require_resource_as(path_to_name(qfs_path), ShpiBlock) if qfs_path else None
        if shpi is None:
            raise DataIntegrityException('Cannot find QFS archive for GEO geometry')
        shpi_id, textures_shpi_block, textures_shpi_data = shpi
        super().serialize(data, path)
        meshes = []
        object_properties = {}
        vertex_normals = geo_vertex_normals(data['parts'])
        for part_index, part in enumerate(data['parts']):
            if part_index < 20:
                key = f'part_hp_{part_index}'
            elif part_index < 23:
                key = f'part_mp_{part_index - 20}'
            elif part_index < 26:
                key = f'part_lp_{part_index - 23}'
            else:
                key = f'part_res_{part_index - 26}'
            mesh = Mesh()
            mesh.name = key
            mesh.vertices = [[v['x'], v['y'], v['z']] for v in part['vertices']]
            mesh.vertex_uvs = [[0, 0] for _ in range(len(mesh.vertices))]
            mesh.polygons = [
                p['vertex_indices'] if p['mapping']['flip_normal'] else p['vertex_indices'][::-1]
                for p in part['polygons']
            ]
            mesh.texture_ids = [p['texture_name'] for p in part['polygons']]
            mesh.pivot_offset = (-part['pos']['x'], -part['pos']['y'], -part['pos']['z'])
            # the game's normals (OBJ `vn`, GLB `_GAME_NORMAL`) on the parts nfs2sea.exe gives them, none on the others
            mesh.vertex_normals = vertex_normals[part_index]

            sub_meshes = mesh.split_by_texture_ids()
            for submesh, _, polygon_idx_map in sub_meshes:
                double_side_polygons = []
                for i, polygon in enumerate(submesh.polygons):
                    p_part = part['polygons'][polygon_idx_map[i]]
                    if p_part['mapping']['is_triangle']:
                        if p_part['mapping']['uv_flip']:
                            uvs = [[0, 0], [1, 0], [1, 1], [1, 1]]
                        else:
                            uvs = [[0, 1], [1, 1], [1, 0], [1, 0]]
                    else:
                        if p_part['mapping']['uv_flip']:
                            uvs = [[0, 1], [1, 1], [1, 0], [0, 0]]
                        else:
                            uvs = [[0, 0], [1, 0], [1, 1], [0, 1]]
                    # flip normal flag does not change uv-s, it's required for our exported obj, because in order to
                    # achieve negated normal, we inverted list of vertex indices in the polygon
                    if not p_part['mapping']['flip_normal']:
                        uvs = uvs[::-1]
                    for i, vi in enumerate(polygon):
                        submesh.vertex_uvs[vi] = uvs[i]
                    if p_part['mapping']['double_sided']:
                        double_side_polygons.append(polygon[::-1])
                submesh.polygons.extend(double_side_polygons)
                meshes.append(submesh)
                object_properties[submesh.name] = {
                    **geo_sub_mesh_properties(
                        part_index, [part['polygons'][k] for k in polygon_idx_map], f'{id} {submesh.name}'
                    ),
                    # the part's pivot (meters) on the axes of the vertices below (y and z swapped): the game draws
                    # a wheel's tyre quad (part 12) relative to the position of its wheel object, the pos of the
                    # inner part (13) added after it
                    'geo_part_pos': [part['pos']['x'], part['pos']['z'], part['pos']['y']],
                }
        for mesh in meshes:
            mesh.change_axes(new_z='y', new_y='z', pivot=True)

        scene = Scene()
        scene.sub_meshes = meshes
        # GEO part, its pivot, animation frames and colour key of each sub-mesh to the node extras (three.js `userData`)
        scene.object_properties = object_properties
        scene.name = 'body'
        scene.obj_name = 'geometry'
        scene.mtl_name = 'material'
        for _, c, _, _ in textures_shpi_block.items(textures_shpi_data, EacImage):
            scene.mtl_texture_names.append(c['alias'])
        scene.mtl_texture_path_func = lambda name: f'assets/{name}.png'
        # as nfs-web draws NFS2 cars: as TNFS ones
        tnfs_material_look(scene, meshes, is_car=True)

        from serializers import ShpiArchiveSerializer

        textures = ShpiArchiveSerializer().serialize(
            textures_shpi_data, path_join(path, 'assets/'), shpi_id, textures_shpi_block
        )
        return textures + export_scenes([scene], path, self.settings)


def geo_sub_mesh_properties(part_index: int, polygons: List[dict], name: str = '') -> dict:
    """Node extras of a GEO sub-mesh (the polygons of one part with one texture): `geo_part` (part index 0..31),
    `frames` (number of animation frames of the texture, >= 1) and `color_keyed` (flag bit 3). A key whose value
    differs between the polygons is left out, with a warning (no such sub-mesh in the NFS2 / NFS2 SE files)"""
    properties = {'geo_part': part_index}
    for key, values in (
        ('frames', {p['mapping']['num_frames'] or 1 for p in polygons}),
        ('color_keyed', {p['mapping']['color_keyed'] for p in polygons}),
    ):
        if len(values) == 1:
            properties[key] = values.pop()
        elif values:
            logging.warning(f'GEO sub-mesh {name}: polygons with different "{key}" ({sorted(values)}), left out')
    return properties


# GEO vertex normals as nfs2sea.exe (NFS2 SE, 3Dfx build) computes them at load for its car reflections (nfs-web
# `decomp/nfs2/nfs2sea.exe.gzf`): `R3DCar_ComputeVoodooNormals` 0x46ed80, `R3DCar_AddNeighbourPartNormals` 0x46f160,
# `Math_TriangleNormal` 0x46f490, `Math_QuadNormal` 0x46f430, `R3DCar_VerticesTouch` 0x46f3d0. A part gets them with
# polygons, fewer than `GEO_NORMALS_MAX_VERTICES` vertices and fewer than `GEO_NORMALS_MAX_POLYGONS` polygons
GEO_NORMALS_MAX_VERTICES = 0x7E
GEO_NORMALS_MAX_POLYGONS = 0x42
# polygons are listed for the vertices of lower indices only, at most `GEO_NORMALS_MAX_VERTEX_POLYGONS` per vertex
GEO_NORMALS_LISTED_VERTICES = 0x7D
GEO_NORMALS_MAX_VERTEX_POLYGONS = 8
# a polygon of another high poly part (0..19) adds its normal to the vertices of a part it touches: within this
# distance on every axis, raw 8.8 units (12 / 256 m), positions in the parts' own coordinates (`pos` not applied)
GEO_NORMALS_TOUCH_DISTANCE = 12
GEO_NORMALS_NEIGHBOUR_PARTS = 20
# parts whose vertices take no neighbour normals, and parts never taken as neighbours
GEO_NORMALS_PARTS_WITHOUT_NEIGHBOURS = (2, 9, 10)
GEO_NORMALS_PARTS_NOT_NEIGHBOURS = (0, 2, 9, 10, 11)


def _geo_raw_vertices(part: dict) -> List[Tuple[int, int, int]]:
    """The part's vertices as stored: signed 8.8 fixed point (meters x 256)"""
    return [(round(v['x'] * 256), round(v['y'] * 256), round(v['z'] * 256)) for v in part['vertices']]


def _geo_normal_corners(polygon: dict) -> List[int]:
    """The vertices the normals code takes of a polygon: 4 when flag bit 1 (`uv_flip`) is set, 3 when clear (the
    renderer goes by bit 0, `is_triangle`; the same in every NFS2 / NFS2 SE GEO)"""
    return polygon['vertex_indices'][: 4 if polygon['mapping']['uv_flip'] else 3]


def _normalized(v) -> List[float]:
    length = math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])
    return [v[0] / length, v[1] / length, v[2] / length] if length else [0.0, 0.0, 0.0]


def _cross(a, b) -> List[float]:
    return [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]]


def geo_polygon_normal(vertices: List[Tuple[int, int, int]], polygon: dict) -> List[float]:
    """Unit normal of a GEO polygon in the game's axes (x right, y up, z forward), `vertices` raw (`_geo_raw_vertices`):
    corners A, B, C (and D, `_geo_normal_corners`) = `vertex_indices` 0..3; normalize((B - A) x (C - A)), for 4
    corners normalize(that + normalize((C - A) x (D - A))); negated with `flip_normal`. A zero cross product (or a
    corner past the part's vertices) gives (0, 0, 0)"""
    corners = _geo_normal_corners(polygon)
    if any(i >= len(vertices) for i in corners):
        return [0.0, 0.0, 0.0]
    a, b, c = (vertices[i] for i in corners[:3])
    ab = [b[k] - a[k] for k in range(3)]
    ac = [c[k] - a[k] for k in range(3)]
    normal = _normalized(_cross(ab, ac))
    if len(corners) == 4:
        d = vertices[corners[3]]
        ad = [d[k] - a[k] for k in range(3)]
        second = _normalized(_cross(ac, ad))
        normal = _normalized([normal[k] + second[k] for k in range(3)])
    if polygon['mapping']['flip_normal']:
        normal = [-x for x in normal]
    return [x + 0.0 for x in normal]


def _geo_vertices_touch(a: Tuple[int, int, int], b: Tuple[int, int, int]) -> bool:
    return all(abs(a[k] - b[k]) <= GEO_NORMALS_TOUCH_DISTANCE for k in range(3))


def geo_vertex_normals(parts: List[dict]) -> List[List[List[float]]]:
    """Unit normal per vertex of each GEO part (game axes, parallel to its `vertices`), as nfs2sea.exe computes them
    (see `GEO_NORMALS_MAX_VERTICES`); an empty list for a part it gives none. The normal of a vertex is the sum of
    the normals (`geo_polygon_normal`) of the first 8 polygons of its part using it (in file order, a polygon once
    per corner; vertex indices >= 0x7D get none), plus, for parts 0..19 but 2, 9 and 10, the normals of the polygons
    of the other parts 0..19 with polygons (but 0, 2, 9, 10, 11; no limit there) with a corner touching it
    (`GEO_NORMALS_TOUCH_DISTANCE`), normalized, each axis clamped to -1..1, x set to 0 for a vertex at x = 0 (not
    normalized again). A vertex of no polygon keeps (0, 0, 0): the game draws it without the reflection's shading"""
    raw = [_geo_raw_vertices(part) for part in parts]
    polygon_normals = [[geo_polygon_normal(raw[i], p) for p in part['polygons']] for i, part in enumerate(parts)]
    candidates = [
        q
        for q in range(min(GEO_NORMALS_NEIGHBOUR_PARTS, len(parts)))
        if parts[q]['polygons'] and q not in GEO_NORMALS_PARTS_NOT_NEIGHBOURS
    ]
    res = []
    for p, part in enumerate(parts):
        polygons = part['polygons']
        if not polygons or part['num_vrtx'] >= GEO_NORMALS_MAX_VERTICES or part['num_plgn'] >= GEO_NORMALS_MAX_POLYGONS:
            res.append([])
            continue
        vertices = raw[p]
        listed = [[] for _ in vertices]
        for i, polygon in enumerate(polygons):
            for v in _geo_normal_corners(polygon):
                if (
                    v < min(GEO_NORMALS_LISTED_VERTICES, len(listed))
                    and len(listed[v]) < GEO_NORMALS_MAX_VERTEX_POLYGONS
                ):
                    listed[v].append(i)
        neighbours = (
            [q for q in candidates if q != p]
            if p < GEO_NORMALS_NEIGHBOUR_PARTS and p not in GEO_NORMALS_PARTS_WITHOUT_NEIGHBOURS
            else []
        )
        normals = []
        for v, polygon_indices in enumerate(listed):
            if not polygon_indices:
                normals.append([0.0, 0.0, 0.0])
                continue
            total = [0.0, 0.0, 0.0]
            for i in polygon_indices:
                total = [total[k] + polygon_normals[p][i][k] for k in range(3)]
            for q in neighbours:
                for j, polygon in enumerate(parts[q]['polygons']):
                    if any(
                        _geo_vertices_touch(vertices[v], raw[q][k])
                        for k in _geo_normal_corners(polygon)
                        if k < len(raw[q])
                    ):
                        total = [total[k] + polygon_normals[q][j][k] for k in range(3)]
            normal = [max(-1.0, min(1.0, x)) + 0.0 for x in _normalized(total)]
            if vertices[v][0] == 0:
                normal[0] = 0.0
            normals.append(normal)
        res.append(normals)
    return res


def _read_12_bit_signed(value: int) -> int:
    value &= 0xFFF
    return value - 0x1000 if value & 0x800 else value


def crp_image_atlas_position(image: dict) -> Tuple[int, int]:
    """Position of an NFS5 FSH image inside its texture page: 12-bit signed x and y, packed into the low bits of
    `EacImage.position` (high 4 bits of each coordinate are flags)"""
    return _read_12_bit_signed(image['position']['x']), _read_12_bit_signed(image['position']['y'])


def compose_texture_page(
    images: List[Tuple[Image.Image, int, int]], width: int = None, height: int = None, keep_alpha: bool = True
):
    """Composes images into one texture page. Images are given as (image, x, y). When images overlap, the first one
    wins. If page size is not provided, it is the bounding box of all images, rounded up to a power of two.
    Without keep_alpha, images are drawn opaque, so alpha of the page only tells which pixels are covered by any
    image"""

    def pow2(x):
        return 1 << max(0, int(x) - 1).bit_length()

    if width is None:
        width = pow2(max([x + img.width for img, x, _ in images] + [1]))
    if height is None:
        height = pow2(max([y + img.height for img, _, y in images] + [1]))
    page = Image.new('RGBA', (width, height), (0, 0, 0, 0))
    for img, x, y in reversed(images):
        if not keep_alpha:
            img = img.copy()
            img.putalpha(255)
        page.paste(img, (x, y))
    return page


def texture_alpha_mode(image: Image.Image) -> str:
    """Alpha mode of a texture for `Scene.mtl_texture_alpha_modes`: "blend" for translucent textures (glass, smoke:
    more than 10% of pixels have partial alpha), "cutout" for others (alpha is 0 or 255 except anti-aliased edges)"""
    histogram = image.convert('RGBA').getchannel('A').histogram()
    return 'blend' if sum(histogram[17:240]) > 0.1 * image.width * image.height else 'cutout'


class TextureExporter:
    """The textures of an export, each written once to `<folder>/<name>.png` of `path` on its first use (`folder`:
    "textures", a reversible model export's "assets"): `name(key)` is the texture name of a key ("untextured" when
    `image_of(key)` gives None or fails), `name_of(key, taken)` names an image (`taken`: the names given so far),
    `alpha_modes` holds the alpha mode of each (`texture_alpha_mode`)"""

    def __init__(self, path: str, image_of, name_of, folder: str = 'textures'):
        self.path = path
        self.image_of = image_of
        self.name_of = name_of
        self.folder = folder
        self.names = {}
        self.alpha_modes = {}

    def name(self, key) -> str:
        if key not in self.names:
            self.names[key] = 'untextured'
            try:
                image = self.image_of(key)
                if image is not None:
                    name = self.name_of(key, self.names.values())
                    os.makedirs(path_join(self.path, self.folder), exist_ok=True)
                    from serializers import ImageSerializer

                    ImageSerializer.save_png(image, path_join(self.path, self.folder, f'{name}.png'))
                    self.names[key] = name
                    self.alpha_modes[name] = texture_alpha_mode(image)
            except Exception:
                traceback.print_exc()
        return self.names[key]


def crp_car_texture_page_sources(fsh_indices: List[int], tpg: IniLookup = None) -> Dict[int, int]:
    """Maps texture page index (MaterialPartData.tex_page_index) to the index of the FSH part, which content is
    drawn on that page. Uses car's .tpg file if available. Without it, uses the layout all NFS5 cars share:
    FSH part N is file N+1 of .tpg, pages are: exterior (file 1), exterior copy, interior (file 2), extint (file 3),
    glass (file 4), ..., price (file 8). Pages of remaining files (shadow, cabrio, driver suit/head...) are
    taken from global game files, which are not part of the car"""
    res = {}
    if tpg is None:
        for fsh_idx in fsh_indices:
            res[0 if fsh_idx == 0 else fsh_idx + 1] = fsh_idx
        if 0 in res:
            res[1] = res[0]
        return res
    for fsh_idx in fsh_indices:
        # a file without a page number (none, or no number) draws on no page
        page = tpg.getint(f'file{fsh_idx + 1}.details', 'tpage', fallback=None)
        if page is not None and page >= 1:
            res[page - 1] = fsh_idx
    for section in tpg.sections():
        match = re.fullmatch(r'tpage(\d+)\.details', section)
        source = tpg.getint(section, 'sourcetpage', fallback=None) if match else None
        if source is not None:
            source_page = source - 1
            if source_page in res:
                res[int(match.group(1)) - 1] = res[source_page]
    return res


def _find_sibling_file(file_path: str, file_name: str) -> Optional[str]:
    return find_file_case_insensitive(path_join(os.path.dirname(file_path) or '.', file_name))


def _find_files_next_to(file_path: str, pattern: str) -> List[str]:
    """The files next to `file_path` matching `pattern` (wildcards in the name, any letter case)"""
    from library.utils.file_utils import find_files_case_insensitive

    return find_files_case_insensitive([path_join(os.path.dirname(file_path) or '.', pattern)])


def _point_list(p: dict) -> List[float]:
    return [p['x'], p['y'], p['z']]


def crp_mesh_material(name: str) -> Optional[int]:
    """The `tm` material of a CRP mesh built a sub-mesh per material (`_build_article_meshes` with `split_materials`:
    "..._ai<frame>_m<material>[_<texture>]"), None for another name"""
    match = re.search(r'_ai\d+_m(\d+)(?:_|$)', name)
    return int(match.group(1)) if match else None


def _crp_texture_tag(value: int) -> str:
    return value.to_bytes(4, 'little').decode('latin-1')


def _is_nfs5_track(id: str) -> bool:
    from library import require_resource

    (_, _, data), _ = require_resource(id)
    return isinstance(data, dict) and data.get('resource_id') == 'karT'


def is_nfs5_front_end_model(id: Optional[str]) -> bool:
    """Whether a CRP is a model of the front end's 3D rooms, `FEData/Models/*.crp` (the dealerships, factory, garage,
    victory room, track and its wall): Porsche.exe loads these through the car model code from the front end's models
    folder (FUN_004d1160 kind 2, the path global 0x65b34c; the cars, kind 0, from CarModel, 0x65b300) with every light
    on (R3DCar_SetLightOn for lights 0..19), no paint colours (-1) and stripe package 0"""
    if not id:
        return False
    folder = os.path.dirname(id_to_path(id))
    return (
        os.path.basename(folder).lower() == 'models' and os.path.basename(os.path.dirname(folder)).lower() == 'fedata'
    )


def _is_nfs5_model(id: str) -> bool:
    """A CRP drawn by the car model code: a car or a front-end model"""
    return not _is_nfs5_track(id)


def _is_nfs5_car(id: str) -> bool:
    return _is_nfs5_model(id) and not is_nfs5_front_end_model(id)


def _game_file_above(*relative: str):
    """A `LinkedFile.find` of the file `relative` (any case) in a folder above the one of the resource's file, up to
    4 levels: NFS3 `GameData/Render/Pc/SFX.FSH` from `GameData/CarModel/<car>/car.viv` (the pursuit cars'
    `CarModel/Traffic/PURSUIT/<n>/car.viv`), NFS4 `Data/GameArt/SFX.FSH` from `Data/Cars/<car>/car.viv`"""

    def find(id: str) -> Optional[str]:
        folder = os.path.dirname(id_to_path(id))
        for _ in range(4):
            folder = os.path.dirname(folder)
            found = find_file_case_insensitive(os.path.join(folder, *relative))
            if found:
                return found
        return None

    return find


def _crp_sibling(file_name: str):
    """A `LinkedFile.find` of the file `file_name` next to the CRP"""
    return lambda id: _find_sibling_file(id_to_path(id), file_name)


NFS5_CAR_TEXTURE_PAGES = LinkedFile(
    'nfs5_car_texture_pages',
    'Texture pages',
    "`<car>.tpg` next to the CRP (a front-end model's too): the images of the car's FSH parts and of the global files "
    'each texture page of a race gets, the body styles (without it: the layout every NFS5 car shares, every image)',
    lambda id: _find_sibling_file(id_to_path(id), os.path.splitext(os.path.basename(id_to_path(id)))[0] + '.tpg'),
    applies=_is_nfs5_model,
    formats=('Nfs5TexturePages',),
)
NFS5_CAR_STRIPE_PACKAGES = LinkedFile(
    'nfs5_car_stripe_packages',
    'Stripe packages',
    '`packages.ini` next to the CRP: the paint bands of each stripe package (`nfs5Car` of the export)',
    _crp_sibling('packages.ini'),
    applies=_is_nfs5_car,
    formats=('Nfs5StripePackages',),
)
# by `NFS5_CAR_GLOBAL_FILES` index
NFS5_CAR_GLOBAL_TEXTURES = [
    LinkedFile(
        f'nfs5_car_global_{os.path.splitext(name)[0]}',
        name,
        f'`{name}` next to the CRP: the global file {i + 1} of the `.tpg` (`global={i + 1}`), drawn on the texture '
        f'pages naming it',
        _crp_sibling(name),
        applies=_is_nfs5_car,
        formats=SHPI_IMAGES,
    )
    for i, name in enumerate(NFS5_CAR_GLOBAL_FILES)
]
NFS5_CAR_SPECULAR_TEXTURES = LinkedFile(
    'nfs5_car_specular_textures',
    'Specular textures',
    '`carcmn.fsh` next to the CRP: the specular textures of the race and front end (`assets/specular/`)',
    _crp_sibling('carcmn.fsh'),
    applies=_is_nfs5_car,
    formats=SHPI_IMAGES,
)
NFS5_GLARE_TEXTURES_FILE = LinkedFile(
    'nfs5_glare_textures',
    'Glare textures',
    "The game's `GameData/Render/common.fsh`: the images Porsche.exe draws the light glares of the cars with "
    '(`CARG`, `SPIK`, `GLNT`, `FEGL`, exported as `assets/glare/<name>.png`) and the flares of the track lights '
    'with (`GLAR`, `SPIK`, `BLUR`, the images `flare.dat` names, as `flares/<name>.png`)',
    _game_file_above('GameData', 'Render', 'common.fsh'),
    formats=SHPI_IMAGES,
)


def _nfs5_track_texture_files(id: str) -> List[str]:
    """The FSH files the track CRP names (its `TextPart2` parts) next to it"""
    from library import require_resource

    (_, block, data), _ = require_resource(id)
    text_choice_index = block.field_blocks_map['common_parts'].child.get_choice_index_by_class_name('TextPart2')
    names = [x['data']['data'] for x in data['common_parts'] if x['choice_index'] == text_choice_index]
    return [_find_sibling_file(id_to_path(id), name) for name in names]


NFS5_TRACK_TEXTURES = LinkedFile(
    'nfs5_track_textures',
    'Textures',
    'The FSH the track CRP names, next to it (`<track>.fsh`): the images of its materials',
    _nfs5_track_texture_files,
    applies=_is_nfs5_track,
    offer=lambda id: _find_files_next_to(id_to_path(id), '*.fsh'),
    formats=SHPI_IMAGES,
)


def nfs5_track_texture_paths(id: str) -> List[str]:
    """Every FSH a track CRP names (`NFS5_TRACK_TEXTURES`: its textures may be in several), the one picked in the GUI
    in place of the first"""
    paths = NFS5_TRACK_TEXTURES.candidates(id)
    if NFS5_TRACK_TEXTURES.picked(id) is not None:
        paths = [NFS5_TRACK_TEXTURES.path(id), *paths[1:]]
    return [x for x in paths if x]


NFS5_TRACK_COLLISION_FOLDER = LinkedFile(
    'nfs5_track_collision_folder',
    'Collision files',
    "The folder with `animdefs.txt`, `<track>.edg` and the track's `.scn` files, the CRP's own: the collision worlds "
    'of `collision.json` (the export only, the viewer does not draw them) and the race objects of their scenes (the '
    'finish banners, drawn by the viewer too)',
    lambda id: os.path.dirname(id_to_path(id)) or '.',
    folder=True,
    applies=_is_nfs5_track,
)


def _nfs5_track_name(id: str) -> str:
    """The track's name: its CRP's file name without the extension (`monaco1`)"""
    return os.path.splitext(os.path.basename(id_to_path(id)))[0]


NFS5_TRACK_WALL_EDGES = LinkedFile(
    'nfs5_track_wall_edges',
    'Wall edges',
    "`<track>.edg` of the collision files folder: the walls of the track's collision (`Nfs5WallEdges`). The track "
    "editor's terrain and prop moves move the edges at the vertices they move along",
    lambda id: find_file_case_insensitive(
        path_join(NFS5_TRACK_COLLISION_FOLDER.path(id) or '.', _nfs5_track_name(id) + '.edg')
    ),
    applies=_is_nfs5_track,
    formats=('Nfs5WallEdges',),
)


NFS5_TRACK_JUNCTIONS = LinkedFile(
    'nfs5_track_junctions',
    'Junction weights',
    "`<track>.jnc` next to the track CRP: the weights of the road's junctions (`Nfs5Junctions`), which Porsche.exe "
    'reads only when it has a record per junction the road spline makes. The track viewer\'s "Game data" counts its '
    'records',
    lambda id: find_file_case_insensitive(
        path_join(os.path.dirname(id_to_path(id)) or '.', _nfs5_track_name(id) + '.jnc')
    ),
    applies=_is_nfs5_track,
    formats=('Nfs5Junctions',),
)


def _nfs5_racing_line_file(reverse: int):
    def find(id: str) -> Optional[str]:
        folder = os.path.dirname(id_to_path(id)) or '.'
        return find_file_case_insensitive(path_join(folder, 'racer', 'work', f'{_nfs5_track_name(id)}{reverse}.lsp'))

    return find


NFS5_TRACK_RACING_LINE = LinkedFile(
    'nfs5_track_racing_line',
    'Racing line',
    "`racer/work/<track>0.lsp` next to the track: the AI racers' line of a forward race (the track editor's \"AI "
    'line", `ai_line.json`)',
    _nfs5_racing_line_file(0),
    applies=_is_nfs5_track,
    formats=('Nfs5AiRacingLine',),
)
NFS5_TRACK_RACING_LINE_REVERSE = LinkedFile(
    'nfs5_track_racing_line_reverse',
    'Racing line (reversed)',
    "`racer/work/<track>1.lsp` next to the track: the AI racers' line of a reversed race (the track editor's \"AI "
    'line (reversed)", `ai_line_reverse.json`)',
    _nfs5_racing_line_file(1),
    applies=_is_nfs5_track,
    formats=('Nfs5AiRacingLine',),
)
NFS5_TRACK_AUDIO_SCENE = LinkedFile(
    'nfs5_track_audio_scene',
    'Audio scene',
    "The track's scene file of sound sources next to it, `<track>_audio.scn` (`<track>_aud.scn` of industrial; any "
    "case): the sound sources of the chunks' dummies and of the track editor",
    lambda id: [
        _find_sibling_file(id_to_path(id), f'{_nfs5_track_name(id)}{suffix}.scn') for suffix in ('_audio', '_aud')
    ],
    applies=_is_nfs5_track,
    offer=lambda id: _find_files_next_to(id_to_path(id), f'{_nfs5_track_name(id)}*.scn'),
    formats=('Nfs5TrackScene',),
)


NFS5_TRACK_START_SCENE = LinkedFile(
    'nfs5_track_start_scene',
    'Start scene',
    "The track's start file next to it, `<track>_fstart.scn` (any case): its trigger lines (the start and the finish) "
    'of the track editor; a reversed race reads `<track>_bstart.scn`, picked here',
    lambda id: _find_sibling_file(id_to_path(id), f'{_nfs5_track_name(id)}_fstart.scn'),
    applies=_is_nfs5_track,
    optional=True,
    offer=lambda id: _find_files_next_to(id_to_path(id), f'{_nfs5_track_name(id)}*.scn'),
    formats=('Nfs5TrackScene',),
)

NFS5_TRACK_CAMERAS_SCENE = LinkedFile(
    'nfs5_track_cameras_scene',
    'Cameras scene',
    "The track's cameras file next to it, `<track>_cameras.scn` (any case): the trackside cameras of the track editor",
    lambda id: _find_sibling_file(id_to_path(id), f'{_nfs5_track_name(id)}_cameras.scn'),
    applies=_is_nfs5_track,
    optional=True,
    offer=lambda id: _find_files_next_to(id_to_path(id), f'{_nfs5_track_name(id)}*.scn'),
    formats=('Nfs5TrackScene',),
)

NFS5_TRACK_FLARES = LinkedFile(
    'nfs5_track_flares',
    'Light flares',
    "The game's `GameData/Render/flare.dat` (`Nfs5Flares`): the flares Porsche.exe draws the track's lights with "
    '(0x451940), by the tag of each light; exported as `flares.json`',
    _game_file_above('GameData', 'Render', 'flare.dat'),
    applies=_is_nfs5_track,
    formats=('Nfs5Flares',),
)

NFS5_TRACK_SKY = LinkedFile(
    'nfs5_track_sky',
    'Sky',
    "The track's sky settings `Sky/<track>.bin` next to it (`Nfs5SkyBin`, by the track's name, any case): the fog keys "
    'of the road slices (`track_shading.json` `fog`) and, with the `.fsh` and `.txt` of its name next to it, the sky '
    'the track viewer draws around the camera (`sky/spherical.png`)',
    lambda id: find_file_case_insensitive(
        path_join(os.path.dirname(id_to_path(id)) or '.', 'Sky', f'{_nfs5_track_name(id)}.bin')
    ),
    applies=_is_nfs5_track,
    offer=lambda id: find_files_case_insensitive([path_join(os.path.dirname(id_to_path(id)) or '.', 'Sky', '*.bin')]),
    formats=('Nfs5SkyBin',),
)


def nfs5_track_flares_json(flares: List[dict], tags) -> dict:
    """The flares of `flare.dat` (`Nfs5Flares` records) of the tags `tags` as the track viewer draws them (nfs-three-lib
    `nfs5-track-flares.ts`): per tag `flags`, `phase`, `on_ticks`, `off_ticks` and its drawn `layers` (`image` of
    `common.fsh`, `color` [r, g, b, a] 0..1, `size` the square's side in metres)"""
    out = {}
    wanted = set(tags)
    for flare in flares:
        tag = flare['tag'][::-1]
        if tag not in wanted or tag in out:
            continue
        out[tag] = {
            'flags': flare['flags'],
            'phase': flare['phase'],
            'on_ticks': flare['on_ticks'],
            'off_ticks': flare['off_ticks'],
            'layers': [
                {
                    'image': texture[::-1],
                    'color': [((color >> s) & 255) / 255 for s in (16, 8, 0, 24)],
                    'size': round(size * 0.1, 4),
                }
                for texture, color, size in zip(flare['textures'], flare['colors'], flare['sizes'])
                if texture[::-1] != 'null'
            ],
        }
    return out


NFS5_TRACK_SOUNDS = LinkedFile(
    'nfs5_track_sounds',
    'Track sounds',
    '`GameData/Sounds/track.viv`: the sound banks of the sound sources (Porsche.exe 0x4affd0: a bank is the number '
    'its name ends with, `crows1_006.bnk` the sound 6), played by the track editor',
    lambda id: find_file_case_insensitive(
        path_join(os.path.dirname(os.path.dirname(id_to_path(id))) or '.', 'Sounds', 'track.viv')
    ),
    applies=_is_nfs5_track,
    optional=True,
    formats=('BigfBlock',),
)


def nfs5_track_sound_banks(names: List[str]) -> Dict[int, int]:
    """The track sound table of Porsche.exe 0x4affd0 from the item names of `track.viv`: sound -> the index of its bank,
    a bank's sound `atoi` of its name's last 7 characters (`299.bnk`), a later bank of a sound replacing an earlier one,
    sounds 0..999"""
    table = {}
    for index, name in enumerate(names):
        match = re.match(r'\s*([+-]?\d+)', name[-7:] if len(name) >= 7 else name)
        sound = int(match.group(1)) if match else 0
        if 0 <= sound < 1000:
            table[sound] = index
    return table


class CrpGeometrySerializer(BaseFileSerializer):
    # a car's or front-end model's export imports back (`deserialize`): the GUI's export has the OBJ
    ui = UiSerialization(
        '3D files directory', is_directory=True, reversible=True, settings_patch={'geometry__save_obj': True}
    )
    linked_files = [
        NFS5_CAR_TEXTURE_PAGES,
        NFS5_CAR_STRIPE_PACKAGES,
        *NFS5_CAR_GLOBAL_TEXTURES,
        NFS5_CAR_SPECULAR_TEXTURES,
        NFS5_GLARE_TEXTURES_FILE,
        NFS5_TRACK_TEXTURES,
        NFS5_TRACK_COLLISION_FOLDER,
        NFS5_TRACK_WALL_EDGES,
        NFS5_TRACK_JUNCTIONS,
        NFS5_TRACK_RACING_LINE,
        NFS5_TRACK_RACING_LINE_REVERSE,
        NFS5_TRACK_AUDIO_SCENE,
        NFS5_TRACK_START_SCENE,
        NFS5_TRACK_CAMERAS_SCENE,
        NFS5_TRACK_SOUNDS,
        NFS5_TRACK_SKY,
    ]

    def __init__(self):
        super().__init__(is_dir=True)

    def deserialize(self, file_paths: List[str], id=None, block=None, **kwargs) -> dict:
        """The folder of a car's or front-end model's export, edited, into the CRP loaded under `id`
        (serializers/misc/nfs5_car_import.py): only what differs from the export as made now changes. The other files
        it changes (the game's FSH files, the .tpg, packages.ini) are left in `deserialize_related` ({id: data}), the
        summary in `deserialize_report`"""
        from serializers.misc.nfs5_car_import import import_nfs5_model

        data, self.deserialize_related, self.deserialize_report = import_nfs5_model(self, file_paths, id, block)
        return data

    @staticmethod
    def _read_ini(linked: LinkedFile, id) -> Optional[IniLookup]:
        """A linked `.tpg` or `packages.ini` as Porsche.exe reads its keys (`parse_porsche_ini`), the file as it is in
        its tab (its unsaved changes too); None without one, or when it is no INI file the loader reads"""
        path = linked.path(id)
        if not path:
            return None
        try:
            (_, block, data), _ = require_resource(path_to_name(path))
        except Exception:
            traceback.print_exc()
            return None
        if not isinstance(block, IniFile) or not data:
            return None
        return IniLookup(parse_porsche_ini(block.render(data)[0]))

    def _car_files(self, id) -> Tuple[Optional[IniLookup], Optional[IniLookup]]:
        """The car's `.tpg` (`NFS5_CAR_TEXTURE_PAGES`) and the game's `packages.ini` (`NFS5_CAR_STRIPE_PACKAGES`)"""
        if not id:
            return None, None
        return self._read_ini(NFS5_CAR_TEXTURE_PAGES, id), self._read_ini(NFS5_CAR_STRIPE_PACKAGES, id)

    def _load_car_textures(
        self, data, path, id, block, tpg: Optional[IniLookup]
    ) -> Tuple[Dict[int, Tuple[list, Optional[int], Optional[int]]], Optional[dict]]:
        """Exports textures from FSH parts and prepares texture pages. Returns texture page index ->
        (images with positions, page width, page height), and `nfs5Car.pageLayers` (None without the `.tpg`). The
        images are in drawing order (`compose_texture_page`: the first one wins): with the car's `.tpg` the pages a race
        draws for the first body style (Porsche.exe R3DObject_BuildTexturePages 0x442790, R3DCar_DrawFileImages
        0x443f60: each image of the page's file in file order, a later one over an earlier one, each passing its
        `nfs5_image_rule` by `nfs5_race_slots` (driver 0, the roof up) on a day track; `mirror=1` a second copy at the
        mirror offset; `global=k` files from the game's CarModel folder); without it the layout all NFS5 cars share,
        every image. The paint is not applied: the band codes stay in the alpha.
        `pageLayers` (`_write_page_layers`): every image of each page with its rule, for a viewer drawing another
        style, driver or parts, the showroom's or a night track's images.
        `self.page_sources` (the import's: a texel of a page goes to the image drawn there): page index -> (file, item
        index in the file's SHPI, x, y, width, height) of each image drawn on it, the first one wins; the file is
        ('fsh', FSH part idx) or ('global', k)"""
        from library.loader import path_to_name
        from serializers import ShpiArchiveSerializer, ImageSerializer

        misc_choice = block.field_blocks_map['common_parts'].child
        fsh_choice_index = misc_choice.get_choice_index_by_class_name('FSHPart')
        shpi_block = ShpiBlock()
        # FSH part index -> (alias, image, x, y, (file, item index)) of every image, in file order
        fsh_images = {}
        for i, x in enumerate(data['common_parts']):
            if x['choice_index'] != fsh_choice_index:
                continue
            fsh_part = x['data']
            assert fsh_part['num_data'] == 1
            fsh_data = fsh_part['data'][0]
            fsh_data_id = join_id(id, 'common_parts', str(i), 'data', 'data', '0')
            textures_path = path_join(path, f'{NFS5_MODEL_TEXTURES_FOLDER}/{fsh_part["idx"]}/')
            exported_files = set(ShpiArchiveSerializer().serialize(fsh_data, textures_path, fsh_data_id, shpi_block))
            aliases = [child['alias'] for child in fsh_data['children']]
            images = []
            for item_index, child, item_block, _ in shpi_block.items(fsh_data, EacImage):
                # reuse the image, exported by archive serializer, if its file name is unambiguous
                png_path = escape_chars(path_join(textures_path, child['alias'].replace('/', '_'))) + '.png'
                try:
                    if png_path in exported_files and aliases.count(child['alias']) == 1:
                        with Image.open(png_path) as png:
                            image = png.convert('RGBA')
                    else:
                        image = ImageSerializer().to_image(
                            child['item']['data'],
                            item_block,
                            join_id(fsh_data_id, 'children', child['alias'], 'item', 'data'),
                        )
                except Exception:
                    # the page is composed without images which cannot be converted
                    traceback.print_exc()
                    continue
                images.append(
                    (
                        child['alias'],
                        image,
                        *crp_image_atlas_position(child['item']['data']),
                        (('fsh', fsh_part['idx']), item_index),
                    )
                )
            fsh_images[fsh_part['idx']] = images

        global_images = {}

        def file_images(file_index: int, details: dict) -> list:
            """(alias, image, x, y, source) of a file (0-based): its CRP FSH part or the global file of `global`"""
            if not details['global']:
                return fsh_images.get(file_index, [])
            k = details['global']
            if k not in global_images:
                global_images[k] = []
                fsh_path = NFS5_CAR_GLOBAL_TEXTURES[k - 1].path(id) if 0 < k <= len(NFS5_CAR_GLOBAL_TEXTURES) else None
                shpi = require_resource_as(path_to_name(fsh_path), ShpiBlock) if fsh_path else None
                if shpi is not None:
                    fsh_id, global_block, global_data = shpi
                    for item_index, child, item_block, _ in global_block.items(global_data, EacImage):
                        try:
                            image = ImageSerializer().to_image(
                                child['item']['data'],
                                item_block,
                                join_id(fsh_id, 'children', child['alias'], 'item', 'data'),
                            )
                        except Exception:
                            traceback.print_exc()
                            continue
                        global_images[k].append(
                            (
                                child['alias'],
                                image,
                                *crp_image_atlas_position(child['item']['data']),
                                (('global', k), item_index),
                            )
                        )
            return global_images[k]

        def page_layers(tpg) -> Dict[int, list]:
            """The images of each page in drawing order: (alias, image, x, y, rule, source)"""
            layers = {}
            for page, (file_index, details) in nfs5_page_files(tpg).items():
                drawn = []
                for alias, image, x, y, source in file_images(file_index, details):
                    rule = nfs5_image_rule(tpg, file_index + 1, alias)
                    drawn.append((alias, image, x, y, rule, source))
                    if details['mirror']:
                        offset = details['mirrorOffset']
                        drawn.append((alias, image, x + offset[0], y + offset[1], rule, source))
                layers[page] = drawn
            return layers

        self.page_sources = {}
        if tpg is not None:
            try:
                layers = page_layers(tpg)
                slots = nfs5_race_slots(tpg)
                pages = {}
                for page, drawn in layers.items():
                    section = f'tpage{page + 1}.details'
                    # the last image drawn wins: compose_texture_page keeps the first of overlapping ones
                    shown = [x for x in drawn if nfs5_image_rule_passes(x[4], slots)][::-1]
                    pages[page] = (
                        [(image, x, y) for _, image, x, y, _, _ in shown],
                        tpg.getint(section, 'width', fallback=0) or None,
                        tpg.getint(section, 'height', fallback=0) or None,
                    )
                    self.page_sources[page] = [
                        (*source, x, y, image.width, image.height) for _, image, x, y, _, source in shown
                    ]
                if pages:
                    return pages, self._write_page_layers(path, layers)
            except ValueError:
                # malformed .tpg: use the default layout
                traceback.print_exc()
                self.page_sources = {}
        pages = {}
        for page_idx, fsh_idx in crp_car_texture_page_sources(list(fsh_images.keys())).items():
            pages[page_idx] = ([(image, x, y) for _, image, x, y, _ in fsh_images[fsh_idx]], None, None)
            self.page_sources[page_idx] = [
                (*source, x, y, image.width, image.height) for _, image, x, y, source in fsh_images[fsh_idx]
            ]
        return pages, None

    @staticmethod
    def _write_page_layers(path: str, layers: Dict[int, list]) -> dict:
        """`nfs5Car.pageLayers` of the images of each texture page in drawing order, (alias, image, x, y, rule):
        `file` (`NFS5_PAGE_LAYERS_FILE`, relative to the export folder) holds every image once, RGBA, rows from the
        top, gzip-compressed (2 MB of a car's 450 KB: the driver's suit and head pages hold an image per driver);
        `images` their width, height and byte offset in the uncompressed data; `pages` page index -> the layers drawn onto it
        in order, a later one replacing the texels under it (`image`, `x`, `y` of its top left texel on the page,
        `alias`, `rule`: `nfs5_image_rule`, null: always drawn). Nfs5CarMeshController composes a page as
        R3DObject_BuildTexturePages 0x442790 does from its geometry configuration"""
        index_of = {}
        images = []
        pages = {}
        texels = bytearray()
        for page, drawn in sorted(layers.items()):
            entries = []
            for alias, image, x, y, rule, *_ in drawn:
                if id(image) not in index_of:
                    index_of[id(image)] = len(images)
                    images.append({'width': image.width, 'height': image.height, 'offset': len(texels)})
                    texels += image.convert('RGBA').tobytes()
                entries.append({'image': index_of[id(image)], 'x': x, 'y': y, 'alias': alias.rstrip(' '), 'rule': rule})
            pages[str(page)] = entries
        with open(path_join(path, NFS5_PAGE_LAYERS_FILE), 'wb') as file:
            # no time stamp: the same export gives the same bytes
            file.write(gzip.compress(bytes(texels), mtime=0))
        return {'file': NFS5_PAGE_LAYERS_FILE, 'images': images, 'pages': pages}

    def _load_track_textures(self, data, path, id, block, tags) -> Tuple[Dict[int, str], Dict[str, str]]:
        """Exports textures, referenced by materials, from the FSH files of the track CRP (`NFS5_TRACK_TEXTURES`).
        Returns material texture tag (as integer) -> name of exported texture, and name of exported texture -> its alpha
        mode"""
        from library.loader import path_to_name
        from serializers import ImageSerializer

        if not id:
            return {}, {}
        images = {}
        for fsh_path in nfs5_track_texture_paths(id):
            shpi = require_resource_as(path_to_name(fsh_path), ShpiBlock)
            if shpi is None:
                continue
            fsh_id, shpi_block, shpi_data = shpi
            for _, child, item_block, _ in shpi_block.items(shpi_data, EacImage):
                if child['alias'] not in images:
                    images[child['alias']] = (
                        child['item']['data'],
                        item_block,
                        join_id(fsh_id, 'children', child['alias'], 'item', 'data'),
                    )
        textures = {}
        alpha_modes = {}
        for tag in tags:
            alias = _crp_texture_tag(tag)
            if alias not in images:
                continue
            image_data, image_block, image_id = images[alias]
            try:
                image = ImageSerializer().to_png_image(image_data, image_block, image_id)
            except Exception:
                # meshes with a texture which cannot be converted stay untextured
                traceback.print_exc()
                continue
            name = re.sub(r'[^0-9A-Za-z_-]', '_', alias.strip()) or 'texture'
            while name in alpha_modes:
                name += '_'
            ImageSerializer.save_png(image, path_join(path, f'textures/{name}.png'))
            textures[tag] = name
            alpha_modes[name] = texture_alpha_mode(image)
        return textures, alpha_modes

    @staticmethod
    def _materials(data, block) -> Dict[int, dict]:
        """The materials (`tm` common parts) by index"""
        misc_choice = block.field_blocks_map['common_parts'].child
        material_choice_index = misc_choice.get_choice_index_by_class_name('MaterialPart')
        return {
            x['data']['idx']: x['data']['data']
            for x in data['common_parts']
            if x['choice_index'] == material_choice_index
        }

    @staticmethod
    def _chunk_material_texture(materials: Dict[int, dict]):
        """The texture of a material in the chunked track export: the FSH alias of the track's texture file (the track
        viewer exports the file and loads `<alias>.png`), no "_" in it: the viewer takes the material from the last
        "_"-separated part of a mesh name"""

        def material_texture(material_index):
            material = materials.get(material_index)
            if not material:
                return None
            return re.sub(r'[^0-9A-Za-z-]', '-', _crp_texture_tag(material['tex_page_index']).strip()) or None

        return material_texture

    def area_textures(self, data, block, id: str) -> Dict[str, Dict[int, str]]:
        """The images of a track's materials, for the track viewer's terrain polygon panel: 'material', `tm` index ->
        the image the chunks' meshes of the material load (`_chunk_material_texture`), the materials whose image is
        among the images of the texture archive the viewer exports (`NFS5_TRACK_TEXTURES`, the file names of
        `ShpiArchiveSerializer.export_file_names`); none for a car or front-end model"""
        from serializers.archives import ShpiArchiveSerializer

        if data.get('resource_id') != 'karT' or not id:
            return {}
        path = NFS5_TRACK_TEXTURES.path(id)
        shpi = require_resource_as(path_to_name(path), ShpiBlock) if path else None
        if shpi is None:
            return {'material': {}}
        _, shpi_block, shpi_data = shpi
        names = ShpiArchiveSerializer.export_file_names(ShpiArchiveSerializer.items(shpi_data, shpi_block), False)
        images = {
            names[i].lower(): names[i]
            for i, _, _, _ in shpi_block.items(shpi_data, EacImage)
            if names.get(i) is not None
        }
        materials = self._materials(data, block)
        material_texture = self._chunk_material_texture(materials)
        textures = {}
        for index in sorted(materials):
            name = images.get((material_texture(index) or '').lower())
            if name:
                textures[index] = name
        return {'material': textures}

    def serialize(self, data: dict, path: str, id=None, block=None, **kwargs) -> List[str]:
        super().serialize(data, path)
        # a track's textures in `textures/`, a car's or front-end model's in `assets/`
        textures_folder = 'textures' if data['resource_id'] == 'karT' else NFS5_MODEL_TEXTURES_FOLDER
        os.makedirs(path_join(path, textures_folder), exist_ok=True)

        materials = self._materials(data, block)
        if data['resource_id'] == 'karT' and self.settings.maps__save_as_chunked:
            return self._serialize_track_chunks(data, path, block, self._chunk_material_texture(materials), file_id=id)

        if data['resource_id'] == 'karT':
            textures, alpha_modes = self._load_track_textures(
                data, path, id, block, {m['tex_page_index'] for m in materials.values()}
            )

            def material_texture(material_index):
                material = materials.get(material_index)
                return textures.get(material['tex_page_index']) if material else None

        else:
            tpg, packages = self._car_files(id)
            pages, page_layers = self._load_car_textures(data, path, id, block, tpg)
            textures = {}
            alpha_modes = {}

            def material_texture(material_index):
                material = materials.get(material_index)
                if not material or material['tex_page_index'] not in pages:
                    return None
                page_idx = material['tex_page_index']
                # alpha channel of car textures means transparency only for wheels and windows. For other
                # materials it is the paint band (Porsche.exe 0x444130), data for a shader: "opaque"
                desc = material['desc'].split('\x00')[0]
                keep_alpha = any(x in desc for x in ('Wheel', 'Window'))
                name = f'page_{page_idx}' + ('_alpha' if keep_alpha else '')
                if (page_idx, keep_alpha) not in textures:
                    images, width, height = pages[page_idx]
                    page = compose_texture_page(images, width, height)
                    page.save(path_join(path, f'{textures_folder}/{name}.png'))
                    textures[(page_idx, keep_alpha)] = name
                    alpha_modes[name] = texture_alpha_mode(page) if keep_alpha else 'opaque'
                if 'Window' in desc:
                    # glass is translucent, even when it takes a small part of the page
                    alpha_modes[name] = 'blend'
                return name

        # the texture of every material the meshes use (`nfs5MaterialTextures`)
        material_textures = {}

        def used_material_texture(material_index):
            material_textures[material_index] = material_texture(material_index)
            return material_textures[material_index]

        scene = Scene()
        scene.name = 'body'
        scene.obj_name = 'geometry'
        scene.sub_meshes = []
        scene.mtl_texture_path_func = lambda name: f'{textures_folder}/{name}.png'
        is_track = data['resource_id'] == 'karT'
        meshes = list(
            self._build_article_meshes(
                data, block, used_material_texture, article_index_in_names=True, car=not is_track
            )
        )
        if kwargs.get('built_meshes') is not None:
            # the import (serializers/misc/nfs5_car_import.py) compares the meshes as this export makes them, in its
            # axes (the morph targets and zones `_add_car_model_data` adds left aside)
            kwargs['built_meshes'].extend(meshes)
        for _, _, part_info, sub_mesh, _, _ in meshes:
            # a track's lower levels of detail only with maps__save_all_lods (mesh names have "_LOD<level>_")
            if is_track and part_info['lod'] != 0 and not self.settings.maps__save_all_lods:
                continue
            # a track's animated articles (people, signs...) have a vertex part per frame: the first one only, as in
            # the track viewer's chunks
            if is_track and part_info['animation_index'] != 0:
                continue
            scene.sub_meshes.append(sub_mesh)
        if not is_track:
            self._add_car_model_data(scene, data, block, meshes, tpg, packages, page_layers)
            # the front end's models have no reflection layers
            if not is_nfs5_front_end_model(id):
                self._export_car_specular_textures(scene, path, id)
            self._export_glare_textures(scene, path, id)
        for sub_mesh in scene.sub_meshes:
            sub_mesh.change_axes(new_y='z', new_z='y')
        # the GUI's polygon properties: the `tm` material index -> the texture of the textures folder its triangles get, null
        # for none
        scene.extras['nfs5MaterialTextures'] = {str(k): v for k, v in sorted(material_textures.items())}

        scene.mtl_texture_names = sorted({m.texture_id for m in scene.sub_meshes if m.texture_id != 'untextured'})
        scene.mtl_texture_alpha_modes = alpha_modes
        if not is_track and not is_nfs5_front_end_model(id):
            # as nfs-web draws NFS5 cars: unlit, textures filtered with mipmaps
            scene.unlit = True
            scene.texture_filter = 'linear_mipmap'
        return export_scenes([scene], path, self.settings)

    def _add_car_model_data(self, scene: Scene, data, block, meshes, tpg, packages, page_layers=None):
        """What a viewer needs to draw a car as Porsche.exe does (nfs-three-lib `Nfs5CarMeshController`):
        - `nfs5Car` (`.meta` and the OBJ's `_extra.json`): `nfs5_car_model_info`, the articles by index (mesh names
          carry it: "<article>_a<index>_LOD<lod>_ai<frame>...").
        - On the meshes of the first animation frame without damage (GLB): the morph target "damaged" (the offsets of
          the damaged `vt` part, the "_damaged" copy minus the mesh), "frame<n>" (animation frame n minus frame 0),
          and the vertex attribute `_NFS5_DAMAGE_ZONE` (the vertex's `zd` zone, 255 none; three.js
          `_nfs5_damage_zone` x 255). The OBJ has the copies; its zones are `nfs5DamageZones` (mesh name -> zone per
          face corner, in file order, as three.js OBJLoader makes its vertices).
        - `nfs5Car.materials`: the `tm` materials with their reflection layers (`nfs5_car_material`); the meshes'
          `_NFS5_MATERIAL` (`_build_article_meshes`), in the OBJ `nfs5Materials` (mesh name -> material per face
          corner, as `nfs5DamageZones`).
        - `nfs5Car.pageLayers` (`_write_page_layers`)."""
        choice = block.field_blocks_map['parts'].child
        names = {i: b.__class__.__name__ for i, b in enumerate(choice.possible_blocks)}
        articles = []
        zones_of = {}
        for i, article in enumerate(data['articles']):
            parts = [(names[x['choice_index']], x['data']) for x in article['parts']]
            name = next((d['data'] for n, d in parts if n == 'TextPart4' and d['identifier'] == 'emaN'), f'article_{i}')
            articles.append(nfs5_car_article_info(i, name, parts))
            for n, d in parts:
                if n == 'CrpDamageZonesPart':
                    zones_of[(i, d['idx'])] = nfs5_damage_zones(d['data'])
        materials = self._car_materials(data, block)
        try:
            info = nfs5_car_model_info(articles, tpg, packages, materials, page_layers)
        except ValueError:
            # malformed .tpg or packages.ini
            traceback.print_exc()
            info = nfs5_car_model_info(articles, None, None, materials)
        scene.meta_extras['nfs5Car'] = scene.extras['nfs5Car'] = info
        obj_materials = {}
        for _, _, _, sub_mesh, _, _ in meshes:
            corner_materials = sub_mesh.vertex_byte_attributes.get('_NFS5_MATERIAL')
            if corner_materials and len(corner_materials) == len(sub_mesh.vertices):
                obj_materials[sub_mesh.name] = [
                    corner_materials[v][0] for polygon in sub_mesh.polygons for v in polygon
                ]
        if obj_materials:
            scene.extras['nfs5Materials'] = obj_materials

        # sub-meshes by article, level, texture: frame -> undamaged, damaged
        groups = defaultdict(dict)
        for i, _, part_info, sub_mesh, sources, _ in meshes:
            key = (i, part_info['lod'], sub_mesh.texture_id)
            groups[key][(part_info['animation_index'], part_info['damage'])] = (sub_mesh, sources)
        obj_zones = {}
        for (i, lod, _), variants in groups.items():
            if (0, 0) not in variants:
                continue
            base, sources = variants[(0, 0)]

            def delta(other):
                return [[o[k] - b[k] for k in range(3)] for o, b in zip(other.vertices, base.vertices)]

            for (frame, damage), (other, _) in sorted(variants.items()):
                if (frame, damage) == (0, 0) or len(other.vertices) != len(base.vertices):
                    continue
                if frame == 0 and damage == 8:
                    base.morph_targets['damaged'] = delta(other)
                elif damage == 0:
                    base.morph_targets[f'frame{frame}'] = delta(other)
            # the `zd` part of the level's `vt` part (index = the level for the first frame)
            zones = zones_of.get((i, lod))
            if zones:
                vertex_zones = [zones.get(v, 255) for v in sources]
                base.vertex_byte_attributes['_NFS5_DAMAGE_ZONE'] = [[z] for z in vertex_zones]
                corner_zones = [vertex_zones[v] for polygon in base.polygons for v in polygon]
                obj_zones[base.name] = corner_zones
                damaged = variants.get((0, 8))
                if damaged:
                    obj_zones[damaged[0].name] = corner_zones
        if obj_zones:
            scene.extras['nfs5DamageZones'] = obj_zones

    @staticmethod
    def _car_materials(data, block) -> List[dict]:
        """`nfs5Car.materials`: every `tm` material (`nfs5_car_material`) by the CRP's render methods (`htMR`)"""
        misc_choice = block.field_blocks_map['common_parts'].child
        material_block = misc_choice.possible_blocks[misc_choice.get_choice_index_by_class_name('MaterialPart')]
        methods = nfs5_render_methods(data['common_parts'])
        materials = []
        for part in data['common_parts']:
            part_data = part['data']
            if part_data.get('identifier') != 'tm':
                continue
            raw = material_block.field_blocks_map['data'].pack(part_data['data'])
            try:
                materials.append(nfs5_car_material(part_data['idx'], raw, methods))
            except struct.error:
                traceback.print_exc()
        return sorted(materials, key=lambda m: m['index'])

    def _export_car_specular_textures(self, scene: Scene, path: str, id: Optional[str]):
        """The specular textures of the game's `carcmn.fsh` next to the car (`NFS5_CAR_SPECULAR_TEXTURES`; Porsche.exe
        0x441a10: `NFS5_SPECULAR_TEXTURES`) as `assets/specular/<alias>.png`, listed in the OBJ's `_extra.json` as
        `nfs5SpecularTextures` ({"race": [3 paths], "frontEnd": [3 paths]}, relative to the export folder, null for a
        missing image): for viewers of the car alone (TailsLab's preview); a game loads the shared file once"""
        from library.loader import path_to_name
        from serializers import ImageSerializer

        fsh_path = NFS5_CAR_SPECULAR_TEXTURES.path(id)
        shpi = require_resource_as(path_to_name(fsh_path), ShpiBlock) if fsh_path else None
        written = {}
        wanted = {alias for names in NFS5_SPECULAR_TEXTURES.values() for alias in names}
        for alias, item in fsh_images_by_alias(shpi, wanted).items():
            image = fsh_image(item)
            if image is None:
                continue
            relative = f'{NFS5_MODEL_TEXTURES_FOLDER}/specular/{alias.strip() or "_"}.png'
            os.makedirs(path_join(path, NFS5_MODEL_TEXTURES_FOLDER, 'specular'), exist_ok=True)
            ImageSerializer.save_png(image, path_join(path, relative))
            written[alias] = relative
        if written:
            scene.extras['nfs5SpecularTextures'] = {
                kind: [written.get(alias) for alias in names] for kind, names in NFS5_SPECULAR_TEXTURES.items()
            }

    # change it when `sky/spherical.png` changes for the same sky files, so that the GUI's is written again
    TRACK_SKY_EXPORT_VERSION = 1

    @staticmethod
    def track_materials_shading(data, block) -> Dict[str, dict]:
        """How Porsche.exe draws the triangles of each track material: `tm` index (text) ->
        `nfs5_track_material_shading` of the material's bytes by its render method (the `htMR` part its `desc` names);
        a material it fails to read is left out (its error printed)"""
        misc_choice = block.field_blocks_map['common_parts'].child
        material_block = misc_choice.possible_blocks[misc_choice.get_choice_index_by_class_name('MaterialPart')]
        methods = nfs5_render_methods(data['common_parts'])
        blocks = {}
        materials = {}
        for part in data['common_parts']:
            part_data = part['data']
            if not isinstance(part_data, dict):
                continue
            try:
                if part_data.get('identifier') == 'htMR':
                    raw = bytes(part_data['data'])
                    blocks.setdefault(raw[:16].split(b'\0')[0].decode('latin-1'), nfs5_render_method_blocks(raw))
                elif part_data.get('identifier') == 'tm':
                    raw = material_block.field_blocks_map['data'].pack(part_data['data'])
                    name = raw[0x10:0x20].split(b'\0')[0].decode('latin-1')
                    materials[str(part_data['idx'])] = (raw, name)
            except struct.error:
                traceback.print_exc()
        shading = {}
        for index, (raw, name) in materials.items():
            try:
                shading[index] = nfs5_track_material_shading(raw, methods.get(name), blocks.get(name, {}))
            except struct.error:
                traceback.print_exc()
        return shading

    def _write_track_shading(self, data, block, path: str, file_id: Optional[str]) -> List[str]:
        """ "track_shading.json" (`format_version` 1): what Porsche.exe draws a track's meshes with
        (serializers/misc/nfs5_track_shading.py; nfs-three-lib `nfs5-track-shading.ts`): `materials` (`tm` index ->
        `nfs5_track_material_shading`; a chunk's mesh names its material: `crp_mesh_material`), `slices` (the road
        spline's "DmiS" slice centres, CRP coordinates: the camera's fog is of the slice nearest to it), `fog` (the fog
        keys of the sky settings `NFS5_TRACK_SKY`, `nfs5_track_fog`; [] without them) and `sky` (null without the
        sky's files): `image` the sky "sky/spherical.png" (`_write_track_sky`) and what its fog is measured by: the
        dome (`dome_height` h, `dome_curvature` k, `dome_scale` s: y = s (h - k (x^2 + z^2)) around the eye) and the
        horizon band (`horizon_top`: its top above the eye on the cylinder of radius 400)"""
        import json

        from library.utils.nfs5_sky_to_spherical import read_nfs5_sky_settings

        shading = self.track_materials_shading(data, block)
        _, slices, _ = nfs5_track_spline(data)
        sky_path = NFS5_TRACK_SKY.path(file_id) if file_id else None
        settings = b''
        if sky_path:
            try:
                with open(sky_path, 'rb') as f:
                    settings = f.read()
            except OSError:
                traceback.print_exc()
        written = []
        sky = None
        image = self._write_track_sky(sky_path, path) if settings else None
        dome = read_nfs5_sky_settings(settings)
        if image and dome:
            written.append(image)
            sky = {
                'image': 'sky/spherical.png',
                'dome_height': dome.dome_height,
                'dome_curvature': dome.dome_curvature,
                'dome_scale': struct.unpack_from('<f', settings, 0xCE4)[0] if len(settings) >= 0xCE8 else 1.0,
                'horizon_top': dome.horizon_bottom + dome.horizon_height,
            }
        os.makedirs(path, exist_ok=True)
        shading_path = path_join(path, 'track_shading.json')
        with open(shading_path, 'w') as f:
            json.dump(
                {
                    'format_version': 1,
                    'materials': shading,
                    'slices': [[round(s['position'][a], 2) for a in 'xyz'] for s in slices],
                    'fog': nfs5_track_fog(settings),
                    'sky': sky,
                },
                f,
            )
        return [shading_path, *written]

    def _write_track_sky(self, sky_path: str, path: str) -> Optional[str]:
        """ "sky/spherical.png": the sky of the track's sky settings `sky_path` with the `.fsh` and `.txt` of its name
        next to it (`serialize_nfs5_sky`), None without them or when it can't be made (an optional file: its error
        printed). Written again when one of the three changed (`sky/sky_state.json`)"""
        import json

        from library.utils.nfs5_sky_to_spherical import serialize_nfs5_sky
        from serializers.archives import ShpiArchiveSerializer
        from serializers.common.chunk_export import fingerprint

        base = os.path.splitext(sky_path)[0]
        sources = [sky_path, find_file_case_insensitive(base + '.fsh'), find_file_case_insensitive(base + '.txt')]
        if not all(sources):
            return None
        out = path_join(path, 'sky')
        image_path = path_join(out, 'spherical.png')
        state_path = path_join(out, 'sky_state.json')
        try:
            key = fingerprint(
                self.TRACK_SKY_EXPORT_VERSION,
                [[os.path.basename(x), os.stat(x).st_mtime_ns, os.stat(x).st_size] for x in sources],
            )
        except OSError:
            return None
        try:
            with open(state_path) as f:
                if json.load(f).get('key') == key and os.path.isfile(image_path):
                    return image_path
        except OSError, ValueError:
            pass
        try:
            fsh = require_resource_as(path_to_name(sources[1]), ShpiBlock)
            if fsh is None:
                return None
            os.makedirs(out, exist_ok=True)
            fsh_id, fsh_block, fsh_data = fsh
            if image_path not in serialize_nfs5_sky(ShpiArchiveSerializer.items(fsh_data, fsh_block), out, fsh_id):
                return None
        except Exception:
            traceback.print_exc()
            return None
        with open(state_path, 'w') as f:
            json.dump({'key': key}, f)
        return image_path

    def _write_track_flares(self, data, path: str, file_id: Optional[str]) -> List[str]:
        """ "flares.json": the flares of `flare.dat` (`NFS5_TRACK_FLARES`) the track's lights name
        (`nfs5_track_flares_json`), and their images of `common.fsh` (`NFS5_GLARE_TEXTURES_FILE`) as
        "flares/<image>.png" (written when missing); nothing without `flare.dat` or with one that can't be read, no
        images with a `common.fsh` that can't be (optional files: their errors printed, the track exported)"""
        from library import require_resource
        from library.loader import path_to_name
        from resources.eac.maps.nfs5_spatial import nfs5_light_flare, nfs5_track_lights
        from serializers import ImageSerializer

        flares_path = NFS5_TRACK_FLARES.path(file_id) if file_id else None
        if not flares_path:
            return []
        try:
            (_, _, flares_data), _ = require_resource(path_to_name(flares_path))
        except Exception:
            traceback.print_exc()
            return []
        if not isinstance(flares_data, dict) or 'flares' not in flares_data:
            return []
        tags = {
            nfs5_light_flare(data['articles'][i]['parts'][j]['data']['data']) for i, j, _ in nfs5_track_lights(data)
        }
        flares = nfs5_track_flares_json(flares_data['flares'], tags)
        os.makedirs(path, exist_ok=True)
        json_path = path_join(path, 'flares.json')
        with open(json_path, 'w') as f:
            json.dump(flares, f)
        written = [json_path]
        images = {layer['image'] for flare in flares.values() for layer in flare['layers']}
        fsh_path = NFS5_GLARE_TEXTURES_FILE.path(file_id)
        try:
            shpi = require_resource_as(path_to_name(fsh_path), ShpiBlock) if fsh_path and images else None
        except Exception:
            traceback.print_exc()
            shpi = None
        for alias, item in fsh_images_by_alias(shpi, images).items():
            image_path = path_join(path, 'flares', f'{alias}.png')
            if not os.path.isfile(image_path):
                image = fsh_image(item)
                if image is None:
                    continue
                os.makedirs(os.path.dirname(image_path), exist_ok=True)
                ImageSerializer.save_png(image, image_path)
            written.append(image_path)
        return written

    def _export_glare_textures(self, scene: Scene, path: str, id: Optional[str]):
        """The glare textures of the game's `GameData/Render/common.fsh` (`NFS5_GLARE_TEXTURES_FILE`,
        `NFS5_GLARE_TEXTURES`) as `assets/glare/<name>.png`, listed in the OBJ's `_extra.json` as
        `nfs5GlareTextures` (name -> path relative to the export folder): for viewers of the model alone (TailsLab's
        preview); a game loads the shared file once"""
        from library.loader import path_to_name
        from serializers import ImageSerializer

        fsh_path = NFS5_GLARE_TEXTURES_FILE.path(id) if id else None
        shpi = require_resource_as(path_to_name(fsh_path), ShpiBlock) if fsh_path else None
        written = {}
        for alias, item in fsh_images_by_alias(shpi, NFS5_GLARE_TEXTURES).items():
            image = fsh_image(item)
            if image is None:
                continue
            relative = f'{NFS5_MODEL_TEXTURES_FOLDER}/glare/{alias}.png'
            os.makedirs(path_join(path, NFS5_MODEL_TEXTURES_FOLDER, 'glare'), exist_ok=True)
            ImageSerializer.save_png(image, path_join(path, relative))
            written[alias] = relative
        if written:
            scene.extras['nfs5GlareTextures'] = written

    def _build_article_meshes(
        self,
        data,
        block,
        material_texture,
        article_index_in_names: bool = False,
        car: bool = False,
        articles: Optional[set] = None,
        split_materials: bool = False,
    ):
        """Yields (article index, article name, vertex part info, sub-mesh, vertex sources, UV sources) of every vertex
        part and texture of each article: the sub-mesh is in CRP coordinates (Y up), with the article transformation
        applied; the sources are the `vt` part's vertex index of each of its vertices, the UV sources the index in the
        level's `vu` part of its texture coordinates (None: none, [0, 0]). Mesh names
        "<article>[_a<article index>]_LOD<lod>_ai<animation frame>[_<texture>][_damaged]" (`article_index_in_names`:
        with the index, article names repeat: two "DoorOut", "WheelFront"... in a car, "OBJECT01"... in a track).
        `car`: the sub-meshes get the game's vertex normals (the `mn` part of the level's first frame, one per `vt`
        vertex: the normals Porsche.exe lights and maps the specular texture by, the layer `nm` of its render
        methods), turned by the article transformation, and the vertex byte attribute `_NFS5_MATERIAL` (the CRP `tm`
        index of the vertex's triangles, 255 above 254): the corners of triangles of different materials are vertices
        of their own. Tracks: the sub-meshes get the corner colours of the triangle parts' `fd` rows (`vertex_colors`,
        RGBA / 255 of the `fd` part of the row's level), corners of other colours are vertices of their own. `articles`:
        the indices of the articles to build, all without. `split_materials`: a sub-mesh per `tm` material instead of
        per texture, named "<...>_ai<animation frame>_m<material>[_<texture>]" (`crp_mesh_material`)"""
        # Identify choice indexes for part types
        choice = block.field_blocks_map['parts'].child
        vertex_choice_index = choice.get_choice_index_by_class_name('VertexPart')
        normal_choice_index = choice.get_choice_index_by_class_name('NormalPart')
        uv_choice_index = choice.get_choice_index_by_class_name('UVPart')
        triangle_choice_index = choice.get_choice_index_by_class_name('TrianglePart')
        transform_choice_index = choice.get_choice_index_by_class_name('TransformationPart')
        name_choice_index = choice.get_choice_index_by_class_name('TextPart4')
        triangle_data_block = choice.possible_blocks[triangle_choice_index].field_blocks_map['data']
        info_row_block = triangle_data_block.field_blocks_map['info_rows'].child
        uv_info_row_choice_index = info_row_block.get_choice_index_by_class_name('UVInfoRow')
        vertex_info_row_choice_index = info_row_block.get_choice_index_by_class_name('VertexInfoRow')
        color_info_row_choice_index = info_row_block.get_choice_index_by_class_name('VertexColorInfoRow')
        color_choice_index = choice.get_choice_index_by_class_name('CrpVertexColorPart')

        def extract_vertices(part):
            return [[v['position']['x'], v['position']['y'], v['position']['z']] for v in part['data']]

        def extract_triangles(part, colors_by_level):
            """Returns the triangles of the triangle part, as 3 corners (vertex index, uv index or None, colour
            0xAARRGGBB of its `fd` row or None) each"""
            part_data = part['data']
            # info row blocks are picked by row type: vertex rows are the `vt` ones
            info_rows = {x['choice_index']: x['data'] for x in part_data['info_rows']}
            if vertex_info_row_choice_index not in info_rows:
                return []
            count = part['num_data']
            vertex_indices = crp_stream_indices(part_data, count, info_rows[vertex_info_row_choice_index], 16)
            if vertex_indices is None:
                return []
            uv_indices = None
            if uv_info_row_choice_index in info_rows:
                uv_indices = crp_stream_indices(part_data, count, info_rows[uv_info_row_choice_index], 8)
            colors = [None] * count
            color_row = info_rows.get(color_info_row_choice_index)
            level_colors = colors_by_level.get(color_row['level_index']) if color_row else None
            if level_colors is not None:
                color_indices = crp_stream_indices(part_data, count, color_row, 4) or []
                colors = [level_colors[c] if c < len(level_colors) else None for c in color_indices] or colors
            corners = list(zip(vertex_indices, uv_indices or [None] * count, colors))
            return [
                [corners[j] for j in triangle]
                for triangle in crp_primitive_triangles(part_data['primitive_type'], count)
                # no triangles repeating a vertex (the joints of strips)
                if len({vertex_indices[j] for j in triangle}) == 3
            ]

        for i, article in enumerate(data['articles']):
            if articles is not None and i not in articles:
                continue
            names = [x['data'] for x in article['parts'] if x['choice_index'] == name_choice_index]
            if len(names) == 0:
                name = 'article_' + str(i)
            else:
                assert len(names) == 1, f'Inconsistent name parts amount found for part {i}'
                name = names[0]['data']

            v = [x['data'] for x in article['parts'] if x['choice_index'] == vertex_choice_index]
            uv = [x['data'] for x in article['parts'] if x['choice_index'] == uv_choice_index]
            tri = [x['data'] for x in article['parts'] if x['choice_index'] == triangle_choice_index]
            t = [x['data'] for x in article['parts'] if x['choice_index'] == transform_choice_index]
            normal_parts = [x['data'] for x in article['parts'] if x['choice_index'] == normal_choice_index]
            # the `fd` parts by index: the `level_index` of the triangle parts' `fd` rows (tracks)
            colors_by_level = (
                {}
                if car
                else {
                    x['data']['idx']: x['data']['data']
                    for x in article['parts']
                    if x['choice_index'] == color_choice_index
                }
            )

            for vx in v:
                lod_level = vx['part_info']['lod']
                try:
                    transform_matrix = next(x for x in t if x['part_info']['lod'] == lod_level)['data']
                except StopIteration:
                    transform_matrix = None

                article_part = f'{name}_a{i}' if article_index_in_names else name
                mesh_name = f'{article_part}_LOD{lod_level}_ai{vx["part_info"]["animation_index"]}'
                vertices = extract_vertices(vx)
                if vx['part_info']['damage'] == 8:
                    fix_vertex_pos = next(
                        x
                        for x in v
                        if x['part_info']['lod'] == vx['part_info']['lod']
                        and x['part_info']['animation_index'] == vx['part_info']['animation_index']
                        and x['part_info']['damage'] == 0
                    )
                    fix = extract_vertices(fix_vertex_pos)
                    for j in range(len(vertices)):
                        for k in range(3):
                            vertices[j][k] += fix[j][k]

                try:
                    uvs = [[u['u'], u['v']] for u in next(x for x in uv if x['part_info']['lod'] == lod_level)['data']]
                except StopIteration:
                    uvs = []
                # the game's normals: of the level's first frame without damage (no other frame has any)
                normals = None
                if car:
                    normal_part = next(
                        (
                            x
                            for x in normal_parts
                            if x['part_info']['lod'] == lod_level
                            and x['part_info']['animation_index'] == 0
                            and x['part_info']['damage'] == 0
                        ),
                        None,
                    )
                    if normal_part is not None and len(normal_part['data']) == len(vertices):
                        normals = [_point_list(n['normal']) for n in normal_part['data']]
                        if transform_matrix is not None:
                            normals = crp_transform_normals(normals, transform_matrix)

                # one sub-mesh per texture
                mesh = Mesh()
                mesh.name = mesh_name
                corner_map = {}
                # the `vt` vertex, `vu` UV, (cars) the material and (tracks) the colour of each mesh vertex
                corner_vertices = []
                corner_uvs = []
                corner_materials = []
                corner_colors = []
                for trix in (x for x in tri if x['part_info']['lod'] == lod_level):
                    material_index = trix['data']['material_index']
                    # explicit material for untextured polygons, otherwise OBJ readers keep using the previous
                    # mesh's material
                    texture_id = material_texture(material_index) or 'untextured'
                    for triangle in extract_triangles(trix, colors_by_level):
                        if any(vi >= len(vertices) for vi, _, _ in triangle):
                            continue
                        polygon = []
                        for vi, uvi, color in triangle:
                            key = (vi, uvi, material_index if car else color)
                            if key not in corner_map:
                                corner_map[key] = len(mesh.vertices)
                                corner_vertices.append(vi)
                                corner_uvs.append(uvi if uvi is not None and uvi < len(uvs) else None)
                                corner_materials.append(material_index)
                                corner_colors.append(color)
                                mesh.vertices.append(list(vertices[vi]))
                                mesh.vertex_uvs.append(uvs[uvi] if uvi is not None and uvi < len(uvs) else [0, 0])
                                if normals is not None:
                                    mesh.vertex_normals.append(list(normals[vi]))
                            polygon.append(corner_map[key])
                        mesh.polygons.append(polygon)
                        mesh.texture_ids.append(str(material_index) if split_materials else texture_id)
                if not mesh.polygons:
                    continue
                if any(c is not None for c in corner_colors):
                    # white for corners of triangle parts without an `fd` row
                    mesh.vertex_colors = rgba_floats(
                        decode_colors('argb8888', [0xFFFFFFFF if c is None else c for c in corner_colors])
                    ).tolist()

                for sub_mesh, vertex_indices, _ in mesh.split_by_texture_ids():
                    sub_mesh.name = mesh_name
                    if split_materials:
                        material_index = int(sub_mesh.texture_id)
                        sub_mesh.texture_id = material_texture(material_index) or 'untextured'
                        sub_mesh.name += f'_m{material_index}'
                    if sub_mesh.texture_id != 'untextured':
                        sub_mesh.name += f'_{sub_mesh.texture_id}'
                    if car:
                        sub_mesh.vertex_byte_attributes['_NFS5_MATERIAL'] = [
                            [min(corner_materials[v], 255)] for v in vertex_indices
                        ]
                    if vx['part_info']['damage'] == 8:
                        sub_mesh.name += '_damaged'
                    if transform_matrix is not None:
                        sub_mesh.apply_transform_matrix(
                            [
                                [transform_matrix[0], transform_matrix[4], transform_matrix[8], transform_matrix[12]],
                                [transform_matrix[1], transform_matrix[5], transform_matrix[9], transform_matrix[13]],
                                [transform_matrix[2], transform_matrix[6], transform_matrix[10], transform_matrix[14]],
                                [transform_matrix[3], transform_matrix[7], transform_matrix[11], transform_matrix[15]],
                            ]
                        )
                    yield (
                        i,
                        name,
                        vx['part_info'],
                        sub_mesh,
                        [corner_vertices[v] for v in vertex_indices],
                        [corner_uvs[v] for v in vertex_indices],
                    )

    # the values of an `AUDIO_ELEMENT` (`Nfs5AudioElement`) its dummy carries
    _SOUND_DUMMY_KEYS = (
        'mode',
        'sound',
        'distance',
        'inner_distance',
        'interval',
        'interval_random',
        'repeats',
        'repeats_random',
    )

    # change it when the chunk files change for the same data, so that the GUI's files are written again
    TRACK_CHUNK_EXPORT_VERSION = 3

    def _serialize_track_chunks(self, data, path, block, material_texture, file_id=None) -> List[str]:
        """Track viewer output: one `terrain_chunk_<i>.obj` per chunk of `nfs5_track_chunks` (a road piece of the race
        route, a chain along it), pivoted at its road piece's centre, with its lights and sound sources as dummies
        (`_track_chunk_scenes`), plus `track_layout.json` (`_write_track_layout`) and `track_shading.json` with the
        sky (`_write_track_shading`). Only not animated, not damaged meshes of LOD 0 (every LOD with the setting
        maps__save_all_lods), a mesh per material (names "terrain_chunk_<i>_<j>[_lod<level>]_m<material>_<texture>")
        are exported. With the track's file (`file_id`) the game's
        collision world goes along (`_serialize_track_collision`). The instance bundle's template articles
        (`track_templates`: drawn by the game only as scene instances or knocked objects' pieces, never where their
        `rt` puts them) are left out of the chunks: each is a `template_<tag>` scene of its own, pivoted at its `rt`
        position, listed in `track_layout.json` `templates` (`name`, `tag`, `article`, the `rt` `position` and `rows`
        in CRP coordinates; the same as `template` in the scene's `.meta`). The race's scene objects (the
        GEOM_ELEMENTs of the track's scene files, `Nfs5CollisionWorld.scene_instances`: the finish banners `FNSH` in
        the game's tracks) are `track_layout.json` `scene_objects`: per race direction (`forward`, `backward`) a list
        of `template` (the template scene's name, null when it has no exported mesh), `article`, `tag`, `position` and
        `rows` (CRP coordinates, the scale in the rows): the game draws the template's vertices as stored through
        them, v' = v `rows` + `position` (the exported template scene has its own `rt` applied: undo its `rows`
        first)"""
        layout = nfs5_track_chunks(data)
        scenes, chunk_articles = self._track_chunk_scenes(
            data, block, material_texture, layout, range(len(layout.positions)), file_id
        )
        all_lods = self.settings.maps__save_all_lods
        template_meshes = defaultdict(list)
        for article_index, _, part_info, sub_mesh, _, _ in self._build_article_meshes(
            data, block, material_texture, articles=set(layout.templates), split_materials=True
        ):
            if part_info['animation_index'] == 0 and part_info['damage'] == 0 and (part_info['lod'] == 0 or all_lods):
                template_meshes[article_index].append((part_info['lod'], sub_mesh))
        exported_templates = {i: layout.templates[i] for i in sorted(template_meshes)}
        for i, template in exported_templates.items():
            pivot = template['position']
            meshes = []
            for j, (lod, sub_mesh) in enumerate(template_meshes[i]):
                sub_mesh.change_axes(new_y='z', new_z='y')
                sub_mesh.pivot_offset = (pivot[0], pivot[2], pivot[1])
                sub_mesh.name = (
                    f'{template["name"]}_{j}_'
                    + (f'lod{lod}_' if all_lods else '')
                    + f'm{crp_mesh_material(sub_mesh.name)}_{sub_mesh.texture_id}'
                )
                meshes.append(sub_mesh)
            scenes.append(
                terrain_chunk_scene(
                    template['name'],
                    meshes,
                    mtl_name=None,
                    skip_mtl_export=False,
                    meta_extras={'template': {k: template[k] for k in ('tag', 'article', 'position', 'rows')}},
                )
            )
        exported = export_scenes(scenes, path, self.settings)
        exported += self._write_chunk_articles(path, chunk_articles)
        worlds = self._track_collision_worlds(file_id) if layout.positions else {}
        scene_objects = {
            direction: [
                {
                    'template': exported_templates[article]['name'] if article in exported_templates else None,
                    'article': article,
                    'tag': struct.pack('<i', tag).rstrip(b'\x00').decode('latin-1'),
                    'position': [float(x) for x in position],
                    'rows': [float(x) for x in rows],
                }
                for article, tag, rows, position in world.scene_instances
            ]
            for direction, world in worlds.items()
        }
        layout_path = self._write_track_layout(
            path, layout, templates=list(exported_templates.values()), scene_objects=scene_objects
        )
        return (
            exported
            + [layout_path]
            + self._write_track_ai_lines(path, data, layout, file_id)
            + self._serialize_track_collision(worlds, path, layout.positions)
            + self._write_track_flares(data, path, file_id)
            + self._write_track_shading(data, block, path, file_id)
        )

    def serialize_preview_asset(self, data: dict, path: str, id: str, block, asset: str, options: dict) -> List[str]:
        """'sound' (a track's, `options['sound']`): the bank of the track sound table (`NFS5_TRACK_SOUNDS`,
        `nfs5_track_sound_banks`) exported into "sounds/<sound>/" (its WAV, every bank holds one sound) with
        "bank.json" (`name`, `resource_id` of the bank in `track.viv`); nothing for a sound without a bank"""
        if asset != 'sound':
            raise ValueError(f'No preview asset {asset}')
        from library import require_file, require_resource
        from serializers import get_serializer

        sound = int(options.get('sound', -1))
        viv_path = NFS5_TRACK_SOUNDS.path(id)
        if viv_path is None:
            return []
        _, _, viv = require_file(viv_path)
        table = nfs5_track_sound_banks([child['alias'] for child in viv['children']])
        if sound not in table:
            return []
        index = table[sound]
        bank_id = join_id(path_to_name(viv_path), f'children/{index}/item/data')
        (bank_id, bank_block, bank_data), _ = require_resource(bank_id)
        out = path_join(path, 'sounds', str(sound)) + '/'
        os.makedirs(out, exist_ok=True)
        written = get_serializer(bank_block, bank_data).serialize(bank_data, out, id=bank_id, block=bank_block)
        info_path = path_join(out, 'bank.json')
        with open(info_path, 'w') as f:
            json.dump({'name': viv['children'][index]['alias'], 'resource_id': bank_id}, f)
        return [*(written or []), info_path]

    def serialize_chunks(self, data: dict, path: str, id=None, block=None, chunks: List[int] = ()) -> Dict:
        """The GUI track editor's export of a track CRP (serializers/common/chunk_export.py): per chunk of
        `nfs5_track_chunks` "terrain_chunk_<i>.obj" (every level of detail, its lights and sound sources as dummies of
        its "_extra.json", "terrain_chunk_<i>.articles.json"), written for the requested chunks when out of date (a
        chunk's fingerprint: its position, the data of its articles and sound sources, the materials); `files`:
        "track_layout.json" (`_write_track_layout`, without the templates and scene objects), "ai_line.json" /
        "ai_line_reverse.json" (`_write_track_ai_lines`), "wall_edges.json" (`_write_track_wall_edges`),
        "track_shading.json" (`_write_track_shading`), written on every call, the race objects
        (`_serialize_race_objects`) and the sky "sky/spherical.png", written when they change. Returns {'chunk_count', 'chunks': {i:
        {'fingerprint', 'files', 'position'}}, 'files'}, positions in export axes"""
        import config
        from serializers.common.chunk_export import export_chunks, fingerprint

        # the viewer's settings (the thread's are the last export's or preview's): OBJ only, every level of detail
        self.settings = config.conversion_config(
            {**OBJ_EXPORT_SETTINGS, 'maps__save_as_chunked': True, 'maps__save_all_lods': True}
        )
        materials = self._materials(data, block)
        material_texture = self._chunk_material_texture(materials)
        layout = nfs5_track_chunks(data)
        members = [[] for _ in layout.positions]
        for i, k in enumerate(layout.article_chunks):
            if k is not None:
                members[k].append(i)
        sounds = [[] for _ in layout.positions]
        for element in self._track_audio_elements(id) if layout.positions else []:
            sounds[layout.nearest(element['position']['x'], element['position']['z'])].append(element)
        common = fingerprint(self.TRACK_CHUNK_EXPORT_VERSION, {str(k): v for k, v in materials.items()})
        fingerprints = [
            fingerprint(common, layout.positions[k], members[k], [data['articles'][i] for i in members[k]], sounds[k])
            for k in range(len(layout.positions))
        ]

        def write_chunks(indices: List[int]) -> Dict[int, List[str]]:
            scenes, chunk_articles = self._track_chunk_scenes(data, block, material_texture, layout, indices, id)
            return {
                k: export_scenes([scene], path, self.settings)
                + self._write_chunk_articles(path, {k: chunk_articles[k]})
                for k, scene in zip(indices, scenes)
            }

        states = export_chunks(path, fingerprints, chunks, write_chunks)
        os.makedirs(path, exist_ok=True)
        files = (
            [self._write_track_layout(path, layout)]
            + self._write_track_ai_lines(path, data, layout, id)
            + self._write_track_wall_edges(path, id)
            + self._serialize_race_objects(data, block, material_texture, layout, path, id, common)
            + self._write_track_flares(data, path, id)
            + self._write_track_shading(data, block, path, id)
        )
        return {
            'chunk_count': len(layout.positions),
            'chunks': {
                i: {**state, 'position': [layout.positions[i][0], layout.positions[i][2], layout.positions[i][1]]}
                for i, state in states.items()
            },
            'files': files,
        }

    def _track_chunk_scenes(
        self, data, block, material_texture, layout, indices, file_id
    ) -> Tuple[List[Scene], Dict[int, dict]]:
        """The scenes `terrain_chunk_<k>` of the chunks `indices` of `layout` (`nfs5_track_chunks`): the meshes of
        their articles (not animated, not damaged, of LOD 0 or every LOD with maps__save_all_lods), one per material:
        "terrain_chunk_<k>_<j>[_lod<level>]_m<material>_<texture>" (`crp_mesh_material`), pivoted at the chunk's
        position, and their dummies (`_track_chunk_dummies`). Also
        per chunk its mesh names -> {'article', 'name'} (`_write_chunk_articles`)"""
        all_lods = self.settings.maps__save_all_lods
        wanted = set(indices)
        meshes = {k: [] for k in indices}
        names = {k: {} for k in indices}
        articles = {i for i, k in enumerate(layout.article_chunks) if k in wanted}
        for article_index, name, part_info, sub_mesh, _, _ in self._build_article_meshes(
            data, block, material_texture, articles=articles, split_materials=True
        ):
            if part_info['animation_index'] != 0 or part_info['damage'] != 0:
                continue
            if part_info['lod'] != 0 and not all_lods:
                continue
            k = layout.article_chunks[article_index]
            position = layout.positions[k]
            sub_mesh.change_axes(new_y='z', new_z='y')
            sub_mesh.pivot_offset = (position[0], position[2], position[1])
            lod = f'lod{part_info["lod"]}_' if all_lods else ''
            material = crp_mesh_material(sub_mesh.name)
            sub_mesh.name = f'terrain_chunk_{k}_{len(meshes[k])}_{lod}m{material}_{sub_mesh.texture_id}'
            meshes[k].append(sub_mesh)
            names[k][sub_mesh.name] = {'article': article_index, 'name': name}
        dummies = self._track_chunk_dummies(data, layout, wanted, file_id)
        scenes = [
            terrain_chunk_scene(
                f'terrain_chunk_{k}', meshes[k], mtl_name=None, skip_mtl_export=False, dummies=dummies.get(k, [])
            )
            for k in indices
        ]
        return scenes, names

    def _track_chunk_dummies(self, data, layout, wanted: set, file_id) -> Dict[int, List[dict]]:
        """The dummies of the chunks `wanted`, export axes relative to the chunk's position: its lights (`nfs5_track_lights`:
        `type` "light", `flare` the tag of the flare of `GameData/Render/flare.dat` the game draws it with
        (`nfs5_light_flare`, `flares.json`: `_write_track_flares`), `direction` (the effect's `width` turned as its
        article, export axes: the facing of the flare), `article`, `light_ref` its handle of the track editor's
        "Lights") and the sound sources
        of the track's audio scene nearest to it (`NFS5_TRACK_AUDIO_SCENE`: `type` "sound", the values of its
        `AUDIO_ELEMENT` of `_SOUND_DUMMY_KEYS`, `sound_ref` its handle of "Sounds")"""
        from resources.eac.maps.nfs5_spatial import nfs5_light_flare, nfs5_track_lights

        dummies = defaultdict(list)

        def relative(k, p):
            pivot = layout.positions[k]
            return [p[0] - pivot[0], p[2] - pivot[2], p[1] - pivot[1]]

        for i, j, n in nfs5_track_lights(data):
            k = layout.article_chunks[i]
            if k not in wanted:
                continue
            effect = data['articles'][i]['parts'][j]['data']['data']
            matrix = nfs5_article_transform(data['articles'][i])[1]
            position = nfs5_transform_point(matrix, _point_list(effect['position']))
            # the light's direction (the effect's `width`: up on most lights) turned as the article
            tip = nfs5_transform_point(matrix, _point_list(effect['width']))
            origin = nfs5_transform_point(matrix, (0.0, 0.0, 0.0))
            direction = [tip[a] - origin[a] for a in range(3)]
            dummies[k].append(
                {
                    'name': f'light_{i}_{n}',
                    'position': relative(k, position),
                    'properties': {
                        'type': 'light',
                        'flare': nfs5_light_flare(effect),
                        'direction': [round(direction[a], 4) for a in (0, 2, 1)],
                        'article': i,
                        'light_ref': f'{i}/{n}',
                    },
                }
            )
        for n, element in enumerate(self._track_audio_elements(file_id) if layout.positions else []):
            position = _point_list(element['position'])
            k = layout.nearest(position[0], position[2])
            if k in wanted:
                dummies[k].append(
                    {
                        'name': f'sound_{n}',
                        'position': relative(k, position),
                        'properties': {
                            'type': 'sound',
                            'sound_ref': str(n),
                            **{key: element[key] for key in self._SOUND_DUMMY_KEYS},
                        },
                    }
                )
        return dummies

    @staticmethod
    def _track_audio_elements(file_id) -> List[dict]:
        """The sound sources of the track's audio scene (`NFS5_TRACK_AUDIO_SCENE`, `Nfs5TrackScene`), none without it"""
        from library import require_resource

        scene_path = NFS5_TRACK_AUDIO_SCENE.path(file_id) if file_id else None
        if not scene_path:
            return []
        try:
            (_, _, scene), _ = require_resource(path_to_name(scene_path))
        except Exception:
            traceback.print_exc()
            return []
        return scene.get('audio_elements', []) if isinstance(scene, dict) else []

    @staticmethod
    def _write_chunk_articles(path: str, chunk_articles: Dict[int, dict]) -> List[str]:
        """Next to each chunk's files, `terrain_chunk_<i>.articles.json` (`format_version` 1, `meshes`: mesh name ->
        `article` index and `name`) names the CRP article of every mesh: nfs-web tells a track's closures, barriers
        and signs (`GUARDRAIL1B03`, `SAWHORSE_RIGID14`, `R_ARROW38`...) from the rest by it"""
        import json

        files = []
        for k, meshes in sorted(chunk_articles.items()):
            articles_path = path_join(path, f'terrain_chunk_{k}.articles.json')
            with open(articles_path, 'w') as f:
                json.dump({'format_version': 1, 'meshes': meshes}, f)
            files.append(articles_path)
        return files

    @staticmethod
    def _write_track_layout(path: str, layout, **extra) -> str:
        """`track_layout.json` of the chunks of `layout` (`nfs5_track_chunks`), CRP coordinates (Y up): `chunks` (their
        `position` and `orientation`: the road's heading to the next chunk), `route` (the race route's slices,
        `nfs5_track_roads`: `position`, `orientation`, `slice`, its `chunk`), `closed`, `roads` (every other section
        between its junction centres), `sections` ([first slice, last slice] of the spline's sections),
        `article_chunks` (the chunk of every article, null for a template), and the keys of `extra`"""
        import json

        layout_path = path_join(path, 'track_layout.json')
        with open(layout_path, 'w') as f:
            json.dump(
                {
                    'closed': layout.closed,
                    'chunks': [
                        {'position': {'x': p[0], 'y': p[1], 'z': p[2]}, 'orientation': o}
                        for p, o in zip(layout.positions, layout.orientations)
                    ],
                    'route': layout.route,
                    'roads': layout.roads,
                    'sections': layout.sections,
                    'article_chunks': layout.article_chunks,
                    **extra,
                },
                f,
            )
        return layout_path

    @staticmethod
    def _write_track_wall_edges(path: str, file_id) -> List[str]:
        """`wall_edges.json`: the wall edges of `NFS5_TRACK_WALL_EDGES` (`Nfs5WallEdges`, as edited: open in a tab),
        `lines`: [{`points`: the two ends, `closed`: false}], CRP coordinates (Y up); no lines without the file"""
        import json
        from library import require_resource

        edges_path = NFS5_TRACK_WALL_EDGES.path(file_id) if file_id else None
        lines = []
        if edges_path:
            try:
                (_, _, edges), _ = require_resource(path_to_name(edges_path))
                lines = [
                    {
                        'points': [{k: round(edge[end][k], 2) for k in 'xyz'} for end in ('p0', 'p1')],
                        'closed': False,
                    }
                    for edge in edges['edges']
                ]
            except Exception:
                traceback.print_exc()
        os.makedirs(path, exist_ok=True)
        out = path_join(path, 'wall_edges.json')
        with open(out, 'w') as f:
            json.dump({'lines': lines}, f, separators=(',', ':'))
        return [out]

    @staticmethod
    def _write_track_ai_lines(path: str, data, layout, file_id) -> List[str]:
        """`ai_line.json` / `ai_line_reverse.json`: the racing lines of `NFS5_TRACK_RACING_LINE` /
        `NFS5_TRACK_RACING_LINE_REVERSE` (`Nfs5AiRacingLine`) along the sections of the road spline, `lines`: [{`points`,
        `closed`}], a point per slice at the slice's height, CRP coordinates (Y up); no lines without the file"""
        import json
        from library import require_resource

        _, slices, _ = nfs5_track_spline(data)
        files = []
        for name, linked in (('ai_line', NFS5_TRACK_RACING_LINE), ('ai_line_reverse', NFS5_TRACK_RACING_LINE_REVERSE)):
            line_path = linked.path(file_id) if file_id else None
            points = []
            if line_path:
                try:
                    (_, _, line), _ = require_resource(path_to_name(line_path))
                    points = line['points']
                except Exception:
                    traceback.print_exc()
            lines = []
            for first, last in layout.sections if points else []:
                run = [
                    {'x': points[s]['x'], 'y': slices[s]['position']['y'], 'z': points[s]['z']}
                    for s in range(first, min(last + 1, len(points), len(slices)))
                ]
                if len(run) > 1:
                    lines.append({'points': run, 'closed': layout.closed and len(layout.sections) == 1})
            files.append(path_join(path, f'{name}.json'))
            os.makedirs(path, exist_ok=True)
            with open(files[-1], 'w') as f:
                json.dump({'lines': lines}, f)
        return files

    @staticmethod
    def _track_collision_worlds(file_id) -> dict:
        """The collision worlds of the track of the CRP `file_id` as Porsche.exe builds them (`build_collision_world`:
        the decompressed CRP, its `.edg`, the `animdefs.txt` and the track's scene files of the collision files folder
        `NFS5_TRACK_COLLISION_FOLDER`), `forward` and `backward` (a reversed race: its start scene is
        `<track>_bstart.scn`; the `.edg` `NFS5_TRACK_WALL_EDGES`). Empty without the track's file or its `animdefs.txt`, or when the files cannot be read as
        the game's (the error is printed): the track is exported without its collision"""
        import io
        from resources.eac.compressions.ref_pack import RefPackCompression
        from serializers.misc.nfs5_track_collision import build_collision_world

        crp_path = id_to_path(file_id) if file_id else None
        folder = NFS5_TRACK_COLLISION_FOLDER.path(file_id) if file_id else None
        if not crp_path or not os.path.isfile(crp_path) or not folder:
            return {}
        track = os.path.splitext(os.path.basename(crp_path))[0]

        def read(file_path):
            if not file_path:
                return None
            with open(file_path, 'rb') as f:
                return f.read()

        animdefs = read(find_file_case_insensitive(path_join(folder, 'animdefs.txt')))
        if animdefs is None:
            return {}
        try:
            raw = read(crp_path)
            crp = bytes(RefPackCompression().uncompress(io.BytesIO(raw), len(raw))) if raw[1:2] == b'\xfb' else raw
            # the wall edges picked in the linked files panel, else the track's
            edg = read(NFS5_TRACK_WALL_EDGES.path(file_id))
            if edg is None:
                logging.warning(f'{crp_path}: no wall edges ({track}.edg), the collision is exported without walls')
            # the track's own scene files (the folder holds every track's)
            scn = [
                (name, read(path_join(folder, name)))
                for name in sorted(os.listdir(folder))
                if name.upper().endswith('.SCN') and name.upper().startswith(track.upper())
            ]
            return {
                direction: build_collision_world(crp, edg, animdefs, track, scn, reverse=direction == 'backward')
                for direction in ('forward', 'backward')
            }
        except Exception:
            traceback.print_exc()
            return {}

    # change it when the race object files change for the same data, so that the GUI's files are written again
    RACE_OBJECTS_EXPORT_VERSION = 2

    def _serialize_race_objects(self, data, block, material_texture, layout, path, file_id, materials_key) -> List[str]:
        """The race's scene objects for the track viewer, as the track viewer's race objects of other games
        (`raceObjectScenes`): per race direction (`forward`, `backward`) the scene "race_objects_<direction>" of the
        scene instances of its collision world (`_track_collision_worlds`, `Nfs5CollisionWorld.scene_instances`: the
        finish banners FNSH of the game's point to point tracks, none on the Monaco circuits and the skidpad). Each
        instance draws its template's level of detail 0 as the game does, v' = v rows + position of the template's
        stored vertices (the template's meshes are built with its `rt` applied: undone first); the scene is pivoted at
        the centre of their box. "race_objects.json": `format_version` 1, per direction the pivot `x`, `y`, `z` (CRP
        coordinates, Y up) and `objects` (`template`, `tag`, `position`), null without objects. Written again when the
        template articles, the materials, the CRP file or the track's scene files change (`race_objects_state.json`)"""
        import copy
        import json
        import numpy as np
        from serializers.common.chunk_export import fingerprint

        crp_path = id_to_path(file_id) if file_id else None
        folder = NFS5_TRACK_COLLISION_FOLDER.path(file_id) if file_id else None
        track = os.path.splitext(os.path.basename(crp_path))[0].upper() if crp_path else ''

        def stat(file_path):
            try:
                s = os.stat(file_path)
                return [os.path.basename(file_path), s.st_mtime_ns, s.st_size]
            except OSError:
                return None

        inputs = [stat(crp_path)] if crp_path else []
        if folder and os.path.isdir(folder):
            inputs += [
                stat(path_join(folder, name))
                for name in sorted(os.listdir(folder))
                if name.lower() == 'animdefs.txt' or (name.upper().endswith('.SCN') and name.upper().startswith(track))
            ]
        key = fingerprint(
            self.RACE_OBJECTS_EXPORT_VERSION,
            materials_key,
            inputs,
            [data['articles'][i] for i in sorted(layout.templates)],
        )
        state_path = path_join(path, 'race_objects_state.json')
        try:
            with open(state_path) as f:
                state = json.load(f)
        except OSError, ValueError:
            state = {}
        if state.get('key') == key and all(os.path.isfile(f) for f in state.get('files', [])):
            return state['files']

        worlds = self._track_collision_worlds(file_id) if layout.templates else {}
        template_meshes = defaultdict(list)
        for article_index, _, part_info, sub_mesh, _, _ in self._build_article_meshes(
            data, block, material_texture, articles=set(layout.templates), split_materials=True
        ):
            if part_info['animation_index'] == 0 and part_info['damage'] == 0 and part_info['lod'] == 0:
                template_meshes[article_index].append(sub_mesh)
        scenes, race_layout = [], {}
        for direction in ('forward', 'backward'):
            placed, objects = [], []
            for article, tag, rows, position in worlds[direction].scene_instances if direction in worlds else []:
                template = layout.templates.get(article)
                objects.append(
                    {
                        'template': template['name'] if template else None,
                        'tag': struct.pack('<i', tag).rstrip(b'\x00').decode('latin-1'),
                        'position': [float(x) for x in position],
                    }
                )
                if template is None:
                    continue
                # pinv: a placeholder template's rows may be singular, which must not stop the export
                undo_rows = np.linalg.pinv(np.array(template['rows'], dtype=np.float64).reshape(3, 3))
                undo_position = np.array(template['position'], dtype=np.float64)
                instance_rows = np.array(rows, dtype=np.float64).reshape(3, 3)
                instance_position = np.array(position, dtype=np.float64)
                for sub_mesh in template_meshes.get(article, []):
                    copied = copy.deepcopy(sub_mesh)
                    stored = (np.array(copied.vertices, dtype=np.float64) - undo_position) @ undo_rows
                    copied.vertices = (stored @ instance_rows + instance_position).tolist()
                    placed.append(copied)
            if not placed:
                race_layout[direction] = None
                continue
            vertices = np.concatenate([np.array(m.vertices, dtype=np.float64) for m in placed])
            pivot = (vertices.min(axis=0) + vertices.max(axis=0)) / 2
            for j, sub_mesh in enumerate(placed):
                sub_mesh.change_axes(new_y='z', new_z='y')
                sub_mesh.pivot_offset = (pivot[0], pivot[2], pivot[1])
                sub_mesh.name = (
                    f'race_objects_{direction}_{j}_m{crp_mesh_material(sub_mesh.name)}_{sub_mesh.texture_id}'
                )
            scenes.append(
                terrain_chunk_scene(f'race_objects_{direction}', placed, mtl_name=None, skip_mtl_export=False)
            )
            race_layout[direction] = {
                'x': float(pivot[0]),
                'y': float(pivot[1]),
                'z': float(pivot[2]),
                'objects': objects,
            }
        os.makedirs(path, exist_ok=True)
        files = export_scenes(scenes, path, self.settings) if scenes else []
        layout_path = path_join(path, 'race_objects.json')
        with open(layout_path, 'w') as f:
            json.dump({'format_version': 1, **race_layout}, f)
        files.append(layout_path)
        with open(state_path, 'w') as f:
            json.dump({'key': key, 'files': files}, f)
        return files

    @staticmethod
    def _serialize_track_collision(worlds: dict, path: str, chunk_positions) -> List[str]:
        """The track's collision world (`_track_collision_worlds`) by terrain chunk (`nfs5_chunk_collision_files`),
        `terrain_chunk_<i>.collision.json`: the forward race's. A reversed race's differs by its scene objects only,
        and no scene object of the game's tracks collides (they are the finish banners `FNSH`)"""
        import json
        from serializers.misc.nfs5_track_collision import nfs5_chunk_collision_files

        if 'forward' not in worlds:
            return []
        files = []
        for k, content in enumerate(nfs5_chunk_collision_files(worlds['forward'], chunk_positions)):
            file_path = path_join(path, f'terrain_chunk_{k}.collision.json')
            with open(file_path, 'w') as f:
                json.dump(content, f, separators=(',', ':'))
            files.append(file_path)
        return files


def nfsu_car_texture_files(geometry_path: str) -> List[List[str]]:
    """The texture files of NFS Underground car GEOMETRY.BIN, by kind: TEXTURES.BIN next to it, the shared
    CARS/TEXTURES.BIN one folder up, GLOBAL/GLOBALB.LZC of the game (chrome, grilles, exhaust etc.; also looked up in
    the game folder itself, and as GLOBAL/GLOBALB.BUN)"""
    from library.utils.file_utils import find_files_case_insensitive

    directory = os.path.dirname(geometry_path)
    cars_directory = os.path.dirname(directory)
    game_directory = os.path.dirname(cars_directory)
    return [
        find_files_case_insensitive([path_join(directory, 'TEXTURES.BIN')]),
        find_files_case_insensitive([path_join(cars_directory, 'TEXTURES.BIN')]),
        find_files_case_insensitive(
            [
                path_join(game_directory, 'GLOBAL', 'GLOBALB.LZC'),
                path_join(game_directory, 'GLOBALB.LZC'),
                path_join(game_directory, 'GLOBAL', 'GLOBALB.BUN'),
            ]
        ),
    ]


def _is_nfsu_car_geometry(id: str) -> bool:
    return is_file_id(id) and os.path.basename(id_to_path(id)).upper() == 'GEOMETRY.BIN'


NFSU_CAR_TEXTURE_FILES = [
    LinkedFile(
        'nfsu_car_textures',
        'Car textures',
        '"TEXTURES.BIN" next to the car\'s "GEOMETRY.BIN": the textures of the car',
        lambda id: nfsu_car_texture_files(id_to_path(id))[0],
        applies=_is_nfsu_car_geometry,
        formats=BLACKBOX_BUNDLES,
    ),
    LinkedFile(
        'nfsu_shared_car_textures',
        'Shared car textures',
        '"CARS/TEXTURES.BIN": the textures every car uses',
        lambda id: nfsu_car_texture_files(id_to_path(id))[1],
        applies=_is_nfsu_car_geometry,
        formats=BLACKBOX_BUNDLES,
    ),
    LinkedFile(
        'nfsu_global_textures',
        'Global textures',
        '"GLOBAL/GLOBALB.LZC" (or ".BUN") of the game: chrome, grilles, exhausts..., the light flares; NFSU: the car '
        'parts, paints and vinyls, the light materials, the wheels of the car type',
        lambda id: nfsu_car_texture_files(id_to_path(id))[2],
        applies=_is_nfsu_car_geometry,
        formats=BLACKBOX_BUNDLES,
    ),
]
NFSU2_CARS_FOLDER = LinkedFile(
    'nfsu2_cars_folder',
    'Cars folder',
    'The "CARS" folder of NFSU2 / NFSMW, the car\'s folder\'s: the shared part files its slots name '
    '(`<group>/GEOMETRY.BIN`: body kits, spoilers, hoods, the rims of `WHEELS/`), the parts of "car.json" and the model '
    "editor's part previews",
    lambda id: os.path.dirname(os.path.dirname(id_to_path(id))) or '.',
    folder=True,
    applies=lambda id: _is_nfsu_car_geometry(id) and _nfsu_car_game(id) in ('nfsu2', 'nfsmw'),
)
NFSU2_RIM_TEXTURES = LinkedFile(
    'nfsu2_rim_textures',
    'Rim textures',
    '"CARS/WHEELS/TEXTURES.BIN" of NFSU2 / NFSMW: the textures of the shared rims (the other shared part folders\' '
    'TEXTURES.BIN are empty)',
    lambda id: find_file_case_insensitive(
        path_join(os.path.dirname(os.path.dirname(id_to_path(id))), 'WHEELS', 'TEXTURES.BIN')
    ),
    applies=lambda id: _is_nfsu_car_geometry(id) and _nfsu_car_game(id) in ('nfsu2', 'nfsmw'),
    formats=BLACKBOX_BUNDLES,
)


def _is_nfsmw_attributes(path: str) -> bool:
    """`NFSMW_CAR_ATTRIBUTES.accepts`: an attrib database its reader reads (the loader reads none)"""
    from serializers.misc.nfsmw_attributes import nfsmw_vault

    return nfsmw_vault(path) is not None


NFSMW_CAR_ATTRIBUTES = LinkedFile(
    'nfsmw_car_attributes',
    'Car attributes',
    '"GLOBAL/attributes.bin" of NFS Most Wanted: the attrib database, the wheels of the car (`ecar`, `tires`), its '
    'nitrous emitters',
    lambda id: find_files_case_insensitive(
        [path_join(os.path.dirname(os.path.dirname(os.path.dirname(id_to_path(id)))), 'GLOBAL', 'attributes.bin')]
    ),
    # an NFSMW car's (a CARS/<car>/GEOMETRY.BIN of a game whose GLOBAL holds it)
    applies=lambda id: _is_nfsu_car_geometry(id) and _nfsu_car_game(id) == 'nfsmw',
    accepts=_is_nfsmw_attributes,
)
NFSU_CAR_EFFECT_TEXTURES = LinkedFile(
    'nfsu_car_effect_textures',
    'Effect textures',
    '"GLOBAL/INGAMEB.BUN" (NFSU, NFSMW "InGameB.bun"; NFSU2 "GLOBAL/InGameCommon.bun"): the textures of the car '
    "effects' particles (the nitrous flames, the NOS purge, the glass)",
    lambda id: find_files_case_insensitive(
        [
            path_join(os.path.dirname(os.path.dirname(os.path.dirname(id_to_path(id)))), 'GLOBAL', name)
            for name in ('InGameCommon.bun', 'INGAMEB.BUN')
        ]
    ),
    applies=_is_nfsu_car_geometry,
    formats=BLACKBOX_BUNDLES,
)
NFSU_CAR_VINYLS = LinkedFile(
    'nfsu_car_vinyls',
    'Car vinyls',
    '"VINYLS.BIN" next to the car\'s "GEOMETRY.BIN": the vinyls painted on the car skin',
    lambda id: find_files_case_insensitive([path_join(os.path.dirname(id_to_path(id)), 'VINYLS.BIN')]),
    applies=_is_nfsu_car_geometry,
    formats=BLACKBOX_BUNDLES,
)


def find_nfsu_car_textures(geometry_path: str, texture_paths: Optional[List[Optional[str]]] = None) -> dict:
    """Textures of NFS Underground car GEOMETRY.BIN: texture packs of the files `texture_paths`, by default
    `nfsu_car_texture_files` (every file found). Name hash -> (texture info, Direct3D format, data), the first file
    holding a texture wins; empty files are left out (NFSU2's traffic cars and shared part folders have an empty
    TEXTURES.BIN)"""
    from library import require_file
    from serializers.bitmaps import nfsu_texture_pack_textures

    if texture_paths is None:
        texture_paths = [x for paths in nfsu_car_texture_files(geometry_path) for x in paths]
    textures = {}
    for texture_path in texture_paths:
        if texture_path and os.path.isfile(texture_path) and os.path.getsize(texture_path) > 0:
            try:
                (_, _, data) = require_file(texture_path)
                if 'chunks' not in data and isinstance(data.get('data'), dict):
                    # JDLZ-compressed bundle
                    data = data['data']
                for chunk in data.get('chunks', []):
                    if chunk['data'].get('chunk_id') == 0xB3300000:
                        for info, d3d_format, image_data in nfsu_texture_pack_textures(chunk['data']):
                            textures.setdefault(info['name_hash'], (info, d3d_format, image_data))
            except Exception:
                traceback.print_exc()
    return textures


def bin_hash(name: str, seed: int = 0xFFFFFFFF) -> int:
    """Black Box hash of a name (texture, mesh): h = h * 33 + character, starting from 0xFFFFFFFF (`seed`: the hash of
    a name `name` continues)"""
    h = seed
    for c in name.encode():
        h = (h * 33 + c) & 0xFFFFFFFF
    return h


# the names of NFS Underground car mesh markers (`NfsuMeshMarkers`) by name hash (Speed1.exe: the lights and exhausts
# 0x56cc40 / 0x56dc30, the windows, side mirrors and radiator its damage zones, table 0x6f0404)
NFSU_CAR_MARKER_NAMES = {
    bin_hash(x): x
    for x in (
        *[
            f'{side}_{thing}'
            for thing in ('HEADLIGHT', 'BRAKELIGHT', 'EXHAUST')
            for side in ('LEFT', 'RIGHT', 'CENTRE')
        ],
        'REAR_LICENSE_PLATE',
        'FRONT_LICENSE_PLATE',
        'FRONT_WINDOW',
        'REAR_WINDOW',
        *[f'{side}_{end}_WINDOW' for side in ('LEFT', 'RIGHT') for end in ('FRONT', 'REAR')],
        'LEFT_SIDE_MIRROR',
        'RIGHT_SIDE_MIRROR',
        'RADIATOR',
        # NFSU2 (speed2.exe 0x638190): the places of the shared parts, the exhaust and license plate markers, the
        # NOS purges, neon tubes and trunk audio components
        'SPOILER',
        'ROOF_SCOOP',
        'MIRROR_BODY_LEFT',
        'MIRROR_BODY_RIGHT',
        'MARKER_BRAKE',
        'EXHAUST',
        'EXHAUST_LEFT',
        'EXHAUST_RIGHT',
        'LICENSE_PLATE_REAR',
        'LICENSE_PLATE_FRONT',
        'NOS_PURGE_LEFT',
        'NOS_PURGE_RIGHT',
        *[
            f'{place}_NEON_{n}_{end}'
            for place in ('FRONT', 'SIDE', 'REAR')
            for n in range(3)
            for end in ('START', 'END')
        ],
        *[f'CABIN_NEON_{end}_{n}' for n in range(6) for end in ('START', 'END')],
        *[f'ENGINE_NEON_{end}_{n}' for n in range(5) for end in ('START', 'END')],
        *[f'MARKER_TRUNK_NEON_{end}_{n}' for n in range(4) for end in ('START', 'END')],
        *[f'MARKER_AUDIO_COMP_{n}' for n in range(12)],
        # NFSMW (speed.exe 0x74df10, 0x755800): the reverse lights, the cop lights, the spoilers' second place, the
        # brakes' depth in the wheels
        'LEFT_REVERSE',
        'RIGHT_REVERSE',
        *[f'COPLIGHT{x}' for x in ('RED', 'BLUE', 'WHITE', 'BRIGHTRED', 'BRIGHTBLUE', 'ORANGE')],
        'SPOILER2',
        'FRONT_BRAKE',
        'REAR_BRAKE',
        # NFSMW: the hood, trunk and doors of the NIS model COPMIDSIZEINT (not read by the car's drawing)
        'HOOD',
        'TRUNK',
        *[
            f'{end}_{side}_DOOR{state}'
            for end in ('FRONT', 'REAR')
            for side in ('LEFT', 'RIGHT')
            for state in ('', '_OPEN')
        ],
    )
}


def nfsu_car_marker_name(name_hash: int) -> str:
    """The name of an NFS Underground car mesh marker, its hash for an unknown one"""
    return NFSU_CAR_MARKER_NAMES.get(name_hash, f'0x{name_hash:08X}')


# NFS Most Wanted car texture slots filled by the game at run time -> textures of the car showing them in the
# default state ({car}: car name, {kit}: body kit of the mesh, e.g. "KIT00"; first existing one is used)
NFSMW_CAR_RUNTIME_TEXTURES = {
    **{
        f'{light}_{side}': [f'{{car}}_{{kit}}_{light}_OFF', f'{{car}}_{{kit}}_{light}_ON']
        for light in ['HEADLIGHT', 'HEADLIGHT_GLASS', 'BRAKELIGHT', 'BRAKELIGHT_GLASS']
        for side in ['LEFT', 'RIGHT', 'CENTRE']
    },
    **{f'WINDOW_{side}': ['WINDOW_FRONT'] for side in ['LEFT_FRONT', 'RIGHT_FRONT', 'LEFT_REAR', 'RIGHT_REAR', 'REAR']},
    'DRIVER_PLAYER': ['DRIVER_CUTOUT'],
}


def nfsmw_car_runtime_texture(texture_id: int, mesh_name: str, textures: dict) -> int:
    """Texture shown in place of NFS Most Wanted run time texture slot `texture_id` on mesh `mesh_name` (e.g.
    "BMWM3GTR_KIT00_LEFT_HEADLIGHT_A"), or `texture_id` itself if it is not a known slot"""
    parts = mesh_name.split('_')
    car = parts[0]
    kit = parts[1] if len(parts) > 1 and re.fullmatch(r'KITW?\d+', parts[1]) else 'KIT00'
    for slot, candidates in NFSMW_CAR_RUNTIME_TEXTURES.items():
        if bin_hash(slot.format(car=car)) != texture_id:
            continue
        for candidate in candidates:
            candidate_id = bin_hash(candidate.format(car=car, kit=kit))
            if candidate_id in textures:
                return candidate_id
    return texture_id


def nfsu_meshes_export(
    meshes: List['NfsuMesh'],
    textures: dict,
    path: str,
    settings,
    name: str = 'body',
    normals: bool = False,
    runtime_texture=None,
    images: Optional[Dict[int, Tuple[str, Any, str]]] = None,
    also: List[int] = (),
    texture_names: Optional[Dict[int, str]] = None,
    texture_folder: str = 'textures',
    objects: Optional[Dict[str, 'NfsuExportedObject']] = None,
):
    """NFS Underground meshes (`nfsu_geometry_meshes`) as one scene: every mesh one object per texture, named
    "<mesh name>__<texture name>" (`NfsuMesh.object_suffix` after it), with the vertices its triangles use, their
    colours (RGBA / 255) and, with `normals`, the normals of the meshes having them (OBJ `vn`); textures (name hash ->
    (texture info, Direct3D format, data)) saved to "<texture_folder>/<texture name>.png". A texture of no pack is the
    one `runtime_texture(texture id, mesh)` gives (default: NFSMW's run time slots, `nfsmw_car_runtime_texture`), or
    one of `images` (name hash -> name, PIL image, alpha mode: an NFSU car's skin); the textures of `also` are written
    too; `texture_names`: full names of textures (the stored ones are cut to 24 characters) by name hash. `objects`
    (given): filled with what each object is made of (`NfsuExportedObject`, the import's), by name; the objects of the
    n-th copy of a mesh a file holds more than once (NFSMW COPSUVL's and RX8SPEEDT's KIT00_DRIVER_A: the OBJ names them
    as the first's) under "<name>#<n>". Returns the written paths
    and the `TextureExporter` (`names`: the texture names by name hash; `name` writes another texture)"""
    from serializers.bitmaps import nfsu_texture_to_image

    images = images or {}
    if runtime_texture is None:

        def runtime_texture(texture_id, nfsu_mesh):
            return nfsmw_car_runtime_texture(texture_id, nfsu_mesh.name, textures)

    def texture_file_name(texture_id, taken):
        if texture_id in images:
            return images[texture_id][0]
        stored = (texture_names or {}).get(texture_id) or textures[texture_id][0]['name']
        name = re.sub(r'[^A-Za-z0-9_]', '_', stored) or f'{texture_id:08x}'
        return name + f'_{texture_id:08x}' if name in taken else name

    def image_of(texture_id):
        if texture_id in images:
            return images[texture_id][1]
        return nfsu_texture_to_image(*textures[texture_id], indexed=True) if texture_id in textures else None

    exporter = TextureExporter(path, image_of, texture_file_name, texture_folder)

    scene = Scene()
    scene.name = name
    scene.obj_name = 'geometry'
    scene.mtl_texture_path_func = lambda name: f'{texture_folder}/{name}.png'
    scene.sub_meshes = []

    for nfsu_mesh in meshes:
        mesh = Mesh()
        mesh.name = nfsu_mesh.name
        mesh.vertices = [list(v) for v in nfsu_mesh.vertices]
        mesh.vertex_uvs = [list(uv) for uv in nfsu_mesh.uvs]
        mesh.vertex_colors = rgba_floats(nfsu_mesh.colors).tolist()
        if normals and nfsu_mesh.normals:
            mesh.vertex_normals = [list(n) for n in nfsu_mesh.normals]
        # the part of each polygon
        polygon_parts = []
        for k, (texture_id, triangles) in enumerate(nfsu_mesh.parts):
            if texture_id not in textures and texture_id not in images:
                texture_id = runtime_texture(texture_id, nfsu_mesh)
            name = exporter.name(texture_id)
            for t in triangles:
                if all(i < len(mesh.vertices) for i in t):
                    mesh.polygons.append(list(t))
                    mesh.texture_ids.append(name)
                    polygon_parts.append(k)
        if not mesh.polygons:
            continue
        # a copy of `nfsu_split_by_light_material` draws some parts of the mesh: only the vertices they use
        used = sorted({i for p in mesh.polygons for i in p})
        mesh.remove_orphaned_vertices()
        for sub_mesh, vertex_indices, polygon_indices in mesh.split_by_texture_ids():
            sub_mesh.name = f'{nfsu_mesh.name}__{sub_mesh.texture_id}{nfsu_mesh.object_suffix}'
            scene.sub_meshes.append(sub_mesh)
            if objects is not None:
                key, n = sub_mesh.name, 1
                while key in objects:
                    n += 1
                    key = f'{sub_mesh.name}#{n}'
                objects[key] = NfsuExportedObject(
                    nfsu_mesh,
                    sub_mesh.texture_id,
                    [used[i] for i in vertex_indices],
                    [tuple(p) for p in sub_mesh.polygons],
                    [polygon_parts[i] for i in polygon_indices],
                )

    for texture_id in also:
        exporter.name(texture_id)
    for texture_id, (texture_name, _, alpha_mode) in images.items():
        if exporter.names.get(texture_id) == texture_name:
            exporter.alpha_modes[texture_name] = alpha_mode
    scene.mtl_texture_names = sorted(x for x in set(exporter.names.values()) if x != 'untextured')
    scene.mtl_texture_alpha_modes = exporter.alpha_modes
    return export_scenes([scene], path, settings), exporter


class NfsuExportedObject:
    """An object of `nfsu_meshes_export`'s OBJ: the `mesh` (`NfsuMesh`, a copy of `nfsu_split_by_light_material`) and
    `texture` (the exported texture name) it is of, the `records` of the mesh its vertices are (in the OBJ's order), its
    `faces` (indexes of its vertices) and the part of the mesh (index of `mesh.parts`) each face is of"""

    def __init__(self, mesh: 'NfsuMesh', texture: str, records: List[int], faces: List[tuple], face_parts: List[int]):
        self.mesh = mesh
        self.texture = texture
        self.records = records
        self.faces = faces
        self.face_parts = face_parts


class NfsuBinGeometrySerializer(BaseFileSerializer):
    """NFS Underground / NFSU2 / NFSMW car geometry: every mesh (car part) is exported as one OBJ object per texture,
    named "<mesh name>__<texture name>" (the full mesh name, `nfsu_car_mesh_names`), with its vertex colours (RGBA /
    255) and the game's normals (`nfsu_meshes_export`). Textures are taken from TEXTURES.BIN files of the car and of all cars (see
    `find_nfsu_car_textures`, `NFSU_CAR_TEXTURE_FILES`) and saved to "assets/<texture name>.png"; "model.json" has
    the `game` ("nfsu2", "nfsmw"; NFSU2's shared part files). An NFSU / NFSU2 car (`serializers/misc/nfsu_car.py`,
    `nfsu_car_export`): the meshes under
    their full names, the car skin, the light textures, "car.json" (parts by slot, paints, vinyls, shading, wheels,
    markers) from GLOBALB; `serialize_preview_asset` "skin" composites the skin of other paints and vinyls
    (VINYLS.BIN, `NFSU_CAR_VINYLS`) for the GUI. The export imports back (`deserialize`,
    `serializers/misc/nfsu_car_import.py`)"""

    # the export imports back: the GUI's export has only what the import reads (OBJ + MTL, car.json, assets/)
    ui = UiSerialization('3D files directory', is_directory=True, reversible=True, settings_patch=OBJ_EXPORT_SETTINGS)

    linked_files = NFSU_CAR_TEXTURE_FILES + [
        NFSU2_CARS_FOLDER,
        NFSU2_RIM_TEXTURES,
        NFSU_CAR_VINYLS,
        NFSMW_CAR_ATTRIBUTES,
        NFSU_CAR_EFFECT_TEXTURES,
    ]

    def __init__(self):
        super().__init__(is_dir=True)

    @staticmethod
    def _car_paths(id: str) -> Dict[str, Optional[str]]:
        keys = ('car_textures', 'shared_textures', 'global')
        return {
            **{k: x.path(id) for k, x in zip(keys, NFSU_CAR_TEXTURE_FILES)},
            'cars_folder': NFSU2_CARS_FOLDER.path(id),
            'rim_textures': NFSU2_RIM_TEXTURES.path(id),
            'vinyls': NFSU_CAR_VINYLS.path(id),
            'attributes': NFSMW_CAR_ATTRIBUTES.path(id),
            'effects': NFSU_CAR_EFFECT_TEXTURES.path(id),
        }

    def _is_car(self, id: str, game: str) -> bool:
        """Whether the file is a car's (car.json): an NFSU one, an NFSU2 one of a car type of GLOBALB (not the shared
        part files of CARS/SPOILER, WHEELS...: libraries of meshes)"""
        from serializers.misc.nfsu_car import nfsu_car_data

        if game == 'nfsu':
            return True
        if game not in ('nfsu2', 'nfsmw'):
            return False
        car_data = nfsu_car_data(self._car_paths(id)['global'])
        car = os.path.basename(os.path.dirname(id_to_path(id))).upper()
        return car_data is None or car in car_data.car_types

    def serialize(self, data: dict, path: str, id=None, block=None, **kwargs) -> List[str]:
        import json

        from library.loader import id_to_path
        from resources.blackbox.geometries.nfsu import nfsu_car_mesh_names
        from serializers.misc.nfsu_car import NFSU_CAR_ASSETS, nfsu_car_export

        super().serialize(data, path)

        meshes = nfsu_geometry_meshes(data)
        if id and is_file_id(id) and meshes and self._is_car(id, meshes[0].game):
            return nfsu_car_export(
                data, path, id, self.settings, self._car_paths(id), kwargs.get('objects'), kwargs.get('exported')
            )
        # the names of the car's dummies (their parts)
        names = nfsu_car_mesh_names(data)
        for mesh in meshes:
            mesh.name = names.get(mesh.mesh_id, mesh.name)
        textures = (
            find_nfsu_car_textures(id_to_path(id), [x.path(id) for x in NFSU_CAR_TEXTURE_FILES])
            if id and is_file_id(id)
            else {}
        )
        # the game's normals: a 3D editor keeps them (it writes normals of its own for an OBJ without them)
        paths, exporter = nfsu_meshes_export(
            meshes,
            textures,
            path,
            self.settings,
            normals=True,
            texture_folder=NFSU_CAR_ASSETS,
            objects=kwargs.get('objects'),
        )
        if kwargs.get('exported') is not None:
            kwargs['exported'].update({'textures': textures, 'names': exporter.names, 'images': set()})
        model_path = path_join(path, 'model.json')
        with open(model_path, 'w') as f:
            json.dump({'format_version': 1, 'game': meshes[0].game if meshes else 'nfsu'}, f)
        return paths + [model_path]

    def deserialize(self, file_paths: List[str], id=None, block=None, **kwargs) -> dict:
        """The folder of an export, edited, into the GEOMETRY.BIN loaded under `id` (`serializers/misc/nfsu_car_import.py`):
        only what differs from the export as made now changes. The texture packs it changes (the car's TEXTURES.BIN,
        the shared ones) are left in `deserialize_related` ({id: data}), the summary in `deserialize_report`"""
        from serializers.misc.nfsu_car_import import import_nfsu_car

        data, self.deserialize_related, self.deserialize_report = import_nfsu_car(self, file_paths, id, block)
        return data

    def serialize_preview_asset(self, data: dict, path: str, id: str, block, asset: str, options: dict) -> List[str]:
        """The GUI preview's asset `asset` of an NFSU / NFSU2 car: "skin", the car skin for the choices `options`
        (`nfsu_car_skin_image`), written to "assets/<CAR>_SKIN1_preview.png" of `path`; "part", the meshes
        `options['meshes']` of the NFSU2 shared part file `options['file']` (`nfsu2_shared_part_export`), written to
        "parts/<file>/" of `path`"""
        from library.loader import id_to_path
        from serializers.misc.nfsu_car import (
            NFSU_CAR_ASSETS,
            nfsu2_shared_part_export,
            nfsu_car_data,
            nfsu_car_skin_image,
        )

        paths = self._car_paths(id)
        car = os.path.basename(os.path.dirname(id_to_path(id))).upper()
        if asset == 'part':
            file = str(options.get('file') or '')
            meshes = [str(x) for x in options.get('meshes') or [] if x]
            folder = path_join(path, 'parts', re.sub(r'[^A-Za-z0-9_]', '_', file))
            return nfsu2_shared_part_export(
                car,
                paths['cars_folder'],
                file,
                meshes,
                folder,
                self.settings,
                paths,
            )
        if asset != 'skin':
            raise ValueError(f'No preview asset {asset}')
        image = nfsu_car_skin_image(
            car,
            nfsu_car_data(paths['global']),
            paths['car_textures'],
            paths['shared_textures'],
            paths['vinyls'],
            options,
        )
        if image is None:
            return []
        os.makedirs(path_join(path, NFSU_CAR_ASSETS), exist_ok=True)
        file_path = path_join(path, NFSU_CAR_ASSETS, f'{car}_SKIN1_preview.png')
        image.save(file_path)
        return [file_path]


_NFSU_PACK_INDEX_CACHE: Dict[str, Tuple[tuple, Dict[int, int]]] = {}


def nfsu_bundle_texture_index(path: str) -> Dict[int, int]:
    """Name hash -> index of the top-level texture pack chunk (0xB3300000) of a Black Box chunk bundle file holding the
    texture (the first one), read from the packs' hashes chunks (0x33310002) without parsing the packs; cached until
    the file changes. Empty for a file of no packs"""
    stat = os.stat(path)
    key = (stat.st_mtime_ns, stat.st_size)
    cached = _NFSU_PACK_INDEX_CACHE.get(path)
    if cached and cached[0] == key:
        return cached[1]
    index = {}
    with open(path, 'rb') as f:
        # mapped, not read: a stream file is hundreds of megabytes
        data = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) if stat.st_size else b''

    def chunks(start: int, end: int):
        while start + 8 <= end:
            chunk_id, length = struct.unpack_from('<II', data, start)
            yield chunk_id, start + 8, min(start + 8 + length, end)
            start += 8 + length

    for i, (chunk_id, start, end) in enumerate(chunks(0, len(data))):
        if chunk_id != 0xB3300000:
            continue
        for sub_id, sub_start, sub_end in chunks(start, end):
            if sub_id == 0xB3310000:
                for info_id, info_start, info_end in chunks(sub_start, sub_end):
                    if info_id == 0x33310002:
                        for offset in range(info_start, info_end - 7, 8):
                            index.setdefault(struct.unpack_from('<I', data, offset)[0], i)
    if isinstance(data, mmap.mmap):
        data.close()
    _NFSU_PACK_INDEX_CACHE[path] = (key, index)
    return index


def nfsu_bundle_textures(file_id: str, hashes: set) -> dict:
    """The textures of `hashes` held by the texture packs of the chunk bundle file `file_id` (`nfsu_bundle_texture_index`,
    only the packs holding them parsed): name hash -> (texture info, Direct3D format, data)"""
    from library import require_resource
    from serializers.bitmaps import nfsu_texture_pack_textures

    path = id_to_path(file_id)
    if not os.path.isfile(path):
        return {}
    index = nfsu_bundle_texture_index(path)
    textures = {}
    for pack in sorted({index[x] for x in hashes if x in index}):
        try:
            (_, _, pack_data), _ = require_resource(join_id(file_id, f'chunks/{pack}/data'))
            for info, d3d_format, image_data in nfsu_texture_pack_textures(pack_data):
                textures.setdefault(info['name_hash'], (info, d3d_format, image_data))
        except Exception:
            traceback.print_exc()
    return textures


def nfsu_bundle_animations(file_id: str) -> Dict[int, Tuple[int, List[int]]]:
    """The animated textures (`TextureAnimPack` chunks, `texture_anim_pack_frames`) of a chunk bundle file, only those
    chunks parsed"""
    from library import require_file, require_resource
    from serializers.bitmaps import texture_anim_pack_frames

    path = id_to_path(file_id)
    if not os.path.isfile(path):
        return {}
    animations = {}
    try:
        (_, _, data) = require_file(path)
        for i, chunk in enumerate(data.get('chunks', [])):
            if not isinstance(chunk['data'], dict) or chunk['data'].get('chunk_id') != 0xB0300100:
                continue
            (_, _, animated), _ = require_resource(join_id(file_id, f'chunks/{i}/data'))
            for texture_hash, animation in texture_anim_pack_frames(animated).items():
                animations.setdefault(texture_hash, animation)
    except Exception:
        traceback.print_exc()
    return animations


# the NFSMW effects with a TEXTUREOFFSET, which scroll their textures (speed.exe 0x6c68b0)
NFSMW_SCROLLED_EFFECTS = ('world', 'worldreflect', 'worldnormalmap', 'sky')


def nfsu_texture_shading(info: Optional[dict], game: str) -> dict:
    """How a texture of these texture info values is drawn in "model.json" (speed.exe 0x6c68b0 for NFSMW): `alpha_test`
    (`alpha_usage_type` 1), `blend` ("none" 0, "additive" 2 and 6 (DESTALPHA, ONE), "inverse_multiply" NFSMW's 3 (ZERO,
    INVSRCCOLOR), else "alpha"; the destination alpha of 5 / 6 taken as the source's); NFSMW only: `cull` (the back
    faces of an opaque texture without alpha test and `flags` bit 1 are culled) and `clamp` ([U, V]: clamped where
    `tilable_uv` has no repeat bit)"""
    blend = info['alpha_blend_type'] if info else 0
    alpha_test = bool(info and info['alpha_usage_type'] == 1)
    shading = {
        'alpha_test': alpha_test,
        'blend': (
            'none'
            if not blend
            else 'additive'
            if blend in (2, 6)
            else 'inverse_multiply'
            if blend == 3 and game == 'nfsmw'
            else 'alpha'
        ),
    }
    if game == 'nfsmw' and info:
        shading['cull'] = not blend and not alpha_test and not info['flags'] & 2
        shading['clamp'] = [not info['tilable_uv'] & 1, not info['tilable_uv'] & 2]
    return shading


def nfsu_texture_scroll(info: dict, game: str = 'nfsu') -> Optional[dict]:
    """How NFSU (Speed1.exe 0x40f3d0), NFSU2 (speed2.exe 0x5bcc30, 0x48b450) or NFSMW (speed.exe 0x6c68b0) scrolls a
    texture of these texture info values, None for none: `type` (1 smooth, 2 in steps of `step` seconds, 3 fixed),
    `speed` (texture lengths per second, per step for type 2; S and T: the values / 32768, NFSU2's and NFSMW's / 1024),
    `offset` (type 3); the offset added to the texture coordinates is the fraction of time x speed, of the number of
    whole steps x speed for type 2 (Speed1.exe 0x40ec20, speed2.exe 0x48b450, speed.exe 0x4fd2c0)"""
    scroll_type = info.get('scroll_type', 0)
    if not scroll_type:
        return None
    unit = 32768 if game == 'nfsu' else 1024
    return {
        'type': scroll_type,
        'speed': [info['scroll_speed_s'] / unit, info['scroll_speed_t'] / unit],
        'step': info['scroll_time_step'] / 256,
        'offset': [-info['offset_s'] / unit, -info['offset_t'] / unit],
    }


# NFSU2 draws the triangles of these textures with the runwaylight effect (speed2.exe 0x5c5930): SFX_PULSEBLINKA_BK,
# SFX_PULSEBLINKPLANE_DM, the airport's runway lights
NFSU2_RUNWAY_LIGHT_TEXTURES = {0x06D57415, 0xBD3D01A8}


# the effects of `NfsuMeshController` NFSMW's material effects (`NFSMW_EFFECTS`) are drawn with: the "nofog" variants
# look the same without fog
NFSMW_CONTROLLER_EFFECTS = {
    'WorldShader': 'world',
    'WorldNoFogShader': 'world',
    'WorldReflectShader': 'worldreflect',
    'WorldNormalMap': 'worldnormalmap',
    'NormalMapNoFog': 'worldnormalmap',
    'GlossyWindow': 'glossywindow',
    'billboardshader': 'tree',
    'skyshader': 'sky',
    'WorldBoneShader': 'worldbone',
    'CarShader': 'car',
}


def nfsu_object_effect(mesh: 'NfsuMesh', part: int) -> str:
    """The effect the game draws part `part` of a mesh with: NFSU / NFSU2 the mesh's (`nfsu_mesh_effect`; NFSU2 remaps
    the runway light textures to "runwaylight"), NFSMW its material's (`NFSMW_CONTROLLER_EFFECTS`; speed.exe 0x6da9b0
    remaps it only for other render targets than the screen). The other remaps of NFSU2 (speed2.exe 0x5c5930) follow
    the game's state (headlights, reflections, depth of field) or give the same look without fog (added textures:
    worldnofog); its sky effect skymorph applies to a model "SKYDOME" no file holds"""
    from resources.blackbox.geometries.nfsu import NFSMW_EFFECTS, nfsu_mesh_effect

    if mesh.game == 'nfsmw' and part < len(mesh.materials):
        effect = mesh.materials[part]['effect']
        return NFSMW_CONTROLLER_EFFECTS.get(NFSMW_EFFECTS[effect] if effect < len(NFSMW_EFFECTS) else '', 'world')
    if mesh.game == 'nfsu2' and mesh.parts[part][0] in NFSU2_RUNWAY_LIGHT_TEXTURES:
        return 'runwaylight'
    return nfsu_mesh_effect(mesh.flags)


# the NFSMW effects drawn with the normal and specular maps of their materials (NormalMapTexture, SPECULARMAPTEXTURE)
NFSMW_MAPPED_EFFECTS = ('worldreflect', 'worldnormalmap')


def nfsmw_material_maps(mesh: 'NfsuMesh', part: int) -> Dict[str, int]:
    """Texture ids of the normal and specular maps NFSMW draws part `part` of a mesh with (`normal`, `specular`), none
    for another game or effect"""
    if mesh.game != 'nfsmw' or nfsu_object_effect(mesh, part) not in NFSMW_MAPPED_EFFECTS:
        return {}
    material = mesh.materials[part]
    slots = {'normal': material['normal_texture_index'], 'specular': material['specular_texture_index']}
    return {k: mesh.texture_ids[i] for k, i in slots.items() if i < len(mesh.texture_ids)}


def _nfsu_game_dir(id: str) -> str:
    """The game folder of a resource of an NFSU file in one of its folders (GLOBAL/INGAMEB.BUN, TRACKS/STREAML1RA.BUN)"""
    return os.path.dirname(os.path.dirname(id_to_path(split_id(id)[0] if not is_file_id(id) else id)))


def nfsu_file_texture_hashes(path: Optional[str]) -> set:
    """The name hashes of the textures of an NFSU texture pack file (a chunk bundle, raw or JDLZ-compressed), none for
    None"""
    from library import require_file

    if not path:
        return set()
    try:
        index = nfsu_bundle_texture_index(path)
        if index:
            return set(index)
        return set(find_nfsu_car_textures('', [path]))
    except Exception:
        traceback.print_exc()
        return set()


def _nfsu_solid_texture_needs(id: str) -> Optional[Tuple[set, set]]:
    """`linked_texture_pack_applies` needs of an NFSU mesh descriptor (`NfsuMeshDescriptorChunk`): the textures of its
    texture list the bundle holding it lacks"""
    from library import require_resource

    (_, _, data), _ = require_resource(id)
    textures = find_chunk(data['sub_chunks'], 0x00_13_40_12) if isinstance(data, dict) else None
    hashes = {x['value'] for x in textures['items']} if textures else set()
    file_path = id_to_path(split_id(id)[0])
    held = set(nfsu_bundle_texture_index(file_path)) if os.path.isfile(file_path) else set()
    return hashes - held, set()


def _nfsu_prop_pack_applies(key: str):
    return linked_texture_pack_applies(
        key, lambda: NFSU_PROP_TEXTURE_PACKS, _nfsu_solid_texture_needs, nfsu_file_texture_hashes
    )


def _nfsu_car_game(id: str) -> str:
    """`_nfsu_game` of a car's CARS/<car>/GEOMETRY.BIN"""
    return _nfsu_game(path_to_name(os.path.dirname(id_to_path(id))))


def _nfsu_game(id: str) -> str:
    """The Black Box game of the folder of the file of `id`: "nfsu2" (GLOBAL/InGameCommon.bun), "nfsmw"
    (GLOBAL/attributes.bin), else NFSU's"""
    folder = path_join(_nfsu_game_dir(id), 'GLOBAL')
    if find_file_case_insensitive(path_join(folder, 'InGameCommon.bun')):
        return 'nfsu2'
    return 'nfsmw' if find_file_case_insensitive(path_join(folder, 'attributes.bin')) else 'nfsu'


# the in-game bundle of each game: the race props and the world textures they share
NFSU_INGAME_BUNDLES = {'nfsu': 'INGAMEB.BUN', 'nfsu2': 'InGameCommon.bun', 'nfsmw': 'InGameA.bun'}


def _nfsu2_location_textures(id: str) -> Optional[str]:
    """NFSU2's dynamic textures of the location (TRACKS/LOC<n>DYNTEX.BIN) of a stream file STREAML<n>R<x>.BUN, or the
    only such file of the game for another file"""
    tracks = find_folder_case_insensitive(path_join(_nfsu_game_dir(id), 'TRACKS'))
    if not tracks:
        return None
    match = re.match(r'STREAML(\d+)R', os.path.basename(id_to_path(split_id(id)[0])), re.IGNORECASE)
    if match:
        found = find_file_case_insensitive(path_join(tracks, f'LOC{match.group(1)}DYNTEX.BIN'))
    else:
        names = sorted(x for x in os.listdir(tracks) if re.fullmatch(r'LOC\d+DYNTEX\.BIN', x, re.IGNORECASE))
        found = path_join(tracks, names[0]) if len(names) == 1 else None
    # NFSMW's TRACKS/LOC2DYNTEX.BIN is empty
    return found if found and os.path.getsize(found) else None


NFSU_PROP_TEXTURE_PACKS = [
    LinkedFile(
        'nfsu_ingame_textures',
        'In-game textures',
        '"GLOBAL/INGAMEB.BUN" (NFSU2: "GLOBAL/InGameCommon.bun", NFSMW: "GLOBAL/InGameA.bun"): the props of the races '
        '(markers, barriers) and textures of the world they share',
        lambda id: find_file_case_insensitive(
            path_join(_nfsu_game_dir(id), 'GLOBAL', NFSU_INGAME_BUNDLES[_nfsu_game(id)])
        ),
        applies=_nfsu_prop_pack_applies('nfsu_ingame_textures'),
        formats=BLACKBOX_BUNDLES,
    ),
    LinkedFile(
        'nfsu_global_textures_props',
        'Global textures',
        '"GLOBAL/GLOBALB.LZC" (or ".BUN"): textures every race loads',
        lambda id: next(
            iter(
                find_files_case_insensitive(
                    [
                        path_join(_nfsu_game_dir(id), 'GLOBAL', 'GLOBALB.BUN'),
                        path_join(_nfsu_game_dir(id), 'GLOBAL', 'GLOBALB.LZC'),
                    ]
                )
            ),
            None,
        ),
        applies=_nfsu_prop_pack_applies('nfsu_global_textures_props'),
        formats=BLACKBOX_BUNDLES,
    ),
    LinkedFile(
        'nfsu2_location_textures',
        'Location textures',
        'NFSU2 "TRACKS/LOC<n>DYNTEX.BIN": the dynamic textures of the location (the race map, signs)',
        _nfsu2_location_textures,
        applies=_nfsu_prop_pack_applies('nfsu2_location_textures'),
        formats=BLACKBOX_BUNDLES,
    ),
    LinkedFile(
        'nfsu_race_textures',
        'Race textures',
        'NFSU "TRACKS/TEX<race>TRACK.BIN": the textures of one race (signs, banners), picked in the editor',
        lambda id: None,
        applies=lambda id: _nfsu_game(id) == 'nfsu' and _nfsu_prop_pack_applies('nfsu_race_textures')(id),
        optional=True,
        formats=BLACKBOX_BUNDLES,
    ),
]


def nfsu_part_shading(
    mesh: 'NfsuMesh',
    part: int,
    textures: dict,
    animations: Dict[int, Tuple[int, List[int]]],
    texture_file: Callable[[int], Optional[str]],
) -> dict:
    """How the game draws part `part` of a mesh, for `NfsuMeshController` ("model.json" `objects`): `effect`
    (`nfsu_object_effect`); `alpha_test`, `blend` and for NFSMW `cull` and `clamp` (`nfsu_texture_shading` of its
    texture's info, `textures`: name hash -> (texture info, ...)); `scroll` (`nfsu_texture_scroll`) of a texture of an
    effect that scrolls; NFSMW `normal_map` / `specular_map`: the exported names of the material's maps
    (`nfsmw_material_maps`); `animation` (`animations`: name hash -> (fps, frame hashes)): `fps` and the exported names
    of its `frames`. `texture_file(name hash)`: the exported name of a texture (written if it was not), None when no
    pack holds it"""
    texture_id = mesh.parts[part][0]
    effect = nfsu_object_effect(mesh, part)
    info = textures[texture_id][0] if texture_id in textures else None
    shading = {'effect': effect, **nfsu_texture_shading(info, mesh.game)}
    scrolled = NFSMW_SCROLLED_EFFECTS if mesh.game == 'nfsmw' else ('world', 'runwaylight')
    scroll = nfsu_texture_scroll(info, mesh.game) if info and effect in scrolled else None
    if scroll:
        shading['scroll'] = scroll
    for key, x in nfsmw_material_maps(mesh, part).items():
        name = texture_file(x)
        if name:
            shading[f'{key}_map'] = name
    if texture_id in animations and texture_id in textures:
        fps, hashes = animations[texture_id]
        shading['animation'] = {'fps': fps, 'frames': [texture_file(x) for x in hashes]}
    return shading


class NfsuSolidSerializer(BaseFileSerializer):
    """NFS Underground mesh descriptor (`NfsuMeshDescriptorChunk`, a prop or scenery object of a geometry pack in a
    chunk bundle) in its own coordinates (`nfsu_meshes_export`), textured from the texture packs of the bundle holding
    it and the linked ones (`NFSU_PROP_TEXTURE_PACKS`), with "model.json" for the GUI's game shading
    (`NfsuMeshController`): `game` ("nfsu", "nfsu2", "nfsmw": `NfsuMesh.game`; NFSU2's world effects do not double the
    alpha and test it against 0x5f, NFSMW's are lit), `objects` (exported object name -> `effect`,
    `nfsu_object_effect`; `alpha_test`, `blend` and for NFSMW `cull` and `clamp`: `nfsu_texture_shading`; `scroll`:
    `nfsu_texture_scroll` of a texture of an effect that scrolls; NFSMW `normal_map` / `specular_map`: the exported
    names of the material's maps, written to "textures/" (`nfsmw_material_maps`); `animation`: the texture's animation
    of its bundle,
    `nfsu_bundle_animations`: `fps` and the exported names of its `frames`, written to "textures/") and `texture_names`
    (name hash -> exported name, for the polygon properties)"""

    ui = MODEL_UI
    linked_files = NFSU_PROP_TEXTURE_PACKS

    def __init__(self):
        super().__init__(is_dir=True)

    def serialize(self, data: dict, path: str, id=None, block=None, **kwargs) -> List[str]:
        import json

        super().serialize(data, path, id, block, **kwargs)
        meshes = nfsu_geometry_meshes({'chunks': [{'data': data}]})
        needed = {texture_id for mesh in meshes for texture_id, _ in mesh.parts if texture_id is not None}
        needed |= {x for mesh in meshes for k in range(len(mesh.parts)) for x in nfsmw_material_maps(mesh, k).values()}
        bundle_id = split_id(id)[0] if id and not is_file_id(id) else None
        animations = nfsu_bundle_animations(bundle_id) if bundle_id else {}
        frames = {x for texture_id in needed if texture_id in animations for x in animations[texture_id][1]}
        textures = nfsu_bundle_textures(bundle_id, needed | frames) if bundle_id else {}
        packs = [x.path(id) for x in NFSU_PROP_TEXTURE_PACKS if x.is_used_by(id)] if id else []
        for texture_id, texture in find_nfsu_car_textures('', [x for x in packs if x]).items():
            textures.setdefault(texture_id, texture)
        paths, exporter = nfsu_meshes_export(meshes, textures, path, self.settings, name='model', normals=True)
        drawn = dict(exporter.names)

        def texture_file(texture_id: int) -> Optional[str]:
            # a texture no object is drawn with (an animation frame, an NFSMW normal or specular map), written to
            # "textures/" on its first use; None when no texture pack holds it
            name = exporter.name(texture_id)
            return name if name != 'untextured' else None

        objects = {}
        for mesh in meshes:
            for part, (texture_id, _) in enumerate(mesh.parts):
                # named as `nfsu_meshes_export` names the object: the run time texture of one no pack holds, the
                # mesh's suffix
                drawn_id = (
                    texture_id if texture_id in textures else nfsmw_car_runtime_texture(texture_id, mesh.name, textures)
                )
                key = f'{mesh.name}__{drawn.get(drawn_id, "untextured")}{mesh.object_suffix}'
                objects[key] = nfsu_part_shading(mesh, part, textures, animations, texture_file)
        names = exporter.names
        model_path = path_join(path, 'model.json')
        with open(model_path, 'w') as f:
            json.dump(
                {
                    'format_version': 1,
                    'game': meshes[0].game if meshes else 'nfsu',
                    'objects': objects,
                    'texture_names': {
                        str(texture_id): name for texture_id, name in names.items() if name != 'untextured'
                    },
                },
                f,
                indent=2,
            )
        return paths + [model_path]


def fce_part_lod_prefix(part_index: int) -> str:
    """Level of detail of a car.fce part, by its index: "hp" (high-poly), "mp" (medium-poly), "lp" (low-poly) or
    "tp" (tiny)"""
    if part_index in (0, 1, 2, 3, 4, 12):
        return 'hp'
    if 5 <= part_index <= 9:
        return 'mp'
    if part_index == 10:
        return 'lp'
    if part_index == 11:
        return 'tp'
    return 'part'


# FCE models other than cars whose parts are levels of detail, by file name: the level of each part. nfs3.exe loads
# CONE.FCE at the race start (0x493ef0) and draws one of its parts at the cones of the slices around the camera by
# their distance (0x494170): part 0 (`ConeH`) closer than 25 m, part 1 (`ConeM`) closer than 50 m, part 2 (`ConeL`)
# up to 100 m. NFS4's `Data/GameArt/cone.fce` (FCE4) has the same parts; nfs4.exe loads no cone (no reference to the
# name)
FCE_LOD_MODELS = {'cone.fce': ('hp', 'mp', 'lp')}


def fce_lod_model_prefix(part_index: int, file_name: str | None) -> str:
    """Level of detail of a part of an FCE model other than a car (`FCE_LOD_MODELS`), else 'part'"""
    levels = FCE_LOD_MODELS.get((file_name or '').lower(), ())
    return levels[part_index] if part_index < len(levels) else 'part'


def is_fce_car_file(file_name: str | None) -> bool:
    """Whether an FCE file is a car model: car.fce, NFS4's upgrade levels car1.fce..car3.fce"""
    return re.fullmatch(r'car\d*\.fce', (file_name or '').lower()) is not None


def fce4_part_lod_prefix(part_name: str) -> str:
    """Level of detail of a FCE4 car.fce part, by its name (":HB", ":MLFW", ...): "hp" (high-poly), "mp"
    (medium-poly), "lp" (low-poly) or "tp" (tiny). Optional parts ":O*" (interior, driver, mirrors etc.) belong to
    high-poly model"""
    name = part_name.upper()
    if not name.startswith(':'):
        return 'part'
    if name.startswith(':O'):
        return 'hp'
    return {'H': 'hp', 'M': 'mp', 'L': 'lp', 'T': 'tp'}.get(name[1:2], 'part')


# FCE4 parts whose vertices nfs4.exe moves to their damaged positions (Car_DamageVisual 0x44a510 ->
# Fce_DamageVertices 0x4ed390)
FCE4_DAMAGED_PARTS = (':HB', ':MB', ':LB', ':OL', ':OT')
# FCE4 parts nfs4.exe draws the chrome pass over (Render_CarParts 0x50dd60: CarDraw_Part 0x4f0e00 with the chrome
# texture of Render_CarChrome 0x50d6f0, for the part names of the tables 0x5bed14.. at body LOD 0..2 only: the bodies of
# the high, medium and low levels, never ":TB"). The wheels, the brakes and the driver (":OD", ":OH", ":OND",
# CarDraw_PartNoChrome 0x4f1120) have none
FCE4_CHROME_PARTS = (':HB', ':MB', ':LB', ':OC', ':ODL', ':OLM', ':ORM', ':OS', ':OT', ':OL')
# FCE4 parts with vertices turned by nfs4.exe: the steering wheel of ":OD" (about Z), the head ":OH" (about Y)
FCE4_TURNING_PARTS = (':OD', ':OH')
# FCE4 triangle flag bits of the windows (`Fce4Triangle.flags`): (bit, flag name)
FCE4_WINDOW_FLAG_BITS = [
    (5, 'window'),
    (6, 'front_window'),
    (7, 'left_window'),
    (8, 'back_window'),
    (9, 'right_window'),
    (10, 'broken_window'),
]
# the window sides of the FCE4 triangle flags bits 6..9
FCE4_WINDOW_SIDES = [(6, 'front'), (7, 'left'), (8, 'back'), (9, 'right')]


def fce4_window_class(flags: int) -> Tuple[Tuple[str, ...], bool] | None:
    """Window class of a FCE4 triangle by its flags: (sides, breaks away), None for a triangle that is no window.
    nfs4.exe (Fce_BreakWindows 0x4ed0e0): a window triangle has one of the bits 5..9 (0x3e0); a hit cracks every window
    triangle of the part sharing a side (bits 6..9: front, left, back, right) with a window triangle with a damaged
    vertex, and stops drawing those with bit 10 ("breaks away") of a side hit hard"""
    if not flags & 0x3E0:
        return None
    return tuple(side for bit, side in FCE4_WINDOW_SIDES if flags & (1 << bit)), bool(flags & 0x400)


FCE_TEXTURES_FOLDER = LinkedFile(
    'fce_textures_folder',
    'Textures folder',
    "The TGA files of the folder of an FCE outside a car.viv: `<model>0N.tga` are the model's texture pages (all of "
    'them in name order without such files)',
    lambda id: os.path.dirname(id_to_path(id)) or '.',
    folder=True,
    applies=is_file_id,
)


def _fce_art_path(id: str) -> Optional[str]:
    """`<model>.art` next to the FCE file `id`, any case"""
    path = id_to_path(id)
    return find_file_case_insensitive(os.path.splitext(path)[0] + '.art')


FCE_ART_TEXTURES = LinkedFile(
    'fce_art_textures',
    'Texture pages (.art)',
    'The texture pages of an FCE file of several pages, or without `<model>00.tga`: `<model>.art` next to it '
    '(`FceArtTextures`)',
    _fce_art_path,
    applies=is_file_id,
    formats=('FceArtTextures',),
)


def _fce_file_name(id: str) -> Optional[str]:
    """The name of the FCE file `id`: its item name in the archive (car.viv), else its file name"""
    from library import require_resource

    item_id = parse_item_id(id)
    if item_id:
        (_, _, archive_data), _ = require_resource(item_id[0])
        children = (archive_data or {}).get('children', [])
        return children[item_id[1]]['alias'] if item_id[1] < len(children) else None
    return os.path.basename(id_to_path(id)) if is_file_id(id) else None


# the SFX.FSH images the games draw a car's lights with (Sfx_LoadTextures: nfs3 0x4d5370, nfs4 0x533a80): `glw3` the
# glow of every light (Fx_GlowSprite: nfs3 0x492370, nfs4 0x4e3020), `glw1` the headlight beams in fog
# (Fx_HeadlightBeam: nfs3 0x492980, nfs4 0x4e3610)
FCE_LIGHT_TEXTURE_NAMES = ('glw3', 'glw1')

FCE3_LIGHT_TEXTURES = LinkedFile(
    'fce3_light_textures',
    'Light textures (SFX.FSH)',
    "The game's `GameData/Render/Pc/SFX.FSH`: the images nfs3.exe draws a car's lights with, `glw3` (the glow of "
    'every light) and `glw1` (the headlight beams in fog), exported as `assets/glw3.png` and `assets/glw1.png`',
    _game_file_above('Render', 'Pc', 'SFX.FSH'),
    applies=lambda id: is_fce_car_file(_fce_file_name(id)),
    formats=SHPI_IMAGES,
)
FCE4_LIGHT_TEXTURES = LinkedFile(
    'fce4_light_textures',
    'Light textures (SFX.FSH)',
    "The game's `Data/GameArt/SFX.FSH`: the images nfs4.exe draws a car's lights with, `glw3` (the glow of every "
    'light) and `glw1` (the headlight beams in fog), exported as `assets/glw3.png` and `assets/glw1.png`',
    _game_file_above('GameArt', 'SFX.FSH'),
    applies=lambda id: is_fce_car_file(_fce_file_name(id)),
    formats=SHPI_IMAGES,
)


def fce_alpha_key_mask(image: Image.Image) -> Image.Image:
    """Alpha 0 transparent, any other value opaque: the 1555 alpha bit nfs3.exe makes of a texel (Car_ConvertTexture
    0x49cd00)"""
    return image.getchannel('A').point(lambda a: 0 if a == 0 else 255)


def fce_art_page_image(page: dict) -> Optional[Image.Image]:
    """An `FceArtPage` as an RGBA image (its alpha as stored), None for a page without a texture (a size of 0)"""
    import numpy as np

    width, height = page['width'], page['height']
    if not width or not height:
        return None
    texels = np.frombuffer(page['texels'], np.uint8).reshape(height, width, 4)
    return Image.fromarray(np.ascontiguousarray(texels[:, :, [2, 1, 0, 3]]), 'RGBA')


def fce_vertex_normal(normals: list, positions: list, triangles: list, index: int) -> List[float]:
    """The normal of vertex `index` of an FCE part (`normals`, `positions`: the part's tables) as stored, or where it is
    not finite (NFS4's cone.fce: NaN at the centre of its base) the mean of the unit normals of the part's `triangles`
    using it, on the side the files' normals are (their triangles are clockwise about them); zero for none"""
    from library.spatial_edit import add_vector, polygon_unit_normal, unit_vector

    normal = [normals[index][k] for k in ('x', 'y', 'z')]
    if all(math.isfinite(c) for c in normal):
        return normal
    total = [0.0, 0.0, 0.0]
    for triangle in triangles:
        corners = triangle['vertex_indices']
        if index in corners and all(0 <= i < len(positions) for i in corners):
            side = polygon_unit_normal([[positions[i][k] for k in ('x', 'y', 'z')] for i in corners])
            if side is not None:
                add_vector(total, side)
    unit = unit_vector(total)
    return [-c for c in unit] if unit else [0.0, 0.0, 0.0]


class FceArtTexturesSerializer(BaseFileSerializer):
    """An `.art` file to a folder of `<page>.png` (the alpha as stored; a page without a texture is left out)"""

    ui = DIRECTORY_UI

    def __init__(self):
        super().__init__(is_dir=True)

    def serialize(self, data: dict, path: str, id=None, block=None, **kwargs) -> List[str]:
        super().serialize(data, path)
        output = []
        for index, page in enumerate(data['pages']):
            image = fce_art_page_image(page)
            if image is not None:
                file_path = path_join(path, f'{index}.png')
                image.save(file_path)
                output.append(file_path)
        return output


def _find_fce_siblings(id: str) -> Tuple[Optional[str], List[Tuple[str, bytes]]]:
    """Finds file name of FCE model and its TGA textures: TGA items of the same BIGF archive (car.viv), or TGA files
    of `FCE_TEXTURES_FOLDER` (the folder of the FCE file). Returns (FCE file name, list of (texture name without
    extension, TGA bytes) sorted by name)"""
    from library import require_resource

    if not id:
        return None, []
    file_name = None
    textures = []
    item_id = parse_item_id(id)
    if item_id:
        (_, _, archive_data), _ = require_resource(item_id[0])
        children = (archive_data or {}).get('children', [])
        if item_id[1] < len(children):
            file_name = children[item_id[1]]['alias']
        for child in children:
            alias = child['alias'] or ''
            item_data = (child['item'] or {}).get('data')
            if alias.lower().endswith('.tga') and isinstance(item_data, bytes):
                textures.append((alias[:-4], item_data))
    elif is_file_id(id):
        file_name = os.path.basename(id_to_path(id))
        directory = FCE_TEXTURES_FOLDER.path(id)
        for sibling in sorted(os.listdir(directory)) if directory and os.path.isdir(directory) else []:
            if sibling.lower().endswith('.tga'):
                with open(path_join(directory, sibling), 'rb') as f:
                    textures.append((sibling[:-4], f.read()))
    return file_name, sorted(textures, key=lambda x: x[0].lower())


class Fce3GeometrySerializer(BaseFileSerializer):
    ui = MODEL_UI
    linked_files = [FCE_TEXTURES_FOLDER, FCE_ART_TEXTURES, FCE3_LIGHT_TEXTURES]
    # the textures of the car's lights (a car model only)
    light_textures: Optional[LinkedFile] = FCE3_LIGHT_TEXTURES
    # FCE3 texture V goes from bottom to top of the texture, FCE4 from top to bottom
    v_from_bottom = True
    # True: the part positions go to the `.meta` and the OBJ's extra JSON as `fcePartPositions`
    export_part_positions = False

    def __init__(self):
        super().__init__(is_dir=True)

    def _part_prefix(self, part_index: int, part_name: str, file_name: str | None) -> str:
        # role of car.fce part is defined by its index
        if is_fce_car_file(file_name):
            return fce_part_lod_prefix(part_index)
        return fce_lod_model_prefix(part_index, file_name)

    def _vertex_tables(self, data: dict, is_car: bool) -> List[Tuple[str, str, str]]:
        """Mesh variants to export: list of (mesh name suffix, name of vertex positions table, name of the normals
        table or None)"""
        return [('', 'vertices', 'normals')]

    # mesh name suffix and node extras of a triangle's chrome. nfs3.exe draws a second, environment mapped pass over
    # the body (part 0) triangles but "matte" ones (CarDraw_QueuePolys 0x49dbf0): vertex color 0x7f7f7f7f, "high_chrome"
    # 0xffffffff; nfs4.exe over the `FCE4_CHROME_PARTS` the same way (CarDraw_QueuePolys 0x4f0a70: no pass with poly
    # flag 4 = "matte", the high colour with flag 8 = "high_chrome"). FceCarMeshController reads the "fceChrome" extras
    CHROME_CLASSES = {
        'normal': ('', {'fceChrome': 'normal'}),
        'high': ('_high_chrome', {'fceChrome': 'high'}),
        'none': ('_matte', {'fceChrome': 'none'}),
    }

    def _chrome_class(self, triangle) -> str | None:
        """Key of `CHROME_CLASSES` for a triangle of a `_chrome_part`"""
        if triangle['flags']['matte']:
            return 'none'
        return 'high' if triangle['flags']['high_chrome'] else 'normal'

    def _chrome_part(self, part_name: str, is_car: bool) -> bool:
        """Whether a part's triangles are split by `_chrome_class`. FCE3: every part (nfs3.exe draws the chrome over
        part 0 only, which FceCarMeshController picks). The normals of `_vertex_tables` go to every part: both games
        light the vertices by them"""
        return True

    def _glb_game_normals(self, name_suffix: str) -> bool:
        """Whether the meshes of a `_vertex_tables` variant get their normals as the GLB `_GAME_NORMAL` too (the OBJ
        always has them as `vn`)"""
        return True

    def _window_class(self, triangle) -> tuple | None:
        """Window class of a triangle, a key of `_window_class_extras`; None: not a window or no windows in the
        format"""
        return None

    def _window_class_extras(self, window_class) -> Tuple[str, dict | None]:
        """Mesh name suffix and node extras of a `_window_class`"""
        return '', None

    def _morph_target_tables(
        self, data: dict, part_name: str, name_suffix: str, is_car: bool
    ) -> List[Tuple[str, str, str]]:
        """Morph targets of the meshes of a part's variant (`_vertex_tables` suffix): list of (target name, name of
        the vertex positions table it moves the vertices to, name of the normals table there or None; the normals go
        to the GLB as `_GAME_NORMAL_<TARGET>`)"""
        return []

    def _vertex_turns(self, data: dict, part_index: int, part_name: str, name_suffix: str) -> List[bool] | None:
        """For the meshes of a part's variant: per part vertex, True when the game turns it with the part (exported as
        `_FCE_TURNS`), None: no turning vertices"""
        return None

    def _art_textures(self, id: str, data: dict, file_name: Optional[str], textures) -> Optional[list]:
        """The texture pages of `<model>.art` (`FCE_ART_TEXTURES`) as `_export_textures` takes them, None for the TGA
        files: nfs3.exe (Car_LoadModel 0x49d450) loads `<model>00.tga` for a model of one texture page when there is
        one, else the pages of the .art"""
        from resources.eac.geometries import FceArtTextures

        stem = (file_name or '').rsplit('.', 1)[0]
        if data['num_arts'] == 1 and any(name.lower() == f'{stem}00'.lower() for name, _ in textures):
            return None
        art_path = FCE_ART_TEXTURES.path(id) if FCE_ART_TEXTURES.is_used_by(id) else None
        art = require_resource_as(path_to_name(art_path), FceArtTextures) if art_path else None
        if art is None:
            return None
        art_stem = os.path.splitext(os.path.basename(art_path))[0]
        return [
            (f'{art_stem}_{k}', lambda page=page: fce_art_page_image(page)) for k, page in enumerate(art[2]['pages'])
        ]

    def _export_textures(self, path: str, textures) -> List[Optional[str]]:
        """Exports the texture pages, (name, function giving the RGBA image or None for none), to PNG. Returns the
        texture name of every texture page, None for one without a texture. A texel of alpha 0 is transparent
        (`fce_alpha_key_mask`: the car textures' wheel rims, tiny level of detail and underside, the officers' green
        badge backgrounds of their .art pages), the others opaque"""
        names = []
        for name, load in textures:
            name = re.sub(r'[^0-9A-Za-z_-]', '_', name) or 'texture'
            try:
                image = load()
            except Exception:
                traceback.print_exc()
                image = None
            if image is None:
                names.append(None)
                continue
            # alpha channel of car textures is a paint mask but for 0. FCE3 (nfs3.exe 0x49cd00, car texture upload):
            # 1..127 primary color, 128..254 secondary color, 255 the texel as it is, 0 a texel without the 1555 alpha
            # bit, which the game draws transparent (every car polygon is blended by texel alpha x vertex alpha,
            # 0x4b59f0). Kept in a separate file for the paint (nfs-three-lib fce3TexelColor)
            image.save(path_join(path, f'assets/{name}_paint_mask.png'))
            image.putalpha(fce_alpha_key_mask(image))
            image.save(path_join(path, f'assets/{name}.png'))
            names.append(name)
        return names

    def _export_light_textures(self, path: str, id: str):
        """`assets/<name>.png` of the `FCE_LIGHT_TEXTURE_NAMES` images of `light_textures`, as they are"""
        from serializers import ImageSerializer

        sfx_path = self.light_textures.path(id) if self.light_textures.is_used_by(id) else None
        shpi = require_resource_as(path_to_name(sfx_path), ShpiBlock) if sfx_path else None
        for alias, item in fsh_images_by_alias(shpi, FCE_LIGHT_TEXTURE_NAMES).items():
            image = fsh_image(item)
            if image is not None:
                ImageSerializer.save_png(image, path_join(path, f'assets/{alias}.png'))

    def serialize(self, data: dict, path: str, id=None, block=None, **kwargs) -> List[str]:
        super().serialize(data, path)
        os.makedirs(path_join(path, 'assets'), exist_ok=True)
        from io import BytesIO

        file_name, textures = _find_fce_siblings(id)
        # texture page N of model <name>.fce is <name>0N.tga (car.fce: car00.tga, car1.fce: car100.tga, dash.fce:
        # dash00.tga). If there are no such files, all TGA files in alphabetical order are texture pages
        stem = re.escape((file_name or '').rsplit('.', 1)[0])
        own_textures = [x for x in textures if stem and re.fullmatch(stem + r'\d\d', x[0], re.IGNORECASE)]
        art_pages = self._art_textures(id, data, file_name, textures)
        # nfs3.exe makes the texture of the rows as stored, the TGA origin left aside (Car_LoadTexture 0x49d320): V
        # from the first row, the bottom of a car's TGA, the top of an .art page
        v_from_bottom = self.v_from_bottom and art_pages is None
        if art_pages is not None:
            texture_pages = self._export_textures(path, art_pages)
        else:
            tga_pages = [
                (name, lambda tga=tga: Image.open(BytesIO(tga)).convert('RGBA'))
                for name, tga in own_textures or textures
            ]
            texture_pages = self._export_textures(path, tga_pages)
        is_car = is_fce_car_file(file_name)
        if is_car and self.light_textures:
            self._export_light_textures(path, id)

        scene = Scene()
        scene.name = 'body'
        scene.obj_name = 'geometry'
        scene.mtl_name = 'material'
        alpha_modes = {}
        vertex_tables = self._vertex_tables(data, is_car)
        # mesh name -> 1 (turns) or 0 per face corner, in the order the OBJ writes the faces and their corners
        fce_turns = {}
        part_positions = {}

        for part_index in range(min(data['num_parts'], 64)):
            part_name = data['part_names'][part_index].split('\x00')[0]
            mesh_name = f'{self._part_prefix(part_index, part_name, file_name)}_{part_index}'
            sanitized_name = re.sub(r'[^0-9A-Za-z-]+', '_', part_name).strip('_')
            if sanitized_name:
                mesh_name += f'_{sanitized_name}'
            first_vertex = data['part_first_vertex'][part_index]
            num_vertices = data['part_num_vertices'][part_index]
            first_triangle = data['part_first_triangle'][part_index]
            triangles = data['triangles'][first_triangle : first_triangle + data['part_num_triangles'][part_index]]
            position = data['part_positions'][part_index]
            # in the export axes, as the vertices (y and z swapped)
            part_positions[mesh_name] = [position['x'], position['z'], position['y']]
            chrome_part = self._chrome_part(part_name, is_car)

            def part_table(table):
                return data[table][first_vertex : first_vertex + num_vertices]

            triangle_classes = {}
            for triangle in triangles:
                key = (self._chrome_class(triangle) if chrome_part else None, self._window_class(triangle))
                triangle_classes.setdefault(key, []).append(triangle)
            for (name_suffix, vertex_table, normal_table), ((chrome_class, window_class), class_triangles) in (
                (t, c) for t in vertex_tables for c in triangle_classes.items()
            ):
                vertices = part_table(vertex_table)
                normals = part_table(normal_table) if normal_table else None
                class_suffix, class_properties = self.CHROME_CLASSES.get(chrome_class, ('', None))
                window_suffix, window_properties = self._window_class_extras(window_class)
                properties = {**(class_properties or {}), **(window_properties or {})}
                morph_tables = [
                    (target, part_table(table), part_table(target_normals) if target_normals else None)
                    for target, table, target_normals in self._morph_target_tables(data, part_name, name_suffix, is_car)
                ]
                turns = self._vertex_turns(data, part_index, part_name, name_suffix)
                # per mesh vertex: the delta to each morph target's position and the normal there, whether it turns
                morph_deltas = {target: [] for target, _, _ in morph_tables}
                morph_normals = {target: [] for target, _, target_normals in morph_tables if target_normals}
                vertex_turns = []
                mesh = Mesh()
                mesh.name = mesh_name
                mesh.pivot_offset = (-position['x'], -position['y'], -position['z'])
                corner_map = {}
                for triangle in class_triangles:
                    if any(vi < 0 or vi >= len(vertices) for vi in triangle['vertex_indices']):
                        continue
                    page = triangle['tex_page']
                    texture_id = (texture_pages[page] if 0 <= page < len(texture_pages) else None) or 'untextured'
                    if triangle['flags']['semi_transparent'] and texture_id != 'untextured':
                        texture_id += '_translucent'
                        alpha_modes[texture_id] = 'blend'
                    polygon = []
                    for vi, u, v in zip(triangle['vertex_indices'], triangle['u'], triangle['v']):
                        key = (vi, u, v)
                        if key not in corner_map:
                            corner_map[key] = len(mesh.vertices)
                            vertex = vertices[vi]
                            mesh.vertices.append([vertex['x'], vertex['y'], vertex['z']])
                            mesh.vertex_uvs.append([u, 1 - v if v_from_bottom else v])
                            if normals is not None:
                                mesh.vertex_normals.append(fce_vertex_normal(normals, vertices, triangles, vi))
                            for target, target_vertices, target_normals in morph_tables:
                                moved = target_vertices[vi]
                                morph_deltas[target].append([moved[k] - vertex[k] for k in ('x', 'y', 'z')])
                                if target_normals:
                                    morph_normals[target].append(
                                        fce_vertex_normal(target_normals, target_vertices, triangles, vi)
                                    )
                            if turns is not None:
                                vertex_turns.append(turns[vi])
                        polygon.append(corner_map[key])
                    mesh.polygons.append(polygon)
                    mesh.texture_ids.append(texture_id)
                    if triangle['flags']['no_cull']:
                        mesh.polygons.append(polygon[::-1])
                        mesh.texture_ids.append(texture_id)
                if not mesh.polygons:
                    continue
                for sub_mesh, vertex_indices, _ in mesh.split_by_texture_ids():
                    sub_mesh.name = (
                        mesh_name
                        + (f'__{sub_mesh.texture_id}' if sub_mesh.texture_id != 'untextured' else '')
                        + class_suffix
                        + window_suffix
                        + name_suffix
                    )
                    if properties:
                        scene.object_properties[sub_mesh.name] = properties
                    sub_mesh.morph_targets = {
                        target: [deltas[i] for i in vertex_indices] for target, deltas in morph_deltas.items()
                    }
                    sub_mesh.morph_target_normals = {
                        target: [target_normals[i] for i in vertex_indices]
                        for target, target_normals in morph_normals.items()
                    }
                    sub_mesh.glb_game_normals = self._glb_game_normals(name_suffix)
                    if turns is not None:
                        sub_mesh_turns = [vertex_turns[i] for i in vertex_indices]
                        # three.js: geometry attribute `_fce_turns`, 1 or 0
                        sub_mesh.vertex_byte_attributes['_FCE_TURNS'] = [[255 if t else 0] for t in sub_mesh_turns]
                        # three.js OBJLoader makes a vertex of every face corner, in file order
                        fce_turns[sub_mesh.name] = [
                            1 if sub_mesh_turns[i] else 0 for polygon in sub_mesh.polygons for i in polygon
                        ]
                    sub_mesh.change_axes(new_y='z', new_z='y', pivot=True)
                    scene.sub_meshes.append(sub_mesh)

        for dummy_index in range(min(data['num_dummies'], 16)):
            position = data['dummy_positions'][dummy_index]
            scene.dummies.append(
                {
                    'name': data['dummy_names'][dummy_index].split('\x00')[0] or f'dummy_{dummy_index}',
                    'position': [position['x'], position['z'], position['y']],
                }
            )

        # header field `half_size` as it is, in the game's axes (x right, y up, z forward), NOT in the GLB / dummy axes
        # (x right, y forward, z up: FCE y and z swapped, see `change_axes` above). nfs3.exe copies it into the car's
        # game setup entry and uses it as the half extents of the car's box in every collision (car + 0x114). NFS4:
        # the same field at FCE4 header +0x4c, which nfs4.exe's Car_Reset (0x4448d0) copies into the game setup entry
        # and passes to the car's rigid body setup (0x4f4a20) as its half extents
        half_size = data['half_size']
        scene.meta_extras = {
            'collisionHalfSize': {'x': half_size['x'], 'y': half_size['y'], 'z': half_size['z']},
            'fceColors': self._fce_colors(data),
        }
        if self.export_part_positions:
            scene.meta_extras['fcePartPositions'] = part_positions
            scene.extras['fcePartPositions'] = part_positions
        if fce_turns:
            scene.extras['fceTurns'] = fce_turns
        # the image of each texture page (`tex_page`), `assets/<name>.png` (None, a page past them: untextured), and where
        # V starts on them, for the GUI's polygon properties
        scene.extras['fceTexturePages'] = texture_pages
        scene.extras['fceTextureVFromBottom'] = v_from_bottom
        scene.mtl_texture_names = sorted({m.texture_id for m in scene.sub_meshes if m.texture_id != 'untextured'})
        scene.mtl_texture_path_func = lambda name: f'assets/{name.removesuffix("_translucent")}.png'
        scene.mtl_texture_alpha_modes = {name: alpha_modes.get(name, 'cutout') for name in scene.mtl_texture_names}
        if is_car:
            # as nfs-web draws FCE cars: unlit, texels unfiltered
            scene.unlit = True
            scene.texture_filter = 'nearest'
        return export_scenes([scene], path, self.settings)

    @staticmethod
    def _color_list(data, key: str, count: int):
        return [
            {k: c[k] for k in ('hue', 'saturation', 'brightness', 'transparency')} for c in data[key][: max(count, 0)]
        ]

    def _fce_colors(self, data):
        # the car's paints, FCE colors as they are (HSB + transparency, 0..255). nfs3.exe paints color set i with
        # primary i and secondary i (the secondary of the primary nearest to the picked color, 0x49d240), see
        # fce3TexelColor in nfs-three-lib
        return {
            'primary': self._color_list(data, 'primary_colors', data['num_primary_colors']),
            'secondary': self._color_list(data, 'secondary_colors', data['num_secondary_colors']),
        }


class Fce4GeometrySerializer(Fce3GeometrySerializer):
    # the texture pages as nfs3.exe picks them (`_art_textures`): nfs4.exe's Fce_LoadModel 0x4efb80 loads
    # `<model>00.tga` for a model of one page when the file is there, else the pages of `<model>.art` (0x4ef730); the
    # pursuit objects HayBale / Median (0x522780) and the flare (0x4302a0) read their .art the same way
    linked_files = [FCE_TEXTURES_FOLDER, FCE_ART_TEXTURES, FCE4_LIGHT_TEXTURES]
    light_textures = FCE4_LIGHT_TEXTURES
    # nfs4.exe turns a TGA's rows top side up (MrC_ObjectInitTGA 0x4ef920: by the image descriptor) and takes an .art
    # page's as stored (0x4ef730), both from the top: V from the top
    v_from_bottom = False
    # the pivots nfs4.exe turns ":OS", ":OD" and ":OH" about
    export_part_positions = True

    def _window_class(self, triangle) -> tuple | None:
        flags = triangle['flags']
        return fce4_window_class(sum(1 << bit for bit, name in FCE4_WINDOW_FLAG_BITS if flags.get(name)))

    def _window_class_extras(self, window_class) -> Tuple[str, dict | None]:
        if window_class is None:
            return '', None
        sides, breaks_away = window_class
        suffix = '_window' + ''.join(f'_{side}' for side in sides) + ('_breakaway' if breaks_away else '')
        return suffix, {'fceWindow': {'sides': list(sides), 'breaksAway': breaks_away}}

    def _morph_target_tables(
        self, data: dict, part_name: str, name_suffix: str, is_car: bool
    ) -> List[Tuple[str, str, str]]:
        # nfs4.exe blends the vertices of these parts from the undamaged to the damaged positions, and their normals
        # from the undamaged to the damaged normals by the same weight (Fce_DamageVertices 0x4ed390: header tables
        # +0x2c / +0x34 -> +0x14, +0x30 / +0x38 -> +0x18; called for these parts only by Car_DamageVisual 0x44a510;
        # Fce_ApplyDamageWeights 0x4ed8a0 the same). Only for a model with damaged positions, as the "_damaged" copies
        if not name_suffix and part_name.upper() in FCE4_DAMAGED_PARTS and len(self._vertex_tables(data, is_car)) > 1:
            return [('damaged', 'damaged_vertices', 'damaged_normals')]
        return []

    def _vertex_turns(self, data: dict, part_index: int, part_name: str, name_suffix: str) -> List[bool] | None:
        # ":OD": the steering wheel's vertices turn with the steering, ":OH": the head turns; animation flag bit 2: the
        # vertex stays put
        if name_suffix or part_name.upper() not in FCE4_TURNING_PARTS:
            return None
        first_vertex = data['part_first_vertex'][part_index]
        flags = data['animation_flags'][first_vertex : first_vertex + data['part_num_vertices'][part_index]]
        return [not (flag & 4) for flag in flags]

    def _fce_colors(self, data):
        # color set i: primary, interior, secondary and driver hair color i
        count = data['num_colors']
        return {
            key: self._color_list(data, f'{key}_colors', count)
            for key in ('primary', 'interior', 'secondary', 'driver_hair')
        }

    def _part_prefix(self, part_index: int, part_name: str, file_name: str | None) -> str:
        # role of car.fce part is defined by its name
        if is_fce_car_file(file_name):
            return fce4_part_lod_prefix(part_name)
        return fce_lod_model_prefix(part_index, file_name)

    def _vertex_tables(self, data: dict, is_car: bool) -> List[Tuple[str, str, str]]:
        # crashed car model is exported as a copy of every mesh, "<mesh>_damaged": nfs4.exe damages car models only
        # (Car_DamageVisual 0x44a510 from Crash_Sparks, Fce_ApplyDamageWeights 0x4ed8a0 from the car setup), the
        # damaged positions of the others (HayBale.fce) are unused. The lighting and the chrome pass read the `normals`
        # table (CarDraw_Part 0x4f0e00 -> CarDraw_LightVertices 0x4f0860, CarDraw_EnvMapUVs 0x4f09d0: header +0x18),
        # the copies get the damaged ones
        if is_car and data['damaged_vertices'] != data['vertices']:
            return [('', 'vertices', 'normals'), ('_damaged', 'damaged_vertices', 'damaged_normals')]
        return [('', 'vertices', 'normals')]

    def _chrome_part(self, part_name: str, is_car: bool) -> bool:
        return is_car and part_name.upper() in FCE4_CHROME_PARTS

    def _glb_game_normals(self, name_suffix: str) -> bool:
        # the damaged normals reach the GLB as `_GAME_NORMAL_DAMAGED` of the undamaged meshes of the parts nfs4.exe
        # damages (`_morph_target_tables`); the "_damaged" copies keep them in the OBJ only
        return not name_suffix


def eagl_texture_archive_name(model_file_name: str) -> str:
    """FSH file with textures of NFS6 EAGL model: "<x>g.o" uses "<x>.fsh" ("levelG.o" -> "level.fsh", "skyg.o" ->
    "sky.fsh"), track compartments ("compNN.o") use "track.fsh", car models ("car.o", "carRigid.o", "carM.o", "shadow.o"
    in car.viv) use "car.fsh" """
    name = os.path.basename(model_file_name or '').lower()
    if name.startswith('car') or name == 'shadow.o':
        return 'car.fsh'
    if name.endswith('g.o') and not name.startswith('comp'):
        return name[:-3] + '.fsh'
    return 'track.fsh'


def _find_bigf_child(archive_id: str, alias: str) -> Optional[str]:
    from library import require_resource

    (_, _, archive_data), _ = require_resource(archive_id)
    for i, child in enumerate((archive_data or {}).get('children', [])):
        if (child['alias'] or '').lower() == alias.lower():
            return join_id(archive_id, 'children', str(i), 'item', 'data')
    return None


def nfs6_actor_texture_archive_name(model_path: str) -> Optional[str]:
    """FSH file with the textures of an NFS6 actor model ("actors/<actor>/Model<m>/model.o"), None for a model which is
    no actor's. NFSHP2.exe 0x401000 reads "Tex<t>.fsh" next to it, t the "textureNumber" of the actor's definition
    "actors/ActorDef/<name>.adf" ("[actor]": "actorName", "modelNumber"): of the first one (by file name) naming this
    actor and model, "Tex1.fsh" (as the car drivers, 0x42e490) without one"""
    folder = os.path.dirname(model_path)
    model = re.fullmatch(r'model(\d+)', os.path.basename(folder), re.IGNORECASE)
    if not model or os.path.basename(model_path).lower() != 'model.o':
        return None
    actor = os.path.basename(os.path.dirname(folder))
    definitions = find_folder_case_insensitive(path_join(os.path.dirname(os.path.dirname(folder)), 'ActorDef'))
    from library.utils.file_utils import find_files_case_insensitive

    for definition in find_files_case_insensitive([path_join(definitions, '*.adf')]) if definitions else []:
        ini = _read_nfs6_ini(definition)
        section = next((x for x in (ini.sections() if ini else []) if x.lower() == 'actor'), None)
        if (
            section
            and ini.get(section, 'actorName', fallback='').strip().lower() == actor.lower()
            and _nfs6_ini_number(ini, section, 'modelNumber', integer=True) == int(model.group(1))
        ):
            return f'Tex{_nfs6_ini_number(ini, section, "textureNumber", integer=True) or 0}.fsh'
    return 'Tex1.fsh'


def _eagl_model_texture_archive_name(id: str) -> str:
    _, file_name, file_path = _eagl_model_location(id)
    return nfs6_actor_texture_archive_name(file_path) or eagl_texture_archive_name(file_name)


def _eagl_own_archive_textures(id: str) -> Optional[str]:
    """Id of the FSH item with the textures of the NFS6 EAGL model `id` in the model's own BIGF archive (models in
    "persist.viv", car models in "car.viv"), None for none"""
    item_id = parse_item_id(id)
    return _find_bigf_child(item_id[0], _eagl_model_texture_archive_name(id)) if item_id else None


def _eagl_texture_files(id: str) -> List[str]:
    """Files with the FSH of the textures of NFS6 EAGL model `id` (`eagl_texture_archive_name`): the FSH file next to
    the model, then "persist.viv" holding it next to the model or in the parent folder (track compartments in the
    track folder, "levelG.o" in a "levelNN" sub-folder)"""
    fsh_name = _eagl_model_texture_archive_name(id)
    file_path = id_to_path(id)
    directory = os.path.dirname(file_path)
    files = [_find_sibling_file(file_path, fsh_name)]
    for folder in [directory, os.path.dirname(directory)]:
        viv_path = _find_sibling_file(path_join(folder, 'persist.viv'), 'persist.viv')
        try:
            if viv_path and _find_bigf_child(path_to_name(viv_path), fsh_name):
                files.append(viv_path)
        except Exception:
            traceback.print_exc()
    return files


NFS6_MODEL_TEXTURES = LinkedFile(
    'nfs6_model_textures',
    'Textures',
    'The FSH of the model\'s textures ("<x>g.o": "<x>.fsh", track compartments: "track.fsh", an actor\'s '
    '"Model<m>/model.o": "Tex<t>.fsh" of its ".adf"), next to it or in a "persist.viv" next to it or one folder up',
    _eagl_texture_files,
    applies=lambda id: _eagl_own_archive_textures(id) is None,
    offer=lambda id: _find_files_next_to(id_to_path(id), '*.fsh'),
    # an FSH, or the "persist.viv" holding it
    formats=SHPI_IMAGES + ('BigfBlock',),
)


def _is_nfs6_car(id: str) -> bool:
    from library import require_resource
    from resources.eac.geometries.nfs6 import read_eagl_meshes

    (_, _, data), _ = require_resource(id)
    return is_eagl_car_model(read_eagl_meshes(data))


def _nfs6_car_sibling(file_name: str):
    """A `LinkedFile.find` of the file `file_name` next to the car's car.viv"""
    return lambda id: _find_sibling_file(_eagl_model_location(id)[2], file_name)


NFS6_CAR_SKINS = LinkedFile(
    'nfs6_car_skins',
    'Skins',
    '"skin.viv" next to the car\'s "car.viv": the paint jobs, an FSH each with the "skin" image (`skins.json`)',
    _nfs6_car_sibling('skin.viv'),
    applies=_is_nfs6_car,
    formats=('BigfBlock',),
)
NFS6_CAR_INI = LinkedFile(
    'nfs6_car_ini',
    'Car data',
    '"vehicle.ini" next to the car\'s "car.viv": the colour names of the skins and their specular lighting, the '
    'vehicle type, the specular hot spot, the light glows (`skins.json`, `lighting.json`)',
    _nfs6_car_sibling('vehicle.ini'),
    applies=_is_nfs6_car,
    formats=('Nfs6VehicleIni',),
)
NFS6_CAR_ENVIRONMENT_MAP = LinkedFile(
    'nfs6_car_environment_map',
    'Environment map',
    '"Cars/common.fsh": its "refl" image, the sphere map of the car\'s materials, and the light glow shapes '
    '("0001".., `lighting.json`)',
    lambda id: find_file_case_insensitive(
        path_join(os.path.dirname(os.path.dirname(_eagl_model_location(id)[2])), 'common.fsh')
    ),
    applies=_is_nfs6_car,
    formats=SHPI_IMAGES,
)
NFS6_TRACKS_FOLDER = LinkedFile(
    'nfs6_tracks_folder',
    'Tracks folder',
    'The game\'s "tracks" folder (next to "Cars"): the light ("levelNN/lighting.ini") and environment map '
    '("staticenvmap.fsh") of each location (`lighting.json`)',
    lambda id: find_folder_case_insensitive(
        path_join(os.path.dirname(os.path.dirname(os.path.dirname(_eagl_model_location(id)[2]))), 'tracks')
    ),
    folder=True,
    applies=_is_nfs6_car,
)


def find_eagl_texture_archive(id: str) -> Optional[Tuple[str, ShpiBlock, dict]]:
    """Finds FSH file with textures of NFS6 EAGL model with given resource id: in the same BIGF archive (models in
    "persist.viv"), else in the file of `NFS6_MODEL_TEXTURES` (an FSH file, or "persist.viv" holding it). Returns (id,
    block, data) of SHPI or None"""
    if not id:
        return None
    try:
        fsh_id = _eagl_own_archive_textures(id)
        if fsh_id is None:
            file_path = NFS6_MODEL_TEXTURES.path(id)
            if not file_path:
                return None
            file_id = path_to_name(file_path)
            shpi = require_resource_as(file_id, ShpiBlock)
            if shpi is not None:
                return shpi
            fsh_id = _find_bigf_child(file_id, _eagl_model_texture_archive_name(id))
        return require_resource_as(fsh_id, ShpiBlock) if fsh_id else None
    except Exception:
        traceback.print_exc()
        return None


def fsh_images_by_alias(archive: Optional[Tuple[str, ShpiBlock, dict]], aliases) -> Dict[str, tuple]:
    """The first image of each of `aliases` in the SHPI archive `archive` ((FSH id, block, data), None: no images), in
    the archive's order: alias -> (image data, image block, image id) for `fsh_image`. Aliases match as they are (the
    games look them up so: NFS5 common.fsh has a road texture `spik` besides the glare `SPIK`)"""
    if archive is None:
        return {}
    fsh_id, shpi_block, shpi_data = archive
    images = {}
    for index, child, item_block, item_data in shpi_block.items(shpi_data, EacImage):
        if child['alias'] in aliases and child['alias'] not in images:
            images[child['alias']] = (item_data, item_block, join_id(fsh_id, 'children', str(index), 'item', 'data'))
    return images


def fsh_image(image: tuple, png: bool = False) -> Optional[Image.Image]:
    """An image of `fsh_images_by_alias` as the converter exports it: RGBA, with `png` as it is saved to PNG
    (`ImageSerializer.to_png_image`: an 8Bit image indexed); None when it can't be decoded (its error printed)"""
    from serializers import ImageSerializer

    image_data, image_block, image_id = image
    try:
        if png:
            return ImageSerializer().to_png_image(image_data, image_block, image_id)
        return ImageSerializer().to_image(image_data, image_block, image_id)
    except Exception:
        traceback.print_exc()
        return None


def export_fsh_textures(
    archive: Optional[Tuple[str, ShpiBlock, dict]], aliases, path: str, name_prefix: str = ''
) -> Tuple[Dict[str, str], Dict[str, str]]:
    """Saves images with given aliases from SHPI archive to "<path>/textures/<name_prefix><alias>.png". Returns
    alias -> texture name and texture name -> alpha mode"""
    from serializers import ImageSerializer

    if archive is None:
        return {}, {}
    images = fsh_images_by_alias(archive, set(aliases))
    os.makedirs(path_join(path, 'textures'), exist_ok=True)
    names, alpha_modes = {}, {}
    for alias in aliases:
        image = fsh_image(images[alias], png=True) if alias in images else None
        if image is None:
            continue
        name = name_prefix + eagl_texture_file_name(alias)
        ImageSerializer.save_png(image, path_join(path, f'textures/{name}.png'))
        names[alias] = name
        alpha_modes[name] = texture_alpha_mode(image)
    return names, alpha_modes


def eagl_vertex_colors(mesh) -> List[List[float]]:
    """RGBA (0..1, the bytes / 255) of the vertex colours of an EAGL mesh (`EaglMesh.colors`), empty when its vertex
    format has none"""
    if not mesh.colors or len(mesh.colors) != len(mesh.vertices):
        return []
    return rgba_floats(mesh.colors).tolist()


def eagl_sub_meshes(
    meshes, texture_names: Dict[str, str], mesh_name_prefix: str, pivot=(0, 0, 0), normals: bool = False
) -> List[SubMesh]:
    """One SubMesh per EAGL mesh, textured with its main texture, in game coordinates relative to `pivot`, with the
    vertex colours of its vertex format (`eagl_vertex_colors`: the track compartments' and props' baked lighting, the
    sky's colours), with `normals` the normals of a vertex format with them. Mesh names end with "_<texture name>"
    (texture names have no "_")"""
    sub_meshes = []
    for i, m in enumerate(meshes):
        if not m.triangles:
            continue
        sm = SubMesh()
        sm.texture_id = texture_names.get(m.main_texture) or 'untextured'
        sm.name = f'{mesh_name_prefix}{i}_{sm.texture_id}'
        sm.vertices = [[v[0] - pivot[0], v[1] - pivot[1], v[2] - pivot[2]] for v in m.vertices]
        uvs = m.main_uvs
        sm.vertex_uvs = [[u, v] for (u, v) in uvs] if uvs else [[0, 0]] * len(m.vertices)
        sm.vertex_colors = eagl_vertex_colors(m)
        if normals and len(m.normals) == len(m.vertices):
            sm.vertex_normals = [list(n) for n in m.normals]
        sm.polygons = [list(t) for t in m.triangles]
        sub_meshes.append(sm)
    return sub_meshes


def eagl_mesh_to_export(mesh: SubMesh):
    """An EAGL model's mesh (game axes: `eagl_sub_meshes`, `nfs6_car_scene`) in the export's axes (`eagl_to_export`:
    X right, Y forward, Z up), its triangles in the export's corner order"""
    mesh.change_axes(new_y='-z', new_z='y')
    mesh.polygons = [p[::-1] for p in mesh.polygons]


class EaglModelSerializer(BaseFileSerializer):
    ui = MODEL_UI
    linked_files = [NFS6_MODEL_TEXTURES, NFS6_CAR_SKINS, NFS6_CAR_INI, NFS6_CAR_ENVIRONMENT_MAP, NFS6_TRACKS_FOLDER]

    def __init__(self):
        super().__init__(is_dir=True)

    def serialize(self, data: dict, path: str, id=None, block=None, **kwargs) -> List[str]:
        from resources.eac.geometries.nfs6 import read_eagl_meshes

        super().serialize(data, path)
        meshes = read_eagl_meshes(data)
        if is_eagl_car_model(meshes):
            return self._serialize_car(data, meshes, path, id)
        archive = find_eagl_texture_archive(id)
        texture_names, alpha_modes = export_fsh_textures(
            archive, {m.main_texture for m in meshes if m.main_texture}, path
        )
        scene = Scene(
            name='model',
            obj_name='geometry',
            mtl_name='material',
            # the game's normals (actors: OBJ `vn`), which the model editor edits
            sub_meshes=eagl_sub_meshes(meshes, texture_names, 'mesh_', normals=True),
            mtl_texture_names=list(texture_names.values()),
            mtl_texture_path_func=lambda name: f'textures/{name}.png',
            mtl_texture_alpha_modes=alpha_modes,
        )
        for mesh in scene.sub_meshes:
            eagl_mesh_to_export(mesh)
        return export_scenes([scene], path, self.settings)

    def _serialize_car(self, data: dict, meshes, path: str, id) -> List[str]:
        import json

        scene, skins = nfs6_car_scene(data, meshes, path, id)
        # game axes: X right, Y up, car front at -Z. Exported: X right, Y forward, Z up
        for mesh in scene.sub_meshes:
            eagl_mesh_to_export(mesh)
        for dummy in scene.dummies:
            dummy['position'] = eagl_to_export(dummy['position'])
        paths = export_scenes([scene], path, self.settings)
        skins_path = path_join(path, 'skins.json')
        with open(skins_path, 'w') as f:
            json.dump(skins, f, indent=2)
        lighting_path = path_join(path, 'lighting.json')
        with open(lighting_path, 'w') as f:
            json.dump(nfs6_car_lighting(id, path), f, indent=2)
        return paths + [skins_path, lighting_path]


def _eagl_model_location(id: str) -> Tuple[Optional[str], Optional[str], str]:
    """(BIGF archive id or None, model file name, path of the file on disk) of NFS6 model with given resource id"""
    from library import require_resource
    from library.loader import id_to_path

    item_id = parse_item_id(id)
    if not item_id:
        return None, os.path.basename(id_to_path(id or '')), id_to_path(id or '')
    (_, _, archive_data), _ = require_resource(item_id[0])
    children = (archive_data or {}).get('children', [])
    alias = children[item_id[1]]['alias'] if item_id[1] < len(children) else None
    return item_id[0], alias, id_to_path(id)


def nfs6_car_part_lod_prefix(geometry_name: str) -> str:
    """Level of detail of NFS6 car geometry, by its name: "hp" (high-poly) for full-detail parts, "mp" (medium-poly)
    for "MIDLOD_Shape" and "*_LOD_WHEEL_*" wheels, "lp" (low-poly) for other "*LOD*" geometries
    ("ALPHA_OPAQUE_LODShape"). The game's geomdata.ini gives them as levels of detail (drawn while lodoff < L <= lodon,
    L = 100 x (1 - camera distance / D), D = 100 m, 50 m at the lowest graphics detail): hp from 100 to 65, mp from 65
    to 50 (wheels to 10), lp below 50"""
    name = (geometry_name or '').upper()
    if 'MIDLOD' in name or 'LOD_WHEEL' in name:
        return 'mp'
    if 'LOD' in name:
        return 'lp'
    return 'hp'


def _read_nfs6_ini(file_path: Optional[str]) -> Optional[ConfigParser]:
    """NFS6 ini file (vehicle.ini, lighting.ini) or None. Comments start with "'" or "//" """
    if not file_path:
        return None
    ini = ConfigParser(strict=False, interpolation=None, comment_prefixes=("'", '//', ';', '#'))
    try:
        with open(file_path, encoding='latin-1') as f:
            ini.read_string(f.read())
    except OSError, ConfigParserError:
        traceback.print_exc()
        return None
    return ini


def _nfs6_ini_number(ini: Optional[ConfigParser], section: str, option: str, integer: bool = False):
    """Value of an ini option as NFSHP2.exe's ini readers parse it (0x527560 int, 0x527650 float: the number at the
    start, "-691.71f" is -691.71), None if the section (any case) or the option is missing"""
    section = next((x for x in (ini.sections() if ini else []) if x.lower() == section.lower()), None)
    if section is None or not ini.has_option(section, option):
        return None
    match = re.match(
        r'\s*[-+]?\d+' if integer else r'\s*[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?', ini.get(section, option)
    )
    if not match:
        return None
    return int(match.group(0)) if integer else float(match.group(0))


# vehicle.ini [skin*] keys of the specular lighting, read by NFSHP2.exe 0x42f240 into the car's skin record
NFS6_SKIN_SPECULAR_KEYS = [
    ('specular_red', True),
    ('specular_green', True),
    ('specular_blue', True),
    ('specular_paint_exponent', False),
    ('specular_glass_exponent', False),
    ('specular_rubber_exponent', False),
    ('specular_sun_intensity', True),
]


def nfs6_skin_specular(ini: Optional[ConfigParser], skin_name: str) -> Optional[Dict[str, float]]:
    """Specular lighting of a skin: the keys NFS6_SKIN_SPECULAR_KEYS of its vehicle.ini section ([skin00]..[skin19],
    [skinhp], [skincop]), None when the game has none for it: NFSHP2.exe 0x42f240 reads a section only when it has
    "specular_red", and stops at the first [skinNN] without it (the later ones are not read). A missing key is
    left out (the game keeps what the record had)"""
    match = re.fullmatch(r'skin(\d\d)', skin_name.lower())
    if match:
        if int(match.group(1)) >= 20:
            return None
        names = [f'skin{i:02d}' for i in range(int(match.group(1)) + 1)]
    else:
        names = [skin_name]
    if any(_nfs6_ini_number(ini, name, 'specular_red', integer=True) is None for name in names):
        return None
    values = {key: _nfs6_ini_number(ini, skin_name, key, integer=integer) for key, integer in NFS6_SKIN_SPECULAR_KEYS}
    return {key: value for key, value in values.items() if value is not None}


def find_nfs6_car_skins(id: str) -> List[Tuple[str, str, Optional[dict], Tuple[str, ShpiBlock, dict]]]:
    """Skins of NFS6 car: FSH files of "skin.viv" next to car's "car.viv" (`NFS6_CAR_SKINS`: "skin00.fsh", ...,
    "skinhp.fsh" for the hot pursuit version, "skincop.fsh"), each has a "skin" image. Returns list of (skin name,
    label, specular lighting (`nfs6_skin_specular`), (FSH id, block, data)), label is "color_id" of [skinNN] section
    of "vehicle.ini" next to car.viv (`NFS6_CAR_INI`: "red", "silver", ...) or skin name"""
    from library import require_resource

    skin_viv = NFS6_CAR_SKINS.path(id)
    if not skin_viv:
        return []
    ini = _read_nfs6_ini(NFS6_CAR_INI.path(id))
    labels = {}
    if ini:
        labels = {x.lower(): ini.get(x, 'color_id') for x in ini.sections() if ini.has_option(x, 'color_id')}
    skins = []
    try:
        (archive_id, _, archive_data), _ = require_resource(path_to_name(skin_viv))
        for i, child in enumerate((archive_data or {}).get('children', [])):
            alias = child['alias'] or ''
            if not alias.lower().endswith('.fsh'):
                continue
            shpi = require_resource_as(join_id(archive_id, 'children', str(i), 'item', 'data'), ShpiBlock)
            if shpi is not None:
                name = alias[:-4]
                skins.append((name, labels.get(name.lower(), name), nfs6_skin_specular(ini, name), shpi))
    except Exception:
        traceback.print_exc()
    return skins


def nfs6_car_skeleton_id(id: str) -> Optional[str]:
    """Resource id of "skeleton.o" in the same car.viv as the NFS6 car model `id`, or next to the model file; None
    without one"""
    from library.loader import path_to_name

    archive_id, _, file_path = _eagl_model_location(id)
    skeleton_id = _find_bigf_child(archive_id, 'skeleton.o') if archive_id else None
    if skeleton_id is None:
        skeleton_path = _find_sibling_file(file_path, 'skeleton.o')
        skeleton_id = path_to_name(skeleton_path) if skeleton_path else None
    return skeleton_id


def _find_nfs6_car_skeleton(id: str):
    """Bones of "skeleton.o" of the car model (`nfs6_car_skeleton_id`)"""
    from library import require_resource
    from resources.eac.geometries.nfs6 import read_eagl_skeleton

    try:
        skeleton_id = nfs6_car_skeleton_id(id)
        if skeleton_id is None:
            return []
        (_, _, skeleton_data), _ = require_resource(skeleton_id)
        return read_eagl_skeleton(skeleton_data) if skeleton_data else []
    except Exception:
        traceback.print_exc()
        return []


def _nfs6_fsh_file(file_path: Optional[str]) -> Optional[Tuple[str, ShpiBlock, dict]]:
    """(id, block, data) of an FSH file on disk, None if it is not one"""
    from library.loader import path_to_name

    if not file_path:
        return None
    try:
        return require_resource_as(path_to_name(file_path), ShpiBlock)
    except Exception:
        traceback.print_exc()
        return None


# environment map textures of the car export, "textures/environment/<name>.png"
NFS6_ENVIRONMENT_MAP_DIR = 'environment'
# light glow textures of the car export, "textures/glows/<shape>.png"
NFS6_LIGHT_GLOW_DIR = 'glows'
# vehicle.ini sections of the light groups and their "light_groups" keys, in the order of NFSHP2.exe's group table
# 0x693370 (the group index of VehicleLightGlow_ReadGroup 0x430cf0)
NFS6_LIGHT_GROUPS = [
    ('brakelights', 'brake'),
    ('coplights', 'cop'),
    ('headlights', 'head'),
    ('reverselights', 'reverse'),
]


def _nfs6_ini_string(ini: Optional[ConfigParser], section: str, option: str) -> Optional[str]:
    """Value of an ini option (section in any case), None if missing"""
    section = next((x for x in (ini.sections() if ini else []) if x.lower() == section.lower()), None)
    if section is None or not ini.has_option(section, option):
        return None
    return ini.get(section, option).strip()


def nfs6_car_light_glows(ini: Optional[ConfigParser]) -> Tuple[List[dict], Dict[str, List[dict]]]:
    """The light glows of a car's vehicle.ini as NFSHP2.exe reads them (VehicleLightGlow_Load 0x4307c0):
    - glows ([lightglows] glow_num sections [lightglow0].., 0x430900): "shape" (glow_shape, the texture name in
      Cars/common.fsh, "" for none), "size" ([glow_sizex, glow_sizey] in m), "color" ([glow_red, glow_green,
      glow_blue, glow_alpha], 0..255), "flash_frequency" (glow_flashfreq in s, 0 = steady); a missing key is 0.
      glow_fadeonangle is left out: the drawing 0x430fa0 sets it from the group
    - groups (`NFS6_LIGHT_GROUPS`, 0x430cf0): [<group>] glow_num entries {"bone": attach_bone<n> (from 1, the skeleton
      bone the glow is drawn at, missing: "unknown.bone"), "glow": attach_glow<n> (index into the glows, missing: 0)}
    """
    glows = []
    for i in range(_nfs6_ini_number(ini, 'lightglows', 'glow_num', integer=True) or 0):
        section = f'lightglow{i}'

        def number(key, integer=False):
            return _nfs6_ini_number(ini, section, key, integer=integer) or 0

        glows.append(
            {
                'shape': _nfs6_ini_string(ini, section, 'glow_shape') or '',
                'size': [number('glow_sizex'), number('glow_sizey')],
                'color': [number(f'glow_{x}', integer=True) & 0xFF for x in ('red', 'green', 'blue', 'alpha')],
                'flash_frequency': number('glow_flashfreq'),
            }
        )
    groups = {}
    for section, key in NFS6_LIGHT_GROUPS:
        groups[key] = [
            {
                'bone': _nfs6_ini_string(ini, section, f'attach_bone{n}') or 'unknown.bone',
                'glow': _nfs6_ini_number(ini, section, f'attach_glow{n}', integer=True) or 0,
            }
            for n in range(1, (_nfs6_ini_number(ini, section, 'glow_num', integer=True) or 0) + 1)
        ]
    return glows, groups


def nfs6_car_lighting(id: str, path: str) -> dict:
    """What NFSHP2.exe lights a car with (vertex shaders of the EASVehicle* microcodes in EAGL/eaglrm.o, constants
    set by 0x412f00 / 0x4134c0 and 0x431d30), written as "lighting.json" next to "skins.json":
    - "vehicle_type": [vehicletype] "type" of the car's vehicle.ini ("primary", "traffic")
    - "specular_hotspot_exponent": [effects] of vehicle.ini (racers and cops only; null if missing)
    - "environment_map": Cars/common.fsh "refl", the sphere map the car's materials are bound to (gTextureEnviro,
      0x4127b0), which the frontend draws
    - "locations": per tracks/<location> folder: [ambientsky], [ambientground], [sun] (color, "position_x/y/z" in the
      track's axes) of its lighting.ini (levelNN folders, the lowest one: all levels have the same) as 0..255 ints,
      and "environment_map": the first image of its staticenvmap.fsh, which replaces gTextureEnviro in a race at
      graphics detail 1..3 (0x412bc0, 0x431280)
    - "light_glows", "light_groups": the light glows of vehicle.ini (`nfs6_car_light_glows`), each glow with
      "texture": its shape's image of Cars/common.fsh (the pack of the vehicle renderer +0x13308 the glows look their
      shape up in, 0x4313c0), null without it
    Environment maps are saved to "<path>/textures/environment/", glow shapes to "<path>/textures/glows/", paths
    relative to `path`. The files are the linked files `NFS6_CAR_INI`, `NFS6_CAR_ENVIRONMENT_MAP`,
    `NFS6_TRACKS_FOLDER`"""
    ini = _read_nfs6_ini(NFS6_CAR_INI.path(id))
    vehicle_type = None
    if ini:
        section = next((x for x in ini.sections() if x.lower() == 'vehicletype'), None)
        if section and ini.has_option(section, 'type'):
            vehicle_type = ini.get(section, 'type').strip().lower()
    os.makedirs(path_join(path, 'textures', NFS6_ENVIRONMENT_MAP_DIR), exist_ok=True)

    def export_first_image(archive, name, alias=None) -> Optional[str]:
        if archive is None:
            return None
        aliases = [c['alias'] for c in archive[2]['children']]
        alias = alias if alias in aliases else (aliases[0] if aliases and alias is None else None)
        if alias is None:
            return None
        names, _ = export_fsh_textures(archive, [alias], path, name_prefix=f'{NFS6_ENVIRONMENT_MAP_DIR}/{name}-')
        return f'textures/{names[alias]}.png' if alias in names else None

    common = _nfs6_fsh_file(NFS6_CAR_ENVIRONMENT_MAP.path(id))
    glows, groups = nfs6_car_light_glows(ini)
    if glows:
        os.makedirs(path_join(path, 'textures', NFS6_LIGHT_GLOW_DIR), exist_ok=True)
    glow_names, _ = export_fsh_textures(
        common, sorted({x['shape'] for x in glows if x['shape']}), path, name_prefix=f'{NFS6_LIGHT_GLOW_DIR}/'
    )
    for glow in glows:
        glow['texture'] = f'textures/{glow_names[glow["shape"]]}.png' if glow['shape'] in glow_names else None
    lighting = {
        'vehicle_type': vehicle_type,
        'specular_hotspot_exponent': _nfs6_ini_number(ini, 'effects', 'specular_hotspot_exponent'),
        'environment_map': export_first_image(common, 'common', 'refl'),
        'locations': [],
        'light_glows': glows,
        'light_groups': groups,
    }
    tracks_dir = NFS6_TRACKS_FOLDER.path(id)
    for location in sorted(os.listdir(tracks_dir)) if tracks_dir else []:
        location_dir = path_join(tracks_dir, location)
        if not os.path.isdir(location_dir):
            continue
        levels = sorted(x for x in os.listdir(location_dir) if re.fullmatch(r'level\d+', x.lower()))
        lighting_ini = next(
            (p for p in (find_file_case_insensitive(path_join(location_dir, x, 'lighting.ini')) for x in levels) if p),
            None,
        )
        if not lighting_ini:
            continue
        location_ini = _read_nfs6_ini(lighting_ini)

        def color(section):
            return [_nfs6_ini_number(location_ini, section, key, integer=True) or 0 for key in ('red', 'green', 'blue')]

        file_name = re.sub(r'[^0-9A-Za-z-]', '-', location)
        lighting['locations'].append(
            {
                'name': location,
                'ambient_sky': color('ambientsky'),
                'ambient_ground': color('ambientground'),
                'sun': color('sun'),
                'sun_position': [
                    _nfs6_ini_number(location_ini, 'sun', f'position_{axis}') or 0.0 for axis in ('x', 'y', 'z')
                ],
                'environment_map': export_first_image(
                    _nfs6_fsh_file(find_file_case_insensitive(path_join(location_dir, 'staticenvmap.fsh'))), file_name
                ),
            }
        )
    return lighting


# NFS6 car microcodes (`EaglMesh.shader`) -> "eaglShader" property of the exported meshes
NFS6_CAR_SHADERS = {
    'EASVehiclePaint': 'paint',
    'EASVehicleRubber': 'rubber',
    'EASVehicleGlass': 'glass',
    'EASVehicleGeneric': 'generic',
}


def nfs6_car_blend(geometry_name: str) -> str:
    """How NFSHP2.exe blends a car geometry, by its name (0x42e880, the same substrings): "trans" for "ALPHA_TRANS"
    (source alpha / inverse source alpha), "add" for "ALPHA_ADD" (source alpha / one), both drawn after the opaque
    ones without writing depth (0x413890), else "opaque". The EASVehiclePaint, Rubber and Generic microcodes draw
    opaque whatever the name (blend one / zero)"""
    name = geometry_name or ''
    if 'ALPHA_ADD' in name:
        return 'add'
    if 'ALPHA_TRANS' in name:
        return 'trans'
    return 'opaque'


def nfs6_car_scene(data: dict, meshes, path: str, id: str) -> Tuple[Scene, List[dict]]:
    """Scene of NFS6 car model with its textures in "<path>/textures": car.fsh images by alias, "skin.png" is the
    first skin, every skin is also saved as "skins/<skin name>-skin.png". Texture alpha is the reflection mask of the
    EASVehicle* microcodes (environment and specular, see Nfs6CarMeshController), so the textures keep it and their
    materials are "opaque" (MTL alpha_mode). Mesh names are "<lod>_<geometry index>_<geometry name>", with game
    normals; properties (`Scene.object_properties`): "eaglShader" (`NFS6_CAR_SHADERS`), "eaglBlend"
    (`nfs6_car_blend`) and for glass, which takes its color from the vertices, "eaglVertexAlpha" (the most common
    vertex alpha, 0..1: an OBJ has no vertex alpha) and the vertex colors (RGBA). Dummies are the bones of car's
    skeleton.o. Returns the scene (game axes) and the skins: list of {"name", "label", "texture", "specular"
    (`nfs6_skin_specular`, null if none)}"""
    from collections import Counter

    from resources.eac.geometries.nfs6 import is_eagl_dummy_bone

    texture_path = path_join(path, 'textures')
    os.makedirs(path_join(texture_path, 'skins'), exist_ok=True)
    texture_names, _ = export_fsh_textures(
        find_eagl_texture_archive(id),
        {m.main_texture for m in meshes if m.main_texture and m.main_texture != 'skin'},
        path,
    )
    skins = []
    for name, label, specular, archive in find_nfs6_car_skins(id):
        file_name = re.sub(r'[^0-9A-Za-z-]', '-', name)
        names, _ = export_fsh_textures(archive, ['skin'], path, name_prefix=f'skins/{file_name}-')
        if 'skin' not in names:
            continue
        skins.append({'name': name, 'label': label, 'texture': f'textures/{names["skin"]}.png', 'specular': specular})
        if 'skin' not in texture_names:
            Image.open(path_join(path, skins[-1]['texture'])).save(path_join(texture_path, 'skin.png'))
            texture_names['skin'] = 'skin'
    sub_meshes = []
    object_properties = {}
    for i, m in enumerate(meshes):
        if not m.triangles:
            continue
        sm = SubMesh()
        sm.texture_id = texture_names.get(m.main_texture) or 'untextured'
        geometry = re.sub(r'[^0-9A-Za-z]+', '_', (m.geometry_name or '').split('~')[0]).strip('_') or 'mesh'
        sm.name = f'{nfs6_car_part_lod_prefix(m.geometry_name)}_{i}_{geometry}'
        sm.vertices = [list(v) for v in m.vertices]
        if len(m.normals) == len(m.vertices):
            sm.vertex_normals = [list(n) for n in m.normals]
        uvs = m.main_uvs
        sm.vertex_uvs = [[u, v] for (u, v) in uvs] if uvs else [[0, 0]] * len(m.vertices)
        sm.polygons = [list(t) for t in m.triangles]
        shader = NFS6_CAR_SHADERS.get(m.shader, 'paint')
        properties = {'eaglShader': shader, 'eaglBlend': nfs6_car_blend(m.geometry_name)}
        if shader == 'glass' and len(m.colors) == len(m.vertices) and m.colors:
            sm.vertex_colors = eagl_vertex_colors(m)
            properties['eaglVertexAlpha'] = Counter(c & 0xFF for c in m.colors).most_common(1)[0][0] / 255
        object_properties[sm.name] = properties
        sub_meshes.append(sm)
    dummies = [
        {'name': bone.name, 'position': list(bone.position)}
        for bone in _find_nfs6_car_skeleton(id)
        if is_eagl_dummy_bone(bone.name)
    ]
    texture_ids = sorted({m.texture_id for m in sub_meshes if m.texture_id != 'untextured'})
    scene = Scene(
        name='body',
        obj_name='geometry',
        mtl_name='material',
        sub_meshes=sub_meshes,
        mtl_texture_names=texture_ids,
        mtl_texture_path_func=lambda name: f'textures/{name}.png',
        mtl_texture_alpha_modes={name: 'opaque' for name in texture_ids},
        dummies=dummies,
        object_properties=object_properties,
    )
    return scene, skins


class NfsuMesh:
    """Mesh of NFS Underground geometry pack, in its local coordinates: vertex positions, UVs, vertex colours (RGBA ints
    0xRRGGBBAA parallel to the vertices, None if not read) and triangles per texture id (hash of texture name)"""

    def __init__(self, mesh_id: int, name: str):
        self.mesh_id = mesh_id
        self.name = name
        # the mesh info chunk's flags (`NfsuMeshChunk.flags`: the effect)
        self.flags = 0
        # the game of the mesh: "nfsu" (mesh header version 0x13), "nfsu2" (0x16), "nfsmw" (`NfsmwMeshHeaderChunk`)
        self.game = 'nfsu'
        self.vertices: List[Tuple[float, float, float]] = []
        # the vertex normals of the car and worldbone vertex layouts, None for the world ones
        self.normals: Optional[List[Tuple[float, float, float]]] = None
        self.uvs: List[Tuple[float, float]] = []
        self.colors = None
        self.parts: List[Tuple[Optional[int], List[List[int]]]] = []
        # NFSMW: the material of each part (`NfsmwMeshMaterial`: its effect and texture slots, indexes of
        # `texture_ids`, the mesh's texture list), empty for NFSU / NFSU2
        self.materials: List[dict] = []
        self.texture_ids: List[int] = []
        # NFSU / NFSU2: the flags of the material of each part (`NfsuMeshMaterial.flags`) and the name hash of its
        # light material (None for none)
        self.part_flags: List[int] = []
        self.part_light_materials: List[Optional[int]] = []
        # the material of each part (index in the materials chunk; None: a mesh without materials, one part)
        self.part_materials: List[Optional[int]] = []
        # the index of the mesh descriptor among the chunks of its pack (`nfsu_geometry_meshes`)
        self.chunk_index: Optional[int] = None
        # added to the names of the exported objects ("<mesh name>__<texture name><suffix>")
        self.object_suffix = ''
        # NFSMW: the mesh header's flags (`NfsmwMeshHeaderChunk.flags`: 0x80 the trees' wind sway), the second texture
        # coordinates of the 44-byte sky vertices (None without), the markers (`NfsuMeshMarker`) as (type, position less
        # the header's transform translation: in the vertices' frame, as the scenery's light flares place them)
        self.header_flags = 0
        self.uvs1: Optional[List[Tuple[float, float]]] = None
        self.markers: List[Tuple[int, Tuple[float, float, float]]] = []


def nfsu_vertex_colors(vertices: list):
    """RGBA ints (0xRRGGBBAA) of the ARGB colours of NFS Underground / NFSU2 / NFSMW vertices"""
    return decode_colors('argb8888', [v['color'] for v in vertices])


# the vertex colour values of 1.0 of NFS Hot Pursuit 2 (PS2) meshes as the car and track exports write them: RGB / 255,
# alpha / 128 (the GS's 1.0; the game draws a texel times its vertex colour / 128, the textures are stored at half
# brightness)
NFS6_PS2_VERTEX_COLOR_ONE = (255, 255, 255, 128)


def nfsu_geometry_meshes(geometry_data: dict) -> List[NfsuMesh]:
    """Meshes of NFS Underground geometry pack (NfsuBinGeometry data), with their vertex colours"""
    meshes = []
    for chunk_index, c in enumerate(geometry_data['chunks']):
        if c['data'].get('chunk_id') != 0x80_13_40_10:
            continue
        sub_chunks = c['data']['sub_chunks']
        header = find_chunk(sub_chunks, 0x00_13_40_11)
        container = find_chunk(sub_chunks, 0x80_13_41_00)
        if header is None or container is None:
            continue
        texture_ids = find_chunk(sub_chunks, 0x00_13_40_12)
        texture_ids = [x['value'] for x in texture_ids['items']] if texture_ids else []
        vertices_chunk = find_chunk(container['sub_chunks'], 0x00_13_4B_01)
        faces_chunk = find_chunk(container['sub_chunks'], 0x00_13_4B_03)
        materials_chunk = find_chunk(container['sub_chunks'], 0x00_13_4B_02)
        if materials_chunk is not None and materials_chunk['materials'] and 'effect' in materials_chunk['materials'][0]:
            light_materials = find_chunk(sub_chunks, 0x00_13_40_13)
            light_materials = [x['value'] for x in light_materials['items']] if light_materials else []
            mesh = _nfsmw_mesh(
                header, texture_ids, container, faces_chunk, materials_chunk['materials'], light_materials
            )
            if mesh is not None:
                mesh.markers = _nfsmw_mesh_markers(header, find_chunk(sub_chunks, 0x00_13_40_1A))
                mesh.chunk_index = chunk_index
                meshes.append(mesh)
            continue
        if vertices_chunk is None or faces_chunk is None or not isinstance(vertices_chunk['vertices']['data'], list):
            continue
        mesh = NfsuMesh(header['mesh_id'], header['mesh_name'])
        mesh.game = 'nfsu2' if header.get('version') == 0x16 else 'nfsu'
        mesh.chunk_index = chunk_index
        mesh_info = find_chunk(container['sub_chunks'], 0x00_13_49_00)
        mesh.flags = mesh_info.get('flags', 0) if mesh_info else 0
        vertices = vertices_chunk['vertices']['data']
        mesh.vertices = [(v['position']['x'], v['position']['y'], v['position']['z']) for v in vertices]
        mesh.uvs = [(v['u'], v['v']) for v in vertices]
        mesh.colors = nfsu_vertex_colors(vertices)
        if vertices and 'normal' in vertices[0]:
            mesh.normals = [(v['normal']['x'], v['normal']['y'], v['normal']['z']) for v in vertices]
        faces = faces_chunk['faces']
        materials = materials_chunk['materials'] if materials_chunk else []
        light_materials = find_chunk(sub_chunks, 0x00_13_40_13)
        light_materials = [x['value'] for x in light_materials['items']] if light_materials else []
        if not materials:
            mesh.parts.append((texture_ids[0] if texture_ids else None, faces))
            mesh.part_flags.append(0)
            mesh.part_light_materials.append(None)
            mesh.part_materials.append(None)
        for k, material in enumerate(materials):
            start = material['indices_offset'] // 3
            end = start + material['indices_amount'] // 3
            # NFSU reads the low byte (`NfsuMeshMaterial.texture_index`), as the polygon properties do
            texture_index = material['texture_index'] & 0xFF
            mesh.parts.append(
                (texture_ids[texture_index] if 0 <= texture_index < len(texture_ids) else None, faces[start:end])
            )
            light_index = material['light_material_index']
            mesh.part_flags.append(material['flags'])
            mesh.part_light_materials.append(
                light_materials[light_index] if light_index < len(light_materials) else None
            )
            mesh.part_materials.append(k)
        meshes.append(mesh)
    return meshes


def nfs6_ps2_strip_skips(num_vertices: int, mask: List[int]) -> List[bool]:
    """Vertices of an NFS Hot Pursuit 2 (PS2) VIF packet which end no triangle (the first two of every triangle strip):
    the GS ADC bit the VU1 microprogram (SLUS_203.62 .vutext, 0x1af..0x1dd) writes with each vertex. It is bit 15 of the
    VU's R register (RNEXT into the w field of the vertex) after one RNEXT per vertex (`lfsr_next`). R is loaded (RINIT)
    from the fields of the packet's mask qword at VU address 1 in a jump table run once per group of 4 vertices: field
    x first, then x, z and w before the group 11, 7 and 3 groups before the last one (y is never used; a packet has
    10 groups at most). The microprogram is software pipelined: a reload before group g takes effect at vertex
    4 * g + 3, or 0 for the first group"""
    from library.utils.ps2 import lfsr_next

    groups = (num_vertices + 3) // 4
    reloads = {}
    for distance, field in ((11, 0), (7, 2), (3, 3)):
        group = groups - 1 - distance
        if group >= 0:
            reloads[0 if group == 0 else 4 * group + 3] = field
    r = mask[0] & 0x7FFFFF
    skips = []
    for vertex in range(num_vertices):
        if vertex in reloads:
            r = mask[reloads[vertex]] & 0x7FFFFF
        r = lfsr_next(r)
        skips.append(bool(r & 0x8000))
    return skips


def nfs6_ps2_mesh(mesh_data: dict, offsets: bool = False) -> Optional[NfsuMesh]:
    """Mesh of NFS Hot Pursuit 2 (PS2) mesh chunk (`Nfs6Ps2Mesh` data), in its local coordinates, with RGBA vertex
    colours (`colors`, 0xRRGGBBAA, 0x80 = 1.0: the GS multiplies the texture by colour / 0x80), vertex normals (`normals`, signed
    bytes, 127 = 1.0: the VU1 divides them by 127; None in draw groups without `vu_flags` 0x4000) and the draw group of
    every vertex (`vertex_groups`: index in `draw_groups`, dicts of "texture_id", "vu_flags", "material_hash" (name
    hash of the lighting material of `Nfs6Ps2MeshLightingMaterials`, None: "Default"); vertices are never shared by
    draw groups).

    Every draw group is a run of VIF packets, each one VU1 memory image (VU1 microprogram SLUS_203.62 .vutext):
    addr 0 V4-8 header (vertex count, groups of 4 - 1, 3 x count), addr 1 the strip mask (`nfs6_ps2_strip_skips`),
    from addr 2 positions in groups of 4 vertices: x of the 4, y of the 4, z of the 4 (the last group with fewer
    fields), from 0x20 UVs (two vertices per qword: u, v of the first, v, u of the second), from 0x34 RGBA 5551
    colours (one per qword), from 0x5c normals as signed bytes in groups like the positions (`vu_flags` 0x4000 only,
    read by .vutext 0x2c4). `triangles`: every triangle in draw order (`parts` holds them by texture). With `offsets`,
    `vertex_offsets` says where each vertex's values are in the VIF data (`vif_field_offsets`), to write them back:
    {'position': offsets of x, y, z (32-bit floats), 'uv': (offset, 'uv' or 'vu': the order of its two floats),
    'normal': offsets of x, y, z (signed bytes) or None}"""
    from library.utils.ps2 import as_float, vif_field_offsets, vif_packets

    sub_chunks = mesh_data['sub_chunks']
    header = find_chunk(sub_chunks, 0x00034003)
    draw_groups = find_chunk(sub_chunks, 0x00034004)
    vif = find_chunk(sub_chunks, 0x00034005)
    textures = find_chunk(sub_chunks, 0x00034006)
    materials = find_chunk(sub_chunks, 0x0003401D)
    if header is None or draw_groups is None or vif is None:
        return None
    texture_ids = [x[0] for x in textures['textures']] if textures else []
    material_hashes = [x[0] for x in materials['materials']] if isinstance(materials, dict) else []
    mesh = NfsuMesh(header['mesh_id'], header['name'])
    mesh.colors = []
    mesh.normals = []
    mesh.vertex_groups = []
    mesh.draw_groups = []
    mesh.triangles = []
    mesh.vertex_offsets = []
    parts = {}
    for group in draw_groups['draw_groups']:
        index = group['texture_index']
        texture_id = texture_ids[index] if index < len(texture_ids) else None
        material = group['material_index']
        mesh.draw_groups.append(
            {
                'texture_id': texture_id,
                'vu_flags': group['vu_flags'],
                'material_hash': material_hashes[material] if material < len(material_hashes) else None,
            }
        )
        has_normals = bool(group['vu_flags'] & 0x4000)
        triangles = parts.setdefault(texture_id, [])
        offset = group['data_offset']
        packets = vif['data'][offset : offset + group['num_qwords'] * 16]
        field_offsets = vif_field_offsets(packets) if offsets else []
        for p, memory in enumerate(vif_packets(packets)):
            num_vertices = memory.get(0, [0])[0] & 0xFF
            skips = nfs6_ps2_strip_skips(num_vertices, memory.get(1, [0, 0, 0, 0]))
            base = len(mesh.vertices)
            for k in range(num_vertices):
                group_index, lane = divmod(k, 4)
                position = [memory.get(2 + 3 * group_index + c, [0, 0, 0, 0])[lane] for c in range(3)]
                mesh.vertices.append(tuple(as_float(x) for x in position))
                uv = memory.get(0x20 + k // 2, [0, 0, 0, 0])
                # u, v of the first vertex of a pair, then v, u of the second (the microprogram swaps its lanes)
                mesh.uvs.append(
                    (as_float(uv[0]), as_float(uv[1])) if k % 2 == 0 else (as_float(uv[3]), as_float(uv[2]))
                )
                r, g, b, a = memory.get(0x34 + k, [0x80, 0x80, 0x80, 0x80])
                mesh.colors.append(r << 24 | g << 16 | b << 8 | a)
                mesh.normals.append(
                    tuple(memory.get(0x5C + 3 * group_index + c, [0, 0, 0, 0])[lane] for c in range(3))
                    if has_normals
                    else None
                )
                mesh.vertex_groups.append(len(mesh.draw_groups) - 1)
                if offsets:
                    fields = field_offsets[p]

                    def at(address: int, field: int) -> Optional[int]:
                        found = fields.get(address, [None] * 4)[field]
                        return None if found is None else offset + found

                    uv_field = 0 if k % 2 == 0 else 2
                    mesh.vertex_offsets.append(
                        {
                            'position': [at(2 + 3 * group_index + c, lane) for c in range(3)],
                            'uv': (at(0x20 + k // 2, uv_field), 'uv' if k % 2 == 0 else 'vu'),
                            'normal': [at(0x5C + 3 * group_index + c, lane) for c in range(3)] if has_normals else None,
                        }
                    )
            strip_start = 0
            for k in range(num_vertices):
                if skips[k] and (k == 0 or not skips[k - 1]):
                    strip_start = k
                if k >= 2 and not skips[k]:
                    if (k - strip_start) % 2 == 0:
                        triangles.append([base + k - 2, base + k - 1, base + k])
                    else:
                        triangles.append([base + k - 1, base + k - 2, base + k])
                    mesh.triangles.append(triangles[-1])
    mesh.parts = [(texture_id, triangles) for texture_id, triangles in parts.items() if triangles]
    return mesh


def nfs6_ps2_solid_pack_meshes(solid_pack_data: dict) -> List[NfsuMesh]:
    """Meshes of NFS Hot Pursuit 2 (PS2) mesh pack (`Nfs6Ps2SolidPack` data)"""
    meshes = []
    for chunk in solid_pack_data['sub_chunks']:
        if isinstance(chunk['data'], dict) and chunk['data'].get('chunk_id') == 0x80034002:
            mesh = nfs6_ps2_mesh(chunk['data'])
            if mesh is not None:
                meshes.append(mesh)
    return meshes


# NFS Hot Pursuit 2 (PS2) car parts, after "<model name>_" in the mesh name (cut to 23 characters)
_NFS6_PS2_CAR_LODS = {'A': 'hp', 'B': 'mp', 'C': 'lp', 'D': 'vlp'}


def nfs6_ps2_paint_label(image: Image.Image) -> str:
    """Color name of a car paint texture (the game has none): of its most frequent color (the body), not counting the
    dark pixels when they are less than 60% of the texture. Gray colors are black, gray, silver or white by
    brightness, others are named by hue"""
    import colorsys

    import numpy as np

    pixels = np.asarray(image.convert('RGB'), dtype=np.int32).reshape(-1, 3)
    bright = pixels[pixels.max(axis=1) >= 48]
    if len(bright) >= 0.4 * len(pixels):
        pixels = bright
    keys = (pixels[:, 0] // 32) * 64 + (pixels[:, 1] // 32) * 8 + pixels[:, 2] // 32
    values, counts = np.unique(keys, return_counts=True)
    r, g, b = pixels[keys == values[np.argmax(counts)]].mean(axis=0) / 255
    hue, saturation, value = colorsys.rgb_to_hsv(r, g, b)
    if saturation < 0.25 or value < 0.15:
        return 'black' if value < 0.2 else 'gray' if value < 0.55 else 'silver' if value < 0.85 else 'white'
    hue *= 360
    if hue < 15 or hue >= 340:
        return 'red'
    if hue < 40:
        return 'brown' if value < 0.6 else 'orange'
    if hue < 70:
        return 'gold' if value < 0.8 else 'yellow'
    if hue < 165:
        return 'green' if value < 0.6 else 'light green'
    if hue < 260:
        return 'blue' if value < 0.6 or saturation > 0.6 else 'light blue'
    return 'purple'


def _nfs6_ps2_data_dir(id: str) -> str:
    """The game's data folder (ZZDATA) of the NFS Hot Pursuit 2 (PS2) file of `id`: the nearest of its folder and the
    two above it holding the folder GLOBAL, else the folder two up (a car's CARS/<car>/GEOMETRY.LZC)"""
    folder = os.path.dirname(id_to_path(id))
    candidates = [folder, os.path.dirname(folder), os.path.dirname(os.path.dirname(folder))]
    return next((x for x in candidates if find_folder_case_insensitive(path_join(x, 'GLOBAL'))), candidates[2])


def _nfs6_ps2_globalb_files(id: str) -> List[str]:
    from library.utils.file_utils import find_files_case_insensitive

    global_dir = path_join(_nfs6_ps2_data_dir(id), 'GLOBAL')
    return find_files_case_insensitive([path_join(global_dir, 'GLOBALB.BUN'), path_join(global_dir, 'GLOBALB.LZC')])


def nfs6_ps2_mesh_packs(bundle: dict) -> List[dict]:
    """The mesh packs (`Nfs6Ps2SolidPack` data) of an NFS Hot Pursuit 2 (PS2) bundle"""
    from serializers.maps import nfs6_ps2_bundle_chunks

    return [
        c['data']
        for c in nfs6_ps2_bundle_chunks(bundle)
        if isinstance(c['data'], dict) and c['data'].get('chunk_id') == 0x80034000
    ]


def nfs6_ps2_pack_bundle(id: str) -> Optional[dict]:
    """The data of the NFS Hot Pursuit 2 (PS2) bundle holding the mesh pack `id` (a chunk of its "chunks") or the mesh
    `id` (a chunk of a mesh pack's "sub_chunks"), None for one of no bundle"""
    from library import require_resource

    file_id, path = split_id(id)
    match = re.fullmatch(r'(?:(.*)/)?chunks/\d+/data(?:/sub_chunks/\d+/data)?', path or '')
    if not match:
        return None
    (_, _, data), _ = require_resource(join_id(file_id, *match.group(1).split('/')) if match.group(1) else file_id)
    return data


def _nfs6_ps2_texture_needs(meshes: List[dict], bundle: Optional[dict]) -> Tuple[set, bool]:
    """The name hashes of the textures NFS Hot Pursuit 2 (PS2) meshes (`Nfs6Ps2Mesh` data) draw which the texture packs
    of the bundle holding them lack, and whether a draw group is lit (VU1 flag 0x80: the lighting materials of
    GLOBALB)"""
    drawn, lit = set(), False
    for mesh in meshes:
        textures = find_chunk(mesh['sub_chunks'], 0x00034006)
        drawn |= {x[0] for x in textures['textures']} if textures else set()
        groups = find_chunk(mesh['sub_chunks'], 0x00034004)
        lit = lit or any(g['vu_flags'] & 0x80 for g in (groups['draw_groups'] if groups else []))
    return drawn - set(nfs6_ps2_pack_contents([bundle] if bundle else [])[0]), lit


def _nfs6_ps2_pack_meshes(mesh_packs: List[dict]) -> List[dict]:
    return [mesh for pack in mesh_packs for mesh in find_chunks(pack['sub_chunks'], 0x80034002)]


def _nfs6_ps2_pack_texture_hashes(path: Optional[str]) -> set:
    """The name hashes of the textures of an NFS Hot Pursuit 2 (PS2) texture pack file, none for None"""
    from library import require_resource

    if not path:
        return set()
    try:
        (_, _, data), _ = require_resource(path_to_name(path))
        return set(nfs6_ps2_pack_contents([data])[0])
    except Exception:
        traceback.print_exc()
        return set()


def _nfs6_ps2_texture_pack_needs(id: str) -> Optional[Tuple[set, set]]:
    """`linked_texture_pack_applies` needs of NFS Hot Pursuit 2 (PS2) models: none (every pack) for a car, for a bundle
    of models (`Nfs6Ps2ModelBundle`), a mesh pack (`Nfs6Ps2SolidPack`) or a mesh (`Nfs6Ps2Mesh`) the textures its bundle
    lacks, and GLOBALB for lit meshes (its lighting materials)"""
    from library import require_resource
    from resources.blackbox.geometries.nfs6_ps2 import Nfs6Ps2Mesh, Nfs6Ps2SolidPack
    from resources.blackbox.maps.nfs6_ps2 import Nfs6Ps2ModelBundle

    (_, block, data), _ = require_resource(id)
    if isinstance(block, Nfs6Ps2Mesh):
        missing, lit = _nfs6_ps2_texture_needs([data], nfs6_ps2_pack_bundle(id))
    elif isinstance(block, Nfs6Ps2SolidPack):
        missing, lit = _nfs6_ps2_texture_needs(_nfs6_ps2_pack_meshes([data]), nfs6_ps2_pack_bundle(id))
    elif isinstance(block, Nfs6Ps2ModelBundle):
        missing, lit = _nfs6_ps2_texture_needs(_nfs6_ps2_pack_meshes(nfs6_ps2_mesh_packs(data)), data)
    else:
        return None
    return missing, {'nfs6_ps2_globalb'} if lit else set()


def _nfs6_ps2_model_pack_applies(key: str):
    """`LinkedFile.applies` of a texture pack of `NFS6_PS2_MODEL_TEXTURE_PACKS` (`linked_texture_pack_applies`)"""
    return linked_texture_pack_applies(
        key, lambda: NFS6_PS2_MODEL_TEXTURE_PACKS, _nfs6_ps2_texture_pack_needs, _nfs6_ps2_pack_texture_hashes
    )


NFS6_PS2_CAR_TEXTURES = LinkedFile(
    'nfs6_ps2_car_textures',
    'Car textures',
    '"CARS/TEXTURES.BIN": the textures of every car (also of the dashboards)',
    lambda id: find_file_case_insensitive(path_join(_nfs6_ps2_data_dir(id), 'CARS', 'TEXTURES.BIN')),
    applies=_nfs6_ps2_model_pack_applies('nfs6_ps2_car_textures'),
    formats=NFS6_PS2_BUNDLES,
)
NFS6_PS2_GLOBALB = LinkedFile(
    'nfs6_ps2_globalb',
    'Global data',
    '"GLOBAL/GLOBALB.BUN" (or ".LZC"): the car types table (wheels, paints), the lighting materials, the textures '
    'every car shares (windows, tyres, brakes, license plates)',
    _nfs6_ps2_globalb_files,
    applies=_nfs6_ps2_model_pack_applies('nfs6_ps2_globalb'),
    formats=NFS6_PS2_BUNDLES,
)
NFS6_PS2_DRIVER_TEXTURES = LinkedFile(
    'nfs6_ps2_driver_textures',
    'Driver textures',
    '"GLOBAL/DRIVTEX.BIN": the textures of the drivers (bodies, faces), signs and props several locations share',
    lambda id: find_file_case_insensitive(path_join(_nfs6_ps2_data_dir(id), 'GLOBAL', 'DRIVTEX.BIN')),
    applies=_nfs6_ps2_model_pack_applies('nfs6_ps2_driver_textures'),
    formats=NFS6_PS2_BUNDLES,
)


def _nfs6_ps2_track_location_pack(id: str) -> List[str]:
    """TRACKS/TEX<track>LOCATION.BIN of a resource of TRACKS/TRACKB<track>.LZC (or .BUN), none for another file"""
    from serializers.maps import _nfs6_ps2_track_pack

    return _nfs6_ps2_track_pack(lambda track: [f'TEX{track}LOCATION.BIN'])(id)


NFS6_PS2_LOCATION_TEXTURES = LinkedFile(
    'nfs6_ps2_race_location_textures',
    'Location textures',
    'A location\'s "TRACKS/TEX<track>LOCATION.BIN": the textures some props take from the location of the race (the '
    "shaking bushes BUSHSHAKE_A / _B: the packs of locations 1 and 6, location 4's BUSHSHAKE_A only), the meshes of a "
    "track bundle from their track's (found next to it). None read for the other files without a pick",
    _nfs6_ps2_track_location_pack,
    applies=_nfs6_ps2_model_pack_applies('nfs6_ps2_race_location_textures'),
    offer=lambda id: _find_files_next_to(path_join(_nfs6_ps2_data_dir(id), 'TRACKS', 'x'), 'TEX*LOCATION.BIN'),
    optional=True,
    formats=NFS6_PS2_BUNDLES,
)
# the texture packs of a bundle of models besides its own, in the order they are searched
NFS6_PS2_MODEL_TEXTURE_PACKS = [
    NFS6_PS2_GLOBALB,
    NFS6_PS2_DRIVER_TEXTURES,
    NFS6_PS2_CAR_TEXTURES,
    NFS6_PS2_LOCATION_TEXTURES,
]


def nfs6_ps2_texture_by_name(textures: Dict[int, tuple], name: str):
    """The (texture info, image data) of NFS Hot Pursuit 2 (PS2) texture `name` from `textures` (by name hash), or
    None. The game finds textures by `bin_hash` of the full name: the stored names are cut to 23 characters
    ("MURCIELAGO_BRAKELIGHT_O" of MURCIELAGO_BRAKELIGHT_ON)"""
    texture = textures.get(bin_hash(name))
    if texture is None:
        texture = next((x for x in textures.values() if x[0]['name'].upper() == name), None)
    return texture


def nfs6_ps2_car_texture_slots(model_name: str) -> Dict[int, str]:
    """Texture slots of NFS Hot Pursuit 2 (PS2) car meshes, filled by the game (SLUS_203.62 0x11e860, names of
    0x188790): name hash -> material name. "skin" / "skin_b" are the paint (<car>_SKIN<n>, <car>_SKIN<n>B of the
    chosen paint), the windows take WINDOW (WINDOW_DAMAGE0..2 when broken), the lights' slots of each side
    "headlight_left", "headlight_right", "brakelight_left", "brakelight_right" take <car>_HEADLIGHT, <car>_BRAKELIGHT
    (their _ON and _DAMAGE0 textures at run time, each side's apart: UpdateLightStateTextures 0x120130 flashes the
    headlights in turn with the siren)"""
    slots = {
        bin_hash(f'{model_name}_SKIN1'): 'skin',
        bin_hash(f'{model_name}_SKIN1B'): 'skin_b',
        bin_hash(f'{model_name}_HEADLIGHT_LEFT'): 'headlight_left',
        bin_hash(f'{model_name}_HEADLIGHT_RIGHT'): 'headlight_right',
        bin_hash(f'{model_name}_BRAKELIGHT_LEFT'): 'brakelight_left',
        bin_hash(f'{model_name}_BRAKELIGHT_RIGHT'): 'brakelight_right',
    }
    for window in ['FRONT', 'REAR', 'LEFT_FRONT', 'LEFT_REAR', 'RIGHT_FRONT', 'RIGHT_REAR']:
        slots[bin_hash(f'WINDOW_{window}')] = 'window'
    return slots


# names of NFS Hot Pursuit 2 (PS2) car parts after "<model name>_", as the game formats them (SLUS_203.62 0x11e860):
# it finds the meshes by `bin_hash` of these names, the names in the meshes are cut to 23 characters
_NFS6_PS2_CAR_PART_NAMES = (
    ['A', 'B', 'C', 'D']
    + [f'TIRE_{axle}_{lod}' for axle in ('FRONT', 'REAR') for lod in 'ABC']
    + ['BRAKE_FRONT', 'BRAKE_REAR', 'WHEEL_BLUR', 'WHEEL_BLUR_F', 'WHEEL_BLUR_R']
    + ['WIPER_LEFT', 'WIPER_RIGHT', 'SIDE_MIRROR_LEFT', 'SIDE_MIRROR_RIGHT', 'LICENSE_PLATE_FRONT']
    + ['LICENSE_PLATE_REAR', 'SCUFFS', 'DASH_WHEEL', 'DASH_WINDOW', 'SPEED_NEEDLE', 'TACH_NEEDLE']
)


def nfs6_ps2_car_parts(model_name: str, meshes: List['NfsuMesh'], wheels: List[dict]):
    """Parts of NFS Hot Pursuit 2 (PS2) car model: (name, mesh, transform) per drawn part, transform = (turned 180
    degrees around Z, translation) in car coordinates (X forward, Y left, Z up). Meshes are told by their id, the
    `bin_hash` of the full part name (`_NFS6_PS2_CAR_PART_NAMES`), else by their (cut) name. Bodies <car>_A.._D are the
    levels of detail hp, mp, lp, vlp. Tyres <car>_TIRE_FRONT_<lod> / _REAR_<lod>, brakes <car>_BRAKE_FRONT / _REAR and
    wheel blur discs <car>_WHEEL_BLUR(_F / _R) are drawn at each wheel of the car type (front: wheels 0, 1, rear: 2,
    3; a missing rear part takes the front one, as the game does): they are modelled as right wheels (rim at -Y), the
    left ones are turned around (without `wheels`: once, where the model has them). Other parts (mirrors, wipers,
    license plate, scuffs) are placed in the model"""
    prefix = model_name + '_'
    full_names = {bin_hash(prefix + x): x for x in _NFS6_PS2_CAR_PART_NAMES}
    named = []
    for mesh in meshes:
        name = full_names.get(mesh.mesh_id)
        if name is None:
            upper = mesh.name.upper()
            name = upper[len(prefix) :] if upper.startswith(prefix) else upper
        named.append((name, mesh))
    by_name = {name: mesh for name, mesh in named}
    wheel_names = {0: 'fl', 1: 'fr', 2: 'rr', 3: 'rl'}
    parts = []
    for name, mesh in named:
        if name in _NFS6_PS2_CAR_LODS:
            parts.append((f'{_NFS6_PS2_CAR_LODS[name]}_body', mesh, (False, (0.0, 0.0, 0.0))))
            continue
        match = re.fullmatch(r'(TIRE|BRAKE|WHEEL_BLUR)(?:_(FRONT|REAR|F|R))?(?:_([A-D]))?', name)
        if match:
            kind, axle, lod = match.groups()
            if not wheels:
                # no car type: where the model has it
                parts.append((f'{_NFS6_PS2_CAR_LODS[lod or "A"]}_{name.lower()}', mesh, (False, (0.0, 0.0, 0.0))))
                continue
            if axle in ('REAR', 'R'):
                continue
            rear_mesh = by_name.get(name.replace('_FRONT', '_REAR') if axle == 'FRONT' else f'{kind}_R', mesh)
            for wheel in wheels:
                index = wheel['index']
                if index not in wheel_names:
                    continue
                position = (wheel['position']['x'], wheel['position']['y'], wheel['position']['z'])
                parts.append(
                    (
                        f'{_NFS6_PS2_CAR_LODS[lod or "A"]}_{kind.lower()}_{wheel_names[index]}',
                        mesh if index < 2 or not axle else rear_mesh,
                        (position[1] > 0, position),
                    )
                )
            continue
        part = re.sub(r'[^0-9A-Za-z]+', '_', name.lower()).strip('_') or 'part'
        lod = 'hp'
        lod_match = re.fullmatch(r'(.+)_([a-d])', part)
        if lod_match:
            part, lod = lod_match.group(1), _NFS6_PS2_CAR_LODS[lod_match.group(2).upper()]
        parts.append((f'{lod}_{part}', mesh, (False, (0.0, 0.0, 0.0))))
    return parts


def _nfs6_ps2_f32(value: float) -> float:
    import struct

    return struct.unpack('<f', struct.pack('<f', value))[0]


def nfs6_ps2_lighting_vectors(parameters: dict) -> List[float]:
    """The 4 VU1 vectors (16 floats, VU addresses 0x354..0x357 of the draw, 0x350..0x353 after the copy of .vutext
    0x4f) of NFS Hot Pursuit 2 (PS2) lighting parameters (`Nfs6Ps2LightingParameters` data), float32 math of
    SLUS_203.62 0x116828: (exponent, power bias, 0.1 (least R.L), vertex_colors / 255), (diffuse RGB, environment
    alpha at R'z = 0), (specular RGB, environment alpha per R'z), (paint exponent, paint power bias, paint_alpha,
    paint_alpha_specular - paint_alpha). A power bias is float(bits(scale)) - exponent * float(bits(1.0)): the VU1
    raises to the power with the float bit pattern, bits(S) = int(float(bits(d)) * exponent + bias)"""

    import struct

    def power(exponent: float, exponent_factor: float, scale: float, scale_factor: float) -> Tuple[float, float]:
        s = _nfs6_ps2_f32(scale * scale_factor)
        if s == 0:
            return 0.0, 0.0
        n = _nfs6_ps2_f32(exponent * exponent_factor)
        bits = struct.unpack('<i', struct.pack('<f', s))[0]
        return n, _nfs6_ps2_f32(_nfs6_ps2_f32(float(bits)) - _nfs6_ps2_f32(n * 1065353216.0))

    p = parameters
    half = _nfs6_ps2_f32(_nfs6_ps2_f32(p['env_grazing'] - p['env_facing']) * 0.5)
    return [
        *power(p['specular_exponent'], p['specular_exponent_factor'], p['specular_scale'], p['specular_scale_factor']),
        _nfs6_ps2_f32(0.1),
        _nfs6_ps2_f32(p['vertex_colors'] * _nfs6_ps2_f32(1 / 255)),
        *p['diffuse_color'],
        _nfs6_ps2_f32(_nfs6_ps2_f32(p['env_facing'] + half) * 128),
        *p['specular_color'],
        _nfs6_ps2_f32(half * -128),
        *power(
            p['paint_specular_exponent'],
            p['paint_specular_exponent_factor'],
            p['paint_specular_scale'],
            p['paint_specular_scale_factor'],
        ),
        p['paint_alpha'],
        _nfs6_ps2_f32(p['paint_alpha_specular'] - p['paint_alpha']),
    ]


def nfs6_ps2_pack_contents(bundles: List[dict]) -> Tuple[Dict[int, tuple], Dict[int, dict]]:
    """The textures (name hash -> (texture info, image data)) and lighting materials (name hash -> material) of NFS Hot
    Pursuit 2 (PS2) bundles' data, the first of a name hash kept"""
    from serializers.bitmaps import nfs6_ps2_texture_pack_textures
    from serializers.maps import nfs6_ps2_bundle_chunks

    textures, lighting = {}, {}
    for data in bundles:
        for chunk in nfs6_ps2_bundle_chunks(data):
            chunk_data = chunk['data']
            if not isinstance(chunk_data, dict):
                continue
            if chunk_data.get('chunk_id') == 0xB0300001:
                for info, image_data in nfs6_ps2_texture_pack_textures(chunk_data):
                    textures.setdefault(info['name_hash'], (info, image_data))
            elif chunk_data.get('chunk_id') == 0x0003401E:
                for x in chunk_data['materials']:
                    lighting.setdefault(x['name_hash'], x)
    return textures, lighting


def nfs6_ps2_texture_animations(bundles: List[dict]) -> Dict[int, Tuple[int, List[int]]]:
    """The animated textures of NFS Hot Pursuit 2 (PS2) bundles' data (`texture_anim_pack_frames` of their
    `TextureAnimPack` chunks; the game finds the frames in every loaded texture pack), the first of a name hash kept"""
    from serializers.bitmaps import texture_anim_pack_frames
    from serializers.maps import nfs6_ps2_bundle_chunks

    animations = {}
    for data in bundles:
        for chunk in nfs6_ps2_bundle_chunks(data):
            if isinstance(chunk['data'], dict) and chunk['data'].get('chunk_id') == 0xB0300100:
                for texture_hash, animation in texture_anim_pack_frames(chunk['data']).items():
                    animations.setdefault(texture_hash, animation)
    return animations


def nfs6_ps2_bundle_files(paths: List[Optional[str]]) -> List[dict]:
    """The data of the NFS Hot Pursuit 2 (PS2) bundle files at `paths` (None and files failing to load skipped)"""
    from library import require_resource

    bundles = []
    for path in paths:
        if not path:
            continue
        try:
            (_, _, data), _ = require_resource(path_to_name(path))
            bundles.append(data)
        except Exception:
            traceback.print_exc()
    return bundles


# The light flares of NFS Hot Pursuit 2 (PS2) car position markers (`Nfs6Ps2PositionMarker`) by name hash, as
# CarRenderInfo::CreateCarLightFlares (SLUS_203.62 0x120360) picks them: the light ("light" of car.json "flares", the
# state CarModel_Draw 0x120ef8 draws it by) and the flare type (index into the flare parameters 0x2d62d8)
NFS6_PS2_CAR_FLARES = {
    0xACEC665C: ('headlight_left', 0),
    0x4AE7F96F: ('headlight_right', 0),
    0x7EFCF06F: ('brakelight_left', 1),
    0x5F09C5E2: ('brakelight_right', 1),
    0x34970013: ('brakelight_centre', 1),
    0xBEA9AEE6: ('reverse_left', 2),
    0x944E5339: ('reverse_right', 2),
    0x1E4150B4: ('siren_red', 4),
    0xE662C161: ('siren_blue', 5),
    0xB4348DBA: ('siren_white', 6),
    # "HEADLIGHT_LEFT", "HEADLIGHT_RIGHT": the headlights flashing with the siren
    0xA7E6EA53: ('siren_headlight_left', 8),
    0xA532FC46: ('siren_headlight_right', 7),
}
# directions of the markers' `direction` index (X forward, Y left, Z up), SLUS_203.62 0x2e01f8, zeros after
NFS6_PS2_FLARE_DIRECTIONS = [(1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (1, 0, 0), (0, 1, 0)]


# names of the other position markers (`bin_hash` of the names in SLUS_203.62's strings): the dummies' labels
NFS6_PS2_MARKER_NAMES = {
    bin_hash(name): name
    for name in [
        'EXHAUST',
        'RADIATOR',
        'ENGINE',
        'SIDE_MIRROR_LEFT',
        'SIDE_MIRROR_RIGHT',
        'LICENSE_PLATE_FRONT',
        'LICENSE_PLATE_REAR',
        'BRAKELIGHT_LEFT',
        'BRAKELIGHT_RIGHT',
        'WINDOW_LEFT_FRONT',
        'WINDOW_RIGHT_FRONT',
        'WINDOW_LEFT_REAR',
        'WINDOW_RIGHT_REAR',
        'WINDOW_REAR',
    ]
}


def nfs6_ps2_car_markers(bundle_data: dict) -> List[Tuple[str, dict, Tuple[float, float, float]]]:
    """The position markers of an NFS Hot Pursuit 2 (PS2) car model (its bundle's data, chunk 0x34013), in order:
    (the marker's path in the data, the marker, the translation of the body mesh "<model>_A" of the marker's model
    (`owner_hash`): the last row of its header transform, CarRenderInfo +0x30; (0, 0, 0) without one). A light flare
    is drawn at the marker minus it"""
    from serializers.maps import nfs6_ps2_bundle_chunks

    prefix = '' if 'chunks' in bundle_data else 'data/'
    markers, bodies = [], {}
    for i, chunk in enumerate(nfs6_ps2_bundle_chunks(bundle_data)):
        chunk_data = chunk['data']
        if not isinstance(chunk_data, dict):
            continue
        if chunk_data.get('chunk_id') == 0x00034013:
            markers += [(f'{prefix}chunks/{i}/data/markers/{j}', m) for j, m in enumerate(chunk_data['markers'])]
        elif chunk_data.get('chunk_id') == 0x80034000:
            for mesh in find_chunks(chunk_data['sub_chunks'], 0x80034002):
                header = find_chunk(mesh['sub_chunks'], 0x00034003)
                body = re.fullmatch(r'(.+)_A', header['name'].split('\x00')[0]) if header else None
                if body:
                    bodies.setdefault(bin_hash(body.group(1)), tuple(header['transform'][12:15]))
    return [(path, m, bodies.get(m['owner_hash'], (0.0, 0.0, 0.0))) for path, m in markers]


def nfs6_ps2_marker_to_export(position: dict, offset: Tuple[float, float, float]) -> List[float]:
    """A position marker's place minus the body translation (`nfs6_ps2_car_markers`), X right, Y forward, Z up as the
    meshes of `Nfs6Ps2CarSerializer`"""
    x, y, z = position['x'] - offset[0], position['y'] - offset[1], position['z'] - offset[2]
    return [-y, x, z]


def nfs6_ps2_marker_from_export(position: List[float], offset: Tuple[float, float, float]) -> dict:
    """The marker's place `nfs6_ps2_marker_to_export` gives `position`"""
    return {'x': position[1] + offset[0], 'y': -position[0] + offset[1], 'z': position[2] + offset[2]}


def nfs6_ps2_car_flares(bundle_data: dict) -> List[dict]:
    """The light flares of an NFS Hot Pursuit 2 (PS2) car model (its bundle's data), in the order of its position
    markers: {"marker" (its index in `nfs6_ps2_car_markers`, the id of its dummy), "light", "type"
    (`NFS6_PS2_CAR_FLARES`), "position" (the marker's minus the translation of the body mesh "<model>_A",
    `nfs6_ps2_marker_to_export`), "direction" (`NFS6_PS2_FLARE_DIRECTIONS`)}, X right, Y forward, Z up as the meshes of
    `Nfs6Ps2CarSerializer`"""
    flares = []
    for index, (_, marker, offset) in enumerate(nfs6_ps2_car_markers(bundle_data)):
        if marker['name_hash'] not in NFS6_PS2_CAR_FLARES:
            continue
        light, flare_type = NFS6_PS2_CAR_FLARES[marker['name_hash']]
        dx, dy, dz = (
            NFS6_PS2_FLARE_DIRECTIONS[marker['direction']]
            if marker['direction'] < len(NFS6_PS2_FLARE_DIRECTIONS)
            else (0, 0, 0)
        )
        flares.append(
            {
                'marker': index,
                'light': light,
                'type': flare_type,
                'position': nfs6_ps2_marker_to_export(marker['position'], offset),
                'direction': [-dy, dx, dz],
            }
        )
    return flares


class Nfs6Ps2ModelExport:
    """What the NFS Hot Pursuit 2 (PS2) model exports share (`Nfs6Ps2CarSerializer`, `Nfs6Ps2ModelBundleSerializer`): the
    textures of the texture packs (`nfs6_ps2_pack_contents`) saved to "<path>/textures/" as stored on their first use
    (`material`: a material per texture, named after it (`slot`: the name and texture of a texture slot the game fills,
    the cars' paint, windows, lights), with its alpha mode and GS settings; `animations`: the texture animations,
    `nfs6_ps2_texture_animations`, an animated texture's settings get `animation`: `fps` and the materials of its
    `frames`, written as the others), the objects of a mesh (`objects`: one per
    material, lighting material and VU1 flag set, with the game normals / 127 and the vertex colours) with their
    lighting, and the keys of `Nfs6Ps2CarMeshController`'s info JSON (`info`: "textures", "meshes",
    "lighting_materials")"""

    def __init__(self, path: str, textures: Dict[int, tuple], lighting: Dict[int, dict], slot=None, animations=None):
        self.texture_dir = path_join(path, 'textures')
        os.makedirs(self.texture_dir, exist_ok=True)
        self.textures = textures
        self.animations = animations or {}
        self.lighting = lighting
        # the game takes "Default" for an unknown name hash (SLUS_203.62 0x116a30)
        self.default_lighting = next((x for x in lighting.values() if x['name'] == 'Default'), None)
        self.slot = slot or (lambda texture_id: None)
        # the textures by their first use: name hash -> material ("untextured": none)
        self.exporter = TextureExporter(path, self._image_of, self._name_of)
        self.materials: Dict[Optional[int], str] = self.exporter.names
        self.alpha_modes: Dict[str, str] = self.exporter.alpha_modes
        self.texture_settings: Dict[str, dict] = {}
        self.mesh_lighting: Dict[str, dict] = {}
        self.used_lighting: Dict[str, dict] = {}

    @staticmethod
    def stored_image(texture) -> Image.Image:
        """The texture as stored: the GS draws texture * colour / 0x80 (Nfs6Ps2CarMeshController), many texels are
        above 0x7f"""
        from serializers.bitmaps import nfs6_ps2_texture_to_image

        return nfs6_ps2_texture_to_image(*texture).convert('RGBA')

    def save(self, texture, file_name: str) -> Image.Image:
        """The texture saved to "textures/<file_name>.png", as stored (`stored_image`)"""
        from serializers.bitmaps import ImageSerializer

        image = self.stored_image(texture)
        ImageSerializer.save_png(image, path_join(self.texture_dir, f'{file_name}.png'))
        return image

    def _texture(self, texture_id: Optional[int]):
        slot = self.slot(texture_id)
        return slot[1] if slot else self.textures.get(texture_id)

    def _image_of(self, texture_id: Optional[int]) -> Optional[Image.Image]:
        texture = self._texture(texture_id)
        return self.stored_image(texture) if texture is not None else None

    def _name_of(self, texture_id: Optional[int], taken) -> str:
        slot = self.slot(texture_id)
        return slot[0] if slot else re.sub(r'[^0-9A-Za-z_-]', '_', self.textures[texture_id][0]['name'])

    def material(self, texture_id: Optional[int]) -> str:
        if texture_id not in self.materials:
            name = self.exporter.name(texture_id)
            if name != 'untextured':
                self.texture_settings[name] = nfs6_ps2_texture_settings(self._texture(texture_id)[0])
                if not self.slot(texture_id) and texture_id in self.animations:
                    fps, frames = self.animations[texture_id]
                    frame_names = [self.material(x) if x in self.textures else None for x in frames]
                    self.texture_settings[name]['animation'] = {
                        'fps': fps,
                        'frames': [None if x == 'untextured' else x for x in frame_names],
                    }
        return self.materials[texture_id]

    def use_lighting(self, name_hash: Optional[int]) -> Optional[dict]:
        """The lighting material of a name hash ("Default" for an unknown one), kept for `info`"""
        light = self.lighting.get(name_hash, self.default_lighting)
        if light:
            self.used_lighting[light['name']] = light
        return light

    def objects(self, part_name: str, mesh, vertex, normal) -> List[SubMesh]:
        """Objects "<part_name>__<material>" of `mesh`, one per material, lighting material and VU1 flag set (vertices
        belong to one draw group; several texture slots take one material, the cars' windows), the second, third.. of
        one material "<part_name>__<material>__<n>"; `vertex`: a position of the mesh in the export's axes, `normal`
        a normal's signed bytes turned to them (divided by 127 after)"""
        by_key = {}
        for texture_id, triangles in mesh.parts:
            for t in triangles:
                group = mesh.draw_groups[mesh.vertex_groups[t[0]]]
                if group['material_hash'] == bin_hash('CARSKIN'):
                    # the paint's lighting material (the "lighting_material" of the car's skin)
                    light_name = 'CARSKIN'
                else:
                    light = self.use_lighting(group['material_hash'])
                    light_name = light['name'] if light else None
                by_key.setdefault((self.material(texture_id), light_name, group['vu_flags']), []).append(t)
        sub_meshes = []
        counts = {}
        for (material_name, light_name, vu_flags), triangles in by_key.items():
            counts[material_name] = counts.get(material_name, 0) + 1
            used = sorted({i for t in triangles for i in t})
            remap = {old: new for new, old in enumerate(used)}
            sm = SubMesh()
            sm.texture_id = material_name
            sm.name = f'{part_name}__{material_name}'
            if counts[material_name] > 1:
                sm.name += f'__{counts[material_name]}'
            sm.vertices = [vertex(mesh.vertices[i]) for i in used]
            if all(mesh.normals[i] is not None for i in used):
                sm.vertex_normals = [[c / 127 for c in normal(mesh.normals[i])] for i in used]
            sm.vertex_uvs = [list(mesh.uvs[i]) for i in used]
            sm.vertex_colors = rgba_floats([mesh.colors[i] for i in used], NFS6_PS2_VERTEX_COLOR_ONE).tolist()
            sm.polygons = [[remap[i] for i in t] for t in triangles]
            sub_meshes.append(sm)
            self.mesh_lighting[sm.name] = {'lighting_material': light_name, 'vu_flags': vu_flags}
        return sub_meshes

    def scene(self, sub_meshes: List[SubMesh], name: str, dummies=None) -> Scene:
        return Scene(
            name=name,
            obj_name='geometry',
            mtl_name='material',
            sub_meshes=sub_meshes,
            mtl_texture_names=sorted({m.texture_id for m in sub_meshes if m.texture_id != 'untextured'}),
            mtl_texture_path_func=lambda texture: f'textures/{texture}.png',
            mtl_texture_alpha_modes=self.alpha_modes,
            dummies=dummies or [],
        )

    def info(self) -> dict:
        return {
            'textures': self.texture_settings,
            'meshes': self.mesh_lighting,
            'lighting_materials': {
                # "Default" for any other (Nfs6Ps2CarMeshController, as the game)
                name: {
                    'frontend': nfs6_ps2_lighting_vectors(x['frontend']),
                    'race': nfs6_ps2_lighting_vectors(x['race']),
                }
                for name, x in sorted(
                    {
                        **({'Default': self.default_lighting} if self.default_lighting else {}),
                        **self.used_lighting,
                    }.items()
                )
            },
        }


class Nfs6Ps2CarSerializer(BaseFileSerializer):
    """NFS Hot Pursuit 2 (PS2) car model (CARS/<car>/GEOMETRY.LZC): every part (`nfs6_ps2_car_parts`) as objects
    "<lod>_<part>__<material>" (lod hp, mp, lp, vlp; parts body, tire_fl.., brake_fl.., wheel_blur_fl..,
    side_mirror_left..; a part drawn with several lighting materials or VU1 flags on one texture gets
    "<lod>_<part>__<material>__<n>", n = 2, 3.. for the second, third.. of them in draw order), X right, Y forward,
    Z up, with the game's vertex normals (/ 127, not normalized: OBJ "vn", GLB `_GAME_NORMAL`) and vertex colours (the
    GS colour / 0xFF: OBJ "v" colours, GLB COLOR_0 with alpha / 0x80). Textures are saved as stored (half brightness:
    the GS draws texture * colour / 0x80, alpha doubled as by `nfs6_ps2_texture_to_image`), the game's shading is
    `Nfs6Ps2CarMeshController`'s. Materials are texture names, but the texture slots of the game
    (`nfs6_ps2_car_texture_slots`): "skin" (the first paint), "skin_b", "window", "headlight_left",
    "headlight_right", "brakelight_left", "brakelight_right". "skins.json" lists the paints ({"name", "label", "texture", "texture_b", "paint_name", "lighting_material"}:
    textures in "textures/skins/", the game's paint name and lighting material of `Nfs6Ps2CarSkin`), "car.json" the
    wheels ({"name", "position", "radius"}), the light textures ("lights": {"headlight" | "brakelight" |
    "reverselight": {"off", "on", "damaged"}}, in "textures/lights/"; the slots of both sides take them), the light
    flares ("flares",
    `nfs6_ps2_car_flares`) and their texture ("flare_texture": GLOBALB's HEADLIGHTFLAREINNER, its GS settings in
    "textures" under its name), the GS settings of every
    material's texture ("textures": {material: {"alpha_blend", "vertex_lit_env", "alpha_test", "repeat": [u, v]}},
    `Nfs6Ps2TextureInfo`; an animated texture's "animation": {"fps", "frames": [material...]}, `Nfs6Ps2ModelExport`), the
    lighting of every object ("meshes": {object: {"lighting_material", "vu_flags"}}; "CARSKIN": the paint's) and the
    lighting materials they name ("lighting_materials": {name: {"frontend", "race": `nfs6_ps2_lighting_vectors`}},
    from GLOBAL/GLOBALB).
    Wheels are also dummies "wheel_<fl|fr|rr|rl>"."""

    ui = MODEL_UI

    linked_files = [NFS6_PS2_CAR_TEXTURES, NFS6_PS2_GLOBALB]

    def __init__(self):
        super().__init__(is_dir=True)

    def serialize(self, data: dict, path: str, id=None, block=None, **kwargs) -> List[str]:
        import json

        from serializers.maps import nfs6_ps2_bundle_chunks

        super().serialize(data, path, id, block, **kwargs)
        geometry_path = id_to_path(id) if id else ''
        model_name = os.path.basename(os.path.dirname(geometry_path)).upper()
        meshes = []
        for chunk in nfs6_ps2_bundle_chunks(data):
            if isinstance(chunk['data'], dict) and chunk['data'].get('chunk_id') == 0x80034000:
                meshes += nfs6_ps2_solid_pack_meshes(chunk['data'])
        if not model_name or not any(m.name.upper().startswith(model_name + '_') for m in meshes):
            # the model name is the prefix of the body meshes "<car>_A"
            bodies = [m.name[:-2] for m in meshes if re.fullmatch(r'.+_[A-D]', m.name)]
            model_name = bodies[0].upper() if bodies else model_name
        bundles = nfs6_ps2_bundle_files([x.path(id) for x in (NFS6_PS2_CAR_TEXTURES, NFS6_PS2_GLOBALB)] if id else [])
        textures, lighting = nfs6_ps2_pack_contents(bundles)
        animations = nfs6_ps2_texture_animations(bundles)
        car_type = None
        car_type_index = None
        model_car_types = []
        car_skins = []
        for pack_data in bundles:
            for chunk in nfs6_ps2_bundle_chunks(pack_data):
                chunk_data = chunk['data']
                if not isinstance(chunk_data, dict):
                    continue
                if chunk_data.get('chunk_id') == 0x00034600 and car_type is None:
                    car_type_index, car_type = next(
                        ((i, x) for i, x in enumerate(chunk_data['car_types']) if x['model_name'] == model_name),
                        (None, None),
                    )
                    # every car type of the model (e.g. CORVETTE, CORVETTEHP, CORVETTECOP), complete
                    model_car_types = [x for x in chunk_data['car_types'] if x['model_name'] == model_name]
                elif chunk_data.get('chunk_id') == 0x00034601:
                    car_skins += chunk_data['skins']
        wheels = car_type['wheels'] if car_type else []

        def named(name: str):
            return nfs6_ps2_texture_by_name(textures, name)

        def doubled(image: Image.Image) -> Image.Image:
            r, g, b, a = image.split()
            return Image.merge('RGBA', [x.point(lambda v: min(255, v * 2)) for x in (r, g, b)] + [a])

        slot_textures = {
            'skin': f'{model_name}_SKIN1',
            'skin_b': f'{model_name}_SKIN1B',
            'window': 'WINDOW',
            'headlight_left': f'{model_name}_HEADLIGHT',
            'headlight_right': f'{model_name}_HEADLIGHT',
            'brakelight_left': f'{model_name}_BRAKELIGHT',
            'brakelight_right': f'{model_name}_BRAKELIGHT',
        }
        slots = nfs6_ps2_car_texture_slots(model_name)
        export = Nfs6Ps2ModelExport(
            path,
            textures,
            lighting,
            lambda texture_id: (
                (slots[texture_id], named(slot_textures[slots[texture_id]])) if texture_id in slots else None
            ),
            animations,
        )
        os.makedirs(path_join(export.texture_dir, 'skins'), exist_ok=True)
        os.makedirs(path_join(export.texture_dir, 'lights'), exist_ok=True)

        sub_meshes = []
        for part_name, mesh, (turned, position) in nfs6_ps2_car_parts(model_name, meshes, wheels):

            def vertex(v, turned=turned, position=position):
                x, y, z = v
                if turned:
                    x, y = -x, -y
                x, y, z = x + position[0], y + position[1], z + position[2]
                # car X forward, Y left -> X right, Y forward
                return [-y, x, z]

            def normal(n, turned=turned):
                x, y, z = n
                if turned:
                    x, y = -x, -y
                return [-y, x, z]

            sub_meshes += export.objects(part_name, mesh, vertex, normal)

        skins = []
        for n in range(1, 10):
            skin = named(f'{model_name}_SKIN{n}')
            if skin is None:
                continue
            image = export.save(skin, f'skins/{model_name}_SKIN{n}')
            entry = {
                'name': f'SKIN{n}',
                'label': nfs6_ps2_paint_label(doubled(image)),
                'texture': f'textures/skins/{model_name}_SKIN{n}.png',
            }
            # the game takes the first paint of the table for a car type without this one (SLUS_203.62 0x188180)
            paint = next(
                (x for x in car_skins if x['car_type_index'] == car_type_index and x['skin_number'] == n),
                car_skins[0] if car_skins else None,
            )
            light = export.use_lighting(paint['lighting_material_hash']) if paint else None
            if paint:
                entry['paint_name'] = paint['name']
            if light:
                entry['lighting_material'] = light['name']
            skin_b = named(f'{model_name}_SKIN{n}B')
            if skin_b is not None:
                export.save(skin_b, f'skins/{model_name}_SKIN{n}B')
                entry['texture_b'] = f'textures/skins/{model_name}_SKIN{n}B.png'
            skins.append(entry)
        lights = {}
        for light in ['HEADLIGHT', 'BRAKELIGHT', 'REVERSELIGHT']:
            states = {}
            for state, suffix in [('off', ''), ('on', '_ON'), ('damaged', '_DAMAGE0')]:
                texture = named(f'{model_name}_{light}{suffix}')
                if texture is not None:
                    export.save(texture, f'lights/{model_name}_{light}{suffix}')
                    states[state] = f'textures/lights/{model_name}_{light}{suffix}.png'
            if states:
                lights[light.lower()] = states
        # the texture of every flare (eLightUpdateTextures 0x116488: texture 0 of the flare parameters)
        flare_texture = named('HEADLIGHTFLAREINNER')
        if flare_texture is not None:
            export.save(flare_texture, 'lights/HEADLIGHTFLAREINNER')
            export.texture_settings['HEADLIGHTFLAREINNER'] = nfs6_ps2_texture_settings(flare_texture[0])
        wheel_names = {0: 'fl', 1: 'fr', 2: 'rr', 3: 'rl'}
        car_wheels = [
            {
                'name': wheel_names.get(w['index'], str(w['index'])),
                'position': [-w['position']['y'], w['position']['x'], w['position']['z']],
                'radius': w['radius'],
            }
            for w in wheels
        ]
        scene = export.scene(
            sub_meshes, 'body', [{'name': f'wheel_{w["name"]}', 'position': w['position']} for w in car_wheels]
        )
        # as nfs-web draws the cars: unlit (the game's shading is Nfs6Ps2CarMeshController's), textures filtered with
        # mipmaps
        scene.unlit = True
        scene.texture_filter = 'linear_mipmap'
        paths = export_scenes([scene], path, self.settings)
        skins_path = path_join(path, 'skins.json')
        with open(skins_path, 'w') as f:
            json.dump(skins, f, indent=2)
        car_path = path_join(path, 'car.json')
        with open(car_path, 'w') as f:
            json.dump(
                {
                    'model': model_name,
                    'car_type': car_type['name'] if car_type else None,
                    'wheels': car_wheels,
                    'lights': lights,
                    'flares': nfs6_ps2_car_flares(data),
                    'flare_texture': ('textures/lights/HEADLIGHTFLAREINNER.png' if flare_texture is not None else None),
                    **export.info(),
                },
                f,
                indent=2,
            )
        # the car spec values of the model's car types, as GLOBALB's conversion writes them (car_types.json)
        from serializers.nfs6_ps2_car_specs import nfs6_ps2_car_spec_json

        car_types_path = path_join(path, 'car_types.json')
        with open(car_types_path, 'w') as f:
            json.dump({'car_types': nfs6_ps2_car_spec_json(model_car_types)}, f, indent=2)
        return paths + [skins_path, car_path, car_types_path]


class Nfs6Ps2ModelBundleSerializer(BaseFileSerializer):
    """NFS Hot Pursuit 2 (PS2) bundle of models (`Nfs6Ps2ModelBundle`: GLOBAL/INGAMEB, FRONTEND/FRONTB, the drivers, the
    dashboards): every mesh of its mesh packs a prop "props/<name>/" (names `prop_names`), in its own axes, as stored
    (Z up; the game places each mesh where it draws it), objects "<mesh>__<material>[__<n>]" as the car's
    (`Nfs6Ps2ModelExport`) and "model.json": the info JSON of `Nfs6Ps2CarMeshController` ("model": the mesh's name; no
    wheels, lights or paints); the textures of the bundle's texture packs, then of the linked ones
    (`NFS6_PS2_MODEL_TEXTURE_PACKS`), in "textures/" of the bundle's folder"""

    ui = MODEL_UI
    linked_files = NFS6_PS2_MODEL_TEXTURE_PACKS

    def __init__(self):
        super().__init__(is_dir=True)

    def serialize(self, data: dict, path: str, id=None, block=None, **kwargs) -> List[str]:
        import json
        from serializers.misc.world_props import PROPS_FOLDER, prop_names

        super().serialize(data, path, id, block, **kwargs)
        meshes = [m for pack in nfs6_ps2_mesh_packs(data) for m in nfs6_ps2_solid_pack_meshes(pack)]
        textures, lighting, animations = _nfs6_ps2_model_contents(data, id)
        # one export: every texture written once, in the bundle's "textures/"
        export = Nfs6Ps2ModelExport(path, textures, lighting, animations=animations)
        mesh_names = [re.sub(r'[^0-9A-Za-z_-]', '_', mesh.name.split('\0')[0]) or 'mesh' for mesh in meshes]
        names = prop_names({str(k): name for k, name in enumerate(mesh_names)})
        scenes, props = [], []
        for k, mesh in enumerate(meshes):
            # objects named by the prop: two meshes of one name keep their own lighting in model.json
            sub_meshes = export.objects(names[str(k)], mesh, list, list)
            scene = export.scene(sub_meshes, names[str(k)])
            scene.directory = path_join(PROPS_FOLDER, names[str(k)])
            scene.mtl_texture_path_func = lambda texture: f'../../textures/{texture}.png'
            scenes.append(scene)
            props.append((names[str(k)], mesh_names[k], sub_meshes))
        # every prop in one go: Blender started once for the .blend / gg-web-engine files
        files = export_scenes(scenes, path, self.settings)
        info = export.info()
        for name, mesh_name, sub_meshes in props:
            materials = {m.texture_id for m in sub_meshes}
            # an animated texture's frames are materials too
            for material in list(materials):
                materials |= set(((info['textures'].get(material) or {}).get('animation') or {}).get('frames') or [])
            objects = {m.name for m in sub_meshes}
            lights = {info['meshes'][o]['lighting_material'] for o in objects} | {'Default'}
            model_path = path_join(path, PROPS_FOLDER, name, 'model.json')
            with open(model_path, 'w') as f:
                json.dump(
                    {
                        'model': mesh_name,
                        'car_type': None,
                        'wheels': [],
                        'lights': {},
                        'textures': {m: v for m, v in info['textures'].items() if m in materials},
                        'meshes': {o: v for o, v in info['meshes'].items() if o in objects},
                        'lighting_materials': {n: v for n, v in info['lighting_materials'].items() if n in lights},
                        # for the GUI's polygon properties, which get the name hashes of a draw group
                        'texture_names': {
                            str(texture_id): material
                            for texture_id, material in export.materials.items()
                            if texture_id is not None and material in materials and material != 'untextured'
                        },
                        'lighting_material_names': {str(h): x['name'] for h, x in export.lighting.items()},
                    },
                    f,
                    indent=2,
                )
            files.append(model_path)
        return files


class Nfs6Ps2SolidPackSerializer(BaseFileSerializer):
    """NFS Hot Pursuit 2 (PS2) mesh pack (`Nfs6Ps2SolidPack`, a chunk of a bundle): its meshes as the export of a bundle
    of models (`Nfs6Ps2ModelBundleSerializer`), with the textures of the bundle holding it"""

    ui = MODEL_UI
    linked_files = NFS6_PS2_MODEL_TEXTURE_PACKS

    def __init__(self):
        super().__init__(is_dir=True)

    def serialize(self, data: dict, path: str, id=None, block=None, **kwargs) -> List[str]:
        super().serialize(data, path, id, block, **kwargs)
        bundle = nfs6_ps2_pack_bundle(id) if id else None
        return _serialize_nfs6_ps2_meshes(nfs6_ps2_solid_pack_meshes(data), bundle, path, id, self.settings)


class Nfs6Ps2MeshSerializer(BaseFileSerializer):
    """NFS Hot Pursuit 2 (PS2) mesh (`Nfs6Ps2Mesh`, a chunk of a mesh pack): as the export of a bundle of models
    (`Nfs6Ps2ModelBundleSerializer`), with the textures of the bundle holding its pack"""

    ui = MODEL_UI
    linked_files = NFS6_PS2_MODEL_TEXTURE_PACKS

    def __init__(self):
        super().__init__(is_dir=True)

    def serialize(self, data: dict, path: str, id=None, block=None, **kwargs) -> List[str]:
        super().serialize(data, path, id, block, **kwargs)
        mesh = nfs6_ps2_mesh(data)
        bundle = nfs6_ps2_pack_bundle(id) if id else None
        return _serialize_nfs6_ps2_meshes([mesh] if mesh else [], bundle, path, id, self.settings)


def _serialize_nfs6_ps2_meshes(meshes: List[NfsuMesh], bundle: Optional[dict], path: str, id, settings) -> List[str]:
    """NFS Hot Pursuit 2 (PS2) meshes (`nfs6_ps2_mesh`) in their own axes, textured from the texture packs of the
    bundle holding them and the linked ones of `id` (`_nfs6_ps2_model_contents`), with "model.json"
    (`_write_nfs6_ps2_model`)"""
    model = os.path.basename(id_to_path(id)) if id else None
    return _write_nfs6_ps2_model(meshes, _nfs6_ps2_model_contents(bundle, id), path, model, settings)


def _nfs6_ps2_model_contents(bundle: Optional[dict], id) -> tuple:
    """(textures, lighting materials, texture animations) of NFS Hot Pursuit 2 (PS2) models: of the bundle holding them,
    then of the linked files of `id` (`NFS6_PS2_MODEL_TEXTURE_PACKS`)"""
    packs = [x.path(id) for x in NFS6_PS2_MODEL_TEXTURE_PACKS if x.is_used_by(id)] if id else []
    bundles = ([bundle] if bundle else []) + nfs6_ps2_bundle_files(packs)
    textures, lighting = nfs6_ps2_pack_contents(bundles)
    return textures, lighting, nfs6_ps2_texture_animations(bundles)


def _write_nfs6_ps2_model(
    meshes: List[NfsuMesh], contents: tuple, path: str, model: Optional[str], settings
) -> List[str]:
    """NFS Hot Pursuit 2 (PS2) meshes as one model in `path` (`Nfs6Ps2ModelExport` of `contents`), with "model.json":
    the info JSON of `Nfs6Ps2CarMeshController` ("model": `model`; the names of the textures and lighting materials by
    name hash)"""
    import json

    textures, lighting, animations = contents
    export = Nfs6Ps2ModelExport(path, textures, lighting, animations=animations)
    sub_meshes = []
    names = {}
    for mesh in meshes:
        name = re.sub(r'[^0-9A-Za-z_-]', '_', mesh.name.split('\0')[0]) or 'mesh'
        names[name] = names.get(name, 0) + 1
        if names[name] > 1:
            name += f'_{names[name]}'
        sub_meshes += export.objects(name, mesh, list, list)
    paths = export_scenes([export.scene(sub_meshes, 'models')], path, settings)
    model_path = path_join(path, 'model.json')
    with open(model_path, 'w') as f:
        json.dump(
            {
                'model': model,
                'car_type': None,
                'wheels': [],
                'lights': {},
                **export.info(),
                # for the GUI's polygon properties, which get the name hashes of a draw group
                'texture_names': {
                    str(texture_id): name
                    for texture_id, name in export.materials.items()
                    if texture_id is not None and name != 'untextured'
                },
                'lighting_material_names': {str(name_hash): x['name'] for name_hash, x in export.lighting.items()},
            },
            f,
            indent=2,
        )
    return paths + [model_path]


def _nfsmw_mesh(
    header: dict, texture_ids: list, container: dict, faces_chunk, materials: list, light_materials: list = ()
) -> Optional[NfsuMesh]:
    """NFS Most Wanted mesh: vertex buffers are concatenated, triangles of every material are shifted by the offset of
    its buffer; the parts' light materials (by name hash) of the light materials chunk"""
    from resources.blackbox.geometries.nfsu import nfsmw_vertex_buffer_materials

    buffers = [x['vertices']['data'] for x in find_chunks(container['sub_chunks'], 0x00_13_4B_01)]
    groups = nfsmw_vertex_buffer_materials(materials)
    if faces_chunk is None or len(buffers) != len(groups) or not all(isinstance(b, list) for b in buffers):
        return None
    mesh = NfsuMesh(header['mesh_id'], header['mesh_name'])
    mesh.game = 'nfsmw'
    mesh.header_flags = header.get('flags', 0)
    mesh.texture_ids = texture_ids
    buffer_offsets = []
    for vertices in buffers:
        buffer_offsets.append(len(mesh.vertices))
        mesh.vertices.extend((v['position']['x'], v['position']['y'], v['position']['z']) for v in vertices)
        mesh.uvs.extend((v['u'], v['v']) for v in vertices)
    if buffers and all(not vertices or ('uv2' in vertices[0] and 'tangent' not in vertices[0]) for vertices in buffers):
        mesh.uvs1 = [(v['uv2'][0], v['uv2'][1]) for vertices in buffers for v in vertices]
    mesh.colors = nfsu_vertex_colors([v for vertices in buffers for v in vertices])
    if all(not vertices or 'normal' in vertices[0] for vertices in buffers):
        mesh.normals = [(v['normal']['x'], v['normal']['y'], v['normal']['z']) for vs in buffers for v in vs]
    material_buffer = {i: g for g, group in enumerate(groups) for i in group}
    faces = faces_chunk['faces']
    start = 0
    for i, material in enumerate(materials):
        end = start + material['indices_amount'] // 3
        offset = buffer_offsets[material_buffer[i]]
        texture_index = material['texture_index']
        mesh.parts.append(
            (
                texture_ids[texture_index] if 0 <= texture_index < len(texture_ids) else None,
                [[x + offset for x in t] for t in faces[start:end]],
            )
        )
        mesh.materials.append(material)
        light_index = material['light_material_index']
        mesh.part_flags.append(material['flags'])
        mesh.part_light_materials.append(light_materials[light_index] if light_index < len(light_materials) else None)
        mesh.part_materials.append(i)
        start = end
    return mesh


def _nfsmw_mesh_markers(header: dict, markers_chunk: Optional[dict]) -> List[Tuple[int, Tuple[float, float, float]]]:
    """(type, position) of an NFSMW mesh's markers (chunk 0x0013401A): the marker's translation less the translation of
    the header's transform, as speed.exe's scenery cull places a light flare of each (0x729120: marker +0x40 - solid
    +0x70, then the instance's matrix)"""
    if not markers_chunk:
        return []
    transform = header.get('transform') or [0.0] * 16
    pivot = transform[12:15] if len(transform) >= 15 else [0.0, 0.0, 0.0]
    return [
        (m['type'], tuple(float(m['matrix'][12 + k]) - float(pivot[k]) for k in range(3)))
        for m in markers_chunk.get('markers', [])
    ]


# the wheel labels the game looks up (TNFS PC, PSX, Saturn)
TNFS_WHEEL_LABELS = ('lt_frnt', 'rt_frnt', 'lt_rear', 'rt_rear')


def tnfs_saturn_orix_polygon_textures(data: dict, bank_names=None) -> List[Optional[str]]:
    """Exported texture name (`tnfs_saturn_texture_file_name`) of each polygon of a Saturn ORIX, assigned as the PSX
    game does (`orix_polygon_textures`): a material with `per_polygon_textures` gives its `polygon_textures` items, another
    one its `file_name`; the wheel materials `frntires` / `rertires` (no texture of their own) get `tyr4`, the export of
    `tire4`'s `Tir4` (the PSX game puts `tire4`'s texture on them at load). None for a polygon without a texture of the
    bank (`bank_names`, exported names; None to take every name as found)"""
    from serializers.tnfs_saturn import tnfs_saturn_texture_file_name

    names = [tnfs_saturn_texture_file_name(x) if x else None for x in orix_polygon_textures(data)]
    return [x if x and (bank_names is None or x in bank_names) else None for x in names]


def tnfs_wheel_labels_by_position(data: dict) -> Tuple[dict, List[Tuple[int, str, str]]]:
    """The model with its wheel labels (`TNFS_WHEEL_LABELS`) named by where their polygons are: left / right by the side
    of the left wheel points `fl*` (else negative x), front / rear by the side of the front ones (else positive z).
    Returns (data, [(polygon, label in the file, new label)] of the labels it renamed); data is the given dict when
    nothing changes"""
    vertices = data['vertices']['data']
    front_left = [vertices[x['index']] for x in data['fx_polys'] if x['name'].lower() in ('fl0', 'fl1')]
    left_sign = -1 if not front_left or front_left[0]['x'] < 0 else 1
    front_sign = 1 if not front_left or front_left[0]['z'] >= 0 else -1
    renamed = []
    labels = []
    for label in data['labels']:
        name = label['name']
        if name in TNFS_WHEEL_LABELS and label['index'] < len(data['polygons']):
            polygon = data['polygons'][label['index']]
            corners = [vertices[data['vmap'][polygon['offset_3d'] + k]] for k in range(polygon['polygon_type'] & 7)]
            x = sum(c['x'] for c in corners) / len(corners)
            z = sum(c['z'] for c in corners) / len(corners)
            side = 'lt' if (x < 0) == (left_sign < 0) else 'rt'
            end = 'frnt' if (z >= 0) == (front_sign > 0) else 'rear'
            new_name = f'{side}_{end}'
            if new_name != name:
                renamed.append((label['index'], name, new_name))
                label = {**label, 'name': new_name}
        labels.append(label)
    if not renamed:
        return data, []
    return {**data, 'labels': labels}, renamed


def subdivide_bilinear_quads(sub_model: SubMesh, texture_size: Tuple[int, int], max_texel_error=0.5, max_steps=8):
    """Lays the quads of a sub-mesh out as the Sega Saturn's VDP1 draws a distorted sprite: the whole texture mapped
    bilinearly onto the 4 corners (texture row v on the line from lerp(corner 0, corner 3, v) to lerp(corner 1,
    corner 2, v), texel u along it), not as two triangles split along the 0-2 diagonal, which shear the texture of a
    quad that is not a parallelogram (the windows' trapezoids). Such a quad becomes a grid of n x n quads on its
    bilinear patch, positions, UVs, morph deltas and vertex attributes interpolated alike; n is the fewest steps that
    keep the split's texture error under `max_texel_error` texels (it falls with n squared), at most `max_steps`.
    Parallelograms (a bilinear mapping of one is affine) and triangles stay as they are"""

    def lerp4(values, s, t):
        a, b, c, d = values
        return [
            (1 - s) * (1 - t) * a[k] + s * (1 - t) * b[k] + s * t * c[k] + (1 - s) * t * d[k] for k in range(len(a))
        ]

    def length(v):
        return math.sqrt(sum(x * x for x in v))

    # (values per vertex, whole numbers: the byte attributes)
    per_vertex_lists = [(sub_model.vertices, False), (sub_model.vertex_uvs, False)]
    per_vertex_lists += [(x, False) for x in sub_model.morph_targets.values()]
    per_vertex_lists += [(x, False) for x in sub_model.morph_target_normals.values()]
    per_vertex_lists += [(x, True) for x in sub_model.vertex_byte_attributes.values()]
    for values in (sub_model.vertex_colors, sub_model.vertex_normals):
        if len(values) == len(sub_model.vertices):
            per_vertex_lists.append((values, False))
    polygons = []
    for polygon in sub_model.polygons:
        if len(polygon) != 4:
            polygons.append(polygon)
            continue
        a, b, c, d = (sub_model.vertices[i] for i in polygon)
        # the bilinear term (zero for a parallelogram) against the mean edge length
        twist = length([a[k] - b[k] + c[k] - d[k] for k in range(3)])
        mean_edge = sum(length([q[k] - p[k] for k in range(3)]) for p, q in ((a, b), (b, c), (c, d), (d, a))) / 4
        if mean_edge == 0:
            polygons.append(polygon)
            continue
        # the two triangles' texture error at the quad's middle, about an eighth of the relative twist in texels
        texel_error = twist / mean_edge * max(texture_size) / 8
        steps = min(max_steps, max(1, math.ceil(math.sqrt(texel_error / max_texel_error))))
        if steps == 1:
            polygons.append(polygon)
            continue
        grid = {(0, 0): polygon[0], (steps, 0): polygon[1], (steps, steps): polygon[2], (0, steps): polygon[3]}
        for j in range(steps + 1):
            for i in range(steps + 1):
                if (i, j) in grid:
                    continue
                for values, whole in per_vertex_lists:
                    point = lerp4([values[x] for x in polygon], i / steps, j / steps)
                    values.append([round(x) for x in point] if whole else point)
                grid[(i, j)] = len(sub_model.vertices) - 1
        for j in range(steps):
            for i in range(steps):
                polygons.append([grid[(i, j)], grid[(i + 1, j)], grid[(i + 1, j + 1)], grid[(i, j + 1)]])
    sub_model.polygons = polygons


def _tnfs_saturn_car_bundle_path(id: str) -> Optional[str]:
    from serializers.tnfs_saturn import tnfs_saturn_car_bundle_path

    return tnfs_saturn_car_bundle_path(id_to_path(id))


TNFS_SATURN_CAR_BUNDLE = LinkedFile(
    'tnfs_saturn_car_bundle',
    'Car bundle',
    '`CARS/<car>.ALL` of the model `MODELS/<car>/*.orix`: its texture banks (high-poly, low-poly)',
    _tnfs_saturn_car_bundle_path,
    formats=('TnfsSaturnCarBundle',),
)


class TnfsSaturnOrixGeometrySerializer(OrixGeometrySerializer):
    """Sega Saturn TNFS (Over Drivin' GT-R) car model (`TnfsSaturnOrixGeometry`, `MODELS/<car>/high.orix` /
    `low.orix`), exported like the PC and PSX models (mesh names by label, texture and partition, fx dummies, steering
    morphs, no normals), so nfs-web's TnfsCarMeshController takes it as a PC car: textures from the first (high-poly) or
    second (low-poly) texture bank of `CARS/<car>.ALL`, the tyre textures named `tyr1`..`tyr4`, wheel labels named by
    the position of their polygons (`tnfs_wheel_labels_by_position`: the PGC10 labels its left front wheel `rt_frnt`),
    `car_colors.json` with the brake light colour next to the PNGs in `assets/` (high-poly)"""

    linked_files = [TNFS_SATURN_CAR_BUNDLE]

    def require_shpi(self, id):
        """(bank id, texture bank block, {'children': [{'alias': exported name, 'item': {'data': {width, height}}}]})
        of the model's textures"""
        from library import require_file
        from resources.eac.tnfs_saturn import tnfs_saturn_texture_name
        from serializers.tnfs_saturn import tnfs_saturn_texture_file_name

        orix_path = id_to_path(id)
        bundle_path = TNFS_SATURN_CAR_BUNDLE.path(id)
        if bundle_path is None:
            raise DataIntegrityException(f'Cannot find the car bundle CARS/<car>.ALL of {orix_path}')
        bundle_id, bundle_block, bundle_data = require_file(bundle_path)
        bank_name = 'low_poly_textures' if os.path.basename(orix_path).lower().startswith('low') else 'textures'
        bank = bundle_data[bank_name]
        self.texture_bank = bank
        self.texture_bank_high_poly = bank_name == 'textures'
        children = [
            {
                'alias': tnfs_saturn_texture_file_name(tnfs_saturn_texture_name(entry)),
                'item': {'data': {'width': entry['width_8'] * 8, 'height': entry['height']}},
            }
            for entry in bank['textures']
        ]
        return join_id(bundle_id, bank_name), bundle_block.field_blocks_map[bank_name], {'children': children}

    def _texture_size(self, image_data: dict) -> Tuple[int, int]:
        return image_data['width'], image_data['height']

    def _material_names(self, data: dict, texture_names: List[str]) -> List[str]:
        # a polygon without a texture (none in the game files) gets a black material
        return [
            x or f'{ORIP_FLAT_MATERIAL_PREFIX}000000' for x in tnfs_saturn_orix_polygon_textures(data, texture_names)
        ]

    def serialize(self, data: dict, path: str, id=None, block=None, **kwargs) -> List[str]:
        from serializers.tnfs_saturn import export_tnfs_saturn_texture_bank

        BaseFileSerializer.serialize(self, data, path)
        data, renamed = tnfs_wheel_labels_by_position(data)
        for polygon, old, new in renamed:
            logging.info(f'{id}: wheel label "{old}" of polygon {polygon} exported as "{new}" (its position)')
        bank_id, bank_block, bank_data, sub_models = self.build_mesh(data, id)
        # the game draws every polygon as a VDP1 distorted sprite (`TnfsSaturnOrixPolygon`): the texture bilinear
        texture_sizes = {c['alias']: self._texture_size(c['item']['data']) for c in bank_data['children']}
        for sub_model in sub_models.values():
            texture_size = texture_sizes.get(orip_material_texture(sub_model.texture_id or ''))
            if texture_size:
                subdivide_bilinear_quads(sub_model, texture_size)

        scene = Scene()
        scene.sub_meshes = [sm for sm in sub_models.values()]
        scene.dummies = orip_fx_dummies(data)
        scene.object_properties = {name: {'partition': p} for name, p in self.mesh_partitions.items()}
        scene.name = 'body'
        scene.obj_name = 'geometry'
        scene.mtl_name = 'material'
        for c in bank_data['children']:
            scene.mtl_texture_names.append(c['alias'])
            # colour index 0 of some textures is not drawn, every other texel is opaque
            scene.mtl_texture_alpha_modes[c['alias']] = 'cutout'
        scene.mtl_texture_path_func = lambda name: f'assets/{name}.png'
        for sub_model in sub_models.values():
            if (sub_model.texture_id or '').startswith(ORIP_FLAT_MATERIAL_PREFIX):
                scene.mtl_flat_colors[sub_model.texture_id] = (0, 0, 0)
        # as the PC models: nfs-web draws TNFS models unlit
        scene.export_normals = False
        tnfs_material_look(scene, sub_models.values(), is_car=True)
        export_tnfs_saturn_texture_bank(self.texture_bank, path_join(path, 'assets'), self.texture_bank_high_poly)
        return export_scenes([scene], path, self.settings)
