# 새 분석 ③ 비교 기준

## 작업 상태

2026-10-27. ② 작업 커밋 537d21c가 dev의 3026400 병합 커밋에 포함됐고 원격 기능 브랜치가 삭제된 것을 확인했다. 깨끗한 로컬 작업 트리를 보존하며 dev를 1682b5b까지 fast-forward하고 기존 브랜치를 `-d`로 삭제했다. 새 작업은 `feat/baseline-selection-screen`에서 진행한다. 연결된 실제 Jira 이슈는 확인되지 않아 새 이슈를 생성하지 않았다. 사용자의 Git 업로드 요청에 따라 ③ 화면과 카드 가독성 보완을 커밋·푸시하는 작업 단위로 정리한다. MR 생성·병합은 별도 작업이다.

## 구현과 경계

- ①→②→③을 연결한다. ③에서 ②와 ①로 돌아갈 수 있고 동일한 선택으로 재진입하면 비교 선택을 유지한다.
- 선택 날짜·모듈·경로·프로파일·읽기 결과·알람 설정이 바뀌면 ReadingSelection 키가 달라져 ③ 모델을 새로 만든다. 이전 조회 응답은 abort와 요청 번호로 차단한다.
- 레시피와 공정 종류(PROC/POST)를 복합 키로 구분한다. 같은 레시피도 서로 다른 공정 종류의 기준을 섞지 않는다.
- 정상 기준은 모듈 ID·레시피·공정 종류·프로파일 버전 식별자가 모두 맞을 때만 선택 가능하다. 다른 범위의 ID를 넘겨도 선택하지 않는다.
- 저장된 기본값 계약이 없어 처음에는 모두 `비교하지 않기`다. 호환 기준이 없는 행은 그 사유를 표시하고 명시적인 오류 확인만으로 진행할 수 있다.
- `정상 기준 없이 진행`은 이미 고른 기준을 모두 해제하고 baseline=null 전달값을 만든다. 일반 다음은 선택된 기준과 비교 생략을 함께 보존한다.
- 조회 중·실패 상태에서는 일반 다음과 비교 생략을 모두 막는다. 조회 실패를 기준 없음으로 해석하지 않으며 재시도 시 이전 선택을 초기화한다.
- 학습 정보 Dialog는 합성 학습·제외 횟수만 보여 준다. 실제 실행 목록·근거 파일·행 번호를 만들어 내지 않는다. Escape·닫기·포커스 복귀를 지원한다.
- 정상 기준 만들기와 학습 실행 추가·제외·저장(SC-03a)은 후속 범위다. 해당 버튼은 비활성화하고 이유를 함께 표시한다.
- ④ 전체 화면·작업 생성은 구현하지 않았다. `다음 · 확인`은 사람이 읽을 수 있는 전달 확인만 표시한다. 분석을 실행했다고 표현하지 않는다.

## 실제 데이터와 목업

`docs/api/README.md`와 backend 구조를 확인했다. 화면 구현 시작 당시 HTTP API는 설계 단계였다. 업로드 전 최신 dev(b1d34f7)를 확인한 결과 HTTP·health·공통 오류·세션 검사 기반이 추가됐고, 정상 기준 조회를 포함한 업무 API·Repository·작업 실행기는 여전히 후속 범위다. 이번 화면도 Python이나 HTTP 서버를 실행하지 않는다. 프로파일·레시피·PROC 구분·실행 수·기준 목록·학습 수는 합성 예시다. 폴더 IPC만 기존 실제 기능이며 그것으로 파일 조회나 학습을 수행하지 않는다.

타입·fixtures·mockAdapter·model·React 화면을 `frontend/src/renderer/src/baseline-selection`에 분리했다. 새로운 의존성은 추가하지 않고 기존 shadcn Button/Card/Badge/Alert/Dialog를 재사용한다. 선택창은 키보드 사용이 가능한 기본 select를 기존 토큰으로 감싼다. 테스트 실패 주입은 tests/harness에서만 하며 배포 앱에 테스트용 쿼리나 IPC를 추가하지 않는다.

## FE 전달 계약과 예정 API

BaselineAdapter.load는 ReadingSelection과 AbortSignal을 받아 해당 선택 키, 레시피·공정별 실행 수, 기준 후보를 반환한다. ComparisonSelection은 기존 읽기 설정을 복사하고 각 recipe/processType의 baseline(id/name/version 또는 null), explicitErrorsOnly, dataSource=mock를 담는다. 반환값 변경으로 모델 내부 선택을 바꿀 수 없다. 이 타입의 version=1은 FE 내부 형식이며 HTTP API 버전이 아니다.

최신 문서의 `GET /api/normal-baselines`는 **계획된** 호환 조회 계약이다. 실제 연결 때는 다음 변환이 필요하다.

| FE 내부 값 | 후속 연동 |
| --- | --- |
| moduleId=module1 | Settings에서 등록한 실제 PM으로 대응. 이름을 임의 대소문자 변환하지 않음 |
| profile.id=ETCH-A-v3 | 서버 ProfileSummary.profile_version 식별자를 그대로 보존. 표시 이름/숫자를 조합해서 만들지 않음 |
| recipe/processType | 완료된 process_index 작업에서 얻은 실제 값. 현재 요약 fixture로 실제 레시피/공정 종류를 확정하지 않음 |
| BaselineOption.id/name/version/count | BaselineSummary 및 필요한 기준 상세의 실제 값. 학습 실행 수와 이번 폴더 실행 수는 다른 집합 |
| choices[].baseline=null | JobCreate의 같은 recipe/process_type에 baseline_id=null 또는 생략으로 매핑 |
| explicitErrorsOnly | FE 요약용. Alarm 관측 가능 여부나 실제 탐지 coverage를 의미하지 않음 |
| ReadingSelection.alarm.include | 기존 ② API 매핑을 따름. false는 서버의 allow_alarm_unavailable 동의로 변환하며 실제 알람 강제 제외와 구분 |

실제 조회는 cursor 페이지를 모두 처리한 뒤 호환 후보를 표시해야 한다. 날짜·PM·프로파일 버전·범위 불일치는 서버에서 다시 검사한다. FE 선택만으로 저장이나 전체 파싱 검증을 대신하지 않는다. 이번에는 위 endpoint를 호출하는 것처럼 꾸민 HTTP 어댑터를 추가하지 않았다.

## Figma 적용

[05_NewAnalysis_BaselineSelection, 40:5599](https://www.figma.com/design/K5MHVoa7MgUl9si8l1bmpl/SHERLOG?node-id=40-5599)의 디자인 컨텍스트와 스크린샷을 읽기 전용으로 확인했다.

- 공통 헤더·4단계, 비교 여부 설명 카드 두 개, 레시피별 표, 분석 요약, 이전/비교 생략/다음 순서를 반영했다.
- 1060px 본문과 기존 시스템 폰트·48px 헤더·역할 색상·라이트/다크를 유지한다. Figma의 64px 헤더와 다른 색·서체는 적용하지 않았다. 전역 토큰은 바꾸지 않는다.
- 시안의 그림자, 제목/단계 겹침, 좁은 셀의 강제 줄바꿈은 구현하지 않는다. 반응형 흐름 배치와 표 가로 스크롤을 사용한다.
- 시안의 첫 기준 자동 선택 대신 명시적 선택으로 시작한다. 정상 기준의 version과 PROC/POST 범위를 추가 표시한다.
- 시안의 `실행 고르기`는 편집을 가장하지 않고 `학습 정보 보기`로 제한한다. 생성은 비활성화하고 후속 범위를 안내한다.
- 제공 SVG 6개를 assets/baseline-selection에 저장했다. 헤더 선 1440×1, 테마 원 36×36, 단계 원 26×26 두 종류, 표 선 1060×1, 푸터 선 1050×1이다. 원래 크기의 mask와 기존 토큰 색으로 사용하며 임시 Figma URL을 실행 시 참조하지 않는다.

## 검증

### 카드 가독성 보완

사용자 피드백에 따라 레시피별 카드 안쪽 여백을 24px, 본문 구획 간격을 16px로 늘리고 표 본문·선택창·버튼을 12px, 보조 안내를 11px로 정리했다. 표 너비와 열 비율을 조정하고 구분선은 원본 1060×1 mask를 표 범위 안에 잘라 표시해 불필요한 가로 스크롤을 제거했다. 1440/1280px 브라우저에서 scrollWidth=clientWidth=1010px, 선택창 12px을 확인했다. 이 수정은 화면 CSS 범위이며 전역 토큰과 데이터 동작은 유지한다.

- 모델 테스트 25개(기존 17 + ③ 8) 통과. 호환성, PROC/POST 분리, 비교 생략, 불변 전달값, 실패/재시도, 늦은 응답, 잘못된 응답, 빈 목록, dispose를 모의 어댑터로 검증했다.
- 타입 검사와 Electron 빌드 통과.
- 웹 빌드 통과. 브라우저 10개 + 빌드 Electron 7개 = 통합 검증 17개 그룹 통과. 실제 실행된 앱에서 ①→②→③ 이동, 키보드 선택·Dialog Escape/포커스 복귀, 전체 비교 생략, 동일 선택 유지, 프로파일 변경 초기화, Alarm 제외 전달, 양 테마와 종료를 확인했다. 목록 실패/빈 목록은 테스트 harness 모의 응답이며 실제 서버 장애 검증이 아니다.
- 라이트·다크 스크린샷을 검토했다. 6개 SVG의 비어 있지 않은 로컬 파일과 역할별 호출 위치를 확인했고, 원본 크기 1060×1의 표 구분선 mask와 표 폭 안에 잘린 1px 선의 렌더링을 확인했다. 공통 헤더·테마 원·단계 원·푸터 선의 원래 크기를 유지한다.
- 실제 백엔드·기준 생성·학습·정상 범위 계산·실제 로그·④ 작업 실행은 검증하지 않는다. 이번 화면은 새 IPC를 추가하지 않아 OS 폴더 대화상자 수동 검증을 반복하지 않았다. Windows 패키지는 이번 변경으로 새로 생성·검증하지 않았다.

실행 명령은 frontend에서 `npm run dev`(Electron), `npm run dev:web`(브라우저)다. 검증은 `npm run test:model`, `npm run build`, `npm run build:web`, `npm run test:smoke`다. 테스트 로그·스크린샷은 Git에서 제외한 test-results에 저장한다.

## 정상 기준 만들기 연결 갱신 (2026-10-27)

Figma 6번 생성 화면을 레시피별 버튼에서 연결했다. 합성 실행·항목·범위를 고르고 세션에 저장하면 해당 기준을 ③에 추가·선택한다. 취소는 기존 선택을 유지한다. 실제 API·학습·DB 저장은 미연결이며 상세는 [정상 기준 만들기](BASELINE_CREATE_SCREEN.md)를 따른다. 앞 절의 생성 비활성화는 ③ 단독 구현 당시 기록이다.
