"""
Serialization API endpoint for TailsLab.
This module handles all serialization-related operations.
"""

import contextlib
import copy
import os
import time
from typing import Any, Dict, List

from api.preview_folder import remove_previews, writing_previews
from library import require_resource
from library.changes_service import ChangesService
from library.lazy import tree_edit
from library.utils import path_join
from serializers import get_serializer
from serializers.base import ResourceSerializer
from serializers.misc.json_utils import convert_bytes, serialize_exceptions


class SerializationAPI:
    """
    API endpoint for serialization-related operations.
    """

    def __init__(self, api):
        """
        Initialize the SerializationAPI endpoint.

        Args:
            api: The main API instance
        """
        self.api = api

    def render_data(self, data):
        """
        Render data for frontend consumption.

        Args:
            data: The data to render

        Returns:
            Rendered data
        """
        return convert_bytes(serialize_exceptions(data))

    def serialize_resource(self, id: str, path=None, settings_patch=None) -> List[str]:
        """
        Serialize a resource.

        The files besides the resource's own one it reads are the linked files picked in the GUI
        (library/linked_files.py), the same for the preview and an export.

        Args:
            id: ID of the resource
            path: Path to save the serialized resource (an export): the conversion settings of the converter's
                selected preset with `settings_patch` over them. None: the GUI's preview, in the static folder, with
                `settings_patch` over the "No preset" settings (`conversion_config()`). Either is the call's own
                (`ResourceSerializer.settings`, one dict per thread, reset by every call that serializes: on Linux
                the calls share Eel's thread): no other export or preview sees it
            settings_patch: Settings to patch

        Returns:
            List of exported file paths
        """
        from config import conversion_config, get_selected_conversion_preset

        if settings_patch is None:
            settings_patch = {}
        (_, res_block, res), (_, top_level_block, top_level_res) = require_resource(id)
        serializer = get_serializer(res_block, res)
        static_tmp_dir = False
        if path is None:
            path = path_join(self.api.static_path, 'resources', *id.split('/'))
            static_tmp_dir = True
            ResourceSerializer.reset_settings()
        else:
            ResourceSerializer.reset_settings(conversion_config(preset=get_selected_conversion_preset()))
        path = path.replace('\\', '/')
        if settings_patch:
            serializer.patch_settings(settings_patch)
        with writing_previews() if static_tmp_dir else contextlib.nullcontext():
            exported_file_paths = serializer.serialize(res, path, id, res_block) or []
        exported_file_paths = [x.replace('\\', '/') for x in exported_file_paths]
        if static_tmp_dir:
            exported_file_paths = [x[len(self.api.static_path) :] for x in exported_file_paths]
        return exported_file_paths

    def asset_sources(self, id: str) -> List[str]:
        """
        The resources whose changes change the textures or models the export of `id` draws
        (`ResourceSerializer.asset_sources`: a Black Box world's texture and geometry packs): the track viewer draws
        them again when one of them changes.
        """
        (_, res_block, res), _ = require_resource(id)
        return get_serializer(res_block, res).asset_sources(res, res_block, id)

    def area_textures(self, id: str) -> Dict[str, Dict[int, str]]:
        """
        The images of the texture ids the track viewer's area panel shows (`ResourceSerializer.area_textures`: a TNFS
        track's terrain and fence textures): {group: {texture id: path in the viewer's textures folder, no '.png'}}.
        """
        (_, res_block, res), _ = require_resource(id)
        return get_serializer(res_block, res).area_textures(res, res_block, id)

    def serialize_chunks(self, id: str, chunks: List[int], refresh: bool = False) -> Dict[str, Any]:
        """
        The track viewer's partial export (serializers/common/chunk_export.py): chunk files of the requested chunks,
        written when out of date, into the static folder.

        Args:
            id: ID of a track block whose serializer has `serialize_chunks`
            chunks: Chunk indices
            refresh: the files written before dropped first, every chunk written again when asked for: its textures
                changed in another file (written once, not covered by the chunks' fingerprints)

        Returns:
            {'path': the folder of the chunk files, 'chunk_count': n, 'chunks': {index: {'fingerprint', 'files',
            'position'}}, 'files': the files of the whole track (layout, overlays: `track_route.json`...)}, paths
            relative to the static folder
        """
        (_, res_block, res), _ = require_resource(id)
        serializer = get_serializer(res_block, res)
        # the call's own settings, as a preview's: on Linux every call runs on the one thread of Eel
        ResourceSerializer.reset_settings()
        path = path_join(self.api.static_path, 'resources', *id.split('/')).replace('\\', '/')
        if refresh and os.path.isdir(path):
            remove_previews(path)
        with writing_previews():
            result = serializer.serialize_chunks(res, path, id, res_block, chunks)
        relative = lambda files: [x.replace('\\', '/')[len(self.api.static_path) :] for x in files]
        for chunk in result['chunks'].values():
            chunk['files'] = relative(chunk['files'])
        result['files'] = relative(result.get('files', []))
        result['path'] = path[len(self.api.static_path) :] + '/'
        return result

    def serialize_preview_asset(self, id: str, asset: str, options: Dict[str, Any]) -> List[str]:
        """
        A file the GUI preview of a resource asks its serializer for besides the export (`serialize_preview_asset` of
        the serializer: an NFSU car's skin for the paint and vinyls picked), written into the static folder.

        Args:
            id: ID of a resource whose serializer has `serialize_preview_asset`
            asset: What to write (the serializer's name of it)
            options: The choices it is written for

        Returns:
            The written files, paths relative to the static folder
        """
        (_, res_block, res), _ = require_resource(id)
        serializer = get_serializer(res_block, res)
        ResourceSerializer.reset_settings()
        path = path_join(self.api.static_path, 'resources', *id.split('/')).replace('\\', '/')
        with writing_previews():
            written = serializer.serialize_preview_asset(res, path, id, res_block, asset, options)
        return [x.replace('\\', '/')[len(self.api.static_path) :] for x in written]

    def new_images_from_files(self, id: str, file_paths: List[str]) -> dict:
        """
        New entries of the archive `id` holding the image files as 32-bit images, for the GUI to add to it. The
        archive is not changed here.

        Args:
            id: ID of an archive whose entries can be images (SHPI)
            file_paths: Image files (anything PIL reads)

        Returns:
            {'items': [new entry data], 'skipped': [[file name, reason]]} for the files which are not images
        """
        import os
        from PIL import UnidentifiedImageError
        from library.read_blocks import UTF8Block
        from library.read_blocks.archives import ArchiveBlock
        from resources.eac.bitmaps import EacImage
        from serializers.archives import entry_alias
        from serializers.bitmaps import ImageSerializer

        (_, archive_block, _), _ = require_resource(id)
        if not isinstance(archive_block, ArchiveBlock):
            raise Exception(f'{id} is not an archive')
        image_choice = next(
            (
                i
                for i, b in enumerate(getattr(archive_block.item_block, 'possible_blocks', []))
                if isinstance(b, EacImage)
            ),
            None,
        )
        if image_choice is None:
            raise Exception('This archive cannot hold images')
        image_block = archive_block.item_block.possible_blocks[image_choice]
        entry_block = archive_block.field_blocks_map['children'].child
        alias_block = entry_block.field_blocks_map.get('alias')
        alias_length = alias_block._get_static_length() if isinstance(alias_block, UTF8Block) else None
        items, skipped = [], []
        for path in file_paths:
            file_name = os.path.basename(path)
            try:
                image = ImageSerializer.new_image_data(path, image_block)
            except (UnidentifiedImageError, OSError) as ex:
                skipped.append([file_name, 'not an image' if isinstance(ex, UnidentifiedImageError) else str(ex)])
                continue
            entry = entry_block.new_data()
            entry['item'] = {'choice_index': image_choice, 'data': image}
            if alias_block is not None:
                entry['alias'] = entry_alias(file_name, alias_length)
            items.append(entry)
        return {'items': [self.render_data(x) for x in items], 'skipped': skipped}

    def deserialize_resource(self, id: str, file_paths: List[str], extra_opts=None) -> Any:
        """
        Deserialize a resource.

        Args:
            id: ID of the resource
            file_paths: List of file paths to use when deserializing
            extra_opts: Additional options for deserialization

        Returns:
            {'report': what the import did, for the user, or None}
        """
        (id, res_block, resource), _ = require_resource(id)
        serializer = get_serializer(res_block, resource)
        ResourceSerializer.reset_settings()
        updated_data = serializer.deserialize(file_paths, id, res_block, **(extra_opts or {}))
        # other resources the import changed too (the textures of a model), applied in the same undoable change
        related = getattr(serializer, 'deserialize_related', None) or {}
        changes = self._apply_deserialized(id, resource, updated_data)
        for related_id, related_data in related.items():
            (related_id, _, related_resource), _ = require_resource(related_id)
            changes += self._apply_deserialized(related_id, related_resource, related_data)
        if changes:
            ChangesService.append_changes(
                [
                    {
                        'id': '',
                        'timestamp': int(time.time() * 1000),
                        'op': 'bundle',
                        'changes': changes,
                    }
                ]
            )
        remove_previews(*(path_join(self.api.static_path, 'resources', *x.split('/')) for x in [id, *related]))
        return {'report': getattr(serializer, 'deserialize_report', None)}

    def _apply_deserialized(self, id: str, resource: Any, updated_data: Any) -> list:
        """Puts the deserialized data in place of the resource loaded under `id` (a dict is updated in place), returns
        the changes for the changes model and the frontend"""
        # Snapshot the data before applying the deserialized result, so we can diff it
        # afterwards and record the mutations as changes (same approach as run_custom_action).
        if isinstance(resource, bytes):
            # bytes cannot be updated in place: the parent holds them, the change carries them
            before = resource
            resource = updated_data
        else:
            before = copy.deepcopy(resource)
            with tree_edit():
                resource.clear()
                resource.update(updated_data)
        return self.api.resource_api._diff_to_changes(id, before, resource)
