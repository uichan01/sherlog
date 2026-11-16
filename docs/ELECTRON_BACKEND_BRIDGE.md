# Electron–Python 실행과 API 연결

> 2026-10-28 · S15P31B107-87 · BE 1 · dev 병합(6786ef8)

## 동작 범위

Electron main이 자신이 실행한 Python 백엔드에만 연결한다. 기존 폴더·알람 파일 선택과 contextIsolation/sandbox/Node integration 차단을 유지하며 앱 단일 인스턴스를 보장한다. 브라우저는 Python을 실행하지 않는다. 기존 분석 화면의 mockAdapter는 그대로 유지하고, 실제 API 연결 통로와 연결 실패·재시도 표시를 추가했다. 화면별 실제 API 전환은 FE 후속 작업이다.

main은 실행마다 32바이트 난수로 새 세션을 만들고, 자식 stdin에 `session`과 절대 `result_directory`를 담은 UTF-8 JSON 한 줄을 보낸다. AI 접속값이 저장돼 있으면 같은 줄에 `ai`를 더한다([AI 접속 설정 -193](ANALYSES_API.md#ai-접속-설정과-시작-주입--193)). Python은 `127.0.0.1:0`으로 한 번 바인딩하고 DB/설정/중단 복구 후 `{"type":"ready","port":…}`를 한 번 출력한다. main은 ready 형식과 포트 범위를 검사하고 세션을 붙인 health가 성공해야 `ready`로 표시한다. 기동 기한은 20초다.

세션은 argv·URL·일반 로그·renderer 응답에 넣지 않는다. main은 자식 stderr를 비우되 원시 내용을 renderer나 앱 로그로 복사하지 않는다. 대신 코드·수·예외 종류와 코드 위치만 [디버그 로그](DEBUG_LOG.md)(`%APPDATA%\sherlog-frontend\logs`, -556)에 남기고, 그 폴더를 `SHERLOG_DEBUG_LOG_DIR`로 백엔드와 하위 작업자에 넘긴다. 잘못된 ready·health 실패·기동 시간 초과·자식 종료를 명시적인 실패 상태로 반환한다. 화면은 연결 실패와 `연결 다시 시도` 버튼을 표시한다. 재시작은 이전 자식 정리 후 새 세션과 포트로 실행한다.

## 개발 환경

Python 3.14.10과 [백엔드 의존성](../backend/requirements-dev.lock)을 먼저 설치한다. 개발 main은 `SHERLOG_PYTHON_EXECUTABLE`, `backend/.venv`의 Python, PATH의 `python` 순서로 선택한다. 환경변수는 Electron main의 개발 설정이며 renderer에서 바꿀 수 없다.

```powershell
cd frontend
$env:SHERLOG_PYTHON_EXECUTABLE = 'C:\your-project\backend\.venv\Scripts\python.exe'
npm ci
npm run dev
```

결과는 앱 `userData/results`의 기존 SQLite·설정 저장 계층에 보존한다. 같은 결과 폴더는 기존 DB 소유 잠금으로 중복 사용을 거부한다. 앱을 다시 실행해도 결과를 초기화하지 않는다. -88에서 사용자 결정에 따라 패키지 모드를 `resources/backend/python/python.exe -B -X utf8 -m api`로 변경했다. 공식 embeddable Python·Windows wheel·백엔드 코드/필수 데이터를 app.asar 바깥에 동봉한다. 경로·빌드·검증·후속 조건은 [Windows 패키징](WINDOWS_PACKAGING.md)을 따른다. 실제 통합 분석(-84)과 새 Windows/목표 PC 검증 완료를 뜻하지 않는다.

## 타입과 FE 호출 계약

2026-10-30 S15P31B107-90에서 `appendFeedback`을 추가해 고정 bridge를 **34개 연산**으로 확장했다. [사용자 판단 API](FEEDBACK_API.md)의 요청/응답·연속 동일 요청 정책을 따르며 201은 Feedback을 반환한다. 기존 사용자 판단 읽기 화면을 입력 UI로 전환하는 작업은 후속이다. 아래 33개·20개 수치는 각 구현 시점의 기록이다.

2026-10-30 S15P31B107-86에서 `listJobs`·`deleteJob`을 포함해 고정 bridge를 **33개 연산**으로 확장했다. [이력·보존 API](HISTORY_API.md)의 필터·조회 예산·참조 보호를 따르며 삭제 성공 204는 빈 HTTP 본문을 `data:null`로 전달한다. 선언되지 않은 204와 잘못된 JSON 응답은 BACKEND_PROTOCOL_ERROR다. 아래 20개 수치는 최초 -87 구현 시점이며 현재 범위는 생성 타입의 operationIds를 따른다. 홈 화면의 실제 이력 전환은 후속이다.

`npm run api:generate`는 [공유 API 계약](api/API_CONTRACT.json)에서 DTO와 구현된 20개 operationId의 입력·출력 타입을 `frontend/src/shared/api-types.ts`로 생성한다. `npm run api:check`와 typecheck/build는 생성물의 드리프트를 검사한다. 아직 planned인 API는 preload에 노출하지 않는다.

```typescript
const api = window.sherlog?.backend
if (api) {
  const settings = await api.getSettings({})
  if (settings.ok) {
    const saved = await api.replaceSettings({
      if_match: settings.etag!,
      body: { ...settings.data, retention_count: 23 }
    })
    // saved.ok=false이면 saved.error의 공통 오류를 화면에 표시한다.
  }
  const event = await api.getEvent({
    path: { job_id: 'job-id' }, query: { event_id: 'Module1/20261006/sequence.log:12' }
  })
}
```

각 메서드는 `{path?, query?, if_match?, body?}` 중 해당 operationId에 선언된 필드만 받는다. main은 같은 계약으로 입력을 확인하고 경로·쿼리를 URL 인코딩한다. If-Match만 고정 헤더로 전달하며 renderer가 임의 URL·메서드·세션/Origin/Host 등 헤더를 지정할 수 없다. 본문/입력은 4MiB, 응답은 8MiB로 제한한다. 응답도 계약 형식을 검사하며 오류에 원시 HTTP 내용이나 예외를 넣지 않는다. 이 검사는 도메인 의미·프로파일 정규식 검증을 대신하지 않으며 실제 FastAPI/DATA 검증을 통과해야 한다.

성공은 `{ok:true,status,data,etag}`, 실패는 `{ok:false,status,error}`다. `error`는 공통 ErrorResponse의 error 객체이며, 로컬 연결 오류의 status는 0이다. `getConnectionStatus()`와 `restart()`는 `{state,code}`만 반환한다. 세션·포트·PID·범용 fetch/invoke는 공개하지 않는다. IPC는 현재 창의 정확한 renderer URL과 main frame에서만 허용하고, 다른 창·iframe·추가 인수는 거부한다.

FE는 화면별 mockAdapter와 실제 bridge를 명시적으로 선택하고, 기존 화면 DTO가 API DTO와 다른 지점에서 변환해야 한다. 예를 들어 실제 `createJob`은 JobProgress와 job_id를 반환하고 화면 목업의 AnalysisPreviewReceipt와 같지 않다. 기존 목업 영수증으로 실제 분석 완료를 표시하거나 bridge 호출 실패 시 mock 성공으로 바꾸지 않는다. 실제 분석 실행기는 -84, 실제 AI 제공자는 별도 후속 작업이다.

## 종료·작업자 소유권

앱 종료는 새 bridge 호출을 막고 진행 중 HTTP를 정리한 뒤 같은 비공개 stdin에 `{"type":"shutdown"}`을 보낸다. 부모 파이프 EOF도 종료 요청으로 처리한다. Python은 Uvicorn 종료와 lifespan의 작업/AI 중단·writer/worker 정리·DB 닫기를 수행한다. 10초가 지나면 main은 자신이 소유한 자식을 강제 종료하고 최대 0.5초 동안 확인한다. 동명 Python 프로세스를 검색해 종료하지 않는다.

Windows는 백엔드를 KILL_ON_JOB_CLOSE job에 넣어 backend 강제 종료 시 그 자식 작업자도 종료한다. POSIX 개발 환경은 main이 만든 별도 프로세스 그룹을 정리한다. Windows에서 stdin을 계속 blocking read하면 spawn 작업자가 시작하지 못하는 문제가 있어, bootstrap은 raw 읽기, 종료 대기는 PeekNamedPipe 후 사용 가능한 바이트만 읽는다. 이 경로는 실제 DATA 프로파일 검증 회귀에 포함했다.

정상 앱 종료의 활성 작업은 기존 -71 정책에 따라 cancelled, 강제 종료 후 다음 실행의 미완료 작업은 failed로 확정한다. 이미 저장된 이벤트·근거와 terminal 결과를 다시 쓰지 않는다. 현재 실제 통합 실행기가 없어 queued/awaiting_executor 작업의 취소·복구를 연결 검증했으며, 실행 중 분석은 기존 JobContext 테스트와 이후 -84/-89 통합 검증을 함께 따른다.

## 검증 결과

2026-10-28 Windows·Python 3.12.14·Node 24.18.0·Electron 45.0.0에서 기준 dev 89bf040에서 backend 전체 595개, 화면 모델 83개, bridge 단위 12개, 실제 Node→Python 통합과 빌드 Electron→preload→main→Python 통합을 통과했다. Python 실행/종료·DATA spawn/소유 작업자 회귀는 9개다. 타입 검사·Electron/웹 빌드, OpenAPI/예시·계약 회귀 14개와 98개 도메인 참고 검사도 통과했다.

최신 dev efef441의 DATA 변경을 반영한 뒤 실제 Python 통합(프로파일 승인·취소·복구)과 OpenAPI/DTO 드리프트 검사를 다시 통과했다.

기존 Electron 스모크도 `--desktop-only`로 분리해 공개 preload 키·폴더/알람 선택·화면 흐름·재실행·정상 종료를 통과했다. 전체 `test:smoke` 최초 실행은 브라우저의 새 프로파일 버튼이 viewport 밖이라는 오류로 중단됐다. 변경 전 dev 대조에서는 해당 시나리오를 통과했으나 브라우저 종료 대기가 이어져 중단했다. 전체 브라우저 스모크의 안정적인 완주는 이번 검증에서 확인하지 못했으며 기능별 통합 결과와 구분한다.

## 검증 명령

```powershell
cd backend
python -m pytest
cd ../frontend
npm run test:model
npm run test:bridge:unit
npm run build
npm run build:web
$env:SHERLOG_PYTHON_EXECUTABLE = 'C:\your-project\backend\.venv\Scripts\python.exe'
npm run test:bridge
npm run test:bridge:electron
npm run test:smoke
# 기존 Electron 회귀만 실행
node tests/smoke.cjs --desktop-only
```

Node 단위 검사는 합성 자식의 잘못된 ready·시간 초과·health 실패·강제 종료·늦은 ready·동시 재시작과 IPC 위조를 검사한다. 실제 Python 검사는 설정/ETag·카탈로그·프로파일 검증/승인·작업 취소·중단 복구를, 실제 Electron 검사는 sandbox preload→main→API, 설정 보존·중복 앱·연결 실패/재시도를 확인한다. backend 회귀에는 부모 제어/EOF·DATA spawn·Windows 소유 작업자와 무관한 Python 생존 검사가 있다. 실제 설비 로그·키·사용자 DB는 사용하지 않는다.

### 기본 실행기를 사용하는 브리지 회귀 검증

S15P31B107-262에서 `npm run test:bridge`를 앱 진입점의 기본 실행기에 맞췄다. 개발 Python을 지정해 위 명령을 실행하거나, 조립한 Windows 번들 경로를 지정해 같은 검사를 실행한다.

```powershell
# frontend 폴더에서 실행
$env:SHERLOG_BACKEND_BUNDLE = (Resolve-Path ../.build/windows/backend).Path
npm run test:bridge
```

실제 프로파일 승인 후 합성 로그의 실행·타임라인·미니맵·사건을 고정 bridge로 조회한다. `20261006/submodule.log`의 2행과 Timestamp `2026-10-06T18:00:01.125`를 이벤트·원문 및 네이티브 CSV와 대조한다. 별도 날짜의 파싱 작업을 파일 대기 상태에서 취소하고 202 접수 뒤 cancelled 전환을 확인한다. 이어서 강제 종료와 stdin 정상 종료를 각각 재현해 재기동 후 PROCESS_INTERRUPTED·APP_SHUTDOWN, 완료 결과·원문 보존과 이력 삭제를 대조한다. 과거 번들 전용 결과 DB 주입은 제거했다. 실제 AI 어댑터 검증은 -228 범위다.

## FE -118의 네이티브 CSV 저장 확장 (2026-10-29)

[실제 결과 후속 FE 연결](RESULT_FOLLOWUP_INTEGRATION.md)은 JSON 연산 31개와 별개로 `exportTimeline`/`cancelTimelineExport`를 preload에 추가한다. 입력은 기존 overview path/query 타입이며 URL·세션·헤더·저장 경로를 받지 않는다. main의 trustedFrame 검사·네이티브 저장창·고정 loopback CSV 스트림·임시 파일 후 rename·동시 한 개·취소/종료 정리·10만 행/256MiB/125초 제한을 적용한다. AI 접수의 main HTTP 기한은 provider 준비 예산에 맞춰 130초다. 위 과거 구현 기록의 20개 연산 수는 당시 기준이며 실제 목록은 생성된 operationIds를 따른다. BE API·계산 완료 판정은 변경하지 않는다.

## 정상 기준 API 연결(-81, 2026-11-02)

이 브랜치는 API 계약·생성 타입의 구현 표시에 따라 listBaselines/createBaseline/previewBaseline/getBaseline을 기존 고정 IPC에 연결한다. 당시 총 39개 operationId였고(지금은 -82 · -83 · -187 비교 API를 더해 46개) 임의 URL·헤더·파일 접근은 열지 않는다. 비교 API 세 개도 같은 고정 IPC로 연결된다(-82 · -83 · -187). -196의 남은 비교 연결 및 -219 화면, -84 실제 분석 연동과 구분한다. 단위 bridge와 Node→Python→SQLite 검사·타입 검사 결과는 [정상 기준 API](BASELINES_API.md)에 연결한다.

## 등록 전 모듈 탐색 추가 (-252, MR !162 dev 병합 e8b230c)

discoverModules POST /api/modules/discover의 요청/응답 타입과 고정 IPC를 공유 계약에서 생성했다. 구현 operationId는 병합 당시 40개였다(2026-11-04 46개). selected_path/선택 target_date/선택 recent 외 필드·쿼리는 거부한다. FE 화면의 새 탐색 흐름 이전은 후속이며 현재 쓰는 inferPathTemplate/findPmCandidates는 유지한다. [카탈로그 API](CATALOG_API.md)를 따른다.

## 정상 기준·비교 API 연결 확인 (-196, 2026-11-04)

정상 기준 4개(-81 listBaselines/previewBaseline/createBaseline/getBaseline), 기준 대비 비교 compareBaseline(-82), 모듈 비교 compareModules(-83), 패치 전후 비교 comparePatches(-187)는 모두 계약에서 implemented이고, `npm run api:generate`가 만든 `operationIds`(46개)로 main이 같은 고정 IPC 채널을 등록한다. 따라서 이 작업에서 허용 목록이나 preload를 따로 손대지 않았다. 임의 URL·메서드는 그대로 열지 않는다.

| 완료 조건 | 근거 |
| --- | --- |
| 위 7개를 bridge로 호출 | `frontend/src/shared/api-types.ts`의 `operationIds`에 7개 모두 포함, `backend-ipc.ts`가 operationIds마다 채널 등록. -187 이름·경로는 계약(MR !215)에서 확정된 것만 사용 |
| 요청/응답 타입·오류 전달 일치, 허용 밖 operationId 거부 | `npm run api:check` 46개 계약 검사, `npm run test:bridge:unit` 16개 통과(목록 밖 이름 `toString`·잘못된 입력·승인되지 않은 호출자 `CALLER_NOT_ALLOWED` 거부 포함) |
| 실제 Node/Electron→Python 연동 | FE 실제 smoke가 최신 Python/FastAPI/SQLite로 호출해 통과: `test:comparisons:api`(compareBaseline·compareModules, [비교 FE 연결](COMPARISON_FRONTEND_INTEGRATION.md)), `test:patch:api`·`test:patch:ab`(comparePatches, -211 A/B 사이트 포함, [패치 FE 연결](PATCH_FRONTEND_INTEGRATION.md)), 정상 기준 4개는 `test:baselines:api`([정상 기준 FE 연결](BASELINE_FRONTEND_INTEGRATION.md)) |

2026-11-04 dev 8bb2555 기준으로 `api:check`·`test:bridge:unit`을 로컬(Windows, Node)에서 다시 돌려 통과했다. 실제 Electron smoke는 FE 담당 기록을 근거로 삼고 이 작업에서 다시 돌리지 않았다(`.build/windows/dev-python` 필요).

## AI 접속 설정 입력 · FE -278 (2026-11-04)

FE가 기존 암호화 읽기·기동별 stdin 주입을 사용하는 저장/삭제 IPC와 설정 카드를 추가했다. 병합 상태는 Jira·GitLab MR 기록을 따른다. read/save/delete 고정 채널은 기존 trustedFrame으로 제한하고 키를 응답하지 않는다. 암호화 불가 시 평문 저장을 거부하며 저장·삭제 후 엔진을 재시작한다. 진행 중 요청·접수/분석 작업을 확인해 변경을 막는다. 실제 Windows 암호화·재실행 복원·외부 창 거부와 모의 오류 검증, 전역 비동기 AI 작업 확인의 한계는 [AI 접속 설정](AI_CONNECTION_SETTINGS.md)에 기록했다. 46개 HTTP bridge·BE 계약·실행기는 변경하지 않았다.
