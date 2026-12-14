"""The GUI's preview folder (`<static folder>/resources`): the exports writing into it share it, a deletion of a
resource's files there waits for them (and new exports wait for the deletion), so that no export loses the files it is
writing"""

import threading
from contextlib import contextmanager

from library.utils.file_utils import remove_file_or_directory

_condition = threading.Condition()
_writers = 0
_deleting = 0
# how deep the thread is in `writing_previews`: a nested one never waits (a deletion waiting for the outer one)
_depth = threading.local()


@contextmanager
def writing_previews():
    """Held while an export writes into the preview folder; many at once"""
    global _writers
    depth = getattr(_depth, 'value', 0)
    with _condition:
        if not depth:
            _condition.wait_for(lambda: _deleting == 0)
        _writers += 1
    _depth.value = depth + 1
    try:
        yield
    finally:
        _depth.value = depth
        with _condition:
            _writers -= 1
            _condition.notify_all()


def remove_previews(*paths: str):
    """Deletes files or folders of the preview folder once no export writes into it (never called while holding
    `writing_previews`)"""
    global _deleting
    with _condition:
        _deleting += 1
        try:
            _condition.wait_for(lambda: _writers == 0)
            for path in paths:
                remove_file_or_directory(path)
        finally:
            _deleting -= 1
            _condition.notify_all()
