# FRONTEND 실행 환경

## 범위

Electron + React + TypeScript 기본 앱과 폴더 선택만 구현한다. 홈, 분석 마법사, Python 프로세스, 파싱, API, AI 호출은 포함하지 않는다. 연결된 Jira 이슈가 이번 요청에서 확인되지 않아 `feat/electron-react-setup`을 사용한다.

## 실행

Node.js 24.18.0 / npm 11.16.0에서 검증했다. `package-lock.json`을 유지하고 팀원은 같은 Node 24 계열을 사용한다.

```powershell
cd frontend
npm ci
npm run dev
```

| 명령 | 동작 |
| --- | --- |
| `npm run dev` | React 개발 서버와 Electron 실행, 화면 변경 자동 반영 |
| `npm run dev:web` | 브라우저 개발 서버. 출력된 로컬 URL을 브라우저에서 연다 |
| `npm run typecheck` | 전체 TypeScript 타입 검사 |
| `npm run build` | 타입 검사 후 Electron main/preload/renderer 빌드 |
| `npm start` | 빌드된 Electron 앱 확인. 먼저 build 실행 |
| `npm run build:web` | 브라우저용 정적 파일을 out/web에 생성 |
| `npm run package:win` | Windows 실행 폴더 release/win-unpacked 생성 |
| `npm run test:smoke` | 별도 프로필의 Chrome + 빌드된 Electron 통합 테스트. 먼저 build 실행 |
| `npm run test:packaged` | 패키지 EXE 통합 테스트. 먼저 package:win 실행 |
| `npm run licenses:report` | lockfile과 설치본 고지 파일 목록으로 라이선스 보고서 갱신 |

패키지는 설치 프로그램이 아닌 서명 없는 실행 폴더다. `SHERLOG.exe`만 복사하지 말고 폴더 전체를 배포한다. 정식 아이콘·서명·설치 프로그램은 후속 작업이다. 개발 의존성 설치/최초 패키징에는 인터넷이 필요하며, 완성된 앱의 폴더 선택과 테마 전환에는 외부 연결이 없다.

npm이 설치 스크립트를 제한해 `Electron uninstall`이 나오면 Electron 패키지의 공식 설치 단계를 실행한다.

```powershell
node node_modules/electron/install.js
```

## 구조와 계약

```text
frontend/
  src/main/index.ts          창, 앱 종료, 폴더 선택 dialog와 IPC 검증
  src/preload/index.ts       window.sherlog.selectFolder만 노출
  src/shared/desktop.ts      IPC 채널과 결과 타입
  src/renderer/src/          React 화면과 브라우저 어댑터
  config/renderer.ts         공유 CSS 폰트 처리, 개발용 React Refresh CSP
  electron.vite.config.ts    Electron 개발·빌드
  vite.web.config.ts         브라우저 개발·빌드
```

`window.sherlog.selectFolder(): Promise<FolderSelection>` 결과:

- `{ status: 'selected', path: string }`: main에서 받은 실제 폴더 경로
- `{ status: 'cancelled' }`: 기존 선택을 유지
- `{ status: 'error', message: string }`: 사용자용 오류 표시

React → preload → main → Windows 폴더 선택창 → 결과 반환 순서다. `contextIsolation`과 sandbox를 켜고 Node integration은 끈다. IPC는 해당 창의 main frame만 허용하고, 추가 창과 다른 URL로의 이동은 차단한다. 범용 ipcRenderer, 파일 읽기, 쉘 실행은 renderer에 노출하지 않는다.

브라우저에서는 Electron API가 없어도 동작한다. 고정 `MOCK:/SHERLOG/20261014/Module1` 경로를 반환하고 화면 안내·버튼·필드에 목업임을 표시한다. 실제 로컬 파일 시스템을 읽거나 파일을 업로드하지 않는다. 데스크톱 경로는 메모리에만 유지하며 앱 종료 시 초기화한다. 테마만 localStorage에 저장하고 접근이 막혀 있어도 동작한다.

## 디자인과 의존성

`docs/design/tokens.css`와 `components.css`를 직접 재사용한다. 원본 토큰 파일을 복제하지 않는다. 아직 번들하지 않은 Pretendard 선언은 빌드 플러그인에서 제거하고 맑은 고딕·Consolas·시스템 글꼴을 쓴다. 별도 폰트/아이콘 파일과 CDN은 사용하지 않는다. 추후 폰트 번들 시 OFL 원문을 포함한다.

개발용 React Refresh에는 inline script가 필요해 serve 모드에서만 CSP를 완화한다. 배포 HTML의 script-src는 self를 유지한다. 패키지 앱은 ELECTRON_RENDERER_URL을 무시하고 로컬 빌드만 연다. 개발 URL은 http://127.0.0.1만 허용한다. Vite가 CommonJS 설정의 향후 native loader 전환 경고를 표시할 수 있으며 현재 실행/빌드에는 영향이 없다.

의존성 버전은 frontend/package-lock.json으로 고정한다. 직접 의존성의 라이선스는 React/React DOM, electron, electron-vite, Vite, React 플러그인, TypeScript 및 타입 패키지, electron-builder 설치본의 LICENSE를 확인한다. React·Vite·Electron·electron-vite·electron-builder는 MIT, TypeScript는 Apache-2.0이며 배포 시 Electron/Chromium의 LICENSE·LICENSES.chromium.html을 포함한 생성 폴더를 유지한다. 세부 목록은 frontend/THIRD_PARTY_LICENSES.md에 기록한다.

## 이번 재검증 기록 (2026-10-26)

이전 대화의 통과 여부를 사용하지 않고 현재 파일로 재실행했다. Playwright는 저장소의 앱을 검증하는 개발 의존성이고, 시스템 Chrome을 별도 테스트 프로필로 실행한다. 실제 사용자 Chrome 프로필은 사용하지 않는다. Chrome이 없으면 브라우저 검증에는 Chrome 설치 또는 테스트 런처 변경이 필요하다.

| 항목 | 결과 / 확인 방식 |
| --- | --- |
| 원격/브랜치 | fetch 성공, HEAD와 origin/dev 모두 29ef702, 커밋 차이 0/0. feat/electron-react-setup 유지 |
| 타입 검사 | npm run build 및 build:web에 포함된 tsc --noEmit 통과 |
| 빌드 | Electron main/preload/renderer 및 웹 빌드 통과 |
| 패키징 | Windows x64 실행 폴더 생성 성공. 기본 아이콘, 서명 없음 |
| 브라우저 UI | 실제 Chrome에서 React 렌더링, 목업 안내·버튼·경로, 테마 저장과 새로고침 확인, pageerror 없음 |
| 빌드 앱/패키지 EXE | file URL의 실제 창 표시, preload API 존재, renderer require 없음, sandbox/contextIsolation=true, nodeIntegration=false 확인 |
| 폴더 선택·취소·오류 | OS dialog 응답만 테스트에서 대체. 실제 React→preload→main IPC를 통과한 한글·공백 경로 표시, 취소·오류 시 이전 경로 유지, 오류 문구 확인 |
| 중복 방지 | 처리 중 버튼 disabled 확인. 동시 preload 요청 2개에서 main의 dialog 호출 1회 확인 |
| 테마 | 두 방향 전환, 실제 입력 배경색, 프로세스 재실행 시 변경한 테마 유지 확인 |
| 종료·재실행 | BrowserWindow.close() 후 Electron 루트 프로세스 exit code 0, 다시 실행 후 폴더 초기화 확인. OS 전체 프로세스를 종료한 것은 아님 |
| 배포 로딩 회귀 | EXE 실행 시 외부 ELECTRON_RENDERER_URL을 주입해도 패키지 file URL만 로드함을 확인 |
| 실제 OS 대화상자 | 후속 확인에서 패키지 EXE의 버튼으로 Windows `로그 폴더 선택` 대화상자가 실제 열림을 확인. 폴더 입력 시 UI 도구가 다른 소유 창으로 좌표를 판정하는 오류를 반환해 중단. 선택 완료·재선택 취소·경로 유지는 실제 OS 응답으로는 미확인 |

테스트 실행:

```powershell
npm run build
npm run build:web
npm run test:smoke
npm run package:win
npm run test:packaged
npm run licenses:report
```

테스트 결과는 `frontend/test-results/smoke.json`, `packaged.json`, 화면 PNG에 기록하며 Git에서는 제외한다. 현재 smoke 7개, packaged 6개 확인 그룹이 통과했다. 통합 테스트 중 실제 OS dialog 대신 응답을 대체한 것은 테스트 프로세스 안에서만 유효하며 앱 소스에 테스트용 IPC나 환경변수 분기를 추가하지 않았다.

검토에서 수정한 문제: 패키지 앱이 외부 개발 서버 환경변수를 따라갈 수 있던 부분을 차단했다. main/preload/renderer 분리, 필요한 IPC만 노출, 호출자 main frame 검증, 팝업·내비게이션 차단, 원본 토큰 재사용은 코드 검토로 확인했다. IPC 거부 분기의 모든 공격 시나리오를 동적 검증했다고 주장하지 않는다.

남은 수동 확인: 실제 Windows 폴더 선택창에서 선택 완료 → 경로 표시 → 재선택 → 취소 → 경로 유지. 대화상자 열림은 확인했고, 도구의 `point ... is over SHERLOG.exe ... not target window` 오류 이후 입력을 반복하지 않았다. 도구 입력 실패를 앱 기능 실패로 해석하지 않는다. 지원 환경 Windows 10 실기기, 코드 서명·설치 프로그램, 다른 PC에서도 별도 검증이 필요하다.

## 변경 단위와 후속 작업

기존 기반 소스와 보완·테스트·문서를 1차 단위로 검토했다. README/PROJECT_SPEC 수정, FRONTEND_SETUP과 frontend 파일은 최초 확인 상태를 보존했고 기존 작업을 초기화·stash하지 않았다. 별도 작업자의 변경으로 식별된 파일은 없지만 미추적 파일의 작성자는 Git만으로 확정하지 않는다. 테스트 출력·패키지·node_modules는 제외한다. 소스 변경이 없어 이미 통과한 테스트는 반복하지 않았다.

기반 작업은 `bc94a0a`로 커밋·푸시하고 dev 대상 MR !35를 생성했다. 이후 사용자 요청으로 MR을 닫았으며 dev에 병합하지 않았다. GitLab API는 기존 Git 자격증명으로 401을 반환하지만, 사용자가 project.ssafy.com 접근을 승인한 후 브라우저의 하수연 계정으로 MR 조회·닫기에 성공했다. API 오류를 계정의 저장소 접근 권한 부족으로 해석하지 않는다. MR 재개·병합은 이번 dev 반영·검증 작업에 포함하지 않는다. [로그 선택 화면 준비](LOG_SELECTION_PREPARATION.md)는 준비 자료이며, 기반 MR의 dev 병합을 확인하기 전에는 2차 화면 코드를 추가하지 않는다.

## 최신 dev 반영 후 확인 (2026-10-26)

- 시작 시 작업 트리는 깨끗했고 별도 작업자의 미커밋 변경은 없었다. `origin/dev`의 `e537c4a`를 기능 브랜치에 병합해 `6fa76af`를 생성했다. 충돌 없이 CI 설정, DATA 파일 경계 처리, 관련 테스트·문서를 보존했다. dev와 main 자체에는 쓰지 않았다.
- 반영 후 `npm run build`, `npm run build:web`, `npm run test:smoke`를 다시 실행해 타입 검사·두 빌드·7개 통합 확인 그룹이 통과했다. Vite의 향후 native config loader 전환 경고는 남아 있지만 현재 빌드는 성공했다.
- Windows 패키지의 main/preload/renderer 파일 5개가 이번 빌드와 바이트 단위로 같음을 확인하고 `npm run test:packaged`의 6개 그룹도 다시 통과했다. 이 테스트의 선택·취소·오류 응답은 여전히 모의 응답이다.
- 이전 MR 검토에서 `npm audit --json`의 알려진 취약점은 0건, 설치 의존성 목록은 정상임을 확인했다. 패키지 app.asar에 React·React DOM·Scheduler의 LICENSE가 포함돼 있었다.
- 실제 Windows 대화상자 열림을 다시 확인했다. 기본 대화상자 입력란의 접근성 정보는 settable이지만 도구의 `set_value`는 `Cannot set a value for an element that is not settable`을 반환해 추가 입력을 중단했다. 이후 사용자가 같은 패키지 앱에서 직접 폴더 선택 → 경로 표시 → 재선택 후 취소 → 기존 경로 유지를 수행하고 모두 정상이라고 확인했다. 이는 사용자 수동 확인 결과이며 에이전트가 OS 입력을 자동 검증한 결과와 구분한다. 위 최초 검증 표의 미확인 기록은 당시 상태다.
- 최신 CI는 backend pytest만 실행하고 프론트엔드 빌드 작업은 없다. MR !35의 파이프라인 실행 기록은 검토 시 0건이었다. 로컬 통과 기록을 원격 CI 통과로 표시하지 않는다. 프론트엔드 CI 추가는 별도 보완 항목이다.

## 문서 간 차이와 미결정 항목

- 저장소 REQUIREMENTS_SPEC v0.2는 코드가 핵심 오류 선별 근거를 계산하고 AI는 요청형 해석을 제공한다. 이전 첨부 v1.3의 AI 미실행 시 핵심 오류 미판정 원칙과 차이가 있다. 이번 최소 화면에는 분석 지표가 없어 영향 없으며 사건 화면 개발 전에 합의한다.
- 디자인 시스템의 이전 rail 목록과 최신 요구사항의 결과·비교·관리 메뉴가 다르다. 이번 화면에는 rail을 만들지 않는다.
- 이번 기능은 폴더 선택 IPC 기반이며 FR-01 전체 경로 관리나 날짜 자동 인식의 완료를 의미하지 않는다. Python 실행 연동도 BE 1과 별도 협의한다.

참고: [electron-vite](https://electron-vite.org/guide/), [Electron 보안](https://www.electronjs.org/docs/latest/tutorial/security).
