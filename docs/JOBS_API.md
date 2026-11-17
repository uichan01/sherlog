# 분석 작업 생명주기 API

> 2026-10-27 · S15P31B107-71 · BE 1 이어진

## 구현 범위와 호출

작업 접수·가벼운 진행률·취소·파일 상태와 비정상 종료 복구를 기존 analysis_job/log_file/ai_analysis에 연결했다. 실제 DATA→BE 분석 실행기는 -84의 [기본 분석 실행기](JOB_EXECUTOR.md)이며 앱 진입점이 주입한다. **실행기를 주입하지 않은 runtime(create_app 기본값)에서는 접수한 작업이 queued/awaiting_executor로 대기한다.** 이 포트 자체는 실제 파싱·완료·100%를 만들어 내지 않는다. 이 상태는 취소할 수 있고 재기동하면 중단 사유와 함께 failed가 된다.

| API | 동작 |
| --- | --- |
| POST /api/jobs | JobCreate 검사 후 202 JobProgress·Location |
| GET /api/jobs/{job_id} | 현재 JobProgress, 1초 이상 간격으로 조회하고 terminal에서 종료 |
| POST /api/jobs/{job_id}/cancel | 활성 요청은 202, 이미 terminal이면 200·현재 상태 유지 |
| GET /api/jobs/{job_id}/files | 파일 상태·DATA 통계, limit 1..500·snapshot 커서 |

세션·Host·Origin·공통 ErrorResponse와 Cache-Control: no-store를 사용한다. 미정의/중복 쿼리, 조회·취소 본문을 거부한다. GET /api/jobs 이력 목록은 -86이며 현재 등록된 POST 경로의 허용하지 않는 메서드이므로 405다. 실행 상세·집계·분석 결과는 후속 -73/-84 범위다.

```json
{"module_id":"<설정 PUT 응답의 module_id>","target_date":"20261006","profile_version":"dummy-etch-v4","mode":"full","baselines":[],"allow_alarm_unavailable":false}
```

## 접수와 고정된 설정

실제 달력 날짜·등록된 module_id(이름·별칭은 받지 않음)·등록 루트 접근·approved 프로파일을 확인한다. 선택한 정상 기준은 module_id·프로파일·recipe·process_type이 모두 맞아야 한다. baseline_id=null은 명시적 비교 생략이다. 중복 recipe/process_type은 거부한다. process_index에서는 기준 비교와 Alarm 미관측 수락을 받지 않는다.

설정·루트 확인은 파일 본문을 읽지 않는다. 설정 ETag를 다시 확인한 뒤 settings.guard→단일 writer 순서로 접수한다. 같은 module_id·target_date·mode의 queued/parsing/analyzing은 409 JOB_IN_PROGRESS와 기존 job_id, 활성(대기+실행) 작업이 10개(`MAX_ACTIVE`)면 503 BUSY다. 두 검사는 INSERT와 같은 트랜잭션에서 반복해 동시 요청이 모두 접수되지 않게 한다.

<a id="대기열--295"></a>

### 대기열과 병렬 실행 (-295, -529)

다른 모듈·날짜의 작업이 진행 중이어도 거절하지 않고 queued로 접수한다. 별도 큐 없이 analysis_job의 queued 행이 대기열이다. **실행은 full/process_index 합쳐 최대 3개**(`api.job_service.MAX_RUNNING`)이며, 빈 실행 자리를 created_at·job_id 순으로 채운다. 세 자리가 모두 사용 중이면 나머지는 대기하고, 한 작업이 완료·실패·취소되어 소유 실행기가 정리되면 가장 오래된 대기 작업을 시작한다. 실행기가 있으면 대기 작업의 stage는 `waiting_turn`, 실행기를 주입하지 않은 runtime에서만 `awaiting_executor`다. 대기 중 취소는 실행 없이 바로 cancelled다. 앱 종료(cancelled APP_SHUTDOWN)·비정상 종료 후 재기동(failed PROCESS_INTERRUPTED) 때 대기 작업도 실행 중 작업과 같이 종료 확정되며 이어서 실행하지 않는다. 대기 순번 필드는 없고 화면은 listJobs의 queued 상태를 created_at 순으로 정렬해 계산한다.

각 작업은 별도 JobContext·취소 신호·파일 파이프라인과 DATA 작업자(혼자 돌면 최대 4개, 동시에 돌면 CPU 수를 실행 중 분석 수로 나눈 수, -552)를 소유하며 진행률·파일·결과는 job_id로 구분한다. 하나의 취소·실패는 다른 작업에 전파하지 않는다. 실행을 예약한 뒤 queued→parsing 저장이 끝나기 전에도 그 job_id와 실행 자리를 예약해 중복 실행을 막는다. SQLite 쓰기는 기존 단일 writer에서 짧은 배치별로 직렬 처리하고, 파일 파싱·분석 계산은 작업 간에 겹쳐 수행한다. 동시에 CPU·디스크·메모리를 공유하므로 세 작업 전체의 처리 시간이 단일 실행 대비 3배 빨라진다는 보장은 없다. HTTP·DB 구조, 활성 작업 합계 10개와 중복 접수 규칙은 유지한다.

2026-11-10 -529 검증(Windows, Python 3.14.10): 실제 HTTP·SQLite 생명주기 검사에서 3개 동시 진행·접수 순 대기/보충·중복 디스패치 방지·작업별 취소/실패·전체 종료를 확인했다. 기본 실행기의 합성 로그를 세 날짜로 접수해 실제 DATA 파싱 뒤 BE 계산 구간이 겹치는지 확인했고, 완료 결과의 공정 시작 원문 파일명·Timestamp·행 번호와 FK를 job_id별로 대조했다. 한 분석을 취소해도 나머지 두 결과가 저장됐다. 작업·기본 실행기·파일·중단 복구·이력 회귀 138개(slow 포함)와 별도 병렬 실행/취소 2개가 통과했다. 실제 설비·목표 PC 대용량 성능·Electron 수동 동시 분석 조작은 별도다.

같은 날 Electron 후속: 최초에는 세 작업의 처리 행 수가 14,014·12,012·6,006으로 함께 증가해도 `progress`는 모두 0이었다. 기본 실행기가 공정 파일 전체 완료 뒤에만 30을 보고하던 표시 한계였다. 이제 완료된 파일 결과·이벤트 배치의 커밋 뒤 선택 파일 크기 비율로 공정 파일 0~30%, 나머지 파일 30~50%를 갱신한다. BE 계산은 완료 전 50%를 유지하고, 결과 저장은 실제 커밋 행 비율로 80~99%를 갱신한다. 100%는 기존 필수 완료 검증을 통과해야 한다. 전체 파일 수는 열거 확정 전까지 기존처럼 null이며 시간에 따른 임의 증가는 없다. 단일 큰 파일은 DATA 결과 수신·저장 완료 전까지 해당 파일 몫이 늘지 않는다.

격리 Electron의 고정 IPC→실제 Python 경로에서 합성 분석 4개를 접수해 3개 진행·1개 대기, 진행 막대 12%·10%·7%, 하나 취소 후 다음 작업 시작을 확인했다. 나머지 세 작업은 각각 25파일·48,049행·24공정을 저장했다. 설정·프로파일은 공개 API로 준비했고 결과 행·실행기·진행률은 주입하지 않았다. Git 제외 증빙은 `output/parallel-electron-529/verification.json`과 `three-advancing-progress-bars.png`다. 앱 재기동·화면 확인과 자동화 검증이며 사용자의 수동 새 분석 마법사 조작·실제 설비 성능과 구분한다.

진행률 보완 후 `test_file_pipeline/test_event_ingest/test_executor_recovery/test_jobs_api/test_job_executor`의 slow 포함117개(390.79초)와 추가 관측 구간의 단조 증가·100% 완료 경계2개(5.77초)가 통과했다. 위138개는 보완 전 상한 변경 때의 이력 조회 포함 검사이며 다른 테스트 묶음이다.

```powershell
cd backend
.venv/Scripts/python.exe -m pytest tests/test_job_executor.py tests/test_file_pipeline.py tests/test_executor_recovery.py tests/test_history_api.py tests/test_jobs_api.py -m "slow or not slow" -q
.venv/Scripts/python.exe -m pytest tests/test_job_executor.py -k three_real -q
```

결과는 항상 새 job_id다. 당시 equipment_id·pm(로그 이름)·roots(그 설비의 알람 루트 포함)·같은 설비의 pm_aliases·policy·baselines·mode·Alarm 수락과 observation_start/end를 config_json에 고정한다. 작업 컬럼의 module_id·날짜·프로파일·상태·진행률은 JSON에 중복 저장하지 않는다. 응답(JobProgress·목록)은 module_id와 함께 접수 시점의 equipment_id·pm 사본을 표시용으로 준다. 모듈 이름·경로를 바꾸거나 모듈을 지워도 과거 작업은 당시 이름으로 보이고 같은 module_id로 이어진다. 최초 관측 범위와 파일 수·읽은 줄 수는 미확정 null이다. 설정을 바꿔도 과거 snapshot은 바뀌지 않는다.

Alarm은 알람 경로에서만 읽는다. PM 경로 목록에 알람 모양 파일이 있어도 읽지 않는다(-578, 표본 검증과 같은 기준). 전용 Alarm 루트 접근 실패는 full의 allow_alarm_unavailable=true에서만 명시적 ALARM_UNAVAILABLE issue로 남기고 접수한다. process_index는 Alarm 접근을 수행하지 않는다. 필수 모듈 루트 실패는 빈 성공으로 대체하지 않는다. 날짜별 실제 파일 선택·다음 날 관측·필수 공정 파일 판단은 실행기(-84)가 수행한다.

## 상태와 실행기 포트

create_app(config, job_executor=executor) 또는 open_runtime(config, job_executor=executor)로 신뢰할 async 실행기를 주입한다. 커스텀 runtime_factory는 자체 구성에서 주입한다. HTTP 요청으로 실행 코드를 받지 않는다. 기본 None은 테스트용 성공 실행기를 설치하지 않는다.

실행기가 실제 시작할 때 queued→parsing과 started_at을 저장한다. executor는 JobContext를 받는다.

| 포트 | 책임 |
| --- | --- |
| advance(status, stage, progress) | parsing→analyzing, 단계/진행률 보고. 역전·범위 밖 진행률 거부 |
| put_file(JobFile) | 파일 상태·원래 DATA read_offset/line_count/ParseStats 보고. 확정 파일의 재작성/카운터 역전 거부 |
| put_files([JobFile]) | put_file과 같은 검사로 여러 파일을 한 쓰기 트랜잭션에 등록. 하나라도 거부되면 아무것도 등록하지 않는다(-547) |
| file_pipeline(limits=..., report_progress=False) | [BE 1 파일 단계](FILE_PIPELINE.md): snapshot 기반 metadata 선택·job 내 중복 파싱 방지·DATA 순차 저장·소유 worker 취소. 기본 실행기는 report_progress=True로 파일 커밋량을 보고한다. async with로 소유하며 BE 2 계산/완료는 호출하지 않음 |
| catalog_complete(start, end) | 파일 열거 확정, 실제 관측한 로그 현지 시각 또는 null. 이후 새 파일 추가 거부 |
| write_batch(callback) | 단일 writer 안에서 취소·terminal 확인 후 callback(unit, job_id) 실행. 오류는 배치 전체 롤백 |
| checkpoint() / cancellation | 취소를 DB의 안전한 배치 경계에서 확정. event는 대기 중 I/O 취소를 알리는 신호 |
| issue(code, message, source_root) | 검토된 코드/메시지로 부분 실패 진단 추가. 원시 예외·키·로그를 넣지 않음 |
| complete(required_ok=True) | 실행기가 필수 결과 검증을 마친 뒤 명시적으로 완료 요청 |

완료에는 analyzing 상태·열거 확정·pending 파일 없음·파싱된 필수 로그 파일·실행기의 required_ok=True가 필요하다. **progress=100이나 실행 함수 반환만으로 completed가 되지 않는다.** 종료 판정 없이 반환하면 EXECUTOR_INCOMPLETE로 failed다. 실제 엔진의 필수 공정·페어링·관측 품질 검사는 -84/BE 2의 책임이며 이 포트가 대신 만들어 주지 않는다.

JobContext와 writer callback은 신뢰할 BE 코드용이다. callback은 해당 job_id에만 쓰며 파일 I/O·AI·네트워크를 트랜잭션에서 기다리지 않는다. 상태/파일/배치 공개 메서드로 terminal 코드를 다시 쓰거나 재개할 수 없다. 재분석은 새 작업을 만든다.

## 취소·종료·중단 복구

queued 취소는 실행 전 경계이므로 즉시 cancelled로 확정하되 접수 당시 활성 요청에 대한 응답은 202다. parsing/analyzing 취소는 error_json.cancel_requested에 요청을 보존하고 event를 알린다. 다음 checkpoint/파일 보고/배치/완료 전 writer 확인에서 cancelled·finished_at을 저장한다. 커밋된 배치는 유지하고 다음 배치 callback은 실행하지 않는다.

취소와 완료 중 writer에서 먼저 확정된 terminal을 보존한다. 이미 완료된 결과에 취소를 보내도 completed를 되돌리지 않는다. 미처리 파일만 cancelled/failed로 바꾸고 이미 관측한 offset·행·통계·이벤트·실행·사건을 지우지 않는다. 예외가 발생한 실행기는 공개 원시 메시지를 남기지 않고 EXECUTOR_FAILED로 기록한다.

정상 종료는 새 접수 차단→접수 중 작업/소유 실행기 취소·정리→writer 배치 정리→활성 작업/AI를 APP_SHUTDOWN 사유로 cancelled 처리한 뒤 DB를 닫는다. 기동 시에는 health 준비 전에 이전 queued/parsing/analyzing 및 queued/running AI만 PROCESS_INTERRUPTED 사유로 failed 처리한다. terminal 작업·성공한 AI 응답·커밋된 부분 근거는 바꾸지 않는다. 진행 중 AI의 중단 이유는 기존 error_message에 남기며 response/validation JSON을 덮어쓰지 않는다.

짧은 접수 커밋이 시작된 뒤 HTTP 연결이 끊기면 원자적 커밋 완료를 기다릴 수 있다. 실행기가 있으면 접수된 작업을 실행하고, 종료 중이면 중단 정책으로 확정한다. 응답을 받지 못한 재요청은 기존 작업의 중복 검사를 적용한다. 실행기는 취소를 준수하고 자신이 소유한 worker/I/O를 정리해야 한다. 실제 Electron 종료 기한·frozen 패키지·목표 PC 검증은 -87/-88/-89다.

## 가벼운 조회와 저장 형식

진행 조회는 analysis_job 한 행과 log_file 메타데이터 집계만 읽는다. parsed_event/execution/incident/AI 테이블·원문 파일·AI 호출을 사용하지 않는다. lines_read는 관측 line_count 합이며 이벤트 수와 다르다. 파일 목록이 관측되기 전에는 null을 유지한다. config_json._lifecycle.catalog_complete는 내부 열거 확정 표시이며 파일 수 합계를 복사하지 않는다. 후속 JobConfig 공개 응답은 이 내부 키를 제외해야 한다.

has_issues는 작업 진단, 실패 파일, 또는 parsed 파일에 남은 미독 바이트·부분 해석·미해석 행이 있으면 true다. 작업이 completed여도 진단이 남을 수 있다. 종료 후 files의 파일 상태·통계와 summary의 job.issues·coverage로 원인을 확인한다.

parse_stats_json에는 state·stats·error를 저장한다. DATA stats의 source_root/source_file은 기존 파일 컬럼에서 복원한다. error_json의 issues는 기존 진단에 추가하며 취소 요청 플래그와 파일 실패로 인한 상태를 구분한다. 새 테이블·컬럼·인덱스를 만들지 않는다.

파일 목록은 출처·상대 파일명·file_id 순이며 세션의 서명된 커서를 사용한다. TTL 120초·16개/16MiB cache 제한을 따른다. 다른 작업/limit의 커서는 400, 파일 메타데이터 변경·만료·퇴출은 409 CURSOR_STALE다. 일시적인 큰 목록은 카탈로그와 같은 예산을 적용한다.

## 실제 실행기 중단 검증

S15P31B107-195는 앱이 사용하는 Python 백엔드의 stdin 부트스트랩과 HTTP로 실제 분석을 접수한다. 임시 프로파일과 합성 공정 파일 5행을 읽으며, 테스트에서 배치 크기를 2행으로 줄여 중단 시점을 고정한다.

| 중단 | 작업 및 파일 상태 | 보존 범위 |
| --- | --- | --- |
| HTTP 사용자 취소 | 202 이후 cancelled, USER_CANCELLED | 두 번째 배치 커밋 뒤 중단. 이벤트 4행과 파일 읽기 상태 보존 |
| 부모 stdin 정상 종료 후 재기동 | cancelled, APP_SHUTDOWN | 두 번째 배치 커밋 뒤 중단. 이벤트 4행과 파일 읽기 상태 보존 |
| 백엔드 강제 종료 후 재기동 | failed, PROCESS_INTERRUPTED | 두 번째 배치를 커밋하기 전에 종료. 첫 배치 2행 보존, 미커밋 2행 롤백 |

Windows에서는 중단 전에 실제 DATA worker의 프로세스 핸들을 열고, 취소 또는 부모 종료 뒤 worker도 끝났는지 확인한다. 동일 결과 경로로 백엔드를 다시 열어 상태와 파일 통계, SQLite 외래 키를 검사한다. 합성 입력의 맨 앞에 한 줄을 더한 뒤 새 job으로 접수하면 byte 0부터 6행을 읽고 새 파일 ID로 실행 1개를 저장한다. 중단된 작업의 상태·파일·커밋 이벤트도 다시 대조한다.

backend에서 `python -m pytest tests/test_executor_recovery.py -q`를 실행한다. 이 검사는 실제 백엔드·카탈로그·DATA·SQLite를 사용하며 중단 지점과 배치 크기만 테스트에서 제어한다. Electron 설치본에서의 사용자 조작과 목표 PC 성능은 별도 범위다.

2026-11-03 Windows 빌드 26200, Python 3.14.10에서 세 가지 중단 경로와 각 재기동 후 재실행을 통과했다.

## 실제 실패 응답

S15P31B107-194에서 Windows의 실제 HTTP, 카탈로그·DATA 작업자와 SQLite를 사용해 다음 경로를 대조한다. 접수된 작업의 상태·파일·요약 조회는 아래 사례 모두 HTTP 200이다.

| 입력 | 접수 및 작업 결과 | 사용자 확인 지점 |
| --- | --- | --- |
| 선택 날짜의 빈 폴더 | 파일 목록 200 및 빈 items. 접수 202 후 failed, NO_PROCESS_FILES | 날짜·모듈 경로와 공정 파일명 규칙 |
| 등록 루트 열거 거부 | 모듈 check 200 및 state=denied. 접수 403 ROOT_ACCESS_DENIED | 등록 루트 위치와 Windows 접근 권한 |
| 날짜 하위 폴더 열거 거부 | 파일 목록 403 ROOT_ACCESS_DENIED. 접수 202 후 failed, 동일 코드와 source_root 보존 | 해당 날짜의 모듈 하위 폴더 권한 |
| 필수 공정 파일 또는 미관측을 수락하지 않은 Alarm 파일 읽기 실패 | 접수 202 후 failed. 실패 파일은 FILE_PARSE_FAILED, 작업에는 REQUIRED_FILE_FAILED도 기록 | 상대 파일명·권한·다른 파일의 커밋된 부분 결과 |
| 크기 상한(8MiB, `engine.MAX_FILE_BYTES`)을 넘는 파일(-513) | 접수 202 후 completed 및 has_issues=true. 그 파일만 FILE_TOO_LARGE로 실패하고 나머지 파일로 분석을 끝낸다. 작업 문제에도 FILE_TOO_LARGE(REQUIRED_FILE_FAILED 없음). Alarm 파일이면 Alarm coverage는 unavailable. 공정·하위 파일이 모두 상한을 넘으면 읽은 공정 파일이 없어 failed | 그 파일의 크기(이어 붙인 파일·덤프인지) |
| 미관측을 수락한 Alarm 파일 읽기 실패 | 접수 202 후 completed 및 has_issues=true. 실패 파일은 FILE_PARSE_FAILED, Alarm coverage는 unavailable | 보존된 공정 결과와 별도로 Alarm 입력을 확인 |
| 끝까지 읽었으나 부분 해석·미해석 행 존재 | 접수 202 후 completed 및 has_issues=true. parsed 파일의 통계를 보존하고 요약·사건 조회는 coverage=partial, FILE_PARSE_INCOMPLETE | 파싱 프로파일과 파일별 통계. 해석이 불완전한 Alarm 수치는 미관측으로 유지 |

재현은 backend에서 `python -m pytest tests/test_job_failure_integration.py -q`로 실행한다. 테스트는 임시 합성 로그에 현재 Windows 사용자 SID의 `icacls /deny ...:(RD)`를 적용해 폴더 열거 또는 파일 본문 읽기를 막고 종료 시 테스트용 ACL을 제거한다. 별도로 잘못된 UTF-8과 잘못된 Timestamp를 입력해 파일 읽기 실패와 줄 해석 실패를 각각 확인한다. 공개 응답의 traceback·내부 예외명·세션 토큰 비노출도 검사한다.

2026-11-03 Windows 빌드 26200, Python 3.14.10에서 위 통합 검사 8개를 통과했다. 권한 검증은 임시 폴더·파일의 로컬 NTFS ACL로 수행했다.

## 검증

test_jobs_api.py는 실제 HTTP·SQLite와 합성 파일·명시적 테스트 실행기를 사용한다. 동시 접수, snapshot/기준 호환, null 관측, 명시적 완료, terminal 불변성, 배치 롤백, 취소·완료 경합, 파일 커서, 실패·정상 종료 보존을 검증한다. SQLite authorizer로 결과 테이블 읽기를 차단하고도 진행 조회가 성공하는지 확인한다. 실제 자식 프로세스의 os._exit로 커밋 전 변경을 남긴 뒤 재기동해 WAL 롤백·미완료 작업/AI failed·기존 근거 보존을 확인한다. 테스트 실행기의 성공을 실제 분석 엔진 구현 완료로 해석하지 않는다.
