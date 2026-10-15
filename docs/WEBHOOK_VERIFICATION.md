# GitLab–Jira Webhook 검증 기록

- 검증일: 2026-10-15
- 범위: S15P31B107 프로젝트의 J-05·J-06·J-07
- 검증 작업: https://ssafy.atlassian.net/browse/S15P31B107-10
- 검증 Epic: https://ssafy.atlassian.net/browse/S15P31B107-9

## 검증 절차

1. 이 문서만 포함한 feat/S15P31B107-10-webhook-verification 브랜치에서 dev 대상 MR을 생성한다.
2. J-05 생성 안내 댓글을 확인한다.
3. MR을 병합 없이 종료하고 J-07 댓글과 Jira 상태 유지를 확인한다.
4. 후속 MR에서 J-06의 필수 조건 누락·열린 MR 차단을 확인한다.
5. 준비 조건과 ready-for-done을 만족한 작업을 dev에 병합하고 GitLab API 확인 후 Jira 완료를 확인한다.
6. 같은 사건을 다시 전송해 안내 댓글 중복과 불필요한 상태 전환이 없는지 확인한다.

## 기록 기준

HTTP 200 수신만으로 성공을 판단하지 않는다. GitLab 전송 결과, Jira 감사 로그의 조건 통과, 실제 댓글과 상태를 함께 확인한다. 결과와 실제 MR 번호는 검증 후 갱신한다.

토큰·Webhook Secret·실제 설비 로그는 이 문서에 저장하지 않는다. 이 검증은 제품 코드나 기존 문서 MR !4를 병합하지 않는다.

## 1차 실제 결과

- MR !5 생성 시 J-05 댓글 263907 확인. 따옴표가 있는 제목도 정상 전달.
- MR !5 미병합 종료 시 J-07 댓글 263908 확인. Task는 진행 중 유지.
- MR !5 재개·병합 시 J-06 댓글 263909 확인. ready-for-done이 없으므로 완료하지 않음.
- 다음 검증: 준비 조건 충족 시 GitLab API 재조회와 열린 관련 MR 차단, 마지막 MR 병합 후 자동 완료.
