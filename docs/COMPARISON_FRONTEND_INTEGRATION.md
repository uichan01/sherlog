# 실제 히트맵·모듈 비교 FE 연결

기준일: 2026-11-03 · S15P31B107-220 · dev 4281ed7 반영

## 진입과 데이터

실제 분석 이력에서 결과를 연 뒤 좌측 **정상 기준** 또는 **모듈 비교** 메뉴로 이동한다. 홈·설정·검색의 결과 메뉴도 이미 열린 실제 결과 문맥으로 이동한다. 실제 결과가 없으면 기존 결과 필요 안내를 유지한다. 브라우저 개발 목업은 기존 합성 화면을 사용하며 실제 API 결과와 섞지 않는다.

`results/comparison-api/model.ts`가 고정 Electron bridge의 listJobs/listExecutions/listBaselines/getBaseline/compareBaseline/compareModules/getSource를 사용한다. renderer의 임의 HTTP·IPC, Python 실행 경로 변경은 없다. completed/full 작업만 선택하며 표시명은 설비·PM·날짜, 식별자는 서버 job_id/module_id/불투명 profile_version이다. 서버 커서 페이지를 사용한다.

## 히트맵

선택 작업과 같은 모듈·프로파일의 저장 기준을 고른 뒤 확인된 Recipe·PROC/POST가 같은 공정을 1~200개 선택한다. 페이지를 이동해 선택을 누적할 수 있다. 실행 × 항목(key, occurrence) 셀의 value·sigma·reason과 기준 warnings를 서버 응답 그대로 표시한다. 파라미터 열은 저장 기준과 API가 반환한 관측 회차를 사용하며 단위를 임의 생성하지 않는다.

0과 null을 구분한다. σ=0 기준의 zero_stddev는 값이 있어도 σ 계산 불가이며, missing_item·unit_mismatch 등은 설명과 원래 사유를 표시한다. 음/양 σ의 단계 색은 기존 토큰을 사용하고 값·단위·σ 글자를 함께 표시한다. 선택 상세에 저장 기준의 평균·표준편차·하한·상한을 표시하며 통계를 FE에서 재계산하지 않는다.

## 모듈 비교

작업별 확인된 Recipe·공정군 중 중복 없이 2~6개를 추가한다. -279부터 compareModules는 그룹마다 공정 목록을 받으므로, 비교 실행 때 model.ts가 그룹마다 listExecutions(recipe·process_type, 페이지 500)를 끝까지 읽어 그 작업의 해당 공정 전체(최대 500)를 보낸다. 그룹별 공정을 직접 고르는 선택기는 FE 후속이다. 같은 Recipe·공정 종류·프로파일을 요구하며 서로 다른 설비의 같은 PM 이름은 설비 식별번호·작업 ID로 구분한다. 중앙값/첫 그룹 기준을 선택한다. 평균에 어떤 표본을 포함할지는 BE가 판단하며 FE가 중단 공정을 섞어 평균을 계산하지 않는다.

mean_ms/reference_ms/delta_ms/delta_percent/sample_count/band/reason과 상위 4개 top_items를 그대로 표시한다. 모듈 비교 단위는 ms이며 모듈·날짜 간 공정군 평균 비교다. 파라미터·웨이퍼 1:1 비교라고 표시하지 않는다. null+reason을 0이나 정상으로 채우지 않고 none/orange/red/unavailable에 글자 판정을 함께 제공한다.

## 근거와 비동기 상태

현재 비교 응답에는 셀 측정 이벤트 또는 그룹 평균의 기여 표본 참조 목록이 없다. 이 빈틈을 합성 인용으로 메우지 않는다. 히트맵 선택 상세에서 대상 실행의 시작/종료와 기준 항목 sample_refs의 원문을 별도 탐색한다. 그룹 선택 상세에서는 같은 범위의 paired/SUCCESS 실행 시작 원문을 탐색한다. 이는 **실행 경계·학습 문맥**이며 선택 Step/파라미터 측정값 또는 평균 전체의 직접 근거가 아니라는 안내를 표시한다.

원문은 job_id+event_id로 getSource를 조회하며 파일 유실·변경·권한·조회 예산 오류를 성공이나 빈 정상 결과로 바꾸지 않는다. 입력 변경 시 이전 비교·선택 셀·원문을 초기화한다. 요청 일련번호로 낡은 결과를 무시하고 중복 클릭을 막는다. 셀 변경·해제·화면 이탈 뒤 늦은 원문도 무시한다. 오류 때 선택은 보존하고 사용자가 같은 조회/비교 버튼으로 재시도한다. 자동 재전송은 없다.

## 실행과 검증

```powershell
cd frontend
npm run build
npm run build:web
npm run test:model
npm run test:baselines:api
npm run test:comparisons:api
```

비교 smoke는 직전 기준 smoke의 실제 S1 합성 분석 결과를 별도 사용자 데이터로 복사해 최신 Python 백엔드로 비교한다. 복사본의 결과 경로만 변경하며 원본 사용자 DB·실제 로그는 수정하지 않는다. 실행 증빙은 Git 제외 경로 test-results에 저장한다.

최종 실행 결과와 미확인 항목은 아래 검증 기록에 구분한다. 패치 비교·파라미터 기준 항목 작성·사건 반복 수/순위 표시·AI 연결은 이 작업에 포함하지 않는다. Figma 재구현이 아니라 기존 컴포넌트/토큰을 사용한 실제 API 입력·결과 화면이며 초기 목업과 배치·필드 수가 다르다.


## 검증 기록

- 최종 타입 검사(45 implemented operation)·Electron 빌드·웹 빌드 통과. 기존 Vite 설정/청크 크기 경고는 남아 있다.
- 전체 모델 회귀는 초기 비교 테스트 7개를 포함해 255개 통과했다. 이후 보완한 비교 모델 전용 10개를 다시 통과했다. null/reason, 범위·중복·2~6그룹·200실행 한도, 커서, 실패 후 입력 보존, 결과/원문 응답 순서, StrictMode 재초기화, 파라미터 다중 관측 회차를 모의 응답으로 검증했다.
- 최신 실행기로 S1 실제 분석 완료(실행 21개, 기존 사건 6개)를 확인했다. 기준 smoke는 이전 파라미터 미지원 문구를 기대해 한 번 실패했고 기대값 수정 후 단독 실행을 다시 통과했다. 기준 표본 2개·항목 10개 저장/선택, 기준 적용 공정 11개·duration 사건 11개·원문 근거 검증을 확인했다. 전체 명령의 최초 실패를 성공으로 바꾸어 기록하지 않는다.
- 최종 `npm run test:comparisons:api` 통과: 실제 Electron→preload/main→최신 Python/FastAPI/SQLite로 compareBaseline/compareModules를 호출했다. 완료 작업 2개의 동일 Recipe/PROC 그룹, median/first 전환, 기준 선택/공정 체크/입력 변경 무효화, 히트맵 Enter 선택과 실행 시작·그룹 실행 원문 조회, 실행 결과 복귀를 확인했다. 원본 사용자 폴더가 아닌 합성 결과 복사본만 사용했다.
- 실제 비교 화면을 라이트·다크 토큰으로 캡처했다. 모달 뒤 헤더 테마 버튼 클릭 검증은 아니다. 1440/1000 너비에서 문서 가로 넘침과 표 머리글 겹침 검사를 통과했다. 긴 실행 ID의 줄바꿈과 같은 설비/PM/날짜 작업의 짧은 ID 표시를 보완했다.
- 증빙: frontend/test-results/comparison-api-smoke.json, comparison-heatmap-light.png, comparison-heatmap-dark.png, comparison-modules.png. 모두 Git 제외다.

실제 설비 데이터·대규모 API 예산 초과·서로 다른 모듈의 실데이터 비교·실제 API 장애·파라미터 기준의 실제 센서 데이터·브라우저 실제 API는 미확인이다. red/orange/unavailable 모든 경계값의 정답성은 BE 계약/검증 범위이며 FE는 응답값을 재계산하지 않는다. Figma 수치 일치 검증은 이번 범위가 아니다.

현재 브랜치는 feat/S15P31B107-220-comparison-api-ui다. dev 반영용 로컬 병합 커밋 64927a8에서 테스트 충돌 2개를 양쪽 변경을 보존해 해결했다. 새 비교 구현·테스트·문서는 미커밋 로컬 변경이며 추가 푸시·MR·dev 병합은 하지 않았다. 216번 별도 로컬 커밋 7317c65는 포함하지 않았다.


## MR 준비 시 최신 dev 반영

2026-11-03: dev 944ca5b의 다른 담당자 패치 비교 UI를 a43f9ac로 반영했다. App·결과 메뉴·package.json 충돌에서 패치 메뉴/실제 미연결 안내·패치 테스트를 보존하고 220번 실제 비교는 계속 활성화했다. 반영 후 전체 모델 262개·타입 검사·Electron/웹 빌드를 통과했다. 실제 비교 smoke는 페이지 전환 전 숨은 메뉴 선택 및 서버 조회 전 선택기 조작의 두 대기 조건을 보완한 뒤 통과했다. 제품의 비활성 상태를 강제 클릭하거나 검증을 생략하지 않았다. MR·CI·병합 상태는 GitLab 및 Jira 기록을 따른다.
