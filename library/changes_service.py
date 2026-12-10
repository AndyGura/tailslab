from typing import List, Dict, Any, Set

from library import require_resource
from library.utils.id import split_id, split_last_id_part
from library.utils.logging_setup import R
from serializers.misc.json_utils import convert_bytes


def _replace_bytes(parent, key, index: int, old_part, new_part):
    """`old_part` at `index` of the bytes value `parent[key]` replaced by `new_part`: in place in a bytearray (the
    spatial edits of a model keeping its vertices in raw bytes make one, `library/spatial_edit.py`)"""
    value = parent[key]
    if isinstance(value, bytearray):
        value[index : index + len(old_part)] = bytes(new_part)
    else:
        parent[key] = value[:index] + bytes(new_part) + value[index + len(old_part) :]


class ChangeExecutor:
    @classmethod
    def apply_change(cls, change):
        if change['op'] == 'bundle':
            print(f'✏️ bundle....')
            for c in change['changes']:
                cls.apply_change(c)
            return
        (parent_id, id) = split_last_id_part(change['id'])
        (_, _, parent_resource), _ = require_resource(parent_id)
        if isinstance(parent_resource, list):
            id = int(id)
        resource = parent_resource[id]

        if change['op'] == 'set':
            print(f'✏️ {split_id(parent_id)[1]}/{id} = {R.repr(change["newValue"])}')
            if isinstance(parent_resource, list):
                parent_resource[int(id)] = change['newValue']
            else:
                parent_resource[id] = change['newValue']
        elif change['op'] == 'array_insert':
            print(f'✏️ {split_id(parent_id)[1]}/{id} insert item at index {change["index"]}: {R.repr(change["value"])}')
            resource.insert(change['index'], change['value'])
        elif change['op'] == 'array_remove':
            print(f'✏️ {split_id(parent_id)[1]}/{id} remove item at index {change["index"]}')
            del resource[change['index']]
        elif change['op'] == 'array_swap':
            print(f'✏️ {split_id(parent_id)[1]}/{id} swap indexes {change["indexA"]} and {change["indexB"]}')
            (resource[change['indexA']], resource[change['indexB']]) = (
                resource[change['indexB']],
                resource[change['indexA']],
            )
        elif change['op'] == 'binary_delta':
            print(
                f'✏️ {split_id(parent_id)[1]}/{id} binary delta at {change["index"]}: {R.repr(change["oldPart"])} -> {R.repr(change["newPart"])}'
            )
            _replace_bytes(parent_resource, id, change['index'], change['oldPart'], change['newPart'])
        else:
            raise Exception(f'Unsupported operation: {change["op"]}')

    @classmethod
    def revert_change(cls, change):
        if change['op'] == 'bundle':
            print(f'✏️ bundle....')
            for c in change['changes'][::-1]:
                cls.revert_change(c)
            return
        (parent_id, id) = split_last_id_part(change['id'])
        (_, _, parent_resource), _ = require_resource(parent_id)
        if isinstance(parent_resource, list):
            id = int(id)
        resource = parent_resource[id]

        if change['op'] == 'set':
            print(f'✏️ {split_id(parent_id)[1]}/{id} = {R.repr(change["oldValue"])}')
            if isinstance(parent_resource, list):
                parent_resource[int(id)] = change['oldValue']
            else:
                parent_resource[id] = change['oldValue']
        elif change['op'] == 'array_insert':
            print(f'✏️ {split_id(parent_id)[1]}/{id} remove item at index {change["index"]}')
            del resource[change['index']]
        elif change['op'] == 'array_remove':
            print(
                f'✏️ {split_id(parent_id)[1]}/{id} insert item at index {change["index"]}: {R.repr(change["oldValue"])}'
            )
            resource.insert(change['index'], change['oldValue'])
        elif change['op'] == 'array_swap':
            print(f'✏️ {split_id(parent_id)[1]}/{id} swap indexes {change["indexA"]} and {change["indexB"]}')
            (resource[change['indexA']], resource[change['indexB']]) = (
                resource[change['indexB']],
                resource[change['indexA']],
            )
        elif change['op'] == 'binary_delta':
            print(
                f'✏️ {split_id(parent_id)[1]}/{id} binary delta at {change["index"]}: {R.repr(change["newPart"])} -> {R.repr(change["oldPart"])}'
            )
            _replace_bytes(parent_resource, id, change['index'], change['newPart'], change['oldPart'])
        else:
            raise Exception(f'Unsupported operation: {change["op"]}')


def change_files(change) -> Set[str]:
    """The ids of the files a change changes (of every change of a bundle)"""
    if change['op'] == 'bundle':
        return set().union(*(change_files(c) for c in change['changes']))
    return {split_id(change['id'])[0]}


def _pin_unsaved_files():
    """A file with changes stays in the file cache (library/loader.py): its tree holds them until it is saved. A track
    editor changes its linked files too (the props of a COL file)"""
    from library.loader import pin_file
    from library.utils.id import id_to_path

    for name in ChangesService.unsaved_files():
        pin_file(id_to_path(name))


class ChangesService:
    ### list of all changes that have been applied, in the order they were applied
    changes: List[Dict[str, Any]] = []
    ### an index in changes list, that is currently being applied to the data in memory
    local_revision: int = 0
    ### an index in changes list, that is currently being applied to the data on disk
    file_revision: int = 0

    ws_instance = None

    # To be called from web-socket
    @classmethod
    def on_fe_update(cls, update_dict):
        new_local_rev = update_dict['newLocalRevision']
        new_changes = update_dict['newChanges']
        popped_changes = update_dict['poppedChanges']
        if popped_changes > 0:
            new_changes_len = len(cls.changes) - popped_changes
            while new_changes_len < cls.local_revision:
                ChangeExecutor.revert_change(cls.changes[cls.local_revision - 1])
                cls.local_revision -= 1
            cls.changes = cls.changes[:-popped_changes]
        cls.changes.extend(new_changes)
        while new_local_rev < cls.local_revision:
            ChangeExecutor.revert_change(cls.changes[cls.local_revision - 1])
            cls.local_revision -= 1
        while new_local_rev > cls.local_revision:
            ChangeExecutor.apply_change(cls.changes[cls.local_revision])
            cls.local_revision += 1
        _pin_unsaved_files()

    @classmethod
    def append_changes(cls, changes):
        # here we expect appended changes to be already applied to the data
        if cls.local_revision < len(cls.changes):
            cls.changes = cls.changes[: cls.local_revision]
        cls.changes.extend(changes)
        cls.local_revision = len(cls.changes)
        _pin_unsaved_files()
        cls.ws_instance.on_append_changes(convert_bytes(changes))

    @classmethod
    def unsaved_files(cls) -> Set[str]:
        """The ids of the files whose data differs from the disk: changed by the changes between the saved revision and
        the one in memory (made since the save, or undone after it)"""
        lo, hi = sorted((cls.file_revision, cls.local_revision))
        return set().union(*(change_files(c) for c in cls.changes[lo:hi]))

    @classmethod
    def on_file_saved(cls):
        cls.file_revision = cls.local_revision

    @classmethod
    def clear(cls):
        print('clearing changes')
        cls.changes = []
        cls.local_revision = 0
        cls.file_revision = 0
