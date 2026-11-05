"""HTTP inputs; sample kinds are explicit user labels, never filename guesses."""
from typing import Annotated, Literal

from pydantic import Field, model_validator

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
        if {file.log_type for file in self.files} != {'sequence', 'submodule', 'alarm'}:
            raise ValueError('All three kinds are required.')
        keys = [(file.source_root, file.source_file) for file in self.files]
        if len(keys) != len(set(keys)):
            raise ValueError('A file may be selected only once.')
        return self


class ProfileProposalRequest(ApiModel):
    name: str = Field(min_length=1)
    version: int = Field(ge=1)
    samples: SampleSelection
    instructions: str = Field(default='', max_length=2000)
