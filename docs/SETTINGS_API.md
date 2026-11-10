# SHERLOG 설정 API

> S15P31B107-67 · 2026-10-27 · BE 1 / FE 1 연동 기준 · 2026-10-30 모듈 식별(설비 식별번호·PM 이름·module_id) 반영

모듈(설비 식별번호·PM 이름·별칭·로그 루트)·설비별 알람 루트·기본 프로파일/정상 기준·탐지/AI/보관 정책을 저장한다. [Settings 계약](api/API_CONTRACT.json), [실행 안내](BACKEND_SETUP.md), [SQLite 수명주기](architecture/SQLITE_RUNTIME.md)를 함께 따른다. 설정을 바꿔도 기존 작업의 config_json은 수정하지 않는다.

## 호출 순서

1. 부모 프로세스가 최초 결과 위치를 선택해 기동 JSON의 절대 `result_directory`로 전달한다. 로컬 고정 디스크에 DB를 연 뒤 같은 폴더의 `sherlog-settings.json`을 준비한다. 파일이 없을 때만 최초 설정을 저장한다.
2. 세션 헤더를 붙여 `GET /api/settings`를 호출한다. 응답은 Settings 본문과 따옴표를 포함한 strong `ETag`다. GET은 쿼리·본문을 받지 않는다.
3. 전체 Settings를 `PUT /api/settings`에 보내고 GET의 ETag를 `If-Match`에 그대로 넣는다. 성공하면 저장한 Settings와 새 ETag를 반환한다. 부분 patch는 제공하지 않는다.
4. 412이면 최신 설정을 읽고 사용자 변경을 다시 반영한다. 오래된 값을 강제로 덮어쓰지 않는다. 동일한 값을 다시 저장하면 ETag도 같다.

```python
# 실행 중인 자신 소유의 로컬 서버와 세션을 사용한다.
response = client.get('/api/settings')
response.raise_for_status()
settings = response.json()
settings['retention_count'] = 30
saved = client.put('/api/settings', json=settings, headers={'If-Match': response.headers['ETag']})
saved.raise_for_status()
```

If-Match 누락은 **428 IF_MATCH_REQUIRED**, 이전 값·weak·wildcard·여러 값/중복 헤더는 **412 EDIT_CONFLICT**다. 이 API는 GET이 반환한 단일 strong ETag만 편집 토큰으로 받는다. 세션·Host·Origin·request_id는 기존 로컬 API와 같은 규칙이다. 실제 Electron bridge와 화면 어댑터 연결은 후속 작업이다.

## 최초 설정과 검증

| 항목 | 최초 값 / 규칙 |
| --- | --- |
| modules / alarm_roots / default_module_id | `[]` / `{}` / `null`. 가상의 PM·경로·접근 성공을 만들지 않음 |
| missing_end_minutes / deviation_percent | 10분 / 5%. 유한 숫자이며 각각 >0 / 0~100 |
| max_evidence_lines | 100. 근거 줄 수는 정수 1~1000 |
| rules_version | `rules-demo-v1`. 현재 계약 예시의 식별자만 지원. 실제 탐지 엔진이나 미결정 업무 규칙(-22)의 구현 완료를 뜻하지 않음 |
| retention_count / remember_last_selection | 20 / true. 보존 건수는 양의 정수. 실제 보관 정리(-86), 성공한 full 작업 선택 반영(-71/-84)은 해당 실행기에서 연결 |
| 기본 선택 | default_module_id는 등록 모듈의 module_id 또는 null. 프로파일은 null 또는 DB에 등록된 approved 버전. 기준은 같은 모듈·기본 프로파일에 속한 ID만 허용 |

모든 키는 계약대로 필수이며 null 가능 여부를 구분한다. 추가 키·문자열 숫자·boolean 대신 정수·범위 밖 값·NaN/Infinity를 거부한다.

### 모듈 식별

모듈은 **설비 식별번호(equipment_id) + PM 이름(pm)** 으로 구분하고, 이력은 이름·경로와 분리된 **module_id**로 잇는다.

```json
{"module_id": null, "equipment_id": "EQ-01", "pm": "Module1", "aliases": ["PM6"],
 "root": {"path_template": "D:\\EQ01\\{날짜}\\Module1", "source_type": "REAL", "masking_scope": ""},
 "default_profile_version": null, "default_baselines": []}
```

| 규칙 | 동작 |
| --- | --- |
| module_id | 새 모듈은 `null`로 보내면 PUT 응답에 서버가 발급한 값이 온다. 이후 바뀌지 않는다. 이전 설정에 없던 값(클라이언트가 만든 값·삭제된 모듈의 값)은 **422** |
| equipment_id 변경 | 등록된 module_id의 설비를 바꾸면 **422**. 설비가 바뀌면 알람 귀속도 바뀌므로 삭제 후 새로 등록한다 |
| pm | 로그에 적힌 이름 그대로(대소문자 보존). **같은 설비 안의 중복은 422, 다른 설비의 동명 PM은 허용**. `alarm`은 작업 roots의 알람 키라 쓰지 않는다 |
| aliases | 같은 설비 로그의 다른 표기(예: 알람 로그의 `PM6`). 같은 설비의 PM 이름·다른 별칭과 겹치면 422. 다른 설비에는 영향 없음 |
| alarm_root (모듈) | -234: 이 모듈(PM)의 알람 로그 `RootConfig` 또는 `null`. 알람 로그는 PM마다 하나다(11-05 결정). 경로 검증은 모듈 root와 같다. 서버는 값이 없으면 `null`로 저장·응답한다 |
| alarm_roots | 이전 설정 호환 `{설비 식별번호: RootConfig}`. 모듈의 `alarm_root`가 `null`이면 그 설비의 값을 쓴다(카탈로그 `source=alarm`, 분석 실행 범위, 프로파일 검증·AI 표본 모두 같은 규칙). 등록된 설비가 아닌 키는 422. 기존 값은 지우거나 옮기지 않는다 |
| 이름·경로 변경 | module_id가 유지되므로 기존 작업·분석 날짜 표시·정상 기준이 그대로 이어진다. 과거 작업은 config_json의 당시 이름·경로로 표시한다 |

이름·별칭·공백뿐인 값·앞뒤 공백은 거부한다. 다른 API(카탈로그·작업·이력·프로파일)는 모듈을 **module_id로만** 받는다. 이름이나 별칭을 module_id 자리에 넣으면 404다. 별칭은 API 입력 해석에 쓰지 않고 파싱 때 같은 설비 로그의 줄 이름을 PM 이름으로 맞추는 데만 쓴다.

마지막 PM도 삭제할 수 있다(-351, 2026-11-06). -67의 **409 RESOURCE_IN_USE** 규칙을 풀어 첫 설치와 같이 빈 모듈 목록을 저장한다. 이때 `default_module_id`는 `null`이어야 하며, 지운 모듈을 가리키면 422 `VALIDATION_ERROR`(`default_module_id`)다. 승인되지 않은/없는 기본 프로파일은 **409 PROFILE_NOT_APPROVED**, 없거나 모듈·프로파일이 다른 기준은 **409 BASELINE_SCOPE_MISMATCH**다. 기준의 레시피·공정 유형과 실제 분석 대상의 일치는 작업 접수 때 추가 검사한다.

이전 형식(`pm_aliases`·`alarm_root`·`default_pm`)의 설정 파일과 user_version 1 DB는 자동 이전하지 않는다. 출시 전 로컬 더미 데이터뿐이라 2026-10-30 팀 결정으로 버렸다. 기동 시 SETTINGS_INVALID 또는 DB_UNSUPPORTED_VERSION이면 새 결과 폴더로 시작한다.

RootConfig는 `{날짜}` 한 개가 있는 절대 Windows 로컬/UNC 경로를 받는다. -304부터 `source_type`은 생략 시 일반 설비 로그 `REAL`, `masking_scope`는 생략 시 빈 문자열이다. 마스킹 설명은 선택이며 자동 마스킹을 수행하지 않는다. 신규 앱 입력은 모두 `REAL`을 사용한다. 이전 `REAL_MASKED`·`MENTOR_DUMMY`·`SYNTHETIC` 값은 기존 설정/이력 호환을 위해 그대로 읽고 저장하며 과거 분석 snapshot을 재분류하지 않는다. SQLite 스키마·DB 버전·자동 이전은 변경하지 않는다. 장치 경로·URI·계정/암호를 넣은 UNC·상위 이동·다른 자리표시자는 거부한다. Linux 개발/CI의 절대 로컬 경로도 지원한다. **설정 저장 시 로그 폴더를 열거나 접근 성공을 판정하지 않는다.** 경로가 바뀌어도 과거 available/checked_at을 재사용할 수 없으며, 해당 키 자체가 Settings에 없다. [카탈로그 API(-68)](CATALOG_API.md)는 현재 설정으로 접근을 새로 확인한다. 원문 UNC 허용과 결과 DB의 로컬 고정 디스크 제한을 구분한다.

## 결과 위치와 원자적 파일 저장

결과 위치는 DB를 열기 전 기동 인자로 처음 지정한다. PUT은 현재 소유한 결과 디렉터리와 같은 위치만 받는다. **실행 중 다른 폴더로 변경하면 빈 DB에서도 409 RESULT_DIRECTORY_CHANGE_REQUIRES_MIGRATION**이다. API가 DB를 이동하거나 실행 중 연결을 갈아 끼우지 않는다. 이력 없는 다른 최초 위치를 쓰려면 앱을 종료하고 그 위치로 기동한다. 기존 DB·설정 이전은 별도 마이그레이션 작업이다.

앱 수명주기의 설정 서비스 하나가 잠금 안에서 최신 파일 읽기 → ETag 대조 → 형식/참조 검사 → 임시 파일 쓰기·flush·fsync → 같은 폴더에서 os.replace를 수행한다. ETag는 저장 DTO의 정렬된 JSON 값에서 SHA-256으로 계산하며 DB 컬럼을 추가하지 않는다. 동시 편집은 한 요청만 성공하고 다른 요청은 412다. SQLite 소유 잠금은 다른 SHERLOG 프로세스가 같은 DB/설정 폴더를 동시에 소유하는 것도 차단한다.

교체 전 쓰기·동기화·권한·공간 오류는 **500 SETTINGS_WRITE_FAILED**이며 이전 파일과 ETag를 유지한다. 교체가 공개 시점이고 그 뒤 디렉터리 fsync는 지원 플랫폼에서 최선 노력으로 수행한다. 전원 손실의 모든 파일시스템 동작을 보장한 것은 아니다. 종료 도중 남은 `.sherlog-settings-*.tmp`는 설정으로 읽지 않는다. 앱 실행 중 외부 도구로 설정 파일을 편집하는 것은 서비스 잠금의 적용 대상이 아니다.

깨진 JSON·중복 JSON 키·잘못된 저장 DTO/참조는 **SETTINGS_INVALID**, 파일 유실·읽기 실패는 **SETTINGS_UNAVAILABLE**로 알린다. 기존 파일을 기본값으로 덮어쓰지 않는다. 기동 때 발견하면 ready를 출력하지 않고 시작을 중단하며, HTTP 요청 때 발견하면 공통 ErrorResponse로 반환한다. SQL·원문·키·입력 경로는 공개 오류에 포함하지 않는다. 파일의 심볼릭/하드 링크도 거부한다.

## 후속 모듈에서 사용하는 방법

`app.state.runtime.settings`가 앱의 SettingsService다. `get()`은 새 DTO와 ETag를 반환한다. `capture(module_id)`은 **새 작업에 쓸** equipment_id·pm·roots·pm_aliases·policy 조각을 독립 dict로 복사한다. 같은 조각을 만드는 함수는 `settings_service.find_module`·`module_scope`이며 작업·프로파일 서비스도 이것을 쓴다.

```python
fragment = runtime.settings.capture(module_id)
# fragment['equipment_id'], fragment['pm']: 접수 시점 이름(표시용 사본)
# fragment['roots'][fragment['pm']]에는 path_template/source_type/masking_scope가 있다.
# 그 설비의 알람 루트가 있으면 roots['alarm']도 포함한다.
# fragment['pm_aliases']는 같은 설비 모듈의 {별칭: PM 이름}뿐이다. 파싱 엔진에 그대로 넘긴다.
# -71/-84의 작업 생성자가 mode/baselines/관측 범위/동의 등을 더하고
# 실제 요청의 프로파일·권한을 재검증한 뒤 writer에 config_json으로 저장한다.
```

설정 경로·메타데이터는 새 작업 roots에 들어가며 log_file 컬럼을 추가하지 않는다. capture 이후 Settings를 바꾸거나 반환 dict를 수정해도 기존 복사본·이미 저장된 활성/과거 작업은 바뀌지 않는다. 이 API는 분석 작업이나 AI를 접수하지 않는다.

기본 참조를 지울 수 있는 후속 Repository는 **같은 서비스의 `guard` 안에서 설정 참조를 확인하고 DB 삭제를 수행**해야 한다. 잠금 순서는 settings guard → DB reader/writer다. 현재 서비스는 짧은 읽기 snapshot으로 기본 참조를 확인하고, 설정 파일 I/O를 SQLite writer 트랜잭션 안에 넣지 않는다. 앱 소유권이나 이 잠금을 우회하는 외부 DB 도구와의 원자적 참조 갱신까지 보장하지 않는다.

## 검증

`backend/tests/test_settings.py`는 실제 임시 파일·SQLite와 HTTP 요청으로 최초/재기동·ETag·동시 편집·중첩 DTO·module_id 발급/불변·설비 범위 PM/별칭 중복·다른 설비 동명 PM·설비별 알람 루트·기본 선택·루트 규칙·저장 오류 후 이전 값 보존·활성 작업 snapshot 보존을 검증한다. fsync의 ENOSPC와 replace의 EACCES를 주입하며 실제 디스크를 채우지 않는다. 실제 자식 프로세스 테스트는 설정 GET/PUT과 깨진 설정의 ready 미출력을 확인한다. 계약 검사는 실제 라우트, Settings/ModuleConfig/RootConfig/Policy의 전체 타입·필수·null·범위, If-Match·ETag를 대조한다.

## -367 접속 설정으로 AI 사용 판단

Policy의 `ai_enabled`를 제거했다. 새 API 응답·설정 저장·snapshot에는 포함하지 않는다. 예전 설정·snapshot·구버전 입력의 boolean 값은 읽을 때 버리며 다른 필드는 엄격하게 검증한다. AI 제공자가 구성되면 명시적 요청에서 사용한다. 암호화 접속값은 Electron 전용 저장소에 보관한다.
