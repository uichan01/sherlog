# SHERLOG ERDCloud SQL 가져오기

## 1. 사용할 파일

[ERD_CLOUD.sql](ERD_CLOUD.sql)의 **전체 내용**을 복사해 ERDCloud의 SQL 가져오기 입력에 붙여넣는다. DBMS를 선택하는 항목에서는 **MySQL**을 사용한다. 파일 끝의 `ALTER TABLE`까지 포함해야 FK 관계가 모두 연결된다.

| 항목 | 포함 수 |
| --- | --- |
| 테이블 | 11개 |
| 컬럼 | 97개 |
| PK | 11개 |
| SQL에 선언한 FK | 19개. 화면의 선 수와 다를 수 있음 |
| UNIQUE 제약 | 2개 |
| 테이블 COMMENT | 11개 |
| 컬럼 COMMENT | 97개 |

테이블·컬럼 COMMENT에는 한글 이름과 짧은 용도를 넣었다. 긴 설명·상태값·담당·업무 검증 규칙은 [테이블 정의서](TABLE_DEFINITIONS.md)를 함께 본다. 전체 구조는 [ERD 문서](ERD.md)와 같다.

**스키마의 기준은 [TABLE_DEFINITIONS.md](TABLE_DEFINITIONS.md)다.** 이 SQL과 ERD 이미지는 정의서의 전체 97개 컬럼을 같은 순서로 포함한다. 이미지의 자료형은 정의서의 SQLite 표기를 쓰고, 이 SQL은 아래 표의 MySQL 변환 규칙을 적용한다. 변환된 SQL 타입을 SQLite 구현 기준으로 사용하지 않는다.

프로그램에서 실제 테이블을 만들 때는 [SQLite 초기 생성 SQL](../../backend/storage/schema.sql)과 [적용 안내](SQLITE_SCHEMA.md)를 사용한다. 이 문서의 ERDCloud SQL은 시각화 가져오기용이다.

**ERDCloud 가져오기 주의:** 공유 `job_id`를 가진 복합 FK는 앞선 연결을 덮어쓸 수 있다. 현재 파일은 `analysis_job → execution`, `analysis_job → incident`가 유지되도록 선언 순서를 조정했다. 전체 19개 관계의 컬럼 대응과 남아 있는 도구 제한은 [관계 대조표](ERD_RELATION_MAP.md)를 따른다. `reconstructs` 같은 이미지 설명 라벨은 SQL 가져오기로 자동 표시되지 않는다.

## 2. SQL 표기 기준

이 파일은 **ERDCloud 시각화를 위한 MySQL DDL**이다. Windows 프로그램의 SQLite 저장 설계를 MySQL로 변경하거나 실제 DB를 생성하는 작업은 아니다.

| 항목 | 가져오기용 SQL 표기 |
| --- | --- |
| 테이블·컬럼 설명 | MySQL `COMMENT` 문법 |
| 내부 식별자 | `CHAR(36)` |
| DATA 이벤트 ID | `VARCHAR(255)`. 원래 ID 문자열 형식 유지 |
| 파싱 프로파일 버전 ID | `VARCHAR(191)` |
| 가변 JSON | `LONGTEXT`. 컬럼 COMMENT에 JSON임을 표시 |
| 로그·앱 시각 | `VARCHAR(32)`. 현지 로그 시각과 UTC 앱 시각의 의미 유지 |
| 파일 크기·바이트 위치·줄 수 | `BIGINT UNSIGNED` |
| 논리값 | `TINYINT UNSIGNED`. 0/1 의미는 COMMENT와 정의서 참조 |
| 관계 | 같은 작업의 `job_id`를 포함한 복합 FK 유지 |
| 순환 참조 | 테이블을 먼저 만든 뒤 `ALTER TABLE`로 FK 19개 추가 |

중복 정리로 기존 131개에서 34개를 삭제해 현재 97개 컬럼이다. 테이블 11개·FK 19개는 유지하며 삭제 값의 조회 위치는 [컬럼 정리 내역](SCHEMA_REDUCTION.md)을 따른다. read_offset·line_count·execution.step_no는 앞서 합의한 대로 유지한다.

문자열 길이는 MySQL의 키·인덱스 표기를 위한 시각화용 값이다. 실제 SQLite `TEXT`나 기존 DATA 모델에 새 길이 제한을 적용하는 합의가 아니다. 운영 저장 시에는 실제 로그 경로·ID 길이를 확인한다.

JSON의 `{}`·`[]` 기본값, JSON Schema 검증, 상태값·수치 범위, 승인 버전 불변, 같은 PM·레시피의 정상 기준 적용 등은 기존 정의서의 BE 검증 규칙이다. 가져오기용 SQL은 이 규칙을 모두 DB 제약으로 바꾸지 않는다. 모든 FK 삭제·갱신 동작은 `RESTRICT`로 표기했다.

`COMMENT`와 `CREATE TABLE`의 문법 기준은 [MySQL 공식 문서](https://dev.mysql.com/doc/refman/8.4/en/create-table.html)를 따른다.

## 3. 검증 범위

MySQL 문법 파서로 파일 전체를 검사하고, 테이블·컬럼·NULL 허용·PK가 정의서와 같은지 확인했다. FK 양쪽의 자료형·길이와 참조 PK, ERD 원본의 19개 관계도 대조했다. 모든 테이블과 컬럼에 한글 COMMENT가 존재한다.

추가로 정의서 13.1절의 복합 FK를 읽어 실제 자식·부모 컬럼과 그 순서까지 SQL에 직접 대조했다. UNIQUE 2개·권장 인덱스 11개·숫자 기본값 3개도 일치하며, 자세한 표는 [검증 결과](ERD_CLOUD_AUDIT.md)를 따른다. JSON 기본값 9개는 기존 안내대로 BE가 적용한다.

ERDCloud 공개 가져오기 파서를 로컬에서 실행해, 기존 파일에서 작업 관계 두 개가 누락됨을 재현하고 수정 파일에서 두 연결이 존재함을 확인했다. 수정 후 부모·자식 테이블 쌍 17개는 모두 존재한다. 도구가 공유 컬럼의 FK를 하나만 유지하거나 같은 테이블 사이 관계를 합칠 수 있으므로, SQL의 FK 19개가 화면 선 19개로 표시된다고 보장하지 않는다.

ERDCloud 계정의 실제 다이어그램을 생성하거나 저장하지는 않았다. 새 빈 다이어그램에 가져온 뒤 테이블 11개·컬럼 97개와 코멘트를 확인하고, 관계는 [대조표](ERD_RELATION_MAP.md)의 FK 컬럼을 기준으로 검토한다.
