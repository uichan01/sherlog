# CI 파이프라인과 미리보기

> 기준: 2026-10-30 · `.gitlab-ci.yml` · 기본 CI 담당 BE 강현지 (-98), Windows backend 번들 검사 BE 이어진 (-88), 대기 시간 줄이기 INFRA 강현지 (-113), slow 테스트 분리 INFRA 강현지 (-116), MR AI 리뷰 INFRA 강현지 (-101), 중복 테스트 줄이기 INFRA 강현지 (-160), feat push 파이프라인 제거 INFRA 강현지 (-176), 오래 걸리는 테스트 병합 뒤로 INFRA 강현지 (-350)

MR · `dev` 병합마다 GitLab이 테스트·빌드를 돌리고, `dev`에 병합되면 웹 미리보기를 다시 띄운 뒤 Mattermost에 결과 카드를 보냅니다. 설정 파일은 [`.gitlab-ci.yml`](../.gitlab-ci.yml), 알림은 [`.gitlab/ci_notify.py`](../.gitlab/ci_notify.py), 미리보기는 [`deploy/preview/`](../deploy/preview/)입니다.

```text
MR 생성·push ─▶ api-contract · secrets(MR만) (+ 바뀐 경로에 따라 backend · frontend · ai-review, backend-slow는 ▶ 버튼) ─▶ 실패 시 MM 카드(@실행자)
dev 병합      ─▶ tested-in-mr ─▶ api-contract (+ 바뀐 경로에 따라 backend · frontend, MR과 같은 내용이면 바로 성공) ─▶ preview-deploy ─▶ MM 카드(성공·실패)
                                └▶ backend-slow (항상, 미리보기는 안 기다림) ─────────────────────────────────▶ 실패 시 MM 카드
```

## 1. 언제 도는가

| 계기 | 파이프라인 | 비고 |
| --- | --- | --- |
| `feat/*` 브랜치에 push (MR 없음) | **없음** | MR 전에는 로컬에서 테스트. 꼭 CI로 보려면 Run pipeline에서 브랜치 선택 |
| MR 생성·MR 브랜치에 push | 테스트 잡 | MR 화면에 결과 표시. 실패하면 병합 버튼이 막힘 |
| `dev`에 병합(push) | 테스트 잡 + 미리보기 배포 | 성공·실패 모두 MM 카드 |
| `vX.Y.Z` 태그 | 테스트 잡 + Windows 설치파일 | 설치파일을 Package Registry `sherlog-windows`에 올림. Release 게시는 아직 없음 |
| Build → Pipelines → Run pipeline | 테스트 잡 | 수동 재확인용. MR · Run pipeline에서는 `package-backend` ▶를 누르면 설치파일까지 |

- **CI는 MR을 열어야 돕니다.** `feat/*` 브랜치에 push만 해서는 파이프라인이 생기지 않습니다(-176). **MR은 리뷰 받을 준비가 끝났을 때** 열고, 그 뒤 고칠 것은 같은 브랜치에 push하면 MR 파이프라인이 다시 돕니다. Draft MR은 쓰지 않습니다 — MR 파이프라인마다 AI 리뷰가 돌아서(-101, 아래 2-1) 열린 MR은 곧 리뷰 요청이고, AI 리뷰는 Draft를 건너뛰며 Ready로 바꾸기만 해서는 파이프라인이 다시 돌지 않습니다.
  - 10/29 ~ 10/30에는 MR 없는 push에도 파이프라인을 돌렸습니다(-117). feat 파이프라인 24개 중 19개는 push 직후 MR이 열려 같은 커밋을 MR에서 또 돌렸고(그중 13개는 1분 안), CI 러너 사용의 30%, MR · `dev` 잡이 기다리는 동안 러너 자리의 36%를 차지해서 뺐습니다.
- **`dev` 병합 결과가 MR 브랜치와 파일까지 같으면 `dev`에서 테스트를 다시 돌리지 않습니다** (-160). 그 내용은 MR 파이프라인에서 이미 통과했기 때문입니다(Pipelines must succeed). 맨 앞 `tested-in-mr` 잡이 머지 커밋과 MR 브랜치(두 번째 부모)를 비교해, 같으면 테스트 잡이 `건너뜀` 한 줄을 찍고 바로 성공합니다. 미리보기 배포 · 알림은 그대로 돕니다. MR을 연 뒤 다른 MR이 먼저 병합되어 내용이 달라졌으면 평소대로 테스트합니다 — 두 MR이 각자는 통과했는데 합치면 깨지는 경우(10/26 -61 + -54)를 여기서 잡습니다. 병합 전에 최신 `dev`를 받아 두면 미리보기가 빨리 바뀝니다.
- **비상 모드 — MR에서 BE 테스트 건너뛰기** (-346). 머지가 몰려 `backend`(약 13분)가 병목일 때만 씁니다. Settings → CI/CD → Variables에 `SKIP_BE_TESTS_IN_MR` = `true` (Visible · **Protected ❌** — 켜면 MR 파이프라인에서 안 보임 · Environment scope **All**). 켜 두면:
  - MR 파이프라인에 `backend` · `backend-slow`가 생기지 않습니다. **올리기 전에 각자 로컬에서 `pytest`를 돌립니다.**
  - `dev` 병합 뒤에는 `backend`가 바뀐 경로와 상관없이 돌고, `tested-in-mr`도 "MR에서 통과"로 보지 않습니다. 깨지면 MM 실패 카드가 옵니다. 다음 병합이 앞 `dev` 파이프라인을 취소하므로 병합이 이어지는 동안은 결과가 늦게 나오고, 깨졌을 때 원인이 그사이 병합된 여러 MR 중 하나일 수 있습니다. 중간에 보려면 `dev`에서 Run pipeline.
  - 미리보기는 `backend`가 끝난 뒤 배포됩니다 (-350 뒤로는 1초 넘는 테스트가 `backend-slow`로 빠져 몇 분, `backend-slow`는 안 기다림).
  - 끄기: 변수를 지우거나 `true` 말고 다른 값. MR 없이 바로 평소대로 돌아옵니다.
- `dev`·`main`은 보호 브랜치입니다. 직접 push는 막혀 있고(Allowed to push: No one) Developer 이상이 MR로 병합합니다. MR은 **파이프라인이 성공해야 병합**됩니다 (Pipelines must succeed).

## 2. 잡 구성

| 잡 | 단계 | 하는 일 | 로컬에서 똑같이 확인 |
| --- | --- | --- | --- |
| `tested-in-mr` | .pre | `dev`에서만. 머지 커밋 트리가 MR 브랜치와 같으면 `TESTED_IN_MR=1`을 뒤 잡에 넘김 → `backend` · `frontend` · `api-contract` · `windows-backend-bundle`이 바로 성공 (`backend-slow`는 MR에서 안 돌므로 항상 돎). 실패해도 막지 않음(평소대로 테스트) | `git diff --quiet HEAD^2 HEAD && echo 같음` |
| `backend` | test | `requirements-dev.lock` 설치 → `pytest` (`slow` 표시 테스트는 `pytest.ini`에서 제외) | `cd backend` → `pip install -r requirements-dev.lock` → `pytest` |
| `backend-slow` | test | `backend`와 같은 설치 → `pytest -m slow`: `backend/tests/slow_tests.txt`의 1초 넘는 테스트(11/06 측정 222개, `conftest.py`가 표시) + CSV 10만 행 · 생성기 시나리오 e2e. **병합을 막지 않음** (-350): MR은 ▶ 버튼(실패해도 병합 가능), `dev` 병합 · 태그 · Run pipeline은 항상 돌고 실패하면 MM 카드. 미리보기 배포는 기다리지 않음. 새 머지가 오면 옛 `dev` 파이프라인의 `backend-slow`는 취소됨(`workflow:auto_cancel: interruptible` — 미리보기 배포가 시작됐어도). MR에서 ▶를 눌러 실패하면 MR에 경고(!)만 남고 MM 카드는 안 감 | `cd backend` → `pytest -m slow` |
| `frontend` | test | `npm ci` → `test:model` → `build:web`(타입 검사 포함) | `cd frontend` → `npm ci` → `npm run test:model` → `npm run build:web` |
| `api-contract` | test | API 계약·참고 조회 검사, CI 스크립트 테스트(`test_ai_review.py`) | `python scripts/check_api_contract.py` 외 `.gitlab-ci.yml`의 명령 |
| `ai-review` | test | MR에서만, 코드가 바뀌었을 때. Claude가 리뷰해 MR 댓글 하나를 고쳐 씀. 실패해도 병합을 막지 않음 (2-1) | `python -m unittest discover -s .gitlab -p test_ai_review.py` (API 호출 없이) |
| `secrets` | test | MR에서만, 항상. MR의 커밋들을 gitleaks로 검사(키 · 토큰 모양 문자열) + 허용된 합성 경로(`dummy_logs/`, `sample_log/0/`, `sample_log/1/`, `synthetic_logs/team/`) 밖에 `*.log`가 추가되면 실패(커밋마다, 한글 경로 포함). `sample_log/0/`·`sample_log/1/`은 합성 사례 전용이며 `synthetic_logs/team/`은 생성기 출력과 대조한다. **병합을 막음** (S15P31B107-141) | gitleaks 설치 후 `gitleaks git --redact --log-opts="origin/dev..HEAD" .` |
| `windows-backend-bundle` | test | Linux Python에서 Windows ZIP/wheel 조립·해시/입력 검사·오프라인 재조립 | `python scripts/build_windows_backend.py` → `--verify` → `--offline --output .build/windows/offline-backend` |
| `package-backend` | package | 수동 선택(안 눌러도 MR 통과 · 태그는 자동). Windows용 Python · wheel · 백엔드 번들 조립 (-88 빌더) | `python scripts/build_windows_backend.py` → `--verify` |
| `package-windows` | package | `package-backend` 다음. `electronuserland/builder:wine`에서 NSIS 설치파일 → Package Registry `sherlog-windows/<버전>-pipeline.<번호>` (태그는 `<태그 버전>`, package.json과 다르면 실패) | Windows에서 `cd frontend` → `npm run package:win` ([WINDOWS_PACKAGING](WINDOWS_PACKAGING.md)) |
| `preview-deploy` | deploy | `dev`에서만. EC2에서 미리보기 이미지를 다시 빌드·기동. `api-contract` · `backend` · `frontend` · `windows-backend-bundle`만 기다림(`needs`, `backend-slow`는 안 기다림 -350) | 해당 없음 (서버 작업) |
| `notify-success` | .post | `dev` 성공 시 MM 카드. 마지막 성공 이후 머지된 MR을 모두 싣는다 (앞 파이프라인이 `interruptible`로 취소돼도 빠지지 않게) | `MM_WEBHOOK_URL` 없이 `python .gitlab/ci_notify.py` → 보낼 JSON 출력 |
| `notify-failure` | .post | 어디서든 실패 시 MM 카드 + 실행자 멘션 | 위와 같음 |

- **바뀐 경로에 해당하는 테스트 잡만 생깁니다** (-113). 문서만 바꾼 MR은 `api-contract`만 돕니다. 태그 · Run pipeline에서는 모두 돕니다.

  | 잡 | 이 경로가 바뀌면 |
  | --- | --- |
  | `backend` | `backend/` · `ai/toby/`(실제 provider 어댑터 회귀) · `docs/api/` · `docs/architecture/`(스키마 테스트가 테이블 정의와 대조) · `log_generator/` · `dummy_logs/` · `sample_log/0/` · `sample_log/1/` · `synthetic_logs/` · `.python-version` · `.gitlab-ci.yml` |
  | `frontend` | `frontend/` · `docs/api/` · `docs/design/`(CSS import) · `.gitlab-ci.yml` |
  | `windows-backend-bundle` | 아래 문단의 경로 및 `ai/toby/`(동봉 AI 소스 목록 검증) |
  | `api-contract` | 항상. 잡이 하나도 없으면 파이프라인이 생기지 않아 병합이 막히므로 조건을 걸지 않습니다 |

  테스트가 새로 이 목록 밖의 파일을 읽게 되면 해당 잡의 `rules: changes`에 경로를 추가합니다.

  - Toby 연동(-203)부터 `backend/pytest.ini`의 `pythonpath = . ..`로 backend와 저장소 루트를 함께 검색합니다. `cd backend`에서 실행하는 CI/로컬 pytest가 별도 환경 변수 없이 형제 `ai.toby`를 가져오기 위한 테스트 설정이며 제품 기동 로직과는 별도입니다.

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
| `secrets` 빨강 | 로그에 `leaks found`면 커밋에 키 모양 문자열이 있음(값은 가려서 찍힘). **진짜 키면 커밋을 고쳐도 이미 서버에 올라간 것** → 키부터 폐기 · 재발급하고, 브랜치 히스토리에서 빼서(rebase) 다시 push. 테스트용 가짜 값이면 그 줄 끝에 `# gitleaks:allow`. 허용 경로 밖의 로그 파일은 실제 설비 로그가 아닌지 확인하고, 더미는 `dummy_logs/`, 합성 사례는 `sample_log/0/`·`sample_log/1/`·`sample_log/2/`, 팀 생성 로그는 `synthetic_logs/team/`에만 둡니다. `sample_log/2/build.py`는 정상 센서 자동 감지·다수 편차 사례를 재현하는 생성기입니다(-499). |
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
| 변수 `SKIP_BE_TESTS_IN_MR` | Visible · Protected ❌ · Environment scope **All** · 평소에는 없음 | `true`면 비상 모드 (1장). `rules`에서 읽으므로 Protected · 범위를 묶으면 MR에서 안 보임 |
| 변수 `AI_REVIEW_ENABLED` | Visible · Protected ❌ · Environment scope **All** | `true`일 때만 `ai-review` 잡이 생김. 잡을 만들지 정하는 `rules`에서 읽어서 범위를 묶으면 안 보임 |
| 변수 `CLAUDE_CODE_OAUTH_TOKEN` | Masked and hidden · Protected ❌ · Environment scope **`ai-review`** | 담당자 PC에서 `claude setup-token`으로 만든 Claude Code 장기 토큰. 구독에 묶여 좌석 회수(11월 말)와 함께 끝남 |
| 변수 `AI_REVIEW_GITLAB_TOKEN` | 프로젝트 토큰 `ai-review` (Reporter, `api`) · Masked and hidden · Protected ❌ · Environment scope **`ai-review`** | MR diff · `dev`의 리뷰 기준 파일 읽기 · 리뷰 댓글 쓰기. 댓글 작성자로 `ai-review` 봇이 보임 (이 봇이 쓴 댓글만 리뷰 댓글로 인정) |

- 변수 값은 리포·Jira·MM에 적지 않습니다. GitLab이 잡 실행 시 넣어 줍니다.
- `ci-notify` 토큰은 만료일이 있습니다 (Settings → Access tokens에서 확인). 만료 전 **Rotate** 후 `GITLAB_API_TOKEN` 값을 교체합니다. `ai-review` 토큰도 같습니다.
- AI 리뷰 키 2개는 MR 파이프라인(feat 브랜치)에서 써야 해서 Protected를 켤 수 없습니다. 대신 **Environment scope `ai-review`** 로 `ai-review` 잡에만 넣습니다. push 권한이 있는 사람은 자기 브랜치의 CI 설정을 고쳐 값을 꺼낼 수 있습니다. Claude 토큰은 폐기 방법이 문서에 없어(CI 변수를 지워도 토큰은 유효) 좌석 회수 때까지 유효하다고 보고, 팀 프로젝트 MR 리뷰에만 씁니다. GitLab 토큰은 최소 권한(Reporter)이며 새었다고 의심되면 Rotate합니다.

## 5. 미리보기

두 버전을 같이 띄웁니다 (-189). 로그인 없이 열리고 `/api`도 공개입니다(10/27 팀 결정). 링크는 팀 안에서만 공유합니다.

| 주소 | 내용 | 쓸 때 |
| --- | --- | --- |
| <https://k15b107.p.ssafy.io/> | API 연결판 — 화면 + 실제 BE (`api` 컨테이너) | 실제 흐름 확인. exe 빌드 없이 dev 기능을 바로 봄 |
| <https://k15b107.p.ssafy.io/mockup/> | 목업판 — BE 없이 목업 데이터 | 화면 · 디자인 확인, 실제 데이터가 아직 안 나오는 화면 |

- 버전 확인: `/version.txt` (두 버전 모두 같은 커밋)
- 구성: 서버 Caddy가 `/api/*`를 `api` 컨테이너로 넘기면서 세션 토큰을 넣고 Host를 `127.0.0.1`로 바꾸고 Origin을 지웁니다. 나머지는 `app` 컨테이너(정적 파일)입니다. BE 코드는 Electron과 같고 시작 파일만 [`deploy/preview/serve_live.py`](../deploy/preview/serve_live.py)입니다.
- **폴더 선택:** 브라우저는 PC 경로를 줄 수 없어서 서버 경로를 직접 입력합니다. 합성 로그(PM 3대 × 2일)가 `/data/logs/20261006~07/PM1~3`(폴더는 `PMn`, 로그 줄 머리는 `Modulen`), 알람은 `/data/logs/Modulen_alarm/YYYYMMDD.log`(줄의 PM 이름은 `PMn`)에 있습니다. 팀원 안내: [미리보기 사용 안내](PREVIEW_GUIDE.md)
- **데이터는 팀 공유:** 설정 · 모듈 · 분석 이력을 모두가 같이 씁니다. 결과 DB는 볼륨 없이 컨테이너 안에 있어, BE가 바뀌어 `api` 이미지가 다시 만들어지면 초기화됩니다. 빈 DB로 뜨면 [`seed_live.py`](../deploy/preview/seed_live.py)가 합성 모듈 Module1~3 · 알람을 다시 등록하고, 프로파일은 BE가 빈 DB에 기본 프로파일 `기본-v8`(승인)을 넣습니다(-253·-310, 실패 이유는 `docker compose -p sherlog-preview logs api`).
- **exe로만 확인:** 폴더 선택 창, CSV 저장, BE 자동 실행 · 재시작, Windows 경로 · 공유 폴더, 실제 규모 · 실제 로그.
- **실제 설비 로그는 미리보기에 올리지 않습니다.** 공유 가능한 더미 데이터만 사용합니다.

## 6. 되돌리기

미리보기가 깨졌을 때는 GitLab **Operate → Environments → preview**에서 이전 배포의 **Rollback**을 누릅니다. 이전 커밋으로 배포 잡을 다시 실행합니다. 원인 수정은 평소처럼 MR로 `dev`에 병합하면 자동으로 다시 배포됩니다.

## 7. 바꿀 때

- 잡·조건·변수를 바꾸면 이 문서도 같은 MR에서 고칩니다.
- 새 잡은 로컬에서 같은 명령이 통과하는지 먼저 확인하고, 그 MR의 파이프라인으로 검증합니다. MR 전에 보려면 Run pipeline에서 기능 브랜치를 고릅니다(경로 조건 없이 전부 돎). 태그에서만 도는 잡은 Run pipeline으로 확인합니다.
