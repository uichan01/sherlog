"""Internal retrieval, selected-input and exact prompt snapshots. Never public DTOs."""
from typing import Literal

from pydantic import Field

from api.analysis_models import Citation, EvidenceRef, Purpose
from api.execution_models import Execution
from api.incident_models import CandidateType, Evidence
from api.job_models import NonEmpty
from api.models import ApiModel


class BaselineStatistic(ApiModel):
    key: NonEmpty
    occurrence: int = Field(ge=1)
    kind: Literal['duration', 'parameter']
    unit: str
    sample_count: int = Field(ge=1)
    mean: float = Field(allow_inf_nan=False)
    stddev: float = Field(ge=0, allow_inf_nan=False)
    min: float = Field(allow_inf_nan=False)
    max: float = Field(allow_inf_nan=False)
    lower: float = Field(allow_inf_nan=False)
    upper: float = Field(allow_inf_nan=False)
    # A duration item has two real boundary citations for each of 200 samples. Empty once every
    # sample analysis it cites was deleted (-372 deleted_sample_jobs).
    sample_refs: list[Citation] = Field(max_length=400)
    range: dict


class SampleRef(ApiModel):
    job_id: NonEmpty
    execution_id: NonEmpty


class BaselineEvidence(ApiModel):
    baseline_id: NonEmpty
    version: int = Field(ge=1)
    profile_version: NonEmpty
    module_id: NonEmpty
    recipe: NonEmpty
    process_type: Literal['PROC', 'POST']
    rules_version: NonEmpty
    items: list[BaselineStatistic] = Field(min_length=1, max_length=200)
    included_samples: list[SampleRef] = Field(max_length=200)  # empty: every included sample analysis was deleted
    deleted_sample_jobs: list[NonEmpty]  # -372: sample analyses deleted with the baseline kept (no raw lines left)
    evidence: list[Evidence] = Field(max_length=1000, repr=False)
    source_fingerprint: NonEmpty


class AnalysisContext(ApiModel):
    job_id: NonEmpty
    incident_id: NonEmpty
    execution_id: NonEmpty | None
    purpose: Purpose
    candidate_type: CandidateType
    metrics: dict = Field(repr=False)
    evidence: list[Evidence] = Field(min_length=1, max_length=1000, repr=False)
    profile_version: NonEmpty
    rules_version: NonEmpty
    max_evidence_lines: int = Field(ge=1, le=1000)
    execution: Execution | None
    process: Execution | None
    baseline: BaselineEvidence | None
    # Private admission snapshot only. Toby retrieves the full evidence from DB.
    deferred_evidence: dict | None = None
    comparison_scope_basis: Literal['unique_pm_process_interval'] | None = None


class ExcludedRef(EvidenceRef):
    reason: Literal['token_budget']


class EvidencePacket(ApiModel):
    context_fingerprint: NonEmpty
    retrieved: list[EvidenceRef]
    included_raw: list[Evidence] = Field(repr=False)
    included_summary: list[EvidenceRef]
    excluded: list[ExcludedRef]
    visible_event_ids: list[EvidenceRef]


class PromptMessage(ApiModel):
    role: Literal['system', 'user']
    content: str = Field(min_length=1, max_length=1024*1024, repr=False)


class AnalysisPlan(ApiModel):
    model: str = Field(min_length=1, max_length=200)
    prompt_version: str = Field(min_length=1, max_length=200)
    tokenizer_version: str = Field(min_length=1, max_length=200)
    review_version: str = Field(min_length=1, max_length=200)
    context_version: Literal['evidence-v1']
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=1, le=30000)
    packet: EvidencePacket = Field(repr=False)
    prompt: list[PromptMessage] = Field(min_length=2, max_length=2, repr=False)
    fingerprint: NonEmpty


class ClaimAssessment(ApiModel):
    section: Literal['observed_facts', 'suspected_points', 'selection_reason', 'limitations', 'next_checks']
    index: int = Field(ge=0)
    verdict: Literal['supported', 'unsupported', 'requires_review']
    physical_cause_assertion: bool
