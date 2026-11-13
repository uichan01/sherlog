# SHERLOG API 상세 목록

> API_CONTRACT.json에서 생성한 조회용 문서. 각 경로의 구현 상태를 확인한다. planned는 미구현 계약안이다.

계약 50개 동작 중 구현 50개·계획 0개. 구현 표시는 실제 라우트와 대조하며 전체 분석·AI 실호출·목표 PC 검증 완료를 뜻하지 않는다.

범위·오류·상태 정책은 [API_SPEC.md](API_SPEC.md), 타입·필수/선택·기본값은 [API_CONTRACT.json](API_CONTRACT.json)이 기준이다.

## `getHealth` — 백엔드 준비 확인

`GET /api/health`

구현: implemented · 단계: P0 · 담당: BE 1 · 화면: 공통 · 요구사항: 실행 기반

로컬 세션 확인 후 lifespan runtime의 준비 상태를 조회한다. 기본 runtime은 결과 DB 생성/버전·스키마·FK·WAL, 설정 파일 준비와 이전 미완료 job/AI의 중단 복구를 포함한다(-66/-67/-71). 호환 불가 DB는 서버 시작을 중단한다. 실제 BE 2 분석 실행기(-84)와 AI provider 연결·검증은 후속이며 health 성공으로 보증하지 않는다. lifespan 미시작 또는 runtime 미준비는 503 NOT_READY.

성공: `200` Health. 오류: `401`, `403`, `422`, `500`, `503`.

## `getSettings` — 설정 읽기

`GET /api/settings`

구현: implemented · 단계: P0 · 담당: BE 1 · 화면: SC-11 · 요구사항: FR-01, FR-03, FR-21

결과 폴더의 UTF-8 설정 파일을 조회하고 저장값의 strong ETag를 반환한다. 최초 기동은 PM 미등록 기본 설정을 만든다. 깨진/유실 설정은 자동 초기화하지 않고 오류로 알린다. 새로운 DB 테이블은 만들지 않는다.

성공: `200` Settings. 오류: `401`, `403`, `422`, `500`, `503`.

## `replaceSettings` — 설정 저장

`PUT /api/settings`

구현: implemented · 단계: P0 · 담당: BE 1 · 화면: SC-11 · 요구사항: FR-01, FR-03, FR-21

GET의 단일 strong ETag를 If-Match로 받아 전체 설정을 원자적으로 교체한다. 누락 428, 불일치/weak/wildcard/다중 값 412. 승인 프로파일/정상 기준 범위 불일치 409. 모듈을 모두 지운 빈 목록도 저장한다(-351, 이때 default_module_id는 null). 결과 위치는 기동 시 처음 지정하며 실행 중 경로 변경은 빈 DB도 409로 거부한다. 활성/과거 작업 snapshot은 바꾸지 않는다. 루트 접근 성공 여부는 저장하지 않고 카탈로그에서 다시 확인한다.

| 위치 | 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- | --- |
| header | `If-Match` | string | 예 | GET 응답 ETag. 누락 428, 변경되었으면 412. DB 컬럼을 추가하지 않고 계산. |

요청 JSON: `Settings` (아래 DTO 필드표 참조).

성공: `200` Settings. 오류: `401`, `403`, `422`, `500`, `409`, `412`, `428`, `503`.

## `checkModule` — 모듈 경로 접근 확인

`POST /api/modules/check`

구현: implemented · 단계: P0 · 담당: BE 1 · 화면: SC-01, SC-11 · 요구사항: FR-01

현재 등록 PM/별칭의 날짜 자리 앞 기준 폴더를 OS 권한으로 매번 검사한다. available/denied/missing/error를 반환하며 설정을 변경하거나 다른 날짜/파일의 접근 성공을 보장하지 않는다. 제한 시간 초과는 503, 조회 중 설정 변경은 409. 원격 자격증명을 API로 받지 않는다.

| 위치 | 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- | --- |
| query | `module_id` | string | 예 | 등록된 모듈의 module_id. 이름·별칭은 받지 않음. |

성공: `200` AccessCheck. 오류: `401`, `403`, `422`, `500`, `503`, `404`, `409`.

## `inferPathTemplate` — 선택 경로의 날짜 자리 확인

`POST /api/modules/path-template`

구현: implemented · 단계: P0 · 담당: BE 1 · 화면: SC-01, SC-11 · 요구사항: FR-01

모듈 등록 전에 쓰므로 모듈 쿼리를 받지 않는다. 실제 선택 경로의 target_date 위치마다 {날짜} 후보를 만든다. matched/ambiguous/not_found이며 자동 저장하지 않는다. 모호하면 사용자가 선택한다. 목업/상대/잘못된 달력 날짜·20개 초과 후보를 거부하고 경로가 없거나 접근 불가하면 오류로 알린다.

요청 JSON: `PathTemplateRequest` (아래 DTO 필드표 참조).

성공: `200` PathTemplateResult. 오류: `401`, `403`, `422`, `500`, `409`, `404`, `503`.

## `findPmCandidates` — 등록 전 로그 표본의 PM 이름 후보

`POST /api/modules/pm-candidates`

구현: implemented · 단계: P0 · 담당: BE 1 · 화면: SC-01, SC-11 · 요구사항: FR-01

inferPathTemplate으로 고른 경로 틀과 날짜의 파일을 이름순 최대 20개, 파일마다 앞 200줄까지 읽어 줄 머리의 module 값을 센다. 후보마다 파일명·행 번호 근거를 최대 3개 준다. single/multiple/none을 구분하고 경로 없음·권한 없음·조회 실패는 404/403/503 오류다. 값은 로그 원문 그대로이며 자동 등록하지 않는다. 사용자가 확정한 이름을 설비 식별번호와 함께 PUT /settings로 저장한다. profile_version이 없으면 앱에 포함된 기본 프로파일(명세서의 [시각][모듈] 머리)을 쓴다.

요청 JSON: `PmCandidateRequest` (아래 DTO 필드표 참조).

성공: `200` PmCandidateResult. 오류: `401`, `403`, `422`, `500`, `409`, `404`, `503`.

## `listLogDates` — 로그가 있는 날짜 조회

`GET /api/modules/dates`

구현: implemented · 단계: P0 · 담당: BE 1 · 화면: SC-01 · 요구사항: FR-02

DATA list_dates로 이름만 조회하고 실제 달력 날짜·월을 검사한다. 완료 full 작업 존재 여부만 DB에서 합친다. 실패는 빈 배열로 숨기지 않는다. 세션·경로·PM·월·limit에 묶인 양방향 커서이며 설정/열거 결과 변경·120초 만료/캐시 퇴출은 409 CURSOR_STALE. 잘못된/변조/다른 필터 커서는 400.

| 위치 | 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- | --- |
| query | `module_id` | string | 예 | 등록된 모듈의 module_id. 이름·별칭은 받지 않음. |
| query | `month` | string | 예 | YYYYMM. 실제 월도 검사. |
| query | `limit` | integer | 아니오 | 반환 건수 상한. 기본값: 100 |
| query | `cursor` | string | 아니오 | 같은 경로·필터·limit 전용 불투명 커서. |

성공: `200` DateItemPage. 오류: `401`, `403`, `422`, `500`, `503`, `400`, `409`, `404`.

## `listCatalogFiles` — 날짜별 파일 메타데이터 조회

`GET /api/modules/files`

구현: implemented · 단계: P0 · 담당: BE 1 · 화면: SC-01, SC-02 · 요구사항: FR-02, FR-04

파일 내용 없이 메타데이터만 조회. 프로파일이 있으면 DATA list_files로 종류를 분류한다. 없으면 같은 날짜 경로의 파일을 메타데이터로 열거하고 log_type=null, is_process_file=false로 반환한다. 첫 사용에서 파일 수만으로 SC-02로 진행할 수 있다. 프로파일을 준 경우 draft/validated도 허용하되 작업에는 approved만 허용. total_files는 같은 열거 결과의 전체 건수이며 이후 페이지를 전부 전송하지 않아도 첫 화면 파일 수를 제공한다. DATA list_files는 profile=None도 지원하며 알 수 없는 파일을 보존한다. 같은 세션·경로·PM·날짜·profile_version·limit의 커서만 허용한다. 다음 페이지마다 메타데이터와 프로파일·설정을 재확인하고 변경·만료/캐시 퇴출은 409 CURSOR_STALE. 기본 100/최대 500, 전체 건수는 같은 열거 snapshot에서 계산한다. 분리 작업자는 최대 2개·실행 5초이며 초과/취소는 오류 처리하고 늦은 결과를 캐시에 넣지 않는다. source=alarm이면 선택 모듈의 alarm_root(-234), 없으면 설정 alarm_roots[equipment_id]의 별도 루트를 조회하고 source_root=alarm을 그대로 반환한다. 응답 LogFilePage는 동일하며 source별 파일 수와 커서는 독립적이다. 모듈·설비 어디에도 알람 루트가 없으면 409 ALARM_ROOT_NOT_CONFIGURED, 등록 기준 폴더 없음은 404 ROOT_NOT_FOUND, 접근 거부는 403 ROOT_ACCESS_DENIED, 그날 파일 없음은 200 items=[]/total_files=0이다. 두 출처 커서 혼용은 400 INVALID_CURSOR, 조회 도중 알람 설정 변경/해제는 409 CURSOR_STALE이다. 프로파일 미지정 시 log_type=null 정책을 유지하며 FE가 선택한 Alarm 파일에 log_type=alarm을 명시해 반환 source_root/source_file 그대로 proposeProfile에 전달한다.

| 위치 | 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- | --- |
| query | `module_id` | string | 예 | 등록된 모듈의 module_id. 이름·별칭은 받지 않음. |
| query | `target_date` | string | 예 | 공정 시작 날짜 YYYYMMDD. 유효한 달력 날짜도 BE 검사. |
| query | `profile_version` | string | 아니오 | 선택. 없으면 파일 종류 미분류 메타데이터 목록만 반환. |
| query | `limit` | integer | 아니오 | 반환 건수 상한. 기본값: 100 |
| query | `cursor` | string | 아니오 | 같은 경로·필터·limit 전용 불투명 커서. |
| query | `source` | string | 아니오 | module(기본)은 모듈 루트, alarm은 선택 모듈의 alarm_root(-234), 없으면 그 equipment_id에 등록된 알람 루트. source_root는 각각 원문 PM 이름/alarm이다. 출처별 total_files·커서를 사용하며 두 출처를 합치지 않는다. 기본값: module |

성공: `200` LogFilePage. 오류: `401`, `403`, `422`, `500`, `503`, `400`, `409`, `404`.

## `listProfiles` — 프로파일 목록

`GET /api/profiles`

구현: implemented · 단계: P0 · 담당: BE 1 · 화면: SC-02, SC-11 · 요구사항: FR-04

승인 필터는 JSON status로 읽는다. 저장된 name/version 컬럼을 새로 만들지 않는다.

| 위치 | 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- | --- |
| query | `status` | string | 아니오 |  |
| query | `limit` | integer | 아니오 | 반환 건수 상한. 기본값: 100 |
| query | `cursor` | string | 아니오 | 같은 경로·필터·limit 전용 불투명 커서. |

성공: `200` ProfileSummaryPage. 오류: `401`, `403`, `422`, `500`, `400`, `409`, `404`, `503`.

## `createProfile` — 수동 프로파일 초안 등록

`POST /api/profiles`

구현: implemented · 단계: P0 · 담당: BE 1 · 화면: SC-02a · 요구사항: FR-05

profile.status=draft, source=manual만 허용. 같은 version_id는 409. 승인된 버전을 덮어쓰지 않는다.

요청 JSON: `ProfileCreate` (아래 DTO 필드표 참조).

성공: `201` ProfileRecord. 오류: `401`, `403`, `422`, `500`, `409`, `404`, `503`.

## `proposeProfile` — AI 프로파일 후보 생성

`POST /api/profiles/proposals`

구현: implemented · 단계: P0 · 담당: BE 1 + DATA + AI · 화면: SC-02a · 요구사항: FR-05

사용자 명시 요청. 등록 루트·날짜의 Sequence/Submodule/Alarm 참조 각각 1개 이상 검사. 제한된 DATA sampling→주입형 AI adapter→파일 분류/200행 표본 검증 후 새 draft만 저장. 전체 준비 예산 120초, 초과 504. AI 생성기는 아직 미제공이며 기본 runtime은 503 AI_UNAVAILABLE. 테스트용 provider를 실제 생성 완료 근거로 사용하지 않는다. 재제안은 새 version.

요청 JSON: `ProfileProposalRequest` (아래 DTO 필드표 참조).

성공: `201` ProfileRecord. 오류: `401`, `403`, `422`, `500`, `409`, `503`, `504`, `404`.

## `getProfileProposalProgress` — AI 프로파일 후보 생성 단계 조회

`GET /api/profiles/proposals/progress`

구현: implemented · 단계: P0 · 담당: BE 1 + FE · 화면: SC-02a · 요구사항: FR-05

실제로 완료된 처리 단계의 진행률. LLM 호출 시간의 예상 완료율은 아니다. 조회는 생성 작업을 변경하거나 취소하지 않는다.

| 위치 | 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- | --- |
| query | `progress_id` | string | 예 |  |

성공: `200` ProfileProposalProgress. 오류: `404`.

## `getProfile` — 프로파일 상세

`GET /api/profiles/detail`

구현: implemented · 단계: P0 · 담당: BE 1 · 화면: SC-02a · 요구사항: FR-05

원본 ParsingProfile와 검증·생성 근거 조회. 키·원문 전체 제외.

| 위치 | 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- | --- |
| query | `profile_version` | string | 예 | DATA 문자열 키를 URL 인코딩 쿼리로 전달. /와 :를 경로 조각으로 쓰지 않음. |

성공: `200` ProfileRecord. 오류: `401`, `403`, `422`, `500`, `404`, `409`, `503`.

## `deleteProfile` — 파싱 프로파일 삭제

`DELETE /api/profiles/detail`

구현: implemented · 단계: P0 · 담당: BE 1 · 화면: SC-02a · 요구사항: FR-05

-349: 아무 데도 쓰이지 않는 프로파일 행 하나만 지운다(그 행의 검증·생성 기록 포함). 이 프로파일로 접수한 분석, 이 프로파일로 만든 정상 기준, 모듈의 기본 프로파일 지정, 앱 기본 프로파일의 최신 버전 중 하나라도 있으면 409 PROFILE_IN_USE로 거부하고 error.details에 이유별 field(analysis_job·normal_baseline·modules·builtin)와 건수를 담는다. 다른 행·분석 결과·원본 로그는 바꾸지 않는다.

| 위치 | 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- | --- |
| query | `profile_version` | string | 예 | DATA 문자열 키를 URL 인코딩 쿼리로 전달. /와 :를 경로 조각으로 쓰지 않음. |
| header | `If-Match` | string | 예 | GET 응답 ETag. 누락 428, 변경되었으면 412. DB 컬럼을 추가하지 않고 계산. |

성공: `204` 본문 없음. 오류: `401`, `403`, `422`, `500`, `409`, `412`, `428`, `404`, `503`.

## `replaceProfileDraft` — 프로파일 초안 수정

`PUT /api/profiles/draft`

구현: implemented · 단계: P0 · 담당: BE 1 · 화면: SC-02a · 요구사항: FR-05

approved이면 409. name/version/source 불변, 규칙 변경 시 상태 draft와 기존 validation 무효화를 함께 저장. 클라이언트가 validated/approved로 바꿀 수 없다.

| 위치 | 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- | --- |
| query | `profile_version` | string | 예 | DATA 문자열 키를 URL 인코딩 쿼리로 전달. /와 :를 경로 조각으로 쓰지 않음. |
| header | `If-Match` | string | 예 | GET 응답 ETag. 누락 428, 변경되었으면 412. DB 컬럼을 추가하지 않고 계산. |

요청 JSON: `ProfileDraftWrite` (아래 DTO 필드표 참조).

성공: `200` ProfileRecord. 오류: `401`, `403`, `422`, `500`, `409`, `412`, `428`, `404`, `503`.

## `validateProfile` — 종류별 샘플 검증

`POST /api/profiles/validate`

구현: implemented · 단계: P0 · 담당: BE 1 + DATA · 화면: SC-02, SC-02a · 요구사항: FR-04, FR-05

DATA check_profile(max_lines=200). 실패 0건과 파일 미열람 구분. approved는 검증 리포트를 반환만 하고 저장값은 동결. draft/validated는 해당 규칙 버전의 최신 리포트 기록. can_proceed만으로 사용자 승인을 대신하지 않음.

| 위치 | 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- | --- |
| query | `profile_version` | string | 예 | DATA 문자열 키를 URL 인코딩 쿼리로 전달. /와 :를 경로 조각으로 쓰지 않음. |
| header | `If-Match` | string | 예 | GET 응답 ETag. 누락 428, 변경되었으면 412. DB 컬럼을 추가하지 않고 계산. |

요청 JSON: `ProfileValidationRequest` (아래 DTO 필드표 참조).

성공: `200` ProfileValidation. 오류: `401`, `403`, `422`, `500`, `409`, `412`, `428`, `503`, `404`.

## `approveProfile` — 검증한 프로파일 승인

`POST /api/profiles/approve`

구현: implemented · 단계: P0 · 담당: BE 1 · 화면: SC-02a · 요구사항: FR-05

현재 draft 규칙과 일치하는 최신 검증이 can_proceed=true여야 한다. 경고 수락 포함 확인, validated→approved. 이미 approved인 동일 버전은 200으로 반환. 이후 수정은 새 버전.

| 위치 | 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- | --- |
| query | `profile_version` | string | 예 | DATA 문자열 키를 URL 인코딩 쿼리로 전달. /와 :를 경로 조각으로 쓰지 않음. |
| header | `If-Match` | string | 예 | GET 응답 ETag. 누락 428, 변경되었으면 412. DB 컬럼을 추가하지 않고 계산. |

성공: `200` ProfileRecord. 오류: `401`, `403`, `422`, `500`, `409`, `412`, `428`, `404`, `503`.

## `listJobs` — 이 PC의 분석 이력

`GET /api/jobs`

구현: implemented · 단계: P0 · 담당: BE 1 · 화면: SC-00 · 요구사항: FR-20

기본 mode=full. process_index는 mode를 지정해야 표시. created_at,job_id 내림차순. 기간은 target_date 기준. 5000건·2초 조회 예산과 120초 세션 커서. 목록 변경은 CURSOR_STALE이며 날짜·PM·상태 필터로 범위를 좁힌다.

| 위치 | 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- | --- |
| query | `module_id` | string | 아니오 | 모듈 내부 ID로 거른다. |
| query | `date_from` | string | 아니오 | 공정 시작 날짜 YYYYMMDD. 유효한 달력 날짜도 BE 검사. |
| query | `date_to` | string | 아니오 | 공정 시작 날짜 YYYYMMDD. 유효한 달력 날짜도 BE 검사. |
| query | `status` | string | 아니오 |  |
| query | `mode` | string | 아니오 |  기본값: full |
| query | `limit` | integer | 아니오 | 반환 건수 상한. 기본값: 100 |
| query | `cursor` | string | 아니오 | 같은 경로·필터·limit 전용 불투명 커서. |

성공: `200` JobListPage. 오류: `401`, `403`, `422`, `500`, `400`, `409`, `503`.

## `createJob` — 새 분석/공정 색인 작업 접수

`POST /api/jobs`

구현: implemented · 단계: P0 · 담당: BE 1 + DATA + BE 2 · 화면: SC-01, SC-03b, SC-04 · 요구사항: FR-02, FR-06, FR-19

approved 프로파일·PM·정상 기준 범위·접근 확인 후 새 job_id 생성. mode별 독립 작업. 이전 실행 복사·동일 작업 재읽기·AI 자동 호출 없음. 정상 기준이 불일치하면 조용히 생략하지 않고 409. 다른 작업이 진행 중이어도 queued로 접수하고 한 번에 하나씩 접수 순서대로 실행한다(-295, 대기 stage waiting_turn). 같은 모듈·날짜·모드의 활성 작업은 409 JOB_IN_PROGRESS, 활성 작업 10개면 503 BUSY. 실행기(-84) 미주입 시 queued/awaiting_executor로 대기하고 자동 완료하지 않는다.

요청 JSON: `JobCreate` (아래 DTO 필드표 참조).

성공: `202` JobProgress. 오류: `401`, `403`, `422`, `500`, `409`, `503`, `404`.

요청 예시:

```json
{
  "module_id": "mod-demo-1",
  "target_date": "20261014",
  "profile_version": "dummy-etch-v4",
  "mode": "full",
  "baselines": [],
  "allow_alarm_unavailable": true
}
```

## `getJob` — 작업 진행 상태 (가벼운 폴링)

`GET /api/jobs/{job_id}`

구현: implemented · 단계: P0 · 담당: BE 1 · 화면: SC-00, SC-01, SC-04, SC-05, SC-08 · 요구사항: FR-02, FR-10, FR-11, FR-19, FR-20

analysis_job와 log_file 메타데이터만 조회. parsed_event 집계·파일 재읽기·AI 호출 없음. 최소 1초 간격, terminal에서 폴링 종료. 무거운 결과는 /summary를 화면 진입 때 조회.

| 위치 | 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- | --- |
| path | `job_id` | string | 예 | 서버 발급 ID 또는 등록한 PM. URL 인코딩. |

성공: `200` JobProgress. 오류: `401`, `403`, `422`, `500`, `404`, `409`, `503`.

## `deleteJob` — 분석 이력 삭제

`DELETE /api/jobs/{job_id}`

구현: implemented · 단계: P0 · 담당: BE 1 · 화면: SC-00, SC-11 · 요구사항: FR-20

terminal 작업만 허용. 학습·설정·진행 중 AI 참조가 있으면 409. FK·JSON 참조 확인 후 전체 트랜잭션 삭제. 원본 파일은 삭제하지 않는다. CSV 내보내기·실행기/AI 정리 중 요청·다른 결과의 JSON 인용도 RESOURCE_IN_USE로 보존한다. -372: 다른 이유를 먼저 보고, 정상 기준 학습 표본만 남으면 409 RESOURCE_IN_USE(details[0].reason=baseline_sample, 이어서 field=baseline인 항목마다 reason에 기준 JSON {baseline_id,module_id,recipe,process_type,version}). detach_baselines=true면 기준은 남기고 이 작업의 학습 표본 행만 같은 트랜잭션에서 끊은 뒤 삭제한다. 자동 보관 정리는 끊지 않는다.

| 위치 | 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- | --- |
| path | `job_id` | string | 예 | 서버 발급 ID 또는 등록한 PM. URL 인코딩. |
| query | `detach_baselines` | boolean | 아니오 | -372: 정상 기준 학습 표본이어도 경고 확인 뒤 삭제. 기준 값은 유지하고 이 작업의 표본 행·원문 근거만 없어진다. 기본값: False |

성공: `204` 본문 없음. 오류: `401`, `403`, `422`, `500`, `409`, `404`, `503`.

## `cancelJob` — 분석 취소 요청

`POST /api/jobs/{job_id}/cancel`

구현: implemented · 단계: P0 · 담당: BE 1 · 화면: SC-04 · 요구사항: FR-19

안전한 배치 경계에서 종료 후 cancelled·finished_at 저장. 응답 status가 아직 실행 중이면 1초 폴링. terminal이면 200으로 현 상태 반환. 취소 요청으로 완료 결과를 되돌리지 않음.

| 위치 | 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- | --- |
| path | `job_id` | string | 예 | 서버 발급 ID 또는 등록한 PM. URL 인코딩. |

성공: `202` JobProgress, `200` JobProgress. 오류: `401`, `403`, `422`, `500`, `404`, `409`, `503`.

## `listJobFiles` — 파일 처리 상태·통계

`GET /api/jobs/{job_id}/files`

구현: implemented · 단계: P0 · 담당: BE 1 · 화면: SC-04 · 요구사항: FR-06, FR-19

DATA stats 이름 유지. read_offset/line_count는 보존값이고 재개 커서가 아님. 루트 열거 실패는 Job.issues도 확인.

| 위치 | 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- | --- |
| path | `job_id` | string | 예 | 서버 발급 ID 또는 등록한 PM. URL 인코딩. |
| query | `limit` | integer | 아니오 | 반환 건수 상한. 기본값: 100 |
| query | `cursor` | string | 아니오 | 같은 경로·필터·limit 전용 불투명 커서. |

성공: `200` JobFilePage. 오류: `401`, `403`, `422`, `500`, `400`, `409`, `404`, `503`.

## `listExecutions` — 공정·웨이퍼 실행 목록

`GET /api/jobs/{job_id}/executions`

구현: implemented · 단계: P0 · 담당: BE 1 + BE 2 · 화면: SC-03a, SC-05 · 요구사항: FR-09, FR-10, FR-14

wafer_run_id로 확인된 PROC/POST만 묶음. 미확인 웨이퍼와 부모를 추정 생성하지 않음. 자식은 parent_execution_id 필터. 기본 process만 반환.

| 위치 | 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- | --- |
| path | `job_id` | string | 예 | 서버 발급 ID 또는 등록한 PM. URL 인코딩. |
| query | `execution_type` | string | 아니오 |  기본값: process |
| query | `parent_execution_id` | string | 아니오 | DB 참조 키 문자열을 그대로 사용. DATA 키와 BE 발급 ID를 구분. |
| query | `wafer_run_id` | string | 아니오 | DB 참조 키 문자열을 그대로 사용. DATA 키와 BE 발급 ID를 구분. |
| query | `recipe` | string | 아니오 |  |
| query | `process_type` | string | 아니오 |  |
| query | `pairing_status` | string | 아니오 |  |
| query | `limit` | integer | 아니오 | 반환 건수 상한. 기본값: 100 |
| query | `cursor` | string | 아니오 | 같은 경로·필터·limit 전용 불투명 커서. |

성공: `200` ExecutionPage. 오류: `401`, `403`, `422`, `500`, `400`, `409`, `404`, `503`.

## `getExecution` — 실행 상세

`GET /api/jobs/{job_id}/executions/{execution_id}`

구현: implemented · 단계: P0 · 담당: BE 1 + BE 2 · 화면: SC-07 · 요구사항: FR-09, FR-10

원문 속성과 시간은 조인/계산. children 전체를 무제한 중첩하지 않고 목록 API에서 조회. 원문 누락과 충돌은 attributes.state로 구분.

| 위치 | 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- | --- |
| path | `execution_id` | string | 예 | 서버 발급 ID 또는 등록한 PM. URL 인코딩. |
| path | `job_id` | string | 예 | 서버 발급 ID 또는 등록한 PM. URL 인코딩. |

성공: `200` Execution. 오류: `401`, `403`, `422`, `500`, `404`, `503`.

## `getTimeline` — 공정 하나의 통합 타임라인

`GET /api/jobs/{job_id}/timeline`

구현: implemented · 단계: P0 · 담당: BE 1 + BE 2 · 화면: SC-06 · 요구사항: FR-07, FR-08

JSON 또는 Accept:text/csv. 같은 공정/필터/정확한 키 정렬을 사용한다. CSV는 terminal만, cursor/anchor/limit 없이 최대 100000행. 전송 전 키 검사로 초과 413이며 삭제 lease·짧은 read 배치로 스트림한다.

| 위치 | 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- | --- |
| path | `job_id` | string | 예 | 서버 발급 ID 또는 등록한 PM. URL 인코딩. |
| query | `execution_id` | string | 예 | process 실행 하나. 해당 공정의 자손·BE 확인 공유 근거 포함. |
| query | `log_type` | string | 아니오 |  |
| query | `submodule` | string | 아니오 |  |
| query | `level` | Level | 아니오 |  |
| query | `event_type` | EventType | 아니오 |  |
| query | `start` | string | 아니오 | 포함 경계 |
| query | `end` | string | 아니오 | 미포함 경계 |
| query | `near_errors` | boolean | 아니오 | 통합 순서에서 오류/알람 앞뒤 15개 이벤트 합집합. 기본값: False |
| query | `anchor_event_id` | string | 아니오 | 커서와 함께 사용 불가. 해당 이벤트를 포함한 페이지로 이동. |
| query | `limit` | integer | 아니오 | 반환 건수 상한. 기본값: 100 |
| query | `cursor` | string | 아니오 | 같은 경로·필터·limit 전용 불투명 커서. |

성공: `200` Timeline. 오류: `401`, `403`, `422`, `500`, `400`, `409`, `413`, `404`, `503`, `406`.

## `getTimelineOverview` — 미니맵 데이터

`GET /api/jobs/{job_id}/timeline/overview`

구현: implemented · 단계: P0 · 담당: BE 1 + BE 2 · 화면: SC-06 · 요구사항: FR-08

같은 타임라인 필터의 최대 120개 등폭 반열린 구간. 시각 미상 수·관측 품질·잠정 여부를 분리한다. terminal 결과만 제한 LRU에 캐시한다.

| 위치 | 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- | --- |
| path | `job_id` | string | 예 | 서버 발급 ID 또는 등록한 PM. URL 인코딩. |
| query | `execution_id` | string | 예 | process 실행 하나. 해당 공정의 자손·BE 확인 공유 근거 포함. |
| query | `log_type` | string | 아니오 |  |
| query | `submodule` | string | 아니오 |  |
| query | `level` | Level | 아니오 |  |
| query | `event_type` | EventType | 아니오 |  |
| query | `start` | string | 아니오 | 포함 경계 |
| query | `end` | string | 아니오 | 미포함 경계 |
| query | `near_errors` | boolean | 아니오 | 통합 순서에서 오류/알람 앞뒤 15개 이벤트 합집합. 기본값: False |

성공: `200` TimelineOverview. 오류: `401`, `403`, `422`, `500`, `409`, `404`, `503`, `406`.

## `getEvent` — 이벤트와 연결 관계

`GET /api/jobs/{job_id}/event`

구현: implemented · 단계: P0 · 담당: BE 1 · 화면: SC-06, SC-07 · 요구사항: FR-07, FR-08

event_id에 /와 :가 있어 경로 조각 대신 URL 인코딩 쿼리로 받는다. DATA DTO에 BE 필드를 넣지 않고 record.event에 원형 재구성.

| 위치 | 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- | --- |
| path | `job_id` | string | 예 | 서버 발급 ID 또는 등록한 PM. URL 인코딩. |
| query | `event_id` | string | 예 | DB 참조 키 문자열을 그대로 사용. DATA 키와 BE 발급 ID를 구분. |

성공: `200` EventDetail. 오류: `401`, `403`, `422`, `500`, `404`, `503`.

## `getSource` — 근거 원문 앞뒤 조회

`GET /api/jobs/{job_id}/source`

구현: implemented · 단계: P0 · 담당: BE 1 · 화면: SC-06, SC-07 · 요구사항: FR-08

등록한 루트+저장 상대 경로+byte_offset로만 연다. before/after 최대 15. 저장 시점 size_bytes 밖은 읽지 않아 미완성 줄을 나중 내용으로 바꾸지 않는다. 파일 없음 410, 감소/동일 크기 mtime 변경 409, 권한 없음 403. 앞뒤 문맥은 최대 1MiB 안의 완전한 행만 반환하고 생략 방향을 알린다. 대상 행이 64KiB를 초과하면 413. 파일 앞부분 전체를 읽어 앞 15행을 찾지 않는다. 64KiB는 개행을 포함한 물리 행의 바이트 수다. 커서 없이 최초 앞뒤 문맥을 조회하며 before_cursor/after_cursor로 각각15줄씩 이어 읽는다. cursor는 before/after와 함께 보낼 수 없다. 커서는 세션·작업·원래 이벤트·파일 snapshot에 묶이며10분 만료다. 잘못된 커서400, 만료/snapshot 불일치409. 처음/저장 EOF의 커서는 null이며 truncated 플래그는 계속 바이트 생략만 뜻한다.

| 위치 | 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- | --- |
| path | `job_id` | string | 예 | 서버 발급 ID 또는 등록한 PM. URL 인코딩. |
| query | `event_id` | string | 예 | DB 참조 키 문자열을 그대로 사용. DATA 키와 BE 발급 ID를 구분. |
| query | `before` | integer | 아니오 |  기본값: 15 |
| query | `after` | integer | 아니오 |  기본값: 15 |
| query | `cursor` | string / null | 아니오 | 반환된 before_cursor 또는 after_cursor. 방향과 위치는 서버가 검증한다. 기본값: None |

성공: `200` SourceExcerpt. 오류: `401`, `403`, `422`, `500`, `409`, `410`, `404`, `413`, `503`, `400`.

## `listIncidents` — 탐지 후보 목록

`GET /api/jobs/{job_id}/incidents`

구현: implemented · 단계: P0 · 담당: BE 1 + BE 2 · 화면: SC-07, SC-08 · 요구사항: FR-11

AI 미요청이면 classification=null. 후보는 그대로 표시하며 빈 최종 분류를 정상으로 해석하지 않음. latest completed 검증 성공 selection 응답만 최종 분류에 사용. 관측 품질 coverage를 함께 반환한다. 근거 최초 시각·incident_id 순서, 시각 없는 후보는 마지막. 분류/후보 변경 시 cursor는 409로 만료한다.

| 위치 | 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- | --- |
| path | `job_id` | string | 예 | 서버가 발급한 분석 작업 ID. URL 인코딩. |
| query | `execution_id` | string / null | 아니오 | 공정 실행 ID면 해당 공정과 하위 Step·Function·Subfunction에 연결된 사건을 함께 조회한다. 그 밖의 실행 ID는 해당 실행의 사건만 조회한다. |
| query | `candidate_type` | string / null | 아니오 | 코드가 생성한 후보 종류로 거른다. 생략하면 모든 종류를 조회한다. |
| query | `classification` | string / null | 아니오 | 검증된 AI 분류로 거른다. unclassified는 아직 AI 분류가 없는 후보이며 응답의 classification=null에 해당한다. 생략하면 모든 분류를 조회한다. |
| query | `search` | string / null | 아니오 | 최대 200자. 양끝 공백을 제거하고 화면 메시지와 한글 후보 분류명을 대소문자 구분 없이 검색한다. 내부 영문 종류 접두어는 제외하며 페이지 구분 전에 전체 후보에 적용한다. |
| query | `start` | string / null | 아니오 | 후보 최초 근거 시각의 시작 경계(포함). end와 함께 보내고 실제 존재하는 로컬 로그 시각이며 start < end여야 한다. 목록에만 적용하고 histogram 집계 범위는 유지한다. |
| query | `end` | string / null | 아니오 | 후보 최초 근거 시각의 끝 경계(제외). start와 함께 보내야 한다. 시각 미상 후보는 시간 구간 선택 시 제외한다. |
| query | `limit` | integer | 아니오 | 한 페이지의 반환 건수 상한. 기본 100, 최소 1, 최대 500. 전체 집계에는 영향을 주지 않는다. 기본값: 100 |
| query | `cursor` | string / null | 아니오 | 같은 경로·필터·limit 전용 불투명 커서. 검색·분류·시간 구간 변경 시 이전 커서를 재사용할 수 없다. |

성공: `200` IncidentSummaryPage. 오류: `401`, `403`, `422`, `500`, `400`, `409`, `404`, `503`.

## `getIncident` — 후보와 근거 상세

`GET /api/jobs/{job_id}/incidents/{incident_id}`

구현: implemented · 단계: P0 · 담당: BE 1 + BE 2 · 화면: SC-07, SC-08 · 요구사항: FR-11, FR-12

같은 작업의 실제 근거 최소 1개. 정상 비교의 다른 작업 인용은 baseline→포함 표본 경로로 별도 검증.

| 위치 | 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- | --- |
| path | `incident_id` | string | 예 | 서버 발급 ID 또는 등록한 PM. URL 인코딩. |
| path | `job_id` | string | 예 | 서버 발급 ID 또는 등록한 PM. URL 인코딩. |

성공: `200` IncidentDetail. 오류: `401`, `403`, `422`, `500`, `404`, `503`.

## `appendFeedback` — 사용자 판단 추가

`POST /api/jobs/{job_id}/incidents/{incident_id}/feedback`

구현: implemented · 단계: P1 · 담당: BE 1 · 화면: SC-07 · 요구사항: FR-13

종료된 completed/failed/cancelled 작업의 feedback_json에 서버 UTC 시각으로 append. AI 원본·코드 근거는 보존. 연속 동일 정규화 요청은 기존 기록/Location 반환. 분류 수정은 같은 사건의 검증 완료 selection 계열 AI 참조가 필수이며 before/after는 서버가 계산한다.

| 위치 | 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- | --- |
| path | `incident_id` | string | 예 | 서버 발급 ID 또는 등록한 PM. URL 인코딩. |
| path | `job_id` | string | 예 | 서버 발급 ID 또는 등록한 PM. URL 인코딩. |

요청 JSON: `FeedbackRequest` (아래 DTO 필드표 참조).

성공: `201` Feedback. 오류: `401`, `403`, `422`, `500`, `409`, `404`, `503`.

## `listAnalyses` — AI 요청 이력

`GET /api/jobs/{job_id}/incidents/{incident_id}/analyses`

구현: implemented · 단계: P0 · 담당: BE 1 · 화면: SC-07, SC-08 · 요구사항: FR-12

requested_at,analysis_id 내림차순. 요청 전은 빈 배열. 최신 실패로 과거 검증 성공을 지우지 않음. 상태·새 요청 변경 시 cursor는 409로 만료한다. 최대 5000개 이력을 2초/1MiB 예산에서 조회한다.

| 위치 | 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- | --- |
| path | `incident_id` | string | 예 | 서버 발급 ID 또는 등록한 PM. URL 인코딩. |
| path | `job_id` | string | 예 | 서버 발급 ID 또는 등록한 PM. URL 인코딩. |
| query | `limit` | integer | 아니오 | 반환 건수 상한. 기본값: 100 |
| query | `cursor` | string | 아니오 | 같은 경로·필터·limit 전용 불투명 커서. |

성공: `200` AnalysisSummaryPage. 오류: `401`, `403`, `422`, `500`, `400`, `409`, `404`, `503`.

## `createAnalysis` — 사용자 요청형 AI 해석 접수

`POST /api/jobs/{job_id}/incidents/{incident_id}/analyses`

구현: implemented · 단계: P0 · 담당: BE 1 + AI · 화면: SC-07, SC-08 · 요구사항: FR-12

terminal full 결과와 실제 사건 근거가 필요. AI 비활성 409. 같은 사건·purpose 실행 중 요청은 새 행을 만들지 않고 409+기존 analysis_id. 재요약은 새 ID. 입력+예약 출력 <=30000 토큰 검사. 모델·프롬프트는 서버 설정, 키는 API에 노출하지 않음. 기본 provider는 없으므로 503이며 자동 AI 호출은 없다. 접수 전 prepare 장애는 503/504, 202 이후 실패는 요청 상태 failed로 조회한다. 토큰/근거 한도는 413이다.

| 위치 | 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- | --- |
| path | `incident_id` | string | 예 | 서버 발급 ID 또는 등록한 PM. URL 인코딩. |
| path | `job_id` | string | 예 | 서버 발급 ID 또는 등록한 PM. URL 인코딩. |

요청 JSON: `AnalysisCreate` (아래 DTO 필드표 참조).

성공: `202` Analysis. 오류: `401`, `403`, `422`, `500`, `409`, `413`, `503`, `404`, `504`.

## `getAnalysis` — AI 요청 상태·검증된 응답

`GET /api/jobs/{job_id}/analyses/{analysis_id}`

구현: implemented · 단계: P0 · 담당: BE 1 · 화면: SC-07, SC-08 · 요구사항: FR-12

running을 완료로 표시하지 않음. failed 진단용 원본 응답은 API response=null. completed라도 purpose=explanation이면 분류 완료를 뜻하지 않음.

| 위치 | 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- | --- |
| path | `analysis_id` | string | 예 | 서버 발급 ID 또는 등록한 PM. URL 인코딩. |
| path | `job_id` | string | 예 | 서버 발급 ID 또는 등록한 PM. URL 인코딩. |

성공: `200` Analysis. 오류: `401`, `403`, `422`, `500`, `404`, `503`.

## `cancelAnalysis` — AI 요청 취소

`POST /api/jobs/{job_id}/analyses/{analysis_id}/cancel`

구현: implemented · 단계: P0 · 담당: BE 1 · 화면: SC-07 · 요구사항: FR-12

협조 취소. terminal은 현 상태 200. queued/running이면 접수 202, 종료 때 cancelled. 완료 작업의 코드 결과는 바꾸지 않음.

| 위치 | 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- | --- |
| path | `analysis_id` | string | 예 | 서버 발급 ID 또는 등록한 PM. URL 인코딩. |
| path | `job_id` | string | 예 | 서버 발급 ID 또는 등록한 PM. URL 인코딩. |

성공: `202` Analysis, `200` Analysis. 오류: `401`, `403`, `422`, `500`, `404`, `503`.

## `listBaselines` — 호환 정상 기준 목록

`GET /api/normal-baselines`

구현: implemented · 단계: P0 · 담당: BE 1 · 화면: SC-03, SC-09, SC-11 · 요구사항: FR-14, FR-15

같은 PM·recipe·process_type·profile_version으로 조회. 다른 버전 프로파일 기준 자동 적용 금지.

| 위치 | 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- | --- |
| query | `module_id` | string / null | 아니오 |  |
| query | `recipe` | string / null | 아니오 |  |
| query | `process_type` | string / null | 아니오 |  |
| query | `profile_version` | string / null | 아니오 |  |
| query | `limit` | integer | 아니오 |  기본값: 100 |
| query | `cursor` | string / null | 아니오 |  |

성공: `200` BaselineSummaryPage. 오류: `401`, `403`, `422`, `500`, `400`, `409`, `503`.

## `createBaseline` — 정상 기준 새 버전 저장

`POST /api/normal-baselines`

구현: implemented · 단계: P0 · 담당: BE 1 + BE 2 · 화면: SC-03a · 요구사항: FR-14

표본·범위 다시 검증 후 통계와 baseline_execution 원자 저장. 클라이언트 계산 통계는 받지 않음. version은 PM·recipe·process_type 범위에서 서버가 배정. 기존 버전 수정 API 없음.

요청 JSON: `BaselineCreate` (아래 DTO 필드표 참조).

성공: `201` Baseline. 오류: `401`, `403`, `422`, `500`, `404`, `409`, `503`.

## `previewBaseline` — 정상 범위 미리 계산

`POST /api/normal-baselines/preview`

구현: implemented · 단계: P0 · 담당: BE 1 + BE 2 · 화면: SC-03a · 요구사항: FR-14

completed 작업의 process 표본만 받음. 포함 표본 최소 1개·항목별 유효값 검사. 단위 충돌·범위 오류는 422, 범위 불일치는 409. 저장하지 않음.

요청 JSON: `BaselineCreate` (아래 DTO 필드표 참조).

성공: `200` BaselinePreview. 오류: `401`, `403`, `422`, `500`, `404`, `409`, `503`.

## `getBaseline` — 정상 기준과 표본 조회

`GET /api/normal-baselines/{baseline_id}`

구현: implemented · 단계: P0 · 담당: BE 1 · 화면: SC-03a, SC-09 · 요구사항: FR-14, FR-15

불변 기준·포함/제외 이유·항목별 실제 sample_refs 조회.

| 위치 | 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- | --- |
| path | `baseline_id` | string | 예 |  |

성공: `200` Baseline. 오류: `401`, `403`, `422`, `500`, `404`, `503`.

## `deleteBaseline` — 정상 기준 삭제

`DELETE /api/normal-baselines/{baseline_id}`

구현: implemented · 단계: P0 · 담당: BE 2 · 화면: SC-03a · 요구사항: FR-14

-471: 아무 분석도 고르지 않은 정상 기준 하나와 그 학습 표본 행(baseline_execution)만 지운다. 학습에 쓴 분석·원본 로그는 그대로 둔다. 이 기준을 고른 분석(config.baselines, 이미 비교한 실행과 그 AI 요청 포함)이나 모듈의 기본 정상 기준 지정이 있으면 409 BASELINE_IN_USE로 거부하고 error.details에 이유별 field(analysis_job·modules)와 건수를 담는다. 없는 기준은 404. 기존 기준을 고치거나 버전을 다시 매기지 않는다.

| 위치 | 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- | --- |
| path | `baseline_id` | string | 예 |  |

성공: `204` 본문 없음. 오류: `401`, `403`, `422`, `500`, `404`, `409`, `503`.

## `compareBaseline` — 정상 기준 대비 히트맵

`POST /api/normal-baselines/{baseline_id}/compare`

구현: implemented · 단계: P1 · 담당: BE 1 + BE 2 · 화면: SC-09 · 요구사항: FR-16

최대 200개 완료 process 참조. 호환성 일괄 검증. σ=0·미대응·단위 불일치는 null+reason. 나누기 0을 0%로 만들지 않음.

| 위치 | 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- | --- |
| path | `baseline_id` | string | 예 | 서버 발급 ID 또는 등록한 PM. URL 인코딩. |

요청 JSON: `BaselineCompareRequest` (아래 DTO 필드표 참조).

성공: `200` BaselineComparison. 오류: `401`, `403`, `422`, `500`, `409`, `404`, `503`.

## `compareModules` — 같은 레시피의 공정군 비교

`POST /api/comparisons/modules`

구현: implemented · 단계: P1 · 담당: BE 1 + BE 2 · 화면: SC-10 · 요구사항: FR-17

2~6개 그룹, 그룹마다 사용자가 고른 공정 1~500개(여러 작업·날짜 가능, -279). 하루 전체는 FE 기본 선택값이며 별도 요청 형태는 없다. 비교는 고른 공정 중 Run–End 짝·SUCCESS 공정의 Step 수행 시간 평균이고 모든 그룹이 같은 레시피·공정 종류·프로파일이어야 한다. 웨이퍼 1:1 매칭·파라미터·패치 비교 아님. 표준편차·기준 0과 결측 처리 API_SPEC 참조.

요청 JSON: `ModuleComparisonRequest` (아래 DTO 필드표 참조).

성공: `200` ModuleComparison. 오류: `401`, `403`, `422`, `500`, `409`, `404`, `503`.

## `getJobSummary` — 완료/실패/취소 결과 요약

`GET /api/jobs/{job_id}/summary`

구현: implemented · 단계: P0 · 담당: BE 1 · 화면: SC-00, SC-01, SC-04, SC-05, SC-08 · 요구사항: FR-02, FR-10, FR-11, FR-19, FR-20

terminal 작업의 파일 품질·레시피·실행/사건 수·1분 알람 집계. 진행 중이면 409. 화면 진입 때 조회하고 1초 폴링에 사용하지 않는다. 동결된 코드 결과 집계는 작업별 제한된 메모리 캐시로 재사용 가능. AI/피드백 후속 기록과 분리한다.

| 위치 | 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- | --- |
| path | `job_id` | string | 예 | 서버 발급 ID 또는 등록한 PM. URL 인코딩. |

성공: `200` JobSummary. 오류: `401`, `403`, `422`, `500`, `404`, `409`, `503`.

## `discoverModules` — 등록 전 로그 루트에서 모듈 후보 탐색

`POST /api/modules/discover`

구현: implemented · 단계: P0 · 담당: BE 1 · 화면: SC-01, SC-11 · 요구사항: FR-01

selected_path 하나로 DATA discover_modules 결과를 필드·값 그대로 반환한다. target_date를 생략하면 최신 날짜 폴더 recent개(기본 30)를 훑는다. 날짜 폴더를 직접 고르면 그 날짜만 본다. 후보는 폴더 이름과 로그 속 PM 이름·파일/행 근거를 구분하며 자동 등록하지 않는다. 별도 프로세스·30초(-563: 느린 사내 공유 폴더에서 5초를 넘음, Electron은 35초)·8MiB 제한이며 경로 없음 404, 권한 없음 403, 그 밖 작업 실패 503이다. 후보 없음도 200과 no_dates/no_modules/date_missing state로 반환한다. -254 FE 탐색/다중 등록은 dev 병합됐으며 기존 inferPathTemplate/findPmCandidates는 호환·수동 입력 경로를 위해 유지한다. 삭제는 별도 호출자 점검 후 진행한다.

요청 JSON: `ModuleDiscoveryRequest` (아래 DTO 필드표 참조).

성공: `200` ModuleDiscoveryResult. 오류: `401`, `403`, `422`, `500`, `404`, `503`.

요청 예시:

```json
{
  "selected_path": "D:\\SHERLOG_DEMO\\EQLog"
}
```

## `createErrorDictionary` — 에러 사전 버전 등록

`POST /api/error-dictionaries`

구현: implemented · 단계: P1 · 담당: BE 1 이어진 · 화면: 공통 · 요구사항: 실행 기반

DATA ErrorDictionary 형식을 엄격히 검증한다. name-vN 식별자를 유지하며 같은 버전 중복은 409다. 등록한 JSON은 불변이며 기존 분석·AI 결과를 수정하지 않는다. draft/validated/approved는 명시적으로 가져온 상태이며 자동 검증·승인을 뜻하지 않는다. 목록은 status/limit에 바인딩된 120초 snapshot 커서를 사용하며 변경·만료는 409, 잘못된 커서는 400이다.

요청 JSON: `ErrorDictionaryWrite` (아래 DTO 필드표 참조).

성공: `201` ErrorDictionaryRecord. 오류: `401`, `403`, `422`, `500`, `503`, `409`.

요청 예시:

```json
{
  "dictionary": {
    "name": "dummy-errors",
    "version": 1,
    "status": "draft",
    "categories": [
      {
        "id": "timeout",
        "name": "시간 초과",
        "description": "대기·시간 초과를 알리는 문장"
      },
      {
        "id": "interlock",
        "name": "인터락",
        "description": "인터락이 걸렸다는 문장"
      },
      {
        "id": "sensor",
        "name": "센서",
        "description": "센서 값을 읽지 못했다는 문장"
      },
      {
        "id": "motion",
        "name": "구동·위치",
        "description": "구동·위치 오류 문장"
      },
      {
        "id": "vacuum",
        "name": "진공",
        "description": "진공 오류 문장"
      },
      {
        "id": "temperature",
        "name": "온도",
        "description": "온도가 범위를 벗어났다는 문장"
      },
      {
        "id": "wafer",
        "name": "웨이퍼 감지",
        "description": "웨이퍼 감지 오류 문장"
      },
      {
        "id": "safety",
        "name": "안전",
        "description": "도어 열림·비상 정지 문장"
      },
      {
        "id": "warning",
        "name": "경고",
        "description": "경고 알람"
      },
      {
        "id": "operator_prompt",
        "name": "작업자 확인",
        "description": "작업자에게 확인을 묻는 알람"
      }
    ],
    "patterns": [
      {
        "id": "wait_seconds_error",
        "category": "timeout",
        "kind": "error",
        "template": "WaitSeconds Error"
      },
      {
        "id": "timeout_error",
        "category": "timeout",
        "kind": "error",
        "template": "Timeout Error"
      },
      {
        "id": "timeout_occurred",
        "category": "timeout",
        "kind": "error",
        "template": "Timeout occurred (<*>ms) - <*>"
      },
      {
        "id": "interlock_error",
        "category": "interlock",
        "kind": "error",
        "template": "Interlock Error"
      },
      {
        "id": "sensor_read_error",
        "category": "sensor",
        "kind": "error",
        "template": "Sensor Read Error"
      },
      {
        "id": "motion_error",
        "category": "motion",
        "kind": "error",
        "template": "Motion Error"
      },
      {
        "id": "robot_position_error",
        "category": "motion",
        "kind": "error",
        "template": "Robot Position Error"
      },
      {
        "id": "vacuum_error",
        "category": "vacuum",
        "kind": "error",
        "template": "Vacuum Error"
      },
      {
        "id": "temperature_out_of_range",
        "category": "temperature",
        "kind": "error",
        "template": "Temperature Out of Range"
      },
      {
        "id": "wafer_not_detected",
        "category": "wafer",
        "kind": "error",
        "template": "Wafer Not Detected"
      },
      {
        "id": "door_open",
        "category": "safety",
        "kind": "error",
        "template": "Alarm <*> : Door Open"
      },
      {
        "id": "emo_pressed",
        "category": "safety",
        "kind": "error",
        "template": "Alarm <*> : EMO Pressed"
      },
      {
        "id": "submodule_warning",
        "category": "warning",
        "kind": "alarm",
        "alarm_id": "0160722"
      },
      {
        "id": "leak_rate_warning",
        "category": "warning",
        "kind": "alarm",
        "alarm_id": "0164034"
      },
      {
        "id": "rf_hardware_interlock",
        "category": "interlock",
        "kind": "alarm",
        "alarm_id": "0160697"
      },
      {
        "id": "dechuck_confirm",
        "category": "operator_prompt",
        "kind": "alarm",
        "alarm_id": "0161113"
      }
    ]
  }
}
```

## `listErrorDictionaries` — 에러 사전 목록 조회

`GET /api/error-dictionaries`

구현: implemented · 단계: P1 · 담당: BE 1 이어진 · 화면: 공통 · 요구사항: 실행 기반

DATA ErrorDictionary 형식을 엄격히 검증한다. name-vN 식별자를 유지하며 같은 버전 중복은 409다. 등록한 JSON은 불변이며 기존 분석·AI 결과를 수정하지 않는다. draft/validated/approved는 명시적으로 가져온 상태이며 자동 검증·승인을 뜻하지 않는다. 목록은 status/limit에 바인딩된 120초 snapshot 커서를 사용하며 변경·만료는 409, 잘못된 커서는 400이다.

| 위치 | 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- | --- |
| query | `status` | string / null | 아니오 |  |
| query | `limit` | integer | 아니오 |  기본값: 100 |
| query | `cursor` | string / null | 아니오 |  |

성공: `200` ErrorDictionaryPage. 오류: `401`, `403`, `422`, `500`, `503`, `400`, `409`.

## `getErrorDictionary` — 에러 사전 상세 조회

`GET /api/error-dictionaries/detail`

구현: implemented · 단계: P1 · 담당: BE 1 이어진 · 화면: 공통 · 요구사항: 실행 기반

DATA ErrorDictionary 형식을 엄격히 검증한다. name-vN 식별자를 유지하며 같은 버전 중복은 409다. 등록한 JSON은 불변이며 기존 분석·AI 결과를 수정하지 않는다. draft/validated/approved는 명시적으로 가져온 상태이며 자동 검증·승인을 뜻하지 않는다. 목록은 status/limit에 바인딩된 120초 snapshot 커서를 사용하며 변경·만료는 409, 잘못된 커서는 400이다.

| 위치 | 필드 | 타입 | 필수 | 설명 |
| --- | --- | --- | --- | --- |
| query | `dictionary_version` | string | 예 |  |

성공: `200` ErrorDictionaryRecord. 오류: `401`, `403`, `422`, `500`, `503`, `404`.

## `comparePatches` — 패치 전후 두 분석 비교

`POST /api/comparisons/patches`

구현: implemented · 단계: P1 · 담당: BE 2 · 화면: 공통 · 요구사항: FR-18

패치 전·후로 고른 공정(before.executions·after.executions, 각 1~500, 같은 모듈의 여러 완료 full 작업·날짜 가능, -280). Step 평균 수행 시간은 고른 공정으로 비교한다. 사건 후보(묶음 키별 수)·알람(ID별 구간 수, ACT 시각)·WARN/ERROR 줄은 시각이 고른 공정의 Run~End 안(양끝 포함)인 것만 센다. 공정 사이나 시각 없는 줄·알람·사건은 비교하지 않는다(-307). 시각은 비교에만 쓰고 줄을 공정에 연결하지 않는다(D01). 행마다 before_seen·after_seen은 그 키가 나타난 고른 공정 수(새로 생김·사라짐을 횟수 증가와 구분). 횟수는 고른 공정 수로 나눈 공정 1회당 값으로 변화를 판정한다. 분모는 고른 공정 전체(change)와 그중 PROC·POST 각각(change_per_proc·change_per_post, -298)이고, 그 타입이 없는 쪽은 값·판정이 null. 같은 날이 전·후 양쪽에 있으면 422. 프로파일이 다르면 warnings에 profile_changed. 알람을 관측하지 못한 날(ALARM_UNAVAILABLE 또는 알람 파일 미완료)이 있으면 그 쪽에 alarm_unobserved:before|after(알람 수는 0이 아니라 미관측). 파라미터 비교는 범위 밖.

요청 JSON: `PatchComparisonRequest` (아래 DTO 필드표 참조).

성공: `200` PatchComparison. 오류: `401`, `403`, `422`, `500`, `409`, `404`, `503`.

## `discoverBaselineParameters` — Discover parameters from selected normal process samples

`POST /api/normal-baselines/parameters`

구현: implemented · 단계: P0 · 담당: BE 1 + BE 2 · 화면: SC-03a · 요구사항: FR-14

Read-only discovery of numeric parameters in selected normal process samples. Uses the same PM, time, Function attribution, quality checks and budgets as baseline calculation. Mixed units remain visible and are not selected automatically. Does not create or update a baseline.

요청 JSON: `BaselineSelection` (아래 DTO 필드표 참조).

성공: `200` BaselineParameters. 오류: `401`, `403`, `422`, `500`, `404`, `409`, `503`.

## DTO 필드

JSON 객체의 미지정 키는 기본적으로 거부한다. `additionalProperties`를 허용한 metrics/검증/생성 정보만 확장된다.
DATA에서 추출한 타입은 현재 Pydantic 모델과 일치한다. 스키마가 표현하지 못하는 모델 검증·참조 제약은 API_SPEC.md와 DATA 코드를 함께 따른다.

### `Param`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `name` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `value` | number / string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `unit` | string / null | 아니오 |  기본값: null |
| `kind` | string | 아니오 |  기본값: "unknown" |

### `ParsedEvent`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `event_id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `source_root` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `source_file` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `line_no` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `byte_offset` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `pm` | string / null | 아니오 |  기본값: null |
| `log_type` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `ts` | string / null | 아니오 |  기본값: null |
| `submodule` | string / null | 아니오 |  기본값: null |
| `function` | string / null | 아니오 |  기본값: null |
| `args` | string[] | 아니오 |  기본값: [] |
| `status` | string / null | 아니오 |  기본값: null |
| `event_type` | EventType / null | 아니오 |  기본값: null |
| `process_type` | ProcessType / null | 아니오 |  기본값: null |
| `level` | Level / null | 아니오 |  기본값: null |
| `level_source` | LevelSource / null | 아니오 |  기본값: null |
| `message` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `params` | Param[] | 아니오 |  기본값: [] |
| `attrs` | object | 아니오 |  기본값: {} |
| `parse_status` | ParseStatus | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `unparsed_reason` | string / null | 아니오 |  기본값: null |
| `profile_version` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `LogFile`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `source_root` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `source_file` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `date` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `hour` | integer / null | 아니오 |  기본값: null |
| `log_type` | string / null | 아니오 |  기본값: null |
| `is_process_file` | boolean | 아니오 |  기본값: false |
| `size` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `mtime` | number | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `DaySummary`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `date` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `file_count` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `first_ts` | string / null | 아니오 |  기본값: null |
| `last_ts` | string / null | 아니오 |  기본값: null |
| `recipes` | string[] | 아니오 |  기본값: [] |
| `unknown_files` | string[] | 아니오 |  기본값: [] |

### `FileState`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `source_root` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `source_file` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `pm` | string / null | 아니오 |  기본값: null |
| `log_type` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `date` | string / null | 아니오 |  기본값: null |
| `hour` | integer / null | 아니오 |  기본값: null |
| `size` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `mtime` | number | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `read_offset` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `line_count` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `profile_version` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `ParseStats`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `source_root` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `source_file` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `ok` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `partial` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `unparsed` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `continued` | integer | 아니오 |  기본값: 0 |
| `blank` | integer | 아니오 |  기본값: 0 |
| `incomplete_errors` | integer | 아니오 |  기본값: 0 |
| `unparsed_reasons` | object | 아니오 |  기본값: {} |
| `rule_hits` | object | 아니오 |  기본값: {} |
| `elapsed_ms` | number | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `HeaderRule`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `regex` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `ts_format` | string / null | 아니오 |  기본값: null |

### `LogTypeProfile`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `log_type` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `file_patterns` | string[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `process_file_patterns` | string[] | 아니오 |  기본값: [] |
| `encodings` | string[] | 아니오 |  기본값: ["utf-8", "cp949"] |
| `header` | HeaderRule | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `rules` | MessageRule[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `level_group` | string / null | 아니오 |  기본값: null |
| `level_map` | object | 아니오 |  기본값: {} |
| `level_default` | Level | 아니오 |  기본값: "INFO" |
| `continuation` | boolean | 아니오 |  기본값: false |
| `process_type_map` | object | 아니오 |  기본값: {} |

### `MessageRule`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `regex` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `template` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `event_type` | EventType | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `level` | Level / null | 아니오 |  기본값: null |
| `param_name` | string / null | 아니오 |  기본값: null |

### `ParsingProfile`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `name` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `version` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `status` | string | 예 |  값: draft, validated, approved |
| `source` | string | 예 |  값: manual, llm |
| `description` | string / null | 아니오 |  기본값: null |
| `log_types` | LogTypeProfile[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `LineExample`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `source_file` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `line_no` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `message` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `LogTypeReport`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `log_type` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `files` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `failed_files` | object | 아니오 |  기본값: {} |
| `total` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `passed` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `info` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `rate` | number | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `verdict` | string | 예 |  값: all, partial, none |
| `unmatched` | object | 아니오 |  기본값: {} |
| `unmatched_examples` | object | 아니오 |  기본값: {} |
| `event_counts` | object | 아니오 |  기본값: {} |
| `alarm_unpaired` | object | 아니오 |  기본값: {} |
| `continued` | integer | 아니오 |  기본값: 0 |
| `continued_examples` | LineExample[] | 아니오 |  기본값: [] |
| `ts_examples` | string[] | 아니오 |  기본값: [] |
| `rules` | RuleReport[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `open_file_patterns` | string[] | 아니오 |  기본값: [] |

### `RuleReport`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `rule_id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `event_type` | EventType | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `hits` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `passed` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `problems` | object | 아니오 |  기본값: {} |
| `near_miss` | integer | 아니오 |  기본값: 0 |
| `shadowed_by` | object | 아니오 |  기본값: {} |
| `total_ms` | number | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `slowest_ms` | number | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `review` | string[] | 아니오 |  기본값: [] |
| `examples` | LineExample[] | 아니오 |  기본값: [] |

### `ProfileReport`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `profile_version` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `max_lines` | integer / null | 아니오 |  기본값: null |
| `can_proceed` | boolean | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `log_types` | LogTypeReport[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `unknown_files` | string[] | 아니오 |  기본값: [] |
| `ambiguous_files` | object | 아니오 |  기본값: {} |

### `ErrorResponse`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `error` | object | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `Health`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `status` | string | 예 |  값: ok |

### `RootConfig`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `path_template` | string | 예 | 날짜 자리 {날짜} 한 개를 포함한 절대 로컬/UNC 경로. 암호·계정 포함 금지. |
| `source_type` | string | 아니오 | 설비 로그(REAL)가 기본값. 이전 출처 값은 기존 설정과 분석 이력 호환용. 값: REAL, REAL_MASKED, MENTOR_DUMMY, SYNTHETIC 기본값: "REAL" |
| `masking_scope` | string | 아니오 | 선택적 가명 처리 설명. 생략하거나 빈 문자열로 둘 수 있으며 자동 마스킹하지 않는다. 기본값: "" |

### `ModuleConfig`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `module_id` | string / null | 예 | 서버 발급 내부 ID. 새 모듈은 null로 보내면 PUT 응답에 발급된 값이 온다. 이후 변경 불가, 모르는 값은 422. |
| `equipment_id` | string | 예 | 설비 식별번호. 등록 후 바꿀 수 없음(삭제 후 재등록). 알람 루트·별칭의 범위. |
| `pm` | string | 예 | 로그에 적힌 PM 이름 그대로. 같은 설비 안에서만 유일하며 다른 설비의 동명 PM은 허용. `alarm` 불가. |
| `aliases` | string[] | 예 | 같은 설비 로그의 다른 표기(예: 알람 로그의 PM6). 같은 설비의 PM 이름·별칭과 겹치지 않음. |
| `root` | RootConfig | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `alarm_root` | RootConfig / null | 아니오 | -234: 이 모듈(PM)의 알람 로그. null이면 설비의 alarm_roots 값을 쓴다(이전 설정 호환) |
| `default_profile_version` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `default_baselines` | string[] | 예 | 기본 정상 기준 ID. 서버가 모듈·프로파일 범위를 검사. |

### `Policy`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `missing_end_minutes` | number | 예 | End 누락 판단 문턱. 관측 범위 끝은 range_cut과 구분. |
| `deviation_percent` | number | 예 | 시간 편차 표시 문턱. |
| `max_evidence_lines` | integer | 예 | AI에 넣을 최대 근거 줄 수. 토큰 한도도 별도로 검사. |
| `rules_version` | string | 예 | BE가 지원하는 탐지 규칙 버전. |

### `Settings`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `modules` | ModuleConfig[] | 예 | 빈 배열 허용(첫 설치, -351부터 등록 뒤 마지막 PM 삭제도). 빈 배열이면 default_module_id는 null. |
| `alarm_roots` | object | 예 | 이전 설정 호환: 설비 식별번호 → 알람 루트(등록된 설비 키만). 모듈에 alarm_root가 있으면 그 값을 쓴다(-234, 알람 로그는 PM마다 하나) |
| `default_module_id` | string / null | 예 | 기본 선택 모듈의 module_id 또는 null. |
| `defaults` | Policy | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `result_directory` | string | 예 | SQLite와 설정을 관리하는 로컬 결과 위치. 변경·데이터 이동은 API_SPEC 정책 참조. |
| `retention_count` | integer | 예 | 자동 보관 목표 건수. 학습/설정 참조 작업은 삭제하지 않음. |
| `remember_last_selection` | boolean | 예 | 성공적으로 생성한 full 작업의 선택을 기본 설정에 반영할지. |

### `AccessCheck`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `module_id` | string | 예 | 서버가 발급한 모듈 내부 ID. 이름·경로와 분리되어 바뀌지 않으며 작업·정상 기준 이력을 잇는다. |
| `state` | string | 예 |  값: available, denied, missing, error |
| `checked_at` | string | 예 | 앱 기록 시각. UTC ISO 8601 Z. |
| `message` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `PathTemplateRequest`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `selected_path` | string | 예 | Electron의 실제 선택 결과. 브라우저 MOCK 경로 거부. |
| `target_date` | string | 예 | 공정 시작 날짜 YYYYMMDD. 유효한 달력 날짜도 BE 검사. |

### `PathTemplateResult`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `state` | string | 예 |  값: matched, ambiguous, not_found |
| `candidates` | string[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `DateItem`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `date` | string | 예 | 공정 시작 날짜 YYYYMMDD. 유효한 달력 날짜도 BE 검사. |
| `analyzed` | boolean | 예 | 이 PC의 완료 full 작업 존재 여부. 로그 유무와 다름. |

### `Selection`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `module_id` | string | 예 | 등록된 모듈의 module_id. |
| `target_date` | string | 예 | 공정 시작 날짜 YYYYMMDD. 유효한 달력 날짜도 BE 검사. |

### `SampleSelection`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `module_id` | string | 예 | 등록된 모듈의 module_id. |
| `target_date` | string | 예 | 공정 시작 날짜 YYYYMMDD. 유효한 달력 날짜도 BE 검사. |
| `files` | SampleFile[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `ProfileCreate`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `profile` | ParsingProfile & object | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `ProfileDraftWrite`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `profile` | ParsingProfile & object | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `ProfileProposalRequest`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `name` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `version` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `samples` | SampleSelection | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `instructions` | string | 아니오 | 재제안 보완 요청. 원문 전체나 키를 받지 않음. 기본값: "" |
| `progress_id` | string / null | 아니오 | 선택적 진행 상태 조회용 임의 UUID. 결과 식별자로 사용하지 않음. |

### `ProfileProposalProgress`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `progress_id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `status` | string | 예 |  값: running, completed, failed |
| `stage` | string | 예 |  값: checking_files, reading_samples, preparing_input, generating, validating, full_trial, repairing_full_trial, saving, completed, failed |
| `percent` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `completed_kinds` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `total_kinds` | integer | 아니오 |  기본값: 3 |
| `repair_attempt` | integer | 아니오 |  기본값: 0 |
| `max_repair_attempts` | integer | 아니오 |  기본값: 5 |

### `ProfileRecord`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `profile_version` | string | 예 | DB 참조 키 문자열을 그대로 사용. DATA 키와 BE 발급 ID를 구분. |
| `profile` | ParsingProfile | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `validation` | ProfileValidation / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `generation` | object | 예 | generation_json의 모델·샘플 참조·제안 이유. 비밀 제외. |

### `ProfileValidationRequest`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `selection` | Selection | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `allow_alarm_unavailable` | boolean | 예 | 알람만 읽을 수 없을 때 명시적 경고를 수락. 기본값: false |
| `full` | boolean | 아니오 |  기본값: false |

### `ProfileValidation`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `report` | ProfileReport | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `selection` | Selection | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `checked_at` | string | 예 | 앱 기록 시각. UTC ISO 8601 Z. |
| `warnings` | string[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `roots` | object | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `files` | LogFile[] | 예 | 샘플 범위의 파일 크기·mtime. 승인 직전 변경 시 재검증. |
| `allow_alarm_unavailable` | boolean | 예 | 검증 때 수락한 알람 미관측 경고. |
| `full_trial` | FullTrial / null | 아니오 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `BaselineChoice`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `recipe` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `process_type` | string | 예 |  값: PROC, POST |
| `baseline_id` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `JobCreate`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `module_id` | string | 예 | 등록된 모듈의 module_id. 이름·별칭은 받지 않음. |
| `target_date` | string | 예 | 공정 시작 날짜 YYYYMMDD. 유효한 달력 날짜도 BE 검사. |
| `profile_version` | string | 예 | DB 참조 키 문자열을 그대로 사용. DATA 키와 BE 발급 ID를 구분. |
| `mode` | string | 예 |  값: process_index, full |
| `baselines` | BaselineChoice[] | 아니오 | 없는 항목 또는 null은 비교 안 함. process_index는 빈 배열. 기본값: [] |
| `allow_alarm_unavailable` | boolean | 아니오 | full에서 알람 미관측 경고를 수락. 기본값: false |

### `Issue`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `stage` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `source_root` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `code` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `message` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `JobConfig`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `mode` | string | 예 |  값: process_index, full |
| `equipment_id` | string | 예 | 접수 시점 설비 식별번호 사본. |
| `pm` | string | 예 | 접수 시점 로그 PM 이름 사본. roots의 모듈 키이며 LogFile.source_root와 같다. |
| `roots` | object | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `pm_aliases` | object | 예 | 같은 설비 모듈의 별칭 → PM 이름. 다른 설비의 별칭은 포함하지 않음. |
| `baselines` | BaselineChoice[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `policy` | Policy | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `observation_start` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `observation_end` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `allow_alarm_unavailable` | boolean | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `ParseTotals`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `ok` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `partial` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `unparsed` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `Coverage`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `source_root` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `state` | string | 예 |  값: observed, partial, no_files, unavailable, out_of_scope |
| `stats` | ParseTotals / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `issues` | Issue[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `Job`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `job_id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `profile_version` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `module_id` | string | 예 | 서버가 발급한 모듈 내부 ID. 이름·경로와 분리되어 바뀌지 않으며 작업·정상 기준 이력을 잇는다. |
| `target_date` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `status` | string | 예 |  값: queued, parsing, analyzing, completed, failed, cancelled |
| `stage` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `progress` | number | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `config` | JobConfig | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `issues` | Issue[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `created_at` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `started_at` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `finished_at` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `AlarmBin`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `start` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `end` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `count` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `ProcessCounts`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `proc` | integer | 예 | PROC 공정 수(시작 기록 없는 공정 제외) |
| `post` | integer | 예 | POST 공정 수(시작 기록 없는 공정 제외) |
| `orphan_end` | integer | 예 | 이 날 로그에 시작 줄이 없고 끝 줄만 있는 공정 수. 전날 시작해 자정 뒤 끝난 공정이면 전날 분석에서 짝을 맞춘다(D03) |

### `JobSummary`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `job` | Job | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `day` | DaySummary | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `coverage` | Coverage[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `execution_count` | integer | 예 | 전체 execution 행 수(계층 포함). 처리 웨이퍼 수는 wafer_tiles.total. |
| `incident_count` | integer | 예 | 저장된 코드 사건 후보 수. AI 핵심 오류 수가 아니며 후속 AI/feedback은 코드 요약을 바꾸지 않는다. |
| `alarm_histogram` | AlarmBin[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `results_available` | boolean | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `wafer_tiles` | WaferTiles | 예 | 확인된 wafer_run_id의 D04 배타 집계. 필요한 공정 구성/완전 관측/식별 증거가 없으면 unknown. |
| `unlinked_execution_count` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `wafer_states` | object | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `process_counts` | ProcessCounts | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `excluded_file_count` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `JobFile`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `file_id` | string | 예 | DB 참조 키 문자열을 그대로 사용. DATA 키와 BE 발급 ID를 구분. |
| `source_root` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `source_file` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `log_type` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `size_bytes` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `mtime` | number | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `read_offset` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `line_count` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `state` | string | 예 |  값: pending, parsed, failed, cancelled |
| `stats` | ParseStats / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `error` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `AttributeValue`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `state` | string | 예 |  값: confirmed, missing, conflict |
| `value` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `candidates` | AttributeCandidate[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `Duration`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `value_ms` | number / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `method` | string | 예 |  값: run_end, boundary_only, unavailable |
| `reason` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `Execution`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `job_id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `execution_id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `parent_execution_id` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `execution_type` | string | 예 |  값: process, step, function, subfunction |
| `ordinal` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `step_no` | integer / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `wafer_run_id` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `start_event_id` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `end_event_id` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `pairing_status` | string | 예 |  값: paired, missing_end, orphan_end, duplicate_run, range_cut, boundary_only |
| `baseline_id` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `name` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `process_type` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `start_ts` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `end_ts` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `end_status` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `attributes` | ExecutionAttributes | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `duration` | Duration | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `metrics` | object | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `EventRecord`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `job_id` | string | 예 | DB 참조 키 문자열을 그대로 사용. DATA 키와 BE 발급 ID를 구분. |
| `execution_id` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `file_id` | string | 예 | DB 참조 키 문자열을 그대로 사용. DATA 키와 BE 발급 ID를 구분. |
| `event` | ParsedEvent | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `EventLink`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `from_event_id` | string | 예 | DB 참조 키 문자열을 그대로 사용. DATA 키와 BE 발급 ID를 구분. |
| `to_event_id` | string | 예 | DB 참조 키 문자열을 그대로 사용. DATA 키와 BE 발급 ID를 구분. |
| `link_type` | string | 예 |  값: duplicate, call, alarm_lifecycle, context |
| `certainty` | string | 예 |  값: confirmed, inferred |
| `reason` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `EventDetail`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `record` | EventRecord | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `links` | EventLink[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `SourceLine`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `line_no` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `text` | string | 예 | 저장 크기 안의 원문. 미완성 줄을 이후 기록으로 연장하지 않음. |
| `is_target` | boolean | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `SourceExcerpt`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `job_id` | string | 예 | DB 참조 키 문자열을 그대로 사용. DATA 키와 BE 발급 ID를 구분. |
| `event_id` | string | 예 | DB 참조 키 문자열을 그대로 사용. DATA 키와 BE 발급 ID를 구분. |
| `source_root` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `source_file` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `state` | string | 예 |  값: unchanged, appended |
| `lines` | SourceLine[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `truncated_before` | boolean | 예 | 요청한 앞쪽 문맥이 바이트 한도로 줄었는지. |
| `truncated_after` | boolean | 예 | 요청한 뒤쪽 문맥이 바이트 한도로 줄었는지. |
| `before_cursor` | string / null | 아니오 | 앞 15행 조회 커서. 파일의 처음이면 null. |
| `after_cursor` | string / null | 아니오 | 뒤 15행 조회 커서. 저장 당시 파일의 끝이면 null. |

### `Evidence`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `role` | string | 예 |  값: trigger, related, preceding, boundary, comparison |
| `record` | EventRecord | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `FeedbackRequest`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `action` | string | 예 |  값: confirmed, irrelevant, note, classification_override |
| `note` | string / null | 아니오 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `analysis_id` | string / null | 아니오 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `classification` | string / null | 아니오 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `Feedback`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `action` | string | 예 |  값: confirmed, irrelevant, note, classification_override |
| `note` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `analysis_id` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `before` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `after` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `created_at` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `Incident`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `job_id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `incident_id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `execution_id` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `candidate_type` | string | 예 |  값: alarm, error, structure, duration, parameter |
| `title` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `start_ts` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `end_ts` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `classification` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `classification_analysis_id` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `metrics` | object | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `feedback` | Feedback[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `IncidentDetail`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `incident` | Incident | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `evidence` | Evidence[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `latest_analysis_id` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `AnalysisCreate`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `purpose` | string | 예 |  값: selection, explanation, selection_and_explanation |

### `Citation`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `job_id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `event_id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `source_root` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `source_file` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `line_no` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `ts` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `AnalysisResponse`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `classification` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `selection_reason` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `observed_facts` | CitedText[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `suspected_points` | CitedText[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `evidence` | Citation[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `limitations` | string[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `next_checks` | string[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `usage` | AnalysisUsage | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `selection_evidence_refs` | EvidenceRef[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `engine` | string | 아니오 |  값: evidence, toby 기본값: "evidence" |
| `toby` | TobyExplanation / null | 아니오 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `AnalysisProgress`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `stage` | string | 예 |  값: queued, preparing_input, searching, judging, validating, completed |
| `percent` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `round` | integer / null | 아니오 |  기본값: null |
| `total_rounds` | integer / null | 아니오 |  기본값: null |

### `Analysis`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `job_id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `analysis_id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `incident_id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `purpose` | string | 예 |  값: selection, explanation, selection_and_explanation |
| `status` | string | 예 |  값: queued, running, completed, failed, cancelled |
| `model` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `prompt_version` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `response` | AnalysisResponse / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `validation` | object | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `error_message` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `requested_at` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `finished_at` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `progress` | AnalysisProgress / null | 아니오 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `ExecutionRef`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `job_id` | string | 예 | DB 참조 키 문자열을 그대로 사용. DATA 키와 BE 발급 ID를 구분. |
| `execution_id` | string | 예 | DB 참조 키 문자열을 그대로 사용. DATA 키와 BE 발급 ID를 구분. |

### `TrainingSample`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `job_id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `execution_id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `included` | boolean | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `reason` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `RangePolicy`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `mode` | string | 예 |  값: min_max, mean_3sigma, percent, manual |
| `percent` | number | 아니오 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `lower` | number | 아니오 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `upper` | number | 아니오 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `BaselineItemRequest`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `key` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `occurrence` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `kind` | string | 예 |  값: duration, parameter |
| `unit` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `range` | RangePolicy | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `BaselineCreate`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `profile_version` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `module_id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `recipe` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `process_type` | string | 예 |  값: PROC, POST |
| `samples` | TrainingSample[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `items` | BaselineItemRequest[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `BaselineItem`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `key` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `occurrence` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `kind` | string | 예 |  값: duration, parameter |
| `unit` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `range` | RangePolicy | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `sample_count` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `mean` | number | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `stddev` | number | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `min` | number | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `max` | number | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `lower` | number | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `upper` | number | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `sample_refs` | Citation[] | 예 | 학습 원문 근거. 저장된 기준 조회는 삭제된 표본 분석(deleted_sample_jobs)의 인용을 빼므로 빈 배열일 수 있다. |

### `BaselinePreview`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `profile_version` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `module_id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `recipe` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `process_type` | string | 예 |  값: PROC, POST |
| `items` | BaselineItem[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `samples` | TrainingSample[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `warnings` | string[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `Baseline`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `baseline_id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `version` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `profile_version` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `module_id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `recipe` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `process_type` | string | 예 |  값: PROC, POST |
| `items` | BaselineItem[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `samples` | TrainingSample[] | 예 | 남은 학습 표본 행. 삭제된 표본 분석의 행은 없다. |
| `deleted_sample_jobs` | string[] | 예 | -372: 경고 뒤 삭제한 학습 표본 분석 job_id. 기준 값은 그대로이고 그 원문 근거만 없다. |
| `rules_version` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `BaselineCompareRequest`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `executions` | ExecutionRef[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `BaselineCell`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `execution` | ExecutionRef | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `key` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `occurrence` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `value` | number / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `sigma` | number / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `reason` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `event_ids` | string[] | 예 | -494: 값을 읽은 원문 줄의 이벤트 ID. 수행 시간은 시작·끝 경계 줄, 파라미터는 그 실행의 값 줄. 관측 항목이 없으면 빈 목록. 최대 8개. |

### `BaselineComparison`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `baseline_id` | string | 예 | DB 참조 키 문자열을 그대로 사용. DATA 키와 BE 발급 ID를 구분. |
| `cells` | BaselineCell[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `baseline_processes` | integer | 예 | -545: 새로 뜬 것을 가릴 때 쓴 정상 기준 포함 표본 공정 수. 학습 분석이 삭제된 공정은 빠진다. 0이면 new_* 는 빈 목록이고 warnings에 samples_unavailable. |
| `new_alarms` | BaselineNewAlarm[] | 예 | -545: 정상 기준 표본에 없던 알람. 횟수 많은 순, 최대 500행(넘으면 warnings에 new_alarms_truncated:<전체 수>). |
| `new_events` | BaselineNewEvent[] | 예 | -545: 정상 기준 표본에 없던 WARN/ERROR 줄 묶음. 횟수 많은 순, 최대 500행(넘으면 new_events_truncated:<전체 수>). |
| `warnings` | string[] | 예 | 기준의 계산 경고(low_sample_count 등). -545: samples_deleted:<n>(학습 분석 n개 삭제), samples_unavailable(남은 표본 없음), alarm_unobserved:baseline/compared(알람 파일을 다 읽지 못한 쪽, 그쪽 알람 판단은 불완전), new_*_truncated:<n> |

### `BaselineNewAlarm`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `pm` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `alarm_id` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `count` | integer | 예 | 비교 공정 안에서 나온 횟수 |
| `processes` | integer | 예 | 이 키가 나온 비교 공정 수 |
| `job_id` | string | 예 | 가장 이른 줄의 작업 ID. 이벤트 ID는 작업마다 겹치므로 원문은 job_id·event_id로 연다. |
| `event_id` | string | 예 | 비교 공정 안의 가장 이른 줄(알람은 ACT 줄). 원문 열기에 쓴다. |
| `execution_id` | string | 예 | 그 줄이 든 비교 공정의 실행 ID(창이 겹치면 ID가 앞선 것). 공정별 이상 분석으로 갈 때 쓴다. |
| `severity` | string / null | 예 | 가장 이른 ACT 줄의 [Severity:N] 원문 값. 의미(단계)는 해석하지 않는다. 없으면 null. |
| `message` | string / null | 예 | 가장 이른 ACT 줄의 알람 문구(앞뒤 공백 제거). 없으면 null. |

### `BaselineNewEvent`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `pm` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `submodule` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `level` | string | 예 |  값: WARN, ERROR |
| `template` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `count` | integer | 예 | 비교 공정 안에서 나온 횟수 |
| `processes` | integer | 예 | 이 키가 나온 비교 공정 수 |
| `job_id` | string | 예 | 가장 이른 줄의 작업 ID. 이벤트 ID는 작업마다 겹치므로 원문은 job_id·event_id로 연다. |
| `event_id` | string | 예 | 비교 공정 안의 가장 이른 줄(알람은 ACT 줄). 원문 열기에 쓴다. |
| `execution_id` | string | 예 | 그 줄이 든 비교 공정의 실행 ID(창이 겹치면 ID가 앞선 것). 공정별 이상 분석으로 갈 때 쓴다. |

### `ModuleComparisonRequest`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `groups` | ModuleGroup[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `reference` | string | 예 |  값: median, first |

### `ModuleCell`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `group_index` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `key` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `occurrence` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `sample_count` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `mean_ms` | number / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `reference_ms` | number / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `delta_ms` | number / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `delta_percent` | number / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `band` | string | 예 |  값: none, orange, red, unavailable |
| `reason` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `ModuleComparison`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `recipe` | string | 예 | 모든 그룹이 쓴 공정의 레시피 |
| `process_type` | string | 예 |  값: PROC, POST |
| `groups` | ModuleGroupResult[] | 예 | 요청 그룹 순서 |
| `reference` | string | 예 |  값: median, first |
| `cells` | ModuleCell[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `top_items` | TopItem[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `PageInfo`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `next_cursor` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `previous_cursor` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `provisional` | boolean | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `DateItemPage`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `items` | DateItem[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `page` | PageInfo | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `LogFilePage`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `items` | LogFile[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `page` | PageInfo | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `total_files` | integer | 예 | 같은 열거 스냅샷의 전체 파일 수. 첫 화면에서 모든 페이지를 받지 않아도 됨. |

### `JobFilePage`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `items` | JobFile[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `page` | PageInfo | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `ExecutionPage`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `items` | Execution[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `page` | PageInfo | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `TimelineBin`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `start` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `end` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `events` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `errors` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `alarms` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `Timeline`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `items` | EventRecord[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `page` | PageInfo | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `untimed_count` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `previous_error_event_id` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `next_error_event_id` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `TimelineOverview`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `bins` | TimelineBin[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `untimed_count` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `coverage` | Coverage[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `provisional` | boolean | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `JobListItem`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `job_id` | string | 예 | DB 참조 키 문자열을 그대로 사용. DATA 키와 BE 발급 ID를 구분. |
| `profile_version` | string | 예 | DB 참조 키 문자열을 그대로 사용. DATA 키와 BE 발급 ID를 구분. |
| `module_id` | string | 예 | 서버가 발급한 모듈 내부 ID. 이름·경로와 분리되어 바뀌지 않으며 작업·정상 기준 이력을 잇는다. |
| `equipment_id` | string | 예 | 접수 시점 설비 식별번호 사본(표시용). |
| `pm` | string | 예 | 접수 시점 로그 PM 이름 사본(표시용). |
| `target_date` | string | 예 | 공정 시작 날짜 YYYYMMDD. 유효한 달력 날짜도 BE 검사. |
| `status` | string | 예 |  값: queued, parsing, analyzing, completed, failed, cancelled |
| `stage` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `progress` | number | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `created_at` | string | 예 | 앱 기록 시각. UTC ISO 8601 Z. |
| `started_at` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `finished_at` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `mode` | string | 예 |  값: process_index, full |

### `JobProgress`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `job_id` | string | 예 | DB 참조 키 문자열을 그대로 사용. DATA 키와 BE 발급 ID를 구분. |
| `profile_version` | string | 예 | DB 참조 키 문자열을 그대로 사용. DATA 키와 BE 발급 ID를 구분. |
| `module_id` | string | 예 | 서버가 발급한 모듈 내부 ID. 이름·경로와 분리되어 바뀌지 않으며 작업·정상 기준 이력을 잇는다. |
| `equipment_id` | string | 예 | 접수 시점 설비 식별번호 사본(표시용). |
| `pm` | string | 예 | 접수 시점 로그 PM 이름 사본(표시용). |
| `target_date` | string | 예 | 공정 시작 날짜 YYYYMMDD. 유효한 달력 날짜도 BE 검사. |
| `status` | string | 예 |  값: queued, parsing, analyzing, completed, failed, cancelled |
| `stage` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `progress` | number | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `created_at` | string | 예 | 앱 기록 시각. UTC ISO 8601 Z. |
| `started_at` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `finished_at` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `mode` | string | 예 |  값: process_index, full |
| `files_done` | integer / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `files_total` | integer / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `lines_read` | integer / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `has_issues` | boolean | 예 | 루트/단계/파일 경고 존재. 상세는 summary/files 조회. |

### `ProfileSummary`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `profile_version` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `name` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `version` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `status` | string | 예 |  값: draft, validated, approved |
| `source` | string | 예 |  값: manual, llm |
| `log_types` | string[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `can_proceed` | boolean / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `builtin` | string / null | 예 | 앱 기본 프로파일(-348): 'latest'는 가장 높은 버전의 기본, 'previous'는 지난 분석이 참조할 수 있어 남긴 이전 기본, 아니면 null |

### `BaselineSummary`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `baseline_id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `version` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `profile_version` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `module_id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `recipe` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `process_type` | string | 예 |  값: PROC, POST |
| `item_count` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `included_samples` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `deleted_sample_jobs` | integer | 예 | -372: 삭제된 학습 표본 분석 수 |

### `IncidentSummary`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `job_id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `incident_id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `execution_id` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `candidate_type` | string | 예 |  값: alarm, error, structure, duration, parameter |
| `title` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `start_ts` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `end_ts` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `classification` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `classification_analysis_id` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `AnalysisSummary`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `job_id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `analysis_id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `incident_id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `purpose` | string | 예 |  값: selection, explanation, selection_and_explanation |
| `status` | string | 예 |  값: queued, running, completed, failed, cancelled |
| `error_message` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `requested_at` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `finished_at` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `usage` | AnalysisUsage | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `JobListPage`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `items` | JobListItem[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `page` | PageInfo | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `ProfileSummaryPage`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `items` | ProfileSummary[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `page` | PageInfo | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `BaselineSummaryPage`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `items` | BaselineSummary[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `page` | PageInfo | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `IncidentSummaryPage`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `items` | IncidentSummary[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `page` | PageInfo | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `coverage` | Coverage[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `total_count` | integer / null | 아니오 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `histogram` | IncidentHistogram / null | 아니오 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `classification_counts` | IncidentClassificationCounts / null | 아니오 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `AnalysisSummaryPage`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `items` | AnalysisSummary[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `page` | PageInfo | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `EvidenceRef`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `job_id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `event_id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `CitedText`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `text` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `evidence_refs` | EvidenceRef[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `statistic_refs` | StatisticRef[] | 아니오 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `measurements` | EventNumber / IncidentNumber / ExecutionNumber / BaselineNumber[] | 아니오 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `states` | ExecutionState[] | 아니오 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `SampleFile`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `source_root` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `source_file` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `log_type` | string | 예 |  값: sequence, submodule, alarm |

### `AttributeCandidate`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `value` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `event_ids` | string[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `ExecutionAttributes`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `recipe` | AttributeValue | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `lot` | AttributeValue | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `wafer` | AttributeValue | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `slot` | AttributeValue | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `process_key` | AttributeValue | 예 | Job ID(-318·-339): 설비가 Run 줄에 적은 작업 식별 문자열. 시작 줄 attrs의 lot·pj·job_time으로 `LOT_PJ@시각`(lot이 없으면 `PJ@시각`)을 만든다. @ 뒤 시각은 줄 시각과 다를 수 있고(스케줄링의 job 생성 시각으로 알려짐, 미확인), 고유성과 PROC·POST 연결은 가정하지 않는다. 실행 구분은 execution_id |

### `WaferTiles`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `total` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `interrupted` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `attention` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `clear` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `unknown` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `AnalysisUsage`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `input_tokens` | integer / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `output_tokens` | integer / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `BaselineNumber`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `baseline_id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `key` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `occurrence` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `kind` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `field` | string | 예 |  값: sample_count, mean, stddev, min, max, lower, upper |
| `value` | number | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `unit` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `EventNumber`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `kind` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `job_id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `event_id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `parameter_index` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `value` | number | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `unit` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `ExecutionNumber`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `kind` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `execution_id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `path` | string / integer[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `value` | number | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `unit` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `IncidentNumber`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `kind` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `path` | string / integer[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `value` | number | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `unit` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `StatisticRef`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `baseline_id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `key` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `occurrence` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `ExecutionState`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `execution_id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `field` | string | 예 |  값: pairing_status, end_status, duration_method |
| `value` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `PmCandidateRequest`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `path_template` | string | 예 | inferPathTemplate에서 고른 `{날짜}` 한 개가 있는 절대 경로 틀. |
| `target_date` | string | 예 | 표본을 읽을 날짜 YYYYMMDD. 유효한 달력 날짜도 BE 검사. |
| `profile_version` | string / null | 아니오 | 등록된 프로파일의 줄 머리로 읽는다. 생략하면 앱 기본 프로파일. |

### `LineRef`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `source_file` | string | 예 | 경로 틀의 기준 폴더 상대 경로(구분자 /). |
| `line_no` | integer | 예 | 1부터 세는 물리 행 번호. |

### `PmCandidate`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `pm` | string | 예 | 줄 머리 module 값 그대로. 공백·대소문자를 바꾸지 않는다. |
| `line_count` | integer | 예 | 표본에서 이 이름이 나온 줄 수. |
| `evidence` | LineRef[] | 예 | 처음 나온 줄부터 최대 3개. |

### `PmCandidateResult`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `state` | string | 예 | single=후보 1개, multiple=2개 이상(사용자가 선택), none=표본에 이름 없음(파일 없음은 sampled_files=0). 값: single, multiple, none |
| `candidates` | PmCandidate[] | 예 | 줄 수 내림차순, 같으면 이름순. |
| `sampled_files` | integer | 예 | 읽은 파일 수(최대 20). |
| `sampled_lines` | integer | 예 | 읽은 줄 수(파일마다 최대 200). |

### `TobySource`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `job_id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `event_id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `source_root` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `source_file` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `line_no` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `ts` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `source_module` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `TobyFinding`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `event_id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `evidence_event_ids` | string[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `counter_event_ids` | string[] | 아니오 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `relation_reason` | string / null | 아니오 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `observation_status` | string | 예 |  값: directly_observed, inferred, unknown |
| `incident_relation` | string | 예 |  값: direct_log_link, plausible, not_established, unrelated |
| `recovery_status` | string | 예 |  값: recovered, not_observed, unknown |
| `description` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `TobyCauseCandidate`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `role` | string | 예 |  값: direct_failure, other_observation, preceding_signal |
| `lead_event_id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `supporting_event_ids` | string[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `counter_event_ids` | string[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `incident_relation` | string | 예 |  값: direct_log_link, plausible, linked_candidate |
| `evidence_strength` | string | 예 |  값: high, medium, low |
| `physical_cause_status` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `description` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `TobyExplanation`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `result_quality` | string | 아니오 |  값: validated, limited, facts_only 기본값: "validated" |
| `incident_kind` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `anchor_event_id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `process_execution_id` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `incident_execution_id` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `baseline_id` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `primary_event_id` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `first_observed_signal_id` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `last_observed_event_id` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `abort_observation_event_ids` | string[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `parallel_context_event_ids` | string[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `cause_status` | string | 예 |  값: direct_log_evidence, plausible, unknown |
| `findings` | TobyFinding[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `cause_candidates` | TobyCauseCandidate[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `parallel_assessments` | TobyParallelAssessment[] | 아니오 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `physical_cause_confirmed` | boolean | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `sources` | TobySource[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `retrieval_history` | TobyRetrievalHistory / null | 아니오 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `input_quality` | TobyInputQuality / null | 아니오 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `selected_observation` | TobySelectedObservation / null | 아니오 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `TobyParallelAssessment`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `execution_id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `signal_event_ids` | string[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `supporting_event_ids` | string[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `counter_event_ids` | string[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `relation` | string | 예 |  값: linked_candidate, separate_or_recovered, not_established |
| `recovery_status` | string | 예 |  값: recovered, not_observed, unknown |
| `reason` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `ModuleDiscoveryRequest`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `selected_path` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `target_date` | string / null | 아니오 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `recent` | integer | 아니오 |  기본값: 30 |

### `DiscoveredModule`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `folder` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `path_template` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `first_date` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `last_date` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `date_count` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `log_names` | PmCandidate[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `ModuleDiscoveryResult`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `state` | string | 예 |  값: found, no_modules, date_missing, no_dates |
| `root` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `date_count` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `oldest_date` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `newest_date` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `scanned_dates` | string[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `modules` | DiscoveredModule[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `sampled_files` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `sampled_lines` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `ErrorDictionaryWrite`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `dictionary` | ErrorDictionary | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `ErrorDictionary`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `name` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `version` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `status` | string | 예 |  값: draft, validated, approved |
| `categories` | ErrorCategory[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `patterns` | ErrorPattern[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `ErrorDictionaryRecord`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `dictionary_version` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `dictionary` | ErrorDictionary | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `ErrorDictionaryPage`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `items` | ErrorDictionarySummary[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `page` | PageInfo | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `ErrorDictionarySummary`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `dictionary_version` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `name` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `version` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `status` | string | 예 |  값: draft, validated, approved |

### `ErrorCategory`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `name` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `description` | string | 아니오 |  기본값: "" |

### `ErrorBody`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `code` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `message` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `request_id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `details` | ErrorDetail[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `retryable` | boolean | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `action` | string / null | 아니오 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `ErrorDetail`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `field` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `reason` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `ErrorPattern`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `category` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `kind` | string | 예 |  값: error, alarm |
| `template` | string / null | 아니오 |  기본값: null |
| `alarm_id` | string / null | 아니오 |  기본값: null |
| `source` | string | 아니오 |  값: manual, llm 기본값: "manual" |
| `note` | string / null | 아니오 |  기본값: null |

### `ModuleGroup`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `executions` | ExecutionRef[] | 예 | 사용자가 고른 공정. 여러 작업(날짜)에 걸칠 수 있다. 하루 전체는 FE 기본 선택값 |

### `ModuleGroupResult`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `selected_count` | integer | 예 | 그룹에서 고른 공정 수 |
| `used_count` | integer | 예 | 그중 평균에 쓴 공정 수(Run–End 짝·SUCCESS·공통 레시피) |

### `TopItem`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `key` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `occurrence` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `PatchComparisonRequest`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `before` | PatchSide | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `after` | PatchSide | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `PatchSide`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `executions` | ExecutionRef[] | 예 | 패치 전 또는 후로 고른 공정. 같은 모듈의 여러 작업(날짜)에 걸칠 수 있다. 하루 전체는 FE 기본 선택값 |

### `PatchIncidentRow`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `rule_id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `candidate_type` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `pm` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `submodule` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `function` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `template` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `before` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `after` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `before_seen` | integer | 예 | 이 키가 나타난 패치 전 고른 공정 수(-307, 개별 변화: 0이면 전에는 어느 고른 공정에도 없었음) |
| `after_seen` | integer | 예 | 이 키가 나타난 패치 후 고른 공정 수(-307) |
| `before_per_process` | number | 예 | before / 패치 전으로 고른 공정 수(-307) |
| `after_per_process` | number | 예 | after / 패치 후로 고른 공정 수(-307). change는 이 두 값으로 판정 |
| `change` | string | 예 | before_per_process·after_per_process(PROC+POST 전체 공정 기준)로 판정. 타입별 판정은 change_per_proc·change_per_post(-298) 값: added, removed, increased, decreased, same |
| `before_per_proc` | number / null | 예 | before / 패치 전으로 고른 공정 중 PROC 수. 고른 PROC가 없으면 null(-298·-307) |
| `after_per_proc` | number / null | 예 | after / 패치 후로 고른 공정 중 PROC 수. 없으면 null |
| `change_per_proc` | string / null | 예 | PROC당 값으로 판정한 변화. 어느 한쪽에 PROC가 없으면 null |
| `before_per_post` | number / null | 예 | before / 패치 전으로 고른 공정 중 POST 수. 고른 POST가 없으면 null(-298·-307) |
| `after_per_post` | number / null | 예 | after / 패치 후로 고른 공정 중 POST 수. 없으면 null |
| `change_per_post` | string / null | 예 | POST당 값으로 판정한 변화. 어느 한쪽에 POST가 없으면(POST 로그 미입력 등) null |

### `PatchAlarmRow`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `pm` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `alarm_id` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `before` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `after` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `before_seen` | integer | 예 | 이 키가 나타난 패치 전 고른 공정 수(-307, 개별 변화: 0이면 전에는 어느 고른 공정에도 없었음) |
| `after_seen` | integer | 예 | 이 키가 나타난 패치 후 고른 공정 수(-307) |
| `before_per_process` | number | 예 | before / 패치 전으로 고른 공정 수(-307) |
| `after_per_process` | number | 예 | after / 패치 후로 고른 공정 수(-307). change는 이 두 값으로 판정 |
| `change` | string | 예 | before_per_process·after_per_process(PROC+POST 전체 공정 기준)로 판정. 타입별 판정은 change_per_proc·change_per_post(-298) 값: added, removed, increased, decreased, same |
| `before_per_proc` | number / null | 예 | before / 패치 전으로 고른 공정 중 PROC 수. 고른 PROC가 없으면 null(-298·-307) |
| `after_per_proc` | number / null | 예 | after / 패치 후로 고른 공정 중 PROC 수. 없으면 null |
| `change_per_proc` | string / null | 예 | PROC당 값으로 판정한 변화. 어느 한쪽에 PROC가 없으면 null |
| `before_per_post` | number / null | 예 | before / 패치 전으로 고른 공정 중 POST 수. 고른 POST가 없으면 null(-298·-307) |
| `after_per_post` | number / null | 예 | after / 패치 후로 고른 공정 중 POST 수. 없으면 null |
| `change_per_post` | string / null | 예 | POST당 값으로 판정한 변화. 어느 한쪽에 POST가 없으면(POST 로그 미입력 등) null |

### `PatchStepRow`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `recipe` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `process_type` | string | 예 |  값: PROC, POST |
| `key` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `occurrence` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `before_count` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `after_count` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `before_ms` | number / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `after_ms` | number / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `delta_ms` | number / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `delta_percent` | number / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `band` | string | 예 |  값: none, orange, red, unavailable |
| `reason` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `PatchComparison`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `before_processes` | integer | 예 | 패치 전으로 고른 공정 수(Step 비교 대상) |
| `after_processes` | integer | 예 | 패치 후로 고른 공정 수 |
| `before_jobs` | integer | 예 | 패치 전 공정이 속한 날(작업) 수 |
| `after_jobs` | integer | 예 | 패치 후 공정이 속한 날(작업) 수 |
| `before_day_processes` | integer | 예 | 패치 전 날들의 전체 공정 수(참고값. 공정 1회당 값의 분모는 고른 공정 수, -307) |
| `after_day_processes` | integer | 예 | 패치 후 날들의 전체 공정 수 |
| `before_day_procs` | integer | 예 | 패치 전 날들의 PROC 수(PROC당 값의 분모, -298) |
| `after_day_procs` | integer | 예 | 패치 후 날들의 PROC 수 |
| `before_day_posts` | integer | 예 | 패치 전 날들의 POST 수(POST당 값의 분모, -298) |
| `after_day_posts` | integer | 예 | 패치 후 날들의 POST 수 |
| `incidents` | PatchIncidentRow[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `alarms` | PatchAlarmRow[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `events` | PatchEventRow[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `steps` | PatchStepRow[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `warnings` | string[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `PatchEventRow`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `pm` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `submodule` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `level` | string | 예 |  값: WARN, ERROR |
| `template` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `before` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `after` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `before_seen` | integer | 예 | 이 키가 나타난 패치 전 고른 공정 수(-307, 개별 변화: 0이면 전에는 어느 고른 공정에도 없었음) |
| `after_seen` | integer | 예 | 이 키가 나타난 패치 후 고른 공정 수(-307) |
| `before_per_process` | number | 예 | before / 패치 전으로 고른 공정 수(-307) |
| `after_per_process` | number | 예 | after / 패치 후로 고른 공정 수(-307). change는 이 두 값으로 판정 |
| `change` | string | 예 | before_per_process·after_per_process(PROC+POST 전체 공정 기준)로 판정. 타입별 판정은 change_per_proc·change_per_post(-298) 값: added, removed, increased, decreased, same |
| `before_per_proc` | number / null | 예 | before / 패치 전으로 고른 공정 중 PROC 수. 고른 PROC가 없으면 null(-298·-307) |
| `after_per_proc` | number / null | 예 | after / 패치 후로 고른 공정 중 PROC 수. 없으면 null |
| `change_per_proc` | string / null | 예 | PROC당 값으로 판정한 변화. 어느 한쪽에 PROC가 없으면 null |
| `before_per_post` | number / null | 예 | before / 패치 전으로 고른 공정 중 POST 수. 고른 POST가 없으면 null(-298·-307) |
| `after_per_post` | number / null | 예 | after / 패치 후로 고른 공정 중 POST 수. 없으면 null |
| `change_per_post` | string / null | 예 | POST당 값으로 판정한 변화. 어느 한쪽에 POST가 없으면(POST 로그 미입력 등) null |

### `TobyRetrievalHistory`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `id_namespace` | string | 아니오 |  기본값: "analysis_snapshot" |
| `model_calls` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `tool_calls` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `calls` | TobyToolCall[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `rows_scanned_total` | integer / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `raw_returned_total` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `model_visible_raw_count` | integer / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `final_input_raw_count` | integer / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `pending_queries` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `stopped_by_model` | boolean | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `TobyToolArguments`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `execution_id` | integer / null | 아니오 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `event_id` | integer / null | 아니오 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `event_ids` | integer[] / null | 아니오 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `relation` | string / null | 아니오 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `cursor` | integer / null | 아니오 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `before_seconds` | integer / null | 아니오 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `after_seconds` | integer / null | 아니오 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `module` | string / null | 아니오 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `metric` | string / null | 아니오 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `TobyToolCall`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `round` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `tool` | string | 예 |  값: get_process_inventory, get_execution_context, get_events_around, get_normal_comparison, get_parameter_history, open_events, unsupported_tool |
| `arguments` | TobyToolArguments | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `arguments_omitted` | boolean | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `status` | string | 예 |  값: succeeded, failed, skipped |
| `error_code` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `scope` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `start_ts` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `end_ts` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `includes_other_processes` | boolean / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `rows_scanned` | integer / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `candidate_count` | integer / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `raw_returned` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `effective_cursor` | integer / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `next_cursor` | integer / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `unread_next_page` | boolean | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `TobyInputQuality`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `unpositioned_count` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `samples` | TobyUnpositionedSource[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `samples_truncated` | boolean | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `TobyUnpositionedSource`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `event_id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `source_root` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `source_file` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `line_no` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `missing_fields` | string[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `raw_excerpt` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `raw_truncated` | boolean | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `previous` | TobyFileNeighbor / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `following` | TobyFileNeighbor / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `association` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `TobyFileNeighbor`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `event_id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `line_no` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `ts` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `TrialLines`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `lines` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `unparsed` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `partial` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `FullTrial`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `files` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `checked_files` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `lines` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `unparsed_lines` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `partial_lines` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `failed_files` | object | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `pair_statuses` | object | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `missing_metadata` | object | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `examples` | object | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `failure_event_ids` | object | 아니오 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `failure_ids_truncated` | object | 아니오 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `failure_fingerprints` | object | 아니오 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `kind_lines` | object | 아니오 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `can_approve` | boolean | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `file_captures` | object | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `TobyDeviationMetric`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `item_id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `target` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `occurrence` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `comparison_scope` | string | 예 |  값: elapsed_between_recorded_boundaries, function_execution_mean |
| `unit` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `observed` | number / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `baseline_mean` | number / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `baseline_lower` | number / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `baseline_upper` | number / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `change_percent` | number / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `readings` | integer / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `summary` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `evidence_event_ids` | string[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `evidence_truncated` | boolean | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `TobyDeviationExplanation`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `item_id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `status` | string | 예 |  값: log_supported, possible, unknown |
| `deviation_role` | string | 예 |  값: possible_cause, possible_consequence, undetermined |
| `explanation` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `supporting_event_ids` | string[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `counter_event_ids` | string[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `review_status` | string | 아니오 |  값: reviewed, not_reviewed, failed 기본값: "reviewed" |

### `TobySelectedObservation`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `rule_id` | string | 예 |  값: duration_deviation, parameter_out_of_range |
| `baseline_id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `baseline_version` | integer / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `evidence_event_ids` | string[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `items_truncated` | boolean | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `evidence_truncated` | boolean | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `metrics` | TobyDeviationMetric[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `explanations` | TobyDeviationExplanation[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `batch_summary` | TobyDeviationBatchSummary / null | 아니오 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `TobyDeviationBatchSummary`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `total_items` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `displayed_items` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `group_count` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `reviewed_items` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `failed_items` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `not_reviewed_items` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `extra_calls` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `stop_reason` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `BaselineSelection`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `profile_version` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `module_id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `recipe` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `process_type` | string | 예 |  값: PROC, POST |
| `samples` | TrainingSample[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `BaselineParameterCandidate`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `key` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `units` | string[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `sample_count` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `observation_count` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `sample_refs` | Citation[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `selectable` | boolean | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `reason` | string / null | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `BaselineParameters`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `profile_version` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `module_id` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `recipe` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `process_type` | string | 예 |  값: PROC, POST |
| `candidates` | BaselineParameterCandidate[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `total_candidates` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `truncated` | boolean | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `IncidentBin`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `start` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `end` | string | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `count` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `IncidentHistogram`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `bins` | IncidentBin[] | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `untimed_count` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |

### `IncidentClassificationCounts`

| 필드 | 타입 | 필수 | 설명/기본값 |
| --- | --- | --- | --- |
| `all` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `unclassified` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `core_error` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `anomaly` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `related_alarm` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
| `reference_alarm` | integer | 예 | 이름대로의 값. 중첩 타입은 해당 DTO 참조. |
