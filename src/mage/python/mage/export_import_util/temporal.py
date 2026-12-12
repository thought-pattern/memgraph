"""Temporal property codecs shared by export_util and import_util, so an export and its re-import use one encoding."""

from datetime import date, datetime, time, timedelta

from mage.export_import_util.duration import to_duration_iso_format

TEMPORAL_TYPE_KEY = "__memgraph_type__"
TEMPORAL_VALUE_KEY = "value"
TEMPORAL_TAG_DURATION = "duration"
TEMPORAL_TAG_LOCALTIME = "localTime"
TEMPORAL_TAG_LOCALDATETIME = "localDateTime"
TEMPORAL_TAG_DATE = "date"
TEMPORAL_TAG_MAP = "map"


def convert_to_isoformat(value: object):
    """
    Encodes a temporal property as an explicit typed JSON object (such as
    {"__memgraph_type__": "localDateTime", "value": "2024-01-02T03:04:05"}) so ordinary strings with temporal
    spellings remain strings on re-import. Maps that already contain the marker key are wrapped as explicit maps,
    and lists/dicts are traversed recursively; any other value is returned unchanged.
    """
    if isinstance(value, timedelta):
        return {TEMPORAL_TYPE_KEY: TEMPORAL_TAG_DURATION, TEMPORAL_VALUE_KEY: str(value)}

    if isinstance(value, time):
        return {TEMPORAL_TYPE_KEY: TEMPORAL_TAG_LOCALTIME, TEMPORAL_VALUE_KEY: value.isoformat()}

    if isinstance(value, datetime):
        return {TEMPORAL_TYPE_KEY: TEMPORAL_TAG_LOCALDATETIME, TEMPORAL_VALUE_KEY: value.isoformat()}

    if isinstance(value, date):
        return {TEMPORAL_TYPE_KEY: TEMPORAL_TAG_DATE, TEMPORAL_VALUE_KEY: value.isoformat()}

    if isinstance(value, (list, tuple)):
        return [convert_to_isoformat(item) for item in value]

    if isinstance(value, dict):
        encoded_map = {key: convert_to_isoformat(item) for key, item in value.items()}
        if TEMPORAL_TYPE_KEY in encoded_map:
            return {TEMPORAL_TYPE_KEY: TEMPORAL_TAG_MAP, TEMPORAL_VALUE_KEY: encoded_map}
        return encoded_map

    return value


def convert_to_isoformat_graphML(value: object):
    """Encodes a temporal property as GraphML text (ISO-8601, durations as P...); any other value is returned unchanged."""
    if isinstance(value, timedelta):
        computed_return_value = to_duration_iso_format(value)
        return computed_return_value

    if isinstance(value, (time, date, datetime)):
        computed_return_value = value.isoformat()
        return computed_return_value

    else:
        return value
