# 1. 빌드·배포 매뉴얼

> 기준: 2026-11-18 · `main` · 멘토 전달 설치본 0.1.14(Package Registry 850)와 같은 코드

GitLab에서 소스를 받은 뒤 SHERLOG 설치파일을 만들고 배포하는 방법이다.

SHERLOG는 Windows용 **설치형 데스크톱 앱**이다. 설치파일 하나에 세 가지가 함께 들어 있다.

- Electron 화면
- 동봉한 Python 백엔드(FastAPI)
- SQLite 결과 DB

서버에 올리는 WAS나 별도 DB 서버는 없다. 백엔드는 앱이 직접 띄우는 자식 프로세스이고, `127.0.0.1`의 임의 포트에서만 요청을 받는다. EC2의 웹 미리보기는 팀 확인용이다(6-3).

## 1. 사용한 제품과 버전

| 구분 | 제품 | 버전 | 근거 파일 |
|---|---|---|---|
| 대상 OS | Windows 10/11 | x64 | `frontend/package.json` `build.win` |
| 데스크톱 런타임 | Electron | 45.0.0 | `frontend/package-lock.json` |
| 화면 | React · React DOM | 19.3.1 | 〃 |
| 화면 빌드 | TypeScript · Vite · electron-vite | 7.0.2 · 8.3.5 · 6.0.0 | 〃 |
| 설치파일 생성 | electron-builder (NSIS) | 26.18.0 | 〃 |
| 백엔드 런타임 | Python (Windows embeddable, 표준 GIL, x64) | 3.14.10 | `.python-version`, `deploy/windows/python-runtime.json` |
| 백엔드 프레임워크 | FastAPI · Uvicorn · Pydantic | 0.162.0 · 0.54.0 · 2.14.1 | `backend/requirements.lock` |
| AI 호출 | httpx · tiktoken | 0.28.1 · 0.14.0 | 〃 |
| DB | SQLite(Python 동봉본 내장), 스키마 v3 | 3.50.4 | 동봉 Python에서 `sqlite3.sqlite_version` 확인 |
| 빌드용 Node.js | Node.js · npm | 22.12 이상(작성 PC v24.20.0 · npm 12.2.2) | `frontend/package.json` `engines` |
| 화면 시험 | Playwright | 1.64.1 | `frontend/package-lock.json` |
| JVM · WAS | 사용하지 않음 | — | — |
| 웹서버 | 앱에는 없음. 미리보기 서버만 Caddy 2(Docker) | caddy:2 | `deploy/preview/compose.yml` |
| IDE | Visual Studio Code. 저장소는 특정 IDE 설정에 의존하지 않는다 | 1.146.0(작성 PC) | — |

- 최종 사용자 PC에는 Python·Node를 설치하지 않는다. 설치파일에 Python 3.14.10과 의존성 wheel이 들어 있다.
- 설치 뒤에는 아무것도 내려받지 않는다. 토크나이저 파일(약 3.6MB)도 빌드 때 받아 넣는다.

## 2. 소스 받기와 빌드 PC 준비

```powershell
git clone https://lab.ssafy.com/s15-final/S15P31B107.git
cd S15P31B107
git switch main
```

| 필요한 것 | 용도 |
|---|---|
| Windows 10/11 x64 | 설치파일 생성(Linux에서는 Wine이 든 electron-builder 이미지가 필요, 6-2) |
| Python 3.12 이상 + pip | 백엔드 번들 조립 스크립트 실행용. 번들 안에는 3.14.10이 들어간다 |
| Node.js 22.12 이상 | 화면 빌드·설치파일 생성 |
| 인터넷 | 처음 빌드할 때 python.org ZIP, PyPI wheel, 토크나이저, npm 패키지, Electron 바이너리를 받는다 |

## 3. 설치파일 만들기

저장소 루트에서 백엔드 번들을 먼저 만든다.

```powershell
python -m venv .build/build-venv
.build/build-venv/Scripts/python.exe scripts/build_windows_backend.py
.build/build-venv/Scripts/python.exe scripts/build_windows_backend.py --verify
```

- 결과: `.build/windows/backend/`. 내용은 Python 3.14.10, wheel 22개, 백엔드·AI 소스, 토크나이저, `manifest.json`이다.
- 받은 ZIP·wheel의 SHA256을 고정값과 대조한다. 다르면 실패한다.
- 두 번째부터는 `--offline`을 붙이면 `.build/download-cache`만 쓴다.

그다음 `frontend`에서 설치파일을 만든다.

```powershell
cd frontend
npm ci
npm run backend:check
npm run package:win
```

- `backend:check`: 번들이 지금 백엔드 소스·lock과 같은지 검사한다. 다르면 번들을 다시 만들라고 멈춘다.
- `package:win`: 타입 검사 → `electron-vite build` → `electron-builder --win nsis --x64 --publish never` 순서로 돈다.

| 결과물 | 위치 |
|---|---|
| 설치파일 | `frontend/release/SHERLOG-<버전>-win-x64-setup.exe` (0.1.14 기준 약 208MB) |
| 설치 없이 실행 | `frontend/release/win-unpacked/SHERLOG.exe` |

**버전 번호:** `frontend/package.json`의 `version`은 0.1.0으로 두었다. 멘토 전달본(0.1.11~0.1.14)은 빌드할 때 버전만 바꿔 만들었다.

```powershell
npx electron-vite build
npx electron-builder --win nsis --x64 --publish never -c.extraMetadata.version=0.1.14
```

## 4. 개발 모드 실행 (선택)

빌드 없이 소스로 실행할 때 쓴다.

```powershell
# 백엔드 시험 (저장소 루트, Python 3.14.10)
py -3.14 -m venv .venv
.venv\Scripts\python.exe -m pip install -r backend/requirements-dev.lock
cd backend
..\.venv\Scripts\python.exe -m pytest

# 화면 + 백엔드 함께 실행 (frontend 폴더)
cd ..\frontend
npm ci
$env:SHERLOG_PYTHON_EXECUTABLE = (Resolve-Path ..\.venv\Scripts\python.exe).Path
npm run dev
```

`npm run dev`는 Electron 창을 띄우고 백엔드(`python -m api`)를 자식 프로세스로 실행한다. 백엔드를 띄우는 방법은 `docs/BACKEND_SETUP.md`, 화면 개발은 `docs/FRONTEND_SETUP.md`에 자세히 있다.

## 5. 빌드·실행 때 쓰는 환경 변수

앱을 쓸 때 사용자가 설정해야 하는 환경 변수는 없다. 아래는 빌드·개발·시험·CI용이다.

| 변수 | 어디서 | 뜻 |
|---|---|---|
| `SHERLOG_PYTHON_EXECUTABLE` | 개발 실행·화면 시험 | 백엔드를 띄울 Python 경로. 설치본은 이 값을 무시하고 동봉 Python만 쓴다 |
| `SHERLOG_BACKEND_BUNDLE` | 백엔드 시험 | `test_windows_bundle_analysis.py`가 검사할 번들 경로 |
| `SHERLOG_PACKAGED_EXECUTABLE`, `SHERLOG_TEST_COPY_PACKAGE`, `SHERLOG_PREVIOUS_INSTALLER` | 설치본 시험 | 설치본 실행 파일 지정, 복사본으로 시험, 이전 설치파일에서 업그레이드 시험 |
| `SHERLOG_DEBUG_LOG_DIR` | 앱 내부 | Electron이 백엔드에 넘기는 디버그 로그 폴더. 앱이 자동으로 정한다 |
| `ELECTRON_RENDERER_URL` | 개발 실행 | electron-vite가 자동으로 정한다 |
| `ELECTRON_SKIP_BINARY_DOWNLOAD=1` | CI·미리보기 이미지 | Linux에서 쓰지 않는 Electron 바이너리 다운로드를 건너뛴다 |
| `VITE_SHERLOG_API=1` | 미리보기 이미지 | 웹 미리보기를 실제 API 연결판으로 빌드한다 |
| `GMS_API_KEY`, `OPENAI_API_KEY` | AI 개발·평가 스크립트 | 앱 밖에서 `ai/toby`를 직접 돌릴 때만 쓰는 키. 앱은 화면에서 저장한 키를 쓴다 |
| `SHERLOG_SESSION`, `SHERLOG_RESULT_DIR`, `SHERLOG_SEED_LOGS` | 미리보기 API 컨테이너 | 세션 토큰, 결과 DB 폴더, 시드 로그 폴더 |
| `MM_WEBHOOK_URL`, `CLAUDE_CODE_OAUTH_TOKEN`, `AI_REVIEW_GITLAB_TOKEN`, `SKIP_BE_TESTS_IN_MR` | GitLab CI/CD Variables | CI 알림, MR AI 리뷰, 리뷰 댓글 쓰기, 비상시 MR 백엔드 시험 건너뛰기 |

## 6. 배포할 때 특이사항

### 6-1. 설치와 실행

- **설치 방식:** NSIS. 현재 사용자 설치이고 관리자 권한이 필요 없다. 설치 경로를 바꿀 수 있고, 설치 뒤 자동 실행은 없다.
- **코드 서명 없음:** 내려받은 설치파일을 실행하면 Windows SmartScreen 경고가 나올 수 있다. **추가 정보 → 실행**을 누른다.
- **오프라인 동작:** 로그 분석·비교는 인터넷 없이 된다. AI 프로파일 생성과 AI 해석만 LLM 서버에 접속한다(외부 서비스 문서).
- **사용자 데이터 위치:** 아래 파일은 앱을 지워도 남는다(`deleteAppDataOnUninstall: false`).

| 파일 | 위치 |
|---|---|
| 결과 DB | `%APPDATA%\sherlog-frontend\results\sherlog.db` |
| 설정 | `%APPDATA%\sherlog-frontend\results\sherlog-settings.json` |
| AI 접속 정보(OS 암호화) | `%APPDATA%\sherlog-frontend\ai-connection.bin` |
| 디버그 로그 | `%APPDATA%\sherlog-frontend\logs` |

- **결과 폴더는 한 앱만 쓴다:** `sherlog.db.lock`으로 같은 결과 폴더를 두 앱이 동시에 열지 못하게 막는다.
- **결과 폴더를 옮길 수 없다:** 설정 파일에 결과 폴더의 절대 경로가 저장된다. 백업·복구는 `docs/DB_PRESERVATION.md`의 `python -m api.result_snapshot` 명령을 쓴다.
- **DB 버전:** 스키마 v3만 연다. 다른 버전이나 손상된 DB는 열지 않고 원본을 그대로 둔다.

### 6-2. CI에서 설치파일 만들기

GitLab CI가 EC2 러너(`sherlog-ci`)에서 Windows PC 없이 설치파일을 만든다(`.gitlab-ci.yml`).

| 계기 | 동작 |
|---|---|
| MR · Run pipeline | `package-backend` ▶를 누르면 번들(`python:3.14.10-slim`) → 설치파일(`electronuserland/builder:wine`)을 만든다 |
| `vX.Y.Z` 태그 | 자동으로 만든다. 태그와 `frontend/package.json` 버전이 다르면 실패한다 |

- 설치파일은 100MB가 넘어 잡 artifact 대신 **Package Registry** `sherlog-windows/<버전>`에 올린다.
- 멘토 전달본은 Windows 개발 PC에서 3장 명령으로 만들었다. `glab api`로 Package Registry에 올렸다.
  - 최신: `sherlog-windows/0.1.14-dev.20261117.30fa39dc` (package 850)
  - 올린 파일: 설치파일, `.sha256`, `BUILD_INFO.json`

### 6-3. 웹 미리보기 서버 (팀 확인용)

`dev`에 병합할 때마다 `preview-deploy` 잡이 EC2에서 Docker Compose로 다시 띄운다(`deploy/preview/`).

| 서비스 | 내용 |
|---|---|
| `caddy` | 80·443을 연다. HTTPS를 처리하고, `/api` 요청에 세션 헤더를 넣는다 |
| `app` | 화면의 웹 빌드(`/`는 API 연결판, `/mockup/`은 목업) |
| `api` | 같은 백엔드. 합성 로그로 모듈을 미리 등록한다. CPU 1개·메모리 2GB 상한이 있다 |

- 주소: https://k15b107.p.ssafy.io
- 서버 전용 파일 `/srv/sherlog-preview/Caddyfile`, `/srv/sherlog-preview/live.env`는 저장소에 없다.
- 결과 DB 볼륨이 없어 배포할 때마다 빈 DB로 시작한다.

## 7. 주요 설정·계정 파일 목록

SHERLOG에는 **DB 접속 계정이 없다.** DB는 사용자 PC의 SQLite 파일이다. 백엔드 HTTP는 실행할 때마다 새로 만드는 세션 토큰(`X-Sherlog-Session`)이 있어야 응답한다.

| 파일 | 내용 |
|---|---|
| `backend/storage/schema.sql` | SQLite 테이블·인덱스·트리거 생성 SQL(스키마 v3). 이전 버전 DDL은 `backend/storage/migrations/` |
| `docs/architecture/ERD.md`, `TABLE_DEFINITIONS.md`, `ERD_CLOUD.sql` | ERD와 테이블별 설명 |
| `exec/DB_DUMP.sql` | 새로 만든 DB의 덤프(3번 문서) |
| `backend/parsing/profiles/dummy_etch.json` | 앱 기본 파싱 프로파일 `기본` v11. 첫 실행 때 DB에 들어간다 |
| `backend/requirements.lock`, `backend/requirements-dev.lock` | 백엔드 실행·개발 의존성(버전 고정) |
| `deploy/windows/python-runtime.json`, `deploy/windows/requirements.lock` | 동봉 Python ZIP 주소·SHA256, Windows wheel 버전·SHA256 |
| `.python-version` | 개발·CI·동봉 Python 버전(3.14.10) |
| `frontend/package.json` (`build` 항목), `frontend/build/installer.nsh` | 앱 ID `com.sherlog.desktop`, 설치파일 설정 |
| `.gitlab-ci.yml` | CI 잡, 설치파일 빌드, 미리보기 배포 |
| 사용자 PC `%APPDATA%\sherlog-frontend\results\sherlog-settings.json` | 등록한 모듈·로그 경로, 모듈별 기본 프로파일, 결과 폴더 경로 |
| 사용자 PC `%APPDATA%\sherlog-frontend\ai-connection.bin` | AI 접속 주소·모델·키. Windows 사용자 계정으로 암호화된다 |
| GitLab Settings → CI/CD → Variables | 5장 표의 CI 변수. 값은 저장소에 없다 |

키·토큰 값은 저장소와 이 문서에 넣지 않는다.
