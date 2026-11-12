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

## -89 개발 PC 측정 (2026-11-04)

목표 PC 사양과 성능 예산이 아직 정해지지 않아 **개발 PC 관측값**만 기록한다. 목표 PC 통과로 표시하지 않으며, 아래 10분은 멘토가 말한 참고 기준(MM 10/20)이지 합의 예산이 아니다.

환경: Windows 11 Enterprise 빌드 26200, i7-13700H(14코어·논리 20), RAM 31.6GiB, NVMe SSD(NTFS, 여유 약 688GB), Defender 실시간 보호 꺼짐. Node 24.18.0, 동봉 Python 3.14.10·SQLite 3.50.4. dev 88282a2에서 `scripts/build_windows_backend.py`로 만든 번들이며 그 뒤 dev의 backend·scripts·deploy 변경은 없다. 같은 PC에서 다른 개발 작업이 함께 돌았다.

입력은 DATA 생성기의 하루치 설정을 따른다(시드 42, Alarm 없음 → ALARM_UNAVAILABLE).

```powershell
python log_generator/generate_site.py --day --output .build/bench-small --pms 1 --size-mb 8 --submodules 12 --seed 42
python log_generator/generate_site.py --day --output .build/bench-day --pms 1 --size-mb 176 --submodules 90 --seed 42
python log_generator/generate_site.py --day --output .build/bench-cap --pms 1 --size-mb 176 --submodules 1 --seed 42
node --experimental-strip-types scripts/benchmark_analysis_job.mjs --root-template '.build/bench-day/{날짜}/PM1' --date 20261006 --scratch .build/bench-results --bundle .build/windows/backend --timeout-s 1800 --resource-sample-ms 500 --runs 3 > .build/raw/day-complete.json
```

취소는 같은 명령에 `--cancel-at parsing|analysis|saving --poll-ms 100`을 더했다. 소형 입력은 표본 간격 250ms다. `bench-cap`은 Submodule 하나에 바이트를 몰아 `Submodule1_HH.log` 24개가 각각 약 6.4MB(파일 상한 8MiB의 약 76%)다.

### 완료

| 입력 | 회차 | 완료 관측 p50 / p95·max | 회차별 (초) | 트리 CPU 초 | 작업 집합 합계 최대 | DB / WAL 최대 |
| --- | ---: | --- | --- | --- | ---: | --- |
| 소형 8.5MB·412파일·94,346행 | 5 | 29.9초 / 96.8초 | 29.5, 29.9, 28.4, 45.1, 96.8 | 24, 23, 23, 37, 89 | 170.1MiB | 85.4 / 13.8MiB |
| 하루치 177MB·2,230파일·2,048,906행 | 3 | 506.4초 / 965.9초 | 965.9, 506.4, 486.2 | 842, 449, 432 | 1,981.4MiB | 1,877.1 / 15.0MiB |
| 상한 근처 176MB·347파일·2,042,828행 | 3 | 1,458.5초 / 1,732.1초 | 1,732.1, 1,458.5, 465.7 | 708, 1,351, 450 | 2,020.0MiB | 1,877.7 / 14.2MiB |

- 회차마다 결과 건수가 같았다. 하루치는 실행 558,752개·사건 132개, 상한 근처는 실행 565,840개·사건 3개, 소형은 실행 25,601개·사건 2개다. 성능 조정은 하지 않아 조정 전후 비교는 없다.
- 요약 조회 p50은 하루치 1.24초·상한 근처 1.53초, 첫 타임라인은 44~50ms다. 첫 공정이 한 페이지(30행)라 깊은 cursor(`timeline_next`)는 재지 못했다.
- 작업 집합 최대는 모든 회차에서 백엔드 프로세스 하나의 값과 같았고 동시 프로세스는 최대 3개였다. 하루치 분석 단계 취소 시점은 약 0.2GiB, 저장 단계 취소 시점은 약 2.0GiB라 2GiB는 분석 계산 이후 구간에서 생긴다.
- 프로세스 종료 뒤 WAL·SHM은 정리됐고 DB는 하루치 약 1,878.6MiB가 남았다.
- **변동:** 하루치 1회차, 상한 근처 1·2회차, 소형 4·5회차는 같은 결과에 CPU 초를 1.6~3배 쓰거나(상한 근처 1회차는 평균 0.41코어로) 오래 기다렸다. 함께 돈 다른 작업의 영향으로 보이나 원인은 확인하지 못했다. 그 밖의 회차는 하루치·상한 근처 모두 466~506초(약 8분)로 10분 참고 기준 안이지만 여유가 크지 않다. 더 느린 목표 PC나 부하가 있는 PC에서는 넘을 수 있다.

### 취소

| 입력 | 단계 | 회차 | 취소 관측 p50 / max | 취소 뒤 남은 결과 |
| --- | --- | ---: | --- | --- |
| 소형 | 파싱 | 3 | 13.5 / 13.6ms | 실행 0 |
| 소형 | 분석 | 3 | 133.0 / 141.0ms | 실행 0 |
| 소형 | 저장 | 3 | 297.7 / 303.1ms | 실행 5,000 |
| 하루치 | 파싱 | 2 | 11.7 / 11.9ms | 실행 0 |
| 하루치 | 분석 | 2 | 142.9 / 146.1ms | 실행 0 |
| 하루치 | 저장 | 2 | 447.9 / 488.5ms | 실행 5,000 |
| 단일 153MB 파일 입력 | 파싱 | 2 | 18.2 / 19.1ms | 실행 0 |

모든 회차가 HTTP 202·`cancelled`·`USER_CANCELLED`였다. 파싱 단계 취소는 모두 읽은 행 0에서 끝나 큰 파일을 읽는 도중의 취소 지연은 재지 못했다. 하루치 저장 단계 취소의 첫 시도는 시작 약 90초(파싱 중)에 `getJob`이 `BACKEND_REQUEST_FAILED`(연결 오류)로 끝났다. 같은 명령으로 다시 실행한 2회는 정상이었고 재현하지 못했다. 백엔드 stderr는 버리고 임시 결과 폴더는 지우므로 원인 기록이 없다.

### 하루치 단일 파일

`bench-cap`의 `Submodule1_00~23.log`를 시간순으로 이어 붙인 `Submodule1_00.log`(153,418,955바이트·1,663,638행) 하나로 바꾸면 완료 시나리오 명령(기동 포함)이 약 1분 만에 `FILE_PARSE_FAILED`·`REQUIRED_FILE_FAILED`·`EXECUTOR_FAILED`로 실패한다. DATA 파일 상한 8MiB(`engine.MAX_FILE_BYTES`, -239)에 따른 명시적 실패이며 파일을 자르거나 일부만 저장하지 않는다. 하루치 규모 단일 파일을 받으려면 DATA 스트리밍 처리가 필요하다(후속). 11-12 -513부터는 그 파일만 `FILE_TOO_LARGE`로 빠지고 나머지 파일로 분석이 끝난다(작업 has_issues, 실패 파일 목록에 사유 표시).

### 남은 조건

목표 PC 사양·시간/메모리/용량/취소 예산 합의와 그 PC에서 설치파일(-184)로 재측정, 다른 작업 없는 상태의 반복, cold cache, 깊은 cursor, 큰 파일 읽기 도중 취소, 동시 쓰기·CSV·오류 파일·디스크 부족·공유 경로 지연, 정상 기준 비교 포함 시나리오, 임시 파일 크기, 위 연결 오류 재발 여부가 남았다.
