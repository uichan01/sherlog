# 실행 조회와 작업 요약 API

> S15P31B107-73 · Python 3.14.10 · 저장 결과 조회부. 실제 BE 2 복원(-72)/통합 실행(-84)과 구분한다.

## 경로

| operationId | 경로 | 반환 |
| --- | --- | --- |
| listExecutions | GET /api/jobs/{job_id}/executions | ExecutionPage |
| getExecution | GET /api/jobs/{job_id}/executions/{execution_id} | Execution |
| getJobSummary | GET /api/jobs/{job_id}/summary | JobSummary |

기존 세션·Host/Origin·공통 오류 검사를 적용한다. GET 본문·중복/미선언 쿼리는 422, 다른 작업/없는 실행은 404다. 세 API를 기존 타입 고정 Electron bridge에도 노출한다. 화면 목업의 실제 API 전환은 포함하지 않는다.

## 실행 목록·상세

목록은 기본 process, limit=100(1~500), `(ordinal, execution_id)` 순이다. parent_execution_id·wafer_run_id·recipe·process_type·pairing_status로 필터링한다. 부모 필터로 자식을 조회하고 무제한 children JSON을 반환하지 않는다. recipe는 confirmed 값만 필터에 사용하므로 conflict의 후보 중 하나를 임의로 선택하지 않는다.

진행 중에는 첫 페이지의 PageInfo.provisional=true와 커서 없는 결과만 제공한다. terminal 페이지는 세션 HMAC으로 서명한 양방향 키셋 커서다. 커서는 경로·job·필터·limit·동결 작업 서명에 묶이며 120초간 유효하다. 변조/다른 조건은 400 INVALID_CURSOR, 만료/작업 변경은 409 CURSOR_STALE이다. 상세의 잠정성은 해당 작업의 JobProgress 상태와 함께 판단한다.

실행의 start/end/name/속성은 저장 이벤트에서 읽는다. 소수 초 원형을 보존하고 -18의 정수 마이크로초 차이를 ms로 반환한다. 누락·관측 잘림·역전은 null과 이유이며, boundary_only도 실제 end_event_id/end_ts/end_status를 만들지 않는다. 자식의 속성·process_type·wafer_run_id는 같은 작업의 가장 가까운 process 근거에서 조회한다. 원문 속성이나 wafer 값을 다른 PROC/POST에서 복사하지 않는다.

공정의 경계와 직접 귀속된 메타데이터를 묶고, 서로 다른 값은 conflict로 반환한다. `attributes.process_key`(-318)는 설비가 Run 줄에 적은 작업 식별 문자열(Job ID)이다. 저장 이벤트 attrs의 `lot`·`pj`·`job_time`으로 `LOT_PJ@시각`(lot이 없으면 `PJ@시각`)을 만든다. 개별 필드가 없는 AI 프로파일 결과는 `recipe_reference_prefix`가 같은 문법과 일치하고 기존 필드와 충돌하지 않을 때만 복원한다. 표시용이다(-339): @ 뒤 시각은 줄 시각과 다를 수 있고(스케줄링의 job 생성 시각으로 알려짐, 미확인), 고유성과 PROC·POST 연결은 가정하지 않는다. 실행은 `execution_id`로 구분한다. Step/Function/Subfunction의 이름은 그 실행의 실제 경계에서 읽는다. 모든 자손의 속성을 무조건 합치지 않는다.

종료된 작업의 공정 목록에는 각 공정과 하위 Step·Function·Subfunction에 귀속된 사건 후보 수를 `metrics.candidate_count`로 제공한다. Function은 -337부터 sequence 기록 순서로 Step의 자식이 된 것만 하위에 든다(Function 행 `metrics.parent_method=sequence_order`, 근거 줄 `parent_evidence_event_ids`). 화면의 이상 분석 아이콘 옆 숫자는 이 값이다. 목록 페이지의 공정들을 한 번의 집계 쿼리로 계산하고, 공정 밖 사건·단순히 같은 시각에 발생한 다른 공정 사건은 세지 않는다. 진행 중 작업의 숫자는 미확정이므로 이 필드를 넣지 않는다. 상세 조회나 비공정 실행 목록에는 집계 쿼리를 추가하지 않는다.

### 대용량 공정 목록의 사건 수 집계 — S15P31B107-473

기존 집계는 선택 페이지의 공정 아래 실행을 전부 펼친 뒤 사건을 조인했다. 사건이 없는 실행도 재귀 조회해, 약 56만 실행이 저장된 합성 하루 결과에서 페이지 크기나 레시피 필터와 관계없이 2초 예산을 넘었다. 재현에서 중단된 SQL은 사건 수 집계였으며, 최초 보고의 메타데이터 근거 10,000개 초과 가설과 구분한다.

수정 집계는 같은 작업에서 사건이 귀속된 실행별 건수를 먼저 묶고 부모 방향으로 올라가 선택 공정별 합계를 계산한다. 동일 실행의 사건 여러 개는 모두 세며, 여러 사건이 공유하는 부모 경로를 실행별로 한 번만 추적한다. 부모 추적의 모든 조인은 작업 ID와 실행 ID를 함께 사용한다. 기존 사건 인덱스와 실행 PK를 쓰도록 작은 사건 소유 집합을 바깥 루프로 고정한다. 사건이 없는 공정은 기존대로 0이고, 공정 밖·미연결 사건은 공정 수에 넣지 않는다. API·DB·시간/응답/근거 한도와 커서 계약은 변경하지 않는다.

이전 합성 하루 결과(1,969,790,976바이트, 실행 558,752개·이벤트 2,048,906개·사건 216개)를 읽기 전용으로 재사용한 개발 PC 측정이다. OS 캐시가 데워진 상태이며 설치본·목표 PC 측정이 아니다.

| HTTP 목록 조건 | 수정 전 | 수정 후 |
| --- | --- | --- |
| 기본 100건 | 2초 예산 초과 503 | 200 · 0.211초 · 공정 42개 |
| 20건 | 2초 예산 초과 503 | 200 · 0.164초 · 20개 |
| TEST_RCP_01 · 20건 | 2초 예산 초과 503 | 200 · 0.180초 · 8개 |

각 응답 항목은 SQL 재귀 집계와 독립적인 사건 소유 실행의 부모 순회 결과와 일치했다. 20건 페이지의 다음·이전 왕복 및 첫 공정의 시작 근거 `20261006/PM1/FUNC_FNC_PROC_00.log` 1행·`2026-10-06T00:03:00.609`·byte_offset=0을 대조했다. 이 결과는 최초 보고의 공정 44개·레시피 11개 DB와 다른 이전 생성본이다.

회귀에는 사건 없는 자손 12,000개, 한 실행의 복수 사건, 공정/하위/미연결 사건, 다른 작업의 동명 실행·사건, 사건 0개 공정과 필터·양방향 페이지를 포함한다. 기계 속도에 의존하는 시간 단언 대신 집계 SQL의 VM 작업량을 제한해 기존 실패를 재현하고 수정 후 통과를 확인한다. 공정·사건 HTTP 78개, 결과/정상 기준/비교 48개(slow 포함), API 계약 회귀 15개를 통과했다.

같은 날 현재 생성기로 `--day --pms 1 --size-mb 176 --submodules 90 --seed 42` 입력을 새로 만들고 현재 기본 프로파일 v8과 실행기로 실제 HTTP 분석을 수행했다. 177.1MB·2,230파일·2,048,906줄이 약 427초에 완료됐다. 새 결과는 실행 558,752개·공정 42개·사건 155개·DB 1,941,164,032바이트이며 공정에 연결된 후보 수 합계는 53이다.

이 새 DB에도 수정 전 집계만 적용하면 기본/20건/레시피 필터 모두 2.001초에 예산 초과가 재현됐다. 수정 코드의 실제 backend bridge HTTP 목록은 각각 0.190/0.171/0.170초였으며 같은 레시피의 정상 종료 공정 2개 비교에서 그룹 2개·비교 셀 24개를 반환했다. 새 결과의 HTTP 응답 항목 전체를 독립 부모 순회 집계와 다시 대조하고 다음·이전 페이지 및 시작 파일·행·Timestamp·byte offset을 확인했다.

새 DB를 사용하는 격리 Electron에서도 공정 42개, TEST_RCP_01 PROC 필터 8개, 모듈 비교 선택기와 비교 결과를 확인했다. 라이트·다크 결과 화면 캡처와 검증 요약은 Git 제외 대상 `frontend/test-results/execution-473/`, 계측 JSON은 `.build/execution-473-fresh/`에 보관한다. 입력 수가 다른 최초 보고자 DB(44개/11개)의 직접 재시험·설치본/목표 PC 검증과는 구분한다. 기능 브랜치 검증 완료이며 dev 병합·배포 검증 전이다.

추가 화면 검증에서는 `getJobSummary` 단독 호출이 200(약 1.24초, 캐시 재조회 0.004초)이지만 최초 결과 진입의 동시 목록·요약 조회에서는 503을 관측했다. SQL 계측상 실행 목록 스캔이 각각 약 1.21/1.26초를 사용하면서 요약의 나머지 집계 예산이 부족했다. 최초 진입은 목록을 먼저 표시하고 그 응답이 끝나면 요약을 읽도록 바꿨다. 목록 실패여도 요약은 별도로 조회하며, 화면 종료·재초기화 후에는 이전 초기화의 후속 요약을 보내지 않는다. 예산을 늘리거나 요약 SQL을 바꾸지 않았다. FE 관련 모델 60개 및 빌드를 통과했고, 같은 대용량 DB의 Electron에서 재시도 없이 요약 타일·지표와 목록·필터·비교 표시를 확인했다(`summaryInitialFailed=false`, `summaryWithoutRetry=true`). API 호출을 임의로 동시에 여러 개 실행하는 부하나 모든 목표 PC의 응답 시간을 보장하는 측정은 아니다.

## BE 2 저장 연동 기준

다음 JSON 키는 실행 저장부와 조회부 사이의 계약이다. -84 실행기가 저장한 결과의 조회 검증은 아래 -227 기록을 따른다.

| execution.metrics_json 키 | 조회 규칙 |
| --- | --- |
| metadata_refs | 같은 job의 event_id 문자열 배열. 공정 밖 공유 줄 또는 실제 자손에 귀속된 근거만 허용한다. 다른 공정/없는 근거는 500 EXECUTION_METADATA_INVALID. 원문 값은 복사하지 않는다. |
| boundary_end_event_id | boundary_only일 때 실제 조상의 end_event_id와 같아야 시간 계산에 사용한다. 없거나 검증할 수 없으면 unavailable/unverified_boundary다. |
| expected_process_types | BE 2가 기록한 해당 wafer 실행의 필수 공정 구성. PROC는 정확히 하나다. 2026-10-30(D03, -149)부터 POST는 웨이퍼 실행에 들지 않아 BE 2는 항상 `["PROC"]`를 기록한다(조회는 POST가 든 이전 배열도 그대로 검사한다). 구성원 간 결정이 같고 실제 구성과 일치해야 한다. 파싱 map의 가능한 타입만 보고 필수 구성을 추정하지 않는다. |

-84 [기본 분석 실행기](JOB_EXECUTOR.md#저장-형식-변환)가 BE 2 출력을 이 형식으로 바꿔 저장한다(metadata_refs 배열화, boundary_end_event_id). 실행·사건 ID는 경로 한 칸으로 쓰이므로 `%`·`/`를 이스케이프해 저장한다.

## terminal 요약과 D04 타일

queued/parsing/analyzing 요약은 집계 전에 409 JOB_NOT_TERMINAL이다. 완료·실패·취소 작업은 실제 저장된 부분 결과도 조회할 수 있다.

- Job.config는 당시 공개 설정 snapshot이다. 내부 _lifecycle 값은 공개 config로 내보내지 않는다.
- DaySummary.file_count는 그 작업의 log_file 수이며 카탈로그 전체 수와 다르다. first_ts/last_ts는 실제 process_run/process_end의 원래 시각(분석 범위 끝 `config.observation_end`까지, -330), recipes는 검증된 공정 문맥에서 관측한 후보 값이다. 충돌 레시피를 자동 기준으로 적용하지 않는다.
- 미분류 파일은 실행기의 `JobContext.catalog_complete(unknown_files=[상대 source_file, ...])`로 확정한 목록을 보존한다. 파일/이벤트를 재파싱하지 않는다.
- Coverage는 selected root별 observed/partial/no_files/unavailable/out_of_scope를 구분한다. 통계가 없으면 null, 실제 측정 0은 0이다. 파일 처리 미완료는 FILE_OBSERVATION_INCOMPLETE를 남긴다. 끝까지 읽은 파일도 부분 해석·미해석 행이 있으면 partial이며 FILE_PARSE_INCOMPLETE와 원래 통계를 제공한다.
- alarm_histogram은 실제 관측한 alarm_act의 1분 반열린 구간이다. 분석 범위 끝(`config.observation_end`) 뒤의 줄은 세지 않는다(-330: 자정을 넘는 공정 때문에 함께 읽은 다음 날 파일의 나머지는 다음 날 작업의 몫이고, 실행기도 그 뒤에 시작한 실행·사건 후보를 뺀다). 자정을 날짜 연산으로 처리하며 시각 미상 이벤트나 미관측 구간을 임의의 분/0건으로 채우지 않는다.
- first_ts·last_ts·alarm_histogram은 그날 이벤트 전체를 훑어야 나온다. 그래서 작업이 완료될 때(`JobRepository.complete`) 같은 쿼리로 한 번 계산해(쓰기 잠금 밖 읽기, 동시 분석의 저장을 막지 않음 -529) 내부 `_lifecycle.event_summary`에 저장하고, 요약은 그 값을 읽는다(-511). 349만 줄 날은 훑는 데 1.6초라 요청당 2초 예산 안에서 다른 집계와 함께 끝나지 않았다. 끝난 작업의 이벤트는 바뀌지 않아 다시 훑은 값과 같다. 그 전에 완료된 작업, 실패·취소 작업, 공정·알람 집계가 10,000개를 넘는 날은 저장값이 없어 조회 때 훑는다.
- excluded_file_count(-580)는 종류를 아는 로그 파일 중 이 작업이 쓰지 못한 파일 수다(`log_file` 상태 failed: 8MiB 크기 상한 초과, 알람 제외 동의 뒤 읽지 못한 알람 등). 결과 화면 요약이 0보다 크면 "분석에서 제외된 파일 n개"와 파일 처리 내역 버튼을 보이고, '읽은 로그 파일' 수에서 뺀다. 종류를 모르는 파일은 `day.unknown_files`로 따로 남는다.
- wafer_states(-582)는 wafer_tiles가 각 웨이퍼(`wafer_run_id`)를 어느 칸으로 셌는지다(interrupted·attention·clear·unknown). 결과 화면의 웨이퍼 타일을 누르면 이 값으로 공정 행을 거른다. 전에는 화면이 행 하나의 끝 상태·짝 상태로 따로 판정해서, 이상 후보가 붙은 '주의' 웨이퍼가 '특이사항 없음'으로 걸렸다. 웨이퍼에 묶이지 않은 행(LOT 없는 POST 등)은 어느 칸에도 들지 않아 '처리한 웨이퍼'(전체)에서만 보인다.
- process_counts(-318)는 그날 공정 행 수다. proc·post는 시작 줄이 이 날 로그에 없는 공정(orphan_end)을 뺀 PROC·POST 수이고, orphan_end는 따로 센다. 전날 시작해 자정 뒤 끝난 공정은 전날 분석에서 짝을 맞추므로(D03) 화면 목록은 orphan_end 행을 기본으로 숨긴다.
- execution_count는 전체 실행 행 수(계층 포함), incident_count는 코드 후보 수다. AI 핵심 오류 수로 대체하지 않는다.
- wafer_tiles는 확인된 wafer_run_id를 배타적으로 센 total/interrupted/attention/clear/unknown이다. 우선순위는 실제 Process End ABORTED → 판단 불가 → 후보 주의 → 특이사항 없음이다. Function만 ABORTED인 것을 웨이퍼 중단으로 바꾸지 않는다. 미연결 process는 unlinked_execution_count로 분리한다. POST는 웨이퍼 실행에 들지 않으므로(D03, -149) 타일과 미연결 수 모두에서 빠진다.
- 식별 충돌, 누락 공정, 불완전 관측/파싱, 미확인 필수 구성, process_index 또는 미완료 분석이면 clear를 확정하지 않는다. 실제 중단 근거는 이런 공백과 함께 보존한다. -568: 불완전 파싱은 그 root 통계의 `incomplete_errors`(부분 해석·미해석 줄 중 오류처럼 보이는 줄)가 0이면 판정을 막지 않는다. 알람 root와 이 필드가 없는 예전 통계는 부분 해석·미해석 줄 하나로도 막는다. coverage 상태는 그대로 partial이다.

코드 요약은 terminal 이후 동결된다. AI 응답·feedback은 코드 개수·타일을 변경하지 않으며 이 DTO에 AI 최신 분류를 섞어 캐시하지 않는다. 후속 AI/사용자 판단은 해당 상세 API에서 별도로 조회한다. summary를 1초 폴링에 사용하지 않는다.

## 조회 예산과 검증

SQL VM과 Python 복원에 요청당 2초, 응답당 1MiB, 목록 후보 스캔 5,000개, 메타데이터/공정 집계 10,000개, 부모 깊이 128을 상한으로 둔다. 초과 시 일부 합계를 완전한 결과로 반환하지 않고 503 QUERY_BUDGET_EXCEEDED다. 파일 본문은 읽지 않으며 페이지를 bulk join해 N+1을 피한다.

캐시는 작업당 응답 한도 이내, 전체 8MiB·16작업 LRU다. 캐시 hit도 작업 존재/상태를 확인하므로 삭제된 작업을 반환하지 않는다. 원문·실행 전체를 지속 캐시하지 않는다. API 수명 종료 시 캐시와 커서 키를 정리한다.

`backend/tests/test_executions_api.py`는 실제 HTTP/SQLite에 합성 근거를 저장해 시간 정밀도·누락/충돌·부모/공유 근거·양방향 커서·작업 격리·D04·관측 품질·캐시·실제 SQLite 쿼리 중단/복구를 검증한다. 이 fixture는 -72의 복원 엔진이나 -84의 실제 분석 성공을 대신하지 않는다.

## 실제 분석 결과 조회 검증

S15P31B107-227은 loopback HTTP로 작업을 접수하고 기본 실행기의 DATA → BE 2 → SQLite 결과를 조회한다. 테스트는 임시 합성 로그, 모듈 설정과 승인 프로파일을 준비한다. 비교 기준은 원문과 기본 실행기가 커밋한 이벤트·실행·관계 행이다.

| 경로 | 대조 결과 |
| --- | --- |
| 실행 목록·상세·작업 요약 | `proc_23.log` 1행(10월 6일 23:59:00.000)부터 `proc_00.log` 3행(10월 7일 00:00:03.000)까지 Process와 자식 Step 7을 저장한다. 다음 날의 후속 Run·End는 파일 근거에 남고 대상 실행·타임라인 범위에서 제외된다. |
| 타임라인·미니맵·CSV | 타임라인 7행의 정렬·첫/다음/이전 페이지, ERROR anchor와 앞뒤 이동을 대조한다. 같은 시각의 행은 파일·바이트 위치 순이며 시각 미상 1행은 말미에 있다. 동일 기간 필터의 JSON·미니맵·CSV에서 행과 집계를 대조한다. |
| 이벤트 관계와 원문 | Sequence와 공정 파일의 일치 행에 저장된 confirmed duplicate 관계를 양쪽에서 조회한다. 파일명·Timestamp·byte offset·행 번호 및 원문을 대조한다. |
| 완료 전후와 이력 | 저장 뒤 완료 직전에는 타임라인과 미니맵이 잠정 상태이고 요약·CSV·삭제는 409다. 완료 후 캐시와 이력의 terminal 전환을 확인한다. 해석할 수 없는 Alarm 행은 부분 관측과 진단을 유지한다. |
| 모듈·작업 격리 | 두 설비의 동명 PM이 동일 이벤트 ID를 만들더라도 작업별 Timestamp·원문과 module_id 이력을 분리한다. 한 작업을 삭제하면 해당 요약·미니맵만 제거하고 원문과 다른 작업은 보존한다. CSV lease 및 참조 경합은 기존 내보내기·이력 회귀 검사로 확인한다. |

Windows와 Python 3.14.10에서 검증했다. backend에서 `python -m pytest tests/test_result_query_integration.py -q`를 실행하면 합성 파일을 다시 만들어 재현한다. 관련 [타임라인](TIMELINE_API.md), [미니맵·CSV](TIMELINE_EXPORT_API.md), [이벤트·원문](SOURCE_API.md), [이력·참조 보호](HISTORY_API.md)의 요청과 응답을 사용한다.

## 대용량 작업 요약 조회

S15P31B107-266은 완료된 대용량 작업의 첫 요약 요청에서 발생한 `503 QUERY_BUDGET_EXCEEDED`를 다룬다. 기존 쿼리는 공정 시각과 알람 히스토그램을 따로 집계했다. 시각 인덱스에 `event_type`이 없어 두 쿼리 모두 인덱스를 따라 이벤트 행을 다시 읽어야 했다.

작업의 첫·마지막 SQLite `rowid`는 작업 인덱스로 찾는다. 그 범위 안에서 작업 ID를 다시 확인하면서 필요한 이벤트 종류만 한 번 읽어 집계한다. 공정 이벤트는 원래 시각과 발생 건수를, 알람은 분별 발생 건수를 사용한다. 같은 시각의 공정 이벤트도 각각 한도에 포함한다. 스키마 이전 없이 기존 v3 결과에 적용되며 API 응답, 요청당 2초, 공정 이벤트와 알람 분의 개별 한도는 유지한다.

재현 입력은 [반복 HTTP 계측](ANALYSIS_BENCHMARK.md)의 생성 옵션을 `--day --pms 1 --size-mb 176 --submodules 90 --seed 42`로 바꿔 만들었다. 대상일은 `20261006`, 입력은 합성 로그 2,230개·2,048,906행이다. 알람이 없는 하루치 입력이므로 알람 분 집계, 자정 경계 및 작업 격리는 `tests/test_executions_api.py`의 별도 합성 근거로 대조했다.

개발 PC의 Windows 동봉 Python 3.14.10에서 `dev` 39239429로 생성한 약 1.83GiB v3 결과 DB를 보존해 비교했다.

| 경로 | 같은 DB에서의 결과 |
| --- | --- |
| 기존 요약 | HTTP 503. SQL 계측에서 공정 시각 조회에 1.40초를 쓴 뒤 알람 집계 중 2초 예산에 도달했다. |
| 수정 요약 | 재기동 후 첫 HTTP 200에 1.46초, 캐시 hit에 6ms. 2,230개 파일, 실행 558,752개, 사건 216개를 반환했다. |
| 응답 대조 | 기존 코드에서 진단용으로만 조회 시간 한도를 늘려 얻은 응답과 수정 코드의 직렬화 결과가 일치했다. 최초 시각 `2026-10-06T00:03:00.609`는 `FUNC_FNC_PROC_00.log` 1행, 마지막 시각 `2026-10-06T22:19:38.162`는 `FUNC_FNC_POST_22.log` 10행으로 확인했다. |

같은 결과의 첫 공정 타임라인은 `503 QUERY_BUDGET_EXCEEDED`가 재현됐다. 타임라인 조회와 설치파일을 사용한 목표 PC 측정(-89)은 후속 검증에 남아 있다.
