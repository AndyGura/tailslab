import math

from library.lazy import part_label, unloaded_hint, unloaded_items, unloaded_label

# marks an unloaded lazy part in data rendered for the frontend: the dict holds only the seeded values, the frontend
# asks `load_lazy_part` for the rest when it needs it
LAZY_MARKER = '__lazy__'
# with it, the block class the unloaded part probably is (`Slot.hint`)
LAZY_KIND = '__kind__'
# with it, the part's name (`Slot.label`: a Black Box chunk's, from its header)
LAZY_LABEL = '__label__'


def convert_bytes(data):
    if isinstance(data, (bytes, bytearray, memoryview)):
        return {'$bytes': list(data)}
    elif isinstance(data, dict):
        items = unloaded_items(data)
        if items is not None:
            rendered = {**{key: convert_bytes(value) for key, value in items}, LAZY_MARKER: True}
            hint = unloaded_hint(data)
            if hint:
                rendered[LAZY_KIND] = hint
            label = unloaded_label(data)
            if label:
                rendered[LAZY_LABEL] = label
            return rendered
        return {key: convert_bytes(value) for key, value in data.items()}
    elif isinstance(data, list):
        return [convert_bytes(item) for item in data]
    elif isinstance(data, float) and math.isnan(data):
        return 'NaN'
    else:
        return data


def revert_bytes(data):
    if isinstance(data, dict):
        if '$bytes' in data and len(data) == 1:
            return bytes(data['$bytes'])
        return {key: revert_bytes(value) for key, value in data.items()}
    elif isinstance(data, list):
        return [revert_bytes(item) for item in data]
    else:
        return data


def serialize_exceptions(data):
    """Data with its exceptions as {error_class, error_text}, for the GUI: a loaded lazy part keeps its name
    (`LAZY_LABEL`, the part's `Slot.label`), so the GUI names it as before it was loaded"""
    if isinstance(data, Exception):
        return {
            'error_class': data.__class__.__name__,
            'error_text': str(data),
        }
    elif isinstance(data, dict):
        if unloaded_items(data) is not None:
            # an unloaded part holds no exceptions (they come from parsing); kept as is, `convert_bytes` marks it
            return data
        rendered = {key: serialize_exceptions(value) for key, value in data.items()}
        label = part_label(data)
        if label:
            rendered[LAZY_LABEL] = label
        return rendered
    elif isinstance(data, list):
        return [serialize_exceptions(item) for item in data]
    else:
        return data


def compact_number(value: float):
    """`value` rounded to 4 decimals, an int when whole (compact JSON), never -0"""
    value = round(value, 4) or 0
    return int(value) if value == int(value) else value
