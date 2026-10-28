"""Code candidates, validated AI classification and user feedback stay separate."""
from typing import Literal

from pydantic import Field

from api.catalog_models import PageInfo
from api.event_models import EventRecord
from api.execution_models import Coverage, LocalTime
from api.job_models import NonEmpty, Utc
from api.models import ApiModel

CandidateType = Literal['alarm', 'error', 'structure', 'duration', 'parameter']
Classification = Literal['core_error', 'anomaly', 'related_alarm', 'reference_alarm']


class Feedback(ApiModel):
    action: Literal['confirmed', 'irrelevant', 'note', 'classification_override']
    note: str | None
    analysis_id: NonEmpty | None
    before: Classification | None
    after: Classification | None
    created_at: Utc


class IncidentSummary(ApiModel):
    job_id: NonEmpty
    incident_id: NonEmpty
    execution_id: NonEmpty | None
    candidate_type: CandidateType
    title: str
    start_ts: LocalTime | None
    end_ts: LocalTime | None
    classification: Classification | None
    classification_analysis_id: NonEmpty | None


class Incident(IncidentSummary):
    metrics: dict
    feedback: list[Feedback]


class Evidence(ApiModel):
    role: Literal['trigger', 'related', 'preceding', 'boundary', 'comparison']
    record: EventRecord


class IncidentDetail(ApiModel):
    incident: Incident
    evidence: list[Evidence] = Field(min_length=1)
    latest_analysis_id: NonEmpty | None


class IncidentSummaryPage(ApiModel):
    items: list[IncidentSummary]
    page: PageInfo
    coverage: list[Coverage]
