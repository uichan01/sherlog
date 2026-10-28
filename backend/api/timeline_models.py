"""A bounded page of original DATA records and navigation hints."""
from pydantic import Field

from api.catalog_models import PageInfo
from api.event_models import EventRecord, NonEmpty
from api.models import ApiModel
from api.execution_models import Coverage, LocalTime


class Timeline(ApiModel):
    items: list[EventRecord]
    page: PageInfo
    untimed_count: int = Field(ge=0)
    previous_error_event_id: NonEmpty | None
    next_error_event_id: NonEmpty | None


class TimelineBin(ApiModel):
    start: LocalTime
    end: LocalTime
    events: int = Field(ge=0)
    errors: int = Field(ge=0)
    alarms: int = Field(ge=0)


class TimelineOverview(ApiModel):
    bins: list[TimelineBin] = Field(max_length=120)
    untimed_count: int = Field(ge=0)
    coverage: list[Coverage]
    provisional: bool
