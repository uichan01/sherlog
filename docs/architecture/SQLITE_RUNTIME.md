# SHERLOG SQLite 실행 기반

> S15P31B107-66 · 2026-10-27 · BE 1

[초기 DDL](../../backend/storage/schema.sql)의 구조를 그대로 사용하면서 실제 앱의 연결·소유권·트랜잭션을 관리한다. 기능별 Repository는 이 인터페이스 위에 구현한다. 테이블 11개·컬럼 97개·FK 19개·명시 인덱스 11개·트리거 9개·UNIQUE 2개는 변경하지 않았다.

## 생성과 재기동

2026-11-02 -197: 현재 배포 보존 기준은 스키마 v2다. 시작과 오프라인 백업에서 같은 `Database.verify_existing`으로 버전·DDL·FK를 검사한다. 지원 표, 동일 스키마 재설치 보존, 명시적 DB/설정 백업·실패·복구 절차와 검증은 [DB 버전과 재설치 보존](../DB_PRESERVATION.md)을 따른다. v1 미이전 결정과 미지원 버전의 원본 보존 정책은 유지한다.

결과 폴더는 절대 경로의 로컬 고정 디스크여야 한다. Windows는 경로 별칭을 해소한 뒤 볼륨 종류를 검사한다. UNC·장치 경로·매핑 네트워크 드라이브·이동식 드라이브를 거부한다. Linux 개발/CI에서는 NFS·CIFS 등 네트워크 마운트를 거부한다. 이 제한은 결과 DB에 적용한다. 원문 로그 루트의 네트워크 경로 정책은 별개다.

1. 폴더 안 `sherlog.db.lock`을 OS 파일 잠금으로 소유한다. 같은 폴더의 다른 앱은 `DB_IN_USE`로 거부한다. 잠금 파일은 정상 종료 후에도 남기며, 파일 존재 자체로 실행 중을 판단하지 않는다. 프로세스 종료/강제 종료 시 OS가 잠금을 해제한다. DB/잠금 파일의 심볼릭 링크와 하드 링크를 거부한다.
2. **파일이 없는 경우만** 새 `sherlog.db`를 배타적으로 만들고, DDL과 `PRAGMA user_version=3`(storage/database.py의 SCHEMA_VERSION)를 하나의 트랜잭션으로 커밋한다. 초기 생성 실패는 DDL·버전을 롤백한다. 실패한 빈 파일을 자동 삭제하거나 다음 실행에서 재초기화하지 않는다.
3. 기존 파일은 읽기 전용으로 먼저 검사한다. `user_version=3` 및 배포 DDL의 테이블·인덱스·트리거 SQL과 정확히 일치해야 한다. 예외는 하나다: 실행별 이벤트 색인 `ix_parsed_event_3`은 새 DB가 `WHERE execution_id IS NOT NULL` 부분 색인으로 만들고(이벤트를 넣을 때 이 색인을 건드리지 않는다), 그 전에 만든 DB의 전체 색인도 같은 버전으로 그대로 받는다(-561). 둘 다 `execution_id = ?` 조회에 같은 답을 주고, 기존 DB는 고치지 않는다. `foreign_key_check` 결과도 비어 있어야 한다. 그 뒤 쓰기 연결을 연다. 기존 파일에 초기 생성 DDL이나 자동 보정 SQL을 실행하지 않는다.
4. 매 연결에 `foreign_keys=ON`, `busy_timeout=5000`, 선택한 `synchronous`를 적용한다. writer 하나만 페이지 캐시를 64MiB(`cache_size=-65536`, 기본 2MiB)로 둔다. 하루치 이벤트 삽입과 `execution_id` 채우기가 시각순 색인 페이지를 파일 전체에 흩어 바꾸기 때문이다(-553). reader는 기본값이다. writer가 WAL을 설정·확인하고 reader도 WAL을 확인한다. SQLite 3.38+ 및 JSON 함수가 필요하다.

**과거에 schema.sql만 수동 실행한 DB는 user_version=0이므로 거부한다.** 2026-10-30 모듈 식별 변경(analysis_job·normal_baseline의 pm → module_id)으로 버전 2가 되었고, 출시 전 로컬 더미 데이터뿐이라 팀 결정으로 버전 1 DB는 이전하지 않고 DB_UNSUPPORTED_VERSION으로 거부한다(새 결과 폴더로 시작). 0·알 수 없는 버전·상위 버전을 자동 채택하지 않는다. 마이그레이션은 별도 작업이며, 오류 해결 목적으로 기존 파일을 지우거나 버전 숫자만 올리지 않는다. 배포 데이터에 대한 업그레이드를 이번 작업에서 수행하지 않았다.

잠금은 이 규칙을 따르는 SHERLOG 프로세스 간 소유권 제어다. 외부 SQLite 도구까지 차단하지는 않는다. 외부 writer 경합은 SQLite 잠금과 5초 timeout으로 처리한다. 실행 중 DB·WAL·SHM·잠금 파일을 수동 이동/삭제하지 않는다.

## Repository에서 쓰는 인터페이스

`backend`를 Python 작업 디렉터리로 사용한다.

```python
from pathlib import Path
from storage import Database, DatabaseSettings, encode_json

with Database(DatabaseSettings(Path('results').resolve())) as db:
    # SQL은 프로그램이 정하고 값은 항상 바인딩한다.
    def save(unit):
        unit.execute(
            'INSERT INTO parsing_profile(profile_version, profile_json) VALUES (?, ?)',
            (profile.version_id, encode_json(profile.model_dump(mode='json'))),
        )
    db.write(save)

    with db.reader() as reader:
        rows = reader.fetchall(
            'SELECT profile_version, profile_json FROM parsing_profile',
            json_columns={'profile_json': dict},
        )
```

`profile`은 호출자가 검증한 DATA ParsingProfile이다. 이 코드는 공통 연결 사용 예시이며 등록/승인 API와 도메인 Repository는 -69에서 구현한다.

| API | 동작 |
| --- | --- |
| `write(callback)` | 전용 writer 스레드 하나에서 `BEGIN IMMEDIATE` → callback → commit. 어느 단계든 실패하면 전체 rollback |
| `await awrite(callback)` | 같은 writer에 제출하고 비동기로 기다림. HTTP async handler에서 사용 |
| `reader()` | 호출 스레드 소유의 읽기 전용 연결과 짧은 snapshot. 종료 시 rollback/close |
| UnitOfWork | `execute`/`executemany`는 rowcount, `fetchone`/`fetchall`은 dict, `scalar`는 첫 값. cursor/connection을 반환하지 않음 |
| `checkpoint()` | writer에서 PASSIVE checkpoint. SQLite의 `(busy, log, checkpointed)` 반환 |
| `close()` | 신규 접수 중단 → 열린 reader 종료 대기 → 이미 접수한 쓰기 완료 → PASSIVE checkpoint/연결 종료 → 소유권 해제 |

callback은 동기 함수이며 짧은 DB 작업만 수행한다. 파일 읽기·AI·네트워크·다른 writer 결과를 기다리지 않는다. callback 안에서 DB의 `write`/`close`를 재호출하거나 reader 안에서 같은 DB를 닫으면 거부한다. UnitOfWork를 다른 스레드나 유효 범위 밖으로 넘기지 않는다. `awrite` 대기 취소는 이미 실행 중인 커밋을 취소하지 않으므로 작업 취소 경계는 -71에서 별도로 관리한다.

Repository SQL은 트랜잭션 제어·SAVEPOINT·DDL·ATTACH·PRAGMA 변경을 수행할 수 없다. sqlite authorizer로 FK OFF나 중간 COMMIT을 차단한다. callback이 SQL/복원 오류를 잡아 숨겨도 해당 단위 작업은 커밋하지 않는다. 원래 예외를 잡아 일부 행만 커밋하는 방식으로 우회하지 않는다.

## 순환 FK와 원자적 갱신

이벤트와 실행의 순환 참조는 FK OFF로 해결하지 않는다. 파일별 배치/분석 결과 저장의 한 writer callback에서 다음 순서를 사용한다.

1. job과 파일 등 선행 행이 존재하는지 확인한다.
2. 이벤트를 `execution_id=NULL`로 삽입한다.
3. 해당 Run/End 이벤트를 참조하는 실행을 삽입한다.
4. 같은 작업의 이벤트를 해당 실행 ID로 갱신하고 귀속 관계를 저장한다.
5. 업무 검증을 통과한 경우에만 callback을 끝내 커밋한다. 중간 실패는 전체 rollback한다.

정상 기준 버전은 같은 writer callback에서 `MAX(version)+1` 조회·기준 삽입·baseline_execution 삽입까지 처리한다. feedback도 조회 → JSON 배열 변경 → UPDATE 전체를 같은 callback에 둔다. 읽기를 미리 끝낸 뒤 별도 쓰기를 제출하면 유실 갱신이 생길 수 있다. 테스트는 16개 동시 요청에서 버전/포함 실행/feedback의 누락이 없는지 검사한다. 실제 기준 키·프로파일 호환성·분류 검증은 -81 등 기능별 Repository가 수행한다.

## 내구성·직렬화·오류

기본은 `synchronous=FULL`이다. 사용자 피드백을 포함한 커밋의 전원 손실 내구성을 우선한다. `DatabaseSettings(..., synchronous='NORMAL')` 또는 기동 JSON의 `sqlite_synchronous: "NORMAL"`로 명시적으로 선택할 수 있다. NORMAL은 WAL에서 정상 프로세스 오류 복구를 지원하지만 전원 손실 시 최근 커밋을 잃을 수 있다. OFF/그 밖의 값은 거부한다. 실제 디스크·파일시스템의 fsync 보장과 배포 PC 성능은 별도로 확인한다. [SQLite WAL](https://www.sqlite.org/wal.html) · [synchronous](https://www.sqlite.org/pragma.html#pragma_synchronous)

읽기는 짧게 유지하고 SQLite 기본 자동 checkpoint를 사용한다. idle 시 PASSIVE를 요청할 수 있으며 종료 때도 시도한다. 실패한 checkpoint를 이유로 WAL 파일을 삭제하지 않는다. 장시간 CSV/페이지 탐색을 열린 reader 하나로 유지하지 않는다.

`encode_json`은 객체/배열을 UTF-8 친화적인 JSON으로 저장하고 NaN·Infinity·비문자열 객체 키를 거부한다. `decode_json`은 기대한 객체/배열 형태를 확인한다. `row_to_dict(..., json_columns=...)`는 지정 컬럼을 객체/배열로 복원하며 선택 JSON의 SQL NULL을 유지한다. 필드명·원문 ts 정밀도·시간대 문자열은 변경하지 않는다. DTO/업무 의미 검증은 호출자 책임이다.

| 오류 코드 | 처리 |
| --- | --- |
| `DB_PATH_NOT_LOCAL` / `DB_IN_USE` | 422 / 409. 위치 또는 중복 앱 확인 |
| `DB_UNSUPPORTED_VERSION` / `DB_SCHEMA_MISMATCH` / `DB_CORRUPT` | 503. 시작 중단, 기존 DB 자동 수정 없음 |
| `DB_BUSY` / `DB_IO_ERROR` / `DB_NOT_READY` | 503, retryable=true. 경합/입출력/준비 상태 확인 |
| `DB_READ_ONLY` / `DB_ACCESS_DENIED` / `DB_DISK_FULL` | 503, retryable=false. 쓰기 권한·공간 확인 |
| `DB_CONSTRAINT` / `DB_INVALID_JSON` | 409 / 422. 저장 단위 전체 rollback |
| `DB_OPERATION_NOT_ALLOWED` / `DB_QUERY_ERROR` | 500. 호출 코드 수정 필요 |

StorageError는 SQL·바인딩 값·원문·키·경로를 공개 메시지로 넘기지 않는다. HTTP에서 발생하면 기존 ErrorResponse/request_id에 연결한다. 시작 오류는 ready를 출력하지 않고 종료한다. HTTP health는 **DB 생성/호환성·FK·WAL 준비 완료**를 포함한다. 분석 엔진 준비나 중단 job/AI 상태 복구(-71)를 의미하지 않는다.

## 검증 범위

`backend/tests/test_storage_runtime.py`는 합성 임시 DB로 최초 생성·재기동·스키마 대조·순환 FK·중간 rollback·16개 동시 갱신·실제 busy timeout·읽기 snapshot·종료 대기·동일/다른 프로세스 소유·강제 종료 뒤 커밋 WAL 복구·미지원 버전 보존·네트워크 경로·읽기 전용·JSON을 검사한다. 디스크 부족/IO 오류는 엔진 오류 주입으로 검증하며 실제 디스크를 채우지 않는다. Windows Python 3.12.14 / SQLite 3.53.1에서 검증했다. API 테스트는 DB 준비 뒤 health 및 호환 불가 DB에서 ready 미출력을 확인한다. Linux에서도 같은 테스트를 CI로 실행한다.

[설정 파일·ETag(-67)](../SETTINGS_API.md)는 구현했다. 기능별 Repository/API(-69/-71/-81 등), job/AI 중단 상태 복구(-71), Electron 종료 제어(-87), DB 마이그레이션은 후속 범위다.


## CSV 동결 작업 lease (-75)

`Database.job_lease(job_id, timeout=5)`는 공통 writer 큐에서 획득을 직렬화하고 연결/쓰기 트랜잭션을 붙잡지 않는다. 대기 초과는 DB_BUSY(503)이며 취소된 큐 항목이 늦은 lease를 생성하지 않도록 정리한다. writer 연결의 TEMP 트리거는 lease가 있는 작업의 analysis_job/log_file/parsed_event/execution 추가·변경·삭제를 `DB_JOB_IN_USE`(409)로 거부한다. 다른 작업과 AI/feedback은 영향을 받지 않는다. main schema.sql·user_version·11개 테이블/97컬럼·인덱스는 유지하며 임시 트리거는 연결 종료 시 사라진다. 후속 -86 purge도 공통 writer를 사용한다.

[미니맵·CSV API](../TIMELINE_EXPORT_API.md)는 lease 안에서 전송 전 행 한도를 검사하고 배치별 read snapshot을 닫은 뒤 네트워크로 보낸다. 중단·실패·종료·120초 만료 시 lease를 해제하며, CSV를 읽지 않는 수신자도 소유 타이머로 정리한다. 스트림 중 배치 사이 writer 커밋·checkpoint와 실제 삭제 거부/해제를 검증한다.

## 에러 사전 v3 (-198)

독립 불변 사전 테이블을 추가한다. v2 DB는 시작 시 자동 변경하지 않으며 [DB 보존 안내](../DB_PRESERVATION.md)의 백업 후 명시적 이전을 사용한다. 스냅샷 도구는 v2/v3의 전체 DDL을 구분해 검증한다. 기존 분석·AI 결과는 변경하지 않는다.
