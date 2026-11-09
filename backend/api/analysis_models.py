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
    engine: Literal['evidence', 'toby'] = 'evidence'
    toby: 'TobyExplanation | None' = None


class TobySource(Citation):
    source_module: str


class TobyFinding(ApiModel):
    event_id: NonEmpty
    evidence_event_ids: list[NonEmpty] = Field(max_length=100)
    counter_event_ids: list[NonEmpty] = Field(default_factory=list, max_length=100)
    relation_reason: str | None = Field(default=None, max_length=4000)
    observation_status: Literal['directly_observed', 'inferred', 'unknown']
    incident_relation: Literal['direct_log_link', 'plausible', 'not_established', 'unrelated']
    recovery_status: Literal['recovered', 'not_observed', 'unknown']
    description: str = Field(min_length=1, max_length=4000)


class TobyCauseCandidate(ApiModel):
    role: Literal['direct_failure', 'other_observation', 'preceding_signal']
    lead_event_id: NonEmpty
    supporting_event_ids: list[NonEmpty] = Field(max_length=100)
    counter_event_ids: list[NonEmpty] = Field(max_length=100)
    incident_relation: Literal['direct_log_link', 'plausible', 'linked_candidate']
    evidence_strength: Literal['high', 'medium', 'low']
    physical_cause_status: Literal['not_confirmed']
    description: str = Field(min_length=1, max_length=4000)


class TobyParallelAssessment(ApiModel):
    execution_id: NonEmpty
    signal_event_ids: list[NonEmpty] = Field(max_length=100)
    supporting_event_ids: list[NonEmpty] = Field(max_length=100)
    counter_event_ids: list[NonEmpty] = Field(max_length=100)
    relation: Literal['linked_candidate', 'separate_or_recovered', 'not_established']
    recovery_status: Literal['recovered', 'not_observed', 'unknown']
    reason: str = Field(min_length=1, max_length=4000)


class TobyToolArguments(ApiModel):
    execution_id: int | None = None
    event_id: int | None = None
    event_ids: list[int] | None = None
    relation: str | None = None
    cursor: int | None = None
    before_seconds: int | None = None
    after_seconds: int | None = None
    module: str | None = None
    metric: str | None = None


class TobyToolCall(ApiModel):
    round: int = Field(ge=1)
    tool: Literal['get_process_inventory', 'get_execution_context', 'get_events_around',
                  'get_normal_comparison', 'get_parameter_history', 'open_events', 'unsupported_tool']
    arguments: TobyToolArguments
    arguments_omitted: bool
    status: Literal['succeeded', 'failed', 'skipped']
    error_code: Literal['tool_error', 'duplicate_request', 'invalid_request'] | None
    scope: str | None
    start_ts: LocalTime | None
    end_ts: LocalTime | None
    includes_other_processes: bool | None
    rows_scanned: int | None = Field(ge=0)
    candidate_count: int | None = Field(ge=0)
    raw_returned: int = Field(ge=0)
    effective_cursor: int | None = Field(ge=0)
    next_cursor: int | None = Field(ge=0)
    unread_next_page: bool


class TobyRetrievalHistory(ApiModel):
    # Numeric arguments are private snapshot IDs, not public BE event/execution IDs.
    id_namespace: Literal['analysis_snapshot'] = 'analysis_snapshot'
    model_calls: int = Field(ge=0)
    tool_calls: int = Field(ge=0)
    calls: list[TobyToolCall]
    rows_scanned_total: int | None = Field(ge=0)
    raw_returned_total: int = Field(ge=0)
    model_visible_raw_count: int | None = Field(ge=0)
    final_input_raw_count: int | None = Field(ge=0)
    pending_queries: int = Field(ge=0)
    stopped_by_model: bool


class TobyFileNeighbor(ApiModel):
    event_id: NonEmpty
    line_no: int = Field(ge=1)
    ts: LocalTime


class TobyUnpositionedSource(ApiModel):
    event_id: NonEmpty
    source_root: NonEmpty
    source_file: NonEmpty
    line_no: int = Field(ge=1)
    missing_fields: list[Literal['ts', 'pm']] = Field(min_length=1, max_length=2)
    raw_excerpt: str = Field(max_length=400)
    raw_truncated: bool
    previous: TobyFileNeighbor | None
    following: TobyFileNeighbor | None
    association: Literal['unestablished']


class TobyInputQuality(ApiModel):
    unpositioned_count: int = Field(ge=1)
    samples: list[TobyUnpositionedSource] = Field(max_length=10)
    samples_truncated: bool


class TobyExplanation(ApiModel):
    result_quality: Literal['validated', 'limited', 'facts_only'] = 'validated'
    incident_kind: NonEmpty
    anchor_event_id: NonEmpty
    process_execution_id: NonEmpty | None
    incident_execution_id: NonEmpty | None
    baseline_id: NonEmpty | None
    primary_event_id: NonEmpty | None
    first_observed_signal_id: NonEmpty | None
    last_observed_event_id: NonEmpty | None
    abort_observation_event_ids: list[NonEmpty] = Field(max_length=100)
    parallel_context_event_ids: list[NonEmpty] = Field(max_length=100)
    cause_status: Literal['direct_log_evidence', 'plausible', 'unknown']
    findings: list[TobyFinding] = Field(max_length=100)
    cause_candidates: list[TobyCauseCandidate] = Field(max_length=100)
    parallel_assessments: list[TobyParallelAssessment] = Field(default_factory=list, max_length=100)
    physical_cause_confirmed: bool
    sources: list[TobySource] = Field(max_length=1000)
    retrieval_history: TobyRetrievalHistory | None = None
    input_quality: TobyInputQuality | None = None
    selected_observation: 'TobySelectedObservation | None' = None

    @model_validator(mode='after')
    def linked(self):
        known = {source.event_id for source in self.sources}
        ids = [self.primary_event_id, self.first_observed_signal_id, self.last_observed_event_id,
               *self.abort_observation_event_ids, *self.parallel_context_event_ids]
        for finding in self.findings:
            ids.extend([finding.event_id, *finding.evidence_event_ids, *finding.counter_event_ids])
        for candidate in self.cause_candidates:
            ids.extend([candidate.lead_event_id, *candidate.supporting_event_ids, *candidate.counter_event_ids])
        for assessment in self.parallel_assessments:
            ids.extend([*assessment.signal_event_ids, *assessment.supporting_event_ids, *assessment.counter_event_ids])
        if self.selected_observation is not None:
            observation = self.selected_observation
            if (observation.baseline_id != self.baseline_id
                    or (observation.rule_id == 'duration_deviation') != (self.incident_kind == 'DURATION_DEVIATION')
                    or self.incident_kind not in ('DURATION_DEVIATION', 'PARAMETER_OUT_OF_RANGE')):
                raise ValueError('Selected observation does not match the incident and baseline.')
            ids.extend(observation.evidence_event_ids)
            for metric in observation.metrics:
                ids.extend(metric.evidence_event_ids)
            for explanation in observation.explanations:
                ids.extend([*explanation.supporting_event_ids, *explanation.counter_event_ids])
        if any(value is not None and value not in known for value in ids):
            raise ValueError('Every Toby role and claim must cite a validated raw source.')
        if (self.last_observed_event_id is not None
                and self.incident_kind not in ('OPEN_AT_CAPTURE_END', 'END_NOT_RECORDED')):
            raise ValueError('A closed incident has no unfinished last-observed role.')
        return self


class TobyDeviationMetric(ApiModel):
    item_id: NonEmpty
    target: NonEmpty
    occurrence: int = Field(ge=1)
    comparison_scope: Literal['elapsed_between_recorded_boundaries', 'function_execution_mean']
    unit: NonEmpty
    observed: float | None = Field(allow_inf_nan=False)
    baseline_mean: float | None = Field(allow_inf_nan=False)
    baseline_lower: float | None = Field(allow_inf_nan=False)
    baseline_upper: float | None = Field(allow_inf_nan=False)
    change_percent: float | None = Field(allow_inf_nan=False)
    readings: int | None = Field(ge=0)
    summary: str = Field(min_length=1, max_length=4000)
    evidence_event_ids: list[NonEmpty] = Field(max_length=100)
    evidence_truncated: bool


class TobyDeviationExplanation(ApiModel):
    item_id: NonEmpty
    status: Literal['log_supported', 'possible', 'unknown']
    deviation_role: Literal['possible_cause', 'possible_consequence', 'undetermined']
    explanation: str = Field(min_length=1, max_length=4000)
    supporting_event_ids: list[NonEmpty] = Field(max_length=100)
    counter_event_ids: list[NonEmpty] = Field(max_length=100)
    review_status: Literal['reviewed', 'not_reviewed', 'failed'] = 'reviewed'


class TobyDeviationBatchSummary(ApiModel):
    total_items: int = Field(ge=1)
    displayed_items: int = Field(ge=0, le=500)
    group_count: int = Field(ge=1)
    reviewed_items: int = Field(ge=0)
    failed_items: int = Field(ge=0)
    not_reviewed_items: int = Field(ge=0)
    extra_calls: int = Field(ge=0, le=6)
    stop_reason: NonEmpty


class TobySelectedObservation(ApiModel):
    rule_id: Literal['duration_deviation', 'parameter_out_of_range']
    baseline_id: NonEmpty
    baseline_version: int | None = Field(ge=1)
    evidence_event_ids: list[NonEmpty] = Field(max_length=100)
    items_truncated: bool
    evidence_truncated: bool
    metrics: list[TobyDeviationMetric] = Field(max_length=500)
    explanations: list[TobyDeviationExplanation] = Field(max_length=500)
    batch_summary: TobyDeviationBatchSummary | None = None

    @model_validator(mode='after')
    def complete(self):
        metrics = {m.item_id: m for m in self.metrics}
        if (len(metrics) != len(self.metrics) or len(self.explanations) != len(metrics)
                or {e.item_id for e in self.explanations} != set(metrics)):
            raise ValueError('Each selected deviation needs exactly one explanation.')
        for metric in self.metrics:
            expected = ('elapsed_between_recorded_boundaries' if self.rule_id == 'duration_deviation'
                        else 'function_execution_mean')
            if metric.comparison_scope != expected:
                raise ValueError('Deviation comparison scope differs from its rule.')
        for explanation in self.explanations:
            if explanation.review_status != 'reviewed' and (
                    explanation.status != 'unknown' or explanation.deviation_role != 'undetermined'
                    or explanation.supporting_event_ids or explanation.counter_event_ids):
                raise ValueError('Unreviewed deviations cannot publish causal explanations.')
            if explanation.status == 'unknown':
                if explanation.deviation_role != 'undetermined':
                    raise ValueError('Unknown cause cannot establish the deviation role.')
            elif not explanation.supporting_event_ids:
                raise ValueError('An explanation needs supporting raw evidence.')
        if self.batch_summary:
            batch = self.batch_summary
            if (batch.displayed_items != len(metrics) or batch.total_items < len(metrics)
                    or batch.group_count > batch.total_items
                    or batch.reviewed_items + batch.failed_items + batch.not_reviewed_items != batch.total_items
                    or self.items_truncated != (batch.displayed_items < batch.total_items)):
                raise ValueError('Deviation review coverage is inconsistent.')
            for state, count in [('reviewed', batch.reviewed_items), ('failed', batch.failed_items), ('not_reviewed', batch.not_reviewed_items)]:
                if sum(e.review_status == state for e in self.explanations) > count:
                    raise ValueError('Displayed reviews exceed the declared coverage.')
        return self


TobyExplanation.model_rebuild()
AnalysisResponse.model_rebuild()


def validation_passed(report):
    if report.get('evidence_version') == 'toby-v1':
        return all(report.get(key) == 'passed' for key in ('schema', 'citations', 'roles', 'sources'))
    return (report.get('evidence_version') == 'evidence-v1'
            and all(report.get(key) == 'passed' for key in ('schema', 'citations', 'numbers', 'claims')))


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


class AnalysisProgress(ApiModel):
    stage: Literal['queued', 'preparing_input', 'searching', 'judging', 'validating', 'completed']
    percent: int = Field(ge=0, le=100)
    round: int | None = Field(default=None, ge=1)
    total_rounds: int | None = Field(default=None, ge=1)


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
    rules[0]['then']['properties']['validation'] = {'type': 'object', 'anyOf': [
        {'required': ['evidence_version', 'schema', 'citations', 'numbers', 'claims'], 'properties': {
            'evidence_version': {'const': 'evidence-v1'},
            **{key: {'const': 'passed'} for key in ('schema', 'citations', 'numbers', 'claims')}}},
        {'required': ['evidence_version', 'schema', 'citations', 'roles', 'sources'], 'properties': {
            'evidence_version': {'const': 'toby-v1'},
            **{key: {'const': 'passed'} for key in ('schema', 'citations', 'roles', 'sources')}}}]}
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
    progress: AnalysisProgress | None = None

    @model_validator(mode='after')
    def coherent(self):
        terminal = self.status in ('completed', 'failed', 'cancelled')
        if terminal != (self.finished_at is not None):
            raise ValueError('Terminal requests require a finish timestamp.')
        if self.status == 'completed':
            if self.response is None or not validation_passed(self.validation):
                raise ValueError('Completed responses require validation.')
            if self.validation.get('evidence_version') == 'toby-v1':
                if self.purpose != 'explanation' or self.response.engine != 'toby' or self.response.toby is None:
                    raise ValueError('Toby requests require their explanation payload.')
            elif self.response.engine != 'evidence' or self.response.toby is not None:
                raise ValueError('Legacy validation cannot validate Toby output.')
            if self.purpose != 'explanation' and (self.response.classification is None or not self.response.selection_reason
                                                 or not self.response.selection_evidence_refs):
                raise ValueError('Selection requires a classification and cited reason.')
        elif self.response is not None:
            raise ValueError('Only completed responses are public.')
        return self
