---
name: sherlog-jira-gitlab
description: SHERLOG(Jira 프로젝트 S15P31B107) 저장소에서 Jira 이슈와 GitLab 브랜치·커밋·MR을 팀 컨벤션대로 처리하는 절차. 작업 착수, Jira 이슈 생성·수정·상태 확인·누락 점검, 브랜치 생성, 커밋, MR 생성, 병합 확인, 브랜치 정리를 할 때 먼저 읽는다. "이슈 만들어줘", "이 작업 시작하자", "-110 시작하자", "커밋해줘", "MR 올려줘", "머지됐어", "브랜치 정리해줘", "지라 확인해줘", "스프린트 점검", "월요일 계획 이슈 만들어줘"처럼 말하거나, Jira·GitLab을 직접 언급하지 않아도 저장소 변경을 시작하거나 마무리하는 요청이면 사용한다. 코드 내용 리뷰에는 쓰지 않는다.
---

# SHERLOG Jira·GitLab 작업 절차 (Claude Code)

본문은 Codex와 같이 쓰도록 `.agents/skills/sherlog-jira-gitlab/SKILL.md` 한 곳에 있다. **그 파일을 읽고 그대로 따른다.** 스킬을 고칠 때도 그 파일만 고친다.

Claude Code 메모:
- Jira는 Atlassian MCP 도구로 다룬다. Cloud ID는 `docs/JIRA_AUTOMATION.md`에 있다.
- claude.ai 커넥터에서는 이슈 생성·조회·상태 전환은 되지만 필드 수정(`editJiraIssue`)이 `403 The app is not installed on this instance`로 실패할 때가 있다(되는 때도 있음). 한 번만 다시 시도하고, 같으면 바꿀 필드와 값을 정리해 사용자에게 Jira 화면 수정을 안내한다(`docs/AGENT_SKILL_GUIDE.md` 7절).
