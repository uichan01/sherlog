# AI 접속 설정 화면과 IPC

2026-11-04 · S15P31B107-278 · 기반 origin/dev c998d00 · 구현·검증 완료. 병합 상태는 Jira·GitLab MR 기록을 기준으로 한다.

## 사용자 흐름

Electron의 **분석 설정 → AI 접속**에서 주소·모델을 입력한다. 인증 방식은 저장된 키 유지 / 키 없이 사용 / 새 키 입력이다. 기존 키는 반환하거나 입력란에 복원하지 않는다. 비밀번호 입력은 uncontrolled DOM 입력이며 React state·localStorage·서버 설정/결과 DB에 보관하지 않는다. 제출 즉시 입력을 비우고 실패하면 새 키 재입력을 안내한다.

저장·삭제는 엔진 재시작 확인창을 거친다. 취소는 입력을 보존하고 원래 초점으로 돌아간다. 다른 설정의 미저장 변경이 있으면 해당 설정을 먼저 저장하거나 되돌린다. 저장된 주소는 실제 연결 성공을 뜻하지 않는다. -328부터 같은 AI 접속 탭 위에 'AI 사용' 체크(서버 설정 ai_enabled)가 있고 바꾸면 바로 저장한다. 다른 설정의 미저장 변경이 있으면 체크를 막아 함께 저장되지 않게 한다. 접속값 저장은 ai_enabled를 바꾸지 않는다. 연결 확인 요청은 따로 없고 AI를 요청할 때 확인된다. '저장 상태 다시 조회' 버튼은 없앴다(읽기 실패 때만 '다시 읽기').

브라우저에서는 Electron 전용 안내만 제공한다. 접속값·키 입력, 저장 성공 목업은 제공하지 않는다.

## 경계와 저장

- shared/ai-connection.ts에 세 개의 고정 IPC 채널 read/save/delete와 반환 형식을 정의한다. preload의 aiConnection에는 read/save/remove만 노출한다.
- 기존 trustedFrame의 정확한 현재 창·main frame·renderer URL 검사를 사용한다. 다른 창·iframe·추가 인수와 알 수 없는 필드는 거부한다.
- main의 AiConnectionStore가 OS safeStorage로 먼저 암호화한 뒤 userData/ai-connection.bin에 임시 파일→rename으로 교체한다. 암호화 불가와 Linux basic_text는 저장을 거부한다. 평문 임시 파일은 만들지 않는다.
- 읽기 응답은 saved/readable/encryptionAvailable/baseUrl/model/hasKey뿐이다. 저장 키와 예외 원문은 반환하지 않는다. 키 유지 시 기존 값을 main에서 결합하고 새 주소에도 전체 규칙을 다시 검사한다.
- 기존 loadAiConnection과 BackendController의 기동별 비공개 stdin 주입을 재사용한다. argv·환경 변수·일반 로그·DB에 키를 추가하지 않는다.
- HTTP(S) 주소만 받는다. 계정·쿼리·fragment·공백은 금지한다. -287에 따라 키 없는 원격 HTTP를 허용한다. 키가 있으면 HTTPS 또는 루프백 HTTP만 허용한다. 모델·주소·키 길이는 기존 계약을 따른다. 잘못된 입력은 기존 파일을 교체하지 않는다.
- 암호화 저장 성공 후 엔진 재시작이 실패하면 저장 성공과 엔진 실패를 구분하고 기존 상단 재연결 동작을 안내한다. 저장된 설정을 자동 롤백하거나 네트워크 성공으로 표현하지 않는다.

변경 도중 일반 backend IPC 연산·다른 재시작은 잠시 막는다. 이미 처리 중인 HTTP 요청 또는 queued/parsing/analyzing 작업이 있으면 저장·삭제·재시작을 거부한다. 작업 목록 확인이 실패해도 재시작하지 않는다. 종료된 작업의 백그라운드 AI 요청 전체를 조회하는 전역 API는 없으므로, 비동기 AI 작업 완료까지 기다리라는 확인창 안내도 유지한다. 이 검사는 저장 중 작업 접수를 막기 위한 Electron 경계이며 BE 실행기·AI 작업 수명 정책을 변경하지 않는다.

## 구현 위치

- main: ai-connection-storage.ts, ai-connection-ipc.ts, index.ts, backend-ipc.ts, backend-controller.ts
- preload와 타입: preload/index.ts, shared/ai-connection.ts, shared/desktop.ts
- UI: analysis-settings/AiConnectionSettings.tsx, ai-connection.css. SettingsScreen에는 기존 네 탭의 기능을 유지하고 상단에 AI 접속 탭을 추가한다. -272 탭 정리 시 탭 목록과 키보드 인덱스 통합 확인이 필요하다.

## 검증

frontend에서 실행한다.

```powershell
npm run test:ai:settings
npm run test:bridge:unit
npm run build
npm run build:web
npm run test:ai:settings:electron
npm run test:ai:settings:browser
npm run test:model
```

- 실제 검증: Windows Electron → preload → main → OS 암호화 파일 저장·앱 재실행 복원·삭제·엔진 재시작·비공개 요약, 외부 Electron 창 IPC 거부. 키 있는 원격 HTTP 거부·키 없는 HTTP 저장, 기존 BE 검증에서 부트스트랩 AI 값이 거부돼도 health/설정 API가 동작함을 확인했다.
- 모의 조건: 암호화 불가는 Electron의 OS API 반환을 테스트에서 바꿔 확인했다. 파일 오류·보존·진행 중 작업·동시 변경·호출 중 요청은 단위 테스트 대역으로 검증했다. 실제 디스크 소진이나 실행 중 설비 분석을 중단시켜 확인한 결과는 아니다.
- 기존 bridge 단위 23개, 모델 309개 통과. 타입·Electron/웹 빌드 통과. 브라우저는 설치된 Chrome의 격리 프로필로 전용 안내·탭 키보드 이동을 확인한다.
- 테스트는 새 userData와 합성 접속값만 사용하고 LLM을 호출하지 않는다. 기존 사용자 데이터·프로세스는 변경하지 않는다. 실행 기록·스크린샷은 Git 제외 frontend/test-results에 저장한다.

## 남은 조건

- 실제 사내 엔드포인트/IP 승인·모델/tokenizer(-200), 프로파일 provider(-202), 실제 응답 검증(-216)은 별도다. 현재 factory는 GPT-4o 계열만 지원한다. 저장 성공·백엔드 ready는 LLM 사용 가능 또는 품질 검증을 뜻하지 않는다.
- Windows 설치파일·목표 PC 검증은 포함하지 않는다. API 계약·BE 코드·DB와 기존 46개 operationId는 변경하지 않는다.
