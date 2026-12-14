import subprocess
import unittest
from unittest import mock

import actions.gui_editor_linux as gui_editor_linux


def _commands(outputs: dict):
    """A `_run` answering each command (its first arguments as a tuple key) with its output, recording the calls"""
    calls = []

    def run(*args):
        calls.append(args)
        for key, output in outputs.items():
            if args[: len(key)] == key:
                return output
        return ''

    return run, calls


class TestRaiseAppWindow(unittest.TestCase):
    def test_xdotool_activates_a_window_of_the_profile(self):
        run, calls = _commands(
            {('pgrep',): '11\n12\n', ('xdotool', 'search', '--onlyvisible', '--pid', '12'): '77\n78\n'}
        )
        with (
            mock.patch.object(gui_editor_linux, '_run', run),
            mock.patch.object(gui_editor_linux.shutil, 'which', lambda tool: tool == 'xdotool'),
        ):
            self.assertTrue(gui_editor_linux.raise_app_window())
        self.assertEqual(('xdotool', 'windowactivate', '78'), calls[-1])

    def test_wmctrl_activates_the_window_of_a_process_of_the_profile(self):
        windows = '0x01 0 99 host Other\n0x02 0 12 host x.FSH | TailsLab\n'
        run, calls = _commands({('pgrep',): '11\n12\n', ('wmctrl', '-lp'): windows})
        with (
            mock.patch.object(gui_editor_linux, '_run', run),
            mock.patch.object(gui_editor_linux.shutil, 'which', lambda tool: tool == 'wmctrl'),
        ):
            self.assertTrue(gui_editor_linux.raise_app_window())
        self.assertEqual(('wmctrl', '-i', '-a', '0x02'), calls[-1])

    def test_nothing_raised_without_the_tools_or_the_window(self):
        run, _ = _commands({('pgrep',): '11\n'})
        with (
            mock.patch.object(gui_editor_linux, '_run', run),
            mock.patch.object(gui_editor_linux.shutil, 'which', lambda tool: None),
        ):
            self.assertFalse(gui_editor_linux.raise_app_window())
        run, _ = _commands({})
        with mock.patch.object(gui_editor_linux, '_run', run):
            self.assertFalse(gui_editor_linux.raise_app_window())

    def test_a_failing_tool_is_no_error(self):
        def run(*args):
            raise subprocess.TimeoutExpired(args, 5)

        with mock.patch.object(gui_editor_linux, '_run', run):
            self.assertFalse(gui_editor_linux.raise_app_window())


if __name__ == '__main__':
    unittest.main()
