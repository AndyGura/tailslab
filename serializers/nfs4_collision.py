"""NFS4 (High Stakes) track collision for other physics engines: what nfs4.exe's road physics reads from a track's
files (the FRD's road polygons and their records, the track objects, heights.sim's ceilings, spdFA.bin's AI line),
written as `collision.json` next to the FRD's export (`Nfs4FrdMapSerializer`).

The track position search (0x439fe0) scans a block's polygon records (`polygon_vroad_data`, 0x18 bytes each) for the
one whose cell range holds the point and whose chunk-4 polygon holds it (x / z), trying the blocks from the car's
outwards; the ground is the plane through the polygon's corner 0 with the record's normal (0x4395f0, 0x4f3dd0); the
road edge walls (0x45cf20) push the car's box back across the polygon's edges whose wall flag is set; a point off
every drivable polygon puts the car back (0x4f3e40); track objects are circles (0x45d8c0); covered polygons have the
ceiling of heights.sim (0x4f5fd0).

File, format_version 1. Positions and distances in metres as the rest of the NFS4 export: the file's units times
`scale` (`NFS4_TRACK_SCALE`, 1.3), game axes (x right, y up, z forward), world coordinates:
- `scale`: the factor the file's units were multiplied by (the game's own distances, such as nfs4.exe's constants,
  are in the file's units: times this in the export's)
- `blocks`, one per FRD block, in block order (block b owns the slices b * 8 .. b * 8 + `num_slices` - 1):
  - `num_slices`, `neighbours` (the header's neighbour blocks, -1 left out: 0x4392d0),
  - `bounds`: min x, min z, max x, max z of the block's box (header `bounds_min` / `bounds_max`): the block test and
    the cell grid of the search,
  - `vertices`: x, y, z of the road polygons' corners (shared corners once),
  - per polygon record, in the file's order (the search's): `polygons` 4 indexes into `vertices` (the chunk-4
    polygon's corners 0..3 in their stored order: the point in polygon test and the wall edges 0-1, 1-2, 2-3, 3-0
    depend on it), `cells` (z min, z max, x min, x max of the record: 256 cells over the box per axis, cell =
    trunc((p - min) x 255 / (max - min))), `walls` (bit k set when the edge k flag `edge_walls[k]` is not 0),
    `surfaces` (the whole surface byte: 0x80 walls, 0x40 objects, 0x20 covered, 0x1f the type; 0 and 0xe not
    drivable), `vectors` (normal x, y, z, forward x, y, z of the record, unit 1 / 32768 as stored),
  - `objects`: x, y, z, radius, object number (the object state index), collision type (1 solid, 2 knockable, 3 crash
    only) of every `xobj` reference with a collision type; the radius as 0x439520 reads it (type 1 halved, 2
    doubled)
- `special_objects`: the special objects (header type 6 of `global_objects_1`: cones, boards, barrels; nfs4.exe makes
  rigid bodies of them, 0x432e40 / 0x431550), per object: x, y, z (`special_data.location` = the header's `pt`, where
  the map export places the object's prop), mass, the collision box's half extents x, y, z (in the object's own axes,
  turned by `special_data.transform` as its vertices), shape (2: flat topped, 0x4f5320, else 0), material (0..3: the
  elasticity 0.87, 0.67, 0.75, 0.8, others 0.87; 0x431550)
- `ceilings`: per slice, the ceiling height above the road of heights.sim (10.0 in the file's units without the
  file, as 0x439c10)
- `ai`: the AI line of spdFA.bin (0x41c360; null without a valid file): `speeds` (m/s, one per two slices, slice s
  reads s >> 1: 0x41c500, as stored: a car speed, not scaled), `lanes` (per slice, the lane of 0x41c550, 0..13 as
  the vroad records number them), `line` (per slice, the line's offset from the slice centre along its right vector:
  0x41c590)
"""

from typing import Optional

from serializers.misc.json_utils import compact_number

FORMAT_VERSION = 1
# 0x439c10: the ceiling height of every slice without heights.sim
DEFAULT_CEILING = 10.0


def _fixed(value: float) -> int:
    """A vector component of a polygon record back in its stored unit, 1 / 32768"""
    return int(round(value * 32768))


def nfs4_collision_json(data: dict, scale: float, heights: Optional[dict] = None, spd: Optional[dict] = None) -> dict:
    """The collision data of a parsed NFS4 FRD (`Nfs4FrdMap`) with the parsed heights.sim (`Nfs4HeightsSim`) and
    spdFA.bin (`Nfs4SpeedFile`) of its track, in metres (`scale` times the file's units): see the module's text"""
    from resources.eac.maps.nfs4 import Nfs4PolygonVroadData, Nfs4RefExtraObject

    surface_block = Nfs4PolygonVroadData().field_blocks_map['surface']
    collision_type_block = Nfs4RefExtraObject().field_blocks_map['collision']
    num_slices = len(data['vroad'])
    blocks = []
    for header, block in zip(data['blocks_headers'], data['blocks']):
        polygons = block['polygons_high_res_track']
        vertex_index = {}
        vertices = []
        record_polygons = []
        cells = []
        walls = []
        surfaces = []
        vectors = []
        for record in block['polygon_vroad_data']:
            for v in polygons[record['polygon']]['vertices']:
                if v not in vertex_index:
                    vertex_index[v] = len(vertex_index)
                    p = block['vertices'][v]
                    vertices += [
                        compact_number(p['x'] * scale),
                        compact_number(p['y'] * scale),
                        compact_number(p['z'] * scale),
                    ]
                record_polygons.append(vertex_index[v])
            cells += [record['cell_z_min'], record['cell_z_max'], record['cell_x_min'], record['cell_x_max']]
            walls.append(sum(1 << k for k, flag in enumerate(record['edge_walls']) if flag != 0))
            surfaces.append(surface_block.to_raw(record['surface']))
            vectors += [_fixed(record[vector][axis]) for vector in ('normal', 'forward') for axis in 'xyz']
        objects = []
        for ref in block['xobj']:
            kind = collision_type_block.to_raw(ref['collision']) & 3
            if kind == 0:
                continue
            # 0x439520: the s16 radius (1 / 256 m), halved (arithmetic shift) for type 1, doubled for type 2
            r = int(round(ref['radius'] * 256))
            if kind == 1:
                r >>= 1
            elif kind == 2:
                r *= 2
            objects += [
                compact_number(ref['pt']['x'] * scale),
                compact_number(ref['pt']['y'] * scale),
                compact_number(ref['pt']['z'] * scale),
                compact_number(r / 256 * scale),
                ref['global_index'],
                kind,
            ]
        mn, mx = header['bounds_min'], header['bounds_max']
        blocks.append(
            {
                'num_slices': header['num_slices'],
                'neighbours': [n for n in header['neighbors'] if n >= 0],
                'bounds': [
                    compact_number(mn['x'] * scale),
                    compact_number(mn['z'] * scale),
                    compact_number(mx['x'] * scale),
                    compact_number(mx['z'] * scale),
                ],
                'vertices': vertices,
                'polygons': record_polygons,
                'cells': cells,
                'walls': walls,
                'surfaces': surfaces,
                'vectors': vectors,
                'objects': objects,
            }
        )
    special_objects = []
    chunk = data.get('global_objects_1') or {}
    for header, xobj in zip(chunk.get('object_headers') or [], chunk.get('objects') or []):
        special = xobj.get('special_data')
        if header['type'] != 6 or not special:
            continue
        location, half = special['location'], special['collision_dimensions']
        special_objects += [
            compact_number(location['x'] * scale),
            compact_number(location['y'] * scale),
            compact_number(location['z'] * scale),
            compact_number(special['mass']),
            compact_number(half['x'] * scale),
            compact_number(half['y'] * scale),
            compact_number(half['z'] * scale),
            2 if special['shape'] == 2 else 0,
            special['material'],
        ]
    raw_heights = (heights or {}).get('heights') or []
    ceilings = [
        compact_number((raw_heights[i] if i < len(raw_heights) else DEFAULT_CEILING) * scale) for i in range(num_slices)
    ]
    ai = None
    if spd and len(spd.get('lanes') or []) == num_slices and len(spd.get('speeds') or []) == (num_slices + 1) // 2:
        ai = {
            'speeds': list(spd['speeds']),
            'lanes': [x['lane'] if isinstance(x, dict) else (x >> 4) for x in spd['lanes']],
            'line': [compact_number(x * scale) for x in spd['line_offsets']],
        }
    return {
        'format_version': FORMAT_VERSION,
        'scale': scale,
        'blocks': blocks,
        'special_objects': special_objects,
        'ceilings': ceilings,
        'ai': ai,
    }
