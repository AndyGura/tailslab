import json
import math
import os
import struct
import tempfile
import unittest

from library import require_file, require_resource
from library.spatial_edit import apply_spatial_moves
from resources.eac.maps.nfs2_spatial import collision_slices, to_export, trk_blocks, vertex_world
from serializers import get_serializer

# three blocks of NFS2's TR02 (13..15: block 1 has special props and track objects) and their COL: 24 slices, two
# track-wide props
TRK = 'test/samples/NFS2_TR02_CUT.TRK'
COL = 'test/samples/NFS2_TR02_CUT.COL'


def _read():
    # a fresh tree each time: the moves of a test must not reach the next one
    from library.loader import clear_file_cache

    for path in (TRK, COL):
        clear_file_cache(path)
    name, block, data = require_file(TRK, lazy=False)
    return name, block, data


def _length(v):
    return math.sqrt(sum(v[c] ** 2 for c in 'xyz'))


class TestNfs2TrackSpatialEdits(unittest.TestCase):
    def test_terrain_vertices_are_the_own_vertices_in_the_world(self):
        name, block, data = _read()
        blocks = trk_blocks(data)
        handles = block.spatial_handles(data, 'terrain_vertex', [1])
        _, _, b1 = blocks[1]
        self.assertEqual(len(handles), len(b1['vertices']) - b1['nv8'])
        first = handles[0]
        self.assertEqual(first['id'], f'1/{b1["nv8"]}')
        self.assertEqual(first['position'], to_export(vertex_world(data, b1, 1, b1['nv8'])))

    def test_a_vertex_move_takes_its_copy_in_the_previous_block_along(self):
        name, block, data = _read()
        blocks = trk_blocks(data)
        _, _, b0 = blocks[0]
        _, _, b1 = blocks[1]
        # a vertex of block 1 with a copy among block 0's first nv8 (relative to block 1)
        copies = {
            j: i
            for j in range(b0['nv8'])
            for i in range(b1['nv8'], len(b1['vertices']))
            if vertex_world(data, b0, 0, j) == vertex_world(data, b1, 1, i)
        }
        self.assertTrue(copies)
        j, i = next(iter(copies.items()))
        handle = block.spatial_handle(data, 'terrain_vertex', f'1/{i}')
        target = [handle['position'][0], handle['position'][1], handle['position'][2] + 2]
        changes, handles = apply_spatial_moves(
            name, block, data, 'terrain_vertex', [{'id': f'1/{i}', 'position': target, 'rotation': None}]
        )
        self.assertEqual(handles[0]['position'], target)
        self.assertEqual(len(changes), 2)
        self.assertEqual(vertex_world(data, b0, 0, j), vertex_world(data, b1, 1, i))

    def test_a_vertex_move_takes_its_copies_in_its_own_block_and_the_next_one_along(self):
        name, block, data = _read()
        blocks = trk_blocks(data)
        _, _, b1 = blocks[1]
        _, _, b2 = blocks[2]
        # every track has copies among a block's own vertices, TR08 among the own vertices of the next block too:
        # vertex 30 of block 1 made a copy of its vertex 20, vertex 40 of block 2 (relative to block 2) too
        b1['vertices'][30] = dict(b1['vertices'][20])
        place = vertex_world(data, b1, 1, 20)
        base = data['block_positions'][2]
        b2['vertices'][40] = {c: place[c] - base[c] for c in 'xyz'}
        self.assertEqual(vertex_world(data, b2, 2, 40), place)
        handle = block.spatial_handle(data, 'terrain_vertex', '1/20')
        target = [handle['position'][0], handle['position'][1], handle['position'][2] + 2]
        changes, _ = apply_spatial_moves(
            name, block, data, 'terrain_vertex', [{'id': '1/20', 'position': target, 'rotation': None}]
        )
        self.assertEqual(
            sorted(c['id'].split('__')[-1] for c in changes),
            sorted(
                f'superblocks/{s}/blocks/{k}/vertices/{v}'
                for (s, k, _), v in ((blocks[1], 20), (blocks[1], 30), (blocks[2], 40))
            ),
        )
        for b, v in ((1, 30), (2, 40)):
            self.assertEqual(to_export(vertex_world(data, blocks[b][2], b, v)), target)

    def test_vertices_swapped_in_one_change_keep_their_copies_apart(self):
        # vertices 20 and 21 of block 1, with copies 30 and 31, change places in one change (a turn of a symmetric
        # selection): the copies are found where the vertices were before the change, not where an earlier move of it
        # put them
        name, block, data = _read()
        _, _, b1 = trk_blocks(data)[1]
        b1['vertices'][30] = dict(b1['vertices'][20])
        b1['vertices'][31] = dict(b1['vertices'][21])
        place_20 = block.spatial_handle(data, 'terrain_vertex', '1/20')['position']
        place_21 = block.spatial_handle(data, 'terrain_vertex', '1/21')['position']
        self.assertNotEqual(place_20, place_21)
        apply_spatial_moves(
            name,
            block,
            data,
            'terrain_vertex',
            [
                {'id': '1/20', 'position': place_21, 'rotation': None},
                {'id': '1/21', 'position': place_20, 'rotation': None},
            ],
        )
        self.assertEqual(to_export(vertex_world(data, b1, 1, 30)), place_21)
        self.assertEqual(to_export(vertex_world(data, b1, 1, 31)), place_20)
        self.assertEqual(to_export(vertex_world(data, b1, 1, 21)), place_20)

    def test_a_special_props_track_object_moves_with_it(self):
        name, block, data = _read()
        props = block.spatial_handles(data, 'prop', [1])
        special = next(
            h
            for h in props
            if trk_blocks(data)[1][2]['extrablocks'][int(h['id'].split('/')[1])]['data_records']['data'][
                int(h['id'].split('/')[2])
            ]['type']
            == 'special_prop'
        )
        target = [special['position'][0] + 1, special['position'][1] - 2, special['position'][2]]
        apply_spatial_moves(name, block, data, 'prop', [{'id': special['id'], 'position': target, 'rotation': None}])
        _, e, r = (int(x) for x in special['id'].split('/'))
        b1 = trk_blocks(data)[1][2]
        record = b1['extrablocks'][e]['data_records']['data'][r]
        objects = next(eb for eb in b1['extrablocks'] if eb['type'] == 'track_objects')['data_records']['data']
        obj = objects[record['position']['data']['special_idx']]
        self.assertEqual(to_export(record['position']['data']['position']), target)
        self.assertEqual(to_export(obj['position']), target)
        self.assertEqual(special['match'], {'prop_id': special['id']})

    def test_the_road_and_track_props_are_the_cols(self):
        name, block, data = _read()
        col_id = block.spatial_edit_resource(name, 'road_point')
        self.assertTrue(col_id.endswith('NFS2_TR02_CUT.COL'))
        self.assertEqual(block.spatial_edit_resource(name, 'col_prop'), col_id)
        self.assertEqual(block.spatial_edit_resource(name, 'prop'), name)
        (_, col_block, col_data), _ = require_resource(col_id)
        handles = col_block.spatial_handles(col_data, 'road_point', [2])
        self.assertEqual([h['id'] for h in handles], [str(n) for n in range(16, 24)])
        props = col_block.spatial_handles(col_data, 'col_prop')
        self.assertEqual(len(props), 2)
        self.assertTrue({h['chunk'] for h in props} <= {0, 1, 2})
        self.assertEqual(props[0]['match'], {'col_prop_id': props[0]['id']})
        target = [props[0]['position'][0] + 4, props[0]['position'][1], props[0]['position'][2]]
        _, moved = apply_spatial_moves(
            col_id, col_block, col_data, 'col_prop', [{'id': props[0]['id'], 'position': target, 'rotation': None}]
        )
        self.assertEqual(moved[0]['position'], target)

    def test_a_slice_move_turns_the_slices_vectors_to_the_next_ones(self):
        name, block, data = _read()
        col_id = block.spatial_edit_resource(name, 'road_point')
        (_, col_block, col_data), _ = require_resource(col_id)
        _, slices = collision_slices(col_data)
        handle = col_block.spatial_handle(col_data, 'road_point', '10')
        # a no-op move (float32 noise) changes nothing
        noise = [handle['position'][0] + 1e-5, handle['position'][1], handle['position'][2]]
        changes, _ = apply_spatial_moves(
            col_id, col_block, col_data, 'road_point', [{'id': '10', 'position': noise, 'rotation': None}]
        )
        self.assertEqual(changes, [])
        target = [handle['position'][0] + 3, handle['position'][1], handle['position'][2] + 1]
        changes, _ = apply_spatial_moves(
            col_id, col_block, col_data, 'road_point', [{'id': '10', 'position': target, 'rotation': None}]
        )
        self.assertEqual(to_export(slices[10]['position']), target)
        for m in (9, 10):
            s, following = slices[m], slices[m + 1]
            to_next = [following['position'][c] - s['position'][c] for c in 'xyz']
            cos = (
                sum(to_next[k] * s['forward'][c] for k, c in enumerate('xyz'))
                / _length(s['forward'])
                / math.sqrt(sum(x * x for x in to_next))
            )
            self.assertGreater(cos, 0.999)
            # an orthonormal frame, as the game's slices: right across the road, normal = forward x right
            self.assertAlmostEqual(sum(s['forward'][c] * s['right'][c] for c in 'xyz'), 0, delta=0.02)
            self.assertAlmostEqual(_length(s['right']), 127 / 128, delta=0.02)
            self.assertGreater(s['normal']['y'], 0.9)

    def _turn(self, name, block, data, handle, degrees):
        """The prop of `handle` turned by `degrees` around the vertical (export z), staying where it is"""
        half = math.radians(degrees) / 2
        turn = [0.0, 0.0, math.sin(half), math.cos(half)]
        x, y, z, w = handle['rotation']
        # turn * rotation
        rotation = [
            turn[3] * x - turn[2] * y,
            turn[3] * y + turn[2] * x,
            turn[3] * z + turn[2] * w,
            turn[3] * w - turn[2] * z,
        ]
        changes, moved = apply_spatial_moves(
            name, block, data, 'prop', [{'id': handle['id'], 'position': handle['position'], 'rotation': rotation}]
        )
        return changes, moved[0], rotation

    def _assert_same_rotation(self, a, b):
        # q and -q are the same rotation
        self.assertAlmostEqual(abs(sum(a[k] * b[k] for k in range(4))), 1, delta=1e-3)

    def test_a_turned_static_prop_becomes_animated_and_turns_again(self):
        name, block, data = _read()
        handle = block.spatial_handle(data, 'prop', '0/3/2')
        self.assertEqual(handle['rotation'], [0.0, 0.0, 0.0, 1.0])
        changes, moved, rotation = self._turn(name, block, data, handle, 90)
        # one change: the record
        self.assertEqual(len(changes), 1)
        record = trk_blocks(data)[0][2]['extrablocks'][3]['data_records']['data'][2]
        self.assertEqual(record['type'], 'animated_prop')
        frames = record['position']['data']['frames']
        self.assertEqual(len(frames), 2)
        self.assertEqual(frames[0], frames[1])
        self.assertEqual(moved['position'], handle['position'])
        self._assert_same_rotation(moved['rotation'], rotation)
        # the game's axes: a turn around the vertical is one around y
        self.assertAlmostEqual(abs(frames[0]['orientation']['y']), math.sqrt(0.5), delta=1e-3)
        # turned again: the keyframes' quaternions
        changes, moved, rotation = self._turn(name, block, data, moved, 90)
        self._assert_same_rotation(moved['rotation'], rotation)
        self.assertAlmostEqual(abs(frames[0]['orientation']['y']), 1, delta=1e-3)
        # the TRK writes it and reads it back
        written = block.pack(data)
        again = block.unpack_from_bytes(written)
        self.assertEqual(again['superblocks'][0]['blocks'][0]['extrablocks'][3]['data_records']['data'][2], record)

    def test_a_turned_special_prop_turns_its_model_a_copy_when_shared(self):
        name, block, data = _read()
        b1 = trk_blocks(data)[1][2]
        props = b1['extrablocks'][3]['data_records']['data']
        models = b1['extrablocks'][2]['data_records']['data']
        self.assertEqual([p['type'] for p in props], ['special_prop', 'special_prop'])
        # model 7 used by the first special prop only: turned in place
        handle = block.spatial_handle(data, 'prop', '1/3/0')
        before = [dict(v) for v in models[7]['vertices']]
        self._turn(name, block, data, handle, 90)
        self.assertEqual(props[0]['prop_descr_idx'], 7)
        self.assertEqual(len(models), 11)
        # export z up: the game's x / z plane turns, y stays
        self.assertEqual([v['y'] for v in models[7]['vertices']], [v['y'] for v in before])
        self.assertNotEqual(models[7]['vertices'], before)
        # model 8 shared with the other special prop: a turned copy for the first one
        props[1]['prop_descr_idx'] = 8
        props[0]['prop_descr_idx'] = 8
        shared = [dict(v) for v in models[8]['vertices']]
        handle = block.spatial_handle(data, 'prop', '1/3/0')
        changes, _, _ = self._turn(name, block, data, handle, 45)
        # the list with the copy appended
        models = b1['extrablocks'][2]['data_records']['data']
        self.assertEqual(len(models), 12)
        self.assertEqual(props[0]['prop_descr_idx'], 11)
        self.assertEqual(props[1]['prop_descr_idx'], 8)
        self.assertEqual(models[8]['vertices'], shared)
        self.assertNotEqual(models[11]['vertices'], shared)
        self.assertEqual(props[0]['type'], 'special_prop')

    def test_sound_sources_and_type_10_points_are_handles(self):
        from resources.eac.maps.nfs_common import ColExtraBlock

        # a block's sound source (TR05 block 4: sample 1, played all the time) and a type 10 point, as the TRKs have
        sound = struct.pack('<3i2H', int(154.76 * 65536), int(1.5 * 65536), int(512.89 * 65536), 1, 0)
        records = {}
        for kind, type_id in (('sound', 17), ('point_10', 10)):
            raw = struct.pack('<IBBH', 8 + len(sound), type_id, 0, 1) + sound
            extrablock = ColExtraBlock().unpack_from_bytes(raw)
            self.assertEqual(ColExtraBlock().pack(extrablock), raw)
            records[kind] = extrablock['data_records']['data'][0]
        self.assertEqual(records['sound']['sound'], 1)
        self.assertEqual(records['sound']['mode'], 0)
        self.assertAlmostEqual(records['point_10']['position']['z'], 512.89, delta=1e-4)
        name, block, data = _read()
        b1 = trk_blocks(data)[1][2]
        b1['extrablocks'].append(ColExtraBlock().unpack_from_bytes(struct.pack('<IBBH', 24, 17, 0, 1) + sound))
        e = len(b1['extrablocks']) - 1
        handles = block.spatial_handles(data, 'sound', [1])
        self.assertEqual([h['id'] for h in handles], [f'1/{e}/0'])
        self.assertEqual(block.spatial_handles(data, 'point_10', [1]), [])
        target = [handles[0]['position'][0] + 2, handles[0]['position'][1], handles[0]['position'][2] + 1]
        changes, moved = apply_spatial_moves(
            name, block, data, 'sound', [{'id': handles[0]['id'], 'position': target, 'rotation': None}]
        )
        self.assertEqual(len(changes), 1)
        self.assertEqual(moved[0]['position'], target)


class TestNfs2TrackChunkExport(unittest.TestCase):
    def test_chunks_layout_and_fingerprints(self):
        name, block, data = _read()
        serializer = get_serializer(block, data)
        with tempfile.TemporaryDirectory() as path:
            result = serializer.serialize_chunks(data, path, name, block, [0, 1])
            self.assertEqual(result['chunk_count'], 3)
            self.assertEqual(sorted(result['chunks']), [0, 1])
            self.assertTrue(all(os.path.isfile(f) for c in result['chunks'].values() for f in c['files']))
            self.assertTrue(any(f.endswith('terrain_chunk_1_extra.json') for f in result['chunks'][1]['files']))
            route = json.load(open(result['files'][0]))
            self.assertEqual(len(route['chunks']), 3)
            self.assertEqual(len(route['points']), 24)
            self.assertEqual(route['points'][9]['block'], 1)
            # the props carry the handles' ids
            with open(next(f for f in result['chunks'][1]['files'] if f.endswith('_extra.json'))) as f:
                props = [d['properties'] for d in json.load(f)['dummies']]
            self.assertTrue(any('prop_id' in p for p in props))

            before = serializer.chunk_fingerprints(data, name)
            # a vertex of block 2 only (no copy elsewhere: the copies are in block 1's first nv8)
            b2 = trk_blocks(data)[2][2]
            handle = block.spatial_handle(data, 'terrain_vertex', f'2/{len(b2["vertices"]) - 1}')
            apply_spatial_moves(
                name,
                block,
                data,
                'terrain_vertex',
                [{'id': handle['id'], 'position': [p + 1 for p in handle['position']], 'rotation': None}],
            )
            after = serializer.chunk_fingerprints(data, name)
            self.assertEqual([before[i] != after[i] for i in range(3)], [False, False, True])
            # a slice of block 0 changes its chunk (the road lines lie on the slices)
            col_id = block.spatial_edit_resource(name, 'road_point')
            (_, col_block, col_data), _ = require_resource(col_id)
            slice_handle = col_block.spatial_handle(col_data, 'road_point', '3')
            apply_spatial_moves(
                col_id,
                col_block,
                col_data,
                'road_point',
                [
                    {
                        'id': '3',
                        'position': [slice_handle['position'][0] + 1] + slice_handle['position'][1:],
                        'rotation': None,
                    }
                ],
            )
            moved = serializer.chunk_fingerprints(data, name)
            self.assertEqual([after[i] != moved[i] for i in range(3)], [True, False, False])
            # only the outdated loaded chunk is written again
            again = serializer.serialize_chunks(data, path, name, block, [0, 1])
            self.assertNotEqual(again['chunks'][0]['fingerprint'], result['chunks'][0]['fingerprint'])
            self.assertEqual(again['chunks'][1]['fingerprint'], result['chunks'][1]['fingerprint'])

    def test_a_prop_whose_type_was_changed_alone_is_left_out_not_the_chunk(self):
        # the GUI's Data view can set a prop's `type` without its position (whose block the type picks): the chunk is
        # written without that prop, its other props and the prop handles stay
        name, block, data = _read()
        holder = trk_blocks(data)[1][2]
        records = [
            r
            for eb in holder['extrablocks']
            if eb['type'] in ('props_7', 'props_18')
            for r in eb['data_records']['data']
            if r['type'] == 'static_prop'
        ]
        props_before = len(block.spatial_handles(data, 'prop', [1]))
        records[0]['type'] = 'animated_prop'
        serializer = get_serializer(block, data)
        with tempfile.TemporaryDirectory() as path:
            result = serializer.serialize_chunks(data, path, name, block, [1])
            self.assertTrue(all(os.path.isfile(f) for f in result['chunks'][1]['files']))
        self.assertEqual(len(block.spatial_handles(data, 'prop', [1])), props_before - 1)

    def test_the_prop_type_is_shown_as_picking_the_positions_block(self):
        from resources.eac.maps.nfs_common import PropExtraDataRecord

        fields = {f['name']: f['schema'] for f in PropExtraDataRecord().schema['fields']}
        self.assertEqual(fields['position']['enum_field'], 'type')
