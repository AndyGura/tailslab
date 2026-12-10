"""
File API endpoint for TailsLab.
This module handles all file-related operations.
"""

import logging
import os
import traceback
from typing import Dict, Any

from api.bridge import bridge
from config import general_config, set_config, SECTION_GENERAL
from library import require_file
from library.changes_service import ChangesService
from library.lazy import close_file_source
from library.new_files import new_file_bytes, new_file_formats
from library.loader import clear_file_cache, id_to_path, path_to_name, pin_file
from library.utils import path_join
from library.utils.file_utils import start_file, find_files_case_insensitive
from serializers.misc.json_utils import convert_bytes, serialize_exceptions


class FileAPI:
    """
    API endpoint for file-related operations.
    """

    def __init__(self, api):
        """
        Initialize the FileAPI endpoint.

        Args:
            api: The main API instance
        """
        self.api = api
        self.current_file_name = None
        self.current_file_data = None
        self.current_file_block = None

    def render_data(self, data):
        """
        Render data for frontend consumption.

        Args:
            data: The data to render

        Returns:
            Rendered data
        """
        return convert_bytes(serialize_exceptions(data))

    def on_angular_ready(self):
        """
        Called when Angular is ready.
        Opens the initial file if one was specified.
        """
        if self.api.initial_file_path:
            bridge.open_arg_file(self.api.initial_file_path)
        # Signal that the frontend is now able to receive Python -> JS calls, so
        # files handed to the app afterwards (e.g. via a macOS "open document"
        # Apple Event) can be opened live instead of being buffered.
        bridge.frontend_ready.set()

    def open_file(self, path: str, force_reload: bool = False, update_recent_files: bool = True) -> Dict[str, Any]:
        """
        Open a file and return its data.

        Args:
            path: Path to the file
            force_reload: Whether to force reload the file from disk
            update_recent_files: Whether to update the recent files list

        Returns:
            File data
        """
        if not path or not isinstance(path, str):
            return {'name': None, 'schema': None, 'data': None}
        try:
            if update_recent_files:
                # Update recent files
                abs_path = os.path.abspath(path)
                recent_files = general_config().recent_files
                if not isinstance(recent_files, list):
                    recent_files = []
                if abs_path in recent_files:
                    recent_files.remove(abs_path)
                recent_files.insert(0, abs_path)
                recent_files = recent_files[:10]
                set_config(SECTION_GENERAL, 'recent_files', ','.join(recent_files))
            if force_reload:
                clear_file_cache(path)
            # one file is open at a time: the previous one and its tree are dropped
            if self.current_file_name and self.current_file_name != path_to_name(path):
                clear_file_cache(id_to_path(self.current_file_name))
            (name, block, data) = require_file(path)
            pin_file(path)
            self.current_file_name = name
            self.current_file_data = data
            self.current_file_block = block
        except Exception as ex:
            traceback.print_exc()
            self.current_file_data = {
                'error_class': ex.__class__.__name__,
                'error_text': str(ex),
            }
            self.current_file_name = path
            self.current_file_block = None
        finally:
            ChangesService.clear()

        return {
            'name': self.current_file_name,
            'schema': convert_bytes(self.current_file_block.schema) if self.current_file_block else None,
            'data': self.render_data(self.current_file_data),
        }

    def open_file_with_system_app(self, path: str):
        if os.path.isabs(path):
            start_file(path)
        else:
            if path.startswith('/') or path.startswith('\\'):
                path = path[1:]
            start_file(path_join(self.api.static_path, path))

    def find_files(self, patterns: list) -> list:
        """
        Find existing files matching glob patterns (wildcards in the file name only), ignoring letter case.

        Args:
            patterns: Glob patterns, in order of preference

        Returns:
            Paths of found files, in order of the patterns
        """
        return find_files_case_insensitive(patterns)

    def open_url(self, url: str):
        """
        Open a URL in the default system browser.

        Args:
            url: The URL to open
        """
        import webbrowser

        webbrowser.open(url)

    def close_file(self) -> Dict[str, Any]:
        """
        Close the current file and dispose it from cache.

        Returns:
            Dict with operation status
        """
        if self.current_file_name:
            clear_file_cache(self.current_file_name)
            file_name = self.current_file_name
            self.current_file_name = None
            self.current_file_data = None
            self.current_file_block = None
            ChangesService.clear()
            return {'success': True, 'message': f'File {file_name} closed and removed from cache'}
        else:
            return {'success': False, 'message': 'No file is currently open'}

    @staticmethod
    def _write_file(path: str, bts: bytes):
        # unloaded parts of the old tree must not read the file being overwritten
        close_file_source(path)
        with open(path, 'wb') as file:
            file.write(bts)
            file.flush()
            os.fsync(file.fileno())
        # the file on disk is what was saved, before the changes count as saved
        written = os.path.getsize(path)
        if written != len(bts):
            raise IOError(f'{path} holds {written} bytes after saving {len(bts)}')
        logging.getLogger(__name__).info('Saved %s (%d bytes)', path, len(bts))

    def save_file(self, path: str) -> Dict:
        """
        Save changes to a file, and to the other files changed with it (a track editor changes its linked files).

        Args:
            path: Path to the file

        Returns:
            {'data': the file data read back, 'size': bytes written}
        """
        # the other files with changes first (a track editor changes its linked files: the props of a COL file), each
        # from its tree in the file cache, which holds them (pinned while they have changes)
        for name in sorted(ChangesService.unsaved_files() - {path_to_name(path)}):
            other_path = id_to_path(name)
            (_, block, data) = require_file(other_path)
            self._write_file(other_path, block.pack(data))
            clear_file_cache(other_path)
        bts = self.current_file_block.pack(self.current_file_data)
        self._write_file(path, bts)
        ChangesService.on_file_saved()
        clear_file_cache(path)
        (name, block, data) = require_file(path)
        pin_file(path)
        self.current_file_name = name
        self.current_file_data = data
        self.current_file_block = block
        return {'data': self.render_data(self.current_file_data), 'size': len(bts)}

    def new_file_formats(self) -> list:
        """
        Formats the New file dialog offers.

        Returns:
            Formats of `library.new_files`, in dialog order
        """
        return new_file_formats()

    def create_new_file(self, path: str, format_id: str):
        """
        Create a new empty file of given format.

        Args:
            path: Path where to save the file
            format_id: Id of a `library.new_files` format (e.g. 'ffn')
        """
        # checked before writing: a file the loader would not read at this path is not written over an existing one
        _, bts = new_file_bytes(format_id, path)
        # unloaded parts of an open tree must not read the file being overwritten
        close_file_source(path)
        with open(path, 'wb') as file:
            file.write(bts)
