"""A bounded page of original DATA records and navigation hints."""
from pydantic import Field

from api.catalog_models import PageInfo
from api.event_models import EventRecord, NonEmpty
from api.models import ApiModel


class Timeline(ApiModel):
    items: list[EventRecord]
    page: PageInfo
    untimed_count: int = Field(ge=0)
    previous_error_event_id: NonEmpty | None
    next_error_event_id: NonEmpty | None
