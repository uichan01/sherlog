# SHERLOG 최소 ERD

> 작성일: 2026-10-26 · 기준: `origin/dev`의 `c892b49` · 상태: 구현을 위한 설계안

Windows 로컬 SQLite에서 **로그 분석 한 번을 저장하고, 실행·특이사항을 조회하고, 정상 기준과 비교하고, 근거 원문까지 추적하는 데 필요한 12개 테이블**로 구성한다. 테이블별 전체 컬럼과 제약은 [테이블 정의서](TABLE_DEFINITIONS.md)를 따른다. v3는 -198 에러 사전 독립 테이블을 추가한다. 이전·API 범위는 [사전 API](../ERROR_DICTIONARIES_API.md)를 따른다.

**구현 기준은 [TABLE_DEFINITIONS.md](TABLE_DEFINITIONS.md)다.** 이 문서의 이미지·Mermaid 원본은 정의서의 전체 컬럼을 표현한 그림이고, ERDCloud용 SQL은 같은 구조를 MySQL 문법으로 옮긴 파일이다.

실제 SQLite DB 생성에는 [backend/storage/schema.sql](../../backend/storage/schema.sql)을 사용한다. 실행 조건·DB 제약·BE 트랜잭션 검사 구분은 [SQLite 적용 안내](SQLITE_SCHEMA.md)를 따른다.

중복·미사용 컬럼 34개를 삭제한 내역은 [컬럼 정리 내역](SCHEMA_REDUCTION.md)을 따른다.

요구사항별 필요성·SQLite 검증·200만 합성 이벤트 측정은 [설계 검토](ERD_REVIEW.md), 중복 제거 후의 속성 복원·시각 비교·실패 집계는 [조회 규칙](QUERY_RULES.md)에 정리했다. 재검토 후 테이블·컬럼·FK 수는 유지했다.

## 1. 설계 기준

- [최신 요구사항 v0.2](../requirements/REQUIREMENTS_SPEC.md)의 FR-01~22를 기준으로 한다. 이전 `docs/REQUIREMENTS_SPEC.md` 초안과 구분한다.
- [DATA 설계](DATA_ARCHITECTURE.md)와 실제 [ParsedEvent·FileState](../../backend/parsing/models.py), [ParsingProfile](../../backend/parsing/profile.py) 형식을 보존한다.
- DATA는 원문 한 줄을 이벤트 하나로 만든다. BE 2가 중복 연결·Run–End 페어링·실행 복원을 하고, AI가 핵심 오류를 최종 선별하고 설명한다.
- 프로파일 이름·버전·상태는 기존 profile_json에서만 조회한다. 실행 원문 속성은 근거 이벤트에서 읽고 중복 컬럼을 두지 않는다. 프로파일·정상 기준은 버전 단위로 저장한다. 완료된 분석 결과는 이후 설정 변경이나 재파싱으로 덮어쓰지 않는다.
- 파일·시각·행 번호로 확인할 수 있는 근거를 유지한다. 원본 파일을 복사하거나 수정하지 않는다.

## 2. 전체 ERD

총 **12개 테이블 · 99개 전체 컬럼 · 19개 관계**를 아래 이미지로 표시한다. 확대·공유에는 [PNG 원본](images/SHERLOG_ERD.png) 또는 [SVG 원본](images/SHERLOG_ERD.svg)을 사용한다.

ERDCloud에서는 [한글 COMMENT가 포함된 SQL](ERD_CLOUD.sql)을 사용한다. MySQL 형식이며 [가져오기 안내](ERD_CLOUD_IMPORT.md)에 사용 방법과 SQLite 설계와의 표기 차이를 정리했다.

이미지의 설명용 관계 라벨과 SQL의 실제 FK는 [관계 대조표](ERD_RELATION_MAP.md)에서 확인한다. ERDCloud는 공유 컬럼을 가진 복합 FK와 같은 테이블 사이 여러 관계를 다르게 표시할 수 있으므로, 화면의 선 수만으로 FK 누락을 판단하지 않는다.

![SHERLOG 최소 ERD — 12개 테이블과 19개 관계](images/SHERLOG_ERD.png)

그림의 컬럼명·순서·SQLite 자료형·PK/FK 표시는 테이블 정의서의 전체 컬럼과 일치한다. `TEXT(JSON)`은 SQLite `TEXT`에 JSON을 저장한다는 표기다. NULL 허용·기본값·업무 검증 규칙은 테이블 정의서를 따른다. `job_id`가 포함된 FK는 반드시 **같은 작업 안의 대상**을 가리킨다.

Mermaid 형식이 필요하면 [ERD.mmd 원본](ERD.mmd)을 사용한다. 본문은 위 PNG로 표시하므로 Mermaid 확장 없이도 볼 수 있다.

`o|`는 연결 대상이 없을 수 있다는 뜻이다. End 누락은 `end_event_id = NULL`, 실행에 귀속하지 못한 이벤트는 `execution_id = NULL`로 저장한다. 사건은 저장 시점에 원문 근거를 하나 이상 가져야 한다. AI 요청이 없으면 `ai_analysis` 행도 없다.

## 3. 테이블을 이렇게 나눈 이유

| 영역 | 테이블 | 필요한 이유 |
| --- | --- | --- |
| 읽는 방법 | `parsing_profile` | 후보·검증·승인과 버전 보존 |
| 분석 이력 | `analysis_job` | 날짜·PM·진행·실패·당시 설정 보존 |
| 원문과 파싱 | `log_file`, `parsed_event` | 파일 위치·일회 읽기 상태·통계와 줄별 파싱 결과 |
| 실행 복원 | `execution`, `event_link` | 공정 계층·짝 누락·중복·호출·알람 연결 |
| 정상 기준 | `normal_baseline`, `baseline_execution` | 기준 통계와 실제 학습 실행·포함/제외 사유 |
| 특이사항 | `incident`, `incident_evidence` | 사건 단위 후보와 여러 파일·실행에 걸친 근거 |
| AI | `ai_analysis` | 요청별 선별·설명·실패·재요청 기록 |

`event_link`, `baseline_execution`, `incident_evidence`는 연결 테이블이다. 이를 빼고 ID 배열만 저장하면 중복 출처, 학습 표본, 사건 근거의 참조 무결성을 잃으므로 유지한다.

### 별도 테이블을 만들지 않는 항목

| 항목 | 처리 |
| --- | --- |
| 사용자·로그인·권한·조직 | 현재 제품 요구사항에 없으므로 제외 |
| 장비·PM·Submodule·레시피·웨이퍼 마스터 | 로그에 있는 문자열을 저장. 원문에 없는 장비 정보를 등록하도록 요구하지 않음 |
| Process·Step·Function별 테이블 | `execution`의 유형과 부모 FK로 통합 |
| 알람 마스터·알람 묶음·오류 후보·선별 결과별 테이블 | 알람 원문은 `parsed_event`, 생명주기 연결은 `event_link`, 후보 묶음은 `incident`, AI 선별은 `ai_analysis`에 저장 |
| 파라미터 테이블 | 이벤트의 `params_json`에 보존. 정상 기준의 항목별 통계는 `metrics_json`에 저장 |
| 비교 결과·히트맵·CSV 이력 | 저장된 실행·이벤트·정상 기준으로 계산하고 화면에 제공. 내보내기는 조회 결과로 생성 |
| 피드백 테이블 | 사건의 작은 `feedback_json` 배열에 변경 이력을 추가. AI 원본 결과는 수정하지 않음 |
| 앱 설정 테이블 | 모듈별 경로·별칭·기본 프로파일·기본 기준·결과 폴더는 로컬 설정 JSON. 실행 당시 값은 `analysis_job.config_json`으로 복사 |
| RAG·벡터·합성 정답·모델 학습 관리 | 후속 범위이므로 제품 DB에서 제외. 현재 생성기 산출물과 혼합하지 않음 |

## 4. 기능별 사용 관계

| 기능 | 저장·조회 경로 | 요구사항 |
| --- | --- | --- |
| 날짜 선택·달력·파일 스캔 | DATA 카탈로그 → `log_file`; 분석한 날은 `analysis_job` | FR-01~03 |
| 프로파일 후보 검토·승인 | `parsing_profile.profile_json` + `validation_json` | FR-04~05 |
| 정규화·원문 이동 | `parsed_event` → 파일·루트 설정 + ID에서 복원한 행 번호 + `byte_offset` | FR-06~08 |
| Run–End·PROC/POST·단계 복원 | `execution` + `event_link` + `parsed_event` | FR-09~10 |
| 특이사항·알람 묶음 | `incident` → `incident_evidence` → `parsed_event` | FR-11 |
| 요청형 AI·핵심 오류 최종 선별 | `incident` → `ai_analysis`; 검증된 AI 분류만 최종 선별로 표시 | FR-12 및 프로젝트 핵심 원칙 |
| 사용자 확인·메모·분류 검토 | `incident.feedback_json`에 추가 | FR-13 |
| 정상 기준 생성·적용·히트맵 | `normal_baseline` + `baseline_execution` + `execution.baseline_id` | FR-14~16 |
| 모듈 비교 | PM·레시피·공정 유형·날짜로 공정 실행을 선택 → Step 통계 계산 | FR-17 |
| 분석 실행·취소·이력·설정 재사용 | `analysis_job` + 로컬 설정 JSON | FR-19~22 |

정상 기준 생성도 먼저 분석 작업으로 원본·실행을 저장한 뒤 그 실행을 학습 표본으로 선택한다. 모듈 비교의 다른 PM도 필요한 공정 로그만 읽는 작업으로 등록할 수 있으므로 별도 비교 테이블은 필요하지 않다. 후순위 패치 비교(FR-18)는 전용 저장 모델을 미리 만들지 않는다.

## 5. 보존과 단순화의 경계

1. **한 이벤트는 원문 한 줄이다.** `event_id`는 DATA의 `source_root/source_file:line_no`를 그대로 쓴다. Sequence와 Submodule의 같은 기록을 삭제·병합하지 않고 `event_link.duplicate`로 연결한다. 화면 집계는 확인된 중복 묶음의 대표만 세고 원문 이동은 모든 출처를 제공한다.
2. **같은 줄이라도 분석 작업은 구분한다.** 이벤트의 PK는 `(job_id, event_id)`다. 작업은 대상 파일을 처음부터 한 번 읽고, 다시 분석하면 새 작업이 처음부터 읽는다. 쓰는 중이던 마지막 줄은 `line_incomplete` 사유로 저장된 채 남는다. 완료된 작업은 동결하며 이전 작업 재사용은 성능 문제가 생기면 추가한다. 과거 AI 결과와 피드백은 과거 작업에 남는다.
3. **원문은 뒤에 덧붙기만 한다고 본다.** 원문을 열 때 파일이 없으면 삭제·유실, 크기가 저장된 `size_bytes`보다 작으면 변경, 크기는 같은데 수정 시각이 바뀌었으면 변경으로 알린다. 파일이 커졌으면 뒤에 추가된 것으로 보며 해시는 만들지 않는다. 원문 확인 결과로 과거 분석을 덮어쓰지 않는다.
4. **PROC와 POST는 각각 공정 실행이다.** 두 실행을 BE 2가 확인한 `wafer_run_id`로 묶는다. POST에 웨이퍼 ID가 없어도 저장 가능하다. 시간상 근접만으로 세트 관계를 확정하지 않는다.
5. **정상 기준은 PM·레시피·공정 유형·버전 단위다.** 사용한 버전은 공정 실행의 `baseline_id`에 고정한다. 기준을 안 쓰면 NULL이며, 오류로 간주하지 않는다. 기준 선택 전체는 작업 설정에도 남겨 실행이 0건이어도 재설정할 수 있다.
6. **계산값과 AI 판단은 분리한다.** BE 2의 후보 유형은 `incident.candidate_type`, AI의 최종 분류는 검증을 통과한 `ai_analysis.response_json.classification`이다. AI 미요청·실패를 선별 완료로 표시하지 않는다.
7. **참조된 자료는 보관 건수만으로 지우지 않는다.** 정상 기준의 학습 실행이 들어 있는 작업은 참조가 해제될 때까지 보존한다. 상세 삭제 규칙은 테이블 정의서를 따른다.

## 6. 담당별 연동과 남은 합의

| 담당 | 이 설계에서 맞출 부분 |
| --- | --- |
| BE 1 | SQLite 저장·조회·트랜잭션, 작업별 보존, 설정 스냅샷, 원문 변경 검증 |
| DATA | 기존 `ParsedEvent`·`FileState` → DB 매핑. 출력 필드명을 바꾸지 않음 |
| BE 2 | 실행 계층·PROC/POST 연결, 페어링 상태, 중복·알람 연결, 정상 통계·비교 표본 |
| AI | 요청별 입력 범위·모델·프롬프트·응답·인용 검증, 최종 분류와 설명 |
| FE 1·2 | 작업·실행·사건·이벤트 ID로 화면 연결. 후보/최종 선별·원문 상태 구분 |

최신 요구사항은 요청형 AI를, 프로젝트 핵심 원칙은 AI의 최종 선별 책임을 정한다. 이 설계는 두 상태를 분리해 저장하며 **자동 호출을 새로 확정하지 않는다**. `ai_analysis.purpose`로 선별과 설명을 구분하고, 호출 시점은 BE·AI·FE가 합의한다. End 누락의 화면 문구, PROC/POST 세트 판정, 비교 표본·단계 대응 방식도 담당 합의 후 규칙 버전으로 남긴다.
