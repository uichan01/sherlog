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

공정의 경계와 직접 귀속된 메타데이터를 묶고, 서로 다른 값은 conflict로 반환한다. `attributes.process_key`(-318)는 설비가 Run 줄에 적은 작업 식별 문자열(Job ID)이다. 저장 이벤트 attrs의 `lot`·`pj`·`job_time`으로 `LOT_PJ@시각`(lot이 없으면 `PJ@시각`)을 만든다. 표시용이다(-339): @ 뒤 시각은 줄 시각과 다를 수 있고(스케줄링의 job 생성 시각으로 알려짐, 미확인), 고유성과 PROC·POST 연결은 가정하지 않는다. 실행은 `execution_id`로 구분한다. pj·job_time이 없으면 missing이며 다른 값으로 대신하지 않는다. Step/Function/Subfunction의 이름은 그 실행의 실제 경계에서 읽는다. 모든 자손의 속성을 무조건 합치지 않는다.

### 공정별 사건 후보 수·알람 수 (-336)

목록·상세의 process 실행 `metrics`에 조회 때 계산한 두 값을 더한다. 저장된 `metrics_json` 키는 그대로 두며 Step·Function·Subfunction 행에는 더하지 않는다.

| 키 | 뜻 | null |
| --- | --- | --- |
| candidate_count | 같은 작업의 사건 후보 중 그 공정에 속한 수. 사건의 실행이 Step·Function이면 부모를 따라 가장 가까운 process로 올려 센다(D04 '주의' 타일과 같은 귀속). 실행이 없거나 부모 process가 없는 사건은 어느 공정에도 세지 않는다 | 작업이 끝나지 않았거나 사건 조회가 한도(MAX_EVIDENCE)를 넘으면 |
| alarm_count | 같은 작업의 `alarm_act` 중 공정 start_ts~end_ts(양 끝 포함, 마이크로초 비교)에 든 수. CLR·RCV는 세지 않는다 | 작업이 끝나지 않았거나, 공정 시작·끝 시각이 없거나 끝이 시작보다 앞서거나(시각 역전), 페이지 시간 범위의 알람 조회가 한도를 넘으면 |

0은 실제로 센 결과다. 알 수 없는 값을 0으로 채우지 않는다. 알람은 한 페이지 공정들의 시간 범위만 `(job_id, ts)` 색인으로 한 번 읽고, 사건 귀속은 웨이퍼 타일과 같은 조상 조회를 한 번 쓴다(공정마다 질의하지 않음). 근거 이벤트는 기존 사건·타임라인 API로 연다.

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
- process_counts(-318)는 그날 공정 행 수다. proc·post는 시작 줄이 이 날 로그에 없는 공정(orphan_end)을 뺀 PROC·POST 수이고, orphan_end는 따로 센다. 전날 시작해 자정 뒤 끝난 공정은 전날 분석에서 짝을 맞추므로(D03) 화면 목록은 orphan_end 행을 기본으로 숨긴다.
- execution_count는 전체 실행 행 수(계층 포함), incident_count는 코드 후보 수다. AI 핵심 오류 수로 대체하지 않는다.
- wafer_tiles는 확인된 wafer_run_id를 배타적으로 센 total/interrupted/attention/clear/unknown이다. 우선순위는 실제 Process End ABORTED → 판단 불가 → 후보 주의 → 특이사항 없음이다. Function만 ABORTED인 것을 웨이퍼 중단으로 바꾸지 않는다. 미연결 process는 unlinked_execution_count로 분리한다. POST는 웨이퍼 실행에 들지 않으므로(D03, -149) 타일과 미연결 수 모두에서 빠진다.
- 식별 충돌, 누락 공정, 불완전 관측/파싱, 미확인 필수 구성, process_index 또는 미완료 분석이면 clear를 확정하지 않는다. 실제 중단 근거는 이런 공백과 함께 보존한다.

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
