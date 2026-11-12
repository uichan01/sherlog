# 디버그 로그 (-556)

멘토·현장 PC에서 앱이나 Windows 7 도구가 실패했을 때 **무엇이 어디서 실패했는지**를 추적하려고 자동으로 남기는 프로그램 기록이다. 사내 데이터(로그 원문·파일 이름·경로 등)는 넣지 않는다. 화면 기능이나 자동 전송은 없다. 사용자가 파일을 직접 보내 준다.

## 1. 어디에 남나

| 프로그램 | 위치 | 파일 |
|---|---|---|
| Windows 11 앱(설치본) | `%APPDATA%\SHERLOG\logs` (탐색기 주소창에 그대로 붙여 넣는다) | `sherlog-debug-YYYYMMDD.log` (날짜별 하나) |
| Windows 7 AI 프로파일 도구 | 압축을 푼 도구 폴더의 `logs` (`sherlog_profile.bat`가 정한다) | 같음 |
| 개발 실행(`npm run dev`) | `%APPDATA%\sherlog-frontend\logs` | 같음 |

- Electron 메인이 폴더를 환경 변수 `SHERLOG_DEBUG_LOG_DIR`로 백엔드에 넘기고, 백엔드가 띄우는 모든 하위 작업 프로세스(경로 조회·표본·검사·파싱 작업자, AI 분석 작업자)가 같은 변수를 물려받아 같은 파일에 쓴다. 변수가 없으면(백엔드만 따로 실행, pytest) 아무것도 쓰지 않는다.
- 앱을 지워도 남는다(설치 프로그램이 `%APPDATA%\SHERLOG`를 지우지 않는다).
- 하루 파일이 20MiB를 넘으면 그날은 더 쓰지 않는다. 오래된 파일은 지우지 않는다. 평소에는 하루 수 KB다. 성공한 조회(GET)는 남기지 않고 실패와 상태를 바꾸는 요청만 남기기 때문이다. 백엔드가 아직 안 떴거나 죽은 동안 화면이 계속 보내는 요청의 `BACKEND_NOT_READY`도 남기지 않는다(그 이유는 `backend_start_failed`·`backend_exit`에 있다).

## 2. 멘토에게 받는 법

1. 문제가 난 날짜의 `sherlog-debug-YYYYMMDD.log`를 그대로 보내 달라고 한다(Win11·Win7 각각).
2. 텍스트(JSON 한 줄씩)라 보내기 전에 메모장으로 열어 담긴 내용을 확인할 수 있다.
3. 언제 무엇을 눌렀는지(대략적인 시각)도 함께 받으면 `t` 값으로 줄을 찾기 쉽다.

## 3. 담긴 것과 안 담긴 것

| 담긴 것 | 안 담긴 것 |
|---|---|
| 시각, 프로세스 번호, 프로세스 종류(`electron`, `__main__.py`, `catalog_worker.py` …) | 로그 원문, 줄 예시, 시각 값 |
| 앱·Electron·Python·SQLite 판, OS 이름·판, CPU 수 | 파일·폴더 이름과 경로, 모듈·설비 이름, 날짜 폴더 |
| 요청 이름(`validateProfile` 등)·HTTP 상태·오류 코드·요청 ID·걸린 시간 | 요청·응답 본문, 화면에 보이는 값 |
| 예외 종류, OS 오류 번호(`errno`·`winerror`), 인코딩 이름, 우리 코드의 파일(패키지 폴더/파일 이름)·줄·함수 | 예외 메시지 본문(경로·값이 들 수 있다), 설치 폴더 경로(윈도우 사용자 이름) |
| 프로파일 검증 요약: 종류별 파일 수·줄 수·읽은 줄 수·판정·사유 코드별 줄 수, 이름 규칙에 안 맞은 파일 수 | 프로파일 규칙(정규식·템플릿), 프로파일 이름 |
| 분석 작업 종료 상태·오류 코드, 하위 작업자 종료 코드·시간 초과 | AI 주소·키·모델 이름·프롬프트·응답 |
| AI 연결 시험 결과 코드·HTTP 상태, 네트워크 오류 코드(`ENOTFOUND` 등) | |

만드는 쪽의 규칙: 기록 함수(`backend/parsing/debug_log.py`의 `event`, `frontend/src/main/debug-log.ts`의 `debugLog`)에는 코드·수·참거짓만 넘긴다. 코드 자리에 자유 문장이 올 수 있으면 `code()`를 거친다(코드 모양이 아니면 `other`). 예외는 `exception()`·`errorFields()`가 메시지를 버린다. 다른 라이브러리의 로그 경고는 메시지 없이 위치만 남는다(주소가 들 수 있다).

## 4. 형식

한 줄이 JSON 하나다. 공통 필드: `t`(현지 시각과 시간대), `pid`, `proc`, `ev`(사건 이름).

| `ev` | 남기는 곳 | 주요 필드 |
|---|---|---|
| `app_start` / `app_quit` | Electron | `version`, `electron`, `os`, `arch`, `packaged` |
| `backend_ready` / `backend_start_failed` / `backend_exit` / `backend_spawn_error` | Electron | `code`(실패 코드·종료 코드), `ms` |
| `request` | Electron | `op`, `method`, `status`, `ok`, `code`, `request_id`, `ms` |
| `renderer_gone` / `renderer_unresponsive` / `renderer_error` / `renderer_load_failed` / `preload_error` / `main_exception` / `child_process_gone` | Electron | 이유·종료 코드, 오류 종류·위치 |
| `ai_test` / `ai_test_error` | Electron | 결과 코드, `http`, 네트워크 오류 코드 |
| `backend_start` / `backend_stop` | 백엔드 | `python`, `os`, `sqlite`, `cpus` |
| `exception` | 백엔드·작업자·도구 | `where`(어디서), `chain`(예외 종류·오류 번호·`frames`), 백엔드 요청이면 `request_id`·`route`(경로 틀) |
| `log` | 백엔드·도구 | 경고 이상 로그와 AI 프로파일 제안 진단(개수·코드만) |
| `profile_validation` | 백엔드 | `found`(종류별 파일 수, 모르는 파일은 `unknown`), `kinds[]`, `unknown_files`, `full_trial`, `warnings` |
| `job_finish` | 백엔드 | `status`, `stage`, `code`, `issues` |
| `worker_failed` / `worker_timeout` | 백엔드 | `worker`(작업자 파일 이름), `returncode`, `seconds` |
| `tool_start` / `tool_samples` / `tool_sample_check` / `tool_trial` / `tool_done` / `tool_failed` | Windows 7 도구 | 표본 수, 200행 검증과 전체 시험 파싱 수치, 실패 코드 |

Electron의 `request` 실패에 있는 `request_id`는 백엔드가 준 값(16진수 32자리)이라 백엔드 `exception`의 `request_id`와 이어 볼 수 있다. 백엔드까지 가지 않은 실패(입력 검사 등)는 `null`이다.

## 5. 읽는 법 — "필수 로그를 읽지 못했어요(Sequence)"의 예

파싱 기준 화면에서 검증하면 `profile_validation` 한 줄이 남는다. `kinds`에서 `log_type`이 `sequence`인 항목을 본다.

| 보이는 값 | 뜻 |
|---|---|
| `files: 0`, `found.unknown`이 큼 | 그날 폴더에서 sequence 이름 규칙에 맞는 파일이 없다. 폴더 구조·이름 규칙 문제 |
| `files`>0, `failed`가 있음 | 파일을 열거나 읽다가 실패했다. 같은 시각의 `exception`(`where: parse_file`)에서 예외 종류·`errno`를 본다 |
| `total: 0` | 파일은 있으나 줄이 없다(빈 파일, 읽기 범위) |
| `unmatched.decode_error` | 문자 인코딩이 프로파일(`encodings`)과 다르다 |
| `unmatched.header_mismatch` | 줄 머리(시각·괄호 모양)가 프로파일과 다르다. 기본 프로파일이 이 로그 형식을 모른다 → AI 프로파일(Windows 7 도구)이나 수동 등록 |
| `unmatched.ts_format_mismatch` | 줄 머리는 맞지만 시각 형식이 다르다 |
| `unmatched.no_rule_matched`만 큼 | 줄 머리는 맞고 메시지 규칙이 없다 |

요청 자체가 실패했으면 `request`의 `code`(예: `ROOT_UNAVAILABLE`, `QUERY_BUDGET_EXCEEDED`)와 같은 시각의 `worker_failed`·`worker_timeout`·`exception`을 본다.

## 6. 한계

- 프로세스 여럿이 같은 파일에 덧붙여 쓴다. 같은 순간에 쓴 두 줄이 섞일 수 있다(드묾).
- 네이티브 코드가 프로세스째 죽으면(접근 위반 등) 파이썬 예외가 없어 `worker_failed`·`backend_exit`의 종료 코드만 남는다.
- 화면(renderer) 오류는 오류 종류와 번들 파일·줄만 남는다. 메시지는 화면 값이 들 수 있어 남기지 않는다.
- 하루 20MiB를 넘으면 그날 뒤쪽 기록이 빠진다.
