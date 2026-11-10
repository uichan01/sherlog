# SHERLOG 로컬 백엔드 실행

> 2026-10-28 · S15P31B107-88 운영 런타임 갱신 · Python 3.14.10

## 작업 전 필수 확인

백엔드 작업을 시작하기 전에 [BE 전체 작업표](BE_IMPLEMENTATION_STATUS.md)를 먼저 읽고 담당 범위·선행 작업·우선순위를 확인한다. 착수할 Jira와 최신 dev의 구현을 대조하고, 작업 결과가 상태·의존성·다음 순서에 영향을 주면 같은 MR에서 작업표를 갱신한다. 저장소의 [개발 지침](../AGENTS.md)을 함께 따른다.

## 설치와 검증

공식 Python 3.14.10 표준 GIL 버전으로 저장소 루트에서 실행한다. `.python-version`과 CI/배포 런타임도 같은 버전이다. 기존 DATA·더미 로그·SQLite DDL의 위치는 유지한다.

```powershell
py -3.14 -m venv .venv
.venv\Scripts\python.exe --version  # Python 3.14.10 확인
.venv\Scripts\python.exe -m pip install -r backend/requirements-dev.lock
cd backend
..\.venv\Scripts\python.exe -m pytest
..\.venv\Scripts\python.exe -m pytest -m slow  # CSV 10만 행, 생성기 시나리오 e2e 나머지 등 오래 걸리는 테스트. 내보내기·DB·실행기·분석·파싱을 바꿨으면 실행
cd ..
.venv\Scripts\python.exe scripts/check_api_contract.py
.venv\Scripts\python.exe -m unittest discover -s scripts -p test_api_contract.py
.venv\Scripts\python.exe scripts/api_query_reference.py
```

CI는 Linux라서 Windows 전용 테스트를 건너뛴다(`skipif`). 실제 제품은 Windows에서 돌므로 백엔드 프로세스·작업자·실행기·저장 경계를 바꾼 MR은 올리기 전에 Windows에서 아래를 실행하고 MR 검증란에 결과를 적는다. 2026-11-04 기준 대상은 `test_parent_control.py`(kill-on-close Job·자원 표본), `test_executor_recovery.py`의 Windows 작업자 소유권 경우, `test_job_failure_integration.py`의 ACL 2개, `test_windows_bundle_analysis.py`(동봉 Python, `SHERLOG_BACKEND_BUNDLE` 필요 — [Windows 패키징](WINDOWS_PACKAGING.md#동봉-python의-실제-분석-검증))다. venv에서 자식 프로세스 PID를 Job과 대조하는 테스트는 venv 런처 대신 `sys._base_executable`로 띄운다(-276).

```powershell
cd backend
..\.venv\Scripts\python.exe -m pytest tests/test_parent_control.py tests/test_executor_recovery.py tests/test_job_failure_integration.py -q
```

런타임만 설치할 때는 backend/requirements.lock을 사용한다. 직접 의존성은 requirements.txt/requirements-dev.txt, 전이 의존성까지 고정한 설치 기준은 대응하는 .lock 파일이다. 의존성을 변경하면 저장소 루트에서 `uv pip compile backend/requirements.txt -o backend/requirements.lock`, `uv pip compile backend/requirements-dev.txt -o backend/requirements-dev.lock`으로 다시 만들고 회귀 검증한다.

## 실제 프로세스 실행

스키마 v3 결과·설정의 재설치 보존과 v2→v3 명시적 이전 지원 범위와 앱 종료 후 명시적 백업/복구 명령은 [DB 버전과 재설치 보존](DB_PRESERVATION.md)을 참고한다(-197).

진입점은 backend 폴더의 `python -m api`다. 부모 프로세스가 stdin 파이프로 UTF-8 JSON 한 줄 `{"session":"실행마다 생성한 난수","result_directory":"C:/SHERLOG/results"}`을 보낸다. result_directory는 로컬 고정 디스크의 절대 경로이며 필수다. 선택 필드 sqlite_synchronous는 FULL(기본)/NORMAL만 허용한다. 설정 GET/PUT은 구현됐으며 실행 중 DB 위치 이동은 거부한다. session은 32~512자의 공백 없는 출력 가능한 ASCII이며, 실제 부모는 secrets.token_urlsafe(32)와 동등한 난수를 사용한다. 세션을 실행 인수·URL·로그·Git에 넣지 않는다.

다음 예시는 저장소 루트에서 실행하며 실제 포트의 health 확인 후 자신이 만든 프로세스만 종료한다. 세션 값은 출력하지 않는다.

```powershell
@'
import json, os, secrets, subprocess, sys
from pathlib import Path
import httpx

session = secrets.token_urlsafe(32)
process = subprocess.Popen(
    [sys.executable, '-m', 'api'], cwd='backend',
    stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
    creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0,
)
try:
    process.stdin.write(json.dumps({'session': session, 'result_directory': str(Path('output/local-backend').resolve())}) + '\n')
    process.stdin.flush()
    ready = json.loads(process.stdout.readline())
    url = f'http://127.0.0.1:{ready["port"]}/api/health'
    response = httpx.get(url, headers={'X-Sherlog-Session': session}, trust_env=False, timeout=5)
    response.raise_for_status()
    print(response.json())
finally:
    process.terminate()
    process.wait(timeout=5)
'@ | .venv\Scripts\python.exe -
```

서버는 127.0.0.1:0으로 한 번 바인딩한 소켓을 그대로 Uvicorn에 넘긴다. DB 생성/버전·스키마·FK·WAL 및 설정 파일 검증을 포함한 lifespan 시작과 실제 소켓 준비 후 stdout에 `{"type":"ready","port":배정된포트}` 한 줄만 보낸다. 진단은 stderr로 보낸다. 잘못된 부트스트랩은 입력을 되풀이하지 않고 종료 코드 2로 거부한다. 개발 중 콘솔에서 직접 실행한 서버는 Ctrl+C로 종료할 수 있다. Electron의 자동 기동·전용 종료 제어 채널·강제 종료 기한은 S15P31B107-87의 범위다.

## 구현된 HTTP와 오류

- GET /api/health: lifespan에 주입된 runtime이 준비되면 `{"status":"ok"}`. **기본 runtime은 결과 DB 생성/버전·스키마·FK·WAL과 설정 파일 준비를 확인한다.** 호환 불가 DB는 서버 시작을 중단한다. -71은 이전 미완료 작업/AI의 중단 복구도 준비 전에 수행한다. 분석 엔진(-84) 준비는 후속 범위다. 미시작·미준비는 503 NOT_READY다.
- GET/PUT /api/settings: 설정 조회·전체 교체와 ETag를 제공한다. PUT의 If-Match 누락은 428, 편집 충돌은 412다. [설정 API](SETTINGS_API.md)의 기본 참조·경로·snapshot 규칙을 따른다.
- POST /api/modules/discover: 등록 전 selected_path/선택 target_date/선택 recent(기본 30)로 DATA 모듈 후보와 로그 이름·파일/행 근거를 조회한다. 별도 작업자·후보 없음 200+state·404/403/503·no-store를 제공한다. -252 MR !162는 dev e8b230c 병합 완료이며 -254 FE 탐색/다중 등록도 병합됐다. 기존 path-template/pm-candidates는 호환·수동 입력 경로를 위해 유지한다.
- POST /api/modules/check, /api/modules/path-template 및 GET /api/modules/dates, /api/modules/files: [카탈로그 API](CATALOG_API.md)의 메타데이터 조회·양방향 커서·분리 작업자·시간 제한을 제공한다. 로그 내용·시각·recipe는 읽지 않는다.
- 프로파일 목록·등록·상세·초안 교체·200행 표본 검증·승인 6개 API: [프로파일 API](PROFILES_API.md)의 ETag·승인 전 재확인·승인 불변 저장을 제공한다.
- POST /api/profiles/proposals: [AI 프로파일 제안 BE 연동](PROFILE_PROPOSALS_API.md)의 선택·DATA 샘플링·주입 제공자·후보 검증·새 draft 저장을 제공한다. 실제 AI 생성기는 미제공이며 기본 runtime은 503 AI_UNAVAILABLE이다. 테스트용 제공자는 실제 AI 생성 완료 근거가 아니다.
- POST /api/jobs, GET /api/jobs/{job_id}, POST /api/jobs/{job_id}/cancel, GET /api/jobs/{job_id}/files: [작업 생명주기 API](JOBS_API.md)를 제공한다. 앱 진입점은 [기본 분석 실행기](JOB_EXECUTOR.md)(-84)를 주입해 접수한 작업을 파싱·분석·저장 후 완료한다. create_app 기본값(None)으로 띄우면 queued/awaiting_executor로 대기한다.
- GET /api/jobs/{job_id}/event, /api/jobs/{job_id}/source: [원문 API](SOURCE_API.md)의 DATA 이벤트 원형·양방향 관계와 저장 크기 내 원문을 조회한다. 다른 작업은 404, 유실 410·변경 409·권한 403·대상 행 초과 413을 구분한다.
- GET /api/openapi.json: 실제 구현 46개 동작을 보여 준다(메타데이터 경로 자체는 46개 계약 집계에서 제외). 세션이 필요하다. 전체 계약 46개가 모두 구현됐다. 정상 기준 4개 API(-81), 기준 대비 비교(-82), 모듈 비교(-83), 패치 전후 비교(-187), GET /api/jobs 이력·삭제(-86), 실행/타임라인/사건/사용자 판단·요청형 AI는 구현됐다. 전체 목록은 [생성 ENDPOINTS](api/ENDPOINTS.md), 실제 분석/AI/목표 PC 대기는 [BE 작업표](BE_IMPLEMENTATION_STATUS.md)를 따른다.
- 모든 HTTP 요청은 X-Sherlog-Session을 검사한다. 중복·누락·잘못된 세션은 401 SESSION_REQUIRED. Host는 127.0.0.1과 유효한 선택 포트만 허용한다. Origin 헤더가 있는 브라우저 직접 요청은 403으로 거부하며 CORS를 열지 않는다.
- health에 정의되지 않은 쿼리·본문, DTO의 추가 키·잘못된 타입은 422다. ApiModel은 extra=forbid와 strict=True를 사용한다. FastAPI 입력 오류의 input/msg/ctx는 노출하지 않고 details에는 body/query/path/header/cookie 구간만 안내한다.
- 저장소·설정의 409·412·422·428·503과 404·405·예상 밖 500은 [공통 ErrorResponse](api/API_CONTRACT.json)를 따른다. 서버가 새로 만든 요청 ID는 오류의 request_id, 모든 응답의 X-Request-ID와 진단 로그에서 일치한다. 클라이언트가 보낸 요청 ID는 신뢰하지 않는다. URL·쿼리·본문·헤더·예외 메시지·스택은 요청 진단에 기록하지 않는다.

## 후속 모듈 주입

`api.app.create_app(LocalConfig(...), runtime_factory=...)`의 runtime_factory는 비동기 context manager다. 자원을 열고 is_ready()를 제공하는 runtime을 yield한 뒤 finally에서 닫는다. api.runtime.get_runtime은 요청별 의존성 진입점이며 테스트에서 dependency_overrides로 바꿀 수 있다. 종료 후 app.state.runtime은 None이 된다. 앱 import나 factory 호출만으로 DB·파서·작업자를 만들지 않는다. 기본 runtime은 LocalConfig의 result_directory가 필요하며, 열린 database와 settings 서비스를 전달한다. 최초 결과 폴더의 sherlog-settings.json이 없을 때만 PM 미등록 기본 설정을 만든다. 실행 중 결과 위치 변경은 빈 DB도 409이며 기동 전에 위치를 선택한다. 깨진 설정은 초기화하지 않고 기동을 중단한다. writer/reader·내구성·user_version=0 거부·순환 FK 저장 순서는 [SQLite 실행 기반](architecture/SQLITE_RUNTIME.md)을 따른다.

tests/test_api.py는 응답 계약·입력·인증·오류·반복 lifespan을, tests/test_settings.py는 실제 파일·참조·동시 편집·저장 실패와 snapshot 보존을, tests/test_catalog_api.py는 실제 분리 작업자·파일 목록·권한/부분 실패·커서 변경/만료·취소를, tests/test_api_process.py는 실제 자식 Python 프로세스·loopback HTTP·설정 저장·ready/기동 실패를 검증한다. 기존 DATA·SQLite 테스트도 그대로 실행한다. Windows에서 실행 환경의 네트워크 격리가 asyncio의 socketpair까지 차단하면 정상적인 로컬 소켓을 허용하는 테스트 환경에서 실행한다.

기준 구현 패턴: [FastAPI lifespan](https://fastapi.tiangolo.com/advanced/events/), [공통 예외 처리](https://fastapi.tiangolo.com/tutorial/handling-errors/). 전체 연동 규칙은 [로컬 실행 계약](api/RUNTIME_CONTRACT.md)을 따른다.


## Electron 연결 (-87)

[Electron–Python bridge](ELECTRON_BACKEND_BRIDGE.md)는 실행별 비공개 세션·실제 ready/health와 타입 고정 호출을 연결한다. stdin bootstrap 뒤 같은 전용 파이프의 `{"type":"shutdown"}` 또는 EOF로 정상 종료하며 HTTP 종료 경로는 추가하지 않는다. Windows는 비블로킹 제어 읽기로 DATA spawn을 막지 않고 kill-on-close job으로 소유 worker를 정리한다. 기동 20초·종료 10초 기한과 실패/재시도 표시, 개발 Python 선택과 실제 연결 검증은 해당 문서를 따른다. [Windows 패키징](WINDOWS_PACKAGING.md)은 공식 embeddable Python 3.14.10을 동봉한다. 실제 전체 분석·새 Windows/목표 PC 검증은 -84/-89 및 남은 -88 조건이다.
