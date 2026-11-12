# SHERLOG 테이블 정의서

> 작성일: 2026-10-26 · 수정: 2026-11-02 (-198, v3 에러 사전) · 대상: SQLite · 상태: 중복 제거·조회 정합성 검토 반영 설계안

**구현 기준은 이 문서다.** 12개 테이블·99개 컬럼·19개 FK를 정의한다. [ERD](ERD.md), [Mermaid 원본](ERD.mmd), [ERDCloud SQL](ERD_CLOUD.sql), PNG·SVG는 이 구조와 전체 컬럼이 일치해야 한다. 실제 프로그램의 초기 생성 SQL은 [backend/storage/schema.sql](../../backend/storage/schema.sql)이며 적용 조건과 제약 책임은 [SQLite 안내](SQLITE_SCHEMA.md)를 따른다. MySQL 표기 차이와 검증 결과는 [가져오기 안내](ERD_CLOUD_IMPORT.md)·[SQL 검증](ERD_CLOUD_AUDIT.md)을 따른다. 사용자 운영 DB에는 적용하지 않았다. v2→v3 명시적 백업·이전 경로는 [보존 안내](../DB_PRESERVATION.md)를 따른다.

## 1. 저장 원칙

- 원본 데이터나 이미 저장한 JSON에서 정확히 조회할 수 있는 값은 편의용 컬럼으로 다시 저장하지 않는다. 삭제한 값을 다른 JSON에 통째로 복사하는 방식으로 대체하지 않는다.
- FK·작업 경계·실행 계층과 원문에서 복원할 수 없는 사용자 선택·BE 판단·정상 기준은 유지한다. 기존 131개에서 34개 컬럼을 제거했다. 상세 내역은 [컬럼 정리 내역](SCHEMA_REDUCTION.md)에 있다.
- DATA 출력 필드명은 바꾸지 않는다. 프로파일 원본과 이벤트 원문 속성은 보존하며 API 조회 시 조인·JSON 추출·ID 분해로 기존 필드를 제공한다.
- 내부 ID는 TEXT다. 작업 소속 PK와 FK는 job_id를 포함해 다른 작업의 근거·실행이 섞이지 않게 한다.
- 로그 시각은 DATA 문자열 그대로 저장한다. 앱 시각은 UTC ISO 8601 Z 문자열이다. 소수 초를 정규화하거나 원문에 없는 값을 생성하지 않는다.
- 원문 시각의 저장과 비교를 구분한다. `.5`와 `.500000`은 같은 시각이지만 문자열 동등 비교는 다르므로 범위·정렬·시간 차이는 [조회 규칙](QUERY_RULES.md)의 비교 전용 키 또는 정수 마이크로초를 사용한다. 비교 키를 DB에 추가 저장하지 않는다.
- JSON은 SQLite TEXT에 보존하며 구문·스키마·참조를 BE가 검증한다. JSON에 같은 테이블의 다른 컬럼 값을 불필요하게 반복하지 않는다.
- 작업은 파일을 처음부터 한 번 읽고 완료 결과를 동결한다. 재분석은 새 작업이며 line_incomplete는 당시 상태로 남긴다. read_offset·line_count·step_no는 앞서 합의한 용도로 유지한다.
- SQLite 연결마다 foreign_keys를 켠다. 필수는 NOT NULL, 선택은 NULL 허용이다. 정의서의 상태 어휘 중 DATA 계약 외의 BE·AI 상태는 구현 협의 대상이다.

테이블별 유지 이유·재현 검증·성능 측정과 남은 구현 항목은 [설계 검토](ERD_REVIEW.md)를 따른다. 이 문서는 저장 구조의 기준이며, [조회 규칙](QUERY_RULES.md)은 같은 구조에서 값을 정확하게 복원하는 방법이다.

## 2. `parsing_profile` — 파싱 규칙 버전

한 행은 파싱 프로파일 한 버전이다. DATA 규칙 JSON을 그대로 저장하며, 승인 상태·이름·버전·생성 방식은 profile_json에서만 읽는다.

| 컬럼 | 타입 | 필수 여부 | 설명·필요한 이유 |
| --- | --- | --- | --- |
| `profile_version` | TEXT | 필수, PK | DATA의 ParsingProfile.version_id를 그대로 쓰는 PK다. profile_json.name과 profile_json.version으로 계산한 값과 같아야 한다. 작업·정상 기준이 참조하는 안정된 단일 키만 별도 컬럼으로 두고 이름·버전·상태·생성 방식은 JSON에 한 번만 저장한다. |
| `profile_json` | TEXT(JSON) | 필수 | DATA ParsingProfile 전체를 보존하는 규칙 원본이다. name·version·status·source·log_types를 이 JSON에서 조회한다. 승인 여부와 규칙 실행에 필요하며 같은 값을 별도 컬럼에 복사하지 않는다. |
| `validation_json` | TEXT(JSON) | 필수, 기본 `{}` | 샘플별 파일·행 참조, 규칙별 결과·성공률·검증 시각. 전체 파일 품질과 구분. 승인 판단에 사용한 샘플과 규칙별 실패 근거를 다시 검토하기 위해 둔다. 샘플 성공률을 전체 파일의 품질로 오해하지 않도록 검사 범위도 함께 남긴다. |
| `generation_json` | TEXT(JSON) | 필수, 기본 `{}` | LLM 후보이면 모델·프롬프트 버전·샘플 범위·제안 이유·응답 정보. API 키 제외. AI가 왜 해당 규칙을 제안했는지 모델·프롬프트·입력 샘플과 연결해 확인한다. 수동 프로파일에서는 빈 객체로 둘 수 있어 별도 AI 생성 테이블을 만들지 않는다. |

profile_version은 profile_json의 name과 version에서 DATA 방식으로 계산한 값과 같아야 한다. 이 PK가 같은 버전의 중복 등록을 막으므로 이름·버전의 별도 유일성 제약은 두지 않는다. profile_json.status는 draft·validated·approved이며, 검증 통과 후 승인된 규칙만 작업에 사용한다. 승인된 규칙·이름·버전은 불변이고 변경은 새 프로파일 버전이다. 승인·생성 시각을 별도 컬럼에 추가하지 않는다.

## 3. `analysis_job` — 분석 요청과 이력

한 행은 날짜 하나·모듈 하나를 분석한 작업이다. 실행·이력·진행·실패 복구에 직접 필요한 상태와 당시 설정을 저장한다.

| 컬럼 | 타입 | 필수 여부 | 설명·필요한 이유 |
| --- | --- | --- | --- |
| `job_id` | TEXT | 필수, PK | 작업 ID. 홈 이력·진행 조회·실행·파일·사건을 한 번의 분석 요청에 묶는 기준이다. 같은 로그를 다시 분석해도 새 ID를 만들어 완료 결과와 이전 AI 기록을 분리한다. |
| `profile_version` | TEXT | 필수, FK | `parsing_profile.profile_version`. 작업에 적용한 승인 프로파일 버전을 고정한다. 재조회할 때 현재 기본 프로파일이 바뀌었더라도 당시 파싱 규칙과 연결할 수 있다. |
| `module_id` | TEXT | 필수 | 분석 대상 모듈의 내부 ID(설정 `modules[].module_id`). 이력 검색과 정상 기준 선택에 쓴다. 다른 설비의 동명 PM을 구분하고, 모듈 이름·경로를 바꿔도 같은 이력으로 이어지도록 이름 대신 ID를 저장한다. 작업은 모듈 하나를 대상으로 하므로 자식 실행마다 반복 저장하지 않는다. |
| `target_date` | TEXT | 필수 | 공정 시작일 `YYYYMMDD`. 다음 날 종료되는 공정 포함. 로그를 조사하려는 날짜와 프로그램을 실행한 날짜를 분리한다. 자정을 넘어 종료한 공정도 시작일을 기준으로 같은 분석 이력에서 찾게 한다. |
| `status` | TEXT | 필수 | queued·parsing·analyzing·completed·failed·cancelled를 저장한다. 진행 화면과 이력 이동에 필요한 작업 상태이며 공정 종료 상태나 AI 요청 상태와 구분한다. 일부 실패는 파일별 처리 상태와 error_json의 루트·단계 진단을 함께 조회한다. |
| `stage` | TEXT | 선택 | 파일 읽기·페어링·정상 비교 등 세부 진행 단계. 전체 상태가 analyzing인 동안에도 현재 페어링 중인지 정상 비교 중인지 보여 준다. 실패한 세부 단계를 안내하면서 작업 상태 enum을 불필요하게 늘리지 않기 위해 둔다. |
| `progress` | REAL | 필수, 기본 `0` | 0~100 진행률. 진행 화면과 홈 카드에 얼마나 처리했는지 표시한다. 완료 여부의 유일한 근거로 쓰지 않고 status 및 파일별 처리 통계와 함께 조회한다. |
| `config_json` | TEXT(JSON) | 필수 | 접수 시점의 설비 식별번호·로그 PM 이름, 루트별 경로·source_type·masking_scope·같은 설비의 별칭, 선택 기준, 탐지 설정·규칙 버전·관측 범위를 보존한다. 모듈 이름·경로가 나중에 바뀌거나 삭제돼도 과거 작업을 당시 이름으로 표시한다. 해당 작업에 별도 컬럼으로 있는 module_id·target_date·profile_version·상태·진행률은 이 JSON에 다시 복사하지 않는다. |
| `error_json` | TEXT(JSON) | 선택 | 작업·루트·단계 수준의 실패·취소·부분 실패 진단이다. issues에 루트 열거 실패처럼 파일 행을 만들 수 없는 문제와 재시도 안내를 남긴다. 통계 합계를 복사하지 않으며 completed 작업에도 일부 출처를 읽지 못한 경고가 있으면 보존한다. |
| `created_at` | TEXT | 필수 | 요청 시각. 분석 요청이 등록된 시점을 기록해 이력을 정렬한다. 큐에서 기다린 시간과 실제 처리 시간을 구분할 수 있도록 started_at을 따로 둔다. |
| `started_at` | TEXT | 선택 | 시작 시각. 파일 처리나 분석이 실제 시작된 시점이다. 아직 실행되지 않은 queued 작업에는 NULL을 허용해 요청 시각을 실행 시작으로 대신하지 않는다. |
| `finished_at` | TEXT | 선택 | 완료·실패·취소 시각. 완료·실패·취소가 확정된 시점으로 소요 시간과 종료 이력을 확인한다. 실행 중인 작업에는 값을 만들어 넣지 않는다. |

config_json.roots는 source_root별 path_template·source_type·masking_scope를 보존한다. 선택 기준·탐지 정책·규칙 버전·관측 범위도 여기에 남기되 테이블 컬럼으로 가진 값은 다시 저장하지 않는다. process_index와 full은 독립된 작업 범위이며 각 작업은 파일을 처음부터 한 번 읽는다. 파일 성공·실패·미해석 수는 log_file.parse_stats_json으로 집계하고, Alarm 이용 가능 범위는 루트 열거 결과와 error_json.issues까지 확인한다. 파일 행이 없다는 이유만으로 알람 0건이나 정상으로 표시하지 않는다. 완료 후 설정·이벤트·실행 결과는 동결하고 새 분석은 새 job_id를 만든다. AI 요청과 피드백은 별도 후속 기록으로 추가할 수 있다.

## 4. `log_file` — 원본 파일 위치와 읽은 상태

한 행은 한 작업에서 읽은 원본 파일이다. 위치를 복원할 루트·상대 경로와 읽기 상태·통계만 남긴다.

| 컬럼 | 타입 | 필수 여부 | 설명·필요한 이유 |
| --- | --- | --- | --- |
| `job_id` | TEXT | 필수, PK·FK | `analysis_job.job_id`. 파일 메타데이터를 어느 작업이 관측했는지 구분한다. 원본 경로가 같아도 재분석한 작업별 파일 크기·상태가 섞이지 않게 복합 PK에 포함한다. |
| `file_id` | TEXT | 필수, PK | 작업 내 파일 ID다. 이벤트에서 파일 경로와 읽은 상태를 참조하는 FK를 구성해 루트·경로 전체가 각 이벤트의 별도 컬럼으로 반복되지 않게 한다. 원문 행 번호는 이벤트 ID에서 복원한다. |
| `source_root` | TEXT | 필수 | DATA 루트 ID, 예: `Module1`, `alarm`. Module1과 alarm처럼 서로 다른 로그 루트의 경로 공간을 구분한다. 작업 설정의 roots에서 해당 경로·출처·마스킹 정보를 찾는 연결 키로도 쓴다. |
| `source_file` | TEXT | 필수 | source_root 기준 상대 경로이며 구분자는 /다. 분석 당시 config_json.roots의 경로 틀에 DATA root_dir 규칙을 적용해 기준 폴더를 구하고 이 값을 붙여 실제 경로를 만든다. 절대 경로를 파일마다 다시 저장하지 않는다. |
| `log_type` | TEXT | 선택 | `sequence`, `submodule`, `alarm` 등. 형식 판별 실패는 NULL. Sequence·Submodule·Alarm 출처 필터와 파싱 규칙 선택에 필요하다. 종류를 판별하지 못한 파일도 목록에서 사라지지 않도록 NULL을 허용한다. |
| `size_bytes` | INTEGER | 필수 | 실제 관측·읽은 파일 크기. 실패 시 카탈로그 크기. 작업이 관측한 원문 크기를 보존한다. 원문을 다시 열 때 크기가 줄었는지 확인하고, 커진 경우는 append-only 가정에 따라 추가 기록으로 취급하는 기준이다. |
| `mtime` | REAL | 필수 | DATA `FileState.mtime` 그대로. 파일 크기는 그대로인데 내용이 바뀐 경우를 알리는 비교 기준이다. DATA의 값을 그대로 보존하며 해시 검사나 파일 전체 복사를 요구하지 않는다. |
| `read_offset` | INTEGER | 필수, 기본 `0` | DATA가 반환한 완성된 마지막 줄 다음 바이트. 향후 캐시용으로 보존. 완성된 마지막 줄과 미완성 줄의 바이트 경계를 DATA가 준 그대로 보존한다. 현재 작업을 재개하는 용도가 아니며 향후 캐시가 필요해질 때 사용할 상태 값이다. |
| `line_count` | INTEGER | 필수, 기본 `0` | DATA가 반환한 줄바꿈으로 완성된 줄 수. 향후 캐시용으로 보존. 파일을 어디까지 완성된 줄로 읽었는지 확인한다. ②는 공정 이벤트만 저장하므로 저장 이벤트 수만으로 원본에서 읽은 줄 수를 대신할 수 없다. |
| `parse_stats_json` | TEXT(JSON) | 필수, 기본 `{}` | 처리 상태 state·파일 실패 사유와 DATA ParseStats의 카운터·규칙 적중·처리 시간을 보존한다. source_root·source_file은 같은 행에서 복원하며 JSON에 반복하지 않는다. 미처리·통계 미제공은 stats=NULL이고, 성공해 실제 0건인 통계와 구분한다. ②의 읽은 전체 줄 수를 저장 이벤트 수로 대체하지 않는다. |

제약: UNIQUE(job_id, source_root, source_file), 0 <= read_offset <= size_bytes, line_count >= 0. read_offset·line_count는 앞서 유지하기로 합의한 DATA 값이며 현재 작업 재읽기에는 쓰지 않는다. 파일 날짜·시간·공정 파일 여부는 선택·수집 시 DATA 카탈로그와 프로파일 규칙으로 사용하며 DB 조회용 복사 컬럼을 두지 않는다.

②는 공정 파일을 끝까지 읽고 공정 이벤트만 남기며 파일별 상태·통계는 ③과 같이 채운다. 이 반환은 최신 DATA의 index_processes에서 구현됐다(S15P31B107-51). 작업은 파일을 처음부터 한 번 읽고 마지막 미완성 줄은 line_incomplete 사유로 남긴다. 완료 작업을 갱신하거나 이전 실행을 복사하지 않는다.

실제 경로는 분석 당시 config_json.roots[source_root].path_template에 DATA root_dir 규칙을 적용한 기준 폴더와 source_file로 복원한다. 원문은 뒤에 덧붙기만 한다고 가정한다. 파일 없음, 저장한 size_bytes보다 작은 크기, 같은 크기에서의 mtime 변경은 삭제·변경으로 알린다. 커진 경우 기존 행을 조회하며 앞부분 변경과 크기 증가가 함께 일어난 경우까지 검출한다고 보장하지 않는다. 해시는 만들지 않는다.

## 5. `parsed_event` — 원문 한 줄의 공통 이벤트

한 행은 DATA가 내보낸 원문 한 줄이다. DATA 출력 필드명은 유지하며 line_no만 event_id에서 정확히 복원해 중복 저장을 줄인다.

| 컬럼 | 타입 | 필수 여부 | 설명·필요한 이유 |
| --- | --- | --- | --- |
| `job_id` | TEXT | 필수, PK·FK | `analysis_job.job_id`. 같은 원문 줄을 새 작업에서 분석한 결과와 구분한다. DATA event_id를 바꾸지 않으면서 과거 작업의 실행 귀속·사건 근거·AI 결과를 독립적으로 보존한다. |
| `event_id` | TEXT | 필수, PK | DATA의 source_root/source_file:line_no를 그대로 저장한다. 원문 한 줄의 고유 식별자이자 line_no를 복원하는 원본이다. 마지막 콜론 뒤 숫자를 행 번호로 읽으므로 행 번호를 별도 컬럼에 중복 저장하지 않는다. |
| `file_id` | TEXT | 필수, FK | 같은 작업의 log_file을 참조한다. 루트·상대 경로·종류·원문 크기와 수정 시각을 여기서 조회하며 원문 뷰어는 복원한 경로와 event_id의 행 번호, byte_offset을 사용한다. |
| `execution_id` | TEXT | 선택, FK | 같은 작업의 가장 구체적인 귀속 실행. BE 2가 이 줄이 속한 가장 구체적인 실행을 찾았을 때 기록한다. 실행별 타임라인에 쓰며, 귀속이 불명확한 공유 알람은 NULL로 남겨 잘못 연결하지 않는다. |
| `byte_offset` | INTEGER | 필수 | 0 이상 행 시작 바이트. 대용량 파일의 앞부분을 매번 훑지 않고 해당 줄 근처로 이동할 수 있게 한다. 바이트 위치와 화면용 행 번호는 역할이 달라 둘 다 보존한다. |
| `pm` | TEXT | 선택 | DATA가 추출한 대표 PM. 못 읽은 Alarm은 NULL. DATA가 원문에서 확인한 모듈을 유지해 Alarm 필터와 모듈 불일치를 검토한다. 작업 PM과 다르거나 읽을 수 없는 줄을 감추기 위해 값을 덮어쓰지 않는다. |
| `ts` | TEXT | 선택 | DATA가 준 로그 시각 문자열 그대로. 소수 초 자릿수 보존. 여러 파일을 시간순으로 연결하고 사건 전후 범위를 찾는 핵심 값이다. DATA 문자열을 그대로 저장하며, 시각을 읽지 못한 줄에는 추정 시각을 넣지 않는다. |
| `submodule` | TEXT | 선택 | 원문 서브모듈. 어느 서브모듈에서 발생한 기록인지 보여 주고 Run-End 연결 키와 타임라인 필터에 사용한다. 함수 이름이 없는 내부 메시지도 실행 맥락을 좁힐 수 있다. |
| `function` | TEXT | 선택 | 그 줄에 실제 함수 이름이 있을 때만 값 존재. 그 줄이 실제로 명시한 호출 대상을 보존해 페어링 근거를 검토한다. 다른 줄에서 추정한 실행 이름은 이 값에 넣지 않고 execution 귀속으로 구분한다. |
| `args_json` | TEXT(JSON) | 필수, 기본 `[]` | DATA `args`. 같은 함수가 어떤 인자로 호출되었는지 원문과 함께 확인한다. 인자 수가 달라도 추가 컬럼 없이 보존하며 인자를 임의로 해석하거나 실행하지 않는다. |
| `status` | TEXT | 선택 | `SUCCESS`, `ABORTED` 등 원문 상태. 해당 줄의 실제 SUCCESS·ABORTED 등 상태를 보여 준다. 같은 실행 안에 ERROR 메시지가 있어도 이 값을 임의의 공정 실패 상태로 바꾸지 않는다. |
| `event_type` | TEXT | 선택 | 기존 `EventType` 16종. 미해석은 NULL. BE 2가 시작·종료·파라미터·알람을 공통 어휘로 처리하게 한다. 읽지 못한 줄에는 유형을 붙이지 않아 새 형식의 로그를 기존 이벤트로 오분류하지 않는다. |
| `process_type` | TEXT | 선택 | 공정 이벤트의 `PROC`, `POST`. 공정 이벤트에서 PROC와 POST를 구분해 실행 복원과 정상 기준 선택에 쓴다. 일반 함수·알람 이벤트까지 공정 유형을 추정해 채우지 않는다. |
| `level` | TEXT | 선택 | `ERROR`, `WARN`, `INFO`, `DEBUG`. 타임라인에서 오류·경고·상세 기록을 빠르게 거르는 표시용 값이다. 코드 탐지는 이벤트 유형과 실제 내용도 확인하므로 레벨 하나로 공정 실패를 확정하지 않는다. |
| `level_source` | TEXT | 선택 | `log`, `rule`. 로그에 원래 있던 레벨인지 프로파일 규칙이 붙인 레벨인지 구분한다. 규칙으로 얻은 ERROR를 장비가 직접 기록한 상태처럼 설명하지 않기 위해 필요하다. |
| `message` | TEXT | 필수 | DATA 메시지. 줄 머리를 못 읽으면 줄 전체. 사건과 타임라인에서 사람이 읽는 실제 메시지다. 파일이 유실되어도 당시 파싱한 메시지는 검토할 수 있지만, 저장 메시지를 원문 파일이 확인된 것으로 표시하지 않는다. |
| `params_json` | TEXT(JSON) | 필수, 기본 `[]` | DATA `params`: 이름·값·단위·`kind: unknown`. 정상 기준과 파라미터 변화 분석에 쓸 이름·값·단위를 보존한다. 종류별 센서 컬럼을 계속 추가하지 않고, 설정값·측정값을 모르면 unknown으로 유지한다. |
| `attrs_json` | TEXT(JSON) | 필수, 기본 `{}` | DATA `attrs` 그대로. 고정 키: `lot`, `pj`, `recipe`, `wafer`, `slot`, `step_no`, `step_name`, `subfunction`, `alarm_id`. 기타 Severity·응답 등 추가 속성도 보존한다. 합의한 execution.step_no 외에 원문 속성의 복사 컬럼을 만들지 않고, BE의 귀속·판단을 원래 속성과 대조한다. |
| `parse_status` | TEXT | 필수 | `ok`, `partial`, `unparsed`. 이 줄을 온전히 읽었는지, 일부만 읽었는지, 해석하지 못했는지 알려 준다. 누락된 필드가 있는데도 정상 파싱된 근거처럼 사용하지 않도록 품질을 함께 제공한다. |
| `unparsed_reason` | TEXT | 선택 | 부분 성공·미해석 사유, DATA의 쉼표 연결 문자열. 누락·형식 불일치·line_incomplete의 구체적인 이유를 설명한다. 마지막 미완성 줄을 현재 작업에서 다시 갱신하지 않고 당시 관측 상태로 남길 수 있다. |

PK(job_id, event_id)로 같은 작업의 원문 줄을 구분한다. 행 번호 복사 컬럼과 파일·행 번호의 추가 유일성 제약은 두지 않는다. line_no = 정수(event_id의 마지막 콜론 뒤 부분)이며 DATA ID 형식을 검증한 뒤 복원한다. source_root·source_file·log_type은 log_file, profile_version은 analysis_job 조인으로 복원한다.

args·params·attrs는 각각 args_json·params_json·attrs_json으로 보관한다. 고정 attrs 이름은 lot, pj, recipe, wafer, slot, step_no, step_name, subfunction, alarm_id다. 해당 키를 바꾸지 않고 원문 속성은 이곳에만 저장한다. step_no는 앞서 합의한 실행 단계 대응용 정수 컬럼에도 매핑한다. 나머지 LOT·웨이퍼·레시피·이름은 실행 화면 조회 시 근거 이벤트에서 읽는다. pj와 alarm_id도 attrs에만 남기며 alarm_id는 앞자리 0을 보존한다.

level과 level_source는 함께 존재한다. ok에는 사유가 없고 partial·unparsed에는 사유가 있으며, unparsed에는 event_type·level을 붙이지 않는다. 다른 검증은 기존 ParsedEvent를 따른다. execution_id는 DATA 필드가 아니라 BE 귀속 메타데이터이며 공유 알람처럼 귀속 불명확한 줄은 NULL로 둔다. ts는 DATA 문자열을 그대로 보존한다.

## 6. `execution` — Process·Step·Function 실행

한 행은 BE 2가 복원한 실행 단위다. 원문에서 조회할 수 없는 계층·순서·페어링·세트·기준 적용 관계를 남기고 원문 속성 복사 컬럼을 제거한다.

| 컬럼 | 타입 | 필수 여부 | 설명·필요한 이유 |
| --- | --- | --- | --- |
| `job_id` | TEXT | 필수, PK·FK | `analysis_job.job_id`. 복원된 실행을 해당 분석 작업에 묶는다. 같은 원문을 다시 분석해 페어링이 달라져도 과거 작업의 실행을 갱신하거나 복사해 섞지 않도록 한다. |
| `execution_id` | TEXT | 필수, PK | 작업 내 복원 실행 ID다. 목록·상세·근거·학습 표본이 같은 실행을 가리키도록 한다. 화면에 필요한 이름·레시피·웨이퍼·시각은 연결한 시작·종료 이벤트를 조회해 제공한다. |
| `parent_execution_id` | TEXT | 선택, FK | 같은 작업의 부모 실행. 공정 아래 Step, 그 아래 Function·Subfunction의 실행 트리를 만든다. 확인할 수 없는 부모는 비워 두며, 계층을 맞추기 위해 가짜 상위 실행을 생성하지 않는다. |
| `execution_type` | TEXT | 필수 | process·step·function·subfunction을 구분하는 BE 복원 결과다. 부모 FK와 함께 실행 트리를 만들고 어떤 원문 속성을 이름으로 보여 줄지 결정한다. PROC·POST 자체는 시작 공정 이벤트의 process_type에서 조회한다. |
| `ordinal` | INTEGER | 필수 | 같은 부모 안에서 관측한 순서를 1 이상 정수로 보존한다. 동시각·재시도·반복 Step의 순서를 잃지 않기 위한 BE 복원 정보이며 원문 Step 번호인 step_no와 역할이 다르다. |
| `step_no` | INTEGER | 선택 | 앞서 합의한 원문 Step 번호 컬럼이다. Step 행에서 attrs.step_no를 정수로 확인해 사용하며 ordinal로 대체하지 않는다. 정상 기준 항목 대응에 쓰고 원래 문자열 표현은 이벤트 attrs_json에 남긴다. |
| `wafer_run_id` | TEXT | 선택 | BE가 확인한 PROC·POST 세트의 내부 ID다. 두 실행을 묶는 판단은 원문 웨이퍼 ID의 단순 복사가 아니므로 유지한다. 원문 wafer 값은 공정의 확인된 근거 이벤트 attrs_json에서 조회하고 불확실한 세트는 NULL로 둔다. |
| `start_event_id` | TEXT | 선택, FK | 같은 작업의 실제 시작 근거 이벤트를 참조한다. 시작 시각과 그 줄의 속성을 원문에서 조회하므로 실행 테이블에 같은 값을 다시 저장하지 않는다. 별도 info의 속성은 조회 규칙으로 함께 확인하며 고아 End처럼 시작이 없으면 NULL이다. |
| `end_event_id` | TEXT | 선택, FK | 같은 작업의 실제 종료 근거 이벤트를 참조한다. 종료 시각과 원문 상태는 이 이벤트의 ts·status에서 조회한다. End 누락이나 다음 Step을 경계로만 쓴 경우에는 NULL로 두어 실제 종료를 만들어 넣지 않는다. |
| `pairing_status` | TEXT | 필수 | `paired`, `missing_end`, `orphan_end`, `duplicate_run`, `range_cut`, `boundary_only` 제안. 정상 페어링·End 누락·고아 End·범위 잘림·경계 계산의 차이를 표시한다. 어떤 예외 때문에 수행 시간을 비교할 수 없는지 설명하고 후속 탐지에 사용한다. |
| `baseline_id` | TEXT | 선택, FK | `normal_baseline.baseline_id`. 공정 행에서만 사용. 해당 공정에 적용한 정상 기준 버전을 고정한다. 기준 미적용을 NULL로 표현하며, 같은 PM·레시피·공정 유형·프로파일 버전인지 확인할 출발점이 된다. |
| `metrics_json` | TEXT(JSON) | 필수, 기본 `{}` | BE가 결정한 경계 이벤트 ID·계산 방식·규칙 버전과 분석 판단 근거를 저장한다. 원문 이름·레시피·시각·상태를 여기에 옮겨 중복 보관하지 않으며 단순 시간 차이와 정상 편차는 원문·기준에서 계산해 제공한다. |

부모 순환을 금지한다. process → step → function → subfunction을 기본으로 하되 실제 확인하지 못한 단계나 부모를 만들지 않는다. Function의 부모 Step은 같은 PM sequence 로그의 기록 순서로만 정한다(-337, metrics `parent_method`). ordinal은 관측 순서, step_no는 원문 Step 번호다. 같은 Step 번호가 반복돼도 ordinal로 구분하며 Step 외 행의 step_no는 NULL이다.

실행 이름은 유형에 따라 시작/종료 이벤트의 function, attrs_json.step_name, attrs_json.subfunction 또는 공정 유형을 조회한다. PROC·POST는 공정 경계 이벤트의 process_type에서 읽는다. recipe·lot·wafer·slot은 해당 공정의 시작·종료와 직접 귀속된 메타데이터 이벤트에서 확인하고 자식 실행은 부모 공정을 따라 조회한다. 시작 줄에 없다는 이유만으로 별도의 info 줄을 무시하지 않는다. 공유 줄을 근거로 쓸 때는 BE가 확인한 metrics_json.metadata_refs만 사용하며 다른 공정이나 모든 자손의 속성을 무조건 합치지 않는다. 서로 다른 값이 있으면 conflict로 표시하고 자동 기준 선택에 쓰지 않는다. 미기록은 NULL이며 POST의 웨이퍼 값을 PROC에서 확인 없이 채우지 않는다. 실행 컬럼·JSON에 원문 값의 복사본을 두지 않는다. 구체적인 참조·충돌 규칙은 [조회 규칙](QUERY_RULES.md)을 따른다.

시작 시각은 시작 이벤트.ts, 종료 시각·상태는 실제 종료 이벤트.ts·status에서 읽는다. 종료 근거가 없으면 종료 시각과 상태도 NULL이다. boundary_only Step은 metrics_json의 경계 이벤트와 계산 방식으로 시간을 계산하되 실제 End로 표시하지 않는다. Runtime 원문 값과 계산 시간을 구분한다.

baseline_id가 있으면 작업 PM·프로파일과 공정 근거에서 확인한 recipe·process_type이 기준 범위와 같아야 한다. 레시피 미기록·충돌이면 자동 적용하지 않는다. 기준 미적용은 NULL이다. wafer_run_id는 BE가 확인한 세트만 연결하며 PROC·POST 최대 한 개씩을 기본으로 한다. 같은 PM·프로파일·유형 검사와 부모 순환 방지는 FK만으로 보장되지 않으므로 BE가 트랜잭션 확정 전에 검증한다.

## 7. `event_link` — 이벤트 사이의 연결

한 행은 같은 작업의 원문 이벤트 두 개 사이 관계다. 중복·호출·알람 연결과 확인/추정 근거를 보존한다.

| 컬럼 | 타입 | 필수 여부 | 설명·필요한 이유 |
| --- | --- | --- | --- |
| `job_id` | TEXT | 필수, PK·FK | 같은 분석 작업. 연결의 양 끝이 같은 분석 작업에 속하도록 복합 FK의 범위를 제한한다. 과거 작업의 이벤트를 새 분석의 호출·중복 관계에 잘못 섞는 것을 막는다. |
| `from_event_id` | TEXT | 필수, PK·FK | 연결 시작 이벤트. 중복·호출·알람 연결의 출발 원문을 지정한다. 같은 논리 이벤트가 여러 파일에 남아도 원본 줄을 삭제하지 않고 각각의 출처를 따라갈 수 있다. |
| `to_event_id` | TEXT | 필수, PK·FK | 연결 대상 이벤트. 연결 상대 원문을 지정해 상세에서 양쪽 줄을 확인하게 한다. 출발·대상 ID를 따로 보존해야 호출 방향과 Alarm 발생·해제·응답 흐름을 표현할 수 있다. |
| `link_type` | TEXT | 필수, PK | `duplicate`, `call`, `alarm_lifecycle`, `context` 제안. 같은 두 이벤트라도 중복인지 호출인지 주변 문맥인지 구분한다. 이 값이 없으면 시간상 가까운 기록을 같은 의미의 관계나 인과로 오해할 수 있다. |
| `certainty` | TEXT | 필수 | `confirmed`, `inferred` 제안. 로그와 연결 키로 확인한 관계와 문맥상 추정한 관계를 분리한다. 화면과 AI 입력에서 inferred 연결을 확인된 호출·중복 사실로 바꾸지 않도록 한다. |
| `reason` | TEXT | 필수 | 연결 키·로그 근거와 판정 이유. 어떤 키와 규칙·원문 때문에 연결했는지 사람이 검토할 설명이다. 잘못 묶인 알람이나 중복을 수정할 때 연결 자체의 판단 근거를 찾을 수 있다. |

두 이벤트는 같은 작업이어야 하며 자기 자신을 참조할 수 없다. duplicate는 두 ID를 문자열 순서로 정렬해 역방향 중복을 막는다. 시간상 근접만으로 확인된 중복·호출·인과관계로 표시하지 않는다. Alarm은 문자열 ID·PM·발생 회차에 따라 연결하고 고아 CLR/RCV에 가상의 ACT를 만들지 않는다.

## 8. `normal_baseline` — 정상 기준 버전

한 행은 모듈·레시피·공정 유형·프로파일에 맞는 정상 기준 한 버전이다. 범위·버전·통계는 기준 자체의 정보이므로 유지한다.

| 컬럼 | 타입 | 필수 여부 | 설명·필요한 이유 |
| --- | --- | --- | --- |
| `baseline_id` | TEXT | 필수, PK | 기준 버전 ID. 작업과 학습 표본이 특정 정상 기준 한 버전을 참조하게 한다. 표시 이름이나 현재 기본 기준이 바뀌어도 과거 비교가 참조한 통계는 유지된다. |
| `profile_version` | TEXT | 필수, FK | 학습 실행의 `parsing_profile.profile_version`. 학습 값을 추출한 규칙 버전을 기준과 함께 고정한다. 프로파일이 바뀌면 같은 항목 이름도 추출 방식이 다를 수 있으므로 다른 버전의 분석에 바로 적용하지 않는다. |
| `module_id` | TEXT | 필수 | 기준 대상 모듈의 내부 ID. 기준을 만든 모듈 범위를 명확히 한다. 레시피 이름이나 PM 이름이 같아도 다른 모듈·다른 설비의 통계를 해당 장비의 정상 범위로 자동 사용하지 않도록 한다. |
| `recipe` | TEXT | 필수 | 기준 레시피. 어떤 레시피의 실행으로 만든 기준인지 구분한다. 서로 다른 단계·파라미터를 가진 실행을 같은 기준으로 비교하지 않도록 대상 선택에 사용한다. |
| `process_type` | TEXT | 필수 | `PROC`, `POST`. PROC와 POST의 학습·비교 기준을 분리한다. 같은 이름의 레시피나 같은 웨이퍼 세트라는 이유만으로 공정 시간이 섞이지 않게 한다. |
| `version` | INTEGER | 필수 | 같은 모듈·레시피·공정 유형에서 기준을 수정한 순서다. baseline_id는 UUID이므로 이 숫자를 복원할 수 없어 버전 관리에 필요한 독립 정보로 유지한다. 기준 표시 이름은 범위와 버전을 조합해 만들고 별도 name은 두지 않는다. |
| `metrics_json` | TEXT(JSON) | 필수 | 항목별 정상 통계·허용 범위·단위·계산 규칙 버전. 항목별 평균·표준편차·단위·허용 범위와 실제 표본 참조를 보존한다. 범위 판정과 히트맵을 같은 통계로 계산하고 집계값에서 학습 원문까지 되짚을 수 있다. |

제약: UNIQUE(module_id, recipe, process_type, version). profile_version은 학습 값의 추출 형식을 고정하므로 다른 프로파일 기준을 재사용하지 않는다. 기준을 수정하면 새 baseline_id·version을 만들고 학습 표본·통계·범위를 동결한다. 표시 이름은 모듈(설비 식별번호·PM 이름)·레시피·공정 유형·version으로 구성하며 별도 name·created_at 컬럼은 두지 않는다.

metrics_json에는 항목 키·단위·표본 수·평균·표준편차·최소/최대·허용 범위·계산 버전·실제 sample_refs를 보존한다. 범위는 사용자가 정하는 기준 값이고 통계는 학습 결과이므로 원문 속성 복사와 구분한다. step:2:etch의 번호·이름은 원문 step_no·step_name을 사용하며 반복 회차도 구분한다. 표준편차·평균 0, 단위 불일치·미대응 단계는 비교 불가로 표시하고 결측을 0으로 채우지 않는다.

## 9. `baseline_execution` — 정상 기준의 학습 표본

한 행은 기준 생성에서 검토한 공정 실행이다. 포함·제외 결정과 사유는 원문에서 복원할 수 없으므로 보존한다.

| 컬럼 | 타입 | 필수 여부 | 설명·필요한 이유 |
| --- | --- | --- | --- |
| `baseline_id` | TEXT | 필수, PK·FK | `normal_baseline.baseline_id`. 어느 정상 기준의 학습 후보 목록인지 연결한다. 동일 실행을 다른 기준 버전에서 다르게 선택하더라도 각 버전의 표본 구성을 보존할 수 있다. |
| `job_id` | TEXT | 필수, PK·FK | 학습 원본의 작업 ID. 학습 실행이 어느 완료 작업의 원문과 프로파일에서 나왔는지 구분한다. 이 참조가 있는 작업은 보관 건수만으로 자동 삭제하지 않는 근거가 된다. |
| `execution_id` | TEXT | 필수, PK·FK | 해당 작업의 공정 실행 ID. 학습 후보인 실제 공정 실행을 지정한다. 날짜·레시피 이름만 저장하는 것과 달리 어떤 실행과 원문으로 통계를 만들었는지 확인할 수 있다. |
| `included` | INTEGER | 필수 | 1 포함 / 0 제외. 검토한 실행 중 통계에 사용한 표본과 제외한 표본을 구분한다. 제외 행을 지우지 않으므로 기준 생성 화면에서 선택이 달랐던 이유를 다시 설명할 수 있다. |
| `reason` | TEXT | 선택 | 제외 사유 또는 수동 포함·제외 이유. 비정상·불완전 실행을 제외했거나 수동 재포함한 이유를 기록한다. 자동 판정과 사용자의 예외 선택을 구분하고 다음 기준 버전을 만들 때 검토 자료로 쓴다. |

학습 표본은 완료 작업의 process 실행이어야 한다. 작업 PM·프로파일과 공정 근거에서 확인한 recipe·process_type이 기준과 같아야 한다. 포함 표본이 하나 이상 있어야 하며 항목별 실제 표본 수와 참조는 기준 metrics_json에 남긴다. baseline_execution은 공정 단위의 포함·제외 선택이고 sample_refs는 항목별로 실제 사용한 표본의 부분집합이므로 역할이 다르다. sample_refs에 원문 값·학습 실행 전체를 복사하지 않는다. 제외·수동 재포함 사유를 보존하고 학습 참조가 있는 작업은 자동 삭제하지 않는다.

## 10. `incident` — 특이사항 후보와 알람 묶음

한 행은 함께 검토할 오류·알람·이상 후보 묶음이다. 후보 종류·실행 귀속·판단 근거·사용자 피드백을 남기고 제목·시각·코드 4분류를 제거한다.

| 컬럼 | 타입 | 필수 여부 | 설명·필요한 이유 |
| --- | --- | --- | --- |
| `job_id` | TEXT | 필수, PK·FK | `analysis_job.job_id`. 사건 목록과 집계를 하나의 분석 결과에 한정한다. 같은 원문을 재분석한 사건의 코드 근거·AI 요청·사용자 판단이 과거 작업과 섞이지 않게 한다. |
| `incident_id` | TEXT | 필수, PK | 사건 ID. 오류 묶음을 결과 목록·상세·근거·AI 해석에서 동일하게 선택하는 기준이다. 여러 알람 줄을 사건 하나로 검토하면서도 각 줄의 원문 참조는 유지한다. |
| `execution_id` | TEXT | 선택, FK | 사건의 대표 실행을 참조하는 BE 판단이다. 공유 근거의 단순 첫 이벤트와 다를 수 있어 유지한다. 사건 필터·상세 진입에 사용하고 추가 관련 실행은 incident_evidence와 이벤트의 귀속으로 조회한다. |
| `candidate_type` | TEXT | 필수 | alarm·error·structure·duration·parameter 등 코드 탐지 유형이다. AI 미요청 상태에서는 이 후보 유형과 수치 근거를 보여 주고 별도의 코드 4분류는 저장하지 않는다. 최종 4분류는 검증된 AI 응답에서 조회한다. |
| `metrics_json` | TEXT(JSON) | 필수 | 실행 영향·정상 대비 변화·탐지 규칙 버전과 후보 판단에 사용한 코드 근거를 보존한다. 제목이나 원문 시각의 복사본은 넣지 않으며 증거의 반복 횟수·시간 범위처럼 다시 셀 수 있는 값은 조회 시 계산한다. |
| `feedback_json` | TEXT(JSON) | 필수, 기본 `[]` | 사용자 확인·관련 없음·메모·분류 변경 이력. 확인함·관련 없음·메모·분류 수정을 시간순으로 보존한다. AI 원본을 덮어쓰지 않고 사용자의 후속 판단을 볼 수 있으며 별도 계정·피드백 테이블을 줄인다. |

사건과 incident_evidence 최소 1개는 같은 트랜잭션으로 저장한다. 제목은 후보 유형과 대표 trigger 근거의 메시지로 표시하고, 시각 범위는 근거 이벤트의 실제 ts에서 계산한다. 제목·start_ts·end_ts·후보 생성 시각은 별도 컬럼에 저장하지 않는다.

AI 전에는 candidate_type과 코드 근거를 보여 준다. 코드가 만든 4분류를 별도 저장하지 않으며, 최종 4분류는 검증된 AI 응답의 classification을 읽는다. 피드백은 feedback_json 배열에 작성 시각·확인·메모·분류 수정 전후·대상 analysis_id를 추가하고 AI 원본을 덮어쓰지 않는다.

## 11. `incident_evidence` — 사건에서 원문으로 가는 근거

한 행은 사건에 연결한 실제 원문 이벤트와 그 역할이다. 사건에서 파일·행·시각까지 추적하는 관계를 유지한다.

| 컬럼 | 타입 | 필수 여부 | 설명·필요한 이유 |
| --- | --- | --- | --- |
| `job_id` | TEXT | 필수, PK·FK | 사건과 이벤트가 속한 같은 작업. 사건과 근거 이벤트가 같은 분석 작업에 속하도록 제한한다. 파일명과 행이 같더라도 다른 프로파일로 해석한 작업의 근거를 연결하지 않게 한다. |
| `incident_id` | TEXT | 필수, PK·FK | 같은 작업의 `incident`. 어느 사건을 뒷받침하는 근거인지 지정한다. 하나의 이벤트가 여러 사건에 관련될 때도 사건별 근거 목록을 독립적으로 조회할 수 있다. |
| `event_id` | TEXT | 필수, PK·FK | 같은 작업의 `parsed_event`. 파일명·행·시각으로 돌아갈 수 있는 실제 원문 이벤트를 FK로 연결한다. 설명 문장 안에 경로를 적는 방식보다 근거 유실과 잘못된 인용을 검증하기 쉽다. |
| `role` | TEXT | 필수, PK | `trigger`, `related`, `preceding`, `boundary`, `comparison` 제안. 같은 줄이 시작 근거인지 선행 변화인지 비교·범위 경계인지 구분한다. 사건의 대표 오류와 주변 참고 기록을 모두 같은 수준의 원인 근거로 보지 않게 한다. |

trigger·related·preceding·boundary·comparison 역할로 원문 근거를 구분한다. 같은 이벤트가 여러 사건 또는 역할에 쓰일 수 있으므로 복합 PK를 유지한다. 다른 작업의 정상 표본은 여기 교차 연결하지 않고 실행 baseline_id → 기준 → 학습 실행으로 조회한다.

## 12. `ai_analysis` — 요청별 AI 선별과 설명

한 행은 사건에 대한 AI 요청 한 번이다. 요청별 상태·실패·검증·원본 입출력을 보존하고 요청·응답 JSON에 있는 메타데이터를 별도 컬럼에 복사하지 않는다.

| 컬럼 | 타입 | 필수 여부 | 설명·필요한 이유 |
| --- | --- | --- | --- |
| `job_id` | TEXT | 필수, PK·FK | 사건 소속 작업. AI가 해석한 사건과 근거의 작업 범위를 고정한다. 다른 작업의 동일 파일·행을 현재 사건의 검증된 근거로 가져오는 것을 막는다. |
| `analysis_id` | TEXT | 필수, PK | 요청 ID. 같은 사건의 최초 요청과 재요청을 별개 기록으로 보존한다. 새 설명이 실패해도 이전 성공 결과와 연결된 사용자 피드백을 계속 조회할 수 있다. |
| `incident_id` | TEXT | 필수, FK | 같은 작업의 사건. AI 설명의 대상 사건을 지정한다. 타임라인 전체가 아니라 해당 사건의 검증된 근거 묶음을 입력으로 만들고 결과 화면에서 같은 사건에 연결한다. |
| `purpose` | TEXT | 필수 | `selection`, `explanation`, `selection_and_explanation` 제안. 최종 오류 선별과 원인 지점 설명 요청을 구분한다. 설명만 생성된 상태를 최종 선별 완료로 오해하지 않게 하고 목적별 최신 결과를 선택하는 데 사용한다. |
| `status` | TEXT | 필수 | `queued`, `running`, `completed`, `failed`, `cancelled` 제안. 대기·생성 중·성공·실패·취소를 코드 분석 상태와 독립적으로 관리한다. 응답 문자열이 있더라도 인용 검증에 실패하면 완료 해석으로 노출하지 않는다. |
| `input_json` | TEXT(JSON) | 필수 | 실제로 전달한 제한된 근거와 요청 옵션을 저장한다. model·prompt_version은 이 요청 정보에 한 번만 보존하고 별도 컬럼을 두지 않는다. 별도 열의 purpose·상태·요청 ID를 JSON에 불필요하게 반복하지 않는다. |
| `response_json` | TEXT(JSON) | 선택 | 구조화 응답의 원본과 실제 반환 사용량을 보존한다. classification과 observed_facts·suspected_points·evidence·limitations·next_checks·selection_reason을 조회하며 usage.input_tokens·output_tokens가 제공되면 함께 둔다. 분류와 사용량을 별도 컬럼에 복사하지 않는다. |
| `validation_json` | TEXT(JSON) | 필수, 기본 `{}` | 스키마·파일·행·시각·수치 검증 결과와 실패 이유. 스키마와 인용 파일·행·시각·수치를 코드가 확인한 결과다. 응답이 자연스러워 보이는지와 실제 근거가 맞는지를 분리해 완료 표시와 재요청 사유에 사용한다. |
| `error_message` | TEXT | 선택 | 실패·취소 이유. 호출 실패·취소·검증 실패를 사용자가 이해할 수 있는 사유로 전달한다. 재요청을 안내하면서 실패한 응답을 정상 완료 설명처럼 보여 주지 않게 한다. |
| `requested_at` | TEXT | 필수 | 요청 시각. 사용자가 해당 AI 처리를 요청한 시점으로 이력과 최신 요청을 정렬한다. 로그 사건의 발생 시각이나 분석 작업 시작 시각과 다른 값이다. |
| `finished_at` | TEXT | 선택 | 완료·실패·취소 시각. AI 요청이 완료·실패·취소로 끝난 시점을 남긴다. 소요 시간을 확인하고 진행 중인 요청과 끝난 요청을 구분하며 실제 종료 전에는 NULL로 둔다. |

purpose는 selection·explanation·selection_and_explanation, status는 queued·running·completed·failed·cancelled를 사용한다. 미요청은 행이 없는 상태다. 재요청은 새 analysis_id이며 같은 목적의 검증 완료 응답 중 최신 결과를 표시한다.

input_json은 실제 요청의 model·prompt_version·근거 범위·수치·옵션을 한 번만 담는다. response_json에는 classification과 observed_facts·suspected_points·evidence·limitations·next_checks를 보존하고 선별 목적이면 selection_reason을 둔다. 제공된 실제 사용량만 usage.input_tokens·usage.output_tokens에 보존하고 없으면 해당 값은 NULL/미제공으로 표현한다. classification·model·prompt_version·토큰 수의 복사 컬럼은 두지 않는다.

인용은 같은 작업의 사건 근거 또는 적용 정상 기준의 실제 학습 표본인지 검증한다. 실패 응답은 진단용으로 보존해도 완료 해석으로 노출하지 않는다. 요청·응답에 전체 원본 로그나 API 키를 넣지 않는다.

## 13. FK·인덱스·보존

### 13.1 복합 FK


| 자식 | FK | 부모 |
| --- | --- | --- |
| `analysis_job` | `profile_version` | `parsing_profile(profile_version)` |
| `normal_baseline` | `profile_version` | `parsing_profile(profile_version)` |
| `log_file`, `execution`, `incident` | `job_id` | `analysis_job(job_id)` |
| `parsed_event` | `(job_id, file_id)` | `log_file(job_id, file_id)` |
| `parsed_event` | `(job_id, execution_id)` | `execution(job_id, execution_id)` |
| `execution` | `(job_id, parent_execution_id)` | `execution(job_id, execution_id)` |
| `execution` | `(job_id, start_event_id)`, `(job_id, end_event_id)` | `parsed_event(job_id, event_id)` |
| `execution` | `baseline_id` | `normal_baseline(baseline_id)` |
| `event_link` | `(job_id, from_event_id)`, `(job_id, to_event_id)` | `parsed_event(job_id, event_id)` |
| `baseline_execution` | `baseline_id` | `normal_baseline(baseline_id)` |
| `baseline_execution` | `(job_id, execution_id)` | `execution(job_id, execution_id)` |
| `incident` | `(job_id, execution_id)` | `execution(job_id, execution_id)` |
| `incident_evidence` | `(job_id, incident_id)` | `incident(job_id, incident_id)` |
| `incident_evidence` | `(job_id, event_id)` | `parsed_event(job_id, event_id)` |
| `ai_analysis` | `(job_id, incident_id)` | `incident(job_id, incident_id)` |

`parsed_event`와 `execution`은 상호 참조한다. 같은 트랜잭션에서 이벤트를 `execution_id = NULL`로 먼저 저장하고, 실행을 만든 뒤 이벤트의 귀속을 갱신한다. 삭제할 때도 귀속과 시작·종료 참조를 먼저 해제한다. 복합 FK에 `ON DELETE SET NULL`을 사용하면 필수 `job_id`까지 NULL이 되므로 사용하지 않는다.

### 13.2 권장 인덱스

| 대상 | 컬럼 | 주 용도 |
| --- | --- | --- |
| `analysis_job` | `(module_id, target_date, created_at)` | 이력 검색 |
| `parsed_event` | `(job_id, ts, file_id, byte_offset)` | 시각의 초 단위 후보 범위 조회. 정확한 비교·커서는 조회 규칙의 비교 키 사용 |
| `parsed_event` | `(job_id, execution_id, ts)` | 실행 근거 조회. -561부터 새 DB는 `WHERE execution_id IS NOT NULL` 부분 색인(이벤트를 넣을 때 건드리지 않음). 전에 만든 DB의 전체 색인도 그대로 받는다 |
| `execution` | `(job_id, parent_execution_id, ordinal)` | 실행 트리 |
| `execution` | `(job_id, wafer_run_id)` | PROC·POST 묶음 |
| `execution` | `(baseline_id)` | 기준 참조 확인 |
| `event_link` | `(job_id, to_event_id)` | 역방향 연결 조회 |
| `baseline_execution` | `(job_id, execution_id)` | 학습 참조 확인 |
| `incident` | `(job_id, execution_id)` | 실행별 사건 |
| `incident_evidence` | `(job_id, event_id)` | 원문에서 사건 조회 |
| `ai_analysis` | `(job_id, incident_id, purpose, requested_at)` | 목적별 최신 요청 |

PK·UNIQUE와 같은 인덱스는 중복 생성하지 않는다. JSON 추출·관계 조인으로 충분한 표시 항목에 별도 캐시 컬럼을 추가하지 않는다. 대량 저장은 파일별 배치 트랜잭션으로 처리하며 성능 문제가 확인된 뒤 추가 최적화를 검토한다.

### 13.3 보존·삭제

- FK 삭제·갱신은 RESTRICT다. 학습 참조·진행 중 요청을 검사한 뒤 AI 요청·사건 근거·이벤트 연결 → 사건 → 이벤트 귀속 및 실행의 시작·종료·부모 참조 해제 → 실행 → 이벤트 → 파일 → 작업 순서로 한 트랜잭션에서 삭제한다. 상호 참조 해제 후 실행을 먼저 지워 이벤트 삭제 중 불필요한 경계 FK 탐색을 줄인다. 실행 중 작업을 삭제하려면 먼저 작업과 AI 요청의 취소·종료를 확정한다.
- 학습 참조가 있는 작업과 적용 중인 프로파일·정상 기준은 보관 건수만으로 자동 삭제하지 않는다. 로컬 설정·config_json의 기준 참조도 검사한다.
- 원본 로그는 수정·복사·삭제하지 않는다. 파일이 없어도 저장 결과·파싱 메시지·AI 응답을 조회하고 원문 유실을 별도로 표시한다.

### 13.4 SQLite 초기 DDL의 적용 제약

[schema.sql](../../backend/storage/schema.sql)은 SQLite 3.38.0 이상과 JSON 함수를 사용한다. 전체 테이블에 STRICT를 적용하고 JSON의 객체/배열 구분, 정의서의 수치 범위·양의 ordinal/기준 버전·included 0/1·상태 어휘·DATA 파싱 상태 간 일관성을 CHECK로 검증한다. profile_version과 원본 name/version도 일치해야 한다. ID는 빈 문자열을 허용하지 않고 event_id 끝의 행 번호는 1 이상의 정수 표기여야 한다. 날짜·시각 CHECK는 형식을 검사하며 실제 달력과 시각 선후는 BE가 검사한다.

작업의 parsing/analyzing/completed에는 started_at이 있고 queued에는 없어야 한다. 작업과 AI의 종료 상태에는 finished_at이 있고 진행 상태에는 없어야 한다. AI completed에는 response_json이 있어야 하며 실제 응답 스키마·인용 통과는 BE가 별도로 판정한다. 실행의 step_no는 Step에서만, wafer_run_id·baseline_id는 process에서만 사용한다. 직접 자기 부모·같은 시작/종료 근거·이벤트 자기 연결을 금지하고 duplicate는 BINARY 문자열 순서로 저장한다. 현재 제안된 BE·AI 상태 어휘는 초기 SQL의 목록으로 사용하며 확장 시 이 문서와 SQL·테스트를 함께 변경한다.

트리거 9개는 승인 프로파일 사용, 승인 규칙/정상 기준 행의 UPDATE·REPLACE 차단, 실행 부모 순환을 검사한다. 사건당 근거·기준당 포함 표본 최소 1개, 레시피/PM/프로파일 기준 일치, JSON 내부 참조, 완료 작업 동결과 기준 학습 관계 동결은 BE의 트랜잭션 확정 검사로 유지한다. 순환 참조의 저장·삭제 중 NULL 경계를 허용하기 위해 pairing_status별 경계 존재 조합을 행 CHECK로 고정하지 않는다. 전체 제약 목록과 실제 SQL 테스트 결과는 [SQLite 안내](SQLITE_SCHEMA.md)에 있다.

## 14. DATA·조회 필드 복원

| 필드·표시 항목 | 조회 위치·방법 |
| --- | --- |
| DATA ParsingProfile.name·version·status·source | parsing_profile.profile_json의 원래 키 |
| DATA ParsedEvent.line_no | event_id의 마지막 콜론 뒤 정수 |
| DATA source_root·source_file·log_type | log_file 조인 |
| DATA profile_version | analysis_job 조인 |
| DATA args·params·attrs | args_json·params_json·attrs_json |
| DATA의 그 밖의 이벤트 필드 | 같은 이름의 parsed_event 컬럼 |
| 실행 시작·종료 시각과 원문 종료 상태 | start_event_id·end_event_id로 실제 이벤트 ts·status 조회 |
| 실행 이름·레시피·LOT·웨이퍼·슬롯·서브모듈 | 시작/종료·직접 귀속 메타데이터·확인된 참조·부모 공정 조회. 미기록·충돌 구분 |
| execution.step_no | attrs.step_no에서 확인한 Step 번호. ordinal과 구분 |
| 실제 원문 절대 경로 | 저장 당시 루트 경로 틀의 DATA root_dir 기준 폴더 + source_file |
| 파일 날짜·시간·공정 파일 여부 | 입력 카탈로그·프로파일 규칙에서 사용. 현재 DB에는 별도 보존하지 않음 |
| 작업 파일 수·미해석 수·일부 실패 범위 | log_file.parse_stats_json의 처리 상태·통계와 analysis_job.error_json의 루트·단계 진단 |
| 사건 제목·발생 범위 | candidate_type과 trigger 메시지, 근거 이벤트 ts 집계 |
| AI 최종 분류·모델·프롬프트·사용량 | response_json.classification, input_json.model·prompt_version, response_json.usage |

출력 필드를 없애거나 이름을 바꾸는 작업이 아니다. 재구성한 ParsedEvent는 기존 DATA 모델 검증을 통과해야 한다. FileState를 받아 상태·통계를 저장하지만, 현재 작업은 과거 FileState를 입력으로 재개하지 않으므로 카탈로그 전체를 DB에 복제하지 않는다.

## -85 근거·검증 JSON 매핑 (2026-10-29)

DDL/컬럼 변경 없이 기존 JSON을 사용한다. ai_analysis.input_json은 model/prompt/tokenizer/reviewer/context 버전·전체 exact prompt·선별 packet·fingerprint·출력 예약과 검증용 context를 비공개 저장한다. validation_json은 schema/citations/numbers/claims, evidence_version=evidence-v1, evidence_fingerprint, 문장별 reviews·출처 conflicts를 저장한다. 공개 조회에는 단계/버전/충돌 개수/시각만 노출한다. 과거 검증만 있는 completed의 DB 상태는 보존하지만 API는 REVALIDATION_REQUIRED/failed·response=null이며 최신 분류에서도 제외한다.

normal_baseline.metrics_json은 {rules_version,items:[BaselineItem]}를 사용한다. 각 item의 key/occurrence/kind/unit/sample_count/mean/stddev/min/max/lower/upper/range/sample_refs를 읽으며 계산은 -80 담당이다. baseline_execution.included=1인 실제 호환 완료 Process 표본만 원문 출처로 허용한다. source fingerprint는 불변 기준 원본·전체 포함/제외 관계·표본 실행을 함께 반영한다. 자세한 제한과 DTO는 [근거 검증](../EVIDENCE_PIPELINE.md)을 따른다.

## 14. `error_dictionary` — 에러 분류 사전 버전 (-198, v3)

| 컬럼 | 타입 | 필수 여부 | 설명·필요한 이유 |
| --- | --- | --- | --- |
| `dictionary_version` | TEXT | 필수, PK | DATA name-vN ID. 자동 발급·대소문자 변경 없이 사용한다. |
| `dictionary_json` | TEXT(JSON) | 필수 | DATA ErrorDictionary 원본 객체. 카테고리·패턴 배열 순서, 생략 필드와 알람 ID의 앞자리 0을 유지한다. 공백/들여쓰기 바이트까지 보존하는 형식은 아니다. |

등록 전 DATA 모델을 strict=True로 검증한다. 이름·버전·상태·배열 최소 형태와 버전 ID는 SQL CHECK로도 검사한다. 동일 ID의 INSERT OR IGNORE/REPLACE, UPDATE, DELETE는 트리거 3개로 거부한다. 등록은 모든 상태에 대해 불변 snapshot이며 초안 수정도 새 버전으로 등록한다. API에 승인/검증 상태 전환이나 기본 버전 자동 선택은 없다. validated/approved 가져오기는 호출자가 확인한 상태의 명시적 등록이며 BE의 표본 검증이나 자동 승인을 뜻하지 않는다.

사전 변경은 기존 결과를 다시 계산하지 않는다. ErrorReport.dictionary_version과 event_ids는 소비자가 결과에 함께 보존하며 AI 제안은 확정 사전과 구분한다. 이 작업은 분석 실행기·분류 결과 저장을 새로 연결하지 않는다. 기존 19개 FK·11개 명시적 인덱스는 그대로이며 사전은 독립된 버전 자원이다. 상세는 [사전 API](../ERROR_DICTIONARIES_API.md)와 [DATA 형식](ERROR_DICTIONARY.md)을 따른다.
