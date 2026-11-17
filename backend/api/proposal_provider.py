"""BE integration contract. AI owns the implementation, prompts and tokenizer.

No default provider, credentials, model selection or simulated production result.
One generate call consumes one DATA log-kind sample. Cancellation is required.
"""
from __future__ import annotations
from typing import Literal, Protocol

from pydantic import Field

from api.models import ApiModel
from parsing.sampling import LogSample
from parsing.profile_quality import sufficient

CONTEXT_TOKENS = 30_000
OUTPUT_TOKENS = 8_000
# -607: what one profile call sends, counted with our GPT-4o tokenizer. A private model's tokenizer can count more
# (a mentor's server: 23,900 for a 22,000 request), so leave room: 18,000 x 1.2 + 8,000 output stays within 30,000.
INPUT_TOKENS = 18_000
MAX_REPAIRS = 5
MAX_GENERATION_CALLS = 64


class ProposalProviderFailure(ValueError):
    """Typed provider failure without importing the optional AI implementation."""

    def __init__(self, code, *, http_status=None):
        self.code = code
        self.http_status = http_status
        super().__init__(code)


class InvalidProposalResponse(ValueError):
    """The model responded, but the candidate/usage was invalid (never a success)."""
    def __init__(self, message, *, stage='schema', issues=(), reason=None, summary=None, detail=None):
        super().__init__(message)
        self.stage = stage
        self.issues = list(issues)
        self.reason = reason
        self.summary = summary  # -604: counts of the last check (proposal_diagnostics.summary_details), never log text
        self.detail = detail  # -607: which part of a broken reply (proposal_diagnostics.ENVELOPE), a fixed code


class ProposalBudgetExceeded(ValueError):
    """A complete initial or repair request cannot fit the per-call budget."""


class ProposalInput(ApiModel):
    name: str
    version: int
    sample: LogSample = Field(repr=False)
    instructions: str = Field(repr=False)
    selected_pm: str | None = None
    pm_aliases: dict[str, str] = Field(default_factory=dict)
    target_date: str | None = Field(default=None, pattern=r'^\d{8}$')
    selected_file_kinds: dict[str, str] = Field(default_factory=dict)
    observed_submodules: list[str] = Field(default_factory=list)


class ProviderUsage(ApiModel):
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)


class ProposalAttempt(ApiModel):
    attempt: int = Field(ge=1, le=MAX_GENERATION_CALLS)
    phase: Literal['draft','settings','rules','final'] = 'draft'
    group_ids: list[str] = Field(default_factory=list,max_length=3)  # ai.toby.profile_staged_prompt.BATCH_GROUPS (-613)
    counted_input_tokens: int = Field(ge=0, le=CONTEXT_TOKENS-OUTPUT_TOKENS)
    usage: ProviderUsage | None = None
    outcome: Literal['schema_invalid', 'sample_invalid', 'valid']
    sample_total: int | None = Field(default=None, ge=0)
    sample_passed: int | None = Field(default=None, ge=0)


class FieldValidation(ApiModel):
    sample_rows: int = Field(ge=0)
    identifier_probes: int = Field(ge=0)
    passed_identifier_probes: int = Field(ge=0)
    review_required: dict[str, int] = Field(default_factory=dict)


def aggregate_usage(attempts):
    """Never present a partial sum of unreported tokens as a complete usage total."""
    values = {}
    for name in ('input_tokens', 'output_tokens'):
        parts = [getattr(item.usage, name, None) for item in attempts]
        values[name] = sum(parts) if parts and all(p is not None for p in parts) else None
    return ProviderUsage(**values)


class ProposalOutput(ApiModel):
    profile_json: str = Field(max_length=1024*1024, repr=False)
    model: str = Field(min_length=1, max_length=200)
    prompt_version: str = Field(min_length=1, max_length=200)
    reasons: list[str] = Field(max_length=20)
    usage: ProviderUsage | None = None
    attempts: list[ProposalAttempt] = Field(default_factory=list, max_length=MAX_GENERATION_CALLS)
    field_validation: FieldValidation | None = None
    # Internal provider contract; stored in generation metadata, not a success claim for every row.
    selection: dict = Field(default_factory=dict)


def accepted_output(output):
    if not output.attempts:
        return True  # Legacy provider; independent file/full-period validation still required.
    if output.attempts[-1].outcome == 'valid':
        return True
    choice = output.selection
    return (choice.get('reason') in {'no_improvement', 'repair_limit'}
            and type(choice.get('attempt')) is int
            and 1 <= choice['attempt'] <= len(output.attempts)
            and all(type(choice.get(key)) is int for key in ('total', 'passed'))
            and sufficient(choice['total'], choice['passed'])
            and output.field_validation is not None
            and output.field_validation.identifier_probes == output.field_validation.passed_identifier_probes)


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
