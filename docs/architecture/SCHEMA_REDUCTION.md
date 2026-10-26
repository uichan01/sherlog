# SHERLOG 중복·미사용 컬럼 정리

> 적용일: 2026-10-26 · 기준: [테이블 정의서](TABLE_DEFINITIONS.md)

**131개에서 34개를 삭제해 97개 컬럼으로 줄였다.** 11개 테이블과 19개 FK는 유지한다. 기존 컬럼을 다른 JSON에 통째로 옮겨 숨기지 않고, 이미 존재하는 원본에서 읽거나 현재 기능에 쓰지 않는 값을 저장하지 않는다.

| 테이블 | 삭제 컬럼 | 개수 | 처리 |
| --- | --- | --- | --- |
| `parsing_profile` | `name`, `version`, `status`, `source`, `created_at`, `approved_at` | 6 | 이름·버전·상태·생성 방식은 기존 DATA `profile_json`에 이미 있음. 별도 생성·승인 시각은 현재 기능에서 필수 아님 |
| `analysis_job` | `quality_json` | 1 | 파일별 `parse_stats_json`과 작업 상태에서 합계·실패 범위 계산 |
| `log_file` | `resolved_path`, `date`, `hour`, `is_process_file` | 4 | 절대 경로는 당시 루트 설정과 상대 경로로 복원. 날짜·시간·공정 파일 구분은 입력 카탈로그와 프로파일에서 사용하고 DB 복사본은 보존하지 않음 |
| `parsed_event` | `line_no` | 1 | DATA `event_id`의 마지막 콜론 뒤 정수로 정확히 복원. API 필드명은 유지 |
| `execution` | `name`, `process_type`, `wafer_id`, `lot_id`, `slot`, `recipe`, `submodule`, `start_ts`, `end_ts`, `raw_status` | 10 | 실제 시작·종료·부모 공정의 근거 이벤트에서 조회. 원문 값은 `parsed_event`와 `attrs_json`에 한 번만 저장 |
| `normal_baseline` | `name`, `created_at` | 2 | 표시 이름은 PM·레시피·공정 유형·기준 버전으로 구성. 버전 순서 관리에 필요 없는 생성 시각 제거 |
| `incident` | `title`, `code_classification`, `start_ts`, `end_ts`, `created_at` | 5 | 제목·기간은 실제 근거에서 구성. AI 전에는 후보 유형만 표시하고 최종 분류는 AI 응답에서 읽음. 후보 생성 시각은 별도 보존하지 않음 |
| `ai_analysis` | `classification`, `model`, `prompt_version`, `input_tokens`, `output_tokens` | 5 | 실제 요청의 모델·프롬프트와 실제 응답의 분류·usage를 원본 입출력 JSON에서 조회 |
| **합계** | | **34** | |

`event_link`, `baseline_execution`, `incident_evidence`는 중복 원문 컬럼이 아니라 관계·선택·근거를 표현하므로 컬럼을 삭제하지 않았다.

## 유지한 값과 이유

- `profile_version`은 DATA가 사용하는 공통 FK 식별자다. DATA JSON에 있는 name·version을 DB 컬럼으로 다시 복사하지 않지만, 다른 테이블의 안정된 참조 키는 유지한다.
- 모든 작업의 `job_id`는 복합 FK에서 다른 작업의 원문·실행을 섞지 않기 위한 키다. 단순 표시값 중복과 구분한다.
- `read_offset`·`line_count`는 앞서 명시적으로 유지하기로 한 DATA 상태 값이다. 현재 작업을 재개하는 기능은 추가하지 않는다.
- `execution.step_no`는 앞서 합의한 정상 기준 단계 대응용 정수다. `ordinal`은 BE가 관측한 반복·재시도 순서이므로 두 역할을 구분한다.
- `normal_baseline.version`은 UUID인 baseline_id에서 복원할 수 없는 기준 개정 순번이므로 유지한다. 파싱 프로파일 버전에 기준을 묶는 합의도 유지한다.
- 실행 계층·PROC/POST 세트·정상 기준 적용·후보 묶음·사용자 판단·AI 검증은 원문 자체에 없는 결정 결과이므로 필요한 관계와 결과를 보존한다.

## DATA·기능 영향

DATA 출력의 필드명과 파서 코드는 바꾸지 않았다. 기존 ParsedEvent 응답에서 line_no는 ID를 분해해 복원하고 나머지 DATA 값은 기존 이벤트 컬럼·JSON 또는 파일·작업 조인에서 제공한다. 작업은 원문을 한 번 읽고 완료 후 동결한다. 프로파일과 정상 기준의 버전은 고정하며, 원문에 없는 상태·시각·HW 원인을 생성하지 않는다.

인덱스도 삭제 컬럼에 맞춰 정리했다. 타임라인의 동시각 정렬에는 line_no 대신 저장된 byte_offset을 사용하고, 사건 기간은 근거 시각에서 계산한다. 소수 초의 다른 표기를 같은 시각으로 비교하고 경계·직접 귀속 메타데이터에서 실행 속성을 복원하는 방법은 [조회 규칙](QUERY_RULES.md)을 따른다. 프로파일의 중복 이름·버전 UNIQUE와 이벤트의 중복 파일·행 UNIQUE는 제거했다. 현재 UNIQUE 2개·권장 인덱스 11개다.
