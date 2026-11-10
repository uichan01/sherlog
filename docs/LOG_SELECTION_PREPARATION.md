# 로그 선택 화면 구현과 후속 연동

## 2026-11-02 달력·로그 좌우 배치

새 분석의 세로 스크롤을 줄이기 위해 날짜 패널 안에서 달력을 왼쪽, 선택 날짜의 로그 요약·파일 목록을 오른쪽에 배치했다. 높이가 충분하면 달력을 정사각형(1:1)으로 표시하고, 브라우저 도구 모음 등으로 세로 공간이 짧은 데스크톱 화면에서는 높이만 줄인 가로형 달력으로 바꿔 날짜 상태 문구가 한 줄로 보이게 한다. 날짜 카드 전체는 모달 본문 스크롤 영역에 한 번에 들어오며 좌우 하단선을 맞춘다. 실제 파일 목록이 길 때만 오른쪽 패널 안에서 스크롤하고, 960px 이하에서는 기존처럼 세로 배치로 전환한다.

달력의 요일 행과 6개 주차 행을 고정해 날짜의 행·열 위치가 흔들리지 않게 했다. 선택 결과에는 전체 날짜와 요일, `몇 주차 · 무슨 요일 열`을 명시한다. 로그 있음은 파란 표식, 이미 분석한 날은 초록 표식, 로그 없음은 흐린 셀로 구분하고 같은 모양의 범례를 제공한다. 날짜 선택 조건·실제/목업 출처·파일 메타데이터 계약은 변경하지 않는다.

## 2026-10-27 첨부 시안 레이아웃 보완

사용자가 제공한 로그 선택 화면 스크린샷을 기준으로 날짜 패널의 달력을 전체 너비로 확장하고 월 이동/고른 날짜, 로그 날짜 테두리, 분석함 텍스트, 범례를 정리했다. 모듈은 이름 아래 경로와 우측 상태 배지, 권한 없음 안내를 가진 세로 목록으로 구성했다. 제목 구분선과 파일 수·기간·Recipe 요약 3칸, 하단 취소/다음 배치를 반영했다. 취소는 홈으로 돌아가며 다시 새 분석을 시작하면 기존 newAnalysis 규칙에 따라 새 초안을 만든다.

변경 스타일은 log-selection/layout.css와 log-selection-main 범위에 한정한다. 전역 토큰·다른 분석 화면의 본문 너비/여백·중앙 정렬을 유지한다. 목업 조회 안내와 실제 Electron 경로 선택의 구분, 최초 등록/취소/오류, 필수 조건 차단·재시도·응답 경합 처리를 유지한다. 날짜/파일 수는 기존 fixture를 사용하며 첨부 시안의 숫자로 바꾸지 않는다. 정확한 원문 시각은 축약/시간대 변환 없이 유지한다.

첨부 시안의 지난 설정→④ 바로가기는 재사용 가능한 저장 계약이 없어 추가하지 않았다. Figma 원본 컨텍스트·원본 자산 수치를 새로 확인한 결과가 아니며 첨부 이미지를 이번 배치 변경의 기준으로 삼았다. 실제 API는 연결하지 않는다. 이번 변경은 별도 기능 브랜치에서 로컬 검토 대상으로 유지한다.

검증: 타입 검사·Electron 빌드·웹 빌드 및 브라우저/빌드 Electron 36개 통합 검증 그룹 통과. 달력의 패널 대비 너비 90% 초과, 모듈 경로의 이름 아래 배치, 요약 3칸의 같은 줄 정렬, 취소→홈→새 분석 초기화/재등록을 추가 확인했다. 날짜/월/모듈 변경·접근 불가·실패/재시도·테마·② 이후 흐름도 기존 검증을 통과했다. 라이트/다크 브라우저 캡처를 생성하고 라이트 배치를 검토했다. Electron 기본 선택창 응답은 자동화에서 대체했으며 실제 OS 수동 선택·새 Windows 패키지 실행은 확인하지 않았다. 기존 Vite 설정 로더/웹 청크 크기 경고는 비차단이다.

## 상태와 작업 분리

2026-10-26 기준. 기반 MR !35는 `f36355b`로 dev에 병합됐다. 원격의 기반 기능 브랜치가 삭제된 것을 fetch로 확인했고 로컬 dev를 fast-forward한 뒤 `git branch -d feat/electron-react-setup`으로 정리했다. `feat/log-selection-screen`은 최신 origin/dev의 `f36355b`에서 만들었다. 연결된 실제 Jira 이슈는 확인되지 않아 요청한 기본 브랜치 이름을 사용했고 이슈를 생성하지 않았다.

사용자 후속 승인에 따라 이번 화면 변경을 검토한 뒤 커밋·푸시하고 dev 대상 MR로 제출한다. dev/main 병합은 이번 요청에 포함하지 않는다. 기존 작업 트리는 깨끗했고 다른 작업자의 미커밋 변경은 없었다. backend와 전역 디자인 토큰, 기존 CI는 수정하지 않았다.

## 구현 범위

- 공통 헤더, 현재 단계가 표시된 4단계 진행 목록. 전역 검색은 준비 중인 문구이며 활성 버튼이 아니다. 지난 설정 기능도 아직 제공하지 않는다고 안내한다.
- 최초 로그 폴더 등록: Electron에서는 기존 제한된 IPC 선택창 재사용, 브라우저에서는 고정 MOCK 경로. 선택 취소·오류·처리 중 비활성화 안내.
- 실제 달력 계산과 월 이동, 모듈별 목업 로그가 있는 날짜만 선택, 분석한 날은 체크와 색·접근성 라벨로 구분.
- 모듈 하나 선택, 경로 틀의 날짜 치환, 목업 접근 불가 모듈 차단.
- 선택 날짜/모듈의 파일 수·기간·Recipe 목업 요약. 상태·실패 이유·재조회 버튼, 조건 미충족 시 다음 버튼 차단.
- 날짜·모듈·월 변경 시 기존 요약/전달 확인을 초기화한다. AbortController와 별도 요청 번호를 함께 사용하므로 취소를 무시하고 늦게 완료되는 어댑터 응답도 새 선택을 덮지 못한다.
- 다음 버튼은 선택값을 구성해 `onNext`로 전달할 수 있고 기본 앱에서는 사람이 읽을 수 있는 선택 확인만 표시한다. 실제 ② 화면이나 파싱을 실행하지 않는다.

경로 등록·모듈 설정·선택값은 이번 세션의 메모리에만 유지한다. 영속 저장·실제 날짜 자리 탐색·경로 관리 API는 아직 없다. 지금은 선택 경로에 유효한 YYYYMMDD 폴더 이름이 정확히 하나 있을 때만 목업 경로 틀을 만든다. 경로가 애매하면 설명하고 다시 선택하게 하며 자동 인식이 완료됐다고 표시하지 않는다. 첫 등록 이후 경로 수정·삭제는 이번 범위에 없고 SC-11 작업에서 다룬다.

## 실제 기능과 목업

| 항목 | 출처 |
| --- | --- |
| Electron 폴더 선택창, 반환 경로, IPC 보안 | 실제 Electron main/preload |
| 브라우저 폴더 선택 | `MOCK:/SHERLOG/20261014/Module1` 고정 예시 |
| 모듈 3개, 접근 가능/불가, 날짜·분석 이력 | fixtures 기반 목업 |
| 파일 수·현지 시각·Recipe | 목업 어댑터, 실제 파일 탐색/권한 검사/파싱 아님 |
| 경로 틀 | 문자열 기반 목업 제안, 서버 검증·저장 없음 |

폴더를 선택했다고 실제 접근 권한이나 로그 존재를 확인한 것은 아니다. Electron 모드에서도 상단 안내와 모듈 상태·요약에 목업 표시를 유지한다. Module2/3의 UNC 경로는 Figma에서 온 예시이고 사용자가 등록한 실제 원격 경로가 아니다. 시작 화면은 2026년 10월 목업 예시를 사용한다.

backend의 `catalog.list_dates/list_files/index_day/summarize_day`와 `DaySummary`를 확인했지만 화면에서 호출할 FastAPI route는 없다. HTTP endpoint를 임의 정의하거나 Python 함수를 직접 호출하지 않았다. 날짜 선택은 그날 시작한 공정 기준이며, 자정을 넘는 종료를 포함한다. 해당 경계 계산은 실제 연동 시 DATA/BE가 처리해야 한다. UI는 요약의 현지 시각을 UTC로 변환하거나 날짜에서 잘라내지 않는다.

2026-10-26에 [API 명세](api/README.md)를 작성했다. 실제 전송은 새 명세의 `module_id`, `target_date`, `/modules/dates`, `/modules/files`, `process_index` 작업 계약을 따른다. FE 내부 moduleId/resolvedPath를 분석 요청에 그대로 보내지 않는다. 명세도 구현 예정 상태이며 현재 사용 가능한 HTTP 경로를 뜻하지 않는다. 기존 어댑터와의 필드·월·시각 매핑은 [API 설계](api/API_SPEC.md)의 로그 선택 절을 참고한다.

## 구조와 FE 내부 전달 계약 v1

```text
frontend/src/renderer/src/
  App.tsx                          테마와 공통 헤더
  log-selection/
    LogSelectionScreen.tsx         화면, 폴더 선택 호출, 다음 단계 최소 확인
    model.ts                       비동기 조회·초기화·차단·전달 상태
    types.ts                       어댑터와 DaySummary/선택값 타입
    calendar.ts                    달력과 날짜 표시
    fixtures.ts                    목업 모듈·날짜·이력
    mockAdapter.ts                 목업 등록·조회 (실제 I/O 없음)
  components/ui/                   shadcn/ui 소스 6개
  lib/utils.ts                     clsx + tailwind-merge
  shadcn.css                       Tailwind utility·토큰 별칭·컨트롤 범위 초기화
  assets/log-selection/            유지한 Figma SVG 4개
```

`LogSelectionScreen`의 선택적 `onNext(value)`는 다음 구조를 받는다. **분석 API 요청 형식이나 확정된 BE DTO가 아니다.**

```typescript
{
  version: 1,
  date: '20261014',                  // YYYYMMDD 공정 시작일
  moduleId: 'module1',
  resolvedPath: '...',
  dataSource: 'mock',
  pathSource: 'electron' | 'browser-mock' | 'fixture',
  selectionRule: 'process-start-date',
  summary: { date, file_count, first_ts, last_ts, recipes }
}
```

경로 출처와 조회 데이터 출처는 별도다. Electron으로 등록한 Module1 경로여도 요약 출처는 mock이다. Module2/3 경로 출처는 fixture다. 전달 요약은 복사해 뒤에서 수정해도 화면 선택을 변경하지 않는다. 실제 연동 시 등록된 모듈·권한을 서버에서 다시 검증해야 한다.

## Figma와 적용 차이

[02_NewAnalysis_LogSelection](https://www.figma.com/design/K5MHVoa7MgUl9si8l1bmpl/SHERLOG?node-id=40-5314), 노드 `40:5314`, 프레임 1440×1024를 design context와 스크린샷으로 다시 확인했다. 읽기만 했고 Figma를 수정하지 않았다. Code Connect 매핑은 없었다. 이후 사용자 요청으로 shadcn/ui의 Button, Card, Badge, Alert, Radio Group, Tooltip 소스를 도입하고 기존 역할 토큰에 매핑했다.

| 항목 | 적용 |
| --- | --- |
| 레이아웃 | 본문 1060px, 4단계 가로 목록, 날짜→모듈→요약→다음 순서. 절대 좌표 대신 grid/flex |
| 색상·서체 | 기존 accent/surface/text 역할 토큰과 맑은 고딕·Consolas 유지. Figma #0B7FF5·Pretendard·Roboto Mono와 차이는 남음. 전역 토큰 변경 없음 |
| 헤더·제목 | 기존 48px 헤더·22px title-1. Figma의 64px·24px와 차이가 있으며 제목/단계 겹침은 해소 |
| 패널 | radius-l과 line 재사용. Figma 그림자는 저장소 규칙에 따라 제외 |
| 달력 | 실제 2026-10-01 목요일, 31일까지. 시안의 32~35일·요일 오류를 수정하고 분석 이력 체크를 추가 |
| 안내·높이 | 최초 등록, 목업 출처, 공정 시작일, 차단 이유를 추가해 화면이 세로로 길어짐. 1024px에 정보를 겹치거나 잘라 넣지 않고 스크롤 허용 |
| 다크 | 저장소 역할 토큰 사용. Figma 대상 프레임에는 다크 시안이 없어 기존 토큰 기준으로 검증 |

Figma의 선·테마 원·단계 원·로그 점 SVG 4개는 로컬 원본과 기존 슬롯/크기(1440×1, 36×36, 26×26, 4×4)를 유지한다. 기존 색상·다크 테마를 지키기 위해 CSS mask와 역할 토큰으로 표시하며 임시 URL은 실행 중 사용하지 않는다. 라디오 SVG 두 개는 후속 shadcn Radio Group으로 교체해 제거했다. 달력은 기존 계산·선택 조건을 유지한다.

## 검증 (2026-10-26)

| 검증 | 결과와 한계 |
| --- | --- |
| 타입 검사 / Electron·웹 빌드 | 통과. 테스트 전용 harness TypeScript도 검사 |
| 모델 테스트 | 9개 통과. 요일/윤년/월 이동, 로그 없는 날짜·권한 불가, 자정 넘는 요약 전달, 파일0·실패·재시도, 날짜/모듈/월 응답 역전, 잘못된 응답 날짜·등록 경로·dispose 확인. 모두 모의 어댑터 기반 |
| Chrome + 빌드 Electron | smoke 8개 그룹 통과. 등록취소·오류·중복클릭, 한글/공백 경로 IPC, 날짜/모듈 변경, 달력/전달 확인, 라디오 방향키·날짜 Enter, 양방향 테마·저장, 앱 종료/재시작 |
| 실패 화면 | 배포에 포함되지 않는 tests/harness.html에서 요약/달력 실패를 주입해 다음 차단·재조회 회복 확인. 앱에 테스트 시나리오 쿼리나 전용 IPC를 추가하지 않음 |
| Windows 패키징 | 실행 폴더 생성 성공. 패키지 테스트 5개 그룹 통과. 외부 개발 URL 무시·preload 분리도 재확인 |
| 시각 확인 | 실제 브라우저 라이트·다크 PNG 검토. SVG mask/크기와 그림자 없음 확인. 모듈 라디오를 장식이 가리던 입력 문제 수정 후 재검증 |
| 실제 OS 대화상자 | 새 화면의 IPC 응답은 테스트에서 대체했음. 기반 버전의 실제 선택·취소·경로 유지가 정상이라는 사용자 수동 확인은 FRONTEND_SETUP 기록 참조. 새 화면에서 native dialog로 최초 등록을 끝내는 동작은 별도 수동 확인 필요 |

실행: `npm run dev:web`, `npm run dev`. 검증: `npm run test:model`, `npm run build`, `npm run build:web`, `npm run test:smoke`, `npm run package:win`, `npm run test:packaged` (frontend에서). test:model은 Node 24에서 검증했고 Node 22.12의 strip-types 실행은 별도로 확인하지 않았다.

스크린샷·JSON 결과는 frontend/test-results/에 있으며 Git에서 제외한다. 테스트 페이지는 vite.test.config.ts로만 실행하며 패키지 파일에 포함되지 않는다. Vite native config loader 전환 예고와 Node의 module type 추론 경고는 남아 있지만 검증은 통과했다. CI의 프론트엔드 검사 추가, 서명·정식 아이콘·설치 프로그램은 이번 변경에 포함하지 않았다.

## 후속 연동

BE 1 + DATA와 모듈 등록·경로 검증·날짜/이력 목록·DaySummary 조회 및 오류 형식을 합의한다. 이후 실제 어댑터를 추가하고 mock 배너/출처를 실제 검증 상태에 맞게 변경해야 한다. 그 전에는 endpoint나 경로 접근/파일 수가 실제라고 표시하지 않는다. ② 읽는 방법 화면, 전체 홈, Python 실행, 실제 파싱·AI 호출은 구현하지 않았다.


## shadcn/ui 적용 (사용자 후속 요청, 2026-10-26)

공식 https://ui.shadcn.com/ 문서와 https://ui.shadcn.com/r/styles/new-york-v4/ 레지스트리의 소스를 사용했다. 앱처럼 보이게 흉내 낸 클래스만 추가한 것이 아니라 components/ui의 로컬 컴포넌트와 실제 Radix Radio Group·Tooltip을 연결했다.

| 컴포넌트 | 적용 위치 |
| --- | --- |
| Button | 폴더 등록·월 이동·재시도·다음·테마 전환 |
| Card | 최초 등록·날짜·모듈·찾은 로그·다음 전달 확인 |
| Badge | 모듈별 목업 접근 상태 |
| Alert / Title / Description | 목업 안내와 등록 오류 |
| Radio Group / Item | 단일 모듈 선택, 상하 방향키·라벨 행 클릭·접근 불가 차단 |
| Tooltip | 테마 버튼 설명, 포커스 표시·Escape 닫기 |

소스의 cn import는 로컬 helper로 연결하고 버튼 기본 type을 button으로 지정했다. Card·Radio·Button의 기본 그림자는 제거했다. Tailwind Vite 플러그인은 renderer/web/test에만 적용하고, 전역 Preflight는 가져오지 않는다. 대신 버튼의 고정 sh-button 클래스와 라디오의 data-slot에만 제한된 초기화를 적용해 브라우저 기본 회색 버튼·입체 테두리가 남지 않게 했다. 색·radius 별칭은 shadcn.css에서 docs/design 토큰에 연결한다. 전역 토큰 값은 변경하지 않았다. 달력 선택·비동기 모델·Electron main/preload는 변경하지 않았다.

새 의존성은 radix-ui, class-variance-authority, clsx, tailwind-merge, lucide-react와 Tailwind 빌드 도구다. lockfile과 THIRD_PARTY_LICENSES를 갱신하고 shadcn MIT 원문을 frontend/licenses/SHADCN_UI_LICENSE.md에 보관한다. 패키지 files에 라이선스 폴더·보고서를 추가했다. npm 설치 감사의 알려진 취약점은 0건이었다. 적용 후 타입 검사·Electron/웹 빌드와 브라우저/Electron smoke를 재검증했다. 패키지 검증 결과도 frontend/test-results/packaged.json을 참고한다. Radix의 방향키 포커스는 비동기여서 테스트 키 입력은 80ms 간격으로 수행한다.

### 테마 버튼 테두리 수정

TooltipTrigger의 asChild 합성으로 버튼 data-slot이 tooltip-trigger로 바뀌면서 초기화 선택자에서 빠져 브라우저 기본 2px outset 테두리가 남았다. Button에 고정 sh-button 클래스를 추가해 초기화가 슬롯 이름에 의존하지 않게 수정했다. 테마 버튼의 border-top-width=0px, appearance=none을 브라우저·Electron 회귀 검증에 추가했다.

## 제출 전 검토

로컬 변경은 이 대화에서 구현한 로그 선택 화면·shadcn 적용·테마 버튼 수정과 관련 문서/검증만 포함한다. 다른 작업자의 미커밋 변경은 식별되지 않았다. 실행 파일, node_modules, test-results(스크린샷·실행 기록·진단 파일)는 Git에서 제외한다. 원격 dev에 추가된 ERD·SQLite 스키마·샘플링·Jira 자동화 변경은 별도 원격 커밋으로 보존해 기능 브랜치에 통합한다.

제출 결과: 기능 커밋 0d90264, 최신 dev d8acb02 통합 커밋 0ee7993을 푸시하고 [dev 대상 MR !41](https://lab.ssafy.com/s15-final/S15P31B107/-/merge_requests/41)을 생성했다. 병합은 진행하지 않았다.

## 후속 ② 연결

MR !41은 5495792로 dev에 병합됐다. 이후 feat/parsing-profile-screen 작업에서 ① 다음 버튼을 ②에 연결하고 공통 단계 표시를 추출했다. 이 문서의 최소 전달 확인만 표시한다는 설명은 ① 제출 당시의 범위이며, 현재 앱은 ②로 이동하고 동일 선택으로 복귀할 때 상태를 유지한다. 최신 연결·목업·검증은 [읽는 방법 화면](PARSING_PROFILE_SCREEN.md)을 참고한다.
