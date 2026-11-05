"""Own the result DB for the app lifespan; Repository work uses its writer."""
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import AsyncContextManager, Callable, Protocol

from fastapi import Request

from api.errors import ApiError
from api.config import LocalConfig
from storage import Database, DatabaseSettings, StorageError
from api.settings_service import SettingsService
from api.catalog_service import CatalogService
from api.profile_service import ProfileService
from api.proposal_service import ProposalService
from api.job_service import JobService
from api.event_service import EventService
from api.execution_service import ExecutionService
from api.timeline_service import TimelineService
from api.incident_service import IncidentService
from api.analysis_service import AnalysisService
from api.history_service import HistoryService
from api.feedback_service import FeedbackService
from api.baseline_service import BaselineService
from api.dictionary_service import ErrorDictionaryService


class Runtime(Protocol):
    def is_ready(self) -> bool: ...


@dataclass
class PlatformRuntime:
    ready: bool = False

    def is_ready(self) -> bool:
        return self.ready


@asynccontextmanager
async def open_runtime(config: LocalConfig, *, proposal_provider=None, job_executor=None, analysis_provider=None):
    if config.result_directory is None:
        raise StorageError('DB_PATH_NOT_LOCAL')
    with Database(DatabaseSettings(config.result_directory, config.sqlite_synchronous)) as database:
        settings = SettingsService(database)
        settings.initialize()
        catalog = CatalogService(settings, database)
        profiles = ProfileService(database,settings,catalog)
        if config.default_profile:
            profiles.initialize()
        proposals = ProposalService(profiles,proposal_provider)
        jobs = JobService(database,settings,catalog,job_executor)
        jobs.initialize()
        events = EventService(database)
        executions = ExecutionService(database)
        timeline = TimelineService(database)
        incidents = IncidentService(database)
        feedback = FeedbackService(database, incidents)
        baselines = BaselineService(database, settings)
        dictionaries = ErrorDictionaryService(database)
        analyses = AnalysisService(database, settings, analysis_provider)
        def invalidate(job_id):
            jobs.invalidate(job_id)
            executions.invalidate(job_id)
            timeline.overviews.invalidate(job_id)
        history = HistoryService(database, settings, invalidate=invalidate,
            ai_busy=lambda job_id: any(key[0] == job_id for key in analyses.owned.copy()),
            job_busy=lambda job_id: job_id in jobs.tasks.copy())
        settings.on_retention_change = history.notify
        jobs.on_terminal = history.notify
        history.start()
        try:
            yield DatabaseRuntime(database, settings, catalog, profiles, proposals, jobs, events, executions, timeline, incidents, analyses, history, feedback, baselines, dictionaries)
        finally:
            await history.close()
            baselines.close()
            dictionaries.close()
            await analyses.close()
            incidents.close()
            timeline.close()
            executions.close()
            await events.close()
            await jobs.close()
            await proposals.close()
            await profiles.close()
            await catalog.close()


@dataclass
class DatabaseRuntime:
    database: Database
    settings: SettingsService
    catalog: CatalogService
    profiles: ProfileService
    proposals: ProposalService
    jobs: JobService
    events: EventService
    executions: ExecutionService
    timeline: TimelineService
    incidents: IncidentService
    analyses: AnalysisService
    history: HistoryService
    feedback: FeedbackService
    baselines: BaselineService
    dictionaries: ErrorDictionaryService

    def is_ready(self) -> bool:
        return self.database.is_ready()


RuntimeFactory = Callable[[], AsyncContextManager[Runtime]]


def get_runtime(request: Request) -> Runtime:
    runtime = request.app.state.runtime
    if runtime is None:
        raise ApiError(503, 'NOT_READY', '백엔드가 준비되지 않았습니다.', retryable=True)
    return runtime
