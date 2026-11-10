"""Writer-serialized admission, cancellation and terminal publication."""
import json
import hashlib
import secrets

from pydantic import ValidationError

from api.analysis_models import Analysis, AnalysisSummary, AnalysisUsage, validation_passed
from api.analysis_provider import AnalysisContext
from api.catalog_paging import digest
from api.errors import ApiError
from api.event_models import EventRecord
from api.event_repository import restore_event
from api.execution_repository import budget_exceeded
from api.incident_repository import REQUEST_ORDER
from api.job_repository import TERMINAL, job_row, now
from api.models import ErrorDetail
from api.evidence_repository import applied_baseline, execution_scope
from storage import encode_json

ACTIVE = ('queued', 'running')
MESSAGES = {
    'AI_AUTH_FAILED': 'AI 인증에 실패했습니다. 키와 접속 권한을 확인하세요.',
    'AI_MODEL_NOT_FOUND': 'AI 모델 또는 API 경로를 찾을 수 없습니다.',
    'AI_REQUEST_REJECTED': 'AI 서버가 요청 형식을 거부했습니다. 지원 API 옵션을 확인하세요.',
    'AI_RATE_LIMITED': 'AI 서버 요청 한도를 초과했습니다. 잠시 후 다시 요청하세요.',
    'AI_SERVER_ERROR': 'AI 서버 내부 오류가 반복됐습니다. 서버 상태를 확인하세요.',
    'AI_CONNECTION_FAILED': 'AI 서버에 연결하지 못했습니다. 주소와 네트워크를 확인하세요.',
    'AI_WORKER_FAILED': 'AI 작업 프로세스가 종료됐습니다. 실행 환경을 확인하세요.',
    'AI_TOKENIZER_FAILED': '토큰 계산기를 사용할 수 없습니다. 설치 파일과 토큰 캐시를 확인하세요.',
    'TOKEN_BUDGET_EXCEEDED': '요청의 입력과 예약 출력이 30000토큰을 초과했습니다.',
    'EVIDENCE_BUDGET_EXCEEDED': '필수 근거 또는 감사 기록이 허용 용량을 초과했습니다.',
    'EVIDENCE_TOO_LARGE': '사건 근거가 허용 용량을 초과했습니다.',
    'AI_STORAGE_FAILED': 'AI 결과를 저장하지 못했습니다. 디스크와 DB 상태를 확인하세요.',
    'AI_UNAVAILABLE': 'AI 제공자를 사용할 수 없습니다. 다시 요청하세요.',
    'AI_TIMEOUT': 'AI 분석 시간이 초과되었습니다. 다시 요청하세요.',
    'AI_RESPONSE_INVALID': 'AI 응답이 구조·근거 검증을 통과하지 못했습니다.',
    'AI_INPUT_INVALID': '로그의 필수 시각·소속 또는 사건 연결을 확인하지 못해 분석 입력을 만들 수 없습니다.',
    'SOURCE_CHANGED': '분석 근거가 변경되었습니다. 사건을 다시 조회하세요.',
    'PROCESS_INTERRUPTED': '앱 중단으로 AI 분석을 완료하지 못했습니다.',
    'APP_SHUTDOWN': '앱 종료로 AI 분석을 취소했습니다.',
    'USER_CANCELLED': '사용자 요청으로 취소했습니다.',
    'REVALIDATION_REQUIRED': '이전 검증 방식의 응답입니다. 새 AI 분석을 요청해 다시 검증하세요.',
}


def missing():
    raise ApiError(404, 'RESOURCE_NOT_FOUND', 'AI 요청 또는 사건을 찾을 수 없습니다.')


def duplicate(analysis_id):
    raise ApiError(409, 'ANALYSIS_IN_PROGRESS', '같은 목적의 AI 요청이 실행 중이거나 정리 중입니다.',
                   details=[ErrorDetail(field='analysis_id', reason=analysis_id)])


def public_error(value):
    if value is None:
        return None
    if value.startswith('AI_INPUT_INVALID: '):
        return 'AI_INPUT_INVALID: ' + MESSAGES['AI_INPUT_INVALID'] + ' ' + value[len('AI_INPUT_INVALID: '):2000]
    return value + ': ' + MESSAGES[value] if value in MESSAGES else 'AI 요청을 완료하지 못했습니다.'


def metadata_invalid():
    raise ApiError(500, 'ANALYSIS_METADATA_INVALID', '저장된 AI 요청 형식을 확인하세요.')


class AnalysisRepository:
    def __init__(self, database):
        self.database = database
        self.max_bytes = 1024 * 1024

    @staticmethod
    def incident(unit, job_id, incident_id):
        job_row(unit, job_id)
        row = unit.fetchone('SELECT execution_id,candidate_type,length(metrics_json) AS size FROM incident WHERE job_id=? AND incident_id=?', (job_id, incident_id))
        if row is None:
            missing()
        return row

    def context(self, unit, job_id, incident_id, purpose, maximum, *, defer_statistical=False):
        job = job_row(unit, job_id)
        config = json.loads(job['config_json'])
        row = self.incident(unit, job_id, incident_id)
        if job['status'] not in TERMINAL or json.loads(job['config_json']).get('mode') != 'full':
            raise ApiError(409, 'JOB_NOT_READY', '종료된 full 분석 작업의 사건만 AI에 요청할 수 있습니다.')
        if row['size'] > self.max_bytes:
            self.too_large()
        size = unit.fetchone('''SELECT count(*) AS count,count(DISTINCT e.event_id) AS lines,
            coalesce(sum(length(e.message)+length(e.args_json)+length(e.params_json)+length(e.attrs_json)),0) AS size
            FROM incident_evidence v JOIN parsed_event e ON e.job_id=v.job_id AND e.event_id=v.event_id
            WHERE v.job_id=? AND v.incident_id=?''', (job_id, incident_id))
        if not size['count']:
            raise ApiError(409, 'INCIDENT_EVIDENCE_REQUIRED', '실제 사건 근거가 있는 후보만 AI에 요청할 수 있습니다.')
        metrics = unit.scalar('SELECT metrics_json FROM incident WHERE job_id=? AND incident_id=?', (job_id, incident_id))
        large_statistical = (defer_statistical and json.loads(metrics).get('rule_id') in
            ('duration_deviation', 'parameter_out_of_range') and (size['count'] > 128 or size['size'] > self.max_bytes))
        if not large_statistical and (size['count'] > 1000 or size['size'] > self.max_bytes):
            self.too_large()
        evidence_sql = '''SELECT e.*,f.source_root,f.source_file,f.log_type,j.profile_version,v.role
            FROM incident_evidence v JOIN parsed_event e ON e.job_id=v.job_id AND e.event_id=v.event_id
            JOIN log_file f ON f.job_id=e.job_id AND f.file_id=e.file_id JOIN analysis_job j ON j.job_id=e.job_id
            WHERE v.job_id=? AND v.incident_id=? ORDER BY e.event_id,v.role'''
        deferred = None
        if large_statistical:
            # Hash every row in bounded pages: omitted snapshot rows still take
            # part in SOURCE_CHANGED validation. This is not LLM raw coverage.
            fingerprint = hashlib.sha256()
            rows = []
            for offset in range(0, size['count'], 128):
                page = unit.fetchall(evidence_sql+' LIMIT 128 OFFSET ?', (job_id, incident_id, offset))
                fingerprint.update(encode_json(page).encode('utf-8'))
                if not rows:
                    rows = page
            deferred = dict(total_rows=size['count'], snapshot_rows=len(rows),
                source_fingerprint=fingerprint.hexdigest(), retrieval='toby_database')
        else:
            rows = unit.fetchall(evidence_sql, (job_id, incident_id))
        execution, process = execution_scope(unit, job_id, row['execution_id'])
        comparison_scope_basis = None
        if process is None and config.get('baselines'):
            from api.toby_comparison_scope import comparison_process
            process = comparison_process(unit, job_id, incident_id)
            if process is not None:
                comparison_scope_basis = 'unique_pm_process_interval'
        baseline = applied_baseline(unit, job, config, process)
        try:
            context = AnalysisContext(job_id=job_id, incident_id=incident_id, execution_id=row['execution_id'],
                purpose=purpose, candidate_type=row['candidate_type'], metrics=json.loads(metrics),
                profile_version=job['profile_version'], rules_version=config['policy']['rules_version'],
                max_evidence_lines=maximum, execution=execution, process=process, baseline=baseline,
                comparison_scope_basis=comparison_scope_basis,
                deferred_evidence=deferred,
                evidence=[dict(role=r['role'], record=EventRecord(job_id=job_id, file_id=r['file_id'],
                    execution_id=r['execution_id'], event=restore_event(r))) for r in rows])
        except (ValueError, TypeError, KeyError):
            metadata_invalid()
        if len(context.model_dump_json().encode('utf-8')) > self.max_bytes:
            self.too_large()
        return context

    @staticmethod
    def too_large():
        raise ApiError(413, 'EVIDENCE_TOO_LARGE', '사건 근거가 요청 한도를 초과했습니다. 근거 범위를 확인하세요.')

    @staticmethod
    def available(unit, job_id, incident_id, purpose):
        value = unit.scalar("SELECT analysis_id FROM ai_analysis WHERE job_id=? AND incident_id=? AND purpose=? AND status IN ('queued','running') LIMIT 1", (job_id, incident_id, purpose))
        if value is not None:
            duplicate(value)

    def insert(self, unit, context, plan, maximum):
        current = self.context(unit, context.job_id, context.incident_id, context.purpose, maximum,
                               defer_statistical=context.deferred_evidence is not None)
        if digest(current.model_dump()) != digest(context.model_dump()):
            raise ApiError(409, 'SOURCE_CHANGED', MESSAGES['SOURCE_CHANGED'])
        self.available(unit, context.job_id, context.incident_id, context.purpose)
        analysis_id = secrets.token_hex(16)
        saved = dict(context=context.model_dump(mode='json'), **plan.model_dump(mode='json'), max_output_tokens=plan.output_tokens,
                     context_signature=digest(context.model_dump()), _lifecycle={'cancel_requested': False})
        if len(encode_json(saved).encode('utf-8')) > 4*1024*1024:
            self.too_large()
        unit.execute("INSERT INTO ai_analysis(job_id,analysis_id,incident_id,purpose,status,input_json,requested_at) VALUES (?,?,?,?,'queued',?,?)",
            (context.job_id, analysis_id, context.incident_id, context.purpose, encode_json(saved), now()))
        return self.get_unit(unit, context.job_id, analysis_id)

    def get_unit(self, unit, job_id, analysis_id):
        # Never materialize the private input or a failed diagnostic response.
        row = unit.fetchone('''SELECT job_id,analysis_id,incident_id,purpose,status,error_message,requested_at,finished_at,
            json_extract(input_json,'$.model') AS model,json_extract(input_json,'$.prompt_version') AS prompt_version,
            CASE WHEN status='completed' THEN length(response_json) ELSE 0 END AS size,
            json_extract(validation_json,'$.schema') AS schema_result,json_extract(validation_json,'$.citations') AS citations,
            json_extract(validation_json,'$.numbers') AS numbers,json_extract(validation_json,'$.claims') AS claims,
            json_extract(validation_json,'$.evidence_version') AS evidence_version,json_extract(validation_json,'$.conflict_count') AS conflict_count,
            json_extract(validation_json,'$.checked_at') AS checked_at
            ,json_extract(validation_json,'$.roles') AS roles,json_extract(validation_json,'$.sources') AS sources
            FROM ai_analysis WHERE job_id=? AND analysis_id=?''', (job_id, analysis_id))
        if row is None:
            missing()
        if (row.pop('size') or 0) > self.max_bytes:
            budget_exceeded()
        response = None
        validation = {k: row.pop(field) for k, field in (('schema', 'schema_result'), ('citations', 'citations'), ('numbers', 'numbers'),
            ('claims', 'claims'), ('evidence_version', 'evidence_version'), ('conflict_count', 'conflict_count'), ('checked_at', 'checked_at'))}
        validation = {k: v for k, v in validation.items() if v is not None}
        validation.update({key: row.pop(key) for key in ('roles', 'sources') if row.get(key) is not None})
        row.pop('roles', None); row.pop('sources', None)
        if row['status'] == 'completed' and not validation_passed(validation):
            row.update(status='failed', error_message='REVALIDATION_REQUIRED')
        if row['status'] == 'completed':
            response = json.loads(unit.scalar('SELECT response_json FROM ai_analysis WHERE job_id=? AND analysis_id=?', (job_id, analysis_id)))
        row['error_message'] = public_error(row['error_message'])
        try:
            return Analysis(**row, response=response, validation=validation)
        except ValidationError:
            metadata_invalid()

    def history(self, unit, job_id, incident_id, maximum):
        self.incident(unit, job_id, incident_id)
        rows = unit.fetchall(f'''SELECT a.job_id,a.analysis_id,a.incident_id,a.purpose,a.status,a.error_message,a.requested_at,a.finished_at,
            json_extract(a.validation_json,'$.schema') AS schema_result,json_extract(a.validation_json,'$.citations') AS citations,
            json_extract(a.validation_json,'$.numbers') AS numbers,json_extract(a.validation_json,'$.claims') AS claims,
            json_extract(a.validation_json,'$.evidence_version') AS evidence_version,
            json_extract(a.validation_json,'$.roles') AS roles,json_extract(a.validation_json,'$.sources') AS sources,
            json_extract(a.response_json,'$.usage.input_tokens') AS input_tokens,
            json_extract(a.response_json,'$.usage.output_tokens') AS output_tokens
            FROM ai_analysis a WHERE a.job_id=? AND a.incident_id=? ORDER BY {REQUEST_ORDER} LIMIT ?''',
            (job_id, incident_id, maximum + 1))
        if len(rows) > maximum:
            budget_exceeded()
        result = []
        for row in rows:
            validation = [row.pop(k) for k in ('schema_result', 'citations', 'numbers', 'claims')]
            version = row.pop('evidence_version')
            roles, sources = row.pop('roles'), row.pop('sources')
            passed = (validation == ['passed']*4 and version == 'evidence-v1') or (
                version == 'toby-v1' and validation[:2] == ['passed']*2 and roles == sources == 'passed')
            if row['status'] == 'completed' and not passed:
                row.update(status='failed', error_message='REVALIDATION_REQUIRED')
            row['error_message'] = public_error(row['error_message'])
            try:
                usage = AnalysisUsage(input_tokens=row.pop('input_tokens'), output_tokens=row.pop('output_tokens'))
                result.append(AnalysisSummary(**row, usage=usage))
            except ValidationError:
                metadata_invalid()
        return result

    async def start(self, job_id, analysis_id):
        def save(unit):
            row = unit.fetchone('SELECT status,input_json FROM ai_analysis WHERE job_id=? AND analysis_id=?', (job_id, analysis_id))
            if row['status'] not in ACTIVE or json.loads(row['input_json']).get('_lifecycle', {}).get('cancel_requested'):
                return False
            unit.execute("UPDATE ai_analysis SET status='running' WHERE job_id=? AND analysis_id=?", (job_id, analysis_id))
            return True
        return await self.database.awrite(save)

    async def attach_toby_audit(self, job_id, analysis_id, result):
        def save(unit):
            row = unit.fetchone('SELECT input_json FROM ai_analysis WHERE job_id=? AND analysis_id=?', (job_id, analysis_id))
            saved = json.loads(row['input_json'])
            saved['toby_private_result'] = result
            value = encode_json(saved)
            if len(value.encode('utf-8')) > 16*1024*1024:
                self.too_large()
            unit.execute('UPDATE ai_analysis SET input_json=? WHERE job_id=? AND analysis_id=?', (value, job_id, analysis_id))
        await self.database.awrite(save)

    async def cancel(self, job_id, analysis_id):
        def save(unit):
            value = self.get_unit(unit, job_id, analysis_id)
            if value.status not in ACTIVE:
                return value, 200
            saved = json.loads(unit.scalar('SELECT input_json FROM ai_analysis WHERE job_id=? AND analysis_id=?', (job_id, analysis_id)))
            saved.setdefault('_lifecycle', {})['cancel_requested'] = True
            unit.execute('UPDATE ai_analysis SET input_json=? WHERE job_id=? AND analysis_id=?', (encode_json(saved), job_id, analysis_id))
            return value, 202
        return await self.database.awrite(save)

    async def finish(self, context, analysis_id, status, *, code=None, response=None, validation=None):
        def save(unit):
            row = unit.fetchone('SELECT status,input_json FROM ai_analysis WHERE job_id=? AND analysis_id=?', (context.job_id, analysis_id))
            if row['status'] not in ACTIVE:
                return
            selected, error = status, code
            saved = json.loads(row['input_json'])
            if saved.get('_lifecycle', {}).get('cancel_requested'):
                selected, error = 'cancelled', 'USER_CANCELLED'
            elif status == 'completed':
                try:
                    current = self.context(unit, context.job_id, context.incident_id, context.purpose, context.max_evidence_lines,
                                           defer_statistical=context.deferred_evidence is not None)
                    unchanged = digest(current.model_dump()) == saved['context_signature']
                except ApiError:
                    # Admission already validated this context. A source that
                    # became invalid while the model ran is a changed source.
                    unchanged = False
                if not unchanged:
                    selected, error = 'failed', 'SOURCE_CHANGED'
            report = dict(validation or {'schema': 'not_checked', 'citations': 'not_checked'})
            if error == 'SOURCE_CHANGED':
                report['citations'] = 'failed'
            report['checked_at'] = now()
            report['evidence_version'] = saved.get('context_version', 'evidence-v1')
            report['evidence_fingerprint'] = saved.get('fingerprint')
            unit.execute('UPDATE ai_analysis SET status=?,response_json=?,validation_json=?,error_message=?,finished_at=? WHERE job_id=? AND analysis_id=?',
                (selected, encode_json(response.model_dump(mode='json')) if response is not None else None,
                 encode_json(report), error, now(), context.job_id, analysis_id))
        await self.database.awrite(save)
