"""The textures a thing of a 3D editor draws (a track's prop, a terrain vertex's polygons, a model's polygon), each as
the resource holding it in its file: the GUI's "Edit texture" opens that file in its tab and selects the resource there
(`SpatialEditable.spatial_textures`, endpoint `spatial_textures`); the models a track's prop draws alike, for "Edit
model" (`ModelRef`, `SpatialEditable.spatial_models`, endpoint `spatial_models`). A texture exported into an archive's folder is found
by its path in the export (`exported_resource`: each serializer answers for its own export), a Black Box texture by its
name hash in the texture packs (`serializers/blackbox_textures.py`)."""

from dataclasses import dataclass
from typing import Iterable, List, Optional


@dataclass(frozen=True)
class TextureRef:
    """A texture: `name` (shown), `resource_id` (the resource of the texture in the file holding it), else `missing`
    (why it is not found); `watch_id`: the resource whose changes (or those of a resource in it) change the texture as
    drawn (a Black Box texture's pack: an import writes its data chunk), the texture's own resource when None"""

    name: str
    resource_id: Optional[str] = None
    missing: Optional[str] = None
    watch_id: Optional[str] = None

    def as_dict(self) -> dict:
        return {
            'name': self.name,
            'resource_id': self.resource_id,
            'missing': self.missing,
            'watch_id': self.watch_id or self.resource_id,
        }


@dataclass(frozen=True)
class ModelRef(TextureRef):
    """A model a track's prop draws: `resource_id` the model's resource in the file holding it (an ORIP of a TNFS FAM, a
    mesh of a Black Box stream file's geometry pack), else `missing`; `watch_id` as a texture's"""


def unique_textures(refs: Iterable[TextureRef]) -> List[TextureRef]:
    """`refs` without repeats, in order"""
    return list(dict.fromkeys(refs))


def exported_resource(resource_id: str, path: str) -> Optional[str]:
    """The resource the file `path` of the export of `resource_id` is made of (relative to the export's folder, '/'
    separated, without extension): an image of an archive ("background/0/ga00" of a TNFS FAM), None for no such file
    (`ResourceSerializer.exported_resource`)"""
    from library import require_resource
    from serializers import get_serializer

    try:
        (resource_id, block, data), _ = require_resource(resource_id)
        parts = [p for p in path.replace('\\', '/').split('/') if p]
        return get_serializer(block, data).exported_resource(data, block, resource_id, parts)
    except Exception:
        return None


def archive_textures(archive_id: Optional[str], names: Iterable[Optional[str]], archive: str) -> List[TextureRef]:
    """The textures `names` (paths in the export of the archive file or resource `archive_id`, as a track's or model's
    MTL names them; None / empty: no texture) found in it. `archive`: what the archive is, for the reason of a missing
    one ("the track's QFS")"""
    refs = []
    for name in dict.fromkeys(n for n in names if n):
        if not archive_id:
            refs.append(TextureRef(name, missing=f'{archive[0].upper()}{archive[1:]} is not found'))
            continue
        resource_id = exported_resource(archive_id, name)
        refs.append(TextureRef(name, resource_id) if resource_id else TextureRef(name, missing=f'Not in {archive}'))
    return refs
