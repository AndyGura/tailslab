import os
import threading
import traceback
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from config import conversion_config
from library.utils import format_exception, path_join
from library.utils.class_dict import ClassDict
from library.utils.id import join_id


@dataclass(frozen=True)
class UiSerialization:
    """What the GUI's convert panel offers for the blocks of a serializer (`ResourceSerializer.ui`): `file_type` (the
    label of the output), `is_directory`, `suffix` (of the output file name), `reversible` (the output imports back),
    `settings_patch` (the conversion settings of an export made for an import), `import_guide` (the guide the GUI
    shows before an import)"""

    file_type: Optional[str]
    is_directory: bool = False
    suffix: Optional[str] = None
    reversible: bool = False
    settings_patch: Dict = field(default_factory=dict)
    import_guide: Optional[str] = None

    def as_dict(self) -> dict:
        res = {
            'file_type': self.file_type,
            'is_directory': self.is_directory,
            'output_file_name_suffix': self.suffix,
            'reversible': self.reversible,
            'reversible_settings_patch': dict(self.settings_patch),
        }
        if self.import_guide is not None:
            res['import_guide'] = self.import_guide
        return res


JSON_UI = UiSerialization('json', suffix='.json')
REVERSIBLE_JSON_UI = UiSerialization('json', suffix='.json', reversible=True)
PNG_UI = UiSerialization('png', suffix='.png')
REVERSIBLE_PNG_UI = UiSerialization('png', suffix='.png', reversible=True)
DIRECTORY_UI = UiSerialization('directory', is_directory=True)
# a 3D model or track: a folder with the 3D formats the conversion settings ask for (OBJ + MTL, .blend, gg-web-engine)
MODEL_UI = UiSerialization('3D files directory', is_directory=True)


class _ThreadSettings:
    """The conversion settings of the serializers, one dict per thread (every GUI call runs on a thread of its own,
    the converter's and the command line's each file in a process of its own): the serializers of one export share
    them (`patch_settings`), an export or preview on another thread never sees them. The "No preset" settings
    (`conversion_config()`: the `[Conversion]` section, the built-in defaults where it lacks a key) until patched or
    `reset`. An instance's own `settings` (a serializer setting it) shadows them"""

    def __init__(self):
        self._local = threading.local()

    def __get__(self, obj, objtype=None):
        settings = getattr(self._local, 'settings', None)
        if settings is None:
            settings = self._local.settings = conversion_config()
        return settings

    def reset(self, settings: Optional[dict] = None):
        self._local.settings = ClassDict.wrap(dict(settings)) if settings is not None else conversion_config()


class ResourceSerializer(ABC):
    settings = _ThreadSettings()
    # the GUI's convert panel for the blocks of the serializer, None: not convertible from the GUI
    ui: Optional[UiSerialization] = None
    # files besides the resource's own one the export reads (`library.linked_files.LinkedFile`), shown in the GUI's
    # linked files panel
    linked_files: list = []

    def patch_settings(self, settings_patch: dict):
        self.settings.update(settings_patch)

    @staticmethod
    def reset_settings(settings: Optional[dict] = None):
        """The thread's serializer settings made `settings` (None: the "No preset" settings) again: an export or
        preview starting from them, nothing an earlier call of the thread patched"""
        ResourceSerializer.__dict__['settings'].reset(settings)

    def ui_serialization(self) -> Optional[dict]:
        return self.ui.as_dict() if self.ui is not None else None

    @abstractmethod
    def serialize(self, data: dict, path: str, id=None, block=None, **kwargs) -> List[str]:
        raise NotImplementedError

    def deserialize(self, file_paths: List[str], id=None, block=None, **kwargs):
        raise NotImplementedError

    def exported_resource(self, data, block, id: str, path: List[str]) -> Optional[str]:
        """The resource the file `path` of this resource's export is made of (its folder's parts, the last one without
        extension; empty: the export itself): `id` for an empty path, an archive the item's resource it exports to that
        name (asked again of the item's serializer). None for no such file (library/texture_refs.py: the texture a
        track's or model's MTL names in the folder of its texture archive)"""
        return id if not path else None

    def asset_sources(self, data, block, id: str) -> List[str]:
        """The resources whose changes (or those of a resource in them) change the textures or models this resource's
        export draws, where the GUI's viewer has no other way to know them (a Black Box world's texture and geometry
        packs: the track viewer draws them again when one of them is edited in its file's tab); none by default"""
        return []

    def area_textures(self, data, block, id: str) -> Dict[str, Dict[int, str]]:
        """The images of the texture ids a track viewer's area panel and terrain polygon panel show (thumbnails, a
        texture picked by its image): {group: {texture id: path of the image in the viewer's textures folder, '/'
        separated, without '.png'}} (a TNFS track: 'terrain' and 'fence'); none by default"""
        return {}


class DelegateBlockSerializer(ResourceSerializer):
    def is_dir(self, block, data):
        from serializers import get_serializer

        sub_block, sub_data = block.possible_blocks[data['choice_index']], data['data']
        serializer = get_serializer(sub_block, sub_data)
        return serializer.is_dir

    def serialize(self, data: dict, path: str, id=None, block=None, **kwargs) -> List[str]:
        from serializers import get_serializer

        sub_block, sub_data = block.possible_blocks[data['choice_index']], data['data']
        serializer = get_serializer(sub_block, sub_data)
        return serializer.serialize(sub_data, path=path, id=join_id(id, 'data'), block=sub_block)

    def exported_resource(self, data, block, id: str, path: List[str]) -> Optional[str]:
        from serializers import get_serializer

        sub_block, sub_data = block.possible_blocks[data['choice_index']], data['data']
        return get_serializer(sub_block, sub_data).exported_resource(sub_data, sub_block, join_id(id, 'data'), path)


def exported_item(items: list, names: Dict[int, str], id: str, path: List[str], ignore_case: bool = False):
    """`ResourceSerializer.exported_resource` of an archive whose item i is exported as `names[i]` (`items`: (name, data,
    block) of every item, its resource `<id>/children/<i>/item/data`)"""
    from serializers import get_serializer

    if not path:
        return id
    key = path[0].lower() if ignore_case else path[0]
    for i, name in names.items():
        if (name.lower() if ignore_case else name) == key:
            _, item_data, item_block = items[i]
            if isinstance(item_data, Exception):
                return None
            item_id = join_id(id, 'children', str(i), 'item', 'data')
            return get_serializer(item_block, item_data).exported_resource(item_data, item_block, item_id, path[1:])
    return None


def current_resource(id: Optional[str], block=None) -> Optional[dict]:
    """The data loaded under `id`, which an import replaces: None without an id or loaded data, for data which is no
    dict, and (with `block`) for the data of another block class"""
    if not id:
        return None
    from library import require_resource

    try:
        (_, current_block, current), _ = require_resource(id)
    except Exception:
        return None
    if not isinstance(current, dict) or (block is not None and type(current_block) is not type(block)):
        return None
    return current


def export_folder(file_paths: List[str]) -> str:
    """The folder of an export an import reads: the folder picked, or the folder of a file picked in it"""
    from library.exceptions import SerializationException

    if not file_paths:
        raise SerializationException('Pick the folder of the export')
    path = file_paths[0]
    return path if os.path.isdir(path) else os.path.dirname(path)


class BaseFileSerializer(ResourceSerializer):
    def __init__(self, is_dir=False):
        self.is_dir = is_dir

    @staticmethod
    def output_path(path: str, id: Optional[str]) -> str:
        """`path` of a file output; for a folder (ending with a slash) the file in it named as the last part of `id`"""
        if path.endswith('/') or path.endswith('\\'):
            path += id.replace('\\', '/').rsplit('/', 1)[-1]
        return path

    def serialize(self, data: dict, path: str, id=None, block=None, **kwargs) -> List[str]:
        os.makedirs(path if self.is_dir else os.path.dirname(path), exist_ok=True)
        return []


class PlainBinarySerializer(BaseFileSerializer):
    ui = UiSerialization('binary', suffix='.bin', reversible=True)

    def __init__(self):
        super().__init__(is_dir=False)

    def serialize(self, data: dict, path: str, id=None, block=None, **kwargs) -> List[str]:
        path = self.output_path(path, id)
        super().serialize(data, path)
        output_path = f'{path}.bin'
        with open(output_path, 'wb') as file:
            file.write(data)
        return [output_path]

    def deserialize(self, file_paths: List[str], id=None, block=None, **kwargs):
        if len(file_paths) != 1:
            raise Exception('Import one file')
        with open(file_paths[0], 'rb') as file:
            return file.read()


def write_skipped(path: str, skipped: List[Tuple[str, str]]) -> List[str]:
    """`skipped.txt` in the folder `path`, a line "<name>\t\t<error>" per resource not exported (nothing without one)"""
    if not skipped:
        return []
    file_path = path_join(path, 'skipped.txt')
    with open(file_path, 'w') as f:
        for item in skipped:
            f.write('%s\t\t%s\n' % item)
    return [file_path]


def export_child(output: list, skipped: list, block, data, path: str, name: str, id: str, **kwargs) -> bool:
    """Exports an archive item (`data` of `block`, resource `id`) to `path` with its serializer, its files added to
    `output`; a failure goes to `skipped` as (`name`, error). True when exported"""
    from serializers import get_serializer

    try:
        output.extend(get_serializer(block, data).serialize(data, path, block=block, id=id, **kwargs))
        return True
    except Exception as ex:
        traceback.print_exc()
        skipped.append((name, format_exception(ex)))
        return False


def unique_name(name: str, taken: set, ignore_case: bool = False) -> str:
    """`name`, with 0, 1... appended while it is in `taken` (which holds lower case names with `ignore_case`)"""
    result, n = name, 0
    while (result.lower() if ignore_case else result) in taken:
        result = f'{name}{n}'
        n += 1
    return result
