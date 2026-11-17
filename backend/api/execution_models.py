"""Read-only execution and terminal summary transport contracts."""
from typing import Annotated, Literal

from pydantic import Field, model_validator

from api.catalog_models import PageInfo
from api.job_models import BaselineChoice, Mode, NonEmpty, Status, Utc, STATE_RULES
from api.models import ApiModel
from api.settings_models import Policy, RootConfig
from parsing.models import DaySummary

ExecutionType = Literal['process', 'step', 'function', 'subfunction']
PairingStatus = Literal['paired', 'missing_end', 'orphan_end', 'duplicate_run', 'range_cut', 'boundary_only']
LocalTime = Annotated[str, Field(pattern=r'^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?$')]


class AttributeCandidate(ApiModel):
    value: str
    event_ids: list[NonEmpty] = Field(min_length=1)


class AttributeValue(ApiModel):
    state: Literal['confirmed', 'missing', 'conflict']
    value: str | None
    candidates: list[AttributeCandidate]


class ExecutionAttributes(ApiModel):
    recipe: AttributeValue
    lot: AttributeValue
    wafer: AttributeValue
    slot: AttributeValue
    process_key: AttributeValue = Field(description='Job ID(-318·-339): 설비가 Run 줄에 적은 작업 식별 문자열. 시작 줄 attrs의 lot·pj·job_time으로 `LOT_PJ@시각`(lot이 없으면 `PJ@시각`)을 만든다. @ 뒤 시각은 줄 시각과 다를 수 있고(스케줄링의 job 생성 시각으로 알려짐, 미확인), 고유성과 PROC·POST 연결은 가정하지 않는다. 실행 구분은 execution_id')


DURATION_RULES = [{'if': {'properties': {'method': {'const': 'unavailable'}}},
                   'then': {'properties': {'value_ms': {'type': 'null'}, 'reason': {'type': 'string', 'minLength': 1}}},
                   'else': {'properties': {'value_ms': {'type': 'number', 'minimum': 0}}}}]


class Duration(ApiModel):
    model_config = {**ApiModel.model_config, 'json_schema_extra': {'allOf': DURATION_RULES}}
    value_ms: float | None = Field(ge=0, allow_inf_nan=False)
    method: Literal['run_end', 'boundary_only', 'unavailable']
    reason: str | None

    @model_validator(mode='after')
    def coherent(self):
        if self.method == 'unavailable' and (self.value_ms is not None or not self.reason):
            raise ValueError('Unavailable duration requires a reason and null value.')
        if self.method != 'unavailable' and self.value_ms is None:
            raise ValueError('Measured duration requires a value.')
        return self


class Execution(ApiModel):
    job_id: NonEmpty
    execution_id: NonEmpty
    parent_execution_id: NonEmpty | None
    execution_type: ExecutionType
    ordinal: int = Field(ge=1)
    step_no: int | None = Field(ge=0)
    wafer_run_id: NonEmpty | None
    start_event_id: NonEmpty | None
    end_event_id: NonEmpty | None
    pairing_status: PairingStatus
    baseline_id: NonEmpty | None
    name: str | None
    process_type: Literal['PROC', 'POST'] | None
    start_ts: LocalTime | None
    end_ts: LocalTime | None
    end_status: str | None
    attributes: ExecutionAttributes
    duration: Duration
    metrics: dict


class ExecutionPage(ApiModel):
    items: list[Execution]
    page: PageInfo


class Issue(ApiModel):
    stage: str
    source_root: str | None
    code: str
    message: str


class JobConfig(ApiModel):
    mode: Mode
    equipment_id: str
    pm: str  # name in the logs at admission; also the module's roots key
    roots: dict[str, RootConfig]
    pm_aliases: dict[str, str]  # this equipment's aliases only
    baselines: list[BaselineChoice]
    policy: Policy
    observation_start: LocalTime | None
    observation_end: LocalTime | None
    allow_alarm_unavailable: bool


class Job(ApiModel):
    model_config = {**ApiModel.model_config, 'json_schema_extra': {'allOf': STATE_RULES}}
    job_id: NonEmpty
    profile_version: NonEmpty
    module_id: str
    target_date: str = Field(pattern=r'^\d{8}$')
    status: Status
    stage: str | None
    progress: float = Field(ge=0, le=100, allow_inf_nan=False)
    config: JobConfig
    issues: list[Issue]
    created_at: Utc
    started_at: Utc | None
    finished_at: Utc | None


class ParseTotals(ApiModel):
    ok: int = Field(ge=0)
    partial: int = Field(ge=0)
    unparsed: int = Field(ge=0)


class Coverage(ApiModel):
    source_root: str
    state: Literal['observed', 'partial', 'no_files', 'unavailable', 'out_of_scope']
    stats: ParseTotals | None
    issues: list[Issue]


class AlarmBin(ApiModel):
    start: LocalTime
    end: LocalTime
    count: int = Field(ge=0)


class WaferTiles(ApiModel):
    total: int = Field(ge=0)
    interrupted: int = Field(ge=0)
    attention: int = Field(ge=0)
    clear: int = Field(ge=0)
    unknown: int = Field(ge=0)

    @model_validator(mode='after')
    def exclusive(self):
        if self.total != self.interrupted + self.attention + self.clear + self.unknown:
            raise ValueError('Wafer status counts must be exclusive.')
        return self


class ProcessCounts(ApiModel):
    """-318: process rows of the day. A process whose start line is not in this day's logs (orphan_end) is counted apart."""
    proc: int = Field(ge=0, description='PROC 공정 수(시작 기록 없는 공정 제외)')
    post: int = Field(ge=0, description='POST 공정 수(시작 기록 없는 공정 제외)')
    orphan_end: int = Field(ge=0, description='이 날 로그에 시작 줄이 없고 끝 줄만 있는 공정 수. 전날 시작해 자정 뒤 끝난 공정이면 전날 분석에서 짝을 맞춘다(D03)')


class JobSummary(ApiModel):
    job: Job
    day: DaySummary
    coverage: list[Coverage]
    execution_count: int = Field(ge=0)
    incident_count: int = Field(ge=0)
    alarm_histogram: list[AlarmBin]
    results_available: bool
    wafer_tiles: WaferTiles
    unlinked_execution_count: int = Field(ge=0)
    # -582: the tile each wafer run was counted under, so the screen filters rows by the same rule as wafer_tiles
    wafer_states: dict[str, Literal['interrupted', 'attention', 'clear', 'unknown']]
    process_counts: ProcessCounts
    # -580: files of a known log type the job could not use (over the size cap, unreadable alarm, ...)
    excluded_file_count: int = Field(ge=0)
