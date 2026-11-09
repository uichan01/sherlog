# 대용량 결과 DB의 엔진 재시작

2026-11-09 · [S15P31B107-485](https://ssafy.atlassian.net/browse/S15P31B107-485) · 이어진 · 확정 3포인트 · 활성 6주차 · 기한 2026-11-16. 기준 `origin/dev 6bb25ea9`. 기능 브랜치 검증 기록이며 dev 병합·설치 배포 완료와 구분한다.

## 확인한 병목과 변경

기존 DB 시작은 OS 소유 잠금을 확보한 뒤 읽기 전용 연결에서 버전·DDL·외래 키 전체를 검사한다. 이후 쓰기 연결에서도 같은 `_verify`를 반복해 `PRAGMA foreign_key_check`가 결과 행 전체를 두 번 훑었다. 격리 1.94GB DB의 SQL 계측에서 첫 검사는 3.9437초, 두 번째는 3.9998초, 저장 런타임 준비는 7.9714초였다. API import·Electron 준비 시간은 이 계측에 포함하지 않는다.

기존 DB는 읽기 전용 검증 한 번을 통과한 뒤 쓰기 연결을 연다. 같은 소유 잠금 안의 중복 검사만 제거한다. 새 DB는 DDL 생성 후 기존 전체 검증을 유지한다. 손상·지원하지 않는 버전·DDL 불일치의 거부, WAL 설정, 잠금과 쓰기/읽기 경계, 백업·이전 도구의 전체 검증은 유지한다. 외부 SQLite 도구의 동시 수정은 기존과 같이 지원하지 않는다. DB v3·API 계약·엔진 시작 제한 20초·프로세스 제어는 변경하지 않았다.

최초 -384 EXE 점검에서는 엔진 강제 종료 뒤 재연결이 `BACKEND_START_TIMEOUT`이었고 별도 동봉 Python도 20.018초에 실패했다(Jira 첨부31526). 이번 수정 전 재측정은 캐시가 데워진 상태에서 소스와 이전 패키지 모두 성공했다. 따라서 최초 시간 초과의 유일한 원인을 특정하거나 이번 수정 전후를 20초 실패→성공의 동일 조건 비교로 주장하지 않는다. WAL 크기는 이번 조사 시 0바이트였으며 WAL 복구가 최초 원인인지는 미확정이다. 확인된 중복 전체 검사를 없애 시작 여유를 확보한 변경이다.

## 같은 합성 DB의 측정

Windows 11 개발 PC, Python 3.14.10·SQLite 3.50.4. 실제 BackendController의 시작 제한은 20초다. 측정은 각 조건 1회이며 냉간 디스크·모든 PC의 보장을 뜻하지 않는다.

| 조건 | 최초 시작 | 소유 Python 강제 종료 후 재시작 | 결과 |
| --- | --- | --- | --- |
| 수정 전 최신 dev 소스 | 10.5974초 | 8.8353초 | 모두 ready |
| 수정 전 이전 동봉 Python | 11.8925초 | 9.2706초 | 모두 ready |
| 수정 후 소스 | 4.7249초 | 4.7495초 | 모두 ready |
| 수정 후 Windows 실행 폴더 EXE | 아래 정상 재개 참조 | 키보드 재연결 12.0586초 | ready·안내 숨김·공정42개 유지 |

수정 후 SQL 계측은 외래 키 검사 한 번 4.1725초, 저장 런타임 준비 4.2014초였다. EXE의 정상 앱 종료 후 다시 열기는 창 시작까지 포함해 6.3772초였다. EXE 재연결 측정은 Enter부터 ready와 안내 숨김까지 포함한다. 서로 다른 측정 경계를 단일 성능 수치로 합치지 않는다.

현재 소스와 고정 lock으로 동봉 Python·22개 wheel·907개 파일을 새로 생성한 `frontend/release/win-unpacked/SHERLOG.exe`를 실행했다. `app.isPackaged=true`이며 외부 Python 경로를 없는 파일로 지정해도 동봉 엔진을 사용했다. 테스트 앱 메인 PID의 직접 자식이고 실행 경로가 이 패키지 Python과 일치하는 프로세스만 종료했다. 일반 사용자 앱이나 결과는 사용하지 않았다.

작은 새 S02 userData에서도 빈 상태 시작, 모듈3개 설정 저장, 동봉 Python 임시 부재의 실행 실패, 복원 후 키보드 재연결, 최초 실패 뒤 설정 보관 수33→77 재읽기를 확인했다. 설정 화면과 새 분석의 파싱 기준 단계에서 강제 종료·연결 안내 한 개·복구 후 초점 복귀가 통과했다. 작은 DB의 세 재연결은 1.9328~1.9416초였다. 1366×768/1920×1080·라이트/다크의 안내 캡처와 가로 범위 검사도 통과했다.

## 데이터와 근거 보존

같은 격리 합성 결과의 DB 전체 SHA256, 설정 원형 바이트 SHA256, 스키마 v3, 12개 테이블의 행 수와 대표 원문 근거를 테스트 전후 대조해 모두 일치했다. DB는 1,941,164,032바이트이며 SHA256은 `4fab1624dff169a43502413d0699b25fd1ea0d590e093b81ae90aa78947fbbfa`다.

| 테이블 | 전후 동일 행 수 |
| --- | --- |
| analysis_job / log_file / parsing_profile | 1 / 2,230 / 2 |
| parsed_event / execution / event_link | 2,048,906 / 558,752 / 372,915 |
| incident / incident_evidence | 155 / 416 |
| ai_analysis / normal_baseline / baseline_execution / error_dictionary | 각각 0 |

대표 근거는 `Module1/20261006/PM1/FUNC_FNC_PROC_01.log:1`, Timestamp `2026-10-06T01:01:38.452`, byte_offset 0, 저장 파일명 `20261006/PM1/FUNC_FNC_PROC_01.log`다. API 요약의 실행558,752개·사건155개·PROC21/POST21/orphan_end0 및 화면 공정42개를 재시작 뒤 확인했다. 대용량 fixture의 AI/정상 기준은 비어 있으므로 이 테이블의 실제 행 보존은 전체 관계를 채우는 별도 보존 회귀로 검증했다. 합성 입력177.1MB·2,230파일로 실제 분석한 결과이며 실제 설비 로그가 아니다.

## 회귀와 재검증

`test_existing_result_startup_stays_within_one_integrity_traversal_work_budget`는 기존 DB에 유효한 참조 이벤트8,000개를 더하고 SQLite VM 명령 수로 전체 검사 한 번과 메타데이터 준비의 예산을 정한다. 벽시계 속도에 의존하지 않으며 수정 전 두 번째 검사에서 실패하고 수정 후 데이터까지 보존해 통과했다. 기존 손상 FK·DDL·버전·읽기 전용·소유 잠금·충돌/WAL 검사를 함께 유지한다.

```powershell
# backend에서 실행: 일반55개와 slow6개, 합계61개 통과
.venv/Scripts/python.exe -B -X utf8 -m pytest tests/test_storage_runtime.py tests/test_result_preservation.py tests/test_executor_recovery.py -q --basetemp ../.build/test-485-storage --tb=short -o faulthandler_timeout=60
.venv/Scripts/python.exe -B -X utf8 -m pytest tests/test_storage_runtime.py tests/test_result_preservation.py tests/test_executor_recovery.py -q -m slow --basetemp ../.build/test-485-storage-slow --tb=short -o faulthandler_timeout=60
# frontend에서 실행: 소유 프로세스·재시작/실행 경로 회귀13개 통과
node --experimental-strip-types --test tests/backend-controller.test.mjs tests/backend-launch.test.mjs
```

공식 `scripts/build_windows_backend.py --offline`·`npm run package:win:dir`의 동봉 엔진 생성, 타입/API 생성49작업 검사와 Windows 패키징이 통과했다. Git 제외 로컬 증빙은 `.build/startup-485-probe.log`(수정 전 SQL), `.build/restart-485/`의 `probe-fixed.jsonl`·`source-baseline.json`·`source-fixed.json`·`preserved-before.json`·`preserved-after.json`·빌드/패키지 로그와 `frontend/test-results/restart-485-packaged-1794205524237/verification.json`·화면20장이다. 이전 `.build/connection-384-large-restart.json`은 이번 수정 전 성공 재측정으로 갱신됐으므로 최초 실패의 원본 JSON이라고 부르지 않는다.

실제 NSIS 설치/제거, 최초 보고자 DB·목표 설비 PC, 냉간/저속 디스크와 실제 LLM 호출은 미검증이다. 이 변경은 로컬 재시작 비용을 줄이며 전체 DB 검사를 비동기로 미루거나 손상 검사를 생략하지 않는다.
