"""Evidence transport types; DATA events retain their original contract."""
from typing import Annotated, Literal

from pydantic import Field

from api.models import ApiModel
from parsing.models import ParsedEvent

NonEmpty = Annotated[str, Field(min_length=1)]


class EventRecord(ApiModel):
    job_id: NonEmpty
    execution_id: NonEmpty | None
    file_id: NonEmpty
    event: ParsedEvent


class EventLink(ApiModel):
    from_event_id: NonEmpty
    to_event_id: NonEmpty
    link_type: Literal['duplicate', 'call', 'alarm_lifecycle', 'context']
    certainty: Literal['confirmed', 'inferred']
    reason: str


class EventDetail(ApiModel):
    record: EventRecord
    links: list[EventLink]


class SourceLine(ApiModel):
    line_no: int = Field(ge=1)
    text: str
    is_target: bool


class SourceExcerpt(ApiModel):
    job_id: NonEmpty
    event_id: NonEmpty
    source_root: str
    source_file: str
    state: Literal['unchanged', 'appended']
    lines: list[SourceLine] = Field(min_length=1, max_length=31)
    truncated_before: bool
    truncated_after: bool
    before_cursor: str | None = None
    after_cursor: str | None = None
