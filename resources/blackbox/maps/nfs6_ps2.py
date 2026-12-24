from typing import Any, Dict, List, Optional

from library.read_blocks import (
    REMAINING,
    ArrayBlock,
    BitFlagsBlock,
    BytesBlock,
    DecimalBlock,
    DeclarativeCompoundBlock,
    EnumByteBlock,
    FixedPointBlock,
    IntegerBlock,
    CountOf,
)
from library.read_blocks.strings import UTF8Block
from library.linked_files import LinkedFile, NFS6_PS2_BUNDLES
from library.spatial_edit import (
    DummySpatialEditable,
    RouteSpatialEditable,
    SpatialHandle,
    route_spatial_edit_kind,
    stored_value,
)
from library.utils.id import id_to_path
from resources.blackbox.bitmaps.nfs6_ps2 import Nfs6Ps2TexturePack
from resources.blackbox.geometries.nfs6_ps2 import (
    Nfs6Ps2CollisionVolumes,
    Nfs6Ps2LightingMaterials,
    Nfs6Ps2PositionMarker,
    Nfs6Ps2PositionMarkers,
    Nfs6Ps2SolidPack,
)
from resources.eac.fields.misc import Point2D, Point3D
from resources.eac.fields.numbers import IntegerAngleBlock
from resources.blackbox.bitmaps.texture_anims import TextureAnimPack
from resources.blackbox.chunks import ChunkBlock, ZeroChunk, chunks_field, peek_sub_chunk_bytes, records_to_chunk_end
from resources.blackbox.maps.scenery import SceneryTreeNodes

# NFS Hot Pursuit 2 (PS2) sceneries: loader SLUS_203.62 0x14ecdc. The world of a track is the scenery instances of
# TRACKS/TRACKB<track>.LZC (track = location * 10 + variant), meshes of its mesh packs, textures of
# TRACKS/TEX<track>LOCATION.BIN and TEX<track>TRACK.BIN


class Nfs6Ps2SceneryHeader(ChunkBlock):
    block_description = (
        'Scenery header (ScenerySectionHeader): number of the section it belongs to. The game uses it in place as the '
        "section's run time record (LoaderScenery SLUS_203.62 0x14ecd0)"
    )

    CHUNK_ID = 0x00034101
    ALIGNMENT = 0x10

    class Fields(ChunkBlock.Fields):
        runtime_pointers = (
            BytesBlock(length=8),
            {
                'description': 'Run time slots, 0 in the files: links of the list of loaded sections (0x3302b8: '
                'sections below 90 at its end, the others at its start)',
                'is_unknown': True,
            },
        )
        section_number = (
            IntegerBlock(length=4),
            {
                'description': "Number of the section: index in the game's table of loaded sections (0x2f8fe8). "
                'GrandSceneryCullInfo::WhatSectionsShouldWeDraw (0x150950): in a visible zone of the camera (chunk '
                "0x34106) the sections 90..99 and the zone's list, outside every zone the sections below 100"
            },
        )
        unk = (
            BytesBlock(length=44),
            {
                'description': '8 zero bytes (no reader found), the pointers and amounts of the definitions, instances '
                'and cull tree nodes (run time slots), 8 zero bytes (no reader found), the views drawing the section '
                'this frame (run time slot, GrandSceneryCullInfo::BatchCullViews 0x150bb0); 0 in every file',
                'is_unknown': True,
            },
        )


class Nfs6Ps2SceneryInfo(DeclarativeCompoundBlock):
    block_description = (
        'Scenery object definition: which mesh to draw, by level of detail. ScenerySectionHeader::DrawAScenery '
        '(SLUS_203.62 0x14fe18) draws the first of slots 0..2 with a mesh whose `min_pixel_sizes` is at most the '
        'projected size of the object (none below the last one)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        mesh_ids = (
            ArrayBlock(child=IntegerBlock(length=4), length=3),
            {
                'description': 'Mesh ids (`mesh_id` of mesh headers), 0 for none: slot 0 the full detail mesh, 1 and 2 '
                'lower levels of detail (XT_CACTUSA_M1A_00 / _M1B_00 / _M1C_00)'
            },
        )
        min_pixel_sizes = (
            ArrayBlock(child=IntegerBlock(length=2, is_signed=True), length=3),
            {
                'description': 'Per slot, the least projected size in pixels the mesh is drawn at: K x R / (d - R) '
                '(K when d - R <= R), R = `radius` + 4, d the distance of the camera to the instance position, K the '
                "view's pixel scale (eView +8, as eView::GetPixelSize 0x1075b8); an object behind the camera by more "
                'than R or of a size below 2 is not drawn. Slot 0 mostly 16, cactuses 70 / 50 / 10'
            },
        )
        padding = (IntegerBlock(length=2), {'description': '0 in every file, no reader found', 'is_unknown': True})
        model_pointers = (
            ArrayBlock(child=IntegerBlock(length=4), length=3),
            {'description': 'Run time slots, 0 in the files: the model of each slot', 'is_unknown': True},
        )
        facades = (
            ArrayBlock(child=IntegerBlock(length=1), length=3),
            {
                'description': 'Per slot, 1: a facade, turned about z towards the camera instead of the instance '
                'rotation (CreateFacadeMatrix 0x14fda8: the heading from the camera to the instance position): slot 0 '
                'of the flowering trees XT_FLOWERINGTREEA_* and the boats COH_BOAT*; else 0'
            },
        )
        padding1 = (IntegerBlock(length=1), {'description': '0 in every file, no reader found', 'is_unknown': True})
        radius = (
            DecimalBlock(length=4),
            {'description': 'Bounding sphere radius around the instance position, for the level of detail'},
        )


class Nfs6Ps2SceneryInfos(ChunkBlock):
    block_description = 'Scenery object definitions'

    CHUNK_ID = 0x00034102

    class Fields(ChunkBlock.Fields):
        infos = (
            records_to_chunk_end(Nfs6Ps2SceneryInfo(), 40),
            {'description': 'Definitions'},
        )


class Nfs6Ps2SceneryInstance(DeclarativeCompoundBlock):
    block_description = (
        'Placed scenery object: world vertex = mesh vertex x rotation + position (rows '
        'of the matrix the game builds, 0x11c450)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        bounding_box_min = (
            Point3D(child=IntegerBlock(length=2, is_signed=True)),
            {'description': 'Minimum corner of the bounding box in world coordinates'},
        )
        bounding_box_max = (
            Point3D(child=IntegerBlock(length=2, is_signed=True)),
            {'description': 'Maximum corner of the bounding box in world coordinates'},
        )
        info_index = (IntegerBlock(length=2), {'description': 'Index of the object definition in this scenery'})
        flags = (
            IntegerBlock(length=2),
            {
                'description': 'Drawing flags. ScenerySectionHeader::DrawAScenery (SLUS_203.62 0x14fe18) skips an '
                "instance whose low byte meets the view's cull mask (SetupSceneryCullInfo 0x10f858): 0x4 drawn only "
                "in forward races, 0x8 only in backward races (the tracks' barriers XS_TRACK_BARRIER* closing the "
                'roads the race does not drive, the start lines TRACK<nn>_STARTLINE_FORW / _BACK), 0x10 never, 0x1 '
                'not in view modes 3 and 4, 0x2 not in views 4..9; 0x100 placed 2 m higher in some views; 0x200 drawn '
                'without a matrix of its own; 0x400 turned 180 degrees about z on a backward track '
                '(FlipObjectsOnBackwardsTrack 0x150690, none in the files)'
            },
        )
        position = (Point3D(child=DecimalBlock(length=4)), {'description': 'Position in world coordinates'})
        rotation = (
            ArrayBlock(child=FixedPointBlock(length=2, fraction_bits=14, is_signed=True), length=9),
            {'description': 'Rotation matrix 3x3, row by row (2.14 fixed point)'},
        )
        pad = (IntegerBlock(length=2), {'is_unknown': True})


class Nfs6Ps2SceneryInstances(ChunkBlock):
    block_description = 'Placed scenery objects'

    CHUNK_ID = 0x00034103
    ALIGNMENT = 0x10

    class Fields(ChunkBlock.Fields):
        instances = (
            records_to_chunk_end(Nfs6Ps2SceneryInstance(), 48),
            {'description': 'Instances'},
        )


class Nfs6Ps2Scenery(ChunkBlock):
    block_description = (
        'Scenery of a section: object definitions referencing meshes by id, their placements in the world and a cull '
        'tree of them (LoaderScenery SLUS_203.62 0x14ecd0)'
    )

    CHUNK_ID = 0x80034100

    def peek_label(self, ctx):
        # the section of the header (`Nfs6Ps2SceneryHeader`, aligned to 16 bytes: its number after 8 bytes)
        header = peek_sub_chunk_bytes(ctx, [0x00034101], 8, 4, alignment=0x10)
        return f'Section {int.from_bytes(header, "little")}' if header and len(header) == 4 else None

    class Fields(ChunkBlock.Fields):
        sub_chunks = chunks_field(
            [Nfs6Ps2SceneryHeader(), Nfs6Ps2SceneryInfos(), Nfs6Ps2SceneryInstances(), SceneryTreeNodes()],
            'Header, definitions, instances and the cull tree',
        )


class Nfs6Ps2TrackPathRecord(DeclarativeCompoundBlock):
    block_description = (
        'A path of the track: the race route or a branch of it (TrackPath, 40 bytes; '
        'TrackPathManager::Loader SLUS_203.62 0x207b28)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        path_index = (IntegerBlock(length=1), {'description': 'Index of the path, 0 for the race route'})
        is_closed = (
            IntegerBlock(length=1),
            {'description': '1: the path is a loop (circuit tracks): its spline wraps around'},
        )
        first_point = (IntegerBlock(length=2), {'description': 'Index of the first point of the path'})
        end_point = (
            IntegerBlock(length=2),
            {
                'description': 'Index after its last point. The closing point of a loop (a copy of the first one, '
                'distance 0) is not part of the path'
            },
        )
        num_points = (IntegerBlock(length=2), {'description': 'Amount of points: end_point - first_point'})
        start_distance = (
            DecimalBlock(length=4),
            {
                'description': 'Distance along the race route at the start of the path (0 for the race route). NFS HP2 '
                "PS2: a branch's start and end lie a few to 30 m from its first and last points' projections on the "
                'route; its track editor keeps these offsets when the route changes '
                '(resources/blackbox/maps/nfs6_ps2_race.py)'
            },
        )
        end_distance = (
            DecimalBlock(length=4),
            {
                'description': 'Distance along the race route at the end of the path; of path 0: the length of the '
                'race route (TrackPathManager::Init 0x2078e8), the arc length of its spline (NFS HP2 PS2: 16 chords a '
                "segment, CalibrateLength 0x23dc00, an open path's spline going one segment past its last point: within "
                '0.02 m on every track)'
            },
        )
        scale = (
            DecimalBlock(length=4),
            {
                'description': "Metres of the race route per metre of the path (1 for the race route): a car's "
                "route distance = start_distance + distance along the path's spline x scale; a branch's (end_distance "
                "- start_distance) / its spline's length on every NFS HP2 PS2 track"
            },
        )
        first_position = (
            Point2D(child=DecimalBlock(length=4)),
            {'description': 'Position of the first point (= points[first_point]; not read by the physics)'},
        )
        last_position = (
            Point2D(child=DecimalBlock(length=4)),
            {'description': 'Position of the last point (= points[end_point - 1]; not read by the physics)'},
        )
        spline = (
            IntegerBlock(length=4),
            {
                'description': 'Written by the game: pointer to the QuickSpline (Catmull-Rom) made through the points '
                'by TrackPathManager::Init, 0 in the files'
            },
        )


class Nfs6Ps2TrackPathHeader(ChunkBlock):
    block_description = 'Track paths: one record per path'

    CHUNK_ID = 0x00034148

    class Fields(ChunkBlock.Fields):
        paths = (
            records_to_chunk_end(Nfs6Ps2TrackPathRecord(), 40),
            {'description': 'Paths'},
        )


class Nfs6Ps2TrackPathPoint(DeclarativeCompoundBlock):
    block_description = 'Point of a track path, on the ground plane'

    class Fields(DeclarativeCompoundBlock.Fields):
        x = (DecimalBlock(length=4), {'description': 'X in world coordinates'})
        y = (DecimalBlock(length=4), {'description': 'Y in world coordinates'})
        path = (
            IntegerBlock(length=2),
            {
                'description': 'Path index in the low byte (read as a signed byte by '
                'TrackPathManager::FindClosestAdjacentPointOnSamePath 0x207ed0); 0x100 set on some points of a '
                'branch, away from the other paths (the high byte is not read by the physics)'
            },
        )
        near_points = (
            ArrayBlock(child=IntegerBlock(length=2, is_signed=True), length=3),
            {
                'description': 'Indexes of near points of other paths, -1 for none (TrackPathManager::UpdatePosition '
                "0x208048: a car's coordinate goes over to one nearer than its point). NFS HP2 PS2: none on the "
                'points flagged 0x100 nor on the tracks of one path; near ones, not always the nearest: its track '
                'editor makes them the three nearest points of other paths (those without 0x100)'
            },
        )
        distance = (
            DecimalBlock(length=4),
            {
                'description': "Distance along the race route: the arc length of its path's spline (a branch's: "
                'start_distance + its arc length x scale; 0 at the closing point of a loop)'
            },
        )


class Nfs6Ps2TrackPathPoints(ChunkBlock):
    block_description = 'Points of the track path'

    CHUNK_ID = 0x00034149

    class Fields(ChunkBlock.Fields):
        points = (
            records_to_chunk_end(Nfs6Ps2TrackPathPoint(), 20),
            {'description': 'Points'},
        )


class Nfs6Ps2TrackPath(ChunkBlock):
    block_description = (
        'Track paths: the race route (path 0) and its branches on the ground plane, a point '
        'every 20..150 m (loader SLUS_203.62 0x207b28)'
    )

    CHUNK_ID = 0x80034147

    class Fields(ChunkBlock.Fields):
        sub_chunks = chunks_field([Nfs6Ps2TrackPathHeader(), Nfs6Ps2TrackPathPoints()], 'Header and points')


# The track's ground for the physics: a quad tree over the track (chunks 0x34130..0x34133, TopologyTree::Loader
# SLUS_203.62 0x152c10, called by LoaderTrackGeometry 0x153608). Node 0 is the root over -16384..16384 m in x and y,
# 10 levels deep (TopologyTree::GetSquare 0x152e08); its leaves are 32 m squares listing the polygons over them
NFS6_PS2_TERRAIN_TYPES = [
    (0, 'NONE'),
    (1, 'ROAD'),
    (2, 'DIRT'),
    (3, 'DIRTROAD'),
    (4, 'PUDDLE'),
    (5, 'DEEP_WATER'),
    (6, 'GRASS'),
    (7, 'SAND'),
    (8, 'SNOW'),
    (9, 'DIRT_SHOULDER'),
    (10, 'SAND_SHOULDER'),
    (11, 'SNOW_SHOULDER'),
    (12, 'SIDEWALK'),
    (13, 'SNOW_SIDEWALK'),
    (14, 'ROCK'),
    (15, 'WOOD_WALL'),
    (16, 'CACTUS_WALL'),
    (17, 'SOLID_WALL'),
    (18, 'BOARDWALK'),
    (19, 'COBBLESTONE'),
    (20, 'MUD_PUDDLE'),
    (21, 'ROUGH_ROAD'),
    (22, 'GRASS_SHOULDER'),
    (23, 'AUTUMN_LEAVES'),
    (24, 'AUTUMN_LEAVES_SHOULDER'),
    (25, 'MULCH'),
    (26, 'MULCH_SHOULDER'),
    (27, 'ROAD_AUTUMN'),
    (28, 'PLANT'),
    (29, 'POST'),
    (30, 'METAL_GRATE'),
    (31, 'POTHOLE'),
    (32, 'CAR'),
]


class Nfs6Ps2TopologyTreeNode(DeclarativeCompoundBlock):
    block_description = 'Node of the quad tree of the track (TopologyTreeNode)'

    class Fields(DeclarativeCompoundBlock.Fields):
        children = (
            ArrayBlock(child=IntegerBlock(length=2), length=4),
            {
                'description': 'Children by quadrant, index (x >= centre) + 2 (y >= centre): node indexes at levels '
                '10..2, square indexes at level 1; 0 for none (TopologyTree::GetSquare 0x152e08)'
            },
        )


class Nfs6Ps2TopologyTreeNodes(ChunkBlock):
    block_description = (
        'Nodes of the quad tree over the track, node 0 the root over -16384..16384 m in x '
        'and y, every node reached from it once (TopologyTree::Loader SLUS_203.62 0x152c10)'
    )

    CHUNK_ID = 0x00034130
    ALIGNMENT = 0x10

    class Fields(ChunkBlock.Fields):
        nodes = (records_to_chunk_end(Nfs6Ps2TopologyTreeNode(), 8), {'description': 'Nodes'})


class Nfs6Ps2TopologyTreeSquare(DeclarativeCompoundBlock):
    block_description = 'A 32 m square of the track, a leaf of the quad tree (TopologyTreeSquare): the polygons over it'

    class Fields(DeclarativeCompoundBlock.Fields):
        centre = (
            Point2D(child=DecimalBlock(length=4)),
            {
                'description': "The square's centre (its corner + 16 m; not read by the game's physics). Square 0 is "
                'a dummy at (999999, 999999)'
            },
        )
        first_index = (
            IntegerBlock(length=2),
            {'description': 'First of its entries in the polygon indexes chunk 0x34133'},
        )
        num_indexes = (
            IntegerBlock(length=2, is_signed=True),
            {'description': "Amount of its polygon indexes. The squares' ranges are back to back in square order"},
        )


class Nfs6Ps2TopologyTreeSquares(ChunkBlock):
    block_description = 'Squares of the quad tree over the track (TopologyTree::Loader SLUS_203.62 0x152c10)'

    CHUNK_ID = 0x00034131
    ALIGNMENT = 0x10

    class Fields(ChunkBlock.Fields):
        squares = (records_to_chunk_end(Nfs6Ps2TopologyTreeSquare(), 12), {'description': 'Squares'})


class Nfs6Ps2TopologyTreePolygon(DeclarativeCompoundBlock):
    block_description = (
        'A polygon of the ground or of a wall for the physics (TopologyTreePolygon, 32 bytes; '
        'TrackPolygon::TrackPolygon SLUS_203.62 0x1514a8). Vertex i = (x[i], y[i], z_base + z[i]), the height '
        'times 4 with `heights_x4`. Its plane: normal = normalize((v1 - v0) x (v2 - v0)), ground normals point '
        'up. A point is over it when (b - a) x (p - a) <= 0 for the edges v0 v1, v1 v2, v3 v0 and, for a quad, '
        'v2 v3 (TopologyCoordinate::GetElevation)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        visited = (
            IntegerBlock(length=1),
            {
                'description': 'Written by the game while collecting the polygons of several squares once '
                '(BuildTrackPolygons 0x1531f8), 0 in the files'
            },
        )
        bbox_select = (
            IntegerBlock(length=1),
            {
                'description': 'Vertex indexes of the bounding box: bits 0-1 the vertex of the smallest x, 2-3 '
                'smallest y, 4-5 largest x, 6-7 largest y'
            },
        )
        terrain = (
            EnumByteBlock(enum_names=NFS6_PS2_TERRAIN_TYPES),
            {
                'description': "Terrain type: index of the executable's terrain types table 0x318c00 (grip, road "
                'noise, skid marks, effects; TrackPolygonCollisionBody::GetTerrainType 0x1d8b28)'
            },
        )
        flags = (
            BitFlagsBlock(
                length=1,
                flag_names=[(0, 'not_last_ground'), (1, 'wall'), (2, 'heights_x4'), (3, 'ceiling'), (4, 'quad')],
            ),
            {
                'description': "not_last_ground: never kept as GetElevation's last ground polygon; wall (always a "
                'quad; yaw control inducing, IsYawControlInducingCollisionBody 0x1d65b0); heights_x4: heights times '
                '4; ceiling: kept after the walls, ConstrainToTopology puts a point under it; quad: 4 vertices, else '
                'a triangle (vertex 3 = vertex 2)'
            },
        )
        z_base = (IntegerBlock(length=2, is_signed=True), {'description': 'Height base, m'})
        slot = (
            IntegerBlock(length=2, is_signed=True),
            {
                'description': 'Written by the game: slot of its TrackPolygon in the slot pool, -1 none (set to -1 by '
                'the loader; leftover values in the files)'
            },
        )
        x = (
            ArrayBlock(child=FixedPointBlock(length=2, fraction_bits=3, is_signed=True), length=4),
            {'description': 'X of the vertices, m (stored in 1/8 m)'},
        )
        y = (
            ArrayBlock(child=FixedPointBlock(length=2, fraction_bits=3, is_signed=True), length=4),
            {'description': 'Y of the vertices, m (stored in 1/8 m)'},
        )
        z = (
            ArrayBlock(child=FixedPointBlock(length=2, fraction_bits=8, is_signed=True), length=4),
            {'description': 'Heights of the vertices above z_base, m (stored in 1/256 m)'},
        )


class Nfs6Ps2TopologyTreePolygons(ChunkBlock):
    block_description = (
        'Polygons of the ground and the walls for the physics (TopologyTree::Loader SLUS_203.62 0x152c10). A '
        "track's polygons cover only the ground around its own roads, walled in: the side walls are quads from -508 "
        'to 508 m (z_base 0, heights -127 and 127 m times 4), standing over every height; obstacles (trees, posts) '
        'are rings of such walls. A few hundred polygons per track are exact copies of another one'
    )

    CHUNK_ID = 0x00034132

    class Fields(ChunkBlock.Fields):
        polygons = (records_to_chunk_end(Nfs6Ps2TopologyTreePolygon(), 32), {'description': 'Polygons'})


class Nfs6Ps2TopologyTreeIndexes(ChunkBlock):
    block_description = (
        "Polygon indexes of the quad tree's squares, the squares' ranges back to back; their "
        'sum is the amount of indexes or one less (an unused last index: 4-bytes padding) (TopologyTree::Loader '
        'SLUS_203.62 0x152c10)'
    )

    CHUNK_ID = 0x00034133

    class Fields(ChunkBlock.Fields):
        indexes = (
            records_to_chunk_end(IntegerBlock(length=2), 2),
            {'description': 'Indexes of polygons of chunk 0x34132'},
        )


class Nfs6Ps2TrackPositionMarker(DeclarativeCompoundBlock):
    block_description = 'A named position on the track (TrackPositionMarker, 24 bytes, used in place)'

    class Fields(DeclarativeCompoundBlock.Fields):
        list_node = (
            ArrayBlock(child=IntegerBlock(length=4), length=2),
            {
                'description': 'Written by the game: next and previous of the markers list (0x330310); leftover '
                'pointers in the files'
            },
        )
        name_hash = (
            IntegerBlock(length=4),
            {
                'description': 'Name hash (bStringHash: h = -1, h = h x 33 + byte): every track has '
                '"ForwardStartingPosition" (0x8e55c895) and "BackwardStartingPosition" (0x8f90f7bf) indexes 0..7, '
                'and the race boundaries Race::FigureOutBoundaries 0x147b20 looks up by name (index 0; '
                'GetTrackPositionMarker 0x151478): "ForwardStartLine", "BackwardStartLine", "SplitTimeBoundary1", '
                '"SplitTimeBoundary2" on every track, "SplitTimeBoundary3" on tracks 13, 16, 33, 36, 41..46, 63, 66, '
                '"ForwardFinishLine" and "BackwardFinishLine" on the point to point tracks (x3, x6). A boundary '
                'without its marker is put at a percentage of the lap (start 5 %, splits start + 33 % / + 66 %, no '
                'third split, finish start + 95 %); a marker gives the lap percentage of its track path coordinate. '
                "The tracks' grids: car i 10 + 7.5 i m behind its start line, two columns about 5 m apart; a loop's "
                'backward start line 72.5 m before the forward one (both grids between them)'
            },
        )
        index = (
            IntegerBlock(length=4, is_signed=True),
            {
                'description': 'Index of the marker of its name: the grid slot of a starting position '
                '(CalculateRacerPositions 0x14a020: racer i starts at the marker of index i of the race direction)'
            },
        )
        position = (
            Point2D(child=DecimalBlock(length=4)),
            {'description': 'X, y; the height is the ground under it (TopologyCoordinate::GetElevation)'},
        )


class Nfs6Ps2TrackPositionMarkers(ChunkBlock):
    block_description = 'Named positions on the track: the start grids (LoaderTrackGeometry SLUS_203.62 0x153608)'

    CHUNK_ID = 0x00034146

    class Fields(ChunkBlock.Fields):
        markers = (records_to_chunk_end(Nfs6Ps2TrackPositionMarker(), 24), {'description': 'Markers'})


class Nfs6Ps2TrackRoutePoint(DeclarativeCompoundBlock):
    block_description = 'Point of a track route (TrackRoutePoint, 0x70 bytes)'

    class Fields(DeclarativeCompoundBlock.Fields):
        position = (
            Point3D(child=DecimalBlock(length=4)),
            {'description': 'Position; a car reset onto the route is put there (Car::ResetToRoutePoint 0x132f20)'},
        )
        direction = (
            Point2D(child=DecimalBlock(length=4)),
            {
                'description': "Unit direction of the route (TrackRoute::FindClosestPoint 0x1c1b48; the reset car's "
                'heading)'
            },
        )
        next_distance = (
            DecimalBlock(length=4),
            {
                'description': "2D distance from this point to the route's next one (exact on every point but the "
                'last of every route of the 30 tracks; FuturePoints::BuildArray 0x2447c0, the traffic 0x18cc78 and '
                'GuessTargetDestinations 0x1cbb70 sum it)'
            },
        )
        width_left = (
            DecimalBlock(length=4),
            {'description': "The point's lateral limits (TrackedController::FindWhereIAm 0x23a1c8)"},
        )
        width_right = (DecimalBlock(length=4), {'description': "The point's lateral limits"})
        side_z = (
            DecimalBlock(length=4),
            {
                'description': 'Z of the side vector (dir.y, -dir.x, this): TrackRoutePoint::GetPosition 0x1c1408 '
                'places a point along / across the route as position + side x across + forward x along'
            },
        )
        forward_z = (
            DecimalBlock(length=4),
            {
                'description': 'Z of the forward vector (dir.x, dir.y, this) of GetPosition 0x1c1408: the slope to '
                'the next point (its height difference / `next_distance`, on every point of the 30 tracks)'
            },
        )
        distance = (
            DecimalBlock(length=4),
            {
                'description': 'Distance along the race route (TrackRoute::GetDistanceAway 0x1c16a0): a '
                'TrackPathCoordinate walked along the route from its first point (as TrackRoute::SetFirstAndLast '
                "0x1c2600 walks it), within 0.06 m of the files' on every track; made again by the track editor"
            },
        )
        flags = (
            IntegerBlock(length=4),
            {
                'description': 'Low byte: index of the signpost of the point ([Nfs6Ps2Signpost](#nfs6ps2signpost)), '
                '0xff none (GetSignpost 0x1c14f8; remapped by the load, which sorts the signposts by distance). Bit '
                '15: traffic may be placed on and walk through the point (TrafficTeleporter::GenerateRandomPoint '
                '0x2230d0 draws again until it is set, GuessTargetDestinations 0x1cbb70; set on nearly every point, '
                "clear on a few at the routes' ends and junctions); bits 14 and 15 are tested by "
                'TrackRoute::FindClosestPoint 0x1c1b48 (its flags 4 and 2; bit 14 never set on traffic routes). Bits '
                '16..21 are copied to the drive target (DrivingChoice::FillUpDriveTarget 0x243568, DriveTarget '
                '+0x1f0), meaning unknown; bits 22..28 also vary, not read by the ported code'
            },
        )
        line_offsets = (
            ArrayBlock(child=FixedPointBlock(fraction_bits=8, length=2, is_signed=True), length=21),
            {
                'description': 'Lateral offset of each driving line from the point, in meters (1/256 m stored), right '
                'positive (along (dir.y, -dir.x)). Routes 1..49: lines 0..19 (up to about 29 m; 0 where the route '
                'lacks the line), line 20 0; traffic routes: 0 (one line, the route itself)'
            },
        )
        line_speeds = (
            ArrayBlock(child=IntegerBlock(length=1), length=20),
            {
                'description': "Speed of each driving line at the point, m/s (AICarController's desired speed "
                '0x1932e8, GetCurrentDrivingLineSpeed 0x1936f0; TimeAroundTrackTable 0x1467a0 reads line 2 x the car '
                'tier). Routes 1..49: 5..103; traffic routes: 60, 60, 55, 55, 50, 50, 46, 46, 42, 42 twice on every '
                'point'
            },
        )
        padding = (IntegerBlock(length=1), {'description': '0 on every point'})
        route_number = (
            IntegerBlock(length=1),
            {'description': 'Number of its route (TrackedController::FindWhereIAm 0x23a1c8)'},
        )


class Nfs6Ps2TrackRouteDrivingLine(DeclarativeCompoundBlock):
    block_description = 'A driving line of a route (TrackRouteDrivingLine, 0x30 bytes)'

    class Fields(DeclarativeCompoundBlock.Fields):
        flags = (
            IntegerBlock(length=4),
            {
                'description': 'Bit 0 or bit 1: the route has this line (DrivingChoice::IsValid 0x241d40). Routes '
                '1..49: 1 (2 on some) on lines 0..19 but where a line is missing, 0 on line 20; traffic routes: 0 '
                'on every line. Some lines hold other values (0xff00ff00, 0x3f800001...)'
            },
        )
        unk0 = (
            DecimalBlock(length=4),
            {
                'is_unknown': True,
                'description': 'Routes 1..49: 2.6 .. 999 by line; 999.0 on the traffic routes. Not read by the ported '
                'code',
            },
        )
        unk1 = (
            BytesBlock(length=0x28),
            {'is_unknown': True, 'description': 'Zeros on the traffic routes. Not read by the ported code'},
        )


class Nfs6Ps2TrackRoute(DeclarativeCompoundBlock):
    block_description = (
        'A route (TrackRoute, 0x428 bytes and its points; TrackRouteManager::Loader SLUS_203.62 0x1c2900): the AI '
        "racers' routes, numbers 1..49 (AIDriver::GetRouteNumbersToUse 0x130890: 0..49), carrying the driving lines "
        "of the car tiers, and the traffic's routes, 50..59 in the race's direction and 60..69 backwards "
        '(TrafficDriver::GetRouteNumbersToUse 0x18cae8; every track has at least 50, 51, 60 and 61)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        list_node = (
            ArrayBlock(child=IntegerBlock(length=4), length=2),
            {'description': "Written by the game: next and previous in the route manager's list of its type"},
        )
        unk0 = (IntegerBlock(length=2, is_signed=True), {'description': '1 in the files', 'is_unknown': True})
        number = (
            IntegerBlock(length=2, is_signed=True),
            {'description': 'Route number (forward under 60: TrackRouteManager::GetNearestRoutePoint 0x1cb7a0)'},
        )
        route_type = (
            IntegerBlock(length=4),
            {
                'description': "The route manager's list of the route: 0 for routes 1..49, 1 for the traffic routes "
                '50..69 (every route of the 30 tracks)'
            },
        )
        num_points = (
            IntegerBlock(length=4, programmatic_value=CountOf('points')),
            {'usage': 'io,doc', 'description': 'Amount of points'},
        )
        capacity = (
            IntegerBlock(length=4),
            {'description': 'Room for points: = num_points in the files (0x400 for a route the game makes)'},
        )
        flags = (
            IntegerBlock(length=4),
            {
                'description': '1: loaded from the chunk (not deleted by the unloader); 4: skipped by '
                'GetNearestRoutePoint, set by InitTrackRoutes 0x1c3250 (a route a signpost of kind 5 leads to). 1 '
                'in the files (with other high bits in 6 of the 742 routes)'
            },
        )
        unk1 = (IntegerBlock(length=4), {'description': '0 in the files', 'is_unknown': True})
        first_distance = (
            DecimalBlock(length=4),
            {
                'description': 'Written by the game: the range of route distances of the points (SetFirstAndLast '
                '0x1c2600; for a route over the start line the larger of the minimums, the smaller of the '
                'maximums); 0 in the files but in 6 of the 742 routes. A distance d is on the route when first <= d '
                '<= last, or, with first >= last, d >= first or d <= last (TrackRoute::DistanceIsWithinRoute '
                '0x1c2780)'
            },
        )
        last_distance = (DecimalBlock(length=4), {'description': 'Written by the game, as first_distance'})
        driving_lines = (
            ArrayBlock(child=Nfs6Ps2TrackRouteDrivingLine(), length=21),
            {
                'description': 'The driving lines (TrackRouteDrivingLine). The AI picks line car tier (CarTypeInfo '
                '+0xe6, 0..4) x 2 + driving choice type - 1 (types 1..4; DrivingChoice::GetDrivingLine 0x241c20): '
                "lines 0..11 for the AI's choices; the offsets and speeds of a line are in each point "
                '(`line_offsets`, `line_speeds`)'
            },
        )
        bbox_min = (
            Point2D(child=DecimalBlock(length=4)),
            {'description': "Bounding box of the points (TrackRoute::FindClosestPoint 0x1c1b48's first test)"},
        )
        bbox_max = (Point2D(child=DecimalBlock(length=4)), {'description': 'Bounding box of the points'})
        points = (
            ArrayBlock(child=Nfs6Ps2TrackRoutePoint(), length='num_points'),
            {'description': 'Points'},
        )


class Nfs6Ps2TrackRoutes(ChunkBlock):
    block_description = (
        'Routes of the track: lanes and racing lines, used by the AI and to put a car back '
        'on the road (LoaderTrackRoutes SLUS_203.62 0x1c2f18)'
    )

    CHUNK_ID = 0x00034121

    class Fields(ChunkBlock.Fields):
        routes = (
            records_to_chunk_end(Nfs6Ps2TrackRoute()),
            {'description': 'Routes, back to back'},
        )


class Nfs6Ps2Signpost(DeclarativeCompoundBlock):
    block_description = 'A signpost: where a route point leads to another route (Signpost, 12 bytes)'

    class Fields(DeclarativeCompoundBlock.Fields):
        route = (
            IntegerBlock(length=1),
            {'description': 'Number of the route it leads to (Signpost::GetNewRoute 0x1c0ff8)'},
        )
        kind = (
            IntegerBlock(length=1),
            {
                'description': 'Bits 8..15 of the word at +0. Low 3 bits: the kind. The AI racers '
                '(AICarController::SignPostDecision 0x191de0): 2 always taken, 4 taken half the time at random, 5 '
                "never, 0 and 1 by the driver's skill (DifficultyInfo `signpost_choice`), kinds 0, 1 and 4 only after "
                'TrackInfo `chance_signpost_seconds`. The traffic (GuessTargetDestinations 0x1cbb70): 2 a route '
                'change with no branch, 3 a dead end, 0 a branch walked first, others walked last. InitTrackRoutes '
                '0x1c3250 flags the route of a kind 5 signpost with 4. Bit 3 (0x8): the signpost is for the other '
                'direction (the traffic takes it walking backwards only; the AI racers never). Bit 5 (0x20): a turn '
                'the traffic takes (within 75 m it slows down, within 10 m it is put on the new route; 0x18cc78; 2 + '
                '2 on tracks 13, 16, 23, 26, 33, 36, 43, 46, 63, 66). Bit 6 (0x40): the AI racers do not take it, '
                'but for kind 2. Bits 4 and 7 unknown'
            },
        )
        point = (
            IntegerBlock(length=2),
            {'description': 'The route point it leads to (Signpost::GetNewRoutePoint 0x1c1020)'},
        )
        distance = (
            DecimalBlock(length=4),
            {
                'description': 'Written by the game: the route distance of the point (InitTrackRoutes 0x1c3250); 0 '
                'or leftovers in the files'
            },
        )
        speed_after_turn = (
            IntegerBlock(length=4),
            {
                'description': "The AI racers' speed after taking it (AICarController 0x1921f8 / 0x191de0, the "
                'desired speed 0x1932e8): 0 as before; 1 no speed limit for 2.5 s; 2 the signpost is remembered and '
                'the desired speed is the line speed at its new route point'
            },
        )


class Nfs6Ps2Signposts(ChunkBlock):
    block_description = "Signposts of the track's routes (LoaderTrackRoutes SLUS_203.62 0x1c2f18)"

    CHUNK_ID = 0x00034122

    class Fields(ChunkBlock.Fields):
        signposts = (records_to_chunk_end(Nfs6Ps2Signpost(), 12), {'description': 'Signposts'})


def _floats(n: int) -> ArrayBlock:
    return ArrayBlock(child=DecimalBlock(length=4), length=n)


# Car types table: field readers found in SLUS_203.62 (nfs-web decomp/nfs6_ps2/SLUS_203.62.gzf, port-work/car-specs:
# a register taint scan of the whole disassembly from the table pointer 0x330868, GetCarTypeName, Car+0xc, CarState
# (Car+0x40), PhysicsCar+0x4c and CarRenderInfo+8, plus the physics port's struct reads). "Not read" = no load of the
# bytes from any of these. PC names: the PC game's Cars/<car>/car.ini keys of the same value (another physics model,
# values differ)
_NOT_READ = 'not read (no load of these bytes from a car type pointer in SLUS_203.62)'


class Nfs6Ps2CarWheel(DeclarativeCompoundBlock):
    block_description = 'A wheel of a car type (WheelInfo, 0x20 bytes; Wheel::Wheel SLUS_203.62 0x1a3f10)'

    class Fields(DeclarativeCompoundBlock.Fields):
        position = (
            Point3D(child=DecimalBlock(length=4)),
            {
                'description': 'Wheel centre in car coordinates (X forward, Y left, Z up), m: Suspension::Calibrate '
                '0x1a5f88 (rest position = it - centre of gravity), CarState::CalculateWheelMatrices 0x1c0d78, '
                'TwoWheelAckermanSteering::SetSteering 0x1a5d60 (wheelbase = wheels[0].x - wheels[3].x, track = '
                'wheels[0].y - wheels[1].y), CarRenderInfo::CarRenderInfo 0x11e860 (part culling), the car '
                'selector (0x197ce0). PC car.ini WheelBase / FrontTrackWidth / RearTrackWidth'
            },
        )
        radius = (
            DecimalBlock(length=4),
            {
                'description': 'Wheel radius, m (0.299..0.57): Wheel::GetRadius 0x1a5b68, Suspension::'
                'ComputeAuxiliaries 0x1a5fc0, Wheel::GuessGroundForce, CheckForBrakeLock; the AI acceleration tables '
                '(MakeAccelerationTable 0x188df0: wheels 0 and 2) and the grid order (0x185fe8: wheel 2)'
            },
        )
        width = (
            DecimalBlock(length=4),
            {
                'description': 'Tyre width, m (0.175..0.345, rear >= front): half the skid mark width = width x '
                "terrain's skid width factor x max(|cos|, 0.5) / 2 (Wheel::MaybeMakeSkids 0x1a5520). PC car.ini "
                '[tire_front] / [tire_rear] SectionWidth (mm)'
            },
        )
        index = (
            IntegerBlock(length=4),
            {
                'description': 'Index of the wheel: 0 front left, 1 front right, 2 rear right, 3 rear left; < 2 '
                'steering wheels, >= 2 driven wheels (Wheel::SetState 0x1a4170, IsSteeringWheel, IsDriveWheel)'
            },
        )
        geometry_y_offset = (
            DecimalBlock(length=4),
            {
                'description': "Added to the drawn wheel's (and brake's) y, m (CarState::CalculateWheelMatrices "
                "0x1c0d78): -0.07..0.07, towards the car's centre line (left wheels negative), 0 on traffic. PC "
                'vehicle.ini [wheel_front] / [wheel_rear] renderoffset'
            },
        )
        unused = (IntegerBlock(length=4), {'description': f'0 in every car type, {_NOT_READ}'})


class Nfs6Ps2CarTire(DeclarativeCompoundBlock):
    block_description = (
        'Tyre grip of an axle of a car type (TireInfo, 0x20 bytes; read by Wheel '
        "SLUS_203.62 0x1a3f10..). The racing cars' HP versions have a little more grip"
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        max_slip_angle = (
            DecimalBlock(length=4),
            {
                'description': '12 in every car type. Wheel::GetLateralForce 0x1a4d28 picks the lateral force table '
                '(one per 2 degrees of slip angle) by slip angle in degrees x 12 / it / 2; '
                'Wheel::GuessGroundForce 0x1a4930 compares it with the slip angle in radians (the tyre slides above '
                'it: never, an exe quirk)'
            },
        )
        load_scale = (
            DecimalBlock(length=4),
            {
                'description': 'Load scale of the lateral force table: table x = load x 0.8 / it (1; 4 on the BUS; '
                'Wheel::GetLateralForce 0x1a4d28)'
            },
        )
        lateral_scale = (
            DecimalBlock(length=4),
            {
                'description': 'Lateral force = it x 2.5 x table value (1; 2 on the BUS; Wheel::GetLateralForce '
                '0x1a4d28)'
            },
        )
        lateral_grip = (
            DecimalBlock(length=4),
            {
                'description': "Lateral grip (1.4..2): friction circle radius = load x it x terrain's lateral grip "
                'x catch-up x traction boost (Wheel::FinalizeGroundForce 0x1a4ee0). PC car.ini PeakFriction'
            },
        )
        longitudinal_grip = (
            DecimalBlock(length=4),
            {
                'description': "Sliding grip (1.01..1.59): sliding force = load x it x terrain's longitudinal "
                'grip x catch-up x traction boost (Wheel::GuessGroundForce 0x1a4930)'
            },
        )
        unused = (_floats(3), {'description': f'0 in every car type, {_NOT_READ}'})


class Nfs6Ps2CarRigidBody(DeclarativeCompoundBlock):
    block_description = (
        'Mass and inertia of a car type (RigidBodyInfo, 0x50 bytes; RigidBody::RigidBody SLUS_203.62 0x19c9b0)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        mass = (
            DecimalBlock(length=4),
            {
                'description': 'Mass, tonnes (1.5 Corvette, 0.71 Elise, 3.5 bus; RigidBody::CalculateInertiaTensor '
                '0x19cc58, Car::AverageAir 0x135b30, the AI acceleration tables MakeAccelerationTable 0x188df0, the '
                'grid order 0x185fe8). A pursuit cop of the tCop subclass built at 0x22db20 gets the mass of its '
                'difficulty (table 0x31c5b8) written over it in memory, its inertia tensor scaled the same. PC '
                'car.ini Mass (kg)'
            },
        )
        dimensions = (
            Point3D(child=DecimalBlock(length=4)),
            {
                'description': 'Length, width and height of the body, m (Corvette 4.6, 1.9, 1.2): the inertia tensor '
                'of every car type is made of them (the box formula, yaw doubled); not read by the physics. The '
                "drive camera frames the look-back target by its height (0x15c880), the cops' formations space "
                'their cars by length and width x 1.1 (tCopManager::CalculateCopCarDimensions 0x2276a0). PC car.ini '
                'VehicleHeight'
            },
        )
        inertia_tensor = (
            _floats(16),
            {
                'description': 'Inertia tensor, 4x4 row by row, t m^2, in car coordinates (X forward, Y left, Z up), '
                'inverted into the body by RigidBody::CalculateInertiaTensor 0x19cc58. Diagonal in every car type: '
                'mass / 12 x (width^2 + height^2), mass / 12 x (length^2 + height^2), 2 x mass / 12 x (length^2 + '
                'width^2), 1'
            },
        )


class Nfs6Ps2CarSuspension(DeclarativeCompoundBlock):
    block_description = (
        'Suspension of an axle of a car type (SuspensionInfo, 0x20 bytes; '
        'Suspension::ComputeAuxiliaries SLUS_203.62 0x1a5fc0). The force: static load + height x stiffness x '
        '(1 + progression x max(height, 0)) + velocity x damping + sway bar stiffness x (height - the other '
        "wheel's height), 0 when negative; heights in m, forces in the game's own scale"
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        progression = (
            DecimalBlock(length=4),
            {'description': 'Spring progression (1..6.5; Suspension::GetProgression 0x1a6558)'},
        )
        stiffness = (
            DecimalBlock(length=4),
            {'description': 'Spring rate (24..100; Suspension::GetStiffness 0x1a6548)'},
        )
        bump_damping = (
            DecimalBlock(length=4),
            {'description': 'Damping while compressing (4.2..6.4; Suspension::GetDamping 0x1a6518)'},
        )
        rebound_damping = (
            DecimalBlock(length=4),
            {'description': 'Damping while extending (4..6; Suspension::GetDamping 0x1a6518)'},
        )
        sway_bar_stiffness = (
            DecimalBlock(length=4),
            {
                'description': "Force per metre of height difference to the axle's other wheel (0..85; "
                'Suspension::GetSwayBarStiffness 0x1a6508). PC car.ini FrontRollStiffness / RearRollStiffness'
            },
        )
        max_height = (
            DecimalBlock(length=4),
            {
                'description': 'Bump stop, m (0.11..0.15): the height is clamped to it, the excess is the overflow '
                '(Suspension::IsBottomedOut 0x1a6600: height == it)'
            },
        )
        min_height = (
            DecimalBlock(length=4),
            {
                'description': 'Full droop, m (-0.15..-0.1): a ground below it leaves the wheel in the air '
                '(Suspension::ComputeAuxiliaries 0x1a5fc0)'
            },
        )
        compression_hack = (
            DecimalBlock(length=4),
            {
                'description': 'The drawn wheel compresses at most this far, m (0.04..0.15): offset = min(0, it - '
                'height) (Suspension::GetCompressionHackOffset 0x1a6570, PhysicsCar::UpdateCar 0x139188)'
            },
        )


class Nfs6Ps2CarDriveTrain(DeclarativeCompoundBlock):
    block_description = (
        'Clutch, differentials and gearbox of a car type (DriveTrainInfo, 0x40 bytes; '
        'DriveTrain::DriveTrain SLUS_203.62 0x18ae70). The automatic gearbox shifts up at the optimum of '
        'CalculateShiftPoints 0x18ac38 x 0.95 (0x3308ac): from (idle + max rpm) / 2 in 50 rpm steps the first '
        'rpm where the next gear gives more wheel torque (torque(rpm x next / this) x next / this > torque(rpm)), '
        'else max rpm - 200; down at 0.95 (0x3308b0) x the shift up rpm of the gear below, in this gear'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        shift_up_fraction = (
            DecimalBlock(length=4),
            {
                'description': 'Automatic shift up at idle + it x (redline - idle) rpm, only when the global '
                'UseOptimalShiftPoints (0x3308b4) is 0: it is 1, the computed optimum is used (CalculateShiftPoints '
                '0x18ac38). 0.8 in every car type. PC car.ini GearShiftPointCoefficient'
            },
        )
        unused_4 = (
            DecimalBlock(length=4),
            {'description': f'500 in every car type, {_NOT_READ}: no reader of DriveTrainInfo + 4'},
        )
        front_final_drive = (
            DecimalBlock(length=4),
            {
                'description': 'Front differential ratio: clutch side angular velocity = wheel angular velocity x it '
                'x gear ratio (DriveTrain::GetDifferentialAngularVelocity 0x18b008, ApplyClutchTorque 0x18b6c8)'
            },
        )
        rear_final_drive = (
            DecimalBlock(length=4),
            {
                'description': 'Rear differential ratio, as the front one (the same in rear wheel drive cars). PC '
                'car.ini FinalGearRatio'
            },
        )
        rear_torque_split = (
            DecimalBlock(length=4),
            {
                'description': 'Share of the clutch torque sent to the rear axle: 1 rear wheel drive, 0.6 the four '
                'wheel drive cars (911TURBO, DIABLO, MURCIELAGO, LAMBOCOP); rear wheels driven when >= 0.001, front '
                'ones when <= 0.999 (DriveTrain::RearWheelDrive 0x18c080, FrontWheelDrive 0x18c0a8). PC car.ini '
                'FrontDriveRatio = 1 - it'
            },
        )
        clutch_stiffness = (
            DecimalBlock(length=4),
            {
                'description': 'Clutch torque per rad/s of slip while the clutch engages or disengages '
                '(0.032..0.055; DriveTrain::GuessClutchTorque 0x18b948)'
            },
        )
        num_gears = (
            IntegerBlock(length=4),
            {
                'description': 'Number of forward gears (4 CROWNVIC, 5 or 6): the top gear is num_gears + 1 '
                '(DriveTrain::GetTopGear 0x18c0d0; the manual shift up stops there, JoyHandler_ShiftUp 0x13be88). '
                'PC car.ini NumberOfGears = it + 2 (reverse and neutral counted)'
            },
        )
        clutch_rate = (
            DecimalBlock(length=4),
            {
                'description': "Speed of the clutch: d(clutch)/dt = it x the clutch state's rate (-3, 0, 1.5, 0 at "
                '0x310050): opens in 1/12 s, closes in 1/6 s (DriveTrain::GetDerivative 0x18b698). 4 in every car type'
            },
        )
        gear_ratios = (
            _floats(8),
            {
                'description': 'Gear ratios: [0] reverse (negative), [1] neutral (0), [2] first .. [num_gears + 1] '
                'top gear, 0 after it. PC car.ini GearRatios_0..7'
            },
        )


class Nfs6Ps2CarEngine(DeclarativeCompoundBlock):
    block_description = (
        'Engine of a car type (EngineInfo, 0x40 bytes; Engine::Engine SLUS_203.62 0x18a7e8). '
        'The curves are tables over evenly spaced rpm from idle_rpm to max_rpm, linear between the points '
        '(Table::GetValue 0x18f838). Torques in the units of the tonne mass: kN m (the Corvette peaks at 0.62, '
        "the PC car.ini's torqueCurve at 549 N m). The HP version of a car differs in its torque curve only; "
        'the engine adds 5 % (0x3308a4) for is_hp'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        idle_rpm = (
            DecimalBlock(length=4),
            {
                'description': "Idle rpm (850..1000): the engine's lower limit (Engine::ComputeAuxiliaries 0x18a988, "
                'GetIdleRPM 0x18c2b0). PC car.ini MinRPM'
            },
        )
        redline_rpm = (
            DecimalBlock(length=4),
            {
                'description': 'Redline rpm (6000..8500; Engine::GetRedLineRPM 0x18c2a0): the automatic shift '
                'points with UseOptimalShiftPoints 0 (CalculateShiftPoints 0x18ac38), the redline mark of the HUD '
                "tachometer (0x17f040: floor(it / 500) x 500) and the engine sound's shift pitch "
                '(PlayerEngineSound::UpdateToRedLineRPM 0x210880). PC car.ini RedLine'
            },
        )
        max_rpm = (
            DecimalBlock(length=4),
            {
                'description': 'Maximum rpm (6600..9300): the upper limit; from max_rpm - 100 the torque is -15 times '
                "the curve's (rev limiter; Engine::GetTorque 0x18aa28, GetMaxRPM 0x18c290); the end of the HUD "
                'tachometer (0x17f040) and of the engine sound (PlayerEngineSound::Update 0x211390)'
            },
        )
        inertia = (
            DecimalBlock(length=4),
            {
                'description': 'Moment of inertia of the engine: d(angular velocity)/dt = torque / it '
                '(0.00025..0.000565; Engine::GetDerivative 0x18a9d8)'
            },
        )
        torque_curve = (
            _floats(9),
            {
                'description': 'Full throttle torque at 9 rpm points, idle_rpm..max_rpm (Engine::GetTorque 0x18aa28); '
                'its highest point x first gear x rear final drive / rear wheel radius / mass orders the grid '
                '(0x185fe8). PC car.ini torqueCurve_n (N m, other rpm points)'
            },
        )
        friction_curve = (
            _floats(3),
            {
                'description': 'Engine braking torque at 3 rpm points, idle_rpm..max_rpm: total torque -= it x (1 - '
                'throttle) (Engine::GetTotalEngineTorque 0x18aab0)'
            },
        )


class Nfs6Ps2CarAero(DeclarativeCompoundBlock):
    block_description = (
        'Aerodynamics of a car type (AeroInfo, 0x10 bytes; Aerodynamics::ResolveForces SLUS_203.62 0x1add70)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        drag = (
            DecimalBlock(length=4),
            {
                'description': 'Drag coefficient (0.00022..0.0006): drag force (kN) = -v x |v| x it x (2 - throttle), '
                'scaled by the catch-up boost and the draft. PC car.ini AeroDragCoefficient (a Cd)'
            },
        )
        front_downforce = (
            DecimalBlock(length=4),
            {
                'description': 'Front downforce, kN per m/s (0.0685..0.21: 7..21 kg-force per m/s, as the PC '
                "car.ini's AeroFrontDownforceCoefficient, 5..13): linear in the speed, not its square. Pushes the "
                'car down at (1, 0, 0) in car coordinates (Aerodynamics::ResolveForces 0x1add70): it x |v| x d^4 '
                "x u, d = max(0, the direction of travel . the car's forward axis) (none sliding sideways or "
                "backwards), u = 1 with half the wheels or more on the ground, else max(0, the car's up axis z); "
                'no wheel on the ground: 0.4 x |v| x d^4 x u x (front + rear) instead. |v| is divided by the '
                'catch-up boost (PhysicsCar::SetBoost 0x139490, 1 without it). '
                'Aerodynamics::GetDownforceAtSpeed 0x1adfb8: max(0, speed) x (front + rear); Car::AverageAir adds '
                '(front + rear) x 0.3 x speed / mass downwards in the air'
            },
        )
        rear_downforce = (
            DecimalBlock(length=4),
            {
                'description': 'Rear downforce, kN per m/s (0.0805..0.25: 8..25 kg-force per m/s; PC car.ini '
                'AeroRearDownforceCoefficient 5..15), like `front_downforce` at (-1, 0, 0) in car coordinates; '
                'no wheel on the ground: 0.41 x |v| x d^4 x u x (front + rear)'
            },
        )
        downforce_factor = (
            DecimalBlock(length=4),
            {
                'description': "Share of the downforce in the suspensions' static load: weight + it x "
                'Aerodynamics::GetDownforceAtSpeed (0..0.7; PhysicsCar::Calibrate 0x1375f0)'
            },
        )


class Nfs6Ps2CarControls(DeclarativeCompoundBlock):
    block_description = (
        'Steering, brakes and limits of a car type (ControlInfo, 0x30 bytes; Wheel::Wheel '
        'SLUS_203.62 0x1a3f10, PhysicsCar::PhysicsCar 0x137100, PhysicsCar::Move, RealDriver::DoSteering '
        '0x13b630)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        steering_scale = (
            DecimalBlock(length=4),
            {
                'description': 'Front wheel angle = steering degrees x it (0.8 Elise, Opel, Vauxhall; 1 most cars; '
                '1.1..1.25 sports cars; 1.5 bus; RealDriver::DoSteering 0x13b630). The steering degrees at full lock '
                'come from tables over the forward speed 0..160 m/s: pad 45, 13, 8, 5.5, 4.2, 3.6, 3.1, 2.9.. '
                '(0x2f0770), wheel 45, 15, 11, 9, 8, 7, 6.. (0x2f0748)'
            },
        )
        brake_torque = (
            DecimalBlock(length=4),
            {
                'description': 'Wheel brake torque = 4 x brake pedal x it (0.98..1.36; Wheel::CheckForBrakeLock '
                '0x1a4778, GuessGroundForce); per wheel x brake_balance (front) / x 0.6 (rear, 0x2f0500)'
            },
        )
        handbrake_torque = (
            DecimalBlock(length=4),
            {
                'description': 'Hand brake torque of the rear wheels = 10 x hand brake x it (0.26..0.8; '
                'Wheel::CheckForBrakeLock 0x1a4778)'
            },
        )
        brake_balance = (
            DecimalBlock(length=4),
            {
                'description': 'Brake balance (0.5..0.65; PhysicsCar::GetBrakeSettings): front brake factor x it, '
                'rear x (1 - it)'
            },
        )
        yaw_boost = (
            DecimalBlock(length=4),
            {'description': '4th argument of YawFrictionBoost in PhysicsCar::Move (0 in every car type)'},
        )
        yaw_boost_ebrake = (
            DecimalBlock(length=4),
            {'description': '5th argument of YawFrictionBoost in PhysicsCar::Move (2.5 in every car type)'},
        )
        max_moment_z = (
            DecimalBlock(length=4),
            {
                'description': "The rigid body's maximum yaw moment in driving style 0 (PhysicsCar::Move; 17 in "
                'every car type)'
            },
        )
        max_moment_z_sim = (
            DecimalBlock(length=4),
            {
                'description': "The rigid body's maximum yaw moment in driving style 1 (PhysicsCar::Move; 0 in every "
                'car type: 20 while counter-steering with |yaw| > 0.1, else 0)'
            },
        )
        speed_limiter = (
            DecimalBlock(length=4),
            {
                'description': "Top speed, mph: the rigid body's speed limiter (PhysicsCar::PhysicsCar 0x137100, "
                'RigidBody::GetDerivative 0x19d4d0): limit = (it x catch-up + 1.9) x 1.03 with is_hp, x 0.9 .. 1.1 '
                "up / down slopes; above it a forward force brakes. The cars' real ones (McLaren F1 240, Elise 125, "
                'Corvette 173), cops 150 (CROWNVIC)..211.15, 0 (none) on traffic. PC carracer.ini SpeedGovernor '
                '(m/s) x 2.237'
            },
        )
        unused = (_floats(3), {'description': f'0 in every car type, {_NOT_READ}: the end of ControlInfo'})


class Nfs6Ps2CarEngineSound(DeclarativeCompoundBlock):
    block_description = (
        'Engine sound of a car type (0x90 bytes; the player engine: PlayerEngineSound, its '
        'sample loader SLUS_203.62 0x20ffc0, UpdateEngine 0x210bf8; the AI engines: AIEngineSound). Zeros on '
        'traffic. The player engine plays 12 samples <sample_prefix><suffix>: load (throttle) engine lelo lemd '
        'lehi, load exhaust lxlo lxmd lxhi, coast engine ceid cemd cehi, coast exhaust cxid cxmd cxhi (0x3318f0), '
        'each at pitch (octaves) = (pitch_offset + sample_pitches[n] + (rpm position 0..127 - 64) x rpm_pitch / '
        '64) / 1200, rpm position = 127 x min(sound rpm / max_rpm, 1)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        region = (
            UTF8Block(length=32),
            {
                'description': 'Sound bank region of the engine samples, e.g. "NewECam": opened by the sample loader '
                "(0x20ffc0, bSound::Region), loaded with the race (0x1ae798: the human players' car types, names of "
                'up to 0x24 bytes)'
            },
        )
        unused_20 = (DecimalBlock(length=4), {'description': f'0.7..1.1 (0 on traffic), {_NOT_READ}'})
        ai_sample = (
            IntegerBlock(length=2),
            {
                'description': 'Engine sample of the AI cars of this type: "AIEngine<n>" (AIEngineSound::'
                'GetEngineSampleName 0x211a90; traffic always AIEngine0); 0..3'
            },
        )
        sample_prefix = (
            UTF8Block(length=8),
            {
                'description': 'Prefix of the player engine\'s sample names, e.g. "Cam" (0x20ffc0: bStrCat with a suffix)'
            },
        )
        rpm_offset = (
            IntegerBlock(length=2),
            {
                'description': 'Subtracted from the engine rpm the sound plays, rpm (0..250; PlayerEngineSound::Update '
                '0x211390: smoothed rpm - it)'
            },
        )
        exhaust_mix = (
            ArrayBlock(child=IntegerBlock(length=1, is_signed=True), length=4),
            {
                'description': 'Exhaust / engine balance by camera view (0..127): the exhaust samples play at volume '
                'table[it], the engine ones at table[127 - it] (table 0x31bc80); PlayerEngineSound::Set 0x2116d8 '
                'takes entry n for view n (-1: from the angle between the camera and the car instead)'
            },
        )
        rpm_pitch = (
            IntegerBlock(length=2, is_signed=True),
            {
                'description': 'Pitch change over the rpm range, cents (1200 an octave), half of it below the middle '
                'rpm and half above (1300..1850; UpdateEngine 0x210bf8)'
            },
        )
        pitch_offset = (
            IntegerBlock(length=2, is_signed=True),
            {'description': 'Pitch of every sample, cents (-200..125; UpdateEngine 0x210bf8)'},
        )
        sample_pitches = (
            ArrayBlock(child=IntegerBlock(length=2, is_signed=True), length=12),
            {'description': 'Pitch of each sample (lelo .. cxhi), cents, added to pitch_offset'},
        )
        sample_volumes = (
            _floats(12),
            {
                'description': "Volume of each sample (lelo .. cxhi), times the sample's rpm volume curve "
                '(sound/engine.ctb) and the throttle (x 1.3 in audio mode 0; UpdateEngine 0x210bf8)'
            },
        )
        redline_offset = (
            IntegerBlock(length=2, is_signed=True),
            {
                'description': 'rpm: from 2nd gear on the sound rpm is scaled so that the shift up rpm sounds as '
                'redline_rpm + it, capped at max_rpm x the same factor (PlayerEngineSound::UpdateToRedLineRPM '
                '0x210880)'
            },
        )
        top_gear_offset = (
            IntegerBlock(length=2, is_signed=True),
            {'description': 'rpm added to the sound rpm in the top gear (UpdateToRedLineRPM 0x210880)'},
        )
        unused = (BytesBlock(length=12), {'description': f'Zeros in every car type, {_NOT_READ}'})


class Nfs6Ps2CarCameraView(DeclarativeCompoundBlock):
    block_description = (
        'A camera view (POV, 0x20 bytes) of the drive camera (DriveCameraMover::GetPOV '
        'SLUS_203.62 0x15c528, its update 0x15c880): the eye at (distance, side, -height) from the car before '
        'the turn by pitch'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        type = (
            EnumByteBlock(enum_names=[(0, 'bumper'), (1, 'in_car'), (2, 'chase')]),
            {
                'description': '0 bumper (field of view 0x4000), 1 in car (the dashboard model and its overlay, '
                'Player::IsCameraPOVInCar 0x178808), 2 chase (0x32dc, follows the car with lag, lifted over it; '
                'DriveCameraMover::OutsidePOV 0x15c7a0); HUD by type: Player::GetGaugeMode 0x1795f8'
            },
        )
        type_padding = (BytesBlock(length=3), {'description': 'High bytes of the 32-bit type, zeros'})
        distance = (
            DecimalBlock(length=4),
            {'description': 'Distance behind the car, m (negative: ahead; bumper -0.716, chase 4.7..11.26)'},
        )
        height = (DecimalBlock(length=4), {'description': 'Height above the car, m'})
        side = (DecimalBlock(length=4), {'description': "Sideways offset, m (the Spider's in-car view -0.44)"})
        pitch = (
            IntegerAngleBlock(full_turn=0x10000, length=2, is_signed=True),
            {'description': 'Pitch of the view, 16-bit angle (0x10000 a turn)'},
        )
        raised_pitch = (
            IntegerAngleBlock(full_turn=0x10000, length=2, is_signed=True),
            {'description': 'Chase view: the pitch once the camera is lifted over the car (the blend of the two)'},
        )
        unused = (BytesBlock(length=12), {'description': f'Zeros, {_NOT_READ} (GetPOV callers read +0..+0x13)'})


class Nfs6Ps2CarCamera(DeclarativeCompoundBlock):
    block_description = (
        'Camera views of a car type (CameraInfo, 0x110 bytes; DriveCameraMover::'
        'DriveCameraMover SLUS_203.62 0x15c258, GetPOV 0x15c528). A car type without views (num_views or '
        "num_split_screen_views 0: traffic) is driven with car type 0's"
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        num_views = (IntegerBlock(length=4), {'description': 'Number of views (3; 4 with the in-car view)'})
        num_split_screen_views = (
            IntegerBlock(length=4),
            {'description': 'Number of views in the two player split screen (view mode 3, eUpdateViewMode 0x107ce0)'},
        )
        unused = (BytesBlock(length=8), {'description': f'Zeros, {_NOT_READ}'})
        views = (ArrayBlock(child=Nfs6Ps2CarCameraView(), length=4), {'description': 'Views, the camera key cycles'})
        split_screen_views = (
            ArrayBlock(child=Nfs6Ps2CarCameraView(), length=4),
            {'description': 'Views of the split screen'},
        )


def _point16() -> Point2D:
    return Point2D(child=IntegerBlock(length=2, is_signed=True))


class Nfs6Ps2CarGauges(DeclarativeCompoundBlock):
    block_description = (
        'HUD gauges of a car type (0x50 bytes; set up at SLUS_203.62 0x1796b0, needles '
        'turned at 0x17f040, the dashboard model 0x123570). Angles in degrees, positions in HUD pixels from '
        'the top left of the gauge texture 3RDPERSON_<tach_scale_rpm>. Zeros on traffic'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        own_overlay = (
            IntegerBlock(length=4),
            {
                'description': "1: the car's own gauge overlay OVERLAY_<name> (name without COP / HP) and no "
                'tachometer texture; 0: OVERLAY_GENERIC and <name>_TACH (ChooseLoadableTextures 0x1ee3c0)'
            },
        )
        tach_min_angle = (
            DecimalBlock(length=4),
            {'description': 'Tachometer needle at 0 rpm, degrees (0x17f040; without HUD flag 0x20: 45)'},
        )
        tach_max_angle = (
            DecimalBlock(length=4),
            {'description': 'Tachometer needle at max_rpm, degrees (without HUD flag 0x20: 215)'},
        )
        unused_c = (DecimalBlock(length=4), {'description': f'0 in every car type, {_NOT_READ}'})
        tach_scale_rpm = (
            DecimalBlock(length=4),
            {'description': 'The gauge texture is 3RDPERSON_<it> (6000..10000; ChooseLoadableTextures 0x1ee3c0)'},
        )
        tach_center = (_point16(), {'description': 'Centre of the tachometer needle (0x1796b0)'})
        mph_min_angle = (DecimalBlock(length=4), {'description': 'Speedometer needle at mph_min, degrees'})
        mph_max_angle = (DecimalBlock(length=4), {'description': 'Speedometer needle at mph_max, degrees'})
        kmh_min_angle = (DecimalBlock(length=4), {'description': 'Speedometer needle at kmh_min (km/h units)'})
        kmh_max_angle = (DecimalBlock(length=4), {'description': 'Speedometer needle at kmh_max (km/h units)'})
        mph_min = (DecimalBlock(length=4), {'description': 'Speedometer scale start, mph (also the dashboard model)'})
        mph_max = (
            DecimalBlock(length=4),
            {'description': 'Speedometer scale end, mph (also the dashboard model, CarRenderInfo::RenderDashboard)'},
        )
        kmh_min = (DecimalBlock(length=4), {'description': 'Speedometer scale start, km/h'})
        kmh_max = (DecimalBlock(length=4), {'description': 'Speedometer scale end, km/h'})
        speedo_center = (_point16(), {'description': 'Centre of the speedometer needle (0x1796b0)'})
        readout_position = (
            _point16(),
            {'description': 'Top left of the digital readouts (gear, speed; fixed offsets from it)'},
        )
        overlay_position = (
            _point16(),
            {'description': 'Top left of the overlay (30 px higher with own_overlay)'},
        )
        unused = (BytesBlock(length=12), {'description': f'Zeros, {_NOT_READ}'})


class Nfs6Ps2CarTypeInfo(DeclarativeCompoundBlock):
    block_description = (
        'Car type: names, model files, wheels, physics, engine sound, camera views, HUD '
        "gauges and front end values (CarTypeInfo, 0x560 bytes, the game's car types table, indexed by car "
        'type: SLUS_203.62 0x11e860, 0x188790; used in place by the physics, PhysicsCar::PhysicsCar 0x137100)'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        name = (
            UTF8Block(length=32),
            {
                'description': 'Car type name, e.g. "CORVETTEHP" (the HP version of a car; GetCarTypeName 0x188168, '
                'THUMBNAIL_<name> of the car selector)'
            },
        )
        model_name = (
            UTF8Block(length=32),
            {
                'description': 'Car model name: folder of the model and prefix of its texture names, e.g. "CORVETTE"; '
                'its collision hull is the polyhedron "<model name>_CV" (CarCollisionBody::CarCollisionBody 0x1d7e48)'
            },
        )
        geometry_path = (
            UTF8Block(length=32),
            {
                'description': 'Model file, e.g. "CARS\\CORVETTE\\GEOMETRY.BIN"; empty: the car type is left out '
                '(LoaderCarInfo 0x187f98 empties the ones not in its list on a demo disc)'
            },
        )
        compressed_geometry_path = (
            UTF8Block(length=32),
            {'description': 'Compressed model file, e.g. "CARS\\CORVETTE\\GEOMETRY.LZC" (CarLoader::Load 0x1b0560)'},
        )
        dashboard_geometry_path = (
            UTF8Block(length=32),
            {
                'description': 'Dashboard model of the in-car view, e.g. "CARS\\SPIDER\\DASHGEOM.BIN" (SPIDER, F50, '
                'BARCHETTA); not empty: the ride has a dashboard (FrontendPlayerInfo::BuildRideInfo 0x1879b8)'
            },
        )
        compressed_dashboard_geometry_path = (
            UTF8Block(length=32),
            {'description': 'Compressed dashboard model (CarLoader::Load / IsLoaded / Unload 0x1b0560..)'},
        )
        manufacturer = (
            UTF8Block(length=16),
            {
                'description': 'Make shown in the front end, e.g. "CHEVROLET" (CarTypeInfo::GetManufacturerName '
                '0x187ef8 passes it to GetTranslatedString)'
            },
        )
        unused_vector = (
            _floats(4),
            {
                'description': f'A point (x, 0, z, 1) on six car types (McLaren 1.28, 0, 0.32; Carrera GT 0.8; M5, Z8, '
                f'Spider 0.32), zeros on the others; {_NOT_READ}'
            },
        )
        unused_float = (
            DecimalBlock(length=4),
            {'description': f'1.92 McLaren, 2.16 Carrera GT, 2 M5 / Z8 / Spider, 0 the others; {_NOT_READ}'},
        )
        is_hp = (
            IntegerBlock(length=1),
            {
                'description': '1 for the HP versions of the cars (CORVETTEHP...), 0 otherwise: != 0 sets is_hp of '
                'the rigid body (speed limiter x 1.03) and of the engine (5 % more torque) (PhysicsCar::PhysicsCar '
                '0x137100); the car list and logos (CarListSort 0x194728, CarSelector::CalculateCarLogoTexture '
                '0x198098), the unlock speech (UnlockCarSpeech 0x207488)'
            },
        )
        num_skins = (
            IntegerBlock(length=1, is_signed=True),
            {
                'description': 'Number of paints in skins (1..8; CarTypeInfo::GetNumAvailableSkins 0x1884b8, '
                'GetAvailableSkin 0x1884d8, GetRandomSkin 0x188460); a police car has 1 (paint 2 in the Be a Cop '
                'mode, else 1) whatever this says'
            },
        )
        car_class = (
            IntegerBlock(length=1, is_signed=True),
            {
                'description': 'Performance class 0..4, shown + 1 in the car selector (0x1978c8; 0 McLaren, CLK, '
                'Lamborghini cop; 1 Corvette, F50, Diablo, 911; 2 Mustang, Z8, Vanquish; 3 M5, Jaguar, Holden; 4 '
                'Elise, TS50, Crown Vic and traffic): FrontendPlayerInfo::GetSelectedCarClass 0x187970, the car list '
                'order (CarListSort 0x194728), random rides of a class (GenerateRandomRideInfo 0x188218), the racing '
                'line (DrivingChoice::GetDrivingLine 0x241c20: 2 x it + choice - 1; RealController::'
                'PlayerDriveLineNumber 0x23a638), the lap time tables (Race::Init 0x147960), the records per class '
                '(BestLapTimes 0x1ddc10, HighScoreTable::MaybeRecordHighScore 0x186af0, LapRecordSpeech). PC '
                'cars.ini class (1..5, other values)'
            },
        )
        open_top = (
            IntegerBlock(length=1),
            {
                'description': '1 for the cars with the driver in view (CARRERAGT, BMWZ8, SPIDER, VAUXHALL): the '
                'driver model is drawn from further away (CarModel_Draw 0x120ef8: size threshold 50 instead of 75, '
                '100 in split screen); 0 leaves out some driver animations in split screen '
                '(IsThisAnimationBlackballed 0x1a8f78)'
            },
        )
        unused_e8 = (BytesBlock(length=8), {'description': f'Zeros in every car type, {_NOT_READ}'})
        driver_position = (
            Point3D(child=DecimalBlock(length=4)),
            {
                'description': 'Position of the driver model in model coordinates (X forward, Y left, Z up), m: '
                'y > 0 left hand drive, < 0 right hand drive (TS50, HOLDEN), 0 the central seat of the McLaren '
                '(CarModel_Draw 0x120ef8, the NIS animations 0x1b2840 / NisManager::SetupForRendering 0x1b13f0)'
            },
        )
        driver_position_w = (DecimalBlock(length=4), {'description': 'W of driver_position, 1 (0 on traffic)'})
        unused_vector_100 = (
            _floats(4),
            {
                'description': '(0.503, 0, 0.605, 0) or (0.616, 0.25, 0.59, 0) on the racing cars, zeros on traffic; '
                f'{_NOT_READ}'
            },
        )
        center_of_gravity = (
            Point3D(child=DecimalBlock(length=4)),
            {
                'description': "Centre of gravity in the model's coordinates (X forward, Y left, Z up), e.g. "
                'CORVETTE (0.24, 0, 0.3), BUS (1, 0, 1.5): RigidBody::Calibrate 0x19cc40; the model is drawn at the '
                'position - it (CarState::CalculateGeometryPosition 0x1c0f40); the collision hull is moved by -it '
                'once (PipelinePolyhedron::MoveCenterOfGravity 0x2190e0). PC car.ini HeightOfGravity'
            },
        )
        center_of_gravity_w = (
            DecimalBlock(length=4),
            {
                'description': 'W of the centre of gravity vector, 1 in every car type (Car::PutFlatOnTrack subtracts '
                'all 4 lanes)'
            },
        )
        wheels = (
            ArrayBlock(child=Nfs6Ps2CarWheel(), length=4),
            {'description': 'Wheels: front left, front right, rear right, rear left'},
        )
        tires = (ArrayBlock(child=Nfs6Ps2CarTire(), length=2), {'description': 'Tyres: front, rear'})
        rigid_body = (Nfs6Ps2CarRigidBody(), {'description': 'Mass and inertia'})
        suspensions = (ArrayBlock(child=Nfs6Ps2CarSuspension(), length=2), {'description': 'Suspensions: front, rear'})
        drive_train = (Nfs6Ps2CarDriveTrain(), {'description': 'Clutch, differentials and gears'})
        engine = (Nfs6Ps2CarEngine(), {'description': 'Engine'})
        aero = (Nfs6Ps2CarAero(), {'description': 'Aerodynamics'})
        controls = (Nfs6Ps2CarControls(), {'description': 'Steering, brakes and speed limiter'})
        engine_sound = (Nfs6Ps2CarEngineSound(), {'description': 'Engine sound'})
        camera = (Nfs6Ps2CarCamera(), {'description': 'Camera views'})
        gauges = (Nfs6Ps2CarGauges(), {'description': 'HUD gauges'})
        traffic_weights = (
            _floats(5),
            {
                'description': 'Weight of the car type by location (RaceParameters::GetLocationIndex 0..4) when a '
                'random car of its usage type is picked (traffic, the racers of a quick race: '
                'GenerateRandomRideInfo 0x188218); 0: never there. 1 on every racer'
            },
        )
        car_type = (
            IntegerBlock(length=4),
            {
                'description': 'Its own index in the table (GenerateRandomRideInfo 0x188218 hands it out; '
                'CarModel_Draw 0x120ef8 and CarRenderInfo::RenderDashboard 0x123570 test it for the SPIDER, F50 and '
                'BARCHETTA dashboards, the cops CopDriver::CopDriver / CopMover::ResetMaxThrottleAccel, '
                'HighScoreTable::MaybeRecordHighScore)'
            },
        )
        usage_type = (
            IntegerBlock(length=4),
            {
                'description': 'CarUsageType: 0 racer, 1 police (siren on the horn, nitro in Be a Cop, one paint), '
                '2 traffic (no car damage: Car::Car 0x130a48; the 3-variant model parts A B C, CarRenderInfo '
                '0x11e860); GenerateRandomRideInfo 0x188218, GetNumCarsAvailable 0x24b348'
            },
        )
        default_status = (
            IntegerBlock(length=4),
            {
                'description': 'eCarStatus of the car in the car selector until it is unlocked (an event, points or '
                'task reward: IsCarUnlocked 0x24b208): 0 available, 1 locked, 3 not offered (traffic), 4 locked with '
                'its stats hidden (the HP versions); the unlock-all cheat keeps 3 only (0x183af8, '
                'FrontendPlayerInfo::SetCarAvailability 0x1878e0, GetNumCarsUnlocked 0x24b2a0)'
            },
        )
        cop_default_status = (
            IntegerBlock(length=4),
            {
                'description': 'eCarStatus in the Be a Cop mode (game type 7) until unlocked: 0 available, 1 locked, '
                '3 the racers and traffic (0x183af8, GetNumCopCarsUnlocked 0x24b380)'
            },
        )
        skins = (
            ArrayBlock(child=IntegerBlock(length=1), length=16),
            {
                'description': 'Paint numbers (n of <model>_SKIN<n> and of the paints table) in the order the car '
                'selector offers them; the first num_skins are used (GetAvailableSkin 0x1884d8: entry i % num_skins)'
            },
        )
        default_skin = (
            IntegerBlock(length=4),
            {'description': 'Paint shown first in the car selector (VisibleCar::VisibleCar 0x194250)'},
        )
        language_info = (
            IntegerBlock(length=4),
            {
                'description': "Run time pointer, 0 in the file: InitCarInfo 0x188d08 sets it to the car type's names "
                'and specs text ids (FindCarLanguageInfo 0x187e80, table 0x30d578 of the executable: 0-60, BHP, full '
                'and short name), read by CarTypeInfo::GetFullName / GetShortName / GetCarSpec0To60 / GetCarSpecBHP'
            },
        )
        unused_55c = (IntegerBlock(length=4), {'description': f'0 in every car type, {_NOT_READ}'})


class Nfs6Ps2CarTypeInfos(ChunkBlock):
    block_description = (
        'Car types table (GLOBAL/GLOBALB.LZC chunk 0x34600, 64 car types; LoaderCarInfo '
        'SLUS_203.62 0x187f98 keeps a pointer to it at 0x330868, the game uses it in place)'
    )

    CHUNK_ID = 0x00034600
    ALIGNMENT = 0x10

    class Fields(ChunkBlock.Fields):
        car_types = (
            records_to_chunk_end(Nfs6Ps2CarTypeInfo(), 0x560),
            {'description': 'Car types'},
        )


class Nfs6Ps2CarSkin(DeclarativeCompoundBlock):
    block_description = (
        'A paint of a car type (0x40 bytes; GetSkinInfo SLUS_203.62 0x188180 finds it by car '
        'type and paint number, else the first one; CarRenderInfo::CarRenderInfo 0x11e860 takes its lighting '
        'material for the meshes\' material "CARSKIN")'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        car_type_index = (IntegerBlock(length=4), {'description': 'Index of the car type in the car types table'})
        skin_number = (IntegerBlock(length=4), {'description': 'Paint number n of the textures <model>_SKIN<n>'})
        name = (UTF8Block(length=32), {'description': 'Paint name, e.g. "Guards Red"'})
        color_bit = (
            IntegerBlock(length=4),
            {
                'description': 'Colour of the paint, one bit: 0x1 black, 0x2 blue, 0x4 red, 0x8 yellow, 0x10 white, '
                '0x20 silver / grey, 0x40 gold, 0x80 purple, 0x100 green, 0x400 orange, 0x800 light blue, 0x1000 '
                "light green, 0x2000 police (names of the paints): the cops' radio names the chased car's colour "
                '(tPursuit::GetChasedCarColour 0x22aa20), the racers of a race get paints of different colours '
                '(AreThereAnyCarsOfColour 0x183f68, PickRandomSkinOfUniqueColour 0x184018). PC vehicle.ini [skinNN] '
                'color_id'
            },
        )
        lighting_material_hash = (
            IntegerBlock(length=4),
            {'description': 'Name hash of the lighting material of the paint (`Nfs6Ps2LightingMaterial`)'},
        )
        swatch_hash = (
            IntegerBlock(length=4),
            {
                'description': 'Name hash of the colour swatch texture shown in the menus, e.g. "COLORSWATCH_SILVER" '
                '(CarSelector::SetupSwatches 0x195c98, the HUD 0x17f040)'
            },
        )
        unused = (
            BytesBlock(length=12),
            {'description': f'Zeros in every paint, {_NOT_READ.replace("car type", "paint")}'},
        )


class Nfs6Ps2CarSkins(ChunkBlock):
    block_description = (
        'Paints of the car types (GLOBAL/GLOBALB.LZC chunk 0x34601; LoaderCarInfo '
        'SLUS_203.62 0x187f98: pointer 0x33086c, count 0x330870)'
    )

    CHUNK_ID = 0x00034601

    class Fields(ChunkBlock.Fields):
        skins = (
            records_to_chunk_end(Nfs6Ps2CarSkin(), 0x40),
            {'description': 'Paints'},
        )


class Nfs6Ps2DifficultySkill(DeclarativeCompoundBlock):
    block_description = "The AI's settings of one skill level (0x1c bytes; the skill is DriverInfo +3, 0..9)"

    class Fields(DeclarativeCompoundBlock.Fields):
        signpost_choice = (
            _floats(3),
            {
                'description': 'AICarController::SignPostDecision 0x191de0, signposts of kinds 0 and 1: a random '
                'number 0..1 up to [0] takes kind 1 signposts, up to [1] kind 0 ones, up to [2] none'
            },
        )
        avoid_chance = (
            DecimalBlock(length=4),
            {
                'description': 'AIDriver::ShouldWeAvoidThisCar 0x1307b0 avoids a car (the AvoidCars and Pass actions) '
                'when World::Random(1.0) is below it: 1.0 on every skill'
            },
        )
        route_speed_scale = (
            DecimalBlock(length=4),
            {'description': "The desired speed (0x1932e8): the route's line speed x this (0.91..0.98)"},
        )
        catchup_min = (
            DecimalBlock(length=4),
            {
                'description': "AICarController::DecideBoostFactor 0x1928f0: the catch-up's lower limit, also "
                "Player::CatchupAllowed's argument (0.7..0.92)"
            },
        )
        route_offset_range = (
            IntegerBlock(length=1),
            {'description': 'The desired speed (0x1932e8): a random route offset in -(n + 1)..n (10..4)'},
        )
        padding = (BytesBlock(length=3), {'description': 'Zeros'})


class Nfs6Ps2DifficultyInfo(ChunkBlock):
    block_description = (
        "The AI's difficulty settings (TheDifficultyInfo, GLOBAL/GLOBALB.LZC chunk 0x34b00, 0x3e0 bytes; "
        'LoaderDifficultyInfo SLUS_203.62 0x12ff68 copies it to 0x2f0080): the catch-up boosts, the skill levels '
        "and the AI racers' skill chances"
    )

    CHUNK_ID = 0x00034B00

    class Fields(ChunkBlock.Fields):
        distance_boost_low = (
            ArrayBlock(child=Point2D(child=DecimalBlock(length=4)), length=7),
            {
                'description': 'AICarController::CalculateDistanceAndPositionBoost 0x192c78: a graph (x the route '
                'distance to the target in m, y the boost) at skill 0: (-1000, 0.2) .. (1000, -0.3)'
            },
        )
        distance_boost_high = (
            ArrayBlock(child=Point2D(child=DecimalBlock(length=4)), length=7),
            {'description': "The same at skill 9 (0.65 .. -0.13); linear between the two by the driver's skill"},
        )
        position_boost_low = (
            _floats(16),
            {
                'description': 'The position boost at skill 0, by the race position difference (target - own) + 7 '
                '(>= 0) / + 8 (< 0) (0x192c78; [1..14] used)'
            },
        )
        position_boost_high = (_floats(16), {'description': 'The same at skill 9'})
        catchup_faster = (
            ArrayBlock(child=Point2D(child=DecimalBlock(length=4)), length=8),
            {
                'description': "DecideBoostFactor 0x1928f0, by the player's race position 1..8 (entry position - 1), "
                "when the player's speed ratio is 1 or more: the catch-up at skill 0 (x) and 9 (y), linear over the "
                'skills'
            },
        )
        catchup_slower = (
            ArrayBlock(child=Point2D(child=DecimalBlock(length=4)), length=8),
            {'description': 'The same when the speed ratio is below 1'},
        )
        skills = (
            ArrayBlock(child=Nfs6Ps2DifficultySkill(), length=10),
            {'description': 'By skill 0..9 (the exe takes the skill byte unchecked)'},
        )
        human_catchup_strength = (
            _floats(15),
            {
                'description': "FrontendDatabase::StartRace 0x184f68: each human player's catch-up strength "
                '(RaceParameters +0x2fc), [AI level x 5 + the car tier] for the AI levels 0..2 and tiers 0..4'
            },
        )
        skill_chances = (
            _floats(60),
            {
                'description': "FrontendDatabase::SetupCarsForRace 0x185690: an AI racer's skill is the first k (0..9) "
                'whose entry is at least a random number 0..1, entry [no cops x 30 + AI level x 10 + k]: cumulative '
                'chances, the first 30 with cops, the last 30 without'
            },
        )
        unk = (
            ArrayBlock(child=Point2D(child=DecimalBlock(length=4)), length=4),
            {
                'is_unknown': True,
                'description': '(-500, 1.08), (-200, 1.03), (-100, 1.01), (-40, 1): no reader found',
            },
        )
        route_offset_interval = (
            DecimalBlock(length=4),
            {'description': 'The desired speed (0x1932e8): seconds between new random route offsets (5)'},
        )
        boost_interval = (
            DecimalBlock(length=4),
            {'description': 'DecideBoostFactor 0x1928f0: seconds between boost updates (0.3)'},
        )
        catchup_max_distance = (
            DecimalBlock(length=4),
            {'description': '0x192c78: no boost beyond this route distance to the target, m (100000)'},
        )


class Nfs6Ps2CharacterInfo(DeclarativeCompoundBlock):
    block_description = 'A driver character (CharacterInfo, 0x44 bytes)'

    class Fields(DeclarativeCompoundBlock.Fields):
        number = (
            IntegerBlock(length=4, is_signed=True),
            {'description': 'Its number, = the index (PickCopCharacterNumber 0x185640 returns it)'},
        )
        name = (
            UTF8Block(length=32),
            {
                'description': 'Name: Rick, Wayne, Mika, Ashley, Dom, Juan, Alexis, Liv, Cop, FatCop '
                '(GetCharacterInfo(char *) 0x1d9480; GetCharacterInfoFromNameHash 0x1d9508 by its bStringHash, as '
                'TrackInfo `cop_character_hash`)'
            },
        )
        body_type = (
            UTF8Block(length=24),
            {
                'description': 'The name of its body type ([Nfs6Ps2BodyTypeInfo](#nfs6ps2bodytypeinfo)): Male, '
                'Female, Cop, Cop3; PickCharacterNumberThatIsntRacing 0x1840a0 compares it with "MALE" '
                '(bStrICmp)'
            },
        )
        unk = (
            ArrayBlock(child=IntegerBlock(length=4, is_signed=True), length=2),
            {'is_unknown': True, 'description': '0..3, the two equal on every character; not read by the race setup'},
        )


class Nfs6Ps2CharacterInfos(ChunkBlock):
    block_description = (
        'The driver characters (GLOBAL/GLOBALB.LZC chunk 0x34300, 10 records; LoaderCharacterInfo SLUS_203.62 '
        '0x1d9330: pointer 0x3313d4, count 0x3313d8; GetCharacterInfo(int) 0x1d9590). DriverInfo::DriverInfo '
        '0x188610 keeps the record of the driver'
    )

    CHUNK_ID = 0x00034300

    class Fields(ChunkBlock.Fields):
        characters = (records_to_chunk_end(Nfs6Ps2CharacterInfo(), 0x44), {'description': 'Characters'})


class Nfs6Ps2BodyTypeInfo(DeclarativeCompoundBlock):
    block_description = 'A body type of the driver characters (0xb4 bytes)'

    class Fields(DeclarativeCompoundBlock.Fields):
        name = (
            UTF8Block(length=24),
            {'description': 'Name: Male, Female, Cop, Cop3 (GetBodyTypeInfo 0x1d93f8 finds a body type by it)'},
        )
        unk = (
            BytesBlock(length=0x9C),
            {
                'is_unknown': True,
                'description': 'Name hashes and counts (4 or 1 at +0x2c / +0x30, up to 4 hashes at +0x34 and at '
                '+0x74 following those at +0x24 / +0x28); not read by the race setup',
            },
        )


class Nfs6Ps2BodyTypeInfos(ChunkBlock):
    block_description = (
        'The body types of the driver characters (GLOBAL/GLOBALB.LZC chunk 0x34301, 4 records; LoaderCharacterInfo '
        'SLUS_203.62 0x1d9330: pointer 0x3313cc, count 0x3313d0)'
    )

    CHUNK_ID = 0x00034301

    class Fields(ChunkBlock.Fields):
        body_types = (records_to_chunk_end(Nfs6Ps2BodyTypeInfo(), 0xB4), {'description': 'Body types'})


class Nfs6Ps2TrackInfo(DeclarativeCompoundBlock):
    block_description = 'Settings of a track (TrackInfo, 0xa4 bytes)'

    class Fields(DeclarativeCompoundBlock.Fields):
        name = (
            UTF8Block(length=32),
            {
                'description': 'The track\'s name ("Coastal Parklands T11"). GetTrackInfo 0x153420 gives no track for '
                'a record whose first byte is 0'
            },
        )
        unk0 = (
            BytesBlock(length=32),
            {'is_unknown': True, 'description': 'The text "track, NFS" (or "Track, NFS") on every track'},
        )
        has_high_scores = (
            IntegerBlock(length=1, is_signed=True),
            {
                'description': 'Not 0: the track has high score tables (HighScoreTable::InitStatsTables 0x186708); '
                '1 on every track'
            },
        )
        track_number = (
            IntegerBlock(length=1, is_signed=True),
            {
                'description': "The track's number: InitStatsTables 0x186708 compares it with "
                '`high_scores_track`, equal for a track with tables of its own'
            },
        )
        high_scores_track = (
            IntegerBlock(length=1, is_signed=True),
            {
                'description': 'The track whose high score tables it uses (InitStatsTables 0x186708): a track of the '
                "same course in another weather or time shares the first one's (14 -> 11)"
            },
        )
        point_to_point = (
            IntegerBlock(length=1, is_signed=True),
            {
                'description': '1: a race from a start line to a finish line, one lap (FrontendDatabase::StartRace '
                '0x184f68 sets RaceParameters +0x28); the x3 / x6 tracks, those with Forward / BackwardFinishLine '
                'markers'
            },
        )
        unk1 = (
            ArrayBlock(child=IntegerBlock(length=1), length=2),
            {'is_unknown': True, 'description': '0, 1, 2 or 4 by the variant; 0'},
        )
        unique_index = (
            IntegerBlock(length=2, is_signed=True),
            {
                'description': 'Written by InitStatsTables 0x186708 (0, 1, .. in track order), read by '
                'GetUniqueTrackIndex 0x1868a0; 0 in the files'
            },
        )
        unk2 = (BytesBlock(length=12), {'is_unknown': True})
        cop_character_hash = (
            IntegerBlock(length=4),
            {
                'description': "bStringHash of the name of the cops' character ([Nfs6Ps2CharacterInfo]"
                '(#nfs6ps2characterinfo); PickCopCharacterNumber 0x185640, 0: "Cop"): "FatCop" (0x5d6aefdc) on '
                'locations 1 and 6, "Cop" (0x9f61) on the others'
            },
        )
        unk3 = (BytesBlock(length=0x24), {'is_unknown': True})
        start_route = (
            IntegerBlock(length=4, is_signed=True),
            {
                'description': "The AI racers' start route number: RaceCoordinator::InitCars 0x14a2c8 puts them on "
                'its first point; below 0 none (they find where they are). -1, 0 or 1'
            },
        )
        chance_signpost_seconds = (
            IntegerBlock(length=4, is_signed=True),
            {
                'description': 'Seconds into the race before the AI racers take signposts of kinds 0, 1 and 4 by '
                "chance (SignPostDecision 0x191de0); -1: once the race's grace period is over. -1 or 0"
            },
        )
        location = (
            UTF8Block(length=32),
            {'description': 'The name of the location: Parkland, Desert, Greece, Alpine, Tropics'},
        )


class Nfs6Ps2TrackInfos(ChunkBlock):
    block_description = (
        'Settings of every track (GLOBAL/GLOBALB.LZC chunk 0x34201, 66 records: record track - 1, empty for the '
        'numbers without a track; LoaderTrackGeometry SLUS_203.62 0x153608, GetTrackInfo 0x153420)'
    )

    CHUNK_ID = 0x00034201

    class Fields(ChunkBlock.Fields):
        tracks = (records_to_chunk_end(Nfs6Ps2TrackInfo(), 0xA4), {'description': 'Tracks'})


class Nfs6Ps2ThisTrackInfo(ChunkBlock):
    block_description = (
        "Settings of the bundle's track (TRACKS/TRACKB<track>.LZC chunk 0x34200; LoaderTrackGeometry SLUS_203.62 "
        "0x153608): a copy of the track's record of chunk 0x34201 of GLOBALB, byte for byte on all 30 tracks"
    )

    CHUNK_ID = 0x00034200

    class Fields(ChunkBlock.Fields):
        track = (Nfs6Ps2TrackInfo(), {'description': 'The track'})


class Nfs6Ps2VisibleZone(DeclarativeCompoundBlock):
    block_description = (
        'Visible zone (VisibleZone): a polygon on the ground and the sections drawn while the camera is over it. The '
        'loader (LoaderScenery SLUS_203.62 0x14ecd0) lists the records in place (0x3302c0); '
        "GrandSceneryCullInfo::WhatSectionsShouldWeDraw (0x150950) takes the camera's zone (FindVisibleZone 0x14f2b0: "
        "the first zone whose polygon holds the camera's x, y, then moved to the front of the list) and draws the "
        "loaded sections 90..99 and the loaded sections of the zone's list; with the camera in no zone, every loaded "
        'section below 100'
    )

    class Fields(DeclarativeCompoundBlock.Fields):
        runtime_links = (
            BytesBlock(length=8),
            {
                'description': 'Run time slots: the links of the list of zones (0x3302c0), set by the loader; values '
                'of the tool that wrote the files',
                'is_unknown': True,
            },
        )
        number = (
            IntegerBlock(length=4, is_signed=True),
            {
                'description': "The zone's number, a section number below 100 (the section it covers: most zones "
                "list it); the camera's zone's is kept at 0x3302b0 (no other reader found)"
            },
        )
        center = (
            Point2D(child=DecimalBlock(length=4)),
            {'description': 'A point in the zone (x, y; no reader found)', 'is_unknown': True},
        )
        debug_object = (
            BytesBlock(length=4),
            {
                'description': 'Run time slot: the object of the debug tool showing the zone (VisibleZone::UpdateCaffeine '
                '0x14f3d8), set to 0 by the loader; values of the tool that wrote the files',
                'is_unknown': True,
            },
        )
        num_sections = (
            IntegerBlock(length=4),
            {'description': 'How many of `sections` the zone draws (VisibleZone::FindIndexTo 0x14f340)'},
        )
        sections = (
            ArrayBlock(child=IntegerBlock(length=2, is_signed=True), length=64),
            {
                'description': 'The sections drawn in the zone besides 90..99 (the first `num_sections`; a negative '
                'one or a section not loaded: none), the rest 0'
            },
        )
        num_points = (IntegerBlock(length=4), {'description': 'How many of `points` the polygon has'})
        points = (
            ArrayBlock(child=Point2D(child=DecimalBlock(length=4)), length=16),
            {
                'description': 'The polygon (x, y in world coordinates; IsPointInPoly), the first `num_points`, the rest 0'
            },
        )


class Nfs6Ps2VisibleZones(ChunkBlock):
    block_description = (
        "Visible zones of a track: which sections are drawn where the camera is (`Nfs6Ps2VisibleZone`); the zones' "
        'numbers are sections below 100, their lists sections below 100 and the sections 1xx and 2xx near them (some '
        'lists are empty: only the sections 90..99 drawn there)'
    )

    CHUNK_ID = 0x00034106

    class Fields(ChunkBlock.Fields):
        zones = (records_to_chunk_end(Nfs6Ps2VisibleZone(), 0x120), {'description': 'Zones'})


NFS6_PS2_BUNDLE_CHUNK_BLOCKS = [
    ZeroChunk(),
    Nfs6Ps2SolidPack(),
    Nfs6Ps2TexturePack(),
    TextureAnimPack(),
    Nfs6Ps2Scenery(),
    Nfs6Ps2VisibleZones(),
    Nfs6Ps2TrackPath(),
    Nfs6Ps2TrackPositionMarkers(),
    Nfs6Ps2TrackRoutes(),
    Nfs6Ps2Signposts(),
    Nfs6Ps2TopologyTreeNodes(),
    Nfs6Ps2TopologyTreeSquares(),
    Nfs6Ps2TopologyTreePolygons(),
    Nfs6Ps2TopologyTreeIndexes(),
    Nfs6Ps2CollisionVolumes(),
    Nfs6Ps2PositionMarkers(),
    Nfs6Ps2CarTypeInfos(),
    Nfs6Ps2LightingMaterials(),
    Nfs6Ps2CarSkins(),
    Nfs6Ps2DifficultyInfo(),
    Nfs6Ps2CharacterInfos(),
    Nfs6Ps2BodyTypeInfos(),
    Nfs6Ps2TrackInfos(),
    Nfs6Ps2ThisTrackInfo(),
]


class Nfs6Ps2ChunkBundle(DeclarativeCompoundBlock):
    block_description = (
        'NFS Hot Pursuit 2 (PS2) chunk bundle (*.BUN, *.BIN, uncompressed *.LZC): a '
        'sequence of chunks, each having 32-bit id, 32-bit payload length and payload; chunks with the highest '
        'bit of id set are containers of other chunks. Mesh packs, texture packs and their animations, sceneries, '
        'the physics data '
        '(track paths and routes, start grid markers, ground polygons, collision volumes, car types), the car '
        "models' position markers and the lighting materials and paints are decoded, other chunks are kept as raw bytes"
    )
    serializer = 'Nfs6Ps2ChunkBundleSerializer'

    class Fields(DeclarativeCompoundBlock.Fields):
        chunks = chunks_field(NFS6_PS2_BUNDLE_CHUNK_BLOCKS, 'Chunks', byte_length=(REMAINING, 'until the end of file'))


def _nfs6_ps2_track_settings(id: str) -> Optional[str]:
    from resources.blackbox.maps.nfs6_ps2_race import nfs6_ps2_globalb_path

    return nfs6_ps2_globalb_path(id_to_path(id))


NFS6_PS2_TRACK_SETTINGS = LinkedFile(
    'nfs6_ps2_track_settings',
    'Track settings',
    '"GLOBAL/GLOBALB.LZC" (or ".BUN") of the game folder: the settings of every track (chunk 0x34201): the tracks the '
    'edited track can be saved as ("Save as track…": those of its location and kind, by name) and the copy of its '
    'settings the saved bundle gets',
    _nfs6_ps2_track_settings,
    formats=NFS6_PS2_BUNDLES,
)

NFS6_PS2_ROUTE_SPATIAL_EDIT_KIND = route_spatial_edit_kind(
    "The race progress, laps, timing lines and the grid follow it (the game's spline through its points); the track "
    'path branches, the start grids and timing lines and the route distances of the AI and traffic routes are made '
    'again with it. Reverse makes the backward race the forward one (the AI routes, signposts and direction objects '
    'too)'
)


class Nfs6Ps2TrackBundle(RouteSpatialEditable, Nfs6Ps2ChunkBundle):
    """A track bundle; its race route edited in the track viewer (`RouteSpatialEditable`, the kind `route_point`:
    resources/blackbox/maps/nfs6_ps2_race.py) and saved as another track of its location (`track_slots`,
    `save_track`). The route's handles are in the chunks of the viewer's export (`nfs6_ps2_track_chunks`), the
    nearest one's"""

    serializer = 'Nfs6Ps2TrackBundleSerializer'
    linked_files = [NFS6_PS2_TRACK_SETTINGS]

    @property
    def schema(self) -> Dict:
        schema = super().schema
        return {
            **schema,
            'block_description': 'Track bundle (TRACKS/TRACKB<track>.LZC, uncompressed; TRACKB<track>.BUN): '
            'sceneries and meshes of the world of the track, with its race data (track paths, routes, start grid, '
            'the ground and wall polygons of the physics, collision volumes of the props, ...). '
            'Textures are in TRACKS/TEX<track>LOCATION.BIN and TEX<track>TRACK.BIN. ' + schema['block_description'],
            'spatial_edit': [*schema.get('spatial_edit', []), NFS6_PS2_ROUTE_SPATIAL_EDIT_KIND],
        }

    # the race route (resources/blackbox/maps/nfs6_ps2_race.py)

    def race_route(self, read_data):
        from resources.blackbox.maps.nfs6_ps2_race import nfs6_ps2_route

        points, closed = nfs6_ps2_route(read_data)
        return (points, closed) if len(points) > 1 else None

    def race_route_values(self, read_data, points, closed, start=None):
        from resources.blackbox.maps.nfs6_ps2_race import nfs6_ps2_route_values

        return nfs6_ps2_route_values(read_data, points, closed, start)

    def race_route_reversed_values(self, read_data, points, closed):
        from resources.blackbox.maps.nfs6_ps2_race import nfs6_ps2_route_values

        reversed_points = [points[0], *points[:0:-1]] if closed else points[::-1]
        return nfs6_ps2_route_values(read_data, reversed_points, closed, reverse=True)

    def race_route_heights(self, read_data, points):
        from resources.blackbox.maps.nfs6_ps2_race import route_heights
        from serializers.maps import nfs6_ps2_floor_heights

        return route_heights(read_data, points, lambda xy: nfs6_ps2_floor_heights(read_data, xy))

    def race_route_distances(self, read_data, points, closed):
        from resources.blackbox.maps.nfs6_ps2_race import route_spline

        return route_spline(points, closed).distances

    def race_route_chunks(self, read_data, points):
        from serializers.maps import nfs6_ps2_track_chunks

        pivots = nfs6_ps2_track_chunks(read_data).pivots
        if not pivots:
            return [0] * len(points)
        return [
            min(range(len(pivots)), key=lambda k: (pivots[k][0] - p[0]) ** 2 + (pivots[k][1] - p[1]) ** 2)
            for p in points
        ]

    def spatial_handles(self, read_data, kind: str, chunks: Optional[List[int]] = None) -> List[SpatialHandle]:
        if kind != 'route_point':
            raise ValueError(f'Unknown spatial edit kind {kind}')
        return self.route_handles(read_data, chunks)

    def spatial_handle(self, read_data, kind: str, handle_id: str) -> SpatialHandle:
        if kind != 'route_point':
            raise ValueError(f'Unknown spatial edit kind {kind}')
        return self.route_handle(read_data, handle_id)

    def spatial_move(self, read_data, kind: str, handle_id: str, position, rotation) -> Dict[Any, Any]:
        if kind != 'route_point':
            raise ValueError(f'Unknown spatial edit kind {kind}')
        return self.route_move_values(read_data, handle_id, position)

    def spatial_action(self, read_data, kind: str, action: str, args: Dict[str, Any]):
        if kind != 'route_point':
            return super().spatial_action(read_data, kind, action, args)
        return self.route_action(read_data, action, args)

    # saving as another track

    def track_slots(self, read_data, resource_id: str):
        from resources.blackbox.maps.nfs6_ps2_race import track_slots

        if self.race_route(read_data) is None:
            return []
        return track_slots(read_data, id_to_path(resource_id), NFS6_PS2_TRACK_SETTINGS.path(resource_id))

    def save_track(self, read_data, resource_id: str, race: int):
        """The track as `race` (`track_slots`): its bundle TRACKB<race> written with this one's compression, its copy
        of its settings the track's of GLOBALB, and this track's textures TEX<race>TRACK.BIN, TEX<race>LOCATION.BIN"""
        import os
        from library import require_file
        from resources.blackbox.maps.nfs6_ps2_race import save_track, track_infos
        from resources.blackbox.maps.nfsu_race import UncompressedFile

        slot = next((s for s in self.track_slots(read_data, resource_id) if s['race'] == race), None)
        if slot is None:
            raise ValueError(f'The track cannot be saved as track {race}: not a track of its kind and location')
        path = id_to_path(resource_id)
        if slot['current'] or os.path.abspath(slot['path']) == os.path.abspath(path):
            raise ValueError('This is the opened track: save it with Save')
        infos = track_infos(NFS6_PS2_TRACK_SETTINGS.path(resource_id))
        info = infos[race - 1] if 0 < race <= len(infos) else None
        _, root_block, root_data = require_file(path)
        if root_data is read_data:
            root_block, root_data = UncompressedFile(root_block), {'data': read_data}
        from serializers.maps import NFS6_PS2_TRACK_TEXTURE_PACKS

        # the texture packs read for the track (picked in the linked files panel, else found), as TRACK_TEXTURES
        textures = [x.path(resource_id) for x in NFS6_PS2_TRACK_TEXTURE_PACKS[:2]]
        return save_track(root_block, root_data, read_data, race, slot['path'], textures, info)


def is_nfs6_ps2_bundle(chunk_ids) -> bool:
    """Whether top-level chunk ids are of an NFS Hot Pursuit 2 (PS2) chunk bundle: one with a mesh pack (NFSU's is
    0x80134000) or a texture pack (NFSU's is 0xB3300000)"""
    return 0x80034000 in chunk_ids or 0xB0300001 in chunk_ids


def is_nfs6_ps2_track_bundle(chunk_ids) -> bool:
    return 0x80034000 in chunk_ids and 0x80034100 in chunk_ids


class Nfs6Ps2CarGeometry(DummySpatialEditable, Nfs6Ps2ChunkBundle):
    """A car model; its dummies (`DummySpatialEditable`) are the position markers (chunk 0x34013), in the export's
    axes: the flares' places (`nfs6_ps2_marker_to_export`)"""

    serializer = 'Nfs6Ps2CarSerializer'
    dummy_spatial_edit_description = (
        'Move the position markers: the light flares (headlights, brake, reverse and siren lights), the exhausts, '
        'engine, mirrors, license plates, windows'
    )

    def dummy_handles(self, read_data) -> List[SpatialHandle]:
        from serializers.geometries import (
            NFS6_PS2_CAR_FLARES,
            NFS6_PS2_MARKER_NAMES,
            nfs6_ps2_car_markers,
            nfs6_ps2_marker_to_export,
        )

        handles = []
        for index, (path, marker, offset) in enumerate(nfs6_ps2_car_markers(read_data)):
            name_hash = marker['name_hash']
            name = NFS6_PS2_CAR_FLARES.get(name_hash, (NFS6_PS2_MARKER_NAMES.get(name_hash, f'0x{name_hash:08X}'),))[0]
            handles.append(
                {
                    'id': str(index),
                    'chunk': 0,
                    'position': nfs6_ps2_marker_to_export(marker['position'], offset),
                    'rotation': None,
                    'label': f'Marker {index} ({name})',
                    'data_path': path,
                }
            )
        return handles

    def dummy_values(self, read_data, handle_id: str, position: List[float]) -> Dict[str, Any]:
        from serializers.geometries import nfs6_ps2_car_markers, nfs6_ps2_marker_from_export

        path, _, offset = nfs6_ps2_car_markers(read_data)[int(handle_id)]
        position_block = Nfs6Ps2PositionMarker().field_blocks_map['position']
        return {f'{path}/position': stored_value(position_block, nfs6_ps2_marker_from_export(position, offset))}

    @property
    def schema(self) -> Dict:
        return {
            **super().schema,
            'block_description': 'Car model (CARS/<car>/GEOMETRY.LZC, uncompressed; GEOMETRY.BIN): its meshes and '
            'its collision hull. Textures are in CARS/TEXTURES.BIN and GLOBAL/GLOBALB.LZC, wheel positions and '
            'physics values in the car types table of GLOBALB. ' + super().schema['block_description'],
        }


def is_nfs6_ps2_car_bundle(chunk_ids) -> bool:
    """A car model bundle starts with chunk 0x34013 and has a mesh pack"""
    return bool(chunk_ids) and chunk_ids[0] == 0x00034013 and 0x80034000 in chunk_ids


class Nfs6Ps2ModelBundle(Nfs6Ps2ChunkBundle):
    serializer = 'Nfs6Ps2ModelBundleSerializer'

    @property
    def schema(self) -> Dict:
        return {
            **super().schema,
            'block_description': 'Bundle of models: a bundle with mesh packs, no track or car model. '
            'GLOBAL/INGAMEB.LZC (the race props: markers, spike belt, smoke bomb, rocket, road block barrel, shaking '
            'bushes, ticket book; the drivers, levels of detail A, B, C), FRONTEND/FRONTB.LZC (the front end: '
            "platform, the tracks' minis, car cover), GLOBAL/CHARACTERSA.BIN (the drivers), a car's DASHGEOM.BIN (its "
            'dashboard). Textures are in its own texture pack, GLOBAL/DRIVTEX.BIN (the drivers), CARS/TEXTURES.BIN '
            "and GLOBAL/GLOBALB.LZC (the dashboards), the race location's TRACKS/TEX<track>LOCATION.BIN (the shaking "
            'bushes). ' + super().schema['block_description'],
        }


def is_nfs6_ps2_model_bundle(chunk_ids) -> bool:
    """A bundle of models (not a track's or a car's) has a mesh pack"""
    return 0x80034000 in chunk_ids
