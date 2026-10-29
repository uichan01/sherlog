"""BE-owned evidence envelope around an explicitly supplied AI implementation."""
from typing import Protocol

from pydantic import Field

from api.analysis_models import AnalysisResponse
from api.analysis_provider import AnalysisValidation, OUTPUT_TOKENS
from api.evidence_models import ClaimAssessment, PromptMessage
from api.evidence_packet import prepare_evidence, verify_plan
from api.evidence_validation import targets, verify_response, verify_reviews
from api.models import ApiModel


class EvidenceProviderConfig(ApiModel):
    model: str = Field(min_length=1, max_length=200)
    prompt_version: str = Field(min_length=1, max_length=200)
    tokenizer_version: str = Field(min_length=1, max_length=200)
    review_version: str = Field(min_length=1, max_length=200)
    system_prompt: str = Field(min_length=1, max_length=16384, repr=False)
    output_tokens: int = Field(default=OUTPUT_TOKENS, ge=1, le=30000)


class EvidenceModelAdapter(Protocol):
    async def count_input_tokens(self, *, model: str, prompt: list[PromptMessage]) -> int:
        """Count all transmitted messages and model-specific template overhead."""
        ...

    async def generate(self, *, model: str, prompt: list[PromptMessage], max_output_tokens: int) -> AnalysisResponse:
        """Send exactly this prompt; report actual usage or null, never an estimate."""
        ...

    async def review_claims(self, *, prompt: list[PromptMessage], response: AnalysisResponse, claims: list[dict]) -> list[ClaimAssessment]:
        """AI-owned evaluated semantic review, not just citation presence.

        Cover every target and flag unsupported physical-cause assertions. This
        validation port must not initiate unbudgeted remote model calls.
        """
        ...


class EvidenceAnalysisProvider:
    def __init__(self, config: EvidenceProviderConfig, adapter: EvidenceModelAdapter):
        self.config, self.adapter = config.model_copy(deep=True), adapter
        self.output_tokens = config.output_tokens

    async def prepare(self, context, *, max_output_tokens):
        return await prepare_evidence(context, model=self.config.model, prompt_version=self.config.prompt_version,
            tokenizer_version=self.config.tokenizer_version, system_prompt=self.config.system_prompt,
            review_version=self.config.review_version,
            max_output_tokens=max_output_tokens,
            count_tokens=lambda prompt: self.adapter.count_input_tokens(model=self.config.model, prompt=prompt))

    async def generate(self, context, plan, *, max_output_tokens):
        verify_plan(context, plan, max_output_tokens)
        return await self.adapter.generate(model=plan.model, prompt=[v.model_copy(deep=True) for v in plan.prompt], max_output_tokens=max_output_tokens)

    async def validate(self, context, plan, response):
        verify_response(context, plan, response)
        raw = await self.adapter.review_claims(prompt=[v.model_copy(deep=True) for v in plan.prompt], response=response.model_copy(deep=True), claims=targets(response))
        reviews = [ClaimAssessment.model_validate(v.model_dump() if isinstance(v, ClaimAssessment) else v) for v in raw]
        verify_reviews(response, reviews)
        return AnalysisValidation.model_validate(dict(schema='passed', citations='passed', numbers='passed', claims='passed', reviews=reviews, review_version=plan.review_version))
