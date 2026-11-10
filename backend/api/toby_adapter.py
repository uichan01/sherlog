"""Storage-level Toby entry point using BE's authoritative incident context.

This module deliberately does not masquerade as the evidence-v1 provider:
Toby discovers additional raw events over several LLM requests, while that
provider's immutable plan and citation validator cover only its first packet.
"""
from __future__ import annotations

from ai.toby.backend_bridge import analyze_stored_incident

from api.analysis_repository import AnalysisRepository


class TobyStorageAdapter:
    def __init__(self, database):
        self.database = database
        self.repository = AnalysisRepository(database)

    def analyze(self, job_id: str, incident_id: str, *, base_url: str | None = None,
                model: str | None = None, dry_run: bool = False, rounds: int = 10,
                count_tokens=None, run_analysis=None) -> dict:
        # BE owns job readiness, incident identity and applied baseline policy.
        with self.database.reader() as unit:
            context = self.repository.context(unit, job_id, incident_id, "explanation", 1000, defer_statistical=True)
            # -372: every included sample analysis deleted -> no raw normal corpus is left for Toby to rebuild
            baseline_id = context.baseline.baseline_id if context.baseline else None
            approved_baseline = context.baseline.model_dump(mode='json') if context.baseline else None
        return analyze_stored_incident(self.database, job_id, incident_id,
                                       baseline_id=baseline_id, base_url=base_url,
                                       model=model, dry_run=dry_run, rounds=rounds,
                                       count_tokens=count_tokens, run_analysis=run_analysis,
                                       approved_baseline=approved_baseline,
                                       comparison_process_id=(context.process.execution_id
                                           if context.comparison_scope_basis and context.process else None))
