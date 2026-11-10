"""AI-owned async adapter port; no default production model or tokenizer.

Evidence providers select this incident and its applied baseline's included samples.
Adapters must honor the exact prompt, semantic review, cancellation and timeouts.
"""
from typing import Literal, Protocol

from pydantic import Field

from api.analysis_models import AnalysisResponse
from api.models import ApiModel
from api.evidence_models import AnalysisContext, AnalysisPlan, ClaimAssessment

CONTEXT_TOKENS = 30_000
OUTPUT_TOKENS = 1_200


class AnalysisInputInvalid(Exception):
    """Safe source diagnostic prepared before any model response exists."""


class AnalysisValidation(ApiModel):
    schema_result: Literal['passed', 'failed'] = Field(alias='schema')
    citations: Literal['passed', 'failed']
    numbers: Literal['passed', 'failed']
    claims: Literal['passed', 'failed']
    reviews: list[ClaimAssessment] = Field(max_length=201)
    review_version: str = Field(min_length=1, max_length=200)


class AnalysisProvider(Protocol):
    async def prepare(self, context: AnalysisContext, *, max_output_tokens: int) -> AnalysisPlan:
        """Count the exact complete prompt used by generate, including templates.

        Return the private exact prompt plan, never credentials. Guessed counts are invalid.
        """
        ...

    async def generate(self, context: AnalysisContext, plan: AnalysisPlan, *, max_output_tokens: int) -> AnalysisResponse:
        """Use this exact plan/input and return actual usage, or null when absent."""
        ...

    async def validate(self, context: AnalysisContext, plan: AnalysisPlan, response: AnalysisResponse) -> AnalysisValidation:
        """Verify citations, values and claims before completion; never just echo passed."""
        ...
