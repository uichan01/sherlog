# SHERLOG 에이전트 스킬 사용 가이드

> 작성일: 2026-10-28 · S15P31B107-102
> 대상 스킬: `sherlog-jira-gitlab` — 원본 [`.agents/skills/sherlog-jira-gitlab/SKILL.md`](../.agents/skills/sherlog-jira-gitlab/SKILL.md)
> 관련 문서: [Jira 컨벤션](JIRA_CONVENTION.md) · [브랜치 전략](BRANCH_STRATEGY.md) · [Jira 자동화 적용 기록](JIRA_AUTOMATION.md)

## 1. 이 스킬이 하는 일

Codex나 Claude Code에게 "이 작업 시작하자", "커밋해줘", "MR 올려줘"처럼 말하면, 에이전트가 이 스킬을 읽고 팀 컨벤션대로 처리합니다. 이슈 키, 브랜치명, 커밋 형식, MR 제목·본문을 사람이 매번 문서를 펼쳐 맞추지 않아도 됩니다.

- 스킬은 **요청했을 때만** 동작합니다. 백그라운드에서 혼자 돌지 않습니다.
- 에이전트는 **내 권한으로** Jira·GitLab에 접근합니다. 내가 못 하는 일은 에이전트도 못 합니다.
- 컨벤션은 **앞으로 만드는 이슈·브랜치·커밋·MR**에만 적용합니다. 이전 이름은 고치지 않습니다.

## 2. 연결 수준별로 할 수 있는 일

연결을 하나도 하지 않아도 쓸 수 있습니다. 연결할수록 복사·붙여넣기가 줄어듭니다.

| 할 수 있는 일 | git만 | + GitLab(glab) | + Jira(MCP) |
| --- | :---: | :---: | :---: |
| 브랜치 생성, 커밋 메시지 작성·커밋 | ✅ | ✅ | ✅ |
| MR 생성 | push 옵션 (본문은 화면에 붙여 넣기) | ✅ 본문까지 | ✅ |
| MR 병합 여부 확인, 원격 브랜치 삭제 확인 | ❌ | ✅ | ✅ |
| Jira 이슈 설명·포인트 초안 | 텍스트 | 텍스트 | ✅ 실제 등록 |
| 중복 이슈 검색, 준비 조건(담당자·Epic·포인트·스프린트·기한) 확인 | ❌ | ❌ | ✅ |
| 병합 후 Jira 자동 완료(J-06) 확인 | ❌ | ❌ | ✅ |

권장은 **git + GitLab + Jira 모두 연결**입니다. 준비 조건이 빠지면 MR이 병합돼도 이슈가 자동 완료되지 않습니다.

## 3. 준비물

- [ ] Codex(CLI·앱) 또는 Claude Code — 팀은 둘 다 씁니다
- [ ] 저장소를 최신 `dev`로 받아 두기 (스킬 파일이 저장소에 들어 있음)
- [ ] Jira: ssafy.atlassian.net에 로그인되는 브라우저
- [ ] GitLab: `glab` CLI, lab.ssafy.com 개인 액세스 토큰 (선택, 6절)

## 4. 스킬 위치 — 설치 필요 없음

| 도구 | 읽는 위치 | 내용 |
| --- | --- | --- |
| Codex | `.agents/skills/sherlog-jira-gitlab/SKILL.md` | **본문 원본** |
| Claude Code | `.claude/skills/sherlog-jira-gitlab/SKILL.md` | "원본을 읽어라"는 안내 + Claude Code 메모 |

저장소 안에서 실행하면 두 도구 모두 자동으로 찾습니다. 복사하지 않습니다. 스킬을 고칠 때는 **원본(`.agents/`) 하나만** 고칩니다.

확인 방법:
- Codex: `/skills` 목록에 `sherlog-jira-gitlab`이 보이면 됩니다. 직접 부르려면 `$sherlog-jira-gitlab`.
- Claude Code: "이 작업 시작하자"라고 했을 때 스킬을 읽는다는 표시가 나오면 됩니다. 직접 부르려면 `/sherlog-jira-gitlab`.

## 5. Jira 연결 (Atlassian MCP)

Atlassian 공식 원격 MCP 서버를 씁니다. 브라우저 로그인(OAuth)이라 **토큰을 발급하지 않습니다.**

```bash
# Codex CLI
codex mcp add atlassian --url https://mcp.atlassian.com/v1/mcp/authv2

# Claude Code (claude.ai 계정의 Atlassian 커넥터를 이미 쓰고 있으면 생략 가능)
claude mcp add --transport http atlassian https://mcp.atlassian.com/v1/mcp/authv2
```

- 등록 후 다시 시작하면 로그인 창이 뜹니다(Claude Code는 세션에서 `/mcp`). **ssafy.atlassian.net 계정**으로 로그인합니다. Codex 앱은 Plugins/Connectors에서 "Atlassian Rovo"를 설치해도 됩니다.
- 주소가 바뀌었으면 Atlassian MCP 문서를 확인합니다.
- 확인: "S15P31B107에서 나한테 할당된 진행 중 이슈 보여줘" → 목록이 나오면 성공.
- API 토큰 방식은 조직 관리자(SSAFY)가 켜야 해서 우리 팀은 쓰지 않습니다.

## 6. GitLab 연결 (glab, 선택)

없어도 push 옵션으로 MR을 만들 수 있습니다. 있으면 MR 본문까지 한 번에 만들고 병합 상태를 직접 조회합니다.

1. 설치: [GitLab CLI 설치 문서](https://gitlab.com/gitlab-org/cli#installation) (Windows는 winget·scoop). `glab --version`으로 확인.
2. 토큰 발급: https://lab.ssafy.com/-/user_settings/personal_access_tokens
   - 이름 `sherlog-agent-<본인이름>`, 범위 `api`, `write_repository`
   - **만료일은 프로젝트 종료일 이전.** 무기한 금지
   - `api` 범위는 내 권한 전부(병합·브랜치 삭제 포함)를 씁니다. 에이전트가 MR·병합을 할 때 내용을 보고 승인합니다.
3. 로그인 — 토큰을 명령어에 직접 쓰지 않습니다(셸 기록에 남음):
   ```bash
   glab auth login --hostname lab.ssafy.com   # Token 선택 → 붙여 넣기
   glab auth status --hostname lab.ssafy.com  # Logged in 이면 성공
   ```
4. 확인: "dev 대상으로 열린 MR 목록 보여줘"

## 7. 문제 해결

### Jira

| 증상 · 오류 | 뜻 | 할 일 |
| --- | --- | --- |
| 로그인 창이 다시 뜸 · `401` | 로그인 만료 | Claude Code `/mcp`, Codex 재시작 후 다시 로그인 |
| `403 The app is not installed on this instance` | 연결 도구 쪽 문제(주로 **필드 수정**, 될 때도 있음). 내 권한 문제 아님. 생성·조회·상태 전환은 대개 됨 | 한 번만 다시 시도. 같으면 **Jira 화면에서 직접 수정** — 에이전트가 정리해 준 필드·값을 그대로 입력 |
| 그 밖의 `403` | 내 Jira 권한 부족 | 웹에서 직접 수정되는지 확인 → 안 되면 팀장에게 |
| `404` | 이슈 키 오타 또는 볼 권한 없음 | 키 확인 |
| `400` (필드 오류) | 필드 ID·값 형식이 틀림 | 에이전트에게 `JIRA_AUTOMATION.md`의 필드 ID로 다시 조회해 시도하게 함 |
| 접근 거부 (로그인 직후) | SSAFY가 외부 AI 연결을 막았을 수 있음 | 팀장에게 알리고, 그동안은 에이전트 초안을 Jira에 붙여 넣기 |
| 이슈에 `needs-fix` | J-01: 제목 파트가 컨벤션 §3 표에 없음 | 제목 `[파트]` 수정 |
| 이슈에 `needs-planning` | J-04: 진행 중 전환 때 준비 조건 누락 | 담당자·Epic·설명·포인트·스프린트·기한 채우기 |
| 병합했는데 완료 안 됨 | J-06: 준비 조건 누락, 열린 관련 MR, 연동 장애 | "이 이슈 왜 완료 안 됐는지 확인해줘" |

### GitLab

| 증상 | 할 일 |
| --- | --- |
| `glab` `401 Unauthorized` | 토큰 만료·범위 부족 → 새로 발급 후 6절 3번 |
| MR에 **병합 버튼이 없음** | Draft MR입니다(병합 불가). 이제 Draft는 쓰지 않으니 MR 화면에서 **Mark as ready**로 해제 |
| 병합 버튼이 막힘 | 파이프라인 실패(Pipelines must succeed) → 잡 로그 확인 ([CI 파이프라인](CI_PIPELINE.md)) |
| `dev`에 push가 거부됨 | 정상. `dev`·`main`은 MR로만 병합 |
| 에이전트가 명령 전에 승인을 물음 | 정상. 네트워크·쓰기 명령은 내용을 보고 승인 |

### 스킬

| 증상 | 할 일 |
| --- | --- |
| 스킬이 목록에 없음 | 저장소 안에서 실행했는지, `dev`가 최신인지, `SKILL.md` 맨 위 `---` 블록이 깨지지 않았는지 |
| 스킬을 안 쓰는 것 같음 | Codex `$sherlog-jira-gitlab`, Claude Code `/sherlog-jira-gitlab`로 직접 호출 |

## 8. 이렇게 요청하면 됩니다

| 요청 | 에이전트가 하는 일 |
| --- | --- |
| "[BE] End 누락 페어링 판정 작업 시작하자. Epic은 실행 흐름 복원 쪽이야" | 중복 이슈 검색 → 이슈 생성·확인 → 준비 조건 점검 → `feat/<이슈키>-…` 브랜치 |
| "지금까지 변경 커밋해줘" | diff 확인, 로그·키 파일 점검, `<type>: <요약> (<이슈키>)` 커밋 |
| "MR 올려줘" | 열린 MR 중복 확인, `[이슈키] …` 제목·본문, `dev` 대상, 브랜치 자동 삭제 켜기 |
| "MR 머지됐어. 정리해줘" | 병합 확인 → Jira 자동 완료 확인 → 브랜치 삭제 |
| "이번 스프린트 내 이슈 중 빠진 필드 점검해줘" | 누락 필드·차단 작업 목록 (수정은 요청할 때만) |

마지막에 에이전트가 **확인하지 못한 것**을 보고합니다. 있으면 직접 한 번 봐 주세요.

## 9. 꼭 알아 둘 규칙

- **MR은 리뷰 받을 준비가 끝났을 때 엽니다.** CI는 MR을 열어야 돕니다(`feat/*` push만으로는 안 돎). 그 전에는 로컬에서 테스트합니다. Draft MR은 쓰지 않습니다.
- **브랜치는 MR이 `Merged`가 된 뒤에 지웁니다.** MR을 만들 때 `Delete source branch`를 켜 두면 원격은 자동으로 지워지고, 로컬은 `dev`를 받은 뒤 `git branch -d`로 지웁니다.
- 한 클론에서 작업을 하나씩 하면 됩니다. 두 작업을 동시에 해야 할 때만 에이전트가 `git worktree`를 제안합니다(몰라도 됩니다).

## 10. 보안

- 토큰을 저장소, `.env`, Jira 본문·댓글, 메신저에 붙여 넣지 않습니다. `glab`이 사용자 설정 폴더에 저장합니다.
- 토큰이 노출되면 6절 2번 페이지에서 즉시 **Revoke** 후 새로 발급합니다.
- 실제 설비 로그와 API 키는 에이전트에게 요청해도 커밋하지 않습니다.

## 11. 스킬을 고치고 싶을 때

스킬도 Jira 이슈 → `feat/<이슈키>-…` 브랜치 → `dev` 대상 MR로 고칩니다. 원본은 `.agents/skills/sherlog-jira-gitlab/SKILL.md`이고 `.claude/` 쪽은 안내 파일입니다. 규칙의 원문은 `docs/` 문서이므로, 컨벤션 문서를 바꿀 때 스킬에 같은 값이 적혀 있지 않은지 함께 확인합니다.
