# SHERLOG 로컬 실행·저장 계약

> 2026-10-26 · 구현 기준안 · BE 1 / FE 1 / DATA 협의 대상

이 문서는 [API 설계](API_SPEC.md)를 실제 Windows 앱에 연결할 때의 기준이다. S15P31B107-25는 Python 진입점·stdin 세션·단일 loopback 소켓·ready 프레임·health·공통 오류·lifespan 주입을 구현했다. [실행 안내](../BACKEND_SETUP.md)를 따른다. S15P31B107-66은 DB 최초 생성·기존 버전/스키마 검사·소유 잠금·WAL/FK·단일 writer·읽기 snapshot과 health를 연결했다. [SQLite 실행 기반](../architecture/SQLITE_RUNTIME.md)에 사용 인터페이스와 오류를 기록했다. S15P31B107-67은 같은 수명주기에 설정 파일 준비와 GET/PUT·ETag를 연결했다. [설정 API](../SETTINGS_API.md)의 파일·기본 참조·snapshot 규칙을 따른다. -68은 [카탈로그 API](../CATALOG_API.md)의 metadata worker·취소·snapshot 커서를 연결했다. 로그 경로 작업은 최대 2개의 자식 프로세스/5초 실행으로 분리하며 앱 종료 시 생성 중인 자식까지 정리한다. 실제 Windows 패키지의 worker 진입점은 -88에서 연결한다. -71은 [작업 API](../JOBS_API.md)의 중단 job/AI 상태 복구를 준비 전에 수행한다. Electron 기동·전용 종료 제어는 [실행 bridge(-87)](../ELECTRON_BACKEND_BRIDGE.md)에서 구현했다. 저장 구조는 [SQLite DDL](../../backend/storage/schema.sql)을 유지하며 새 테이블·컬럼을 요구하지 않는다.

## 1. 앱 기동과 연결

1. Electron main이 설정 파일과 로컬 결과 폴더를 확인한다. 같은 결과 DB의 중복 소유를 막는 앱 단일 인스턴스 잠금을 잡는다. 결과 폴더의 기존 DB를 초기화 SQL로 덮어쓰지 않는다.
2. main이 실행마다 충분한 난수로 만든 세션 비밀값을 자식 Python 프로세스의 전용 stdin/익명 파이프로 전달한다. 현재 Python 진입점은 session과 절대 result_directory를 담은 UTF-8 JSON 한 줄을 받으며 sqlite_synchronous는 선택 필드다. 실행 인수·URL·표준 로그에 넣지 않는다. renderer에는 비밀값을 넘기지 않는다.
3. Python은 `127.0.0.1:0`에 바인딩한다. OS가 배정한 포트를 같은 소켓으로 사용하며, 빈 포트를 미리 찾았다가 재개방하지 않는다. DB 호환성 확인과 SQLite WAL 복구가 끝난 뒤 stdout에 한 번만 `{"type":"ready","port":실제포트}` 한 줄을 보낸다. 진단 로그는 stderr로 보낸다.
4. main은 자신이 기동한 자식의 ready만 수신하고 세션 헤더를 붙여 health를 확인한다. 20초 안에 준비되지 않으면 준비 실패를 표시하고 해당 자식만 정리한다. 임의의 기존 포트 서버에 연결하지 않는다. 이 시간은 초기 제안이며 배포 PC에서 조정한다.
5. preload는 `operationId`별 타입이 고정된 메서드만 노출한다. main은 호출별 입력을 검사해 API로 전달한다. renderer에 임의 URL·HTTP 메서드·경로·헤더·파일 경로를 실행할 수 있는 범용 메서드를 제공하지 않는다. 기존 `selectFolder()`는 유지한다.
6. Python은 세션을 모든 API에 확인하고 허용하지 않은 Origin/Host를 거부한다. main의 직접 HTTP 호출만 사용하므로 renderer용 광범위 CORS는 필요하지 않다. 브라우저 개발 모드는 계속 명시적 mock을 사용한다.

연결 실패를 빈 목록·성공으로 숨기지 않는다. 서버 기동 실패/종료는 main이 연결 상태로 알려 FE가 분석 시작을 막는다. 실제 bridge의 TypeScript 타입은 OpenAPI DTO와 변환 지점을 대조해 구현한다. -87은 공유 계약 기반 자동 타입 생성·드리프트 검사와 구현된 20개 operationId의 고정 메서드를 제공한다. 화면 어댑터 전환은 FE 후속 범위다.

## 2. 종료와 중단 복구

앱 종료 시 main은 전용 제어 채널로 종료를 요청한다. 새 작업 접수를 중지하고, 진행 중 작업·AI를 안전한 배치 경계에서 취소하며, 파일 상태와 취소 사유를 저장한 뒤 DB 연결을 닫는다. 최대 10초 후 남아 있으면 main이 소유한 자식/worker만 종료한다. 동명의 Python 프로세스를 일괄 종료하지 않는다. 종료 기한도 실제 Windows 패키지에서 검증한다.

**업무 복구는 -71의 JobService가 DB·설정 준비 뒤, HTTP 준비 전에 수행한다.** 비정상 종료 뒤 다음 기동에서는 남은 queued/parsing/analyzing 작업과 queued/running AI를 찾아 중단 사유와 함께 failed로 확정한다. 미커밋 배치는 SQLite가 롤백한다. 커밋된 부분 근거는 유지한다. 파일의 read_offset부터 자동 재개하거나 과거 실행을 새 작업으로 복사하지 않는다. terminal 작업을 다시 실행하는 행위는 새 job_id다.

## 3. SQLite 연결과 동시성

| 항목 | 구현 규칙 | 이유 |
| --- | --- | --- |
| DB 위치 | 결과 DB는 로컬 고정 디스크에 둔다. UNC·매핑 네트워크 드라이브를 결과 폴더로 허용하지 않는다. 원문 루트는 네트워크 경로일 수 있다. | WAL은 같은 호스트의 공유 메모리/잠금에 의존한다. 원문 위치와 DB 위치는 다른 정책이다. |
| 연결별 설정 | 매 연결에 foreign_keys=ON, busy_timeout=5000. DB 초기 준비 때 journal_mode=WAL을 확인한다. | FK 설정은 연결별이다. 잠금 경합을 즉시 오류로 처리하지 않는다. |
| 쓰기 | 하나의 writer 실행기로 순서대로 처리하고 짧은 트랜잭션에 묶는다. 네트워크/AI/파일 읽기를 쓰기 트랜잭션 안에서 기다리지 않는다. | SQLite는 동시에 한 writer만 허용한다. worker별 동시 커밋으로 빨라지지 않는다. |
| 동기화 | 기본 synchronous=FULL. NORMAL은 기동 시 명시적으로 선택한다. 정상 프로세스 오류 복구와 전원 손실 내구성을 구분하고 배포 PC에서 성능을 확인한다. | NORMAL WAL은 전원 손실에서 최근 커밋이 사라질 수 있다. 파싱 재현 가능성만으로 사용자 피드백 유실을 허용했다고 간주하지 않는다. |
| 읽기 | 요청별/소유 스레드별 연결과 짧은 읽기 트랜잭션. worker 간 하나의 연결을 무단 공유하지 않는다. | 긴 reader는 WAL checkpoint 진행을 막을 수 있다. |
| checkpoint | 기본 자동 checkpoint를 출발점으로 삼고 WAL 크기를 측정한다. idle/정상 종료 때 checkpoint 시도. | CSV 스트림 동안 장시간 snapshot을 유지하면 WAL이 커질 수 있다. 매 행/배치 TRUNCATE나 매 작업 VACUUM은 하지 않는다. |
| 부하 제한 | 초기 실행기는 full/process_index 분석을 전역 1개로 시작한다. 같은 PM 중복은 항상 409. 확장 전 목표 PC에서 CPU/RSS/디스크를 측정한다. | API가 다른 PM에 확장 가능해도 동시에 무제한 실행할 필요는 없다. 초과는 503 BUSY다. |
| DB 버전 | 초기 생성과 기존 DB 업그레이드를 구분한다. user_version 등으로 실제 버전 확인 후 지원하지 않는 DB는 시작을 중단한다. | CREATE TABLE IF NOT EXISTS만으로 변경된 스키마가 적용되지는 않는다. v2→v3는 앱 종료 후 명시적 백업·이전 경로를 제공한다. |

근거: [SQLite WAL](https://www.sqlite.org/wal.html), [foreign_keys](https://www.sqlite.org/foreignkeys.html), [synchronous](https://www.sqlite.org/pragma.html#pragma_synchronous). 실제 배포 Python/SQLite 버전에서 STRICT·JSON 함수·트리거 지원도 확인한다. 위 연결·내구성 정책은 -66에서 구현했다. 분석 실행 부하 제한과 업무 상태 복구, 배포 PC 성능 검증은 후속 작업이다. 신규 DB는 DDL과 user_version(현재 3)을 같은 트랜잭션으로 생성하며 기존 버전 0/미지원 버전은 자동 수정하지 않고 거부한다.

동일 PM 작업 중복 검사와 접수, 정상 기준 버전 배정, AI 중복 요청 검사는 writer의 같은 트랜잭션에서 처리한다. `MAX(version)+1`을 읽고 나중에 저장하면 경합할 수 있으므로 BEGIN IMMEDIATE 안에서 조회·삽입한다. feedback_json append도 읽기/변경/쓰기 전체를 원자적으로 처리한다. 존재/호환성 검증을 통과하기 전에 부분 관계를 커밋하지 않는다.

## 4. DATA 입력과 메모리

한 작업은 파일 집합을 중복 제거해 각 파일을 처음부터 한 번 읽는다. full은 공정 파일을 전체 파싱해 이벤트를 보존하고, BE 2가 정한 범위의 나머지 파일을 합친다. 같은 파일에 여러 공정 범위가 겹쳐도 다시 파싱하지 않는다. 공정 경계를 찾으려고 index_day로 읽은 뒤 같은 파일을 full에서 또 읽는 구성을 피한다. 별도 process_index 작업의 결과는 full에 복사하지 않는다.

현재 DATA `read_incremental`은 파일 바이트를 읽고 해당 파일의 ParsedEvent 목록을 반환한다. runner 기본 worker는 4개이며 한 파일의 바이트·줄·이벤트 목록이 함께 존재할 수 있다. **파일별 결과를 즉시 저장해도 최대 메모리가 파일 크기와 무관해지지는 않는다.**

BE는 완료된 파일 결과를 바로 writer로 넘기고 원문/이벤트 목록 참조를 해제한다. 소비 가능한 수보다 많은 파일 작업을 미리 제출하지 않고, 실행 중 worker와 미저장 결과 큐를 제한한다. 초기 동시 파일 수는 1부터 실측한다. 단일 대형 파일에서 메모리 예산을 넘으면 DATA와 배치/스트림 전달 인터페이스를 추가 협의한다. 기존 출력 필드명은 유지한다. 메모리가 부족한 파일을 조용히 자르거나 일부 성공으로 처리하지 않는다.

파일별 결과 저장은 5000행 배치를 측정 출발점으로 삼되 실제 응답성/취소 지연에 맞춰 조절한다. 경계 이벤트는 execution_id=NULL로 먼저 저장한 후 실행/근거를 만들고 귀속을 갱신한다. 공정 복원·정상 기준 계산도 전체 하루 이벤트의 중복 Python 목록을 만들기보다 작업/공정 범위를 제한해 처리한다. DATA FileState 통계는 전달값 그대로 보존한다.

## 5. 조회·집계·원문

- 진행률은 analysis_job/log_file 상태만, 무거운 집계는 terminal summary에서 계산한다. 동결된 코드 집계는 작업 ID별 용량 제한 메모리 캐시로 재사용할 수 있다. 새 작업에 과거 이벤트/실행을 복사하는 캐시와 구분한다. 삭제 시 캐시를 무효화한다.
- 목록 한 페이지에 필요한 실행·시작/종료 이벤트·메타데이터 근거를 묶어서 조회한다. 행 200개에 행별 SQL을 반복하거나 사건마다 AI 전체 이력을 전송하지 않는다. 최종 분류는 검증 성공 selection 응답을 기준으로 계산하고 AI/feedback 갱신 후 해당 조회 캐시만 무효화한다.
- 타임라인은 raw ts 인덱스에서 초 후보 구간을 좁히고 비교 전용 키로 정확하게 필터·정렬한다. keyset의 limit+1로 다음 페이지 유무를 확인한다. 빈 초는 다음 실제 이벤트로 건너뛴다. 전체 공정을 먼저 정렬하거나 OFFSET으로 건너뛰지 않는다.
- [조회 참고 코드](../../scripts/api_query_reference.py)는 **시각이 있는 이벤트의 정방향 기본 조회**만 재현한다. 시각 미상 구간·이전 페이지·anchor·near_errors·다중 필터·미니맵·HTTP 커서 검증은 Repository 통합 테스트에서 추가한다. 내부 scope 10000개 제한은 참고 코드의 제한이며 API의 새 사용자 제한으로 적용하지 않는다.
- 참고 코드의 대화형 조회 예산은 2초다. 초당 이벤트가 매우 조밀하거나 필터 선택도가 낮으면 한 초도 느릴 수 있다. 예산을 넘으면 503을 반환하고 범위 축소를 안내한다. 실제 데이터에서 이 문제가 반복되면 표현식 인덱스의 용량/저장 비용을 함께 측정해 별도 변경한다.
- 미니맵·알람 히스토그램을 스크롤/진행률마다 반복 집계하지 않는다. 필터가 변할 때만 재조회하고 캐시는 크기 제한을 둔다. CSV와 원문 바이트/행 한도는 [API 설계 5장](API_SPEC.md#5-실행타임라인원문)을 따른다.

표현식 인덱스는 쿼리 식과 인덱스 식이 일치해야 한다([공식 설명](https://www.sqlite.org/expridx.html)). 이번에는 저장 DDL의 인덱스를 추가하지 않았다. EXPLAIN QUERY PLAN은 병목 조사용이며 출력 문자열 전체를 제품 호환성 조건으로 고정하지 않는다([공식 설명](https://www.sqlite.org/eqp.html)).

## 6. 인수 테스트 경계

BE 1은 HTTP/세션/취소/중단 복구/원자적 저장·삭제를, BE 2는 실제 실행 복원·상태·경계·정상 비교를, AI는 인용·내용·최종 분류를 검증한다. FE는 현재 mock과 실제 bridge의 타입·표시 차이를 없앤다. 통합 담당은 Windows 패키지에서 같은 합성 입력의 결과 재현성과 최대 RSS·저장 용량·분석 완료 시간·첫/깊은 페이지·취소 응답을 측정한다. 이 조건을 통과하기 전에는 문서만으로 개발·성능 검증이 완료됐다고 표시하지 않는다.

## 7. 프로파일 실행 연결 (-69)

[프로파일 API](../PROFILES_API.md)는 수동 등록·초안 편집·표본 검증·승인을 기존 parsing_profile 4개 컬럼에 연결한다. check_profile(max_lines=200, workers=2)의 DATA 리포트를 그대로 반환하고, Sequence/Submodule 필수와 Alarm 미관측 명시 수락을 승인 조건에 추가한다. 승인 전 규칙·설정·파일 범위·표본 식별/읽기 권한을 확인한다. 승인된 규칙의 재검증은 새 리포트만 반환하고 저장된 승인 근거를 바꾸지 않는다.

검증은 1개만 접수하고 파일당 30초, 전체 내용 검증 60초로 제한한다. 코디네이터 스레드의 cancel_event는 DATA 작업자의 finally 정리를 유도하며 lifespan은 스레드/자식 종료를 기다린다. 파일 I/O는 writer 트랜잭션 밖에서 처리하고 최종 저장은 settings.guard→writer 순서다. HTTP 연결 취소 전에 접수된 원자적 커밋은 완료를 기다린다. 작업 생명주기·중단 복구는 -71에서 구현했으며, 실제 분석 실행기(-84)·AI 제공자 연결, 패키지/목표 PC 검증은 후속 범위다. -70은 [제안 BE 파이프라인](../PROFILE_PROPOSALS_API.md)을 구현했다. provider=None이 기본이며 503 AI_UNAVAILABLE이다. 주입 제공자는 종류별 DATA LogSample을 받고 정확한 전체 입력 토큰 수와 후보·실제 usage를 돌려준다. 전체 준비 예산 120초·한 요청 제한을 적용하고 늦은 제공자 결과는 버리며 소유 task가 정리될 때까지 재접수를 막는다. AI 모델·프롬프트·토크나이저의 실연동 검증은 남아 있다.


## 8. 이벤트·원문 연결 (-76)

[원문 API](../SOURCE_API.md)는 DB snapshot의 이벤트/연결과 별도 원문 I/O를 분리한다. source 작업자는 기존 CatalogRunner의 별도 인스턴스(최대 2개/5초)로 소유하며 HTTP 취소·종료에서 정리한다. 작업에 고정된 루트/프로파일·저장 크기를 사용하고 Windows 파일 핸들 경로도 검증한다. 기존 테이블/컬럼·DATA 계약은 바꾸지 않는다. 실제 통합 실행기와 frozen 작업자 진입점은 -84/-88 후속 범위다.


## 9. 실제 Electron 연결 (-87)

[실행 bridge](../ELECTRON_BACKEND_BRIDGE.md)는 private stdin 세션·ready+health·단일 인스턴스·20개 operationId별 입력/응답 검사를 연결한다. renderer에 세션·포트·범용 URL/헤더 호출을 공개하지 않는다. 종료는 같은 stdin의 shutdown/EOF와 기존 lifespan을 사용하며 Windows에서 PeekNamedPipe 후 제어 바이트를 읽어 DATA spawn을 막지 않는다. Windows job과 POSIX 소유 그룹은 강제 종료 시 해당 자식만 정리한다. 기존 목업 어댑터는 유지하며 실제 화면 전환과 frozen Python 패키지는 후속 작업이다.

## 요청형 AI 수명주기 (-79)

[요청형 AI API](../ANALYSES_API.md)는 같은 lifespan에 AnalysisService를 추가한다. 기본 provider는 없으며 분석 작업 완료 때 자동 호출하지 않는다. HTTP 접수와 서버 소유 commit/dispatch·실행 태스크를 분리하고 종료 시 접수→수락된 publication→실행/제공자 자식을 정리한 뒤 공통 작업·DB를 닫는다. 기존 JobRepository.interrupt가 기동 시 고아 AI를 failed/PROCESS_INTERRUPTED로, 종료 시 남은 active AI를 cancelled/APP_SHUTDOWN으로 확정한다. 과거 completed는 보존한다. 원본 프롬프트·입력 JSON·키는 일반 조회로 내보내지 않는다. 동일 사건·purpose 중복을 writer와 실제 태스크 소유권으로 막으며 외부 I/O 중 DB 트랜잭션을 유지하지 않는다. -85의 [근거/토큰/수치·상태/의미 검토](../EVIDENCE_PIPELINE.md)를 연결했다. 접수한 provider 인스턴스·review_version을 보존하고 정확한 prompt와 선별 장부를 비공개 저장한다. 실제 provider는 별도 제공해야 한다. 과거 검증만 있는 completed는 DB 보존 후 조회에서 REVALIDATION_REQUIRED로 가린다.

## BE 1 이벤트 저장·입력 조회 기반 (-252)

[이벤트 배치 저장·조회](../EVENT_INGEST.md)의 JobContext 포트는 DATA worker 기본 1개로 파일 결과를 하나씩 소비하고 writer 커밋 뒤 다음 결과를 받는다. 배치는 초기 5,000행/직렬화 payload 4MiB이며 취소·중간 실패의 이전 커밋과 실제 읽기 통계를 보존한다. 저장 완료 파일에서 필요한 DB 열을 숫자 행 구간으로 조회하고 snapshot을 yield 전에 닫는다. -180의 경량 저장 행 FIELDS/read_segments/analyze는 dev d796c76에 병합됐고 -84 실제 호출/저장 연결은 후속이다. 기본 executor 미설정 동작·공개 API·스키마 v2를 유지한다. 실제 -84 계산 연결/terminal 판정과 -188 BE 2 규모 측정·-89 목표 PC 하루치 검증은 후속이다.

## BE 1 파일 실행 단계 (-255)

[파일 실행 단계](../FILE_PIPELINE.md)는 parsing 상태에서 접수 시점 루트·PM/별칭·승인 프로파일로 대상/다음 날 공정 파일을 먼저 저장하고, full의 실행 범위별 추가 파일을 DATA files_in_range로 선택한다. 같은 job의 파일은 한 번만 파싱하며 DATA 결과는 파일별 커밋 뒤 해제한다. 메타데이터만 코디네이터에 남기고 실제 관측 시각은 선택 범위와 구분한다. Alarm 파일 준비 여부는 BE 2 alarm_observed나 0건 판정이 아니다. Metadata worker와 DATA 취소 신호를 소유 범위 안에서 정리하며 커밋된 근거는 유지한다. 이 포트는 BE 2 DTO/segment 경계·analyzing/terminal 판정을 대신하지 않으며 기본 실행기는 계속 미설정이다.
