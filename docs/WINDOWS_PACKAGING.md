# Windows 패키징 — embeddable Python

> 2026-10-28 · S15P31B107-88 · BE 1 이어진 · B방식 구현, 통합 분석·목표 PC 검증 별도

## 결정과 담당 범위

2026-10-28 사용자 결정으로 PyInstaller 검토안 대신 공식 Windows embeddable Python과 Windows wheel을 앱에 동봉한다. 최종 사용자는 Python·Node·pip를 설치하지 않는다. 설치 후 의존성을 다운로드하지 않는다. Electron main은 `resources/backend/python/python.exe -B -X utf8 -m api`를 실행한다.

- **-88 / 이어진:** Python·의존성·백엔드 코드·데이터 파일 번들, Electron 실행 경로, 공통 패키징 명령과 Windows 동작 검증.
- **-99 / 강현지:** EC2에서 Electron Windows 설치파일을 생성하는 PoC, CI 러너·파이프라인 연결과 본인 Windows 설치 확인. 이 변경은 해당 CI 작업을 새로 등록하거나 실행하지 않는다.
- **-84:** 앱 진입점에 DATA→BE 통합 분석 실행기를 주입한다. 동봉 Python의 실제 분석 경로는 [-261 검증](#동봉-python의-실제-분석-검증)을 따른다.
- **-89:** 실제 목표 설비 PC의 권한·공유 로그·대용량 분석/메모리/응답 검증.

배포본 작성·검증과 공개 배포를 구분한다. `dev → main`, 태그 생성, Release 게시, 코드 서명은 별도 요청 후 진행한다. 로컬 설치파일은 서명되지 않은 PoC이며 `--publish never`로 게시를 차단한다.

## 고정 입력과 버전 정책

DB 보존 지원은 앱/Python 표시 버전과 별도로 [DB 버전과 재설치 보존](DB_PRESERVATION.md)에 명시한다(-197). 현재 스키마 v2·같은 DDL을 사용하는 재설치에서 결과·설정·근거 참조를 보존한다. 업데이트 전 앱을 종료하고 `api.result_snapshot`의 명시적 백업·검증을 사용할 수 있다. 이 명령은 새 번들 생성 후 포함되며 기존 설치본에 있다고 가정하지 않는다. 실제 새 설치파일/목표 PC 검증은 -228/-89와 연결한다.

| 입력 | 기준 |
| --- | --- |
| Python | [python-runtime.json](../deploy/windows/python-runtime.json)의 Windows x64 ZIP·버전·SHA256 |
| Python 의존성 | [Windows lock](../deploy/windows/requirements.lock): Windows 대상으로 해석한 전체 의존성·정확한 버전·허용 SHA256 |
| 버전 제약 | [backend runtime lock](../backend/requirements.lock)의 모든 고정 버전과 일치해야 빌드 가능 |
| Electron/Node 라이브러리 | [package-lock.json](../frontend/package-lock.json), `npm ci` |
| 실행 데이터 | `backend/storage/schema.sql`, `parsing/profiles/`, `parsing/schemas/`, `parsing/dictionaries/` |

운영 런타임과 개발/CI 기준은 **Python 3.14.10 표준 GIL·Windows x64**로 고정한다. 루트 `.python-version`, runtime JSON의 버전/ABI(`cp314`), Windows lock, CI의 `python:3.14.10-slim`을 함께 갱신한다. 3.14는 버그·보안 수정과 공식 바이너리가 제공되는 계열이며, 현재 선택한 패치의 공개 SHA256을 사용한다. [3.14.10 공식 릴리스](https://www.python.org/downloads/release/python-31410/) · [지원 상태](https://devguide.python.org/versions/) · [3.14 일정](https://peps.python.org/pep-0745/).

이전 3.12.10은 초기 PoC 기록이다. 운영 기준에서는 더 이상 사용하지 않는다. 새 보안/버그 수정 릴리스를 적용할 때 공식 ZIP/SHA256·버전·ABI/Windows lock·개발/CI pin을 함께 리뷰하고 아래 실행/업데이트 검증을 반복한다. 버전을 자동으로 최신화하지 않는다.

현재 Windows lock은 14개 런타임 패키지다. numpy는 현재 runtime requirements에 없으므로 추가하지 않는다. 새 패키지나 Python ABI/아키텍처가 추가되면 전체 Windows 의존성을 다시 해석하고 wheel/DLL 및 라이선스를 검증한다.

## 백엔드 번들 생성

조립 스크립트의 최소 호스트는 Python 3.12와 pip이며, 프로젝트 개발/검증과 CI는 Python 3.14.10을 사용한다. 이는 **빌드 도구**이며 배포본에는 pip나 개발 venv를 넣지 않는다. 아래 명령은 저장소 루트에서 실행한다.

```powershell
python -m venv .build/build-venv
.build/build-venv/Scripts/python.exe scripts/build_windows_backend.py
.build/build-venv/Scripts/python.exe scripts/build_windows_backend.py --verify
```

Linux 호스트에서는 동일한 Python 스크립트를 실행한다. Windows Python을 호스트에서 실행하거나 소스를 크로스 컴파일하지 않고, 이미 만들어진 ZIP과 wheel을 조립한다.

```bash
python3 -m venv .build/build-venv
.build/build-venv/bin/python scripts/build_windows_backend.py
.build/build-venv/bin/python scripts/build_windows_backend.py --verify
```

첫 생성은 공식 python.org ZIP과 PyPI wheel을 다운로드한다. ZIP SHA256 및 `pip --require-hashes --only-binary=:all:`을 검사하고, 플랫폼·Python 버전·구현·ABI를 명시한다. `--no-deps`는 의존성을 생략한다는 뜻이 아니라 **이미 Windows 대상으로 해석해 고정한 전체 lock만 설치**하기 위한 옵션이다. 의존성 버전을 빌드 시 새로 해석하지 않는다.

`--offline`은 `.build/download-cache`의 ZIP/wheel만 사용한다. 캐시 누락·해시 불일치·backend lock과의 버전 차이는 실패다. 출력은 `.build` 아래 생성 전용 폴더로 제한하며, 기존 manifest가 없는 디렉터리는 덮어쓰지 않는다.

```powershell
.build/build-venv/Scripts/python.exe scripts/build_windows_backend.py --offline
```

Windows lock 갱신은 의존성을 변경할 때만 수행하고 결과를 리뷰한다. `uv`는 lock 갱신용 도구이며 일반 패키징 실행에는 필요 없다.

```bash
uv pip compile backend/requirements.txt --constraint backend/requirements.lock \
  --python-platform x86_64-pc-windows-msvc --python-version 3.14.10 \
  --only-binary :all: --generate-hashes --output-file deploy/windows/requirements.lock
```

## 배치 구조와 경로 격리

```text
resources/backend/
  python/                     # python.exe, DLL, 표준 라이브러리 ZIP, LICENSE.txt
    python314._pth            # python314.zip / . / Lib/site-packages / ../app
    Lib/site-packages/        # Windows wheel·dist-info·원문 라이선스
  app/api/                    # API·진입점·subprocess workers
  app/parsing/                # DATA 모듈·프로파일·스키마·사전
  app/storage/                # 저장 계층·schema.sql
  app/analysis/               # BE 2 분석 모듈(-18 ordering 포함)
  app/ai/toby/                # Toby 런타임 모듈만(-203, 평가·테스트 제외)
  app/tiktoken_cache/         # gpt-4o 토크나이저 BPE 파일(-228, 설치 후 다운로드 없음)
  manifest.json               # 입력·번들 파일·wheel의 SHA256과 버전
  requirements.lock
  python-runtime.json
  THIRD_PARTY_LICENSES.md
```

`python314._pth`에 등록한 경로만 사용하고 `import site`를 활성화하지 않는다. 사용자 Python·레지스트리·PYTHONHOME/PYTHONPATH·사용자 site-packages를 가져오지 않는다. 설치본은 개발용 `SHERLOG_PYTHON_EXECUTABLE`도 무시한다. 상대 경로는 실행 작업 폴더가 아니라 동봉 인터프리터 위치를 기준으로 정한다. 직접 실행되는 worker의 import는 `api.*`로 명시한다.

부모와 subprocess worker는 `-B`로 설치 폴더에 pyc를 생성하지 않으며 UTF-8 모드를 명시한다. multiprocessing spawn은 부모 플래그와 동봉 `sys.executable`을 사용한다. PyInstaller frozen worker 분기는 추가하지 않는다. -87의 private stdin/ready/health·Windows Job Object·중단 복구를 유지한다.

쓰기 위치는 `app.getPath('userData')/results`다. 결과 DB·설정·소유 잠금·WAL/SHM은 설치 폴더와 분리한다. 제거 시 userData를 삭제하지 않는 NSIS 설정이며, 재설치 후 기존 DB가 미지원 버전이면 초기화하지 않고 거부한다. 백엔드 소스·프로파일과 설정에 API 키를 넣지 않는다.

## Electron 실행 폴더와 설치파일

먼저 백엔드 번들을 만든 뒤 frontend에서 실행한다. `beforePack`은 번들 누락·파일 추가/변조·현재 backend 소스/lock과의 차이를 검사한다. 새 Python 파일도 입력 목록을 비교해 재생성을 요구한다. backend는 app.asar 바깥 `extraResources`로 복사한다.

```powershell
cd frontend
npm ci
npm run backend:check
npm run package:win:dir
npm run package:win
```

- 실행 폴더: `frontend/release/win-unpacked/SHERLOG.exe`
- 설치파일: `frontend/release/SHERLOG-0.1.0-win-x64-setup.exe` (버전은 package.json 기준)
- 설치 방식: NSIS, 현재 사용자, 설치 경로 선택, 관리자 권한 상승 없음, 설치 후 자동 실행 없음, 제거 후 사용자 결과 유지.
- Windows x64만 구성했다. ARM64/32비트는 다른 Python ZIP·wheel/앱 타깃과 별도 검증이 필요하다.
- 앱·설치파일·제거 프로그램은 `frontend/build/icon.ico`를 사용한다. 기존 `assets/brand/favicon.ico`의 원본 프레임을 보존하고 Windows 패키징용 큰 프레임을 추가한다.
- 설치 시작/완료의 사이드바와 설치 과정 상단 배너는 `assets/brand/sherlog-logo.png` 워드마크만 사용한다. `frontend/build/installer.nsh`가 시작 페이지를 추가하며, 원본 이미지와 사용자 데이터를 바꾸지 않는다.
- 브랜드 리소스를 갱신할 때 Windows에서 `frontend/scripts/build-windows-branding.ps1`을 실행하고 생성한 ICO/BMP도 함께 커밋한다. EC2 빌드는 커밋된 리소스를 사용하므로 PowerShell 이미지 생성기를 실행할 필요가 없다.
- Electron/Chromium 라이선스와 frontend 고지를 유지하고 Python 원문 라이선스·각 dist-info 라이선스를 함께 배포한다. 생성한 고지 목록은 법적 검토를 대신하지 않는다.

Linux에서 NSIS를 생성할 때는 Wine 등이 포함된 electron-builder 환경이 필요하다. Windows prebuilt가 없는 native Node 의존성을 추가하면 Linux 빌드가 막힐 수 있다. -99에서 실제 러너·컨테이너 버전/다이제스트와 검증 결과를 기록한다. [electron-builder 다중 플랫폼 빌드](https://www.electron.build/v26/docs/features/multi-platform-build/).

## 검증과 완료 판단

```powershell
# 저장소 루트: 빌드 경계 검사 (다운로드/Windows 실행 없음, Linux CI에도 포함)
python -m unittest discover -s scripts -p test_windows_backend.py
cd frontend
npm run test:bridge:unit
# 실제 Windows 패키지 → sandbox preload → main → 동봉 Python
$env:SHERLOG_TEST_COPY_PACKAGE = '1'
npm run test:packaged:backend
# Windows 실제 ACL·NSIS 재설치/제거·DB 오류 경계 (기존 SHERLOG 설치가 있으면 거부)
npm run test:packaged:storage
# 현재 비관리자 계정의 실제 기본 userData 검사 (기존 앱 데이터/설치가 있으면 거부)
node tests/packaged-default-data.cjs
# 이전 Python 3.12 설치파일에서 새 런타임으로 교체하는 경우
$env:SHERLOG_PREVIOUS_INSTALLER = 'C:\your-cache\SHERLOG-python312-setup.exe'
npm run test:packaged:storage
```

원문 조회용 저장 이벤트는 테스트가 DATA 파서로 만든 합성 이벤트를 종료된 테스트 DB에 심은 fixture다. -84 통합 실행기를 구현하거나 실제 분석 성공을 입증한 테스트가 아니다. `test:packaged:backend`는 앱 자식의 PATH에서 Python/Node를 제거하고 가짜 PYTHONHOME/PYTHONPATH와 개발 Python override를 넣어 격리를 검사한다. Python이 설치된 개발 PC에서 수행한 검사이므로 **Python/Node 미설치 새 Windows VM 검증과 동일하지 않다.**

다음 항목은 실제 결과를 기록한 뒤에만 완료한다.

- 새 Windows 10/11 사용자/VM에서 Python·Node 없이 네트워크를 끊고 설치→기동→종료.
- 새 표준 사용자에서 DB/설정 쓰기 위치 확인. 현재 사용자에서 실제 deny-write 설치 ACL은 별도 통과했다.
- 서로 다른 앱/DB 버전 간 업데이트·마이그레이션과 디스크 부족 안내. 같은 버전 NSIS 재설치/제거 시 선택한 user-data 보존은 별도 검증한다.
- -99의 실제 EC2 생성 설치파일을 Windows에서 실행. → 아래 "-99 EC2 설치파일 빌드"에 기록 (Python 미설치 · Node 설치 PC)
- -184 설치파일에서 실제 분석→원문 조회, -89 실제 목표 PC/공유 경로 검증. 동봉 백엔드 단독 결과는 아래 -261에 기록한다.

연결 실패 시 설치 폴더에 쓰기 권한을 추가하거나 시스템 Python을 설치하는 방식으로 우회하지 않는다. 우선 backend 리소스·manifest·런타임 DLL·사용자 결과 경로·백신 격리 기록을 확인한다. 손상된 앱 리소스는 검증된 설치본으로 교체하고 사용자 DB는 보존한다. DB 버전/구조 오류는 지원 버전·마이그레이션 절차를 확인하며 DB를 삭제해 숨기지 않는다. 민감한 원문·세션·키가 담긴 진단을 외부에 올리지 않는다.

## 동봉 Python의 실제 분석 검증

S15P31B107-261은 Windows 빌드 26200에서 최신 백엔드 소스로 Python 3.14.10 x64 번들을 조립해 검증했다. 고정 ZIP·wheel 캐시를 사용한 오프라인 조립 결과는 wheel 14개와 manifest에 기록된 파일 639개다. Python 빌더와 Node 검사기로 소스 입력 및 번들 파일의 SHA256을 확인했다.

저장소 루트에서 개발용 Python과 백엔드 테스트 의존성을 준비한 뒤 실행한다. ZIP·wheel이 캐시에 있으면 빌드에 `--offline`을 추가할 수 있다.

```powershell
python scripts/build_windows_backend.py
python scripts/build_windows_backend.py --verify
node frontend/scripts/check-backend-bundle.cjs
$env:SHERLOG_BACKEND_BUNDLE = (Resolve-Path .build/windows/backend).Path
cd backend
python -m pytest tests/test_windows_bundle_analysis.py -q
```

테스트는 번들 외부 디렉터리에서 동봉 실행 파일을 절대 경로로 호출한다. PATH는 System32로 제한하고 잘못된 PYTHONHOME/PYTHONPATH를 설정한 채 import 경로가 번들 안으로 제한되는지 확인한다. 실제 HTTP로 프로파일 등록·표본 검증·승인 후 DATA→BE 2 분석을 수행한다. 합성 `proc_10.log` 2행의 오류 Timestamp `2026-10-06T10:00:01.100`을 타임라인·이벤트·원문과 대조한다. AI 비활성 요청은 AI_DISABLED, 사용을 켜고 제공자가 없는 요청은 AI_UNAVAILABLE이다.

테스트용 파일의 읽기 ACL을 제한해 처리 대기 상태에서 취소한 뒤 파일 진단을 확인한다. stdin으로 정상 종료하고 같은 결과 폴더로 재기동해 완료 결과, 취소 상태 및 원문을 다시 조회한다. 검사 실행에 Windows와 SHERLOG_BACKEND_BUNDLE이 필요하다. CI의 Linux 번들 잡은 조립·해시를 검증한다. 실제 AI adapter의 Windows import·주입·호출은 -228, 설치파일·새 Windows PC 검증은 -184 범위다.

## AI 모듈 번들 검증 (-228, 2026-11-04 · 강현지)

-203이 번들 입력에 `ai/__init__.py`와 `ai/toby/*.py`(평가·테스트 제외)를, Windows lock에 `tiktoken`과 그 의존성을 넣었다. -228은 그 번들이 동봉 Python에서 실제로 도는지 확인하고, 빠진 것 하나를 채웠다.

- **빠진 것: 토크나이저 파일.** `ai/toby/provider.py`는 gpt-4o 계열 토큰 수를 `tiktoken`의 `o200k_base`로 센다. `tiktoken`은 이 BPE 파일(약 3.6MB)을 처음 쓸 때 `openaipublic.blob.core.windows.net`에서 받는다. 설치본은 네트워크가 막혀 있으면 첫 AI 분석에서 실패해 `AI_UNAVAILABLE`이 됐다(프록시를 막고 재현). "설치 후 의존성을 다운로드하지 않는다"는 원칙에도 어긋난다.
- **조치:** 빌더가 Python ZIP과 같은 방식으로 받는다(허용 호스트, `TOKENIZERS`에 고정한 SHA256, `.build/download-cache`, `--offline`은 캐시만). 받은 파일을 `tiktoken`이 쓰는 캐시 이름(URL의 SHA1)으로 `app/tiktoken_cache/`에 넣는다. `api.ai_providers`는 그 폴더가 있을 때만 `TIKTOKEN_CACHE_DIR`를 그쪽으로 지정한다(개발 실행에는 폴더가 없어 기존 동작 그대로). `tiktoken`은 읽을 때 같은 SHA256을 다시 검사한다. manifest·Node 검사기는 새 파일을 번들 파일 목록으로 같이 검증한다.
- **결과(dev c578fb8, Windows 11 개발 PC):** wheel 20개·파일 807개. Python `--verify`·Node 검사 통과.
  - `test_windows_bundle_analysis.py` 2개 통과: 기존 실제 분석·취소·재기동, 새 `test_bundle_loads_the_toby_provider_and_its_tokenizer_offline`(PATH System32·잘못된 PYTHONPATH·프록시 차단에서 `app/ai/toby/provider.py`로 provider 생성 후 gpt-4o 토큰 수 계산)
  - 동봉 Python에서 `ai.toby` 모듈 22개와 `api.toby_provider` 모두 import, PYTHONPATH 무시
  - gpt-4o가 아닌 모델은 provider가 거부하고 AI 없이 기동(-193 규칙)
  - 빌드 경계 12개(새: 토크나이저 해시 불일치·오프라인 캐시 누락 거부)
- **남은 것:** 실제 LLM 호출(GMS/vLLM 접속, -200 결정), 사용자가 접속값을 넣는 화면/IPC(-278), 설치파일·새 PC 검증(-184), 목표 PC(-89).

**-184로 넘길 조립·검증 명령**(저장소 루트, 처음 한 번은 온라인으로 캐시를 채운다):

```powershell
python scripts/build_windows_backend.py            # Python ZIP · wheel 20개 · 토크나이저를 받아 조립
python scripts/build_windows_backend.py --verify
node frontend/scripts/check-backend-bundle.cjs
$env:SHERLOG_BACKEND_BUNDLE = (Resolve-Path .build/windows/backend).Path
cd backend; python -m pytest tests/test_windows_bundle_analysis.py -q   # 2 passed
```

## 이번 구현의 실측

Windows 개발 PC에서 공식 embeddable Python 3.12.10·SQLite 3.49.1·Electron 45.0.0으로 검증했다.

- Python wheel 14개, backend 번들 587개 파일의 SHA256/소스 일치 검사와 오프라인 캐시 재조립 성공.
- backend 전체 회귀 611개, bridge 단위/경로 14개, 빌드 경계 5개, API 계약 회귀 14개 통과. 기준 dev 0406bc3에서 화면 모델 83개·타입 검사·Electron 빌드 통과.
- 동봉 Python 실제 API: 설정/ETag·카탈로그·DATA multiprocessing 검증/승인·합성 저장 이벤트의 원문 worker·작업 취소·강제 종료 복구·정상 종료 후 설정 보존 통과.
- 실제 패키지: PATH/PYTHONHOME/PYTHONPATH 격리·한글/공백 설치 및 데이터 경로·카탈로그·DATA spawn·재시작·종료 후 DB 잠금 해제·재실행 후 설정 보존 통과.
- NSIS 설치파일 생성(약 136MB) 및 기존 SHERLOG 설치가 없는 개발 PC의 workspace 전용 한글 경로에 실제 설치→위 패키지 검사→공식 uninstaller 제거 성공. 사용자 일반 설치·결과는 건드리지 않았다.
- 작업 중 추가된 dev 2c7aea9의 웨이퍼 결과 화면을 반영한 뒤 모델 87개·타입 검사·Electron 빌드를 재검증했다. backend 코드가 바뀌지 않은 FE 변경이며 backend 전체 611개는 앞선 기준의 결과다.

611개 backend 회귀의 환경은 기존 개발 Python 3.12.14이며, 동봉 3.12.10은 위 실제 API/worker/패키지 검사로 별도 검증했다. 최초 검증에서 남았던 ACL·재설치 보존 항목은 아래 추가 검증으로 보완한다. 새 Windows/EC2/실제 분석 실행은 별도 조건이다. 설치파일은 Git에 커밋하거나 외부에 게시하지 않는다. 최신 dev 반영 후 결과와 산출물 해시는 MR 검증 기록을 따른다.

## MR !90 추가 검증 (2026-10-28)

- 기존 커밋 bfa4537의 [CI 246353](https://lab.ssafy.com/s15-final/S15P31B107/-/pipelines/246353)는 성공했다. 이후 dev 1e9fe1a의 -18 병합을 반영하고 BE 작업표 충돌을 해결했다. -18은 Jira 완료·dev 병합 근거만 갱신했으며 다른 담당자의 미확인 작업을 완료 처리하지 않았다.
- 새 `analysis` 패키지를 builder와 stale 검사 양쪽에 포함했다. 배포본에서 `analysis.ordering` import/정수 마이크로초 계산, 해당 모듈 회귀 25개, 빌드 경계 6개를 검증했다. 이때 번들은 14개 wheel·589개 파일이다.
- `test:packaged:storage`는 복사한 설치 폴더에 현재 사용자의 실제 NTFS 쓰기/추가/삭제 거부 ACL을 적용한다. 새 파일 생성과 기존 manifest의 쓰기 열기가 권한 오류로 실패함을 먼저 확인한 뒤 실제 패키지의 설정·카탈로그·DATA worker·재시작을 검사한다. 테스트 종료 시 ACL을 복구한다. 파일 속성의 읽기 전용 비트 검사와 구분한다.
- NSIS로 한글 테스트 경로에 설치하고 선택한 user-data의 설정값 37과 DB를 보존한 채 동일 버전 설치파일을 다시 실행한다. 재설치 직후 DB/설정 SHA256 일치와 재실행 후 설정값·health를 확인하고, 공식 제거 후에도 DB/설정 SHA256이 같은지 검사한다. 이는 **동일 버전 재설치 및 선택한 user-data 경로**의 결과이며 다른 버전 마이그레이션·새 사용자 기본 경로 검증은 남는다.
- user_version=999인 합성 DB와 손상된 합성 DB에서 실제 앱의 연결 실패 표시·API 사용 거부·DB 바이트 보존을 통과했다. 기존 정상 DB가 있는 결과 폴더에 실제 deny-write ACL을 설정한 경우도 연결 실패 표시와 기존 DB SHA256 보존을 통과했다. 현재 화면은 공통 연결 실패 안내이며 DB 원인 코드별 상세 UI를 제공한다고 주장하지 않는다.
- 로컬 Docker 엔진이 응답하지 않아 Linux 검증은 MR의 `windows-backend-bundle` 잡으로 수행한다. Windows 런타임을 실행하지 않고 고정 ZIP/wheel 조립·manifest 검증·캐시만 사용하는 재조립을 검사하며 설치파일/Release/바이너리 artifact를 올리지 않는다. -99의 실제 EC2 NSIS 빌드와 Windows 실기기 설치 확인은 별도다.

테스트용 ACL·설치·DB/설정은 저장소 `.build/tests` 아래 생성한다. 기존 SHERLOG 설치가 다른 경로에 있으면 설치/재설치를 거부하며, 제품 코드에 테스트 전용 IPC·환경변수 분기를 추가하지 않는다. 추가 검증의 최종 성공/실패·CI·설치파일 해시는 MR/Jira 기록을 따른다.

추가 CI 246437은 Linux 조립·계약·프론트 검사를 통과했으나 backend 회귀 636개 중 1개가 실패했다(634 성공·1 건너뜀). 실패는 기존 late-provider fence 테스트가 파일 준비까지 포함한 3초 제한을 사용해 AI 호출에 도달하지 못한 경우다. 준비 단계를 3.2초 지연해 기존 실패를 재현하고, 테스트에서 AI 호출 경계에 짧은 제한을 주도록 보완한 뒤 같은 지연에서 통과했다. `AI_TIMEOUT`·지연 응답 차단·정리 전 `BUSY`·DB 미변경·실패 시 정리는 유지하며 제품의 120초 제한은 바꾸지 않았다. 관련 timeout/cancel/shutdown 검사 5개도 통과했다. 최종 전체 CI 결과는 MR/Jira 기록을 따른다.


## 운영 Python 갱신 (2026-10-28)

사용자 요청으로 기존 MR !90에서 운영 런타임을 3.12.10에서 **3.14.10**으로 갱신했다. 공식 ZIP SHA256은 `90905e64a840557d8c1bc4f5b74db3d7ee85e3ffb217611cac1c7813acea4159`이며 CPython `cp314` Windows wheel을 사용한다. runtime 14개·개발 39개 패키지의 버전은 바꾸지 않고 3.14 대상으로 호환성을 다시 해석했다.

`.python-version`을 번들 입력에 포함하고 runtime pin 또는 ABI와 다른 조합은 조립 전에 거부한다. 표준 GIL 실행과 SQLite 3.50.4를 실제 동봉 인터프리터에서 확인했다. 개발/CI 기준도 3.14.10으로 올리며, Windows 전체 회귀는 테스트 전용으로 복사한 공식 embeddable Python에 개발 의존성을 설치해 실행한다. 테스트 도구는 배포 번들에 포함하지 않는다.

`test:packaged:storage`는 `SHERLOG_PREVIOUS_INSTALLER`로 이전 설치파일을 지정할 수 있다. 이전 런타임에서 설정과 합성 draft 프로파일을 저장하고 새 설치파일로 교체한 뒤 실제 Python 버전·health·설정값·프로파일 전체 내용·DB/설정 보존을 확인한다. 이 검증은 Python/SQLite 런타임 교체와 기존 schema=1 DB 호환성을 다루며, 별도 앱 버전이나 DB 스키마 마이그레이션은 남는다. 최종 실행/CI 수치와 설치파일 해시는 MR/Jira 기록을 따른다.


이번 갱신의 Windows 실측:

- 공식 Python 3.14.10에서 backend 전체 **636개 통과**, API 계약 회귀 14개·도메인 회귀 16개·패키징 경계 8개 통과. 패키지/개발 의존성 버전 변경 없음.
- 동봉 Python 3.14.10·SQLite 3.50.4·GIL enabled 확인. wheel 14개·파일 591개의 입력/해시 검증과 실제 API→DATA spawn/프로파일 승인·원문 worker·취소·중단 복구 통과.
- 최신 dev 04a8435의 화면 모델 90개, bridge 단위 14개, 타입 검사·Electron/NSIS 빌드 통과.
- 실제 NTFS 설치/결과 경로 쓰기 거부 ACL, 미지원/손상 DB의 기동 거부와 원본 보존, 동봉 Python 강제 종료 시 자식 정리·무관한 Python 유지 통과.
- 보관한 3.12.10 설치파일로 설치→설정값 37·합성 draft 프로파일 저장→3.14.10 설치파일로 교체→버전/health·설정·프로파일 전체 내용 확인→제거 후 DB/설정 보존 통과.
- 설치파일은 `SHERLOG-0.1.0-win-x64-setup.exe`, **137,576,331 bytes**, SHA256 `2ec6ad33c6981e945ba5e8181999aabc43376eb760ca59ba2b22538ccfc73f4f`. 앱 버전은 0.1.0이며 이번 검증은 Python/SQLite 런타임 교체다.

이 결과는 Windows 개발 PC의 검사다. Python/Node 미설치 새 Windows/표준 사용자·실제 EC2 NSIS 생성(-99)·디스크 부족·별도 DB 스키마 마이그레이션·실제 통합 분석(-84)/목표 PC 검증은 남는다. 운영 Python 버전 갱신은 완료 조건에서 분리해 기록하며 공개 배포·코드 서명·태그는 수행하지 않는다.

## dev 병합 전 추가 검증 (2026-10-28)

최신 dev `c4018e0`의 모듈 비교 화면을 반영하고 모델 96개·타입 검사·Electron/NSIS 빌드를 통과했다. 저장/설정 회귀 110개도 공식 Python 3.14.10에서 통과했다.

- `test_real_sqlite_full_preserves_committed_data_and_writer_recovers`는 실제 writer 연결의 SQLite `max_page_count`를 현재 페이지 수로 제한하고 1MiB 합성 값을 저장한다. 예외를 주입하지 않고 실제 `SQLITE_FULL` → `DB_DISK_FULL`(503) 변환, 앞선 변경의 롤백·기존 데이터 보존·한도 해제 후 재저장·DB 재기동·무결성을 검사한다. 동봉 Python/SQLite/storage에서도 같은 검사를 통과했다. OS 볼륨·WAL·설정 파일의 실제 공간 소진과 사용자 안내까지 검증한 것은 아니다.
- `packaged-default-data.cjs`는 현재 Windows 계정의 비관리자 토큰을 확인하고 NSIS 설치본을 `--user-data-dir` 없이 실행한다. `userData = appData/app.getName()`과 실제 results DB 생성, 설정값 43 저장·backend 재시작·앱 재실행·정상 종료 후 DB 잠금 해제·제거 후 DB/설정 바이트 보존을 통과했다. 기존 기본 앱 데이터나 SHERLOG 설치가 있으면 거부하고 테스트가 만든 경로만 정리한다. 새 계정/새 Windows 검증과 구분한다.
- 최신 설치파일: `SHERLOG-0.1.0-win-x64-setup.exe`, **137,584,634 bytes**, SHA256 `8a996766a57dd5aa0663e992485b720a7f14e67f1c01a61ed887197d2d9100d0`.

이 MR의 dev 병합 기준은 고정 입력/번들 검사, 기존 API/worker 회귀, 실제 Windows 설치·실행과 데이터 보존, 최신 CI 성공 및 충돌/미해결 리뷰 유무다. 새 Windows·목표 PC, -99 EC2 산출물, -84 통합 분석, OS 공간 소진 및 다른 DB 스키마 마이그레이션은 제품 통합/배포 전에 검증한다. dev 병합이 -88 전체 완료나 공개 배포 승인을 뜻하지 않으며 Jira는 남은 완료 조건과 함께 진행 중으로 유지한다. 실제 최신 CI와 MR 검토 상태는 MR/Jira 기록을 따른다.

## -99 EC2 설치파일 빌드 (2026-10-28 · 강현지)

`.gitlab-ci.yml`의 `package-backend` → `package-windows`가 Windows PC 없이 EC2 러너에서 위 번들과 NSIS 설치파일을 만든다. MR·Run pipeline에서는 `package-backend`를 눌러야 돌고(선택 버튼이라 안 눌러도 파이프라인은 통과), `vX.Y.Z` 태그에서는 자동이다. 설치파일은 잡 artifact 한도(100MB)를 넘어서 Generic Package Registry `sherlog-windows/<package.json 버전>-pipeline.<번호>`에 올린다. `vX.Y.Z` 태그에서는 `sherlog-windows/X.Y.Z`로 올리고, 태그와 `frontend/package.json` 버전이 다르면 빌드 전에 실패한다(릴리스 전 `npm version X.Y.Z --no-git-tag-version`). Release 게시·서명·태그는 하지 않는다. 잡 구성은 [CI_PIPELINE](CI_PIPELINE.md) 2장.

| 항목 | 값 |
| --- | --- |
| 러너 | `sherlog-ci` (EC2 Ubuntu, docker 실행기, gitlab-runner 18.11.4) |
| 번들 | `python:3.14.10-slim`에서 `build_windows_backend.py` → `--verify` |
| 설치파일 | `electronuserland/builder:wine` = `sha256:f3a8d451994c881d0972e7b1846ee4d4fdc15eb41fc6b1f350b38cbf99ca90fe`, Node v24.22.1, electron-builder 26.18.0, Electron 45.0.0, NSIS 3.0.4.1. Wine은 NSIS·실행파일 리소스 편집에만 쓰고 Python은 실행하지 않는다 |
| 확인한 산출물 | 커밋 `de18821`(-110 브랜딩 이전), pipeline 145, `SHERLOG-0.1.0-win-x64-setup.exe` 137,588,100 bytes, SHA256 `29eb02ee1b4f59203d07f3cc8516faaaec792b0affa019025bd7007ba0473541` |

Windows 확인 (강현지 PC: Python 미설치, Node 설치됨 — 위 "새 Windows/VM" 항목을 대신하지 않는다):

- Package Registry에서 받은 파일의 SHA256이 CI 출력과 같다.
- 네트워크를 끊고 한글·공백 경로에 설치 → 실행 시 백엔드가 설치본 `resources\backend\python\python.exe`로 뜨고, 창을 닫으면 python.exe가 남지 않는다.
- `SHERLOG_PACKAGED_EXECUTABLE`에 설치본을 지정한 `test:packaged:backend` 통과. 첫 1회는 프로파일 검증 중 창이 닫혀(`Target page ... closed`) 실패했고 이후 반복 실행은 통과했다. 원인은 확인하지 못했다.
- 설치 폴더의 uninstaller로 제거.

초기 PoC(자체 3.12.10 번들)에서 worker 3개가 같은 폴더 모듈을 이름만으로 import해 설치본에서 `ROOT_UNAVAILABLE`로 실패하는 문제를 찾았다. `._pth`가 스크립트 폴더를 `sys.path`에 넣지 않기 때문이며, -88의 `api.*` import로 해결됐다.
