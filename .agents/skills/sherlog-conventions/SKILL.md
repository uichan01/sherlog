---
name: sherlog-conventions
description: SHERLOG 리포에서 Jira 이슈 생성·수정·상태 전환, 작업 브랜치 생성, 커밋, MR 생성·병합 후 정리를 할 때 사용한다. "-99 시작하자", "이슈 만들어 줘", "MR 올려 줘", "브랜치 정리해 줘" 같은 요청. 코드 내용 리뷰에는 쓰지 않는다.
---

# SHERLOG 작업 컨벤션

규칙은 이 파일에 복사하지 않는다. 아래 문서가 원본이며, 매번 읽고 따른다. 문서와 이 파일이 다르면 문서가 맞다.

## 1. 먼저 읽기

1. `AGENTS.md`
2. `docs/JIRA_CONVENTION.md` — 제목·파트·필드·상태·커밋/MR 형식 (5·6·7·9장)
3. `docs/BRANCH_STRATEGY.md` — 브랜치·MR·병합 후 삭제
4. `docs/templates/JIRA_ISSUE_DESCRIPTION.md` — 이슈 설명
5. `docs/JIRA_AUTOMATION.md` — Cloud ID·상태 ID·필드 ID·활성 스프린트, J-01~J-08 동작

BE 작업이면 `docs/BE_IMPLEMENTATION_STATUS.md`도 읽는다 (AGENTS.md 규칙).

## 2. Jira 이슈

- 만들기 전에 비슷한 이슈를 JQL로 조회한다. 있으면 새로 만들지 말고 갱신을 제안한다.
- 필드는 컨벤션 5장 표를 채운다. 담당자는 이름이 아니라 조회한 계정 ID로, 필드·상태·스프린트 ID는 `JIRA_AUTOMATION.md` 값과 실제 조회 결과를 대조해 쓴다.
- "진행 중" 전환 전에 5장 준비 조건을 확인한다. 빠지면 J-04가 `needs-planning`을 단다.
- 생성·수정 후 다시 조회해서 반영됐는지 확인하고 키·링크를 보고한다.

## 3. 브랜치

- `git fetch origin` 후 최신 `origin/dev`에서 `feat/<ISSUE-KEY>-<topic>`을 만든다. 키는 대문자 그대로, topic은 영문 소문자·하이픈.
- 시작 전에 현재 브랜치와 작업 트리를 확인한다. 남의 변경·미추적 파일은 건드리지 않는다.

## 4. 커밋 · MR

- 커밋: `<type>: <영문 요약> (<ISSUE-KEY>)` — 예시는 컨벤션 7장.
- MR: 제목 `[<ISSUE-KEY>] <한 문장>`, Source `feat/*`, Target `dev`, `Delete source branch` 켜기. 본문은 Jira 링크·변경 내용·검증 결과·영향 범위.
- MR 제목의 첫 대괄호 키가 J-05~J-07의 주 작업 이슈가 된다. 참고 이슈는 본문에서 구분한다.
- push 옵션으로 Draft MR을 만들 수 있다: `git push -o merge_request.create -o merge_request.target=dev -o merge_request.draft -o merge_request.remove_source_branch -o "merge_request.title=[KEY] ..."`. description 옵션은 줄바꿈이 안 되므로 본문은 웹 화면에서 붙여 넣는다.
- push·MR 생성은 사용자가 요청했을 때만 한다.

## 5. 병합 후

- MR이 `Merged`인지 확인한 뒤 Jira가 자동 완료됐는지 조회한다 (J-06). 안 됐으면 이유(누락 필드 등)를 보고하고 임의로 완료하지 않는다.
- 원격 브랜치 삭제 여부 확인 → `git switch dev` → `git pull --ff-only origin dev` → `git branch -d <branch>` → `git fetch --prune origin`. `-D`로 강제 삭제하지 않는다.

## 하지 말 것

- 계정 ID·이슈 키·스프린트 ID를 추측해서 넣기
- `dev`·`main`에 직접 커밋, `dev → main` MR (사용자가 배포를 요청한 경우만)
- Epic·Story 자동 완료
- 실제 설비 로그·API 키를 커밋·Jira 본문·댓글에 넣기
