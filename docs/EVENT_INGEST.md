# BE 1 이벤트 배치 저장·조회 (-252)

> 2026-11-02 · -252 MR !162 dev e8b230c 병합·Jira 완료. -255 파일 실행·취소와 -180 경량 저장 행/segment 진입 함수는 dev 병합 완료이며 실제 -84 연결은 후속이다.

## 범위와 연결 지점

`JobContext.persist_files(source, limits=...)`는 비동기 `FileResult` 공급자를 소유한다. 결과 하나를 저장하고 참조를 해제한 뒤 다음 결과를 요청한다. `EventIngest` 자신은 writer 커밋을 기다리는 동안 다음 파일을 가져오거나 큐에 쌓지 않는다(DATA 공급자의 한 파일 앞 미리 받기는 아래). 정상 종료·오류·취소에서 공급자의 `aclose()`를 호출한다.

기존 동기 DATA runner 연결은 `persist_parsed_files(jobs, profile, **options)`를 사용한다. blocking pipe 읽기를 스레드에서 실행하고, 결과 하나를 넘긴 직후 다음 파일의 next()를 하나 미리 요청한다(-552). 호출자가 이 파일을 저장하는 동안 DATA가 다음 파일을 파싱·전달하므로 DATA 시간이 저장 시간에 그대로 더해지지 않는다. 메모리에 머무는 DATA 결과는 저장 중인 것과 받는 중인 것 최대 2개다. `data_results`의 기본 worker는 1이고, 분석 실행기(`FilePipeline`)는 `parse_workers`로 정한다: 혼자 돌면 DATA 기본값(`min(CPU 수, 4)`), 분석이 동시에 돌면 CPU 수를 실행 중 분석 수로 나눈 값(최소 1, 최대 DATA 기본값)이다. 수는 파일 단계를 시작할 때 한 번 정하며, 나중에 들어온 분석 때문에 줄이지 않는다. 실제 작업 설정의 `config.pm`·`config.pm_aliases`와 승인 프로파일을 호출자가 전달한다. thread 읽기가 취소되면 cancel_event를 DATA에 전달하고 진행 중 next()를 회수한 뒤 generator를 닫는다. 다 받기 전에 닫히면(저장 실패·취소) 자체 생성한 event를 set하고, 미리 요청한 next()가 끝나기를 기다린 뒤 닫는다. 빌려준 event면 set하지 않으므로 그 파일 하나의 파싱이 끝날 때까지 기다린다. DATA가 소유 작업자를 정리하며 연속 취소도 실행 중 generator를 먼저 닫지 않는다. 자체 생성한 event만 정상 종료에 set하고 호출자가 빌려준 event는 정상 완료 때 변경하지 않는다. 이미 진행 중인 대형 pipe 수신/역직렬화·네트워크 I/O의 취소 지연 상한은 별도 검증이 필요하다. 파일 메타데이터는 먼저 `put_file`로 등록해야 한다. -560부터 `data_results`는 `parse_files(reader=api.event_rows.read_rows)`로 불러 작업자가 `ParsedEvent` 대신 DB 행 모양(`RowRead`: 줄 번호·`parsed_event` 열 값, 파일에 나온 식별 묶음, 통계·상태)을 만들어 보낸다. 백엔드 메인 프로세스는 GIL 하나로 결과 받기·저장을 하므로, 이벤트 객체 역직렬화와 행 변환을 작업자 프로세스로 옮겼다(실제 규모 하루 이벤트 저장 155.0 → 99.8초, `analysis.bench`). `persist_files`에 `IncrementalRead`를 직접 넘기는 호출(시험·측정 스크립트)은 같은 변환 함수(`to_rows`)로 바꿔 같은 검사를 거친다. JSON으로 바꿀 수 없는 값(`DB_INVALID_JSON`)은 이제 작업자에서 나므로 그 파일의 파싱 실패(`FILE_PARSE_FAILED`)로 보고되고, 필수 종류면 지금처럼 작업이 실패한다(전: 저장 중 예외로 작업 실패).

```python
metrics = await ctx.persist_parsed_files(
    jobs, approved_profile, pm_aliases=config['pm_aliases'], workers=parse_workers(running_jobs),
    limits=BatchLimits(max_rows=5000, max_bytes=4 * 1024 * 1024),
)
# 제한 조회 예시. 실제 BE 2 입력 열은 analysis.pipeline.FIELDS를 따른다.
for batch in ctx.event_batches(file_id, fields=('event_id', 'line_no', 'ts', 'event_type')):
    consume_bounded_projection(batch)
```

카탈로그/범위 선택·중복 파싱 방지·DATA 실행·필수 파일 실패 판정은 [파일 실행 단계](FILE_PIPELINE.md)(-255)에서 연결한다. -180 read_segments/analyze 호출·관계 저장·terminal 확정은 -84 [기본 분석 실행기](JOB_EXECUTOR.md)가 한다. 실행기를 주입하지 않은 `JobService.executor=None`는 queued/awaiting_executor이며 이 포트만으로 분석이 자동 완료되지는 않는다. 읽기 포트는 동기식이므로 실제 비동기 실행기는 DB 페이지 소비를 worker thread 등에서 수행해야 한다. 현재 -180은 경량 Event로 구간을 읽고 analyze에서 전체 segment 목록을 보관한다. ParsedEvent 재생성을 줄인 것과 입력 크기에 무관한 메모리 상한 보장을 구분하고 실제 규모는 별도 측정한다.

## 저장과 실패 경계

- 기본 최대 5,000행/payload 4MiB. 행 하나의 크기는 SQL 인자 중 문자열 값의 UTF-8 바이트 합 + 열마다 8바이트다(-547 전에는 행 전체를 JSON으로 한 번 더 인코딩해 쟀다). SQLite 페이지·Python 객체·RSS 크기와 같지 않다. 배치 한도 외에 직렬화 중인 이벤트 하나가 추가로 존재할 수 있다.
- 쓰기 트랜잭션은 배치마다 하나다(-547). 파일의 첫 배치가 예약(`_event_stream`)·읽기 상태·통계를 함께 쓰고, 마지막 배치가 parsed 확정을 함께 쓴다. 한 배치에 들어가는 파일(하루 대부분)은 커밋 한 번으로 끝난다. 전에는 파일마다 취소 확인·예약·통계·배치·확정으로 커밋이 5번 이상이었다. 작업의 프로파일 버전·모드는 작업당 한 번 읽고 쓸 때마다 다시 확인한다. 파일 사이 취소 확인은 writer 왕복 대신 메모리 취소 신호로 하고(`JobService.cancel`이 DB 다음에 켠다), 쓸 때마다 DB 상태를 다시 확인한다. 파일 실행 단계는 새 파일 메타데이터를 단계마다 한 트랜잭션으로 등록한다(`put_files`, 전부 아니면 아무것도).
- 파일 결과 전체를 다른 목록으로 복제하지 않는다. DATA가 만드는 **파일 하나의 행 목록(-560 전에는 ParsedEvent 목록)과 worker별 파일 메모리**는 여전히 존재한다. 큰 단일 파일의 DATA 스트리밍은 별도 후속이다. 하루치 전체 또는 segment 전체가 제한된다는 의미가 아니다.
- 원래 event_id, byte_offset, 소수 초/현지 ts, PM, args/params/attrs JSON을 보존한다. 새 이벤트의 execution_id는 NULL이고 BE 2 귀속 결과로 후속 갱신한다. process_index는 공정 이벤트만 저장하되 DATA 전체 FileState/ParseStats를 보존한다.
- 파일/프로파일/크기/mtime 일치와 증가하는 행 번호·바이트 위치를 확인한다. 이벤트마다의 파일·종류·프로파일 버전 일치는 작업자가 보낸 식별 묶음으로 파일마다 한 번, 첫 쓰기 전에 확인한다(-560. 전에는 그 이벤트에 이를 때 확인해 앞 배치가 먼저 저장될 수 있었다). 기존 job의 증분 FileState 재사용은 거부한다. 단일 이벤트가 한도를 넘으면 `EVENT_TOO_LARGE`로 거부하고 자르지 않는다.
- `parse_stats_json._event_stream`에 파일 예약 토큰·단계·저장 개수·마지막 저장 행을 기록한다. 같은 파일을 중복 소비하지 못한다. 모든 배치가 커밋된 후에만 파일을 parsed로 확정한다. 기존 스키마 v2/DDL·FK·FULL 기본 내구성은 유지한다.
- 실패한 현재 배치는 롤백된다. 이전 커밋의 근거와 pending 파일의 실제 읽기 상태/통계는 남는다. 첫 배치를 쓰기 전에 실패한 파일(입력 검증·SOURCE_CHANGED·단일 이벤트 초과 등)은 예약 표시와 통계도 남기지 않고 pending 그대로다(-547). 예외는 실행기에서 삼키지 않고 JobService로 전파해야 기존 실패/취소 경로가 pending 파일을 failed/cancelled로 확정한다. 재시도는 새 job에서 처음부터 읽는다.
- DATA timeout/알 수 없는 종류/파일 오류는 검토된 코드만 기록한다. DATA가 반환한 원시 예외 문자열·경로는 사용자 오류나 DB에 복사하지 않는다. 파일 실패를 정상으로 판정하지 않는다.

## 필요한 열만 읽기

`event_batches(file_id, fields=..., limits=...)`는 저장 완료 파일을 **물리 행 번호 순서**로 읽는다. timestamp 정렬·segment 경계·파일 간 정렬은 -180에서 정한다. ts 역전·continuation 행 간격·미완성 마지막 줄을 그대로 보존한다. 기본 필드는 event_id/line_no/byte_offset/ts/submodule/function/event_type/process_type/status다. 추가 필드는 기존 DB 열 allowlist에서 선택한다. JSON 열은 문자열로 유지하며 ParsedEvent/params/attrs 객체를 전부 복원하지 않는다.

숫자 행 구간의 event_id 키를 제한된 JSON 배열로 만들고 기존 `(job_id,event_id)` PK로 조회한다. event_id의 문자 정렬(1,10,2), OFFSET, 하루치 이벤트 정렬·스캔이나 새 인덱스를 사용하지 않는다. 희소한 행도 구간별로 순회하므로 continuation이 매우 많으면 빈 구간 조회 비용이 증가한다.

각 페이지는 조회 키의 UTF-8 바이트 및 행 수를 제한한다. 선택된 값들의 UTF-8 크기+필드당 24바이트로 payload 예산을 계산한다. -300부터 행과 그 크기를 한 쿼리로 물리 행 순서대로 한 줄씩 받고(`UnitOfWork.iterate`), 예산을 넘는 첫 행에서 멈춰 그 뒤 행은 Python으로 가져오지 않는다(이전: 크기 쿼리 → 허용 행 쿼리 두 번). 행 순서 정렬은 SQLite가 페이지(최대 5,000키) 단위로 한다. 이 값은 Python 메모리/RSS나 재직렬화한 JSON 크기의 보장이 아니다. 큰 단일 행은 명시적으로 거부한다. snapshot은 최대 5초 예산이며 yield 전에 닫는다. 취소/종료·미완성 파일을 거부하고, 마지막 페이지를 읽은 같은 snapshot에서 저장 개수와 조회 개수를 대조한다(-300 전에는 다음 snapshot을 하나 더 열었다).

## 계측 해석

| 값 | 의미 |
| --- | --- |
| elapsed_seconds | 소비 시작부터 마지막 입력 종료까지. 공급자 close 시간 제외 |
| input_wait_seconds | 다음 결과 대기. 합성 생성·IPC·작업자 대기가 섞이며 순수 파싱 시간이 아님 |
| parse_reported_seconds | DATA ParseStats.elapsed_ms 합계. 병렬 worker 합계는 wall time과 다름 |
| serialization_seconds | 이벤트 모델→SQL 인자 및 UTF-8 payload 비용 계산 |
| write_wait_seconds | 이 모듈의 writer 호출 대기 합계. 큐·SQL·commit·비동기 복귀 포함 |
| sql_seconds | writer 콜백 안의 검증·SQL·메타데이터 갱신 시간. commit 제외 |
| max_batch_rows/bytes | 커밋 성공한 배치 최대 점유. 전체 파일/프로세스 메모리와 다름 |
| db/wal/shm_bytes | 마지막 writer 호출 뒤 관측한 파일 크기. 없음=0, stat 실패=null |
| max_observed_* | 같은 시점들의 관측 최대. 연속 peak·checkpoint 후 최종 DB 크기가 아님 |

write_wait와 sql의 차이를 순수 commit 시간으로 부르지 않는다. 고정 `ctx.issue` 등 외부 호출은 이 모듈의 write_wait에 포함하지 않는다. 임시 공간·프로세스/자식 RSS의 연속 최고치와 취소 응답 시간은 -89/-188에서 별도 측정해야 한다.

## 재현과 로컬 합성 측정

```powershell
python scripts/benchmark_event_ingest.py --output-dir .build/ingest-new --files 200 --events-per-file 1000 --trace-memory
cd backend
python -m pytest -q tests/test_event_ingest.py tests/test_runner.py
```

측정 명령은 새 폴더에만 합성 DB/measurement.json을 만든다. 기존 폴더·사용자 DB를 덮어쓰지 않는다. 기본 FULL, 옵션 NORMAL은 비교용이다. 아래는 Windows 11, Python 3.14.10, SQLite 3.50.4, 1파일=1,000이벤트, 5,000행/4MiB, tracemalloc 활성화 결과다. generation/trace 비용을 포함하며 실제 파싱·BE 2·AI·설비 PC 결과가 아니다.

| 항목 | 20파일 / 2만 이벤트 | 200파일 / 20만 이벤트 |
| --- | ---: | ---: |
| ingest wall | 2.888초 | 33.414초 |
| serialization | 1.569초 | 18.433초 |
| writer 대기(SQL/commit 포함) | 0.658초 | 7.700초 |
| SQL 콜백 | 0.367초 | 4.177초 |
| projection | 0.275초 | 1.792초 |
| Python traced peak | 2,679,008B | 2,702,480B |
| 마지막 DB/WAL/SHM | 7,270,400 / 4,622,672 / 32,768B | 87,171,072 / 4,606,192 / 32,768B |

파일 수 10배에서 Python 할당 최고치는 약 0.9% 늘었다. 이는 이 합성 소비 경로의 누적 방지 근거이며 전체 앱·작업자 RSS가 이 크기라는 의미가 아니다. 원래 쿼리 벤치마크의 200만 행 159.949초·787.45MiB(Python 3.12/NORMAL/다른 이벤트 구조/checkpoint 후)와 직접 비교하지 않는다. 설비 PC 하루치 206만 줄·실제 파싱 24초·BE 2의 약 2.2KB/이벤트는 전달받은 수치이며 이 명령으로 재검증하지 않았다.

로컬 회귀: 전체 백엔드 1,117개 통과(slow 1개 제외), slow CSV 10만 행 1개·Windows 번들 회귀 8개·API 계약 검사 통과. 전체 실행 이후 추가한 실행기 실패 확정/DB 취소 검사 2개를 포함한 저장·runner 30개도 통과했다. 마지막 HTTP 원문 필드 왕복 assertion은 해당 테스트 1개로 재확인했다. 이 수치를 새 전체 실행의 합계로 합산하지 않는다. 실제 DATA worker→JobContext→SQLite 연결, 기존 HTTP 이벤트 필드/소수 초 왕복, 연속 파일 weakref 해제, 다음 pipe decode 전 해제, 커밋 역압, 중간 SQL 롤백, 취소/실패 파일 상태, byte 제한/초과 거부, 희소/미완성 행·선택 열·PK 쿼리 계획·snapshot 해제를 검증했다.
