# Jira 자동화 적용 기록

> 최초 적용: 2026-10-15 · 수정·재검증: 2026-10-26 · 프로젝트: `S15P31B107`
> J-01~J-08 활성화. J-05~J-07은 GitLab 프로젝트 Webhook으로 연결하고 실제 MR 및 조건부 자동 완료를 검증했습니다.

관련 문서: [Jira 컨벤션](JIRA_CONVENTION.md) · [이슈 설명 템플릿](templates/JIRA_ISSUE_DESCRIPTION.md) · [실제 검증 기록](WEBHOOK_VERIFICATION.md)

## 현재 설정

| 항목 | 확인 결과 |
| --- | --- |
| Jira 프로젝트 / 보드 | `S15P31B107` / `16680` |
| 프로젝트 ID / Cloud ID | `23899` / `15a21def-11f5-4358-ab48-074194685963` |
| 상태와 ID | 해야 할 일 `10000` → 진행 중 `3` → 완료 `10001` |
| JQL 유형 | `Task`, `Story`, `Bug`, `Epic`. 한글 표시명을 조건값으로 사용하지 않음 |
| 유형 ID | Task `10002`, Bug `10004`, Story `10001`, Epic `10000`, Sub-task `10003` |
| 사용자 정의 필드 | Sprint `customfield_10020`, Story Points `customfield_10031`, Epic Link `customfield_10014` |
| 활성 스프린트 (2026-10-26 확인) | `4주차`, ID `59160`, 2026-10-26 ~ 2026-11-02 |
| GitLab 프로젝트 | `1458002`, `s15-final/S15P31B107` |
| 권한 | Jira 프로젝트 관리·이슈 편집·전환·댓글 허용. Jira 전체 관리 `ADMINISTER=false` |

로그인된 웹 UI에서 설정했습니다. Atlassian 커넥터 OAuth와는 별개입니다. 사이트의 GitLab 앱은 저장소에 연결되지 않았지만 프로젝트 Webhook 자동화는 동작합니다. 이 방식은 Jira 개발 패널의 커밋·브랜치 동기화를 제공하지 않습니다.

## 활성 규칙

범위는 이 프로젝트 하나이며 실행자는 `Automation for Jira`입니다. 다른 자동화가 만든 변경으로 재실행하는 옵션은 끕니다.

| ID | Jira 규칙 UUID | 동작과 실제 검증 |
| --- | --- | --- |
| J-01 | `01a13e69-c82e-7990-9b8d-cc0e3f93a82c` | 제목과 FE·BE·AI·DATA 레이블 동기화, 잘못된 제목에 `needs-fix`와 안내. 수정 시 오류 표시·이전 파트 제거 및 일반 레이블 보존 확인 |
| J-02 | `01a13e6c-b314-7b3d-a6a1-729be56e8105` | Task·Bug의 빈 설명에만 템플릿 삽입. 실제 본문 확인 |
| J-03 | `01a13e6f-2df0-7cde-bc6b-0a97c286eef0` | 스프린트 변경 후 재조회, 빈 기한에 종료일 입력. 실제 기한 `2026-10-19` 확인 |
| J-04 | `01a13e71-f1f1-7214-8769-cda580dca1c0` | 진행 중 전환 시 필수 필드·포인트 검사. 누락 안내·`needs-planning` 부여, 상태 유지 확인 |
| J-05 | `01a13e7c-2b19-7105-be1c-fdabe74028e2` | MR `open/opened` 수신, 주 작업 이슈에 링크·리뷰 안내. 실제 MR !5 댓글 확인 |
| J-06 | `01a13e7e-25d7-703c-ae50-3ca549a408fe` | MR `merge/merged` 수신, 준비 조건과 GitLab API 재조회 후 조건부 완료. 차단·완료 모두 확인 |
| J-07 | `01a13e7c-c3b1-75f2-bf50-b31fd206ac18` | MR `close/closed` 수신, 미병합 종료 안내·상태 유지. 실제 MR !5 종료 확인 |
| J-08 | `01a13e77-5fe6-7e29-9141-bff9f4dc5fbd` | 사용자가 이슈 자동화 메뉴에서 실행하면 누락·차단 작업 최대 100건 보고. 재실행 시 최신 보고서 확인 |

[자동화 관리 화면](https://ssafy.atlassian.net/jira/software/c/projects/S15P31B107/settings/automate)에서 규칙·감사 로그를 확인합니다. J-08은 예약 실행이 아닙니다.

## Webhook 연결과 검증 조건

| GitLab Webhook ID | 수신 규칙 |
| --- | --- |
| `840245` | J-05 |
| `840246` | J-06 |
| `840247` | J-07 |

- 저장소 **Settings → Webhooks**에 세 개를 등록했습니다. MR events만 선택하고 SSL 검증을 유지합니다.
- 각 규칙의 수신 URL과 별도 Secret을 사용합니다. 인증은 사용자 지정 헤더 `X-Automation-Webhook-Token`으로 전달합니다. GitLab의 Secret token 입력란이 보내는 `X-Gitlab-Token`과 구분합니다.
- 본문은 사건 종류, 프로젝트 ID·경로, MR 번호·제목·URL·Source/Target 프로젝트 ID·브랜치·action·state로 제한합니다. 코드·사용자 프로필·설비 로그는 전달하지 않습니다.
- 조직·사이트 관리자나 공용 그룹 전체 연결 없이 프로젝트 범위로 구성했습니다.
- 수신 JQL은 프로젝트를 고정하고 MR 제목의 첫 대괄호에서 주 작업 키를 추출합니다. 직후 첫 Smart values 조건으로 `{{issue.key}}`를 정규식 `^S15P31B107-[1-9][0-9]*$`와 정확히 비교합니다. 이슈가 없으면 이 단계에서 정상 종료합니다. 그 다음 JQL에서 미완료 Task·Bug를 검사합니다. 이 순서는 세 MR 규칙 모두 동일하며, 이슈 없는 컨텍스트에서 JQL을 먼저 실행하지 않습니다.
- 프로젝트 ID `1458002`, 경로 `s15-final/S15P31B107`, Source·Target 프로젝트 ID 모두 `1458002`, 저장소 MR URL, `feat/* → dev`를 검사합니다. 다른 프로젝트·fork 사건을 처리하지 않습니다.
- 각 규칙은 위 표의 action/state 조합만 처리합니다. `update`·`reopen` 사건은 별도 처리하지 않습니다. 완료 이슈를 되돌리지 않습니다.

## J-06 완료 절차

1. 리뷰어가 병합 전에 완료 조건·검증·산출물을 확인하고 MR을 `dev`에 병합합니다. 2026-10-26부터 별도 `ready-for-done` 레이블은 요구하지 않습니다. 푸시·MR 생성만으로는 완료하지 않습니다.
2. 담당자·상위 Epic·설명·Story Points 1/2/3/5·Sprint·기한이 모두 있어야 합니다.
3. GET `/api/v4/projects/1458002/merge_requests/<iid>`로 실제 MR을 조회합니다. HTTP 200, 프로젝트·번호·주 작업 키·`feat/* → dev`·`merged`·병합 시각을 확인합니다.
4. GET `/api/v4/projects/1458002/merge_requests?state=opened&scope=all&search=<issue.key>&in=title&per_page=1`로 열린 관련 MR을 조회합니다. HTTP 200이고 결과 수가 0이어야 합니다.
5. 모두 통과하면 완료로 전환합니다. 조회 실패·조건 누락·열린 MR 존재 시 상태를 유지합니다.

두 요청 모두 응답 대기와 숨김 `PRIVATE-TOKEN` 헤더를 사용합니다. 개발 패널에 의존하는 `development[pullrequests].open` 조건은 제거했습니다.

제목 검색은 부분 일치이므로 `S15P31B107-10` 검색에 `S15P31B107-100`도 걸려 보수적으로 차단될 수 있습니다. 조회와 전환 사이 새 MR 생성까지 원자적으로 잠그지는 않습니다. CI·리뷰 승인과 완료 조건의 실제 충족은 이 규칙의 API 검사에 포함하지 않으므로 리뷰어가 병합 전에 확인합니다.

## 2026-10-26 수정 및 재검증

작업: [S15P31B107-57](https://ssafy.atlassian.net/browse/S15P31B107-57). J-05~J-07을 저장 후 새로 고쳐 첫 이슈 키 검사와 활성 상태를 확인했습니다. J-06의 계획 JQL에서 `labels = "ready-for-done"`만 제거하고 안내 댓글을 수정했습니다. 기존 저장소·주 이슈·브랜치·사건·필수 계획 필드·실제 병합·열린 MR 없음 검사는 유지했습니다.

14:26의 세 오류는 MR 제목에 Jira 주 이슈 키가 없는 MR !35의 `reopen/opened` 사건이 이슈 컨텍스트 없는 JQL까지 진행한 결과였습니다. MR !37은 이 오류와 별개로 14:47 병합 이벤트를 정상 수신했지만 당시 필수 레이블 누락으로 완료하지 않았습니다.

| 재검증 | 실제 결과 / 감사 ID |
| --- | --- |
| J-05, 기존 오류 요청 `14675142` 재전달 | 성공, 첫 Smart values 조건에서 종료. `9cb9bb0a-925a-4858-8f75-4dd5a0d480f6` |
| J-06, 기존 오류 요청 `14675141` 재전달 | 성공. `bea55837-f523-4c12-9ce1-2d01955278c5` |
| J-07, 기존 오류 요청 `14675143` 재전달 | 성공. `701c5931-2b23-45b9-a53d-6feb1616d097` |
| MR !37 실제 병합 요청 `14675630` 재전달 | `ready-for-done` 없이 -53 완료. `11acc476-a4a6-41bb-9cde-a768dd8ac190` |
| 완료 근거 | GitLab API `200\|1458002\|merged\|37`, 열린 MR `200\|0` 확인. 상태 이력 `13819912`: 15:16:39 KST, Automation for Jira가 진행 중→완료 및 해결 값 Done 설정 |

MR !37의 병합 커밋은 `819db04ba3bc1f85f9e74e06d750e1a460e0b348`입니다. MR 파이프라인 #241941과 dev 파이프라인 #242120 통과를 확인하고 -53의 완료 체크와 산출물 링크를 갱신했습니다. 웹후크 Secret·숨김 API 토큰·권한·알림 설정은 수정하지 않았습니다. J-05/J-07의 유효한 생성·종료 경로는 기존 설정을 유지했고 아래 최초 검증 기록을 참고합니다. 이번에는 빈 이슈 경로와 레이블 없는 완료 경로를 실제 재전달로 검증했습니다.

## 최초 실제 검증 결과 (2026-10-15 당시 설정)

검증 Epic은 [S15P31B107-9](https://ssafy.atlassian.net/browse/S15P31B107-9), Task는 [S15P31B107-10](https://ssafy.atlassian.net/browse/S15P31B107-10)입니다. MR !5·!6·!7은 `docs/WEBHOOK_VERIFICATION.md`만 변경했습니다.

| 검증 | 실제 결과 |
| --- | --- |
| MR !5 생성 | J-05 댓글 `263907`. 따옴표가 있는 제목도 정상 전달 |
| MR !5 미병합 종료 | J-07 댓글 `263908`, 진행 중 유지 |
| MR !5 재개·dev 병합 | J-06 댓글 `263909`. `ready-for-done` 누락으로 진행 중 유지 |
| MR !6 병합, !7 열림 | 현재 MR 병합 조회 통과. 두 번째 요청 인증 오류 시 완료하지 않음 |
| 원본 토큰 재입력 후 !6 사건 재전송 | 두 조회 정상, 열린 MR 조건 `200\|1`로 차단. 진행 중 유지. 감사 ID `4f5ed8c3-0ab1-461d-8ea2-3c5f1a630aae` |
| MR !7 최종 병합 | 17:48:30 KST, `Automation for Jira`가 진행 중→완료 전환. 감사 ID `6660d746-0b30-42bb-84be-673406c1eb5f` |
| 댓글 중복 | !6 재전송 후 추가 댓글 없음. 현재 안내는 규칙별 이슈당 한 번이며 MR마다 별도 누적하지 않음 |
| 브랜치 정리 | !5·!6·!7 Merged 확인 직후 원격·로컬 기능 브랜치 삭제 |

HTTP 200과 감사 로그 상위 성공만으로 판단하지 않고 조건 값·댓글·상태 변경 이력의 실행자를 확인했습니다. 테스트 중 두 번째 요청에 Jira 숨김 보호값을 복사해 401이 발생했습니다. 사용자가 같은 원본 GitLab 토큰을 직접 재입력하여 수정했습니다. 저장된 숨김 값은 다른 요청의 원본 토큰으로 재사용하지 않습니다.

기본 규칙도 실제 필드로 검증했습니다. J-03은 `customfield_10020` 종료일을 `Asia/Seoul`로 변환하여 `2026-10-18T15:00:00.000Z`를 기한 `2026-10-19`로 저장했습니다. J-08은 댓글 `263881` 이후 재실행 댓글 `263890`에 최신 기한을 포함했습니다.

## 인증값 생성·교체

1. **Jira 수신 Secret:** 각 규칙의 수신 웹후크 → **암호 생성**. 해당 값을 GitLab의 대응 Webhook 사용자 지정 헤더에 저장합니다. 세 규칙을 구분합니다.
2. **GitLab 조회 토큰:** 저장소 **Settings → Access tokens → Add new token**에서 사용자가 생성합니다. 이름 `jira-mr-read`, 역할 Reporter, 범위 `read_api`, 프로젝트 일정에 맞는 만료일을 지정합니다.
3. 사용자가 원본 토큰을 J-06의 **두 웹 요청 각각** 숨김 `PRIVATE-TOKEN` 값에 직접 입력하고 저장합니다. 채팅·문서·Git·댓글에 기록하지 않습니다.
4. 만료·폐기·교체 시 두 헤더를 모두 갱신하고 감사 로그에서 인증 성공을 확인합니다. 401·403 등 실패 시 완료 전환은 중단됩니다.

참고: [GitLab Webhook](https://docs.gitlab.com/user/project/integrations/webhooks/) · [MR API](https://docs.gitlab.com/api/merge_requests/) · [Jira 수신 Webhook](https://support.atlassian.com/cloud-automation/docs/configure-the-incoming-webhook-trigger-in-atlassian-automation/) · [프로젝트 토큰](https://docs.gitlab.com/user/project/settings/project_access_tokens/#create-a-project-access-token)

## 운영 범위

- 파트는 FE·BE·AI·DATA·INFRA입니다([컨벤션 §3](JIRA_CONVENTION.md#3-파트와-담당자)). `INFRA`는 2026-10-28 컨벤션에 추가했고(S15P31B107-111), 같은 날 J-01 규칙의 허용 파트에 Jira 화면에서 추가했습니다(강현지). 테스트 이슈 S15P31B107-112 `[INFRA] …` 생성 시 `INFRA` 레이블 자동 부여, `needs-fix`·안내 댓글 없음을 확인했습니다. J-01 파트 목록을 바꿀 때는 컨벤션 §3 표와 이 줄을 함께 갱신합니다. `needs-fix`는 제목 수정 시 자동 제거하고 `needs-planning`은 준비 조건 보완 후 담당자가 제거합니다.
- MR 댓글은 Jira의 이슈당 한 번 옵션입니다. MR별·이벤트 ID별 중복 저장은 미구현이며 후속 MR 실행 근거는 GitLab·Jira 감사 로그에서 확인합니다.
- 기존 설명·명시한 기한은 보존합니다. Epic·Story 완료, 담당자 재배정, 스프린트 생성·이월과 `dev → main` 배포는 수행하지 않습니다.
- 문서 작업은 `feat/jira-convention`의 [MR !4](https://lab.ssafy.com/s15-final/S15P31B107/-/merge_requests/4)로 검토합니다. Task `S15P31B107-8`은 MR 검토가 남아 진행 중을 유지합니다.
- `docs` Markdown 파일명은 대문자·숫자·언더바, 확장자는 `.md`를 사용합니다.
