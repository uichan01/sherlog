"""Typed numeric provenance; statistics are never disguised as raw citations."""
from typing import Literal

from pydantic import Field

from api.job_models import NonEmpty
from api.models import ApiModel


class StatisticRef(ApiModel):
    baseline_id: NonEmpty
    key: NonEmpty
    occurrence: int = Field(ge=1)


class EventNumber(ApiModel):
    kind: Literal['event_parameter']
    job_id: NonEmpty
    event_id: NonEmpty
    parameter_index: int = Field(ge=0)
    value: float = Field(allow_inf_nan=False)
    unit: str | None


class IncidentNumber(ApiModel):
    kind: Literal['incident_metric']
    path: list[str | int] = Field(min_length=1, max_length=16)
    value: float = Field(allow_inf_nan=False)
    unit: str | None


class ExecutionNumber(ApiModel):
    kind: Literal['execution_metric']
    execution_id: NonEmpty
    path: list[str | int] = Field(min_length=1, max_length=16)
    value: float = Field(allow_inf_nan=False)
    unit: str | None


class BaselineNumber(StatisticRef):
    kind: Literal['baseline_statistic']
    field: Literal['sample_count', 'mean', 'stddev', 'min', 'max', 'lower', 'upper']
    value: float = Field(allow_inf_nan=False)
    unit: str | None


NumberCitation = EventNumber | IncidentNumber | ExecutionNumber | BaselineNumber


class ExecutionState(ApiModel):
    execution_id: NonEmpty
    field: Literal['pairing_status', 'end_status', 'duration_method']
    value: str | None
