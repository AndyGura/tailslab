"""
Resource API endpoint for TailsLab.
This module handles all resource-related operations.
"""

import copy
import time
from typing import Dict, Any, List, Optional

from library.changes_service import log as changes_log
from library import require_resource
from library.changes_service import ChangesService
from library.lazy import LazyDict, load_all, tree_edit
from library.spatial_edit import apply_mesh_normals, apply_spatial_action, apply_spatial_moves
from library.read_blocks.optional import OptionalBlock, TrailingOptionalBlock
from library.utils import path_join
from api.preview_folder import remove_previews
from library.utils.id import join_id
from serializers.misc.json_utils import convert_bytes, serialize_exceptions


def _binary_delta(old: bytes, new: bytes) -> Dict[str, Any]:
    """A 'binary_delta' change of bytes `old` to `new`: the range between their common start and end (a texture of a
    texture pack's data, not the megabytes around it)"""
    import numpy as np

    a, b = np.frombuffer(bytes(old), dtype=np.uint8), np.frombuffer(bytes(new), dtype=np.uint8)
    limit = min(len(a), len(b))
    differ = np.flatnonzero(a[:limit] != b[:limit])
    start = int(differ[0]) if len(differ) else limit
    differ = np.flatnonzero(a[::-1][: limit - start] != b[::-1][: limit - start])
    end = int(differ[0]) if len(differ) else limit - start
    return {
        'op': 'binary_delta',
        'index': start,
        'oldPart': list(old[start : len(old) - end]),
        'newPart': list(new[start : len(new) - end]),
    }


class ResourceAPI:
    """
    API endpoint for resource-related operations.
    """

    def __init__(self, api):
        """
        Initialize the ResourceAPI endpoint.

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

    def retrieve_value(self, resource_id: str) -> Any:
        """
        Retrieve a value from a resource.

        Args:
            resource_id: ID of the resource

        Returns:
            The resource value
        """
        (_, _, resource), _ = require_resource(resource_id)
        # a whole value, for code which reads it as a tree: every lazy part inside is parsed
        return self.render_data(load_all(resource))

    def load_lazy_part(self, resource_id: str) -> Any:
        """
        Parse an unloaded lazy part (archive entry, bundle chunk) and return its rendered data. Lazy parts
        nested in it stay unloaded, rendered as markers.

        Args:
            resource_id: ID of the lazy part

        Returns:
            The rendered data of the part
        """
        (_, _, resource), _ = require_resource(resource_id)
        if isinstance(resource, LazyDict):
            resource.load()
        return self.render_data(resource)

    def run_custom_action(self, resource_id: str, action: Dict, args: Dict):
        """
        Run a custom action on a resource.

        Args:
            resource_id: ID of the resource
            action: Action to run
            args: Arguments for the action

        Returns:
            Result of the action
        """
        (name, res_block, read_data), _ = require_resource(resource_id)
        action_func = getattr(res_block, f'action_{action["method"]}')

        if action.get('is_pure', False):
            action_func(name=name, read_data=read_data, id=resource_id, **args)
            return

        # Snapshot the data before the action runs, so we can diff it afterwards and record
        # the mutations as changes in the changes model and notify the frontend.
        before = copy.deepcopy(read_data)
        with tree_edit():
            action_func(name=name, read_data=read_data, id=resource_id, **args)
        # the action already applied the mutations to read_data in place
        self._append_bundle(self._diff_to_changes(resource_id, before, read_data), structure=True)

    def spatial_handles(self, resource_id: str, kind: str, chunks: List[int] = None) -> List[Dict[str, Any]]:
        """
        Handles of a spatial edit kind (library/spatial_edit.py) in the given chunks of the track viewer.

        Args:
            resource_id: ID of a block declaring `spatial_edit` in its schema
            kind: The edit kind
            chunks: Chunk indices, None for all

        Returns:
            The handles, positions in export space
        """
        _, res_block, read_data = self._spatial_edit_resource(resource_id, kind)
        return self.render_data(res_block.spatial_handles(read_data, kind, chunks))

    def spatial_move(self, resource_id: str, kind: str, moves: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Moves handles of a spatial edit kind, all at once: the block changes its data (one undoable change, sent to
        the GUI like the changes of custom actions) and the handles are read back from it.

        Args:
            moves: [{'id': handle id, 'position': [x, y, z], 'rotation': [x, y, z, w] or None}], export space

        Returns:
            {'handles': the handles as stored, in the order of `moves`, 'changed': whether any value changed}
        """
        resource_id, res_block, read_data = self._spatial_edit_resource(resource_id, kind)
        # added to the history while the files it changes are held in the file cache
        changes, handles = apply_spatial_moves(resource_id, res_block, read_data, kind, moves, self._append_bundle)
        changes_log.debug(
            f'✏️ {kind} move of {", ".join(m["id"] for m in moves[:8])}{"..." if len(moves) > 8 else ""}: {len(changes)} values'
        )
        return self.render_data({'handles': handles, 'changed': bool(changes)})

    def spatial_action(self, resource_id: str, kind: str, action: str, args: Dict[str, Any]) -> Dict[str, Any]:
        """
        An edit of a spatial edit kind's handles other than a move (`SpatialEditable.spatial_action`: a route's point
        added, inserted or deleted, the route closed or reversed), one undoable change.

        Returns:
            {'changed': whether any value changed, ...: what the action tells, e.g. 'ids' of the handles to select}
        """
        resource_id, res_block, read_data = self._spatial_edit_resource(resource_id, kind)
        changes, result = apply_spatial_action(
            resource_id, res_block, read_data, kind, action, args or {}, self._append_bundle
        )
        changes_log.debug(f'✏️ {kind} {action}: {len(changes)} values')
        return self.render_data({**result, 'changed': bool(changes)})

    def spatial_textures(self, resource_id: str, kind: str, handle_ids: List[str]) -> List[Dict[str, Any]]:
        """
        The textures the handles of a spatial edit kind draw (`SpatialEditable.spatial_textures`: a track's props, the
        polygons at terrain vertices, a model's polygons), each found in the file holding it: the GUI's "Edit texture"
        opens that file in its tab and selects the texture there.

        Returns:
            [{'name', 'resource_id' (None when not found), 'missing' (why), 'watch_id' (the resource whose changes change
            the texture as drawn)}]
        """
        resource_id, res_block, read_data = self._spatial_edit_resource(resource_id, kind)
        refs = res_block.spatial_textures(read_data, kind, [str(x) for x in handle_ids or []], resource_id)
        return self.render_data([ref.as_dict() for ref in refs])

    def spatial_models(self, resource_id: str, kind: str, handle_ids: List[str]) -> List[Dict[str, Any]]:
        """
        The models the handles of a spatial edit kind draw (`SpatialEditable.spatial_models`: a track's props), each
        found in the file holding it: the GUI's "Edit model" opens that file in its tab and selects the model there.

        Returns:
            [{'name', 'resource_id' (None when not found), 'missing' (why), 'watch_id'}]
        """
        resource_id, res_block, read_data = self._spatial_edit_resource(resource_id, kind)
        refs = res_block.spatial_models(read_data, kind, [str(x) for x in handle_ids or []], resource_id)
        return self.render_data([ref.as_dict() for ref in refs])

    def track_slots(self, resource_id: str) -> List[Dict[str, Any]]:
        """
        The races a world's edited race can be saved as (the block's `track_slots`: an NFSU race bundle's races of the
        same kind and city).

        Returns:
            [{'race', 'name', 'kind', 'path', 'exists', 'current'}]
        """
        (_, res_block, read_data), _ = require_resource(resource_id)
        return self.render_data(res_block.track_slots(read_data, resource_id))

    def save_track(self, resource_id: str, race: int) -> Dict[str, Any]:
        """
        Writes the world's race, as edited, as the race `race` (the block's `save_track`), besides the opened file.

        Returns:
            {'files': the files written}
        """
        (_, res_block, read_data), _ = require_resource(resource_id)
        return self.render_data({'files': res_block.save_track(read_data, resource_id, int(race))})

    @staticmethod
    def _spatial_edit_resource(resource_id: str, kind: str):
        """(id, block, data) of the resource whose block gives the handles of `kind` of the resource `resource_id`: its
        own, or another resource of its file (`SpatialEditable.spatial_edit_resource`: an NFS6 car's dummies are the
        bones of its skeleton.o)"""
        (_, res_block, read_data), _ = require_resource(resource_id)
        edited_id = res_block.spatial_edit_resource(resource_id, kind)
        if edited_id != resource_id:
            (_, res_block, read_data), _ = require_resource(edited_id)
        return edited_id, res_block, read_data

    def mesh_normals(self, resource_id: str, normals: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Sets vertex normals of a model (a `MeshSpatialEditable` with `mesh_has_normals`), one undoable change.

        Args:
            normals: [{'id': vertex handle id, 'normal': [x, y, z]}], export space, made unit vectors; a vertex with
                split normals (the handle's `normals`) may have 'normals': [[x, y, z] or None (unchanged), ...]

        Returns:
            {'changed': whether any value changed}
        """
        (_, res_block, read_data), _ = require_resource(resource_id)
        return self._set_normals(
            resource_id,
            res_block,
            read_data,
            {int(n['id']): n['normals'] if n.get('normals') is not None else n['normal'] for n in normals},
        )

    def mesh_auto_normals(self, resource_id: str, vertices: Optional[List[str]] = None) -> Dict[str, Any]:
        """
        Recalculates vertex normals of a model from its polygons (`MeshSpatialEditable.mesh_auto_normals`), one undoable
        change.

        Args:
            vertices: vertex handle ids, None for every vertex of a polygon

        Returns:
            {'changed': whether any value changed}
        """
        (_, res_block, read_data), _ = require_resource(resource_id)
        wanted = None if vertices is None else [int(v) for v in vertices]
        return self._set_normals(resource_id, res_block, read_data, res_block.mesh_auto_normals(read_data, wanted))

    def _set_normals(self, resource_id: str, block, read_data, normals: Dict[int, List[float]]) -> Dict[str, Any]:
        changes, _ = apply_mesh_normals(resource_id, block, read_data, normals, self._append_bundle)
        changes_log.debug(f'✏️ normals of {len(normals)} vertices: {len(changes)} values')
        return self.render_data({'changed': bool(changes)})

    @staticmethod
    def _append_bundle(changes: List[Dict[str, Any]], structure: bool = False):
        """Sends the changes of the backend to the GUI as one undoable change (`structure`: a custom action's, which may
        change the data's structure; a spatial edit's values do not)"""
        if changes:
            ChangesService.append_changes(
                [{'id': '', 'timestamp': int(time.time() * 1000), 'op': 'bundle', 'changes': changes}], structure
            )

    def linked_files(self, resource_id: str) -> List[Dict[str, Any]]:
        """
        The files besides its own one the resource's export and GUI editor read (library/linked_files.py), for the
        GUI's linked files panel.

        Returns:
            [{'key', 'label', 'description', 'folder', 'found': the file read automatically (None: none found),
            'options': the files offered to pick, 'picked': the path picked in the GUI ('' none, None: automatic),
            'path': the one read (None: none)}]
        """
        (id, block, _), _ = require_resource(resource_id)
        serializer_class = block.serializer_class() if not isinstance(block, Exception) else None
        declared = list(getattr(serializer_class, 'linked_files', [])) + list(getattr(block, 'linked_files', []))
        result = []
        for linked in declared:
            if linked.is_used_by(id) and all(x['key'] != linked.key for x in result):
                result.append(linked.info(id))
        return result

    def pick_linked_file(self, resource_id: str, key: str, path: Optional[str]) -> List[Dict[str, Any]]:
        """
        Makes the exports and GUI editors of every resource of the file of `resource_id` read `path` as the linked file
        `key` ('' none, None: the one found again). The resource's preview files are deleted, the GUI exports it again.

        Returns:
            `linked_files(resource_id)` after the change
        """
        from library.linked_files import linked_file

        linked_file(key).pick(resource_id, path)
        remove_previews(path_join(self.api.static_path, 'resources', *resource_id.split('/')))
        return self.linked_files(resource_id)

    def _diff_to_changes(self, base_id: str, old: Any, new: Any) -> List[Dict[str, Any]]:
        """
        Recursively diff two data trees and produce a list of 'set' change entries.
        Ids are built with join_id so they match the ones the frontend generates.
        """
        timestamp = int(time.time() * 1000)
        changes: List[Dict[str, Any]] = []

        def walk(cur_id: str, o: Any, n: Any):
            if o == n:
                return
            if isinstance(o, dict) and isinstance(n, dict) and o.keys() != n.keys() and cur_id != base_id:
                # another record (an archive entry or a part of another type): changes of single keys cannot remove a
                # key, the record is set whole
                changes.append({'id': cur_id, 'timestamp': timestamp, 'op': 'set', 'oldValue': o, 'newValue': n})
            elif isinstance(o, dict) and isinstance(n, dict):
                # the root has no parent to be set in (a file's): its keys are set one by one; a key added or gone is
                # marked so (`oldAbsent` / `newAbsent`): undone or done again, it is removed, not set to None
                for key in [*n, *(k for k in o if k not in n)]:
                    before = len(changes)
                    walk(join_id(cur_id, str(key)), o.get(key), n.get(key))
                    if key not in o or key not in n:
                        for change in changes[before:]:
                            change['oldAbsent' if key not in o else 'newAbsent'] = True
            elif (
                isinstance(o, list) and isinstance(n, list) and len(n) > len(o) and all(isinstance(x, dict) for x in n)
            ):
                # entries added at the end (an archive): the others are diffed one by one
                for i, (oi, ni) in enumerate(zip(o, n)):
                    walk(join_id(cur_id, str(i)), oi, ni)
                for i in range(len(o), len(n)):
                    changes.append(
                        {'id': cur_id, 'timestamp': timestamp, 'op': 'array_insert', 'index': i, 'value': n[i]}
                    )
            elif isinstance(o, list) and isinstance(n, list) and len(o) == len(n):
                if len(n) > 0 and isinstance(n[0], (str, int, float, bool, type(None))):
                    too_different = False
                    changed_items = 0
                    for oi, ni in zip(o, n):
                        if oi != ni:
                            changed_items += 1
                            if changed_items >= len(n) * 0.33:
                                too_different = True
                                break
                    if too_different:
                        changes.append(
                            {
                                'id': cur_id,
                                'timestamp': timestamp,
                                'op': 'set',
                                'oldValue': o,
                                'newValue': n,
                            }
                        )
                        return
                for i, (oi, ni) in enumerate(zip(o, n)):
                    walk(join_id(cur_id, str(i)), oi, ni)
            elif isinstance(o, (bytes, bytearray)) and isinstance(n, (bytes, bytearray)):
                changes.append({'id': cur_id, 'timestamp': timestamp, **_binary_delta(o, n)})
            else:
                changes.append(
                    {
                        'id': cur_id,
                        'timestamp': timestamp,
                        'op': 'set',
                        'oldValue': o,
                        'newValue': n,
                    }
                )

        walk(base_id, old, new)
        return changes

    # FIXME this function looks strange. Can we make ut get_new_data and provide id with "/0" suffix for array,
    # and do not look intho block child attribute?
    def get_new_item_data(self, resource_id: str, patch) -> Any:
        """
        Get new item data for a resource.

        Args:
            resource_id: ID of the resource

        Returns:
            The new item data
        """
        (_, res_block, _) = require_resource(resource_id)[0]
        if isinstance(res_block, OptionalBlock):
            res_block = res_block.child
        if hasattr(res_block, 'child'):
            return self.render_data(res_block.child.new_data(patch))
        return None

    def archive_image_stats(self, image_id: str) -> Dict[str, Any]:
        """
        Color models and mipmaps of the other images of the archive (SHPI) holding the image `image_id`, so that the
        GUI can tell which choices the file already uses.

        Returns:
            {'images': n, 'color_models': {resource_id: count}, 'with_mipmaps': n}
        """
        from library.read_blocks.archives import ArchiveBlock
        from library.utils.id import parse_item_id
        from resources.eac.bitmaps import EacImage

        stats = {'images': 0, 'color_models': {}, 'with_mipmaps': 0}
        item_id = parse_item_id(image_id)
        if item_id is None:
            return stats
        archive_id, own_index = item_id
        (_, archive_block, archive), _ = require_resource(archive_id)
        if not isinstance(archive_block, ArchiveBlock):
            return stats
        for i, _, _, image in archive_block.items(archive, EacImage):
            if i == own_index:
                continue
            stats['images'] += 1
            resource_id = image['resource_id']
            stats['color_models'][resource_id] = stats['color_models'].get(resource_id, 0) + 1
            stats['with_mipmaps'] += image.get('mipmaps') is not None
        return stats

    def texture_pack_textures(self, pack_id: str) -> List[Dict[str, Any]]:
        """
        The textures of a Black Box texture pack (`texture_pack_entries`): name, path of the texture's record in the
        pack (its resource: `PackTextureSerializer`), format, width, height, mipmaps
        """
        from serializers.misc.pack_textures import texture_pack_entries

        return texture_pack_entries(pack_id)

    def palette_usage(self, palette_id: str) -> List[int]:
        """
        Indices of the palette `palette_id` the 8Bit images using it hold: the image of an embedded palette, or the
        images of the SHPI which take this palette item (by name, `determine_palette_for_8_bit_bitmap`)

        Returns:
            sorted indices
        """
        from library.read_blocks.archives import ArchiveBlock
        from library.utils.id import parse_item_id
        from resources.eac.bitmaps import EacImage
        from resources.eac.utils import determine_palette_for_8_bit_bitmap

        (_, _, palette), _ = require_resource(palette_id)
        images = []
        if palette_id.endswith('/embedded_palette'):
            image_id = palette_id[: -len('/embedded_palette')]
            (_, image_block, image), _ = require_resource(image_id)
            images.append(image)
        else:
            item_id = parse_item_id(palette_id)
            if item_id is None:
                return []
            (_, archive_block, archive), _ = require_resource(item_id[0])
            if not isinstance(archive_block, ArchiveBlock):
                return []
            for i, _, image_block, image in archive_block.items(archive, EacImage):
                if image.get('resource_id') != '8Bit':
                    continue
                image_id = join_id(item_id[0], 'children', str(i), 'item', 'data')
                _, used_palette = determine_palette_for_8_bit_bitmap(image_block, image, image_id)
                if used_palette is palette:
                    images.append(image)
        used = set()
        for image in images:
            if image.get('resource_id') == '8Bit':
                used.update(image['bitmap'])
                used.update(image.get('mipmaps') or [])
        return sorted(used)

    def get_trailing_optional_field_data(self, resource_id: str) -> Any:
        """
        Get freshly-created data for a `TrailingOptionalBlock` field itself (as opposed to
        `get_new_item_data`, which creates a new *item* for a container found under an optional
        field). Used by the GUI's presence checkbox when the user turns a currently-absent
        (`None`) trailing field on.

        Args:
            resource_id: ID of the `TrailingOptionalBlock` field

        Returns:
            `child.new_data()` for that field, or `None` if it isn't a `TrailingOptionalBlock`
        """
        (_, res_block, _) = require_resource(resource_id)[0]
        if not isinstance(res_block, TrailingOptionalBlock):
            return None
        return self.render_data(res_block.child.new_data())
