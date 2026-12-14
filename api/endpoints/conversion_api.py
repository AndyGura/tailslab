import os
import subprocess
import traceback
from collections import defaultdict
from multiprocessing import Pool, cpu_count
from typing import Dict, Any

from api.bridge import bridge

import config
from library import require_file
from library.loader import clear_file_cache
from library.utils import format_exception, path_join
from library.utils.executable_detection import detect_blender_path, detect_ffmpeg_path
from library.utils.logging_setup import setup_logging, is_stdout_redirected
from serializers import get_serializer
from serializers.base import write_skipped


def _init_worker(redirect_stdout: bool):
    """A conversion process converts the files on disk: a forked one (Linux) drops the trees of the files open in the
    GUI's tabs it was forked with, their unsaved changes included"""
    from library import loader

    setup_logging(redirect_stdout)
    loader.files_cache.clear()
    loader.pinned_files.clear()


def _export_file(base_input_path: str, path: str, out_path: str, custom_settings: Dict[str, Any]):
    """Converts a file in a conversion process (a function of the module: the processes get its arguments only, not
    the GUI's API)"""
    try:
        (name, block, data) = require_file(path)
        serializer = get_serializer(block, data)
        serializer.patch_settings(custom_settings)
        rel_path = path[len(base_input_path) :]
        if not rel_path:
            is_dir = serializer.is_dir
            # DelegateBlock
            if callable(is_dir):
                is_dir = is_dir(block, data)
            if is_dir:
                rel_path = path.split('/')[-1]
        serializer.serialize(data, f'{out_path}/{rel_path}', id=name, block=block)
        return None
    except Exception as ex:
        traceback.print_exc()
        return ex
    finally:
        clear_file_cache(path)


class ConversionAPI:
    def __init__(self, api):
        """Initialize the ConversionAPI."""
        self.api = api
        self.current_progress = 0
        self.total_files = 0

    def get_general_config(self) -> Dict[str, Any]:
        return config.general_config().to_dict()

    def get_conversion_config(self, preset: str = None) -> Dict[str, Any]:
        return config.conversion_config(preset=preset or None).to_dict()

    def patch_general_config(self, config_obj: Dict) -> Dict[str, Any]:
        for key, value in config_obj.items():
            config.set_config(config.SECTION_GENERAL, key, value)
        return config.general_config().to_dict()

    def patch_conversion_config(self, config_obj: Dict, preset: str = None) -> Dict[str, Any]:
        config.patch_conversion_preset_settings(config_obj, preset or None)
        return config.conversion_config(preset=preset or None).to_dict()

    def _conversion_presets_state(self) -> Dict[str, Any]:
        return {
            'presets': config.list_conversion_presets(),
            'selected': config.get_selected_conversion_preset(),
        }

    def get_conversion_presets(self) -> Dict[str, Any]:
        """User-defined conversion presets and the one selected in the converter (None = no preset)."""
        return self._conversion_presets_state()

    def select_conversion_preset(self, preset: str = None) -> Dict[str, Any]:
        config.set_selected_conversion_preset(preset or None)
        return self._conversion_presets_state()

    def create_conversion_preset(self, name: str, copy_from: str = None) -> Dict[str, Any]:
        """Create a preset with the settings of copy_from (None = no preset) and select it."""
        config.create_conversion_preset(name, copy_from or None)
        config.set_selected_conversion_preset(name)
        return self._conversion_presets_state()

    def delete_conversion_preset(self, name: str) -> Dict[str, Any]:
        config.delete_conversion_preset(name)
        return self._conversion_presets_state()

    def test_executable(self, executable_path: str) -> Dict[str, Any]:
        """
        Test if an executable can be run.

        Args:
            executable_path: Path to the executable

        Returns:
            Dict with test result
        """
        try:
            # Try to run the executable with a simple command
            # For Blender, use --version
            # For FFmpeg, use -version
            if 'blender' in executable_path.lower():
                cmd = [executable_path, '--version']
            else:  # Assume FFmpeg
                cmd = [executable_path, '-version']

            # Run the command with a timeout
            result = subprocess.run(cmd, capture_output=True, text=True, timeout=5)

            # Check if the command was successful
            if result.returncode == 0:
                return {'success': True, 'message': 'Executable test passed'}
            else:
                return {'success': False, 'message': f'Executable test failed: {result.stderr}'}
        except subprocess.TimeoutExpired:
            return {'success': False, 'message': 'Executable test timed out'}
        except Exception as e:
            return {'success': False, 'message': f'Error testing executable: {str(e)}'}

    def is_first_run(self) -> bool:
        """Whether this is the very first time the app has been run on this machine."""
        return config.is_first_run()

    def detect_executable_path(self, kind: str) -> Dict[str, Any]:
        """
        Attempt to auto-detect the path to an executable, without touching stored config.

        Args:
            kind: "blender" or "ffmpeg"

        Returns:
            Dict with the detected path (or None) and a human-readable message
        """
        detector = detect_blender_path if kind == 'blender' else detect_ffmpeg_path
        path = detector()
        if path:
            return {'success': True, 'path': path, 'message': f'Found {kind} at: {path}'}
        return {
            'success': False,
            'path': None,
            'message': f'Could not auto-detect {kind}. Please set the path manually.',
        }

    def convert_files(
        self, input_path: str, output_path: str, custom_settings: Dict[str, Any] = None
    ) -> Dict[str, Any]:
        try:
            if not os.path.exists(input_path):
                return {'success': False, 'error': f'Input path does not exist: {input_path}'}

            if not os.path.exists(output_path):
                os.makedirs(output_path, exist_ok=True)
            self.current_progress = 0
            base_input_path = str(input_path)
            files_to_open = []
            if os.path.isdir(input_path):
                for subdir, dirs, files in os.walk(input_path):
                    files_to_open += [path_join(subdir, f) for f in files]
            else:
                files_to_open = [str(input_path).replace('\\', '/')]

            self.total_files = len(files_to_open)

            bridge.update_conversion_progress(0, self.total_files)

            def update_progress(result):
                self.current_progress += 1
                bridge.update_conversion_progress(self.current_progress, self.total_files)

            conversion_config = config.conversion_config(custom_settings)
            processes = conversion_config.multiprocess_processes_count
            if processes == 0:
                processes = cpu_count()

            import logging

            logging.info(f'Starting conversion of {self.total_files} files using {processes} processes')

            with Pool(processes=processes, initializer=_init_worker, initargs=(is_stdout_redirected(),)) as pool:
                results = [
                    pool.apply_async(
                        _export_file, (base_input_path, f, output_path, custom_settings), callback=update_progress
                    )
                    for f in files_to_open
                ]
                for result in results:
                    result.wait()
                results = [result.get() for result in results]

            skipped_resources = [(files_to_open[i], exc) for i, exc in enumerate(results) if isinstance(exc, Exception)]
            if skipped_resources:
                skipped_map = defaultdict(lambda: list())
                for name, ex in skipped_resources:
                    name = name.replace('\\', '/')
                    path, name = '/'.join(name.split('/')[:-1]), name.split('/')[-1]
                    skipped_map[path].append((name, format_exception(ex)))
                for path, skipped in skipped_map.items():
                    path_suffix = path[len(base_input_path) :]
                    if path_suffix.startswith('/'):
                        path_suffix = path_suffix[1:]
                    os.makedirs(path_join(output_path, path_suffix), exist_ok=True)
                    write_skipped(path_join(output_path, path_suffix), sorted(skipped, key=lambda x: x[0]))
            bridge.update_conversion_progress(self.total_files, self.total_files)
            return {'success': True, 'output_path': output_path}
        except Exception as e:
            traceback.print_exc()
            return {'success': False, 'error': str(e)}
