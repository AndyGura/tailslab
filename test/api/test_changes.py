import json
import os
import struct
import tempfile
import unittest
from unittest import mock

import library
import library.loader
from api.endpoints.changes_api import ChangesAPI
from api.endpoints.file_api import FileAPI
from api.endpoints.resource_api import ResourceAPI
from library.changes_service import ChangesService
from library.loader import clear_file_cache
from library.read_blocks import BytesBlock, DeclarativeCompoundBlock, UTF8Block
from library.read_blocks.basic import REMAINING
from library.spatial_edit import BytesAt, SpatialEditable


class TestText(DeclarativeCompoundBlock):
    class Fields(DeclarativeCompoundBlock.Fields):
        text = UTF8Block(length=lambda ctx: ctx.read_bytes_remaining)


class TestFrontendChangesWorkflow(unittest.TestCase):
    def setUp(self):
        # Create a temporary directory and a test.txt file inside it
        self.temp_dir = tempfile.TemporaryDirectory()
        self.test_file_path = os.path.join(self.temp_dir.name, 'test.txt')

        # Write initial content to the text file
        with open(self.test_file_path, 'w', encoding='utf-8') as f:
            f.write('Initial Content')

        # Instantiate APIs
        self.file_api = FileAPI(api=None)
        self.changes_api = ChangesAPI(api=None)

        # Monkey-patch probe_block_class to support TestText temporarily for tests
        self.original_probe_block_class = library.loader.probe_block_class

        def patched_probe_block_class(binary_file, file_path=None, resources_to_pick=None):
            if file_path and file_path.endswith('.txt'):
                return TestText
            return self.original_probe_block_class(binary_file, file_path, resources_to_pick)

        library.loader.probe_block_class = patched_probe_block_class
        library.probe_block_class = patched_probe_block_class

    def tearDown(self):
        # Restore the original probe_block_class
        library.loader.probe_block_class = self.original_probe_block_class
        library.probe_block_class = self.original_probe_block_class

        # Clean up cache and ChangesService state
        ChangesService.clear()
        clear_file_cache(self.test_file_path)
        self.temp_dir.cleanup()

    def test_frontend_changes_save_workflow(self):
        # 1. Open the file
        open_res = self.file_api.open_file(self.test_file_path, update_recent_files=False)
        self.assertEqual(open_res['data']['text'], 'Initial Content')
        self.assertIsInstance(library.loader.require_file(self.test_file_path)[1], TestText)

        # 2. Emit first change as frontend
        change1 = {'id': f'{open_res["name"]}__text', 'op': 'set', 'newValue': 'First Change'}
        update_dict1 = {'newLocalRevision': 1, 'newChanges': [change1], 'poppedChanges': 0}
        self.changes_api.on_fe_update(update_dict1)

        # Assert the local in-memory data got updated
        self.assertEqual(library.loader.require_file(self.test_file_path)[2]['text'], 'First Change')
        self.assertEqual(ChangesService.local_revision, 1)

        # 3. Save the file and assert file is correctly updated on disk
        self.file_api.save_file(self.test_file_path)
        with open(self.test_file_path, 'r', encoding='utf-8') as f:
            saved_content1 = f.read()
        self.assertEqual(saved_content1, 'First Change')

        # 4. Emit second change as frontend
        change2 = {'id': f'{open_res["name"]}__text', 'op': 'set', 'newValue': 'Second Change'}
        update_dict2 = {'newLocalRevision': 2, 'newChanges': [change2], 'poppedChanges': 0}
        self.changes_api.on_fe_update(update_dict2)

        # Assert the local in-memory data got updated
        self.assertEqual(library.loader.require_file(self.test_file_path)[2]['text'], 'Second Change')
        self.assertEqual(ChangesService.local_revision, 2)

        # 5. Save the file again and assert file is correctly updated on disk again
        self.file_api.save_file(self.test_file_path)
        with open(self.test_file_path, 'r', encoding='utf-8') as f:
            saved_content2 = f.read()
        self.assertEqual(saved_content2, 'Second Change')

    def _linked_file(self, text='Linked'):
        linked_path = os.path.join(self.temp_dir.name, 'linked.txt')
        with open(linked_path, 'w', encoding='utf-8') as f:
            f.write(text)
        self.addCleanup(clear_file_cache, linked_path)
        return linked_path

    @staticmethod
    def _read(path):
        with open(path, 'r', encoding='utf-8') as f:
            return f.read()

    def test_save_writes_only_its_file(self):
        # a track editor changes a linked file (the props of a COL file) besides the one open: the GUI opens it in a
        # tab of its own, saved from there
        linked_path = self._linked_file()
        open_res = self.file_api.open_file(self.test_file_path, update_recent_files=False)
        linked_name, _, _ = library.loader.require_file(linked_path)
        changes = [
            {'id': f'{open_res["name"]}__text', 'op': 'set', 'oldValue': 'Initial Content', 'newValue': 'Open Changed'},
            {'id': f'{linked_name}__text', 'op': 'set', 'oldValue': 'Linked', 'newValue': 'Linked Changed'},
        ]
        self.changes_api.on_fe_update(
            {'newLocalRevision': 1, 'newChanges': [{'id': '', 'op': 'bundle', 'changes': changes}], 'poppedChanges': 0}
        )
        self.assertEqual(ChangesService.unsaved_files(), {open_res['name'], linked_name})
        # the linked file's tree with the change stays cached whatever other files are read meanwhile
        self.assertIn(linked_name, library.loader.pinned_files)

        self.file_api.save_file(self.test_file_path)
        self.assertEqual(self._read(self.test_file_path), 'Open Changed')
        self.assertEqual(self._read(linked_path), 'Linked')
        self.assertEqual(self.changes_api.changes_state(), {'local_revision': 1, 'unsaved_files': [linked_name]})

        # its tab shows the change, its save writes it
        self.assertEqual(
            self.file_api.open_file(linked_path, update_recent_files=False)['data']['text'], 'Linked Changed'
        )
        self.file_api.save_file(linked_path)
        self.assertEqual(self._read(linked_path), 'Linked Changed')
        self.assertEqual(ChangesService.unsaved_files(), set())

        # an undo of the change of both files makes both differ from the disk again
        self.changes_api.on_fe_update({'newLocalRevision': 0, 'newChanges': [], 'poppedChanges': 0})
        self.assertEqual(ChangesService.unsaved_files(), {open_res['name'], linked_name})

    def test_saved_points_are_per_file(self):
        linked_path = self._linked_file()
        name = self.file_api.open_file(self.test_file_path, update_recent_files=False)['name']
        linked_name = self.file_api.open_file(linked_path, update_recent_files=False)['name']

        def change(file_name, old, new):
            return {'id': f'{file_name}__text', 'op': 'set', 'oldValue': old, 'newValue': new}

        self.changes_api.on_fe_update(
            {'newLocalRevision': 1, 'newChanges': [change(name, 'Initial Content', 'A')], 'poppedChanges': 0}
        )
        self.changes_api.on_fe_update(
            {'newLocalRevision': 2, 'newChanges': [change(linked_name, 'Linked', 'B')], 'poppedChanges': 0}
        )
        self.file_api.save_file(self.test_file_path)
        self.assertEqual(ChangesService.unsaved_files(), {linked_name})
        # undoing the linked file's change: only it was changed after the save, and it is back to its disk
        self.changes_api.on_fe_update({'newLocalRevision': 1, 'newChanges': [], 'poppedChanges': 0})
        self.assertEqual(ChangesService.unsaved_files(), set())
        # a new change after an undo of the saved one: the file saved with it differs from the disk for good
        self.changes_api.on_fe_update({'newLocalRevision': 0, 'newChanges': [], 'poppedChanges': 0})
        self.assertEqual(ChangesService.unsaved_files(), {name})
        self.changes_api.on_fe_update(
            {'newLocalRevision': 1, 'newChanges': [change(linked_name, 'Linked', 'C')], 'poppedChanges': 2}
        )
        self.assertEqual(ChangesService.unsaved_files(), {name, linked_name})
        self.assertEqual(ChangesService.saved_revisions[name], None)

    def test_closing_a_tab_forgets_its_changes(self):
        linked_path = self._linked_file()
        name = self.file_api.open_file(self.test_file_path, update_recent_files=False)['name']
        linked_name = self.file_api.open_file(linked_path, update_recent_files=False)['name']
        bundle = {
            'id': '',
            'op': 'bundle',
            'changes': [
                {'id': f'{name}__text', 'op': 'set', 'oldValue': 'Initial Content', 'newValue': 'A'},
                {'id': f'{linked_name}__text', 'op': 'set', 'oldValue': 'Linked', 'newValue': 'B'},
            ],
        }
        linked_only = {'id': f'{linked_name}__text', 'op': 'set', 'oldValue': 'B', 'newValue': 'C'}
        self.changes_api.on_fe_update({'newLocalRevision': 2, 'newChanges': [bundle, linked_only], 'poppedChanges': 0})
        self.file_api.close_file(linked_path)
        self.assertNotIn(linked_name, self.file_api.open_files)
        self.assertNotIn(linked_name, library.loader.pinned_files)
        self.assertEqual(self._read(linked_path), 'Linked')
        # the change of both files keeps the open file's part, undoable
        self.assertEqual(ChangesService.local_revision, 1)
        self.assertEqual([c['id'] for c in ChangesService.changes[0]['changes']], [f'{name}__text'])
        self.assertEqual(ChangesService.unsaved_files(), {name})
        self.changes_api.on_fe_update({'newLocalRevision': 0, 'newChanges': [], 'poppedChanges': 0})
        self.assertEqual(library.loader.require_file(self.test_file_path)[2]['text'], 'Initial Content')
        self.assertEqual(ChangesService.unsaved_files(), set())
        # opened again, it is the disk's
        self.assertEqual(self.file_api.open_file(linked_path, update_recent_files=False)['data']['text'], 'Linked')

    def test_reload_from_disk_forgets_the_files_changes(self):
        name = self.file_api.open_file(self.test_file_path, update_recent_files=False)['name']
        self.changes_api.on_fe_update(
            {
                'newLocalRevision': 1,
                'newChanges': [{'id': f'{name}__text', 'op': 'set', 'oldValue': 'Initial Content', 'newValue': 'A'}],
                'poppedChanges': 0,
            }
        )
        res = self.file_api.open_file(self.test_file_path, force_reload=True, update_recent_files=False)
        self.assertEqual(res['data']['text'], 'Initial Content')
        self.assertEqual(ChangesService.changes, [])
        self.assertEqual(ChangesService.unsaved_files(), set())


class TestSaveAsWrites(unittest.TestCase):
    """ "Save as race / track" writes other files than the opened one: never one open in a tab, a copy of one open in a
    tab is its data in memory"""

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.file_api = FileAPI(api=None)
        original = library.loader.probe_block_class

        def probe(binary_file, file_path=None, resources_to_pick=None):
            if file_path and file_path.endswith('.txt'):
                return TestText
            return original(binary_file, file_path, resources_to_pick)

        library.loader.probe_block_class = probe
        library.probe_block_class = probe
        self.addCleanup(setattr, library.loader, 'probe_block_class', original)
        self.addCleanup(setattr, library, 'probe_block_class', original)
        self.addCleanup(ChangesService.clear)

    def _file(self, name, text):
        path = os.path.join(self.temp_dir.name, name)
        with open(path, 'w', encoding='utf-8') as f:
            f.write(text)
        self.addCleanup(clear_file_cache, path)
        return path

    def test_a_file_open_in_a_tab_is_not_written_over(self):
        from library.loader import copy_game_file, write_game_file

        open_path = self._file('open.txt', 'Open')
        source = self._file('source.txt', 'Source')
        self.file_api.open_file(open_path, update_recent_files=False)
        with self.assertRaisesRegex(Exception, 'open in a tab'):
            write_game_file(open_path, b'other')
        with self.assertRaisesRegex(Exception, 'open in a tab'):
            copy_game_file(source, open_path)
        with open(open_path, encoding='utf-8') as f:
            self.assertEqual(f.read(), 'Open')

    def test_a_copy_of_a_file_open_in_a_tab_is_its_data_in_memory(self):
        from library.loader import copy_game_file

        source = self._file('source.txt', 'Source')
        target = os.path.join(self.temp_dir.name, 'target.txt')
        name = self.file_api.open_file(source, update_recent_files=False)['name']
        ChangesAPI(api=None).on_fe_update(
            {
                'newLocalRevision': 1,
                'newChanges': [{'id': f'{name}__text', 'op': 'set', 'oldValue': 'Source', 'newValue': 'Edited'}],
                'poppedChanges': 0,
            }
        )
        copy_game_file(source, target)
        with open(target, encoding='utf-8') as f:
            self.assertEqual(f.read(), 'Edited')
        clear_file_cache(target)


class TestVertexBytes(SpatialEditable, DeclarativeCompoundBlock):
    """A model keeping its vertices (three 32-bit floats each) in raw bytes, edited with `BytesAt` values"""

    class Fields(DeclarativeCompoundBlock.Fields):
        raw = BytesBlock(length=REMAINING)

    def spatial_handle(self, read_data, kind, handle_id):
        return {'id': handle_id, 'position': list(struct.unpack_from('<3f', read_data['raw'], int(handle_id) * 12))}

    def spatial_move(self, read_data, kind, handle_id, position, rotation):
        return {'raw': BytesAt(int(handle_id) * 12, struct.pack('<3f', *position))}


class TestBytesEditsReachTheGui(unittest.TestCase):
    """Spatial edits of a model keeping its vertices in raw bytes: the data holds bytes, which the GUI gets, and a
    change the GUI can't be sent leaves the data and the history as they were"""

    ORIGINAL = struct.pack('<6f', 0, 0, 0, 1, 1, 1)

    def setUp(self):
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        self.path = os.path.join(temp_dir.name, 'model.vtx')
        with open(self.path, 'wb') as f:
            f.write(self.ORIGINAL)
        self.addCleanup(clear_file_cache, self.path)
        self.file_api = FileAPI(api=None)
        self.resource_api = ResourceAPI(api=None)
        self.changes_api = ChangesAPI(api=None)
        original = library.loader.probe_block_class

        def probe(binary_file, file_path=None, length=None, resources_to_pick=None):
            if file_path and file_path.endswith('.vtx'):
                return TestVertexBytes
            return original(binary_file, file_path, length, resources_to_pick)

        library.loader.probe_block_class = probe
        library.probe_block_class = probe
        self.addCleanup(setattr, library.loader, 'probe_block_class', original)
        self.addCleanup(setattr, library, 'probe_block_class', original)
        self.addCleanup(ChangesService.clear)
        # the GUI's bridge: JSON of what it is sent
        self.bridge = mock.Mock()
        self.bridge.on_append_changes.side_effect = json.dumps
        self.addCleanup(setattr, ChangesService, 'ws_instance', ChangesService.ws_instance)
        ChangesService.ws_instance = self.bridge
        self.name = self.file_api.open_file(self.path, update_recent_files=False)['name']

    def _data(self):
        return library.loader.require_file(self.path)[2]

    def _move(self, position):
        return self.resource_api.spatial_move(
            self.name, 'vertex', [{'id': '1', 'position': position, 'rotation': None}]
        )

    def _fe_revision(self, revision):
        self.changes_api.on_fe_update({'newLocalRevision': revision, 'newChanges': [], 'poppedChanges': 0})

    def test_a_bytes_edit_goes_to_the_gui_and_back(self):
        moved = struct.pack('<6f', 0, 0, 0, 2, 3, 4)
        self.assertEqual(self._move([2, 3, 4])['handles'][0]['position'], [2, 3, 4])
        self.assertEqual(self.bridge.on_append_changes.call_count, 1)
        self.assertIs(type(self._data()['raw']), bytes)
        self.assertEqual(self._data()['raw'], moved)
        # its tab opened again (a page reload, Recent files) gets the data
        json.dumps(self.file_api.open_file(self.path, update_recent_files=False))
        # undone and redone by the GUI
        self._fe_revision(0)
        self.assertIs(type(self._data()['raw']), bytes)
        self.assertEqual(self._data()['raw'], self.ORIGINAL)
        self._fe_revision(1)
        self.assertIs(type(self._data()['raw']), bytes)
        json.dumps(self.file_api.open_file(self.path, update_recent_files=False))
        self.file_api.save_file(self.path)
        with open(self.path, 'rb') as f:
            self.assertEqual(f.read(), moved)

    def test_a_file_a_change_the_gui_cant_be_sent_pinned_is_let_go(self):
        # a file of no tab (a track editor's linked file): its tree stays in the cache only while it has changes
        self.file_api.close_file(self.path)
        self.assertNotIn(self.name, library.loader.pinned_files)
        self.bridge.on_append_changes.side_effect = TypeError('not JSON serializable')
        with self.assertRaises(TypeError):
            self._move([5, 6, 7])
        self.assertEqual(self._data()['raw'], self.ORIGINAL)
        self.assertNotIn(self.name, library.loader.pinned_files)

    def test_a_tab_s_file_stays_pinned_after_a_change_the_gui_cant_be_sent(self):
        self.assertIn(self.name, library.loader.pinned_files)
        self.bridge.on_append_changes.side_effect = TypeError('not JSON serializable')
        with self.assertRaises(TypeError):
            self._move([5, 6, 7])
        self.assertIn(self.name, library.loader.pinned_files)

    def test_a_change_the_gui_cant_be_sent_is_undone(self):
        self._move([2, 3, 4])
        self.file_api.save_file(self.path)
        self._fe_revision(0)
        history = list(ChangesService.changes)
        self.bridge.on_append_changes.side_effect = TypeError('not JSON serializable')
        with self.assertRaises(TypeError):
            self._move([5, 6, 7])
        # the GUI's history: the saved change, undone, to redo
        self.assertEqual(ChangesService.changes, history)
        self.assertEqual(ChangesService.local_revision, 0)
        self.assertEqual(ChangesService.saved_revisions[self.name], 1)
        self.assertEqual(self._data()['raw'], self.ORIGINAL)
        self.assertIs(type(self._data()['raw']), bytes)
        self.assertEqual(ChangesService.unsaved_files(), {self.name})
