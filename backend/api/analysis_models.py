"""Public AI request DTOs; input snapshots and credentials never cross HTTP."""
from typing import Literal
from copy import deepcopy

from pydantic import Field, model_validator

from api.catalog_models import PageInfo
from api.execution_models import LocalTime
from api.incident_models import Classification
from api.job_models import NonEmpty, Utc
from api.models import ApiModel
from api.numeric_models import ExecutionState, NumberCitation, StatisticRef

Purpose = Literal['selection', 'explanation', 'selection_and_explanation']
AnalysisStatus = Literal['queued', 'running', 'completed', 'failed', 'cancelled']


class AnalysisCreate(ApiModel):
    purpose: Purpose


class AnalysisUsage(ApiModel):
    input_tokens: int | None = Field(ge=0)
    output_tokens: int | None = Field(ge=0)


class EvidenceRef(ApiModel):
    job_id: NonEmpty
    event_id: NonEmpty


class Citation(EvidenceRef):
    source_root: str
    source_file: str
    line_no: int = Field(ge=1)
    ts: LocalTime | None


class CitedText(ApiModel):
    model_config = {**ApiModel.model_config, 'json_schema_extra': {'anyOf': [
        {'properties': {'evidence_refs': {'type': 'array', 'minItems': 1}}},
        {'required': ['statistic_refs'], 'properties': {'statistic_refs': {'type': 'array', 'minItems': 1}}}]}}
    text: str = Field(min_length=1, max_length=4000)
    evidence_refs: list[EvidenceRef] = Field(max_length=20)
    statistic_refs: list[StatisticRef] = Field(default_factory=list, max_length=20)
    measurements: list[NumberCitation] = Field(default_factory=list, max_length=20)
    states: list[ExecutionState] = Field(default_factory=list, max_length=20)

    @model_validator(mode='after')
    def cited(self):
        if not self.evidence_refs and not self.statistic_refs:
            raise ValueError('A claim needs raw evidence or an explicit statistic reference.')
        return self


class AnalysisResponse(ApiModel):
    classification: Classification | None
    selection_reason: str | None
    observed_facts: list[CitedText] = Field(max_length=50)
    suspected_points: list[CitedText] = Field(max_length=50)
    evidence: list[Citation] = Field(min_length=1, max_length=1000)
    limitations: list[str] = Field(max_length=50)
    next_checks: list[str] = Field(max_length=50)
    usage: AnalysisUsage
    selection_evidence_refs: list[EvidenceRef] = Field(max_length=20)


class AnalysisSummary(ApiModel):
    job_id: NonEmpty
    analysis_id: NonEmpty
    incident_id: NonEmpty
    purpose: Purpose
    status: AnalysisStatus
    error_message: str | None
    requested_at: Utc
    finished_at: Utc | None
    usage: AnalysisUsage


class AnalysisSummaryPage(ApiModel):
    items: list[AnalysisSummary]
    page: PageInfo


ANALYSIS_RULES = [
    {'if': {'properties': {'status': {'const': 'completed'}}},
     'then': {'properties': {'response': {'$ref': '#/components/schemas/AnalysisResponse'},
         'finished_at': {'type': 'string', 'format': 'date-time', 'pattern': 'Z$'},
         'validation': {'type': 'object', 'required': ['schema', 'citations', 'numbers', 'claims', 'evidence_version'],
             'properties': {**{k: {'const': 'passed'} for k in ('schema', 'citations', 'numbers', 'claims')}, 'evidence_version': {'const': 'evidence-v1'}}}}},
     'else': {'properties': {'response': {'type': 'null'}}}},
    {'if': {'properties': {'status': {'enum': ['queued', 'running']}}},
     'then': {'properties': {'finished_at': {'type': 'null'}}}},
    {'if': {'properties': {'status': {'enum': ['failed', 'cancelled']}}},
     'then': {'properties': {'finished_at': {'type': 'string', 'format': 'date-time', 'pattern': 'Z$'}}}},
    {'if': {'properties': {'status': {'const': 'completed'}, 'purpose': {'enum': ['selection', 'selection_and_explanation']}}},
     'then': {'properties': {'response': {'type': 'object', 'properties': {
         'classification': {'type': 'string', 'enum': ['core_error', 'anomaly', 'related_alarm', 'reference_alarm']},
         'selection_reason': {'type': 'string', 'minLength': 1}, 'selection_evidence_refs': {'minItems': 1}}}}}},
]


def analysis_schema(schema):
    rules = deepcopy(ANALYSIS_RULES)
    rules[0]['then']['properties']['response'] = deepcopy(schema['properties']['response']['anyOf'][0])
    schema['allOf'] = rules


class Analysis(ApiModel):
    model_config = {**ApiModel.model_config, 'json_schema_extra': analysis_schema}
    job_id: NonEmpty
    analysis_id: NonEmpty
    incident_id: NonEmpty
    purpose: Purpose
    status: AnalysisStatus
    model: str | None
    prompt_version: str | None
    response: AnalysisResponse | None
    validation: dict
    error_message: str | None
    requested_at: Utc
    finished_at: Utc | None

    @model_validator(mode='after')
    def coherent(self):
        terminal = self.status in ('completed', 'failed', 'cancelled')
        if terminal != (self.finished_at is not None):
            raise ValueError('Terminal requests require a finish timestamp.')
        if self.status == 'completed':
            if self.response is None or any(self.validation.get(k) != 'passed' for k in ('schema', 'citations', 'numbers', 'claims')):
                raise ValueError('Completed responses require validation.')
            if self.validation.get('evidence_version') != 'evidence-v1':
                raise ValueError('Completed responses require the current evidence validation version.')
            if self.purpose != 'explanation' and (self.response.classification is None or not self.response.selection_reason
                                                 or not self.response.selection_evidence_refs):
                raise ValueError('Selection requires a classification and cited reason.')
        elif self.response is not None:
            raise ValueError('Only completed responses are public.')
        return self
