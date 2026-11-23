# FRONTEND 실행 환경

## 전체 화면 영역 확대

2026-11-23 로컬 구현. 상단 **영역 확대** 아이콘 또는 `Ctrl+Alt+Z`를 누르고 드래그해 사각형을 선택한다. 홈·설정·분석 결과·비교·새 분석과 앱 내부 팝업에 공통 적용한다. 새 분석 창에서는 창 오른쪽 위 닫기 옆의 **영역 확대** 버튼을 사용한다. 다른 팝업 때문에 배경 상단 버튼을 누를 수 없을 때는 단축키를 사용한다.

- 최대 400%. 확대 상태에서도 원래 버튼·입력·표·그래프와 스크롤을 조작한다. 화면 캡처나 읽기 전용 복제본이 아니다.
- `Ctrl+마우스 휠`로도 100~400% 배율을 25%p씩 조절한다(위로 확대, 아래로 축소). 영역 선택 없이 바로 사용할 수 있으며 마우스 위치를 기준으로 스크롤을 보정한다. 일반 휠은 원래 스크롤을 유지하고 숫자 입력 위에서 Ctrl+휠을 돌려도 입력값은 바뀌지 않는다. 영역 선택 중에는 휠 확대를 잠시 막는다.
- 본문은 확대 전 너비를 유지해 표와 그래프의 재배치를 줄인다. 오른쪽 위 도구는 원래 크기로 유지하며 `−`·`+`·영역 다시 선택·원래대로를 제공한다. 가로로 벗어난 내용은 아래쪽 가로 스크롤바 또는 Shift+휠로 이동한다.
- 선택 중 Esc는 선택만 취소한다. 확대 상태에서 Esc·원래대로는 배율과 원래 스크롤 위치를 복원하며 열린 작성 창과 입력값은 유지한다. 확대 상태를 디스크에 저장하지 않으며 새로 실행하면 기본 크기로 열린다.
- 평상시 드래그는 텍스트 선택 등 원래 동작을 유지한다. 확대 선택 중에는 아래 버튼을 실행하지 않는다. 창 크기를 바꾸면 진행 중인 선택을 취소한다.
- 새 분석에서는 창 크기·위치·제목·단계·하단 버튼과 배경 화면을 고정하고 스크롤 본문만 확대한다. 선택 영역도 본문 안으로 제한한다. Ctrl+휠은 본문에서만 동작하며 커서 아래 지점을 유지하고, 드래그는 선택한 지점을 본문 중앙으로 옮긴다. 앱 내부 모달도 외곽 크기를 유지하고 내용에만 확대·스크롤을 적용한다. 열린 창의 배율은 배경 배율과 독립적이며 Esc·원래대로는 현재 창의 본문만 복원한다.
- CSS `zoom`을 일반 화면의 body 또는 열린 창의 콘텐츠에 적용하며 Electron main·preload·서버 API·DB·원문 로그는 변경하지 않는다. Windows의 파일/폴더 선택창 같은 OS 기본 대화상자는 앱 DOM 밖이므로 이 기능의 범위가 아니다.

검증: `npm run test:zoom`(영역 계산, 실제 클릭·입력, 앱 내부 팝업·선택 목록, 스크롤, 테마, Esc 복구). 브라우저와 Electron 목업은 사용자 로그·설정에 영향을 주지 않는 격리된 데이터로 검사한다.

2026-11-23 내부 확대 검증: 브라우저·Electron에서 창 외곽/제목/단계/하단 버튼/배경 상단의 좌표 유지, 본문 커서 기준 확대·드래그 중앙 이동, 확대 상태 모듈 선택, 중첩 확인창 복귀, 배경과 독립된 배율을 검사했다. 별도 기존 `test:wizard`는 확대 전 달력과 찾은 로그 패널 높이가 같다는 검사에서 310px 차이로 중단됐다. 확대 래퍼의 레이아웃을 제거한 대조에서도 동일했으며, 이 기존 레이아웃 검사는 통과로 기록하지 않는다.

2026-11-09 -384 연결 안내 점검: 종료 확인 실패(`BACKEND_STOP_FAILED`)의 원래 코드와 전용 복구 안내를 표시한다. 실패7종의 실제 상단 슬롯·키보드·두 해상도/테마 표시와 실제 Windows 실행 폴더 EXE의 동봉 Python 실패/복구·S02 설정 재읽기를 점검했다. 대용량 DB의 강제 종료 후 시작 시간 초과는 별도 Bug -485로 분리했으며 전체 복구 성공으로 표시하지 않는다. [결과 표·증빙·제한](ENGINE_CONNECTION_QA.md)을 따른다.

2026-10-29: [홈·설정 결과 메뉴 이동 수정](NAVIGATION_FIX.md). 기존 결과 문맥으로 이동하며 미저장 입력을 보호하고 결과 필요/실제 API 미연결을 구분한다.

2026-10-29 추가: [실제 결과 후속 연결](RESULT_FOLLOWUP_INTEGRATION.md)에서 사건 조회·미니맵·요청형 AI 관리·네이티브 CSV 저장 통로와 검증/제한을 설명한다. Jira -118 기능 브랜치의 변경이며 전체 분석 실행기·실제 AI 제공자 완성을 뜻하지 않는다.

2026-10-28: [설정 프로파일 관리·월별 날짜](SETTINGS_PROFILE_MANAGEMENT.md)를 연결했다. 실제 프로파일 목록/상세와 모듈별 승인 버전 기본 지정·해제를 기존 ETag 설정 저장으로 처리하고 새 분석에서 우선 선택한다. 현재 표본 재검증은 생략하지 않으며 기본 정상 기준 참조는 보존한다. 모듈 경로 표는 선택 월의 실제 날짜와 빈 월/오류를 구분한다.

2026-10-28: [실제 저장 결과 FE 연동](RESULT_FRONTEND_INTEGRATION.md)을 추가했다. 종료된 실제 작업에서 서버 요약·실행 목록/상세·process 타임라인·이벤트·원문을 조회한다. 저장된 부분 결과·관측 공백·속성 충돌·원문 추가/수정/유실을 구분하며 목업 결과로 전환하지 않는다. 통합 분석 실행기·AI·비교/전체 이력은 계속 미연결이다. 검증은 `npm run test:results:api`다.

2026-10-28: [분석 설정의 날짜 경로 후보](SETTINGS_FRONTEND_INTEGRATION.md)를 실제 inferPathTemplate API에 연결했다. 로그 날짜와 선택 폴더로 단일/복수 후보를 받고 사용자가 명시적으로 적용한다. 후보 적용·목록 적용·ETag 서버 저장을 구분하며 브라우저는 기존 목업이다. 검증 명령은 `npm run test:paths:api`다.

2026-10-28 [실제 작업 접수·상태 연결](JOB_FRONTEND_INTEGRATION.md): 승인 프로파일의 현재 표본 검증 후 명시적 동의로 실제 작업을 접수하고 서버 상태·취소·파일 처리 목록을 조회한다. 기본 실행기는 없어 queued/awaiting_executor로 대기하며 실제 결과나 목업 진행률로 전환하지 않는다. 홈 바로가기·마지막 작업 ID 재조회와 실제 통합 검증 `npm run test:jobs:api`를 추가했다. 아래 단계별 기록의 미연결 설명은 당시 범위이며 현재 경계는 이 문서를 우선한다.

2026-10-28 [실제 프로파일 연결](PROFILE_FRONTEND_INTEGRATION.md): Electron의 로그 선택 → 읽는 방법에서 서버 프로파일 조회·수동 초안 등록/편집·200행 표본 검증·승인을 제공한다. 실제 정상 기준/전체 분석은 미연결이며 선택 확인 후 실제 접수 준비로 이동할 수 있다. 실제 통합 검증은 `npm run test:profiles:api`다.

2026-10-28 [로그 선택 실제 API 연동](LOG_SELECTION_API_INTEGRATION.md): Electron은 저장된 모듈·실제 날짜·파일 메타데이터를 사용한다. 실제 ② 연결은 아래 프로파일 작업에서 추가했다. 브라우저는 기존 목업 마법사이며, Electron 목업 UI 회귀는 테스트 전용 하네스를 명시적으로 사용한다. 실제 빌드 renderer 카탈로그 검증은 `npm run test:catalog:api`다.

2026-10-28 [분석 설정 API 연동](SETTINGS_FRONTEND_INTEGRATION.md): Electron 설정은 서버 조회·파일 저장·재실행 복원을 사용하고 브라우저는 목업을 유지한다. 로그 선택 등 다른 업무 화면의 실제 어댑터 전환은 후속 작업이다. 설정 검증은 `npm run test:settings`, 실제 연동만은 `npm run test:settings:api`로 실행한다.

2026-10-28 [웨이퍼 실행·상세·타임라인](WAFER_RESULT_SCREENS.md) 합성 결과 화면을 연결했다. 목업 진행 완료 → 결과 연결 확인 → 웨이퍼 결과 보기로 진입한다. 결과 전용 검증은 `npm run test:results`, 모델 검증은 `npm run test:model`이다. 실제 실행/타임라인 API와 AI는 미연결이다. 결과 전용 검증과 추가 전체 회귀 중단 항목은 링크 문서에서 구분한다.

2026-10-28 -88에서 [embeddable Python B방식 Windows 패키징](WINDOWS_PACKAGING.md)을 추가했다. 패키징 전에 저장소 루트의 `scripts/build_windows_backend.py`로 동봉 런타임을 생성한다. `package:win:dir`는 실행 폴더, `package:win`은 NSIS 설치파일을 생성한다. `test:packaged:backend`는 실제 패키지와 동봉 Python/worker를 검증한다. 아래의 과거 프론트 전용 패키지 검증 기록과 구분한다.

2026-10-28 -87에서 [Electron–Python 실행·타입 고정 API bridge](ELECTRON_BACKEND_BRIDGE.md)를 추가했다. 개발 실행 전에 backend 의존성과 Python 실행 경로를 준비한다. 기존 화면 어댑터는 목업으로 유지하며 브라우저는 Python을 실행하지 않는다. 아래 초기 범위 설명과 구분한다. `npm run api:generate/api:check`, `test:bridge:unit`, `test:bridge`, `test:bridge:electron`과 새 연결/종료 계약은 해당 문서를 따른다.

홈과 분석 설정은 같은 SideNavigation을 사용하며 홈 상단의 중복 분석 설정 버튼은 제거했다. 메뉴에서 홈↔설정을 이동하고 현재 화면을 강조한다. 메뉴가 있는 화면은 메뉴를 제외한 영역, 메뉴가 없는 분석 화면은 전체 본문 영역을 기준으로 가운데 정렬한다. 숨겨진 메뉴 공간은 예약하지 않는다. 모든 화면의 본문 최대 1108px·안쪽 여백 24px과 고정 스크롤바 공간은 유지한다.

2026-10-27 최초 정렬 변경 후 타입 검사·Electron 빌드·웹 빌드와 회귀 36개·홈 3개·설정 5개 검증 그룹이 통과했다. 이후 메뉴가 없는 화면의 우측 치우침 피드백에 따라 메뉴 예약 공간을 제거했다. 정렬 검사는 홈↔설정의 같은 좌표, 분석 화면의 전체 영역 중앙 배치와 화면 간 같은 너비를 기준으로 갱신했다. OS 선택창 응답은 테스트에서 대체하며 실제 수동 폴더 선택을 새로 확인한 결과는 아니다.

메뉴 예약 공간 제거 후 타입 검사·Electron/웹 빌드와 회귀 36개·홈 3개 그룹을 다시 통과했다. 브라우저와 빌드 Electron에서 분석 각 화면의 좌우 여백 차이가 1px 미만임을 확인했다. 설정 내부 변경은 없어 설정 전용 5개 그룹은 다시 실행하지 않았다.

홈의 분석 설정에서 [모듈·경로/분석 기본값 목업 편집](ANALYSIS_SETTINGS_SCREEN.md)을 제공한다. 세션 저장·되돌리기·이탈 확인과 새 분석 요청 스냅샷까지 연결하며 실제 API·정책 적용·① 경로 목록 변경은 후속 범위다. 프로파일·정상 기준 관리 탭은 준비 중이다. 설정 검증은 `npm run test:settings`다.

설정 1차 및 첨부 15번 반영 후 모델 83개, 기존 통합 36개·홈 3개·설정 5개 확인 그룹이 통과했고 타입 검사와 Electron/웹 빌드가 성공했다. 사용자가 제공한 15번 스크린샷으로 설정 레이아웃을 대조했으며 원본 노드·자산 수치는 호출 한도로 미확인이다. 웹 청크 크기 권고 경고 등 한계는 설정 문서를 따른다.

최신 첫 화면은 [홈·분석 이력](HOME_ANALYSIS_HISTORY.md)이다. 새 분석 시작 → ①~④ → 진행으로 연결하며, 홈에서 기다리는 동안 목업 진행이 계속된다. 이번 세션의 이력만 보유하고 실제 작업/이력 API·영구 저장·결과 본문은 연결하지 않는다. 홈 전용 확인은 `npm run test:home`으로 실행한다.

최신 화면 범위는 ①~④, 프로파일 검토·정상 기준 만들기, [Figma 8번 목업 분석 진행](ANALYSIS_PROGRESS_SCREEN.md)이다. ④의 분석 시작으로 모의 진행·취소·실패/재조회·결과 전달 상태를 확인한다. 실제 작업 API·홈 이력·결과 본문은 후속 범위이며 아래 초기 범위·검증 기록은 당시 이력이다.

2026-10-27 진행 화면 추가 후 모델 64개, 브라우저/빌드 Electron 통합 36개 그룹과 타입 검사·Electron/웹 빌드가 통과했다. 실제 Windows 대화상자·패키지 EXE·작업 API 검증은 이번에 반복하지 않았다. 상세 한계와 Figma 적용 차이는 위 진행 화면 문서를 따른다.

## 범위

Electron + React + TypeScript 실행 기반 위에 새 분석 ① 로그 선택, ② 읽는 방법, ③ 비교 기준 화면을 연결했다. 달력·모듈 선택·목업 요약과 프로파일 선택·200줄 목업 읽기 검사·알람 설정까지이며 전체 홈, 나머지 마법사, Python 프로세스, 실제 파싱·API·AI 호출은 포함하지 않는다. 기반 작업은 MR !35로 dev에 병합됐고 ① 화면은 MR !41로 dev에 병합됐고 ②는 3026400으로 dev에 병합됐고 ③은 acbd616으로 dev에 병합됐고 Figma 4번 프로파일 검토는 2aaf7a0으로 dev에 병합됐고 Figma 6번 정상 기준 만들기는 `feat/baseline-create-screen`에서 커밋·푸시하는 별도 작업이다. [정상 기준 만들기·세션 저장·API 준비](BASELINE_CREATE_SCREEN.md)를 참고한다. [검토 화면·목업 세션 승인·실제 API 연결](PROFILE_REVIEW_SCREEN.md)을 참고한다. [③ 선택·API 연결 준비·검증](BASELINE_SELECTION_SCREEN.md)을 참고한다. [② 실행·설계·검증](PARSING_PROFILE_SCREEN.md)을 참고한다. 동작·Figma 차이·실제/목업 구분·최신 검증은 [로그 선택 화면](LOG_SELECTION_PREPARATION.md)을 참고한다.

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
| `npm run package:win:dir` | 동봉 Python 포함 Windows 실행 폴더 release/win-unpacked 생성 |
| `npm run package:win` | 동봉 Python 포함 Windows NSIS 설치파일 생성, 게시 안 함 |
| `npm run test:smoke` | 별도 프로필의 Chrome + 빌드된 Electron 통합 테스트. 먼저 build 실행 |
| `npm run test:model` | 날짜 계산·선택 차단·실패 재시도·늦은 응답 처리의 모의 어댑터 테스트 |
| `npm run test:packaged` | 기존 화면 패키지 EXE 통합 테스트. 먼저 package:win:dir 실행 |
| `npm run test:packaged:backend` | 실제 패키지→동봉 Python·카탈로그·DATA spawn·재시작·설정 보존 검사 |
| `npm run licenses:report` | lockfile과 설치본 고지 파일 목록으로 라이선스 보고서 갱신 |

패키지는 설치 프로그램이 아닌 서명 없는 실행 폴더다. `SHERLOG.exe`만 복사하지 말고 폴더 전체를 배포한다. 정식 아이콘·서명·설치 프로그램은 후속 작업이다. 개발 의존성 설치/최초 패키징에는 인터넷이 필요하며, 완성된 앱의 폴더 선택과 테마 전환에는 외부 연결이 없다.

npm이 설치 스크립트를 제한해 `Electron uninstall`이 나오면 Electron 패키지의 공식 설치 단계를 실행한다.

```powershell
node node_modules/electron/install.js
```

## 구조와 계약

```text
frontend/
  src/main/index.ts          창, 앱 종료, 폴더/알람 파일 선택 dialog와 IPC 검증
  src/preload/index.ts       selectFolder/selectAlarmFile만 노출
  src/shared/desktop.ts      IPC 채널과 결과 타입
  src/renderer/src/          React 화면과 브라우저 어댑터
  src/renderer/src/log-selection/ 화면·선택 모델·타입·목업 어댑터/fixture
  config/renderer.ts         공유 CSS 폰트 처리, 개발용 React Refresh CSP
  electron.vite.config.ts    Electron 개발·빌드
  vite.web.config.ts         브라우저 개발·빌드
```

`window.sherlog.selectFolder(): Promise<FolderSelection>` 결과:

- `{ status: 'selected', path: string }`: main에서 받은 실제 폴더 경로
- `{ status: 'cancelled' }`: 기존 선택을 유지
- `{ status: 'error', message: string }`: 사용자용 오류 표시

첨부 15번 설정 화면 반영 후 `window.sherlog.selectAlarmFile()`도 같은 결과 union을 반환한다. main에서 openFile·log/txt 필터를 사용하며 폴더 선택과 호출자 검사·중복 방지 잠금을 공유한다. 파일 경로만 반환하고 내용은 읽지 않는다. 브라우저는 고정 목업 알람 경로를 사용한다. 새 preload API 확인에는 Electron 재실행이 필요하다.

React → preload → main → Windows 폴더 선택창 → 결과 반환 순서다. `contextIsolation`과 sandbox를 켜고 Node integration은 끈다. IPC는 해당 창의 main frame만 허용하고, 추가 창과 다른 URL로의 이동은 차단한다. 범용 ipcRenderer, 파일 읽기, 쉘 실행은 renderer에 노출하지 않는다.

브라우저에서는 Electron API가 없어도 동작한다. 고정 `MOCK:/SHERLOG/20261014/Module1` 경로를 반환하고 화면 안내·버튼·필드에 목업임을 표시한다. 실제 로컬 파일 시스템을 읽거나 파일을 업로드하지 않는다. 데스크톱 경로는 메모리에만 유지하며 앱 종료 시 초기화한다. 테마만 localStorage에 저장하고 접근이 막혀 있어도 동작한다.

현재 화면에서는 최초 등록 후 로그가 있는 날짜를 골라 모듈별 예시 요약을 확인한다. Electron에서도 날짜·접근 권한·파일 수·Recipe는 목업이다. 유효한 YYYYMMDD 폴더 이름이 하나 포함된 경로를 고르면 목업 경로 틀을 제안한다. 실제 파일 확인과 경로 저장은 미연동이다. ① 다음 버튼은 ② 화면을 열고 이전 선택을 유지한다. ②의 다음 버튼은 ③ 비교 기준을 연다. ③에서 호환 기준을 고르거나 모두 비교 생략을 선택하며, 다음은 ④ 전달 확인만 표시한다. 생성·학습·저장·분석 실행은 수행하지 않는다.

## 디자인과 의존성

`docs/design/tokens.css`와 `components.css`를 직접 재사용한다. 원본 토큰 파일을 복제하지 않는다. 아직 번들하지 않은 Pretendard 선언은 빌드 플러그인에서 제거하고 맑은 고딕·Consolas·시스템 글꼴을 쓴다. 폰트 CDN은 사용하지 않는다. Figma SVG는 로컬 번들 자산이며, 후속 요청으로 도입한 Lucide 아이콘도 React 코드로 번들한다. 추후 폰트 번들 시 OFL 원문을 포함한다.

개발용 React Refresh에는 inline script가 필요해 serve 모드에서만 CSP를 완화한다. 배포 HTML의 script-src는 self를 유지한다. 패키지 앱은 ELECTRON_RENDERER_URL을 무시하고 로컬 빌드만 연다. 개발 URL은 http://127.0.0.1만 허용한다. Vite가 CommonJS 설정의 향후 native loader 전환 경고를 표시할 수 있으며 현재 실행/빌드에는 영향이 없다.

의존성 버전은 frontend/package-lock.json으로 고정한다. 직접 의존성의 라이선스는 React/React DOM, electron, electron-vite, Vite, React 플러그인, TypeScript 및 타입 패키지, electron-builder 설치본의 LICENSE를 확인한다. React·Vite·Electron·electron-vite·electron-builder는 MIT, TypeScript는 Apache-2.0이며 배포 시 Electron/Chromium의 LICENSE·LICENSES.chromium.html을 포함한 생성 폴더를 유지한다. 세부 목록은 frontend/THIRD_PARTY_LICENSES.md에 기록한다.

## 이번 재검증 기록 (2026-10-26)

이 절과 아래 최신 dev 반영 절은 **기반 버전의 검증 이력**이다. 후속 화면의 현재 결과는 [로그 선택 화면 검증](LOG_SELECTION_PREPARATION.md)에 기록한다. 현재는 모델 9개, smoke 8개 그룹, packaged 5개 그룹이 통과했다. 아래의 기반 smoke 7개/packaged 6개와 검증 단위·화면이 달라 숫자를 직접 비교하지 않는다.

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

기반 작업은 `bc94a0a`로 커밋·푸시하고 dev 대상 MR !35를 생성했다. 이후 닫기·재개 요청을 거쳐 `f36355b`로 dev에 병합된 것을 확인했다. 원격 기반 브랜치는 삭제돼 있었고 로컬도 -d로 정리했다. 최신 dev에서 후속 브랜치를 생성해 ① 화면을 별도 작업으로 구현했다. GitLab API는 기존 Git 자격증명으로 401을 반환했지만 사용자가 project.ssafy.com 접근을 승인한 후 브라우저 조회·관리는 가능해졌다. API 오류를 저장소 접근 권한 부족으로 해석하지 않는다.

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

## shadcn/ui 컴포넌트

2026-10-30 현재 새 분석 입력은 앱 내 큰 모달로 제공한다. 실행 중 보관·복귀, 고정 하단, 실제/목업 경계와 최신 검증은 [새 분석 모달](ANALYSIS_WIZARD_MODAL.md)을 따른다. 기존 화면별 설명과 아래 테스트 수는 당시 이력이다. `npm run test:wizard`로 브라우저·Electron 모달 흐름을 격리 검증한다.

사용자 요청으로 Button·Card·Badge·Alert·Radio Group·Tooltip을 공식 레지스트리에서 수동 도입했다. 소스는 frontend/src/renderer/src/components/ui, 역할 토큰 연결은 shadcn.css다. Tailwind Vite 플러그인은 빌드 도구로만 사용하고 전역 Preflight는 적용하지 않는다. 기존 docs/design 토큰과 비동기 선택 모델은 유지한다. 자세한 적용 위치·변경점은 [로그 선택 화면](LOG_SELECTION_PREPARATION.md)의 shadcn/ui 절을 참고한다.

의존성 설치 후 npm run licenses:report로 고지를 갱신할 수 있다. 복사한 shadcn 소스의 MIT 원문은 frontend/licenses/SHADCN_UI_LICENSE.md이며 배포 패키지에 함께 포함된다. Radix/Lucide/Tailwind 등 패키지별 고지는 THIRD_PARTY_LICENSES.md와 배포 node_modules의 원문을 유지한다.

현재 ② 추가 후 모델 테스트는 총 17개, smoke는 13개 그룹, Windows 패키지는 6개 그룹으로 확대됐다. 아래 기반/① 기록은 당시 이력이며 최신 범위와 한계는 [읽는 방법 화면](PARSING_PROFILE_SCREEN.md)을 기준으로 확인한다.

## 확인·분석 시작 화면 추가 (2026-10-27)

최신 origin/dev db36f64에서 feat/analysis-confirmation-screen을 만들고 Figma 7번 ④를 연결했다. ③의 다음 버튼으로 진입하며 요약 수정·기억 옵션·목업 요청 확인까지 제공한다. 실제 API·작업 생성·8번 진행 화면·설정 저장은 후속 범위다. 모델 55개, 브라우저/빌드 Electron 통합 30개 그룹, 타입 검사와 Electron/웹 빌드가 통과했다. 이번 변경으로 패키지 EXE와 실제 OS 폴더 대화상자를 새로 검증하지 않았다. 자세한 적용 차이·전달 형식·한계는 [확인·분석 시작 화면](ANALYSIS_CONFIRMATION_SCREEN.md)을 따른다. 기존 절의 테스트 수와 미확인 항목은 당시 이력이다.

### 2026-10-30 최신 dev 통합

`feat/S15P31B107-144-analysis-wizard-modal`에서 origin/dev `ebb77d9` → `43899fd`를 fast-forward했다. 미커밋·미추적 파일을 `.build/update-backup-20261030-144837`에 원본 바이트와 해시로 보관한 뒤 PROJECT_SPEC·package.json·App·홈 smoke를 3-way 통합했다. 커밋·stash·브랜치 변경은 하지 않았다. 기존 분석 모달/프로파일/홈 상태 추적과 최신 전역 검색·빈 결과 메뉴·브라우저 이동/개발 미리보기를 함께 유지한다. 타입 검사·34개 API 계약·Electron/웹 빌드와 모델 199개를 통과했다. 서버 이력 API 추가는 수신했지만 실제 홈의 서버 전체 목록 전환은 이번 동기화 범위가 아니다.

통합 후 `test:home`의 브라우저·Electron 목업, 개발 미리보기 재실행/브라우저 뒤로 이동과 `test:wizard`의 네 단계·중첩 Escape·세션 이어쓰기·상위 선택 변경 무효화가 통과했다. 실제 API 연동 smoke·설치 패키지는 이번 pull 후 다시 실행하지 않았다.

### 2026-10-30 MR 검증

최신 origin/dev `9097a1b`의 결과·설정 가독성과 CI 변경을 추가 반영했다. React StrictMode의 effect 재실행 후 홈 이력 조회가 중단되던 문제를 수정하고 재초기화·늦은 응답 폐기 모델 검증을 추가했다. 타입 검사·34개 API 계약 검사·Electron/웹 빌드, 모델 테스트, `test:home`, `test:wizard`, `test:jobs:api`, `test:profiles:proposal`이 통과했다. 실제 API smoke에는 격리된 합성 로그와 저장소를 사용한다.

작업 접수·취소·재실행 복원 및 프로파일 편집·표본 검증·승인은 실제 로컬 API로 검증했다. AI 생성 성공 응답만 모의 IPC이며 실제 AI 비활성/제공자 부재 오류와 실패 시 미생성도 확인했다. 실제 LLM 호출·품질, 정상 기준 API, executor의 전체 파싱 완료, 설치 패키지·대상 PC 및 실제 OS 폴더 선택 대화상자는 이번 MR에서 재검증하지 않았다. 모달·단계별 적용과 한계는 관련 설계 문서를 따른다.

### 2026-10-30 설비별 모듈 식별 연동 (-163)

설비 식별번호·PM 이름·서버 module_id·설비별 알람 루트를 설정 화면에 반영했다. PM 표본 후보의 파일/행 근거 조회·선택과 같은 설비 중복 안내를 제공한다. 새 결과 폴더를 사용하는 실행·검증 범위는 [설비별 모듈 등록 FE](MODULE_IDENTITY_FRONTEND.md)를 따른다. 기존 결과 데이터는 자동 삭제·이전하지 않는다.

### 2026-11-02 시작 안내와 모듈 등록 UX (-213)

브랜치: `feat/S15P31B107-213-first-run-guidance`. 작업 시작 기준은 `11a42d3`이며 MR 준비 과정에서 최신 `origin/dev` `09f1ee2`의 27개 커밋을 `07d4888`에서 충돌 없이 통합했다. 정상 기준 API와 브라우저 백엔드 연결 등 다른 담당자의 변경을 보존했다.

#### 화면과 동작

- 검색 오른쪽·테마 버튼 왼쪽에 테두리 있는 원형 물음표 아이콘으로 **사용 안내**를 연다. 상시 문구와 홈의 긴 안내 카드는 표시하지 않는다. Dialog에서 시작 순서와 설비·로그 경로 등록 이동을 제공한다. Escape 닫기와 포커스 복귀를 지원하고 브라우저에는 목업 고지를 표시한다.
- 분석 엔진의 시작 실패·시간 초과·프로세스 종료·프로토콜 오류·준비 상태 확인 실패·상태 조회 실패를 구분해 조치와 진단 코드를 안내한다. 알려진 코드만 표시하며 원시 예외/경로/세션 값은 노출하지 않는다. 설치본에는 Python이 포함된다는 점과 기존 결과 보존을 안내한다.
- 실패/정지 상태의 수동 재연결은 중복 호출과 늦은 응답 덮어쓰기를 막는다. 성공 후 최초 설정 조회가 완료되지 않은 경우에만 다시 불러온다. 이미 불러온 설정/편집 내용은 덮어쓰지 않는다. 실제 API 모드에서만 안내를 표시하고 새 분석 팝업의 조작 영역을 가리지 않는다.
- 최근 분석 이력의 경고는 필터·표와 간격을 둔 안내 박스로 표시한다. 모듈 표의 ‘로그가 있는 날’ 열과 조회 월은 -351에서 없앴다.
- 새 모듈의 출처는 설비 로그(`REAL_MASKED`)를 기본값으로 한다. 별칭·데이터 종류·수동 경로는 하나의 **고급 설정**으로 묶고, ‘별칭’ 옆에 **선택 사항**을 표시한다. 더미/합성 출처와 기존 모듈의 저장 계약은 유지한다.
- 입력 제목에 붙던 설명은 도움말로 분리한다. PM 이름 아래에 로그 표기를 그대로 입력하도록 안내하고 분석 기본값의 요청 옵션 등 접미 문구를 정리한다.
- 필수 항목을 표시하고, 입력 누락만으로 등록 버튼을 비활성화하지 않는다. 제출 시 항목별 오류·누락 목록을 표시하고 첫 오류로 이동한다. 오류 목록을 눌러 해당 입력으로 이동할 수 있고 별칭/수동 경로가 접혀 있으면 자동으로 펼친다. 입력을 수정하면 오류를 다시 계산한다. 처리 중·설정 충돌·다른 미저장 편집 상태의 보호는 유지하며, 잘못된 제출은 저장 API를 호출하지 않는다.
- 마스킹 범위는 이미 가명으로 바꾼 항목을 기록하는 입력이라고 설명한다. 실제 변경 내용과 맞는 경우에만 선택하도록 ‘설비명만 가명으로 변경’, ‘설비명과 PM 이름을 가명으로 변경’ 예시 입력을 제공한다. 원본 로그를 변경하지 않는다.

main/preload IPC·백엔드 API·저장 구조는 변경하지 않았다. 일반 종료 코드만으로 DB 호환성 문제를 확정하지 않는다. DB 상세 진단·결과 폴더 선택/이전/삭제·새 설치본 생성은 이번 구현에 포함하지 않는다.

#### 실행·검증

`frontend`에서 실행한다.

```powershell
npm run test:model
npm run test:bridge:unit
npm run build
npm run build:web
$env:SHERLOG_PYTHON_EXECUTABLE = (Resolve-Path ../.build/windows/dev-python/python.exe).Path
npm run test:startup
npm run test:settings:api
npm run test:home
```

실제 테스트는 `frontend/test-results` 아래의 새 사용자 데이터와 합성 설정/로그를 사용하며 사용자 결과 폴더를 수정하지 않는다. 검증 JSON·스크린샷도 해당 무시 경로에 생성한다.

- 최신 dev 통합 후 모델 208개, 브리지 단위 16개, 타입/39개 API 계약 검사, Electron·웹 빌드 통과. `test:startup`과 `test:settings:api`도 통합 후 다시 통과했다.
- `test:startup`: 실제 Electron의 아이콘 안내·등록 이동·설정 저장 후 재열기·Escape/포커스 복귀·라이트/다크·정상 종료, 없는 Python 실행 경로의 실패/재시도 확인. 브라우저 목업 고지와 정상 상태의 오류 미표시도 확인했다. 지연 응답·중복 재시도·조회/재시도 예외는 모의 응답 하네스로 검증했다.
- `test:settings:api`: 빈 제출의 4개 오류·첫 입력 포커스·잘못된 제출 미저장, 마스킹 누락/예시/오류 해제, 별칭·수동 경로 오류의 자동 펼침, 중복 이름 차단과 정상 등록, 저장/재실행 복원·실제 경로/날짜 조회·설정 충돌·시작 실패 검증 통과.
- `test:home`: 브라우저와 Electron 목업 회귀 통과. 초기에 실제 연결 경고가 목업 위에 나타나던 문제를 발견해 API 모드 경계를 수정했다.
- `test:settings` 통과: 이전 검사에서 팝업 뒤의 홈 버튼을 찾던 스냅샷 복귀 단계를 팝업 닫기/임시 보관 흐름으로 수정했다. 브라우저 목업 설정 편집·오류/재시도·이전 실행 스냅샷 격리와 후속 실제 API smoke가 통과했다.
- `test:paths:api` 통과: MR 리뷰의 이전 기대값 지적을 반영해 누락 시 제출 오류/미저장, 설비별 중복, 통합 고급 설정을 현재 동작에 맞춰 검증했다. 실제 날짜 경로 추론·다중 후보 키보드 선택·취소 시 입력 유지·ETag 충돌·새로 불러온 뒤 등록·테마/작은 높이도 확인했다. OS 폴더 대화상자의 반환만 모의이며 경로/설정 API는 실제 로컬 백엔드다.

새 NSIS 설치/다른 PC 실행·실제 보안 프로그램 차단·20초 타임아웃·프로토콜/헬스 오류·DB 호환성 실패의 실제 재현은 미확인이다. 해당 코드의 안내 선택 단위 검증과 실제 원인 진단은 구분한다. 기존 Vite 설정/청크 크기, Node MODULE_TYPELESS_PACKAGE_JSON 경고는 남아 있다.

## 모듈 후보 탐색과 일괄 등록 (2026-11-02, S15P31B107-254)

최신 dev e8b230c의 `discoverModules` 생성 타입·고정 IPC를 사용한다. 로그 루트 선택 후 날짜 입력 없이 후보를 조회하고 여러 모듈을 한 번에 등록하며 PM 이름과 폴더 이름을 구분한다. 상세 동작, 실제 API/목업 구분, 검증 명령과 제약은 [모듈 탐색 FE](MODULE_DISCOVERY_FRONTEND.md)를 따른다. 기존 등록 UI smoke는 새 탐색 흐름으로 갱신했고 경로 수정의 기존 추론 API는 유지한다. 구현·로컬 검증을 완료했으며 최종 병합 상태는 Jira와 GitLab MR을 기준으로 확인한다.

## 사건 상세 사용자 판단 (2026-11-02, S15P31B107-218)

실제 사건 상세에 확인함·관련 없음·메모 입력과 서버 이력을 연결했다. appendFeedback 뒤 getIncident로 저장을 확인하고 실패·재조회 필요 시 입력을 유지한다. 실행·검증 명령, 합성 저장 사건과 실제 분석의 구분, 기존 네비게이션 회귀 제약은 [사건 사용자 판단 FE](INCIDENT_FEEDBACK_FRONTEND.md)를 따른다.


## S15P31B107-217 홈 서버 이력 연결

listJobs/deleteJob으로 날짜·설비/PM·상태·분석 종류·서버 페이지 조회와 삭제 확인을 연결했다. 완료/실패/취소 결과 재열기, 참조 보호와 원본 보존, 검증 명령·환경·제한은 [홈 분석 이력](HOME_ANALYSIS_HISTORY.md#서버-이력-조회삭제-연결--s15p31b107-217)에 기록한다. 실제 실행기 연결과 별개인 FE 작업이며 커밋·MR·병합 상태는 GitLab/Jira에서 확인한다.


## S15P31B107-214 실제 분석 진행 표시

실제 실행기의 단계/진행률/파일·행 집계 표시와 검증 명령·환경·한계는 [실제 분석 진행](LIVE_ANALYSIS_PROGRESS.md)을 확인한다. 기본 실행기 미연결 고정 안내를 제거하고 서버가 실제 대기일 때만 대기 안내를 제공한다. 결과 화면 정리는 215번 별도 범위다.
## 실제 결과 화면 상태 검증 (S15P31B107-215)

실행기 연결 후 결과·사건·타임라인·원문을 실제 합성 분석 결과로 확인하고, 빈 상태·실패·재시도 안내를 정리했다. 실실행과 모의 오류 주입의 구분 및 재현 명령은 [결과 상태 검증](RESULT_STATE_REVIEW.md)을 참고한다. 구현·검증을 완료했으며 최종 병합 상태는 Jira와 GitLab을 기준으로 확인한다.

## 정상 기준 실제 API 연결 (S15P31B107-219)

새 분석 ③에서 완료 공정 표본·Step 근거를 조회해 정상 기준을 미리보고 새 버전으로 저장·선택한다. 선택 참조는 ④ 확인 및 실제 작업 접수 설정에 전달한다. -182 반영 후 ③·④는 일치하는 공정의 수행 시간 비교 예정과 비교 불가 조건을 안내하며, 동의 문구는 기준 유무에 관계없이 선택 설정으로 분석을 시작한다고 표시한다. 저장된 파라미터 기준 항목도 비교하며 파라미터 새 항목 작성 UI는 후속이다. 실제 결과의 히트맵·모듈 비교 연결은 [실제 비교 FE 연결](COMPARISON_FRONTEND_INTEGRATION.md)을 따른다. 실행 명령·실제 API 검증·모의 경합 검증·제한은 [정상 기준 FE 연결](BASELINE_FRONTEND_INTEGRATION.md)을 참고한다. 구현·검증을 완료했으며 최종 병합 상태는 Jira와 GitLab을 기준으로 확인한다.

## 키보드 조작 점검 (S15P31B107-222)

검색의 닫힌 결과 활성화와 모달 취소 후 포커스 유실을 수정하고, 달력 방향키·단일 Tab 정지점과 선택 글자·히트맵 범위 밖 글자를 보완했다. `npm run test:accessibility`로 Chrome·Electron의 대표 목업 흐름을 검사한다. 실제 확인 범위와 제한은 [키보드 접근성 점검](KEYBOARD_ACCESSIBILITY.md)을 참고한다.

## 실제 히트맵·모듈 비교 (S15P31B107-220)

실제 분석 결과의 좌측 정상 기준/모듈 비교 메뉴에서 완료 작업·기준·공정을 선택해 비교한다. 고정 bridge의 compareBaseline/compareModules를 사용하며 목업 계산으로 대체하지 않는다. 실행·학습 문맥의 원문을 별도 표시하고 셀/그룹 평균의 직접 측정 인용으로 오인하지 않도록 안내한다. `npm run test:comparisons:api`는 직전 기준 smoke 결과가 필요하다. 실행 순서·검증·미확인 범위는 [실제 비교 FE 연결](COMPARISON_FRONTEND_INTEGRATION.md)을 확인한다.

## 실제 패치 전후 비교 (S15P31B107-221)

실제 저장 결과의 좌측 패치 비교에서 같은 모듈의 완료한 전체 분석 A/B를 선택한다. comparePatches의 저장 사건·알람 횟수·공정/Step 평균 차이와 경고·결측 사유를 표시하고 A/B 원본 분석으로 이동한다. 기존 목업 화면과 분리한다. `npm run test:patch:api`는 자체 합성 로그와 격리 결과 폴더를 사용하며 먼저 `npm run build`가 필요하다. 검증 결과와 현재 API 제한은 [실제 패치 비교 FE 연결](PATCH_FRONTEND_INTEGRATION.md)을 참고한다.

## 패치 WARN·ERROR 로그 변화 (S15P31B107-273)

실제 패치 비교에 events의 문장 패턴별 A/B 줄 수와 변화, 최대 500종류 절단 안내를 추가했다. `npm run build` 후 `npm run test:patch:ab`는 -211 사이트 A/B 정답 세트를 자체 생성해 실제 분석하고 화면을 대조한다. 기존 S3/S5 회귀는 `npm run test:patch:api`다. [패치 비교 검증 기록](PATCH_FRONTEND_INTEGRATION.md)에 실제·모의 검증과 제한을 구분했다.

## Toby 실제 분석 결과 (S15P31B107-203)

Toby 사건 설명 화면은 [Toby 실제 분석 화면 연결](TOBY_FRONTEND_INTEGRATION.md)을 따른다. 기존 레이아웃에 후보·관련성 이유·복구/반증·실제 조회 기록을 추가했으며 `npm run test:toby:ui`로 격리 DB에서 저장 응답 또는 명시적 실호출을 점검할 수 있다. 키 저장 화면은 별도 -278 범위다.

## 새 분석 임시 보관 복원 (S15P31B107-281)

보관한 초안의 모듈·날짜·조회 월과 입력 경로를 복원하고 실제 카탈로그는 재조회한다. `npm run build` 후 `npm run test:drafts`로 목업 초안 전환과 실제 Electron 메타데이터 복원을 점검한다. 실패/경로 변경은 이전 파일 목록으로 진행하지 않으며, 세션 밖 초안 보존은 포함하지 않는다. 상세는 [새 분석 모달](ANALYSIS_WIZARD_MODAL.md)의 281번 절을 따른다.

## 로그 선택의 찾은 로그 표시 (S15P31B107-303)

날짜·파일 수·경로 요약은 내부 스크롤 없이 펼친다. 달력 높이가 오른쪽 조회 결과의 전체 높이를 제한하지 않으며, 파일 목록은 최대 300px 영역에서 스크롤하고 나머지 내용은 새 분석 팝업 본문에서 스크롤한다. 날짜 선택·카탈로그 계약은 변경하지 않는다.

`npm run build` 후 `SHERLOG_PYTHON_EXECUTABLE`에 기존 로컬 Python 경로를 지정하고 `node tests/log-preview-layout.cjs`를 실행한다. 사용자 데이터와 분리된 Electron에서 합성 파일 106개, 긴 경로, 1440×1000·1280×720·1000×768·800×900, 라이트/다크를 검증했다. 요약 잘림 없음·마지막 파일까지 스크롤·다음 버튼 접근과 타입/46 API 계약/Electron 빌드 통과. AI 요청·실제 설비 파싱·패키징 검증은 포함하지 않는다. 스크린샷은 Git 제외 `frontend/test-results/log-preview-*/`에 보관한다.

추가 사용성 수정: 프로파일 선택창의 `새 프로파일 추가` 접기를 제거하고 목록 위에 `AI 프로파일 생성`·`수동 등록` 버튼을 항상 표시한다. 빈 목록과 등록된 프로파일 목록에서 두 버튼 표시 및 각 등록창 열기를 같은 격리 Electron 검증으로 확인했다. 실제 AI 요청은 하지 않았다.

읽는 방법 추가 정리: 선택 프로파일은 이름·버전·상태·선택 버튼의 작은 행으로 표시하고 종류 나열을 제거했다. AI 후보 검토는 같은 행으로 이동했다. 본문의 검증 상세·규칙 관리·상시 체크박스는 제거했다. 알람을 읽지 못했을 때의 제외 동의와 검증 경고 확인은 필요할 때만 별도 확인창에서 받으며, 취소는 동의로 처리하지 않는다. 표본 재검사·승인·다음 단계 차단 조건은 유지한다. 격리 Electron에서 작은 선택 행·요소 제거·알람 제외 취소/동의/실제 재검사·경고 확인 후에도 실패 표본 진행 차단을 확인한다. 타입/46 API 계약/Electron 빌드 및 프로파일 모델8개를 검증했다. AI 생성·성공 분석 검증과 구분한다.

미분류 경고는 실제 `report.unknown_files` 개수와 파일 목록, 파일명 규칙 불일치로 표본 검사에서 읽지 않았다는 이유를 표시한다. 확인창의 파일 목록 펼치기에서 서버 반환 경로를 확인할 수 있다. 읽기 비율이 전체 폴더가 아닌 검사 표본 기준임을 안내한다. 격리 Electron의 실제 합성 미분류 파일1개로 개수·파일명 표시와 명시적 안내 확인을 검증했다.

## 공정 타임라인 원문 팝업 (S15P31B107-338)

타임라인에서 고른 원문 근거를 이동 가능한 비모달 팝업으로 표시한다. 드래그·방향키 이동과 다른 행 선택 시 갱신을 지원하고 기존 원문 API·오류 감지와 선택 행 강조를 유지한다. 빌드 후 `node tests/floating-source-smoke.cjs`로 새 임시 결과 경로의 합성 근거를 검증한다. 실행 환경·조작·제한은 [원문 근거 팝업](TIMELINE_EVIDENCE_POPUP.md)을 따른다.

## 결과 화면에서 다른 분석 선택 (S15P31B107-282)

실제 공정 분석·이상 분석 상단의 **다른 분석 보기**에서 날짜·설비/모듈·종료 상태로 저장 이력을 골라 현재 메뉴를 유지한 채 연다. 기존 API만 사용하고 새 job_id로 이전 상세·원문·AI 선택을 초기화한다. `npm run build` 후 `npm run test:results:targets`는 격리 합성 저장 결과의 실제 Electron IPC를, `npm run test:results:targets:browser`는 브라우저 모의 오류/취소/키보드 UI를 확인한다. 사용법·입출력·검증 결과와 제한은 [분석 결과 대상 전환](RESULT_TARGET_SWITCHER.md)을 따른다. 최종 리뷰·병합 상태는 Jira와 GitLab을 기준으로 확인한다.


## 2026-11-09 엔진 연결 안내 배치 개선 (-474)

- 하단 고정 알림을 제거하고 일반 화면 헤더 아래의 문서 흐름에 안내 바를 표시한다. 새 분석 창에서는 단계 표시 아래에 같은 안내를 배치하여 저장·비교·다음 버튼을 덮지 않는다.
- BackendConnectionNotice 한 인스턴스의 portal 대상만 바꾼다. 상태 조회와 재연결 잠금·응답 세대 검사는 유지하며, 창 닫기·임시 저장·이어 작성 때 중복 조회 인스턴스를 만들지 않는다.
- 연결 복구 시 안내는 자동으로 사라진다. 안내 안에서 재연결한 키보드 사용자는 팝업의 현재 단계(비활성 상태면 제목) 또는 일반 화면 제목으로 돌아간다. 사용자가 다른 곳으로 옮긴 초점은 빼앗지 않는다.
- 해결 방법·진단 코드는 접어서 제공하며 펼쳐도 영역 내부에서 스크롤한다. 원본 결과 보존 안내와 오류 코드는 유지한다. BE·API·프로세스 실행 계약은 바꾸지 않았다.

### 검증

- 타입 검사·49개 API 계약 검사·Electron/웹 빌드 통과. 기존 번들 크기 경고 유지.
- node frontend/tests/connection-notice-layout.cjs: 별도 userData와 합성 로그를 만든 실제 Electron 앱에서 해당 앱이 소유한 Python만 종료한다. 설정 저장 버튼 클릭 가능·입력 유지, 모듈 비교, 새 분석 ②의 안내 위치, 임시 저장·이어 작성 후 안내 1개, 실제 재연결·자동 숨김·키보드 초점 복귀를 통과했다. 1366×768/1920×1080과 라이트·다크 캡처를 확인했다. 사용자 앱의 백엔드는 테스트에서 종료하지 않는다.
- node frontend/tests/startup-guidance-smoke.cjs: 실제 Python 실행 실패·재시도와 브라우저의 지연 응답/중복 재연결 차단 회귀 통과. 기존 도움말 물음표 아이콘에 맞춰 오래된 빈 텍스트 기대값만 갱신했다.
- 추가로 실행한 기존 wizard-modal-smoke.cjs는 연결 안내가 없는 목업 로그 선택에서 달력과 로그 영역의 동일 높이 기대값이 257px 차이로 실패했다(30행). 이 전체 회귀를 통과로 기록하지 않는다. 이번 변경은 해당 달력·로그 영역을 수정하지 않았으며, 별도 원인 검증은 하지 않았다.
- 증빙: Git 제외 frontend/test-results/connection-notice-y0LP9d의 settings-light/dark.png, wizard-light/dark.png, module-comparison.png. 설치 패키지와 실제 설비 로그는 미검증이며 AI 호출은 하지 않았다.
- 사용자 병합 요청에 따라 474번 전용 브랜치의 FE 변경만 커밋·통합한다. MR·CI·병합 상태는 GitLab 기록을 따른다. 사용자 로컬 로그 변경은 제외하고 보존한다.
