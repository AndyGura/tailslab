import json
import math
import os
import traceback
from copy import deepcopy
from types import SimpleNamespace
from typing import List, Dict, NamedTuple, Optional, Sequence, Tuple

import config
from library.linked_files import LinkedFile
from library.utils import path_join
from library.utils.id import id_to_path, join_id, path_to_name
from library.utils.colors import decode_colors, rgba_channels, rgba_floats
from resources.blackbox.chunks import find_chunk, find_chunks
from resources.eac.maps import RoadSplinePoint
from resources.eac.utils import rotate_list
from serializers import BaseFileSerializer
from serializers.base import MODEL_UI
from serializers.common.chunk_export import export_chunks, fingerprint
from serializers.common.three_d import (
    SubMesh,
    Mesh,
    Scene,
    export_scenes,
    road_path_curve,
    terrain_chunk_scene,
    track_map_scene,
    write_terrain_chunks_json,
)
from serializers.geometries import NFS6_PS2_VERTEX_COLOR_ONE
from serializers.misc.json_utils import compact_number

general_config = config.general_config()

# export_scenes settings of the GUI track viewer's chunk files: OBJ only
_GUI_CHUNK_EXPORT_SETTINGS = SimpleNamespace(
    geometry__save_obj=True, geometry__save_blend=False, geometry__export_to_gg_web_engine=False
)


def _add_back_faces(mesh: SubMesh):
    """Gives every polygon of the mesh a back face: the same corners the other way round, on vertices of their own
    (Blender drops a face on the vertices of another). For polygons a game draws from both sides"""
    count = len(mesh.vertices)
    mesh.vertices = mesh.vertices + [list(v) for v in mesh.vertices]
    mesh.vertex_uvs = mesh.vertex_uvs + [list(uv) for uv in mesh.vertex_uvs]
    mesh.polygons = mesh.polygons + [[i + count for i in reversed(polygon)] for polygon in mesh.polygons]


def _tnfs_track_fam_files(id: str, all_files: bool = False) -> List[str]:
    """FAM files of the TNFS track `SIMDATA/MISC/<track>.TRI`: `SIMDATA/ETRACKFM/<track>_001.FAM`, with `all_files`
    the other FAM files of the track in `ETRACKFM`, `GTRACKFM`, `NTRACKFM` and next to the TRI file too"""
    from library.utils.file_utils import find_files_case_insensitive

    path = id_to_path(id)
    directory = os.path.dirname(path)
    track = os.path.basename(path)[:3]
    sim_data_dir = os.path.dirname(directory) if os.path.basename(directory).upper() == 'MISC' else directory
    patterns = [path_join(sim_data_dir, 'ETRACKFM', f'{track}_001.FAM')]
    if all_files:
        patterns += [
            path_join(sim_data_dir, 'ETRACKFM', f'{track}_*.FAM'),
            path_join(sim_data_dir, 'GTRACKFM', f'{track}_*.FAM'),
            path_join(sim_data_dir, 'NTRACKFM', f'{track}_*.FAM'),
            path_join(directory or '.', f'{track}_*.FAM'),
        ]
    return find_files_case_insensitive(patterns)


TNFS_TRACK_FAM = LinkedFile(
    'tnfs_track_fam',
    'Track FAM',
    "The FAM of the track (`SIMDATA/ETRACKFM/<track>_001.FAM`): its textures (the fence's too), props and horizon",
    _tnfs_track_fam_files,
    offer=lambda id: _tnfs_track_fam_files(id, all_files=True),
)


class TriMapSerializer(BaseFileSerializer):
    ui = MODEL_UI
    linked_files = [TNFS_TRACK_FAM]

    def __init__(self):
        super().__init__(is_dir=True)

    class TerrainChunk:
        # The ceiling of a tunnel by the item mode of the road node: (the strip it takes the place of, the columns of
        # the terrain matrix its two edges run along). Columns: A10 A9 A8 A7 A6 A0 A1 A2 A3 A4 A5 = 0..10, strip i lies
        # between the columns i and i + 1. The game's geometry records (SE 0x4c49d4) put the ceiling of a left tunnel
        # in the place of the leftmost strip (A10-A9, texture column 9) and that of the right tunnel in the place of
        # the rightmost one (A4-A5, texture column 4), their edges named the other way round than a strip's: the
        # ceiling faces down
        TUNNEL_CEILINGS = {
            'left_tunnel_A4_A7': (0, 9, 3),
            'left_tunnel_A4_A8': (0, 9, 2),
            'left_tunnel_A5_A8': (0, 10, 2),
            'right_tunnel_A9_A2': (9, 7, 1),
        }
        # Fence heights of the original game (16.16 fixed point 0x20000 and 0xe666, chunk fence bit 0x20 = low)
        FENCE_HEIGHT = 2.0
        LOW_FENCE_HEIGHT = 0xE666 / 0x10000
        # matrix column indices: A10 A9 A8 A7 A6 A0 A1 A2 A3 A4 A5 = 0..10
        A2, A7, A8 = 7, 3, 2
        # item_mode (raw byte) of the chunk's first node -> the fence bottom vertex, from the game's terrain geometry
        # records (SE g_terrain_geometry 0x4c49d4, picked by g_terrain_geometry_by_item_mode 0x4bba64; DOS, PSX the
        # same). Tunnels draw no fence near the camera (SE only draws A2 / A8 at mid / far distance), so none here
        TUNNEL_ITEM_MODES = (7, 9, 12, 13)
        A8_FENCE_ITEM_MODES = (1, 14, 15, 16, 17, 18)
        LANE_SPLIT_ITEM_MODE, LANE_MERGE_ITEM_MODE = 0, 2
        # z-fighting workaround, see build_fence
        FENCE_WALL_MAX_ANGLE = math.radians(10)
        FENCE_WALL_SHIFT = 0.2

        def __init__(self, tri_id, tri_block, tri_data):
            self.tri_id = tri_id
            self.tri_block = tri_block
            self.tri_data = tri_data
            self.next_chunk = None
            self.matrix = None
            self.fence_texture_name = None
            self.fence_height = self.FENCE_HEIGHT
            # raw item_mode byte of the chunk's first node
            self.fence_item_mode = None
            self.has_left_fence = False
            self.has_right_fence = False
            self.lane_merge_initiated = False

        # for lane split and merge chunks. Happens in TNFS open tracks
        # pure magic. No idea how I wrote it
        def _make_vertex_offset(self, build_matrix_row, vertex_to_remove, vertex_to_duplicate, com_matrix_row):
            build_matrix_row = row = (
                build_matrix_row[:vertex_to_remove]
                + build_matrix_row[vertex_to_remove + 1 : vertex_to_duplicate + 1]
                + build_matrix_row[vertex_to_duplicate:]
            )
            # add a tiny offset for duplicated vertex so polygon will be rendered correctly
            row[vertex_to_duplicate - 1] = deepcopy(row[vertex_to_duplicate - 1])
            for i in ['x', 'y', 'z']:
                row[vertex_to_duplicate - 1][i] = (
                    row[vertex_to_duplicate - 1][i] * 0.99 + row[vertex_to_duplicate - 2][i] * 0.01
                )
            # fix vertex position in default matrix to omit holes in chunk connection (second point was removed from build matrix)
            row = com_matrix_row
            distance_to_left_vertex = math.sqrt(
                sum((row[vertex_to_remove][i] - row[vertex_to_remove - 1][i]) ** 2 for i in ['x', 'y', 'z'])
            )
            distance_to_right_vertex = math.sqrt(
                sum((row[vertex_to_remove][i] - row[vertex_to_remove + 1][i]) ** 2 for i in ['x', 'y', 'z'])
            )
            left_right_factor = distance_to_left_vertex / (distance_to_left_vertex + distance_to_right_vertex)
            # now vertex will be located on the straight line between neighbour vertices
            row[vertex_to_remove] = {
                i: row[vertex_to_remove - 1][i] * (1 - left_right_factor)
                + row[vertex_to_remove + 1][i] * left_right_factor
                for i in ['x', 'y', 'z']
            }
            return build_matrix_row, com_matrix_row

        def read_matrix(self, rows, reference_points: List[RoadSplinePoint]):
            # This matrix from http://auroux.free.fr/nfs/nfsspecs.txt :
            # D10   D9   D8   D7   D6   D0   D1   D2   D3   D4   D5  node 4n+3
            # |  T |  T |  T |  T |  T || T  | T  | T  | T  | T  |
            # |    |    |    |    |    ||    |    |    |    |    |
            # C10   C9   C8   C7   C6   C0   C1   C2   C3   C4   C5  node 4n+2
            # | 10 |  9 |  8 |  7 |  6 || 1  | 2  | 3  | 4  | 5  |
            # |    |    |    |    |    ||    |    |    |    |    |
            # B10   B9   B8   B7   B6   B0   B1   B2   B3   B4   B5  node 4n+1
            # |    |    |    |    |    ||    |    |    |    |    |
            # |    |    |    |    |    ||    |    |    |    |    |
            # A10---A9---A8---A7---A6---A0---A1---A2---A3---A4---A5  node 4n
            self.reference_points = reference_points
            self.matrix = [None] * 4
            for row_index in range(4):
                A0 = {
                    'x': rows[row_index][0]['x'] + reference_points[row_index]['position']['x'],
                    'y': rows[row_index][0]['y'] + reference_points[row_index]['position']['y'],
                    'z': rows[row_index][0]['z'] + reference_points[row_index]['position']['z'],
                }
                A15 = [{**rows[row_index][i + 1]} for i in range(5)]
                A610 = [{**rows[row_index][i + 6]} for i in range(5)]
                # Each point is relative to the previous point
                for i in range(5):
                    for j in ['x', 'y', 'z']:
                        A15[i][j] += A0[j] if i == 0 else A15[i - 1][j]
                        A610[i][j] += A0[j] if i == 0 else A610[i - 1][j]
                A610.reverse()
                self.matrix[3 - row_index] = A610 + [A0] + A15
            self.build_matrix = deepcopy(self.matrix)
            for row_index in range(4):
                if reference_points[row_index]['item_mode'] == 'lane_split':
                    self.build_matrix[3 - row_index], self.matrix[3 - row_index] = self._make_vertex_offset(
                        self.build_matrix[3 - row_index], 2, 6, self.matrix[3 - row_index]
                    )
                elif reference_points[row_index]['item_mode'] == 'lane_merge':
                    assert row_index == 0, Exception('Unexpected lane merge position!')
                    self.lane_merge_initiated = True

        def build_models(self, counter, texture_names):
            matrix = deepcopy(self.build_matrix)
            if self.next_chunk:
                matrix = [self.next_chunk.matrix[-1]] + matrix
                if self.lane_merge_initiated:
                    matrix[0], self.next_chunk.build_matrix[3] = self._make_vertex_offset(
                        matrix[0], 3, 6, self.next_chunk.build_matrix[3]
                    )
            models = []
            for i in range(10):
                inverted_matrix = [list(x) for x in zip(*matrix)]
                model = SubMesh()
                model.vertices = [[v['x'], v['y'], v['z']] for v in sum(inverted_matrix[i : i + 2], [])]
                # the ceiling of a tunnel takes the place of a strip (tunnels in Vertigo Ridge and Coastal #2)
                for j in range(5):
                    # we have 4 points, but 5 items in matrix. last should obey mode of 4th point
                    ceiling = self.TUNNEL_CEILINGS.get(self.reference_points[min(j, 3)]['item_mode'])
                    if ceiling and ceiling[0] == i:
                        for half, column in enumerate(ceiling[1:]):
                            point = inverted_matrix[column][j]
                            model.vertices[j + 5 * half] = [point['x'], point['y'], point['z']]
                # the game (SE 0x44b510 / 0x44ad5c, back face tests 0x449f90 / 0x44a0d0) draws a strip's quads seen
                # from above only, a ceiling's from below: counter-clockwise from there in the export's axes
                polygons = [
                    [
                        [i, 1 + i, int(len(model.vertices) / 2) + i],
                        [int(len(model.vertices) / 2) + i, 1 + i, int(len(model.vertices) / 2) + 1 + i],
                    ]
                    for i in range(int(len(model.vertices) / 2) - 1)
                ]
                model.polygons = [item for row in polygons for item in row]
                model.vertex_uvs = [
                    [
                        (x % int(len(model.vertices) / 2)) / 2,
                        (0 if x < int(len(model.vertices) / 2) else 1)
                        if i < int(len(model.vertices) / 2)
                        else (1 if x < int(len(model.vertices) / 2) else 0),
                    ]
                    for x in range(len(model.vertices))
                ]
                model.texture_id = 'background/' + texture_names[i - 5 if i >= 5 else 9 - i]
                model.name = f'terrain_chunk_{counter}_{i}_{model.texture_id}'
                models.append(model)
            for is_left, has_fence in [(True, self.has_left_fence), (False, self.has_right_fence)]:
                fence = self.build_fence(counter, is_left) if has_fence else None
                if fence:
                    models.append(fence)
            return models

        def _fence_columns(self, is_left) -> Optional[List[int]]:
            """Column of the fence bottom vertex in rows 0..3 of this chunk and in the next chunk's row 0"""
            mode = self.fence_item_mode
            if mode in self.TUNNEL_ITEM_MODES:
                return None
            if not is_left:
                return [self.A2] * 5
            if mode == self.LANE_SPLIT_ITEM_MODE:
                return [self.A7] + [self.A8] * 4
            if mode == self.LANE_MERGE_ITEM_MODE:
                return [self.A8] * 4 + [self.A7]
            if mode in self.A8_FENCE_ITEM_MODES:
                return [self.A8] * 5
            return [self.A7] * 5

        def _terrain_rows(self) -> list:
            """Rows 0..3 of this chunk and the next chunk's row 0 (if any) with the vertices the terrain polygons use.
            A lane split row of build_matrix lacks A8 (its columns are shifted), the matrix row has it on the A9-A7
            line instead; after a lane merge the terrain lacks the next chunk's row 0 A7, its build_matrix row has it on
            the A8-A6 line: the vertices of both lie on the rendered terrain edges"""
            rows = [
                self.matrix[3 - r]
                if self.reference_points[r]['item_mode'] == 'lane_split'
                else self.build_matrix[3 - r]
                for r in range(4)
            ]
            if self.next_chunk:
                rows.append(
                    self.next_chunk.build_matrix[3] if self.lane_merge_initiated else self.next_chunk.matrix[-1]
                )
            return rows

        def _fence_bottom(self, row, column, is_left) -> List[float]:
            # The original draws the fence straight on the terrain vertex, after the terrain of its row (painter's
            # algorithm), so the fence covers whatever terrain is coplanar with it. The web game uses a z-buffer: where a
            # vertical terrain wall rises from the fence vertex (e.g. ~220 nodes of TR7), the wall polygon and the fence
            # are coplanar and z-fight. Move the fence bottom there a bit towards the road along the terrain edge, so it
            # stays on the terrain and in front of the wall
            bottom = row[column]
            outward = row[column - 1 if is_left else column + 1]
            inward = row[column + 1 if is_left else column - 1]
            rise = outward['y'] - bottom['y']
            run = math.hypot(outward['x'] - bottom['x'], outward['z'] - bottom['z'])
            if rise > 0 and run <= rise * math.tan(self.FENCE_WALL_MAX_ANGLE):
                distance = math.dist([bottom[c] for c in 'xyz'], [inward[c] for c in 'xyz'])
                if distance > 0:
                    k = min(self.FENCE_WALL_SHIFT, distance / 2) / distance
                    return [bottom[c] * (1 - k) + inward[c] * k for c in 'xyz']
            return [bottom[c] for c in 'xyz']

        def build_fence(self, counter, is_left) -> Optional[SubMesh]:
            # The game (SE tnfs_render_track_fence 0x44a2b4, DOS 0x69719, PSX 0x80046484) draws one vertical quad per
            # node to the next node, from a terrain vertex picked by the item_mode of the chunk's first node, up by the
            # fence height
            columns = self._fence_columns(is_left)
            if columns is None:
                return None
            rows = self._terrain_rows()
            # in the order of the terrain polygons' matrix: the next chunk's row 0 first, then rows 3..0
            bottoms = [self._fence_bottom(rows[r], columns[r], is_left) for r in reversed(range(len(rows)))]
            model = SubMesh()
            for bottom in bottoms:
                model.vertices.append(bottom)
                model.vertices.append([bottom[0], bottom[1] + self.fence_height, bottom[2]])
            for i in range(len(bottoms) - 1):
                model.polygons.append([i * 2, i * 2 + 1, i * 2 + 3])
                model.polygons.append([i * 2 + 2, i * 2, i * 2 + 3])
            # the game maps the fence with the road polygon descriptor of its row, like the terrain polygons: half a
            # texture width per node, the full texture height from bottom (v = 1) to top (v = 0)
            model.vertex_uvs = [[(x // 2) / 2, 0 if x % 2 == 1 else 1] for x in range(len(model.vertices))]
            # the game draws a fence quad from both sides (no back face test in 0x44a2b4)
            _add_back_faces(model)
            model.texture_id = self.fence_texture_name
            model.name = f'terrain_chunk_{counter}_{"left" if is_left else "right"}fence_{self.fence_texture_name}'
            return model

    def _get_texture_name_from_id(self, is_opened_track, texture_id):
        if is_opened_track:
            return f'{math.floor(texture_id / 3)}/{hex(10 + texture_id % 3)[2:].upper()}000'
        else:
            return (
                '0/' + str(math.floor(texture_id / 3)).zfill(2) + hex(10 + texture_id % 3)[2:].upper() + '0'
            )  # zero scale is the biggest and always presented in FAM file

    def _background_texture_names(self, id) -> Optional[Dict[str, str]]:
        """Lower case -> on-disk case of the `<resource>/<alias>` names of the track's FAM (`TNFS_TRACK_FAM`)
        background bitmaps, None if the FAM can't be read"""
        from library import require_resource

        fam_path = TNFS_TRACK_FAM.path(id)
        if fam_path is None:
            return None
        try:
            (_, _, fam), _ = require_resource(path_to_name(fam_path))
            names = {}
            for i, resource in enumerate(fam['children'][0]['item']['data']['children']):
                for bitmap in resource['item']['data']['children']:
                    names[f'{i}/{bitmap["alias"]}'.lower()] = f'{i}/{bitmap["alias"]}'
            return names
        except OSError, KeyError, IndexError, TypeError:
            return None

    def _fence_texture_name(self, data, is_opened, texture_id, background_names) -> Optional[str]:
        # SE tnfs_render_load_track_textures 0x44c36c: on closed tracks the bitmaps ga00 / ga10 / ga20 replace
        # the ids (fence_texture_id // 3) * 3 + 0..2. It looks names up in upper, then in lower case; an id without a
        # bitmap stays empty and tnfs_render_track_fence draws nothing with it
        if not is_opened and texture_id // 3 == data['fence_texture_id'] // 3:
            name = f'0/ga{texture_id % 3}0'
        else:
            name = self._get_texture_name_from_id(is_opened, texture_id)
        if background_names is None:
            return name
        return background_names.get(name.lower())

    def _texture_ids(self, tex_id, frame_count, is_opened_track):
        tex_id = math.floor(tex_id / 4)
        return [
            f'{tex_id + i}/0000' if is_opened_track else f'0/{str(tex_id + i).rjust(2, "0")}00'
            for i in range(max(frame_count, 1))
        ]

    def _prop_json(
        self, data: dict, object_index: int, instance, is_opened_track, pivot_index: Optional[int] = None
    ) -> Dict:
        """object_index: index of the instance in the TRI's `props` (file order), the index the game engine refers to
        road objects by (tnfs-1995 `g_road_objects`, `g_sign_status`). pivot_index: the road spline point, which the
        position is relative to (the first point of the output chunk), None for world coordinates"""
        prop_definition = data['prop_descr'][instance['prop_descr_idx'] % len(data['prop_descr'])]
        spline_index = instance['road_point_idx']
        road_spline_vertex = data['road_spline'][spline_index]
        res = {
            'name': f'proxy_',
            'position': [
                instance['position']['x'] + road_spline_vertex['position']['x'],
                instance['position']['z'] + road_spline_vertex['position']['z'],
                instance['position']['y'] + road_spline_vertex['position']['y'],
            ],
            'rotation': [0, 0, -(instance['rotation'] + road_spline_vertex['orientation'])],
            'properties': {
                'is_prop': True,
                'type': prop_definition['type'],
                'road_index': spline_index,
                'object_index': object_index,
                # raw 8-bit rotation byte of the instance (relative to the road spline point), Nfs1Angle8 reads radians
                'object_rotation': round(instance['rotation'] * 256 / (2 * math.pi)) & 0xFF,
            },
        }
        if pivot_index is not None:
            pivot = data['road_spline'][pivot_index]['position']
            res['position'] = [
                res['position'][0] - pivot['x'],
                res['position'][1] - pivot['z'],
                res['position'][2] - pivot['y'],
            ]
        if prop_definition['type'] == 'model':
            res['properties'] = {**res['properties'], 'model_ref_id': prop_definition['data']['data']['resource_id']}
        elif prop_definition['type'] == 'bitmap':
            res['properties'] = {
                **res['properties'],
                'texture': ';'.join(
                    self._texture_ids(
                        prop_definition['data']['data']['resource_id'],
                        prop_definition['data']['data']['frame_count']
                        if prop_definition['flags']['is_animated']
                        else 1,
                        is_opened_track,
                    )
                ),
                'width': prop_definition['data']['data']['width'],
                'height': prop_definition['data']['data']['height'],
                'animation_interval': prop_definition['data']['data']['animation_interval'],
            }
        elif prop_definition['type'] == 'two_sided_bitmap':
            res['properties'] = {
                **res['properties'],
                'texture': ';'.join(
                    self._texture_ids(prop_definition['data']['data']['resource_id'], 1, is_opened_track)
                ),
                'back_texture': ';'.join(
                    self._texture_ids(prop_definition['data']['data']['resource_id_2'], 1, is_opened_track)
                ),
                'width': prop_definition['data']['data']['width'],
                'back_width': prop_definition['data']['data']['width_2'],
                'height': prop_definition['data']['data']['height'],
            }
        return res

    def render_tnfs_props(self, id, data, is_opened_track, min_id, max_id, pivot=(0, 0, 0)):
        meshes = []
        additional_textures = []
        for i, p in enumerate(data['props']):
            if p['road_point_idx'] > max_id or p['road_point_idx'] < min_id:
                continue
            descr = data['prop_descr'][p['prop_descr_idx']]
            spline_point = data['road_spline'][p['road_point_idx']]

            def position_mesh(mesh):
                mesh.rotate_z(-(p['rotation'] + spline_point['orientation']))
                mesh.pivot_offset = (
                    pivot[0] - (p['position']['x'] + spline_point['position']['x']),
                    pivot[1] - (p['position']['z'] + spline_point['position']['z']),
                    pivot[2] - (p['position']['y'] + spline_point['position']['y']),
                )

            if descr['type'] in ['bitmap', 'two_sided_bitmap']:
                width = descr['data']['data']['width']
                height = descr['data']['data']['height']
                mesh = SubMesh()
                mesh.name = f'prop_{i}'
                mesh.vertices = [
                    [-width / 2, 0, height],
                    [width / 2, 0, height],
                    [width / 2, 0, 0],
                    [-width / 2, 0, 0],
                ]
                mesh.vertex_uvs = [[0, 0], [1, 0], [1, 1], [0, 1]]
                mesh.polygons = [[0, 2, 3], [0, 1, 2]]
                # the game draws the bitmaps from both sides (SE 0x44a4b0 has no back face test)
                _add_back_faces(mesh)
                position_mesh(mesh)
                mesh.texture_id = (
                    'foreground/' + self._texture_ids(descr['data']['data']['resource_id'], 1, is_opened_track)[0]
                )
                meshes.append(mesh)
                if descr['type'] == 'two_sided_bitmap':
                    width_2 = descr['data']['data']['width_2']
                    mesh = SubMesh()
                    mesh.name = f'prop_{i}_2'
                    mesh.vertices = [
                        [width / 2, 0, height],
                        [width / 2, width_2, height],
                        [width / 2, width_2, 0],
                        [width / 2, 0, 0],
                    ]
                    mesh.vertex_uvs = [[0, 0], [1, 0], [1, 1], [0, 1]]
                    mesh.polygons = [[0, 2, 3], [0, 1, 2]]
                    _add_back_faces(mesh)
                    position_mesh(mesh)
                    mesh.texture_id = (
                        'foreground/' + self._texture_ids(descr['data']['data']['resource_id_2'], 1, is_opened_track)[0]
                    )
                    meshes.append(mesh)
            else:
                from library import require_resource

                fam_path = TNFS_TRACK_FAM.path(id)
                if fam_path is None:
                    raise FileNotFoundError('The FAM of the track with its props is not found')
                (prop_id, prop_block, prop_data), _ = require_resource(
                    join_id(
                        path_to_name(fam_path),
                        f'children/3/item/data/children/{descr["data"]["data"]["resource_id"]}/item/data/children/0'
                        f'/item/data',
                    )
                )
                from serializers import OripGeometrySerializer
                from serializers.geometries import orip_material_texture

                _, shpi_block, shpi_data, sub_models = OripGeometrySerializer().build_mesh(prop_data, prop_id)
                for mesh in sub_models.values():
                    mesh.name = f'prop_{i}_' + mesh.name
                    texture = orip_material_texture(mesh.texture_id) or ''
                    mesh.texture_id = f'props/{descr["data"]["data"]["resource_id"]}/0/assets/' + texture
                    position_mesh(mesh)
                    meshes.append(mesh)
                from resources.eac.bitmaps import EacImage

                for _, child, _, _ in shpi_block.items(shpi_data, EacImage):
                    additional_textures.append(
                        f'props/{descr["data"]["data"]["resource_id"]}/0/assets/{child["alias"]}'
                    )
        return (meshes, additional_textures)

    def _terrain_chunks(self, data, id, block, is_opened, texture_names: list) -> List['TriMapSerializer.TerrainChunk']:
        """Terrain chunks of the track, with their matrices read and linked; fence textures go to `texture_names`"""
        item_mode_names = RoadSplinePoint().field_blocks_map['item_mode'].enum_name_map
        background_names = self._background_texture_names(id)
        chunks = []
        for i, terrain_entry in enumerate(data['terrain']):
            road_path_index = i * 4
            chunk = self.TerrainChunk(id, block, data)
            chunk.read_matrix(terrain_entry['rows'], data['road_spline'][road_path_index : road_path_index + 4])
            fence = terrain_entry['fence']
            if fence['has_left_fence'] or fence['has_right_fence']:
                texture_name = self._fence_texture_name(data, is_opened, fence['texture_id'] + 32, background_names)
                if texture_name:
                    chunk.fence_texture_name = f'background/{texture_name}'
                    chunk.fence_height = chunk.LOW_FENCE_HEIGHT if fence['is_low'] else chunk.FENCE_HEIGHT
                    chunk.fence_item_mode = item_mode_names.index(data['road_spline'][road_path_index]['item_mode'])
                    chunk.has_left_fence = fence['has_left_fence']
                    chunk.has_right_fence = fence['has_right_fence']
                    texture_names.append(chunk.fence_texture_name)
            chunks.append(chunk)
        for i, chunk in enumerate(chunks):
            chunk.next_chunk = chunks[i + 1] if (i < len(chunks) - 1) else (None if is_opened else chunks[0])
        return chunks

    def _chunk_meshes(self, data, chunks, i, is_opened, texture_names: list) -> List[SubMesh]:
        """Terrain meshes of chunk `i` (export axes). Chunks must be built in ascending order, each one once: a lane
        merge chunk changes the first row of the next one"""
        terrain_entry = data['terrain'][i]
        names = [self._get_texture_name_from_id(is_opened, tid) for tid in terrain_entry['texture_ids']]
        texture_names.extend([f'background/{x}' for x in names])
        meshes = chunks[i].build_models(i, names)
        for mesh in meshes:
            mesh.change_axes(new_z='y', new_y='z')
        return meshes

    def _chunk_file_scene(
        self,
        id,
        data,
        is_opened,
        chunk_meshes,
        first,
        end,
        per_file,
        n,
        file_count,
        texture_names: list,
        add_props_to_obj: bool,
    ) -> Tuple[Scene, Dict]:
        """Scene of output file `n` (chunks `first`..`end` - 1) and its map dummy"""
        file_prefix = 'terrain_chunk' if per_file == 1 else f'terrain_block{per_file}'
        position = (
            data['road_spline'][first * 4]['position']['x'],
            data['road_spline'][first * 4]['position']['z'],
            data['road_spline'][first * 4]['position']['y'],
        )
        dummy = {
            'name': f'chunk_{n}',
            'position': position,
            'properties': {
                'is_chunk': True,
                'chunk': f'{file_prefix}_{n}',
            },
        }
        if n < file_count - 1:
            dummy['properties']['children'] = [f'chunk_{n + 1}']
        elif not is_opened:
            dummy['properties']['children'] = ['chunk_0']
        meshes = _merge_meshes_by_texture([mesh for meshes in chunk_meshes for mesh in meshes], f'{file_prefix}_{n}')
        for mesh in meshes:
            mesh.pivot_offset = position
        # nfs-web draws the terrain unlit
        scene = terrain_chunk_scene(f'{file_prefix}_{n}', meshes, export_normals=False)
        if add_props_to_obj:
            (meshes, txs) = self.render_tnfs_props(id, data, is_opened, first * 4, end * 4 - 1, position)
            scene.sub_meshes.extend(meshes)
            texture_names.extend(txs)
        else:
            scene.dummies = [
                self._prop_json(data, k, o, is_opened, first * 4)
                for k, o in enumerate(data['props'])
                if end * 4 > o['road_point_idx'] >= first * 4
            ]
            for j, d in enumerate(scene.dummies):
                d['name'] += str(j)
        return scene, dummy

    def chunk_fingerprints(self, data, id) -> List[str]:
        """Per terrain chunk: hash of the data its file (one chunk per file, props as dummies) is made of. A chunk
        builds on its own 4 road points and rows, the next chunk's first row and road point, and the previous chunk
        (a lane merge there changes this chunk's first row); its props are those of its road points"""
        is_opened = data['loop_chunk'] == 0
        count = len(data['terrain'])
        common = fingerprint(
            self.CHUNK_EXPORT_VERSION, is_opened, count, data['fence_texture_id'], self._background_texture_names(id)
        )
        props_by_chunk = [[] for _ in range(count)]
        for k, prop in enumerate(data['props']):
            if 0 <= prop['road_point_idx'] < count * 4:
                descr = data['prop_descr'][prop['prop_descr_idx'] % len(data['prop_descr'])]
                props_by_chunk[prop['road_point_idx'] // 4].append([k, prop, descr])
        spline = data['road_spline']
        result = []
        for i in range(count):
            neighbours = [j for j in (i - 1, i, i + 1) if not is_opened or 0 <= j < count]
            neighbours = [j % count for j in neighbours]
            result.append(
                fingerprint(
                    common,
                    [data['terrain'][j] for j in neighbours],
                    [spline[j * 4 : j * 4 + 4] for j in neighbours],
                    props_by_chunk[i],
                )
            )
        return result

    # change it when the chunk files change for the same data, so that the GUI's files are written again
    CHUNK_EXPORT_VERSION = 1

    def serialize_chunks(self, data: dict, path: str, id=None, block=None, chunks: List[int] = ()) -> Dict:
        """The GUI track viewer's export (serializers/common/chunk_export.py): OBJ file "terrain_chunk_<i>" per chunk,
        props as dummies of its "_extra.json", written for the requested chunks when out of date. Returns
        {'chunk_count': n, 'chunks': {i: {'fingerprint', 'files', 'position'}}}, position in export axes"""
        is_opened = data['loop_chunk'] == 0
        count = len(data['terrain'])

        def write_chunks(indices: List[int]) -> Dict[int, List[str]]:
            texture_names = []
            terrain_chunks = self._terrain_chunks(data, id, block, is_opened, texture_names)
            # a lane merge chunk changes the first row of the next chunk: build it first, as the full export does
            needed = sorted(
                set(indices) | {i - 1 for i in indices if i > 0 and terrain_chunks[i - 1].lane_merge_initiated}
            )
            meshes = {i: self._chunk_meshes(data, terrain_chunks, i, is_opened, texture_names) for i in needed}
            written = {}
            for i in indices:
                scene, _ = self._chunk_file_scene(id, data, is_opened, [meshes[i]], i, i + 1, 1, i, count, [], False)
                written[i] = export_scenes([scene], path, _GUI_CHUNK_EXPORT_SETTINGS)
            return written

        states = export_chunks(path, self.chunk_fingerprints(data, id), chunks, write_chunks)
        return {
            'chunk_count': count,
            'chunks': {
                i: {**state, 'position': _to_export_axes([data['road_spline'][i * 4]['position'][c] for c in 'xyz'])}
                for i, state in states.items()
            },
        }

    def serialize(self, data: dict, path: str, id=None, block=None, **kwargs) -> List[str]:
        super().serialize(data, path)
        is_opened = data['loop_chunk'] == 0

        # the FAM's textures as the converter exports the game folder: from the folder of the TRI's own export
        fam_path = TNFS_TRACK_FAM.path(id)
        try:
            fam_dir = os.path.relpath(fam_path, os.path.dirname(id_to_path(id)) or '.').replace('\\', '/')
        except TypeError, ValueError:
            fam_dir = f'../ETRACKFM/{id.split("/")[-1][:3]}_001.FAM'
        map_scene = track_map_scene(
            self.settings.maps__save_as_chunked,
            mtl_texture_path_func=lambda x: f'../{fam_dir}/{x}.png',
        )
        scenes = [map_scene]

        # add road spline to map scene
        spline = data['road_spline'][: len(data['terrain']) * 4]
        item_mode_names = RoadSplinePoint().field_blocks_map['item_mode'].enum_name_map
        curve = road_path_curve(
            [(x['position']['x'], x['position']['y'], x['position']['z']) for x in spline],
            closed=not is_opened,
            properties={
                # 'orientation': [-x['orientation'] for x in spline],
                'slope': [x['slope'] for x in spline],
                'slant': [x['slant'] for x in spline],
                'left_barrier_distance': [x['left_barrier'] for x in spline],
                'right_barrier_distance': [x['right_barrier'] for x in spline],
                'left_verge_distance': [x['left_verge'] for x in spline],
                'right_verge_distance': [x['right_verge'] for x in spline],
                'lanes_backward': [x['num_lanes'][0] for x in spline],
                'lanes_forward': [x['num_lanes'][1] for x in spline],
                # raw byte values, not enum names
                'item_mode': [item_mode_names.index(x['item_mode']) for x in spline],
                'left_shoulder_surface_type': [x['shoulder_surface_type'][0] for x in spline],
                'right_shoulder_surface_type': [x['shoulder_surface_type'][1] for x in spline],
                'left_fence': [x['fence_flag'][0] for x in spline],
                'right_fence': [x['fence_flag'][1] for x in spline],
                # unit vector to the right side of the road (raw int16 / 32768), on the axes of `points`
                'side_normal': [
                    {'x': x['side_normal']['x'] * 2, 'y': x['side_normal']['z'] * 2, 'z': x['side_normal']['y'] * 2}
                    for x in spline
                ],
                'max_ai_speed': [
                    data['ai_info'][math.floor(i / 4)]['top_speed'] for i in range(len(data['terrain']) * 4)
                ],
                'max_traffic_speed': [
                    data['ai_info'][math.floor(i / 4)]['safe_speed'] for i in range(len(data['terrain']) * 4)
                ],
            },
        )
        if is_opened:
            # a terminal road path point: when go backwards, race ends after this point
            curve['properties']['start_point_index'] = 12
            # a finish road path point
            curve['properties']['finish_point_index'] = data['num_chunks'] * 4 - 179
        map_scene.curves.append(curve)

        # build terrain chunks
        chunks = self._terrain_chunks(data, id, block, is_opened, map_scene.mtl_texture_names)
        # terrain meshes of every chunk
        chunk_meshes = [
            self._chunk_meshes(data, chunks, i, is_opened, map_scene.mtl_texture_names) for i in range(len(chunks))
        ]

        if self.settings.maps__save_as_chunked:
            # one output file ("terrain_chunk_<n>", "terrain_block<per_file>_<n>" for several chunks per file) holds
            # `maps__tnfs_chunks_per_file` chunks of the track, the last one can hold less
            per_file = max(1, int(self.settings.maps__tnfs_chunks_per_file))
            file_count = math.ceil(len(chunk_meshes) / per_file)
            for n in range(file_count):
                first, end = n * per_file, min((n + 1) * per_file, len(chunk_meshes))
                scene, dummy = self._chunk_file_scene(
                    id,
                    data,
                    is_opened,
                    chunk_meshes[first:end],
                    first,
                    end,
                    per_file,
                    n,
                    file_count,
                    map_scene.mtl_texture_names,
                    self.settings.maps__add_props_to_obj,
                )
                map_scene.dummies.append(dummy)
                scenes.append(scene)
        else:
            for meshes in chunk_meshes:
                map_scene.sub_meshes.extend(meshes)
            if self.settings.maps__add_props_to_obj:
                (meshes, txs) = self.render_tnfs_props(id, data, is_opened, 0, len(data['terrain']) * 4 - 1, (0, 0, 0))
                map_scene.sub_meshes.extend(meshes)
                map_scene.mtl_texture_names.extend(txs)
            else:
                prop_dummies = [
                    self._prop_json(data, k, o, is_opened)
                    for k, o in enumerate(data['props'])
                    if len(data['terrain']) * 4 > o['road_point_idx'] >= 0
                ]
                for i, d in enumerate(prop_dummies):
                    d['name'] += str(i)
                map_scene.dummies.extend(prop_dummies)

        if self.settings.maps__add_props_to_obj:
            resource_ids = [
                x['data']['data']['resource_id']
                for x in data['prop_descr']
                if x['type'] in ['bitmap', 'two_sided_bitmap']
            ]
            resource_ids += [
                x['data']['data']['resource_id_2'] for x in data['prop_descr'] if x['type'] == 'two_sided_bitmap'
            ]
            map_scene.mtl_texture_names.extend(
                [f'foreground/{self._texture_ids(x, 1, is_opened)[0]}' for x in resource_ids]
            )

        # export scenes
        return export_scenes(scenes, path, self.settings)


def _merge_meshes_by_texture(meshes: List[SubMesh], name_prefix: str) -> List[SubMesh]:
    """One mesh per texture, named "<name_prefix>_<texture>" (nfs-web and the GUI take the material from the text after
    the last "_"). Meshes must have the same pivot offset"""
    merged: Dict[str, SubMesh] = {}
    for mesh in meshes:
        if mesh.texture_id not in merged:
            merged[mesh.texture_id] = SubMesh()
            merged[mesh.texture_id].name = f'{name_prefix}_{mesh.texture_id}'
            merged[mesh.texture_id].texture_id = mesh.texture_id
            merged[mesh.texture_id].pivot_offset = mesh.pivot_offset
        merged[mesh.texture_id].extend(mesh)
    return list(merged.values())


# Animation delay units per second of NFS2-NFS4 animated props: NFS4's are sim ticks, 64 per second (nfs4.exe
# 0x4391b0 passes the sim tick to the keyframes 0x41ec50), NFS2 SE's too (nfs2sen.exe 0x42f700); assumed for NFS3
ANIMATION_DELAY_UNITS_PER_SECOND = 64


class TrackProp:
    """A prop placed on a NFS2-NFS4 track. Keyframes are (position, orientation) pairs in game coordinates (Y up), the
    orientation is a quaternion (x, y, z, w) or None. A static prop has one keyframe, an animated prop loops through
    them with `delay` between keyframes. Model vertices are rotated by the orientation, then moved to the position"""

    def __init__(self, model_id: str, keyframes: List[Tuple[tuple, Optional[tuple]]], delay=None, chunk_index=None):
        self.model_id = model_id
        self.keyframes = keyframes
        self.delay = delay
        # None: the chunk nearest to the first keyframe
        self.chunk_index = chunk_index
        # the prop is not confirmed to look like this in game (GUI hides it unless "show hidden fields" is on)
        self.is_unknown = False
        # more properties of the prop's dummy
        self.properties = {}

    @property
    def is_animated(self):
        return self.delay is not None


def _point(p: dict) -> tuple:
    return p['x'], p['y'], p['z']


def _quaternion(q: dict) -> tuple:
    return q['x'], q['y'], q['z'], q['w']


def _rotate_by_quaternion(q: Optional[tuple], v: list) -> list:
    if q is None:
        return list(v)
    x, y, z, w = q
    # v' = q v q^-1: t = 2 * cross(q.xyz, v), v' = v + w * t + cross(q.xyz, t)
    tx, ty, tz = 2 * (y * v[2] - z * v[1]), 2 * (z * v[0] - x * v[2]), 2 * (x * v[1] - y * v[0])
    return [v[0] + w * tx + y * tz - z * ty, v[1] + w * ty + z * tx - x * tz, v[2] + w * tz + x * ty - y * tx]


def _to_export_axes(p) -> list:
    # game coordinates (Y up) to exported ones (Z up), the same as Mesh.change_axes(new_z='y', new_y='z')
    return [p[0], p[2], p[1]]


def _quaternion_to_export_axes(q: Optional[tuple]) -> list:
    # swapping Y and Z axes mirrors the rotation axis and negates the angle. Returns (w, x, y, z), as Blender does
    if q is None:
        return [1, 0, 0, 0]
    x, y, z, w = q
    return [w, -x, -z, -y]


# Texture corners k0..k3 of nfs2sen.exe's track renderer (0x472290, 0x471540, 0x471710) in image space (u right, v
# down, as `Mesh.vertex_uvs`)
NFS2_TEXTURE_CORNER_UVS = [[0, 0], [1, 0], [1, 1], [0, 1]]


def nfs2_texture_corner_order(alignment: int) -> List[int]:
    """Corner order o of a NFS2 COL textures_map record by its `alignment` byte, as nfs2sen.exe's
    BWorld_SetupTextureOrders (0x4356e0) makes it with Tex_OrientCorners (0x475164): polygon slot o[k] gets texture
    corner k. Identity without any bit of 0x5e, else mirrored (0x10, else 0x40), then turned (0x02, else 0x04, else
    0x08)"""
    o = [0, 1, 2, 3]
    if not alignment & 0x5E:
        return o
    if alignment & 0x10:
        o = [o[1], o[0], o[3], o[2]]
    elif alignment & 0x40:
        o = [o[3], o[2], o[1], o[0]]
    if alignment & 0x02:
        o = [o[1], o[2], o[3], o[0]] if o[1] >= o[0] else [o[3], o[0], o[1], o[2]]
    elif alignment & 0x04:
        o = [o[2], o[3], o[0], o[1]]
    elif alignment & 0x08:
        o = [o[3], o[0], o[1], o[2]] if o[0] <= o[1] else [o[1], o[2], o[3], o[0]]
    return o


def nfs2_alignment_value(alignment) -> int:
    """The raw byte of a NFS2 textures_map `alignment`: its bit field data (a dict of flags) or an integer"""
    if isinstance(alignment, dict):
        from resources.eac.maps.nfs_common import NFS2_TEXTURE_ALIGNMENT_BITS

        return sum(bit for bit, name, _ in NFS2_TEXTURE_ALIGNMENT_BITS if alignment.get(name))
    return int(alignment)


def nfs2_texture_uvs(alignment) -> List[List[float]]:
    """UVs of the 4 vertices of a NFS2 TRK / prop polygon (in the order of its `vertices`) textured by a COL
    textures_map record with this `alignment` (bit field data or the raw byte). nfs2sen.exe's BWorld_AddTrackPolys
    (0x436ba0) gives the slots 0..3 the polygon vertices [v1, v0, v3, v2], so vertex j is slot j ^ 1 and gets the
    corner k where o[k] = j ^ 1 (`nfs2_texture_corner_order`)"""
    order = nfs2_texture_corner_order(nfs2_alignment_value(alignment))
    return [list(NFS2_TEXTURE_CORNER_UVS[order.index(j ^ 1)]) for j in range(4)]


# nfs2sen.exe's table 0x4c6318: the number of the lin texture (RENDER/PC/DTEXTURE.FSH) of a road line by (strip
# sort key & 6) | (line type >= 5), and of a type's second line by [first + 2]
NFS2_ROAD_LINE_TEXTURES = [2, 3, 4, 5, 6, 7, 4, 5, 2, 3]
# Lift of the exported road lines along the slices' normals in meters: they lie in the road surface, which the game
# draws first (no depth test between them), a depth-tested renderer would let them fight with the road
NFS2_ROAD_LINE_LIFT = 0.02


def _nfs2_line_edge(a: list, b: list) -> list:
    # the part of the edge a -> b nfs2sen.exe's line handlers cut off: (b - a) >> 4 + (b - a) >> 2, i.e. 5/16
    return [(b[k] - a[k]) * 5 / 16 for k in range(3)]


def _nfs2_mid(a: list, b: list) -> list:
    return [(a[k] + b[k]) / 2 for k in range(3)]


def nfs2_road_line_quads(
    line_type: int, key: int, p0: list, p1: list, p2: list, p3: list
) -> List[Tuple[str, List[list]]]:
    """Polygons of one NFS2 road line strip quad as nfs2sen.exe paints it near the camera (line drawing 0x44a510):
    (lin texture name, the 4 corners in slot order: slot k gets texture corner k, (0,0), (1,0), (1,1), (0,1)). p0..p3
    are the strip quad's points (BWorld_AddExtrablock9Strips 0x436d70: p0, p1 at record A, p1 on the side of the
    slice's right vector, p2, p3 at record B), key the strip's sort key (vertex A's raw x + z). Types 0..4 (yellow:
    lin2, lin4, lin6) and 5..9 (white: lin3, lin5, lin7) have the shape of type % 5 (handlers 0x44bb00, 0x44b6e0,
    0x44b250, 0x44a760, 0x44ace0): the middle 6/16 of the strip, its second half, both outer 5/16, the right whole and
    the left's second half, the left whole and the right's second half. Other types: nothing"""
    if not 0 <= line_type <= 9:
        return []
    shape, white = (line_type, 0) if line_type <= 4 else (line_type - 5, 1)
    texture = NFS2_ROAD_LINE_TEXTURES[(key & 6) | white]
    second_texture = NFS2_ROAD_LINE_TEXTURES[texture + 2]
    d = _nfs2_line_edge(p1, p0)
    e = _nfs2_line_edge(p3, p2)
    # A's edge (p1 .. p0) and B's edge (p3 .. p2) without their outer 5/16
    a_right, a_left = [p1[k] + d[k] for k in range(3)], [p0[k] - d[k] for k in range(3)]
    b_right, b_left = [p3[k] + e[k] for k in range(3)], [p2[k] - e[k] for k in range(3)]
    if shape == 0:
        quads = [(texture, [a_right, a_left, b_left, b_right])]
    elif shape == 1:
        quads = [(texture, [_nfs2_mid(a_right, b_right), _nfs2_mid(a_left, b_left), b_left, b_right])]
    elif shape == 2:
        quads = [(texture, [p1, a_right, b_right, p3]), (second_texture, [a_left, p0, p2, b_left])]
    elif shape == 3:
        quads = [
            (texture, [p1, a_right, b_right, p3]),
            (second_texture, [_nfs2_mid(a_left, b_left), _nfs2_mid(p0, p2), p2, b_left]),
        ]
    else:
        quads = [
            (texture, [_nfs2_mid(p1, p3), _nfs2_mid(a_right, b_right), b_right, p3]),
            (second_texture, [a_left, p0, p2, b_left]),
        ]
    return [(f'lin{t}', [list(c) for c in corners]) for t, corners in quads]


def _col_byte(value: float) -> int:
    # a COL slice vector component (FixedPointBlock, 1/128) as its signed byte
    return int(round(value * 128))


def nfs2_road_lines(
    records: list, vertices: list, raw_vertices: list, slices: list, first_slice: int, lift: float = 0
) -> List[Tuple[str, List[list]]]:
    """Road lines (lane and edge lines) of a NFS2 TRK block from its road_lines extrablock records, as nfs2sen.exe
    paints them over the nearest blocks (BWorld_AddExtrablock9Strips 0x436d70, then 0x44a510): (lin texture name,
    the 4 corners in slot order) per polygon, see `nfs2_road_line_quads`. vertices: the block's vertices in meters
    (game axes, those below nv8 moved to this block's position as the terrain's), raw_vertices: the parsed ones
    (Point3D dicts, the sort key), slices: the COL collision_data records. Record k and k + 1 make strip quad k when
    record k's line_type is not 0xff: P0 = vA - fA, P1 = vA + rA - fA, P2 = vB + fA, P3 = vB + rB + fA with fA the
    forward bytes of A's slice >> 1 and rA, rB the right bytes of A's and B's slice, in vertex units (1/256 m).
    `lift` moves every point along its slice's normal (export only)"""
    result = []
    for k in range(len(records) - 1):
        a, b = records[k], records[k + 1]
        if a['line_type'] == 0xFF:
            continue
        slice_a, slice_b = first_slice + a['slice'], first_slice + b['slice']
        if not (0 <= slice_a < len(slices) and 0 <= slice_b < len(slices)):
            continue
        if a['vertex_idx'] >= len(vertices) or b['vertex_idx'] >= len(vertices):
            continue
        sa, sb = slices[slice_a], slices[slice_b]
        forward = [(_col_byte(sa['forward'][c]) >> 1) / 256 for c in 'xyz']
        right_a = [_col_byte(sa['right'][c]) / 256 for c in 'xyz']
        right_b = [_col_byte(sb['right'][c]) / 256 for c in 'xyz']
        up_a = [sa['normal'][c] * lift for c in 'xyz']
        up_b = [sb['normal'][c] * lift for c in 'xyz']
        va, vb = vertices[a['vertex_idx']], vertices[b['vertex_idx']]
        p0 = [va[c] - forward[c] + up_a[c] for c in range(3)]
        p1 = [va[c] + right_a[c] - forward[c] + up_a[c] for c in range(3)]
        p2 = [vb[c] + forward[c] + up_b[c] for c in range(3)]
        p3 = [vb[c] + right_b[c] + forward[c] + up_b[c] for c in range(3)]
        raw = raw_vertices[a['vertex_idx']]
        key = int(round(raw['x'] * 256)) + int(round(raw['z'] * 256))
        result += nfs2_road_line_quads(a['line_type'], key, p0, p1, p2, p3)
    return result


def _add_slot_quads(model: Mesh, quads: List[Tuple[str, List[list]]]):
    """Adds polygons given by their corners in nfs2sen.exe's slot order (slot k gets texture corner k) to the model,
    in the vertex order of the track polygons (vertex j = slot j ^ 1, see `nfs2_texture_uvs`)"""
    for texture_name, corners in quads:
        base_idx = len(model.vertices)
        for j in range(4):
            model.vertices.append(list(corners[j ^ 1]))
            model.vertex_uvs.append(list(NFS2_TEXTURE_CORNER_UVS[j ^ 1]))
        model.polygons.append([base_idx, base_idx + 1, base_idx + 2, base_idx + 3])
        model.texture_ids.append(texture_name)


# UVs of a track polygon whose texture is not known
DEFAULT_QUAD_UVS = [[0, 1], [1, 1], [1, 0], [0, 0]]


def nfs3_col_alignment_uvs(alignment) -> List[List[float]]:
    """UVs of the 4 polygon vertices of a NFS3 COL prop by its textures_map `alignment` (enum name, or the value
    when it has none), not verified in nfs3.exe: (0,1), (1,1), (1,0), (0,0) shifted by 1, 2 or 3 vertices for
    rotate_*, mirrored for flip_h / flip_v, unchanged for other values"""
    uvs = DEFAULT_QUAD_UVS
    if str(alignment).startswith('rotate_90'):
        uvs = rotate_list(uvs, 1)
    elif str(alignment).startswith('rotate_180'):
        uvs = rotate_list(uvs, 2)
    elif str(alignment).startswith('rotate_270'):
        uvs = rotate_list(uvs, 3)
    elif alignment == 'flip_h':
        uvs = [uvs[1], uvs[0], uvs[3], uvs[2]]
    elif alignment == 'flip_v':
        uvs = [uvs[3], uvs[2], uvs[1], uvs[0]]
    return [list(uv) for uv in uvs]


def _add_quads(
    model: Mesh,
    polygons: list,
    vertices: list,
    get_texture,
    colors: Optional[list] = None,
    vertex_order: Sequence[int] = (0, 1, 2, 3),
    mirrored: bool = False,
    two_sided=None,
):
    """Adds quad polygons ({'vertices': [4 indexes], ...}) to the model. get_texture(polygon) returns
    (texture name, UVs of the 4 corners of the quad). `colors`: the vertex colours of `vertices`
    (`track_shading_colors`), given to the corners (the model's `vertex_colors`). `vertex_order`: the polygon's
    vertices that make the quad's corners 0..3 (its winding; corner k gets UV k), as the game draws them.
    `mirrored`: the corners are wound as the game draws them in its own axes (x right, y up, z forward), which the
    export mirrors (y and z swapped): the quad is written the other way round, so that the side the game draws is
    its front (counter-clockwise) in the export. `two_sided(polygon)`: the game draws the polygon from both sides (no
    back face test): it gets a back face with vertices of its own (Blender drops a face on the vertices of another)"""
    for p in polygons:
        texture_name, uvs = get_texture(p)
        for back_face in (False, True) if two_sided is not None and two_sided(p) else (False,):
            base_idx = len(model.vertices)
            for i, v_index in enumerate(p['vertices'][k] for k in vertex_order):
                model.vertices.append(list(vertices[v_index]))
                model.vertex_uvs.append(list(uvs[i]))
                if colors is not None:
                    model.vertex_colors.append(list(colors[v_index]))
            if mirrored != back_face:
                model.polygons.append([base_idx, base_idx + 3, base_idx + 2, base_idx + 1])
            else:
                model.polygons.append([base_idx, base_idx + 1, base_idx + 2, base_idx + 3])
            model.texture_ids.append(texture_name)


def nfs3_shading_tint(c: int, percent: int) -> int:
    """A colour channel (0..255) of NFS3 FRD vertex shading tinted by the ambient light percentage of its channel, as
    nfs3.exe does at load (0x419750 -> 0x419660): c * p / 100, integer division (at most 255 here: every NFS3 day
    HRZ has 100)"""
    return min(c * percent // 100, 255)


def nfs4_shading_tint(c: int, percent: int) -> int:
    """A colour channel (0..255) of NFS4 FRD vertex shading tinted by the ambient light percentage of its channel, as
    nfs4.exe does at load (0x4323f0 -> 0x432230): below 100 c * p / 100, above 100 c + (p - 100) * (255 - c) / 100,
    integer divisions (at most 255 here); 100 leaves it"""
    if percent < 100:
        return c * percent // 100
    if percent > 100:
        return min(c + (percent - 100) * (255 - c) // 100, 255)
    return c


def track_shading_colors(shading: list, percents: Tuple[int, int, int], tint) -> List[List[float]]:
    """Vertex colours [r, g, b] (0..1, the game's 8-bit values / 255, not linearized) of NFS3 / NFS4 FRD vertex
    shading (0xAARRGGBB), each channel tinted by `tint(c, percent)` with the ambient light percentage
    of its channel (`nfs3_shading_tint`, `nfs4_shading_tint`); the alpha is left out. The games draw a polygon's
    texel times its corners' colour (Direct3D modulate)"""
    import numpy as np

    # tinted value of every byte, per channel
    tinted = np.array([[tint(c, p) for c in range(256)] for p in percents], dtype=np.float64)
    channels = rgba_channels(decode_colors('argb8888', shading))[:, :3]
    return (tinted[np.arange(3), channels] / 255).tolist()


def _linked_text(id: str, linked: LinkedFile) -> Optional[str]:
    """The text of the linked file of the track `id`, None when there is none"""
    path = linked.path(id) if id else None
    if path is None:
        return None
    with open(path, 'rb') as f:
        return f.read().decode('utf-8', errors='replace')


def _with_white_vertex_colors(meshes: List[SubMesh]) -> List[SubMesh]:
    """`meshes`, those without vertex colours given white ones when the others have colours: every mesh of a GLB then
    has COLOR_0 (one shader draws them all; COL props of NFS3 have no shading)"""

    def colored(m):
        return len(m.vertices) > 0 and len(m.vertex_colors) == len(m.vertices)

    if any(colored(m) for m in meshes):
        for m in meshes:
            if not colored(m):
                m.vertex_colors = [[1.0, 1.0, 1.0] for _ in m.vertices]
    return meshes


def _require_linked(id: str, linked: LinkedFile):
    """`require_resource` of the linked file of the track `id`, FileNotFoundError without one"""
    from library import require_resource

    path = linked.path(id)
    if path is None:
        raise FileNotFoundError(f'{linked.label} of {id} not found')
    return require_resource(path_to_name(path))


def _require_linked_textures(id: str, linked: LinkedFile):
    """((id, block, data), None) of the SHPI of the track's linked texture archive (a QFS, or an FSH picked in the
    GUI), FileNotFoundError without one"""
    from library import require_resource_as
    from resources.eac.archives import ShpiBlock

    path = linked.path(id)
    shpi = require_resource_as(path_to_name(path), ShpiBlock) if path else None
    if shpi is None:
        raise FileNotFoundError(f'{linked.label} of {id} not found')
    return shpi, None


def _track_file_name(id: str) -> str:
    """File name of the track file `id` without extension"""
    return os.path.splitext(os.path.basename(id_to_path(id)))[0]


def _track_siblings(file_names):
    """A `LinkedFile.find` of the files next to the track file named `file_names(track file name without extension)`
    (the first one found is read)"""
    from library.utils.file_utils import find_files_case_insensitive

    def find(id):
        directory = os.path.dirname(id_to_path(id)) or '.'
        return find_files_case_insensitive([path_join(directory, x) for x in file_names(_track_file_name(id))])

    return find


def _track_folder_files(pattern: str):
    """A `LinkedFile.offer` of the files next to the track file matching `pattern` (wildcards in the name)"""
    from library.utils.file_utils import find_files_case_insensitive

    return lambda id: find_files_case_insensitive([path_join(os.path.dirname(id_to_path(id)) or '.', pattern)])


NFS2_TRACK_TEXTURES = LinkedFile(
    'nfs2_track_textures',
    'Textures',
    "`<track>0.QFS` next to the track: the images the COL's texture map picks, the horizon",
    _track_siblings(lambda track: [f'{track}0.QFS']),
    offer=_track_folder_files('*.QFS'),
)
NFS2_TRACK_COL = LinkedFile(
    'nfs2_track_col',
    'Props and texture map',
    '`<track>.COL` next to the track: the texture map of the polygons, the track-wide props',
    _track_siblings(lambda track: [f'{track}.COL']),
)


def _nfs2_road_line_textures_path(id: str) -> Optional[str]:
    from library.utils.file_utils import find_file_case_insensitive

    track_dir = os.path.dirname(id_to_path(id))
    return find_file_case_insensitive(
        path_join(os.path.dirname(os.path.dirname(track_dir)) or '.', 'RENDER', 'PC', 'DTEXTURE.FSH')
    )


NFS2_ROAD_LINE_FSH = LinkedFile(
    'nfs2_road_line_textures',
    'Road line textures',
    "The game's `RENDER/PC/DTEXTURE.FSH` (two folders up from the track): the `lin` images of the road lines",
    _nfs2_road_line_textures_path,
)
NFS3_TRACK_TEXTURES = LinkedFile(
    'nfs3_track_textures',
    'Textures',
    '`<track>0.QFS` next to the track: the images of the texture blocks, the horizon',
    _track_siblings(lambda track: [f'{track}0.QFS']),
    offer=_track_folder_files('*.QFS'),
)
NFS3_TRACK_COL = LinkedFile(
    'nfs3_track_col',
    'Props and road',
    '`<track>.COL` next to the track: the track-wide props, the road centre line and shortcuts (`track_route.json`)',
    _track_siblings(lambda track: [f'{track}.COL']),
)
NFS3_TRACK_HORIZON = LinkedFile(
    'nfs3_track_horizon',
    'Horizon settings',
    '`3<track>.HRZ` next to the track (the day one): the ambient light tinting the vertex shading',
    _track_siblings(lambda track: [f'3{track}.HRZ']),
)


def qfs_texture_name(names: List[Optional[str]], index: int) -> str:
    """The texture name of a track QFS image by index (`shpi_texture_names`), `<index:04>` for one the QFS lacks"""
    return names[index] if index < len(names) and names[index] is not None else f'{index:04}'


def shpi_texture_names(shpi_block, shpi_data: dict, save_palettes: bool) -> List[Optional[str]]:
    """Texture names of a track's QFS by SHPI item index: the file names (without extension) the items get in the
    track's "textures/" folder (`ShpiArchiveSerializer.export_file_names`: the escaped alias, with 0, 1... appended
    to a name taken before, ignoring case, so the 16 `CLIF` / `clif` images of NFS2 SE TR060.QFS are CLIF, CLIF0 ..
    CLIF14), None for an item not exported. NFS2-NFS4 polygons pick their image by this index, not by alias. Raises
    for an item without alias, as the export does"""
    from serializers.archives import ShpiArchiveSerializer

    names = ShpiArchiveSerializer.export_file_names(ShpiArchiveSerializer.items(shpi_data, shpi_block), save_palettes)
    return [names.get(i) for i in range(len(shpi_data['children']))]


def col_props(col_data: dict, get_texture) -> Tuple[List[TrackProp], Dict[str, Mesh]]:
    """Track-wide props of a NFS2/NFS3 COL file: models from its prop_descriptions extrablock, placed by props_7.
    get_texture(texture map index) returns (texture name, UVs of the 4 polygon vertices)"""
    descriptions = next(
        (x['data_records']['data'] for x in col_data['extrablocks'] if x['type'] == 'prop_descriptions'), []
    )
    records = [r for x in col_data['extrablocks'] if x['type'] == 'props_7' for r in x['data_records']['data']]
    return _prop_records(records, descriptions, 'col_', get_texture, None)


def _deduplicate_models(models: Dict[str, Mesh]) -> Dict[str, str]:
    """Model id -> id of the first model with the same geometry and textures (e.g. the same tree placed many times as
    separate objects)"""
    first_ids = {}
    result = {}
    for model_id, model in models.items():
        key = (
            tuple(tuple(round(c, 4) for c in v) for v in model.vertices),
            tuple(tuple(round(c, 5) for c in uv) for uv in model.vertex_uvs),
            tuple(tuple(p) for p in model.polygons),
            tuple(model.texture_ids),
            tuple(tuple(round(c, 4) for c in color) for color in model.vertex_colors),
        )
        result[model_id] = first_ids.setdefault(key, model_id)
    return result


def _prop_description_mesh(description: dict, get_texture) -> Mesh:
    model = Mesh()
    _add_quads(
        model,
        description['polygons'],
        [_point(v) for v in description['vertices']],
        lambda p: get_texture(p['texture']),
    )
    return model


def _prop_records(
    records: list, descriptions: list, model_prefix: str, get_texture, chunk_index
) -> Tuple[List[TrackProp], Dict[str, Mesh]]:
    """NFS2/NFS3 prop placements (props_7/props_18 extrablock records) and the models they use"""
    props = []
    models = {}
    for record in records:
        descr_idx = record['prop_descr_idx']
        if descr_idx >= len(descriptions):
            continue
        model_id = f'{model_prefix}{descr_idx}'
        position = record['position']['data']
        if record['type'] in ['static_prop', 'special_prop']:
            point = position['position'] if record['type'] == 'special_prop' else position
            prop = TrackProp(model_id, [(_point(point), None)], chunk_index=chunk_index)
        elif record['type'] == 'animated_prop':
            if not position['frames']:
                continue
            prop = TrackProp(
                model_id,
                [(_point(f['position']), _quaternion(f['orientation'])) for f in position['frames']],
                delay=position['anim_delay'],
                chunk_index=chunk_index,
            )
        else:
            continue
        if model_id not in models:
            models[model_id] = _prop_description_mesh(descriptions[descr_idx], get_texture)
        props.append(prop)
    return props, models


class EacTrackSerializer(BaseFileSerializer):
    """Common export of NFS2 (TRK), NFS3 and NFS4 (FRD) tracks: terrain chunks, props and QFS textures"""

    ui = MODEL_UI

    def __init__(self):
        super().__init__(is_dir=True)

    def _terrain_meshes(
        self,
        name: str,
        lods: List[List[list]],
        vertices: list,
        get_texture,
        pivot_offset=(0, 0, 0),
        colors: Optional[list] = None,
        **quad_options,
    ):
        """Terrain sub-meshes of a track block from its polygon lists by level of detail, the highest first: only the
        highest one, or every level with the setting maps__save_all_lods, then named "<name>_lod<level>" (the GUI's
        track viewer shows one level at a time). Polygons are quads, see `_add_quads` (`colors`: of `vertices`,
        `quad_options`: its `mirrored` and `two_sided`)"""
        all_lods = self.settings.maps__save_all_lods
        meshes = []
        for lod, polygon_lists in enumerate(lods if all_lods else lods[:1]):
            model = Mesh()
            model.name = f'{name}_lod{lod}' if all_lods else name
            model.pivot_offset = pivot_offset
            for polygons in polygon_lists:
                _add_quads(model, polygons, vertices, get_texture, colors, **quad_options)
            if model.polygons:
                meshes += model.sub_meshes()
        return meshes

    def _qfs_texture_names(self, texture_archive, keep=None) -> List[Optional[str]]:
        """`shpi_texture_names` of the track's QFS (`texture_archive()`) by the index the polygons use: of every item,
        or of those `keep(child)` takes; empty when the archive does not load"""
        try:
            (_, qfs_block, qfs_data), _ = texture_archive()
            names = shpi_texture_names(qfs_block, qfs_data, self.settings.images__save_palettes)
        except Exception:
            traceback.print_exc()
            return []
        return names if keep is None else [names[i] for i, x in enumerate(qfs_data['children']) if keep(x)]

    def _prop_meshes(self, model: Mesh, name: str, keyframe) -> List[SubMesh]:
        position, orientation = keyframe
        mesh = Mesh()
        mesh.name = name
        mesh.vertices = [_rotate_by_quaternion(orientation, v) for v in model.vertices]
        mesh.vertex_uvs = list(model.vertex_uvs)
        mesh.vertex_colors = list(model.vertex_colors)
        mesh.polygons = list(model.polygons)
        mesh.texture_ids = list(model.texture_ids)
        mesh.pivot_offset = (-position[0], -position[1], -position[2])
        return mesh.sub_meshes()

    def _export_prop_models(self, path: str, models: Dict[str, Mesh]) -> List[str]:
        """Exports every prop model in its own folder "props/<model id>/", like any other single model exported by the
        converter: "geometry.obj" + "material.mtl" (textures from "textures/" of the track), "body.glb" + "body.meta"
        for gg-web-engine (without materials: the game assigns track textures by mesh name "<model>__<texture>",
        like for terrain chunks)"""
        if not models:
            return []
        scenes = []
        for model_id in sorted(models):
            meshes = self._prop_meshes(models[model_id], model_id, ((0, 0, 0), None))
            for mesh in meshes:
                mesh.change_axes(new_z='y', new_y='z')
            scenes.append(
                Scene(
                    name='body',
                    sub_meshes=meshes,
                    obj_name='geometry',
                    mtl_name='material',
                    mtl_texture_names=sorted({m.texture_id for m in meshes if m.texture_id}),
                    mtl_texture_path_func=lambda x: f'../../textures/{x}.png',
                    bake_textures=False,
                    directory=f'{model_id}/',
                )
            )
        props_path = path_join(path, 'props/')
        os.makedirs(props_path, exist_ok=True)
        return export_scenes(scenes, props_path, self.settings)

    def _export_track(
        self,
        path: str,
        map_scene: Scene,
        chunks: List[Tuple[List[SubMesh], tuple]],
        props: List[TrackProp],
        prop_models: Dict[str, Mesh],
        texture_archive,
    ) -> List[str]:
        """
        chunks: (terrain meshes, chunk position) in game coordinates (Y up): world position of a vertex is
        `vertex - mesh.pivot_offset`. Props are baked into the chunk meshes (setting maps__add_props_to_obj), or else
        exported as dummies referencing models in "props/<model id>/" (see `_export_prop_models`). texture_archive is
        a function, which returns the QFS resource (id, block, data), exported to "textures/"
        """
        chunked = self.settings.maps__save_as_chunked
        pivots = [pivot for _, pivot in chunks]
        terrain = [list(meshes) for meshes, _ in chunks]
        prop_meshes = [[] for _ in chunks]
        dummies = [[] for _ in chunks]
        object_properties = [{} for _ in chunks]
        used_models = set()
        canonical_model_ids = _deduplicate_models(prop_models)

        def nearest_chunk(position):
            return min(range(len(pivots)), key=lambda i: sum((pivots[i][k] - position[k]) ** 2 for k in range(3)))

        for prop_i, prop in enumerate(props):
            model = prop_models.get(prop.model_id)
            if model is None or not pivots:
                continue
            model_id = canonical_model_ids[prop.model_id]
            position, orientation = prop.keyframes[0]
            chunk_i = prop.chunk_index if prop.chunk_index is not None else nearest_chunk(position)
            pivot = pivots[chunk_i] if chunked else (0, 0, 0)
            properties = {'is_prop': True, 'type': 'model', 'model_ref_id': model_id, **prop.properties}
            if prop.is_unknown:
                properties['is_unknown'] = True
            if prop.is_animated:
                # positions are in the same coordinates as the dummy/mesh position: relative to the chunk position
                # when the track is saved as chunks
                properties['animation'] = json.dumps(
                    {
                        'delay': prop.delay,
                        'frame_duration': max(prop.delay, 1) / ANIMATION_DELAY_UNITS_PER_SECOND,
                        'frames': [
                            {
                                'position': _to_export_axes([p[k] - pivot[k] for k in range(3)]),
                                'quaternion': _quaternion_to_export_axes(q),
                            }
                            for p, q in prop.keyframes
                        ],
                    }
                )
            if self.settings.maps__add_props_to_obj:
                meshes = self._prop_meshes(model, f'prop_{prop_i}', prop.keyframes[0])
                prop_meshes[chunk_i].extend(meshes)
                if prop.is_animated:
                    for mesh in meshes:
                        object_properties[chunk_i][mesh.name] = properties
            else:
                dummies[chunk_i].append(
                    {
                        'name': f'prop_{prop_i}',
                        'position': _to_export_axes([position[k] - pivot[k] for k in range(3)]),
                        'quaternion': _quaternion_to_export_axes(orientation),
                        'properties': properties,
                    }
                )
                used_models.add(model_id)

        for i in range(len(chunks)):
            for mesh in terrain[i] + prop_meshes[i]:
                mesh.change_axes(new_z='y', new_y='z', pivot=True)
        map_scene.mtl_texture_names = sorted(
            {m.texture_id for meshes in terrain + prop_meshes for m in meshes if m.texture_id}
        )

        scenes = [map_scene]
        if chunked:
            for i, pivot in enumerate(pivots):
                chunk_pos = _to_export_axes(pivot)
                for mesh in terrain[i] + prop_meshes[i]:
                    mesh.pivot_offset = tuple(mesh.pivot_offset[k] + chunk_pos[k] for k in range(3))
                scenes.append(
                    terrain_chunk_scene(
                        f'terrain_chunk_{i}',
                        _with_white_vertex_colors(terrain[i] + prop_meshes[i]),
                        dummies=dummies[i],
                        object_properties=object_properties[i],
                    )
                )
        else:
            for i in range(len(chunks)):
                map_scene.sub_meshes.extend(terrain[i] + prop_meshes[i])
                map_scene.dummies.extend(dummies[i])
                map_scene.object_properties.update(object_properties[i])
            _with_white_vertex_colors(map_scene.sub_meshes)

        exported_files = []
        # export QFS
        try:
            (shpi_id, shpi_block, shpi_data), _ = texture_archive()
            from serializers import ShpiArchiveSerializer

            ShpiArchiveSerializer().serialize(shpi_data, path_join(path, 'textures/'), shpi_id, shpi_block)
        except Exception:
            traceback.print_exc()

        exported_files += self._export_prop_models(path, {model_id: prop_models[model_id] for model_id in used_models})
        # export scenes
        return export_scenes(scenes, path, self.settings) + exported_files


# Levels of detail of a NFS2 TRK block, highest first: polygon sets <level>_polygons + <level>_extra_polygons
TRK_LODS = ['high', 'medium', 'low']

NFS2_COLLISION_FORMAT_VERSION = 1


def nfs2_collision_json(data: dict) -> dict:
    """The data of a NFS2 / NFS2 SE TRK that the game's road physics reads (nfs2sen.exe: polygon search 0x4384c0,
    barriers 0x44e8e0, track objects 0x441ec0), written as "collision.json" next to the track export. One entry per
    block, in block order (`block_idx`, every superblock's blocks one after the other):
    - `first_slice`: the block's first slice (COL collision_data record)
    - `vertices`: x, y, z of every vertex in the world, in meters on the game's axes (x right, y up, z forward), as the
      track is drawn: indexes below nv8 from the next block's position (block 0's for the last block), the others
      from this block's
    - `polygons`: the 4 vertex indexes of every `high_polygons` polygon (set 4, the road the physics searches) in
      their stored order A, B, C, D (polygon +4..+7: the game's point in quad test depends on it)
    - `surfaces`, `vectors`: the polygon_map record of every polygon: the whole surface byte (0x80 barriers, 0x40
      objects, low 6 bits the surface type; 0x0e not road) and the road_vectors index
    - `road_vectors`: normal x, y, z, forward x, y, z of every road_vectors record (raw / 32768)
    - `medians`: first polygon, polygon count, alt_slice_1, alt_slice_2 of every median_polygons record (one per
      slice of the block, from `first_slice` on)
    - `objects`: x, y, z (world, meters), radius (meters), object number, type (1 solid, 2 knockable) of every
      track_objects record
    Lists are flat; an extrablock the block lacks gives an empty list. Floats are rounded to 4 decimals (whole
    numbers written as ints), within 0.00005 of the file's values: vertices are 8.8 fixed point values plus 16.16
    block positions (whole 1 / 256 in every NFS2 SE track, so round(v * 256) / 256 gives a vertex back exactly), radii
    8.8, object positions 16.16, the vectors multiples of 1 / 32768"""
    from resources.eac.maps.nfs_common import PolygonMapExtraDataRecord, TrackObjectExtraDataRecord

    surface_block = PolygonMapExtraDataRecord().field_blocks_map['surface']
    object_type_block = TrackObjectExtraDataRecord().field_blocks_map['type']
    blocks = [b for sb in data['superblocks'] for b in sb['blocks']]
    positions = data['block_positions']
    result = []
    for block in blocks:
        block_i = block['block_idx']
        pivot = positions[block_i]
        next_pivot = positions[block_i + 1 if block_i < len(blocks) - 1 else 0]
        vertices = []
        for i, v in enumerate(block['vertices']):
            base = next_pivot if i < block['nv8'] else pivot
            vertices += [
                compact_number(base['x'] + v['x']),
                compact_number(base['y'] + v['y']),
                compact_number(base['z'] + v['z']),
            ]

        def records(kind):
            return [r for eb in block['extrablocks'] if eb['type'] == kind for r in eb['data_records']['data']]

        polygon_map = records('polygon_map')
        result.append(
            {
                'first_slice': block['first_slice'],
                'vertices': vertices,
                'polygons': [i for p in block['high_polygons'] for i in p['vertices']],
                'surfaces': [surface_block.to_raw(r['surface']) for r in polygon_map],
                'vectors': [r['vectors_idx'] for r in polygon_map],
                'road_vectors': [
                    compact_number(r[vector][axis])
                    for r in records('road_vectors')
                    for vector in ('normal', 'forward')
                    for axis in 'xyz'
                ],
                'medians': [
                    x
                    for r in records('median_polygons')
                    for x in (r['first_polygon'], r['num_polygons'], r['alt_slice_1'], r['alt_slice_2'])
                ],
                'objects': [
                    x
                    for r in records('track_objects')
                    for x in (
                        compact_number(r['position']['x']),
                        compact_number(r['position']['y']),
                        compact_number(r['position']['z']),
                        compact_number(r['radius']),
                        r['object_idx'],
                        object_type_block.to_raw(r['type']),
                    )
                ],
            }
        )
    return {'format_version': NFS2_COLLISION_FORMAT_VERSION, 'blocks': result}


class TrkMapSerializer(EacTrackSerializer):
    linked_files = [NFS2_TRACK_TEXTURES, NFS2_TRACK_COL, NFS2_ROAD_LINE_FSH]

    def serialize(self, data: dict, path: str, id=None, block=None, **kwargs) -> List[str]:
        super().serialize(data, path, id, block, **kwargs)

        col_data = None
        try:
            (_, _, col_data), _ = _require_linked(id, NFS2_TRACK_COL)
        except Exception:
            traceback.print_exc()

        def texture_archive():
            return _require_linked_textures(id, NFS2_TRACK_TEXTURES)

        # polygons and props refer to the COL textures_map, whose records pick the QFS image by index
        texture_map = []
        try:
            texture_map = col_data['extrablocks'][0]['data_records']['data']
        except Exception:
            traceback.print_exc()
        texture_names = self._qfs_texture_names(texture_archive)

        def get_texture(tex):
            """Texture name and UVs of the 4 polygon vertices by textures_map index"""
            if tex < len(texture_map):
                record = texture_map[tex]
                number = record['texture_number']
                if number < len(texture_names) and texture_names[number] is not None:
                    return texture_names[number], nfs2_texture_uvs(record['alignment'])
            return f'{tex:04}', DEFAULT_QUAD_UVS

        blocks = []
        for sb in data['superblocks']:
            blocks += sb['blocks']

        map_scene = track_map_scene(self.settings.maps__save_as_chunked)
        map_scene.curves.append(road_path_curve([_point(p) for p in data['block_positions']]))

        def polygon_texture(p):
            return get_texture(p['texture'])

        # COL slices: the road lines are placed by their vectors
        slices = next(
            (
                eb['data_records']['data']
                for eb in (col_data or {}).get('extrablocks', [])
                if eb['type'] == 'collision_data'
            ),
            [],
        )
        line_textures = set()

        chunks = []
        props = []
        prop_models = {}
        for block_i, block in enumerate(blocks):
            pivot = data['block_positions'][block['block_idx']]
            next_pivot = data['block_positions'][block['block_idx'] + 1 if block['block_idx'] < len(blocks) - 1 else 0]
            vertices = [[v['x'], v['y'], v['z']] for v in block['vertices']]
            for v in vertices[: block['nv8']]:
                v[0] += next_pivot['x'] - pivot['x']
                v[1] += next_pivot['y'] - pivot['y']
                v[2] += next_pivot['z'] - pivot['z']
            # each level of detail is its terrain and its extra set (rails, fences), as nfs2sen.exe draws a block
            # (0x4361a0), the highest first
            lods = [[block[f'{level}_polygons'], block[f'{level}_extra_polygons']] for level in TRK_LODS]
            meshes = self._terrain_meshes(
                f'block_{block_i}', lods, vertices, polygon_texture, (-pivot['x'], -pivot['y'], -pivot['z'])
            )
            # road lines, painted over the highest level of detail
            line_records = [
                r for eb in block['extrablocks'] if eb['type'] == 'road_lines' for r in eb['data_records']['data']
            ]
            lines = nfs2_road_lines(
                line_records, vertices, block['vertices'], slices, block['first_slice'], NFS2_ROAD_LINE_LIFT
            )
            if lines:
                line_model = Mesh()
                line_model.name = f'block_{block_i}_lod0' if self.settings.maps__save_all_lods else f'block_{block_i}'
                line_model.pivot_offset = (-pivot['x'], -pivot['y'], -pivot['z'])
                _add_slot_quads(line_model, lines)
                meshes += line_model.sub_meshes()
                line_textures.update(texture for texture, _ in lines)
            chunks.append((meshes, _point(pivot)))

            descriptions = next(
                (eb['data_records']['data'] for eb in block['extrablocks'] if eb['type'] == 'prop_descriptions'), []
            )
            records = [
                r
                for eb in block['extrablocks']
                if eb['type'] in ['props_7', 'props_18']
                for r in eb['data_records']['data']
            ]
            block_props, block_models = _prop_records(records, descriptions, f'block_{block_i}_', get_texture, block_i)
            props += block_props
            prop_models.update(block_models)

        if col_data:
            col_track_props, col_models = col_props(col_data, get_texture)
            props += col_track_props
            prop_models.update(col_models)

        files = self._export_track(path, map_scene, chunks, props, prop_models, texture_archive)
        collision_path = path_join(path, 'collision.json')
        with open(collision_path, 'w') as f:
            json.dump(nfs2_collision_json(data), f, separators=(',', ':'))
        return files + [collision_path] + _export_nfs2_line_textures(id, path, sorted(line_textures))


def _export_nfs2_line_textures(id: str, path: str, names: List[str]) -> List[str]:
    """Saves the lin images the road lines use (`names`) from the game's RENDER/PC/DTEXTURE.FSH (two folders up from
    the track, next to TRACKS; `NFS2_ROAD_LINE_FSH`) to "<path>/textures/<name>.png", next to the track's own
    textures, so the lines' meshes `block_<i>__lin<n>` find them like the terrain's. Nothing when the file is not
    found"""
    from library import require_resource_as
    from resources.eac.archives import ShpiBlock
    from resources.eac.bitmaps import EacImage
    from serializers import ImageSerializer

    if not names or not id:
        return []
    fsh_path = NFS2_ROAD_LINE_FSH.path(id)
    if not fsh_path:
        return []
    output = []
    try:
        fsh_id, shpi_block, shpi_data = require_resource_as(path_to_name(fsh_path.replace('\\', '/')), ShpiBlock)
        os.makedirs(path_join(path, 'textures'), exist_ok=True)
        for i, child, item_block, _ in shpi_block.items(shpi_data, EacImage):
            if child['alias'] not in names:
                continue
            image_id = join_id(fsh_id, 'children', str(i), 'item', 'data')
            image = ImageSerializer().to_png_image(child['item']['data'], item_block, image_id)
            ImageSerializer.save_png(image, path_join(path, f'textures/{child["alias"]}.png'))
            output.append(path_join(path, f'textures/{child["alias"]}.png'))
    except Exception:
        traceback.print_exc()
    return output


# Polygon chunks of a NFS3 FRD track block, which make the visible terrain, by level of detail (highest first): track
# and misc polygons of high, medium and low resolution (chunk 6 holds lane markings)
FRD_LOD_POLYGON_CHUNKS = [[4, 5], [2, 3], [0, 1]]

# The vertices of a NFS3 extra object (XOBJ) polygon in the order nfs3.exe draws them: 0x41b640 (the XOBJ polygons of
# 0x41ca40) fills the draw record's corner slots with vertices 1, 0, 3, 2, while 0x41b300 (the block's terrain, lane
# and POLYOBJ chunks) keeps 0, 1, 2, 3. The quad drawing (0x433bb0, 0x4332b0, set up by 0x434870) gives slot k the
# texture corner k of `texture_blocks` (u_k, v_k), and the back face test of both uses the slots' winding: a XOBJ
# polygon's texture is mirrored and its front side turned compared to the file's order (Hometown's trees: quads around
# the trunk, each a half tree picture; in file order u = 1 at the trunk for POLYOBJ trees, u = 0 for XOBJ ones)
NFS3_XOBJ_VERTEX_ORDER = (1, 0, 3, 2)

# How nfs3.exe's polygon drawing (0x41b300, 0x41b640) shows the sides of a FRD polygon, for `_add_quads`: its back face
# test takes the side the drawn corners wind around in the game's axes (the road polygons in their stored order: from
# above), and a polygon with `flags` 0x10 skips the test
NFS3_QUAD_SIDES = {'mirrored': True, 'two_sided': lambda polygon: bool(polygon['flags'] & 0x10)}


def nfs3_track_route(data: dict, col_data: Optional[dict]) -> dict:
    """The layout of a NFS3 track for the GUI's track viewer ("track_route.json", game coordinates, Y up): `chunks` the
    block positions (the pivots of the chunk files); `points` the slices, the road centre line nfs3.exe walks (centres
    of the COL collision_data records, road heading from their forward vector); `roads` the shortcuts. A shortcut has
    no slices of its own: the FRD position records of the slices at its two ends name each other (`alt_slice_1` /
    `alt_slice_2`, a run of neighbouring slice pairs per shortcut), nfs3.exe looks for a car that left the road there
    at the other end (0x41f330). Each run gives one straight road between the centres of its middle slice pair.
    Without COL slices (or with another number of them than the FRD position records: another game's COL), `points`
    are the block positions and there are no roads"""
    blocks = data['blocks']
    chunks = [{'x': b['position']['x'], 'y': b['position']['y'], 'z': b['position']['z']} for b in blocks]
    slices = []
    if col_data:
        slices = [
            r for x in col_data['extrablocks'] if x['type'] == 'collision_data' for r in x['data_records']['data']
        ]
    if not slices or len(slices) != sum(len(b['positions']) for b in blocks):
        return {
            'closed': True,
            'chunks': chunks,
            'points': [{'position': p, 'orientation': 0} for p in chunks],
            'roads': [],
        }
    centres = [{'x': r['position']['x'], 'y': r['position']['y'], 'z': r['position']['z']} for r in slices]
    points = [
        {'position': c, 'orientation': math.atan2(r['forward']['x'], r['forward']['z'])}
        for c, r in zip(centres, slices)
    ]
    links = []
    slice_i = 0
    for block in blocks:
        for position in block['positions']:
            links += [(slice_i, a) for a in (position['alt_slice_1'], position['alt_slice_2']) if slice_i < a]
            slice_i += 1
    runs = []
    for s, a in sorted(links):
        if runs and s - runs[-1][-1][0] <= 2 and abs(a - runs[-1][-1][1]) <= 2:
            runs[-1].append((s, a))
        else:
            runs.append([(s, a)])
    roads = []
    for run in runs:
        s, a = run[len(run) // 2]
        if a < len(centres):
            roads.append({'closed': False, 'points': [centres[s], centres[a]]})
    return {'closed': True, 'chunks': chunks, 'points': points, 'roads': roads}


NFS3_COLLISION_FORMAT_VERSION = 1


def nfs3_collision_json(data: dict) -> dict:
    """The data of a NFS3 FRD that the game's road physics reads (nfs3.exe: polygon search 0x41e990, road frame
    0x420230, walls 0x4304b0, track objects 0x430da0), written as "collision.json" next to the track export. One entry
    per block, in block order (block i holds the slices 8 i .. 8 i + 7: nfs3.exe finds a slice's block as slice >> 3):
    - `first_slice`: the block's first slice (`num_start_pos`)
    - `vertices`: x, y, z of the vertices the block's high-res track polygons use (chunk 4, the road the physics
      searches), in the world in meters on the game's axes (x right, y up, z forward), in the order of the block's
      vertex table (the others left out)
    - `polygons`: the 4 indexes into `vertices` of every chunk 4 polygon in their stored order (nfs3.exe takes the
      corners A, B, C, D as the stored vertices 1, 0, 3, 2, 0x41e6a0)
    - `surfaces`, `vectors`: the `polygons` (polygon data) record of every chunk 4 polygon: the whole surface byte
      (0x80 barriers, 0x40 objects, low 6 bits the surface type; low 4 bits 0xe never found) and the `vroad` index
    - `road_vectors`: normal x, y, z, forward x, y, z of every `vroad` record (raw / 32768)
    - `rows`: first polygon, polygon count, alt_slice_1, alt_slice_2 of every `positions` record (one per slice of the
      block, from `first_slice` on): the slice's row of chunk 4 polygons across the road and its shortcuts
    - `objects`: x, y, z (world, meters), radius (meters, as nfs3.exe takes it: halved for type 1, doubled for type 2,
      0x41ff20), global number (the object state index), type (1 solid, 2 knockable, 3 no collision) of every `xobj`
      reference
    Lists are flat. Floats are rounded to 4 decimals (whole numbers written as ints), within 0.00005 of the file's
    values"""
    from resources.eac.maps.nfs3 import FrdBlockPolygonData, FrdXobjRef

    flags_block = FrdBlockPolygonData().field_blocks_map['flags']
    object_type_block = FrdXobjRef().field_blocks_map['type']
    result = []
    for block_i, block in enumerate(data['blocks']):
        chunk = data['polygon_blocks'][block_i]['polygons'][4]
        polygons = chunk['data']['data'] if chunk['sz'] else []
        used = sorted({i for p in polygons for i in p['vertices']})
        index = {v: i for i, v in enumerate(used)}
        objects = []
        for r in block['xobj']:
            kind = object_type_block.to_raw(r['type'])
            # the s16 radius in 1 / 256 m, shifted as nfs3.exe does
            raw = round(r['radius'] * 256)
            radius = (raw >> 1 if kind & 0xF == 1 else raw * 2 if kind & 0xF == 2 else raw) / 256
            objects += [
                compact_number(r['position']['x']),
                compact_number(r['position']['y']),
                compact_number(r['position']['z']),
                compact_number(radius),
                r['global_no'],
                kind,
            ]
        result.append(
            {
                'first_slice': block['num_start_pos'],
                'vertices': [compact_number(block['vertices'][i][axis]) for i in used for axis in 'xyz'],
                'polygons': [index[i] for p in polygons for i in p['vertices']],
                'surfaces': [flags_block.to_raw(r['flags']) for r in block['polygons']],
                'vectors': [r['vroad_idx'] for r in block['polygons']],
                'road_vectors': [
                    compact_number(r[vector][axis])
                    for r in block['vroad']
                    for vector in ('normal', 'forward')
                    for axis in 'xyz'
                ],
                'rows': [
                    x
                    for r in block['positions']
                    for x in (r['polygon'], r['num_polygons'], r['alt_slice_1'], r['alt_slice_2'])
                ],
                'objects': objects,
            }
        )
    return {'format_version': NFS3_COLLISION_FORMAT_VERSION, 'blocks': result}


def nfs3_ambient_percent(id: str) -> Tuple[int, int, int]:
    """The ambient light percentages (R, G, B) of the NFS3 track `id` (`TR<nn>.FRD`): of its day `3TR<nn>.HRZ`, 100
    without one"""
    from resources.eac.horizons import parse_nfs3_horizon_settings

    text = _linked_text(id, NFS3_TRACK_HORIZON) if id else None
    settings = parse_nfs3_horizon_settings(text) if text else None
    return tuple(settings.ambient_percent) if settings else (100, 100, 100)


class FrdMapSerializer(EacTrackSerializer):
    """NFS3 track: terrain chunks (a block each), the block objects (POLYOBJ) with them, extra objects (XOBJ) and the
    COL file's objects as props, textures of `TR<nn>0.QFS`. Meshes of block and XOBJ vertices have the vertex
    shading as vertex colours (OBJ `v` colours, GLB COLOR_0), tinted by the day HRZ's ambient light
    (`track_shading_colors`); the COL props have none"""

    linked_files = [NFS3_TRACK_TEXTURES, NFS3_TRACK_COL, NFS3_TRACK_HORIZON]

    def serialize(self, data: dict, path: str, id=None, block=None, **kwargs) -> List[str]:
        super().serialize(data, path, id, block, **kwargs)
        ambient = nfs3_ambient_percent(id)

        def shading_colors(shading):
            return track_shading_colors(shading, ambient, nfs3_shading_tint)

        def texture_archive():
            return _require_linked_textures(id, NFS3_TRACK_TEXTURES)

        # Unlike NFS2 (TRK/COL), terrain polygon "tex_id" in FRD is not an index into the COL
        # texture map: it directly indexes the FRD file's own "texture_blocks" table, which in
        # turn stores the real index of the texture in the QFS/SHPI archive and UV-s of polygon corners
        texture_blocks = data['texture_blocks']
        texture_names = self._qfs_texture_names(texture_archive)

        def polygon_texture(p):
            if p['tex_id'] >= len(texture_blocks):
                return f'{p["tex_id"]:04}', DEFAULT_QUAD_UVS
            texture_block = texture_blocks[p['tex_id']]
            corners = texture_block['corners']
            uvs = [[corners[i * 2], corners[i * 2 + 1]] for i in range(4)]
            return qfs_texture_name(texture_names, texture_block['texture_id']), uvs

        blocks = data['blocks']
        map_scene = track_map_scene(self.settings.maps__save_as_chunked)
        map_scene.curves.append(road_path_curve([_point(x['position']) for x in blocks]))

        chunks = []
        for block_i, block in enumerate(blocks):
            polygon_block = data['polygon_blocks'][block_i]
            vertices = [_point(v) for v in block['vertices']]
            colors = shading_colors(block['vertex_shading'])
            lods = [
                [
                    polygon_block['polygons'][chunk_i]['data']['data']
                    for chunk_i in lod_chunks
                    if polygon_block['polygons'][chunk_i]['sz'] != 0
                ]
                for lod_chunks in FRD_LOD_POLYGON_CHUNKS
            ]
            meshes = self._terrain_meshes(
                f'block_{block_i}', lods, vertices, polygon_texture, colors=colors, **NFS3_QUAD_SIDES
            )
            # static objects of the block (POLYOBJ), their vertices are in the block's vertex table
            objects = Mesh()
            objects.name = f'block_{block_i}_objects'
            for chunk in polygon_block['polyobj']:
                if chunk['sz'] > 0:
                    for obj in chunk['data']['data']:
                        if obj['type'] == 1:
                            _add_quads(
                                objects, obj['data']['data'], vertices, polygon_texture, colors, **NFS3_QUAD_SIDES
                            )
            if objects.polygons:
                meshes += objects.sub_meshes()
            chunks.append((meshes, _point(block['position'])))

        # extra objects (XOBJ): 4 chunks per block, then one with objects not attached to any block. Their polygons
        # are drawn with the vertices in another order than the block's (`NFS3_XOBJ_VERTEX_ORDER`)
        props = []
        prop_models = {}
        for xobj_chunk_i, xobj_chunk in enumerate(data['extraobject_blocks']):
            block_i = xobj_chunk_i // 4 if xobj_chunk_i // 4 < len(blocks) else None
            for xobj_i, xobj in enumerate(xobj_chunk):
                model_id = f'xobj_{xobj_chunk_i}_{xobj_i}'
                model = Mesh()
                _add_quads(
                    model,
                    xobj['polygons'],
                    [_point(v) for v in xobj['vertices']],
                    polygon_texture,
                    shading_colors(xobj['vertex_shading']),
                    NFS3_XOBJ_VERTEX_ORDER,
                    **NFS3_QUAD_SIDES,
                )
                prop_models[model_id] = model
                xobj_data = xobj['data']['data']
                if xobj['cross_type'] == 4:
                    props.append(TrackProp(model_id, [(_point(xobj_data['pt_ref']), None)], chunk_index=block_i))
                elif xobj_data['animdata']:
                    props.append(
                        TrackProp(
                            model_id,
                            [(_point(f['pt']), _quaternion(f['orientation'])) for f in xobj_data['animdata']],
                            delay=xobj_data['anim_delay'],
                            chunk_index=block_i,
                        )
                    )

        # track-wide objects from the COL file
        col_data = None
        try:
            (_, _, col_data), _ = _require_linked(id, NFS3_TRACK_COL)
            texture_map = col_data['extrablocks'][0]['data_records']['data']

            def col_texture(tex):
                if tex >= len(texture_map):
                    return f'{tex:04}', DEFAULT_QUAD_UVS
                record = texture_map[tex]
                return qfs_texture_name(texture_names, record['texture_number']), nfs3_col_alignment_uvs(
                    record['alignment']
                )

            col_track_props, col_models = col_props(col_data, col_texture)
            # Texture numbers of COL models don't match the track QFS in NFS3 (e.g. TR00.COL has an airliner, which
            # gets brick textures), the archive they come from is not known
            for prop in col_track_props:
                prop.is_unknown = True
            props += col_track_props
            prop_models.update(col_models)
        except Exception:
            traceback.print_exc()

        files = self._export_track(path, map_scene, chunks, props, prop_models, texture_archive)
        route_path = path_join(path, 'track_route.json')
        with open(route_path, 'w') as f:
            json.dump(nfs3_track_route(data, col_data), f)
        collision_path = path_join(path, 'collision.json')
        with open(collision_path, 'w') as f:
            json.dump(nfs3_collision_json(data), f, separators=(',', ':'))
        return files + [route_path, collision_path]


# NFS4 tracks are 1 / 1.3 of their real size in the files (the nine tracks NFS4 shares with NFS3 are exactly the NFS3
# ones / 1.3, slices lie 6.0 / 1.3 apart), while nfs4.exe simulates the file units as meters with real-size cars. The
# export is in meters: every position and distance of the file times this. Cars are not scaled
NFS4_TRACK_SCALE = 1.3

# Polygon chunks of a NFS4 track block by level of detail (highest first), as nfs4.exe draws a block (0x437770, LOD
# table 0x5aef48): track and misc polygons of high, medium and low resolution
NFS4_LOD_POLYGON_CHUNKS = [
    ['polygons_high_res_track', 'polygons_high_res_misc'],
    ['polygons_med_res_track', 'polygons_med_res_misc'],
    ['polygons_low_res_track', 'polygons_low_res_misc'],
]
# Polygon chunks 7..10 of a NFS4 track block: the block objects, drawn at every level of detail. The lanes (chunk 6)
# are not exported: their texture numbers point past nfs4.exe's texture table
NFS4_OBJECT_POLYGON_CHUNKS = ['polygons_objects_0', 'polygons_objects_1', 'polygons_objects_2', 'polygons_objects_3']

# How nfs4.exe's polygon drawing (0x434690, 0x434c20) shows the sides of a FRD polygon, for `_add_quads`: it draws the
# corners in the order 1, 0, 3, 2 (the road polygons that way round: from above) and tests the back face by them, so
# the stored order is the front in the export's mirrored axes already (`nfs4_polygon_uvs` gives the stored vertices
# their texture corners); a polygon with `tex_flags.two_sided` skips the test
NFS4_QUAD_SIDES = {'two_sided': lambda polygon: bool(polygon['tex_flags']['two_sided'])}

# u, v repeats of the texture by NFS4 polygon `tex_flags.uv_tiling` (bits 6..8 of nfs4.exe's UV table index)
NFS4_UV_TILING = {
    'none': (1, 1),
    'u2': (2, 1),
    'v2': (1, 2),
    'u4': (4, 1),
    'v4': (1, 4),
    'clamped': (1, 1),
    'u2_': (2, 1),
    'v2_': (1, 2),
}


def nfs4_polygon_uvs(tex_flags: dict) -> List[List[float]]:
    """UVs of the 4 corners of a NFS4 polygon (image space, v down, as `Mesh.vertex_uvs`), as nfs4.exe's UV table 0x5aef6c (entry
    tex_flags & 0x1fc) gives them, without the table's 1/128 insets of repeating textures. The polygon drawing
    (0x434690, 0x434c20) passes the corners in the order 1, 0, 3, 2 with the 4 UV pairs of the entry"""
    corners = [(0, 0), (1, 0), (1, 1), (0, 1)]
    repeat_u, repeat_v = NFS4_UV_TILING.get(tex_flags['uv_tiling'], (1, 1))
    entry = []
    for i in range(4):
        u, v = corners[(i + tex_flags['rotation']) % 4]
        if tex_flags['mirror_u']:
            u = 1 - u
        if tex_flags['flip_v']:
            v = 1 - v
        entry.append([u * repeat_u, v * repeat_v])
    return [entry[1], entry[0], entry[3], entry[2]]


def _scaled(p: tuple, scale: float) -> tuple:
    return p[0] * scale, p[1] * scale, p[2] * scale


NFS4_TRACK_TEXTURES = LinkedFile(
    'nfs4_track_textures',
    'Textures',
    "`<track>0.QFS` named as the track file (`Tr0.QFS`, the night track's `TrN0.QFS`); a night track without its "
    "own archive (GT1, GT2, Park ship only the day's `Tr0.QFS`, which the night FRD's polygons index) the day one",
    _track_siblings(lambda track: [f'{track}0.QFS'] + ([f'{track[:-1]}0.QFS'] if track[-1:].lower() == 'n' else [])),
    offer=_track_folder_files('*.QFS'),
)


def _require_nfs4_texture_archive(id):
    return _require_linked_textures(id, NFS4_TRACK_TEXTURES)


def _is_mirrored_copy(shpi_child) -> bool:
    # Some NFS4 track textures are stored twice in a row under the same name: the original with a
    # "<nonmirrored>" text attachment, then a horizontally mirrored copy tagged "<mirrored>".
    # Polygon texture indices don't count the mirrored copies.
    item = shpi_child['item']['data']
    text = item.get('text') if isinstance(item, dict) else None
    return bool(text) and text['text'].startswith('<mirrored>')


def nfs4_track_ini_name(id: str) -> str:
    """The `.ini` of an NFS4 track file `id`, by its name: `TrN.ini` of the night track `Trn.frd` (nfs4.exe 0x432f80
    opens `Tr` + `n%s` at night, `g_gs_night`, when the file exists, else `Tr.frd`; its vertex shading a third as
    bright as the day one's, its textures `TRN0.QFS` where there is one), else `Tr.ini` of the day"""
    from library.loader import id_to_path

    basename = id_to_path(id).rpartition('/')[2][:-4] if id else ''
    return 'TrN.ini' if basename[-1:].lower() == 'n' else 'Tr.ini'


NFS4_TRACK_INI = LinkedFile(
    'nfs4_track_ini',
    'Track settings',
    "`Tr.ini` next to the track (the night track's `TrN.ini`): the ambient light tinting the vertex shading",
    lambda id: _track_siblings(lambda _: [nfs4_track_ini_name(id)])(id),
)


def nfs4_ambient_percent(id: str) -> Tuple[int, int, int]:
    """The ambient light percentages (R, G, B) of the NFS4 track file `id`: `[light]` of its `.ini`
    (`NFS4_TRACK_INI`, `nfs4_track_ini_name`), 100 without one"""
    from resources.eac.horizons import parse_nfs4_ambient_light

    text = _linked_text(id, NFS4_TRACK_INI) if id else None
    return parse_nfs4_ambient_light(text) if text else (100, 100, 100)


NFS4_TRACK_HEIGHTS = LinkedFile(
    'nfs4_track_heights',
    'Heights',
    '`heights.sim` next to the track: the ground heights of `collision.json` (the export only, the viewer does not '
    'draw them)',
    _track_siblings(lambda track: ['heights.sim']),
)
NFS4_TRACK_SPEEDS = LinkedFile(
    'nfs4_track_speeds',
    'AI speeds',
    '`spdFA.bin` next to the track: the AI speeds of `collision.json` (the export only, the viewer does not draw them)',
    _track_siblings(lambda track: ['spdFA.bin']),
)


class Nfs4FrdMapSerializer(EacTrackSerializer):
    """NFS4 track in meters (`NFS4_TRACK_SCALE`): terrain chunks (a block each, with its objects), extra objects as
    props, textures of `Tr0.QFS`, `vroad.json`. Every mesh has the vertex shading as vertex colours (OBJ `v` colours,
    GLB COLOR_0), tinted by the ambient light of the track's `.ini` (`nfs4_ambient_percent`, `track_shading_colors`)"""

    linked_files = [NFS4_TRACK_TEXTURES, NFS4_TRACK_INI, NFS4_TRACK_HEIGHTS, NFS4_TRACK_SPEEDS]

    def serialize(self, data: dict, path: str, id=None, block=None, **kwargs) -> List[str]:
        super().serialize(data, path, id, block, **kwargs)
        scale = NFS4_TRACK_SCALE
        ambient = nfs4_ambient_percent(id)

        def shading_colors(shading):
            return track_shading_colors(shading, ambient, nfs4_shading_tint)

        def texture_archive():
            return _require_nfs4_texture_archive(id)

        # Unlike NFS3, a NFS4 FRD polygon's texture field indexes the track's QFS/SHPI archive
        # (no local texture table in the FRD itself), and no per-polygon UV corners are
        # stored anywhere: the polygon flags pick them from a table of the executable
        # the polygons' texture numbers don't count the mirrored copies
        texture_names = self._qfs_texture_names(texture_archive, keep=lambda x: not _is_mirrored_copy(x))

        def polygon_texture(p):
            return qfs_texture_name(texture_names, p['texture']), nfs4_polygon_uvs(p['tex_flags'])

        # the exported coordinates are the file's times this
        map_scene = track_map_scene(self.settings.maps__save_as_chunked, meta_extras={'trackScale': scale})
        positions = [_scaled(_point(h['position']), scale) for h in data['blocks_headers']]
        map_scene.curves.append(road_path_curve(positions))

        chunks = []
        props = []
        prop_models = {}

        def add_extra_objects(chunk, model_prefix, chunk_index):
            for i, (header, xobj) in enumerate(zip(chunk['object_headers'], chunk['objects'])):
                model_id = f'{model_prefix}{i}'
                model = Mesh()
                _add_quads(
                    model,
                    xobj['polygons'],
                    [_scaled(_point(v), scale) for v in xobj['vertices']],
                    polygon_texture,
                    shading_colors(xobj['vertex_shading']),
                    **NFS4_QUAD_SIDES,
                )
                prop = nfs4_extra_object_prop(model_id, header, xobj, chunk_index, scale)
                if prop and model.polygons:
                    prop_models[model_id] = model
                    props.append(prop)

        for block_i, (position, trk_block) in enumerate(zip(positions, data['blocks'])):
            vertices = [_scaled(_point(v), scale) for v in trk_block['vertices']]
            colors = shading_colors(trk_block['vertex_shading'])
            lods = [[trk_block[name] for name in lod_chunks] for lod_chunks in NFS4_LOD_POLYGON_CHUNKS]
            meshes = self._terrain_meshes(
                f'block_{block_i}', lods, vertices, polygon_texture, colors=colors, **NFS4_QUAD_SIDES
            )
            # the block objects, drawn at every level of detail
            objects = Mesh()
            objects.name = f'block_{block_i}_objects'
            for name in NFS4_OBJECT_POLYGON_CHUNKS:
                _add_quads(objects, trk_block[name], vertices, polygon_texture, colors, **NFS4_QUAD_SIDES)
            if objects.polygons:
                meshes += objects.sub_meshes()
            chunks.append((meshes, position))
            for chunk_i in range(4):
                add_extra_objects(trk_block[f'extra_objects_{chunk_i}'], f'xobj_{block_i}_{chunk_i}_', block_i)
        # objects not attached to any block
        for chunk_i in range(2):
            add_extra_objects(data[f'global_objects_{chunk_i}'], f'xobj_global_{chunk_i}_', None)

        exported = self._export_track(path, map_scene, chunks, props, prop_models, texture_archive)
        # the virtual road (road centre line points with road orientation vectors and wall distances, the data of
        # NFS3 COL "collision_data"), as parsed (game axes, Y up), positions and distances in meters as the map
        vroad = deepcopy(data['vroad'])
        for record in vroad:
            record['ref_point'] = {k: v * scale for k, v in record['ref_point'].items()}
            for key in ['left_wall', 'right_wall', 'left_lane_width', 'right_lane_width']:
                record[key] *= scale
        vroad_file = path_join(path, 'vroad.json')
        with open(vroad_file, 'w') as f:
            json.dump(vroad, f)
        exported.append(vroad_file)
        # what the game's road physics reads (polygon records, walls, objects, ceilings, AI line), for other engines
        from serializers.nfs4_collision import nfs4_collision_json

        collision_file = path_join(path, 'collision.json')
        with open(collision_file, 'w') as f:
            json.dump(nfs4_collision_json(data, scale, *_nfs4_collision_siblings(id)), f, separators=(',', ':'))
        exported.append(collision_file)
        return exported


def _nfs4_collision_siblings(id) -> Tuple[Optional[dict], Optional[dict]]:
    """The parsed heights.sim and spdFA.bin next to the NFS4 track file `id` (`NFS4_TRACK_HEIGHTS`,
    `NFS4_TRACK_SPEEDS`), None for one missing or unreadable (its error is printed)"""

    def sibling(linked):
        if not id or not linked.path(id):
            return None
        try:
            (_, _, sibling_data), _ = _require_linked(id, linked)
            return sibling_data
        except Exception:
            traceback.print_exc()
            return None

    return sibling(NFS4_TRACK_HEIGHTS), sibling(NFS4_TRACK_SPEEDS)


def nfs4_extra_object_prop(
    model_id: str, header: dict, xobj: dict, chunk_index, scale: float = 1
) -> Optional[TrackProp]:
    """A NFS4 extra object as a prop, positions times `scale`. Vertices are relative to the object position; an
    animated object (type 3) moves along keyframes, a special object (type 6, physics prop) is rotated by its
    transform matrix, a billboard (type 2) turns to face the camera in the game (dummy property "billboard")"""
    if header['type'] == 3 and xobj['anim_data'] and xobj['anim_data']['keyframes']:
        animation = xobj['anim_data']
        return TrackProp(
            model_id,
            [(_scaled(_point(f['pt']), scale), _quaternion(f['orientation'])) for f in animation['keyframes']],
            delay=animation['delay'],
            chunk_index=chunk_index,
        )
    orientation = None
    if header['type'] == 6 and xobj['special_data']:
        # the matrix rotates vertices as row vectors (v' = v M): transposed for _matrix_to_quaternion
        t = xobj['special_data']['transform']
        orientation = _matrix_to_quaternion([t[0], t[3], t[6], t[1], t[4], t[7], t[2], t[5], t[8]])
    prop = TrackProp(model_id, [(_scaled(_point(header['pt']), scale), orientation)], chunk_index=chunk_index)
    if header['type'] == 2:
        prop.properties['billboard'] = True
    return prop


def _matrix_to_quaternion(m: list) -> tuple:
    """Rotation quaternion (x, y, z, w) of a row-major 3x3 rotation matrix, which transforms a vector as M v"""
    m00, m01, m02, m10, m11, m12, m20, m21, m22 = m
    trace = m00 + m11 + m22
    if trace > 0:
        s = 0.5 / math.sqrt(trace + 1)
        q = ((m21 - m12) * s, (m02 - m20) * s, (m10 - m01) * s, 0.25 / s)
    elif m00 > m11 and m00 > m22:
        s = 2 * math.sqrt(1 + m00 - m11 - m22)
        q = (0.25 * s, (m01 + m10) / s, (m02 + m20) / s, (m21 - m12) / s)
    elif m11 > m22:
        s = 2 * math.sqrt(1 + m11 - m00 - m22)
        q = ((m01 + m10) / s, 0.25 * s, (m12 + m21) / s, (m02 - m20) / s)
    else:
        s = 2 * math.sqrt(1 + m22 - m00 - m11)
        q = ((m02 + m20) / s, (m12 + m21) / s, 0.25 * s, (m10 - m01) / s)
    length = math.sqrt(sum(c * c for c in q)) or 1
    return tuple(c / length for c in q)


NFS6_ROUTE_COMPARTMENTS = LinkedFile(
    'nfs6_route_compartments',
    'Route compartments',
    '"drvpath.ini" next to "aipaths.dat": the track compartments the route goes through (without it: every one)',
    lambda id: _track_siblings(lambda _: ['drvpath.ini'])(id),
)
NFS6_ROUTE_TRACK_FOLDER = LinkedFile(
    'nfs6_route_track_folder',
    'Track folder',
    'The track folder, one up from the route\'s "levelNN": the compartments "compNN.o" and their textures ("track.fsh" '
    'or "persist.viv")',
    lambda id: os.path.dirname(os.path.dirname(id_to_path(id))) or '.',
    folder=True,
)


def nfs6_route_model_files(drvpath: Optional[str], track_dir: Optional[str]) -> List[str]:
    """Model files of NFS6 race route: compartments listed in its "drvpath.ini" ("compNN.o" in the track folder, all
    of them if the list can't be read). "levelG.o" of the route is not included: it is a set of props (signs,
    barrels, spike strips, helicopter) in their own local coordinates, placed by "level.dat" """
    import re
    from configparser import ConfigParser
    from library.utils.file_utils import find_files_case_insensitive

    if not track_dir:
        return []
    compartments = []
    if drvpath:
        try:
            ini = ConfigParser(strict=False)
            with open(drvpath, encoding='latin-1') as f:
                # sections of the file are indented by tabs
                ini.read_string('\n'.join(line.strip() for line in f))
            for i in range(ini.getint('path', 'nodenum')):
                compartment = ini.getint(f'node{i}', 'compartmentId')
                if compartment not in compartments:
                    compartments.append(compartment)
        except Exception:
            traceback.print_exc()
            compartments = []
    files = []
    if compartments:
        for compartment in compartments:
            files += find_files_case_insensitive([path_join(track_dir, f'comp{compartment:02d}.o')])
    else:
        files = [x for x in find_files_case_insensitive([path_join(track_dir, 'comp*.o')]) if re.search(r'\d\.o$', x)]
    return files


class Nfs6AiPathsSerializer(BaseFileSerializer):
    """NFS6 race route: geometry of route compartments, one terrain chunk per compartment. Chunk
    positions (centers of model bounding boxes, in game coordinates) are saved to "terrain_chunks.json" """

    ui = MODEL_UI

    linked_files = [NFS6_ROUTE_COMPARTMENTS, NFS6_ROUTE_TRACK_FOLDER]

    def __init__(self):
        super().__init__(is_dir=True)

    def serialize(self, data: dict, path: str, id=None, block=None, **kwargs) -> List[str]:
        import os
        from library import require_resource
        from library.loader import path_to_name
        from resources.eac.geometries.nfs6 import read_eagl_meshes
        from serializers.geometries import (
            eagl_sub_meshes,
            export_fsh_textures,
            find_eagl_texture_archive,
            eagl_texture_archive_name,
        )

        super().serialize(data, path, id, block, **kwargs)
        # texture archive name -> (archive, model meshes)
        models = []
        for file_path in nfs6_route_model_files(NFS6_ROUTE_COMPARTMENTS.path(id), NFS6_ROUTE_TRACK_FOLDER.path(id)):
            try:
                (model_id, _, model_data), _ = require_resource(path_to_name(file_path))
                models.append((model_id, os.path.basename(file_path), read_eagl_meshes(model_data)))
            except Exception:
                traceback.print_exc()
        archives = {}
        texture_names = {}
        alpha_modes = {}
        for model_id, file_name, meshes in models:
            archive_name = eagl_texture_archive_name(file_name)
            if archive_name not in archives:
                archives[archive_name] = (find_eagl_texture_archive(model_id), set())
            archives[archive_name][1].update(m.main_texture for m in meshes if m.main_texture)
        for archive_name, (archive, aliases) in archives.items():
            # images of different archives have the same names ("0000", "0001", ...)
            names, modes = export_fsh_textures(archive, aliases, path, archive_name[0])
            texture_names[archive_name] = names
            alpha_modes.update(modes)

        map_scene = track_map_scene(
            self.settings.maps__save_as_chunked,
            mtl_texture_names=list(alpha_modes.keys()),
            mtl_texture_alpha_modes=alpha_modes,
        )
        for graph_name in ['road_paths', 'helicopter_paths']:
            for ai_path in data[graph_name]['paths']:
                map_scene.curves.append(
                    {
                        'name': ai_path['name'],
                        'closed': False,
                        'points': [
                            [p['position']['x'], p['position']['z'], p['position']['y']] for p in ai_path['points']
                        ],
                    }
                )
        scenes = [map_scene]
        chunk_positions = []
        for i, (model_id, file_name, meshes) in enumerate(models):
            vertices = [v for m in meshes for v in m.vertices]
            if not vertices:
                vertices = [(0, 0, 0)]
            pivot = tuple((min(v[k] for v in vertices) + max(v[k] for v in vertices)) / 2 for k in range(3))
            names = texture_names[eagl_texture_archive_name(file_name)]
            sub_meshes = eagl_sub_meshes(meshes, names, f'{file_name.split(".")[0]}_', pivot)
            for mesh in sub_meshes:
                mesh.change_axes(new_z='y', new_y='z')
            if self.settings.maps__save_as_chunked:
                chunk_positions.append({'x': pivot[0], 'y': pivot[1], 'z': pivot[2]})
                scenes.append(terrain_chunk_scene(f'terrain_chunk_{i}', sub_meshes))
            else:
                for mesh in sub_meshes:
                    mesh.pivot_offset = (-pivot[0], -pivot[2], -pivot[1])
                map_scene.sub_meshes.extend(sub_meshes)
        exported = export_scenes(scenes, path, self.settings)
        if self.settings.maps__save_as_chunked:
            exported.append(write_terrain_chunks_json(path, chunk_positions))
        return exported


def nfsu_streaming_sections(bundle_data: dict) -> List[dict]:
    """Streamed sections listed in NFS Underground race bundle or NFSU2 location bundle"""
    for chunk in bundle_data['chunks']:
        if chunk['data'].get('chunk_id') in (0x00034107, 0x00034110) and 'sections' in chunk['data']:
            return chunk['data']['sections']
    return []


def find_nfsu_stream_file(bundle_path: str, sections: List[dict]) -> Optional[str]:
    """STREAM*.BUN file of NFS Underground race bundle (TRACKBnnnn.lzc) in the same folder: the one whose size
    matches the end of the last streamed section. NFSU2 stream file of location bundle LxRA.BUN is STREAMLxRA.BUN
    (padded after the last section)"""
    import os
    from library.utils.file_utils import find_files_case_insensitive

    if not sections:
        return None
    stream_end = max(s['offset'] + s['size'] for s in sections)
    directory = os.path.dirname(bundle_path)
    candidates = find_files_case_insensitive([path_join(directory, 'STREAM*.BUN')])
    for candidate in candidates:
        if os.path.getsize(candidate) == stream_end:
            return candidate
    for candidate in find_files_case_insensitive([path_join(directory, 'STREAM' + os.path.basename(bundle_path))]):
        if os.path.getsize(candidate) >= stream_end:
            return candidate
    return None


def nfsu_section_ranges(sections: List[dict]) -> List[dict]:
    """Sections to read from the stream file. Section "--" is skipped: it spans all other sections in NFSU and is a
    part of section "X0" in NFSU2. So is any other section spanning other sections"""
    sections = [s for s in sections if s['size'] > 0 and s['name'] != '--']
    res = []
    for s in sections:
        spans_other = any(
            o is not s
            and s['offset'] <= o['offset']
            and o['offset'] + o['size'] <= s['offset'] + s['size']
            and (o['offset'], o['size']) != (s['offset'], s['size'])
            for o in sections
        )
        if not spans_other:
            res.append(s)
    return res


class NfsuWorld:
    """Meshes (by mesh id), textures (by name hash: texture info, format, data chunk bytes) and sceneries
    (section number, scenery data) collected from NFS Underground chunk bundles; the path of the bundle they were
    loaded for (`bundle_path`, None if not known) and its floor triangles (`floor_grid`, made on first use)"""

    # shadow and reflection meshes are not part of the world geometry
    skipped_mesh_prefixes = ('SHD_', 'RFL_', 'SHADOW')
    # meshes the ground heights are taken from: terrain and roads (TRN_*), not the trees, lamps and roofs over the roads
    # or the panorama (PAN_*: distant hills and sea, under and over the city in NFSU2). None: every mesh
    floor_mesh_prefixes = ('TRN_',)
    # their triangles face up (counter-clockwise from above): the ones facing down are ceilings (tunnels, bridge decks)
    floor_faces_up = True
    # road meshes (TRN_CN_RoadA_CHOP_...), taken over the terrain under the same point
    road_mesh_marker = '_ROAD'
    # meshes of the road surface, kept apart from the rest in `scenery_parts` (keys (texture id, is road)) and named
    # "scenery<section>_<n>_road_<texture>" in the chunk export. None: parts by texture only
    road_part_prefixes = None
    # vertex colour (0xRRGGBBAA) of the meshes without any (`scenery_parts` with colours), and the channel values
    # exported as 1.0 (`NfsuTrackBundleSerializer`: the chunks' vertex colours, `rgba_floats`)
    default_vertex_color = 0xFFFFFFFF
    vertex_color_one = (255, 255, 255, 255)
    # instance flags of the objects drawn in races of one direction only (`race_object_scenes`), left out of the world
    # geometry (`scenery_parts`); 0: none
    race_direction_flags = 0

    def __init__(self):
        self.meshes = {}
        self.textures = {}
        # texture animations by frame texture (`texture_anim_pack_frames` of the `TextureAnimPack` chunks)
        self.animations = {}
        self.sceneries = []
        self.bundle_path = None
        # the NFSU2 location's roads file (`NFSU2_LOCATION_ROADS`), None for none
        self.routes_path = None
        self.floor_grid = None

    def collect(self, bundle_data: dict):
        import numpy as np
        from serializers.bitmaps import nfsu_texture_pack_textures
        from serializers.geometries import nfsu_geometry_meshes

        for chunk in bundle_data['chunks']:
            chunk_data = chunk['data']
            if not isinstance(chunk_data, dict):
                continue
            if chunk_data.get('header') == 0x80134000:
                for mesh in nfsu_geometry_meshes(chunk_data):
                    if mesh.mesh_id in self.meshes:
                        continue
                    # numpy arrays take a fraction of memory of lists of tuples: a city has tens of thousands meshes
                    mesh.vertices = np.array(mesh.vertices, dtype=np.float64).reshape(-1, 3)
                    mesh.uvs = np.array(mesh.uvs, dtype=np.float64).reshape(-1, 2)
                    mesh.parts = [
                        (texture_id, np.array(triangles, dtype=np.int64).reshape(-1, 3))
                        for texture_id, triangles in mesh.parts
                    ]
                    self.meshes[mesh.mesh_id] = mesh
            elif chunk_data.get('chunk_id') == 0xB3300000:
                for info, d3d_format, data in nfsu_texture_pack_textures(chunk_data):
                    self.textures.setdefault(info['name_hash'], (info, d3d_format, data))
            elif chunk_data.get('chunk_id') == 0xB0300100:
                from serializers.bitmaps import texture_anim_pack_frames

                for texture_hash, animation in texture_anim_pack_frames(chunk_data).items():
                    self.animations.setdefault(texture_hash, animation)
            elif chunk_data.get('chunk_id') == 0x80034100:
                header = find_chunk(chunk_data['sub_chunks'], 0x00034101)
                infos = (find_chunk(chunk_data['sub_chunks'], 0x00034102) or {}).get('infos', [])
                instances = (find_chunk(chunk_data['sub_chunks'], 0x00034103) or {}).get('instances', [])
                self.sceneries.append((header['section_number'] if header else 0, infos, instances))

    def scenery_parts(
        self,
        infos: list,
        instances: list,
        more_skipped_prefixes: Tuple[str, ...] = (),
        kept_prefixes: Optional[Tuple[str, ...]] = None,
        with_colors: bool = False,
        race_direction: Optional[int] = None,
    ) -> Dict[Optional[int], tuple]:
        """World geometry of scenery: texture id (with `road_part_prefixes`: (texture id, whether the mesh is of the road
        surface)) -> (vertices, uvs, triangles), with `with_colors` also the vertex
        colours (RGBA ints 0xRRGGBBAA; meshes without colours give `default_vertex_color`). Meshes named with
        `skipped_mesh_prefixes` (or `more_skipped_prefixes`) are skipped, so are all but those named with
        `kept_prefixes` if given. The instances drawn in races of one direction only (`race_direction_flags`) are left
        out, or with `race_direction` (one of those flags) only that direction's are taken"""
        import numpy as np

        parts = {}
        for instance in instances:
            if instance['info_index'] >= len(infos):
                continue
            direction = instance.get('flags', 0) & self.race_direction_flags
            if direction != (race_direction or 0):
                continue
            mesh = self.meshes.get(infos[instance['info_index']]['mesh_ids'][0])
            skipped = self.skipped_mesh_prefixes + more_skipped_prefixes
            if mesh is None or not len(mesh.vertices) or mesh.name.upper().startswith(skipped):
                continue
            if kept_prefixes is not None and not mesh.name.upper().startswith(kept_prefixes):
                continue
            rotation = np.array(instance['rotation'], dtype=np.float64).reshape(3, 3)
            position = np.array([instance['position'][k] for k in 'xyz'], dtype=np.float64)
            world = np.asarray(mesh.vertices, dtype=np.float64) @ rotation + position
            mesh_uvs = np.asarray(mesh.uvs, dtype=np.float64)
            mesh_colors = None
            if with_colors:
                mesh_colors = np.full(len(world), self.default_vertex_color, dtype=np.uint32)
                colors = getattr(mesh, 'colors', None)
                if colors is not None and len(colors) == len(world):
                    mesh_colors = np.asarray(colors, dtype=np.uint32)
            for texture_id, triangles in mesh.parts:
                if not len(triangles):
                    continue
                # only vertices used by this part
                used, remapped = np.unique(np.asarray(triangles, dtype=np.int64), return_inverse=True)
                if used[-1] >= len(world):
                    continue
                key = (
                    (texture_id, mesh.name.upper().startswith(self.road_part_prefixes))
                    if self.road_part_prefixes
                    else texture_id
                )
                vertices, uvs, polygons, part_colors = parts.setdefault(key, ([], [], [], []))
                offset = sum(len(x) for x in vertices)
                vertices.append(world[used])
                uvs.append(mesh_uvs[used])
                polygons.append(remapped.reshape(-1, 3) + offset)
                if mesh_colors is not None:
                    part_colors.append(mesh_colors[used])
        return {
            texture_id: (np.concatenate(vertices), np.concatenate(uvs), np.concatenate(polygons))
            + ((np.concatenate(part_colors),) if with_colors else ())
            for texture_id, (vertices, uvs, polygons, part_colors) in parts.items()
        }


class BlackBoxRoad(NamedTuple):
    """A road of a Black Box track for "track_route.json": points (x, y, z) in game coordinates (Z up), z None where
    the data has no height (taken from the world, `blackbox_road_heights`), and whether it is a loop"""

    points: List[Tuple[float, float, Optional[float]]]
    closed: bool


def blackbox_track_paths(data: dict) -> Tuple[list, list]:
    """Path records and points of the track paths chunk (0x80034147: NFS Hot Pursuit 2 (PS2) track bundles, NFSU race
    bundles)"""
    for chunk in nfs6_ps2_bundle_chunks(data):
        chunk_data = chunk['data']
        if not isinstance(chunk_data, dict) or chunk_data.get('chunk_id') != 0x80034147:
            continue
        sub_chunks = {x['data'].get('chunk_id'): x['data'] for x in chunk_data.get('sub_chunks', [])}
        header, points = sub_chunks.get(0x00034148), sub_chunks.get(0x00034149)
        if header is not None and points is not None and 'paths' in header and 'points' in points:
            return header['paths'], points['points']
    return [], []


def blackbox_route(data: dict) -> Tuple[List[Tuple[float, float]], bool]:
    """Points (x, y) of the race route of a bundle with track paths (path 0, the closing point of a loop left out)
    and whether it is a loop"""
    paths, points = blackbox_track_paths(data)
    route = next((x for x in paths if x['path_index'] == 0), None)
    if route is None:
        return [], False
    selected = points[route['first_point'] : route['end_point']]
    return [(p['x'], p['y']) for p in selected], bool(route['is_closed'])


def nfsmw_track_paths(data: dict) -> Optional[List[BlackBoxRoad]]:
    """Roads of an NFS Most Wanted location bundle TRACKS/L2RA.BUN: every road of its road network (chunk 0x3b800,
    `NfsmwRoadNetwork`; `nfsmw_roads`), with the heights of the road surface. None without one. Races keep no route of
    their own (the game routes them over the network between their checkpoints of GLOBAL/gameplay.bin)"""
    from serializers.misc.nfsmw_road_network import nfsmw_road_network, nfsmw_roads

    network = nfsmw_road_network(data)
    if network is None:
        return None
    return [BlackBoxRoad(points, closed) for points, closed in nfsmw_roads(network)]


def nfsu_roads(data: dict) -> List[BlackBoxRoad]:
    """Roads of an NFSU race bundle (roads chunk 0x34121), with the heights of their nodes. Open polylines: a road
    ending on another one ends at one of its nodes or within a few meters of it"""
    for chunk_data in find_chunks(nfs6_ps2_bundle_chunks(data), 0x00034121):
        if 'roads' in chunk_data:
            return [
                BlackBoxRoad(
                    [(n['position']['x'], n['position']['y'], n['position']['z']) for n in road['nodes']], False
                )
                for road in chunk_data['roads']
                if len(road['nodes']) > 1
            ]
    return []


def nfsu2_routes_path(bundle_path: str) -> Optional[str]:
    """TRACKS/ROUTESLxRy/RoutesAll.bin of an NFS Underground 2 location bundle TRACKS/LxRy.BUN, None without one (not
    an NFSU2 location)"""
    from library.utils.file_utils import find_file_case_insensitive

    stem = os.path.splitext(os.path.basename(bundle_path))[0]
    return find_file_case_insensitive(path_join(os.path.dirname(bundle_path) or '.', f'ROUTES{stem}', 'RoutesAll.bin'))


def nfsu2_track_paths(bundle_path: str) -> Optional[List[BlackBoxRoad]]:
    """`nfsu2_roads` of the `nfsu2_routes_path` of an NFS Underground 2 location bundle, None without one (not an NFSU2
    location)"""
    routes_path = nfsu2_routes_path(bundle_path)
    return nfsu2_roads(routes_path) if routes_path else None


def nfsu2_roads(routes_path: str) -> List[BlackBoxRoad]:
    """Roads of an NFS Underground 2 location: every road of its TRACKS/ROUTESLxRy/RoutesAll.bin (roads chunk 0x34121,
    `Nfsu2Roads`), on the ground plane: heights from the world. A location hosts many races, each with paths of its
    own (ROUTESLxRy/Paths<race>.bin): no race route"""
    from resources.blackbox.maps.nfsu import NfsuChunkBundle

    with open(routes_path, 'rb') as f:
        bundle = NfsuChunkBundle().unpack_from_bytes(f.read())
    return [
        BlackBoxRoad([(n['position']['x'], n['position']['y'], None) for n in road['nodes']], False)
        for chunk in find_chunks(bundle['chunks'], 0x00034121)
        for road in chunk.get('roads', [])
        if len(road['nodes']) > 1
    ]


def nfsu_heights_from_roads(points: List[Tuple[float, float]], roads: List[BlackBoxRoad]) -> List[Optional[float]]:
    """Height of every point (x, y) of a route on the nearest road segment (projected on the ground plane): of the
    segments, the one with the least sum of distance and height difference to the previous point (bridges over the
    route), the nearest one for the first point. None for all points without roads"""
    import numpy as np

    segments = [
        (a, b)
        for road in roads
        for a, b in zip(road.points, road.points[1:] + road.points[:1] if road.closed else road.points[1:])
    ]
    if not segments:
        return [None] * len(points)
    starts = np.array([a for a, _ in segments], dtype=np.float64)
    ends = np.array([b for _, b in segments], dtype=np.float64)
    directions = ends[:, :2] - starts[:, :2]
    lengths = np.maximum((directions**2).sum(axis=1), 1e-12)
    heights = []
    previous = None
    for x, y in points:
        t = np.clip(((np.array([x, y]) - starts[:, :2]) * directions).sum(axis=1) / lengths, 0, 1)
        nearest = starts[:, :2] + directions * t[:, None]
        distances = np.sqrt(((nearest - np.array([x, y])) ** 2).sum(axis=1))
        z = starts[:, 2] + (ends[:, 2] - starts[:, 2]) * t
        cost = distances if previous is None else distances + np.abs(z - previous)
        previous = float(z[np.argmin(cost)])
        heights.append(previous)
    return heights


def blackbox_road_heights(
    world: NfsuWorld, points: List[Tuple[float, float, Optional[float]]]
) -> List[Tuple[float, float, float]]:
    """Points with the heights they lack taken from the world (`nfsu_ground_heights`)"""
    if all(z is not None for _, _, z in points):
        return points
    ground = nfsu_ground_heights(world, [(x, y) for x, y, _ in points])
    return [(x, y, g if z is None else z) for (x, y, z), g in zip(points, ground)]


class NfsuFloorGrid:
    """Floor triangles of a world (normal within 45 degrees of vertical, up only with the world's `floor_faces_up`;
    walls left out; the sky dome SKYDOME too; only the meshes named with the world's `floor_mesh_prefixes`, unless it
    has none) in a grid of square cells on the ground plane, for `nfsu_ground_heights`. `is_road`: the triangle is of
    a road mesh (name with the world's `road_mesh_marker` after a floor mesh prefix)"""

    cell_size = 32.0

    def __init__(self, world: NfsuWorld):
        import numpy as np

        road_prefixes = ()
        if world.floor_mesh_prefixes and world.road_mesh_marker:
            names = {m.name.upper() for m in world.meshes.values()}
            road_prefixes = tuple(
                sorted(
                    {
                        name[: name.index(world.road_mesh_marker) + len(world.road_mesh_marker)]
                        for name in names
                        if name.startswith(world.floor_mesh_prefixes) and world.road_mesh_marker in name
                    }
                )
            )
        corners, is_road = [], []
        for kept_prefixes, skipped, road in (
            (road_prefixes, (), True),
            (world.floor_mesh_prefixes, road_prefixes, False),
            (None, (), False),
        ):
            if kept_prefixes is not None and not kept_prefixes:
                continue
            if kept_prefixes is None and corners:
                break
            for _, infos, instances in world.sceneries:
                for vertices, _, polygons in world.scenery_parts(
                    infos, instances, ('SKYDOME',) + skipped, kept_prefixes
                ).values():
                    corners.append(vertices[polygons])
                    is_road.append(np.full(len(polygons), road))
        triangles = np.concatenate(corners) if corners else np.zeros((0, 3, 3))
        is_road = np.concatenate(is_road) if is_road else np.zeros(0, dtype=bool)
        normals = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
        lengths = np.linalg.norm(normals, axis=1)
        up = normals[:, 2] if world.floor_faces_up else np.abs(normals[:, 2])
        floor = (lengths > 1e-9) & (up > 0.7 * np.maximum(lengths, 1e-9))
        self.triangles = triangles[floor]
        self.is_road = is_road[floor]
        self.low = self.triangles[:, :, :2].min(axis=1)
        self.high = self.triangles[:, :, :2].max(axis=1)
        if not len(self.triangles):
            return
        # every triangle is listed in each cell its bounding box touches, sorted by cell key, then triangle index
        self.origin = self.low.min(axis=0)
        first = np.floor((self.low - self.origin) / self.cell_size).astype(np.int64)
        last = np.floor((self.high - self.origin) / self.cell_size).astype(np.int64)
        self.rows = int(last[:, 1].max()) + 1
        widths = last[:, 0] - first[:, 0] + 1
        counts = widths * (last[:, 1] - first[:, 1] + 1)
        indices = np.repeat(np.arange(len(counts)), counts)
        k = np.arange(len(indices)) - np.repeat(np.cumsum(counts) - counts, counts)
        keys = (first[indices, 0] + k % widths[indices]) * self.rows + first[indices, 1] + k // widths[indices]
        order = np.argsort(keys, kind='stable')
        self.keys = keys[order]
        self.indices = indices[order]

    def near(self, x: float, y: float):
        """Indices (ascending) of the triangles whose bounding box holds the point"""
        import numpy as np

        cx, cy = np.floor((np.array([x, y]) - self.origin) / self.cell_size).astype(np.int64)
        if cx < 0 or cy < 0 or cy >= self.rows:
            return np.zeros(0, dtype=np.int64)
        key = cx * self.rows + cy
        found = self.indices[np.searchsorted(self.keys, key) : np.searchsorted(self.keys, key, side='right')]
        low, high = self.low[found], self.high[found]
        return found[(low[:, 0] <= x) & (x <= high[:, 0]) & (low[:, 1] <= y) & (y <= high[:, 1])]

    def heights(self, x: float, y: float):
        """Heights of the triangles under the point: of the road ones if there are any"""
        import numpy as np

        near = self.near(x, y)
        a, b, c = (self.triangles[near, k] for k in range(3))
        det = (b[:, 1] - c[:, 1]) * (a[:, 0] - c[:, 0]) + (c[:, 0] - b[:, 0]) * (a[:, 1] - c[:, 1])
        valid = np.abs(det) >= 1e-12
        near, a, b, c, det = near[valid], a[valid], b[valid], c[valid], det[valid]
        l1 = ((b[:, 1] - c[:, 1]) * (x - c[:, 0]) + (c[:, 0] - b[:, 0]) * (y - c[:, 1])) / det
        l2 = ((c[:, 1] - a[:, 1]) * (x - c[:, 0]) + (a[:, 0] - c[:, 0]) * (y - c[:, 1])) / det
        l3 = 1 - l1 - l2
        inside = np.minimum(np.minimum(l1, l2), l3) >= -1e-6
        z = l1 * a[:, 2] + l2 * b[:, 2] + l3 * c[:, 2]
        road = inside & self.is_road[near]
        return z[road] if road.any() else z[inside]


def nfsu_ground_heights(world: NfsuWorld, points: List[Tuple[float, float]], max_grade: float = 0.15) -> List[float]:
    """Height (Z) of the world under every point (x, y) of a route or road (`NfsuFloorGrid.heights`): where several
    floors lie under a point (bridges, tunnels, roofs), the heights giving the least total climb along the points (the
    climb beyond a slope of `max_grade` counted 11 times); the previous height where no triangle is under the point"""
    import numpy as np

    if world.floor_grid is None:
        # made once per world: a city has millions of triangles and hundreds of roads asking for heights
        world.floor_grid = NfsuFloorGrid(world)
    grid = world.floor_grid
    if not len(grid.triangles):
        return [0.0] * len(points)
    # least cost choice of one height per point (Viterbi): costs of the heights of the last point with any, back links
    candidates = [grid.heights(x, y) for x, y in points]
    links = [None] * len(points)
    last, costs = None, None
    for k, heights in enumerate(candidates):
        if not len(heights):
            continue
        if last is not None:
            run = math.dist(points[k], points[last])
            climb = np.abs(heights[:, None] - candidates[last][None, :])
            total = costs[None, :] + climb + 10 * np.maximum(climb - max_grade * run, 0)
            links[k] = (last, total.argmin(axis=1))
            costs = total.min(axis=1)
        else:
            costs = np.zeros(len(heights))
        last = k
    res = [None] * len(points)
    if last is not None:
        k, i = last, int(costs.argmin())
        while True:
            res[k] = float(candidates[k][i])
            if links[k] is None:
                break
            k, i = links[k][0], int(links[k][1][i])
    previous = next((z for z in res if z is not None), 0.0)
    for k, z in enumerate(res):
        res[k] = previous = previous if z is None else z
    return res


def _nfsu_track_stream_path(id: str) -> Optional[str]:
    from library import require_resource

    (_, _, data), _ = require_resource(id)
    return find_nfsu_stream_file(id_to_path(id), nfsu_streaming_sections(data))


def _nfsu_folder_stream_files(id: str) -> List[str]:
    from library.utils.file_utils import find_files_case_insensitive

    return find_files_case_insensitive([path_join(os.path.dirname(id_to_path(id)) or '.', 'STREAM*.BUN')])


NFSU_TRACK_STREAM = LinkedFile(
    'nfsu_track_stream',
    'Streamed sections',
    'The STREAM*.BUN next to the bundle ending where its last streamed section ends (NFSU2 / NFSMW location '
    '`LxRy.BUN`: `STREAMLxRy.BUN`): the scenery and textures of every section',
    _nfsu_track_stream_path,
    offer=_nfsu_folder_stream_files,
)
NFSU2_LOCATION_ROADS = LinkedFile(
    'nfsu2_location_roads',
    'Roads',
    '`ROUTES<location>/RoutesAll.bin` next to an NFSU2 location bundle `<location>.BUN`: the roads of the minimap',
    lambda id: nfsu2_routes_path(id_to_path(id)),
    applies=lambda id: nfsu2_routes_path(id_to_path(id)) is not None,
)


class NfsuTrackBundleSerializer(BaseFileSerializer):
    """NFS Underground race world: scenery of every streamed section (from the STREAM*.BUN file next to the race
    bundle) is a terrain chunk; textures are saved to "textures/<texture id>.png". Chunk positions (centers of
    bounding boxes, Y up) are saved to "terrain_chunks.json", the race route and the other roads (`track_paths`) to
    "track_route.json". Game coordinates are Z up, chunk OBJs keep them. The meshes have their vertex colours (the
    baked lighting of the world: OBJ `v` colours, GLB COLOR_0; RGBA / `NfsuWorld.vertex_color_one`, at most 1)"""

    ui = MODEL_UI

    linked_files = [NFSU_TRACK_STREAM, NFSU2_LOCATION_ROADS]

    def __init__(self):
        super().__init__(is_dir=True)

    def load_world(self, data: dict, id: str) -> NfsuWorld:
        from library.loader import id_to_path
        from resources.blackbox.maps.nfsu import NfsuChunkBundle

        world = NfsuWorld()
        world.bundle_path = id_to_path(id)
        world.routes_path = NFSU2_LOCATION_ROADS.path(id)
        world.collect(data)
        sections = nfsu_streaming_sections(data)
        stream_path = NFSU_TRACK_STREAM.path(id) if sections else None
        if stream_path is None:
            raise FileNotFoundError('Cannot find STREAM*.BUN file of the race next to it')
        bundle_block = NfsuChunkBundle()
        with open(stream_path, 'rb') as f:
            for section in nfsu_section_ranges(sections):
                f.seek(section['offset'])
                try:
                    world.collect(bundle_block.unpack_from_bytes(f.read(section['size'])))
                except Exception:
                    traceback.print_exc()
        return world

    def texture_image(self, texture):
        """Image of a texture of `NfsuWorld.textures`, indexed when its pixels are"""
        from serializers.bitmaps import nfsu_texture_to_image

        return nfsu_texture_to_image(*texture, indexed=True)

    def serialize(self, data: dict, path: str, id=None, block=None, **kwargs) -> List[str]:
        import os
        import numpy as np
        from serializers.geometries import TextureExporter

        super().serialize(data, path, id, block, **kwargs)
        world = self.load_world(data, id)

        # textures
        os.makedirs(path_join(path, 'textures'), exist_ok=True)
        exporter = TextureExporter(
            path,
            lambda texture_id: self.texture_image(world.textures[texture_id]) if texture_id in world.textures else None,
            lambda texture_id, taken: f'{texture_id:08x}',
        )

        chunked = self.settings.maps__save_as_chunked
        map_scene = track_map_scene(chunked)
        scenes = [map_scene]
        chunk_positions = []
        for i, (section_number, infos, instances) in enumerate(world.sceneries):
            parts = world.scenery_parts(infos, instances, with_colors=True)
            if not parts:
                continue
            all_vertices = np.concatenate([part[0] for part in parts.values()])
            pivot = (all_vertices.min(axis=0) + all_vertices.max(axis=0)) / 2 if chunked else np.zeros(3)
            sub_meshes = []
            for k, (key, (vertices, uvs, polygons, *colors)) in enumerate(parts.items()):
                texture_id, road = key if world.road_part_prefixes else (key, False)
                sm = SubMesh()
                sm.texture_id = exporter.name(texture_id)
                # the texture last: readers take the texture name after the last "_"
                sm.name = f'scenery{section_number}_{k}_{"road_" if road else ""}{sm.texture_id}'
                # numpy arrays rather than lists: much less memory for a whole city
                sm.vertices = (vertices - pivot).round(3)
                sm.vertex_uvs = uvs.round(5)
                sm.polygons = polygons
                if colors:
                    sm.vertex_colors = rgba_floats(colors[0], world.vertex_color_one)
                sub_meshes.append(sm)
            if chunked:
                chunk_positions.append({'x': pivot[0], 'y': pivot[2], 'z': pivot[1]})
                scenes.append(terrain_chunk_scene(f'terrain_chunk_{len(chunk_positions) - 1}', sub_meshes))
            else:
                map_scene.sub_meshes.extend(sub_meshes)
        race_scenes, race_files = self.race_object_scenes(world, exporter, path, chunked)
        scenes += race_scenes
        map_scene.mtl_texture_names = [x for x in exporter.names.values() if x != 'untextured']
        map_scene.mtl_texture_alpha_modes = exporter.alpha_modes
        exported = export_scenes(scenes, path, self.settings)
        if chunked:
            exported.append(write_terrain_chunks_json(path, chunk_positions))
        return (
            exported
            + race_files
            + self.serialize_extras(data, world, path)
            + self.serialize_texture_settings(world, exporter, path)
        )

    def serialize_texture_settings(self, world: NfsuWorld, exporter, path: str) -> List[str]:
        """Files describing how the game draws the textures written to "textures/" (`exporter.names`); none here"""
        return []

    def race_object_scenes(self, world: NfsuWorld, exporter, path: str, chunked: bool) -> Tuple[list, List[str]]:
        """Scenes of the objects drawn in races of one direction only (`NfsuWorld.race_direction_flags`, left out of
        the map and its chunks) and the files describing them; none here"""
        return [], []

    def serialize_extras(self, data: dict, world: NfsuWorld, path: str) -> List[str]:
        """More files of the world, written after the chunks"""
        return self._serialize_route(data, world, path)

    def track_paths(
        self, data: dict, bundle_path: Optional[str] = None, routes_path: Optional[str] = None
    ) -> Tuple[Optional[BlackBoxRoad], List[BlackBoxRoad]]:
        """The race route of the bundle (None if it has none) and its other roads, for "track_route.json". NFSU race
        bundles: path 0 of the track paths (`blackbox_route`) and the roads chunk (`nfsu_roads`), the route's heights
        from the roads. NFSU2 location bundles: no route, the roads of the location (`nfsu2_roads`) of `routes_path`,
        else of the file next to the bundle `bundle_path` (`nfsu2_routes_path`). NFSMW location bundles: no route, the
        roads of the road network (`nfsmw_track_paths`)"""
        if routes_path is None and bundle_path:
            routes_path = nfsu2_routes_path(bundle_path)
        if routes_path:
            return None, nfsu2_roads(routes_path)
        nfsmw_roads = nfsmw_track_paths(data)
        if nfsmw_roads is not None:
            return None, nfsmw_roads
        roads = nfsu_roads(data)
        points, closed = blackbox_route(data)
        if not points:
            return None, roads
        heights = nfsu_heights_from_roads(points, roads)
        return BlackBoxRoad([(x, y, z) for (x, y), z in zip(points, heights)], closed), roads

    def _serialize_route(self, data: dict, world: NfsuWorld, path: str) -> List[str]:
        """ "track_route.json": the race route (`track_paths`) in game coordinates with Y up and the road heading at
        every point; `roads`: the other roads, positions only. Heights the data lacks come from the world
        (`nfsu_ground_heights`)"""
        route, roads = self.track_paths(data, routes_path=world.routes_path)
        if route is None and not roads:
            return []
        route_points = blackbox_road_heights(world, route.points) if route else []
        points = []
        for k, (x, y, z) in enumerate(route_points):
            a, b = (route_points[k - 1], route_points[k]) if k == len(route_points) - 1 else route_points[k : k + 2]
            points.append(
                {
                    'position': {'x': float(x), 'y': float(z), 'z': float(y)},
                    'orientation': math.atan2(b[0] - a[0], b[1] - a[1]),
                }
            )
        roads_json = [
            {
                'closed': road.closed,
                'points': [
                    {'x': float(x), 'y': float(z), 'z': float(y)}
                    for x, y, z in blackbox_road_heights(world, road.points)
                ],
            }
            for road in roads
        ]
        route_path = path_join(path, 'track_route.json')
        with open(route_path, 'w') as f:
            json.dump({'closed': bool(route and route.closed), 'points': points, 'roads': roads_json}, f)
        return [route_path]


def nfs6_ps2_bundle_chunks(data: dict) -> list:
    """Chunks of an NFS Hot Pursuit 2 (PS2) chunk bundle, also of a COMP-compressed one"""
    if 'chunks' not in data and isinstance(data.get('data'), dict):
        data = data['data']
    return data.get('chunks', [])


def _nfs6_ps2_track_pack(name, global_folder: bool = False):
    """A `LinkedFile.find` of an NFS Hot Pursuit 2 (PS2) track bundle TRACKS/TRACKB<track>.LZC (or .BUN): the first
    of the files `name(<track>)` in TRACKS (with `global_folder`: in GLOBAL next to it)"""
    import re

    from library.utils.file_utils import find_files_case_insensitive

    def find(id):
        bundle_path = id_to_path(id)
        match = re.search(r'TRACKB(\d+)\.[^.]+$', os.path.basename(bundle_path), re.IGNORECASE)
        if not match:
            return []
        track_dir = os.path.dirname(bundle_path)
        folder = path_join(os.path.dirname(track_dir), 'GLOBAL') if global_folder else track_dir or '.'
        return find_files_case_insensitive([path_join(folder, x) for x in name(match.group(1))])

    return find


# most preferred first
NFS6_PS2_TRACK_TEXTURE_PACKS = [
    LinkedFile(
        'nfs6_ps2_track_textures',
        'Track textures',
        '`TRACKS/TEX<track>TRACK.BIN`: the sky, the map',
        _nfs6_ps2_track_pack(lambda track: [f'TEX{track}TRACK.BIN']),
    ),
    LinkedFile(
        'nfs6_ps2_location_textures',
        'Location textures',
        '`TRACKS/TEX<track>LOCATION.BIN`: the textures of the world',
        _nfs6_ps2_track_pack(lambda track: [f'TEX{track}LOCATION.BIN']),
    ),
    LinkedFile(
        'nfs6_ps2_ingame_textures',
        'Global textures',
        '`GLOBAL/INGAMEB.BUN` (or `.LZC`): signs and props several locations share',
        _nfs6_ps2_track_pack(lambda track: ['INGAMEB.BUN', 'INGAMEB.LZC'], global_folder=True),
    ),
    LinkedFile(
        'nfs6_ps2_driving_textures',
        'Driving textures',
        '`GLOBAL/DRIVTEX.BIN`: signs and props several locations share',
        _nfs6_ps2_track_pack(lambda track: ['DRIVTEX.BIN'], global_folder=True),
    ),
]


def nfs6_ps2_roads(data: dict) -> List[BlackBoxRoad]:
    """Points (x, y) and loop flag of every other path of an NFS Hot Pursuit 2 (PS2) track bundle (branches of the race
    route). An open path's ends are joined to the nearest of their `near_points` on another path, where it branches off
    and joins again"""
    paths, points = blackbox_track_paths(data)
    roads = []
    for path in paths:
        if path['path_index'] == 0:
            continue
        indices = list(range(path['first_point'], path['end_point']))
        if not indices:
            continue
        if not path['is_closed']:
            own = set(indices)

            def junction(end: int) -> List[int]:
                near = [i for i in points[end]['near_points'] if 0 <= i < len(points) and i not in own]
                distance = lambda i: (points[i]['x'] - points[end]['x']) ** 2 + (points[i]['y'] - points[end]['y']) ** 2
                return [min(near, key=distance)] if near else []

            indices = junction(indices[0]) + indices + junction(indices[-1])
        roads.append(BlackBoxRoad([(points[i]['x'], points[i]['y'], None) for i in indices], bool(path['is_closed'])))
    return roads


# race directions of NFS Hot Pursuit 2 (PS2) and the scenery instance flag of the objects drawn only in races of it
NFS6_PS2_RACE_DIRECTIONS = (('forward', 0x4), ('backward', 0x8))


class Nfs6Ps2World(NfsuWorld):
    """Meshes, textures (by name hash: texture info, data chunk bytes) and sceneries of an NFS Hot Pursuit 2 (PS2)
    track. The sky domes are not part of the world geometry: `sky_instances` (mesh, instance) of SKYDOME"""

    skipped_mesh_prefixes = NfsuWorld.skipped_mesh_prefixes + ('SKYDOME',)
    # the GS's 1.0 is 128: meshes without colours get it; exported as the cars, `NFS6_PS2_VERTEX_COLOR_ONE`
    default_vertex_color = 0x80808080
    vertex_color_one = NFS6_PS2_VERTEX_COLOR_ONE
    floor_mesh_prefixes = None
    floor_faces_up = False
    road_mesh_marker = None
    # the road surface: RD_SECTION<n>_CHOP<n> (paved, tunnels RD_SECTION<n>_TUNNEL...), RDDRT_SECTION<n>_CHOP<n> (dirt
    # roads), TRN_DRV_SECTION<n> (drivable terrain: Mediterranean town squares), LI_RD_BRIDGE<n> (bridge decks); the
    # terrain is TRN_..., shadows SHD_... (nfs-web snaps its routes onto the road surface)
    road_part_prefixes = ('RD_', 'RDDRT_', 'TRN_DRV', 'LI_RD_')
    # instance flags 0x4 / 0x8: drawn in forward / backward races only (SLUS_203.62 SetupSceneryCullInfo 0x10f858 sets
    # the cull mask's 0x8 when the race goes forward, DAT_0031a8a4 0, its 0x4 when backward, 1; DrawAScenery 0x14fe18
    # skips an instance whose flags meet the mask): the track's barriers closing the roads the race does not drive
    # (XS_TRACK_BARRIER*), its start and finish lines (TRACK<nn>_STARTLINE_FORW / _BACK). The region maps' free roam
    # (nfs-web) drives every road: they go to "race_objects_<direction>.glb" (`NFS6_PS2_RACE_DIRECTIONS`)
    race_direction_flags = 0x0C

    def collect(self, bundle_data: dict):
        import numpy as np
        from serializers.bitmaps import nfs6_ps2_texture_pack_textures
        from serializers.geometries import nfs6_ps2_solid_pack_meshes

        for chunk in nfs6_ps2_bundle_chunks(bundle_data):
            chunk_data = chunk['data']
            if not isinstance(chunk_data, dict):
                continue
            if chunk_data.get('chunk_id') == 0x80034000:
                for mesh in nfs6_ps2_solid_pack_meshes(chunk_data):
                    if mesh.mesh_id in self.meshes:
                        continue
                    mesh.vertices = np.array(mesh.vertices, dtype=np.float64).reshape(-1, 3)
                    mesh.uvs = np.array(mesh.uvs, dtype=np.float64).reshape(-1, 2)
                    mesh.parts = [
                        (texture_id, np.array(triangles, dtype=np.int64).reshape(-1, 3))
                        for texture_id, triangles in mesh.parts
                    ]
                    self.meshes[mesh.mesh_id] = mesh
            elif chunk_data.get('chunk_id') == 0xB0300001:
                for info, data in nfs6_ps2_texture_pack_textures(chunk_data):
                    self.textures.setdefault(info['name_hash'], (info, data))
            elif chunk_data.get('chunk_id') in (0x80034100, 0xB0300100):
                super().collect({'chunks': [chunk]})

    def sky_instances(self, mesh_name: str = 'SKYDOME') -> list:
        """(mesh, instance) of every scenery instance of the mesh"""
        res = []
        for _, infos, instances in self.sceneries:
            for instance in instances:
                if instance['info_index'] < len(infos):
                    mesh = self.meshes.get(infos[instance['info_index']]['mesh_ids'][0])
                    if mesh is not None and mesh.name.upper() == mesh_name:
                        res.append((mesh, instance))
        return res


class Nfs6Ps2TrackBundleSerializer(NfsuTrackBundleSerializer):
    """NFS Hot Pursuit 2 (PS2) track world: one terrain chunk per scenery of TRACKS/TRACKB<track>.LZC (game coordinates,
    Z up), textures from the texture packs of the track (`NFS6_PS2_TRACK_TEXTURE_PACKS`) saved to
    "textures/<texture id>.png" with their render settings in "textures.json" (`serialize_texture_settings`), chunk
    positions (centers of bounding boxes, Y up) to "terrain_chunks.json". With
    `maps__save_spherical_skybox_texture`, the sky dome SKYDOME on "spherical.png" (`nfs6_ps2_sky_to_spherical.py`).
    The chunks have the meshes' vertex colours as the cars (`NFS6_PS2_VERTEX_COLOR_ONE`)"""

    linked_files = NFS6_PS2_TRACK_TEXTURE_PACKS

    def load_world(self, data: dict, id: str) -> NfsuWorld:
        from library import require_resource
        from library.loader import path_to_name

        world = Nfs6Ps2World()
        world.collect(data)
        for texture_pack_path in [x.path(id) for x in NFS6_PS2_TRACK_TEXTURE_PACKS] if id else []:
            if not texture_pack_path:
                continue
            try:
                (_, _, pack_data), _ = require_resource(path_to_name(texture_pack_path))
                world.collect(pack_data)
            except Exception:
                traceback.print_exc()
        return world

    def texture_image(self, texture):
        from serializers.bitmaps import nfs6_ps2_texture_to_image

        return nfs6_ps2_texture_to_image(*texture, indexed=True)

    def serialize_texture_settings(self, world: NfsuWorld, exporter, path: str) -> List[str]:
        """ "textures.json": the render settings of every texture written to "textures/", keyed by its file name there
        without ".png" (`<name_hash:08x>`): `name`, `alpha_fix` and the cars' car.json `textures` settings
        (`nfs6_ps2_texture_settings`: `alpha_blend`, `alpha_test`, `vertex_lit_env`, `repeat`); an animated texture
        (`world.animations`: the water, tunnel lights, traffic lights of TEX<track>LOCATION.BIN) `animation`: `fps` and
        the file names of its `frames` (written to "textures/" too; null: a frame no pack holds), the game showing frame
        trunc(fps x seconds) % frames in its place"""
        from serializers.bitmaps import nfs6_ps2_texture_settings

        settings = {}
        drawn = [x for x in exporter.names.items()]
        for texture_id, name in drawn:
            if name == 'untextured' or texture_id not in world.textures:
                continue
            info = world.textures[texture_id][0]
            settings[name] = {'name': info['name'], 'alpha_fix': info['alpha_fix'], **nfs6_ps2_texture_settings(info)}
            if texture_id in world.animations:
                fps, frames = world.animations[texture_id]
                frame_names = [exporter.name(x) if x in world.textures else None for x in frames]
                settings[name]['animation'] = {
                    'fps': fps,
                    'frames': [None if x == 'untextured' else x for x in frame_names],
                }
        for texture_id, name in exporter.names.items():
            # the frames no mesh draws
            if name != 'untextured' and name not in settings and texture_id in world.textures:
                info = world.textures[texture_id][0]
                settings[name] = {
                    'name': info['name'],
                    'alpha_fix': info['alpha_fix'],
                    **nfs6_ps2_texture_settings(info),
                }
        if not settings:
            return []
        out_path = path_join(path, 'textures.json')
        with open(out_path, 'w') as f:
            json.dump(dict(sorted(settings.items())), f, separators=(',', ':'))
        return [out_path]

    def race_object_scenes(self, world: NfsuWorld, exporter, path: str, chunked: bool) -> Tuple[list, List[str]]:
        """The objects the game draws in races of one direction only (`Nfs6Ps2World.race_direction_flags`), left out of
        the map and the terrain chunks: the scenes "race_objects_forward" / "race_objects_backward" (.obj, .glb as the
        chunks), every such instance of the track's sceneries in one chunk-like scene (mesh parts by texture, vertex
        colours as the chunks'; `chunked`: pivoted at the centre of their bounding box, else in the world as the map),
        and "race_objects.json": the pivot of each (game coordinates, Y up, as terrain_chunks.json; null: none) and
        its instances (`objects`: mesh name, scenery section, position in game coordinates, Z up)"""
        import numpy as np

        scenes, layout = [], {}
        for direction, flag in NFS6_PS2_RACE_DIRECTIONS:
            parts = {}
            objects = []
            for section_number, infos, instances in world.sceneries:
                for key, part in world.scenery_parts(infos, instances, with_colors=True, race_direction=flag).items():
                    parts.setdefault(key, []).append(part)
                for instance in instances:
                    if instance['info_index'] < len(infos) and instance['flags'] & world.race_direction_flags == flag:
                        mesh = world.meshes.get(infos[instance['info_index']]['mesh_ids'][0])
                        objects.append(
                            {
                                'mesh': mesh.name if mesh else None,
                                'section': section_number,
                                'position': [round(float(instance['position'][k]), 3) for k in 'xyz'],
                            }
                        )
            if not parts:
                layout[direction] = None
                continue
            all_vertices = np.concatenate([p[0] for ps in parts.values() for p in ps])
            pivot = (all_vertices.min(axis=0) + all_vertices.max(axis=0)) / 2 if chunked else np.zeros(3)
            sub_meshes = []
            for k, (key, ps) in enumerate(parts.items()):
                texture_id, road = key if world.road_part_prefixes else (key, False)
                vertices, uvs, polygons, colors = [], [], [], []
                offset = 0
                for v, uv, poly, *c in ps:
                    vertices.append(v)
                    uvs.append(uv)
                    polygons.append(poly + offset)
                    colors += c
                    offset += len(v)
                sm = SubMesh()
                sm.texture_id = exporter.name(texture_id)
                sm.name = f'race_objects_{direction}_{k}_{sm.texture_id}'
                sm.vertices = (np.concatenate(vertices) - pivot).round(3)
                sm.vertex_uvs = np.concatenate(uvs).round(5)
                sm.polygons = np.concatenate(polygons)
                if colors:
                    sm.vertex_colors = rgba_floats(np.concatenate(colors), world.vertex_color_one)
                sub_meshes.append(sm)
            scenes.append(terrain_chunk_scene(f'race_objects_{direction}', sub_meshes))
            layout[direction] = {'x': pivot[0], 'y': pivot[2], 'z': pivot[1], 'objects': objects}
        layout_path = path_join(path, 'race_objects.json')
        with open(layout_path, 'w') as f:
            json.dump({'format_version': 1, **layout}, f, default=float)
        return scenes, [layout_path]

    def serialize_extras(self, data: dict, world: NfsuWorld, path: str) -> List[str]:
        return (
            super().serialize_extras(data, world, path)
            + self._serialize_sky(world, path)
            + self._serialize_collision(data, world, path)
        )

    def _serialize_collision(self, data: dict, world: NfsuWorld, path: str) -> List[str]:
        """The track's topology polygons for other physics engines (`serializers/nfs6_ps2_collision.py`): with
        `maps__save_as_chunked` "terrain_chunk_<n>.collision.json" per terrain chunk (the polygons under its drawn
        geometry), else one "collision.json"
        """
        import numpy as np
        from serializers.nfs6_ps2_collision import write_nfs6_ps2_collision

        chunk_triangles = None
        if self.settings.maps__save_as_chunked:
            # the drawn triangles of the chunks, numbered as `serialize` numbers them (sceneries with geometry)
            chunk_triangles = []
            for _, infos, instances in world.sceneries:
                parts = world.scenery_parts(infos, instances)
                if parts:
                    chunk_triangles.append(
                        np.concatenate([vertices[polygons] for vertices, _, polygons, *_ in parts.values()])
                    )
        return write_nfs6_ps2_collision(nfs6_ps2_bundle_chunks(data), path, chunk_triangles)

    def track_paths(
        self, data: dict, bundle_path: Optional[str] = None, routes_path: Optional[str] = None
    ) -> Tuple[Optional[BlackBoxRoad], List[BlackBoxRoad]]:
        """Path 0 of the track paths (the race route) and the other paths (`nfs6_ps2_roads`), 2D: heights from the
        world"""
        points, closed = blackbox_route(data)
        route = BlackBoxRoad([(x, y, None) for x, y in points], closed) if points else None
        return route, nfs6_ps2_roads(data)

    def _serialize_sky(self, world: NfsuWorld, path: str) -> List[str]:
        if not self.settings.maps__save_spherical_skybox_texture:
            return []
        import numpy as np
        from serializers.bitmaps import nfs6_ps2_texture_to_image
        from library.utils.nfs6_ps2_sky_to_spherical import nfs6_ps2_sky_to_spherical

        instances = world.sky_instances()
        if not instances:
            return []
        mesh, instance = instances[0]
        # the eye at the centre of the dome: its rotation only
        vertices = np.asarray(mesh.vertices) @ np.array(instance['rotation'], dtype=np.float64).reshape(3, 3)
        meshes = []
        for texture_id, triangles in mesh.parts:
            if texture_id not in world.textures:
                continue
            image = nfs6_ps2_texture_to_image(*world.textures[texture_id]).convert('RGBA')
            meshes.append((vertices, triangles, mesh.uvs, mesh.colors, np.asarray(image, dtype=np.float64)))
        if not meshes:
            return []
        out_path = path_join(path, 'spherical.png')
        nfs6_ps2_sky_to_spherical(meshes, out_file_name=out_path)
        return [out_path]
