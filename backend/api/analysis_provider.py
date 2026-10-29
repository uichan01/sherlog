"""AI-owned async adapter port. No production model, tokenizer or fake default.

-85 supplies full evidence packaging, exact prompt counting and validation here.
The current port accepts only this incident's stored raw events, without baseline
or arbitrary cross-job retrieval. Adapters must honor cancellation and timeouts.
"""
from typing import Literal, Protocol

from pydantic import Field

from api.analysis_models import AnalysisResponse, Purpose
from api.incident_models import CandidateType, Evidence
from api.job_models import NonEmpty
from api.models import ApiModel

CONTEXT_TOKENS = 30_000
OUTPUT_TOKENS = 8_000


class AnalysisContext(ApiModel):
    job_id: NonEmpty
    incident_id: NonEmpty
    execution_id: NonEmpty | None
    purpose: Purpose
    candidate_type: CandidateType
    metrics: dict = Field(repr=False)
    evidence: list[Evidence] = Field(min_length=1, repr=False)


class AnalysisPlan(ApiModel):
    model: str = Field(min_length=1, max_length=200)
    prompt_version: str = Field(min_length=1, max_length=200)
    input_tokens: int = Field(ge=0)


class AnalysisValidation(ApiModel):
    schema_result: Literal['passed', 'failed'] = Field(alias='schema')
    citations: Literal['passed', 'failed']


class AnalysisProvider(Protocol):
    async def prepare(self, context: AnalysisContext, *, max_output_tokens: int) -> AnalysisPlan:
        """Count the exact complete prompt used by generate, including templates.

        Do not return credentials or raw prompts. A guessed token count is invalid.
        """
        ...

    async def generate(self, context: AnalysisContext, plan: AnalysisPlan, *, max_output_tokens: int) -> AnalysisResponse:
        """Use this exact plan/input and return actual usage, or null when absent."""
        ...

    async def validate(self, context: AnalysisContext, plan: AnalysisPlan, response: AnalysisResponse) -> AnalysisValidation:
        """Verify citations, values and claims before completion; never just echo passed."""
        ...
