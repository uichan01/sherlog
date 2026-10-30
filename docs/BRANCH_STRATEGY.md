# Homes 브랜치 관리 전략

이 문서는 Homes 팀과 저장소에서 작업하는 Codex가 동일한 Git 흐름을 따르기 위한 기준입니다. 기능 개발은 `dev`에서 분기한 `feat/*` 브랜치에서 진행하고, 배포 가능한 변경만 `main`에 반영합니다.

## 브랜치 역할

| 브랜치 | 용도 | 직접 작업 |
| --- | --- | --- |
| `main` | 배포 가능한 안정 버전 | 금지 |
| `dev` | 다음 배포를 위한 통합 개발 버전 | 금지 |
| `feat/<topic>` | 기능, 문서, 리팩터링 등 개별 작업 | 허용 |

- `main`은 GitLab 기본 브랜치이자 배포 기준입니다.
- `dev`는 모든 일반 작업이 합쳐지는 통합 브랜치입니다.
- `feat/*`는 반드시 최신 `dev`에서 생성합니다.
- 기능 브랜치를 `main`에 직접 병합하지 않습니다.

## 기본 흐름

```text
main
  └── dev
       ├── feat/log-parser ── MR ──> dev
       ├── feat/run-end-pairing ── MR ──> dev
       └── feat/result-view ── MR ──> dev

배포 시점: dev ── MR ──> main ── tag vX.Y.Z
```

## 작업 시작 절차

작업을 시작하기 전에 원격 상태를 갱신하고 최신 `dev`에서 기능 브랜치를 만듭니다.

```bash
git fetch origin
git switch dev
git pull --ff-only origin dev
git switch -c feat/<ISSUE-KEY>-<topic>
```

브랜치 설명부는 영문 소문자와 하이픈을 사용합니다. 새 작업은 Jira Task·Bug를 먼저 확보하고 `feat/<ISSUE-KEY>-<topic>` 형식을 사용하며, 이슈 키는 Jira의 대문자 원형을 보존합니다. 세부 기준은 [Jira 컨벤션](JIRA_CONVENTION.md)을 따르고, 에이전트에게 맡길 때는 [에이전트 스킬 사용 가이드](AGENT_SKILL_GUIDE.md)를 봅니다. 키가 없는 아래 예시처럼 이미 만든 브랜치·커밋 이름은 고치지 않습니다.

```text
feat/log-parser
feat/run-end-pairing
feat/analysis-api
feat/result-timeline
feat/update-readme
feat/S15P31B107-123-run-end-pairing
```

위 이슈 번호는 형식 예시입니다. 실제 Jira 이슈 생성 결과를 사용합니다. Jira 컨벤션 도입 전 브랜치는 기존 이름을 유지하고 해당 작업 이슈와 커밋·MR로 연결합니다.

하나의 브랜치에는 하나의 목적만 담습니다. 서로 독립적인 변경은 별도 브랜치로 분리합니다.

## 개발 및 커밋 원칙

- 작업 범위와 관계없는 파일은 수정하거나 커밋하지 않습니다.
- 실제 설비 로그, API 키, 비밀번호 등 민감 정보는 커밋하지 않습니다.
- 기능 변경 시 테스트와 관련 문서를 함께 갱신합니다.
- 공통 데이터 형식이나 인터페이스를 변경하면 연동 모듈과 `docs/PROJECT_SPEC.md`도 확인합니다.
- 커밋은 검토 가능한 크기로 나누고 변경 목적이 드러나는 메시지를 사용합니다.

권장 커밋 메시지 예시는 다음과 같습니다.

```text
feat: add sequence log parser
fix: handle missing End events
test: add run-end pairing cases
docs: document parser contract
refactor: separate event normalization
```

## Merge Request 절차

기능 개발이 끝나면 브랜치를 원격에 올리고 `dev`를 대상으로 Merge Request를 생성합니다.

```bash
git push -u origin feat/<topic>
```

Merge Request 설정은 다음 기준을 따릅니다.

| 항목 | 값 |
| --- | --- |
| Source branch | `feat/<topic>` |
| Target branch | `dev` |
| 제목 | 변경 목적을 한 문장으로 작성 |
| 설명 | 변경 내용, 검증 방법, 영향 범위 작성 |

Jira에 연결된 작업은 커밋과 MR 제목에 실제 이슈 키를 포함하고 MR 본문에 주 작업 이슈 링크를 남깁니다. 예: `[S15P31B107-123] End 누락 실행의 페어링 상태 판정`. 참고용으로 연결한 다른 이슈는 주 작업 이슈와 구분합니다.

웹에서 Merge Request를 만들면 본문에 [기본 템플릿](../.gitlab/merge_request_templates/Default.md)(주 작업 이슈·변경 내용·검증 방법·영향 범위·아래 체크리스트)이 채워집니다. 체크리스트를 바꿀 때는 템플릿도 함께 고칩니다.

Merge Request를 올리기 전에 확인합니다.

- [ ] 최신 `dev` 변경을 반영했는가
- [ ] 테스트 또는 필요한 검증을 통과했는가
- [ ] 디버그 파일과 민감 정보가 포함되지 않았는가
- [ ] 관련 문서와 데이터 계약을 갱신했는가
- [ ] Source가 `feat/*`, Target이 `dev`인가
- [ ] `Delete source branch` 옵션을 활성화했는가
- [ ] 리뷰 받을 준비가 끝났는가 (Draft MR은 쓰지 않음 — CI는 MR을 열면 돎)

**Merge Request는 리뷰 받을 준비가 끝났을 때 엽니다.** CI는 MR을 열어야 돕니다. `feat/*` 브랜치에 push만 해서는 돌지 않으므로 MR 전에는 로컬에서 테스트합니다([CI 파이프라인](CI_PIPELINE.md)). Draft MR은 쓰지 않습니다. 리뷰 반영 후 Merge Request로 `dev`에 병합합니다.

## 병합 후 기능 브랜치 삭제

`feat/*` 브랜치는 `dev` 병합 완료를 확인한 직후 원격과 로컬에서 모두 삭제합니다. 이미 병합된 기능 브랜치를 장기간 유지하거나 재사용하지 않습니다.

Merge Request를 생성할 때 GitLab의 `Delete source branch` 옵션을 활성화해 원격 브랜치가 병합과 함께 자동 삭제되도록 합니다. 자동 삭제되지 않았다면 다음 명령으로 정리합니다.

```bash
git push origin --delete feat/<topic>
git switch dev
git pull --ff-only origin dev
git branch -d feat/<topic>
git fetch --prune origin
```

- Merge Request의 상태가 `Merged`인지 확인하기 전에는 브랜치를 삭제하지 않습니다.
- 로컬 브랜치는 `git branch -d`로만 삭제합니다. 병합되지 않은 커밋이 있다는 경고가 나오면 강제 삭제하지 말고 병합 상태를 다시 확인합니다.
- 원격 브랜치가 GitLab에서 자동 삭제되었다면 `git push origin --delete`는 생략합니다.
- 삭제한 기능 브랜치 이름을 새 작업에 재사용하지 않고, 새 `feat/<topic>` 브랜치를 최신 `dev`에서 다시 생성합니다.

## 배포 절차

배포 범위가 확정되고 `dev`의 통합 검증이 끝났을 때만 `dev`에서 `main`으로 Merge Request를 생성합니다.

```text
Source branch: dev
Target branch: main
```

`main` 병합 후 배포 버전에 맞춰 태그를 생성합니다.

```bash
git switch main
git pull --ff-only origin main
git tag -a vX.Y.Z -m "Release vX.Y.Z"
git push origin vX.Y.Z
```

배포 여부와 버전 번호는 팀 합의 후 결정합니다. 일상적인 기능 개발을 이유로 `dev`를 `main`에 병합하지 않습니다.

## 긴급 수정

배포된 `main`에 즉시 수정이 필요한 경우에만 `hotfix/<topic>`을 `main`에서 분기합니다. 수정 사항은 `main`에 반영한 뒤 `dev`에도 반드시 다시 반영해 두 브랜치의 변경이 어긋나지 않게 합니다.

## Codex 작업 규칙

Codex는 저장소에서 변경 작업을 시작할 때 다음 순서를 지킵니다.

1. `AGENTS.md`와 `docs/PROJECT_SPEC.md`, 이 문서를 읽습니다.
2. 현재 브랜치와 작업 트리 상태를 확인합니다.
3. 사용자의 별도 지시가 없다면 최신 `origin/dev`를 기준으로 `feat/<topic>` 브랜치를 만듭니다.
4. `main`이나 `dev`에서 직접 기능을 구현하거나 커밋하지 않습니다.
5. 사용자에게 커밋·푸시·Merge Request 권한이 확인된 범위에서만 외부 변경을 수행합니다.
6. Merge Request의 기본 Target은 `dev`로 설정합니다.
7. `dev → main` Merge Request는 사용자가 배포를 명시적으로 요청한 경우에만 생성합니다.
8. `feat/*`가 `dev`에 병합되면 병합 완료를 확인하고 해당 원격·로컬 브랜치를 삭제합니다.
9. 기존 미추적 파일과 다른 작업자의 변경을 임의로 포함하거나 삭제하지 않습니다.

사용자가 특정 브랜치나 흐름을 명시하면 그 지시가 이 문서보다 우선합니다.
