"""
Main API class for TailsLab.
This class initializes and manages all API endpoints.
"""

import logging
import os
import threading
from typing import List, Set

from api.bridge import bridge
from library.edit_warnings import edit_warnings
from .endpoints.conversion_api import ConversionAPI
from .endpoints.file_api import FileAPI
from .endpoints.file_dialog_api import FileDialogAPI
from .endpoints.resource_api import ResourceAPI
from .endpoints.serialization_api import SerializationAPI
from .endpoints.changes_api import ChangesAPI
from version import __version__

_frontend_logger = logging.getLogger('frontend')


class API:
    """
    Main API class that initializes and manages all API endpoints.
    This provides a clean boundary between the frontend and backend.
    """

    def __init__(self, static_path: str, initial_file_path: str = None):
        """
        Initialize the API with all endpoints.

        Args:
            static_path: Path to the static files directory
            initial_file_path: Optional path to a file to open when the GUI starts
        """
        self.static_path = static_path
        # files to open in tabs once the frontend is ready (the initial file, OS open events meanwhile)
        # (absolute: a file's tab and the ids of its resources are by its path, the same file opened another way meets it)
        self._pending_paths: List[str] = [os.path.abspath(initial_file_path)] if initial_file_path else []
        self._pending_lock = threading.Lock()

        # Initialize endpoints
        self.file_api = FileAPI(self)
        self.resource_api = ResourceAPI(self)
        self.serialization_api = SerializationAPI(self)
        self.conversion_api = ConversionAPI(self)
        self.changes_api = ChangesAPI(self)
        self.file_dialog_api = FileDialogAPI(self)

        # Register all API endpoints
        self._register_endpoints()

    def _register_endpoints(self):
        """Register all API endpoints with bridge."""
        # File API
        bridge.expose(self.file_api.on_angular_ready)
        bridge.expose(self.file_api.open_file)
        bridge.expose(self.file_api.open_file_with_system_app)
        bridge.expose(self.file_api.open_url)
        bridge.expose(self.file_api.find_files)
        bridge.expose(self.file_api.save_file)
        bridge.expose(self.file_api.new_file_formats)
        bridge.expose(self.file_api.create_new_file)
        bridge.expose(self.file_api.close_file)
        bridge.expose(self.file_api.set_active_file)

        # Resource API
        bridge.expose(self.resource_api.retrieve_value)
        bridge.expose(self.resource_api.load_lazy_part)
        bridge.expose(self.resource_api.run_custom_action)
        bridge.expose(self.resource_api.get_new_item_data)
        bridge.expose(self.resource_api.get_trailing_optional_field_data)
        bridge.expose(self.resource_api.archive_image_stats)
        bridge.expose(self.resource_api.texture_pack_textures)
        bridge.expose(self.resource_api.palette_usage)
        bridge.expose(self.resource_api.spatial_handles)
        bridge.expose(self.resource_api.spatial_move)
        bridge.expose(self.resource_api.spatial_action)
        bridge.expose(self.resource_api.spatial_textures)
        bridge.expose(self.resource_api.spatial_models)
        bridge.expose(self.resource_api.track_slots)
        bridge.expose(self.resource_api.save_track)
        bridge.expose(self.resource_api.mesh_normals)
        bridge.expose(self.resource_api.mesh_auto_normals)
        bridge.expose(self.resource_api.linked_files)
        bridge.expose(self.resource_api.pick_linked_file)
        bridge.expose(edit_warnings)

        # Serialization API
        bridge.expose(self.serialization_api.serialize_resource)
        bridge.expose(self.serialization_api.deserialize_resource)
        bridge.expose(self.serialization_api.new_images_from_files)
        bridge.expose(self.serialization_api.serialize_chunks)
        bridge.expose(self.serialization_api.asset_sources)
        bridge.expose(self.serialization_api.area_textures)
        bridge.expose(self.serialization_api.serialize_preview_asset)

        # Conversion API
        bridge.expose(self.conversion_api.convert_files)
        bridge.expose(self.conversion_api.get_general_config)
        bridge.expose(self.conversion_api.get_conversion_config)
        bridge.expose(self.conversion_api.patch_general_config)
        bridge.expose(self.conversion_api.patch_conversion_config)
        bridge.expose(self.conversion_api.get_conversion_presets)
        bridge.expose(self.conversion_api.select_conversion_preset)
        bridge.expose(self.conversion_api.create_conversion_preset)
        bridge.expose(self.conversion_api.delete_conversion_preset)
        bridge.expose(self.conversion_api.test_executable)
        bridge.expose(self.conversion_api.detect_executable_path)
        bridge.expose(self.conversion_api.is_first_run)

        # Changes API
        bridge.expose(self.changes_api.changes_state)
        bridge.expose(self.changes_api.get_changes)
        bridge.expose(self.changes_api.on_fe_update)

        # Version API
        bridge.expose(self.get_version)

        # Frontend log (frontend/src/assets/js-error-logger.js)
        bridge.expose(self.log_frontend_message)

        # File dialog API
        bridge.expose(self.file_dialog_api.open_file_dialog)
        bridge.expose(self.file_dialog_api.save_file_dialog)
        bridge.expose(self.file_dialog_api.select_directory_dialog)

    def open_paths(self, paths: List[str]):
        """Opens files in tabs of the GUI (OS open events, a second launch handing its file over): at once when the
        frontend is ready, else once it is"""
        paths = [os.path.abspath(path) for path in paths]
        with self._pending_lock:
            if not bridge.frontend_ready.is_set():
                self._pending_paths.extend(paths)
                return
        self._open_in_tabs(paths)

    def frontend_ready(self):
        """The frontend can receive Python -> JS calls: the files of the tabs open again, each in a tab, the active one
        last (a page loaded again: the dev server's reload after a rebuild, their data in memory with its unsaved
        changes), then the files handed to the app before"""
        with self._pending_lock:
            pending, self._pending_paths = self._pending_paths, []
            bridge.frontend_ready.set()
        tabs = [os.path.abspath(p) for p in self.file_api.tab_paths()]
        self._open_in_tabs(tabs + pending, restored=set(tabs) - set(pending))

    def _open_in_tabs(self, paths: List[str], restored: Set[str] = frozenset()):
        """Opens files in tabs of the page. Each is a tab of the window from now on (`FileAPI.add_tab`): a page loaded
        again before it asked for the file (the dev server reloads it at times right after the start) opens it again.
        The files of `restored` (the page's tabs, not handed over again) open as restored tabs, which the page doesn't
        list in its Recent files"""
        for path in dict.fromkeys(os.path.abspath(p) for p in paths):
            self.file_api.add_tab(path)
            bridge.open_arg_file(path, path in restored)

    def get_version(self) -> str:
        """Return the current application version."""
        return __version__

    def log_frontend_message(self, level: str, message: str):
        """Write a frontend message (uncaught exception, console.error, a diagnostic) to the log, every line prefixed
        with [JS]. Levels: 'info', 'warning', anything else is an error"""
        text = '\n'.join(f'[JS] {line}' for line in str(message)[:20000].splitlines())
        levels = {'info': logging.INFO, 'warning': logging.WARNING}
        _frontend_logger.log(levels.get(level, logging.ERROR), text)
