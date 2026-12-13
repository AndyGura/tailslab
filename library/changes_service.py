import logging
import uuid
from typing import Any, Callable, Dict, List, Optional, Set

from library import require_resource
from library.lazy import tree_edit
from library.utils.id import split_id, split_last_id_part
from library.utils.logging_setup import R
from serializers.misc.json_utils import convert_bytes


# every change applied or reverted, at debug level (the GUI log grows with every edit otherwise), values in short
log = logging.getLogger('changes')


def _short(value) -> str:
    """A value of a change as a log line shows it: a container or bytes by its type and length, a number or text
    cut to 80 characters"""
    if isinstance(value, (dict, list, tuple, bytes, bytearray)):
        return f'{type(value).__name__}({len(value)})'
    text = R.repr(value)
    return text if len(text) <= 80 else text[:77] + '...'


class BytesEdits:
    """Edits of bytes values in place for the length of one change (a bundle may hold thousands of 'binary_delta'
    changes of a model's vertex bytes): a value is a bytearray from its first edit on and bytes again when the edits are
    done (`with`), so the data holds bytes, as read, and a value is copied twice whatever the number of its edits"""

    def __init__(self):
        self._values: Dict[Any, Any] = {}

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        for parent, key in self._values.values():
            if isinstance(parent[key], bytearray):
                parent[key] = bytes(parent[key])
        self._values.clear()

    def editable(self, parent, key) -> bytearray:
        """The bytes value `parent[key]`, to change in place"""
        value = parent[key]
        if not isinstance(value, bytearray):
            value = parent[key] = bytearray(value)
        self._values[id(parent), key] = (parent, key)
        return value

    def replace(self, parent, key, index: int, old_part, new_part):
        """`old_part` at `index` of the bytes value `parent[key]` replaced by `new_part`"""
        self.editable(parent, key)[index : index + len(old_part)] = bytes(new_part)


class ChangeExecutor:
    # how many changes were applied or reverted (undo, redo, the GUI's edits; the backend's: spatial edits as their values
    # are applied, `_ValueChanges` of library/spatial_edit.py, the others added to the history,
    # `ChangesService.append_changes`): caches of what blocks derive from their data compare it (an NFS5 CRP's mesh
    # layout: an undone import adds or removes parts in place; the NFS HP2 PS2 track viewer's world key)
    revision = 0
    # how many changes were applied or reverted through this executor (undo, redo, the GUI's edits) or added by the
    # backend's imports and custom actions (`ChangesService.append_changes`), not the values spatial edits apply
    # themselves: caches of a model's structure, kept across its vertex moves, compare it
    # (`VertexRecordSpatialEditable`'s layouts)
    structure_revision = 0
    # the `structure_revision` of each file's (by id) last change of it counted there: a cache of what is made of some
    # files compares theirs (the world editor's objects, roads and ground files)
    file_structure_revisions: Dict[str, int] = {}

    @classmethod
    def file_structure_revision(cls, name: str) -> int:
        return cls.file_structure_revisions.get(name, 0)

    @classmethod
    def apply_change(cls, change):
        with tree_edit(), BytesEdits() as edits:
            cls._apply(change, edits)

    @classmethod
    def revert_change(cls, change):
        with tree_edit(), BytesEdits() as edits:
            cls._revert(change, edits)

    @classmethod
    def _apply(cls, change, edits: BytesEdits):
        cls.revision += 1
        cls.structure_revision += 1
        if change['op'] == 'bundle':
            log.debug('✏️ bundle of %d changes', len(change['changes']))
            # all or nothing: the changes applied before one that fails undone
            done = []
            try:
                for c in change['changes']:
                    cls._apply(c, edits)
                    done.append(c)
            except Exception:
                for c in reversed(done):
                    cls._revert(c, edits)
                raise
            return
        (parent_id, id) = split_last_id_part(change['id'])
        (_, _, parent_resource), _ = require_resource(parent_id)
        cls.file_structure_revisions[split_id(parent_id)[0]] = cls.structure_revision
        if isinstance(parent_resource, list):
            id = int(id)
            resource = parent_resource[id]
        else:
            # a key an import added or removed (`set` with `oldAbsent` / `newAbsent`) is set or removed as well
            resource = parent_resource.get(id)

        if change['op'] == 'set':
            log.debug(f'✏️ {split_id(parent_id)[1]}/{id} = {_short(change["newValue"])}')
            if isinstance(parent_resource, list):
                parent_resource[int(id)] = change['newValue']
            elif change.get('newAbsent'):
                # a key the change removed (`_diff_to_changes`)
                parent_resource.pop(id, None)
            else:
                parent_resource[id] = change['newValue']
        elif change['op'] == 'array_insert':
            log.debug(
                f'✏️ {split_id(parent_id)[1]}/{id} insert item at index {change["index"]}: {_short(change["value"])}'
            )
            resource.insert(change['index'], change['value'])
        elif change['op'] == 'array_remove':
            log.debug(f'✏️ {split_id(parent_id)[1]}/{id} remove item at index {change["index"]}')
            del resource[change['index']]
        elif change['op'] == 'array_swap':
            log.debug(f'✏️ {split_id(parent_id)[1]}/{id} swap indexes {change["indexA"]} and {change["indexB"]}')
            (resource[change['indexA']], resource[change['indexB']]) = (
                resource[change['indexB']],
                resource[change['indexA']],
            )
        elif change['op'] == 'binary_delta':
            log.debug(
                f'✏️ {split_id(parent_id)[1]}/{id} binary delta at {change["index"]}: {_short(change["oldPart"])} -> {_short(change["newPart"])}'
            )
            edits.replace(parent_resource, id, change['index'], change['oldPart'], change['newPart'])
        else:
            raise Exception(f'Unsupported operation: {change["op"]}')

    @classmethod
    def _revert(cls, change, edits: BytesEdits):
        cls.revision += 1
        cls.structure_revision += 1
        if change['op'] == 'bundle':
            log.debug('✏️ bundle of %d changes', len(change['changes']))
            for c in change['changes'][::-1]:
                cls._revert(c, edits)
            return
        (parent_id, id) = split_last_id_part(change['id'])
        (_, _, parent_resource), _ = require_resource(parent_id)
        cls.file_structure_revisions[split_id(parent_id)[0]] = cls.structure_revision
        if isinstance(parent_resource, list):
            id = int(id)
            resource = parent_resource[id]
        else:
            # a key an import added or removed (`set` with `oldAbsent` / `newAbsent`) is set or removed as well
            resource = parent_resource.get(id)

        if change['op'] == 'set':
            log.debug(f'✏️ {split_id(parent_id)[1]}/{id} = {_short(change["oldValue"])}')
            if isinstance(parent_resource, list):
                parent_resource[int(id)] = change['oldValue']
            elif change.get('oldAbsent'):
                # a key the change added (`_diff_to_changes`)
                parent_resource.pop(id, None)
            else:
                parent_resource[id] = change['oldValue']
        elif change['op'] == 'array_insert':
            log.debug(f'✏️ {split_id(parent_id)[1]}/{id} remove item at index {change["index"]}')
            del resource[change['index']]
        elif change['op'] == 'array_remove':
            log.debug(
                f'✏️ {split_id(parent_id)[1]}/{id} insert item at index {change["index"]}: {_short(change["oldValue"])}'
            )
            resource.insert(change['index'], change['oldValue'])
        elif change['op'] == 'array_swap':
            log.debug(f'✏️ {split_id(parent_id)[1]}/{id} swap indexes {change["indexA"]} and {change["indexB"]}')
            (resource[change['indexA']], resource[change['indexB']]) = (
                resource[change['indexB']],
                resource[change['indexA']],
            )
        elif change['op'] == 'binary_delta':
            log.debug(
                f'✏️ {split_id(parent_id)[1]}/{id} binary delta at {change["index"]}: {_short(change["newPart"])} -> {_short(change["oldPart"])}'
            )
            edits.replace(parent_resource, id, change['index'], change['newPart'], change['oldPart'])
        else:
            raise Exception(f'Unsupported operation: {change["op"]}')


def change_files(change) -> Set[str]:
    """The ids of the files a change changes (of every change of a bundle)"""
    if change['op'] == 'bundle':
        return set().union(*(change_files(c) for c in change['changes']))
    return {split_id(change['id'])[0]}


def _without_file(change, name: str):
    """`change` without its changes of the file `name` (a bundle's), None when nothing is left"""
    if change['op'] != 'bundle':
        return None if split_id(change['id'])[0] == name else change
    kept = [x for x in (_without_file(c, name) for c in change['changes']) if x is not None]
    if not kept:
        return None
    return change if len(kept) == len(change['changes']) else {**change, 'changes': kept}


def _pin_unsaved_files():
    """A file with changes stays in the file cache (library/loader.py): its tree holds them until it is saved or its
    tab is closed. The GUI opens a tab for every file a change changes (a track editor's linked files: the props of a
    COL file), and saves each file from its own tab only"""
    from library.loader import pin_file
    from library.utils.id import id_to_path

    unsaved = ChangesService.unsaved_files()
    for name in unsaved:
        pin_file(id_to_path(name))
    if ChangesService.unsaved_listener:
        ChangesService.unsaved_listener(unsaved)


class ChangesService:
    """The GUI's one history of changes, of every file open in a tab (a change may change several files: a world's
    section and its stream file). The changes up to `local_revision` are applied to the files' trees in the file cache.
    Each file has its saved point, the revision its data on disk is: it has unsaved changes while a change of it lies
    between that point and `local_revision` (after an undo too)"""

    ### list of all changes that have been applied, in the order they were applied
    changes: List[Dict[str, Any]] = []
    ### an index in changes list, that is currently being applied to the data in memory
    local_revision: int = 0
    ### the revision each file's data on disk is (missing: 0, it was read before any change of it), None: none of the
    ### history's (the redo changes it was saved with are dropped)
    saved_revisions: Dict[str, Optional[int]] = {}

    ws_instance = None
    ### called with the files having unsaved changes after each change of them (the native window asks before quitting)
    unsaved_listener: Optional[Callable[[Set[str]], None]] = None

    @classmethod
    def _truncate(cls, length: int):
        """Drops the changes from `length` on (not applied: a new change after an undo). A file saved with some of them
        keeps no saved point in the history"""
        for name, saved in list(cls.saved_revisions.items()):
            if saved is not None and saved > length:
                dropped = cls.changes[length:saved]
                cls.saved_revisions[name] = None if any(name in change_files(c) for c in dropped) else length
        cls.changes = cls.changes[:length]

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
            cls._truncate(new_changes_len)
        start = len(cls.changes)
        cls.changes.extend(new_changes)
        while new_local_rev < cls.local_revision:
            ChangeExecutor.revert_change(cls.changes[cls.local_revision - 1])
            cls.local_revision -= 1
        try:
            while new_local_rev > cls.local_revision:
                ChangeExecutor.apply_change(cls.changes[cls.local_revision])
                cls.local_revision += 1
        except Exception:
            # a change refused (the data it changes not found): the GUI's new changes undone and dropped, as the GUI
            # drops them (`ChangesService.refused` of the frontend); an undo or redo stops at the change refused
            if new_changes:
                while cls.local_revision > start:
                    ChangeExecutor.revert_change(cls.changes[cls.local_revision - 1])
                    cls.local_revision -= 1
                cls._truncate(start)
            _pin_unsaved_files()
            raise
        _pin_unsaved_files()

    @classmethod
    def append_changes(cls, changes, structure: bool = True):
        """Adds changes already applied to the data to the history, then sends them to the GUI (which asks for the
        history's state on getting them). Changes the GUI can't be sent are undone, the history left as it was and the
        error raised: the data, the history and the GUI stay in step (a file they pinned let go again). `structure`:
        whether they may have changed the data's structure (an import, a custom action; not the values of a spatial
        edit), `ChangeExecutor.structure_revision`"""
        from library.loader import pinned_files, unpin_file
        from library.utils.id import id_to_path

        # a key of its own (`uid`), kept when a closed file's part of a bundle is dropped (`_without_file`): the GUI
        # finds the tab each change was made in by it
        changes = [c if 'uid' in c else {**c, 'uid': uuid.uuid4().hex} for c in changes]
        history = list(cls.changes), cls.local_revision, dict(cls.saved_revisions)
        pinned = set(pinned_files)
        # the data changed by the backend (a spatial edit, an import, a custom action)
        ChangeExecutor.revision += 1
        if structure:
            ChangeExecutor.structure_revision += 1
            for name in set().union(*(change_files(c) for c in changes)):
                ChangeExecutor.file_structure_revisions[name] = ChangeExecutor.structure_revision
        if cls.local_revision < len(cls.changes):
            cls._truncate(cls.local_revision)
        cls.changes.extend(changes)
        cls.local_revision = len(cls.changes)
        _pin_unsaved_files()
        try:
            cls.ws_instance.on_append_changes(convert_bytes(changes))
        except Exception:
            cls.changes, cls.local_revision, cls.saved_revisions = history
            for change in reversed(changes):
                ChangeExecutor.revert_change(change)
            unsaved = cls.unsaved_files()
            for name in set().union(*(change_files(c) for c in changes)) - pinned - unsaved:
                unpin_file(id_to_path(name))
            _pin_unsaved_files()
            raise

    @classmethod
    def is_unsaved(cls, name: str) -> bool:
        """Whether the data of the file `name` in memory differs from its disk: a change of it between its saved point
        and the revision in memory (made since the save, or undone after it)"""
        return cls.saved_revisions.get(name, 0) is None or bool(cls.unsaved_changes(name))

    @classmethod
    def unsaved_changes(cls, name: str) -> List[Dict[str, Any]]:
        """The changes making the data of the file `name` in memory differ from its disk: those of it between its saved
        point and the revision in memory (made since the save, or undone after it; with no saved point in the history,
        every one applied)"""
        saved = cls.saved_revisions.get(name, 0)
        lo, hi = (0, cls.local_revision) if saved is None else sorted((saved, cls.local_revision))
        return [c for c in cls.changes[lo:hi] if name in change_files(c)]

    @classmethod
    def unsaved_files(cls) -> Set[str]:
        """The ids of the files whose data in memory differs from the disk"""
        # the files of every change found once, each file's changes then looked up by index
        positions: Dict[str, List[int]] = {}
        for i, change in enumerate(cls.changes):
            for name in change_files(change):
                positions.setdefault(name, []).append(i)
        unsaved = set()
        for name in set(cls.saved_revisions).union(positions):
            saved = cls.saved_revisions.get(name, 0)
            if saved is None:
                unsaved.add(name)
                continue
            lo, hi = sorted((saved, cls.local_revision))
            if any(lo <= i < hi for i in positions.get(name, ())):
                unsaved.add(name)
        return unsaved

    @classmethod
    def edit_state(cls, name: str) -> Optional[str]:
        """What the edits of the file `name` in memory are, for caches of what is made of it: the `uid` of the last
        applied change of it (the history is linear: it names every change before it), None for none"""
        for change in reversed(cls.changes[: cls.local_revision]):
            if name in change_files(change):
                return change.get('uid') or str(id(change))
        return None

    @classmethod
    def on_file_saved(cls, name: str):
        """The file `name` written as it is in memory"""
        cls.saved_revisions[name] = cls.local_revision
        _pin_unsaved_files()

    @classmethod
    def forget_file(cls, name: str):
        """Drops every change of the file `name` from the history (its tab closed, or its file read again from the
        disk): its tree is dropped too. A change of it and of other files keeps the other files' part, which stays
        undoable"""
        kept = []
        removed_before = [0] * (len(cls.changes) + 1)
        for i, change in enumerate(cls.changes):
            rest = _without_file(change, name)
            removed_before[i + 1] = removed_before[i] + (rest is None)
            if rest is not None:
                kept.append(rest)
        cls.changes = kept
        cls.local_revision -= removed_before[cls.local_revision]
        cls.saved_revisions = {
            other: saved if saved is None else saved - removed_before[saved]
            for other, saved in cls.saved_revisions.items()
            if other != name
        }
        _pin_unsaved_files()

    @classmethod
    def clear(cls):
        log.debug('clearing changes')
        cls.changes = []
        cls.local_revision = 0
        cls.saved_revisions = {}
