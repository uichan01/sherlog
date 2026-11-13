"""Selection capacity and byte budgets shared by API preflight and sampler."""
from parsing.engine import MAX_ALARM_FILE_BYTES

MAX_FILES = 500
FILE_BYTES = 4 * 1024 * 1024
ALARM_FILE_BYTES = MAX_ALARM_FILE_BYTES
TOTAL_BYTES = 32 * 1024 * 1024


def file_byte_limit(log_type: str) -> int:
    return ALARM_FILE_BYTES if log_type == 'alarm' else FILE_BYTES
