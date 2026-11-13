# 정상 기준 API

## 2026-11-09 센서 자동 감지 (로컬 구현·검증)

`POST /api/normal-baselines/parameters` (`discoverBaselineParameters`)는 선택한 정상 표본에서 기준에 넣을 수 있는 센서를 조회한다. 요청은 `BaselineSelection`: `profile_version`, `module_id`, `recipe`, `process_type`, `samples[]`이며 통계나 항목 이름을 클라이언트에서 지정하지 않는다. 포함된 표본만 조회하고 기준을 저장하지 않는다.

- 기존 `_sample`/`_readings`/`observe`를 재사용해 기준 계산과 동일한 모듈·프로파일·레시피·PROC/POST·완료 품질 조건을 검사한다. 같은 PM의 공정 시작~종료 사이에 있으며 Function에 귀속된 유한 수치만 후보가 된다. 파서가 놓쳤거나 Function 소속을 확인하지 못한 값을 새로 추정하지 않는다.
- 응답은 요청 범위와 `candidates`, `total_candidates`, `truncated`다. 후보에는 `key`, `units`, `sample_count`(값이 있는 포함 공정 수), `observation_count`(Function 평균 관측 수), 실제 원문 `sample_refs` 최대 3개, `selectable`, `reason`이 있다.
- 이름은 정확한 파싱 키를 쓴다. 같은 키의 단위가 여러 개면 `unit_conflict`, 입력 형식으로 표현할 수 없는 이름·단위이면 `invalid_key`다. 자동 단위 변환·파일명 기반 값 주인 추측은 하지 않는다.
- 기존 합계 10,000이벤트·5초·1MiB 한도를 따른다. 초과 시 `QUERY_BUDGET_EXCEEDED`이며 센서 0개로 바꾸지 않는다. 키 순 최대 500개와 전체 발견 수·잘림 여부를 반환한다.
- FE는 포함 표본이 바뀌면 재조회해 유효 센서를 자동 추가한다. 기본 범위 ±5%는 편집 가능한 초기값이며 센서별 안전 한계가 아니다. 전체 200항목 제한·미리보기·경고 확인·명시 저장은 유지한다. 기존 기준과 완료 분석은 자동 수정하지 않는다.
- 로컬 검증: 관련 API 82건 통과, sample_log/2 센서 20종 자동 발견→기준 생성→편차 30/240/24개 확인. 격리 Electron에서도 자동 채움·범위 수정 보존·저장·새 분석을 확인했다. DB 스키마·Toby 판단 로직·LLM 호출은 변경하지 않았다. 공유/병합 전 상태다. 아래 날짜별 이력과 구분한다.

> 2026-11-02 · S15P31B107-81 · MR !153 dev 5e0a070 병합·CI/Jira 완료 · 저장 크기 후속 -248

`GET /api/normal-baselines`, `POST /api/normal-baselines/preview`, `POST /api/normal-baselines`, `GET /api/normal-baselines/{baseline_id}`, 그리고 -82의 `POST /api/normal-baselines/{baseline_id}/compare`를 제공한다. 기존 계약 기반 생성기로 정상 기준 4개 operationId도 Electron의 고정 bridge에 연결했다(당시 총 39개). -82 · -83 · -187 비교 API도 같은 생성기로 연결돼 지금 생성 bridge는 46개다. 비교 API(-82/-83 및 후속 패치 비교)의 bridge 연결(-196), FE 화면 연결(-219), 실제 분석 실행기(-84)는 별도 작업이다. 요청/응답은 [OpenAPI](api/API_CONTRACT.json)와 [필드표](api/ENDPOINTS.md)를 따른다.

## 표본과 계산

- 서버에 저장된 completed/full 작업의 process 실행을 최대 200개 선택한다. module_id·profile_version·확인된 recipe·process_type이 일치해야 한다. 다른 설비의 동명 PM은 섞지 않는다.
- 포함 표본은 paired/SUCCESS, 실제 관측 범위 안의 유효한 시작·종료, 필수 파일의 완전 읽기와 파싱 품질을 확인한다. 불완전 실행은 포함 사유가 있어도 거부한다. 후보/ERROR가 있는 실행은 명시적인 포함 사유가 필요하다. 제외 표본도 작업·실행·사유 관계를 저장한다.
- -573: 크기 제한으로 제외된 필수 파일(`FILE_TOO_LARGE`)은 작업에 저장된 경로 틀과 프로파일로 확인한 파일 시간대가 선택 공정의 Run–End와 겹치지 않으면 표본을 막지 않는다. 시간별 파일은 해당 한 시간, 날짜별 파일은 해당 날짜 전체로 본다. 파일 시간대를 확인할 수 없거나 공정과 겹치거나 다른 이유로 필수 파일 처리가 불완전하면 `required_file_incomplete`로 거부한다. 센서 조회·미리보기·저장이 같은 기준을 적용한다.
- `analysis.baseline.observe/build_items`를 재사용한다. 지원 값은 공정 전체와 Step 경계의 수행 시간(ms), 그리고 파라미터(-186)다.
- 파라미터 항목(`kind: parameter`, key `param:{값 주인}:{이름}`, 예 `param:submodule2:temp`, 단위가 없으면 `unknown`): Function은 공정과 확인된 관계가 없으므로(D01) 표본 공정의 Run~End 시각 안, 같은 PM의 param 줄만 쓴다. 값은 Function 실행(Subfunction 줄은 부모 Function)마다 평균 하나이고 모든 표본의 실행 평균을 모아 통계를 낸다. occurrence는 1로 요청한다. `sample_count`는 값을 낸 표본 공정 수다. sample_refs는 그 param 줄이며 AI 근거 상한(항목당 400) 때문에 앞 400개까지만 남긴다(통계는 전체 값). 원인 연결이 아니라 "공정 시간에 관측"이다.
- 같은 key/occurrence의 표본끼리 통계를 계산한다. 항목별 결측·단위 불일치의 제외 사유는 metrics_json.excluded_items에 남긴다. 유효 표본 0개인 항목은 422다. 5개 미만과 표본 1개의 σ=0 경고는 미리보기 및 저장 metrics_json.warnings에 남긴다.
- 각 sample_refs는 실제 저장 이벤트의 job_id·event_id·source_root·source_file·line_no·원형 ts다. Step의 종료 이벤트를 만들지 않고 확인된 boundary_event_id로 시간을 계산한다. 단일 요청의 원문 이벤트 합계는 10,000개, process/자식 Step은 표본당 1,000개, 계산 예산은 5초, 응답은 1MiB로 제한한다. 한도를 넘으면 503 QUERY_BUDGET_EXCEEDED다.
- 내부 AI BaselineStatistic은 표본 200개 × 시작/종료 2개인 항목당 인용 400개를 허용한다. 기존 사건/근거 패키지의 전체 조회·입력 토큰 예산은 유지한다. 모든 항목·표본을 무제한 AI 입력에 넣는다는 뜻은 아니다.

## 기준 대비 비교(-82)

`POST /api/normal-baselines/{baseline_id}/compare`(`compareBaseline`)는 히트맵용이다. 요청은 `executions`(1~200개 `{job_id, execution_id}`, 중복 422)이고 응답은 `BaselineComparison{baseline_id, cells, baseline_processes, new_alarms, new_events, warnings}`다.

- -494(2026-11-09): 셀마다 `event_ids`(값을 읽은 원문 줄의 이벤트 ID, 최대 8개)를 준다. 수행 시간은 시작·끝 경계 줄, 파라미터는 그 실행의 값 줄이고, 관측 항목이 없으면 빈 목록이다. 히트맵이 칸 하나의 원문을 `getSource`로 바로 연다. 계산(`analysis/baseline.compare`)은 바꾸지 않았고 이미 있던 근거를 응답에 실었다.
- -545(2026-11-11): **정상 기준 표본에 없던 알람·로그.** 5차 멘토링 답("정상일 때는 안 뜨던 로그·알람이 다른 시행에서 떴는지"가 중요, 무의미한 알람이 많음)에 따라 기준의 포함 표본 공정(`baseline_execution.included=1`, 제외한 표본은 정상으로 보지 않음)을 "정상", 요청한 공정을 "비교"로 두고 [패치 비교](#패치-전후-비교-187-공정-선택--280)와 같은 규칙(-307: 시각이 공정 Run~End 안인 것만, 알람은 (pm, alarm_id)·ACT 시각, 로그는 알람 줄을 뺀 WARN/ERROR의 (pm, submodule, level, 문장 틀))으로 센다. 비교 쪽에만 있는 키가 `new_alarms`·`new_events`(행마다 `count` 횟수, `processes` 나온 비교 공정 수, `job_id`·`event_id` 가장 이른 줄 — 이벤트 ID는 작업마다 겹치므로 둘 다, `execution_id` 그 줄이 든 비교 공정(공정별 이상 분석으로 가는 데 씀). 알람 행은 그 ACT 줄의 `severity`(`[Severity:N]` 원문 값, 단계 의미는 해석하지 않음)·`message`(알람 문구)도, 없으면 null)이고 횟수 많은 순이다. 정상에도 있던 키는 횟수가 늘어도 넣지 않는다(증감은 패치 비교). `baseline_processes`는 센 정상 공정 수다. 저장 구조는 그대로이며 기준 생성 때가 아니라 비교할 때 표본 공정을 다시 센다.
  - 경고: `samples_deleted:<n>`(학습 분석 n개 삭제, -372 — 남은 표본만 정상으로 씀), `samples_unavailable`(남은 표본이 없어 `new_*`는 빈 목록), `alarm_unobserved:baseline|compared`(-298 규칙으로 알람 파일을 다 읽지 못한 쪽이 있음 — 정상 쪽이면 이미 있던 알람이 새로 뜬 것처럼 보일 수 있음), `new_alarms_truncated:<n>`·`new_events_truncated:<n>`(500행 초과).
  - 비교 쪽 공정이 학습 표본과 같아도 거부하지 않는다(그 공정의 키는 정상에도 있으므로 새로 뜬 것이 아니다).

- 각 실행은 학습 표본과 같은 범위 검사를 받는다. 완료·full 작업, 기준의 module_id·profile_version, 확인된 recipe, process_type이 맞아야 한다. 아니면 409 `BASELINE_SCOPE_MISMATCH`/`BASELINE_SAMPLE_INVALID`다. 품질(포함 사유·관측 범위)은 비교에 요구하지 않는다.
- 값은 -80 `observe`/`compare` 그대로다. cell = (실행, 기준 항목) 하나이고 요청 순서 → 저장 항목 순서다. 파라미터 항목(-186)은 공정 창 안 Function 실행마다 cell 하나(occurrence = 실행 순서)다.
- `sigma` = (값 − 평균) / σ. σ=0이면 sigma null·reason `zero_stddev`, 항목이 없으면 value·sigma null·reason `missing_item`, 단위가 다르면 `unit_mismatch`다. 비교할 수 없는 값을 0으로 채우지 않는다.
- `warnings`는 기준을 만들 때의 경고(`low_sample_count`, `zero_stddev`)를 그대로 주고, 그 뒤에 -545 경고를 붙인다. 비교 결과는 저장하지 않는다(새 테이블 없음).
- 원문 이벤트 합계는 기준 생성과 같은 10,000개·5초·1MiB 예산이다. 넘으면 503 `QUERY_BUDGET_EXCEEDED`다.

## 모듈 비교(-83, 공정 선택 -279)

`POST /api/comparisons/modules`(`compareModules`)는 같은 레시피를 돌린 공정군(보통 PM이나 날짜가 다른 작업)끼리 Step 평균 수행 시간을 나란히 본다. 웨이퍼끼리 짝짓지 않고 파라미터는 비교하지 않는다. 2026-11-04(-279)부터 히트맵(-82)처럼 그룹마다 사용자가 고른 공정을 받는다. 비교 화면의 선택 기준을 "공정 선택" 하나로 맞추기 위해서이며, 예전의 하루 단위 요청 형태는 없앴다. 하루 전체는 FE 기본 선택값(`listExecutions` recipe·process_type 필터 전체)으로 표현한다.

- 요청: `groups` 2~6개 `{executions: [{job_id, execution_id}]}`(그룹당 1~500개, 여러 작업·날짜 가능)와 `reference`(`median` | `first`). 같은 공정을 두 번 고르면(그룹 안·그룹 사이) 422다. 공정의 작업은 completed·full이고 모듈이 등록돼 있어야 하며 모든 작업의 profile_version이 같아야 한다(409 `BASELINE_SCOPE_MISMATCH`). 그 작업의 process가 아니면 409 `BASELINE_SAMPLE_INVALID`(`process_required`), 없는 작업은 404다.
- 그룹의 공정: 고른 공정 중 짝이 맞고(paired) End가 SUCCESS이며 확인된 recipe가 하나인 공정만 평균에 넣는다. 중단·End 없는 공정은 골라도 빠진다. 평균에 쓴 공정이 0개인 그룹은 409 `BASELINE_SAMPLE_INVALID`(`no_completed_process`), 그룹들이 쓴 공정의 (recipe, process_type)이 둘 이상이면 409 `BASELINE_SCOPE_MISMATCH`다.
- 응답: `recipe`·`process_type`(모든 그룹 공통)과 `groups[]` `{selected_count, used_count}`(요청 순서, 고른 수와 평균에 쓴 수). 그날 같은 레시피 공정 전체를 고르면 -83 하루 단위 결과와 같다.
- 항목: -80 `observe`의 수행 시간(`process`, `step:{번호}:{이름}`, ms)을 (key, occurrence)로 맞춰 그룹마다 평균을 낸다. `sample_count`는 그 값을 낸 공정 수다.
- 기준: 그룹 평균의 중앙값(짝수면 가운데 둘의 평균, 값이 있는 그룹만) 또는 첫 그룹 평균. `delta_percent` = 100 × (평균 − 기준) / |기준|. |%| < 5 none, 5~10 orange, ≥ 10 red(D06 P1).
- 비교할 수 없는 칸은 0으로 채우지 않는다. 그 그룹에 항목이 없으면 `missing_item`, 첫 그룹 기준인데 첫 그룹에 없으면 `reference_unavailable`, 기준이 0이면 delta_percent null·`zero_reference`이고 모두 band `unavailable`이다.
- `top_items`: 항목별 최대 |delta_percent|가 큰 순 4개, 동률은 key·occurrence 순.
- 조회는 고른 공정이 속한 작업마다 실행 1번 + 이벤트 1번(배치)이며 고른 공정과 그 Step만 읽는다. 원문 이벤트는 모든 작업 합계 10,000개 예산이고 넘으면 503 `QUERY_BUDGET_EXCEEDED`다. 결과는 저장하지 않는다.

## 패치 전후 비교(-187, 공정 선택 -280)

`POST /api/comparisons/patches`(`comparePatches`, FR-18)는 SW 패치나 정기 점검 전후를 비교한다. 요청은 전·후로 고른 공정 `{before: {executions}, after: {executions}}`(각 1~500개, 같은 모듈의 여러 완료 full 작업·날짜 가능, -280)이고 응답은 `PatchComparison{before_processes, after_processes, before_jobs, after_jobs, before_day_processes, after_day_processes, before_day_procs, after_day_procs, before_day_posts, after_day_posts, incidents, alarms, events, steps, warnings}`다. 결과는 저장하지 않는다. FE는 레시피·공정 종류 하나를 정하고 양쪽에서 공정을 하나 이상 고른다(여러 개면 평균, [FE 연결](PATCH_FRONTEND_INTEGRATION.md)).

**고른 공정 안만 본다(-307, 2026-11-05 금준영 결정).** 멘토 답(공정 안에서 난 오류가 의미 있다)에 따라 Step 시간뿐 아니라 사건 후보·알람·WARN/ERROR 줄도 **시각이 고른 공정의 Run~End 안**(양끝 포함, `.5`와 `.500000`은 같은 시각)인 것만 센다. 공정 사이의 줄, 고르지 않은 공정 안의 줄, 시각이 없는 줄은 비교하지 않는다. 시각은 비교에만 쓰고 줄을 공정에 연결하지 않는다(D01). 그 전 A안(-280, 고른 공정이 속한 날 전체)은 Function 오류·알람 대부분이 공정 사이에 나서(생성기 S5: ERROR·알람 사건 9건 중 8건이 공정 밖) 날 전체를 셌으나, 패치와 무관한 배경 변화가 섞여 버렸다. 그래서 S3→S5의 복구된 ERROR 사건 2건은 공정 사이라 비교에 나오지 않고, 공정 안에서 난 중단·알람·`Function aborted` 줄만 나온다. 공정 사이의 변화를 볼 방법은 정하지 않았다.

- 고른 공정의 작업은 모두 같은 모듈의 completed·full이어야 한다(다른 모듈 409 `BASELINE_SCOPE_MISMATCH`, 미완료 409 `BASELINE_SAMPLE_INVALID`, 그 작업의 process가 아니면 409 `process_required`, 없는 작업 404). 같은 날(작업)이 전·후 양쪽에 있으면 422(`same_job_on_both_sides`), 같은 공정 중복도 422다. 프로파일이 다르면(로그 형식 변경 등) 거부하지 않고 warnings에 `profile_changed`를 둔다. 알람을 관측하지 못한 날이 있으면 그 쪽에 `alarm_unobserved:before`·`alarm_unobserved:after`를 둔다(-298, 실행기와 같은 판정: `ALARM_UNAVAILABLE` 진단 또는 알람 파일 없음·미완료). 그날 알람 수는 0이 아니라 모르는 값이다.
- Run과 End 시각이 모두 있는 공정만 범위가 있다. FE는 짝이 맞는(paired) 공정만 고르게 하며, 중단(ABORTED) 공정도 고를 수 있다(패치 뒤 중단은 먼저 볼 변화다). 수행 시간은 아래처럼 SUCCESS만 쓰므로 중단 공정은 횟수 비교에만 들어간다.
- 크기: `before_processes`/`after_processes` 고른 공정 수(공정 1회당 값의 분모), `before_jobs`/`after_jobs` 그 공정이 속한 날 수, `before_day_processes`·`before_day_procs`·`before_day_posts`(after도 같음)는 그 날들의 전체 공정·PROC·POST 수(참고값).
- `incidents`: 저장된 사건 후보 중 trigger 근거 시각이 고른 공정 안인 것을 -181 묶음 키(규칙·candidate_type·PM·Submodule·Function, error는 문장 템플릿)로 모아 `selection.repeat_count` 합을 센다(-181 이전 작업은 행마다 1). 알람은 빼고 `alarms`에 둔다.
- `alarms`: 알람 사건(ACT~CLR 구간) 중 ACT가 고른 공정 안인 것을 (PM, 알람 ID — 앞자리 0 제외)별로 센다.
- `events`: WARN·ERROR 줄(알람 줄 제외) 중 고른 공정 안인 것을 (PM, Submodule, 수준, 문장 템플릿)별로 센다. INFO 줄은 세지 않는다. 작업에 함께 저장되는 다음 날 공정 파일 줄은 고른 공정 밖이라 따로 자르지 않는다(-298의 `observation_end` 자르기는 -307에서 필요 없어짐). 키가 500개를 넘으면 큰 변화 순 500개만 주고 `events_truncated:N` 경고를 단다.
- **개별 변화(-307, 문장 패턴 단위):** 행마다 `before_seen`/`after_seen`은 그 키(문장 패턴·알람 ID·사건 묶음)가 **나타난 고른 공정 수**다. `before`/`after`는 원래 수, `before_per_process`/`after_per_process`는 수 / 그 쪽 고른 공정 수다. `change`: 0 → n `added`(전에는 어느 공정에도 없었음), n → 0 `removed`, 둘 다 있으면 공정 1회당 값으로 `increased`·`decreased`·`same`(정수 곱으로 정확히 비교). FE는 "나타난 공정 수 / 고른 공정 수"를 먼저, 횟수를 그 아래에 보인다.
- PROC·POST별 값(-298): `*_per_proc`·`change_per_proc`는 고른 공정 중 PROC 수로, `*_per_post`·`change_per_post`는 POST 수로 나눈다. 그 타입을 고르지 않은 쪽은 값과 판정이 null이다. 세 목록은 |공정 1회당 차이|가 큰 순(같으면 키 순)이고 500행까지다. 넘으면 warnings에 `incidents_truncated:N`·`alarms_truncated:N`·`events_truncated:N`.
- `steps`: 고른 공정의 (recipe, process_type)마다 -83과 같은 계산(paired·SUCCESS 공정의 Step 평균)을 before 기준으로 한다. 고른 공정과 그 Step만 읽고 원문 이벤트 예산은 작업마다 10,000개다(넘으면 503). 한쪽에만 있는 레시피·Step은 `not_in_before`/`not_in_after`이고 차이는 null이다. band는 -83과 같은 5/10% 경계이고, FE는 결과 화면에서 경계를 바꿔 다시 칠한다(다시 요청하지 않음).
- 검증: (1) DATA의 A/B 사이트(-211, `generate_ab` PM 1·1일, 각 날의 공정 전체 선택) — `B/truth/patch_diff.json`의 네 차이(TEST_RCP_02 Step 2·공정 시간 +60초, 그 공정마다 Submodule12 WARN 1줄, 알람 0164034 +3)가 그대로 나오고 목록에 없는 사건·알람·줄·Step은 모두 `same`·차이 0이다. -307부터 생성기는 이 차이를 모두 패치한 레시피 PROC 공정 안에 넣는다. (2) 생성기 S3 → S5(같은 레시피): 공정 안의 process_aborted 0→1·알람 4101·4102 `added`, 공정 안 `Function aborted` ERROR 줄 0→2. 공정 사이의 복구된 ERROR 사건은 나오지 않는다.

## 불변 저장과 참조

미리보기는 읽기 snapshot에서 계산하며 DB에 저장하지 않는다. 저장 시 settings.guard → 단일 writer 순서로 잠그고, BEGIN IMMEDIATE 안에서 같은 표본을 다시 읽어 검증·계산한다. `(module_id, recipe, process_type)` 범위의 다음 version과 새 baseline_id는 서버가 배정한다. normal_baseline 및 모든 baseline_execution 삽입이 함께 커밋되며 SQL 실패 시 전부 롤백한다. DDL·스키마 버전은 변경하지 않았다.

새 버전 생성은 설정의 default_baselines나 과거 작업 config/실행의 baseline_id를 바꾸지 않는다. 포함/제외 표본 모두 기존 이력·보존(-86)의 참조 보호를 적용해 학습 원천 작업의 삭제를 막는다. 기존 기준을 변경하거나 덮어쓰는 API는 없다.

-471(2026-11-09): `DELETE /api/normal-baselines/{baseline_id}`(`deleteBaseline`, 204)는 잘못 만든 기준처럼 **아무 분석도 고르지 않은** 기준 하나와 그 baseline_execution 행만 지운다. 학습에 쓴 분석·원본 로그는 그대로 둔다. 이 기준을 고른 분석(작업 config.baselines — 이미 비교한 실행과 그 AI 요청도 이 작업에 속함)이나 모듈 기본 정상 기준 지정이 있으면 409 `BASELINE_IN_USE`로 거부하고 details에 이유별 field(`analysis_job`·`modules`)와 건수를 담는다. 그 분석을 먼저 지우면 기준도 지울 수 있다. settings.guard → 단일 writer 순서로 잠그고, 실행의 baseline_id 외래 키(ON DELETE RESTRICT)가 마지막 방어선이다. 남은 버전 번호는 다시 매기지 않는다. FE는 새 분석 ③의 기준 목록 `삭제` 버튼과 확인 대화상자로 연결했다.

-372(2026-11-06): 사용자가 경고를 확인하면 `deleteJob?detach_baselines=true`로 표본 분석을 지운다. 기준은 그대로이고 그 분석의 baseline_execution 행만 함께 지운다. 상세 `deleted_sample_jobs`는 지운 표본 분석 job_id 목록(metrics가 인용하지만 저장 작업에 없는 것), `samples`는 남은 행, 항목 `sample_refs`는 지운 분석 인용을 뺀 값이라 빈 배열일 수 있다(계약 minItems 해제). 목록 `deleted_sample_jobs`는 그 수다. 비교(-82)·실행기 편차(-182)는 저장 통계만 쓰므로 그대로 동작하고, AI 근거는 남은 표본 원문만 인용한다. 자세한 규칙과 한계는 [이력 API](HISTORY_API.md#정상-기준-학습-표본-분석-삭제-372).

## 목록과 오류

목록은 통계/원문 대신 BaselineSummary만 반환한다. module_id·recipe·process_type·profile_version 필터와 limit(기본 100, 최대 500), 양방향 서명 커서를 지원한다. 세션·필터·limit을 바꾸면 400 INVALID_CURSOR, 같은 조회 범위에 새 버전이 추가되거나 커서가 만료되면 409 CURSOR_STALE이다. 서버 snapshot 캐시는 최대 16개/16MiB, TTL 120초다.

중복 표본/항목·포함 표본 0개·위조 ID/version/통계·RangePolicy 오류는 422 VALIDATION_ERROR다. 호환 범위 충돌은 409 BASELINE_SCOPE_MISMATCH, 미완료/불완전 표본은 409 BASELINE_SAMPLE_INVALID, 후보 포함 사유 누락은 422 BASELINE_SAMPLE_REVIEW_REQUIRED, 계산할 수 없는 항목은 422 BASELINE_ITEMS_INVALID다. 없는 작업/프로파일/기준은 404이며 승인되지 않은 프로파일은 409다. 일반 저장/조회 장애는 기존 StorageError 계약으로 처리한다.

## 검증

`backend/tests/test_baselines_api.py`는 실제 HTTP·SQLite로 미리보기 후 변경/삭제 재검증, 범위·관측/품질 거부, Step 경계 원문, 항목 제외, 동시 버전 생성, 중간 SQL 실패 롤백, 설정/과거 참조 보존, 양방향 커서·변경 감지를 확인한다. 합성 저장 표본 검증과 -84 실제 분석·FE·AI 연동 검증은 구분한다.

2026-11-02 검증 환경은 Windows의 Python 3.14.10·SQLite와 합성 저장 표본이다. 전체 백엔드 회귀 1,064개가 통과했고 slow 규모 검사 1개는 제외했다. 마지막 경계 조건 보완 후 정상 기준 전용 35개를 다시 통과했다. API 계약 검사·계약 회귀 14개, bridge 단위 16개, 실제 Node→Python→SQLite 통합 1개, TypeScript 검사와 Electron 빌드도 통과했다. 이후 AI 평가 데이터만 추가된 최신 dev 11a42d3를 반영했다. MR 리뷰 준비를 마쳤으며 병합은 사용자가 진행한다.

## 저장 크기 후속(-248)

2026-11-02: 수정 전 ASCII·한글 두 재현 테스트에서 잘못된 201 응답을 확인했다. 수정 후 정상 기준·이력·공통 API 103개와 API 계약 검사를 통과했다. 이 후속 수정은 dev에 병합됐다(76aba02).

응답 크기와 별도로 warnings·excluded_items를 포함한 metrics_json 전체를 UTF-8 바이트로 검사한다. 1MiB를 넘으면 삽입 전에 503 QUERY_BUDGET_EXCEEDED로 거부하여 기준과 표본 관계가 남지 않는다. 상세 조회의 저장 메트릭 크기도 같은 바이트 기준으로 검사한다. 항목별 제외 사유가 많은 합성 표본과 한글 Step 이름으로 초과 거부·기존 데이터 보존·정확한 허용 경계에서 생성 후 상세 조회를 검증한다. 기존 기준을 수정하거나 덮어쓰지 않는다.
