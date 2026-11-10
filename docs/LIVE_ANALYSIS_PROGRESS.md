# 실제 분석 진행 표시 — S15P31B107-214

> 2026-11-02 · 기준 dev 39f89d3 · feat/S15P31B107-214-live-analysis-progress

## 구현

새 분석 확인·접수 화면과 실제 상태 화면에서 실행기 미연결을 가정하던 고정 문구를 제거했다. 서버가 queued/awaiting_executor를 반환할 때만 연결 대기를 안내한다. 접수 결과가 불확실하면 중복 POST하지 않고 홈 이력 또는 반환된 ID로 확인한다.

실제 getJob 응답의 상태·stage·progress·files_done/files_total/lines_read/has_issues로 진행을 표시한다. 정상 기준 비교·AI 호출은 추가하지 않았다.

| 서버 단계 | 화면 단계 |
| --- | --- |
| catalog | 로그 파일 확인 |
| process_files, parsing | 로그 읽기·파싱 |
| analysis | 공정·특이사항 분석 |
| saving | 결과 저장 |

완료·실패·취소 상태가 단계값보다 우선한다. 완료만 전체 단계 완료로 표시하며, 실패/취소는 도달한 단계와 이후 미확인을 구분한다. 알 수 없는 단계는 처리 중으로 표시하고 임의로 단계를 완료하지 않는다. 진행률을 시간으로 보간하거나 예상 소요 시간을 만들어내지 않는다. 미제공 집계는 0이 아닌 '집계 전'으로 표시한다.

기존 1.5초 상태 조회, 읽기 중복 방지, 종료/연결 실패 시 자동 조회 중단, 취소 확인·응답 경합 방어는 유지한다. 짧은 단계는 조회 사이에 종료될 수 있으며 모든 중간 단계를 봤다고 주장하지 않는다. 연결 실패 시 마지막 확인값 표시임을 안내한다. 파일 상세와 커서는 별도 수동 조회다.

기존 테마 토큰·Lucide 아이콘을 사용하고 단계 상태는 아이콘과 글자로도 구분한다. 새 의존성·API·BE 코드·DDL 변경은 없다.

## 파일과 명령

- analysis-progress/backend/progress.ts: 서버 상태의 표시 규칙
- LiveProgress.tsx/style.css: 실제 진행 막대·단계·집계·진단 안내
- BackendJobScreen.tsx: 상태 표시·정보 접기·이력 안내
- analysis-confirmation/backend/BackendConfirmationSummary.tsx: 실제 실행기 기준 시작 안내

frontend에서 npm run dev로 실행한다. npm run test:live-executor 또는 기존 npm run test:jobs:api가 실제 실행기 연동을 검사한다. 과거 awaiting_executor 전용 smoke는 이 새 경로로 교체했으며, 미설정 실행기/전송 실패/취소 경합은 job-api.test.mjs의 모의 응답 검증으로 유지한다. npm run test:model, npm run build, npm run build:web도 실행한다.

실제 연동에는 .build/windows/dev-python/python.exe 또는 SHERLOG_PYTHON_EXECUTABLE이 필요하다. 테스트는 test-results의 별도 사용자 데이터와 생성기 S1 합성 로그를 사용한다. 저장 결과를 DB에 미리 삽입하지 않으며 실제 사용자 설정·DB·설비 로그를 사용하지 않는다.

## 검증 기록

- 모델 테스트 전체 236개 통과. 상태 모델과 단계 표시 11개에서 중복 접수/응답 불확실/늦은 응답/조회 간격/취소/파일 커서/알 수 없는 단계/실패·취소 표시를 확인했다.
- 타입 검사와 Electron·웹 빌드 통과. 공통 실행기 진입점 python -m api를 Electron이 실제로 시작한다.
- 실제 UI: 로그 선택 → 승인 프로파일의 현재 표본 검증 → 비교 없이 확인 → 동의·분석 시작 → getJob 상태 조회 → 완료 100 → 파일 목록 → 저장 결과를 확인했다.
- 관측한 서버 응답은 parsing/catalog 0, parsing/parsing 0·30, analyzing/analysis 50, completed/saving 100이다. 첫 실행에서는 saving 80을 놓쳤으며, 최신 dev 64dc15c 통합 후 재검증에서는 analyzing/saving 80도 실제 관측했다. 서버 값만 표시한다.
- 이 실행의 생성기 S1 결과는 파일 175개·관측 행 6,823개, 실행 21개·사건 8개였다. 이는 해당 합성 입력의 결과이며 일반 설비 수치가 아니다.
- 실제 결과의 실행 상세·타임라인·이벤트 원문·사건 선택을 읽기 전용으로 확인했다. 빈 날짜를 실제 실행기로 처리한 failed 작업에서도 진행 실패와 빈 결과가 표시되는 것을 확인했다.
- 실제 S1 재분석 중 서버 취소→cancelled, 취소 버튼 비활성화, Escape 후 취소 버튼 포커스 복귀와 1440/1000px 가로 넘침 없음을 확인했다.
- 스크린샷/응답 증빙은 Git 제외 test-results/live-progress-*.png, live-result-*.png, live-executor-smoke.json, live-results-review.json이다.

## 215번 결과 화면 검증 준비

실제 생성 결과의 목록/실행 상세/타임라인/원문/사건 선택과 실제 실패 작업의 빈 결과를 확인했다. 결과 화면 자체에는 여전히 '현재 통합 실행기는 미연결이에요'라는 오래된 고정 문구가 남아 있다. 이 파일은 214번 범위에서 수정하지 않았으며 215번의 별도 작업 단위에서 정리한다. AI 제공자·정상 편차 비교·전체 결과 오류 주입/재시도·목표 PC 성능·설치 패키지는 미검증이다. 214번의 진행 화면 구현 완료와 215번 전체 완료를 구분한다.
