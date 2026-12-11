"""
File API endpoint for TailsLab.
This module handles all file-related operations.
"""

import logging
import os
import traceback
from typing import Any, Dict, List, Optional

from config import general_config, set_config, SECTION_GENERAL
from library import require_file
from library.changes_service import ChangesService
from library.lazy import close_file_source
from library.new_files import new_file_bytes, new_file_formats
from library.loader import clear_file_cache, path_to_name, pin_file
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
        # the files open in the GUI's tabs, id -> path: their trees stay in the file cache (pinned)
        self.open_files: Dict[str, str] = {}
        # the id of the active tab's file (`set_active_file`)
        self.active_file: Optional[str] = None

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
        Opens the files handed to the app before (the initial file, OS open events), each in a tab.
        """
        self.api.frontend_ready()

    def set_active_file(self, path: Optional[str]):
        """The file of the GUI's active tab: its tab is opened last when the page loads again (`tab_paths`). None (a page
        without tabs, as a page loading again is before it gets them back) keeps the one known"""
        if path:
            self.active_file = path_to_name(path)

    def add_tab(self, path: str):
        """A file the GUI is asked to open in a tab: one of the window's tabs (`tab_paths`) before the page asks for it"""
        self.open_files.setdefault(path_to_name(path), path)

    def tab_paths(self) -> List[str]:
        """The files open in tabs, in the order they were opened, the active one last"""
        return sorted(self.open_files.values(), key=lambda path: path_to_name(path) == self.active_file)

    def open_file(self, path: str, force_reload: bool = False, update_recent_files: bool = True) -> Dict[str, Any]:
        """
        Open a file in a tab of the GUI and return its data. The other open files stay open. A file already open
        returns its data in memory, with its unsaved changes.

        Args:
            path: Path to the file
            force_reload: Read the file from disk again: its changes are dropped from the history
            update_recent_files: Whether to update the recent files list

        Returns:
            File data: {'name', 'schema', 'data'}
        """
        if not path or not isinstance(path, str):
            return {'name': None, 'schema': None, 'data': None}
        name = path_to_name(path)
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
                ChangesService.forget_file(name)
                clear_file_cache(path)
            self.open_files[name] = path
            (name, block, data) = require_file(path)
            pin_file(path)
        except Exception as ex:
            traceback.print_exc()
            return {
                'name': name,
                'schema': None,
                'data': self.render_data({'error_class': ex.__class__.__name__, 'error_text': str(ex)}),
            }
        return {'name': name, 'schema': convert_bytes(block.schema), 'data': self.render_data(data)}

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

    def close_file(self, path: str) -> Dict[str, Any]:
        """
        Close the file of a tab: its changes are dropped from the history (a change of it and another file keeps the
        other file's part) and its tree from the cache.

        Returns:
            Dict with operation status
        """
        name = path_to_name(path)
        if name not in self.open_files:
            return {'success': False, 'message': f'{path} is not open'}
        del self.open_files[name]
        ChangesService.forget_file(name)
        clear_file_cache(path)
        return {'success': True, 'message': f'File {path} closed and removed from cache'}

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
        Save a file open in a tab: its data in memory, with its changes. Only this file is written: a change of another
        file is saved from that file's tab.

        Args:
            path: Path to the file

        Returns:
            {'data': the file data read back, 'size': bytes written}
        """
        (name, block, data) = require_file(path)
        bts = block.pack(data)
        self._write_file(path, bts)
        ChangesService.on_file_saved(name)
        clear_file_cache(path)
        (name, block, data) = require_file(path)
        pin_file(path)
        return {'data': self.render_data(data), 'size': len(bts)}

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
        if path_to_name(path) in self.open_files:
            raise Exception(f'{path} is open in a tab: close it first')
        # checked before writing: a file the loader would not read at this path is not written over an existing one
        _, bts = new_file_bytes(format_id, path)
        # unloaded parts of an open tree must not read the file being overwritten
        close_file_source(path)
        with open(path, 'wb') as file:
            file.write(bts)
