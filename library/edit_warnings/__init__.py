"""Warnings about the game data an edit left out of date: the "Game data" section of the GUI's track viewer
(`frontend/src/app/components/editor/common/edit-warnings/`) lists, for the opened resource, the data the game reads
that no longer matches what it is derived from (each warning `{'title', 'detail', 'file'}`), computed from the
current data, files open in tabs as they are in memory.

An add-on: edits, saving and exports never call it; what the editors make follow an edit is theirs (the wall edges of
an NFS5 track, the floors of an NFS HP2 PC compartment...), the checks only report. Removing it: delete this package
and the frontend folder, then the lines naming them: `bridge.expose(edit_warnings)` and its import (api/api.py),
`editWarnings` of the API delegates (frontend `base-api-delegate.ts`, `api-delegate-impl.service.ts`), and
`<app-edit-warnings>` with its import in the track viewer (`track-map.block-ui.component.html` / `.ts`).

The checkers: per block class name (`checker`), in the modules of this package, each given the resource id, its
block and data and returning its warnings, None for a resource it does not check (no section). A class may have
several (a module each, removed with its name in the import of `edit_warnings`): their warnings are listed together."""

import logging
from typing import Any, Callable, Dict, List, Optional

Checker = Callable[[str, Any, dict], Optional[List[Dict[str, Any]]]]
# the block class name -> its checkers
CHECKERS: Dict[str, List[Checker]] = {}


def checker(class_name: str):
    """Registers a checker of the resources of a block class (by name, as `block_class_mro` names it)"""

    def register(func):
        CHECKERS.setdefault(class_name, []).append(func)
        return func

    return register


def edit_warnings(resource_id: str) -> Optional[List[Dict[str, Any]]]:
    """The warnings of a resource: the game data the edits left out of date; None when no checker knows its block (or
    each of its checkers failed: logged, the GUI shows no section)"""
    from library import require_resource

    # the checkers register themselves on import
    from library.edit_warnings import blackbox, blackbox_mesh_boxes, nfs5, nfs6  # noqa: F401

    try:
        (resource_id, block, data), _ = require_resource(resource_id)
    except Exception:
        logging.exception(f'Could not check the game data of {resource_id}')
        return None
    checkers = next((CHECKERS[cls.__name__] for cls in type(block).__mro__ if cls.__name__ in CHECKERS), [])
    res = None
    for check in checkers:
        try:
            warnings = check(resource_id, block, data)
        except Exception:
            logging.exception(f'Could not check the game data of {resource_id}')
            continue
        if warnings is not None:
            res = (res or []) + warnings
    return res
