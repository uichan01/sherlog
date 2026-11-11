import json
from typing import Annotated, Literal

from pydantic import Field, field_validator, model_validator

from api.catalog_models import PageInfo
from api.models import ApiModel
from api.settings_models import RootConfig
from parsing.models import LogFile
from parsing.profile import ParsingProfile
from parsing.validator import ProfileReport
from parsing.full_trial import FullTrial

NonEmpty = Annotated[str, Field(min_length=1)]


class Selection(ApiModel):
    module_id: str
    target_date: str = Field(pattern=r'^\d{8}$')


class ProfileSummary(ApiModel):
    profile_version: NonEmpty
    name: NonEmpty
    version: int = Field(ge=1)
    status: Literal['draft', 'validated', 'approved']
    source: Literal['manual', 'llm']
    log_types: list[NonEmpty]
    can_proceed: bool | None
    builtin: Literal['latest', 'previous'] | None = Field(description=(
        "앱 기본 프로파일(-348): 'latest'는 가장 높은 버전의 기본, 'previous'는 지난 분석이 참조할 수 있어 남긴 이전 기본, 아니면 null"))


class ProfileSummaryPage(ApiModel):
    items: list[ProfileSummary]
    page: PageInfo


class ProfileValidation(ApiModel):
    report: ProfileReport
    selection: Selection
    checked_at: str = Field(pattern='Z$', json_schema_extra={'format': 'date-time'})
    warnings: list[str]
    roots: dict[str, RootConfig]
    files: list[LogFile]
    allow_alarm_unavailable: bool
    full_trial: FullTrial | None = None


class ProfileRecord(ApiModel):
    profile_version: NonEmpty
    profile: ParsingProfile
    validation: ProfileValidation | None
    generation: dict


class ProfileValidationRequest(ApiModel):
    selection: Selection
    allow_alarm_unavailable: bool = Field(json_schema_extra={'default': False})
    full: bool = Field(default=False, json_schema_extra={'default': False})


def draft_schema(schema, source=None):
    ref = schema.pop('$ref')
    properties = {'status': {'const': 'draft'}}
    if source:
        properties['source'] = {'const': source}
    schema['allOf'] = [{'$ref': ref}, {'properties': properties}]


class ProfileDraftWrite(ApiModel):
    profile: ParsingProfile = Field(json_schema_extra=draft_schema)

    @field_validator('profile', mode='before')
    @classmethod
    def strict_data_json(cls, value):
        if isinstance(value, ParsingProfile):
            return value
        return ParsingProfile.model_validate_json(json.dumps(value, allow_nan=False), strict=True)

    @model_validator(mode='after')
    def draft_only(self):
        if self.profile.status != 'draft':
            raise ValueError('Only draft input is accepted.')
        return self


class ProfileCreate(ProfileDraftWrite):
    profile: ParsingProfile = Field(json_schema_extra=lambda schema: draft_schema(schema, 'manual'))

    @model_validator(mode='after')
    def manual_only(self):
        if self.profile.source != 'manual':
            raise ValueError('Manual source required.')
        return self


IMPORT_PROFILE_BYTES = 1024 * 1024  # an app proposal's profile_json has the same cap (ProposalOutput)
IMPORT_REPORT_BYTES = 64 * 1024


class ProfileImport(ProfileDraftWrite):
    """-555: a candidate the Windows 7 tool (-551) made with the app's AI flow; stored as an AI draft and validated again here."""
    profile: ParsingProfile = Field(json_schema_extra=lambda schema: draft_schema(schema, 'llm'))
    report: dict | None = Field(default=None, description='도구의 report.json. 출처 표시용으로 정해진 항목만 남기며 검증·승인에 쓰지 않는다')

    @model_validator(mode='after')
    def tool_candidate(self):
        if self.profile.source != 'llm':
            raise ValueError('AI source required.')
        # UTF-8 bytes, not characters: Korean text is up to three bytes a character
        if len(json.dumps(self.profile.model_dump(mode='json'), ensure_ascii=False).encode('utf-8')) > IMPORT_PROFILE_BYTES:
            raise ValueError('Profile too large.')
        if self.report is not None and len(json.dumps(self.report, ensure_ascii=False, allow_nan=False).encode('utf-8')) > IMPORT_REPORT_BYTES:
            raise ValueError('Report too large.')
        return self
