# 실제 패치 전후 비교 FE 연결

2026-11-04 · S15P31B107-221은 MR !219 / dev 6702873에 병합됐다. S15P31B107-273의 WARN·ERROR 확장은 아래 로컬 구현·검증 기록이며 아직 미병합이다.

## 진입과 입력

Electron에서 실제 저장 결과를 열고 좌측 **패치 비교**를 선택한다. 완료한 전체 분석(completed/full) 목록에서 A와 B를 고른 뒤 **패치 비교 실행**을 누른다. 같은 module_id의 서로 다른 분석만 허용하며 설비 식별번호·PM·날짜·작업 ID를 함께 표시한다. 프로파일이 달라도 서버가 허용하면 비교하되 변경 경고를 표시한다.

고정 bridge의 listJobs, listExecutions, comparePatches, getJob만 사용한다. -280부터 요청은 `{before: {executions}, after: {executions}}`이며, 화면은 지금처럼 A/B 분석(날) 두 개를 고르고 비교 때 backendModel.ts가 각 날의 process 전체(listExecutions, 페이지 500, 최대 500)를 보낸다. 공정을 직접 고르는 선택기는 FE 후속이다. 응답 검사는 날 수 1·고른 공정 수로 한다. 이전에는 `{before_job_id, after_job_id}`였으며 HTTP 경로·생성 타입·BE 계산은 변경하지 않았다. 계약은 [정상 기준·비교 API](BASELINES_API.md)의 패치 전후 비교 절을 따른다.

## 표시 범위

- 사건: 저장된 규칙 후보 묶음별 반복 횟수. 일반 원문 이벤트 전체의 추가·삭제·순서 비교나 AI 최종 분류가 아니다.
- 알람: PM·알람 ID별 ACT~CLR 구간 횟수. 실행당 비율로 환산하지 않는다.
- WARN·ERROR 로그: events의 PM·Submodule·수준·문장 템플릿별 줄 수와 A/B 변화를 별도 표에 표시한다. 알람 줄과 INFO는 제외되며, 사건으로 묶이지 않은 WARN도 포함될 수 있다. 패턴 수와 줄 수를 구분하고 서버가 반환한 큰 변화 순서를 유지한다.
- 수행 시간: Recipe와 PROC/POST, 항목 key/occurrence별 paired·SUCCESS 공정의 평균 ms·표본 수·A 대비 차이와 서버 색상 등급을 표시한다.
- added/removed/increased/decreased/same을 한국어로 구분한다. null은 0으로 바꾸지 않고 계산 불가와 reason을 표시한다. profile_changed 및 incidents_truncated/alarms_truncated/events_truncated 목록 500개 절단 경고를 보존한다. 잘린 목록은 전체 종류 수와 변화가 큰 최대 500종류만 반환됐음을 안내한다. 요약 숫자는 반환된 목록 기준이다.
- 비교 집계 응답에 행별 원문 이벤트 참조가 없어 A/B 원본 분석으로 이동해 기존 사건·실행·원문 탐색을 사용한다. 집계 수치의 직접 측정 근거 링크로 꾸미지 않는다.

기존 패치 목업 화면은 시연 경로에 남겨 두었다. 실제 결과 화면에는 파라미터 그래프·순서 변화·실행당 오류율 등 API가 제공하지 않는 값을 섞지 않는다. 관측 차이가 패치 원인·책임을 확정하지 않는다.

## 상태와 화면

분석 선택·A/B 교환·목록 재조회/페이지 변경 시 이전 비교를 비운다. 페이지를 옮겨도 선택한 A/B는 유지한다. 늦은 응답과 해제된 화면의 응답을 무시하고, 실행 중 중복 요청을 막는다. 오류 후 선택을 유지하며 사용자가 재실행한다. 원본 분석 이동 전 ID·모듈·프로파일·날짜·완료 상태를 다시 조회해 확인한다.

기존 Card·Button·Badge·Select와 레이아웃을 재사용하고 실제 화면 범위에서만 테마 토큰을 적용한다. 전역 토큰과 목업 시안은 변경하지 않는다. 표는 내부 스크롤을 사용한다. 선택창 이름은 선택 결과에 따라 바뀌지 않도록 명시적으로 연결한다.

2026-11-05 실제 화면은 기존 합성 시안의 정보 구조와 시각 규칙을 적용했다. A/B 선택과 실행 도구는 결과 화면 상단에 항상 유지해 별도 선택 화면으로 이동하지 않고 같은 화면에서 대상을 바꿔 다시 비교한다. 비교 결과에서는 A/B 대상, 공정당 ERROR 관측, 사건·WARN/ERROR 변화, 알람·오류 빈도, 수행 시간 그래프와 표를 실제 `comparePatches` 응답으로 표시한다. 그래프는 서버가 반환한 공정·Step 평균을 항목 순서대로 연결한 것으로 개별 실행 파라미터 그래프가 아니다. 패치 비교 응답에 없는 행별 파일·시각 근거와 AI 원인 요약은 생성하지 않으며, A/B 원본 분석 이동으로 기존 사건별 AI 설명과 원문 근거를 확인한다. 선택·A/B 교환·원본 이동과 비교 요청 계약은 유지한다.

## 검증

frontend에서 실행한다.

```powershell
npm run test:model
npm run build
npm run build:web
npm run test:patch:api
```

실제 확인:

- 전체 모델 테스트 270개 통과. 패치 API 모델 테스트 8개는 오류·늦은 응답·중복 호출·페이지/선택 보존·프로파일 경고·null 사유·원본 상태 검사를 모의 응답으로 검증했다.
- 타입 검사·생성 API 46개 계약 검사·Electron 빌드·웹 빌드 통과. 웹 빌드에는 기존 Vite 설정 형식 및 큰 번들 경고가 있다.
- test:patch:api는 격리된 userData/결과 폴더와 S3/S5 합성 로그를 만든다. 프로파일 등록·검증·승인, 실제 실행기 분석 두 건 완료 후 comparePatches를 호출하고 화면의 사건 2종·알람 5종·수행 시간 15개 항목을 응답과 대조했다.
- 같은 분석 차단, 키보드 Enter로 비교, A/B 교환 후 결과 초기화·역방향 변화, B 원본 분석 이동·결과 복귀, 라이트/다크 테마와 1440/1000 너비를 검증했다. 다크 테마 제목 배경도 패널 토큰과 대조한다.
- 결과는 무시되는 frontend/test-results/patch-api-smoke.json 및 patch-api-light.png, patch-api-dark.png에 남긴다. 실제 설비 로그나 기존 결과 DB를 사용하지 않는다.

미확인/제한:

- 현장 설비 데이터는 미확인이다. 초기 -221은 S3/S5를 사용했고, -273은 아래 기록처럼 -211 site A/B 정답 검증을 추가했다.
- 서버의 실제 profile_changed·절단·장애 응답은 주입하지 않았다. 해당 처리는 모델 테스트로 확인했다. 대량 목록 페이지도 모의 응답으로 확인했다.
- 브라우저 빌드는 확인했으나 실제 비교 API는 Electron bridge 기반이다. 웹에서 실제 비교 동작을 확인했다고 주장하지 않는다. Windows 배포 패키징은 이번 범위에서 재검증하지 않았다.
- AI 제공자 호출, 파라미터 비교 그래프, 이벤트 순서 비교와 행별 직접 근거 계약은 후속이다.

## 변경 위치와 작업 상태

- results/patch-comparison/backendModel.ts: 실제 비교 상태와 요청 검증
- results/patch-comparison/BackendPatchComparisonScreen.tsx, backend.css: 실제 화면
- results/backend/BackendResultWorkspace.tsx, App.tsx: 결과 메뉴 진입·원본 분석 복귀
- tests/patch-api.test.mjs, generate-patch-api.py, patch-api-smoke.cjs: 모델 및 실제 합성 검증

기반 -221은 dev 병합 완료다. 후속 브랜치 feat/S15P31B107-273-patch-event-comparison의 변경은 검토 가능한 로컬 상태다. -273 커밋·푸시·MR 생성·병합은 하지 않았다.


## WARN·ERROR 확장 검증 (2026-11-04, S15P31B107-273)

최신 dev 1ac6d99의 생성 타입과 comparePatches.events를 그대로 사용한다. presentation.ts에서 변화 이름·절단 안내와 반환 패턴 요약을 제공한다. 전역 디자인 토큰과 BE/API 계약은 변경하지 않았다.

- 전체 모델 272개 통과(패치 모델 10개). events의 5종 change·서버 순서·0 횟수·복사 보존, 입력 변경 초기화, 빈 events, events_truncated:1182 안내를 모의 응답으로 확인했다.
- 타입·생성 API 46개 검사, Electron·웹 빌드 통과. 기존 Node 모듈 형식 및 Vite 설정/큰 번들 경고는 남아 있다.
- `npm run test:patch:ab` 통과. test-results 안에서 generate_site.generate_ab(PM1, 1일, seed42)를 실행하고 실제 Electron/Python으로 A/B 분석을 각각 완료했다. 같은 module_id에 대해 각 접수 전에 A/B 설정 경로를 저장했으며, 결과 DB에 정답을 주입하지 않았다.
- B/truth/patch_diff.json의 4개 차이를 API와 화면에 대조했다: Submodule12 WARN 0→31줄, 알람 0164034의 구간 2→5건(+3), TEST_RCP_02 PROC Step 2 및 전체 공정 평균 각각 +60000ms. 정답에 없는 알람/로그 항목은 same, 나머지 시간 차이는 0으로 확인했다.
- A/B 실제 반환 목록: 로그 패턴 1종류, 사건 0종류, 알람 3종류, 시간 42항목. 사건이 없어도 WARN 변화가 독립적으로 표시됐다.
- S3/S5 기존 smoke도 통과: 로그 패턴 21종류, 사건 2종류, 알람 5종류, 시간 15항목. 새 로그 표의 모든 셀을 API 응답과 대조했다.
- 두 smoke에서 동일 작업 차단·Enter 비교·A/B 교환 시 로그 표 초기화와 역방향 변화·원본 분석 복귀·라이트/다크 패널 배경·1440/1000 문서 넘침을 확인했다.
- 증빙: frontend/test-results/patch-ab-smoke.json, patch-ab-light.png, patch-ab-dark.png 및 patch-api-smoke.json. 합성 로그·결과 DB·스크린샷은 Git 제외다.

절단 500종류·서버 장애·프로파일 변경 경고는 모의 모델 검증이며 실제 서버에서 해당 조건을 강제 생성하지 않았다. 5종 change 중 S3/S5 및 A/B에서 관측된 값은 실제로 확인하고 나머지는 모델 응답으로 검증했다. Windows 배포 패키지·현장 설비 데이터·웹 실제 API는 이번에 확인하지 않았다. 로그 순서/INFO 전체/파라미터 그래프와 집계 행별 직접 근거 참조는 후속이다.
