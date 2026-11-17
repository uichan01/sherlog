# AI HTTP 원문 기록

Electron 앱에서 AI 기능을 호출하면 `%APPDATA%\sherlog-frontend\logs\ai-http`에 모델 서버 호출마다 두 파일을 남긴다.

- `<시각>-<ID>.request.http`: POST 경로, Host, 요청 헤더와 전송한 JSON 본문 바이트.
- `<시각>-<ID>.response.http`: HTTP 상태, 응답 헤더와 받은 본문 바이트. 연결이 실패하면 `.error.txt`에 예외 종류만 남는다.

같은 ID의 파일을 한 쌍으로 읽는다. AI 연결 테스트, 프로파일 생성의 각 모델 호출, 사건 해석의 탐색·최종 설명 호출이 각각 기록된다. 요청 전 토큰 계산이나 표본 준비에서 실패했다면 서버 호출이 없으므로 파일도 없다.

`Authorization`·쿠키·`X-API-Key` 등의 인증 헤더 값은 `[REDACTED]`로 바꾼다. URL과 JSON 요청·응답 본문은 원문 그대로 저장한다. HTTP 라이브러리가 내부적으로 추가하는 전송 헤더나 TLS 바이트까지 캡처하는 패킷 기록은 아니다. 이 파일에는 설비 로그 표본·AI 답이 들어 있으므로 로컬에서 접근을 제한하고, 외부 공유 전에 내용을 확인한다. 기본 `sherlog-debug-YYYYMMDD.log`에는 원문을 섞지 않는다.

기록 폴더는 Electron이 설정하는 `SHERLOG_DEBUG_LOG_DIR` 아래에 생긴다. 단독 Python 호출에서 이 환경 변수가 없으면 파일 기록을 생략한다. 파일 기록에 실패하더라도 AI 요청 자체는 계속 진행한다.
프로파일 응답이 기존 2MiB 한도, 연결 테스트 응답이 64KiB 한도를 넘으면 `.response.http`에는 한도 초과가 확인된 시점까지 읽은 바이트만 남고, 같은 ID의 `.error.txt`에 `response_truncated`가 적힌다. 이 기록은 애플리케이션에서 조립한 HTTP 교환 기록이므로 실제 HTTP 버전·상태 문구 및 라이브러리가 추가한 헤더까지 그대로 보존하는 패킷 캡처는 아니다.
