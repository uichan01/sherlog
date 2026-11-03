# 히트맵·모듈 비교 FE 연동 준비

기준일: 2026-11-03 · S15P31B107-220 · 최초 dev 4f027c5 / 안내 수정 기준 dev 3923942

## 최초 준비 당시 상태 (아래 실제 연동 결과로 갱신)

222번 키보드·포커스 개선은 MR !194로 dev에 병합됐다. 220번은 별도 브랜치 `feat/S15P31B107-220-comparison-api-ui`에서 시작한다. 기존 216번 로컬 커밋 7317c65는 포함하지 않는다.

Jira -82·-83·-196은 아직 해야 할 일이며, 최신 저장소의 비교 operation도 `x-implementation: planned`다. `frontend/src/shared/api-types.ts`와 고정 preload/bridge에는 `compareBaseline`·`compareModules`가 노출되지 않는다. 현재 실제 결과 화면은 이 메뉴를 활성화하지 않으며 기존 비교 화면은 합성 데이터 전용이다. 이 준비 작업으로 실제 연결이 생기지는 않는다.

## 재사용할 기반

| 필요한 정보 | 기존 실제 API·코드 | 사용할 때 확인할 조건 |
| --- | --- | --- |
| 정상 기준 선택 | listBaselines/getBaseline, baseline-selection/backend/model.ts | module_id·불투명 profile_version·Recipe·PROC/POST·서버 ID/버전 확인 |
| 비교 대상 작업 | listJobs | 완료/full 작업, 서버 커서 페이지, 설비 식별번호/PM 표시와 ID 구분 |
| 비교 공정 | listExecutions/getExecution | execution_type=process, 확정 Recipe/공정 유형, 같은 프로파일과 비교 적격성 |
| 원문 이동 | getEvent/기존 실행·타임라인·원문 화면 | 서버가 반환한 실행/이벤트 참조만 사용. 합성 file:line이나 임의 원문을 만들지 않음 |

현재 목업의 profileVersion은 숫자지만 실제 profile_version은 불투명 문자열이다. 모듈 표시명도 식별자로 쓰지 않고 module_id를 유지한다. 기존 목업 객체에 실제 응답을 억지로 넣거나 `source: mock`를 실제 연결 표시로 바꾸지 않는다.

## 계획 계약과 화면 대응

아래는 **최초 준비 시 API_CONTRACT.json에 기록돼 있던 계획**이다. 구현된 endpoint나 확정된 transport 타입으로 간주하지 않는다. -82/-83 병합 후 해당 계약과 생성 타입으로 다시 검증한다.

| 구분 | 계획 입력 | 계획 출력·화면 처리 |
| --- | --- | --- |
| 정상 기준 히트맵 | baseline_id + executions[{job_id,execution_id}], 1~200개 | BaselineComparison의 baseline_id/cells/warnings. 행 키는 job_id+execution_id, 열 키는 key+occurrence. value/sigma/reason을 그대로 대응 |
| 공정군 비교 | groups[{job_id,recipe,process_type}], 2~6개, reference=median/first | ModuleComparison의 groups/reference/cells/top_items. group_index를 요청·응답 그룹에 맞춰 확인, 평균/기준/차이 ms와 %·band·결측 사유를 사용 |

히트맵은 기존 `stats()`/`heatCell()`로 서버 σ를 재계산하지 않는다. 현재 목업의 파라미터 열이나 초 단위 예시도 실제 API 지원으로 표현하지 않는다. 기준 상세의 항목 key·occurrence·unit과 셀을 대응하고 단위와 유효 범위는 서버 계약을 따른다.

모듈 비교는 `compareGroups()`/`statistics()`로 API의 평균·중앙값·차이를 다시 만들지 않는다. `mean_ms`, `reference_ms`, `delta_ms`의 초 표시는 단위 표시 변환만 허용하고 계산 불가 null은 null로 유지한다. 0분모·결측·동명 반복 Step을 0 또는 정상으로 채우지 않는다. 5%/10% 색 경계와 상위 4개는 최종 서버 band/top_items 및 요구사항의 경계 포함 규칙과 대조한다.

## 선행 연결 후 작업 순서

1. -82/-83의 dev 병합, 계약의 implemented 상태, -196 고정 bridge 허용 목록과 생성된 타입을 확인한다. 임의 IPC·임의 URL 호출을 추가하지 않는다.
2. 실제 완료 작업/공정/정상 기준의 입력 선택 모델을 만든다. 날짜는 작업을 찾는 필터이며 웨이퍼 1:1 대응 키가 아니다. 동일한 표시명·다른 설비를 구분한다.
3. 실제 전용 어댑터와 화면 상태 모델을 분리하고 합성 화면과 구분한다. 실제 저장 결과의 공정 선택을 seed로 전달한다. 실제 context를 목업 adapter에 전달하지 않는다.
4. 입력 변경 시 이전 비교 결과·선택 셀·근거를 초기화한다. 중복 실행과 늦은 응답을 차단하고 실패 시 입력을 보존한다. 작업 재조회/다른 공정 선택 뒤 낡은 결과를 유지하지 않는다.
5. 서버 null+reason·경고를 글자와 함께 표시한다. 히트맵 셀은 같은 폭, 모듈 비교는 수치/%와 초 표시를 제공한다. 원문 근거가 확인될 때만 해당 버튼을 활성화한다.
6. 실제 Electron 합성 분석 결과로 API 비교·목록/상세·원문 왕복을 검증한다. 모의 오류 응답 검증과 실제 계산 정답 검증을 구분한다.

## 구현 병합 시 확인할 계약 빈틈

- 현재 계획 BaselineCell은 execution/key/occurrence/value/sigma/reason만 가진다. 대상 셀의 단위·통계는 기준 상세와 대응할 수 있어야 하며, 대상 Step의 정확한 측정 원문 근거를 얻는 방법은 최종 계약·실제 출력으로 확인해야 한다. 공정 시작 근거를 셀의 측정 근거라고 표시하지 않는다.
- 계획 ModuleCell도 group_index/key/occurrence/sample_count/mean_ms/reference_ms/delta_ms/delta_percent/band/reason만 가진다. 그룹 요약과 개별 Step 원문을 어떻게 연결할지 확인한다. 단일 실행의 원문을 그룹 평균 전체의 근거라고 꾸미지 않는다.
- 같은 Recipe·공정 유형·프로파일의 호환 조건, 완료/중단/범위 잘림 표본의 포함 정책, 실행 제한·페이지·경고·순서가 최종 구현과 맞아야 한다. FE만의 ‘완료’ 추정으로 서버 표본 검증을 대신하지 않는다.
- -182(dev 76afa82)부터 실행기는 선택한 기준과 일치하는 공정의 수행 시간을 비교하고 실행의 baseline_id와 duration 편차 사건을 저장한다. 비교 불가 시 BASELINE_RULES_MISMATCH·BASELINE_NO_MATCHING_RUNS 진단을 남긴다. 이는 요청형 히트맵·모듈 비교 API와 별개이며 파라미터 비교 완료를 의미하지 않는다.

## 검증 계획

| 범위 | 검사 항목 |
| --- | --- |
| 히트맵 | 1/200/201개, 중복·범위 불일치, 양/음 σ·0 표준편차·결측·단위 불일치·반복 Step·희소 셀·반환 baseline ID 불일치 |
| 모듈 비교 | 1/2/6/7그룹, 중복 그룹, 동일 PM 이름의 다른 설비, 서로 다른 프로파일/Recipe/공정, 기준 0·결측·5/10% 경계·top4 동률 |
| 공통 | 조회 실패·재시도·늦은 응답·입력 변경·커서, 키보드/테마, 근거→원문→선택 셀 복귀, API 미연결 상태의 목업 혼입 차단 |

이번에는 최신 코드·계약·Jira의 선행 상태와 차이를 읽고 정리했다. 실제 비교 API 호출·계산·UI 연결 검증은 수행하지 않았다. 최초 준비 시에는 이 문서만 추가했으며 제품 코드를 바꾸지 않았다. 이후 -182 반영에 따른 안내 정합성 수정 범위는 아래에 구분한다. BE·API 계약 변경은 없다. 준비 단계에서는 신규 Jira·다른 담당자 메시지·커밋·푸시·MR·병합을 진행하지 않았다.

## 182번 반영에 따른 안내 정합성 수정

2026-11-03: 최신 dev 3923942를 fast-forward로 반영했다. ③ 비교 기준·④ 확인 및 접수·실제 결과 화면의 미연결 고정 문구를 공정 수행 시간 비교 예정 및 비교 불가 조건 안내로 바꾼다. 동의는 기준 선택 여부와 무관하게 선택 설정으로 분석을 시작한다고 표시한다. null baseline_id는 비교 선택 수에서 제외한다. 파라미터 비교·요청형 히트맵·모듈 비교는 별도 미완료이며 220번 전체 완료 조건은 유지한다. 검증 결과는 BASELINE_FRONTEND_INTEGRATION.md에 기록한다.

## 실제 기준 분석 후속 검증

2026-11-03: 기존 실제 API smoke를 분석 완료까지 확장해 S1 합성 로그의 일치 공정 11개에 적용된 기준과 duration 사건 11개의 수치·파일/행 근거를 확인했다. 실제 이상 분석의 duration 필터와 원문 이동, 긴 제목 줄바꿈도 검증했다. 상세는 BASELINE_FRONTEND_INTEGRATION.md를 따른다. 요청형 비교 API가 생긴 것은 아니므로 220번 전체 완료 조건은 그대로 미완료다. 검증 당시에는 로컬 변경으로 보존했다. 이후 공유 상태는 브랜치 이력과 Jira를 기준으로 확인한다.

## 실제 API 연결 구현

2026-11-03: dev 4281ed7에서 -82·-83·-186·-181의 병합을 확인하고 64927a8로 기존 작업 브랜치에 반영했다. compareBaseline/compareModules가 생성 bridge에 포함돼 실제 결과의 정상 기준·모듈 비교 메뉴를 연결했다. 현재 동작과 계약의 근거 한계, 검증 결과는 [실제 비교 FE 연결](COMPARISON_FRONTEND_INTEGRATION.md)을 따른다. 이전의 planned·미지원·대기 설명은 최초 준비 시점의 기록이다. 패치 비교는 별도이며 파라미터 기준 항목 작성·반복 수/순위 UI는 이번 범위가 아니다.
