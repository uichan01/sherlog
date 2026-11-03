# 실제 패치 전후 비교 FE 연결

2026-11-03 · S15P31B107-221 · 로컬 구현·검증 기록. 병합 완료 기록이 아니다.

## 진입과 입력

Electron에서 실제 저장 결과를 열고 좌측 **패치 비교**를 선택한다. 완료한 전체 분석(completed/full) 목록에서 A와 B를 고른 뒤 **패치 비교 실행**을 누른다. 같은 module_id의 서로 다른 분석만 허용하며 설비 식별번호·PM·날짜·작업 ID를 함께 표시한다. 프로파일이 달라도 서버가 허용하면 비교하되 변경 경고를 표시한다.

고정 bridge의 listJobs, comparePatches, getJob만 사용한다. 요청은 `{before_job_id, after_job_id}`이며 HTTP 경로·생성 타입·BE 계산은 변경하지 않았다. 계약은 [정상 기준·비교 API](BASELINES_API.md)의 패치 전후 비교 절을 따른다.

## 표시 범위

- 사건: 저장된 규칙 후보 묶음별 반복 횟수. 일반 원문 이벤트 전체의 추가·삭제·순서 비교나 AI 최종 분류가 아니다.
- 알람: PM·알람 ID별 ACT~CLR 구간 횟수. 실행당 비율로 환산하지 않는다.
- 수행 시간: Recipe와 PROC/POST, 항목 key/occurrence별 paired·SUCCESS 공정의 평균 ms·표본 수·A 대비 차이와 서버 색상 등급을 표시한다.
- added/removed/increased/decreased/same을 한국어로 구분한다. null은 0으로 바꾸지 않고 계산 불가와 reason을 표시한다. profile_changed 및 목록 500개 절단 경고를 보존한다. 요약 숫자는 반환된 목록 기준이다.
- 비교 집계 응답에 행별 원문 이벤트 참조가 없어 A/B 원본 분석으로 이동해 기존 사건·실행·원문 탐색을 사용한다. 집계 수치의 직접 측정 근거 링크로 꾸미지 않는다.

기존 패치 목업 화면은 시연 경로에 남겨 두었다. 실제 결과 화면에는 파라미터 그래프·순서 변화·실행당 오류율 등 API가 제공하지 않는 값을 섞지 않는다. 관측 차이가 패치 원인·책임을 확정하지 않는다.

## 상태와 화면

분석 선택·A/B 교환·목록 재조회/페이지 변경 시 이전 비교를 비운다. 페이지를 옮겨도 선택한 A/B는 유지한다. 늦은 응답과 해제된 화면의 응답을 무시하고, 실행 중 중복 요청을 막는다. 오류 후 선택을 유지하며 사용자가 재실행한다. 원본 분석 이동 전 ID·모듈·프로파일·날짜·완료 상태를 다시 조회해 확인한다.

기존 Card·Button·Badge·Select와 레이아웃을 재사용하고 실제 화면 범위에서만 테마 토큰을 적용한다. 전역 토큰과 목업 시안은 변경하지 않는다. 표는 내부 스크롤을 사용한다. 선택창 이름은 선택 결과에 따라 바뀌지 않도록 명시적으로 연결한다.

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

- 현장 설비 데이터와 -211 site A/B 정답 세트는 이번 시나리오에 사용하지 않았다. S3/S5 합성 로그의 실제 실행기/HTTP/IPC/renderer 연동 검증이다.
- 서버의 실제 profile_changed·절단·장애 응답은 주입하지 않았다. 해당 처리는 모델 테스트로 확인했다. 대량 목록 페이지도 모의 응답으로 확인했다.
- 브라우저 빌드는 확인했으나 실제 비교 API는 Electron bridge 기반이다. 웹에서 실제 비교 동작을 확인했다고 주장하지 않는다. Windows 배포 패키징은 이번 범위에서 재검증하지 않았다.
- AI 제공자 호출, 파라미터 비교 그래프, 이벤트 순서 비교와 행별 직접 근거 계약은 후속이다.

## 변경 위치와 작업 상태

- results/patch-comparison/backendModel.ts: 실제 비교 상태와 요청 검증
- results/patch-comparison/BackendPatchComparisonScreen.tsx, backend.css: 실제 화면
- results/backend/BackendResultWorkspace.tsx, App.tsx: 결과 메뉴 진입·원본 분석 복귀
- tests/patch-api.test.mjs, generate-patch-api.py, patch-api-smoke.cjs: 모델 및 실제 합성 검증

브랜치: feat/S15P31B107-221-patch-api-integration. 변경은 검토 가능한 로컬 상태로 남긴다. 이번 작업에서 커밋·푸시·MR 생성·병합은 하지 않았다.
