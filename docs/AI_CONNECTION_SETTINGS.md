# AI 접속 설정 화면과 IPC

2026-11-04 · S15P31B107-278 · 기반 origin/dev c998d00 · 구현·검증 완료. 병합 상태는 Jira·GitLab MR 기록을 기준으로 한다.

## 사용자 흐름

Electron의 **분석 설정 → AI 접속**에서 주소·모델을 입력한다. 인증 방식은 저장된 키 유지 / 키 없이 사용 / 새 키 입력이다. 기존 키는 반환하거나 입력란에 복원하지 않는다. 비밀번호 입력은 uncontrolled DOM 입력이며 React state·localStorage·서버 설정/결과 DB에 보관하지 않는다. 저장 제출 시 입력을 비우고 실패하면 새 키 재입력을 안내한다. 연결 확인만 할 때는 이후 저장에 사용할 수 있도록 입력을 유지한다.

저장·삭제는 엔진 재시작 확인창을 거친다. 취소는 입력을 보존하고 원래 초점으로 돌아간다. 다른 일반 설정의 미저장 변경은 먼저 저장하거나 되돌린다. -367부터 별도 AI 사용 체크·자동 켜기·사용 여부 정책은 없다. 저장된 접속값으로 사용자가 AI를 요청할 때 사용하며 실제 서버·모델·인증 오류는 요청 실패로 표시한다. 접속 설정 저장 자체는 모델을 호출하지 않는다.

브라우저에서는 Electron 전용 안내만 제공한다. 접속값·키 입력, 저장 성공 목업은 제공하지 않는다.

## 새 분석에서 바로 설정하기 (-367)

새 분석 → 파싱 기준의 `AI 프로파일 생성`은 저장된 공개 접속 요약과 엔진 준비만 확인한다. 접속값이 없거나 읽을 수 없으면 같은 화면의 AI 접속 설정 팝업을 연다. 선택 창의 생성 버튼과 검토 화면의 재제안도 같은 흐름이다.

기존 `AiConnectionSettings`·암호화 IPC·재시작 확인창을 재사용한다. 미저장 입력·저장/재시작 중·엔진 미준비이면 계속할 수 없다. `AI 프로파일 생성 계속`은 접속값과 엔진 상태를 다시 확인한 뒤 생성 창을 열며 일반 설정의 사용 여부를 읽거나 쓰지 않는다. 프로파일 생성은 생성 창의 명시적 요청에서 시작하며, 접속 팝업의 연결 확인은 별도의 짧은 모델 호출이다.

이상 분석의 `AI 해석 요청`도 같은 접속 확인·팝업을 사용한다. 닫으면 사건 선택과 초점을 보존하고, 설정 후 `AI 해석 요청 계속`을 누르면 원래 사건의 요청을 제출한다. 저장만으로 요청을 제출하지 않는다. 설정이 있으면 원래 AI 요청으로 바로 이어진다.

팝업의 저장·삭제 성공은 유지된 분석 설정 입력폼을 갱신한다. 먼저 AI 접속 탭을 방문했어도 주소·모델·키 저장 여부를 다시 읽으며 키 원문은 복원하지 않는다. 브라우저는 설치 앱 전용 안내를 유지한다.

BE Policy/API/새 snapshot에는 `ai_enabled`가 없다. 기존 설정·snapshot·구버전 입력의 boolean 필드는 읽을 때 버리고 다른 값을 보존한다. 다음 저장은 필드 없이 기록한다. 예전 false 값이 있어도 접속 제공자가 구성되면 명시적 요청에서 사용하며, 제공자가 없으면 기존 `AI_UNAVAILABLE`이다. 일반 분석은 AI 없이 진행할 수 있다.

검증: 모델 7개(접속만 사용·미저장 차단·재시작 실패·키 비노출·폼 갱신·늦은 응답), BE의 구형 설정/snapshot 호환·제공자 있음/없음 회귀를 수행한다. `npm run test:profiles:ai-setup`은 암호화 저장·재시작·생성 창 복귀·설정 화면 반영을 확인한다. `npm run test:ai:incident-setup`은 사건 팝업·취소·설정 후 해석 요청을 확인하며 createAnalysis IPC 응답만 모의 처리해 외부 모델 호출을 막는다. 별도 userData와 합성 로그·접속값을 사용한다.

## 접속 주소: 전체 요청 URL (2026-11-10, S15P31B107-542)

프로파일 생성(단계별 생성·수정 포함), Toby 사건 분석, 연결 확인은 입력한 주소를 그대로 POST 대상으로 사용한다. `/chat/completions`를 붙이거나 끝 슬래시를 제거하지 않는다. GMS는 `https://gms.ssafy.io/gmsapi/api.openai.com/v1/chat/completions` 전체를 입력한다. 호환 서버의 별도 경로도 서버가 제공한 전체 요청 URL로 입력한다.

저장·비공개 부트스트랩의 `baseUrl`/`base_url` 이름과 암호화 형식은 유지한다. 이미 전체 URL을 저장했다면 다시 저장할 필요가 없다. 예전 `/v1`까지만 저장한 설정은 전체 요청 URL로 직접 수정·저장해야 한다. 기존 설정을 자동 변환하지 않으며, 연결 확인 성공만으로 실제 프로파일 생성·분석의 모델 호환성까지 보장하지 않는다.

## 경계와 저장

- shared/ai-connection.ts에 네 개의 고정 IPC 채널 read/save/delete/test와 반환 형식을 정의한다. preload의 aiConnection에는 read/save/remove/test만 노출한다.
- 기존 trustedFrame의 정확한 현재 창·main frame·renderer URL 검사를 사용한다. 다른 창·iframe·추가 인수와 알 수 없는 필드는 거부한다.
- main의 AiConnectionStore가 OS safeStorage로 먼저 암호화한 뒤 userData/ai-connection.bin에 임시 파일→rename으로 교체한다. 암호화 불가와 Linux basic_text는 저장을 거부한다. 평문 임시 파일은 만들지 않는다.
- 읽기 응답은 saved/readable/encryptionAvailable/baseUrl/model/hasKey뿐이다. 저장 키와 예외 원문은 반환하지 않는다. 키 유지 시 기존 값을 main에서 결합하고 새 주소에도 전체 규칙을 다시 검사한다.
- 기존 loadAiConnection과 BackendController의 기동별 비공개 stdin 주입을 재사용한다. argv·환경 변수·일반 로그·DB에 키를 추가하지 않는다.
- HTTP(S) 주소만 받는다. 계정·쿼리·fragment·공백은 금지한다. -287에 따라 키 없는 원격 HTTP를 허용한다. 키가 있으면 HTTPS 또는 루프백 HTTP만 허용한다. 모델·주소·키 길이는 기존 계약을 따른다. 잘못된 입력은 기존 파일을 교체하지 않는다.
- 암호화 저장 성공 후 엔진 재시작이 실패하면 저장 성공과 엔진 실패를 구분하고 기존 상단 재연결 동작을 안내한다. 저장된 설정을 자동 롤백하거나 네트워크 성공으로 표현하지 않는다.

변경 도중 일반 backend IPC 연산·다른 재시작은 잠시 막는다. 이미 처리 중인 HTTP 요청 또는 queued/parsing/analyzing 작업이 있으면 저장·삭제·재시작을 거부한다. 작업 목록 확인이 실패해도 재시작하지 않는다. 종료된 작업의 백그라운드 AI 요청 전체를 조회하는 전역 API는 없으므로, 비동기 AI 작업 완료까지 기다리라는 확인창 안내도 유지한다. 이 검사는 저장 중 작업 접수를 막기 위한 Electron 경계이며 BE 실행기·AI 작업 수명 정책을 변경하지 않는다.

## 구현 위치

- main: ai-connection-storage.ts, ai-connection-ipc.ts, ai-connection-test.ts, index.ts, backend-ipc.ts, backend-controller.ts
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

- 실제 사내 엔드포인트/IP 승인·모델/tokenizer(-200), 프로파일 provider(-202), 실제 응답 검증(-216)은 별도다. 모델 이름을 GPT-4o 계열로 제한하지 않으며 사내 서버가 요구하는 정확한 이름을 입력한다. 저장 성공·백엔드 ready는 LLM 사용 가능 또는 품질 검증을 뜻하지 않는다.
- Windows 설치파일·목표 PC 검증은 포함하지 않는다. 기존 공개 API 계약·BE 코드·DB는 변경하지 않는다.

## 연결 확인 버튼 (2026-11-09, S15P31B107-496)

저장 옆의 **연결 확인**은 현재 입력 중인 주소·모델·인증 방식으로 짧은 채팅 요청을 보낸다. 로그를 전송하거나 설정을 저장하거나 엔진을 재시작하지 않는다. 저장된 키 유지는 main에서만 복호화하며 renderer에 반환하지 않는다. 확인 중에는 중복 확인·저장·삭제를 막고, 입력값을 바꾸면 이전 확인 결과를 지운다. 접속 주소는 서버가 제공한 전체 요청 URL을 사용한다(-542).

요청은 Electron main에서 `POST {baseUrl}`, `Reply with OK.`, `max_tokens: 128`, `stream: false`로 고정한다. 주소를 가공하지 않는다(-542). 전체 제한 시간은 30초, 응답 크기는 64 KiB이며 리다이렉트는 따라가지 않는다. 응답 본문이나 서버 오류 원문은 화면·로그에 돌려주지 않는다. 성공 여부·소요 시간 또는 안전한 진단 코드·HTTP 상태만 반환한다.

화면은 인증 실패(401), 접근 거부(403), 경로/모델 확인 필요(404), 요청 제한(429), 서버 오류(5xx), 연결 실패, 시간 초과, 응답 형식 오류, 출력 한도 부족을 구분한다. 성공은 해당 입력값으로 기본 채팅 응답을 받았다는 의미다. JSON Mode·Toby 출력 계약·분석 품질까지 검증하지 않는다. Electron의 Node fetch와 백엔드의 Python HTTP 클라이언트는 프록시·인증서 설정에 따라 차이가 있을 수 있으므로 사내 환경의 실제 분석은 별도 확인해야 한다.

이번 검증: 접속/팝업 모델 테스트 18건, 타입/API 49개 계약 검사, Electron 빌드 통과. `npm run test:ai:settings:check`는 격리된 Electron에서 로컬 HTTP 서버로 성공·401·진행 표시·입력 수정 시 결과 초기화·설정 미저장을 확인한다. 외부 LLM이나 실제 설비 로그를 사용한 검증은 아니다. 화면 기록은 Git 제외 `frontend/test-results/AI_CONNECTION_CHECK_*.png`에 보관한다.
