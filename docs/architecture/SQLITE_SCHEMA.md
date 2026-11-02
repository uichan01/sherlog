# SHERLOG SQLite 초기 스키마

> 기준: [TABLE_DEFINITIONS.md](TABLE_DEFINITIONS.md) · 작성일: 2026-10-26

실행 파일은 [backend/storage/schema.sql](../../backend/storage/schema.sql)이다. **12개 테이블·99개 컬럼·19개 FK·UNIQUE 2개·명시적 인덱스 11개**를 정의서와 같은 이름·순서·자료형·NULL·기본값으로 생성한다. 테이블별 PK와 UNIQUE의 자동 인덱스는 11개 명시적 인덱스에 포함하지 않는다. 중복 컬럼이나 관리용 테이블을 추가하지 않았다.

## 1. 실행 조건

- SQLite **3.38.0 이상**, JSON 함수가 포함된 빌드를 사용한다. 전체 테이블에 STRICT를 적용해 INTEGER 열에 임의의 문자열이나 소수 값이 들어가지 못하게 한다. `TEXT(JSON)`은 실제 SQL에서 TEXT이며 일반 rowid 테이블을 사용한다. STRICT의 무손실 타입 변환은 허용된다. [STRICT 공식 문서](https://www.sqlite.org/stricttables.html), [JSON 공식 문서](https://www.sqlite.org/json1.html)
- **새 빈 DB에 한 번 적용하는 초기 생성 SQL**이다. 기존 DB를 최신 구조로 바꾸는 업그레이드 마이그레이션은 아니다. 기존 테이블과 충돌하면 실패하며 IF NOT EXISTS로 구조 불일치를 숨기지 않는다.
- SQL 안의 BEGIN IMMEDIATE/COMMIT이 전체 생성 작업을 묶는다. 열린 트랜잭션이 없는 연결에서 실행하고, 실패하면 호출자가 ROLLBACK한다. SQL에 DROP이나 기존 데이터 삭제는 없다.
- `PRAGMA foreign_keys=ON`은 **모든 DB 연결에서, 트랜잭션 시작 전에** 실행하고 결과가 1인지 확인한다. 이 SQL을 실행한 첫 연결에서만 켜는 것으로 끝내면 안 된다. [SQLite 외래 키 공식 문서](https://www.sqlite.org/foreignkeys.html)

저널 모드·동기화·잠금 대기 시간은 스키마와 분리해 BE 연결 정책에서 정한다. 이 SQL은 WAL이나 synchronous 설정을 임의로 바꾸지 않는다.

## 2. DDL 단독 검증 예시

실제 앱은 [SQLite 실행 기반](SQLITE_RUNTIME.md)의 Database를 사용한다. 아래는 DDL 자체를 검증하기 위해 저장소 루트에서 실행하는 예시다. 이 예시만 실행한 DB는 user_version=0이며 앱이 자동 채택하지 않는다. `result_dir`는 실제 프로그램에서 설정한 결과 폴더로 바꾸고, 배포 시에는 SQL 파일을 패키지 리소스에 포함한다. 생성 시점에는 분석 작업과 AI 요청을 시작하지 않는다.

```python
import sqlite3
from pathlib import Path

result_dir = Path("output")
result_dir.mkdir(parents=True, exist_ok=True)
schema = Path("backend/storage/schema.sql").read_text(encoding="utf-8")
connection = sqlite3.connect(result_dir / "sherlog.db")
try:
    if sqlite3.sqlite_version_info < (3, 38, 0):
        raise RuntimeError("SQLite 3.38.0 이상이 필요합니다")
    connection.execute("PRAGMA foreign_keys=ON")
    if connection.execute("PRAGMA foreign_keys").fetchone()[0] != 1:
        raise RuntimeError("SQLite 외래 키를 활성화할 수 없습니다")
    if connection.execute("SELECT json_valid('{}')").fetchone()[0] != 1:
        raise RuntimeError("SQLite JSON 함수가 필요합니다")
    connection.executescript(schema)
    if connection.execute("PRAGMA foreign_key_check").fetchone() is not None:
        raise RuntimeError("외래 키 검증에 실패했습니다")
except Exception:
    connection.rollback()
    raise
finally:
    connection.close()
```

S15P31B107-66은 이 DDL을 변경 없이 앱 수명주기에 연결하고 새 파일에만 user_version을 원자적으로 설정한다(2026-10-30 모듈 식별 변경 후 2). 기존 파일에 이 예시를 재실행하지 않는다. v3는 -198 에러 사전 테이블을 추가한다. v2→v3 명시적 백업·이전은 [보존 안내](../DB_PRESERVATION.md)를 따른다.

## 3. SQL이 보장하는 제약

| 대상 | 적용 내용 |
| --- | --- |
| 전체 테이블 | 정의서의 NOT NULL·PK·자료형·기본값, 필수 식별자의 빈 문자열 차단, JSON 구문 및 객체/배열 구분 |
| 전체 FK | 19개 참조의 실제 컬럼·순서 유지, 작업 소속은 job_id 포함, ON DELETE/UPDATE RESTRICT |
| parsing_profile | name·양의 정수 version·status·source·log_types 배열의 최소 형태, DATA 방식의 profile_version 일치 |
| analysis_job | 상태 목록, 8자리 날짜 형식, progress 0~100, 처리 중/완료의 started_at, 종료 상태와 finished_at의 일치 |
| log_file | 원본 상대 경로의 슬래시 구분, 크기·줄 수의 음수 금지, 0≤read_offset≤size_bytes, 작업/루트/경로 유일성 |
| parsed_event | byte_offset≥0, ID 끝의 양의 정수 행 번호 형식, DATA 이벤트·공정·레벨·파싱 상태 어휘와 상태 간 일관성 |
| parsed_event | level/level_source 동시 존재, ok의 사유 없음·partial/unparsed의 사유 존재, unparsed의 유형/레벨 없음, process_type 적용 유형 제한 |
| 시각 | DATA ts의 선택적 소수 1~6자리 문자열 형식, 앱 시각의 UTC Z 형식. 저장값 정규화 없음 |
| execution | 유형·페어링 상태 목록, ordinal≥1, step_no는 Step에서만, baseline_id·wafer_run_id는 process에서만, 자기 부모·동일 시작/종료 이벤트 차단 |
| event_link | 유형·확실성 목록, 자기 연결 금지, duplicate 양끝의 BINARY 문자열 순서 정규화 |
| normal_baseline | PROC/POST·version≥1, PM/recipe/process_type/version 유일성 |
| baseline_execution | included는 0 또는 1 |
| incident/evidence | 빈 후보 유형 금지, 근거 역할 목록과 복합 PK |
| ai_analysis | 목적·상태 목록, 종료 상태와 finished_at 일치, completed에는 응답 존재 |

raw `status`(원문 SUCCESS/ABORTED 등)·파일 `log_type`·후보 `candidate_type`은 확장 가능한 문자열이다. DATA가 정의한 EventType 16종은 SQL에도 같은 목록을 사용한다. BE·AI의 상태·유형·근거 역할은 정의서의 현재 제안 목록을 초기 스키마 어휘로 사용했으며, 합의로 확장하면 정의서·SQL·테스트를 함께 갱신한다.

JSON NULL 문자열은 객체나 배열이 아니므로 거부한다. 선택 JSON의 **SQL NULL**은 허용한다. JSON 내부의 전체 스키마·숫자 단위·참조 존재는 아래 BE 검사 범위다. 앱·로그 시각 CHECK는 문자열 형식을 검사하며 실제 달력 날짜·시간의 유효성과 선후 관계는 BE가 검사한다. [SQLite CHECK 공식 설명](https://www.sqlite.org/lang_createtable.html#check_constraints)

## 4. 트리거 12개

| 종류 | 개수 | 보장 |
| --- | ---: | --- |
| 작업의 승인 프로파일 검사 | 2 | 작업 INSERT 및 profile_version UPDATE 시 approved 프로파일 필요 |
| 정상 기준의 승인 프로파일 검사 | 1 | 기준 INSERT 시 approved 프로파일 필요. 기준 UPDATE 자체는 불변 트리거로 차단 |
| 승인 프로파일 원본 불변 | 2 | 승인 profile_version/profile_json UPDATE 및 기존 승인 ID에 대한 INSERT/REPLACE 차단 |
| 정상 기준 행 불변 | 2 | 기준 UPDATE 및 기존 PK/범위 버전을 덮어쓰는 INSERT/REPLACE 차단 |
| 실행 부모 순환 금지 | 2 | 실행 INSERT 및 부모/식별자 UPDATE에서 여러 부모를 경유하는 순환 차단 |
| 에러 사전 snapshot 불변 | 3 | UPDATE/DELETE·동일 ID INSERT/REPLACE/IGNORE 차단 |
| **합계** | **12** | |

승인 프로파일의 validation_json·generation_json 갱신은 원본 규칙 갱신과 구분한다. 승인 규칙·정상 기준을 수정하려면 새 버전을 INSERT한다. 기존 승인 ID나 기준 버전에는 INSERT OR IGNORE/REPLACE를 이용한 재등록도 허용하지 않으므로 먼저 기존 행을 조회한다. 업데이트 트리거만으로는 REPLACE의 삭제+삽입을 막을 수 없어 삽입 검사도 뒀다.

부모 순환 탐색은 같은 작업 안에서 수행하고 UNION으로 중복 노드를 제거한다. 확인하지 못한 중간 계층을 만들지 않아도 되므로 모든 실행이 반드시 네 단계의 부모를 갖도록 강제하지 않는다.

## 5. BE가 트랜잭션 확정 전에 보장할 규칙

다음 항목은 누락된 FK가 아니다. 여러 행·JSON 의미·승인 판단을 함께 검사하거나 저장·삭제 도중의 임시 상태를 허용해야 하는 업무 규칙이다. 일부 행 검사와 트리거가 있다고 이 규칙까지 구현됐다고 간주하지 않는다.

| 규칙 | BE가 검사할 이유·시점 |
| --- | --- |
| 프로파일 전체 유효성·검증 통과 후 승인 | 정규식 컴파일·샘플 검증·사용자 승인은 DATA 모델/검증기와 승인 흐름에서 확인 |
| DATA event_id 전체 형식·파일 일치·출력 모델 | SQL은 끝의 행 번호 형식만 검사. 조인한 source_root/source_file와 ID가 정확히 일치하는지는 ParsedEvent 검증 |
| 날짜·시각의 실제 유효성·선후·정확한 차이 | 원형 문자열은 보존하며 조회 전용 키·정수 마이크로초로 계산. raw 문자열 경계 비교 금지 |
| 실행 경계·pairing_status의 최종 일치 | 이벤트와 실행은 순환 FK이므로 저장/삭제 중 NULL 경계가 잠시 필요. 최종 paired/고아 End/경계 계산·이벤트 유형을 확정 전에 검사 |
| 기준 적용·학습의 PM/레시피/공정 유형/프로파일 일치 | recipe는 여러 근거의 attrs에서 충돌까지 검사해야 함. FK는 기준 존재만 보장 |
| 학습은 완료 공정·포함 표본 최소 1개 | 기준 행을 먼저 넣고 후보 관계를 같은 트랜잭션에서 추가하므로 개별 INSERT 직후에는 표본 0개가 가능 |
| 기준 학습 관계·표본·통계의 동결 | 기준 행 UPDATE/REPLACE는 DB 차단. baseline_execution 변경/삭제와 metrics 내부 sample_refs의 의미 검사는 BE에서 새 버전 정책 적용 |
| 사건 근거 최소 1개 | 사건 INSERT 후 incident_evidence를 같은 트랜잭션에서 저장하고 확정 전에 검사 |
| 완료/실패/취소 작업의 결과 동결 | 작업과 자식 행의 쓰기·삭제 권한 및 작업 생명주기를 Repository에서 통합 검사. 이 SQL이 작업 동결 전체를 자동 구현하지는 않음 |
| PROC/POST 세트 | 확인된 공정끼리만 묶고 세트당 유형별 최대 1개·추정 웨이퍼 생성 금지를 검사 |
| AI 완료 판정 | 응답 객체의 실제 스키마·인용 파일/행/시각/수치·포함 정상 표본을 검증. 응답 객체 존재만으로 인용 검증 통과를 뜻하지 않음 |
| 학습/로컬 설정/JSON 참조 보존 | 관계 FK는 삭제를 막지만 외부 설정과 JSON 내부 참조는 BE에서 함께 확인 |

세부 저장·복원 규칙은 [QUERY_RULES.md](QUERY_RULES.md)를 따른다. 앱 설정 JSON의 기준 참조나 검사 실패를 숨기기 위해 FK를 끄지 않는다.

## 6. 저장·삭제 순서

이벤트를 `execution_id=NULL`로 저장 → 실행 INSERT → 이벤트 귀속 UPDATE 순서를 같은 트랜잭션에서 수행한다. FK는 즉시 검사하며 임의 지연 FK나 복합 ON DELETE SET NULL을 추가하지 않았다. 후자는 필수 job_id까지 NULL로 만들 수 있다.

삭제는 학습/설정 참조·진행 중 작업을 확인하고 종료시킨 뒤 AI 요청·사건 근거·이벤트 연결 → 사건 → 이벤트 귀속 NULL 및 실행 시작/종료/부모 NULL → 실행 → 이벤트 → 파일 → 작업 순서로 처리한다. 중간 참조 해제를 허용하기 위해 pairing_status별 경계 존재 조합을 행 CHECK로 고정하지 않았다. 삭제 전체와 최종 상태 검사는 BE의 한 트랜잭션에서 처리한다.

## 7. 검증

[test_sqlite_schema.py](../../backend/tests/test_sqlite_schema.py)는 참고용 생성기가 아닌 **배포할 schema.sql 자체**를 메모리 SQLite에 적용한다. 정의서 컬럼·NULL·기본값·PK·19개 FK의 실제 양끝과 순서·2개 UNIQUE·11개 인덱스를 독립적으로 대조한다.

SQLite 3.53.1에서 신규 SQL 테스트 **106개**, 기존 DATA 모델·프로파일 테스트 **37개**, 합계 **143개 통과**를 확인했다. FK 위반·타입/JSON/상태/범위 위반·부모 순환·승인 규칙 및 기준 덮어쓰기·동일 시각 원형 보존·삭제 순서를 검사했다. DATA 예제 25개도 이 SQL로 저장·복원해 모델 값이 같은지 확인했고 foreign_key_check와 integrity_check를 통과했다. 실패한 초기 생성의 ROLLBACK도 검사했다. Mermaid·SVG의 모든 컬럼/키와 ERDCloud SQL의 전체 컬럼·FK를 정의서에 대조하는 테스트도 포함한다. 최신 dev에서 백엔드 전체 204개 테스트가 통과했다.

```powershell
cd backend
python -m pytest tests/test_sqlite_schema.py tests/test_models.py tests/test_profile.py -q
```

이 검증은 실제 설비 PC·사용자 DB에 적용한 결과가 아니며, 운영 Repository·API·버전 업그레이드 마이그레이션은 후속 구현 대상이다.
