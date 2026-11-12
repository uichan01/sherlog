"""DATA -> BE event handoff in parsed_event row form (-560).

Parse workers turn ParsedEvent objects into column values, so the backend's single
Python thread (one GIL with the receive thread and the SQLite writer) neither unpickles
event objects nor converts them. Measured on a real-scale day (analysis.bench): storing 155.0 -> 99.8 s.

Light on purpose: worker processes import this module (no web stack).
"""
from typing import FrozenSet, List, NamedTuple, Tuple

from parsing.engine import read_incremental
from parsing.models import FileState, ParseStats
from storage import encode_json

SCALARS = ('event_id', 'byte_offset', 'pm', 'ts', 'submodule', 'function', 'status',
           'event_type', 'process_type', 'level', 'level_source', 'message',
           'parse_status', 'unparsed_reason')
COLUMNS = SCALARS + ('args_json', 'params_json', 'attrs_json')
OFFSET, EVENT_TYPE = SCALARS.index('byte_offset'), SCALARS.index('event_type')


class RowRead(NamedTuple):
    rows: List[Tuple[int, tuple]]  # (line_no, COLUMNS values) in file order
    identities: FrozenSet[tuple]  # distinct (source_root, source_file, log_type, profile_version) of the events
    stats: ParseStats
    state: FileState
    reset: bool


def event_row(event) -> tuple:
    fields = event.model_dump(mode='json')
    return (tuple(fields[c] for c in SCALARS) +
            (encode_json(fields['args']), encode_json(fields['params']), encode_json(fields['attrs'])))


def to_rows(read) -> RowRead:
    """IncrementalRead -> RowRead. The backend still validates identities, order and offsets."""
    return RowRead([(e.line_no, event_row(e)) for e in read.events],
                   frozenset((e.source_root, e.source_file, e.log_type, e.profile_version) for e in read.events),
                   read.stats, read.state, read.reset)


def read_rows(**kwargs) -> RowRead:
    """Worker-side reader for parse_files(reader=...)."""
    return to_rows(read_incremental(**kwargs))
