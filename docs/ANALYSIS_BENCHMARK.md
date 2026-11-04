# 실제 분석 HTTP 반복 계측

S15P31B107-263은 기본 실행기를 사용하는 로컬 HTTP 경로를 반복 측정한다. Node 24의 기존 BackendController가 개발 Python 또는 Windows 동봉 Python을 기동한다. 각 회차에 새 임시 결과 폴더를 만들고, 설정·프로파일 승인 이후 기본 실행기를 호출한다.

## 재현

저장소 루트에서 실행한다. 로그 생성에는 일반 Python을 사용하고 분석에 사용할 Python에는 백엔드 런타임 의존성이 필요하다. Windows 번들을 쓸 경우 [번들 조립](WINDOWS_PACKAGING.md#백엔드-번들-생성)을 먼저 수행한다.

```powershell
python log_generator/generate_site.py --day --output .build/bench-site --pms 1 --size-mb 8 --submodules 12 --seed 42
New-Item -ItemType Directory -Force .build/bench-results | Out-Null
node --experimental-strip-types scripts/benchmark_analysis_job.mjs --root-template '.build/bench-site/{날짜}/PM1' --date 20261006 --scratch .build/bench-results --python '.venv/Scripts/python.exe' --runs 2 > .build/bench-dev.json
node --experimental-strip-types scripts/benchmark_analysis_job.mjs --root-template '.build/bench-site/{날짜}/PM1' --date 20261006 --scratch .build/bench-results --bundle .build/windows/backend --runs 1 > .build/bench-bundle.json
```

`--root-template`은 지정 날짜로 치환할 합성 입력 경로다. 기본 PM은 Module1이며 로그에 다른 이름이 있으면 `--pm`과 반복 가능한 `--alias`로 지정한다. `--profile`을 생략하면 dummy-etch를 승인해 사용한다. `--alarm-template`을 생략하면 해당 생성기의 Alarm 입력 없음 정책을 적용하며 작업 진단도 출력한다. `--scratch`에는 이미 존재하는 측정용 결과 디스크의 폴더를 지정한다. 각 회차 종료 후 스크립트가 만든 하위 폴더를 정리한다. 시작 전에 Python 버전과 진입점·실행기·파서의 import 경로를 확인한다. 선택한 체크아웃이나 번들 밖에서 가져오면 계측을 중단한다.

## 출력과 측정 경계

| 출력 | 의미 |
| --- | --- |
| `admission`, `analysis_observed` | 접수 HTTP와 접수 시작부터 완료 관측까지의 wall time(ms). 후자는 접수·HTTP·폴링 간격을 포함하며, 프로세스 기동과 설정·프로파일 승인은 그 전에 수행한다. |
| `summary`, `timeline_first`, `timeline_next` | 작업 요약과 첫 번째 공정의 타임라인 요청 시간(ms). 다음 페이지가 없는 경우 `timeline_next=null`이다. |
| `counts`, `issue_codes` | 작업 파일·읽은 행·실행·사건·첫 페이지 행 수와 작업 진단 코드. 반복 값이 달라지거나 완료 결과가 없으면 비정상 종료한다. |
| `storage` | 기본 FULL 설정에서 폴링 중과 조회 후에 표본으로 읽은 파일별 최대 DB/WAL/SHM 바이트, 종료 직전·프로세스 종료 뒤의 바이트. 최대값끼리의 합은 같은 시점의 사용량을 뜻하지 않는다. |
| `statistics_ms` | 측정 가능한 회차만 센 샘플 수, 중앙값, nearest-rank p95 및 최댓값. 전체 회차 원시 수치도 JSON에 포함한다. |

기본 폴링 간격은 250ms이며 `--poll-ms`로 바꿀 수 있다. `--timeout-s` 기본값은 900초다. 매 회차 새 프로세스와 새 DB를 사용하며 OS 파일 캐시의 상태는 실행 환경에 따른다. 입력은 실행 중 그대로 유지한다.

이 도구는 개발·동봉 백엔드의 반복 측정에 쓰인다. 목표 PC의 허용 예산, 대용량·동시쓰기 및 설치본 검증은 -89/-184의 결과로 관리한다. 배치 저장 내부 계측은 [EVENT_INGEST](EVENT_INGEST.md), BE 2 단계별 계측은 [BE 작업표의 -188 기록](BE_IMPLEMENTATION_STATUS.md)을 사용한다.

## Windows 프로세스 자원 측정

Windows에서는 `--resource-sample-ms 250`을 추가해 각 회차의 `resources`에 자원 표본과 집계를 남긴다. 설정 범위는 50~60,000ms이며 실제 간격은 표본의 `elapsed_ms` 차이로 확인한다. 완료·취소 시나리오와 함께 사용할 수 있다.

```powershell
node --experimental-strip-types scripts/benchmark_analysis_job.mjs --root-template '.build/bench-site/{날짜}/PM1' --date 20261006 --scratch .build/bench-results --bundle .build/windows/backend --resource-sample-ms 250 --runs 3 > .build/bench-resources.json
```

자원 표본은 위처럼 `--bundle`로 측정한다. Windows venv의 `.venv/Scripts/python.exe`는 실제 Python을 자식으로 다시 띄우는 런처라서 샘플러가 받은 백엔드 PID가 Job Object 밖에 있고 `Cannot read the backend working set.`으로 멈춘다(-276). 자원 표본 없이 시간만 재는 위 개발 명령은 venv로 실행해도 된다.

설정·프로파일 승인 후 첫 표본을 읽고, 작업 접수부터 결과 조회까지 관측한 뒤 백엔드 종료 전에 마지막 표본을 읽는다. 샘플러는 별도 프로세스에서 백엔드와 작업자가 속한 Windows Job Object를 조회한다. 조회 핸들은 매 표본을 읽은 뒤 닫는다. Job Object의 사용자·커널 CPU 누적 시간에는 표본 사이에 종료된 작업자도 포함된다. [Microsoft Job Object 설명](https://learn.microsoft.com/en-us/windows/win32/procthread/job-objects)

| 출력 | 의미 |
| --- | --- |
| `tree_cpu_seconds` | 첫 표본 이후 백엔드와 작업자가 사용한 사용자·커널 CPU 초의 합. |
| `cpu_cores`, `mean_cpu_cores`, `peak_sample_cpu_cores` | 각 표본 간격과 전체 관측 시간의 CPU 초를 wall time으로 나눈 값. 2.0은 논리 코어 2개를 계속 사용한 것과 같은 양이다. |
| `tree_working_set_bytes`, `peak_tree_working_set_bytes` | 같은 표본에서 읽은 프로세스별 작업 집합 크기의 합과 그 관측 최대치. 공유 페이지는 프로세스마다 포함될 수 있고 표본 사이의 메모리 최고치는 놓칠 수 있다. |
| `backend_working_set_bytes`, `peak_backend_working_set_bytes` | 백엔드 본체의 표본과 관측 최대치. |
| `active_processes`, `peak_active_processes`, `total_processes` | 표본에 열거된 프로세스 수, 그 최댓값, 종료된 프로세스를 포함한 Job Object의 누적 소속 수. 누적 소속 수에는 준비 단계도 포함된다. |
| `unreadable_processes`, `incomplete_memory_samples` | 종료 경합 등으로 메모리를 읽지 못한 프로세스 수와 표본 수. 해당 표본의 트리 합계는 `null`이고 최대 합계 집계에서 제외한다. |

이 옵션은 개발 PC에서도 반복 측정할 수 있다. 설치파일을 사용한 목표 PC 실측과 합격 판정은 -89에서 진행한다.

2026-11-03 Windows 개발 PC에서 Python 3.14.10, 합성 로그 412개·94,346행과 100ms 설정 간격으로 동봉 백엔드 완료와 개발 백엔드 저장 중 취소를 각 1회 실행했다.

| 시나리오 | 표본 | 트리 CPU 초 | 작업 집합 합계 최대 (MiB) | 동시 프로세스 최대 |
| --- | ---: | ---: | ---: | ---: |
| 동봉 백엔드 완료 | 278 | 22.77 | 161.1 | 3 |
| 개발 백엔드 저장 취소 | 236 | 18.61 | 159.8 | 3 |

두 회차 모두 작업자가 포함된 표본이 있었고 마지막 표본에는 백엔드만 남았다. 완료 회차는 실행 25,601개·사건 2개를 반환했고 취소 회차는 `USER_CANCELLED`와 커밋된 실행 5,000개를 반환했다. 같은 개발 PC에서 검증을 병행하며 얻은 관측값이다.

## 단계별 취소 측정

S15P31B107-268은 `--cancel-at parsing|analysis|saving`으로 취소 시나리오를 실행한다. 같은 합성 입력으로 단계를 각각 측정한다. 예를 들어 동봉 백엔드의 저장 단계는 다음과 같이 반복한다.

```powershell
node --experimental-strip-types scripts/benchmark_analysis_job.mjs --root-template '.build/bench-site/{날짜}/PM1' --date 20261006 --scratch .build/bench-results --bundle .build/windows/backend --cancel-at saving --poll-ms 100 --runs 3 > .build/bench-cancel-saving.json
```

`getJob`에서 지정된 `stage`가 처음 관측되면 `cancelJob`을 한 번 호출한다. 요청과 직전 폴링 사이에 작업 단계가 바뀔 수 있어 직전 단계와 종료 단계 모두 기록한다. 지정 단계를 놓치거나 HTTP 202, 최종 `cancelled`, 요약 진단 `USER_CANCELLED`를 확인하지 못하면 비정상 종료한다. 실행 시간이 짧은 단계는 더 큰 합성 입력 또는 짧은 폴링 간격으로 관측한다.

| 출력 | 의미 |
| --- | --- |
| `cancel_http` | 취소 POST 호출 시작부터 응답 수신까지의 wall time(ms). |
| `cancel_observed` | 같은 호출 시작부터 POST 또는 후속 GET에서 종료 상태를 처음 관측할 때까지의 wall time(ms). 폴링 지연을 포함하며 이후 요약 조회·프로세스 종료 시간은 별도다. |
| `cancellation` | 직전 관측의 상태·단계·파일/행 진행과 종료 상태·단계. |
| `counts`, `issue_codes`, `storage` | 취소 뒤 보존된 부분 결과 및 진단, 단계 중 관측한 DB/WAL/SHM 크기. 취소 시점에 따라 부분 건수가 달라질 수 있으므로 회차별 수치를 그대로 기록한다. |
| `statistics_ms` | 취소 원시 수치의 샘플 수·p50·p95·max. |

`--cancel-at` 없이 실행하면 기본 완료 시나리오를 측정하고 회차 간 결과 건수와 진단을 대조한다. 취소 지연은 작업 상태 기준으로 관측한다. 설치파일의 종료·복구 및 목표 PC의 허용 예산 판정은 -184/-89에서 별도로 확인한다.

2026-11-03 Windows 개발 PC, Node 24.18.0·Python 3.14.10, 합성 로그 412개·94,346행에서 100ms 간격으로 폴링했다. 아래는 취소 POST부터 종료 상태 관측까지의 값이다.

| 런타임 | 단계 | 회차 | p50 (ms) | p95 / max (ms) |
| --- | --- | ---: | ---: | ---: |
| 개발 Python | 파싱 | 2 | 12.9 | 14.1 |
| 개발 Python | 분석 | 2 | 135.0 | 142.5 |
| 개발 Python | 저장 | 2 | 213.6 | 231.5 |
| 동봉 Python | 저장 | 1 | 221.0 | 221.0 |

모든 회차에서 HTTP 202와 `USER_CANCELLED`를 확인했다. 저장 중 취소 뒤 커밋된 실행 5,000개가 요약에 남았다. 별도 1MiB 입력에서 긴 폴링 간격으로 저장 단계를 놓친 경우 성공 표본을 출력하지 않고 임시 결과를 정리했다.

## 개발 PC 재현 결과

2026-11-03 Windows 빌드 26200, i7-13700H·RAM 약 32GiB, Node 24.18.0·Python 3.14.10에서 위 입력을 실행했다. 8,542,752바이트의 합성 입력에 대해 세 회차 모두 파일 412개, 읽은 행 94,346개, 실행 25,601개, 사건 2개와 첫 타임라인 30행을 반환했다. Alarm 입력이 없어 ALARM_UNAVAILABLE이 기록됐고, 첫 공정은 한 페이지여서 `timeline_next`가 null이었다.

| 런타임 | 회차 | 완료 관측 | 요약 조회 | 첫 타임라인 |
| --- | --- | --- | --- | --- |
| 개발 Python | 2 | 22.78–26.03초 | 128.3–138.3ms | 132.6–140.2ms |
| Windows 동봉 Python | 1 | 24.78초 | 152.2ms | 159.0ms |

프로세스 종료 뒤 DB는 약 90.6MB였고 WAL·SHM 파일은 정리됐다. 표는 스크립트 동작을 확인한 소수 회차의 관측값이다. 이전 체크아웃을 가리키는 인터프리터는 import 검사에서 거부했다.
