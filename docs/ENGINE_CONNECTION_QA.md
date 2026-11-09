# 분석 엔진 연결 안내 점검

2026-11-09 · [S15P31B107-384](https://ssafy.atlassian.net/browse/S15P31B107-384) · 이어진 · 1포인트. 착수 기준 `origin/dev 99326a57`. 아래 결과는 기능 브랜치 검증이며 MR·병합 상태는 Jira/GitLab을 따른다.

## 환경과 수정

Windows 실행 폴더의 `frontend/release/win-unpacked/SHERLOG.exe`를 실제로 실행했다(`app.isPackaged=true`). 현재 소스와 고정 lock으로 생성한 동봉 Python 3.14.10·22개 wheel·902개 파일을 사용한다. 없는 외부 Python 경로를 환경에 지정해도 동봉 Python으로 시작하는 것을 확인했다. NSIS 설치/제거·목표 설비 PC·실제 LLM 호출 검증은 아니다.

발견한 작은 문제는 `BACKEND_STOP_FAILED`의 표시 누락이다. 종료 확인 실패 코드가 일반 `BACKEND_UNAVAILABLE`로 바뀌던 것을 전용 제목·앱 재실행 안내·원래 진단 코드로 표시한다. 종료 원인이나 결과 손상을 단정하지 않는다. API·DB·프로세스 제어·시작 제한은 바꾸지 않았다.

실패 7종은 시작 실패·시작 시간 초과·외부 종료·시작 응답 오류·health 실패·종료 확인 실패·연결 상태 조회 실패다. 브라우저 컴포넌트 하네스에서는 각 응답을 주입해 표시를 검증하고, 실행 실패와 외부 종료/복구는 별도의 실제 EXE에서 확인했다. 주입 검증을 7개 실제 장애의 재현으로 세지 않는다.

## 결과 표

| 공통 점검 | 결과 | 근거 |
| --- | --- | --- |
| 정상 흐름 | 통과 | 동봉 엔진 ready 시 안내 숨김. 연결 중·종료 중 및 실패 7종, 해결 방법·원래 진단 코드, 키보드 재연결 확인 |
| 빈 상태 | 통과 | 새 격리 userData에서 설정·분석 이력 없이 시작 성공, 잘못된 오류 안내 없음 |
| 오류 상태 | 작은 누락 수정 / 큰 문제 분리 | 종료 확인 실패 코드 누락 수정. 실제 동봉 Python 실행 파일을 일시 이동한 패키지의 시작 실패와 복구, 테스트 앱이 소유한 Python만 종료한 뒤 안내 확인. 대용량 재연결은 아래 -485로 분리 |
| 많은 데이터·긴 출처 | 표시 통과 / 복구 실패 | 합성 하루 558,752실행·2,048,906이벤트·약1.94GB DB의 요약/공정42개 표시와 연결 안내 확인. 긴 S02 경로가 있는 파싱 기준에서도 안내·본문·푸터 분리. 대용량 강제 종료 후 재연결은 실패 |
| 이동 | 통과 | 설정→홈→새 분석의 S02 10-06 파싱 기준에서 실패·재연결, Esc→임시 저장→홈 이동. 실패 중 안내 한 개, 복구 후 현재 단계/제목으로 초점 복귀 |
| 문구 | 통과 | 기존 6종과 같은 분석 엔진 용어, 종료 확인 실패의 원래 코드·복구 행동 표시. 알 수 없는 코드/내부 경로·문자열은 기존 정제 유지 |
| 키보드·창·테마 | 통과 | Tab·Enter로 상세/재연결, Esc로 작성 창 닫기. 1366×768/1920×1080·라이트/다크에서 안내 가로/세로 잘림 검사. 컴포넌트 하네스도 실제 상단 안내 슬롯을 사용 |

작업 범위의 빈 폴더·권한 없음·AI 503/timeout 자체 처리는 로그/AI 기능의 점검 대상이다. 이 점검에서는 엔진 연결 상태별 안내와 실패 후 화면이 계속 조작되는지를 확인했으며 원인별 외부 환경 장애를 모두 만들어 보지는 않았다. 연결 안내에 화살표 키 전용 동작은 없으며 해당 키의 달력 조작 전체를 이 작업의 통과 범위로 확대하지 않는다.

## 설정 재읽기와 증빙

새 패키지에 S02(`synthetic_logs/team`)의 Module1~3·PM1~3 별칭·알람 경로와 보관 수33을 저장했다. 앱을 닫고 이 테스트 패키지의 동봉 Python만 일시 이동해 시작 실패를 재현했다. 엔진이 없는 동안 격리 설정의 보관 수를77로 바꾸고 실행 파일을 복원한 뒤 Enter로 다시 연결했다. 설정 화면에77이 표시돼 최초 설정 읽기에 실패했던 상태의 재연결 뒤 재읽기를 확인했다. 이미 편집 중인 다른 화면의 입력을 덮어쓰는 동작으로 변경한 것은 아니다.

Jira -384에 `BACKEND_STOP_FAILED-1366-dark.png`(첨부31524), `s02-wizard-exited-1366-light.png`(31525)를 첨부했다. 로컬 Git 제외 증빙:

- `frontend/test-results/startup-guidance-00dBuB/`: 연결/종료 중·실패7종 × 두 해상도 × 두 테마, 총36장. 실제 프로세스 실패가 아닌 컴포넌트 상태 주입 캡처다.
- `frontend/test-results/connection-384-packaged/`: 실제 EXE의 빈 상태, 실행 실패, 설정/파싱 기준/대용량 결과의 엔진 종료 화면20장과 최종 대용량 복구 실패 캡처.
- `.build/connection-384-guidance-smoke.log`, `.build/connection-384-unit.log`, `.build/connection-384-package.log`.

`node --experimental-strip-types --test tests/startup-guidance.test.mjs tests/backend-controller.test.mjs tests/backend-launch.test.mjs` 15개, 보강한 `startup-guidance-smoke.cjs`, 타입/API 생성49작업 검사·빌드·Windows 실행 폴더 패키징이 통과했다. 화면 스모크는 `SHERLOG_PYTHON_EXECUTABLE`에 준비된 개발 Python을 명시했다. 실제 EXE 확인은 위 동봉 Python을 사용했다.

## 분리한 큰 문제

[S15P31B107-485](https://ssafy.atlassian.net/browse/S15P31B107-485): 대용량 결과를 정상 표시한 뒤 테스트 앱의 동봉 Python을 강제 종료하면 다시 연결이 `BACKEND_START_TIMEOUT`으로 실패했다. 같은 DB와 동봉 Python을 실제 BackendController로 별도 재시작해도 20.018초 뒤 동일하게 실패했다. 작은 S02 DB의 종료/복구는 통과했다.

WAL 복구·startup DB 검증 등 단계별 원인은 미확정이며 데이터 손상이나 특정 SQL을 원인으로 확정하지 않았다. 시작20초 제한을 늘려 숨기지 않았다. -485는 담당 이어진·BE·3포인트 초안·해야 할 일/백로그이며 별도 착수·범위 확정이 필요하다. Jira에 `failure.png`(첨부31526), 로컬 `.build/connection-384-large-restart.json`을 근거로 남겼다. 대용량 EXE 검증 전체를 통과로 기록하지 않는다.
