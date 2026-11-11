# 프로파일 등록·검증·승인 API

2026-11-10 로컬 후속: AI 프로파일의 전체 기간90% 부분 허용과 개선 정체 시 최선 결과 반환을 적용한다. `full_trial.can_approve`는 완벽한 파싱을 뜻하지 않는다. 미파싱/부분 파싱 수와 `PARTIAL_PROFILE_ACCEPTED` 경고를 함께 확인한다. 사용자 승인·최신 원문 서명·파일/메타데이터 검사는 유지하며, `generation.selection`에 선택 회차·중단 이유·비율을 제공한다. [정확한 조건과 검증](PROFILE_PARTIAL_ACCEPTANCE_2026-11-10.md)을 따른다. 아래 이전 기록 중 전부 통과를 요구하는 설명은 이번 정책으로 대체된다.

> 2026-10-27 · S15P31B107-69 · Python 3.12 · BE 1 이어진

수동 프로파일을 등록하고 합성 또는 사용자가 등록한 로그 표본으로 검증한 뒤 승인한다. [설정 API](SETTINGS_API.md)의 모듈(module_id)·설비별 루트와 [카탈로그 API](CATALOG_API.md)의 파일 참조를 사용한다. HTTP는 기존 로컬 세션·Host·Origin 정책을 따른다. -70은 [AI 후보 제안 BE 연동](PROFILE_PROPOSALS_API.md)을 제공한다. 실제 AI 제공자는 아직 없으며 기본 호출은 503이다. 실제 후보 생성 검증과 Electron HTTP 연결은 후속 작업이다.

> 2026-11-06 · S15P31B107-348: 앱(`default_profile=True`)은 실행 때 `dummy_etch.json`의 지금 버전이 없으면 '기본-vN'(승인)을 넣는다(다른 프로파일이 있어도). 이미 있는 행은 고치지 않는다. 목록 요약의 `builtin`은 앱 기본 프로파일이면 `latest`(가장 높은 버전) 또는 `previous`, 아니면 null이다. 판정은 이름 '기본' + 승인 + 설명 '앱 기본 프로파일.'로 한다(-310 행도 같은 설명).

> 2026-11-06 · S15P31B107-349: `deleteProfile`(DELETE /api/profiles/detail?profile_version=…, If-Match 필수, 204)은 프로파일 행 하나만 지운다(그 행의 검증·생성 기록 포함). 이 프로파일로 접수한 분석, 이 프로파일로 만든 정상 기준, 모듈의 기본 프로파일 지정, 앱 기본 프로파일의 최신 버전 중 하나라도 있으면 409 `PROFILE_IN_USE`로 거부하고 `error.details`에 이유별 field(`analysis_job`·`normal_baseline`·`modules`·`builtin`)와 건수를 담는다. 이전 기본 버전은 쓰이지 않으면 지울 수 있다. 설정 저장과 겹치지 않도록 설정 잠금 안에서 확인하고, 분석·정상 기준은 DB 외래 키(ON DELETE RESTRICT)가 한 번 더 막는다.

## 호출 순서

| 동작 | HTTP | 결과 |
| --- | --- | --- |
| listProfiles | GET /api/profiles?status=draft&limit=100 | 규칙 없는 요약 목록·snapshot 커서 |
| createProfile | POST /api/profiles | 수동 draft 등록, 201·Location·ETag |
| importProfile | POST /api/profiles/imports | Windows 7 도구(-551)의 AI 후보를 AI draft로 등록, 201·Location·ETag(-555) |
| getProfile | GET /api/profiles/detail?profile_version=… | ProfileRecord·ETag |
| replaceProfileDraft | PUT /api/profiles/draft?profile_version=… | 전체 규칙 교체·기존 검증 무효화 |
| validateProfile | POST /api/profiles/validate?profile_version=… | ProfileValidation·새 ETag |
| approveProfile | POST /api/profiles/approve?profile_version=… | 승인한 ProfileRecord·새 ETag |
| deleteProfile | DELETE /api/profiles/detail?profile_version=… | 쓰이지 않는 프로파일 삭제, 204. 쓰이면 409 PROFILE_IN_USE(-349) |

등록·수정 본문은 `{"profile": ParsingProfile}`이다. 등록은 source=manual, status=draft만 허용한다. 수정은 draft 본문으로 보내며 name/version/source를 바꾸지 않는다. version_id를 재발급하거나 URL 경로 조각으로 분해하지 않는다. 상세·수정·검증·승인은 profile_version 쿼리를 사용하고 한글·슬래시·콜론도 URL 인코딩한다.

수정·검증·승인에는 직전 응답의 strong ETag를 If-Match로 보낸다. 누락은 428 IF_MATCH_REQUIRED, 불일치·약한 태그·와일드카드는 412 EDIT_CONFLICT다. 승인 POST에는 본문이 없다. 조회에는 본문을 받지 않으며 중복·미정의 쿼리를 거부한다. 모든 성공 응답은 Cache-Control: no-store다.

검증 본문 예시:

```json
{"selection":{"module_id":"<module_id>","target_date":"20261006"},"allow_alarm_unavailable":false}
```

allow_alarm_unavailable은 명시적으로 보내야 한다. 스키마의 false 기본 표시는 UI 초기값이며 서버가 사용자 수락을 추정하지 않는다. 날짜는 실제 달력 날짜여야 한다. selection은 module_id로 받고 근거에도 module_id를 남긴다. 같은 설비의 별칭만 파싱 때 줄 이름을 PM 이름으로 맞추는 데 쓴다.

## 표본과 원본 DATA 리포트

2026-11-04 보완: `report.log_types` 중 `verdict=partial`이 있으면 `warnings`에 `PARTIAL_PARSE_COVERAGE`를 추가한다. 원본 전체가 아니라 대표 파일·파일당 최대200줄을 검사한 결과이며 기존 승인 적격 정책은 유지한다. 미등록 메시지는 원문과 관측 헤더를 `unparsed`로 보존한다. 오류 표현/ERROR 헤더 레벨을 활용한 후보 분리는 파싱 성공이나 자동 AI 분석 완료를 뜻하지 않는다. [구현·검증 범위](PROFILE_STAGED_RESULTS.md#공정-인자와-미등록-메시지-보완)를 따른다.

DATA `quick_check_files`로 표본 파일을 고른다: 종류·파일 이름 묶음(이름에서 숫자를 뗀 것)마다 가장 큰 파일 하나(종류당 최대 20개)와 종류를 모르는 파일 전부다(-257). 종류마다 첫 파일 하나만 고르던 때는 submodule이 늘 공정 파일이라 함수 줄을 확인하지 못했다. 고르는 파일이 바뀌어 표본 서명이 달라지므로, 이 변경 전에 검증만 하고 승인하지 않은 프로파일은 승인 전에 다시 검증해야 한다(승인된 프로파일은 그대로). 미분류 파일은 내용을 읽지 않고 unknown_files에 남긴다. 전용 alarm_root가 있으면 Alarm은 그 루트만 사용한다. PM 루트의 Sequence/Submodule을 전용 Alarm 루트의 파일로 대체하지 않는다.

`check_profile(..., max_lines=200, workers=2)`를 호출한다. 파일마다 처음 200개 물리 행까지만 읽는다. ProfileReport의 unknown_files·failed_files·review·shadowed_by·미매칭/시각 예시 등 DATA 필드를 삭제하거나 새 이름으로 바꾸지 않는다. 리포트의 total은 표본에서 DATA가 계산한 수치다. 전체 파일 행 수나 전체 파싱 성공률로 표시하지 않는다. files의 size/mtime도 전체 행 수를 뜻하지 않는다.

DATA can_proceed가 참이어도 Sequence/Submodule 종류가 없거나 verdict=none이면 승인할 수 없다. Alarm만 미관측·읽기 실패한 경우는 allow_alarm_unavailable=true로 검증한 사용자 수락이 필요하다. DATA의 원래 can_proceed는 그대로 반환하며 별도의 warnings와 저장 상태로 이 조건을 구분한다. 검증 실패도 리포트를 저장하고 draft를 유지하므로 검토 후 수정할 수 있다.

전용 Alarm 루트 장애는 ALARM_ROOT_UNAVAILABLE, Alarm 미관측은 ALARM_UNAVAILABLE_NOT_ACCEPTED 또는 ALARM_UNAVAILABLE_ACCEPTED로 표시한다. Sequence/Submodule 루트 장애는 오류 응답이다. 0개 파일이나 성공률 100%로 바꾸지 않는다.

## 승인과 불변 저장

검증 전후에 규칙·설정 ETag·열거 범위·표본 식별 정보를 대조한다. 승인은 저장된 검증 범위를 다시 열거하고 선택 표본을 실제로 열어 읽기 권한을 확인한다. 확인 과정에서 본문은 읽지 않는다. size/mtime_ns·장치/파일 ID·mode/ctime_ns·경로 경계가 달라지면 409 REVALIDATION_REQUIRED로 다시 검증하도록 한다. 콘텐츠 해시나 전체 파일 재파싱은 하지 않으며 검사 직후 외부 프로그램이 파일을 바꾸는 것까지 잠금으로 차단하지 않는다.

정상 검증은 validated, 승인 API만 approved로 바꾼다. approved 규칙은 수정할 수 없고 새 version으로 등록해야 한다. 승인된 프로파일을 다시 검증하면 새 리포트만 반환한다. 과거 profile_json·validation_json·generation_json과 ETag를 유지해 승인 근거를 보존한다. 현재 ETag로 이미 승인된 프로파일을 다시 승인하면 저장값을 그대로 반환하며 새 파일 검증이 수행된 것으로 해석하지 않는다.

parsing_profile의 기존 4개 컬럼만 사용한다. name/version/status/source는 profile_json의 DATA 값 한 번만 저장하고, profile_version은 DATA version_id다. validation_json에는 공개 ProfileValidation과 내부 `_approval` 검증 증명(format·규칙/설정/파일 서명·max_lines)을 저장한다. 내부 증명은 응답에 노출하지 않는다. 편집 시 validation_json을 비우고 draft로 돌아간다. generation_json은 보존하며 공개 generation에는 모델·프롬프트 버전·표본 참조·선정 이유·usage·생성 시각만 허용하고 키·토큰·원시 프롬프트/응답 필드는 제거한다.

검증·승인은 파일 I/O를 끝낸 후 settings.guard→DB writer 순서로 설정/ETag를 재확인하고 짧은 트랜잭션으로 저장한다. 경합한 편집은 412로 중단한다. 접수된 원자적 커밋은 연결 취소가 와도 끝날 때까지 기다려 DB 종료와 겹치지 않게 한다.

## 시간 제한·목록·종료

내용 검증은 전역 1개, DATA 자식 작업자는 최대 2개다. 파일당 30초 실패는 DATA failed_files에 남고 전체 내용 검증 60초 초과는 503 QUERY_BUDGET_EXCEEDED다. 메타데이터/권한 조회는 기존 카탈로그의 2개 제한을 공유한다. 표본 날짜의 파일 목록과 읽기 확인은 공유 경로를 위해 30초까지 기다린다(-510, 그 밖 카탈로그 조회는 5초). 중복 내용 검증은 503 BUSY다.

DATA check_profile/run_jobs에 선택적 cancel_event와 mp_context를 추가했다. HTTP 검증은 spawn 컨텍스트를 명시해 스레드에서 fork하지 않는다. 취소 시 최대 50ms 간격으로 확인하고 기존 finally에서 자식 프로세스를 종료·join한다. HTTP 연결 취소·lifespan 종료는 검증 스레드와 소유한 프로세스 정리를 기다린 뒤 DB를 닫는다. frozen Windows 패키지(-88)와 실제 SMB/배포 PC 성능(-89)은 별도 검증한다.

목록은 name/version/version_id 순으로 정렬하고 limit=1..500(기본 100), status 필터, 양방향 커서를 지원한다. 카탈로그와 같은 세션 범위 서명·TTL 120초·16개/16MiB snapshot 한도를 쓴다. 필터·limit가 다른 커서는 400, 요약 내용 변경·만료·퇴출은 409 CURSOR_STALE이다. 목록 can_proceed는 저장된 검증 리포트 값이며 현재 파일로 재검증한 표시가 아니다.

## 검증

`backend/tests/test_profiles_api.py`는 합성 임시 파일·HTTP·실제 SQLite·DATA 자식 프로세스로 등록→검증→승인, ETag 경합, 승인 불변성, 200행 상한, 필수 종류/Alarm 수락, 파일 교체·추가·권한/설정 변경, 검증 중 변경, timeout 리포트, 취소와 자식 정리, generation 필터, 페이지·입력 오류를 검증한다. 실제 설비 로그·API 키·사용자 DB를 사용하지 않는다. 전체 계약·회귀 명령은 [API 참고](api/README.md)를 따른다.

## AI 생성 프로파일 전체 기간 승인 검증 (2026-11-06)

`POST /api/profiles/validate`에 `full: true`를 보내면 같은 선택 날짜의 모든 파일을 끝까지 시험 파싱한다. 기존 `report`는 대표 파일의 앞 200줄 표본이며, 새 `full_trial`은 전체 파일 수·검사 줄 수·미파싱/부분 파싱·읽기 실패·Run–End 짝·PROC 시작 메타데이터 누락을 구분해 반환한다. `file_captures`는 시간·모듈 파일명 캡처의 있음/없음 건수를 별도로 보여주며, 날짜별 파일처럼 캡처가 불필요한 형식도 있으므로 단독 실패 판정에 쓰지 않는다. 파일과 설정을 다시 확인하는 승인 서명도 전체 범위 기준으로 저장한다. AI 생성 프로파일(`source=llm`)은 `full_trial.can_approve=true`인 최신 검증이 있어야 승인된다. 실행 짝 이상은 실제 장애일 수 있으므로 자동 오류로 단정하지 않고 경고와 원문 ID를 보여준다. 승인 API는 동일 파일·설정 서명을 다시 검사한다. 수동 프로파일은 기존 빠른 검증 절차를 사용할 수 있다.

AI 생성의 전체 기간 시험 파싱은 실패할 때마다 `unparsed_lines`·`partial_lines`·필수 메타데이터 누락 건수와 실패 이벤트 ID를 회차별로 기록한다. 이벤트 ID는 실패 종류별 최대 1,000개를 보존하고 넘친 건수는 `failure_ids_truncated`로 표시한다. 전체 실패 ID의 `failure_fingerprints`도 남겨 표본으로 보존한 1,000개 밖의 변화까지 회차별로 비교할 수 있다. 최종 실패 시 요청 ID에 연결된 로컬 `profile-failures/<request_id>.json`의 `full_trial_attempts`에서 회차별 반복 실패를 확인할 수 있다. 성공한 프로파일에는 같은 이력이 내부 `generation_json.full_trial_attempts`로 저장된다. 원문 본문이나 LLM 응답은 이 진단에 저장하지 않는다. 재시도는 실패한 로그 종류만 대상으로 하고, 해당 종류에서도 실패 표본의 규칙만 범위 지정 패치로 바꾼다. 이미 통과한 규칙은 서버가 보존하며 패치 뒤 표본·전체 기간을 다시 검증한다. AI 제공자가 범위 지정 수정을 지원하지 않으면 전체 프로파일을 새로 생성해 덮지 않고 실패를 반환한다.

전체 검사에서 파일이 `unknown_log_type`으로 남으면 어느 로그 종류의 규칙을 수정할지 검증된 근거가 없다. 이때는 5회 재시도를 반복하지 않고 첫 회차에서 중단하며, 요청 ID별 실패 기록의 파일을 **선택 표본에 넣고 종류를 지정**하도록 안내한다. 이것은 메시지 규칙 수정 경로와 구분한다.

AI 후보 생성 요청에는 선택적 `progress_id`(UUID)를 보낼 수 있다. `GET /api/profiles/proposals/progress?progress_id=...`는 파일 확인→표본 읽기→AI 입력 준비→세 로그 종류 생성→표본 검증→저장의 **완료된 단계**와 0~100%를 반환한다. LLM 응답 대기 시간의 예상 완료율은 아니므로 한 단계에서 퍼센트가 멈출 수 있다. 식별자가 다르면 다른 요청의 진행 상태를 반환하지 않는다. 생성 요청이 끝나면 성공 또는 실패 상태가 남고 새 요청이 시작되면 덮어쓴다.

기존 실행 중인 백엔드는 새 `full` 필드를 모른다. 빠른 검증은 `full`을 생략하고, 전체 기간 검증을 사용하려면 앱의 Python 분석 엔진을 재시작해야 한다. `VALIDATION_ERROR` 화면에는 서버 검사 영역과 요청 ID를 표시한다.


## Windows 7 도구 결과 가져오기 (-555)

2026-11-11 로컬 구현·검증, MR 전. 사내 LLM에 닿는 PC(Windows 7)에서 Windows 7 프로파일 도구(-551, `docs/WIN7_PROFILE_TOOL.md`)로 만든 후보를 앱 PC에 넣는다. 본문은 `{"profile": <도구의 profile.json>, "report": <도구의 report.json 또는 null>}`이다. `profile`은 status=draft, source=llm만 받고(수동 등록과 반대), 직렬화 1MiB·`report` 64KiB를 넘거나 정의되지 않은 필드·쿼리가 있으면 422 `VALIDATION_ERROR`, 같은 version_id는 409 `RESOURCE_IN_USE`다.

- 저장된 생성 기록은 `generation.imported = {from: 'win7_profile_tool', imported_at, tool_report}`뿐이다. `tool_report`에는 report의 `tool·pm·date·all_lines_parsed·selection·full_trial·full_trial_repairs·sample_validation·model·aggregate_usage`만 남기고, 키·프롬프트처럼 비공개 키는 조회 때 지운다. 앱이 직접 만든 AI 생성의 `selection`·`samples`·`attempts` 자리에 넣지 않으므로 도구가 주장한 수치가 이 앱이 확인한 값처럼 보이지 않는다.
- 검증·승인은 기존 API 그대로다. source=llm이므로 승인 전에 이 PC의 로그로 `validateProfile`(full=true)을 통과해야 하고, 전체 기간 90% 이상이면 `PARTIAL_PROFILE_ACCEPTED` 경고와 함께 승인할 수 있다. 같은 규칙을 수동 등록하면 지금처럼 모든 줄을 읽어야 승인된다.
- 화면: 파싱 기준의 '도구 결과 가져오기' 버튼(접근성 이름 'Windows 7 도구 결과 가져오기', 프로파일 선택 창에서는 '도구 결과')으로 profile.json과 report.json을 함께 고른다. 파일은 2MiB 이하 JSON이어야 하고, 거절 이유는 버튼 아래에 보인다. 가져오면 그 프로파일이 선택되고 표본 검사가 시작된다.

## 수동 입력 오류 위치 (-476)

2026-11-09 로컬 구현·검증, MR·dev 병합 전. `POST /api/profiles`와 `PUT /api/profiles/draft`의 422 `VALIDATION_ERROR`는 기존 `details`에 `body.profile.log_types[0].rules[0].regex` 같은 위치와 고정된 안내를 최대 8개 제공한다. 누락 항목은 필수 입력 안내, 정규식 컴파일 실패는 정규식 문법 안내, 그 밖의 모델 조건은 형식·규칙 조건 안내다. 모델 전체 조건은 관련 상위 위치까지만 표시할 수 있다.

허용된 모델 필드 이름과 배열 번호만 사용한다. Pydantic의 input/msg/ctx, 정규식 원문, 임의 사전 키는 응답에 포함하지 않는다. 다른 endpoint의 입력 오류 정책과 실제 정규식·저장·ETag 판정은 유지한다. 기존 ErrorDetail DTO 안의 보완이며 생성 타입과 API 계약 변경은 없다.
