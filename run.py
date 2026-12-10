import argparse
import multiprocessing
import os
import pathlib
import sys
import logging
from enum import Enum

from library.utils.logging_setup import setup_logging


class Action(Enum):
    convert = 'convert'
    custom_command = 'custom_command'
    show_settings = 'show_settings'
    uncompress = 'uncompress'

    def __str__(self):
        return self.value


if __name__ == '__main__':
    multiprocessing.freeze_support()
    setup_logging()
    logging.info('Application starting...')
    # check if first argument is a valid action. If not, it is a file
    action = None
    if len(sys.argv) > 1:
        try:
            action = Action(sys.argv[1])
            sys.argv.pop(1)
        except ValueError:
            pass
    parser = argparse.ArgumentParser()
    parser.add_argument(
        'file',
        type=pathlib.Path,
        nargs='?',
        default=None,
        help='Input path. Action "convert" with --preset: default is the input path of the preset',
    )
    parser.add_argument(
        '--custom-command',
        type=str,
        required=False,
        help='Name of custom function to run (action "custom_command" only)',
    )
    parser.add_argument(
        '--custom-command-args',
        nargs='*',
        required=False,
        default=[],
        help='Arguments for custom command (action "custom_command" only)',
    )
    parser.add_argument(
        '--out',
        type=pathlib.Path,
        required=False,
        help='Output path for converted files (action "convert" only). Default: the output path of the --preset if it '
        'has one, otherwise out/',
        default=None,
    )
    parser.add_argument(
        '--preset',
        type=str,
        required=False,
        default=None,
        help='Conversion preset name, quoted if it has spaces: --preset "My Preset" (action "convert" only). Its '
        'input and output paths are used unless given. Default: the conversion settings without a preset',
    )
    parser.add_argument(
        '--dev',
        action='store_true',
        help='Run the GUI in development mode: load the Angular dev server (ng serve) inside the native window with developer tools enabled',
    )
    parser.add_argument(
        '--dev-server',
        type=str,
        required=False,
        default='http://localhost:4200',
        help='Angular dev server URL used together with --dev (default: http://localhost:4200)',
    )
    args = parser.parse_args()
    if action is None:
        if args.file is not None and os.path.isdir(args.file):
            raise Exception('Cannot open GUI for directory, use path to file')
        file_to_open = str(args.file) if args.file is not None else None
        if file_to_open:
            from actions.single_instance import hand_over_to_running_gui

            # TailsLab runs already: the file opens in a new tab of its window
            if hand_over_to_running_gui(file_to_open, dev=args.dev):
                logging.info('Handed %s over to the running GUI', file_to_open)
                sys.exit(0)
        if sys.platform == 'darwin':
            from actions.gui_editor_macos import run_gui_editor
        elif sys.platform.startswith('win'):
            from actions.gui_editor_windows import run_gui_editor
        else:
            from actions.gui_editor_linux import run_gui_editor
        dev_server_url = args.dev_server if args.dev else None
        run_gui_editor(file_to_open, dev_server_url=dev_server_url)
    elif action == Action.convert:
        input_path, out_path = args.file, args.out
        if args.preset:
            from config import conversion_preset_settings, list_conversion_presets

            if args.preset not in list_conversion_presets():
                presets = ', '.join(f'"{x}"' for x in list_conversion_presets()) or 'none'
                parser.error(f'conversion preset "{args.preset}" does not exist. Available presets: {presets}')
            preset_settings = conversion_preset_settings(args.preset)
            if input_path is None and preset_settings['input_path']:
                input_path = pathlib.Path(preset_settings['input_path'])
            if out_path is None and preset_settings['output_path']:
                out_path = pathlib.Path(preset_settings['output_path'])
        if input_path is None:
            parser.error(
                'file argument is required for convert action'
                + (f' (preset "{args.preset}" has no input path)' if args.preset else '')
            )
        if not input_path.exists():
            parser.error(f'input path "{input_path}" does not exist')
        from actions.convert_all import convert_all

        convert_all(input_path, out_path or pathlib.Path('out/'), preset=args.preset or None)
    elif action == Action.show_settings:
        from config import get_config_file_location, list_conversion_presets

        print(f'Settings file location: {get_config_file_location()}')
        presets = list_conversion_presets()
        print(f'Conversion presets: {", ".join(f'"{x}"' for x in presets) if presets else "none"}')
    elif action == Action.uncompress:
        if args.file is None:
            raise Exception('file argument is required for uncompress action')
        if os.path.isdir(args.file):
            raise Exception('Cannot uncompress directory, use path to file')
        from actions.uncompress import uncompress_file

        uncompress_file(str(args.file))
    elif action == Action.custom_command:
        if args.file is None:
            raise Exception('file argument is required for custom_command action')
        if os.path.isdir(args.file):
            raise Exception('Cannot run custom command on directory, use path to file')
        if not args.custom_command:
            raise Exception('--custom-command argument has to be provided for custom command action')
        if not args.out:
            args.out = pathlib.Path('out/')
        from library import require_file

        (name, block, resource) = require_file(str(args.file))
        action_func = getattr(block, f'action_{args.custom_command}')
        action_func(resource, *args.custom_command_args)
        out_path = str(args.out)
        if os.path.isdir(args.out) or out_path[-4:] != str(args.file)[-4:]:
            os.makedirs(out_path, exist_ok=True)
            out_path += '/' + str(args.file).split('/')[-1]
        f = open(out_path, 'wb')
        try:
            f.write(block.pack(resource))
            print('Finished!')
            print(f'Support me :) >>>  https://ko-fi.com/andygura <<<')
        finally:
            f.close()
