"""HTTP inputs; sample kinds are explicit user labels, never filename guesses."""
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, field_validator, model_validator

from api.models import ApiModel
from api.proposal_limits import MAX_FILES
from api.profile_models import Selection

Kind = Literal['sequence', 'submodule', 'alarm']


class SampleFile(ApiModel):
    source_root: str
    source_file: str
    log_type: Kind


class SampleSelection(Selection):
    files: Annotated[list[SampleFile], Field(min_length=1, max_length=MAX_FILES)]

    @model_validator(mode='after')
    def complete_unique_selection(self):
        # -572: Alarm is optional. A module may have no alarm files; the candidate then has no alarm rules and
        # validation asks for the same alarm-exclusion consent as a hand-written profile.
        if not {'sequence', 'submodule'} <= {file.log_type for file in self.files}:
            raise ValueError('Sequence and Submodule samples are required.')
        keys = [(file.source_root, file.source_file) for file in self.files]
        if len(keys) != len(set(keys)):
            raise ValueError('A file may be selected only once.')
        return self


class ProfileProposalRequest(ApiModel):
    name: str = Field(min_length=1)
    version: int = Field(ge=1)
    samples: SampleSelection
    instructions: str = Field(default='', max_length=2000)
    progress_id: UUID | None = None

    @field_validator('progress_id', mode='before')
    @classmethod
    def parse_progress_id(cls, value):
        return UUID(value) if isinstance(value, str) else value


class ProfileProposalProgress(ApiModel):
    progress_id: UUID
    status: Literal['running', 'completed', 'failed']
    stage: Literal['checking_files', 'reading_samples', 'preparing_input', 'generating', 'validating', 'full_trial', 'repairing_full_trial', 'saving', 'completed', 'failed']
    percent: int = Field(ge=0, le=100)
    completed_kinds: int = Field(ge=0, le=3)
    total_kinds: int = 3
    repair_attempt: int = Field(default=0, ge=0, le=5)
    max_repair_attempts: int = 5
