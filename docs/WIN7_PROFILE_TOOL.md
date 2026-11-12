# Windows 7 AI 프로파일 도구 (-551)

## 1. 왜 따로 있나

- 앱(Electron 45, Python 3.14)은 Windows 7에서 실행되지 않는다.
  - Electron은 23부터, Python은 3.9부터 Windows 7을 지원하지 않는다.
  - 앱이 쓰는 pydantic-core·tiktoken 바이너리는 Windows 10 전용 함수(`ProcessPrng`)를 가져다 쓴다(11-11 확인).
- 멘토 환경에서는 Windows 7 PC만 사내 LLM에 접속되고, Windows 11 PC는 앱은 실행되지만 LLM에 접속되지 않는다.
- 그래서 **AI 프로파일 후보만** Windows 7에서 이 도구로 만들고, Windows 11 앱에 넣어 분석한다.

| PC | 하는 일 |
|---|---|
| Windows 7 (LLM 접속 가능) | 이 도구로 로그 하루를 표본으로 AI 프로파일 후보를 만든다 |
| Windows 11 (앱 실행) | '도구 결과 가져오기'로 `profile.json`·`report.json`을 넣고, 전체 검증·승인 뒤 분석한다(5장) |

- 앱의 'AI 생성'과 같은 순서로 만든다(`ProposalService.propose`): 표본 고르기 → 종류별 AI 생성(설정 → 규칙 묶음 → 최종 점검) → 200행 표본 검증 → 그날 전체 시험 파싱 → 필요하면 실패 규칙만 자동 수정(최대 5번).
- 같은 입력이면 앱과 같은 프로파일이 나온다(`backend/tests/test_profile_tool.py`). 앱 모듈 설정에 PM 별칭이 있으면 `--alias`로 같은 값을 준다.

## 2. Windows 7 준비

| 조건 | 확인 |
|---|---|
| Windows 7 SP1, 64비트 | 시스템 속성 |
| KB2533623 업데이트 | 제어판 → 설치된 업데이트 |
| Universal C Runtime | KB2999226, 또는 'Visual C++ 2015-2019 재배포 가능 패키지(x64)'가 설치돼 있으면 된다 |

- 설치가 필요 없다. 압축 파일 `sherlog-win7-profile.zip`을 풀어 쓴다.
- 압축을 푼 폴더에 `sherlog_profile.bat`, `python\`, `lib\`, `app\`가 있어야 한다.
- 위 조건이 빠지면 Python이 `api-ms-win-crt-*.dll`을 찾지 못한다는 창을 띄우고 멈춘다.

## 3. 쓰는 법

명령 프롬프트에서 압축을 푼 폴더로 이동해 실행한다. 경로 꼴은 앱의 모듈 설정과 같다(`{날짜}` 자리에 YYYYMMDD).

**1) 그날 파일과 추천 종류 보기** — LLM 접속 없이 된다.

```bat
sherlog_profile.bat --template "D:\EQLog\{날짜}\PM1" --alarm-template "D:\Alarm\{날짜}.log" --date 20261106 --pm Module1 --list
```

- 줄마다 `추천 종류  크기  루트  파일`이다. 추천 종류는 앱의 자동 선택과 같은 규칙이다(`sequence_`, `Submodule`, `FUNC_` 같은 이름).
- 추천이 `-`인 파일은 이름으로 종류를 모르는 파일이다. 실제 Sequence 로그인데 `-`이면 다음 단계에서 `--file`로 직접 고른다.
- 알람 로그가 모듈 폴더 안에 있으면 `--alarm-template`을 빼도 된다.

**2) 후보 만들기**

```bat
sherlog_profile.bat --template "D:\EQLog\{날짜}\PM1" --alarm-template "D:\Alarm\{날짜}.log" --date 20261106 --pm Module1 ^
  --url http://<LLM 주소>:<포트>/v1/chat/completions --model <모델 이름>
```

| 옵션 | 뜻 |
|---|---|
| `--url` | OpenAI 호환 요청 전체 주소. 앱의 AI 설정에 넣는 값과 같다. 뒤에 경로를 붙이지 않는다 |
| `--model` | 모델 이름 |
| `--file 종류=파일` | 표본 직접 지정. 종류는 `sequence`·`submodule`·`alarm`, 파일은 `--list`에 보인 이름. 여러 번 쓸 수 있다 |
| `--no-auto` | `--file`로 고른 파일만 쓴다(기본은 고른 파일에 자동 선택을 더한다) |
| `--alias 별칭=PM` | 앱 모듈 설정의 별칭과 같은 값. 같은 설비 로그에 다른 표기(예: 알람의 `PM6`)로 남는 PM. 여러 번 쓸 수 있다 |
| `--name`, `--version` | 후보 프로파일 이름·버전(기본 `win7-ai`, 1) |
| `--instructions` | AI에 줄 추가 안내(2000자 이내) |
| `--out` | 결과 폴더를 만들 위치(기본 현재 폴더) |
| `--timeout` | 전체 제한 시간(초, 1 이상, 기본 900). 파일 목록·표본 읽기·AI 호출·검사를 모두 포함한다. 넘으면 바로 끝내고 빈 결과 폴더를 지운다 |

- 세 종류(sequence, submodule, alarm)가 모두 표본에 있어야 한다. 하나라도 없으면 AI를 부르기 전에 멈추고 `--file`로 고르라고 알린다.
- 표본은 파일당 4 MiB, 합계 16 MiB까지다(앱과 같다).
- AI 후보의 파일 이름 규칙이 고른 표본 파일을 그 종류로 나누지 못하면 실패로 멈춘다(앱의 `file_pattern_mismatch`와 같다). 그 파일을 빼고 조용히 넘어가지 않는다.
- **설비가 아직 쓰고 있는 오늘 날짜는 쓰지 않는다.** 이 도구는 앱처럼 단계마다 원본 변경을 다시 확인하지 않는다.

**키 전달** — 화면·명령 기록에 키가 남지 않게 한다.

- 사내 LLM이 키 없이 http로 열려 있으면 아무것도 하지 않는다(키 없음이 기본).
- 키가 필요하면 `--ask-key`를 붙인다. 입력할 때 화면에 보이지 않는다.
- 또는 실행 전에 같은 창에서 `set /p SHERLOG_AI_KEY=` 로 넣는다. 명령 줄에 키를 직접 쓰지 않는다.
- 키는 https 주소나 같은 PC(127.0.0.1)로만 보낸다. http 원격 주소에 키를 주면 시작 전에 거부한다(앱과 같다).

## 4. 결과

실행할 때마다 새 폴더 `sherlog_profile_<PM>_<날짜>_<시분초>_<임의 글자>`를 AI를 부르기 전에 만든다. 이미 있는 파일을 덮어쓰지 않고, 같은 초에 두 번 실행해도 겹치지 않는다. `--out`에 쓸 수 없으면 AI를 부르기 전에 멈춘다. 실패하면 빈 폴더를 지운다.

| 파일 | 내용 |
|---|---|
| `profile.json` | 프로파일 전체(이름·버전·상태 draft·출처 llm). Windows 11 앱의 '도구 결과 가져오기'로 넣는다 |
| `log_types.json` | 규칙만. '도구 결과 가져오기'가 없는 앱에서 수동 등록 칸에 붙여 넣는 예비용 |
| `report.json` | 표본 검증 수, 전체 시험 파싱 줄 수·비율, 모든 줄을 읽었는지(`all_lines_parsed`), 수동 등록으로 승인할 수 있는지(`manual_registration_approvable`), 자동 수정 횟수, 모델 이름, 토큰 사용량, 고른 표본 파일 |

- 로그 원문은 결과 파일에 넣지 않는다. 다른 PC로 옮기는 것은 규칙과 수치뿐이다.
- 끝에 `완료: 전체 기간 NN.N% 읽음(complete)`처럼 나온다. 괄호 안이 `complete`가 아니면 일부 줄을 못 읽은 후보다.
- **'도구 결과 가져오기'(-555)로 넣으면 앱의 AI 생성과 같은 규칙이 적용된다.** 출처 `llm`이라 하루 전체의 90% 이상을 읽으면 경고와 함께 승인할 수 있다.
- 예비 방법인 수동 등록으로 넣으면 출처가 `manual`이 되어, 전체 시험 파싱에서 읽지 못한 줄이 하나도 없어야 승인된다(`parsing/full_trial.py`의 `can_approve`). 100% 미만이거나 파일 실패·메타데이터 누락이 있으면 도구가 `주의:`로 알리고, `report.json`의 `manual_registration_approvable`이 `false`다.

## 5. Windows 11 앱에 넣기

1. 결과 폴더의 `profile.json`과 `report.json`을 Windows 11 PC로 옮긴다.
2. 앱의 파싱 기준 화면에서 **'도구 결과 가져오기'**를 누르고 두 파일을 함께 고른다(각 2MiB 이하).
3. 가져온 프로파일이 선택되면 표본 검증(전체) → 승인 → 분석 순서로 진행한다. 검증은 Windows 11 PC의 로그로 다시 한다.

- 앱은 가져온 후보를 출처 `llm`의 초안으로 저장하고, `report.json`은 정해진 항목만 '도구에서 가져옴' 기록으로 남긴다([프로파일 API](PROFILES_API.md)의 `importProfile`).
- 같은 이름·버전이 앱에 이미 있으면 거절된다. 도구의 `--version`을 올려 다시 만든다.
- '도구 결과 가져오기'가 없는 앱이면 예비로 '수동 등록(새로 만들기)'의 '로그 종류별 규칙 JSON' 칸에 `log_types.json`을 붙여 넣는다(위의 100% 조건).
- 11-11 확인(합성 로그): 이 묶음(Python 3.8.10)으로 만든 `profile.json`·`report.json`을 가져오기 → 전체 검증 8,521줄 모두 읽음 → 승인까지 됐다.

## 6. 실패 메시지

실패하면 도구 폴더의 `logs\sherlog-debug-YYYYMMDD.log`(-556)를 함께 받는다. 단계별 수치·실패 코드·예외 종류와 코드 위치만 들어 있고 로그 원문·파일 이름·AI 주소·키는 없다. [디버그 로그](DEBUG_LOG.md)

| 메시지 | 할 일 |
|---|---|
| `표본에 로그 종류가 빠졌습니다` | `--list`로 이름을 보고 `--file 종류=파일`로 고른다 |
| `AI 서버에 연결할 수 없습니다` | `--url`·`--model`·네트워크를 확인한다 |
| `AI 후보가 표본 검증을 통과하지 못했습니다(단계 …)` | 모델이 이 로그 모양의 규칙을 만들지 못했다. 표본 파일을 바꾸거나 `--instructions`로 로그 모양을 설명한다 |
| `토크나이저 파일이 없거나 손상되었습니다` / `토크나이저를 사용할 수 없습니다` | 압축을 다시 풀어 `app\backend\tiktoken_cache`가 있는지 본다. 도구는 토큰 사전을 인터넷에서 받지 않는다 |
| `후보의 파일 이름 규칙이 표본 …을(를) …(으)로 나눕니다` | AI가 그 파일 이름을 맞히지 못했다. 그 파일을 `--file`로 다시 고르거나 `--instructions`로 파일 이름 꼴을 알려 준다 |
| `이 PC의 DATA 검사 작업이 실패했습니다(코드)` | 네트워크가 아니라 이 PC의 검사 작업 문제다. 다시 실행한다. 느린 PC에서 반복되면 표본 파일 수를 줄인다 |
| `결과 폴더를 만들 수 없습니다` | `--out` 위치와 쓰기 권한을 확인한다 |
| `목록을 읽는 동안 폴더가 바뀌었습니다` | 설비가 다 쓴 날짜로 다시 실행한다 |

## 7. 묶음 만들기(개발 PC)

1. 아래 파일을 한 폴더(예: `.local/win7`)에 받는다. Git에 넣지 않는다.
   - `python-3.8.10-embed-amd64.zip` (python.org)
   - `wheels/` 아래 `scripts/build_win7_profile.py`의 `WHEELS` 목록(PyPI, cp38 win_amd64)
   - `o200k_base.tiktoken` (openaipublic.blob.core.windows.net, 앱 묶음과 같은 파일)
2. `python scripts/build_win7_profile.py --cache .local/win7` → `.build/win7/profile/sherlog-win7-profile.zip`
   - 파일마다 SHA256을 확인하고, 모든 .pyd·.dll의 가져오기 표를 검사한다(`scripts/win7_imports.py`).
   - API 세트(`api-ms-win-*`, `ext-ms-*`)는 허용 목록으로 본다: UCRT(`api-ms-win-crt-*`), Windows 7 SP1이 가진 세트, Universal CRT 업데이트가 까는 전달 DLL만 통과한다.
   - 일반 시스템 DLL은 Windows 8/10 전용 함수 목록(`ProcessPrng`, `WaitOnAddress`, `GetSystemTimePreciseAsFileTime`, `VirtualAlloc2` 등)으로 본다. 하나라도 가져다 쓰면 묶음을 만들지 않는다.
   - 번호(ordinal)로 가져오는 함수와 실행 중 `GetProcAddress`로 찾는 함수는 '검토'로만 알린다(ws2_32·oleaut32의 오래된 번호들).

**고정한 판과 이유**

| 구성 | 판 | 이유 |
|---|---|---|
| Python | 3.8.10 embeddable | Windows 7에서 도는 마지막 공식 CPython(3.8 바이너리의 마지막 판) |
| pydantic / pydantic-core | 2.7.1 / 2.18.2 | Rust 1.78(2024-05) 전에 빌드돼 `ProcessPrng`를 쓰지 않는다 |
| tiktoken | 0.6.0 | 같은 이유. gpt-4o 토큰 사전(o200k_base)이 없어서 도구가 0.7 이상과 같은 정의로 등록한다. 앱의 tiktoken과 토큰 ID가 같음을 확인했다(문장 31개, 110,680토큰) |
| HTTP | 표준 라이브러리 urllib | 앱의 httpx는 Python 3.9 이상이 필요하다. 요청 본문·헤더는 앱과 같은 함수(`_request`)로 만들고, 프록시·리다이렉트를 따르지 않는다 |

**Python 3.8에서 돌게 바꾼 공유 코드** — 3.14 동작은 그대로다.

- 실행 중 평가되는 `X | None`·`list[...]` 표기가 있는 모듈에 `from __future__ import annotations`를 넣었다. pydantic은 `eval_type_backport`로 읽는다.
- `api/errors.py`는 fastapi·starlette를 응답을 만들 때만 가져온다.
- `ai/toby/profile_provider.py`는 httpx를 호출할 때만 가져오고, 요청 본문 만들기를 `_request`로 나눴다.
- 제안 단계의 순수 규칙(후보·수정 검사, 전체 시험 실패 표본, 사용량 합계)을 `api/proposal_rounds.py`로 옮겨 앱과 도구가 같이 쓴다.
- `Path.is_relative_to`(3.9)와 `asyncio.wait_for`의 TimeoutError(3.11)는 도구 시작 때만 채운다(`profile_tool._python38_backports`).

## 8. 확인하지 못한 것

- 실제 Windows 7 PC에서 실행해 보지 못했다(개발 PC는 Windows 11). 바이너리 검사는 가져오기 표만 본다. 실행 중 `GetProcAddress`로 찾는 함수는 '검토' 목록으로만 알린다(pydantic-core·tiktoken·sqlite3.dll에 있음, Windows 7에서는 대체 경로를 쓰는 패턴이다).
- 실제 사내 LLM과 실제 설비 로그로는 확인하지 못했다. 개발 PC에서는 같은 PC의 가짜 OpenAI 호환 서버로 전체 흐름(3종 생성 → 표본 검증 → 전체 시험 파싱)을 돌렸다.
