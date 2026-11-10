# 사용자 판단 저장 API

> 2026-10-30 · S15P31B107-90 · BE 1 이어진 · dev acabc5b 기준 구현·검증, dev 병합(80d64b9)

`POST /api/jobs/{job_id}/incidents/{incident_id}/feedback` (`appendFeedback`)는 사용자의 확인·관련 없음·메모·분류 수정을 `incident.feedback_json` 배열 끝에 보존한다. 코드 후보·원문 상태·AI 응답·기존 이력은 덮어쓰지 않는다. 실제 AI 제공자 없이도 확인·메모를 남길 수 있다.

## 입력과 응답

| 필드 | 규칙 |
| --- | --- |
| action | confirmed, irrelevant, note, classification_override 중 하나 |
| note | 선택·null 허용. 최대 2000자, 앞뒤 공백 제거. 명시한 문자열이 공백뿐이면 422. action=note일 때는 내용 필수 |
| analysis_id | 선택·null 허용. 지정하면 같은 작업·사건의 검증 완료 AI 요청이어야 함 |
| classification | 분류 수정에서만 core_error, anomaly, related_alarm, reference_alarm 중 하나. 다른 action에서는 생략/null |

서버가 `created_at`(UTC Z), `before`, `after`를 작성한다. 클라이언트는 이 값을 요청에 넣을 수 없다. `completed`, `failed`, `cancelled` 작업의 저장된 사건만 허용하며 진행 중 작업은 409 JOB_ACTIVE다. 실패·취소 작업의 부분 결과에서도 같은 규칙으로 기록한다.

성공은 **201 Feedback**과 `Cache-Control: no-store`다. `Location`은 기존 사건 상세 경로에 `#feedback-0`처럼 배열의 0부터 시작하는 위치를 붙인다. HTTP GET은 사건 상세 전체를 반환하며 해당 배열 위치에서 기록을 확인한다. 새 Feedback 조회 경로를 만들지 않는다.

```json
{"action":"confirmed"}
```

```json
{"action":"note","note":"해당 시점의 원문을 확인했습니다."}
```

```json
{"action":"classification_override","analysis_id":"server-analysis-id","classification":"reference_alarm","note":"사용자 검토 결과"}
```

분류 수정의 응답 형식 예시:

```json
{"action":"classification_override","note":"사용자 검토 결과","analysis_id":"server-analysis-id","before":"core_error","after":"reference_alarm","created_at":"2026-10-30T02:00:00Z"}
```

## AI 분류와 사용자 수정

AI 참조는 같은 job/incident, status=completed, 검증 schema/citations/numbers/claims 모두 passed, evidence_version=evidence-v1을 확인한다. 분류 수정은 selection 또는 selection_and_explanation 목적이며 원본에 유효한 4분류가 있어야 한다. note 등은 검증 완료 explanation 요청도 명시적으로 참조할 수 있다. 없는 요청·다른 작업/사건·진행 중·실패·취소·과거 검증 방식의 요청은 409 FEEDBACK_ANALYSIS_INVALID다.

분류 수정의 `before`는 **같은 analysis_id**에 남긴 직전 사용자 수정의 after이며, 이전 수정이 없으면 그 AI 요청의 원본 classification이다. `after`는 요청한 classification이다. 더 최신 AI가 생겨도 과거 AI에 대한 사용자 판단을 새 AI의 분류로 옮기지 않는다. 현재 AI 목록·분류 출처는 기존 -78 규칙을 유지한다. 확인함/관련 없음/메모는 before/after=null이고 AI 분류를 바꾸지 않는다.

## 중복·동시 요청과 보존

별도 클라이언트 요청 ID를 추가하지 않고 **직전 기록과 정규화한 action/note/analysis_id/수정할 classification이 같으면** 기존 Feedback과 Location을 201로 반환한다. 새 서버 시각이나 중복 행을 만들지 않는다. 서로 다른 판단이 사이에 있으면 같은 메모도 새 기록으로 추가한다. 네트워크 재시도 사이에 다른 요청이 들어간 경우까지 전역 중복 제거를 보장하지 않는다. FE는 저장 중 버튼을 비활성화하고 응답 뒤 사건 상세를 다시 조회한다.

같은 요청 두 번과 서로 다른 요청 두 번을 모두 단일 SQLite writer에서 처리한다. 대상 존재·작업 상태·AI 검증·현재 이력·before 계산·append를 BEGIN IMMEDIATE 한 트랜잭션에 묶어 이전 이력을 잃지 않는다. 원문 파일을 열거나 다시 파싱하지 않는다. 작업 삭제와도 같은 writer에서 직렬화되며 삭제 후 쓰기는 404다. CSV는 코드 근거를 읽으므로 내보내기 lease 중 사용자 판단 추가는 허용한다. 진행 중 AI도 취소하거나 재분류하지 않는다.

추가된 이력을 포함한 **동일 사건 상세 DTO**를 커밋 전에 같은 트랜잭션에서 검증한다. 상세의 전체 UTF-8 1MiB·근거 1000개·SQLite/Python 2초 조회 예산을 넘으면 503 QUERY_BUDGET_EXCEEDED로 전체 롤백한다. 최대 판단 기록은 사건당 1000개이며 한도 초과는 409 FEEDBACK_LIMIT_REACHED다. 이력 한도에 도달해도 직전 동일 요청의 재시도는 기존 기록을 반환한다. 잘못된 저장 이력·근거 없는 사건은 기존 500 INCIDENT_EVIDENCE_INVALID 규칙을 따른다.

판단 상세는 별도 메모리 캐시가 없고 항상 현재 DB를 읽는다. append 때문에 코드 요약·미니맵 캐시나 AI 분류만 사용하는 사건 목록 cursor를 무효화하지 않는다. Feedback은 사건 상세의 배열로 조회하며 사용자 상태와 AI 4분류는 화면에서 구분한다. 작업 자체를 삭제하면 같은 작업의 판단 이력도 기존 보존 정책에 따라 삭제된다.

## 연동과 검증

기존 API 계약·생성 목록·예시를 유지하며 새 고정 Electron 호출 `window.sherlog.backend.appendFeedback`을 추가했다. 구현 HTTP/bridge는 이 브랜치에서 34개다. 기존 FE 결과 화면은 사용자 판단을 읽기만 하며 실제 입력 버튼·분류 수정 UI 전환은 FE 후속이다. 실제 -77 후보 생성·-84 통합 실행·AI 품질 검증 완료를 뜻하지 않는다.

[HTTP·SQLite 회귀](../backend/tests/test_feedback_api.py)는 서버 시각·원문/AI/코드 보존, terminal/활성 작업, 입력 검증, 교차 작업/사건 AI 참조, 수정 전후 연결, 연속/비연속 중복, 동시 append·동시 분류 수정, 중간 실패/응답 예산 롤백, 최대 이력, 기존 cursor·캐시 유지, CSV lease·진행 중 AI·삭제 경합을 검증한다. 합성 사건·검증 보고서를 사용하며 실제 모델 성공으로 해석하지 않는다.

2026-10-30 Windows·Python 3.14.10에서 사용자 판단/사건/이력 119개, 공통 API 29개, 계약 회귀 14개, bridge 단위 16개·실제 Node→Python→SQLite 통합 1개와 타입 검사/Electron 프로덕션 빌드를 통과했다. 전체 백엔드 실행은 989개 통과·기존 OpenAPI 경로 기대 누락 1개 실패였으며 새 경로를 목록에 반영한 뒤 공통 API 29개를 재검증했다. slow 규모 검사 1개와 실제 분석·모델 품질/FE 입력 UI 검증은 후속이다.

```powershell
cd backend
python -m pytest tests/test_feedback_api.py tests/test_incidents_api.py tests/test_history_api.py
cd ..
python scripts/check_api_contract.py
python -m unittest discover -s scripts -p test_api_contract.py
cd frontend
npm run build
npm run test:bridge:unit
npm run test:bridge
```
