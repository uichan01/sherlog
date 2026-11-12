import json
import math
from collections.abc import Mapping

from storage.errors import StorageError


_ENCODE = json.JSONEncoder(ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode


def _check_keys(item):
    # Recurse into containers only: one call per scalar dominated event ingest (-547).
    if isinstance(item, dict):
        if not all(isinstance(key, str) for key in item):
            raise ValueError('JSON keys must be strings.')
        item = item.values()
    for child in item:
        if isinstance(child, (dict, list, tuple)):
            _check_keys(child)


def encode_json(value: dict | list) -> str:
    try:
        if not isinstance(value, (dict, list)):
            raise ValueError('Object or array required.')
        _check_keys(value)
        return _ENCODE(value)
    except (TypeError, ValueError, OverflowError, RecursionError):
        raise StorageError('DB_INVALID_JSON') from None


def decode_json(value: str, expected: type = dict):
    def finite_float(text):
        result = float(text)
        if not math.isfinite(result):
            raise ValueError('Non-finite number.')
        return result

    def invalid_constant(_):
        raise ValueError('Non-finite number.')

    try:
        if expected not in (dict, list):
            raise ValueError('Object or array required.')
        result = json.loads(value, parse_float=finite_float, parse_constant=invalid_constant)
        if not isinstance(result, expected):
            raise ValueError('Unexpected JSON shape.')
        return result
    except (TypeError, ValueError, OverflowError, RecursionError):
        raise StorageError('DB_INVALID_JSON') from None


def row_to_dict(row, json_columns: Mapping[str, type] | None = None) -> dict | None:
    if row is None:
        return None
    result = dict(row)
    for column, expected in (json_columns or {}).items():
        if result[column] is not None:
            result[column] = decode_json(result[column], expected)
    return result
