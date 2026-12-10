from api.bridge import bridge

from library.changes_service import ChangesService
from serializers.misc.json_utils import revert_bytes, convert_bytes


class ChangesAPI:
    def __init__(self, api):
        self.api = api
        ChangesService.ws_instance = bridge

    def changes_state(self):
        """The revision in memory and the ids of the files whose data in memory differs from the disk"""
        return {
            'local_revision': ChangesService.local_revision,
            'unsaved_files': sorted(ChangesService.unsaved_files()),
        }

    def get_changes(self):
        return convert_bytes(ChangesService.changes)

    def on_fe_update(self, update_dict):
        update_dict = revert_bytes(update_dict)
        ChangesService.on_fe_update(update_dict)
