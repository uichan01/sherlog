"""BE integration contract. AI owns the implementation, prompts and tokenizer.

No default provider, credentials, model selection or simulated production result.
One generate call consumes one DATA log-kind sample. Cancellation is required.
"""
from typing import Protocol

from pydantic import Field

from api.models import ApiModel
from parsing.sampling import LogSample

CONTEXT_TOKENS = 30_000
OUTPUT_TOKENS = 8_000


class InvalidProposalResponse(ValueError):
    """The model responded, but the candidate/usage was invalid (never a success)."""


class ProposalInput(ApiModel):
    name: str
    version: int
    sample: LogSample = Field(repr=False)
    instructions: str = Field(repr=False)


class ProviderUsage(ApiModel):
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)


class ProposalOutput(ApiModel):
    profile_json: str = Field(max_length=1024*1024, repr=False)
    model: str = Field(min_length=1, max_length=200)
    prompt_version: str = Field(min_length=1, max_length=200)
    reasons: list[str] = Field(max_length=20)
    usage: ProviderUsage | None = None


class ProposalProvider(Protocol):
    async def count_input_tokens(self, request: ProposalInput) -> int:
        """Exact tokenizer count of the complete prompt/schema/request wire input."""
        ...

    async def generate(self, request: ProposalInput, *, max_output_tokens: int) -> ProposalOutput:
        """Return one matching draft/llm ParsingProfile with exactly this log kind.

        Honor cancellation, max_output_tokens and the counted input. Usage must
        be actual provider-reported values; unavailable values remain None.
        """
        ...
