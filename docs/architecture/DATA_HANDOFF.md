# DATA 연동 안내 — 담당별로 쓰는 법

> 작성일: 2026-10-26 · 작성: 금준영(DATA) · 관련 이슈: [S15P31B107-16](https://ssafy.atlassian.net/browse/S15P31B107-16), [S15P31B107-40](https://ssafy.atlassian.net/browse/S15P31B107-40), [S15P31B107-42](https://ssafy.atlassian.net/browse/S15P31B107-42)
> 자세한 이유와 결정 날짜: [DATA 파트 설계](DATA_ARCHITECTURE.md) · 저장 구조: [테이블 정의서](TABLE_DEFINITIONS.md) · API 계약: [API 개발 참고](../api/README.md)

DATA 출력을 쓰는 BE 1·BE 2·AI·FE가 처음 읽는 문서다. 무엇을 어떤 순서로 부르고, 무엇을 받고, 왜 그렇게 정했는지를 담당별로 모았다. 자세한 근거는 각 항목에 적은 설계 문서의 장을 본다.

## 0. 이 계약의 상태

- **형식은 코드가 기준이다.** 출력 모델은 [`backend/parsing/models.py`](../../backend/parsing/models.py)(`ParsedEvent`, `LogFile`, `DaySummary`, `FileState`, `ParseStats`), [`profile.py`](../../backend/parsing/profile.py)(`ParsingProfile`), [`validator.py`](../../backend/parsing/validator.py)(`ProfileReport`)다. 예시는 [`parsed_events.sample.jsonl`](../../backend/parsing/examples/parsed_events.sample.jsonl), [`profile_report.sample.json`](../../backend/parsing/examples/profile_report.sample.json)이다. 테스트가 예시와 더미 원문을 대조해, 예시는 항상 코드와 같다.
- **팀원 확인 없이 닫았다.** 출력 형식(-16), 검증 보고서 형식(-40), DB 조건 전달(-42)은 2026-10-26에 확인 절차 없이 닫았다(금준영 결정). 각 담당은 이 문서와 설계 문서를 보고 그대로 쓴다. 바꾸고 싶으면 DATA에 Jira 이슈나 MR을 올린다.
- **API 계약과 함께 움직인다.** 이 모델들의 JSON Schema는 [`docs/api/API_CONTRACT.json`](../api/API_CONTRACT.json)에 복사돼 있다. CI의 `api-contract` 작업이 둘이 다르면 실패한다. DATA 모델을 바꾸는 MR은 계약도 같이 고친다(7장).

## 1. 호출 순서 한눈에 보기

몇 년 치 로그를 매번 다 읽지 않으려고 세 단계로 나눴다(설계 4장). ①은 이름만 보고, ②는 공정 파일만 읽고, ③은 대상 날짜 하루(자정을 넘는 공정은 End까지)에 걸친 파일을 읽는다. 제품에서는 BE의 분석 실행기(-84, `backend/api/job_executor.py`의 `run_job`)가 아래 순서로 부른다([기본 분석 실행기](../JOB_EXECUTOR.md)). DATA 함수는 `FilePipeline`(`backend/api/file_pipeline.py`)과 카탈로그 작업자(`backend/api/catalog_worker.py`)가 부른다.

| 실행기 단계 | DATA 호출 | 하는 일 |
|---|---|---|
| 1. 공정 파일(②) | `list_files`를 대상 날짜와 다음 날에 부르고 `is_process_file`인 파일만 `parse_files` | 두 날짜의 PROC·POST 파일을 처음부터 읽어 저장한다 |
| 2. 대상 범위 | 없음(BE가 계산) | 저장된 공정 줄로 범위를 정한다(-183, `process_window`). 시작은 대상 날짜 00:00이다. 끝은 대상 날짜 끝(23:59:59.999999)과 다음 날 첫 공정 Run 직전의 마지막 공정 줄 중 늦은 쪽이다. 대상 날짜에 시각이 있는 공정 줄이 없으면 범위가 없다(`NO_PROCESS_RUNS`) |
| 3. 나머지 로그(③) | 루트마다(모듈·알람) `files_in_range(경로 틀, 시작, 끝, 프로파일, 루트)`를 부르고 `parse_files` | 범위에 걸친 sequence·Submodule 시간 파일과 날짜별 알람 파일을 읽어 저장한다. 1단계에서 읽은 공정 파일은 다시 읽지 않고, 그사이 크기·수정 시각이 바뀌었으면 `SOURCE_CHANGED`로 작업이 실패한다 |
| 4. 분석과 저장 | 없음 | 저장된 행으로 BE 2 분석(-180)을 돌리고 실행·사건을 저장한다 |

아래 예시는 위 순서를 DATA 함수만으로 옮긴 것이다.

```python
from parsing.catalog import files_in_range, list_files, root_dir
from parsing.profile import ParsingProfile
from parsing.runner import FileJob, parse_files

profile = ParsingProfile.model_validate_json(profile_text)   # 승인된 프로파일 한 버전
template = r"D:\EQLog\{날짜}\PM1"                            # 모듈 로그 경로 틀(FR-01). 폴더 이름 PM1은 로그 줄의 PM 이름과 다를 수 있다
pm = "Module1"                                               # 로그 줄에 적힌 PM 이름. source_root로도 쓴다

# 1. 공정 파일(②): 대상 날짜와 다음 날에서 공정 파일만. 기준 폴더에 못 닿으면 FileNotFoundError
process = [f for day in (date, next_date) for f in list_files(template, day, profile, pm) if f.is_process_file]
# process도 3단계처럼 FileJob으로 만들어 parse_files로 읽고 저장한다
# 2. BE가 저장한 공정 줄로 start_ts·end_ts를 정한다(위 표)
# 3. 나머지 로그(③): 그 범위에 걸친 파일. 알람 루트도 같은 함수로 따로 부른다
targets = files_in_range(template, start_ts, end_ts, profile, pm)
jobs = [FileJob(root_dir(template) / f.source_file, f, pm=pm) for f in targets]   # Windows에서 root_dir는 확장 경로(\\?\)라 260자를 넘는 파일도 열린다. 화면에 보일 땐 plain_path로 뗀다(-475)
for result in parse_files(jobs, profile, workers=4):         # 실행기는 혼자 돌면 작업자 4개(-552). 파일이 끝나는 순서대로 하나씩
    if result.error:                                         # 그 파일만 실패(일시 오류는 이미 한 번 더 해 본 뒤). 나머지는 계속된다
        ...                                                  # "timeout", "unknown_log_type", "작업자가 비정상 종료했다", "예외이름: 내용"
    else:
        result.read.events, result.read.stats, result.read.state   # ParsedEvent 목록, ParseStats, FileState
```

**실행기 밖에서 쓰는 DATA 함수**
- 모듈 찾기(-251): `discover_modules`(9장)
- 프로파일 빠른 확인(-69): `quick_check_files`로 고른 파일을 `check_profile`에 넘긴다(2장)
- 카탈로그 API(-68): `list_dates`·`list_files`(2장)
- `index_day`·`summarize_day`: 날짜 하나의 공정 줄과 날짜 화면 요약(`DaySummary`)이다. 지금 제품은 부르지 않는다. 실행기는 1단계에서 같은 공정 파일을 직접 읽고, 날짜 요약을 주는 API는 아직 없다(-245)

**알아 둘 것**
- **이름 구분:** `parsing.runner`(`parse_files`·`run_jobs`, DATA 문서의 "runner")는 파일 여러 개를 작업자 프로세스로 나눠 엔진을 돌리는 DATA 부품이다. 시간 제한·일시 오류 재시도(-256)가 여기 있다. BE의 분석 **실행기**(executor, -84)는 분석 작업 하나를 목록 → 파싱 → 저장 → 실행 복원 → 사건까지 진행하며, 그 안에서 runner를 부른다. DATA 문서는 runner를 "실행기"라고 부르지 않는다.
- **알람 로그:** 경로 틀이 파일이다(`D:\SCAMS\PM1_alarm\{날짜}.log`). `source_root`는 `"alarm"`이고 `FileJob`의 `pm`은 넘기지 않는다. PM을 줄에서 읽는다(설계 4.3). 알람 로그는 PM마다 하나다(11-05 결정, -234): 설정은 모듈마다 `alarm_root`를 두고, 없으면 그 설비의 이전 값(`alarm_roots`)을 쓴다. 분석 한 건은 그 모듈의 알람 경로 하나만 넘긴다.
- **다른 PM:** 경로 틀과 `source_root`·`pm`만 바꿔 같은 함수를 부른다(설계 4.2).
- **설비 범위(2026-10-30):** BE 설정은 모듈을 설비 식별번호 + PM 이름으로 구분하고 이력은 `module_id`로 잇는다. DATA에 넘기는 값은 그대로다. `pm`·`source_root`는 로그에 적힌 PM 이름이고, `pm_aliases`는 **같은 설비 모듈의 별칭만** 담은 `{별칭: PM 이름}`이며, 알람 경로는 그 모듈의 것(없으면 그 설비의 것)만 넘긴다. 다른 설비에 같은 이름의 PM이 있어도 한 작업은 한 설비만 읽으므로 엔진 동작은 바뀌지 않는다.
- **`start_ts`·`end_ts`:** ②의 공정 줄로 BE 실행기가 정한 하루 범위다(위 표 2단계, 설계 4장 "파일 경계"). 자정을 넘는 공정은 End까지 보고, 다음 날 첫 공정부터는 그 날짜의 분석이 다룬다. 11-03 -183 전에는 범위가 그날 첫 공정 줄부터 마지막 공정 줄까지여서, 그 앞뒤 같은 날의 공정 밖 함수·알람이 빠졌다.

## 2. BE 1(이어진) — 저장과 API

**DB에 넣는 곳** (테이블 정의서 14장. 2026-10-26 수정 ERD로 DATA 출력 5만여 행을 `schema.sql` DB에 넣어 제약 위반 0건을 확인했다)

| DATA가 내는 것 | 표 | 주의 |
|---|---|---|
| `ParsedEvent` | `parsed_event` | 필드 이름 그대로. `ts`는 받은 문자열 그대로 둔다(소수 초 자릿수도). `line_no`는 `event_id`(`루트/상대경로:행`)의 마지막 콜론 뒤 숫자로 복원한다. 기본 프로파일 v7부터 줄 머리의 소스 위치(`attrs.src`)는 저장하지 않는다. 필요하면 원문 줄을 다시 읽는다(-230, 줄당 −7.0%) |
| `LogFile` → `FileState` + `ParseStats` | `log_file` | 실행기는 읽기 전에 ①의 `LogFile`(크기·수정 시각)로 행을 먼저 만든다(`pending`). 읽은 뒤 `read.state`의 크기·수정 시각이 목록 값과 다르면 `SOURCE_CHANGED`로 작업이 실패한다(설비가 쓰고 있는 파일). 같으면 `read_offset`·`line_count`를 `read.state`로 채운다. `parse_stats_json`의 `total`은 빈 줄을 뺀 줄 수다(앞 줄에 붙인 `continued` 포함, -146). 빈 줄은 `blank`로 따로 센다(`total + blank` = 읽은 원문 줄 수, -231) |
| `unknown_log_type` 실패 | `log_file` | 이름 규칙에 안 맞는 파일도 한 행으로 남긴다. `log_type`은 NULL, `parse_stats_json`에 실패 사유. 빼면 근거 파일이 빠진 것을 아무도 모른다(설계 4장) |
| ② 공정 파일(실행기 1단계) | `log_file`·`parsed_event` | ③과 똑같이 저장한다. 같은 작업의 ③이 같은 파일을 다시 고르면 새로 읽지 않고 이 행을 쓴다. `mode: process_index` 작업은 이 공정 파일만 읽는다(③ 없음) |
| 프로파일 JSON | `parsing_profile.profile_json` | `profile_version`은 `ParsingProfile.version_id`(`이름-v버전`) |
| `ProfileReport` | `parsing_profile.validation_json` | 검사한 범위(`max_lines`)도 같이 남아 샘플 성공률을 전체 품질로 오해하지 않는다 |

**지킬 것**
- **작업마다 처음부터 한 번 읽는다.** 끝난 작업의 결과는 바꾸지 않는다. 다시 분석하면 새 작업이다(설계 4.1). 해시는 만들지 않고 크기·수정 시각으로 원문 변경을 알린다.
- **작업에 분석 범위를 남긴다.** 분석 작업은 모듈 하나의 날짜 하루다(설계 4장 "분석 단위"). 실행기가 정한 범위(`files_in_range`에 준 시작·끝)는 작업 설정(`config_json`)의 `observation_start`·`observation_end`로 고정된다([작업 API](../JOBS_API.md)). 그래야 같은 분석을 다시 할 수 있다.
- **카탈로그 HTTP 연동(-68):** [카탈로그 API](../CATALOG_API.md)가 list_dates/list_files를 로그 본문 없이 호출한다. list_files의 기존 인자 순서에서 profile=None을 지원하며 종류·hour는 null, is_process_file은 false다. 프로파일을 주면 기존 DATA 이름 규칙으로 분류하고 미분류 파일도 남긴다. list_dates는 실제 달력 날짜만 반환하고 stat/부분 열거의 권한·OS 오류를 전파한다. DATA 출력 필드와 기존 파싱/색인 호출은 바꾸지 않았다. 단, 열거한 뒤 `stat` 전에 지워진 파일(로그 정리·이동, 끊긴 링크)은 list_files가 건너뛰고, 카탈로그 작업자는 다시 확인할 때 사라진 파일·날짜 폴더를 `changed`(다시 조회, 409)로 알린다(-103). 예전에는 파일 하나 때문에 그날 목록 전체가 404 ROOT_NOT_FOUND였다.
- **경로 오류와 로그 없음을 구분한다.** 기준 폴더가 없으면 `FileNotFoundError`다. 화면에는 "경로에 접근할 수 없음"으로 보인다. 그날 폴더만 없으면 빈 목록이고, 이것이 "로그 없음"이다.
- **정상 기준은 프로파일 버전마다 따로다.** 기준을 고를 때 작업의 `profile_version`과 같은지 확인한다. 추출 형식이 바뀌면 같은 항목 이름이라도 값을 비교할 수 없다(설계 5장).
- **진입점:** 작업자 프로세스를 쓰므로 Windows에서는 진입점을 `if __name__ == "__main__":` 아래에서 실행한다. 설치본은 앱에 넣은 embeddable Python으로 작업자를 띄우므로 `freeze_support()`는 필요 없다(설계 9장, [Windows 패키징](../WINDOWS_PACKAGING.md)).
- **결과는 받는 대로 저장한다.** `parse_files`는 한 번에 하나씩만 넘기므로, 받은 결과를 바로 저장하고 버리면 하루치 이벤트가 메모리에 쌓이지 않는다. 중간에 그만두려면 `close()`를 부른다. 작업자는 기본 `min(CPU 수, 4)`개, 파일당 30초 제한이다. 실행기는 혼자 돌면 이 기본값, 분석이 동시에 돌면 CPU를 나눈 수로 부르고, 한 파일 앞을 미리 받아 저장과 겹친다(-552, [이벤트 저장](../EVENT_INGEST.md)). 그래서 부모가 쥐는 결과는 최대 2개다. 분석 저장은 `parse_files(..., reader=api.event_rows.read_rows)`로 부른다(-560). 작업자가 `ParsedEvent` 대신 `RowRead`(줄 번호·`parsed_event` 열 값 목록, 파일에 나온 `(source_root, source_file, log_type, profile_version)` 묶음, 통계·상태)를 만들어 보내므로 백엔드 메인 프로세스가 이벤트 객체를 역직렬화·변환하지 않는다. 아래 예시처럼 `reader`를 주지 않으면 지금처럼 `IncrementalRead`다.
- **빠른 확인(FR-04):** `check_profile(jobs, profile, max_lines=200)`에 `quick_check_files(files)`가 고른 파일을 넘긴다: 종류·파일 이름 묶음(이름에서 숫자를 뗀 것)마다 가장 큰 파일 하나(종류당 최대 20개)와, 종류를 모르는 파일 전부(읽지 않고 이름만 남는다). 종류마다 첫 파일만 넘기면 submodule은 공정 파일만 보게 된다(-257). `can_proceed`가 거짓이면 다음 단계로 못 간다.
- **프로파일 HTTP 연결(-69):** [프로파일 API](../PROFILES_API.md)는 위 호출과 ProfileReport 원형을 사용한다. 200은 파일별 물리 행 상한이며 표본 수치를 전체 파일 행 수로 표시하지 않는다. Sequence/Submodule 누락·불일치를 차단하고 Alarm만 미관측이면 명시적 수락을 요구한다. 전용 alarm_root가 있으면 Alarm은 그 루트에서만 고른다. check_profile/run_jobs의 선택적 cancel_event는 is_set() 프로토콜을 사용한다. 지정 시 최대 50ms 간격으로 취소를 확인하고 InterruptedError와 기존 finally로 자식 프로세스를 정리한다. 선택적 mp_context로 프로세스 컨텍스트를 주입할 수 있으며 HTTP 검증은 spawn을 명시해 스레드에서 fork하지 않는다. 두 인자 미지정 호출의 기본 동작·DATA DTO·파싱/색인 인터페이스는 유지한다.

## 3. BE 2(강현지) — 실행 복원

**DATA가 하는 일과 안 하는 일:** DATA는 원문 한 줄을 이벤트 하나로 바꾸고, 짝을 찾는 키 필드만 채운다. Run–End 짝, 실행 계층, Sequence·Submodule 중복 연결, PROC·POST 세트는 BE 2가 한다(설계 6.4).

**쓰는 필드** (설계 6.1·6.2)
- `event_type` 16종: `process_run`·`process_end`·`process_result`·`process_note`·`step_run`(공정), `function_run`·`function_end`, `subfunction_start`·`subfunction_end`, `runtime`·`param`, `error`, `alarm_act`·`alarm_clr`·`alarm_rcv`, `info`
- 짝 키: `submodule`, `function`, `status`, `process_type`(`PROC`·`POST`, 공정 줄에만), `pm`
- 순서: `ts` 다음 파일과 `byte_offset`. 같은 시각의 줄은 파일 안 위치로 가른다(ERD 인덱스 `job_id, ts, file_id, byte_offset`)
- `attrs` 고정 이름: `lot`, `pj`, `recipe`, `wafer`, `slot`, `step_no`, `step_name`, `subfunction`, `alarm_id`. 프로파일이 바뀌어도 이 이름은 그대로다. 검증기가 공정 시작 줄의 `recipe`, Step 줄의 `step_no`, Subfunction 줄의 `subfunction`, 알람 줄의 `pm`·`alarm_id`를 요구한다(설계 7장). 값은 문자열이다. `alarm_id`는 앞자리 0을 보존한다

**알아 둘 것**
- **자정을 넘긴 공정:** 실행기는 다음 날 공정 파일까지 읽고, 범위를 다음 날 첫 공정 Run 직전까지 늘려 자정을 넘긴 공정의 End를 담는다(1장 표). 다음 날 첫 Run(자정 뒤 시작한 POST 포함)부터는 다음 날 분석의 공정이고, 범위보다 늦게 시작한 실행은 저장하지 않는다. PROC·POST는 별개 공정이라 그대로가 맞다(설계 4.4, 10-30).
- **품질을 확인하고 쓴다:** `parse_status`가 `partial`이면 `unparsed_reason`에 빠진 이유가 있다(예: `process_type_unknown`, `pm_mismatch`, `line_incomplete`). `unparsed` 줄은 `event_type`과 `level`이 없다. 줄 머리는 읽었는데 규칙에 안 걸린 줄(`no_rule_matched`)은 줄 머리에서 읽은 값을 `attrs.header_fields`에, 레벨 글자를 바꾼 값을 `attrs.observed_header_level`에 남긴다(-202, 설계 6.1). 관측값이므로 이것으로 유형·레벨을 채우지 않는다. 원문에 없는 값을 추정해 채우지 않는다.
- **마지막 줄:** 쓰는 중이던 마지막 줄은 `line_incomplete` 사유로 남는다. 다음 분석이 처음부터 읽으므로 버려지지 않는다(설계 4.1).

**회의 결정 D01~D06과 DATA 출력 (10-27, -104)**

[D01~D06 결정](../requirements/DOMAIN_DECISIONS.md)은 DATA 검토 없이 정해졌다. 아래는 DATA 출력과 더미 로그로 확인한 사실과 DATA 입장이다. 멘토 확인이 필요했던 것은 4차 멘토링(10-29)에서 답을 받았다.

- **파일을 넘는 연결(D01):** 한 로그 흐름은 같은 PM(`source_root`)·`log_type`이고, `parsing.engine.match_file(log_profile, 파일 이름)`이 주는 이름 그룹 중 `date`·`hour`를 뺀 값(예: `submodule`)이 같은 파일들이다. 흐름 안의 순서는 (`date`, `hour`)다. 이 그룹은 승인 프로파일의 파일 이름 규칙이 정하므로 "승인 프로파일이 정한 연속성"으로 쓸 수 있다.
  - 시간 파일이 빠지면 그 흐름에 그 시간 기록이 없었던 것이다. 파일 유실은 없고 줄 단위 누락만 있을 수 있다(10-29 멘토). 그래도 앞뒤의 Run·End가 같은 실행인지 확정할 수 없으므로 흐름을 그 자리에서 끊는다. -18 `ordering.segments`가 이미 그렇게 한다(설계 4장, 10-30).
- **Run–End 짝 키(D02):** (`pm`, `submodule`, `function`)이다. 층마다 같은 함수 이름을 쓰므로 `submodule`이 꼭 들어간다(멘토 답 10-21). 실행 ID·스레드 ID는 보통 없다(멘토 답 10-14).
- **같은 함수가 겹친 실행(D02):** 더미 `dummy_logs/dummy_logs_success/20261006/Submodule10_23.log`(error 세트도 같다)의 1·3행이 FUNCTION28 Run, 6·8행이 End [ABORTED]다.
  - 각 Run 뒤에 서로 다른 subfunction이 시작되고(2행 subfunction4, 4행 subfunction1), 7행 타임아웃 오류가 subfunction4를 가리킨다. 그래서 8행 End가 첫 Run의 것이다. Run 2번 + End 2번은 겹친 두 실행이고, **나중 Run과 먼저 온 End가 짝**이다.
  - D02의 "최근 Run에 End를 연결하고 앞 Run은 `duplicate_run`"을 그대로 쓰면, 앞 Run이 중복이 되고 8행 End가 `orphan_end`로 남는다. 실제 ABORTED 실행 하나가 사라진다. `duplicate_run`은 Run이 다시 나왔는데 End가 모자랄 때만 쓴다.
  - 더미 전체에서 함수 겹침은 이 1건이고, 공정 단위의 중복·누락은 0건이다(success 596쌍, error 585쌍이 모두 짝이 맞음).
- **공정 Run이 End 전에 다시 찍힐 때(D02):** PM은 웨이퍼를 한 장씩 처리한다고 본다(설계 4.1). 그래서 `attrs`의 `lot`·`pj`·`recipe`·`wafer`·`slot`이 모두 같으면 같은 공정이 한 번 더 찍힌 것(중복 신호)으로, 하나라도 다르면 다음 웨이퍼가 시작됐고 앞 공정은 End가 기록되지 않은 것으로 본다. 4차 멘토링(10-29)에서 가정 표로 확인받았고 -19가 구현했다.
  - `attrs.job_time`(`LOT_PJ@` 뒤의 시각)은 더미 생성기에서 그 줄을 쓴 시각(초 단위)이다(`dummy_logs/log_gen.py` 334행). 같은 실행이 1초 뒤에 다시 찍히면 값이 달라지므로 고유 ID로 쓰지 않는다. 실제 로그 발췌(11-06 확인)는 `@` 뒤가 14자리(초 뒤 1/100초 두 자리)이고 Run 줄 시각과 달랐다. 스케줄링의 job 생성 시각으로 알려져 있으나 확정이 아니므로, 이 값의 뜻·자릿수·고유성과 PROC·POST가 같은 값을 쓰는지는 가정하지 않는다(-339). 기본 프로파일(`dummy_etch.json`)은 v8부터 12자리와 14자리를 모두 읽는다(-233). BE의 공정 ID 조립(`PROCESS_KEY_PREFIX`)도 같다. `LOT_PJ` 부분은 실행마다 겹친다(`DUMMYLOT001_PJ2` 8번).
- **10분 기준(D02):** 멘토 답(10-21)은 "Run이 10분 이상 열려 있으면 End 누락 후보로 본다. 열린 Run의 마지막 기록(Run·Step 시작·subfunction 줄) 뒤로 비어 있는 시간으로 재고, 공정 Run 전체 길이에는 쓰지 않는다"였다. D02는 경과시간을 "관측 끝 − Run"으로 정했다. 이대로면 End 없이 Step을 계속 기록하고 있어 마지막 기록이 방금 전인 공정도, Run부터 10분이 지나면 후보가 됐다. -72가 멘토 방식(열린 실행과 자손의 마지막 기록 뒤 공백)으로 구현했다(10-30). 멘토도 10분 기준은 괜찮다고 했다(10-29).
- **웨이퍼 값(D03):** 웨이퍼를 가리키는 값이 세 가지다. 공정 Run 줄의 `DUMMYLOT002.A01`(LOT.로드 포트+챔버 번호, `attrs.wafer`)과 그 뒤 숫자(0~24, `attrs.slot`), Submodule 로그의 `wafer id : Wafer20`(`attrs.wafer_id`, 부가 정보)이다.
  - 더미 생성기(`dummy_logs/log_gen.py` 223행, 331~341행)는 셋을 서로 무관한 난수로 만든다. `wafer id`는 한 공정 안에서도 1초 사이에 여러 번 바뀐다.
  - 10-29 멘토 답(10-30 다시 확인, -150): `A01`의 A·B는 FOUP이 올라가는 로드 포트, 숫자는 그 로드 포트 안의 챔버 번호다. 웨이퍼는 챔버마다 한 장씩 돌아가며 들어가므로 같은 PM에서 `LOT.A01`이 여러 웨이퍼에 반복될 수 있다. **공정은 공정 Run 줄의 `LOT.A01`(`attrs.wafer`)을 기준값으로, `lot`·`slot`과 함께 쓴다. `wafer id`는 부가 정보다.** 기본 프로파일 v6부터 Submodule의 `wafer id` 값은 `attrs.wafer_id`로 뽑아 `attrs.wafer`와 섞이지 않는다(-143. v4~v5는 둘 다 `attrs.wafer`여서 [조회 규칙](QUERY_RULES.md) 4번의 `conflict`가 날 수 있었다).
  - POST 줄에는 LOT·웨이퍼가 없다(10-29 멘토). 생성기도 뺐다(-142). PROC·POST는 웨이퍼 세트로 묶지 않는다(D03, -149). POST는 모듈마다 도는 별개 공정이고, 같은 PM의 시작 시각순으로 PROC 뒤에 놓이며, 웨이퍼 실행에 들지 않고 미연결로도 세지 않는다(설계 4.4).
- **`source_module`(D05, P2):** P2 설계 참고본의 `source_module`은 DATA의 `submodule`(+`pm`)이다. 새 필드는 없다. Run·End 줄은 줄의 `[Submodule10]`에서, 모듈 이름이 없는 줄(`subfunction1 Start.`, `ERROR : …`)은 승인 프로파일의 파일 이름 규칙(`Submodule10_23.log`)에서 채운다. 둘 다 DATA 원형이다. [P2 연동 결정](../requirements/P2_INTEGRATION_DECISIONS.md) 4장의 "파일 이름으로 확정하지 않는다"는 LLM이 낸 모듈 문자열과 실험용 파일 이름 규칙에 대한 말이다.

## 4. AI(정의찬) — LLM 프로파일

**역할:** LLM에 넘길 샘플을 만들고 가명으로 바꾸는 데까지가 DATA다. 그 뒤의 프롬프트·호출·보완 루프는 AI가 맡는다(설계 1장, 8장). -202의 단계별 생성 코드(`backend/parsing/proposal_*.py`, `template_spans.py`, 검증 전용 `engine.parse_sample_lines`)는 DATA 패키지 안에 있지만 AI 담당이다(설계 8장).

**BE 제안 연결(-70, 실제 생성기 -202):** [제안 API와 제공자 주입 계약](../PROFILE_PROPOSALS_API.md)이 기준이다. 등록 루트/날짜의 사용자 지정 세 종류를 DATA `select_sample`로 고르고, 종류별 가명 처리 샘플→제공자→후보 검사→새 draft 저장으로 연결한다. 11-04 -202에서 실제 생성기(`ai/toby/profile_provider.py`)를 붙였고, 접속값은 분석 설정의 AI 접속 탭(-278)에서 넣는다. 접속값이 없거나 제공자가 없으면 지금도 503 `AI_UNAVAILABLE`이다. 실제 호출 결과와 남은 실패는 [단계별 생성 결과](../PROFILE_STAGED_RESULTS.md)에 있다. 후보는 늘 draft이고 사용자가 검증·승인한다. DATA 추정 토큰은 표본 선택에만 사용하고 전체 프롬프트의 정확한 계산은 AI 제공자의 토크나이저를 요구한다.

**입력 — 샘플** (`parsing.sampling.select_sample(files, log_type)` → `LogSample`)
- 로그 종류 하나에 한 번 부른다. `files`는 `(source_file, 경로)` 목록이다.
- 토큰 한도: 사내 vLLM 30,000 = 출력 8,000 + 프롬프트 4,000 + 샘플 18,000(`SAMPLE_TOKENS`). 프롬프트를 정하면 출력·프롬프트 몫을 다시 맞춘다. 토크나이저가 있으면 `count_tokens`로 바꿔 넘긴다.
- `block`은 이어진 구간(Run → Start → End 같은 앞뒤 관계)이고, `lines`는 그 밖에 고른 줄이며, `shapes`는 줄 모양별 빈도다. `shapes`에서 `sampled`가 0인 모양은 예산에 못 들어간 것이다. 그 모양만 `only_shapes`로 넘겨 다음 호출의 샘플을 만든다.
- LOT·웨이퍼 값은 글자 모양을 유지한 가명이다. 같은 값은 같은 가명이 된다.

**출력 — 프로파일 JSON:** [`backend/parsing/schemas/parsing_profile.schema.json`](../../backend/parsing/schemas/parsing_profile.schema.json)이 LLM 출력 형식이다. `ParsingProfile` 모델에서 뽑은 것이라 모델을 고친 뒤 `backend`에서 `python -m parsing.profile`로 다시 만든다(설계 5장). 예시는 [`dummy_etch.json`](../../backend/parsing/profiles/dummy_etch.json)이다.

**보완 루프:** 받은 프로파일을 `check_profile`에 돌린 `ProfileReport`의 검토 사유(6장 표)를 다음 프롬프트에 넣어 고치게 한다. `ts_format_mismatch`가 있으면 `LogTypeReport.ts_examples`(안 맞은 시각 값)를 `ts_format`과 함께 보여 준다. "`16:49:06`이 `%m.%d %H:%M:%S`에 안 맞는다"처럼 값이 보여야 LLM이 고친다. 사유만 받은 gpt-4.1-mini는 시각 그룹을 고치지 못했다.

**처음 보는 형식에서 잘 만드는지 재기:** 공개 로그(Loghub-2k 수정판)를 `scripts/fetch_loghub_2k.py`로 받는다. 어느 시스템을 이미 어떤 규칙에 썼는지는 [공개 로그 데이터셋 조사](PUBLIC_LOG_DATASETS.md) 7장 장부에 있다. 프롬프트·규칙을 고친 뒤 확인은 아직 안 쓴 시스템으로 한다. 그 샘플로 LLM이 만든 프로파일을 `python -m parsing.scoring <로그> <정답 CSV> <프로파일> <로그 종류>`로 채점한다(GA·PA·FTA). 공개 로그를 검증기에 돌릴 때는 `check_profile(..., check_dates=False)`를 쓴다. 한 파일이 여러 날에 걸쳐 파일 날짜와 비교할 수 없다. 참고로 정답 템플릿으로 만든 기준 프로파일의 점수(엔진이 낼 수 있는 상한)는 Windows·HealthApp·Proxifier 1.0, Android 0.999다. 순서와 지표의 뜻은 [공개 로그 데이터셋 조사](PUBLIC_LOG_DATASETS.md) 1·3·6장에 있다.

**에러 분류 사전(-44, 형식 -210):** `parsing.error_dictionary.classify(events, dictionary)` → `ErrorReport`다. 형식·버전 규칙·AI 제안 절차·BE 저장 조건은 [에러 분류 사전 형식](ERROR_DICTIONARY.md)에 있다. `new`에 사전에 없는 패턴(에러 문장의 템플릿 후보 또는 알람 ID, 줄 수, 첫 문장, 근거 `event_id`)이 있다. 사용자가 요청할 때 이것을 LLM에 넘겨 기존 카테고리에 매핑하거나 새 카테고리를 제안받는다. `candidates`는 오류로 읽히지 않았지만 오류로 보이는 줄(못 읽은 줄의 오류 낱말이나 줄 머리 ERROR 레벨, 로그 레벨 ERROR인 `info` 줄)이다. LLM에 넘기지 않고 프로파일 규칙을 고칠 신호로 보여 준다. 분석 중에는 LLM을 부르지 않는다. 시작 사전은 [`dummy_errors.json`](../../backend/parsing/dictionaries/dummy_errors.json)이다. BE·화면 연결은 -198이다(설계 11장).

**프롬프트에 넣을 규칙** (모두 검증기가 확인한다)
1. 구체적인 규칙을 먼저 쓴다(예: ABORTED용 End 규칙을 일반 End 규칙보다 앞에). 엔진은 처음 맞은 규칙 하나만 쓴다. 순서가 반대면 ABORTED가 INFO로 읽히는데 성공률은 그대로다(`shadowed`).
2. `attrs`는 3장의 고정 이름으로 잡는다. 다른 이름이면 값이 있어도 빠진 것으로 본다(`missing:이름`).
3. 알람 줄의 PM은 `module` 그룹으로 잡는다. 엔진은 `module`만 `pm`으로 옮긴다(`missing:pm`).
4. 공정 줄(`Run PROCESS …`, `End … mode […]`)은 변형까지 모두 공정 규칙이 받게 한다. 일반 함수 규칙이 받으면 그 공정이 실행 색인에서 통째로 빠진다(`process_as_function`).
5. 템플릿은 원문 모양 그대로 쓰고 바뀌는 자리만 `<*>`로 둔다. 고정 글자가 없는 템플릿(`<*>`)은 통과로 치지 않는다(`generic_template`).
6. 줄 머리 없이 이어지는 여러 줄 기록이 정말 있을 때만 `continuation`을 켠다. 켜면 줄 머리가 조금 다른 줄도 앞 기록에 붙는다(`continued`로 보인다).
7. 메시지 앞뒤 공백과 값 안의 공백을 허용한다. 엔진은 원문을 그대로 맞춰 본다.
   - 줄 끝에 공백이 붙은 줄은 `\.$`에 안 걸린다. `\.\s*$`로 쓴다.
   - 메시지 앞에 공백이 붙은 줄도 있다. `^\s*`로 시작한다.
   - `lifetime <1 sec`처럼 공백이 든 값은 `\S+`에 안 걸린다.
   - Proxifier 실데이터에서 2,000줄 중 241줄을 이렇게 놓쳤다. 검증기는 이런 줄을 `near_miss`로 보여 준다([공개 로그 데이터셋 조사](PUBLIC_LOG_DATASETS.md) 6장).
8. 숫자 자릿수를 고정하지 않는다. HealthApp 시각은 `22:16:0:119`처럼 초가 한 자리일 때가 있어, `\d{2}`로 쓴 줄 머리가 582줄을 놓쳤다. `\d{1,2}`나 `\d+`로 쓴다. 줄 머리가 안 맞은 줄은 `header_mismatch`로 보인다.
9. 서로 다른 문장을 `<*>` 하나로 묶지 않는다. 오류 문장 5종을 `<*> error : <*>` 하나로 쓰면 모든 줄이 통과하지만 오류 종류를 가를 수 없다. 문장마다 규칙을 나누고, 일부러 한 필드로 둘 때는 이름 있는 그룹(`(?P<error>.+)`)으로 잡는다(`broad_slot`).
10. 시각은 소수 초까지 `ts` 그룹 하나에 담고, `ts_format`에 `%f`를 쓴다. 공개 HealthApp의 `22:15:29:606`에서 `606`을 다른 그룹에 빼고 `%f`를 안 쓴 프로파일은 통과율 1.0이었지만 밀리초가 모두 사라졌다. 같은 초 안의 순서와 1초 미만 수행 시간이 틀린다(`ts_truncated`). `%f`를 써도 `ts` 그룹이 소수 초 일부만 잡으면(6자리 중 3자리) `ts_truncated`다(-264).
11. 로그에 레벨 글자가 있으면 그 글자를 잡은 그룹 이름을 `level_group`에 적고 `level_map`(글자 → 레벨)을 함께 쓴다. `level` 이름으로 잡고 `level_group`을 `level`로 두지 않거나, `level_group`이 정규식에 없는 이름이면 프로파일 검사가 거부한다. 엔진은 레벨 글자를 `level_group`으로만 읽어서 그 값이 어디에도 남지 않기 때문이다(-264).

## 5. FE(하수연) — 화면에 보여 줄 값

- **날짜 선택(FR-02):** `DaySummary` = `date`, `file_count`, `first_ts`, `last_ts`, `recipes`, `unknown_files`(이름 규칙에 안 맞아 읽지 못하는 파일). `unknown_files`가 비어 있지 않으면 "읽지 못하는 파일 N개"를 보여 준다.
- **읽는 방법·검토 화면(FR-04·05):** `ProfileReport` = `can_proceed`, `max_lines`, `log_types`(종류별 `LogTypeReport`), `unknown_files`, `ambiguous_files`(둘 이상의 종류 이름 규칙에 맞아 앞 종류로 읽은 파일 → 맞은 종류들, -259). 종류별 `open_file_patterns`는 끝이 고정되지 않은 파일 이름 규칙이다(사본까지 읽어 이벤트가 두 번 들어갈 수 있음). 둘 다 진행을 막지 않는 검토 신호라, 비어 있지 않으면 BE가 `UNKNOWN_FILES`처럼 경고를 붙이고 화면에 보이면 된다.
  - `LogTypeReport`: `verdict`(`all` 모두 읽음 / `partial` 일부 / `none` 맞지 않음), `rate`(통과 ÷ 전체 기록), `info`(통과 중 info 줄, 따로 보여 준다), `unmatched`·`unmatched_examples`(어느 규칙에도 안 걸린 줄), `failed_files`(파일 단위 실패), `event_counts`(Run·End 수 비교), `alarm_unpaired`, `continued`·`continued_examples`(앞 기록에 붙은 줄), `ts_examples`(형식에 안 맞은 시각 값), `rules`
  - `RuleReport`: `hits`, `passed`, `problems`, `near_miss`, `shadowed_by`(어느 규칙에 가려졌는지), `review`(검토 사유 목록), `examples`(원문 예시: 파일·행·메시지), 실행 시간
- **0과 정상을 구분한다.** 읽지 못한 파일·붙은 줄·실패한 파일이 있는데 "모두 읽음"만 보이면 경고 없이 틀린다. 검토 사유가 있는 규칙은 성공률과 관계없이 눈에 띄게 둔다.

## 6. 검토 사유와 실패 사유 목록

| 사유 | 어디에 | 뜻 | 고칠 곳 |
|---|---|---|---|
| `missing:이름` | 규칙 | 그 유형에 꼭 필요한 값(예: `recipe`, `pm`)을 못 뽑았다 | 정규식 그룹 이름(3장 고정 이름) |
| `bad_format:ts` | 규칙 | 시각은 읽혔지만 파일 날짜와 다르다(월·일이 뒤바뀐 형식 등). 시각 형식에 연도가 없으면 보지 않는다 | 줄 머리 `ts_format` |
| `bad_format:alarm_id` | 규칙 | 알람 ID가 한 토큰이 아니다 | 알람 규칙 |
| `template_mismatch` | 규칙 | 원문이 템플릿 모양과 다르다 | 템플릿 |
| `generic_template` | 규칙 | 템플릿에 고정 글자가 없다. 아무 줄에나 맞는다 | 템플릿 |
| `process_as_function` | 규칙 | 공정 줄을 일반 함수 규칙이 받았다 | 공정 규칙을 넓힌다 |
| `near_miss` | 규칙 | 어느 규칙에도 안 걸렸지만 이 규칙의 템플릿 모양인 줄이 있다 | 정규식이 너무 좁다 |
| `shadowed` | 규칙 | 앞의 더 넓은 규칙에 가려 한 줄도 못 받았다(`shadowed_by`) | 규칙 순서 |
| `broad_slot` | 규칙 | 이름 없는 `<*>` 자리의 값이 2~8형태이고 그중 문장 형태가 있다(길이가 같고 한 자리만 다른 값은 한 형태). 서로 다른 문장을 묶어 줄은 통과하지만 이벤트 종류를 가를 수 없다. 예시는 형태마다 한 줄 | 문장마다 규칙을 나눈다. 일부러 한 필드로 둘 때는 이름 있는 그룹으로 잡는다 |
| `slow` | 규칙 | 한 줄에 10ms를 넘겼다(정규식 되짚기) | 정규식 |
| `header_mismatch` | 안 걸린 줄 | 줄 머리가 안 맞는다 | 줄 머리 규칙 |
| `decode_error` | 안 걸린 줄, 엔진 `partial` | 프로파일의 어느 인코딩으로도 글자를 못 읽었다 | `encodings` |
| `no_rule_matched` | 안 걸린 줄 | 줄 머리는 맞는데 맞는 메시지 규칙이 없다 | 규칙 추가 |
| `pm_mismatch`, `ts_format_mismatch`, `ts_truncated`, `level_unmapped`, `process_type_unknown`, `param_name_empty`, `line_incomplete` | 엔진 `partial`. 앞의 셋은 `no_rule_matched` 줄에도 함께 붙는다(`pm_mismatch`는 -202부터) | 줄의 PM이 경로와 다름 / 시각 형식 불일치(원래 값은 이벤트의 `attrs.ts_raw`, 보고서의 `ts_examples`) / 시각 뒤에 남은 숫자를 버림 / 레벨 대응 없음 / 공정 표기 대응 없음 / 파라미터 이름이 비어 `params`를 비움(-264) / 쓰는 중이던 마지막 줄 | 설계 6.1 |
| `nul_bytes` | 엔진 `partial`·`unparsed`, 검증기 규칙 `problems`·안 걸린 줄 | 줄에 NUL 바이트가 있었다. 비정상 종료로 NUL이 채워진 자리에 다시 쓴 줄은 NUL을 떼고 읽는다. NUL만 있는 줄은 `unparsed`(-243) | 원문 파일 확인 |
| `timeout`, `unknown_log_type`, `작업자가 비정상 종료했다`, `FileTooLarge: …`(8MB 초과, -260·-239), `예외이름: 내용` | 파일(`FileResult.error`. 검증기에서는 `failed_files`, 단 `unknown_log_type`은 읽지 않으므로 `unknown_files`에만) | 30초 초과 / 이름 규칙에 안 맞음 / 작업자 종료 / 읽기 오류 | 파일 하나만 실패. 나머지는 계속. 작업자 종료와 OS 오류(없는 파일 제외)는 2초 뒤 한 번 더 해 본 뒤의 결과다(-256). 그 파일만 다시 읽으려면 그 `FileJob`만 `parse_files`에 넘긴다 |

## 7. DATA 형식을 바꿀 때

1. 모델(`models.py`, `profile.py`, `validator.py`)을 고친다. 필드를 지우거나 이름을 바꾸기보다 기본값이 있는 필드를 더한다.
2. 예시를 다시 만든다: `backend`에서 `WRITE_SAMPLES=1 python -m pytest`(PowerShell은 `$env:WRITE_SAMPLES=1; python -m pytest`).
3. 프로파일 모델을 고쳤으면 `python -m parsing.profile`로 Schema를 다시 만든다.
4. `docs/api/API_CONTRACT.json`의 같은 이름 스키마를 고치고 `python scripts/check_api_contract.py --render`로 `ENDPOINTS.md`를 다시 만든다. MR 파이프라인은 자기 브랜치만 돌므로, 머지한 뒤 dev 파이프라인도 확인한다.
5. 이 문서와 설계 문서의 해당 장을 고친다.

## 8. 합성 사이트로 시험하기 (FE·BE)

모듈 → 날짜 → 하루 전체 분석 흐름은 합성 사이트로 시험한다. 실제 설비 로그 없이 PM 여러 대·여러 날짜를 만든다(S15P31B107-170).

```bash
python log_generator/generate_site.py --output datasets/site   # PM 3대 × 2일(2026-10-06~07), 로그 약 12MB(정답 포함 37MB), 몇 초
```

- **모듈 설정:** PM마다 모듈 하나. 1차 멘토링 기록의 구조(`Base Log Path\YYYYMMDD\Module1\`)처럼 날짜 폴더 아래 모듈 폴더가 있다. **모듈 폴더 이름(`PM1`)과 로그 줄 머리의 PM 이름(`Module1`)은 일부러 다르게 만들었다.** 실제 설비도 다를 수 있다고 보고(11-02 금준영) 등록은 `pm`=`Module1`(로그에 적힌 그대로), 경로 틀 `<output>/{날짜}/PM1`, 화면에 보이는 이름은 폴더 이름 `PM1`이다. 모듈의 `aliases`에 알람 줄의 PM 이름(`PM1`~`PM3`)을 넣어야 알람이 그 모듈에 이어진다.
- **알람:** 알람 로그는 PM마다 하나다(11-05 결정). 설정은 모듈마다 `alarm_root`를 두고, 없으면 이전 방식인 설비별 `alarm_roots: {설비 ID: 경로}`(-163)를 쓴다(-234). 기본 사이트는 PM마다 알람 루트(`<output>/Module1_alarm/{날짜}.log`)를 둔다. 한 설비에 PM을 모두 등록하고 모듈마다 알람 폴더를 지정하면 되며, 미리보기 시드는 이전 방식대로 PM마다 설비를 하나씩 등록한다(`EQ1`~`EQ3`). 설비 하나에 알람 파일 하나인 구성은 아래 시연 세트처럼 `alarm_layout="equipment"`로 만든다(`<output>/alarm/{날짜}.log`, 세 PM의 줄이 시각순으로 섞임). 실제가 어느 쪽인지는 5차 멘토링에서 확인한다(설계 4.3). 권장 설정값은 `truth/metadata.json`의 `pms[].equipment_id`·`alarm_roots`·`pm_aliases`에 있다.
- **들어 있는 것:** 기본 사이트는 정상 공정만 있다. PM마다 하루 약 22장(PROC 뒤 POST), Step은 1~5분이다. 웨이퍼는 4차 멘토링 규칙대로 배정한다(-171): FOUP마다 25장, 로드 포트 A·B·C 차례, 웨이퍼 k(슬롯 k-1)는 PM ((k-1) mod PM 수)+1이 맡아 PM n의 PROC 줄 웨이퍼 값은 늘 `LOT.<포트>0n`이다. PROC 안 함수의 `wafer id :` 줄은 공정 동안 같은 값이다. PM1은 첫날 마지막 PROC를 23시 50분대에 시작해 자정 뒤에 끝내고, 그 POST는 다음 날 폴더에 있다(D03: 각자 시작 날짜의 공정). 사건이 아닌 노이즈(-173)가 있다: 빈 줄과 두 줄로 쪼개진 메시지(둘째 줄은 줄 머리가 없어 기본 프로파일로는 못 읽은 줄로 남는다, 팀 세트에는 없음), PM이 2~3시간 쉬어 파일이 없는 구간, 공정과 무관한 알람, 공정 시간 밖의 복구된 `ERROR : Timeout Error`, Step 길이의 PM별 작은 차이(±150ms 안). 위치는 `truth/noise.json`, 형식은 `log_generator/README.md`. 같은 Submodule 안의 함수 실행은 겹치지 않는다. 4차 멘토링 시나리오(-172)는 뒤 작업에서 더한다.
- **정답:** `truth/labels.jsonl`은 모든 줄의 필드 정답이다(2장 형식). `source_root`는 모듈 로그면 로그에 적힌 PM 이름(`Module1`, 폴더 이름 `PM1`이 아님), 알람이면 알람 루트 폴더 이름(`Module1_alarm`·`alarm`)이고, `source_file`은 출력 폴더 기준 상대 경로(`20261006/PM1/sequence_10.log`)다. `truth/processes.jsonl`은 공정(PROC·POST 따로) 하나에 한 줄이다: PM·폴더·종류·레시피·LOT·웨이퍼·슬롯(POST는 비움)·시작 날짜·시작/끝 시각·상태·넣은 시나리오·시작 줄 위치(공정 파일). 그날 공정 목록과 Run–End 복원을 맞춰 볼 때 쓴다. 시나리오를 넣으면 `truth/incidents.json`에 사건 정답(핵심 오류·전파·관련 알람·확인할 곳)이 생긴다. 근거는 출력 폴더 기준 `날짜/모듈 폴더/파일:행`(알람은 `alarm/날짜.log:행`)이다. 같은 시드면 바이트 단위로 같다. 실행기가 저장한 이벤트(`parsed_event`)도 이 정답과 같은지 `backend/tests/test_job_executor.py`가 확인한다(-209).
- 생성 결과(`datasets/`)는 Git에 넣지 않는다.

**팀 공통 개발 세트(-306):** 팀원이 각자 Electron에서 로컬 개발할 때 같이 쓰는 로그다. 한 사이트(PM 3대 × 5일)에 날짜마다 역할을 나눠 넣었다: 10-06 사건(PM마다 시나리오 하나), 10-07~08 정상 기준 기간, 10-09 비교 날(PM2 `TEST_RCP_01` Step 3 +20%), 10-10 패치 후. 로그 루트 하나만 등록하면 모든 기능을 시험할 수 있고, 기능마다 고를 것과 나와야 하는 것은 폴더 안 `README.md`에 있다. 저장소의 `synthetic_logs/team`에 올려 두어 최신 `dev`를 받으면 함께 갱신된다. 생성기를 바꾸면 `python log_generator/generate_site.py --team`으로 다시 만들어 같은 MR에 올린다(테스트가 저장소 파일과 생성기 출력이 같은지 확인한다, `synthetic_logs/README.md`).

**미리보기 웹과 로컬 Electron에 등록하기:** 미리보기 웹은 보통 사이트를 이미지에 굽고(`deploy/preview/Dockerfile.api`), 결과 DB가 비어 있으면 시드(`deploy/preview/seed_live.py`, -253)가 모듈 Module1~3·알람을 앱 API로 등록한다. 프로파일은 시드가 아니라 BE가 기본 프로파일 `기본-vN`(승인)을 넣는다(-310·-348, 모듈 기본값은 지정하지 않음). 로컬 Electron(`npm run dev`)에는 이 단계가 없어 처음에는 비어 있다. 같은 시드를 팀 세트로 앱 결과 폴더에 한 번 돌리면 된다(11-05 확인: 등록 뒤 다시 열어도 남아 있고, 10-06 사건·10-08→10-10 패치 비교·10-09 모듈 비교가 정답대로 나옴).

```powershell
# 저장소 루트. Electron 창은 먼저 닫는다(같은 결과 폴더를 동시에 열면 DB_IN_USE)
$py = (Resolve-Path backend\.venv\Scripts\python.exe).Path   # Electron이 쓰는 venv. embeddable Python은 PYTHONPATH를 무시해 안 된다
$env:SHERLOG_SESSION    = [guid]::NewGuid().ToString()
$env:SHERLOG_RESULT_DIR = "$env:APPDATA\sherlog-frontend\results"   # 개발 실행의 userData\results. npm run dev를 한 번 실행하면 생긴다
$env:SHERLOG_SEED_LOGS  = (Resolve-Path synthetic_logs\team).Path   # 저장소에 들어 있는 팀 공통 로그
$env:PYTHONPATH         = (Resolve-Path backend).Path
& $py deploy\preview\serve_live.py   # "SHERLOG seed: 모듈 3개 · 알람 3개 등록"(또는 "모듈이 이미 있어 건너뜀")이 나오면 Ctrl+C
Remove-Item Env:SHERLOG_SESSION, Env:SHERLOG_RESULT_DIR, Env:SHERLOG_SEED_LOGS, Env:PYTHONPATH
```

- 시드는 등록만 한다. 결과 화면에 볼 데이터는 앱에서 새 분석으로 만든다. 무엇을 분석하면 무엇이 나와야 하는지는 `synthetic_logs\team\README.md`에 있다.
- 모듈이 이미 있으면 모듈 등록을 건너뛴다. 기존 등록은 덮어쓰지 않는다.
- 프로파일은 시드가 아니라 BE가 넣는다(-310·-348): 실행할 때 결과 DB에 지금 기본 프로파일 버전(`기본-vN`, 규칙 `backend/parsing/profiles/dummy_etch.json`의 version, 승인)이 없으면 넣는다. 다른 프로파일이 있어도 넣고, JSON 버전이 오르면 새 버전이 추가된다. 이미 있는 행은 고치거나 지우지 않는다(이전 기본은 지난 분석이 참조). Electron 앱·미리보기 웹 모두 같고, AI 없이 바로 분석할 수 있다.
- 이 서버는 `0.0.0.0:8000`으로 뜬다. Windows 방화벽 창은 취소해도 로컬 등록은 된다. 8000번 포트가 쓰이고 있으면 뜨지 않는다.

**멘토 시연 세트(-207):** 설치본과 함께 보내는 예시 로그다. 설비 하나(`EQ1`)에 PM 3대 × 1일(2026-10-06), 알람 파일 하나, PM마다 오류 공정 하나(PM1 S1 직접 오류 중단 · PM2 RS0 호출 연쇄 중단 · PM3 RS1 인터록 알람만)와 나머지 정상 공정이 있다. 폴더 안 `README.md`에 분석 설정값과 나와야 하는 사건(근거 파일·행)이 자동으로 적힌다.

```bash
python log_generator/generate_site.py --demo --output datasets/demo   # 로그 약 3MB
```

**패치 전후 비교 세트(-211):** 패치 비교 계산(BE -187)과 화면(FE -221)을 시험할 때 쓴다. `<output>/A`(패치 전)와 `<output>/B`(패치 후) 두 사이트이고, 각 폴더의 모듈 설정은 위 사이트와 같다. B는 A와 세 가지만 다르다: `TEST_RCP_02` PROC의 Step 2(`STEPNAME4`)가 60초 길고, 그 공정마다 늘어난 Step 2 안에 `Submodule12` `WARNING : transient wait, recovered` 줄이 하나 있고, 알람 `0164034`가 PM마다 하루 3건 그 공정 안에서 더 난다(패치 비교는 고른 공정 안만 보므로, -307). 나머지 줄은 내용·시각이 같다(더한 줄만큼 행 번호만 밀림). 차이 정답은 `B/truth/patch_diff.json`이다. PM·날짜마다 Step·공정 시간은 B − A(`delta_ms`), 경고 줄·알람은 A·B 건수다. 목록에 없는 항목은 차이가 0이다. 형식은 [`log_generator/README.md`](../../log_generator/README.md)에 있다.

```bash
python log_generator/generate_site.py --ab --output datasets/patch-ab   # PM 3대 × 1일 두 세트
```

**정상 기준 세트(-240):** 정상 기준 편차·σ 히트맵(BE -82)과 모듈 비교(-83)를 시험할 때 쓴다. Step 길이를 평균(레시피·Step마다 고정값)과 σ(평균의 5%)로 뽑는다. PM 3대 × 3일이고, 앞 2일이 기준 기간, 마지막 날이 비교 기간이다. 비교 기간에는 Module2 `TEST_RCP_01` PROC Step 3만 평균이 20% 길다(약 4σ). 기준 기간 공정으로 정상 기준을 만들고 비교 기간 공정을 비교하면 그 Step만 크게 벗어나야 한다. 비교 기간의 PM1~3을 모듈 비교로 나란히 놓으면 PM2의 그 Step만 약 20% 길다. 정답 `truth/baseline_truth.json`에는 항목(PM·레시피·`process`/`step:번호:이름`)마다 정해 둔 평균·σ와 기대 차이, 기간별로 잰 수·평균·σ(BE와 같은 정의)가 있다. 형식은 [`log_generator/README.md`](../../log_generator/README.md)에 있다.

```bash
python log_generator/generate_site.py --baseline --output datasets/baseline-set   # PM 3대 × 3일, Step σ = 평균의 5%
```

**실제 규모 하루(-175):** 저장·조회 속도를 잴 때 쓴다(BE -84 등). PM 3대 × 1일, PM마다 약 176MB·205만 줄·파일 2,229개로 실제 환경 수치에 맞췄다. 모듈 설정은 위 사이트와 같고(`{날짜}/PM1`, `pm`=`Module1`) 알람 파일은 없다. 정답은 공정 단위(`truth/processes.jsonl`, 위와 같은 형식)뿐이다. DATA 측정값(파싱 작업자 4개 23초, 저장 줄당 594B·하루 약 1.1GB·73초)은 설계 9장에 있다.

```bash
python log_generator/generate_site.py --day --output datasets/site-day   # 3대 약 530MB, 2분쯤
```

## 9. 모듈 등록 전 로그 루트 탐색 (BE 1·FE, S15P31B107-251)

11-02 금준영 결정: 사용자는 **로그 루트(Base Log Path) 하나만** 고른다. 프로그램이 편의를 위해 최신 기록을 알아서 훑어 모듈 후보를 보여 준다. 훑는 범위는 기간이 아니라 **이름순으로 가장 최근인 날짜 폴더 N개**(기본 30, `recent`)다. 다른 날짜는 사용자가 고른다("다른 날짜에서 찾기"는 화면에 늘 있다). 모듈 폴더 이름과 로그에 적힌 PM 이름은 다를 수 있다고 본다(폴더 `PM1`, 줄 머리 `[Module1]`). 화면에 보이는 이름은 폴더 이름이다.

```python
from parsing.catalog import discover_modules
found = discover_modules(r"D:\EQLog", profile)                        # 가장 최근 날짜 폴더 30개
found = discover_modules(r"D:\EQLog", profile, target_date="20260901")  # 사용자가 고른 날 하나
```

- **찾는 구조:** 1차 멘토링 기록의 `Base\YYYYMMDD\<모듈 폴더>\<시간 파일>`. 날짜 폴더 바로 아래에 로그 파일이 있으면(멘토 더미) 모듈 폴더 없는 모듈 하나로 본다. 날짜 폴더 자체를 고르면 그 부모를 루트로 보고 그 날짜만 본다.
- **읽는 양:** 모듈은 폴더 이름으로만 고른다. 모듈마다 가장 최근 날짜의 분류된 파일 최대 5개, 파일마다 앞 50줄(64KB)만 읽어 줄 머리의 `module` 값을 센다. 열리지 않는 파일(설비가 잠갔거나 목록 뒤 지워짐)은 건너뛰고 다음 파일로 5개를 채운다. `sampled_files`는 실제로 읽은 파일 수다(-265). 날짜 365개 × 모듈 3개 폴더 열거는 로컬에서 약 20ms, 시연 세트 전체 탐색은 약 40ms였다(공유 경로는 재지 않음).
- **결과:** `state`(`found` · `no_modules`: 날짜 폴더는 있는데 모듈이 없음 · `date_missing`: 준 날짜의 폴더가 없음 · `no_dates`: 날짜 폴더가 없음), `root`, `date_count`·`oldest_date`·`newest_date`, `scanned_dates`, `sampled_files`·`sampled_lines`, `modules[]`
  - `modules[]`: `folder`(화면 이름, 모듈 폴더가 없으면 `null`), `path_template`(`Base\{날짜}\PM1` 그대로 설정에 저장), `first_date`·`last_date`·`date_count`(훑은 날짜 안에서 그 모듈이 있는 날), `log_names[]`(`pm`: 로그에 적힌 그대로, `line_count`, `evidence[]`: `source_file`·`line_no` 최대 3개)
  - 루트·날짜 폴더가 없거나 열거할 권한이 없으면 `FileNotFoundError`·`PermissionError`로 올린다. "후보 없음"과 구분해야 한다. 표본 파일 하나가 안 열리는 것은 오류로 올리지 않는다.
- **BE 1(이어진):** 등록 전 API 하나로 감싸면 된다. 지금의 `inferPathTemplate`(경로 문자열 안의 날짜만 찾음)과 `findPmCandidates`(날짜 필수)를 이 결과로 대신할 수 있다. 작업자 프로세스에서 돌리고, 계약(`docs/api/API_CONTRACT.json`)과 FE 생성 타입을 함께 고친다.
- **FE(하수연):** 루트 선택 → 후보 목록(폴더 이름, 로그에 적힌 PM 이름과 근거, 있는 날) → 설비 식별번호 입력(사용자가 직접) → 등록. "다른 날짜에서 찾기"는 늘 둔다(최신 N개 밖의 날짜에만 있는 모듈). 등록값은 `pm`=고른 `log_names[].pm`, `root.path_template`=`path_template`, 화면 이름은 `folder`(없으면 `pm`). `log_names`가 둘 이상이면 사용자가 고르고, 비어 있으면 직접 입력한다. `state`가 `found`가 아니면 그때 날짜 선택을 띄운다.

## 10. BE 1 파일 실행 연결 (-255)

호출 순서와 하루 범위는 1장이 기준이고, 이 장은 BE 1이 그 순서를 실행할 때의 프로세스·취소 처리다.

[파일 실행 단계](../FILE_PIPELINE.md)는 list_files/files_in_range를 별도 metadata 프로세스에서 호출하고, process_index/full의 공정 파일을 먼저 처리한 뒤 full 범위 파일을 job별로 중복 제거한다. DATA FileResult는 모아서 보관하지 않고 EventIngest에 하나씩 저장하며 원래 파일/행/시각/통계를 보존한다. 대상/다음 날 파일을 읽되 실행 귀속·다음 날 Run 경계 해석은 BE 2의 후속 책임이다.

parse_files에 선택적 cancel_event(is_set 프로토콜)를 추가해 기존 run_jobs로 전달한다. 취소 시 unknown 파일 처리와 자식 작업자 대기에서 InterruptedError를 전달하고 기존 finally로 정리한다. BE 1은 thread next()를 회수한 뒤 generator를 닫는다. 미지정 호출·DATA DTO/JSON 출력은 유지한다. 이 연결은 -180의 경량 DTO/segment 규약 확정을 의미하지 않는다.
