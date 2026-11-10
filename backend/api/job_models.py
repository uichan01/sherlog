"""Job transport types. No event totals or filesystem access in progress DTOs."""
from typing import Annotated, Literal

from pydantic import Field, model_validator

from api.catalog_models import PageInfo
from api.models import ApiModel
from parsing.models import ParseStats

Mode = Literal['process_index','full']
Status = Literal['queued','parsing','analyzing','completed','failed','cancelled']
NonEmpty = Annotated[str,Field(min_length=1)]
Utc = Annotated[str,Field(pattern='Z$',json_schema_extra={'format':'date-time'})]


class BaselineChoice(ApiModel):
    recipe: NonEmpty
    process_type: Literal['PROC','POST']
    baseline_id: NonEmpty | None


CREATE_RULES = [{'if':{'properties':{'mode':{'const':'process_index'}}},
                 'then':{'properties':{'baselines':{'maxItems':0},'allow_alarm_unavailable':{'const':False}}}}]


class JobCreate(ApiModel):
    model_config = {**ApiModel.model_config,'json_schema_extra':{'allOf':CREATE_RULES}}
    module_id: str
    target_date: str = Field(pattern=r'^\d{8}$')
    profile_version: NonEmpty
    mode: Mode
    baselines: list[BaselineChoice] = Field(default_factory=list,json_schema_extra={'default':[]})
    allow_alarm_unavailable: bool = False

    @model_validator(mode='after')
    def validate_scope(self):
        keys = [(item.recipe,item.process_type) for item in self.baselines]
        if len(keys) != len(set(keys)):
            raise ValueError('Duplicate baseline scope.')
        if self.mode=='process_index' and (self.baselines or self.allow_alarm_unavailable):
            raise ValueError('Index requests cannot compare baselines or accept alarm warnings.')
        return self


STATE_RULES = [
    {'if':{'properties':{'status':{'const':'queued'}}},'then':{'properties':{'started_at':{'type':'null'},'finished_at':{'type':'null'}}}},
    {'if':{'properties':{'status':{'enum':['parsing','analyzing']}}},'then':{'properties':{'started_at':{'type':'string','format':'date-time','pattern':'Z$'},'finished_at':{'type':'null'}}}},
    {'if':{'properties':{'status':{'enum':['completed','failed','cancelled']}}},'then':{'properties':{'finished_at':{'type':'string','format':'date-time','pattern':'Z$'}}}},
    {'if':{'properties':{'status':{'const':'completed'}}},'then':{'properties':{'started_at':{'type':'string','format':'date-time','pattern':'Z$'},'progress':{'const':100}}}},
]


class JobProgress(ApiModel):
    model_config = {**ApiModel.model_config,'json_schema_extra':{'allOf':STATE_RULES}}
    job_id: NonEmpty
    profile_version: NonEmpty
    module_id: str
    equipment_id: str  # snapshot at admission, for display
    pm: str
    target_date: str = Field(pattern=r'^\d{8}$')
    status: Status
    stage: str | None
    progress: float = Field(ge=0,le=100,allow_inf_nan=False)
    created_at: Utc
    started_at: Utc | None
    finished_at: Utc | None
    mode: Mode
    files_done: int | None = Field(ge=0)
    files_total: int | None = Field(ge=0)
    lines_read: int | None = Field(ge=0)
    has_issues: bool


class JobFile(ApiModel):
    file_id: NonEmpty
    source_root: str
    source_file: str
    log_type: str | None
    size_bytes: int = Field(ge=0)
    mtime: float = Field(allow_inf_nan=False)
    read_offset: int = Field(ge=0)
    line_count: int = Field(ge=0)
    state: Literal['pending','parsed','failed','cancelled']
    stats: ParseStats | None
    error: str | None


class JobFilePage(ApiModel):
    items: list[JobFile]
    page: PageInfo


class JobListItem(ApiModel):
    job_id: NonEmpty
    profile_version: NonEmpty
    module_id: str
    equipment_id: str
    pm: str
    target_date: str = Field(pattern=r'^\d{8}$')
    status: Status
    stage: str | None
    progress: float = Field(ge=0, le=100, allow_inf_nan=False)
    created_at: Utc
    started_at: Utc | None
    finished_at: Utc | None
    mode: Mode


class JobListPage(ApiModel):
    items: list[JobListItem]
    page: PageInfo
