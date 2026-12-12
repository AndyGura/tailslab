"""
Linked files: the files besides its own one that the export of a resource reads (the textures of a model kept in
another file, the FAM of a TNFS track, the `.tpg` of an NFS5 car...), found next to the file by the names the game
uses. Each is a `LinkedFile`, declared once: what it is, how it is found. The serializer reading one lists it in its
`linked_files` and takes its path with `LinkedFile.path(id)`. A file of the same archive (the SHPI after an ORIP in a
CFM) is no linked file.

The GUI's linked files panel (`ResourceAPI.linked_files` / `pick_linked_file`) shows those of the resource on screen and
can pick another file, or none, for one (`pick`): the exports of every resource of the same file then read that one, in
this process, until it is set back to automatic.
"""

import os
import traceback
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Tuple, Union

from library.utils.id import split_id

# every linked file by key
LINKED_FILES: Dict[str, 'LinkedFile'] = {}

# (file id, linked file key) -> the path picked in the GUI, '' for none
_picked: Dict[Tuple[str, str], str] = {}


def _normalized(path: str) -> str:
    return os.path.normpath(path).replace('\\', '/')


@dataclass(frozen=True, eq=False)
class LinkedFile:
    """A file (with `folder`: a folder of files) the export of a resource reads, found by `find(id)` for the resource
    `id`: a path, None, or the paths found, the one to read first. `offer(id)`: more files the GUI offers to pick (the
    other texture archives of the folder), never read unless picked. `applies(id)`: whether the resource reads it at
    all (default: always), e.g. a model whose textures are in its own archive does not. `optional`: a file the export
    reads when one is picked, with no automatic choice (the GUI does not count it as missing). `key` is unique, `label`
    and `description` (what the export takes from the file) are shown in the GUI"""

    key: str
    label: str
    description: str
    find: Callable[[str], Union[None, str, List[str]]]
    folder: bool = False
    applies: Optional[Callable[[str], bool]] = None
    offer: Optional[Callable[[str], List[str]]] = None
    optional: bool = False

    def __post_init__(self):
        assert self.key not in LINKED_FILES, f'Linked file {self.key} declared twice'
        LINKED_FILES[self.key] = self

    def is_used_by(self, id: Optional[str]) -> bool:
        if not id:
            return False
        try:
            return self.applies is None or bool(self.applies(id))
        except Exception:
            traceback.print_exc()
            return False

    def _existing(self, find, id: Optional[str]) -> List[str]:
        if not id or find is None:
            return []
        try:
            found = find(id)
        except Exception:
            traceback.print_exc()
            return []
        if isinstance(found, str):
            found = [found]
        result = []
        for path in found or []:
            if path and (os.path.isdir(path) if self.folder else os.path.isfile(path)):
                path = _normalized(path)
                if path not in result:
                    result.append(path)
        return result

    def candidates(self, id: Optional[str]) -> List[str]:
        """The existing files found for the resource `id`, the one read first; [] without an id"""
        return self._existing(self.find, id)

    def options(self, id: Optional[str]) -> List[str]:
        """The files the GUI offers: `candidates`, then the other files of `offer`"""
        candidates = self.candidates(id)
        return candidates + [x for x in self._existing(self.offer, id) if x not in candidates]

    def picked(self, id: Optional[str]) -> Optional[str]:
        """The path picked in the GUI for the file of `id`, '' for none, None when it is found automatically"""
        return _picked.get((split_id(id)[0], self.key)) if id else None

    def path(self, id: Optional[str]) -> Optional[str]:
        """The file the export of the resource `id` reads: the one picked in the GUI, else the first one found; None
        for none"""
        picked = self.picked(id)
        if picked is not None:
            return picked or None
        candidates = self.candidates(id)
        return candidates[0] if candidates else None

    def pick(self, id: str, path: Optional[str]):
        """Makes the exports of every resource of the file of `id` read `path` ('': none, None: the one found)"""
        key = (split_id(id)[0], self.key)
        if path is None:
            _picked.pop(key, None)
        else:
            _picked[key] = _normalized(path) if path else ''

    def info(self, id: str) -> dict:
        """What the GUI's linked files panel shows"""
        candidates = self.candidates(id)
        return {
            'key': self.key,
            'label': self.label,
            'description': self.description,
            'folder': self.folder,
            'optional': self.optional,
            'found': candidates[0] if candidates else None,
            'options': self.options(id),
            'picked': self.picked(id),
            'path': self.path(id),
        }


def linked_file(key: str) -> LinkedFile:
    if key not in LINKED_FILES:
        raise KeyError(f'Unknown linked file {key}')
    return LINKED_FILES[key]


def forget_picked_files(file_id: Optional[str] = None):
    """Drops the files picked for the resources of the file `file_id` (of every file without one)"""
    for key in list(_picked):
        if file_id is None or key[0] == file_id:
            del _picked[key]


def linked_texture_pack_applies(key: str, linked_files, needs, pack_hashes):
    """`LinkedFile.applies` of a texture pack of a list of them (`linked_files()`: the list in lookup order), for
    resources textured from the packs of their own bundle and these: `needs(id)` gives the name hashes of the textures
    the resource draws which its bundle lacks and the keys of the packs it needs whatever they hold (lighting
    materials...), or None for a resource that always takes every pack. A pack applies when its file (`pack_hashes(path)`)
    holds textures that neither the bundle nor the packs before it hold (the optional one: while such textures are
    left) or its key is needed. A pack with a file picked applies: the GUI keeps showing it, to pick another one"""

    def applies(id: str) -> bool:
        needed = needs(id)
        if needed is None:
            return True
        missing, required = needed
        for linked in linked_files():
            if linked.key == key:
                if linked.picked(id) is not None:
                    return True
                if linked.optional:
                    return bool(missing)
                return bool(missing & pack_hashes(linked.path(id))) or key in required
            missing -= pack_hashes(linked.path(id))
        return False

    return applies
