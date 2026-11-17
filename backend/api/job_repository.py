"""Job state and batch boundaries share the existing single writer transaction."""
import asyncio
from datetime import datetime, timezone
import json
import math
from pathlib import PurePosixPath
import secrets

from api.errors import ApiError
from api.job_models import JobFile, JobProgress
from api.models import ErrorDetail
from api.profile_repository import load_profile, row_for
from parsing import debug_log
from storage import encode_json

ACTIVE = ('queued','parsing','analyzing')
TERMINAL = ('completed','failed','cancelled')
# Queued + running jobs. JobService owns execution slots; remaining jobs wait in admission order.
MAX_ACTIVE = 10  # ponytail: fixed cap, revisit with the -89 target-PC measurements
# UTC strings may omit fractions or use 1..6 digits. Compare at exact microsecond
# precision without changing the stored/output spelling or using floating point.
CREATED_KEY = "substr(created_at,1,19)||substr((CASE WHEN substr(created_at,20,1)='.' THEN substr(created_at,21,length(created_at)-21) ELSE '' END)||'000000',1,6)"


def now():
    return datetime.now(timezone.utc).isoformat().replace('+00:00','Z')


class JobCancelled(Exception):
    pass


def job_row(unit, job_id):
    row = unit.fetchone('SELECT * FROM analysis_job WHERE job_id=?',(job_id,))
    if row is None:
        raise ApiError(404,'RESOURCE_NOT_FOUND','작업을 찾을 수 없습니다.')
    return row


def diagnostics(row):
    return json.loads(row['error_json']) if row['error_json'] else {}


def add_issue(row, code, message):
    value = diagnostics(row)
    value.setdefault('issues',[]).append({'stage':row['stage'] or 'queued','source_root':None,'code':code,'message':message})
    return value


def file_record(row):
    saved = json.loads(row['parse_stats_json'])
    stats = saved.get('stats')
    if stats is not None:
        stats = {**stats,'source_root':row['source_root'],'source_file':row['source_file']}
    return JobFile(**{key:row[key] for key in ('file_id','source_root','source_file','log_type','size_bytes','mtime','read_offset','line_count')},
                   state=saved.get('state','pending'),stats=stats,error=saved.get('error'))


class JobRepository:
    def __init__(self, database):
        self.database = database

    def capacity(self, unit, module_id, target_date, mode):
        rows = unit.fetchall("SELECT job_id,module_id,target_date,json_extract(config_json,'$.mode') AS mode "
                             "FROM analysis_job WHERE status IN ('queued','parsing','analyzing')")
        same = next((row for row in rows if (row['module_id'],row['target_date'],row['mode'])==(module_id,target_date,mode)),None)
        if same:
            raise ApiError(409,'JOB_IN_PROGRESS','같은 모듈·날짜·모드의 작업이 대기 중이거나 진행 중입니다.',
                           details=[ErrorDetail(field='job_id',reason=same['job_id'])])
        if len(rows) >= MAX_ACTIVE:
            raise ApiError(503,'BUSY',f'분석 대기열이 가득 찼습니다(최대 {MAX_ACTIVE}개).',retryable=True)

    def next_queued(self, *, excluding=()):
        reserved=tuple(excluding)
        pending=' AND job_id NOT IN ('+','.join('?' for _ in reserved)+')' if reserved else ''
        with self.database.reader() as unit:
            return unit.scalar(f"SELECT job_id FROM analysis_job WHERE status='queued'{pending} ORDER BY {CREATED_KEY},job_id LIMIT 1",reserved)

    def insert(self, unit, body, module_id, config, issues, stage='awaiting_executor'):
        self.capacity(unit,module_id,body.target_date,body.mode)
        profile = load_profile(row_for(unit,body.profile_version))
        if profile.status != 'approved':
            raise ApiError(409,'PROFILE_NOT_APPROVED','승인된 프로파일을 선택하세요.')
        for choice in body.baselines:
            if choice.baseline_id is None:
                continue
            baseline = unit.fetchone('SELECT module_id,profile_version,recipe,process_type FROM normal_baseline WHERE baseline_id=?',(choice.baseline_id,))
            if baseline is None or tuple(baseline[k] for k in ('module_id','profile_version','recipe','process_type')) != (module_id,body.profile_version,choice.recipe,choice.process_type):
                raise ApiError(409,'BASELINE_SCOPE_MISMATCH','정상 기준의 모듈·프로파일·레시피·공정 종류를 확인하세요.')
        # -512: 작업 ID는 이벤트·실행·연결 행과 그 색인마다 반복된다(실제 규모 하루 약 1,150만 번). 32자면 그것만 약 370MB다.
        # 무작위 64비트(16자)로도 한 PC의 작업 이력에서 겹칠 일이 없고, 겹치면 기본 키가 막아 작업 접수가 실패한다(조용히 섞이지 않는다)
        job_id = secrets.token_hex(8)
        unit.execute('INSERT INTO analysis_job(job_id,profile_version,module_id,target_date,status,stage,config_json,error_json,created_at) VALUES (?,?,?,?,?,?,?,?,?)',
                     (job_id,body.profile_version,module_id,body.target_date,'queued',stage,encode_json(config),
                      encode_json({'issues':issues}) if issues else None,now()))
        return job_id

    def get(self, job_id):
        with self.database.reader() as unit:
            row = job_row(unit,job_id)
            # No raw files, events, executions, incidents or AI in this query.
            counts = unit.fetchone("""SELECT count(*) AS total,
                coalesce(sum(CASE WHEN coalesce(json_extract(parse_stats_json,'$.state'),'pending') <> 'pending'
                                  THEN 1 ELSE 0 END),0) AS done,
                coalesce(sum(line_count),0) AS lines,
                max(CASE json_extract(parse_stats_json,'$.state')
                    WHEN 'failed' THEN 1
                    WHEN 'parsed' THEN read_offset<size_bytes
                        OR coalesce(json_extract(parse_stats_json,'$.stats.partial'),0)>0
                        OR coalesce(json_extract(parse_stats_json,'$.stats.unparsed'),0)>0
                    ELSE 0 END) AS has_file_issues
                FROM log_file WHERE job_id=?""", (job_id,))
        config = json.loads(row['config_json'])
        known = bool(config.get('_lifecycle',{}).get('catalog_complete'))
        observed = known or counts['total']>0
        return JobProgress(**{key:row[key] for key in ('job_id','profile_version','module_id','target_date','status','stage','progress','created_at','started_at','finished_at')},
            equipment_id=config['equipment_id'],pm=config['pm'],mode=config['mode'],files_total=counts['total'] if known else None,
            files_done=counts['done'] if observed else None,lines_read=counts['lines'] if observed else None,
            has_issues=bool(diagnostics(row).get('issues') or counts['has_file_issues']))

    def files(self, job_id):
        with self.database.reader() as unit:
            job_row(unit,job_id)
            rows = unit.fetchall('SELECT * FROM log_file WHERE job_id=? ORDER BY source_root COLLATE BINARY,source_file COLLATE BINARY,file_id',(job_id,))
        return [file_record(row).model_dump(mode='json') for row in rows]

    def _finish(self, unit, row, status, code=None, message=None):
        error = add_issue(row,code,message) if code else diagnostics(row)
        error.pop('cancel_requested',None)
        debug_log.event('job_finish', status=status, stage=row['stage'], code=code,
                        issues=[debug_log.code(issue.get('code')) for issue in error.get('issues',[])])
        unit.execute('UPDATE analysis_job SET status=?,progress=?,finished_at=?,error_json=? WHERE job_id=?',
            (status,100 if status=='completed' else row['progress'],now(),encode_json(error) if error else None,row['job_id']))
        if status in ('failed','cancelled'):
            unit.execute("UPDATE log_file SET parse_stats_json=json_set(parse_stats_json,'$.state',?,'$.error',?) WHERE job_id=? AND coalesce(json_extract(parse_stats_json,'$.state'),'pending')='pending'",
                         (status,code or status.upper(),row['job_id']))

    def writable(self, unit, job_id):
        row = job_row(unit,job_id)
        if row['status']=='cancelled':
            return None
        if row['status'] in TERMINAL:
            raise ApiError(409,'JOB_TERMINAL','종료된 작업은 변경할 수 없습니다.')
        if diagnostics(row).get('cancel_requested'):
            self._finish(unit,row,'cancelled','USER_CANCELLED','사용자 요청으로 취소했습니다.')
            return None
        return row

    async def batch(self, job_id, callback):
        def save(unit):
            row = self.writable(unit,job_id)
            if row is None:
                return False,None
            return True,callback(unit,row)
        accepted,result = await self.database.awrite(save)
        if not accepted:
            raise JobCancelled()
        return result

    async def start(self, job_id):
        def save(unit,row):
            if row['status'] != 'queued':
                raise ApiError(409,'INVALID_JOB_STATE','작업 시작 상태를 확인하세요.')
            unit.execute("UPDATE analysis_job SET status='parsing',stage='catalog',started_at=? WHERE job_id=?",(now(),job_id))
        await self.batch(job_id,save)

    async def advance(self, job_id, status, stage, progress):
        if status not in ('parsing','analyzing') or not isinstance(stage,str) or not stage.strip() or type(progress) not in (int,float) or not math.isfinite(progress) or not 0<=progress<=100:
            raise ApiError(422,'VALIDATION_ERROR','단계와 진행률을 확인하세요.')
        def save(unit,row):
            if row['status']=='queued' or (row['status']=='analyzing' and status=='parsing') or progress<row['progress']:
                raise ApiError(409,'INVALID_JOB_STATE','작업 상태나 진행률을 되돌릴 수 없습니다.')
            unit.execute('UPDATE analysis_job SET status=?,stage=?,progress=? WHERE job_id=?',(status,stage,progress,job_id))
        await self.batch(job_id,save)

    async def put_file(self, job_id, file):
        await self.put_files(job_id,[file])

    async def put_files(self, job_id, files):
        """Register files in one writer transaction, all or none (-547: one commit per file cost a day ~2,000 commits)."""
        for file in files:
            if file.read_offset>file.size_bytes or '\\' in file.source_file or ':' in file.source_file or PurePosixPath(file.source_file).is_absolute() or any(p in ('','.','..') for p in file.source_file.split('/')):
                raise ApiError(422,'VALIDATION_ERROR','파일 위치와 읽기 상태를 확인하세요.')
            if file.stats is not None and (file.stats.source_root,file.stats.source_file)!=(file.source_root,file.source_file):
                raise ApiError(422,'VALIDATION_ERROR','파일 통계의 출처가 일치하지 않습니다.')
        def save(unit,row):
            config = json.loads(row['config_json'])
            for file in files:
                if row['status']!='parsing' or file.source_root not in config['roots']:
                    raise ApiError(409,'INVALID_JOB_STATE','파일 등록 단계와 루트를 확인하세요.')
                old = unit.fetchone('SELECT * FROM log_file WHERE job_id=? AND file_id=?',(job_id,file.file_id))
                if old is not None and (file_record(old).state!='pending' or (old['source_root'],old['source_file'])!=(file.source_root,file.source_file)
                                        or file.read_offset<old['read_offset'] or file.line_count<old['line_count']):
                    raise ApiError(409,'RESOURCE_IN_USE','확정된 파일 상태를 덮어쓰거나 되돌릴 수 없습니다.')
                if old is None and config.get('_lifecycle',{}).get('catalog_complete'):
                    raise ApiError(409,'INVALID_JOB_STATE','열거가 확정된 뒤 새 파일을 추가할 수 없습니다.')
                stats = None if file.stats is None else file.stats.model_dump(mode='json',exclude={'source_root','source_file'})
                values = (file.source_root,file.source_file,file.log_type,file.size_bytes,file.mtime,file.read_offset,file.line_count,
                          encode_json({'state':file.state,'stats':stats,'error':file.error}),job_id,file.file_id)
                if old is None:
                    unit.execute('INSERT INTO log_file(source_root,source_file,log_type,size_bytes,mtime,read_offset,line_count,parse_stats_json,job_id,file_id) VALUES (?,?,?,?,?,?,?,?,?,?)',values)
                else:
                    unit.execute('UPDATE log_file SET source_root=?,source_file=?,log_type=?,size_bytes=?,mtime=?,read_offset=?,line_count=?,parse_stats_json=? WHERE job_id=? AND file_id=?',values)
        await self.batch(job_id,save)

    async def catalog_complete(self, job_id, start=None, end=None, *, unknown_files=()):
        import re
        if (not isinstance(unknown_files, (list, tuple)) or len(unknown_files) > 10000
                or any(not isinstance(value, str) or not value or '\\' in value or ':' in value
                       or PurePosixPath(value).is_absolute() or any(part in ('', '.', '..') for part in value.split('/'))
                       for value in unknown_files)):
            raise ApiError(422,'VALIDATION_ERROR','미분류 파일의 상대 경로를 확인하세요.')
        for value in (start,end):
            if value is not None:
                if not isinstance(value,str) or re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d{1,6})?',value) is None:
                    raise ApiError(422,'VALIDATION_ERROR','관측 시각은 로그 현지 시각 원형이어야 합니다.')
                try:datetime.fromisoformat(value)
                except ValueError:raise ApiError(422,'VALIDATION_ERROR','관측 시각을 확인하세요.') from None
        if start and end and datetime.fromisoformat(start)>datetime.fromisoformat(end):
            raise ApiError(422,'VALIDATION_ERROR','관측 범위를 확인하세요.')
        def save(unit,row):
            if row['status']!='parsing':
                raise ApiError(409,'INVALID_JOB_STATE','파일 열거 단계가 아닙니다.')
            config = json.loads(row['config_json'])
            config.setdefault('_lifecycle',{})['catalog_complete']=True
            config['_lifecycle']['unknown_files']=sorted(set(unknown_files))
            config.update(observation_start=start,observation_end=end)
            unit.execute('UPDATE analysis_job SET config_json=? WHERE job_id=?',(encode_json(config),job_id))
        await self.batch(job_id,save)

    async def complete(self, job_id, *, required_ok):
        summary = await asyncio.to_thread(self._event_summary, job_id)
        def save(unit,row):
            count = unit.scalar("SELECT count(*) FROM log_file WHERE job_id=? AND coalesce(json_extract(parse_stats_json,'$.state'),'pending')='pending'",(job_id,))
            parsed = unit.scalar("SELECT count(*) FROM log_file WHERE job_id=? AND json_extract(parse_stats_json,'$.state')='parsed' AND log_type IN ('sequence','submodule')",(job_id,))
            if required_ok is not True or row['status']!='analyzing' or count or not parsed or not json.loads(row['config_json']).get('_lifecycle',{}).get('catalog_complete'):
                raise ApiError(409,'JOB_NOT_READY','필수 처리·파일 열거·파일 상태를 확인하세요.')
            if summary is not None:
                config = json.loads(row['config_json'])
                config.setdefault('_lifecycle',{})['event_summary'] = summary
                unit.execute('UPDATE analysis_job SET config_json=? WHERE job_id=?',(encode_json(config),job_id))
            self._finish(unit,row,'completed')
        await self.batch(job_id,save)

    def _event_summary(self, job_id):
        """-511: 결과 요약의 공정 첫·끝 시각과 분당 알람 수를 완료 때 한 번 계산해 둔다.

        그날 이벤트 전체를 훑어야 나오는 값이라 349만 줄이면 1.6초다. 결과 조회 한도(2초) 안에서 매번 훑으면 큰 날은
        결과 요약을 볼 수 없었다. 이 작업의 저장은 이미 끝나 이벤트가 더 바뀌지 않으므로 저장한 값과 다시 훑은 값이 같다.
        쓰기 잠금 밖(읽기)에서 센다. 분석 여러 개가 함께 돌 때 다른 작업의 저장을 막지 않는다(-529).
        """
        from api.execution_service import ExecutionService  # execution_service가 이 모듈을 import한다
        with self.database.reader() as unit:
            config = json.loads(job_row(unit,job_id)['config_json'])
            try:
                first, last, histogram = ExecutionService._event_summary(unit, job_id, config.get('observation_end'))
            except ApiError:  # 증거 한도를 넘는 날은 저장하지 않는다. 조회가 전처럼 한도 초과를 알린다
                return None
        return {'first_ts': first, 'last_ts': last, 'alarm_histogram': histogram}

    async def fail(self, job_id, code='EXECUTOR_FAILED', message='분석 실행 중 오류가 발생했습니다.'):
        def save(unit):
            row = job_row(unit,job_id)
            if row['status'] in ACTIVE:
                if diagnostics(row).get('cancel_requested'):
                    self._finish(unit,row,'cancelled','USER_CANCELLED','사용자 요청으로 취소했습니다.')
                else:self._finish(unit,row,'failed',code,message)
        await self.database.awrite(save)

    async def cancel(self, job_id):
        def save(unit):
            row = job_row(unit,job_id)
            if row['status'] in TERMINAL:
                return False
            if row['status']=='queued':
                self._finish(unit,row,'cancelled','USER_CANCELLED','실행 시작 전에 취소했습니다.')
            else:
                error = diagnostics(row);error['cancel_requested']=True
                unit.execute('UPDATE analysis_job SET error_json=? WHERE job_id=?',(encode_json(error),job_id))
            return True
        return await self.database.awrite(save)

    def interrupt(self, *, shutdown=False):
        code = 'APP_SHUTDOWN' if shutdown else 'PROCESS_INTERRUPTED'
        message = '앱 종료로 중단했습니다.' if shutdown else '이전 실행이 비정상 종료되어 중단 상태를 확정했습니다.'
        status = 'cancelled' if shutdown else 'failed'
        def save(unit):
            rows = unit.fetchall("SELECT * FROM analysis_job WHERE status IN ('queued','parsing','analyzing')")
            for row in rows:self._finish(unit,row,status,code,message)
            unit.execute("UPDATE ai_analysis SET status=?,finished_at=?,error_message=? WHERE status IN ('queued','running')",(status,now(),code))
            return len(rows)
        return self.database.write(save)
