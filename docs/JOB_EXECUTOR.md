# 기본 분석 실행기 (-84)

> 2026-11-02 · S15P31B107-84 · `backend/api/job_executor.py`의 `run_job`

앱 진입점(`python -m api`)과 미리보기 연결판(`deploy/preview/serve_live.py`)은 `create_app(config, job_executor=run_job)`으로 이 실행기를 주입한다. 접수한 작업은 더 이상 `queued/awaiting_executor`에 머물지 않고 파싱·분석·저장 뒤 `completed` 또는 `failed`/`cancelled`가 된다. `create_app`의 기본값 `job_executor=None`은 테스트용으로 그대로 두며, 실행기를 주입하지 않으면 기존처럼 대기한다.

## 순서

| 단계 | 호출 | 상태·진행률 |
| --- | --- | --- |
| 1. 공정 파일 | [FilePipeline](FILE_PIPELINE.md) `process_files()`: 대상 날짜와 다음 날 공정 파일 | parsing |
| 2. 대상 공정 범위 | 저장된 공정 줄(`ts`, `event_type`)만 읽어 범위를 계산한다. 시작은 대상 날짜의 첫 공정 줄이고, 끝은 다음 날 첫 공정 Run 직전의 마지막 공정 줄이다. 다음 날 Run이 없으면 마지막 공정 줄까지다 | parsing 30 |
| 3. 나머지 로그(full) | 그 범위로 `read_window()`를 호출하고 `seal_catalog(start, end)`로 관측 범위를 확정한다. process_index는 1단계에서 확정한다 | parsing |
| 4. BE 2 | [-180](BE_IMPLEMENTATION_STATUS.md#be-2-진입-함수--180-병합-완료) `read_segments` → `analyze`: 계층·귀속·링크·사건 후보 | analyzing 50 |
| 5. 저장 | 실행 → 이벤트 귀속(`parsed_event.execution_id`) → event_link → 사건 → 근거 순서로 저장한다. 묶음 하나가 writer 트랜잭션 하나이며, 행 수는 BatchLimits.max_rows(기본 5,000)를 넘지 않는다 | analyzing 80 |
| 6. 완료 | `complete(required_ok=True)` | completed 100 |

필수 파일 실패(REQUIRED_FILE_FAILED)·공정 파일 없음(NO_PROCESS_FILES)·Alarm 미수락은 파일 단계가 예외로 올린다. 그러면 JobService가 이미 커밋한 행은 보존한 채 failed/cancelled로 확정한다. 취소 신호는 파일 단계와 `event_batches`의 페이지마다 확인한다.

## 판단 규칙

- **대상 범위 밖 제외**: 자정을 넘는 공정의 End와 다음 Run을 보려고 다음 날 공정 파일까지 읽는다. 다만 시작(없으면 끝) 근거가 대상 범위 끝보다 늦은 실행과 그 자손은 저장하지 않는다. 그런 실행에 귀속된 줄은 `execution_id=NULL`로 남는다. trigger가 범위 끝보다 늦은 사건도 저장하지 않는다.
- **complete(구간)**: 선택 범위 끝에서 잘린 구간은 False다(공정 파일은 다음 날 23시, 나머지는 범위 끝 시각의 파일). 실패한 파일 바로 앞에서 끊긴 구간도 False다. 그런 구간에서 열린 Run은 missing_end가 아닌 range_cut이 된다.
- **alarm_observed**: full에서 범위의 Alarm 날짜 파일을 확보하고, 저장된 Alarm 파일이 전부 alarm 종류·parsed 상태·read_offset=size_bytes·error 없음·partial/unparsed 0일 때만 True다(-192). 파일이 있어도 미완성 마지막 줄이나 해석 불가 줄이 있으면 False다. process_index와 Alarm 미관측 수락은 False이며, 이때 알람 수는 0이 아니라 null이다.
- **대상 날짜 공정 없음**: 시각이 있는 공정 줄이 없으면 NO_PROCESS_RUNS를 진단에 남긴다. 범위 없이 확정하며 실행은 0개다.
- **정상 기준**: 편차 사건 연결은 -182 범위다. 기준을 선택한 작업은 BASELINE_NOT_COMPARED를 진단에 남긴다. -203 연결에서는 저장 후 `attach_selected_baselines`가 동일 module/profile/규칙 버전과 확정 Recipe·PROC/POST의 선택 기준을 Process의 `baseline_id`에 기록한다. AI API와 같은 `applied_baseline` 검증으로 포함 표본과 원문 출처를 확인하며, 잘못된 선택은 BASELINE_ATTACHMENT_FAILED로 실패한다. 이는 BE 편차 사건 계산을 수행했다는 뜻이 아니다. 사용자가 AI 버튼을 눌렀을 때 Toby는 해당 포함 표본으로 기존 정상 통계를 구성한다. 선택하지 않은 기준을 자동 선택하지 않는다.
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
- 존재하지 않는 정상 기준 선택은 실패하며, BE 편차 계산 미수행 진단도 보존한다.
- dummy_etch 프로파일과 생성기 하루치(S1 중단, S5 복합 오류, RS1 알람). 실제 접수 경로(JobService 디스패치)로 실행한 뒤 실행 목록·사건 목록·요약·타임라인 HTTP와 실행·사건 상세를 확인한다.

Starlette TestClient는 경로를 두 번 디코딩한다. 그래서 상세 조회는 서비스로 확인하고, 실제 uvicorn에서는 이스케이프한 ID가 한 번 인코딩으로 200을 받는 것을 따로 확인했다. 결과 화면 전체 통합(-227)·사건/AI 근거(-192)·취소/복구 실제 분석(-195)·목표 PC(-89)는 후속이다.

-192의 [실제 사건·근거 통합 검사](INCIDENT_INTEGRATION.md)는 uvicorn loopback을 사용해 사건 상세·AI 요청의 ID를 한 번만 URL 인코딩하고 목록→상세→이벤트/원문→AI 근거 패키지까지 확인한다. TestClient 우회에 의존하지 않는다.
