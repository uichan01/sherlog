# SHERLOG 테이블 정의서·ERDCloud SQL 검증 결과

> 확인일: 2026-10-26 · 기준: [TABLE_DEFINITIONS.md](TABLE_DEFINITIONS.md) · 대상: [ERD_CLOUD.sql](ERD_CLOUD.sql)

## 1. 결론

테이블 정의서의 컬럼 표와 13.1절의 복합 FK 표를 SQL에서 파싱한 구조에 직접 대조했다. **11개 테이블·97개 컬럼·PK 11개·FK 19개에 누락·추가가 없으며, 컬럼 순서·NULL 허용·PK 구성·FK 양쪽 컬럼 순서가 일치한다.** FK를 부모·자식 테이블 이름만으로 비교하지 않고 복합키의 실제 컬럼까지 확인했다.

정의서의 UNIQUE 2개, 권장 인덱스 11개, 숫자 기본값 0인 3개 컬럼도 SQL에 일치한다. 테이블 COMMENT 11개와 컬럼 COMMENT 97개가 모두 있다. 중복·미사용 컬럼 34개를 제거해 131개에서 97개로 줄였다. 남긴 컬럼의 이름·자료형·필수 여부와 19개 FK는 유지했다.

## 2. 테이블별 대조

| 테이블 | 컬럼 수 | PK 컬럼 순서 | 선언한 FK 수 | 결과 |
| --- | --- | --- | --- | --- |
| `parsing_profile` | 4 | `profile_version` | 0 | 일치 |
| `analysis_job` | 12 | `job_id` | 1 | 일치 |
| `log_file` | 10 | `job_id`, `file_id` | 1 | 일치 |
| `parsed_event` | 20 | `job_id`, `event_id` | 2 | 일치 |
| `execution` | 12 | `job_id`, `execution_id` | 5 | 일치 |
| `event_link` | 6 | `job_id`, `from_event_id`, `to_event_id`, `link_type` | 2 | 일치 |
| `normal_baseline` | 7 | `baseline_id` | 1 | 일치 |
| `baseline_execution` | 5 | `baseline_id`, `job_id`, `execution_id` | 2 | 일치 |
| `incident` | 6 | `job_id`, `incident_id` | 2 | 일치 |
| `incident_evidence` | 4 | `job_id`, `incident_id`, `event_id`, `role` | 2 | 일치 |
| `ai_analysis` | 11 | `job_id`, `analysis_id` | 1 | 일치 |
| **합계** | **97** | **PK 11개** | **19** | **일치** |

## 3. FK 19개 대조

다음 참조는 자식 → 부모 방향이다. 모든 FK의 삭제·갱신 동작은 정의서와 같이 RESTRICT이며, 양쪽 컬럼의 MySQL 자료형·길이도 같다.

| SQL 제약 이름 | 자식 컬럼 | 부모 컬럼 | 정의서 13.1절과 비교 |
| --- | --- | --- | --- |
| `fk_job_profile` | `analysis_job(profile_version)` | `parsing_profile(profile_version)` | 일치 |
| `fk_baseline_profile` | `normal_baseline(profile_version)` | `parsing_profile(profile_version)` | 일치 |
| `fk_log_file_job` | `log_file(job_id)` | `analysis_job(job_id)` | 일치 |
| `fk_event_file` | `parsed_event(job_id, file_id)` | `log_file(job_id, file_id)` | 일치 |
| `fk_event_execution` | `parsed_event(job_id, execution_id)` | `execution(job_id, execution_id)` | 일치 |
| `fk_execution_parent` | `execution(job_id, parent_execution_id)` | `execution(job_id, execution_id)` | 일치 |
| `fk_execution_start` | `execution(job_id, start_event_id)` | `parsed_event(job_id, event_id)` | 일치 |
| `fk_execution_end` | `execution(job_id, end_event_id)` | `parsed_event(job_id, event_id)` | 일치 |
| `fk_execution_baseline` | `execution(baseline_id)` | `normal_baseline(baseline_id)` | 일치 |
| `fk_link_source` | `event_link(job_id, from_event_id)` | `parsed_event(job_id, event_id)` | 일치 |
| `fk_link_target` | `event_link(job_id, to_event_id)` | `parsed_event(job_id, event_id)` | 일치 |
| `fk_training_baseline` | `baseline_execution(baseline_id)` | `normal_baseline(baseline_id)` | 일치 |
| `fk_training_execution` | `baseline_execution(job_id, execution_id)` | `execution(job_id, execution_id)` | 일치 |
| `fk_incident_execution` | `incident(job_id, execution_id)` | `execution(job_id, execution_id)` | 일치 |
| `fk_evidence_incident` | `incident_evidence(job_id, incident_id)` | `incident(job_id, incident_id)` | 일치 |
| `fk_evidence_event` | `incident_evidence(job_id, event_id)` | `parsed_event(job_id, event_id)` | 일치 |
| `fk_ai_incident` | `ai_analysis(job_id, incident_id)` | `incident(job_id, incident_id)` | 일치 |
| `fk_execution_job` | `execution(job_id)` | `analysis_job(job_id)` | 일치 |
| `fk_incident_job` | `incident(job_id)` | `analysis_job(job_id)` | 일치 |

## 4. 동일한 SQL 문자열이 아닌 항목

이 파일은 SQLite 실행용 마이그레이션이 아니라 ERDCloud의 MySQL 가져오기용 표현이다. 다음 표기는 의도적으로 변환하거나 BE에서 적용한다.

| 정의서의 의미 | ERDCloud SQL 표현 | 검토 기준 |
| --- | --- | --- |
| SQLite TEXT 식별자·시각·문자열 | CHAR, VARCHAR, TEXT 또는 LONGTEXT | 이름·NULL·키 구조는 유지. VARCHAR 길이는 시각화용이며 DATA에 새 제한을 적용하지 않음 |
| TEXT(JSON) | LONGTEXT | JSON을 저장한다는 의미 유지. SQL COMMENT에는 짧은 한글 이름·용도를 기록 |
| INTEGER, REAL | INT/BIGINT/TINYINT UNSIGNED, DOUBLE | 가져오기 안내의 MySQL 타입 변환 적용. FK 양쪽 선언은 동일 |
| JSON 기본값 {}·[] 9개 | SQL DEFAULT를 생략하고 BE가 제공 | 정의서와 가져오기 안내에 명시한 적용 위치 차이. 숫자 기본값 0인 3개는 SQL DEFAULT 0으로 대조 |
| 상태 enum·범위·승인 불변·JSON Schema·같은 PM/프로파일 기준 검사 | BE 검증 규칙 | 가져오기 DDL에 CHECK·트리거를 모두 추가하는 범위가 아님 |
| 사건당 근거 최소 1개, 부모 순환 금지 | BE 트랜잭션·업무 검증 | FK 존재만으로 보장할 수 없는 규칙이므로 정의서대로 별도 구현 |

따라서 **컬럼·키·관계 구조의 일치**와 **운영 저장·업무 검증 구현 완료**는 구분한다. 운영 SQLite DB·마이그레이션을 적용한 검증은 아니다. 별도의 메모리 SQLite에서 DATA 예제 25개와 프로파일 원본을 저장·복원해 기존 모델과 값이 같은지 검사했고, 삭제한 line_no의 ID 복원과 소수 초 자릿수 보존을 확인했다.

[설계 검토](ERD_REVIEW.md)에서는 정의서의 19개 FK를 실제로 생성한 별도 SQLite에 대해 17개 시나리오도 검사했다. 같은 작업의 참조·속성 복원·시각 비교·기준 범위·삭제 순서의 참고 검증이며, BE Repository·동결 정책이 이미 구현됐다는 뜻은 아니다. 중복 제거 후 조회 규칙은 [QUERY_RULES.md](QUERY_RULES.md)를 따른다.

## 5. ERDCloud 화면 검증의 한계

검증은 MySQL 문법 파서와 ERDCloud 공개 가져오기 파서의 로컬 실행으로 수행했다. 사용자의 ERDCloud 계정에 다이어그램을 저장하거나 현재 화면을 직접 확인하지 않았다.

현재 공개 가져오기 파서에서는 공유 job_id가 있는 복합 FK의 컬럼 참조를 덮어쓰거나 같은 테이블 사이 관계를 묶을 수 있다. SQL에 FK 19개가 있어도 화면의 선 수·관계 라벨이 그대로 일치한다고 보장하지 않는다. 작업 연결 두 개가 유지되는 선언 순서를 보존했고, 부모·자식 테이블 쌍 17개가 모두 남는지 별도 검사한다. 실제 검토 방법은 [관계 대조표](ERD_RELATION_MAP.md)를 따른다.
