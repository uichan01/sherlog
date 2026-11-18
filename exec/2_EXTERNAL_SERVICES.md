# 2. 외부 서비스

> 기준: 2026-11-18 · `main`

SHERLOG가 쓰는 외부 서비스와, 가입·연결에 필요한 정보를 정리했다.

- **앱이 실행 중에 접속하는 외부 서비스는 LLM 서버 하나뿐이다.**
- 소셜 인증, 사진 저장용 클라우드, 결제, 지도 같은 서비스는 쓰지 않는다.
- 나머지 서비스는 개발·빌드·배포에만 쓴다.

## 1. 앱이 쓰는 서비스: LLM (OpenAI 호환 Chat Completions)

| 항목 | 내용 |
|---|---|
| 쓰는 기능 | **AI 프로파일 생성**(처음 보는 로그 형식의 파싱 규칙 후보 만들기), **AI 해석**(이상 분석에서 고른 사건의 원인 후보와 근거 설명) |
| 호출 방식 | `POST <주소>`. OpenAI Chat Completions 형식의 JSON 요청이다. 응답도 JSON으로 받는다 |
| 개발·시연에 쓴 서버 | SSAFY GMS의 OpenAI 프록시, 모델 `gpt-4o` |
| 주소 예 | `https://gms.ssafy.io/gmsapi/api.openai.com/v1/chat/completions` (전체 요청 URL을 그대로 입력한다. 앱이 경로를 덧붙이지 않는다) |
| 인증 | `Authorization: Bearer <키>`. GMS 키는 SSAFY GMS에서 팀원 각자가 발급받는다 |
| 현업 배포 | 같은 형식을 받는 사내 서버(vLLM 등)의 전체 요청 URL과 모델 이름을 입력한다. 키 없이도 쓸 수 있다 |
| 보내는 데이터 | 프로파일 생성: 사용자가 고른 로그 표본 줄. AI 해석: 고른 사건 주변의 로그 줄과 분석 결과 요약 |
| 없을 때 | 로그 분석·비교는 AI 없이 그대로 된다. AI 기능만 "AI 접속 설정"을 안내한다 |

**앱에서 설정하는 곳:** 왼쪽 메뉴 **분석 설정 → AI 접속** 탭에 다음을 넣는다.

1. 주소
2. 모델
3. 키(새 키 입력 / 저장된 키 유지 / 키 없이 사용)

**연결 확인**을 누르면 짧은 요청(`Reply with OK.`)을 한 번 보낸다. 로그는 보내지 않는다.

**키 저장:** 키는 Windows 사용자 계정으로 암호화해 `%APPDATA%\sherlog-frontend\ai-connection.bin`에만 저장한다. 화면, 결과 DB, 설정 파일, 로그에는 키를 남기지 않는다.

**보안 규칙:**
- 키가 있으면 HTTPS 주소(또는 내 PC의 HTTP)만 받는다.
- 리다이렉트는 따라가지 않는다.

자세한 내용은 `docs/AI_CONNECTION_SETTINGS.md`에 있다.

## 2. 개발·배포에 쓴 서비스

| 서비스 | 용도 | 가입·준비 | 설정 위치 |
|---|---|---|---|
| **SSAFY GitLab** (`lab.ssafy.com/s15-final/S15P31B107`) | 저장소, MR, CI/CD, Package Registry(설치파일 `sherlog-windows`) | SSAFY 계정. 팀원은 Developer 권한. `main`·`dev`는 보호 브랜치라 MR로만 병합하고, 파이프라인이 성공해야 병합된다 | `.gitlab-ci.yml`, Settings → CI/CD → Variables |
| **AWS EC2** (SSAFY 제공, `k15b107.p.ssafy.io`) | GitLab Runner `sherlog-ci`(docker 실행기), 웹 미리보기 서버(Docker Compose: Caddy + 화면 + API) | SSAFY가 발급한 서버와 접속 키. 팀원은 서버에 직접 들어가지 않고 CI 잡으로 배포한다 | `deploy/preview/compose.yml`, 서버의 `/srv/sherlog-preview/` |
| **Mattermost** (SSAFY) | CI 결과 카드 알림(성공은 `dev`만, 실패는 모두) | 채널의 Incoming Webhook URL | CI 변수 `MM_WEBHOOK_URL`, `.gitlab/ci_notify.py` |
| **Claude Code** (Anthropic) | MR AI 코드 리뷰 잡 `ai-review`. 기본 모델 `claude-sonnet-5-5`. 병합을 막지 않는다 | Claude 구독 계정의 OAuth 토큰, 댓글을 쓸 GitLab 토큰 | CI 변수 `CLAUDE_CODE_OAUTH_TOKEN`, `AI_REVIEW_GITLAB_TOKEN`, `.gitlab/ai_review.py` |
| **Jira** (`ssafy.atlassian.net`, 프로젝트 `S15P31B107`) | 이슈·스프린트 관리. MR 생성·병합 때 Jira 자동화가 댓글을 달고 상태를 바꾼다 | SSAFY Atlassian 계정 | `docs/JIRA_CONVENTION.md`, `docs/JIRA_AUTOMATION.md` |
| **SSAFY GMS** | 개발·시연용 LLM 프록시(1장) | 팀원별 GMS 키 발급 | 앱의 AI 접속 탭 |

## 3. 빌드할 때만 받는 공개 파일

설치파일을 만들 때 아래에서 파일을 받는다. **설치한 앱은 실행 중에 아무것도 받지 않는다.**

| 받는 곳 | 받는 것 | 무결성 확인 |
|---|---|---|
| `www.python.org` | Python 3.14.10 Windows embeddable ZIP | `deploy/windows/python-runtime.json`의 SHA256 |
| PyPI | Windows용 wheel 22개 | `deploy/windows/requirements.lock`의 SHA256(`--require-hashes`) |
| `openaipublic.blob.core.windows.net` | tiktoken `o200k_base` 토크나이저 파일(입력 토큰 수 계산용) | 빌드 스크립트에 고정한 SHA256 |
| npm 레지스트리 | 화면·빌드 도구 패키지 | `frontend/package-lock.json` |
| GitHub Releases | Electron 45.0.0 바이너리, NSIS 등 electron-builder 도구 | electron-builder가 확인 |
| Docker Hub (CI·미리보기만) | `python:3.14.10-slim`, `electronuserland/builder:wine`, `node:24-slim`, `python:3.14-slim`, `caddy:2` | 이미지 태그 |

두 번째 빌드부터는 `scripts/build_windows_backend.py --offline`을 쓴다. 그러면 `.build/download-cache`에 받아 둔 파일만으로 번들을 만든다.
