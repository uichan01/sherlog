# 새 분석 ④ 확인·분석 시작

현재 ④의 시작 버튼은 요청 예시 검증 뒤 [Figma 8번 목업 진행 화면](ANALYSIS_PROGRESS_SCREEN.md)으로 이동한다. 실제 API·작업 생성은 수행하지 않는다. 아래 요청 확인 카드만 제공하던 설명과 검증 수는 ④ 단독 구현 당시 기록이다.

## 작업 상태

2026-10-27, 당시 최신 origin/dev `db36f64`에서 `feat/analysis-confirmation-screen`을 생성했다. 시작 시 작업 트리는 깨끗했다. 구현 후 사용자의 커밋·푸시 요청에 따라 기능 브랜치로 게시하며 MR 제목·설명을 제공한다. dev 병합은 별도 절차다. 실제 백엔드 연결은 사용자와 협의한 후속 범위다.

③의 `다음 · 확인` 또는 비교 생략 후 다음 버튼으로 이동한다. ① 로그 선택, ② 읽는 방법, ③ 비교 기준의 요약과 변경 버튼, 분석 대상 예시, 주의 사항, 기본 기억 옵션, 이전/분석 시작 버튼을 제공한다. 각 단계로 돌아가 동일 설정을 재전달하면 옵션을 유지하고 날짜·모듈·프로파일·기준 등이 달라지면 이전 요청 확인과 옵션을 초기화한다. 공통 헤더·테마·본문 여백을 재사용한다.

`분석 시작 · 목업`은 **요청 예시를 확인하는 기능**이다. 실제 작업 생성, job_id 발급, 대기·분석 상태, 진행률, 취소, Figma 8번 화면으로 이동은 구현하지 않았다. 성공 안내에서도 실제 분석 작업을 만들지 않았음을 표시한다. 기본 기억 옵션은 요청 예시에만 들어가며 Settings API·저장소에 쓰거나 재실행 시 복원하지 않는다.

## Figma와 시각 규칙

[07_NewAnalysis_Confirmation, 40:5816](https://www.figma.com/design/K5MHVoa7MgUl9si8l1bmpl/SHERLOG?node-id=40-5816)의 디자인 컨텍스트와 스크린샷을 읽기 전용으로 확인했다. 3개 설정 카드, 분석 대상, 확인할 점, 기억 옵션과 하단 버튼의 위계를 반영했다.

- 기존 48px 헤더, 시스템 폰트, SHERLOG 역할 토큰과 라이트·다크 테마를 유지한다. 전역 토큰을 변경하지 않는다.
- 기존 화면과 동일하게 외곽 최대 1108px, 좌우 안쪽 여백 24px, 본문 1060px을 사용한다. 패널 그림자는 추가하지 않는다. 좁은 폭에서는 카드와 요약 항목을 줄바꿈한다.
- 웨이퍼 12개·예상 1~2분 같은 시안 고정값을 실제 결과로 표시하지 않는다. 해당 값은 미확인이다. 기간·파일 수·줄 수는 기존 합성 데이터를 바탕으로 목업/예시임을 표시하며 Alarm 제외 시 해당 예시 줄 수를 합계에서 뺀다.
- 읽기 성공률은 전달된 sampledLines/readLines로 계산한다. 시안의 고정 성공률로 덮지 않는다.
- 선택 모듈 밖의 접근 거부를 임의로 확정하지 않는다. 실제 파일 존재·권한은 미확인임을 안내한다. AI는 자동 호출하지 않는다.
- SVG 5개를 `frontend/src/renderer/src/assets/analysis-confirmation`에 저장했다. 헤더 선 1440×1, 테마 원 36×36, 단계 원 26×26 두 종류, 푸터 선 1050×1을 기존 토큰 색의 mask로 사용한다. 임시 Figma URL을 런타임에 참조하지 않는다.

## 상태와 어댑터

소스는 `frontend/src/renderer/src/analysis-confirmation`에 있다. `types.ts`는 FE 내부 요청·응답, `model.ts`는 검증/중복 방지/취소, `mockAdapter.ts`는 모의 요청, `ConfirmationScreen.tsx`와 `style.css`는 표시를 담당한다.

AnalysisPreviewRequest는 version=1, 기존 ComparisonSelection 전체 스냅샷, rememberDefaults, source=mock, aiRequested=false를 담는다. ConfirmationAdapter.previewStart는 AbortSignal과 요청을 받고 kind=mock-request-preview인 AnalysisPreviewReceipt를 반환한다. **HTTP DTO나 서버 JobCreate 구현이 아니다.** 요청과 응답을 복제하고 전체 선택 키/응답 내용을 대조해 다른 요청의 응답을 거부한다. 처리 중 중복 시작과 단계 변경을 막으며 dispose 이후 늦은 응답을 반영하지 않는다. 실패 시 선택과 기억 옵션을 보존하고 재시도할 수 있다.

시작 전 날짜·경로·모듈·파일 수, 현재 프로파일과 일치하는 필수 읽기 검사, Alarm 포함 조건, 레시피/공정 범위 중복 및 비교 여부를 검사한다. 실제 PM·프로파일·정상 기준 호환성/접근 권한은 서버에서 재검증해야 한다. FE의 사전 검사로 대체하지 않는다.

## 실제 API 후속 연결

백엔드의 health와 Settings GET/PUT을 이번 화면에 연결하지 않았다. 게시 전 갱신한 origin/dev `b9b4b8a`에는 PM 접근 확인·날짜/파일 메타데이터 카탈로그 API도 추가됐다. 이 API 역시 이번 화면에 연결하지 않으며 목록 조회에서 실제 공정 시각·recipe를 얻은 것으로 간주하지 않는다. 작업 생성·상태 API는 설계된 계약이며 실행 가능한 구현으로 간주하지 않는다. 실제 작업 API가 준비되면 다음을 합의하고 별도 어댑터를 작성한다.

- moduleId와 실제 PM, 프로파일의 서버 버전 식별자, process_index 결과 및 기준 ID 대응
- Alarm 제외 동의와 allow_alarm_unavailable의 의미 차이
- 범위별 baseline_id=null 처리와 서버 재검증
- 요청 중복·작업 ID 수신·실패 복구·작업 상태와 취소 계약
- rememberDefaults를 Settings에 실제 저장할 시점과 실패 처리

목업 요청 확인을 실제 작업 성공으로 변환하거나 가짜 진행률을 추가하지 않는다. Python 실행·파일 읽기·실제 파싱·AI 호출은 없다.

## 검증 결과와 한계

- `npm run test:model`: 총 55개 통과. 이번 모델 10개는 유효/잘못된 설정, 요청 불변성, 중복 시작, 실패/재시도, 응답 불일치, dispose 후 늦은 응답 등을 모의 어댑터로 검증한다.
- `npm run build`: 타입 검사와 Electron main/preload/renderer 빌드 통과.
- `npm run build:web`: 타입 검사와 웹 빌드 통과. Vite의 향후 native config loader 전환 안내는 남아 있다.
- `npm run test:smoke`: 브라우저 20개 + 빌드 Electron 10개 = 30개 그룹 통과. ①→②→③→④ 이동, 이전 단계 수정/동일 설정 유지/변경 시 초기화, 기억 옵션 키보드 조작, 목업 요청 준비 중 차단과 결과, 라이트·다크, 앱 종료·재실행을 확인했다. 실패/응답 불일치는 브라우저 harness 모의 응답이다.
- 브라우저·빌드 Electron의 라이트·다크 스크린샷을 기록했고 브라우저 화면을 육안 검토했다. 기존 UI 회귀 검증도 통과했다. 출력은 Git 제외 대상인 `frontend/test-results`에 저장한다.
- 별도 로컬 브라우저에서 1440/1000px 폭의 가로 넘침이 없음을 확인했다. 1440px에서 외곽 1108px, 본문 1060px, 제목 x=190/y=72, 단계 y=118로 기존 화면과 같다. 검사 시 단계 이동의 제목 포커스로 생긴 스크롤은 상단으로 복원한 뒤 측정했다.
- Electron 폴더 선택 IPC 회귀는 실제 preload/main을 통과하지만 OS dialog 응답만 테스트에서 대체했다. 이번 작업에서 실제 Windows 대화상자 수동 선택이나 패키지 EXE 생성·실행을 새로 검증하지 않았다. 실제 로그·API·작업 실행·진행·취소·설정 영구 저장도 미검증이다.

실행은 frontend에서 `npm run dev`(Electron), `npm run dev:web`(브라우저), 빌드 후 실행은 `npm run start`다.
