# CI 파이프라인과 미리보기

> 기준: 2026-10-29 · `.gitlab-ci.yml` · 기본 CI 담당 BE 강현지 (-98), Windows backend 번들 검사 BE 이어진 (-88), 대기 시간 줄이기 INFRA 강현지 (-113), slow 테스트 분리 INFRA 강현지 (-116), 기능 브랜치 파이프라인 INFRA 강현지 (-117)

기능 브랜치 push · MR · `dev` 병합마다 GitLab이 테스트·빌드를 돌리고, `dev`에 병합되면 웹 미리보기를 다시 띄운 뒤 Mattermost에 결과 카드를 보냅니다. 설정 파일은 [`.gitlab-ci.yml`](../.gitlab-ci.yml), 알림은 [`.gitlab/ci_notify.py`](../.gitlab/ci_notify.py), 미리보기는 [`deploy/preview/`](../deploy/preview/)입니다.

```text
feat/* push  ─▶ api-contract (+ 바뀐 경로에 따라 backend · backend-slow · frontend) ─▶ 실패 시 MM 카드(@실행자)
MR 생성·push ─▶ api-contract (+ 바뀐 경로에 따라 backend · backend-slow · frontend) ─▶ 실패 시 MM 카드(@실행자)
dev 병합      ─▶ api-contract (+ 바뀐 경로에 따라 backend · backend-slow · frontend) ─▶ preview-deploy ─▶ MM 카드(성공·실패)
```

## 1. 언제 도는가

| 계기 | 파이프라인 | 비고 |
| --- | --- | --- |
| MR이 없는 `feat/*` 브랜치에 push | 테스트 잡 | 작업 중 확인용. 결과는 Build → Pipelines, 커밋 화면 |
| MR 생성·MR 브랜치에 push | 테스트 잡 | MR 화면에 결과 표시. 실패하면 병합 버튼이 막힘 |
| `dev`에 병합(push) | 테스트 잡 + 미리보기 배포 | 성공·실패 모두 MM 카드 |
| `vX.Y.Z` 태그 | 테스트 잡 + Windows 설치파일 | 설치파일을 Package Registry `sherlog-windows`에 올림. Release 게시는 아직 없음 |
| Build → Pipelines → Run pipeline | 테스트 잡 | 수동 재확인용. MR · Run pipeline에서는 `package-backend` ▶를 누르면 설치파일까지 |

- **기능 브랜치에 push하면 파이프라인이 돕니다** (-117). 작업 중 CI는 이걸로 확인하고, **MR은 리뷰 받을 준비가 끝났을 때** 엽니다. Draft MR은 쓰지 않습니다 — MR 파이프라인마다 AI 리뷰를 돌릴 예정이라(-101) 열린 MR은 곧 리뷰 요청입니다.
- MR이 열린 브랜치에 push하면 MR 파이프라인만 생깁니다 (같은 커밋에 두 번 돌지 않게).
- `dev`·`main`은 보호 브랜치입니다. 직접 push는 막혀 있고(Allowed to push: No one) Developer 이상이 MR로 병합합니다. MR은 **파이프라인이 성공해야 병합**됩니다 (Pipelines must succeed).

## 2. 잡 구성

| 잡 | 단계 | 하는 일 | 로컬에서 똑같이 확인 |
| --- | --- | --- | --- |
| `backend` | test | `requirements-dev.lock` 설치 → `pytest` (`slow` 표시 테스트는 `pytest.ini`에서 제외) | `cd backend` → `pip install -r requirements-dev.lock` → `pytest` |
| `backend-slow` | test | `backend`와 같은 설치 → `pytest -m slow` (CSV 10만 행 내보내기처럼 오래 걸리는 테스트, CI에서 약 1분) | `cd backend` → `pytest -m slow` |
| `frontend` | test | `npm ci` → `test:model` → `build:web`(타입 검사 포함) | `cd frontend` → `npm ci` → `npm run test:model` → `npm run build:web` |
| `api-contract` | test | API 계약·참고 조회 검사 | `python scripts/check_api_contract.py` 외 `.gitlab-ci.yml`의 명령 |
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

## 3. 실패했을 때 보는 곳

| 증상 | 확인할 곳 |
| --- | --- |
| `backend`·`backend-slow` 실패 | MR의 **Tests** 탭 — 깨진 테스트 이름과 메시지 (`junit.xml`) |
| `frontend`·`api-contract` 실패 | 잡 로그 (MM 카드의 "빌드 로그" 링크) |
| `preview-deploy` 실패 | 잡 로그 끝의 `docker compose ps -a` · `logs --tail=80` 출력. 서버에 들어가지 않아도 됩니다 |
| 카드가 안 옴 | `notify-*` 잡이 빨간지 확인 — 웹훅 전송 실패는 잡 실패로 드러납니다 |
| 내 코드와 무관하게 실패 | `dev`에서도 같은 잡이 실패하는지 확인 후 담당자에게 공유 |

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

- 변수 값은 리포·Jira·MM에 적지 않습니다. GitLab이 잡 실행 시 넣어 줍니다.
- `ci-notify` 토큰은 만료일이 있습니다 (Settings → Access tokens에서 확인). 만료 전 **Rotate** 후 `GITLAB_API_TOKEN` 값을 교체합니다.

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
