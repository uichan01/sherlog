"""Normal baseline transport: callers select samples, never supply statistics."""
from typing import Annotated, Literal

from pydantic import Field, model_serializer, model_validator

from api.analysis_models import Citation
from api.catalog_models import PageInfo
from api.job_models import NonEmpty
from api.models import ApiModel

Number = Annotated[float, Field(allow_inf_nan=False)]
Kind = Literal['duration', 'parameter']
ProcessType = Literal['PROC', 'POST']
RANGE_RULES = [
    {'if': {'properties': {'mode': {'const': 'percent'}}},
     'then': {'required': ['percent'], 'not': {'anyOf': [{'required': ['lower']}, {'required': ['upper']}]}},
     'else': {'not': {'required': ['percent']}}},
    {'if': {'properties': {'mode': {'const': 'manual'}}},
     'then': {'required': ['lower', 'upper']},
     'else': {'not': {'anyOf': [{'required': ['lower']}, {'required': ['upper']}]}}},
]


class TrainingSample(ApiModel):
    job_id: NonEmpty
    execution_id: NonEmpty
    included: bool
    reason: str | None


class RangePolicy(ApiModel):
    model_config = {**ApiModel.model_config, 'json_schema_extra': {'allOf': RANGE_RULES}}
    mode: Literal['min_max', 'mean_3sigma', 'percent', 'manual']
    percent: Number = Field(default=None, gt=0, le=50)
    lower: Number = None
    upper: Number = None

    @model_validator(mode='after')
    def coherent(self):
        required = {'mode'} | ({'percent'} if self.mode == 'percent' else {'lower', 'upper'} if self.mode == 'manual' else set())
        if self.model_fields_set != required:
            raise ValueError('Supply only the fields required by this range mode.')
        if self.mode == 'manual' and self.lower >= self.upper:
            raise ValueError('The lower bound must be smaller than the upper bound.')
        return self

    @model_serializer(mode='wrap')
    def serialize(self, handler):
        return {k: v for k, v in handler(self).items() if v is not None}


class BaselineItemRequest(ApiModel):
    key: str
    occurrence: int = Field(ge=1)
    kind: Kind
    unit: str
    range: RangePolicy


class BaselineSelection(ApiModel):
    profile_version: NonEmpty
    module_id: str
    recipe: NonEmpty
    process_type: ProcessType
    samples: list[TrainingSample] = Field(min_length=1, max_length=200)

    @model_validator(mode='after')
    def unique(self):
        if len({(s.job_id, s.execution_id) for s in self.samples}) != len(self.samples):
            raise ValueError('A training execution may be selected only once.')
        if not any(s.included for s in self.samples):
            raise ValueError('Select at least one included sample.')
        return self


class BaselineCreate(BaselineSelection):
    items: list[BaselineItemRequest] = Field(min_length=1, max_length=200)

    @model_validator(mode='after')
    def unique_items(self):
        if len({(v.key, v.occurrence) for v in self.items}) != len(self.items):
            raise ValueError('A baseline item may be selected only once.')
        return self


class BaselineParameterCandidate(ApiModel):
    key: NonEmpty
    units: list[NonEmpty] = Field(min_length=1)
    sample_count: int = Field(ge=1)
    observation_count: int = Field(ge=1)
    sample_refs: list[Citation] = Field(min_length=1, max_length=3)
    selectable: bool
    reason: Literal['unit_conflict', 'invalid_key'] | None


class BaselineParameters(ApiModel):
    profile_version: NonEmpty
    module_id: str
    recipe: str
    process_type: ProcessType
    candidates: list[BaselineParameterCandidate] = Field(max_length=500)
    total_candidates: int = Field(ge=0)
    truncated: bool


class BaselineItem(BaselineItemRequest):
    sample_count: int = Field(ge=1)
    mean: Number
    stddev: Number = Field(ge=0)
    min: Number
    max: Number
    lower: Number
    upper: Number
    sample_refs: list[Citation]  # a stored baseline drops the citations of deleted sample analyses (-372)


class BaselinePreview(ApiModel):
    profile_version: NonEmpty
    module_id: str
    recipe: str
    process_type: ProcessType
    items: list[BaselineItem]
    samples: list[TrainingSample]
    warnings: list[str]


class Baseline(ApiModel):
    baseline_id: NonEmpty
    version: int = Field(ge=1)
    profile_version: NonEmpty
    module_id: str
    recipe: str
    process_type: ProcessType
    items: list[BaselineItem] = Field(min_length=1)
    samples: list[TrainingSample]  # rows of deleted sample analyses are gone (-372)
    deleted_sample_jobs: list[NonEmpty]  # -372: sample analyses deleted with the baseline kept
    rules_version: str


class BaselineSummary(ApiModel):
    baseline_id: NonEmpty
    version: int = Field(ge=1)
    profile_version: NonEmpty
    module_id: str
    recipe: str
    process_type: ProcessType
    item_count: int = Field(ge=0)
    included_samples: int = Field(ge=0)
    deleted_sample_jobs: int = Field(ge=0)  # -372: count of deleted sample analyses


class BaselineSummaryPage(ApiModel):
    items: list[BaselineSummary]
    page: PageInfo


class ExecutionRef(ApiModel):
    job_id: NonEmpty
    execution_id: NonEmpty


class BaselineCompareRequest(ApiModel):
    executions: list[ExecutionRef] = Field(min_length=1, max_length=200)


class BaselineCell(ApiModel):
    """-82: one execution x item cell. value/sigma are null with a reason; never filled with 0."""
    execution: ExecutionRef
    key: str
    occurrence: int = Field(ge=1)
    value: Number | None
    sigma: Number | None
    reason: str | None
    # -494: lines the value was read from (duration: its start and end boundary lines; parameter: that run's reading
    # lines), so a heatmap cell opens its own source. Empty when the item was not observed. At most 8 per cell
    event_ids: list[str] = Field(max_length=8)


class BaselineNewAlarm(ApiModel):
    """-545: an alarm (pm, alarm id; ACT time) inside the compared processes, never inside the baseline's samples."""
    pm: str | None
    alarm_id: str | None
    count: int = Field(ge=1)
    processes: int = Field(ge=1)  # 이 알람이 나온 비교 공정 수
    job_id: NonEmpty  # 가장 이른 ACT 줄(이벤트 ID는 작업마다 겹친다)
    event_id: NonEmpty
    execution_id: NonEmpty  # 그 줄이 든 비교 공정(공정별 이상 분석으로 가는 데 씀)
    severity: str | None  # 그 ACT 줄의 [Severity:N] 원문 값(의미는 해석하지 않음), 없으면 null
    message: str | None  # 그 ACT 줄의 알람 문구, 없으면 null


class BaselineNewEvent(ApiModel):
    """-545: WARN/ERROR lines with one (pm, submodule, level, template) never inside the baseline's samples."""
    pm: str | None
    submodule: str | None
    level: Literal['WARN', 'ERROR']
    template: str
    count: int = Field(ge=1)
    processes: int = Field(ge=1)
    job_id: NonEmpty  # 가장 이른 줄
    event_id: NonEmpty
    execution_id: NonEmpty  # 그 줄이 든 비교 공정


class BaselineComparison(ApiModel):
    baseline_id: NonEmpty
    cells: list[BaselineCell]
    baseline_processes: int = Field(ge=0)  # -545: 새로 뜬 것을 가린 기준 포함 표본 공정 수(삭제된 분석 제외)
    new_alarms: list[BaselineNewAlarm]
    new_events: list[BaselineNewEvent]
    warnings: list[str]


class ModuleGroup(ApiModel):
    """-279: processes the user picked for one group; they may span jobs (days). "A whole day" is a client default."""
    executions: list[ExecutionRef] = Field(min_length=1, max_length=500)


class ModuleComparisonRequest(ApiModel):
    groups: list[ModuleGroup] = Field(min_length=2, max_length=6)
    reference: Literal['median', 'first']


class ModuleGroupResult(ApiModel):
    """selected_count picked, used_count of them paired SUCCESS with the shared recipe/process type (in the means)."""
    selected_count: int = Field(ge=1, le=500)
    used_count: int = Field(ge=1, le=500)


class ModuleCell(ApiModel):
    """-83: one group x item. Missing or incomparable values are null with a reason and band unavailable."""
    group_index: int = Field(ge=0, le=5)
    key: str
    occurrence: int = Field(ge=1)
    sample_count: int = Field(ge=0)
    mean_ms: Number | None
    reference_ms: Number | None
    delta_ms: Number | None
    delta_percent: Number | None
    band: Literal['none', 'orange', 'red', 'unavailable']
    reason: str | None


class TopItem(ApiModel):
    key: str
    occurrence: int = Field(ge=1)


class ModuleComparison(ApiModel):
    recipe: str
    process_type: ProcessType
    groups: list[ModuleGroupResult]
    reference: Literal['median', 'first']
    cells: list[ModuleCell]
    top_items: list[TopItem] = Field(max_length=4)


class PatchSide(ApiModel):
    """-280: processes picked for one side of a patch; they may span jobs (days) of one module."""
    executions: list[ExecutionRef] = Field(min_length=1, max_length=500)


class PatchComparisonRequest(ApiModel):
    before: PatchSide
    after: PatchSide


Change = Literal['added', 'removed', 'increased', 'decreased', 'same']


class PatchIncidentRow(ApiModel):
    """-187: candidates with one -181 grouping key, counted by repeat_count in each job."""
    rule_id: str
    candidate_type: str
    pm: str | None
    submodule: str | None
    function: str | None
    template: str | None
    before: int = Field(ge=0)
    after: int = Field(ge=0)
    before_seen: int = Field(ge=0)  # -307: 이 키가 나타난 고른 공정 수
    after_seen: int = Field(ge=0)
    before_per_process: Number = Field(ge=0)
    after_per_process: Number = Field(ge=0)
    change: Change
    before_per_proc: Number | None = Field(ge=0)
    after_per_proc: Number | None = Field(ge=0)
    change_per_proc: Change | None
    before_per_post: Number | None = Field(ge=0)
    after_per_post: Number | None = Field(ge=0)
    change_per_post: Change | None


class PatchAlarmRow(ApiModel):
    pm: str | None
    alarm_id: str | None
    before: int = Field(ge=0)
    after: int = Field(ge=0)
    before_seen: int = Field(ge=0)  # -307: 이 키가 나타난 고른 공정 수
    after_seen: int = Field(ge=0)
    before_per_process: Number = Field(ge=0)
    after_per_process: Number = Field(ge=0)
    change: Change
    before_per_proc: Number | None = Field(ge=0)
    after_per_proc: Number | None = Field(ge=0)
    change_per_proc: Change | None
    before_per_post: Number | None = Field(ge=0)
    after_per_post: Number | None = Field(ge=0)
    change_per_post: Change | None


class PatchEventRow(ApiModel):
    """-187: WARN/ERROR lines with one (pm, submodule, level, message template), alarm lines excluded."""
    pm: str | None
    submodule: str | None
    level: Literal['WARN', 'ERROR']
    template: str
    before: int = Field(ge=0)
    after: int = Field(ge=0)
    before_seen: int = Field(ge=0)  # -307: 이 키가 나타난 고른 공정 수
    after_seen: int = Field(ge=0)
    before_per_process: Number = Field(ge=0)
    after_per_process: Number = Field(ge=0)
    change: Change
    before_per_proc: Number | None = Field(ge=0)
    after_per_proc: Number | None = Field(ge=0)
    change_per_proc: Change | None
    before_per_post: Number | None = Field(ge=0)
    after_per_post: Number | None = Field(ge=0)
    change_per_post: Change | None


class PatchStepRow(ApiModel):
    recipe: str
    process_type: ProcessType
    key: str
    occurrence: int = Field(ge=1)
    before_count: int = Field(ge=0)
    after_count: int = Field(ge=0)
    before_ms: Number | None
    after_ms: Number | None
    delta_ms: Number | None
    delta_percent: Number | None
    band: Literal['none', 'orange', 'red', 'unavailable']
    reason: str | None


class PatchComparison(ApiModel):
    """Steps and counts use only the picked processes (-307: counts inside their Run~End, per picked process)."""
    before_processes: int = Field(ge=1, le=500)
    after_processes: int = Field(ge=1, le=500)
    before_jobs: int = Field(ge=1, le=500)
    after_jobs: int = Field(ge=1, le=500)
    before_day_processes: int = Field(ge=1)
    after_day_processes: int = Field(ge=1)
    before_day_procs: int = Field(ge=0)
    after_day_procs: int = Field(ge=0)
    before_day_posts: int = Field(ge=0)
    after_day_posts: int = Field(ge=0)
    incidents: list[PatchIncidentRow]
    alarms: list[PatchAlarmRow]
    events: list[PatchEventRow]
    steps: list[PatchStepRow]
    warnings: list[str]
