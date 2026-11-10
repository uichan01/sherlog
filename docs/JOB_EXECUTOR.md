# 기본 분석 실행기 (-84)

> 2026-11-02 · S15P31B107-84 · `backend/api/job_executor.py`의 `run_job`

앱 진입점(`python -m api`)과 미리보기 연결판(`deploy/preview/serve_live.py`)은 `create_app(config, job_executor=run_job)`으로 이 실행기를 주입한다. 접수한 작업은 더 이상 `queued/awaiting_executor`에 머물지 않고 파싱·분석·저장 뒤 `completed` 또는 `failed`/`cancelled`가 된다. `create_app`의 기본값 `job_executor=None`은 테스트용으로 그대로 두며, 실행기를 주입하지 않으면 기존처럼 대기한다.

## 순서

2026-11-10 -529: 아래 단계는 작업별로 독립 실행한다. `JobService`가 full/process_index 합쳐 최대 3개 작업을 동시에 시작하고 나머지는 접수 순서대로 대기시킨다. 각 작업의 FilePipeline·DATA 작업자·취소 신호·진행률·결과는 분리하며 SQLite 쓰기만 기존 단일 writer의 배치 경계를 공유한다. 한 작업의 취소·실패는 다른 작업을 종료하지 않는다. 실행·접수 상한과 종료 규칙은 [작업 API](JOBS_API.md#대기열과-병렬-실행--295--529)를 따른다.

같은 날 진행률 후속: 공정 파일은 커밋된 파일 크기 비율로 0~30%, 나머지 파일은 30~50%를 보고한다. BE 계산은 50%에서 완료를 기다리고 저장 단계는 실제 커밋한 결과 행의 비율로 80~99%를 보고한다. 100%는 `complete(required_ok=True)`가 확인한 뒤에만 표시한다. 분모는 단계별 확정 작업량이며 예상 시간이나 가짜 완료 건수를 사용하지 않는다.

| 단계 | 호출 | 상태·진행률 |
| --- | --- | --- |
| 1. 공정 파일 | [FilePipeline](FILE_PIPELINE.md) `process_files()`: 대상 날짜와 다음 날 공정 파일 | parsing |
| 2. 대상 범위 | 저장된 공정 줄(`ts`, `event_type`)만 읽어 범위를 계산한다. 시작은 대상 날짜 00:00이다. 끝은 대상 날짜 끝(23:59:59.999999)과 다음 날 첫 공정 Run 직전의 마지막 공정 줄 중 늦은 쪽이다. 그래서 자정을 넘는 공정은 End까지 본다. 대상 날짜에 공정 줄이 없으면 범위는 없다 | parsing 30 |
| 3. 나머지 로그(full) | 그 범위로 `read_window()`를 호출하고 `seal_catalog(start, end)`로 관측 범위를 확정한다. process_index는 1단계에서 확정한다 | parsing |
| 4. BE 2 | [-180](BE_IMPLEMENTATION_STATUS.md#be-2-진입-함수--180-병합-완료) `read_segments` → `analyze`: 계층·귀속·링크·사건 후보 | analyzing 50 |
| 5. 저장 | 실행 → 이벤트 귀속(`parsed_event.execution_id`) → event_link → 사건 → 근거 순서로 저장한다. 묶음 하나가 writer 트랜잭션 하나이며, 행 수는 BatchLimits.max_rows(기본 5,000)를 넘지 않는다 | analyzing 80 |
| 6. 완료 | `complete(required_ok=True)` | completed 100 |

필수 파일 실패(REQUIRED_FILE_FAILED)·공정 파일 없음(NO_PROCESS_FILES)·Alarm 미수락은 파일 단계가 예외로 올린다. 그러면 JobService가 이미 커밋한 행은 보존한 채 failed/cancelled로 확정한다. 취소 신호는 파일 단계와 `event_batches`의 페이지마다 확인한다.

## 판단 규칙

- **대상 범위 = 대상 날짜 하루 전체**(-183): 공정 밖의 독립 Function·알람, 그리고 로그가 끊긴 공정의 마지막 공정 줄 뒤에 시작한 Function도 저장한다. 공정 줄 구간만 쓰던 -84 범위에서는 이들이 빠졌다. 예: 생성기 RS2의 조사 대상 Function, S0의 마지막 공정 뒤 복구 ERROR.
- **대상 범위 밖 제외**: 자정을 넘는 공정의 End와 다음 Run을 보려고 다음 날 공정 파일까지 읽는다. 다만 시작(없으면 끝) 근거가 대상 범위 끝보다 늦은 실행과 그 자손은 저장하지 않는다. 그런 실행에 귀속된 줄은 `execution_id=NULL`로 남는다. trigger가 범위 끝보다 늦은 사건도 저장하지 않는다.
- **complete(구간)**: 선택 범위 끝에서 잘린 구간은 False다(공정 파일은 다음 날 23시, 나머지는 범위 끝 시각의 파일). 실패한 파일 바로 앞에서 끊긴 구간도 False다. 그런 구간에서 열린 Run은 missing_end가 아닌 range_cut이 된다.
- **alarm_observed**: full에서 범위의 Alarm 날짜 파일을 확보하고, 저장된 Alarm 파일이 전부 alarm 종류·parsed 상태·read_offset=size_bytes·error 없음·partial/unparsed 0일 때만 True다(-192). 파일이 있어도 미완성 마지막 줄이나 해석 불가 줄이 있으면 False다. process_index와 Alarm 미관측 수락은 False이며, 이때 알람 수는 0이 아니라 null이다.
- **대상 날짜 공정 없음**: 시각이 있는 공정 줄이 없으면 NO_PROCESS_RUNS를 진단에 남긴다. 범위 없이 확정하며 실행은 0개다.
- **반복 묶음**(-181): 범위 밖 제외를 마친 사건에 `group_repeats`를 적용한다. 그래야 묶인 사건이 저장하지 않은 실행을 가리키지 않는다. 기준·측정은 [사건 API](INCIDENTS_API.md#반복-묶음과-선별-값-181). `repeat.occurrences`의 사건·실행 ID도 다른 ID처럼 이스케이프한다.
- **파라미터 기준**(-186): 고른 기준에 파라미터 항목이 있으면 경량 이벤트에서 param 줄의 값(`params_json`, 그 줄만 풀어 둠)과 값 주인(attrs `owner`)을 읽어 공정 시간 안 Function 실행 평균을 비교한다. 범위 밖이면 공정당 `parameter_out_of_range` 사건이다.
- **정상 기준**(-182): 접수 때 고른 기준(`baseline_id`가 있는 선택)을 불러온다. 확인된 recipe(-72 메타데이터 confirmed)와 공정 종류가 같은 대상 공정마다 -80 `compare()`로 비교하고, 그 공정 행의 `execution.baseline_id`에 기준을 남긴다(편차가 없어도 남긴다. AI 근거가 이 칸으로 기준을 찾는다). |편차| > 작업 정책 `deviation_percent`인 항목이 있으면 공정당 사건 하나(`duration_deviation`, [사건 API](INCIDENTS_API.md#후보-생성-규칙과-metrics))를 만든다.
  - 기준의 rules_version이 작업 정책과 다르면 비교하지 않고 BASELINE_RULES_MISMATCH를 진단에 남긴다(AI 근거도 그 기준을 거부한다).
  - 기준과 레시피·공정 종류가 같은 대상 공정이 없으면 BASELINE_NO_MATCHING_RUNS를 남긴다. 비교 없는 결과를 정상으로 숨기지 않는다.
- AI는 자동 호출하지 않는다.

## 저장 형식 변환

BE 2 출력은 그대로 두고, 실행기가 [실행 조회](EXECUTIONS_API.md#be-2-저장-연동-기준)의 저장 기준에 맞춘다.

| BE 2 | 저장 |
| --- | --- |
| `metadata_refs` = `{키: {status, event_ids}}` | event_id 문자열 배열(중복 제거·정렬). 상태는 조회가 attrs로 다시 계산한다 |
| `boundary_event_id` (boundary_only) | 같은 값을 `boundary_end_event_id`에도 둔다. 조상의 End인지는 조회가 확인한다 |
| 실행·사건 ID(`process:<event_id>`, `<rule>:<event_id>`) | `%`→`%25`, `/`→`%2F`로 이스케이프한다. 부모·wafer_run·귀속·사건 실행 ID와 metrics의 `linked_execution_ids`, `alarm_links[].incident_id`에 같은 규칙을 적용한다 |

ID 이스케이프 이유: DATA event_id에는 `/`가 들어 있다. uvicorn은 경로를 한 번 디코딩한 뒤 라우팅하므로, `/`가 든 ID는 `/executions/{execution_id}`, `/incidents/{incident_id}`(feedback·analyses 포함)로 찾을 수 없다(404). 클라이언트는 받은 ID를 그대로 `encodeURIComponent` 한 번만 하면 된다. 이벤트 조회는 이미 쿼리 파라미터(`event_id`)를 쓴다.

## 메모리 한계

-180 `analyze`는 구간 전체를 목록으로 보관한다. 실행기는 범위 끝 이후 event_id 집합도 메모리에 둔다(다음 날 공정 파일 나머지). 하루치 RSS·저장 시간은 -188/-89에서 측정한다. 이 구현의 테스트 통과를 목표 PC 성능 통과로 표시하지 않는다.

## 검증

`backend/tests/test_job_executor.py`는 실제 카탈로그·DATA 자식 프로세스·SQLite·HTTP로 검증한다.

- full/process_index: 자정을 넘는 공정, End 없는 공정(missing_end 사건), 다음 날 첫 Run 제외·귀속 NULL, 관측 범위, completed/100, 실행·사건 목록 API.
- 정상 기준(-182): 생성기 S0 하루를 분석한 작업의 깨끗한 PROC로 기준을 만든다(실제 `POST /api/normal-baselines`). 같은 날을 그 기준으로 다시 분석하면 같은 레시피 PROC 전부에 `baseline_id`가 남는다. 사건은 5%를 넘는 공정과 정확히 같다(표본 11개 중 6개). 사건 수치·근거 역할도 확인하고, AI 근거(`applied_baseline`)가 그 기준을 찾는지 본다. 규칙 버전이 바뀐 작업은 BASELINE_RULES_MISMATCH만 남긴다.
- end-to-end 회귀(-183): dummy_etch 프로파일과 생성기 하루치 시나리오 전부(S0~S5, RS0~RS2). 기본 `pytest`는 S0·S1·RS2만 돌고, 나머지 6개는 `slow`다(CI `backend-slow`: 실행기·분석·파싱·생성기가 바뀔 때, 태그·Run pipeline은 항상). 실제 접수 경로(JobService 디스패치)로 실행한 뒤 실행 목록·사건 목록·요약·타임라인 HTTP와 실행·사건 상세를 확인한다. 이어서 두 가지를 확인한다.
  - 저장된 실행·사건 ID가 같은 파일을 DB 없이 메모리에서 분석한 결과(`test_incidents.analyze_run`)와 같다. DATA → SQLite → 실행기 → 저장 사이에서 빠지거나 더해진 것이 없다는 뜻이다.
  - 생성기 정답(`ground_truth.json`)을 만족한다. 따로 남은 ERROR 사건 수 = 복구 오류 수다. 중단 공정은 조사 대상 Function에 연결된다(RS0은 호출한 AGN 함수와, -337부터 같은 Step 자식으로 이어진 PHY 함수도 공정 사건에 합쳐진다. RS1은 인터록 알람 time_only). RS2는 조사 대상 Function이 missing_end다. SUCCESS 시나리오에는 공정 중단이 없다. S3(Function 반복)·S4(파라미터 이동)는 BE 2 규칙이 아직 없어 정답 대조에서 뺀다(파라미터는 -186).

Starlette TestClient는 경로를 두 번 디코딩한다. 그래서 상세 조회는 서비스로 확인하고, 실제 uvicorn에서는 이스케이프한 ID가 한 번 인코딩으로 200을 받는 것을 따로 확인했다. 결과 화면 전체 통합(-227)·사건/AI 근거(-192)·취소/복구 실제 분석(-195)·목표 PC(-89)는 후속이다.

-192의 [실제 사건·근거 통합 검사](INCIDENT_INTEGRATION.md)는 uvicorn loopback을 사용해 사건 상세·AI 요청의 ID를 한 번만 URL 인코딩하고 목록→상세→이벤트/원문→AI 근거 패키지까지 확인한다. TestClient 우회에 의존하지 않는다.
