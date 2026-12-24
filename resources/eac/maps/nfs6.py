import os
from typing import Any, Dict, List, Optional

from library.linked_files import LinkedFile, is_text_file
from library.read_blocks import (
    ArrayBlock,
    BytesBlock,
    CountOf,
    DeclarativeCompoundBlock,
    IntegerBlock,
    DecimalBlock,
    LengthPrefixedArrayBlock,
    OffsetOf,
)
from library.read_blocks.misc.value_validators import Eq
from library.read_blocks.strings import UTF8Block
from library.spatial_edit import PerCallValue, RouteSpatialEditable, SpatialHandle, route_spatial_edit_kind
from library.utils.id import id_to_path
from resources.eac.fields.misc import Point3D
from resources.eac.ini import (
    IniFile,
    IniFloat,
    IniGroupSection,
    IniInt,
    IniSection,
    IniSectionGroup,
    ini_fields_class,
)

# NFS6 (Hot Pursuit 2) track is a folder (a location: tracks/<location>/): "compNN.o" files are the track compartments
# (sections; their floor for the physics and the race's compartment test in "compNN.viv" mesh.sim), "persist.viv"
# holds their textures ("track.fsh"), and every "levelNN" sub-folder is one race (NFSHP2.exe 0x4d7f90: the track's
# Tracks.ini `id` % 3, + 3 for the reversed race): "aipaths.dat" is its road graph, "level.dat" places its objects
# (the start grid, the start / finish line, ...), "drvpath.ini" lists the compartments it streams along its route,
# "levelG.o" and "level.fsh" are its props (signs, barrels, spike strips, helicopter) and their textures. What the
# race is made of: resources/eac/maps/nfs6_race.py. See `EaglModel` in `resources/eac/geometries/nfs6.py` for the
# geometry files.


class Nfs6AiPathPoint(DeclarativeCompoundBlock):
    block_description = 'A point of the AI path'

    class Fields(DeclarativeCompoundBlock.Fields):
        position = (
            Point3D(child=DecimalBlock(length=4)),
            {
                'description': "Point position, Y is up (the coordinates of the compartments' models; the physics' "
                'world has z negated). The road paths lie on the floor of the compartments'
            },
        )
        left_width = (
            DecimalBlock(length=4),
            {
                'description': 'Distance from the path to the left edge of the drivable area (usually 10); the AI '
                'path segment (0x4c6fe0) keeps 0 for a negative one'
            },
        )
        right_width = (
            DecimalBlock(length=4),
            {
                'description': 'Distance from the path to the right edge of the drivable area, negative (usually '
                '-10); the AI path segment keeps 0 for a positive one'
            },
        )
        aim_offset = (
            DecimalBlock(length=4),
            {
                'description': 'The racing line: the distance of the point the AI steers at from the path, across it '
                'on the left side of the widths (a negative one on the right; -59..59 m, between `right_width` and '
                '`left_width` at 98 % of the road points; 0 on the helicopter paths). The AI follows the path at a look-ahead distance (NFSHP2.exe '
                '0x4be990: the frame of the point, interpolated between the two points around the distance) and '
                "aims at its position + this offset across the path's direction (0x4bf880 makes it a place beside "
                'the path, like the widths, 0x4bf100 adds it to the position)'
            },
        )
        target_speed = (
            DecimalBlock(length=4),
            {
                'description': 'The speed the AI wants at the point, m/s (21.7..98.3; 44.7 = 100 mph, the value of every helicopter path point). '
                'The look-ahead (0x4be990) returns the speed of the two points around the distance blended by '
                'their distance, at least 10 m/s (0x69a254); the racer takes it times a factor of its skill, class '
                'and the race (`Racer.OverallSpeedFactor`, `SkillSpeedRange`, `ClassFactor` of AI/racetune.ini, '
                'AiSystem_ReadRaceTune 0x4c84f0; 0x4c4bb0) and steers the throttle and brakes to it (0x4c4330, '
                '0x4c3990)'
            },
        )


class Nfs6AiPath(DeclarativeCompoundBlock):
    block_description = (
        'A road between two graph nodes. NFSHP2.exe (0x4c9230, 0x4ba7b0) connects the paths whose ends lie within 1 m '
        '(on each axis) of each other: a node is a place, `start_node` / `end_node` are not read'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        name = (UTF8Block(length=16), {'description': 'Path name, e.g. "AI_center011"'})
        start_node = (
            IntegerBlock(length=4),
            {
                'description': "Index of the graph node where the path starts (the files' path i: node 2 i). Not "
                'read by the game'
            },
        )
        end_node = (
            IntegerBlock(length=4),
            {'description': "Index of the graph node where the path ends (the files': 2 i + 1). Not read by the game"},
        )
        speed_limit = (
            DecimalBlock(length=4),
            {
                'is_unknown': True,
                'description': 'Always 44.703 (100 mph in m/s); the AI path object keeps it (+0x1c, 0x4bf2d0) and '
                'nothing reads it',
            },
        )
        path_type = (
            IntegerBlock(length=4),
            {
                'description': 'Shortcut difficulty: main road is 1, alternative roads and shortcuts 2..11. At a '
                'node, an AI racer takes the path of the highest difficulty up to its limit (NFSHP2.exe 0x4c4fc0, '
                'limit from Racer.MinPathDifficulty / Racer.MaxPathDifficulty of AI/racetune.ini and the racer), '
                'never one above 10. The race distance (0x4bb7c0) goes back from the start / finish line along the '
                'path of the lowest difficulty ending at each node: those paths are the race route',
            },
        )
        points = (
            LengthPrefixedArrayBlock(length_block=IntegerBlock(length=4), child=Nfs6AiPathPoint()),
            {'description': 'Path points, from start node to end node'},
        )


class Nfs6AiPathGraph(DeclarativeCompoundBlock):
    block_description = 'A graph of paths'

    class Fields(DeclarativeCompoundBlock.Fields):
        nodes = (
            LengthPrefixedArrayBlock(length_block=IntegerBlock(length=4), child=Point3D(child=DecimalBlock(length=4))),
            {
                'description': "Graph nodes: the files' have the start and end positions of every path, in path "
                'order. The game skips them (0x4c9230)'
            },
        )
        paths = (
            LengthPrefixedArrayBlock(length_block=IntegerBlock(length=4), child=Nfs6AiPath()),
            {'description': 'Paths'},
        )


def _level_file(name: str):
    """A `LinkedFile.find` of the file `name` of the level of "levelNN/aipaths.dat" (next to it)"""
    from library.utils.file_utils import find_file_case_insensitive

    return lambda id: find_file_case_insensitive(os.path.join(os.path.dirname(id_to_path(id)) or '.', name))


def _track_folder_file(id: str, name: str) -> Optional[str]:
    """The file `name` of the track folder (`NFS6_ROUTE_TRACK_FOLDER`) of a "levelNN/aipaths.dat" """
    from library.utils.file_utils import find_file_case_insensitive

    folder = NFS6_ROUTE_TRACK_FOLDER.path(id)
    return find_file_case_insensitive(os.path.join(folder, name)) if folder else None


def _tracks_ini(id: str) -> Optional[str]:
    from library.utils.file_utils import find_file_case_insensitive

    location = os.path.dirname(os.path.dirname(id_to_path(id))) or '.'
    return find_file_case_insensitive(os.path.join(os.path.dirname(location) or '.', 'Tracks.ini'))


NFS6_LEVEL_DRVPATH = LinkedFile(
    'nfs6_level_drvpath',
    'Compartment chain',
    '"drvpath.ini" next to "aipaths.dat": the compartments the race streams along its route (`[nodeN]`), the fog of '
    "each: the route editing writes it. Where compartments overlap (variants of a place) the level's own are shown",
    _level_file('drvpath.ini'),
    formats=('Nfs6DrvPathIni',),
)
NFS6_LEVEL_DATA = LinkedFile(
    'nfs6_level_data',
    'Level objects',
    '"level.dat" next to "aipaths.dat": the start / finish line the race distances start from and the start grid; '
    'the route editing writes them',
    _level_file('level.dat'),
    formats=('Nfs6LevelData',),
)
NFS6_LEVEL_PROPS = LinkedFile(
    'nfs6_level_props',
    'Prop models',
    '"levelG.o" next to "aipaths.dat": the models of the level\'s props (EAGL, textures of "level.fsh"), placed by the '
    'game objects of level.dat',
    _level_file('levelG.o'),
    formats=('EaglModel',),
)
NFS6_ROUTE_TRACK_FOLDER = LinkedFile(
    'nfs6_route_track_folder',
    'Track folder',
    'The track folder, one up from the route\'s "levelNN": the compartments "compNN.o" (all of them, one of '
    'overlapping variants), their floors "compNN.viv" and their textures ("track.fsh" or "persist.viv")',
    lambda id: os.path.dirname(os.path.dirname(id_to_path(id))) or '.',
    folder=True,
)
NFS6_TRACK_PERSIST = LinkedFile(
    'nfs6_track_persist',
    'Location models',
    '"persist.viv" of the track folder: the sky (skyg.o) and the persistent model (trackg.o) of the location with '
    'their textures, drawn around the track',
    lambda id: _track_folder_file(id, 'persist.viv'),
    formats=('BigfBlock',),
)
NFS6_TRACKS_INI = LinkedFile(
    'nfs6_tracks_ini',
    'Track list',
    '"tracks/Tracks.ini": the names and kinds (loop) of the tracks, the levels "Save as track…" offers',
    _tracks_ini,
    accepts=is_text_file,
)

NFS6_ROUTE_SPATIAL_EDIT_KIND = route_spatial_edit_kind(
    'The race distances, laps and the finish follow the road paths from the start / finish line back (NFSHP2.exe '
    '0x4bb7c0): the route is written as the main road paths, split where the other paths join it; the start / finish '
    'line and the grid (level.dat) and the compartments streamed along it (drvpath.ini) are made again with it'
)


def _route_to_viewer(xy: List[List[float]]) -> List[List[float]]:
    """Route points on the game's ground plane (the paths' x, z, `Nfs6Race`) as the viewer's (export x, y,
    `eagl_to_export`)"""
    from resources.eac.geometries.nfs6 import eagl_to_export

    return [eagl_to_export((x, 0, z))[:2] for x, z in xy]


def _route_from_viewer(points: List[List[float]]) -> List[List[float]]:
    """Route points of the viewer (export x, y) on the game's ground plane (x, z, `eagl_from_export`)"""
    from resources.eac.geometries.nfs6 import eagl_from_export

    return [[x, z] for x, _, z in (eagl_from_export((p[0], p[1], 0)) for p in points)]


class Nfs6AiPaths(RouteSpatialEditable, DeclarativeCompoundBlock):
    block_description = (
        'NFS6 race route (levelNN/aipaths.dat): the road graph for AI cars and the flight '
        'paths of the police helicopter. Opening it shows its track in 3D (every compartment "compNN.o" of the parent '
        'folder, one of overlapping variants) and edits the race route (resources/eac/maps/nfs6_race.py): saved with '
        'level.dat and drvpath.ini, or as another level of the location; and the points of every road path and '
        'flight path (resources/eac/maps/nfs6_paths.py)'
    )
    serializer = 'Nfs6AiPathsSerializer'
    linked_files = [
        NFS6_LEVEL_DATA,
        NFS6_LEVEL_DRVPATH,
        NFS6_LEVEL_PROPS,
        NFS6_ROUTE_TRACK_FOLDER,
        NFS6_TRACK_PERSIST,
        NFS6_TRACKS_INI,
    ]

    class Fields(DeclarativeCompoundBlock.Fields):
        version = (IntegerBlock(length=4), {'is_unknown': True, 'description': 'Always 1'})
        road_paths = (Nfs6AiPathGraph(), {'description': 'Roads for AI cars'})
        helicopter_paths = (Nfs6AiPathGraph(), {'description': 'Flight paths of police helicopter'})

    @property
    def schema(self) -> Dict:
        from resources.eac.maps.nfs6_level import (
            NFS6_PROP_SPATIAL_EDIT_KIND,
            NFS6_TERRAIN_POLYGON_SPATIAL_EDIT_KIND,
            NFS6_TERRAIN_SPATIAL_EDIT_KIND,
        )
        from resources.eac.maps.nfs6_paths import (
            NFS6_AI_PATH_SPATIAL_EDIT_KIND,
            NFS6_AIM_POINT_SPATIAL_EDIT_KIND,
            NFS6_HELICOPTER_PATH_SPATIAL_EDIT_KIND,
        )

        schema = super().schema
        kinds = [
            NFS6_ROUTE_SPATIAL_EDIT_KIND,
            NFS6_AI_PATH_SPATIAL_EDIT_KIND,
            NFS6_AIM_POINT_SPATIAL_EDIT_KIND,
            NFS6_HELICOPTER_PATH_SPATIAL_EDIT_KIND,
            NFS6_PROP_SPATIAL_EDIT_KIND,
            NFS6_TERRAIN_SPATIAL_EDIT_KIND,
            NFS6_TERRAIN_POLYGON_SPATIAL_EDIT_KIND,
        ]
        return {**schema, 'spatial_edit': [*schema.get('spatial_edit', []), *kinds]}

    # the race route (resources/eac/maps/nfs6_race.py): the level's other files are found by the resource id, which the
    # API gives `spatial_edit_resource` before every spatial call (a block is read per file)

    _resource_id = PerCallValue()

    def spatial_edit_resource(self, resource_id: str, kind: str) -> str:
        self._resource_id = resource_id
        return resource_id

    def _race(self, read_data):
        from resources.eac.maps.nfs6_race import Nfs6Race

        return Nfs6Race.of(read_data, self._resource_id)

    def race_route(self, read_data):
        route = self._race(read_data).route()
        return (_route_to_viewer(route.xy), route.closed) if route is not None and len(route.xy) > 1 else None

    def race_route_values(self, read_data, points, closed, start=None):
        return self._race(read_data).route_values(_route_from_viewer(points), closed, start)

    def race_route_reversed_values(self, read_data, points, closed):
        reversed_points = [points[0], *points[:0:-1]] if closed else points[::-1]
        return self._race(read_data).route_values(_route_from_viewer(reversed_points), closed, turned=True)

    def race_route_heights(self, read_data, points):
        return self._race(read_data).heights(_route_from_viewer(points))

    def race_route_distances(self, read_data, points, closed):
        from resources.eac.maps.nfs6_race import polyline_distances

        return polyline_distances(points, self.race_route_heights(read_data, points))

    def race_route_chunks(self, read_data, points):
        return self._race(read_data).chunks_of(_route_from_viewer(points))

    def spatial_handles(self, read_data, kind: str, chunks: Optional[List[int]] = None) -> List[SpatialHandle]:
        from resources.eac.maps.nfs6_paths import PATH_KIND_GRAPHS, aim_point_handles, path_point_handles

        if kind == 'route_point':
            return self.route_handles(read_data, chunks)
        if kind == 'aim_point':
            return aim_point_handles(self._race(read_data), read_data, chunks)
        if kind in PATH_KIND_GRAPHS:
            return path_point_handles(self._race(read_data), read_data, kind, chunks)
        if kind == 'prop':
            return self._prop_handles(read_data, chunks)
        if kind in ('terrain', 'terrain_polygon'):
            return self._terrain_handles(read_data, chunks, kind)
        raise ValueError(f'Unknown spatial edit kind {kind}')

    def spatial_handle(self, read_data, kind: str, handle_id: str) -> SpatialHandle:
        from library.spatial_edit import read_back_value
        from resources.eac.maps.nfs6_level import terrain_polygon_handle

        if kind == 'route_point':
            return self.route_handle(read_data, handle_id)
        if kind == 'terrain_polygon':
            chunk, triangle = handle_id.split('/')
            compartment_id = self._compartment_id(read_data, int(chunk))
            return terrain_polygon_handle(
                compartment_id, int(chunk), triangle, os.path.basename(id_to_path(compartment_id))
            )
        # the handles of the kind (of the vertex's chunk), made once for the handles read back after a change
        if kind == 'terrain':
            chunk = int(handle_id.split('/')[0])
            key, make = ('nfs6_handles', id(read_data), kind, chunk), lambda: self._terrain_handles(read_data, [chunk])
        else:
            key, make = ('nfs6_handles', id(read_data), kind), lambda: self.spatial_handles(read_data, kind)
        return next(h for h in read_back_value(key, make) if h['id'] == handle_id)

    def spatial_move(self, read_data, kind: str, handle_id: str, position, rotation) -> Dict[Any, Any]:
        from resources.eac.maps import nfs6_level
        from resources.eac.maps.nfs6_paths import PATH_KIND_GRAPHS, aim_point_move_values, path_point_move_values

        if kind == 'route_point':
            return self.route_move_values(read_data, handle_id, position)
        if kind == 'aim_point':
            return aim_point_move_values(read_data, handle_id, position, self._resource_id or '')
        if kind in PATH_KIND_GRAPHS:
            return path_point_move_values(read_data, kind, handle_id, position)
        if kind == 'prop':
            race = self._race(read_data)
            level_id, level_data = race.level_data()
            prop = nfs6_level.level_props(level_data)[int(handle_id)]
            return nfs6_level.prop_move_values(race, prop, level_id, position, rotation)
        if kind == 'terrain':
            chunk, vertex = handle_id.split('/')
            return nfs6_level.terrain_move_values(self._compartment_id(read_data, int(chunk)), vertex, position)
        if kind == 'terrain_polygon':
            raise ValueError('Terrain polygons are moved by their vertices')
        raise ValueError(f'Unknown spatial edit kind {kind}')

    # the level's props (level.dat, their models in levelG.o) and the compartments' vertices and triangles
    # (resources/eac/maps/nfs6_level.py)

    def _prop_handles(self, read_data, chunks: Optional[List[int]]) -> List[SpatialHandle]:
        from resources.eac.maps import nfs6_level

        race = self._race(read_data)
        level_id, level_data = race.level_data()
        props = nfs6_level.level_props(level_data)
        wanted = None if chunks is None else set(chunks)
        return [
            nfs6_level.prop_handle(race, prop, chunk, level_id)
            for prop, chunk in zip(props, nfs6_level.prop_chunks(race, props))
            if wanted is None or chunk in wanted
        ]

    def _compartment_id(self, read_data, chunk: int) -> str:
        from library.utils.id import path_to_name
        from resources.eac.maps.nfs6_level import chunk_compartments

        return path_to_name(chunk_compartments(self._race(read_data))[chunk])

    def _terrain_handles(self, read_data, chunks: Optional[List[int]], kind: str = 'terrain') -> List[SpatialHandle]:
        """The handles of `kind` of the chunks' compartments: their vertices (`terrain`) or triangles
        (`terrain_polygon`)"""
        from resources.eac.maps.nfs6_level import chunk_compartments, terrain_handles, terrain_polygon_handles

        files = chunk_compartments(self._race(read_data))
        make = terrain_polygon_handles if kind == 'terrain_polygon' else terrain_handles
        handles = []
        for k in range(len(files)) if chunks is None else chunks:
            if 0 <= k < len(files):
                compartment_id = self._compartment_id(read_data, k)
                handles += make(compartment_id, k, os.path.basename(id_to_path(compartment_id)))
        return handles

    def spatial_models(self, read_data, kind: str, handle_ids: List[str], resource_id: str) -> List:
        from library.texture_refs import ModelRef, unique_textures
        from library.utils.id import path_to_name
        from resources.eac.maps import nfs6_level
        from resources.eac.maps.nfs6_race import _file_data

        if kind in ('terrain', 'terrain_polygon'):
            # the compartments of the vertices / triangles
            ids = [self._compartment_id(read_data, k) for k in dict.fromkeys(int(x.split('/')[0]) for x in handle_ids)]
            return [ModelRef(os.path.basename(id_to_path(x)), x) for x in ids]
        if kind != 'prop':
            return super().spatial_models(read_data, kind, handle_ids, resource_id)
        race = self._race(read_data)
        _, level_data = race.level_data()
        props = nfs6_level.level_props(level_data)
        levelg = NFS6_LEVEL_PROPS.path(resource_id)
        names, _ = nfs6_level.level_models(_file_data(levelg)[1]) if levelg else ([], {})
        refs = []
        for handle_id in handle_ids:
            prop = props[int(handle_id)]
            model = nfs6_level.find_level_model(names, prop.model)
            if not levelg:
                refs.append(ModelRef(prop.model or 'model', missing='No levelG.o next to aipaths.dat'))
            elif model is None:
                refs.append(ModelRef(prop.model or 'model', missing=f'levelG.o has no model holding "{prop.model}"'))
            else:
                refs.append(ModelRef(f'{model} (levelG.o)', path_to_name(levelg)))
        return unique_textures(refs)

    def spatial_textures(self, read_data, kind: str, handle_ids: List[str], resource_id: str) -> List:
        from library import require_resource
        from library.texture_refs import unique_textures
        from library.utils.id import path_to_name
        from resources.eac.maps import nfs6_level

        if kind in ('terrain', 'terrain_polygon'):
            # the main textures of the triangles (at the vertices) in their compartments' FSH
            refs = []
            by_chunk: Dict[int, List[str]] = {}
            for handle_id in handle_ids:
                chunk, item = handle_id.split('/')
                by_chunk.setdefault(int(chunk), []).append(item)
            for chunk, items in by_chunk.items():
                (model_id, block, data), _ = require_resource(self._compartment_id(read_data, chunk))
                model_kind = 'polygon' if kind == 'terrain_polygon' else 'vertex'
                refs += block.spatial_textures(data, model_kind, items, model_id)
            return unique_textures(refs)
        if kind != 'prop':
            return super().spatial_textures(read_data, kind, handle_ids, resource_id)
        levelg = NFS6_LEVEL_PROPS.path(resource_id)
        if not levelg:
            return []
        (levelg_id, levelg_block, levelg_data), _ = require_resource(path_to_name(levelg))
        names, _ = nfs6_level.level_models(levelg_data)
        _, level_data = self._race(read_data).level_data()
        props = nfs6_level.level_props(level_data)
        wanted = {nfs6_level.find_level_model(names, props[int(x)].model) for x in handle_ids}
        # the polygons of the models' meshes: their main textures in level.fsh (`EaglModel.mesh_polygon_textures`)
        layout = levelg_block._layout(levelg_data)
        mesh_names = [m.name for m in layout.meshes]
        own = {
            i
            for i, name in enumerate(mesh_names)
            for model in wanted
            if model and name.startswith(f'__GPRenderMethod_{model}_')
        }
        polygons = [i for i, polygon in enumerate(layout.polygons) if polygon[0] in own]
        return unique_textures(levelg_block.mesh_polygon_textures(levelg_data, polygons, levelg_id)) if polygons else []

    def spatial_action(self, read_data, kind: str, action: str, args: Dict[str, Any]):
        if kind == 'aim_point':
            from resources.eac.maps.nfs6_paths import aim_action_values, aim_falloff, set_aim_falloff

            if action == 'falloff':
                if 'points' in args:
                    set_aim_falloff(self._resource_id or '', args['points'])
                return {}, {'points': aim_falloff(self._resource_id or '')}
            ids = [str(i) for i in args.get('ids', [])]
            return aim_action_values(read_data, action, ids), {'ids': ids}
        if kind != 'route_point':
            return super().spatial_action(read_data, kind, action, args)
        return self.route_action(read_data, action, args)

    # saving as another level

    def track_slots(self, read_data, resource_id: str):
        from resources.eac.maps.nfs6_race import Nfs6Race

        return Nfs6Race.of(read_data, resource_id).track_slots()

    def save_track(self, read_data, resource_id: str, race: int):
        from resources.eac.maps.nfs6_race import Nfs6Race

        return Nfs6Race.of(read_data, resource_id).save_as_level(race)


# levelNN/level.dat: the level's game objects (GOBManager 0x4d8080) and what LevelManager reads after them (0x4d90f0)


class Nfs6LevelGob(DeclarativeCompoundBlock):
    block_description = (
        'A game object of the level (a prop: a sign, a cone, a barrier; GOBManager 0x433f40): its model of levelG.o '
        'turned and placed in the world'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        rotation = (
            ArrayBlock(child=DecimalBlock(length=4), length=4),
            {
                'description': 'Quaternion x, y, z, w (0x5ffa30 makes its rotation matrix R, the model is drawn by its '
                "transpose: turned by -a about the quaternion's axis); in the game's files a turn about the vertical, "
                'tilted on slopes'
            },
        )
        position = (
            Point3D(child=DecimalBlock(length=4)),
            {
                'description': "Position, Y up, in the AI paths' coordinates: the floor under it (compNN.viv mesh.sim, "
                "0x43acc0) + its physics record's height (`table_78` +0x3c), where the game puts it when the level "
                'loads (kind 0)'
            },
        )
        kind = (
            IntegerBlock(length=2, is_signed=True),
            {
                'description': "0: put on the floor under it when the level loads (every object of the game's files); "
                '2: `reference` is no index of a reference record'
            },
        )
        unk = (IntegerBlock(length=2, is_signed=True), {'is_unknown': True, 'description': "-1 in the game's files"})
        reference = (
            IntegerBlock(length=4, is_signed=True),
            {'description': 'Index of its reference record (`references`): its model and physics, -1 none'},
        )


class Nfs6LevelGobReference(DeclarativeCompoundBlock):
    block_description = 'What a game object is made of: indexes of records of the tables below, -1 none'

    class Fields(DeclarativeCompoundBlock.Fields):
        physics = (
            IntegerBlock(length=4, is_signed=True),
            {'description': 'Its physics record (`table_78`: mass, size, the height over the floor at +0x3c...)'},
        )
        model = (
            IntegerBlock(length=4, is_signed=True),
            {'description': 'Its model record (`models`): the model of levelG.o drawing it'},
        )
        table_44 = (
            IntegerBlock(length=4, is_signed=True),
            {'description': 'A record of `table_44`, none in the files'},
        )
        table_74 = (
            IntegerBlock(length=4, is_signed=True),
            {'description': 'A record of `table_74`, none in the files'},
        )
        table_10 = (
            IntegerBlock(length=4, is_signed=True),
            {'description': 'A record of `table_10`, none in the files'},
        )


class Nfs6LevelGobModel(DeclarativeCompoundBlock):
    block_description = 'The model of game objects (56 bytes)'

    class Fields(DeclarativeCompoundBlock.Fields):
        name = (
            UTF8Block(length=44),
            {
                'description': 'The model\'s name: the EAGL model "levelft.<name>" of levelG.o (0x4d9830 finds the '
                'first model whose name holds it; none in one level of each Mediterranean race: such objects are drawn '
                'by nothing)'
            },
        )
        unk = (
            ArrayBlock(child=IntegerBlock(length=4, is_signed=True), length=3),
            {'is_unknown': True, 'description': "-1 in the game's files"},
        )


class Nfs6LevelPath(DeclarativeCompoundBlock):
    block_description = (
        'A path of the level (36 bytes; GOBManager 0x4d8240 and its path object 0x543af0). Its points are the next '
        "`num_points` of the definitions' `points`"
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        unk_0 = (
            ArrayBlock(child=IntegerBlock(length=4), length=3),
            {'is_unknown': True, 'description': "0 in the game's files"},
        )
        kind = (
            IntegerBlock(length=4),
            {
                'description': "The path's use: 20 is the drive path (GOBManager 0x4d8240 takes the first path of "
                'it; one per level, 61..695 points along the track: its distances along are made (the "Drive Path '
                'Dists"), the nearest point of it to a place or a car is its index: 0x4d8aa0, 0x4d8b30, the AI '
                'races and spawns by it, a car reset puts a car back at it, 0x4160e0); 16 (two paths of Mediterranean '
                'level 01, 62 and 94 points, with `unk_18` 3) is used by nothing found'
            },
        )
        unk_10 = (
            IntegerBlock(length=4),
            {'is_unknown': True, 'description': "Kept by the path object (+0x3c); 1 in the game's files"},
        )
        num_points = (
            IntegerBlock(length=4),
            {'description': 'Amount of points of this path in `points`'},
        )
        unk_18 = (
            IntegerBlock(length=4),
            {'is_unknown': True, 'description': 'Kept by the path object (+0x40); 0 or 3 (the paths of kind 16)'},
        )
        closed = (
            IntegerBlock(length=4),
            {'description': "Nonzero: the path object takes it as a loop (+0x44); 0 in the game's files"},
        )
        points_pointer = (
            IntegerBlock(length=4),
            {'is_unknown': True, 'description': "Set to the path's points by the loader (0x4d8080); 0 in the files"},
        )


class Nfs6LevelBox(DeclarativeCompoundBlock):
    block_description = (
        'A box of the level (44 bytes): a quadrangle on the ground the cars cannot drive through (a wall, a fence, '
        "a building). Its corners are read by the physics (0x43f990: a car's move crossing a side, at the car's "
        'height) and by the AI (0x4b71c0: the boxes near a racer put danger on its 40 directions, scaled by their '
        'distance; the observations "walls" of AI/AIChaseDefs.ini). The loader (0x445120) keeps them in a 64 x 64 '
        'grid of cells'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        corners = (
            ArrayBlock(child=DecimalBlock(length=4), length=8),
            {
                'description': "The four corners in order, x and z each, in the world's coordinates (the AI paths' "
                'with z negated: the loader keeps them as they are); the sides run from each corner to the next and '
                'from the last to the first'
            },
        )
        heights = (
            ArrayBlock(child=DecimalBlock(length=4), length=2),
            {
                'is_unknown': True,
                'description': 'Two heights, within 0.1 m of each other, about the ground there (a median 0.4 m over '
                'the nearest road path point); not read by the game',
            },
        )
        kind = (
            IntegerBlock(length=4),
            {'is_unknown': True, 'description': '4, 5 or 0; not read by the game'},
        )


class Nfs6LevelSphere(DeclarativeCompoundBlock):
    block_description = (
        "A named area of the level (20 bytes): the AI cops' radio speaks of where the chased racer is by the first "
        'sphere holding its position (0x523320: the distance from the centre under the radius; 0x526240, 0x526670, '
        "0x4abed0, 0x4aac10, 0x4c25f0). The sphere's `id` is the area of the radio line (the last argument of the "
        'voice-over request 0x524c40: the line "...near <area>")'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        position = (
            Point3D(child=DecimalBlock(length=4)),
            {'description': "Centre, Y up, in the AI paths' coordinates (the cars' z is negated to compare)"},
        )
        radius = (DecimalBlock(length=4), {'description': 'Radius, m (41.7..416.6; the first sphere in order wins)'})
        id = (
            IntegerBlock(length=4, is_signed=True),
            {'description': 'The area (7..234; 234 means none for the radio; spheres of an area share it)'},
        )


class Nfs6LevelInstance(DeclarativeCompoundBlock):
    block_description = (
        'A placed object (140 bytes) of the tool that made the level: one for each `spheres` record, whose position, '
        'radius and area it holds. The game only turns a quadrangle one (`kind` 2, 0x4d9560) and reads no other '
        'instance (the lookups by name 0x4d9a70, 0x4d9a90 are called by nothing); most of the bytes are what was in the '
        "tool's memory when it wrote them"
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        index = (IntegerBlock(length=4), {'description': 'The index of the instance (the sphere it is the copy of)'})
        kind = (
            IntegerBlock(length=4),
            {'description': '1: a sphere (every instance of the files); 2: a quadrangle, its `corners`'},
        )
        unk_8 = (IntegerBlock(length=4), {'is_unknown': True, 'description': '0'})
        position = (
            Point3D(child=DecimalBlock(length=4)),
            {'description': "Position, as the sphere's (the loader negates the z of the others, 0x4d90f0)"},
        )
        unk_18 = (
            BytesBlock(length=20),
            {'is_unknown': True, 'description': "Pointers of the tool's memory"},
        )
        unk_2c = (IntegerBlock(length=4, is_signed=True), {'is_unknown': True, 'description': '-1'})
        radius = (DecimalBlock(length=4), {'description': "Radius, as the sphere's"})
        corners = (
            BytesBlock(length=0x30),
            {
                'is_unknown': True,
                'description': "The four corners (x, y, z floats) of a quadrangle instance; the tool's memory in a "
                'sphere one',
            },
        )
        name = (UTF8Block(length=40), {'description': 'Name of the object (the lookup 0x4d9a90), empty in the files'})


class Nfs6LevelActor(DeclarativeCompoundBlock):
    block_description = (
        'A character or animated figure of the level (124 bytes; Actors_Init 0x4063f0 creates one actor of each, '
        '0x4012b0 reads its actor definition "actors/ActorDef/<actor>.adf"): the sea gulls and windmills of the '
        'Mediterranean level 01 and the people walking its streets'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        id = (
            IntegerBlock(length=4),
            {'description': 'The actor\'s id: its name "actor_<id>" (0x401ed0); 0 in the files'},
        )
        unk_4 = (IntegerBlock(length=4), {'is_unknown': True, 'description': '0'})
        unk_8 = (DecimalBlock(length=4), {'is_unknown': True, 'description': '1.0'})
        unk_c = (
            IntegerBlock(length=4),
            {'is_unknown': True, 'description': '11 (sea gulls, windmills) or 1000 (people)'},
        )
        unk_10 = (IntegerBlock(length=4), {'is_unknown': True, 'description': '0'})
        view_distance = (
            DecimalBlock(length=4),
            {
                'description': 'Distance an actor is drawn / animated from, m (500 sea gulls and windmills, 200 '
                'people; at least 50, 0x4063f0 keeps it in the actor +0xb0)'
            },
        )
        unk_18 = (IntegerBlock(length=4), {'is_unknown': True, 'description': '0'})
        actor = (
            UTF8Block(length=32),
            {'description': 'The actor definition: "ActorDef/<actor>.adf" gives its model, texture and animation'},
        )
        unk_3c = (BytesBlock(length=8), {'is_unknown': True, 'description': 'Zeros'})
        path_name = (
            UTF8Block(length=32),
            {
                'description': 'The name of the path the figure walks ("actorpath_ped_0", "actorpath_ped_1"); empty for the others'
            },
        )
        unk_64 = (BytesBlock(length=8), {'is_unknown': True, 'description': 'Zeros'})
        position = (
            Point3D(child=DecimalBlock(length=4)),
            {'description': "Position, Y up, in the AI paths' coordinates; the actor's own +0x7c..0x84"},
        )
        heading = (
            DecimalBlock(length=4),
            {'description': 'Turn about the vertical axis, degrees (0x402b60 makes its rotation)'},
        )


class Nfs6LevelGobDefinitions(DeclarativeCompoundBlock):
    block_description = (
        'The game objects of the level (signs, cones, barriers: GOBDefs, read by GobDefs_Parse 0x4d8080), each table '
        'a count and its records; records refer to each other by index (-1 none)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        objects = (
            LengthPrefixedArrayBlock(length_block=IntegerBlock(length=4), child=Nfs6LevelGob()),
            {'description': 'The game objects: the props of the level'},
        )
        references = (
            LengthPrefixedArrayBlock(length_block=IntegerBlock(length=4), child=Nfs6LevelGobReference()),
            {'description': 'Reference records of the objects'},
        )
        table_78 = (
            LengthPrefixedArrayBlock(length_block=IntegerBlock(length=4), child=BytesBlock(length=0x78)),
            {
                'is_unknown': True,
                'description': 'Physics records of 0x78 bytes (0x433f40): +0x28 a mass (at least a minimum), +0x2c a '
                'size, +0x3c the height of the object over the floor (float), +0x50 more',
            },
        )
        models = (
            LengthPrefixedArrayBlock(length_block=IntegerBlock(length=4), child=Nfs6LevelGobModel()),
            {'description': 'Model records'},
        )
        table_44 = (
            LengthPrefixedArrayBlock(length_block=IntegerBlock(length=4), child=BytesBlock(length=0x44)),
            {'is_unknown': True, 'description': "Records of 0x44 bytes, none in the game's files"},
        )
        table_74 = (
            LengthPrefixedArrayBlock(length_block=IntegerBlock(length=4), child=BytesBlock(length=0x74)),
            {'is_unknown': True, 'description': "Records of 0x74 bytes, none in the game's files"},
        )
        table_10 = (
            LengthPrefixedArrayBlock(length_block=IntegerBlock(length=4), child=BytesBlock(length=0x10)),
            {'is_unknown': True, 'description': "Records of 0x10 bytes, none in the game's files"},
        )
        paths = (
            LengthPrefixedArrayBlock(length_block=IntegerBlock(length=4), child=Nfs6LevelPath()),
            {
                'description': 'Paths of the level (GOBManager 0x4d8240): every path of `points`, one after another, '
                'smoothed into a curve of 3 n - 2 points (0x543af0). The drive path (kind 20) is what the AI ranks '
                'its places and racers along'
            },
        )
        points = (
            LengthPrefixedArrayBlock(length_block=IntegerBlock(length=4), child=Point3D(child=DecimalBlock(length=4))),
            {
                'description': "Points of the paths, one path's after another's, in the AI paths' coordinates (the "
                'loader keeps them, GOBManager 0x4d8240 negates z where it uses them)'
            },
        )


class Nfs6LevelPlacement(DeclarativeCompoundBlock):
    block_description = (
        'A place of the level (36 bytes): position, turn and the races using it. LevelManager (0x4d90f0) keeps the '
        'places of every race (`tree` and `event` -1) and those of the event being raced, negating their z'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        position = (
            Point3D(child=DecimalBlock(length=4)),
            {'description': "Position, Y up, in the AI paths' coordinates (the loader negates z into the world's)"},
        )
        rotation = (
            ArrayBlock(child=DecimalBlock(length=4), length=4),
            {
                'description': 'Quaternion x, y, z, w: a turn about the vertical, (0, sin a/2, 0, cos a/2); the '
                "game's grid places and start lines a = the road's heading atan2(dz, dx) + 90 degrees"
            },
        )
        tree = (
            IntegerBlock(length=4, is_signed=True),
            {
                'description': 'The event tree the place is used in (the game mode 2..4 -> 0..2), -1 every race. 99: '
                "never (the game's levels keep a copy of the grid and the start line so)"
            },
        )
        event = (IntegerBlock(length=4, is_signed=True), {'description': 'The event of that tree, -1 every race'})


def _count(table: str):
    return (
        IntegerBlock(length=4, programmatic_value=CountOf(table)),
        {'usage': 'io,doc', 'description': f'Amount of `{table}` records'},
    )


def _offset(table: str):
    return (
        IntegerBlock(length=4, programmatic_value=OffsetOf(table)),
        {'usage': 'io,doc', 'description': f'Offset of `{table}`, from the start of this header'},
    )


def _empty_table_offset(at: str):
    return (
        IntegerBlock(length=4, programmatic_value=OffsetOf(at)),
        {'usage': 'io,doc', 'description': f'Offset of the (empty) table: where `{at}` is, as the files have it'},
    )


def _placements(count: str, description: str):
    return (ArrayBlock(child=Nfs6LevelPlacement(), length=count), {'description': description})


class Nfs6LevelObjects(DeclarativeCompoundBlock):
    block_description = (
        'What LevelManager (0x4d90f0) reads after the game object definitions: a header of counts and offsets '
        '(from the start of this header), then the tables'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        num_grid = _count('grid')
        num_cop_places = _count('cop_places')
        num_bust_places = _count('bust_places')
        num_roadblock_places = _count('roadblock_places')
        num_sky_places = _count('sky_places')
        num_lines = _count('lines')
        grid_offset = _offset('grid')
        cop_places_offset = _offset('cop_places')
        bust_places_offset = _offset('bust_places')
        roadblock_places_offset = _offset('roadblock_places')
        sky_places_offset = _offset('sky_places')
        lines_offset = _offset('lines')
        num_spheres = _count('spheres')
        spheres_offset = _offset('spheres')
        num_instances = _count('instances')
        instances_offset = _offset('instances')
        num_table_10 = (
            IntegerBlock(length=4, value_validator=Eq(0)),
            {'description': "Amount of records of an unknown table (+0x7c), none in the game's files"},
        )
        table_10_offset = _empty_table_offset('grid')
        unk_12 = (
            IntegerBlock(length=4),
            {'is_unknown': True, 'description': 'Not read (0x032a7000..: a pointer of the tool writing the file)'},
        )
        unk_13 = (IntegerBlock(length=4), {'is_unknown': True, 'description': 'Not read, 0'})
        num_boxes = _count('boxes')
        boxes_offset = _offset('boxes')
        num_actors = _count('actors')
        actors_offset = _offset('actors')
        num_table_18 = (
            IntegerBlock(length=4, value_validator=Eq(0)),
            {'description': "Amount of records of an unknown table, none in the game's files; not read"},
        )
        table_18_offset = _empty_table_offset('padding')
        num_table_1a = (
            IntegerBlock(length=4, value_validator=Eq(0)),
            {'description': "Amount of records of an unknown table (+0xac), none in the game's files"},
        )
        table_1a_offset = _empty_table_offset('padding')
        num_table_1c = (
            IntegerBlock(length=4, value_validator=Eq(0)),
            {'description': "Amount of 16-byte records (+0xb4: z negated at +0xc), none in the game's files"},
        )
        table_1c_offset = _empty_table_offset('padding')
        num_table_1e = (
            IntegerBlock(length=4, value_validator=Eq(0)),
            {'description': "Amount of records of an unknown table (+0x84), none in the game's files"},
        )
        num_table_1f = (
            IntegerBlock(length=4, value_validator=Eq(0)),
            {'description': "Amount of records of an unknown table (+0x8c), none in the game's files"},
        )
        table_1f_offset = _empty_table_offset('actors')
        table_1e_offset = _empty_table_offset('actors')
        points_offset = (
            IntegerBlock(length=4, programmatic_value=OffsetOf('padding')),
            {'usage': 'io,doc', 'description': 'Start of the point lists of a table the loader empties (+0x9c)'},
        )
        end_offset = (
            IntegerBlock(length=4, programmatic_value=OffsetOf('padding')),
            {'usage': 'io,doc', 'description': 'Offset of the end of the tables'},
        )
        boxes = (
            ArrayBlock(child=Nfs6LevelBox(), length='num_boxes'),
            {'description': 'Walls: the boxes the cars cannot drive through, the AI steers around'},
        )
        instances = (
            ArrayBlock(child=Nfs6LevelInstance(), length='num_instances'),
            {'description': "The tool's copies of the spheres, not read by the game"},
        )
        grid = _placements(
            'num_grid',
            "The start grid (FUN_0041b290 places the cars on the kept places, ordered along the first one's "
            "heading): in the game's levels 8 places for every race and a copy of them for tree 99. Circuits: about "
            '8.5 + 16.7 i m behind the start line, 3.3 m to its sides by turns; point to point races: 40..700 m '
            "after the route's start",
        )
        cop_places = _placements(
            'num_cop_places',
            "The AI cops' places (marked red by the debug view 0x4bceb0; 0x4af620, 0x4afb60 make the cop manager's "
            'locations of them): the manager (0x4af800, 0x4afac0) gives a cop the first free one ahead of the '
            "racer it chases along the drive path (the place's index on it, 0x4d8aa0, against the racer's), those "
            'out of the sight of the human players first (none within `copSpawnDistanceThreshold` of '
            "AI/AIChaseDefs.ini, 350 m: 0x4ca610); 21..77 in the game's levels",
        )
        bust_places = _placements(
            'num_bust_places',
            'The places of the busting scene (marked magenta by the debug view; 0x4ac370 when the chase of a human '
            'player ends): the one nearest to the player with a floor under it (0x4ac7d0) is where the characters of '
            "the scene (the cop, the driver; 0x4068a0) are put, turned by its rotation; 28..97 in the game's levels",
        )
        roadblock_places = _placements(
            'num_roadblock_places',
            'The places of the roadblocks (marked orange by the debug view; 0x4af330, 0x4af620 make the roadblock '
            "manager's locations of them): the manager (0x4af450) gives the first free one ahead of the racer along "
            'the drive path that no human player is within `Roadblock.playerDistance` of (AI/racetune.ini: 0x4ca610); '
            "the roadblock's cop cars stand there (0x4abed0, 0x4aede0); 10..52 in the game's levels",
        )
        sky_places = _placements(
            'num_sky_places', 'One place high over the track, read with the sky (Nfs6Persist_Load 0x4382a0)'
        )
        lines = _placements(
            'num_lines',
            'The start / finish line, and its copy for tree 99: the first one kept is where the race distances of '
            "the AI path graph start from (0x4ca680, 0x4bb7c0): a circuit's laps count there, a point to point "
            "race's finish is there",
        )
        spheres = (
            ArrayBlock(child=Nfs6LevelSphere(), length='num_spheres'),
            {'description': 'Named areas of the level, the places the cop radio calls'},
        )
        actors = (
            ArrayBlock(child=Nfs6LevelActor(), length='num_actors'),
            {'description': 'Actors of the level: in one level of the game (Mediterranean level 01), 41 of them'},
        )
        padding = (BytesBlock(length=8), {'description': 'Zeros'})


class Nfs6LevelData(DeclarativeCompoundBlock):
    block_description = (
        'NFS6 level objects (tracks/<location>/levelNN/level.dat): the game object definitions, then the places of '
        'the race (the start grid, the start / finish line ...) and of its objects. NFSHP2.exe 0x4d90f0'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        gob_definitions = (Nfs6LevelGobDefinitions(), {'description': 'Game object definitions'})
        level = (Nfs6LevelObjects(), {'description': 'The places of the race and its objects'})


# levelNN/drvpath.ini: Nfs6Track_ReadLightingAndDrvPath 0x4389b0


def _key(name, block, text):
    return (name, block, {'description': text})


_FOG = 'fog of the compartment (Nfs6Fog_SetParams 0x436340 while the camera is in its node)'
_EFFECTS_KEYS = [
    _key('BaseEqSun', IniInt(default=1), 'Missing or 1: the base fog is the sun fog (the Base* keys not read)'),
    _key('SunFogDensity', IniFloat(default=0.07), f'Density of the {_FOG}; missing: 0.07'),
    _key('SunFogSkyDensity', IniFloat(default=0.004), 'Fog of the sky: x SunFogDensity x 0.04; missing: 0.004'),
    _key('SunFogColorR', IniInt(default=133), 'Fog colour, red 0..255'),
    _key('SunFogColorG', IniInt(default=131), 'Fog colour, green'),
    _key('SunFogColorB', IniInt(default=123), 'Fog colour, blue'),
    _key('BaseFogDensity', IniFloat(), 'The base fog density (read with BaseEqSun 0)'),
    _key('BaseFogSkyDensity', IniFloat(), 'The base fog of the sky'),
    _key('BaseFogColorR', IniInt(), 'Base fog colour, red'),
    _key('BaseFogColorG', IniInt(), 'Base fog colour, green'),
    _key('BaseFogColorB', IniInt(), 'Base fog colour, blue'),
    _key('NgcFogFarClip', IniFloat(default=4000.0), 'GameCube fog far plane'),
    _key('NgcFogNearClip', IniFloat(default=0.0), 'GameCube fog near plane'),
    _key('NgcFogSkyFog', IniFloat(default=100.0), 'GameCube sky fog'),
    _key('NgcFogType', IniInt(default=4), 'GameCube fog type'),
    _key('NgcFogRangeAdjust', IniInt(default=1), 'GameCube fog range adjustment, 0 / 1'),
    _key('NgcFogRampFramespan', IniInt(default=90), 'GameCube fog ramp, frames'),
    _key('NgcFogColorR', IniInt(), 'GameCube fog colour, red'),
    _key('NgcFogColorG', IniInt(), 'GameCube fog colour, green'),
    _key('NgcFogColorB', IniInt(), 'GameCube fog colour, blue'),
]


class Nfs6DrvPathIni(IniFile):
    """`tracks/<location>/levelNN/drvpath.ini`: the compartment chain of a race"""

    @property
    def schema(self) -> Dict:
        return {
            **super().schema,
            'block_description': 'NFS Hot Pursuit 2 PC compartment chain of a race (levelNN/drvpath.ini, '
            'Nfs6Track_ReadLightingAndDrvPath 0x4389b0): the nodes, a cyclic chain of compartments "compNN.o" in '
            'driving order, each loaded (0x437440) with its fog. Per view the track keeps a current node: drawn are '
            'it, the next and the previous one and one more ahead (0x439810), the floors (compNN.viv) of these '
            'streamed; the node moves on when the car is in the next or previous compartment (0x43b4f0: the point '
            'in a quad of its floor), a car in none of the three is lost (0x43a3f0). Node 0 is where every race '
            'starts (missing startNode: 0)',
        }

    Fields = ini_fields_class(
        [
            (
                'path',
                IniSection(
                    'path',
                    [_key('nodenum', IniInt(default=0), 'Amount of nodes, at most 63 read')],
                    'The chain',
                ),
                {'description': 'The chain: its amount of nodes'},
            ),
            (
                'nodes',
                IniSectionGroup(
                    IniGroupSection(
                        [_key('compartmentId', IniInt(), 'The compartment: "compNN.o" / "compNN.viv" of the location')],
                        'Section name, `node<N>`',
                    ),
                    r'node\d+',
                    lambda i: f'node{i}',
                    'The nodes [node0]..',
                ),
                {'description': 'The nodes `[nodeN]`, N < nodenum, in driving order'},
            ),
            (
                'events',
                IniSectionGroup(
                    IniGroupSection(
                        [_key('startNode', IniInt(default=0), 'The node the race starts in')],
                        'Section name, `Tree<t>Event<e>`',
                    ),
                    r'Tree\d+Event\d+',
                    None,
                    'The start nodes of the events of the championship trees',
                ),
                {
                    'description': 'The start node of an event (game mode 2..4 -> tree 0..2) of a race with no cop '
                    'player'
                },
            ),
            (
                'player_cops',
                IniSectionGroup(
                    IniGroupSection(
                        [
                            _key('startNode', IniInt(default=0), 'The node the cop player starts in'),
                            _key('posX', IniFloat(), 'Start position x'),
                            _key('posY', IniFloat(), 'Start position y'),
                            _key('posZ', IniFloat(), "Start position z (the world's: the AI paths' negated)"),
                        ],
                        'Section name, `PlayerCop1` / `PlayerCop2`',
                    ),
                    r'PlayerCop\d+',
                    lambda i: f'PlayerCop{i + 1}',
                    'Where the cop players start',
                ),
                {'description': 'Where the two cop players of a race with them start (read instead of the events)'},
            ),
            (
                'effects',
                IniSectionGroup(
                    IniGroupSection(_EFFECTS_KEYS, 'Section name, `effects<N>` of node N'),
                    r'effects\d+',
                    lambda i: f'effects{i}',
                    'The fog of each node [effects0]..',
                ),
                {'description': 'The fog of each node `[effectsN]`; the SunGlow* / BaseGlow* keys are not read here'},
            ),
        ]
    )


# every section and section group block of drvpath.ini under a class name of its own (`Nfs6DrvPathIniNodes`...): the
# docs list each one's keys, the GUI's block_class_mro starts with it
NFS6_DRVPATH_SECTIONS = []
for _name, _field_block in Nfs6DrvPathIni().field_blocks:
    _block = _field_block.child if isinstance(_field_block, IniSectionGroup) else _field_block
    if isinstance(_block, IniSection) and _block.__class__ in (IniSection, IniGroupSection):
        _camel = ''.join(p[:1].upper() + p[1:] for p in _name.split('_'))
        _block.__class__ = type(f'Nfs6DrvPathIni{_camel}', (_block.__class__,), {})
        NFS6_DRVPATH_SECTIONS.append(_block)
