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

이 도구는 개발·동봉 백엔드의 반복 측정에 쓰인다. 목표 PC의 허용 예산, 프로세스 트리 RSS·CPU, 대용량·동시쓰기·취소 및 설치본 검증은 -89/-184의 결과로 관리한다. 배치 저장 내부 계측은 [EVENT_INGEST](EVENT_INGEST.md), BE 2 단계별 계측은 [BE 작업표의 -188 기록](BE_IMPLEMENTATION_STATUS.md)을 사용한다.

## 개발 PC 재현 결과

2026-11-03 Windows 빌드 26200, i7-13700H·RAM 약 32GiB, Node 24.18.0·Python 3.14.10에서 위 입력을 실행했다. 8,542,752바이트의 합성 입력에 대해 세 회차 모두 파일 412개, 읽은 행 94,346개, 실행 25,601개, 사건 2개와 첫 타임라인 30행을 반환했다. Alarm 입력이 없어 ALARM_UNAVAILABLE이 기록됐고, 첫 공정은 한 페이지여서 `timeline_next`가 null이었다.

| 런타임 | 회차 | 완료 관측 | 요약 조회 | 첫 타임라인 |
| --- | --- | --- | --- | --- |
| 개발 Python | 2 | 22.78–26.03초 | 128.3–138.3ms | 132.6–140.2ms |
| Windows 동봉 Python | 1 | 24.78초 | 152.2ms | 159.0ms |

프로세스 종료 뒤 DB는 약 90.6MB였고 WAL·SHM 파일은 정리됐다. 표는 스크립트 동작을 확인한 소수 회차의 관측값이다. 이전 체크아웃을 가리키는 인터프리터는 import 검사에서 거부했다.
