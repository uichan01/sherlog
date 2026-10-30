# CI 파이프라인과 미리보기

> 기준: 2026-10-30 · `.gitlab-ci.yml` · 기본 CI 담당 BE 강현지 (-98), Windows backend 번들 검사 BE 이어진 (-88), 대기 시간 줄이기 INFRA 강현지 (-113), slow 테스트 분리 INFRA 강현지 (-116), 기능 브랜치 파이프라인 INFRA 강현지 (-117), MR AI 리뷰 INFRA 강현지 (-101), 중복 테스트 줄이기 INFRA 강현지 (-160)

기능 브랜치 push · MR · `dev` 병합마다 GitLab이 테스트·빌드를 돌리고, `dev`에 병합되면 웹 미리보기를 다시 띄운 뒤 Mattermost에 결과 카드를 보냅니다. 설정 파일은 [`.gitlab-ci.yml`](../.gitlab-ci.yml), 알림은 [`.gitlab/ci_notify.py`](../.gitlab/ci_notify.py), 미리보기는 [`deploy/preview/`](../deploy/preview/)입니다.

```text
feat/* push  ─▶ api-contract (+ 바뀐 경로에 따라 backend · backend-slow · frontend) ─▶ 실패 시 MM 카드(@실행자)
MR 생성·push ─▶ cancel-branch-pipeline · api-contract · secrets(MR만) (+ 바뀐 경로에 따라 backend · backend-slow · frontend · ai-review) ─▶ 실패 시 MM 카드(@실행자)
dev 병합      ─▶ tested-in-mr ─▶ api-contract (+ 바뀐 경로에 따라 backend · backend-slow · frontend, MR과 같은 내용이면 바로 성공) ─▶ preview-deploy ─▶ MM 카드(성공·실패)
```

## 1. 언제 도는가

| 계기 | 파이프라인 | 비고 |
| --- | --- | --- |
| MR이 없는 `feat/*` 브랜치에 push | 테스트 잡 | 작업 중 확인용. 결과는 Build → Pipelines, 커밋 화면 |
| MR 생성·MR 브랜치에 push | 테스트 잡 | MR 화면에 결과 표시. 실패하면 병합 버튼이 막힘 |
| `dev`에 병합(push) | 테스트 잡 + 미리보기 배포 | 성공·실패 모두 MM 카드 |
| `vX.Y.Z` 태그 | 테스트 잡 + Windows 설치파일 | 설치파일을 Package Registry `sherlog-windows`에 올림. Release 게시는 아직 없음 |
| Build → Pipelines → Run pipeline | 테스트 잡 | 수동 재확인용. MR · Run pipeline에서는 `package-backend` ▶를 누르면 설치파일까지 |

- **기능 브랜치에 push하면 파이프라인이 돕니다** (-117). 작업 중 CI는 이걸로 확인하고, **MR은 리뷰 받을 준비가 끝났을 때** 엽니다. Draft MR은 쓰지 않습니다 — MR 파이프라인마다 AI 리뷰가 돌아서(-101, 아래 2-1) 열린 MR은 곧 리뷰 요청입니다.
- MR이 열린 브랜치에 push하면 MR 파이프라인만 생깁니다 (같은 커밋에 두 번 돌지 않게). push **직후** MR을 열면 push 파이프라인이 먼저 생기므로, MR 파이프라인의 `cancel-branch-pipeline`이 같은 커밋의 push 파이프라인을 취소합니다 (-160). Pipelines 목록의 canceled feat 파이프라인은 이것입니다.
- **`dev` 병합 결과가 MR 브랜치와 파일까지 같으면 `dev`에서 테스트를 다시 돌리지 않습니다** (-160). 그 내용은 MR 파이프라인에서 이미 통과했기 때문입니다(Pipelines must succeed). 맨 앞 `tested-in-mr` 잡이 머지 커밋과 MR 브랜치(두 번째 부모)를 비교해, 같으면 테스트 잡이 `건너뜀` 한 줄을 찍고 바로 성공합니다. 미리보기 배포 · 알림은 그대로 돕니다. MR을 연 뒤 다른 MR이 먼저 병합되어 내용이 달라졌으면 평소대로 테스트합니다 — 두 MR이 각자는 통과했는데 합치면 깨지는 경우(10/26 -61 + -54)를 여기서 잡습니다. 병합 전에 최신 `dev`를 받아 두면 미리보기가 빨리 바뀝니다.
- `dev`·`main`은 보호 브랜치입니다. 직접 push는 막혀 있고(Allowed to push: No one) Developer 이상이 MR로 병합합니다. MR은 **파이프라인이 성공해야 병합**됩니다 (Pipelines must succeed).

## 2. 잡 구성

| 잡 | 단계 | 하는 일 | 로컬에서 똑같이 확인 |
| --- | --- | --- | --- |
| `tested-in-mr` | .pre | `dev`에서만. 머지 커밋 트리가 MR 브랜치와 같으면 `TESTED_IN_MR=1`을 뒤 잡에 넘김 → `backend` · `backend-slow` · `frontend` · `api-contract` · `windows-backend-bundle`이 바로 성공. 실패해도 막지 않음(평소대로 테스트) | `git diff --quiet HEAD^2 HEAD && echo 같음` |
| `cancel-branch-pipeline` | test | MR에서만. 같은 브랜치 · 같은 커밋의 push 파이프라인이 돌고 있으면 취소. 토큰이 없거나 실패해도 막지 않음 | 해당 없음 (GitLab API) |
| `backend` | test | `requirements-dev.lock` 설치 → `pytest` (`slow` 표시 테스트는 `pytest.ini`에서 제외) | `cd backend` → `pip install -r requirements-dev.lock` → `pytest` |
| `backend-slow` | test | `backend`와 같은 설치 → `pytest -m slow` (CSV 10만 행 내보내기처럼 오래 걸리는 테스트, CI에서 약 1분) | `cd backend` → `pytest -m slow` |
| `frontend` | test | `npm ci` → `test:model` → `build:web`(타입 검사 포함) | `cd frontend` → `npm ci` → `npm run test:model` → `npm run build:web` |
| `api-contract` | test | API 계약·참고 조회 검사, CI 스크립트 테스트(`test_ai_review.py`) | `python scripts/check_api_contract.py` 외 `.gitlab-ci.yml`의 명령 |
| `ai-review` | test | MR에서만, 코드가 바뀌었을 때. Claude가 리뷰해 MR 댓글 하나를 고쳐 씀. 실패해도 병합을 막지 않음 (2-1) | `python -m unittest discover -s .gitlab -p test_ai_review.py` (API 호출 없이) |
| `secrets` | test | MR에서만, 항상. MR의 커밋들을 gitleaks로 검사(키 · 토큰 모양 문자열) + `dummy_logs/` 밖에 `*.log`가 추가되면 실패(커밋마다, 한글 경로 포함). **병합을 막음** (S15P31B107-141) | gitleaks 설치 후 `gitleaks git --redact --log-opts="origin/dev..HEAD" .` |
| `windows-backend-bundle` | test | Linux Python에서 Windows ZIP/wheel 조립·해시/입력 검사·오프라인 재조립 | `python scripts/build_windows_backend.py` → `--verify` → `--offline --output .build/windows/offline-backend` |
| `package-backend` | package | 수동 선택(안 눌러도 MR 통과 · 태그는 자동). Windows용 Python · wheel · 백엔드 번들 조립 (-88 빌더) | `python scripts/build_windows_backend.py` → `--verify` |
| `package-windows` | package | `package-backend` 다음. `electronuserland/builder:wine`에서 NSIS 설치파일 → Package Registry `sherlog-windows/<버전>-pipeline.<번호>` | Windows에서 `cd frontend` → `npm run package:win` ([WINDOWS_PACKAGING](WINDOWS_PACKAGING.md)) |
| `preview-deploy` | deploy | `dev`에서만. EC2에서 미리보기 이미지를 다시 빌드·기동 | 해당 없음 (서버 작업) |
| `notify-success` | .post | `dev` 성공 시 MM 카드 | `MM_WEBHOOK_URL` 없이 `python .gitlab/ci_notify.py` → 보낼 JSON 출력 |
| `notify-failure` | .post | 어디서든 실패 시 MM 카드 + 실행자 멘션 | 위와 같음 |

- **바뀐 경로에 해당하는 테스트 잡만 생깁니다** (-113). 문서만 바꾼 MR은 `api-contract`만 돕니다. 태그 · Run pipeline에서는 모두 돕니다.

  | 잡 | 이 경로가 바뀌면 |
  | --- | --- |
  | `backend` | `backend/` · `docs/api/` · `docs/architecture/`(스키마 테스트가 테이블 정의와 대조) · `log_generator/` · `dummy_logs/` · `.python-version` · `.gitlab-ci.yml` |
  | `backend-slow` | 내보내기·DB 코드(`backend/api/timeline_*` · `execution_*` · `job_repository.py` · `backend/storage/`) · `requirements*.lock` · `pytest.ini` · `test_timeline_exports_api.py` · `.python-version` · `.gitlab-ci.yml`. 다른 파일 때문에 느려진 경우는 태그 파이프라인에서 걸러집니다 |
  | `frontend` | `frontend/` · `docs/api/` · `docs/design/`(CSS import) · `.gitlab-ci.yml` |
  | `windows-backend-bundle` | 아래 문단 |
  | `api-contract` | 항상. 잡이 하나도 없으면 파이프라인이 생기지 않아 병합이 막히므로 조건을 걸지 않습니다 |

  테스트가 새로 이 목록 밖의 파일을 읽게 되면 해당 잡의 `rules: changes`에 경로를 추가합니다.

  기능 브랜치 파이프라인은 `dev`가 아니라 **직전 push**와 비교합니다. 새 브랜치의 첫 push는 전부 바뀐 것으로 봐서 테스트 잡이 모두 돕니다.
- **같은 브랜치·MR(또는 `dev`)에 새 커밋이 오면 옛 파이프라인은 자동 취소됩니다** (`interruptible: true`). `preview-deploy`는 배포 도중에 끊기지 않도록 예외이며, 이미 배포가 시작된 파이프라인은 끝까지 돕니다.
- `backend` · `backend-slow` · `api-contract`는 pip 캐시(`key: pip`)를, `frontend`는 `package-lock.json`별 npm 캐시를 러너에 남겨 다음 잡에서 재사용합니다. 정리는 4절.
- 테스트 잡과 변경 경로에 해당하는 `windows-backend-bundle`은 병렬 실행할 수 있습니다. Python 3.14.10 · Node 24 이미지를 사용합니다. 번들 검사는 backend·Windows 설정·builder·CI 파일이 바뀌면 실행하며, Windows 실행파일을 Linux에서 실행하거나 설치파일/Release/바이너리 artifact를 게시하지 않습니다. -99의 EC2 NSIS 설치파일 PoC와 별도입니다.
- 미리보기 배포는 `resource_group: preview`라서 동시에 병합되어도 하나씩 순서대로 진행됩니다.

### 2-1. MR AI 리뷰 (`ai-review`)

```text
MR 데이터(제목·본문·diff·바뀐 파일 전체) + AGENTS.md · REVIEW.md (target 브랜치 dev에서)
  ─▶ ① 찾기: 문제 후보 (파일:줄 근거 필수, Important / Nit / 기존 문제)
  ─▶ ② 검증: 후보마다 코드에서 다시 확인, 근거가 없으면 버림
  ─▶ MR 댓글 하나 — 개수부터, 고칠 게 없으면 "고칠 것 없음". 다음 push에서는 같은 댓글을 고쳐 씀
```

- **언제:** MR 파이프라인에서 코드 경로(`backend/` · `frontend/` · `scripts/` · `log_generator/` · `deploy/` · `.gitlab/` · `.gitlab-ci.yml`)가 바뀌었을 때. **MR당 3번까지**. 이미 리뷰한 커밋, Draft MR, 잡이 도는 사이 새 커밋이 올라온 경우는 건너뜁니다(다음 파이프라인이 최신 커밋을 리뷰).
- **기준:** [`REVIEW.md`](../REVIEW.md). 무엇을 문제로 볼지 바꾸고 싶으면 이 파일을 MR로 고칩니다. 리뷰는 **`dev`의 REVIEW.md**를 읽으므로, 머지된 뒤부터 반영됩니다(그 MR 자신의 리뷰에는 적용되지 않음).
- **읽는 법:** 🔴 Important는 머지 전에 고치거나, 틀렸으면 댓글에 답글로 이유를 남깁니다. ⚪ 기존 문제는 이 MR이 만든 것이 아닙니다. **승인은 사람이** 합니다. 사람 리뷰도 MR 댓글로 남깁니다.
- **막지 않음:** 실패하면 잡이 주황(경고)으로 끝나고 병합은 됩니다. 실패 카드도 가지 않습니다. 잡 로그에는 오류 종류만 찍습니다(diff·응답 원문은 안 찍음).
- **끄기:** Settings → CI/CD → Variables → `AI_REVIEW_ENABLED`를 `true` 말고 다른 값으로. MR 없이 다음 파이프라인부터 꺼집니다.
- **조정 (선택 변수):** `AI_REVIEW_MODEL`(기본 `claude-sonnet-5-5`, 놓치는 게 많으면 `claude-opus-5-5`) · `AI_REVIEW_EFFORT`(찾기, 기본 `medium`, `low`~`max`) · `AI_REVIEW_VERIFY_EFFORT`(검증, 기본 `high`) · `AI_REVIEW_MAX_ROUNDS`(기본 3). 모두 scope All, Visible.
- **Claude 인증:** API 크레딧을 받을 수 없어 INFRA 담당자(강현지)의 Team 좌석으로 만든 Claude Code 장기 토큰을 씁니다. 리뷰는 그 좌석의 사용량(5시간·주간 한도)을 나눠 쓰고, 좌석이 회수되는 **11월 말까지만** 동작합니다. 댓글 맨 아래에 그 리뷰의 토큰 수가 있습니다.
- **기록 (S15P31B107-140):** 댓글 끝에 화면에 안 보이는 `<!-- ai-review-log {...} -->`가 있습니다. 라운드마다 커밋 · 찾은 후보 수 · 검증 통과 수 · 보여 준 지적(등급 · 파일 · 줄 · 제목) · 단계별(찾기 · 검증) 토큰 · effort · API 단가 환산 비용 · 시간을 쌓습니다. 반영률(지적한 줄이 머지 전까지 바뀌었나)과 비용을 나중에 API로 모아 계산하려는 용도입니다. 잡 로그에도 같은 숫자를 JSON 한 줄로 찍습니다(제목 · 코드는 안 찍음).
- **실행 방식:** Claude Code 비대화 모드(`claude -p`)를 **빈 임시 폴더에서 도구 없이** 실행하고, MR 데이터는 표준 입력으로만 넘깁니다. MR이 `.claude/settings.json` hook이나 `.mcp.json`을 넣어도 리뷰 잡에서 실행되지 않습니다. Claude Code 실행 파일은 러너 캐시(키 `claude-code-<버전>`)에 두고, 캐시가 없을 때만 설치합니다 (S15P31B107-148). 버전은 잡 변수 `CLAUDE_CODE_VERSION`.

## 3. 실패했을 때 보는 곳

| 증상 | 확인할 곳 |
| --- | --- |
| `backend`·`backend-slow` 실패 | MR의 **Tests** 탭 — 깨진 테스트 이름과 메시지 (`junit.xml`) |
| `frontend`·`api-contract` 실패 | 잡 로그 (MM 카드의 "빌드 로그" 링크) |
| `preview-deploy` 실패 | 잡 로그 끝의 `docker compose ps -a` · `logs --tail=80` 출력. 서버에 들어가지 않아도 됩니다 |
| 카드가 안 옴 | `notify-*` 잡이 빨간지 확인 — 웹훅 전송 실패는 잡 실패로 드러납니다 |
| 내 코드와 무관하게 실패 | `dev`에서도 같은 잡이 실패하는지 확인 후 담당자에게 공유 |
| `secrets` 빨강 | 로그에 `leaks found`면 커밋에 키 모양 문자열이 있음(값은 가려서 찍힘). **진짜 키면 커밋을 고쳐도 이미 서버에 올라간 것** → 키부터 폐기 · 재발급하고, 브랜치 히스토리에서 빼서(rebase) 다시 push. 테스트용 가짜 값이면 그 줄 끝에 `# gitleaks:allow`. `dummy_logs/ 밖에 로그 파일` 이면 더미 로그는 `dummy_logs/`로 옮기고, 실제 설비 로그는 커밋에서 뺍니다 |
| `ai-review` 주황 · 댓글이 안 달림 | 잡 로그 마지막 줄 `ai-review 실패: <종류>` — `Stopped … api_error=401`은 Claude 토큰 만료·회수, `api_error=429`는 좌석 사용량 한도, `HTTPError 401/403`은 GitLab 토큰. 병합은 막히지 않습니다 |

MM 카드에는 실패 잡·빌드 로그·MR·커밋·변경 파일 링크가 있습니다. 로그 끝 몇 줄은 넣지 않습니다. 대개 `Job failed: exit code 1` 같은 마무리 줄이라 원인을 알 수 없기 때문입니다.

## 4. 러너와 변수

| 항목 | 값 | 용도 |
| --- | --- | --- |
| 러너 `sherlog-ci` | docker 실행기, 태그 없음, 동시 3 (`limit = 3`) | 테스트·알림 잡 |
| 러너 `sherlog-deploy` | shell 실행기, 태그 `ec2-deploy`, Protected (보호 브랜치 잡만 받음), 동시 1 (`limit = 1`) | `preview-deploy`. 서버 docker를 다루므로 feat 브랜치에서는 돌지 않음. 자리를 따로 둬서 테스트 잡 뒤에 줄 서지 않음 |
| 전체 동시 실행 | `concurrent = 4` (`/etc/gitlab-runner/config.toml`, EC2 4코어 · 15GB) | 2일 때 파이프라인 안 잡끼리도 자리를 기다렸음 (-113 측정) |
| 러너 캐시 | docker 볼륨에 저장, **만료 없음**. 매주 일요일 04:30 root cron `clear-docker-cache`로 러너 볼륨 정리 | 정리 직후 첫 잡은 패키지를 새로 받아 조금 느림 |
| 변수 `MM_WEBHOOK_URL` | Settings → CI/CD → Variables · Masked ✅ · Protected ❌ | MM 카드 전송. Protected를 켜면 MR 파이프라인에서 값이 비어 실패 알림이 안 감 |
| 변수 `GITLAB_API_TOKEN` | 프로젝트 토큰 `ci-notify` (Reporter, `read_api`) | 카드의 실패 잡·변경 파일 조회. 없으면 이 정보만 빠지고 카드는 감 |
| 변수 `AI_REVIEW_ENABLED` | Visible · Protected ❌ · Environment scope **All** | `true`일 때만 `ai-review` 잡이 생김. 잡을 만들지 정하는 `rules`에서 읽어서 범위를 묶으면 안 보임 |
| 변수 `CLAUDE_CODE_OAUTH_TOKEN` | Masked and hidden · Protected ❌ · Environment scope **`ai-review`** | 담당자 PC에서 `claude setup-token`으로 만든 Claude Code 장기 토큰. 구독에 묶여 좌석 회수(11월 말)와 함께 끝남 |
| 변수 `PIPELINE_CANCEL_TOKEN` | 프로젝트 토큰 `cancel-branch-pipeline` (**Developer**, `api` — 파이프라인 취소에 Developer 필요) · Masked and hidden · Protected ❌ · Environment scope **`cancel-branch-pipeline`** | `cancel-branch-pipeline` 잡이 같은 커밋의 push 파이프라인 조회 · 취소. 없으면 잡이 아무것도 안 하고 성공 (중복만 다시 생김) |
| 변수 `AI_REVIEW_GITLAB_TOKEN` | 프로젝트 토큰 `ai-review` (Reporter, `api`) · Masked and hidden · Protected ❌ · Environment scope **`ai-review`** | MR diff · `dev`의 리뷰 기준 파일 읽기 · 리뷰 댓글 쓰기. 댓글 작성자로 `ai-review` 봇이 보임 (이 봇이 쓴 댓글만 리뷰 댓글로 인정) |

- 변수 값은 리포·Jira·MM에 적지 않습니다. GitLab이 잡 실행 시 넣어 줍니다.
- `ci-notify` 토큰은 만료일이 있습니다 (Settings → Access tokens에서 확인). 만료 전 **Rotate** 후 `GITLAB_API_TOKEN` 값을 교체합니다. `ai-review` · `cancel-branch-pipeline` 토큰도 같습니다.
- `cancel-branch-pipeline` 토큰은 MR 파이프라인에서 써야 해서 Protected를 켤 수 없어 Environment scope로 그 잡에만 넣습니다. Developer 권한이라 팀원이 이미 가진 것 이상은 못 하지만, 새었다고 의심되면 Rotate합니다.
- AI 리뷰 키 2개는 MR 파이프라인(feat 브랜치)에서 써야 해서 Protected를 켤 수 없습니다. 대신 **Environment scope `ai-review`** 로 `ai-review` 잡에만 넣습니다. push 권한이 있는 사람은 자기 브랜치의 CI 설정을 고쳐 값을 꺼낼 수 있습니다. Claude 토큰은 폐기 방법이 문서에 없어(CI 변수를 지워도 토큰은 유효) 좌석 회수 때까지 유효하다고 보고, 팀 프로젝트 MR 리뷰에만 씁니다. GitLab 토큰은 최소 권한(Reporter)이며 새었다고 의심되면 Rotate합니다.

## 5. 미리보기

- 주소: <https://k15b107.p.ssafy.io> — 로그인 없이 열립니다. 링크는 팀 안에서만 공유합니다.
- 내용: `dev`의 React 웹 빌드(`build:web`). 지금은 화면만 있고 `/api`는 없습니다. API가 생기면 FastAPI가 화면과 `/api`를 함께 제공하도록 바꿀 예정입니다.
- 올라간 버전 확인: <https://k15b107.p.ssafy.io/version.txt> → 커밋 짧은 해시
- **실제 설비 로그는 미리보기에 올리지 않습니다.** 공유 가능한 더미 데이터만 사용합니다.

## 6. 되돌리기

미리보기가 깨졌을 때는 GitLab **Operate → Environments → preview**에서 이전 배포의 **Rollback**을 누릅니다. 이전 커밋으로 배포 잡을 다시 실행합니다. 원인 수정은 평소처럼 MR로 `dev`에 병합하면 자동으로 다시 배포됩니다.

## 7. 바꿀 때

- 잡·조건·변수를 바꾸면 이 문서도 같은 MR에서 고칩니다.
- 새 잡은 로컬에서 같은 명령이 통과하는지 먼저 확인하고, 기능 브랜치에 push해 그 파이프라인으로 검증합니다. MR · 태그에서만 도는 잡은 MR을 연 뒤 또는 Run pipeline으로 확인합니다.
