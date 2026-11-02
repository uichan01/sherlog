# 사건 상세 사용자 판단 입력

2026-11-02 · [S15P31B107-218](https://ssafy.atlassian.net/browse/S15P31B107-218) · 기준 dev `d796c76` 통합 · `feat/S15P31B107-218-incident-feedback`

FE 구현·로컬 검증 완료. 최종 병합 상태는 Jira와 GitLab MR에서 확인한다. BE/API/DDL·실제 분석 실행기·AI 제공자는 변경하지 않았다.

## 화면과 동작

실제 저장 결과 → **실제 이상 분석 열기** → 사건 선택 → **사용자 판단**.

- **확인함**, **관련 없음**, **메모 저장**은 각기 별도 기록이다. 미전송 메모를 확인함/관련 없음 버튼으로 함께 보내거나 지우지 않는다.
- 메모는 앞뒤 공백을 제거해 1~2000자로 검증한다. 빈 제출에는 입력 오류와 포커스를 제공한다. 서버의 Python 문자열 길이와 같이 Unicode 코드 포인트로 세며 이모지도 같은 기준을 적용한다. HTML의 UTF-16 입력 한도는 4000으로 두되 제출 한도는 2000자다.
- 최근 확인/관련 없음 판단을 텍스트로 표시한다. 기록 목록에는 action의 한글 이름, 서버 작성 시각, 메모를 최신순으로 표시한다. 원문 줄바꿈은 유지하고 HTML은 실행하지 않는다.
- 기존 classification_override 기록은 수정 전후와 AI 요청 ID를 읽기만 한다. 새 분류 수정 입력 UI는 이번 범위에 포함하지 않는다.
- 서버의 작업 상태와 사건 이력을 함께 조회한 뒤 `completed`, `failed`, `cancelled`만 저장할 수 있다. 대기/실행 중 작업은 안내와 비활성 버튼을 표시한다. 조회 실패 시에도 확인되지 않은 상태로 쓰지 않는다.
- 저장 중 중복 클릭·메모 수정을 차단한다. 키보드 버튼/메모 조작, 라이트·다크와 공통 디자인 토큰을 사용한다.

## API와 상태 처리

기존 생성 타입·고정 IPC를 그대로 사용한다.

```typescript
// 확인함/관련 없음에는 메모나 AI ID, 시각을 임의로 넣지 않는다.
appendFeedback({path:{job_id,incident_id},body:{action:'confirmed'}})
appendFeedback({path:{job_id,incident_id},body:{action:'irrelevant'}})
appendFeedback({path:{job_id,incident_id},body:{action:'note',note}})
// 응답 뒤 현재 사건 상세를 반드시 다시 조회한다.
getIncident({path:{job_id,incident_id}})
```

- `getJob`의 현재 종료 상태를 확인하고, 저장 후 `getIncident`의 이력에 서버 응답이 실제 포함됐는지 확인한 다음에만 성공을 알린다. 로컬 낙관적 append나 localStorage 메모 저장은 없다.
- POST 성공 뒤 GET 실패는 저장 완료로 단정하지 않는다. 저장 응답을 받았다는 사실과 재조회 필요를 안내하고 입력을 유지한다. **판단 이력 새로고침**으로 서버를 확인한 뒤 명시적으로 다시 제출할 수 있다. POST는 자동 재전송하지 않는다.
- 저장 실패·조회 실패는 입력과 마지막으로 확인한 이력을 보존한다. 갱신 필요를 표시하고 쓰기는 재조회 성공 전까지 막는다. `JOB_ACTIVE`, 삭제/404, 판단 한도, 처리 예산, 연결·검증 오류를 안내한다.
- 연속 동일 요청의 중복 제거는 BE의 직전 기록 정책을 따른다. 임의 클라이언트 중복 제거로 다른 사용자의 기록을 숨기지 않는다.
- 사건별 컴포넌트/모델을 분리하고 닫기·사건 전환 후 늦은 응답은 현재 화면을 변경하지 못하게 한다. 화면을 떠나더라도 이미 보낸 저장 요청은 서버에 반영될 수 있으며 재진입 시 현재 서버 이력을 읽는다.
- 코드 후보·관측 근거·원래 AI 분류와 AI 요청 이력은 변경하지 않는다. 자동 AI 호출도 없다.

구현은 `results/backend/IncidentFeedback.tsx`, `feedbackModel.ts`, `feedback.css`이며 기존 `FollowupScreens`의 읽기 전용 JSON 영역을 대체한다. 브라우저의 기존 목업 결과 화면은 세션 판단 흐름을 유지한다.

## 검증

`frontend`에서 실행한다. 실제 연동 테스트는 `.build/windows/dev-python/python.exe` 또는 `SHERLOG_PYTHON_EXECUTABLE`이 필요하다.

```powershell
npm run test:model
npm run build
npm run build:web
npm run test:feedback
npm run test:feedback:api
```

- **통과:** 모델 229개(사용자 판단 11개 포함), 타입/40개 API 계약, Electron·웹 빌드.
- **실제 API 통과:** 격리 합성 사건을 저장한 새 userData에서 Electron→preload/main→Python→SQLite로 확인함/관련 없음/메모 저장, 서버 시각·연속 동일 판단 중복 제거, 저장 후 상세 확인, 다른 사건 재선택·앱 재실행 복원, Unicode 2000자 경계. 저장 전후의 코드 수치·원문 근거·AI 분류·AI 요청 ID가 같은지 대조했다. HTML처럼 보이는 메모는 텍스트로 표시되며 script 노드가 생기지 않는다. 라이트·다크/1440·1000px도 확인했다.
- **모의 응답 UI 통과:** 키보드 메모 저장·빈 메모 오류/포커스, 저장 중 입력 차단, POST 실패·POST 성공 후 조회 실패에서 입력 유지·명시적 재조회·자동 재전송 없음, 진행 중/실패/취소 상태, 다른 사건의 늦은 응답 차단, 640px 화면·테마. 현재 상태와 POST 거부 경합·잘못된/부분 응답·dispose/StrictMode는 모델 테스트로도 확인했다.
- **기존 테스트 픽스처 보완:** `seed-result-api.py`의 과거 pm DB 열을 module_id와 equipment_id/pm config로 갱신했다. 원래 -163에서 바뀐 현재 스키마를 사용하는 합성 테스트 데이터만 고쳤고 사용자 DB·BE 코드는 바꾸지 않았다.
- **기존 전체 회귀 제약:** `npm run test:results:followup`은 사건 목록·AI 이력/실패·근거·미니맵·CSV·테마 검증을 통과한 뒤 `navigation-flow.cjs:9`의 모듈 비교 버튼 비활성 기대에서 실패했다. 현재 앱에서 해당 버튼이 활성인 기존 동작과 테스트의 기대가 다르며, 이번 변경은 App/네비게이션을 건드리지 않았다. 전체 명령 통과로 표시하지 않는다.
- **미확인:** 실제 실행기(-84)로 새로 만든 분석 사건, 실제 설비 로그·AI 제공자·새 설치 패키지. 실패/취소 작업 입력 허용과 JOB_ACTIVE 경합은 이번 검증에서 모델/목업이며 별도 실제 분석 실행을 완료했다고 보지 않는다.

결과 JSON·스크린샷은 Git 제외 경로 `frontend/test-results/incident-feedback*`에 둔다. 테스트 전용 브라우저 하네스는 실제 API의 실패 대체물로 사용하지 않는다. 실행 중인 사용자 Electron/설정은 테스트가 재시작하거나 수정하지 않는다.
