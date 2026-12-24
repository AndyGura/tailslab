"""
Linked files: the files besides its own one that the export of a resource reads (the textures of a model kept in
another file, the FAM of a TNFS track, the `.tpg` of an NFS5 car...), found next to the file by the names the game
uses. Each is a `LinkedFile`, declared once: what it is, how it is found. The serializer reading one lists it in its
`linked_files` and takes its path with `LinkedFile.path(id)`. A file of the same archive (the SHPI after an ORIP in a
CFM) is no linked file.

The GUI's linked files panel (`ResourceAPI.linked_files` / `pick_linked_file`) shows those of the resource on screen and
can pick another file, or none, for one (`pick`): the exports of every resource of the same file then read that one, in
this process, until it is set back to automatic.

A file is taken only in one of the linked file's `formats` (the block class the loader reads it as, `file_format`; a
file the loader recognises in its game's folder only, such as NFS4's `Tr.ini`, also outside it), so another game's file
of the same name next to the resource (a sample folder holding NFS2's `TR00.COL` beside NFS3's `TR00.FRD`) counts as
missing, the panel naming it (`rejected`), and cannot be picked. An empty file, the placeholder some games ship (NFSU2's
and NFSMW's `TEXTURES.BIN` / `VINYLS.BIN` of cars without textures or vinyls of their own), is taken.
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

# (path, path probed as) -> ((modification time, size), the block class name read, None for none)
_formats: Dict[Tuple[str, str], Tuple[Tuple[int, int], Optional[str]]] = {}

# `LinkedFile.formats` of the formats shared by many linked files: SHPI images (an FSH, a compressed QFS), the Black Box
# chunk bundles holding texture packs (NFSU's GLOBALB.LZC compressed) and NFS HP2 PS2's
SHPI_IMAGES = ('ShpiBlock', 'EacCompressedBlock')
BLACKBOX_BUNDLES = ('NfsuChunkBundle', 'NfsuModelBundle', 'NfsuStreamBundle', 'NfsuJdlzCompressedBlock')
NFS6_PS2_BUNDLES = ('Nfs6Ps2ChunkBundle', 'Nfs6Ps2ModelBundle', 'Nfs6Ps2CompressedBlock')


def _normalized(path: str) -> str:
    return os.path.normpath(path).replace('\\', '/')


def _probe(path: str, probed_as: str, stat: os.stat_result) -> Optional[str]:
    """The name of the block class the loader reads the file `path` as at the path `probed_as`, cached until the file
    changes; None for none, and for a file it cannot open (not cached: one locked by another program is probed again)"""
    from library.loader import probe_block_class

    key = (stat.st_mtime_ns, stat.st_size)
    cached = _formats.get((path, probed_as))
    if cached and cached[0] == key:
        return cached[1]
    try:
        with open(path, 'rb') as f:
            name = probe_block_class(f, probed_as, stat.st_size).__name__
    except OSError:
        return None
    except Exception:
        name = None
    _formats[(path, probed_as)] = (key, name)
    return name


def file_format(path: Optional[str], formats: Tuple[str, ...] = ()) -> Optional[str]:
    """The name of the block class the loader reads the file `path` as (`probe_block_class`): at its path, else the
    first of `formats` it reads it as in the folder its game keeps that format in (`game_folder_path`: a file copied out
    of the game's folders, which `require_file` then reads so, `read_as_in_game_folder`); None when it reads none or
    there is no file"""
    from library.loader import game_folder_path, read_as_in_game_folder

    try:
        stat = os.stat(path)
    except OSError, TypeError:
        return None
    name = _probe(path, path, stat)
    if name in formats:
        return name
    for block_name in formats:
        probed_as = game_folder_path(path, block_name)
        if probed_as and _probe(path, probed_as, stat) == block_name:
            read_as_in_game_folder(path, probed_as)
            return block_name
    return name


def is_text_file(path: str) -> bool:
    """`LinkedFile.accepts` of a text file the loader does not read (an INI file the export parses itself): no zero
    byte in its first 4 KB"""
    with open(path, 'rb') as f:
        return b'\0' not in f.read(4096)


@dataclass(frozen=True, eq=False)
class LinkedFile:
    """A file (with `folder`: a folder of files) the export of a resource reads, found by `find(id)` for the resource
    `id`: a path, None, or the paths found, the one to read first. `offer(id)`: more files the GUI offers to pick (the
    other texture archives of the folder), never read unless picked. `applies(id)`: whether the resource reads it at
    all (default: always), e.g. a model whose textures are in its own archive does not. `optional`: a file the export
    reads when one is picked, with no automatic choice (the GUI does not count it as missing). `formats`: the names of
    the block classes the loader may read the file as (`file_format`); `accepts(path)` in their place for a file the
    loader does not read, its reader's check. Every file must declare one of them (`test_linked_files.py`): a file of
    another format is never found, offered or picked. `resource_formats(id)`: those of `formats` the resource `id`
    reads (its game's, of a linked file of several games), default all. `key` is unique, `label` and `description`
    (what the export takes from the file) are shown in the GUI"""

    key: str
    label: str
    description: str
    find: Callable[[str], Union[None, str, List[str]]]
    folder: bool = False
    applies: Optional[Callable[[str], bool]] = None
    offer: Optional[Callable[[str], List[str]]] = None
    optional: bool = False
    formats: Tuple[str, ...] = ()
    accepts: Optional[Callable[[str], bool]] = None
    resource_formats: Optional[Callable[[str], Tuple[str, ...]]] = None

    def __post_init__(self):
        assert self.key not in LINKED_FILES, f'Linked file {self.key} declared twice'
        LINKED_FILES[self.key] = self

    def formats_of(self, id: Optional[str]) -> Tuple[str, ...]:
        """The formats the resource `id` reads the file in (`resource_formats`), all of `formats` without an id"""
        if not id or self.resource_formats is None:
            return self.formats
        try:
            return tuple(self.resource_formats(id))
        except Exception:
            traceback.print_exc()
            return ()

    def accepted(self, path: str, id: Optional[str] = None) -> bool:
        """Whether the file `path` is in one of the formats the resource `id` reads (`formats_of`; a folder always is,
        an empty file too, any file without `formats` or `accepts`)"""
        if self.folder:
            return True
        try:
            if os.path.getsize(path) == 0:
                return True
        except OSError:
            return False
        if self.accepts is not None:
            try:
                return bool(self.accepts(path))
            except Exception:
                traceback.print_exc()
                return False
        formats = self.formats_of(id)
        return not self.formats or file_format(path, formats) in formats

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

    def _files(self, id: Optional[str]) -> Tuple[List[str], List[str], List[str]]:
        """The existing files for the resource `id`, each found or offered once: (`candidates`, the other files of
        `offer` of the formats, `rejected`)"""
        found = self._existing(self.find, id)
        offered = [x for x in self._existing(self.offer, id) if x not in found]
        accepted = {x: self.accepted(x, id) for x in found + offered}
        return (
            [x for x in found if accepted[x]],
            [x for x in offered if accepted[x]],
            [x for x in found + offered if not accepted[x]],
        )

    def candidates(self, id: Optional[str]) -> List[str]:
        """The existing files of the formats found for the resource `id`, the one read first; [] without an id"""
        return [x for x in self._existing(self.find, id) if self.accepted(x, id)]

    def rejected(self, id: Optional[str]) -> List[str]:
        """The existing files found or offered for the resource `id` that are of another format"""
        return self._files(id)[2]

    def options(self, id: Optional[str]) -> List[str]:
        """The files the GUI offers: `candidates`, then the other files of `offer` of the formats"""
        candidates, offered, _ = self._files(id)
        return candidates + offered

    def picked(self, id: Optional[str]) -> Optional[str]:
        """The path picked in the GUI for the file of `id`, '' for none, None when it is found automatically"""
        return _picked.get((split_id(id)[0], self.key)) if id else None

    def path(self, id: Optional[str], candidates: Optional[List[str]] = None) -> Optional[str]:
        """The file the export of the resource `id` reads: the one picked in the GUI, else the first one found
        (`candidates`, given when known); None for none"""
        picked = self.picked(id)
        if picked is not None:
            return picked or None
        if candidates is None:
            candidates = self.candidates(id)
        return candidates[0] if candidates else None

    def pick(self, id: str, path: Optional[str]):
        """Makes the exports of every resource of the file of `id` read `path` ('': none, None: the one found).
        ValueError for a file of another format"""
        key = (split_id(id)[0], self.key)
        if path and os.path.exists(path) and not self.accepted(path, id):
            raise ValueError(f'{os.path.basename(path)} is no {self.label.lower()} file: {self.format_name(path, id)}')
        if path is None:
            _picked.pop(key, None)
        else:
            _picked[key] = _normalized(path) if path else ''

    def format_name(self, path: str, id: Optional[str] = None) -> str:
        """The format of a file of another format (`rejected`) than those the resource `id` reads, as the GUI names it"""
        formats = self.formats_of(id)
        found = file_format(path, formats)
        if self.accepts is not None or not self.formats:
            return found or 'not readable'
        return f'{found or "not readable"}, not {" / ".join(formats)}'

    def info(self, id: str) -> dict:
        """What the GUI's linked files panel shows"""
        candidates, offered, rejected = self._files(id)
        return {
            'key': self.key,
            'label': self.label,
            'description': self.description,
            'folder': self.folder,
            'optional': self.optional,
            'found': candidates[0] if candidates else None,
            'options': candidates + offered,
            'rejected': [{'path': x, 'format': self.format_name(x, id)} for x in rejected],
            'picked': self.picked(id),
            'path': self.path(id, candidates),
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
