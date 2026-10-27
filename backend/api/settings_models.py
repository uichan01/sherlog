"""Settings transport types. Domain/reference checks belong to the service."""
from typing import Annotated, Literal

from pydantic import Field

from api.models import ApiModel

NonEmpty = Annotated[str, Field(min_length=1)]


class RootConfig(ApiModel):
    path_template: str = Field(min_length=1)
    source_type: Literal['REAL_MASKED', 'MENTOR_DUMMY', 'SYNTHETIC']
    masking_scope: str = Field(min_length=1)


class ModuleConfig(ApiModel):
    pm: str = Field(min_length=1)
    root: RootConfig
    default_profile_version: str | None = Field(min_length=1)
    default_baselines: list[NonEmpty]


class Policy(ApiModel):
    missing_end_minutes: float = Field(gt=0, allow_inf_nan=False)
    deviation_percent: float = Field(ge=0, le=100, allow_inf_nan=False)
    ai_enabled: bool
    max_evidence_lines: int = Field(ge=1, le=1000)
    rules_version: str = Field(min_length=1)


class Settings(ApiModel):
    modules: list[ModuleConfig] = Field(json_schema_extra={'uniqueItems': True})
    alarm_root: RootConfig | None
    pm_aliases: dict[str, str]
    default_pm: str | None
    defaults: Policy
    result_directory: str = Field(min_length=1)
    retention_count: int = Field(ge=1)
    remember_last_selection: bool


def initial_settings(result_directory: str) -> Settings:
    return Settings(
        modules=[], alarm_root=None, pm_aliases={}, default_pm=None,
        defaults=Policy(missing_end_minutes=10, deviation_percent=5, ai_enabled=False,
                        max_evidence_lines=100, rules_version='rules-demo-v1'),
        result_directory=result_directory, retention_count=20, remember_last_selection=True,
    )
