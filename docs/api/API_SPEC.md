# SHERLOG API 설계

> 2026-11-02 · v0.1.0 · dev af9ebb8 + -198 브랜치 대조 · 47개 동작 모두 구현(-349 deleteProfile · -82 compareBaseline · -83 compareModules · -187 comparePatches) · 실제 분석/AI 연결 상태는 BE 작업표 참조

## 1. 목적과 적용 범위

FE가 분석할 로그를 고르고, BE가 DATA·실행 복원·정상 비교·AI를 호출하며, 결과에서 원문까지 추적하기 위한 계약이다. 전체 경로·필드 정의는 [상세 목록](ENDPOINTS.md)과 [OpenAPI JSON](API_CONTRACT.json)에 있다. 사용자의 실제 로그나 운영 DB에 적용한 API가 아니다.

S15P31B107-25는 getHealth와 로컬 HTTP 기반을 구현했다. S15P31B107-66에서 기본 runtime의 DB 생성/버전·스키마·FK·WAL 준비를 health=ok에 연결했다. 당시 DB 연결 기반은 분석 엔진 준비나 중단 job/AI 업무 복구를 제공하지 않았다. 중단 복구는 -71에서 연결했다. S15P31B107-67은 getSettings/replaceSettings와 strong ETag·원자적 설정 파일 교체·기본 참조 검증을 구현했다. [설정 API](../SETTINGS_API.md)에 최초 기본값·거부 조건·작업 snapshot 사용법을 기록했다. -68은 경로 확인·날짜 자리 추론·날짜/파일 메타데이터 조회와 snapshot 커서·취소 가능한 분리 작업자를 구현했다. [카탈로그 API](../CATALOG_API.md)에 접근 오류·시간/캐시 한도·미분류·실행/FE 전달 규칙을 기록했다. -69는 수동 프로파일 목록·등록·상세·초안 교체·검증·승인 6개 API를 구현했다. [프로파일 API](../PROFILES_API.md)에 200행 표본·Alarm 수락·승인 전 파일/설정 확인·승인 불변 저장을 기록했다. -70은 [AI 프로파일 제안 BE 연동](../PROFILE_PROPOSALS_API.md)의 주입 계약·DATA 샘플링·검사·새 draft 저장을 구현했다. 실제 생성기는 미제공이며 기본 runtime은 503 AI_UNAVAILABLE이다. 실제 AI 호출/품질 검증은 남아 있다. -71은 [작업 생명주기](../JOBS_API.md)의 접수·진행률·취소·파일 상태·중단 복구를 구현했다. 기본 실행기가 없으면 queued/awaiting_executor로 대기한다. -76은 [원문 API](../SOURCE_API.md)의 getEvent/getSource를 구현했다. dev 병합된 정상 기준 4개 API(-81)는 [정상 기준 API](../BASELINES_API.md)를 따르며 등록 전 모듈 탐색 discoverModules(-252, MR !162 dev e8b230c 병합)를 포함해 에러 사전 등록·상세·목록(-198) 3개, 기준 대비 비교 compareBaseline(-82)·모듈 비교 compareModules(-83)·패치 전후 비교 comparePatches(-187)를 더해 전체 46개를, -349에서 프로파일 삭제 deleteProfile을 더해 47개를 모두 등록한다. planned operationId는 없다. 실행·인증·오류 검증은 [백엔드 실행 안내](../BACKEND_SETUP.md)를 따른다. 실행 OpenAPI는 세션으로 보호된 /api/openapi.json이며 전체 설계 계약과 구분한다.

기능은 [요구사항 v0.2](../requirements/REQUIREMENTS_SPEC.md), 역할은 [프로젝트 명세](../PROJECT_SPEC.md), 데이터는 [테이블 정의서](../architecture/TABLE_DEFINITIONS.md)와 [조회 규칙](../architecture/QUERY_RULES.md)을 참조했다. 새로운 기능이나 테이블을 추가하는 문서가 아니다. API에 반환할 파생값과 저장할 값을 구분한다.

## 2. 공통 전송 규칙

| 항목 | 계약 |
| --- | --- |
| 기본 경로 | `/api`. 앱과 로컬 백엔드를 함께 배포하므로 URL에 버전을 붙이지 않는다. `127.0.0.1`의 앱 전용 포트. JSON의 8765는 예시이며 실행 시 배정한다. 다른 PC에 HTTP 서버를 공개하지 않는다. |
| Electron 연결 | main이 Python 프로세스와 세션을 관리하고 구현된 47개 operationId의 고정 bridge를 preload에 제공한다. 폴더 선택 IPC와 기동/종료·연결 상태를 구현했으며 화면별 실제 연결·제품 검증은 해당 FE/통합 이슈에서 확인한다. renderer에서 임의 URL·파일 접근을 허용하는 범용 bridge를 만들지 않는다. |
| 로컬 세션 | 앱 실행마다 생성한 `X-Sherlog-Session`으로 호출. main의 부트스트랩 채널로 전달하며 URL·Git·로그에 기록하지 않는다. 사내 LLM 키는 별도 서버 설정이며 API 요청·응답에 포함하지 않는다. |
| JSON | UTF-8, snake_case. 성공은 DTO 그대로, 실패는 공통 ErrorResponse. JSON 컬럼은 문자열화한 JSON이 아니라 객체·배열로 전송한다. 지정되지 않은 키는 422. |
| 필수와 null | required는 키의 존재 여부, null은 값의 부재다. 응답의 미관측·미확인 값은 명시적 null. 요청에서 생략한 baselines는 빈 배열, allow_alarm_unavailable은 false다. |
| 날짜 | `target_date=20261014`, 달력 탐색 `month=202610`. 형식뿐 아니라 실제 날짜·월을 검증한다. |
| 로그 시각 | `YYYY-MM-DDTHH:MM:SS`와 소수 1~6자리. DATA 문자열 그대로. Z/오프셋 추가 금지. `.5`와 `.500000`의 비교만 같은 시각으로 처리한다. |
| 앱 시각 | created_at, checked_at 등은 UTC ISO 8601 Z. UI에서 현지 시각으로 표시 가능. 로그 ts와 섞어 정렬하지 않는다. |
| ID | BE의 job/execution/incident/analysis/baseline ID는 서버 발급 URL 경로 안전 문자열. DATA profile_version·PM·event_id는 문자열 원형을 보존하고 쿼리에 URL 인코딩한다. event_id에 들어 있는 `/`·마지막 `:`를 분해해 별도 키로 바꾸지 않는다. |
| 편집 충돌 | GET의 ETag를 If-Match로 보내 설정·프로파일 편집/검증/승인. 누락 428, 달라졌으면 412. ETag는 저장값에서 계산하며 새 DB 컬럼을 만들지 않는다. |
| 접수 | 201은 새 리소스가 저장됨, 202는 비동기 작업 접수. Location으로 조회한다. 접수 응답을 완료로 표시하지 않는다. |
| 재전송 | POST에 자동 네트워크 재시도를 붙이지 않는다. 응답 유실 시 작업/AI 목록에서 확인한 뒤 사용자가 새 분석을 요청한다. 같은 모듈·날짜·모드의 대기·처리 중 분석은 409, 같은 사건·purpose의 처리 중 AI도 409로 기존 ID를 안내한다. |

설정은 앱 결과 폴더의 원자적 교체 파일로 관리한다. 루트 출처는 REAL_MASKED / MENTOR_DUMMY / SYNTHETIC을 제안하며 masking_scope는 설명 문자열이다. 이 어휘는 DATA 이벤트 필드를 바꾸지 않는다. 모듈은 설비 식별번호·PM 이름으로 구분하고 서버가 발급한 module_id로 이력을 잇는다. 모듈의 설비 식별번호·PM 이름·루트별 경로(그 설비의 알람 루트 포함)·같은 설비의 별칭은 분석을 만들 때 config_json에 스냅샷으로 저장한다. 루트 템플릿은 `{날짜}` 한 개를 포함하며 실제 접근은 현재 Windows 사용자 권한으로 수행한다. 브라우저 목업 경로는 실제 분석 입력으로 받지 않는다.

페이지 API는 limit 기본 100, 최대 500과 불투명 cursor를 쓴다. 커서는 같은 세션·경로·필터·정렬·limit에만 유효하다. 잘못된 커서/anchor 조합은 400, 조회 대상 변경은 409 CURSOR_STALE이다. 타임라인 정렬은 `(비교 시각 키, file_id, byte_offset, event_id)`이며 시각 미상은 알려진 시각 뒤의 별도 구간이다. 이전/다음 커서는 같은 정렬에서 페이지 경계를 이동하고, raw ts를 커서로 쓰지 않는다. 설정/파일 목록이 바뀌면 새 페이지를 처음부터 조회한다. 진행 중 결과는 첫 페이지의 잠정값만 반환하고 커서는 주지 않는다. PageInfo.provisional로 구분한다. 전체 건수·원문을 매번 함께 전송하지 않는다.

## 3. 로그 선택부터 분석까지

AI 프로파일 표본 선택에서는 기존 `/modules/files`를 모듈용(`source=module`, 기본)과 설비 알람용(`source=alarm`)으로 각각 호출한다(-294). `alarm_roots[equipment_id]`를 조회하며 각 출처의 페이지·total_files·커서는 독립적이다. 알람 미등록 409 `ALARM_ROOT_NOT_CONFIGURED`, 날짜 파일 없음 200 빈 목록, 기준 폴더 없음 404, 접근 거부 403을 구분한다. 반환 `source_root/source_file`과 명시적 `log_type=alarm`을 제안 요청에 그대로 사용한다. [카탈로그 상세](../CATALOG_API.md#프로파일-표본의-모듈알람-출처-선택--294)를 따른다.

1. 설정의 등록 PM과 경로를 확인한다. 최초 등록이면 Electron 폴더 선택 → 날짜 자리 후보 확인 → 사용자가 후보 선택 → 설정 저장 순서다. 애매한 날짜 위치를 서버가 임의 확정하지 않는다. 접근 상태는 요청 때마다 확인하며, 경로 변경 후 과거 available을 재사용하지 않는다.
2. `/modules/dates`는 폴더/파일 이름, `/modules/files`는 메타데이터만 읽는다. 날짜·PM이 바뀐 경우 FE는 이전 요청의 늦은 응답을 현재 선택에 적용하지 않는다. profile_version은 선택이며, 없으면 같은 날짜 경로의 파일을 분류 없이 열거해 log_type=null/is_process_file=false로 반환한다. 있으면 DATA list_files 규칙으로 분류한다. 내용은 읽지 않는다. 첫 사용에는 파일 수·접근 확인만으로 SC-02로 진행하고, 시각/레시피는 '읽는 방법 선택 후 확인'으로 표시한다. 목업이 제공하던 시각/레시피를 실제 값으로 만들기 위해 프로파일 선택 전부터 공정 색인을 강제하지 않는다.
3. 종류별 앞 200줄 샘플을 프로파일에 실행한다. DATA ProfileReport의 can_proceed·verdict·info·failed_files·review를 그대로 표시한다. 샘플 성공률은 하루 전체 성공률이 아니다. Sequence/Submodule을 못 읽으면 진행 불가, Alarm만 불가하면 명시적 경고 수락 후 진행한다.
4. 승인 프로파일이 정해진 뒤 시각·레시피·공정 목록이 필요하면 `POST /jobs`에 `mode=process_index`를 보낸다. 공정 파일은 끝까지 한 번 읽고 공정 이벤트만 저장한다. 파일 상태·전체 읽기 통계도 저장한다. 이 결과를 이상 없음 또는 전체 타임라인으로 표시하지 않는다. 이전 승인 프로파일이 없는 첫 사용에서는 SC-02/02a를 먼저 마친 뒤 SC-03 전에 색인한다.
5. 정상 기준은 선택 사항이다. PM·recipe·process_type·profile_version이 모두 맞는 기준만 선택한다. 미기록/충돌 레시피에 자동 적용하지 않는다.
6. 확인 화면에서 `mode=full`로 새 작업을 만든다. 서버가 현재 경로·프로파일·기준·권한을 다시 확인하고 당시 설정을 고정한다. process_index의 실행/페어링을 복사하지 않고 최신 파일을 처음부터 읽어 실행을 다시 복원한다. AI는 이 단계에서 호출하지 않는다.

한 작업 안에서 같은 파일을 두 번 읽지 않는다. full에서 공정 경계를 얻기 위해 먼저 읽은 공정 파일은 **처음부터 전체 이벤트를 한 번 파싱해 같은 작업에 보존**하고 다시 읽지 않는다. 그 결과로 BE 2가 범위를 정한 뒤 다른 대상 파일을 읽는다. process_index와 full은 별도 job_id이고 작업 사이 FileState 입력·캐시 복사는 사용하지 않는다. 읽는 중 추가된 마지막 미완성 줄은 line_incomplete 상태로 남는다.

기준 날짜에 시작한 공정이 대상이며 자정 뒤 End를 포함한다. DATA index_day/files_in_range와 BE 2 경계 판정으로 다음 날까지 조사한다. 관측 끝·찾을 수 없는 다음 파일은 range_cut/관측 불가로 남기고 가짜 End나 SUCCESS를 만들지 않는다. observation_start/end는 서버가 실제 조사 대상으로 확정한 로그 현지 시각이며 무한히 현재 시각을 따라 움직이지 않는다. 단계 종료 때 확인한 범위를 최종 config_json에 확정하고 terminal 후 동결한다. PM별 마지막 PROC/POST의 자정 세트 규칙은 10장 검토 대상이다.

JobSummary.day는 DATA DaySummary와 같은 필드명이다. file_count는 **해당 작업에 기록한 대상 파일 집합**의 수다(process_index는 공정 파일). 카탈로그 전체 파일 수는 `/modules/files`의 total_files로 별도 표시한다. 첫 페이지에서 수를 얻으며 개수를 세려고 나머지 페이지까지 받지 않는다. 두 수를 혼용하지 않는다. first_ts/last_ts/recipes는 관측한 공정 이벤트로 계산하며 미관측은 null/빈 배열이다. `recipe`를 얻기 위해 파일 내용 전체를 단순 GET 날짜 호출에서 읽지 않는다. 접수 시 아직 조사 범위를 확정하지 못했다면 observation_start/end는 null이다. 조사 뒤 실제 범위를 채우며 terminal 이후 바꾸지 않는다.

DaySummary와 ProfileReport의 `unknown_files`는 파일 이름 규칙에 맞지 않아 읽지 않은 파일의 `source_file` 목록이며 기본값은 빈 배열이다. BE 1은 DATA가 반환한 목록을 API 응답에 보존하고, FE 1은 로그 선택·프로파일 검증 화면에서 미확인 파일을 확인할 수 있게 표시한다. 빈 목록을 파싱 오류 0건의 증거로 사용하지 않으며, ProfileReport.can_proceed만으로 이 목록을 숨기지 않는다. `file_count`·카탈로그의 `total_files`와 이 목록의 길이는 별도 값이다. 루트 접근 실패는 `403 ROOT_ACCESS_DENIED` 또는 경로 확인의 실패 상태·작업의 unavailable 근거로 제공하며, 성공한 빈 `unknown_files`로 대체하지 않는다.

ParseStats의 `continued`는 앞 기록에 이어 붙인 물리 행 수이며 전체 행 수를 계산할 때 `ok + partial + unparsed`에 더한다. `blank`(-231)는 이벤트를 만들지 않은 빈 행 수이며, 넷에 더하면 읽은 원문 행 수(줄바꿈 없는 마지막 행 포함)다. LogTypeReport의 `continued`·`continued_examples`는 이어 붙인 행 수와 원문 예시다. 검증 리포트의 `total`은 이 행들을 제외한 기록 수이므로 성공률의 분모에 `continued`를 다시 더하지 않는다. BE 1은 이 값을 보존하고 FE 1은 파싱 통계와 검증 리포트의 집계 기준을 구분한다. `incomplete_errors`(-568)는 부분 해석·미해석 행 중 ERROR 유형·오류 낱말·헤더 ERROR 레벨인 행 수다. 웨이퍼 판정(wafer_tiles)은 이 값이 0이면 못 읽은 행이 있어도 판정한다.

최신 dev의 `frontend/src/renderer/src/log-selection/types.ts`와 mockAdapter.ts는 실제 로그 선택 화면에 쓰이지만 아직 HTTP 계약은 아니다. 다음 매핑을 후속 FE 어댑터에 적용한다. 기존 화면·타입을 이번 문서 작업에서 변경하지 않았다.

| 현재 FE 내부 값 | 예정 API 연결 |
| --- | --- |
| moduleId=`module1`, ModuleInfo.name=`Module1` | 로컬 UI ID 대신 설정 PUT 응답의 서버 `module_id`를 저장해 전달. 표시는 equipment_id·pm(로그 이름 그대로, 대소문자 보존) |
| month=`2026-10` | `/modules/dates`에는 `month=202610` |
| date=`20261014` | `target_date`로 전달. 데이터 날짜 값은 바꾸지 않음 |
| resolvedPath, pathSource | 표시/폴더 선택 출처. 실제 분석은 등록된 PM을 보내고 서버가 경로를 다시 해석·검증 |
| CalendarDay.hasLogs | 날짜 API에 반환된 날만 true, 나머지 달력 날짜는 false. analyzed는 별도 값 |
| getSummary(moduleId,date) | 파일 목록 첫 응답의 total_files와 별도 공정 색인 작업의 시각/레시피를 합쳐 화면 요약. 첫 사용은 first_ts/last_ts=null, recipes=[]로 파일 수만 표시하고 다음으로 진행. 단일 metadata GET으로 공정 시각이 생긴다고 가정하지 않음 |
| mock의 공백 구분 시각 | 현재 fixture 표현이다. 실제 API는 DATA의 `T` 구분 ts를 그대로 반환. 표시 포맷만 UI가 정하고 UTC 변환하지 않음 |
| source/dataSource=`mock` 리터럴 | 실제 API 어댑터를 붙일 때 FE가 명시적으로 확장할 부분. Electron 폴더 선택만으로 api로 바꾸지 않음 |

최신 dev에는 [② 읽는 방법 화면](../PARSING_PROFILE_SCREEN.md)도 연결됐다. 현재 ProfileAdapter/ReadingSelection은 **FE 목업 계약**이므로 아래 변환이 필요하다. 화면 구현을 이번 API 작업이 수정하지는 않는다.

| ②의 현재 필드/판정 | 실제 연결 시 기준 |
| --- | --- |
| ProfileOption.id/name/version | ProfileSummary.profile_version/name/version. 표시 이름으로 ID를 다시 조합하지 않음 |
| recommended/description | recommended는 Settings의 해당 PM 기본 프로파일과 승인 상태에서 표시용으로 결정. description은 현재 fixture 문구이며 실제 서버 필드라고 가정하지 않음 |
| sampleReadCounts | 목록에서 모든 프로파일을 파일에 실행하지 않음. 현재 선택 프로파일에만 validate를 요청하고 반환 리포트에서 계산. 목록의 can_proceed는 과거 검증 요약이며 현재 선택의 유효성 증명이 아님 |
| PreviewRow.kind/fileName | DATA log_type의 sequence/submodule/alarm을 표시명으로만 변환. 여러 샘플 파일이면 실제 파일 목록을 보여 주며 가상의 단일 파일명을 만들지 않음 |
| totalLines/sample/읽은 수 | 앞 200줄 검증으로 파일 전체 행 수는 알 수 없음. totalLines는 nullable로 확장하고 미관측 표시. sampledLines는 실제 검사 줄 수, 성공/실패 집계는 DATA 리포트의 통과 기준을 사용 |
| moduleAliases/alarmFolder | Settings.modules[].aliases(설비 범위)/alarm_roots[설비 식별번호]가 원본. 프로파일 내부에 복제하지 않음. 경로 변경은 설정 저장·재검증 후 반영 |
| Alarm 제외 동의·alarm.include=false | full의 allow_alarm_unavailable=true로 명시적 동의를 전달. 이 값은 관측 불가 허용이며 정상적으로 읽을 수 있는 알람을 강제 제외하는 명령은 아님. 서버 재확인 결과와 최종 coverage를 표시 |
| readLines > 0이면 다음 허용 | 실제 API에서는 ProfileReport.can_proceed·필수 종류·실패 파일·검토 경고를 함께 검사. UI의 단순 0줄 목업 판정을 최종 검증으로 쓰지 않음 |
| 새 프로파일의 File 이름 목록 | 파일명만으로 서버의 파일을 식별할 수 없음. 등록 루트의 카탈로그 참조(source_root/source_file)와 지정 log_type으로 샘플을 선택. 브라우저 File을 업로드하거나 임의 로컬 경로를 그대로 실행하지 않음 |
| preview.source/dataSource=`mock`, version=1 | 실제 어댑터에서 명시적으로 타입/유효성 검사를 확장. FE 내부 버전이며 HTTP URL 버전과 무관. ReadingSelection 전체를 JobCreate로 보내지 않음 |

날짜/PM/프로파일/알람 루트가 바뀌면 미리보기를 무효화한다. 최신 응답만 반영하는 기존 FE의 요청 번호·AbortController 원칙은 실제 어댑터에서도 유지한다. 표본 검증의 과거 결과를 현재 날짜의 전체 파일 검사 완료로 표시하지 않는다.

## 4. 작업 상태·취소·부분 실패

-71의 구현·실행기 포트·안전한 배치 경계·복구는 [작업 API](../JOBS_API.md)를 따른다. 실제 DATA/BE 통합 실행은 -84이며 현재 기본 접수는 queued로 대기한다.

```text
queued → parsing → analyzing → completed
  └───────────→ failed / cancelled
```

terminal은 completed/failed/cancelled이다. stage는 catalog/read/pairing/detection/baseline을 제안하고 progress는 0~100이다. FE는 status와 파일 상태를 먼저 보고, progress=100만으로 완료를 판단하지 않는다. started_at은 실제 실행 때, finished_at은 terminal 확정 때 기록한다. 앱 종료/비정상 종료 후 남은 실행 중 작업은 다시 파일을 이어 읽지 않고 failed와 중단 사유로 확정한다. 재실행은 새 작업이다.

취소 API는 안전한 배치 경계에서 종료시키는 요청이다. 이미 terminal이면 현 상태를 200으로 반환한다. 실행 중이면 202로 접수하고 FE는 terminal까지 폴링한다. 취소 요청과 완료가 경합해 완료가 먼저 확정됐다면 completed를 유지한다. AI 취소도 같은 원칙이며 코드 분석 상태를 바꾸지 않는다.

작업 하나는 PM 하나·날짜 하나를 분석하며 같은 모듈·날짜·모드의 queued/parsing/analyzing 작업은 중복 접수하지 않는다(409). 다른 모듈·날짜 작업은 대기열(queued)로 받아 한 번에 하나씩 접수 순서대로 실행하고, 활성(대기+실행) 작업이 10개면 503 BUSY로 재시도를 안내한다(-295). 1초 이상 간격으로 상태를 조회하고 terminal에서 자동 폴링을 멈춘다. 화면을 홈으로 옮겨도 작업은 앱이 실행되는 동안 계속된다.

`POST /jobs`·취소·`GET /jobs/{job_id}`는 가벼운 JobProgress를 반환한다. analysis_job·log_file의 상태/통계만 읽고 parsed_event를 집계하지 않는다. lines_read는 관측 line_count의 합이며 저장 이벤트 수가 아니다. 대상 열거 전 files_total 등은 null이다. terminal을 확인한 후 `GET /jobs/{job_id}/summary`로 설정·관측 품질·공정/사건 수·알람 집계를 한 번 조회한다. summary를 1초 폴링에 쓰지 않는다. 목록도 각각 Summary DTO를 사용하며 프로파일 규칙·AI 전체 응답·사건 metrics는 상세에서만 가져온다.

completed는 처리가 끝났다는 뜻이다. 일부 알람 루트·파일 실패 경고가 남을 수 있다. 필수 공정 로그를 읽지 못해 실행 복원을 시작할 수 없으면 failed다. 파일/루트 실패를 모두 확인한 후에만 최종 상태를 확정한다. 사용 가능한 부분 결과는 results_available로 표시하며 failed/cancelled라도 보존된 근거를 볼 수 있다.

| Coverage.state | 뜻 |
| --- | --- |
| observed | 선택 루트의 대상 파일을 모두 관측함. 실제 집계 0도 가능한 상태 |
| partial | 일부 파일/범위만 읽음. 유효 부분 통계가 있어도 완전 관측으로 표시하지 않음 |
| no_files | 열거 성공, 대상 파일 없음. 알람을 읽어 0건인 것과 다름 |
| unavailable | 권한·파일·열거 실패로 관측할 수 없음 |
| out_of_scope | 선택 안 함 또는 process_index 범위 밖. 정상/0건으로 판단하지 않음 |

파일별 state는 pending/parsed/failed/cancelled, stats는 DATA ParseStats 또는 null이다. Coverage.stats는 파일별 통계에서 합산한 ok/partial/unparsed이며 독립 DATA 파일 통계 DTO가 아니다. 루트 열거 실패는 파일 행이 없으므로 Job.issues에도 남긴다. 알람 히스토그램은 관측한 alarm_act 이벤트를 1분 반열린 구간으로 센다. 사건 수나 실패 파일 수를 알람 수로 대체하지 않는다.

진행 중의 실행·사건 조회는 현재 배치까지의 잠정 결과다. terminal 이후 설정·원문 이벤트·실행·사건의 코드 근거는 동결하고, 후속 AI 요청과 feedback append만 허용한다. 결과/이벤트 임의 수정 PATCH, 작업 재개·완료 덮어쓰기 API는 제공하지 않는다.

## 5. 실행·타임라인·원문

실행은 process/step/function/subfunction과 parent_execution_id로 연결한다. 자식 전체를 하나의 무제한 JSON으로 내려주지 않고 목록에서 parent를 조회한다. wafer_run_id가 확인된 PROC/POST만 화면에서 묶고, 미확인 POST의 wafer를 PROC 값으로 조용히 채우지 않는다. ordinal은 관측 순서, step_no는 원문 번호다.

start_ts/end_ts/end_status/name/attributes/duration은 이벤트 조인과 BE 판단에서 복원하는 응답값이다. `attributes.recipe/lot/wafer/slot` 각각 confirmed/missing/conflict와 근거 event_ids를 제공한다. 충돌이면 value=null이고 실제 후보를 보여 준다. 원문 고정 attrs인 lot/pj/recipe/wafer/slot/step_no/step_name/subfunction/alarm_id는 event.attrs에서 이름 그대로 조회한다. slot의 01을 숫자 1로 바꾸지 않는다.

실제 End가 없으면 end_ts/end_status는 null이다. boundary_only 수행 시간은 value_ms와 method=boundary_only로 제공하지만 실제 End라고 표시하지 않는다. 범위 잘림·고아 End·음수 간격·유효 경계 없음은 duration=null과 이유로 반환한다. log Runtime 값과 run_end 계산값은 구분한다. 최종 세부 판정은 BE 2 규칙 버전으로 고정한다.

Jira -22의 [업무 기준 결정표](../requirements/DOMAIN_DECISIONS.md)와 [합성 예제](../requirements/DOMAIN_REVIEW_CASES.json)는 사용자 D01 수락·D02~D06 위임을 반영했다. 최신 dev 202aef3 기준으로 원문순 구조 복원·End 미기록과 관측 잘림·PROC/POST 유일 관계·웨이퍼 배타 집계·학습 정책을 고정했다. 제품 enum/DTO의 추가나 실제 BE 2 엔진 완료는 아니다. terminal에는 근거에 맞는 기존 pairing 상태를 저장하며 미판정 null을 새 저장값으로 사용하지 않는다.

타임라인은 process 실행 하나와 그 자손, BE가 확인한 공유 근거만 포함한다. 필터는 단일 log_type/submodule/level/event_type과 `[start,end)`다. near_errors는 **현재 공정의 통합 이벤트 순서**에서 오류/알람 앞뒤 15개를 합친 범위로 정의하며 나머지 필터와 교집합을 취한다. 원문 API의 앞뒤 15행과 구분한다. anchor_event_id는 해당 이벤트를 포함한 페이지의 시작점을 찾는 값이며 cursor와 동시 사용 불가다. anchor가 필터 밖이면 422다. 이전/다음 ERROR는 같은 조건에서 page 경계 밖의 ERROR 이벤트를 가리킨다.

미니맵은 같은 필터·같은 공정에서 최대 120개 등폭 시각 구간의 이벤트/오류/알람 수를 반환한다. 시각 미상은 untimed_count로 분리한다. 목록 스크롤만으로 집계를 다시 계산할 필요는 없고 공정/필터 변경 때 갱신한다. CSV는 같은 타임라인 경로에 `Accept: text/csv`, JSON은 `Accept: application/json`이다. CSV는 cursor/anchor 없이 선택 공정·필터 전체를 최대 100000행까지 스트림하며 초과 시 413이다. 컬럼 순서는 job_id,event_id,source_root,source_file,line_no,ts,event_type,level,message다. 텍스트 셀을 CSV 규칙으로 인용하며 수식으로 실행될 수 있는 값은 export에서만 이스케이프한다. 저장 이벤트는 바꾸지 않는다.

CSV는 terminal 작업에서만 제공하며 진행 중이면 409다. 응답 헤더를 보내기 **전에** 같은 필터로 최대 100001개 키만 검사해 초과면 413으로 끝낸다. 본문을 보낸 뒤 413으로 바꿀 수는 없다. 삭제와 경합하지 않도록 내보내는 동안 해당 작업의 삭제를 막고, 짧은 읽기 트랜잭션과 키셋 배치로 전송한다. 전체 공정 정렬·깊은 OFFSET·행마다 별도 조인을 피한다. 비교 키를 이용한 제한 조회 참고 구현과 실측 한계는 [개발 검토](DEVELOPMENT_REVIEW.md), 연결/트랜잭션 규칙은 [실행 계약](RUNTIME_CONTRACT.md)을 따른다. 대화형 타임라인의 조회 예산 초과는 503 QUERY_BUDGET_EXCEEDED로 알린다.

원문은 arbitrary path를 받지 않고 `job_id + event_id`로만 연다. path_template의 DATA root_dir + source_file을 조합한 후 등록 루트 안인지 실제 경로로 확인한다. 사건/파일/실행을 다른 작업 ID와 섞으면 404다. 파일 없음은 410 SOURCE_MISSING, 저장 크기보다 작거나 같은 크기에 mtime만 바뀌면 409 SOURCE_CHANGED다. 커진 파일은 appended로 표시하고 저장한 size_bytes 안에서만 읽어 마지막 미완성 줄의 당시 원형을 유지한다. 해시는 만들지 않으며 크기 증가와 앞부분 수정이 동시에 생긴 경우까지 탐지하지 않는다. 원문이 없어도 저장된 event.message와 파싱/AI 결과는 조회할 수 있다.

앞뒤 기본 15행은 byte_offset에서 역방향/정방향 블록을 읽어 찾으며 파일 처음부터 훑지 않는다. 문맥 원본 바이트는 최대 1MiB, 대상 행은 개행 포함 최대 64KiB다. 대상 행만으로 한도를 넘으면 413 SOURCE_LINE_TOO_LARGE다. 문맥은 완전한 행만 반환하고 줄어든 방향을 truncated_before/after로 알린다. 파일 시작/끝이라 원래 행이 없는 것은 생략이 아니다. DATA와 같은 인코딩·개행 처리를 적용하며 저장된 파일 크기 밖으로 읽지 않는다.

## 6. AI와 사용자 판단

코드는 candidate_type과 metrics를 만들고, 최종 4분류는 검증 완료 AI selection/selection_and_explanation의 response.classification에서 읽는 **ERD 계약**을 따른다. 요청 전에는 classification=null이며 미분류 후보가 보인다. explanation만 성공한 것을 최종 분류 성공으로 표시하지 않는다. API 분류 코드는 core_error/anomaly/related_alarm/reference_alarm을 제안한다. 승인된 팀 어휘가 바뀌면 응답 스키마와 AI 스키마를 함께 갱신한다.

사용자가 요청한 사건만 AI 큐에 넣는다. 작업은 terminal full이고 사건 근거가 있어야 한다. 입력은 같은 작업의 사건 근거 또는 그 실행에 적용된 기준의 실제 포함 학습 표본으로 제한한다. 다른 작업의 임의 이벤트 인용은 거부한다. 입력+예약 출력 합계는 30000토큰 이하다. 모델 토크나이저가 없는 임시 어림값을 실제 usage로 저장하지 않는다. API 응답 사용량은 실제 제공값만 기록하고 미제공은 null이다.

요청 전은 행이 없는 상태다. queued/running/completed/failed/cancelled는 작업 상태와 독립적이다. 응답의 스키마·파일·행·시각·수치 검증을 통과해야 completed다. failed 응답은 DB 진단용으로 남겨도 API response=null로 가린다. 재요약은 새 analysis_id다. 최신 요청이 실패해도 같은 purpose의 과거 검증 성공 응답을 지우지 않는다. 요청 목록으로 사용자가 성공·실패 이력을 구분할 수 있다.

observed_facts/suspected_points의 각 항목은 text·evidence_refs와 선택적 statistic_refs·measurements·states를 갖는다. raw 또는 통계 참조 중 하나 이상이 필요하며 통계는 raw Citation으로 위장하지 않는다. 분류 목적 응답은 selection_evidence_refs도 최소 1개다. raw 참조는 response.evidence의 실제 인용으로, 통계 참조는 적용 기준 항목으로 해소되어야 하고, 인용은 허용된 사건/기준 표본과 원문 위치·시각·수치가 맞아야 한다. completed의 validation에는 schema/citations/numbers/claims=passed와 evidence_version=evidence-v1이 필요하다. 코드 출처 검사와 제공자 문장 의미 검토를 분리하며 검증 어댑터 연결만으로 실제 모델의 정확도가 입증되지는 않는다. 제공 모델·프롬프트·허위 인용/과도한 원인 확정 사례의 평가는 AI 구현에서 별도로 통과해야 한다.

분류 선택은 requested_at,analysis_id 내림차순의 검증 성공 selection 목적 응답을 기준으로 한다. 사용자 분류 수정은 별도 feedback이며 AI 원본 classification을 바꾸지 않는다. feedback append는 서버 시각·대상 analysis_id·수정 전후를 남긴다. note는 빈 메모를, classification_override는 유효한 완료 AI 참조 없는 변경을 거부한다.

사용자 제공 P2 설계는 [P2 연동 결정](../requirements/P2_INTEGRATION_DECISIONS.md)을 적용한다. 검색된 ID나 summary-only ID는 실제 입력 원문 인용이 아니다. visible_event_ids는 included_raw와 일치해야 하고 필수 근거를 예산에 넣지 못하면 실패한다. 관측 출처 모듈은 유효한 인용 ID의 서버 원문에서 확인하며 영향을 받은 실행·미확정 물리 원인과 구분한다. 새 제안 /api/v1 경로·baseline_id/reanalyze 입력·first_observed_source 등 공개 필드를 현재 계약에 조용히 추가하지 않는다. 필요한 확장은 -79/-85에서 DTO·예시·검증과 함께 반영한다. End 미기록만으로 LOG_CUTOFF나 HW 원인을 확정하지 않는다.

## 7. 프로파일·정상 기준·비교

-69에서 아래 수동 프로파일 흐름을 구현했다. 호출·표본·동시성·오류의 실제 동작은 [프로파일 API](../PROFILES_API.md)를 따른다. 프로파일의 name/version/status/source는 DATA ParsingProfile에 한 번만 저장한다. profile_version은 DATA version_id다. 초안의 규칙을 수정하면 검증 상태를 무효화하고 draft로 되돌린다. 검증 성공 시 validated로 바꾸고, 승인 API만 approved로 바꿀 수 있다. 승인 직전에 규칙 ETag·샘플 루트 설정·파일 size/mtime와 검증 범위가 같고 can_proceed가 true인지 확인한다. 변경됐으면 409 REVALIDATION_REQUIRED이다. 승인 규칙은 덮어쓰지 않고 새 버전으로 등록한다. 승인된 규칙의 재검증은 새 리포트를 반환만 하며 과거 승인 근거를 덮어쓰지 않는다.

-70에서 AI 프로파일 제안의 BE 파이프라인과 주입 계약을 구현했다. 실제 AI 제공자는 아직 없으며 기본 runtime은 503이다. 아래 동작의 BE 계약 테스트는 테스트용 제공자로 실행했고 실제 AI 호출 성공을 뜻하지 않는다. [제안 API](../PROFILE_PROPOSALS_API.md)를 따른다. AI 프로파일 제안은 작업 큐 테이블을 새로 만들지 않고 최대 120초의 제한된 동기 호출로 제안한다. 프로파일이 없는 새 형식에서는 사용자가 각 샘플 파일의 log_type(sequence/submodule/alarm)을 지정하고 Sequence·Submodule은 최소 1개를 선택한다. Alarm은 알람 파일이 있을 때만 고른다(-572, 없으면 알람 규칙 없는 후보). 파일명을 보고 확정 분류한 것으로 취급하지 않는다. UI는 HTTP 대기 상태를 표시한다. 성공한 새 draft만 저장하고 생성 근거를 generation_json에 남긴다. 실패는 503/504 또는 검증 422다. 프로파일을 다시 제안하면 새 name/version 조합을 요청한다. 생성 실패를 진행 중 analysis_job으로 위장하지 않는다. 작업형 비동기 생성이 꼭 필요해지면 별도 설계한다.

정상 기준은 완료된 process 표본과 포함/제외 사유, 항목별 범위 정책만 입력받는다. 클라이언트의 평균·표준편차·임의 baseline_id/version은 받지 않는다. 서버가 통계를 계산하고 version과 baseline_id를 배정한다. PM·recipe·process_type·profile_version이 맞아야 하며 포함 표본이 최소 1개여야 한다. 정상으로 확인한 표본 선택은 사용자의 판단이고 API가 로그에 없는 정상 원인을 확정하지 않는다.

항목 키는 step:2:etch 등 원문 Step 번호·이름으로 정하고 occurrence로 반복 회차를 구분한다. Parameter 키·단위와 경계 산출법은 BE 2 metrics 규칙으로 정의한다. 결측·단위 불일치는 해당 항목의 표본에서 제외하고 실제 사용 sample_refs를 남긴다. 항목마다 최소 1개의 유효 표본이 필요하다. 제외 표본 관계도 baseline_execution에 보존한다.

D06에서 최소 유효 표본 1개를 유지하고 5개 미만은 low_sample_count 경고로 정했다. 완전 관측·paired SUCCESS를 기본 학습 대상으로 하며 불완전/ABORTED·항목 충돌은 제외한다. 복구된 후보가 있는 표본은 기본 제외하되 사용자가 근거·이유를 확인해 명시 포함할 수 있다. 자동 이상치 제거는 하지 않으며 같은 항목의 occurrence를 당겨 맞추지 않는다. 실제 엔진/Repository 적용은 -80/-81에서 수행한다.

| 범위 모드 | 계산/검사 |
| --- | --- |
| min_max | 포함 유효 표본의 최소~최대 |
| mean_3sigma | 모집단 표준편차(분모 n)의 평균 ± 3σ. 수행 시간 하한은 0 이상 |
| percent | 평균 ± abs(평균)×percent/100. 0 < percent ≤ 50, 평균 0은 422 |
| manual | 유한한 lower < upper. 시간 하한은 0 이상 |

표본 1개이면 stddev=0과 경고를 반환한다. 자동 범위가 한 점이 될 수 있지만 히트맵 σ는 계산 불가 사유와 null이다. 미리보기는 저장하지 않고 저장 요청 때 동일 입력을 재검증한다. 새 기준은 metrics_json과 baseline_execution을 하나의 트랜잭션으로 동결한다. 범위를 고치려면 새 버전을 만들고 과거 분석에 소급 적용하지 않는다.

P1 히트맵은 동일 범위의 완료 process 참조를 최대 200개씩 받는다. sigma=(값−평균)/stddev이며 stddev=0·단위 불일치·미대응 단계는 null+reason이다. 비교 불가를 0 편차로 표시하지 않는다.

P1 모듈 비교는 2~6개의 `(job_id,recipe,process_type)` 공정군이다. 같은 recipe·process_type·profile_version만 비교한다. 같은 공정군 중복·0개 실행·권한 없는 PM은 거부한다. 그룹 안의 유효한 Step 수행 시간을 `(key,occurrence,unit)`으로 맞춰 평균을 낸다. baseline reference는 각 그룹 평균의 중앙값 또는 첫 그룹 평균이다. delta_percent=100×(평균−기준)/abs(기준), 기준 0이면 null+reason이다. abs(delta_percent) <5는 none, 5 이상 10 미만 orange, 10 이상 red다. top_items는 항목별 최대 절대 편차가 큰 순으로 최대 4개이며 동률은 key,occurrence 순이다. CSV·히트맵·모듈 비교를 위한 별도 결과 테이블을 추가하지 않는다. 패치 전후 비교(-187)는 `POST /comparisons/patches`다. 같은 모듈의 완료 full 분석 두 개(before·after)를 받아 사건 후보(-181 묶음 키별 수)·알람(PM·ID별 구간 수)·Step 평균 수행 시간(-83 계산, before 기준) 차이를 준다. 파라미터는 비교하지 않는다.

## 8. 오류와 삭제·보존

| HTTP | code 예 | 처리 |
| --- | --- | --- |
| 400 | INVALID_CURSOR, INVALID_QUERY | 잘못된 커서/쿼리 조합. 초기 조회부터 다시 시작 |
| 401 | SESSION_REQUIRED | 로컬 세션 없음/만료. main의 연결을 다시 확인 |
| 403 | ROOT_ACCESS_DENIED | 등록 루트 접근 권한 없음. 빈 데이터 성공으로 숨기지 않음 |
| 403 | HOST_NOT_ALLOWED, ORIGIN_NOT_ALLOWED | 로컬 주소가 아닌 Host 또는 Origin이 있는 브라우저 직접 호출 거부 |
| 404 | RESOURCE_NOT_FOUND | 리소스 없음 또는 다른 작업 소속. 세부 존재 여부 노출하지 않음 |
| 405 | METHOD_NOT_ALLOWED | 등록한 경로에서 허용하지 않는 HTTP 메서드 |
| 409 | JOB_IN_PROGRESS, ANALYSIS_IN_PROGRESS | 중복 처리. error.details에 기존 job_id/analysis_id 안내 |
| 409 | PROFILE_NOT_APPROVED, BASELINE_SCOPE_MISMATCH, REVALIDATION_REQUIRED | 선택/검증을 고쳐 새 요청. 호환 안 되는 기준을 자동 생략하지 않음 |
| 409 | CURSOR_STALE, RESOURCE_IN_USE, JOB_ACTIVE | 갱신/삭제 조건 미충족. 진행 중 결과 삭제 불가 |
| 409 | PROFILE_IN_USE | 분석·정상 기준·모듈 기본값이 쓰거나 앱 기본 프로파일의 최신 버전이라 삭제 불가. details에 이유와 건수 |
| 409 | BASELINE_IN_USE | 이 정상 기준을 고른 분석이나 모듈 기본 정상 기준 지정이 있어 삭제 불가(-471). details에 이유와 건수 |
| 409 | SOURCE_CHANGED, RESULT_DIRECTORY_CHANGE_REQUIRES_MIGRATION | 원문 변경 또는 결과 저장 위치 변경에 별도 절차 필요 |
| 410 | SOURCE_MISSING | 원문 유실. 저장된 파싱 결과는 계속 표시 |
| 412 / 428 | EDIT_CONFLICT / IF_MATCH_REQUIRED | 최신 리소스를 읽고 편집 충돌 해결 |
| 413 | EVIDENCE_TOO_LARGE, EXPORT_TOO_LARGE, SOURCE_LINE_TOO_LARGE | 토큰/CSV/대상 원문 행 한도 초과. 범위 축소 또는 저장된 메시지 확인 |
| 422 | VALIDATION_ERROR, UNSUPPORTED_PROFILE | 필수·형식·의미 오류. details의 필드 경로 표시 |
| 500 | INTERNAL_ERROR | request_id로 진단. 스택·키·원문 전체를 사용자 응답에 넣지 않음 |
| 500 | SETTINGS_INVALID, SETTINGS_UNAVAILABLE, SETTINGS_WRITE_FAILED | 깨진 설정/읽기/저장 실패. 자동 초기화하지 않고 교체 전 실패는 이전 파일·ETag 보존 |
| 503 / 504 | BUSY, QUERY_BUDGET_EXCEEDED, AI_UNAVAILABLE / AI_TIMEOUT | 일시 장애/조회 예산 초과. 범위 축소 또는 서버가 retryable로 재시도 가능 여부 표시 |
| 503 | NOT_READY | lifespan 미시작 또는 주입한 runtime이 준비되지 않음 |
| 404 / 503 | ROOT_NOT_FOUND / ROOT_UNAVAILABLE, REQUEST_CANCELLED | 카탈로그 기준 폴더 없음 / 경로 조회 실패 또는 연결 취소. 빈 성공 목록으로 대체하지 않음 |

ErrorResponse는 오류 종류마다 다른 형태를 만들지 않는다. `message`는 무슨 일이 났는지, `action`(-569)은 사용자가 다음에 할 일이다. `action`은 `backend/api/errors.py`의 `ACTIONS` 표에서 코드별 기본값을 쓰고, 원인을 아는 호출부는 직접 넘긴다. 사용자가 할 수 있는 일이 없는 코드(로컬 보안 경계·프로토콜 오용)는 null이다. `QUERY_BUDGET_EXCEEDED`는 `details`에 `{field:'budget', reason}`으로 원인을 담는다: `size_limit`(목록·결과가 한도보다 큼), `query_timeout`(결과 DB 조회 시간 초과), `path_timeout`(경로 조회 시간 초과, 주로 공유 폴더), `sample_timeout`(표본 파일 읽기 시간 초과), `source_timeout`(원문 로그 읽기 시간 초과), `validation_timeout`(프로파일 검증 시간 초과), `trial_timeout`(전체 기간 시험 파싱 시간 초과). AI 표본 용량 초과는 기존 `{field:'samples.files', reason:'sample_read_budget'}`를 유지한다. details는 `{field,reason}` 배열이다. 기존 리소스 안내는 field=`job_id` 또는 `analysis_id`, reason에 ID를 넣는다. 실패 응답 예시는 [EXAMPLES.json](EXAMPLES.json)을 따른다. 404/403/409는 선택 프로파일/기준 등 중첩 참조를 확인하는 API에도 적용된다.

이력 삭제는 terminal 작업만 허용한다. 학습 표본·설정 참조와 진행 중 AI를 먼저 확인하고 막힌 참조를 409로 알린다. 삭제 가능하면 조회 규칙의 순서로 모든 DB 관계를 한 트랜잭션에서 지우고 실패 시 롤백한다. 원본 로그는 삭제하지 않는다. 보관 건수 정리는 같은 보존 검사를 통과하는 오래된 결과만 대상으로 하고, 설정에서 선택 중인 프로파일/기준이나 학습 작업을 강제 삭제하지 않는다.

result_directory는 DB를 열기 전 기동 JSON에서 처음 지정한다. PUT /settings는 현재 소유 폴더와 같은 위치만 받는다. 실행 중 다른 폴더 변경은 빈 DB에서도 409 RESULT_DIRECTORY_CHANGE_REQUIRES_MIGRATION이며, 기존 결과를 자동 이동하거나 연결을 재지정하지 않는다. 이력 없는 다른 최초 위치는 앱을 종료하고 그 경로로 기동한다. 사용자 DB/설정 이전은 별도 마이그레이션 작업이다.

## 9. 저장 DTO와 응답 DTO 매핑

| 저장 위치 | API 응답 | 주의 |
| --- | --- | --- |
| parsing_profile.profile_json | ProfileRecord.profile | DATA 원형. 별도 name/version/status 컬럼 없음 |
| validation_json / generation_json | validation / generation | 검증 범위·시각·리포트와 생성 근거. 키·전체 원문 제외 |
| analysis_job.config_json / error_json | Job.config / issues | 선택·정책·모듈 이름(equipment_id·pm) 스냅샷과 진단. module_id/date/profile을 JSON에 재복사하지 않음 |
| log_file + parse_stats_json | JobFile, ParseStats 재구성 | 경로·상태는 조인. 카탈로그 size와 저장 size_bytes 구분 |
| parsed_event + 파일/작업 조인 | EventRecord.event: ParsedEvent | event_id 마지막 콜론에서 line_no 복원. args/params/attrs는 JSON decode. DATA 필드명 유지 |
| execution + 경계/메타데이터 이벤트 | Execution의 속성·시각·수행 시간 | 파생 응답값을 새 컬럼이나 metrics 복사값으로 저장하지 않음 |
| event_link | EventDetail.links | confirmed/inferred 구분. 중복 관계도 원문 줄을 지우지 않음 |
| incident + incident_evidence | Incident / Evidence | 제목·시각은 근거에서 파생. trigger 최소 1개가 아니라 **전체 근거 최소 1개**가 저장 조건 |
| incident.feedback_json | Feedback[] | append 이력. AI 응답과 독립 |
| ai_analysis.input/response/validation_json | Analysis | 모델·prompt·usage는 JSON에서 읽음. 원본 프롬프트·진단 응답 전체는 일반 UI에 보내지 않음 |
| normal_baseline.metrics_json + baseline_execution | Baseline.items / samples | 통계의 sample_refs와 공정 포함/제외 관계를 구분 |
| 앱 설정 파일 | Settings | 새 DB 테이블 없음. 목록·기본 선택·정책의 원본. 작업 생성 때 독립 스냅샷 |

## 10. 검토와 후속 구현

다음은 실제 차이나 아직 정하지 않은 항목이다. 미결정 항목을 이미 구현된 기능으로 표시하지 않는다.

| 항목 | 이번 계약의 기준 / 남은 확인 |
| --- | --- |
| 최종 4분류 | 요구사항 v0.4 MD/Word를 코드 후보·수치→요청형 AI 최종 4분류에 맞췄다. 사용자 수락·위임 근거와 제품 엔진 구현 상태를 구분한다. |
| 날짜·분석 기간 | 이전 프로젝트 명세의 기간 선택보다 최신 요구사항의 단일 시작일·PM을 적용한다. 기간 필터는 이력 조회용이며 작업은 날짜 하나다. |
| 자정의 PROC/POST | -72 및 후속 확정 기준은 dev 반영 완료다. 현재 PROC마다 wafer_run_id를 발급하고 POST는 NULL·별도 공정으로 다루며 추정 세트를 만들지 않는다. 날짜/파일 경계의 실제 실행·저장 연결은 -180/-84에서 검증한다. |
| BE·AI 어휘 | stage, classification, 항목 키·반복 회차·경계 계산 버전은 API 제안. SQLite에 고정된 작업/AI/pairing enum은 유지하고 확장 시 SQL·정의서·API를 함께 수정한다. |
| 승인일 | 현재 parsing_profile에는 승인 시각 컬럼이 없다. 검증 checked_at을 승인일로 바꾸어 표시하지 않는다. SC-11 승인일을 꼭 보여야 한다면 독립 승인 기록의 필요성을 먼저 협의한다. |
| 프로파일 제안 시간 | 제한된 동기 제안을 먼저 정의했다. 실제 사내 LLM 지연이 길면 별도 비동기 요청 모델을 검토한다. 분석 작업 테이블에 끼워 넣지 않는다. |
| IPC·CORS·프로세스 | -87의 기동/종료·고정 bridge, -88의 동봉 Python 번들 기반은 dev 병합 완료다. [실행 계약](RUNTIME_CONTRACT.md)을 따르며 실제 전체 분석/선택 AI 모듈·목표 PC 검증은 -228/-89 후속이다. |
| 대용량 파일 | 현재 DATA는 파일 전체 바이트와 해당 파일 이벤트 목록을 메모리에 만든다. 파일별 배치 저장만으로 최대 메모리가 일정해지지 않는다. worker 수·최대 단일 파일·RSS 실측 후 스트림 전달 여부를 결정한다. |
| 결과 화면 집계 | -73의 terminal 요약/wafer_tiles API와 -90의 별도 feedback append는 dev 병합 완료다. D04 집계·미관측/부분 실패 표시를 유지하고 실제 -84 결과와 API 연결은 -227에서 검증한다. FE 전체 연결 완료로 대신 표시하지 않는다. |
| 현재 실제 코드 | 실제 HTTP 40개·기능별 Repository·정상 기준 API·AI 제공자 포트·BE 2 계산 모듈·BE 1 배치 저장/파일 실행 기반은 dev 반영됐다. -180 진입 함수도 dev d796c76에 병합됐으며 -84 실제 분석·관계 저장·완료 판정과 AI 실호출은 미완료다. 상세 담당·병합/외부 검증은 [BE 작업표](../BE_IMPLEMENTATION_STATUS.md)를 따른다. |

기반 API는 dev 반영됐으며 -180 진입 함수도 dev 병합됐으며 다음은 -84 실제 계산/저장/완료 → 실제 결과 조회·복구/번들·목표 PC 검증이다. 정상 기준 선택 분석에는 -182를 연결하고 AI 접속·provider는 해당 담당 이슈와 병행한다. 각 파트는 [ENDPOINTS.md](ENDPOINTS.md)의 담당과 실제 저장 제약을 기준으로 구현 이슈를 나눈다. 이 문서만으로 운영 성능·사내 LLM 인용 정확도·Windows 패키지 통합이 검증됐다고 간주하지 않는다.

## 11. 문서 검증 결과

아래와 이후 기능별 기록의 테스트 수·bridge 개수·미구현/후속 표시는 각 작성 시점의 이력이다. 현재 집계는 상단의 40/42개와 [BE 작업표](../BE_IMPLEMENTATION_STATUS.md)를 따른다. 과거 수치를 새 전체 검증으로 합산하지 않는다.

2026-10-27 S15P31B107-68에서 경로 확인·추론·날짜/파일 조회·프로파일 미지정/초안 분류·양방향 커서·metadata snapshot 변경/만료/퇴출·동시 설정 변경·취소/작업자 정리를 검증했다. Windows Python 3.12.14 / SQLite 3.53.1에서 전체 backend **421개**(카탈로그 API/수명 48개 포함), 계약 회귀 **9개**, 성공/DTO **52개**·거부 **37개**·본문 **2개** 예시와 조회 경계 검사를 통과했다. 실제 loopback 설정→파일 조회도 포함한다. 권한/부분 열거 오류는 주입하고 느린 공유 경로는 대기하는 실제 자식으로 모사했다. 실제 SMB 장애·배포 PC 성능 검증은 남아 있다. 기존 Starlette httpx TestClient deprecation warning 1건이 있으며 테스트 실패는 없다.

2026-10-27 S15P31B107-67에서 설정 GET/PUT·strong ETag·원자적 파일 교체·중첩 DTO·기본 참조·동시 편집·저장 오류의 이전 값 보존·활성 작업 snapshot 보존을 검증했다. 당시 전체 backend 373개(설정 65개·기존 HTTP/프로세스 33개 포함), 계약 회귀 8개가 통과했다. 실제 화면 bridge·분석 접수·보관 정리는 후속 범위다.

2026-10-27 S15P31B107-66에서 DB 수명주기·FK/WAL·단일 writer·원자적 갱신·소유 잠금·강제 종료 후 커밋 WAL 복구와 health의 DB 준비를 검증했다. 당시 전체 backend 307개(저장소 44개·HTTP/프로세스 32개 포함), 계약 회귀 7개가 통과했다. 기능별 Repository·중단 job/AI 상태 복구·Electron 통합은 후속 범위다.

2026-10-27 S15P31B107-25에서 health·공통 오류·세션 기반과 실제 자식 프로세스의 loopback HTTP를 검증했다. 당시 전체 backend 260개(HTTP·프로세스 29개 포함), 계약 회귀 7개가 통과했다. getHealth의 implemented 표시를 실제 라우트와 대조하고 나머지는 planned로 유지한다.

2026-10-26 S15P31B107-65에서 최신 DATA의 unknown_files와 continued 관련 필드를 동기화했다. `python scripts/check_api_contract.py`로 OpenAPI 3.1 구조·40개 operationId·전체 내부 참조, DATA 모델 7개와 중첩 스키마, SQLite 작업/AI/pairing/purpose enum을 대조했다. 성공·DATA DTO 예시 38개·거부 예시 29개·본문 예시 2개와 중첩 DATA 모델 검증, 생성된 상세 목록·로컬 문서 링크를 확인했다. 예시의 날짜·직접 범위·중복 PM/학습 실행/항목·문장 인용 해소도 검사한다. `scripts/test_api_contract.py`의 회귀 테스트 6개는 스키마 변경 탐지, unknown_files의 보존·기본값·잘못된 타입, 접근 거부 응답을 검증하며 api-contract CI에도 실행한다. 실제 권한·DB 참조·파일 변경·AI 내용의 의미 검사는 후속 서비스와 통합 테스트가 필요하다. [개발 검토](DEVELOPMENT_REVIEW.md)에 실제 DDL을 이용한 합성 DB 실험과 남은 출시 조건을 기록했다. 사용자 DB·설비 로그·실제 HTTP 서버를 사용하지 않았다.

## 사용자 판단 저장 구현 (-90)

2026-10-30 `appendFeedback`을 구현했다. [사용자 판단 API](../FEEDBACK_API.md)의 terminal 작업·같은 사건의 검증 완료 AI 참조·서버 작성 시각/수정 전후 값·원자적 append·연속 동일 요청 재사용·사건 상세 크기/시간 예산 검증을 따른다. 확인함/관련 없음/메모·사용자 분류 수정은 원본 코드/AI 결과와 별도다. 고정 bridge를 34개 연산으로 확장했으며 FE 입력 UI 전환과 실제 분석/모델 품질 검증은 후속이다.

## 분석 이력·보존 구현 (-86)

2026-10-30 `listJobs`·`deleteJob`을 구현했고 MR !127 dev f1c5723 병합·CI 성공·Jira 완료를 확인했다. [분석 이력·보존 API](../HISTORY_API.md)의 메타데이터 필터·양방향 세션 커서·조회 예산·학습/설정/AI/CSV 참조 보호·원자적 삭제·원문 보존·대상 캐시 무효화·보관 건수 정리를 따른다. Electron 고정 bridge에서 삭제 204는 data:null로 반환한다. dev HTTP 계약은 33/40개이며 이번 -90 브랜치는 34/40개를 구현한다. 실제 -81/-84와 FE 홈 화면의 실제 이력 연결은 후속이다.

## 실행 조회 구현(-73)

[실행 조회·terminal 요약](../EXECUTIONS_API.md)은 listExecutions/getExecution/getJobSummary를 구현한다. JobSummary에 D04 wafer_tiles와 unlinked_execution_count를 추가했다. 코드 후보 수와 AI 최종 분류를 구분하며 실복원/분석(-72/-84) 및 화면 전환 완료를 뜻하지 않는다. 세부 JSON 참조·완전성·조회 예산·캐시 규칙은 연결 문서를 따른다.


## 타임라인 JSON 구현 (-74)

2026-10-28 `getTimeline` JSON을 구현하고 고정 Electron bridge에 추가했다. [타임라인 API](../TIMELINE_API.md)의 범위·오류/알람 이웃·양방향 키셋·시각 미상·anchor·ERROR 이동·예산 규칙을 따른다. CSV Accept는 현재 406이며 CSV/미니맵은 -75 후속이다. 기존 CSV 설계는 구현 완료를 뜻하지 않는다. 실제 복원/분석(-72/-84)과 화면 API 전환은 별도다.


## 미니맵·CSV 구현 (-75)

2026-10-28 getTimelineOverview와 getTimeline의 text/csv 응답을 구현했다. [미니맵·CSV API](../TIMELINE_EXPORT_API.md)의 동일 집합·bin/coverage/provisional·캐시 및 terminal·전송 전 100001키 검사·작업 lease·짧은 배치/중단 규칙을 따른다. -74 기록의 CSV 406은 당시 상태이며 현재는 CSV cursor/anchor/limit 입력 422, 진행 중 409, 10만 행 초과 413이다. FE 파일 저장 IPC와 실제 -72/-84 연동은 후속이다.

## 사건 조회 구현 (-78)

2026-10-28 listIncidents/getIncident를 구현하고 고정 Electron bridge를 27개 연산으로 확장했다. [사건 조회 API](../INCIDENTS_API.md)의 분류 출처·기존 feedback·동일 작업 근거·coverage·변경 감지 커서와 조회 예산을 따른다. 검증 성공 여부는 -85부터 저장된 4단계 passed와 evidence-v1을 읽으며 과거 검증만 있는 분류는 제외한다. 실제 AI 호출, 후보 생성(-77)과 통합 실행(-84)은 별도다.

## 요청형 AI 관리 구현 (-79)

2026-10-29 listAnalyses/createAnalysis/getAnalysis/cancelAnalysis를 구현하고 고정 Electron bridge를 31개 연산으로 확장했다. [요청형 AI API](../ANALYSES_API.md)의 terminal full·근거·설정 허용, 정확한 prepare 토큰 예산·writer 재확인·요청 독립 상태·취소/완료 경합·서버 소유 publication·재기동 복구·경량 이력 규칙을 따른다. 기본 provider=None은 503이며 실제 모델 호출 완료를 뜻하지 않는다. -85에서 [전체 근거 패키징과 검증](../EVIDENCE_PIPELINE.md)을 연결했다. 정확한 전체 prompt·선별 장부·허용 정상 표본·수치/상태·같은 버전의 의미 검토가 필요하다. 실제 AI 어댑터 연결·품질 평가는 후속이다.
