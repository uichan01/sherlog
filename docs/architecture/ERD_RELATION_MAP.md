# SHERLOG 이미지·SQL·ERDCloud 관계 대조

> 확인일: 2026-10-26 · 대상: [Mermaid 원본](ERD.mmd), [ERDCloud SQL](ERD_CLOUD.sql), ERDCloud 공개 가져오기 파서

현재 스키마는 중복·미사용 컬럼 34개를 제거한 **11개 테이블·97개 컬럼·19개 FK**다. FK 정의와 아래의 19개 관계 대응은 유지한다.

## 1. 확인 결과

이미지의 `analysis_job → execution : reconstructs`는 SQL의 `execution.job_id → analysis_job.job_id`와 같은 관계다. SQL에는 원래부터 FK가 있었지만, 기존 SQL을 ERDCloud 공개 파서에 넣으면 이 연결이 사라지는 현상을 재현했다. `analysis_job → incident : detects`도 같은 문제였다.

ERDCloud의 현재 공개 가져오기 파서는 한 컬럼에 참조 대상 하나를 저장한다. `execution.job_id`는 작업 FK와 여러 복합 FK에 동시에 포함되므로, 뒤에 읽은 복합 FK의 부모 정보가 직접 작업 참조를 덮어쓴다. 같은 부모를 가리키는 여러 컬럼 관계도 화면에서 묶일 수 있다.

현재 SQL은 **직접 작업 참조인 `fk_execution_job`, `fk_incident_job`을 마지막에 선언**한다. 관계 누락 조치 당시에는 컬럼·PK·FK 자체를 바꾸지 않았고, MySQL 파싱 결과는 FK 순서를 제외하고 동일했다. 이후 DATA 합의에 따른 컬럼 변경과 별개로 이 선언 순서를 유지한다.

| 대조 항목 | 수정 전 | 수정 후 |
| --- | --- | --- |
| SQL의 FK 정의 | 19개 | 19개 유지 |
| 가져오기 파서의 `analysis_job → execution` | 누락 | 존재 |
| 가져오기 파서의 `analysis_job → incident` | 누락 | 존재 |
| 연결 대상 테이블 쌍 | 17쌍 중 15쌍 | 17쌍 모두 존재 |
| 모든 복합 FK 컬럼의 참조 정보 | 일부 덮어쓰기 | 공유 컬럼의 제한은 여전히 존재 |

FK 19개에는 `parsed_event → execution`의 시작·종료 두 관계와 `parsed_event → event_link`의 출발·대상 두 관계가 포함되므로, 서로 다른 부모·자식 테이블 조합은 17쌍이다. **17쌍의 연결이 있다는 것이 FK 19개의 컬럼 정보·카디널리티·표시 선까지 모두 보존된다는 뜻은 아니다.** SQL과 이미지가 정확한 기준이며, ERDCloud SQL 가져오기는 이 제약을 고려해 확인한다.

공개 코드 출처: [ERDCloud 배포 스크립트](https://www.erdcloud.com/12b7b1f0713b49c37cad22bc4c342032bdf7751c.js?meteor_js_resource=true)의 `DDLParser`와 관계 그리기 코드. 이 코드 중 파서만 로컬 격리 환경에서 실행했으며 프로젝트 SQL을 서버에 업로드하거나 계정의 다이어그램을 수정하지 않았다.

## 2. 관계 19개와 FK의 대응

이미지는 부모 → 자식 방향으로 읽고, 아래 SQL 참조는 **자식 컬럼 → 부모 컬럼** 방향으로 읽는다. `reconstructs` 같은 단어는 이미지의 설명용 라벨이다. 테이블·컬럼 COMMENT나 FK 제약 이름으로부터 이 라벨이 자동 생성되는 것은 아니다.

| 이미지 관계 라벨 | SQL 참조: 자식 → 부모 | FK 제약 이름 |
| --- | --- | --- |
| `parses_with` | `analysis_job.profile_version → parsing_profile.profile_version` | `fk_job_profile` |
| `trained_with` | `normal_baseline.profile_version → parsing_profile.profile_version` | `fk_baseline_profile` |
| `scans` | `log_file.job_id → analysis_job.job_id` | `fk_log_file_job` |
| `reconstructs` | `execution.job_id → analysis_job.job_id` | `fk_execution_job` |
| `contains` | `parsed_event(job_id, file_id) → log_file(job_id, file_id)` | `fk_event_file` |
| `owns` | `parsed_event(job_id, execution_id) → execution(job_id, execution_id)` | `fk_event_execution` |
| `parent_of` | `execution(job_id, parent_execution_id) → execution(job_id, execution_id)` | `fk_execution_parent` |
| `starts` | `execution(job_id, start_event_id) → parsed_event(job_id, event_id)` | `fk_execution_start` |
| `ends` | `execution(job_id, end_event_id) → parsed_event(job_id, event_id)` | `fk_execution_end` |
| `source_event` | `event_link(job_id, from_event_id) → parsed_event(job_id, event_id)` | `fk_link_source` |
| `target_event` | `event_link(job_id, to_event_id) → parsed_event(job_id, event_id)` | `fk_link_target` |
| `compares_with` | `execution.baseline_id → normal_baseline.baseline_id` | `fk_execution_baseline` |
| `learns_from` | `baseline_execution.baseline_id → normal_baseline.baseline_id` | `fk_training_baseline` |
| `training_sample` | `baseline_execution(job_id, execution_id) → execution(job_id, execution_id)` | `fk_training_execution` |
| `detects` | `incident.job_id → analysis_job.job_id` | `fk_incident_job` |
| `primary_scope` | `incident(job_id, execution_id) → execution(job_id, execution_id)` | `fk_incident_execution` |
| `supported_by` | `incident_evidence(job_id, incident_id) → incident(job_id, incident_id)` | `fk_evidence_incident` |
| `cited_as` | `incident_evidence(job_id, event_id) → parsed_event(job_id, event_id)` | `fk_evidence_event` |
| `interprets` | `ai_analysis(job_id, incident_id) → incident(job_id, incident_id)` | `fk_ai_incident` |

## 3. 다시 가져올 때 확인할 부분

수정한 SQL 전체를 **새 빈 다이어그램**에 가져와 확인한다. 기존 다이어그램에 같은 테이블을 중복으로 가져오는 방식으로 누락 관계가 갱신된다고 가정하지 않는다.

- `execution.job_id`와 `incident.job_id`의 부모가 `analysis_job.job_id`인지 확인한다.
- 시작·종료 관계는 `execution.start_event_id`, `execution.end_event_id`를 각각 확인한다. 하나의 선으로 보이더라도 두 FK는 SQL에 별도로 존재한다.
- 중복·호출 관계의 출발과 대상은 `event_link.from_event_id`, `event_link.to_event_id`를 각각 확인한다.
- 공유 `job_id`를 가진 복합 FK는 SQL의 컬럼 쌍을 기준으로 검토한다. 화면에 맞추려고 FK 일부를 삭제하거나 ID 컬럼을 중복 생성하지 않는다.
- 사건에 근거가 최소 1개 필요하다는 규칙처럼, 부모에 자식이 반드시 존재해야 하는 업무 규칙은 FK 하나로 강제되지 않는다. 이미지의 최소 개수와 가져오기 도구의 기본 표시는 구분한다.
