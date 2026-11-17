# SHERLOG 경로·날짜·파일 카탈로그 API

> S15P31B107-68 · 2026-11-02 -252 MR !162 dev e8b230c 병합·-254 FE dev 3de8eb1 병합 · BE 1 / DATA / FE 1 연동

2026-11-05 · S15P31B107-294: `listCatalogFiles`에 선택 `source=module|alarm`을 추가했다. 기본 모듈 조회와 응답 DTO는 유지하며, 별도 설비 알람 경로의 표본은 `source=alarm`으로 조회한다. BE 구현·검증과 FE 목록 연결·실제 LLM 검증은 구분한다.

등록된 모듈의 실제 경로·날짜·파일 목록은 메타데이터로 확인한다. 등록 전 후보 API는 제한된 로그 머리 표본에서 이름과 파일·행 근거를 읽는다. [API 계약](api/API_CONTRACT.json)과 [설정 API](SETTINGS_API.md)를 따른다. discoverModules의 생성 타입·고정 IPC는 반영했으며 새 탐색 흐름의 FE 후보 확인·다중 등록은 -254에서 dev에 병합됐다([FE 검증 범위](MODULE_DISCOVERY_FRONTEND.md)).

## 제공하는 동작

| operationId / 경로 | 입력 | 결과 |
| --- | --- | --- |
| checkModule · POST /api/modules/check | module_id 쿼리, 본문 없음 | 현재 경로의 available/denied/missing/error, UTC checked_at |
| inferPathTemplate · POST /api/modules/path-template | 쿼리 없음, selected_path/target_date JSON | 날짜 자리 후보와 matched/ambiguous/not_found |
| discoverModules · POST /api/modules/discover | 쿼리 없음, selected_path/선택 target_date/선택 recent JSON | DATA 모듈 후보·날짜·로그 속 PM 이름과 근거, found/no_modules/date_missing/no_dates |
| findPmCandidates · POST /api/modules/pm-candidates | 쿼리 없음, path_template/target_date/선택 profile_version JSON | 등록 전 로그 표본의 PM 이름 후보와 파일명·행 번호 근거, single/multiple/none |
| listLogDates · GET /api/modules/dates | module_id, month=YYYYMM, limit/cursor | 실제 월의 날짜와 완료 full 분석 존재 여부 |
| listCatalogFiles · GET /api/modules/files | module_id, target_date=YYYYMMDD, 선택 source=module(기본)/alarm, profile_version, limit/cursor | 선택 출처의 DATA LogFile 목록, 같은 snapshot의 total_files |

세션/Host/Origin·오류/request_id는 기존 API와 같다. 알려지지 않은 쿼리·중복 쿼리·GET/접근 확인의 본문을 거부한다. limit는 기본 100, 정수 1~500이다. 날짜는 형식과 실제 달력을 확인하며 윤년·월말을 구분한다. 응답은 Cache-Control: no-store다.

## 경로 확인과 최초 등록

날짜 조회·파일 조회·접근 확인의 모듈 식별자는 [설정](SETTINGS_API.md#모듈-식별)의 **module_id**다. PM 이름·별칭은 다른 설비와 겹칠 수 있어 입력으로 받지 않으며, 모르는 값은 404다. AccessCheck.module_id는 요청 값을 그대로 돌려주고 LogFile.source_root는 모듈 조회에서 로그에 적힌 PM 이름, 알람 조회에서 고정 `alarm`이다. 완료 분석 여부(analyzed)는 module_id로 찾으므로 경로·이름을 바꿔도 이어지고, 다른 설비의 동명 PM 작업은 섞이지 않는다.

checkModule은 DATA root_dir, 즉 **날짜 자리 앞의 기준 폴더**를 현재 Windows 사용자 권한으로 다시 검사한다. 이 폴더를 읽을 수 있다는 결과가 모든 날짜·하위 파일의 접근 성공까지 보장하지는 않는다. 권한 거부와 루트 없음은 성공한 AccessCheck의 denied/missing 상태다. 목록 API에서 같은 오류가 나면 빈 items로 바꾸지 않고 HTTP 오류로 반환한다. 접근 결과는 Settings에 저장하지 않는다.

최초 inferPathTemplate은 모듈 등록 전에 쓰므로 모듈을 받지 않는다. Electron이 선택한 실제 절대 경로를 받고, 유효한 target_date 문자열이 나타나는 위치마다 하나씩 {날짜}로 바꾼 후보를 만든다. 날짜 자리가 둘 이상이면 ambiguous이며 자동 선택·설정 저장을 하지 않는다. 위치를 찾지 못하면 not_found다. 후보는 최대 20개이고 초과는 422다. 상대/장치/URI/계정 포함 경로·MOCK 표시 경로·이미 자리표시자가 있는 입력은 거부한다. 실제 경로의 존재/접근도 확인한다.

예: `D:\EQLog\20261006\PM1` → `D:\EQLog\{날짜}\PM1`. 같은 날짜가 상위·하위 이름에 모두 있으면 두 후보 중 사용자가 선택해 Settings PUT으로 저장한다. 등록된 원문 UNC는 허용하며 자격증명을 요청 본문으로 받지 않는다. Linux 개발/CI의 절대 로컬 경로도 지원한다.

### 로그 루트의 모듈 후보 (등록 전, -252)

`discoverModules · POST /api/modules/discover`는 등록된 module_id나 승인 프로파일 없이 로그 루트에서 모듈 후보를 찾는다. 요청은 `selected_path`(실제 절대 경로), 선택 `target_date`(YYYYMMDD, null 허용), 선택 `recent`(양의 정수, 기본 30)다. `recent`는 달력상 30일이 아니라 최신 날짜 폴더 개수다. 날짜를 지정하면 그 날짜만, 날짜 폴더 자체를 고르면 DATA가 부모를 루트로 판단해 해당 날짜만 본다.

```json
{"selected_path":"D:\\EQLog","recent":30}
```

응답은 DATA `discover_modules`의 필드와 값을 그대로 준다. `state`, `root`, `date_count`, `oldest_date`, `newest_date`, `scanned_dates`, `modules`, `sampled_files`, `sampled_lines`를 포함한다. 각 modules 항목은 `folder`(날짜 바로 아래 로그면 null), `path_template`, `first_date`, `last_date`, `date_count`, `log_names`다. log_names는 원문 PM 이름·line_count·최대 3개 source_file/line_no 근거다. 폴더 PM1과 로그 속 Module1을 합치거나 이름을 바꾸지 않는다.

| 결과 | 의미 |
| --- | --- |
| 200 found | 모듈 후보가 있음. 자동 등록하지 않고 사용자가 확인한 뒤 Settings PUT |
| 200 no_dates | 루트에 유효한 날짜 폴더 없음 |
| 200 no_modules | 날짜 폴더는 있지만 후보 없음 |
| 200 date_missing | 요청 날짜의 폴더 없음 |
| 404 ROOT_NOT_FOUND | 작업자의 FileNotFoundError. 루트 자체가 없으며 빈 성공으로 바꾸지 않음 |
| 403 ROOT_ACCESS_DENIED | 작업자의 PermissionError |
| 503 ROOT_UNAVAILABLE | 그 밖 작업 오류. 원시 예외·경로·본문은 오류 응답에 넣지 않음 |
| 422 VALIDATION_ERROR | 상대/장치/URI/계정 포함·MOCK·자리표시자 경로, 잘못된 날짜/recent/추가 필드·쿼리 |

앱에 포함된 기본 DATA 프로파일을 별도 `module_discovery_worker.py`에서 읽는다. DATA 표본 한도(모듈마다 최신 파일 5개, 파일당 앞 64KiB 안의 50줄)를 유지한다. 공통 CatalogRunner의 프로세스 2개/5초/8MiB와 취소·종료 정리를 재사용하며 초과는 503이다. 설정/DB에 후보를 저장하지 않고 응답은 no-store다. 명시한 입력의 조회 결과이며 실제 설비 PC/공유 경로 성능 검증과 구분한다.

-254에서 FE 주 탐색 흐름을 discoverModules로 연결했다. `inferPathTemplate`·`findPmCandidates`는 기존 어댑터·수동 입력/호환 경로에 남아 있으므로 유지하며, 삭제는 별도 호출자 점검 뒤 진행한다. 현재 API 40/42개와 생성 bridge 40개는 dev 반영 상태다.

-252 당시 검증(2026-11-02): 기준 dev 4a39a66 반영 후 신규 탐색·기존 카탈로그·공통 API·생성기 벤치 111개 통과. 실제 자식 작업자 결과와 DATA 직접 호출의 필드/값을 대조했고, 빈 후보 3개 상태·최근 30개 기본값·오류 코드/원시 문자열 비노출·시간 초과 회수·미등록 설정 무변경을 확인했다. 계약 42개 operation(당시 브랜치 구현 40개, 현재 dev 반영)·생성 타입 검사, FE 모델 208개·IPC 16개·실제 Node→Python→DATA 작업자 연동 1개·Electron 타입/빌드·Windows 번들 회귀 8개도 통과했다. 이 당시 BE 검증과 이후 -254의 FE 검증은 구분하며, 실제 설비 PC 측정은 여전히 후속이다.

### PM 이름 후보 (등록 전)

PM 이름은 로그에 적힌 그대로여야 로그를 찾을 수 있다. 사용자가 이름을 타이핑하지 않도록 `findPmCandidates · POST /api/modules/pm-candidates`가 경로 틀의 실제 파일에서 이름을 읽어 후보로 준다. 쿼리는 없고 본문만 받는다.

```json
// 요청: inferPathTemplate에서 고른 경로 틀 + 날짜 (profile_version은 선택)
{"path_template": "D:\\EQ02\\{날짜}", "target_date": "20261006"}
// 응답 200
{"state": "single", "sampled_files": 3, "sampled_lines": 412,
 "candidates": [{"pm": "Module1", "line_count": 412,
   "evidence": [{"source_file": "20261006/sequence_16.log", "line_no": 1}]}]}
```

| 결과 | 의미 |
| --- | --- |
| 200 `single` | 후보 1개. 그래도 자동 등록하지 않는다. 사용자가 확인한 뒤 설비 식별번호와 함께 Settings PUT |
| 200 `multiple` | 후보 2개 이상(한 폴더에 여러 모듈 로그 등). 줄 수 내림차순으로 주며 사용자가 고른다 |
| 200 `none` | 읽은 줄에 이름이 없다. `sampled_files=0`이면 그 날짜에 파일이 없다는 뜻이다 |
| 403 ROOT_ACCESS_DENIED / 404 ROOT_NOT_FOUND / 503 ROOT_UNAVAILABLE | 접근 실패. 카탈로그 목록 API와 같은 오류다. 빈 성공으로 바꾸지 않는다 |
| 404 RESOURCE_NOT_FOUND / 422 | 모르는 profile_version / 잘못된 경로 틀·날짜·쿼리 |

- **표본 한도:** 파일 이름순 최대 20개, 파일마다 앞 256KiB 안의 앞 200줄. 파일 본문은 이 API에서만, 분리 작업자 안에서 읽는다. 결과는 저장하지 않는다.
- **이름 읽기:** 프로파일의 줄 머리 정규식 `module` 그룹 값이다. 이름 규칙에 맞는 파일은 그 종류의 머리만, 분류되지 않는 파일은 모든 머리를 시도한다. `profile_version`이 없으면 새 모듈에 승인 프로파일이 아직 없을 수 있으므로 앱에 포함된 기본 프로파일(`parsing/profiles/dummy_etch.json`, 명세서의 `[시각][모듈]` 머리)을 쓴다.
- **값은 원문 그대로:** 공백·대소문자를 바꾸지 않는다. `PM2`와 끝에 공백이 붙은 이름은 다른 후보다. 근거 행 번호는 파싱 엔진과 같은 물리 행 번호(`\n` 기준)다.
- **중복 판정은 저장 때:** 같은 설비에 이미 있는 이름인지는 Settings PUT이 검사한다(422).

## 파일·날짜의 의미

### 프로파일 표본의 모듈·알람 출처 선택 (-294)

새 엔드포인트 대신 기존 `listCatalogFiles`의 선택 쿼리 `source`를 사용한다. `module`(생략 시 기본)은 선택 모듈의 `root.path_template`, `alarm`은 그 모듈의 `alarm_root`(-234, 알람은 PM마다 하나), 없으면 그 모듈의 `equipment_id`로 찾은 `settings.alarm_roots[equipment_id]`만 조회한다. 설비 ID·PM 이름·절대 경로를 `source` 값으로 받지 않는다. 다른 설비의 알람을 합치거나 요청 중 설정을 바꾸지 않는다. 날짜 폴더 형식과 `{날짜}.log`처럼 날짜별 단일 파일 형식을 모두 지원한다.

```ts
// 고정 Electron bridge의 기존 operationId를 그대로 사용한다.
const moduleFiles = await window.sherlog.backend.listCatalogFiles({
  query: { module_id, target_date, source: 'module', limit: 100 }
})
const alarmFiles = await window.sherlog.backend.listCatalogFiles({
  query: { module_id, target_date, source: 'alarm', limit: 100 }
})
```

두 응답은 기존 `LogFilePage`이며 **각 출처별** `items/page/total_files`다. 예를 들어 모듈 106개는 첫 페이지 100개·다음 6개, 알람 1개는 별도 요청의 1개다. 각 목록의 커서와 선택 참조를 별도로 보관한다. 모듈의 커서를 알람 요청에 사용하거나 반대로 사용하면 400이다. 두 요청이 같은 시점의 통합 snapshot이라는 보장은 없으며, 한 출처의 실패를 다른 목록의 성공으로 덮지 않는다. 날짜 목록과 checkModule의 범위는 기존 모듈 경로 그대로다.

| 알람 조회 결과 | HTTP / 코드 |
| --- | --- |
| 선택 모듈의 설비에 알람 경로 미등록 | 409 `ALARM_ROOT_NOT_CONFIGURED` |
| 등록 기준 폴더는 있으나 대상 날짜 폴더/파일 없음 | 200, `items=[]`, `total_files=0` |
| 등록 기준 폴더 자체 없음 | 404 `ROOT_NOT_FOUND` |
| 실제 목록·메타데이터 접근 거부 | 403 `ROOT_ACCESS_DENIED` |
| 그 밖의 경로/작업자 실패 | 503 `ROOT_UNAVAILABLE` |
| 기존 커서의 설정·루트·파일 변경/등록 해제 | 409 `CURSOR_STALE` |

모르는 module_id/profile_version은 기존 404 `RESOURCE_NOT_FOUND`다. 시간/크기·동시 작업 한도와 취소는 기존 오류를 유지한다. 목록은 파일 본문을 읽지 않으므로 메타데이터 조회 성공이 본문 읽기 권한을 보장하지 않는다. 파일 본문만 거부된 경우 목록은 200일 수 있고 `proposeProfile`의 표본 접근 검사에서 403으로 거부한다.

프로파일 미지정 시 알람 목록도 `log_type=null`이다. FE가 Alarm 표본으로 선택한 항목에 `log_type:'alarm'`을 명시하고 **반환된 `source_root:'alarm'`과 `source_file`을 바꾸지 않고** `proposeProfile.samples.files`로 넘긴다. `source_file`은 `20261006/alarm.log` 또는 `20261006.log`처럼 등록 루트의 기준 폴더에 대한 상대 경로다. 파일 이름에서 PM 이름·날짜 경로를 임의로 붙이거나 제거하지 않는다. [제안 계약](PROFILE_PROPOSALS_API.md#별도-알람-경로의-표본--294)을 따른다.

프로파일을 생략하면 **명시적으로 분류하지 않는다.** 모든 파일을 log_type=null, hour=null, is_process_file=false로 반환한다. 프로파일을 지정하면 DB의 DATA ParsingProfile로 파일 이름 규칙을 적용한다. 카탈로그에서는 draft/validated/approved 모두 조회 가능하며, 실제 분석에 필요한 approved 검사는 후속 작업 접수에서 수행한다.

프로파일을 적용했는데도 이름 규칙에 맞지 않는 파일은 log_type=null로 그대로 남긴다. 분류 미요청과 분류 실패는 요청의 profile_version 유무와 함께 표시해야 한다. LogFile 필드명·source_file의 슬래시·크기·mtime을 유지한다. total_files는 미분류 파일을 포함한 전체 열거 건수이며, 해당 페이지의 길이와 구분한다. first_ts/last_ts/recipes를 만들기 위해 원문을 읽지 않는다.

기준 폴더는 존재하지만 그날 폴더/파일이 없으면 정상적인 빈 목록·total_files=0이다. 기준 폴더 자체가 없거나 권한이 없거나 열거 중 오류가 나면 빈 성공으로 표시하지 않는다. 디렉터리 항목이나 경계가 조회 중 바뀐 경우도 성공한 부분 목록 대신 다시 조회하도록 알린다. 목록을 만든 직후 지워진 파일·날짜 폴더도 여기에 든다(404가 아니라 다시 조회, -103). 파일/날짜의 링크가 실제 기준 폴더 밖으로 나가면 접근 오류다.

날짜 목록은 DATA list_dates의 유효한 달력 날짜 중 요청 월만 반환한다. analyzed는 **같은 module_id·날짜에 completed full 작업이 하나라도 존재**하는지 DB에서 확인한다. process_index·다른 PM·단순 파일 존재를 분석 완료로 표시하지 않는다.

## 커서와 snapshot

첫 조회는 메타데이터만 완전히 열거하고 정렬한 뒤 snapshot을 만든다. total_files와 페이지는 이 목록에서 계산한다. 다음/이전 커서는 세션 수명 동안만 유효한 HMAC 서명 토큰이며 내부 ID/페이지 위치를 담는다. 경로·파일 내용·인증 비밀값을 담지 않는다.

- 같은 endpoint·module_id·날짜/월·profile_version·source·limit에서만 사용한다. source 생략과 module은 같다. 변조·다른 필터/출처/limit/세션은 400 INVALID_CURSOR다.
- 다음/이전 페이지 요청도 현재 설정·프로파일·파일 이름/크기/mtime/파일 식별 정보를 다시 확인한다. 목록/설정/분류 결과가 달라지거나 날짜의 analyzed 값이 바뀌면 409 CURSOR_STALE다.
- 만료는 최초 snapshot 생성 후 120초다. 캐시는 최대 16개·16MiB이며 오래된 항목부터 퇴출한다. 만료/퇴출도 409다. 처음부터 다시 조회한다.
- 느린 조회 중 설정이 바뀌거나 snapshot이 퇴출돼도 늦은 결과를 적용하지 않는다. 정상 페이지 사이의 파일 중복/누락 없이 같은 목록을 탐색한다.

운영체제의 파일시스템을 동결하는 기능은 아니다. 메타데이터 전후 대조로 관측한 변화를 거부한다. 원문 내용 해시는 만들지 않으므로 같은 파일의 내용과 모든 관측 메타데이터를 함께 원상 복구한 변경까지 탐지한다고 보장하지 않는다. 커서는 새 프로세스나 다른 앱 세션으로 넘기지 않는다.

## 공유 경로·취소·수명

파일시스템/파일 이름 정규식 작업은 별도 Python 자식 프로세스에서 수행한다. 앱당 최대 2개, 작업 실행 제한은 5초, 전송 결과 한도는 8MiB다. 화면의 10초 요청 제한 밖에서 도는 파일 목록(분석 작업의 파일 목록, 프로파일 표본 검증·AI 제안의 표본 날짜 목록)과 표본 검증의 읽기 확인은 30초다(-510). 초과 요청은 503 BUSY, 제한 시간/크기 초과는 503 QUERY_BUDGET_EXCEEDED다. 결과를 조용히 자르지 않는다. 파일 목록은 날짜 폴더를 `os.scandir`로 한 번 읽어 크기·수정 시각을 얻고 파일마다 stat·resolve하지 않는다. 폴더 목록의 수정 시각이 최근 2시간 안인 파일만 따로 크기를 묻는다(-550). Windows 폴더 목록은 설비가 쓰려고 열어 둔 파일의 크기·시각을 쓰는 쪽이 닫을 때까지 옛 값으로 주어, 그 값이면 분석 때 `SOURCE_CHANGED`로 실패한다. 읽기만 하는 핸들은 영향이 없다(11-11 실험). 예전처럼 오늘·어제 폴더 전체를 물으면 루프백에서 어제 폴더 2,228파일이 1.8~2.0초였고(지금 0.04초), Wi-Fi 공유에서는 15초~2분이 걸린다. 공유 경로(SMB)에서는 그 왕복이 파일 수만큼 늘어 루프백(`\\localhost\C$`)에서도 2천 개 남짓한 하루 폴더가 5초를 넘었다. 링크 파일만 따라가며 기준 폴더 밖을 가리키면 403이다. 달력 한 달(`dates`)은 그 달 날짜만 stat하고 그 결과를 식별값에 다시 쓴다(-549). Wi-Fi 공유에서는 2년 치 729개를 모두 stat해 한 달이 5초를 넘었다. 그래도 Wi-Fi 지연이 튀면 3~7초가 걸려 달력만 제한이 8초다(화면 요청 제한 10초 안). 앞뒤 비교에 쓰는 폴더 식별값에서 폴더 크기는 뺀다. SMB가 같은 폴더 크기를 0과 1,048,576으로 번갈아 주어, 목록·표본 검증·작업 접수가 가끔 409(`CURSOR_STALE`·`REVALIDATION_REQUIRED`)로 끊겼다. 폴더 변화는 수정 시각이 잡는다. 실제 설비 PC의 공유 경로 지연·대형 디렉터리 성능은 -89에서 측정해 조정한다.

HTTP 연결이 끊기면 진행 중 작업을 취소하고 자식을 종료·회수한다. 503 REQUEST_CANCELLED로 진단하며, 끊긴 클라이언트에 응답 전달을 보장하지 않는다. 앱 종료도 새 접수를 막고 생성 중인 자식까지 정리한 뒤 DB를 닫는다. 자식이 stdout을 채웠거나 프로세스 생성 도중 취소돼도 파이프/프로세스를 정리하며, 취소/시간 초과 결과는 snapshot에 넣지 않는다. Windows에는 콘솔 창을 띄우지 않는다.

현재는 Python 소스 실행 기준이다. -88 Windows 패키징에서는 catalog_worker.py와 parsing 의존성 포함 및 frozen 실행 파일의 worker 진입점을 함께 연결해야 한다. 이 작업에서 배포 패키지 검증을 완료한 것은 아니다.

## 오류와 후속 연동

| 상태 | 코드 / 의미 |
| --- | --- |
| 400 | INVALID_CURSOR: 변조·다른 세션/쿼리/limit의 커서 |
| 403 | ROOT_ACCESS_DENIED: OS 권한 거부·루트 밖 링크 |
| 404 | RESOURCE_NOT_FOUND: 모르는 module_id/프로파일, ROOT_NOT_FOUND: 기준 경로 없음 |
| 409 | CURSOR_STALE: 설정/프로파일/파일/페이지 snapshot 변경·만료 |
| 422 | VALIDATION_ERROR: 입력·달력/경로 형식, UNSUPPORTED_PROFILE: 파일 분류 규칙/메타데이터 형식 확인 필요 |
| 503 | BUSY·QUERY_BUDGET_EXCEEDED·ROOT_UNAVAILABLE·REQUEST_CANCELLED |

부분 열거 실패·OS 오류·프로파일 검증의 원시 메시지/경로/로그 본문은 ErrorResponse에 넣지 않는다. 등록 설정과 DB는 조회만 하며 테이블·컬럼을 추가하지 않는다.

DATA list_files는 같은 인자 순서에서 profile=None을 추가 지원한다. list_dates는 실제 달력 날짜만 반환하고, 두 함수는 stat/열거의 권한·부분 실패를 전파한다. [DATA 연동 안내](architecture/DATA_HANDOFF.md)도 갱신했다. FE는 요청 번호/AbortController로 이전 날짜/PM의 응답을 적용하지 않아야 한다. -69의 [프로파일 API](PROFILES_API.md)는 이 카탈로그의 파일 참조를 등록·편집·검증·승인에 연결한다. 내용 읽기는 명시적 프로파일 표본 검증에서만 수행하며 카탈로그 조회는 계속 메타데이터만 읽는다.

## 검증

2026-11-05 -294: Windows/Python 3.14.10에서 기존 카탈로그·알람 출처·프로파일 제안/검증/승인·공통 API 관련 **206개**를 통과했다(121.44초). 별도 날짜 폴더와 `{날짜}.log` 단일 파일의 반환 참조를 그대로 제안해 DATA 검증·미승인 저장을 확인했고, 동일 PM 이름의 설비 격리·106개 모듈 파일의 100/6 페이지·출처별 커서·등록 해제/파일 변경·실제 NTFS 날짜 폴더 열거 거부·본문만 거부된 알람 파일의 제안 403을 검사했다. AI 제공자는 합성 응답이며 실모델·실설비 검증은 아니다. 계약 회귀 15개·FE 타입/생성 bridge·Node bridge 23개도 통과했다. Node 검사는 샌드박스 기본 임시 폴더에서 실패한 뒤 작업용 임시 경로로 재실행해 통과한 결과다.

`tests/test_catalog_api.py`는 실제 HTTP·분리 작업자·합성 임시 파일로 최초 무프로파일/초안 분류·미분류 보존·날짜/이력·전체 개수·양방향 페이지·커서 범위/변경/만료/퇴출·경로 후보·취소/지연 결과를 검증한다. worker 직접 검증에서는 로그 open을 막고도 메타데이터 조회가 되는지 확인하고 부분 열거 오류를 주입한다. 느린 공유 경로는 대기하는 실제 자식 프로세스로 모사해 timeout/중복 접수/연결 취소/생성 중 종료를 검사한다. 실제 SMB 장애나 배포 PC 성능을 검증한 것으로 표시하지 않는다. 실제 loopback 프로세스 검증도 설정 저장 후 무프로파일 파일 목록을 호출한다.
