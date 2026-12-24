import json
import os
import shutil
import tempfile
import unittest


class TestNfs4Collision(unittest.TestCase):
    """collision.json of an NFS4 FRD (serializers/nfs4_collision.py): what nfs4.exe's road physics reads"""

    def test_collision_json_should_hold_the_polygon_records_in_metres(self):
        from library import require_file
        from serializers.maps import NFS4_TRACK_SCALE
        from serializers.nfs4_collision import nfs4_collision_json

        _, _, data = require_file('test/golden_corpus/NFS4_GT1.FRD')
        result = nfs4_collision_json(data, NFS4_TRACK_SCALE)
        self.assertEqual(result['format_version'], 1)
        self.assertEqual(result['scale'], NFS4_TRACK_SCALE)
        self.assertEqual(len(result['blocks']), len(data['blocks']))
        # no heights.sim: 10 of the file's units per slice (0x439c10); no spdFA.bin: no AI line
        self.assertEqual(result['ceilings'], [13] * len(data['vroad']))
        self.assertIsNone(result['ai'])
        self.assertEqual(sum(b['num_slices'] for b in result['blocks']), len(data['vroad']))
        # the special objects of global chunk 1 (GT1: boards and barrels), at their headers' points, in metres
        specials = [
            (h, o)
            for h, o in zip(data['global_objects_1']['object_headers'], data['global_objects_1']['objects'])
            if h['type'] == 6
        ]
        so = result['special_objects']
        self.assertEqual(len(so), 9 * len(specials))
        self.assertGreater(len(specials), 0)
        for k, (header, xobj) in enumerate(specials):
            special = xobj['special_data']
            self.assertAlmostEqual(so[9 * k], header['pt']['x'] * NFS4_TRACK_SCALE, places=3)
            self.assertAlmostEqual(so[9 * k + 3], special['mass'], places=3)
            self.assertAlmostEqual(so[9 * k + 5], special['collision_dimensions']['y'] * NFS4_TRACK_SCALE, places=3)
            self.assertEqual(so[9 * k + 8], special['material'])
        for header, block, b in zip(data['blocks_headers'], data['blocks'], result['blocks']):
            records = block['polygon_vroad_data']
            self.assertEqual(len(b['polygons']), 4 * len(records))
            self.assertEqual(len(b['cells']), 4 * len(records))
            self.assertEqual(len(b['walls']), len(records))
            self.assertEqual(len(b['surfaces']), len(records))
            self.assertEqual(len(b['vectors']), 6 * len(records))
            self.assertTrue(all(i < len(b['vertices']) // 3 for i in b['polygons']))
            self.assertEqual(b['neighbours'], [n for n in header['neighbors'] if n >= 0])
            self.assertAlmostEqual(b['bounds'][0], header['bounds_min']['x'] * NFS4_TRACK_SCALE, places=3)
            self.assertAlmostEqual(b['bounds'][3], header['bounds_max']['z'] * NFS4_TRACK_SCALE, places=3)
            for k, record in enumerate(records):
                # the polygon's corners in their stored order, times the scale
                corners = block['polygons_high_res_track'][record['polygon']]
                for c, v in enumerate(corners['vertices']):
                    i = b['polygons'][4 * k + c]
                    for axis_i, axis in enumerate('xyz'):
                        self.assertAlmostEqual(
                            b['vertices'][3 * i + axis_i], block['vertices'][v][axis] * NFS4_TRACK_SCALE, places=3
                        )
                self.assertEqual(
                    b['cells'][4 * k : 4 * k + 4],
                    [record['cell_z_min'], record['cell_z_max'], record['cell_x_min'], record['cell_x_max']],
                )
                self.assertEqual(b['walls'][k], sum(1 << e for e, f in enumerate(record['edge_walls']) if f))
                self.assertAlmostEqual(b['vectors'][6 * k + 1] / 32768, record['normal']['y'])

    def test_collision_json_should_take_the_ceilings_and_ai_line(self):
        from library import require_file
        from serializers.nfs4_collision import nfs4_collision_json

        _, _, data = require_file('test/golden_corpus/NFS4_GT1.FRD')
        n = len(data['vroad'])
        heights = {'heights': [7.5] * n}
        spd = {
            'speeds': [40] * ((n + 1) // 2),
            'lanes': [{'lane': 7, 'unk': 0}] * n,
            'line_offsets': [-2.0] * n,
        }
        result = nfs4_collision_json(data, 2.0, heights, spd)
        self.assertEqual(result['ceilings'], [15] * n)
        self.assertEqual(result['ai'], {'speeds': [40] * ((n + 1) // 2), 'lanes': [7] * n, 'line': [-4] * n})
        # a speed file of another track's length is no AI line
        spd['lanes'] = spd['lanes'][:-1]
        self.assertIsNone(nfs4_collision_json(data, 2.0, heights, spd)['ai'])

    def test_sibling_files_that_do_not_load_should_be_reported(self):
        import io
        import struct
        from unittest import mock

        from library.loader import path_to_name
        from serializers.maps import _nfs4_collision_siblings

        def track(tmp, name, heights: bytes = None):
            track_dir = os.path.join(tmp, 'Data', 'Tracks', name)
            os.makedirs(track_dir)
            shutil.copy('test/golden_corpus/NFS4_GT1.FRD', os.path.join(track_dir, 'Tr.frd'))
            if heights is not None:
                # found in any letter case
                with open(os.path.join(track_dir, 'HEIGHTS.SIM'), 'wb') as f:
                    f.write(heights)
            return path_to_name(os.path.join(track_dir, 'Tr.frd'))

        with tempfile.TemporaryDirectory() as tmp, mock.patch('sys.stderr', new_callable=io.StringIO) as stderr:
            # no files: nothing to report
            self.assertEqual(_nfs4_collision_siblings(track(tmp, 'None')), (None, None))
            heights, _ = _nfs4_collision_siblings(track(tmp, 'Good', struct.pack('<4f', 7.5, 7.5, 8, 8)))
            self.assertEqual(heights, {'heights': [7.5, 7.5, 8, 8]})
            self.assertEqual(stderr.getvalue(), '')
            # a file that is there and cannot be read
            self.assertEqual(_nfs4_collision_siblings(track(tmp, 'Broken', b'\x01\x02\x03')), (None, None))
            self.assertIn('HEIGHTS.SIM', stderr.getvalue())
            self.assertIn('not read', stderr.getvalue())

    def test_frd_export_should_write_collision_json(self):
        from library import require_file

        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, 'gt1')
            (name, block, data) = require_file('test/golden_corpus/NFS4_GT1.FRD')
            serializer = block.serializer_class()()
            serializer.patch_settings(
                {
                    'geometry__save_obj': True,
                    'geometry__save_blend': False,
                    'geometry__export_to_gg_web_engine': False,
                    'maps__save_all_lods': False,
                    'maps__save_as_chunked': True,
                    'maps__add_props_to_obj': False,
                }
            )
            shutil.rmtree(out, ignore_errors=True)
            files = serializer.serialize(data, out + '/', name, block)
            collision_file = os.path.join(out, 'collision.json')
            self.assertIn(collision_file, files)
            with open(collision_file) as f:
                self.assertEqual(len(json.load(f)['blocks']), len(data['blocks']))


if __name__ == '__main__':
    unittest.main()
