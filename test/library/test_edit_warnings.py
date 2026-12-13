import os
import shutil
import struct
import tempfile
import types
import unittest
import unittest.mock

from library import require_resource
from library.edit_warnings import edit_warnings
from library.loader import clear_file_cache, require_resource_as
from library.utils.id import path_to_name
from resources.eac.geometries.nfs5 import CrpGeometry
from resources.eac.maps.nfs6_floor import mesh_sim_grid, mesh_sim_normal

SAMPLES = os.path.join(os.path.dirname(__file__), '..', 'samples')


class TestNfs5EditWarnings(unittest.TestCase):
    """The game data of the skid pad sample (`GameData/Track/skidpad.crp` with its `.edg`) the edits leave out of date"""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        folder = os.path.join(self.temp_dir.name, 'GameData', 'Track')
        os.makedirs(folder)
        for name in ('skidpad.crp', 'skidpad.edg', 'animdefs.txt'):
            shutil.copy(os.path.join(SAMPLES, 'nfs5_track', name), folder)
        self.files = [os.path.join(folder, name) for name in ('skidpad.crp', 'skidpad.edg', 'skidpad.jnc')]
        # the skid pad's road spline makes one junction
        with open(self.files[2], 'wb') as f:
            f.write(bytes(36))
        self.id, _, self.data = require_resource_as(path_to_name(self.files[0]), CrpGeometry)

    def tearDown(self):
        for path in self.files:
            clear_file_cache(path)
        self.temp_dir.cleanup()

    def test_nothing_is_out_of_date_in_the_game_s_files(self):
        self.assertEqual(edit_warnings(self.id), [])

    def test_wall_edges_off_the_collision_vertices(self):
        (_, _, edges), _ = require_resource(path_to_name(self.files[1]))
        edges['edges'][0]['p0']['x'] += 5
        edges['edges'][1]['p1']['z'] += 7.3
        warnings = edit_warnings(self.id)
        self.assertEqual([w['title'] for w in warnings], ['Wall edges off the terrain'])
        self.assertIn('2 ends', warnings[0]['detail'])
        self.assertEqual(warnings[0]['file'], self.files[1])

    def test_junction_weights_of_another_count(self):
        with open(self.files[2], 'wb') as f:
            f.write(bytes(72))
        warnings = edit_warnings(self.id)
        self.assertEqual([w['title'] for w in warnings], ['Junction weights ignored'])
        self.assertIn('makes 1 junctions', warnings[0]['detail'])

    def test_junction_records_as_they_are_in_their_tab(self):
        # a record added in the .jnc's tab, not saved
        (_, _, junctions), _ = require_resource(path_to_name(self.files[2]))
        junctions['junctions'].append(dict(junctions['junctions'][0]))
        warnings = edit_warnings(self.id)
        self.assertEqual([w['title'] for w in warnings], ['Junction weights ignored'])
        self.assertIn('has 2 records', warnings[0]['detail'])

    def test_the_junction_weights_picked(self):
        from serializers.geometries import NFS5_TRACK_JUNCTIONS

        other = os.path.join(self.temp_dir.name, 'other.jnc')
        with open(other, 'wb') as f:
            f.write(bytes(108))
        self.files.append(other)
        NFS5_TRACK_JUNCTIONS.pick(self.id, other)
        self.addCleanup(NFS5_TRACK_JUNCTIONS.pick, self.id, None)
        warnings = edit_warnings(self.id)
        self.assertEqual([w['title'] for w in warnings], ['Junction weights ignored'])
        self.assertIn('other.jnc has 3 records', warnings[0]['detail'])
        self.assertEqual(warnings[0]['file'], other)

    def test_a_resource_no_checker_knows(self):
        self.assertIsNone(edit_warnings(path_to_name(os.path.join(SAMPLES, 'AL1.FSH'))))


class TestNfs6EditWarnings(unittest.TestCase):
    """The floors of a synthetic location's compartments (`compNN.viv` mesh.sim) against their normals and grid"""

    def setUp(self):
        from test.resources.eac.test_nfs6_track_edit import TestNfs6RouteEdits, _bigf

        TestNfs6RouteEdits.setUp(self)
        self._bigf = _bigf
        self.location = os.path.dirname(self.level)
        self.vivs = [os.path.join(self.location, f'comp0{n}.viv') for n in (1, 2)]
        for path, x0 in zip(self.vivs, (-50.0, 200.0)):
            self._write_floor(path, x0)

    def tearDown(self):
        from test.resources.eac.test_nfs6_track_edit import TestNfs6RouteEdits

        for path in self.vivs:
            clear_file_cache(path)
        TestNfs6RouteEdits.tearDown(self)

    def _write_floor(self, path, x0, normal_of=mesh_sim_normal):
        # 2 x 10 quads of 25 m over the compartment's half of the square, as the game's files: normals and grid
        quads = [
            [(x, 5.0, -z), (x + 25, 5.0, -z), (x + 25, 5.0, -z - 25), (x, 5.0, -z - 25)]
            for x in (x0 + 25 * i for i in range(10))
            for z in (-50.0 + 250 * j for j in range(2))
        ]
        raw = struct.pack('<II', len(quads), 0)
        for corners in quads:
            raw += b''.join(struct.pack('<3f', *c) for c in corners) + bytes(4)
            raw += struct.pack('<3h', *normal_of(corners)) + bytes(6)
        raw += mesh_sim_grid(quads, [False] * len(quads))
        with open(path, 'wb') as f:
            f.write(self._bigf([('mesh.sim', raw)]))
        clear_file_cache(path)
        return raw

    def test_nothing_is_out_of_date_in_floors_as_the_game_s(self):
        self.assertEqual(edit_warnings(self.id), [])

    def test_floor_grid_out_of_date(self):
        raw = self._write_floor(self.vivs[1], 200.0)
        (_, _, data), _ = require_resource(path_to_name(self.vivs[1]))
        # a corner moved without the grid: the grid of the floor in memory no longer lists its quad there
        moved = bytearray(raw)
        struct.pack_into('<f', moved, 8, -300.0)
        data['children'][0]['item']['data'] = bytes(moved)
        warnings = edit_warnings(self.id)
        self.assertEqual([w['title'] for w in warnings], ['Floor grid out of date'])
        self.assertEqual(warnings[0]['file'], self.vivs[1])
        self.assertIn('comp02.viv', warnings[0]['detail'])

    def test_a_failing_checker_gives_no_section(self):
        from library import edit_warnings as module

        def fail(resource_id, block, data):
            raise ValueError('broken')

        with unittest.mock.patch.dict(module.CHECKERS, {'Nfs6AiPaths': [fail]}):
            with self.assertLogs(level='ERROR'):
                self.assertIsNone(edit_warnings(self.id))

    def test_a_failing_checker_keeps_the_others_warnings(self):
        from library import edit_warnings as module

        def fail(resource_id, block, data):
            raise ValueError('broken')

        def warn(resource_id, block, data):
            return [{'title': 'Out of date', 'detail': '', 'file': ''}]

        with unittest.mock.patch.dict(module.CHECKERS, {'Nfs6AiPaths': [fail, warn]}):
            with self.assertLogs(level='ERROR'):
                self.assertEqual([w['title'] for w in edit_warnings(self.id)], ['Out of date'])


if __name__ == '__main__':
    unittest.main()


class TestBlackBoxDiskInstances(unittest.TestCase):
    """The instances of a scenery as the stream file on disk has them, kept once per file and scenery"""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        # NFSU section B36: its scenery chunk at 0x60
        self.path = os.path.join(self.temp_dir.name, 'STREAML1RA.BUN')
        shutil.copy(os.path.join(SAMPLES, 'NFSU_B36.BUN'), self.path)
        self.world = types.SimpleNamespace(
            stream_path=self.path,
            index=types.SimpleNamespace(offsets={0: 0x60}),
            game=types.SimpleNamespace(game='nfsu'),
        )

    def test_a_file_saved_again_keeps_one_entry(self):
        from library.edit_warnings import blackbox

        self.assertEqual(len(blackbox._disk_instances(self.world, 0)), 22)
        mtime = os.stat(self.path).st_mtime_ns
        for saves in (1, 2, 3):
            os.utime(self.path, ns=(mtime + saves * 10**9, mtime + saves * 10**9))
            self.assertEqual(len(blackbox._disk_instances(self.world, 0)), 22)
        self.assertEqual(sum(1 for key in blackbox._DISK_CACHE if key[0] == self.path), 1)

    def test_the_file_read_again_after_a_save(self):
        from library.edit_warnings import blackbox

        before = blackbox._disk_instances(self.world, 0)
        # saved again (unchanged): the instances are read again from the file
        os.utime(self.path, ns=(os.stat(self.path).st_mtime_ns + 10**9,) * 2)
        after = blackbox._disk_instances(self.world, 0)
        self.assertIsNot(before, after)
        self.assertEqual(before, after)


class TestBlackboxPairedInstances(unittest.TestCase):
    def test_a_deleted_instance_moves_no_other_one(self):
        from library.edit_warnings import blackbox

        on_disk = [{'info_index': i, 'position': [i, 0, 0], 'rotation': [0]} for i in range(4)]
        moved = {**on_disk[3], 'position': [9, 0, 0]}
        pairs = blackbox._paired_instances(on_disk, [on_disk[0], on_disk[2], moved])
        changed = [(i, old, new) for i, old, new in pairs if old['position'] != new['position']]
        self.assertEqual(changed, [(2, on_disk[3], moved)])

    def test_a_deleted_and_an_added_instance_move_no_other_one(self):
        from library.edit_warnings import blackbox

        # the count of the disk's: instance 1 deleted, a new one added at the end
        on_disk = [{'info_index': i, 'position': [i, 0, 0], 'rotation': [0]} for i in range(4)]
        added = {'info_index': 7, 'position': [5, 0, 0], 'rotation': [0]}
        pairs = blackbox._paired_instances(on_disk, [on_disk[0], on_disk[2], on_disk[3], added])
        self.assertEqual([(i, old, new) for i, old, new in pairs if old['position'] != new['position']], [])
