from typing import Literal

from pydantic import Field

from api.models import ApiModel
from parsing.models import LogFile


class AccessCheck(ApiModel):
    module_id: str
    state: Literal['available', 'denied', 'missing', 'error']
    checked_at: str = Field(pattern='Z$', json_schema_extra={'format': 'date-time'})
    message: str | None


class PathTemplateRequest(ApiModel):
    selected_path: str = Field(min_length=1)
    target_date: str = Field(pattern=r'^\d{8}$')


class PathTemplateResult(ApiModel):
    state: Literal['matched', 'ambiguous', 'not_found']
    candidates: list[str] = Field(max_length=20)


class PmCandidateRequest(ApiModel):
    path_template: str = Field(min_length=1)
    target_date: str = Field(pattern=r'^\d{8}$')
    profile_version: str | None = Field(default=None, min_length=1)


class LineRef(ApiModel):
    source_file: str
    line_no: int = Field(ge=1)


class PmCandidate(ApiModel):
    pm: str
    line_count: int = Field(ge=1)
    evidence: list[LineRef] = Field(min_length=1, max_length=3)


class PmCandidateResult(ApiModel):
    state: Literal['single', 'multiple', 'none']
    candidates: list[PmCandidate]
    sampled_files: int = Field(ge=0)
    sampled_lines: int = Field(ge=0)


class ModuleDiscoveryRequest(ApiModel):
    selected_path: str = Field(min_length=1)
    target_date: str | None = Field(default=None, pattern=r'^\d{8}$')
    recent: int = Field(default=30, ge=1)


class DiscoveredModule(ApiModel):
    folder: str | None
    path_template: str
    first_date: str = Field(pattern=r'^\d{8}$')
    last_date: str = Field(pattern=r'^\d{8}$')
    date_count: int = Field(ge=1)
    log_names: list[PmCandidate]


class ModuleDiscoveryResult(ApiModel):
    state: Literal['found', 'no_modules', 'date_missing', 'no_dates']
    root: str
    date_count: int = Field(ge=0)
    oldest_date: str | None
    newest_date: str | None
    scanned_dates: list[str]
    modules: list[DiscoveredModule]
    sampled_files: int = Field(ge=0)
    sampled_lines: int = Field(ge=0)


class PageInfo(ApiModel):
    next_cursor: str | None
    previous_cursor: str | None
    provisional: bool


class DateItem(ApiModel):
    date: str = Field(pattern=r'^\d{8}$')
    analyzed: bool


class DateItemPage(ApiModel):
    items: list[DateItem]
    page: PageInfo


class LogFilePage(ApiModel):
    items: list[LogFile]
    page: PageInfo
    total_files: int = Field(ge=0)
