"""Append user judgments without changing frozen code evidence or AI originals."""
import json

from pydantic import ValidationError

from api.errors import ApiError
from api.analysis_models import validation_passed
from api.incident_models import Feedback
from api.incident_repository import invalid_incident
from api.job_repository import TERMINAL, job_row, now
from storage import StorageError, encode_json


class FeedbackService:
    def __init__(self, database, incidents):
        self.database, self.incidents = database, incidents
        self.max_entries = 1000

    def _analysis(self, unit, job_id, incident_id, body):
        if body.analysis_id is None:
            return None
        row = unit.fetchone('''SELECT status,purpose,
            json_extract(response_json,'$.classification') AS classification,
            json_extract(validation_json,'$.schema') AS schema_result,
            json_extract(validation_json,'$.citations') AS citations,
            json_extract(validation_json,'$.numbers') AS numbers,
            json_extract(validation_json,'$.claims') AS claims,
            json_extract(validation_json,'$.evidence_version') AS evidence_version,
            json_extract(validation_json,'$.roles') AS roles,
            json_extract(validation_json,'$.sources') AS sources
            FROM ai_analysis WHERE job_id=? AND incident_id=? AND analysis_id=?''',
            (job_id, incident_id, body.analysis_id))
        if (row is None or row['status'] != 'completed' or not validation_passed({
                'schema': row['schema_result'], **{key: row[key] for key in
                    ('citations', 'numbers', 'claims', 'evidence_version', 'roles', 'sources')}})):
            raise ApiError(409, 'FEEDBACK_ANALYSIS_INVALID', '같은 사건의 검증 완료 AI 요청을 선택하세요.')
        if body.action == 'classification_override' and (row['purpose'] not in ('selection', 'selection_and_explanation')
                or row['classification'] not in ('core_error', 'anomaly', 'related_alarm', 'reference_alarm')):
            raise ApiError(409, 'FEEDBACK_ANALYSIS_INVALID', '검증 완료된 AI 선별 결과의 분류만 수정할 수 있습니다.')
        return row['classification']

    def _validate_snapshot(self, unit, job_id, incident_id):
        # Validate the very same public detail, including its full UTF-8 budget,
        # before commit. A new note cannot make the incident unreadable.
        self.incidents.detail_unit(unit, job_id, incident_id)

    def append(self, job_id, incident_id, body):
        def save(unit):
            with unit.query_budget(self.incidents.budget.query_seconds):
                if job_row(unit, job_id)['status'] not in TERMINAL:
                    raise ApiError(409, 'JOB_ACTIVE', '사용자 판단은 종료된 작업에 남길 수 있습니다.')
                row = unit.fetchone('SELECT feedback_json,length(feedback_json) AS size FROM incident WHERE job_id=? AND incident_id=?', (job_id, incident_id))
                if row is None:
                    raise ApiError(404, 'RESOURCE_NOT_FOUND', '사건을 찾을 수 없습니다.')
                if row['size'] > self.incidents.budget.max_response_bytes:
                    raise ApiError(409, 'FEEDBACK_LIMIT_REACHED', '사건의 판단 기록이 보관 한도에 도달했습니다.')
                original_classification = self._analysis(unit, job_id, incident_id, body)
                try:
                    history = json.loads(row['feedback_json'])
                    if not isinstance(history, list):
                        invalid_incident()
                    saved = [Feedback.model_validate(item) for item in history]
                except (ValidationError, ValueError, TypeError):
                    invalid_incident()
                # Without a client request ID, deduplicate only consecutive
                # identical normalized judgments. Never remove older history.
                if saved:
                    last = saved[-1]
                    expected_after = body.classification if body.action == 'classification_override' else None
                    if (last.action, last.note, last.analysis_id, last.after) == (body.action, body.note, body.analysis_id, expected_after):
                        self._validate_snapshot(unit, job_id, incident_id)
                        return last, len(saved) - 1
                if len(saved) >= self.max_entries:
                    raise ApiError(409, 'FEEDBACK_LIMIT_REACHED', '사건의 판단 기록이 보관 한도에 도달했습니다.')
                before = after = None
                if body.action == 'classification_override':
                    before = original_classification
                    previous = next((item for item in reversed(saved) if item.action == 'classification_override'
                                     and item.analysis_id == body.analysis_id), None)
                    if previous is not None:
                        if previous.after is None:
                            invalid_incident()
                        before = previous.after
                    after = body.classification
                result = Feedback(action=body.action, note=body.note, analysis_id=body.analysis_id,
                                  before=before, after=after, created_at=now())
                history.append(result.model_dump(mode='json'))
                unit.execute('UPDATE incident SET feedback_json=? WHERE job_id=? AND incident_id=?',
                             (encode_json(history), job_id, incident_id))
                self._validate_snapshot(unit, job_id, incident_id)
                return result, len(saved)
        try:
            return self.database.write(save)
        except StorageError as error:
            if error.code == 'DB_QUERY_TIMEOUT':
                from api.execution_repository import budget_exceeded
                budget_exceeded()
            raise
