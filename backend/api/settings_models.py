"""Settings transport types. Domain/reference checks belong to the service."""
from typing import Annotated, Literal

from pydantic import Field, model_validator

from api.models import ApiModel

NonEmpty = Annotated[str, Field(min_length=1)]


class RootConfig(ApiModel):
    path_template: str = Field(min_length=1)
    # New app input is equipment logs. Keep legacy values readable without
    # relabelling old settings or immutable analysis snapshots.
    source_type: Literal['REAL', 'REAL_MASKED', 'MENTOR_DUMMY', 'SYNTHETIC'] = 'REAL'
    masking_scope: str = ''


class ModuleConfig(ApiModel):
    # Server-issued and immutable; send null for a new module. History links by this, never by name/path.
    module_id: str | None = Field(min_length=1)
    equipment_id: str = Field(min_length=1)
    # The name exactly as written in the logs; unique only inside one equipment.
    pm: str = Field(min_length=1)
    # Other spellings of this PM in the same equipment's logs (e.g. the alarm log).
    aliases: list[NonEmpty]
    root: RootConfig
    # -234: this PM's alarm log (one per PM). None falls back to the equipment's alarm_roots entry.
    alarm_root: RootConfig | None = None
    default_profile_version: str | None = Field(min_length=1)
    default_baselines: list[NonEmpty]


class Policy(ApiModel):
    missing_end_minutes: float = Field(gt=0, allow_inf_nan=False)
    deviation_percent: float = Field(ge=0, le=100, allow_inf_nan=False)
    max_evidence_lines: int = Field(ge=1, le=1000)
    rules_version: str = Field(min_length=1)

    @model_validator(mode='before')
    @classmethod
    def discard_legacy_ai_switch(cls, value):
        # Read old settings and immutable job snapshots without keeping a second
        # AI permission switch. New responses/snapshots omit this retired field.
        if isinstance(value, dict) and 'ai_enabled' in value:
            if not isinstance(value['ai_enabled'], bool):
                raise ValueError('Invalid legacy AI setting.')
            value = {key: item for key, item in value.items() if key != 'ai_enabled'}
        return value


class Settings(ApiModel):
    modules: list[ModuleConfig] = Field(json_schema_extra={'uniqueItems': True})
    # Legacy: one alarm log per equipment (equipment_id -> root). A module's own alarm_root wins (-234).
    alarm_roots: dict[str, RootConfig]
    default_module_id: str | None
    defaults: Policy
    result_directory: str = Field(min_length=1)
    retention_count: int = Field(ge=1)
    remember_last_selection: bool


def initial_settings(result_directory: str) -> Settings:
    return Settings(
        modules=[], alarm_roots={}, default_module_id=None,
        defaults=Policy(missing_end_minutes=10, deviation_percent=5,
                        max_evidence_lines=100, rules_version='rules-demo-v1'),
        result_directory=result_directory, retention_count=20, remember_last_selection=True,
    )
