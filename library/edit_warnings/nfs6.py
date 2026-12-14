"""The game data of an NFS Hot Pursuit 2 PC level the edits may leave out of date (`library/edit_warnings`)"""

import os
from typing import Any, Dict, List, Optional

import numpy as np

from library.edit_warnings import checker


@checker('Nfs6AiPaths')
def nfs6_level(resource_id: str, block, data: dict) -> Optional[List[Dict[str, Any]]]:
    """The floors of the compartments the viewer shows (`compNN.viv` mesh.sim, resources/eac/maps/nfs6_floor.py): their
    grid made from their quads as the game's files have it (the game finds a car's floor quad through the grid,
    0x43ba80). Not their normals: the files' small triangles have normals their corners (stored to 1 cm) do not give"""
    from library import require_file
    from library.lazy import transient
    from resources.eac.maps.nfs6_floor import mesh_sim_grid
    from resources.eac.maps.nfs6_race import Nfs6Race, location_compartments

    race = Nfs6Race.of(data, resource_id)
    if not race.folder:
        return None
    files = location_compartments(race.folder)
    warnings = []
    for number in race.shown_compartments():
        viv = files.get(number, (None, None))[1]
        if not viv:
            continue
        _, _, viv_data = require_file(viv)
        # the archive's entries are seeded with their alias: only the floor's is read, and dropped again unless edited
        child = next((c for c in viv_data.get('children', []) if (c.get('alias') or '').lower() == 'mesh.sim'), None)
        if child is None:
            continue
        with transient(child):
            raw = child['item']['data']
            raw = bytes(raw) if isinstance(raw, (bytes, bytearray)) else None
        if raw is None:
            continue
        count = int.from_bytes(raw[:4], 'little')
        end = 8 + count * 64
        if count == 0 or len(raw) < end:
            continue
        corners = np.frombuffer(raw, dtype='<f4', count=count * 16, offset=8).reshape(count, 16)[:, :12]
        corners = corners.reshape(count, 4, 3)
        name = os.path.basename(viv)
        if len(raw) > end:
            boundary = [any(raw[8 + q * 64 + 60 : 8 + (q + 1) * 64]) for q in range(count)]
            if raw[end:] != mesh_sim_grid(corners, boundary):
                warnings.append(
                    {
                        'title': 'Floor grid out of date',
                        'detail': f'The grid of the floor of {name} does not list its quads where they are: the game '
                        'may not find the floor under a car there',
                        'file': viv,
                    }
                )
    return warnings
