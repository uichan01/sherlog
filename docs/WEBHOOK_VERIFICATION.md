# GitLab–Jira Webhook 생명주기 검증 기록

- 검증일: 2026-10-15
- 범위: S15P31B107 프로젝트의 J-05·J-06·J-07
- 검증 작업: https://ssafy.atlassian.net/browse/S15P31B107-10
- 검증 Epic: https://ssafy.atlassian.net/browse/S15P31B107-9

## 수행한 검증

1. 이 문서만 포함한 feat/S15P31B107-10-webhook-verification 브랜치에서 dev 대상 MR을 생성한다.
2. J-05 생성 안내 댓글을 확인한다.
3. MR을 병합 없이 종료하고 J-07 댓글과 Jira 상태 유지를 확인한다.
4. MR !5를 재개·병합해 J-06의 준비 레이블 누락 차단을 확인한다. 후속 MR !6 병합 시 !7을 열어 둬 열린 MR 차단을 확인한다.
5. 준비 조건과 ready-for-done을 만족한 작업을 dev에 병합하고 GitLab API 확인 후 Jira 완료를 확인한다.
6. 같은 사건을 다시 전송해 안내 댓글 중복과 불필요한 상태 전환이 없는지 확인한다.

## 기록 기준

HTTP 200 수신만으로 성공을 판단하지 않는다. GitLab 전송 결과, Jira 감사 로그의 조건 통과, 실제 댓글과 상태를 함께 확인한다. 적용 설정·인증값 생성 방법과 운영 한계는 [자동화 적용 기록](JIRA_AUTOMATION.md)을 참조한다.

토큰·Webhook Secret·실제 설비 로그는 이 문서에 저장하지 않는다. 이 검증은 제품 코드나 기존 문서 MR !4를 병합하지 않는다.

## 실제 결과

- MR !5 생성 시 J-05 댓글 263907 확인. 따옴표가 있는 제목도 정상 전달.
- MR !5 미병합 종료 시 J-07 댓글 263908 확인. Task는 진행 중 유지.
- MR !5 재개·병합 시 J-06 댓글 263909 확인. ready-for-done이 없으므로 완료하지 않음.
- [MR !6](https://lab.ssafy.com/s15-final/S15P31B107/-/merge_requests/6) 병합 시 필수 필드·ready-for-done 충족 및 현재 MR 병합 API 조회 통과. 두 번째 조회의 인증 오류 때도 상태 유지.
- 원본 토큰을 두 번째 헤더에 재입력한 뒤 !6 병합 사건을 재전송. API 인증 정상, 열린 [MR !7](https://lab.ssafy.com/s15-final/S15P31B107/-/merge_requests/7) 때문에 `200|1` 조건에서 차단. 감사 ID `4f5ed8c3-0ab1-461d-8ea2-3c5f1a630aae`.
- MR !7 최종 병합 후 열린 MR 조회가 `200|0`으로 통과. 2026-10-15 17:48:30 KST에 Automation for Jira가 Task를 진행 중→완료로 전환. 감사 ID `6660d746-0b30-42bb-84be-673406c1eb5f`.
- !6 병합 사건 재전송 후 추가 댓글 없음. 현재 Jira 옵션은 규칙별 이슈당 한 번이며 MR별 댓글 누적은 하지 않음.
- MR !5·!6·!7은 Merged 확인 직후 원격·로컬 기능 브랜치를 정리함. dev의 최종 테스트 병합 커밋은 `eafabcc`.
