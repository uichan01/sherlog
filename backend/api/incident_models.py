"""Code candidates, validated AI classification and user feedback stay separate."""
from typing import Literal

from pydantic import Field, model_validator

from api.catalog_models import PageInfo
from api.event_models import EventRecord
from api.execution_models import Coverage, LocalTime
from api.job_models import NonEmpty, Utc
from api.models import ApiModel

CandidateType = Literal['alarm', 'error', 'structure', 'duration', 'parameter']
Classification = Literal['core_error', 'anomaly', 'related_alarm', 'reference_alarm']
ClassificationFilter = Literal['core_error', 'anomaly', 'related_alarm', 'reference_alarm', 'unclassified']
FeedbackAction = Literal['confirmed', 'irrelevant', 'note', 'classification_override']

FEEDBACK_RULES = [
    {'if': {'properties': {'action': {'const': 'note'}}},
     'then': {'required': ['note'], 'properties': {'note': {'type': 'string', 'minLength': 1}}}},
    {'if': {'properties': {'action': {'const': 'classification_override'}}},
     'then': {'required': ['analysis_id', 'classification'], 'properties': {
         'analysis_id': {'type': 'string', 'minLength': 1},
         'classification': {'type': 'string', 'enum': list(Classification.__args__)}}},
     'else': {'properties': {'classification': {'type': 'null'}}}},
]


class FeedbackRequest(ApiModel):
    model_config = {**ApiModel.model_config, 'json_schema_extra': {'allOf': FEEDBACK_RULES}}
    action: FeedbackAction
    note: str | None = Field(default=None, max_length=2000)
    analysis_id: NonEmpty | None = None
    classification: Classification | None = None

    @model_validator(mode='after')
    def validate_action(self):
        if self.note is not None:
            self.note = self.note.strip()
            if not self.note:
                raise ValueError('An explicit note must contain text.')
        if self.action == 'note' and self.note is None:
            raise ValueError('A note needs text.')
        if self.action == 'classification_override':
            if self.analysis_id is None or self.classification is None:
                raise ValueError('An override needs a validated analysis and classification.')
        elif self.classification is not None:
            raise ValueError('Only an override can choose a classification.')
        return self


class Feedback(ApiModel):
    action: FeedbackAction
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


class IncidentBin(ApiModel):
    start: LocalTime
    end: LocalTime
    count: int = Field(ge=1)


class IncidentHistogram(ApiModel):
    bins: list[IncidentBin]
    untimed_count: int = Field(ge=0)


class IncidentClassificationCounts(ApiModel):
    all: int = Field(ge=0)
    unclassified: int = Field(ge=0)
    core_error: int = Field(ge=0)
    anomaly: int = Field(ge=0)
    related_alarm: int = Field(ge=0)
    reference_alarm: int = Field(ge=0)


class IncidentSummaryPage(ApiModel):
    items: list[IncidentSummary]
    page: PageInfo
    coverage: list[Coverage]
    # Optional for existing saved/mock API responses; the current service always supplies these.
    total_count: int | None = Field(default=None, ge=0)
    histogram: IncidentHistogram | None = None
    classification_counts: IncidentClassificationCounts | None = None
