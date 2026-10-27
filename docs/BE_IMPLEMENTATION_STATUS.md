# BE 구현 현황과 남은 작업

> 2026-10-28 KST · dev efef441 / MR !76 병합·CI 성공 확인 · -87 기능 브랜치 구현·검증

## 이 작업표의 사용·갱신 규칙

- 모든 BE 코드·테스트·설정·API·저장 구조·관련 문서 작업 전에 이 문서를 먼저 읽는다. 담당 범위·선행 조건·우선순위를 확인한 뒤 착수할 Jira와 최신 dev의 구현을 대조한다.
- 구현 범위·완료/대기 상태·의존성·다음 작업 순서가 바뀌면 같은 커밋 또는 MR에서 기준일과 관련 표·집계를 갱신한다.
- MR 검토 대기·dev 병합 완료·실제 AI 등 외부 연동/검증 대기를 구분한다. 다른 담당자의 확인되지 않은 진행 상태를 임의로 완료 처리하지 않는다.

이 규칙은 저장소 [AGENTS.md](../AGENTS.md)의 필수 개발 지침이며, [백엔드 실행 안내](BACKEND_SETUP.md)에서도 이 문서로 연결한다.

## 집계 기준

프로젝트 S15P31B107의 BE Task/Bug 37개를 조회했다. 설계·인프라·자동화는 기능 구현과 구분하고, labels=be-implementation인 **구현 계획 30개**를 기능 진행률의 분모로 사용한다. 담당은 이어진 23개, 강현지 7개다. [구현 계획 Jira 조회](https://ssafy.atlassian.net/issues/?jql=project%20%3D%20S15P31B107%20AND%20labels%20%3D%20be-implementation%20AND%20issuetype%20in%20%28Task%2C%20Bug%29%20ORDER%20BY%20key)는 시간에 따라 바뀔 수 있으며 아래는 이 날짜의 snapshot이다. 이슈 개수 비율은 코드량·제품 완성도·성능 비율이 아니다.

## 어느 정도 구현했는가

| 담당 | 계획 | 구현·병합 완료 | BE 기반 병합 / 외부 연결 대기 | 구현·검토/병합 대기 | 미착수 |
| --- | --- | --- | --- | --- | --- |
| 이어진 | 23 | 9 | 1 (-70) | 1 (-87, 기능 브랜치) | 12 |
| 강현지 | 7 | 0 | 0 | 0 | 7 |
| BE 합계 | 30 | 9 | 1 | 1 | 19 |

실제 구현·병합 완료는 이어진 **9/23≈39%**, BE 전체 **9/30=30%**다. -70은 BE 기반 병합 후 실제 AI 제공자 검증 대기, -87은 기능 브랜치 구현·검증으로 분리한다. -76은 MR !76의 dev 병합(1bd6597)과 CI 성공을 확인했다. 2026-10-28 Jira에서 -76과 -87은 아직 해야 할 일이며, Jira 완료 수는 -70 포함 9개다. 저장소 병합 근거와 Jira 상태의 차이를 그대로 기록하고 다른 담당자의 확인되지 않은 작업·승인을 완료로 바꾸지 않는다.

HTTP 계약은 dev와 이번 -87에서 **20/40개**다. -87은 새 HTTP API 없이 기존 20개 구현 API의 타입 고정 bridge·기동/종료·연결 상태를 제공한다. -70은 제공자가 없으면 503, 실제 실행기(-84)가 없는 작업은 queued/awaiting_executor다.

## 이어진이 완료한 기능

| Jira | 결과 |
| --- | --- |
| [-25](https://ssafy.atlassian.net/browse/S15P31B107-25) | 로컬 FastAPI·세션/Host/Origin·health·공통 오류·프로세스 실행 기반 |
| [-65](https://ssafy.atlassian.net/browse/S15P31B107-65) | 최신 DATA DTO·unknown_files와 API 계약/예시 일치·회귀 검사 |
| [-66](https://ssafy.atlassian.net/browse/S15P31B107-66) | SQLite 생성/버전·FK/WAL·단일 writer·원자적 트랜잭션·소유 잠금 |
| [-67](https://ssafy.atlassian.net/browse/S15P31B107-67) | 설정 GET/PUT·ETag·원자적 파일 교체·기본 참조/경로 검사 |
| [-68](https://ssafy.atlassian.net/browse/S15P31B107-68) | PM 접근·날짜 경로 추론·날짜/파일 카탈로그·snapshot 커서·worker 취소 |
| [-69](https://ssafy.atlassian.net/browse/S15P31B107-69) | 프로파일 등록·수정·표본 검증·승인·승인 근거 불변 저장 |
| [-71](https://ssafy.atlassian.net/browse/S15P31B107-71) | 작업 접수·가벼운 진행률·취소·파일 상태·비정상 종료 복구, MR !71 병합 |
| [-76](https://ssafy.atlassian.net/browse/S15P31B107-76) | 이벤트 상세·양방향 관계·저장 크기 내 원문 조회, MR !76 dev 병합·CI 성공 |
| [-22](https://ssafy.atlassian.net/browse/S15P31B107-22) | D01~D06·P2 연동·98개 예제·요구사항 MD/Word 기준 확정, dev 0c2dbbc 병합 |

- **-70 병합, 실제 AI 대기:** 사용자 지정 파일→DATA 샘플러→AI 주입 계약→후보 검사→새 draft 저장. 실제 AI 생성기는 사용자 확인 기준 아직 없다. [제안 API](PROFILE_PROPOSALS_API.md).
- **-22 병합 완료:** [결정표](requirements/DOMAIN_DECISIONS.md)와 [정답 예제](requirements/DOMAIN_REVIEW_CASES.json), 요구사항 MD·Word v0.4, [P2 연동 기준](requirements/P2_INTEGRATION_DECISIONS.md). D01~D06은 사용자 수락·위임으로 decided이며 실제 BE 2/AI 엔진 구현은 별도다.
- 기능 집계 밖에서도 **ERD/DDL(-53), API 설계(-54), Jira 자동화/웹후크(-8/-10/-57)**를 완료했다.

## 이어진에게 남은 검토/병합 1개·미착수 12개

| 묶음 | Jira | 남은 결과와 선행 조건 |
| --- | --- | --- |
| 실행/타임라인 | -73 / -74 / -75 | 실행 목록·상세·terminal 요약, 타임라인 필터·양방향 키셋·anchor/ERROR 이동, 미니맵·CSV. BE 2 -72/-18 등이 선행 |
| 앱 연결 | -87 | [Electron–Python bridge](ELECTRON_BACKEND_BRIDGE.md) 기능 브랜치 구현·검증. 비공개 세션·실제 포트/health·20개 고정 API·중복 앱·종료/worker 소유권·실패/재시도. dev 병합 전 |
| 사건·요청형 AI | -78 / -79 / -85 | 사건 조회, AI 요청 접수·상태·취소·provider, 근거/토큰·문장별 인용 검증. BE 2 -77/-80 및 실제 AI 연결 필요 |
| 정상 기준 API | -81 | 정상 기준 미리보기·불변 버전 저장·조회. 계산 엔진 -80 선행 |
| 통합 실행 | -84 | DATA 파일을 한 번 읽고 BE 분석 단계로 연결해 배치 저장. -71 및 BE 2 -72/-77/-80 선행 |
| 이력·보존 | -86 | 분석 이력·보존 정책·참조를 지키는 삭제. -71/-81/-79 등 선행 |
| 앱 배포·목표 PC 검증 | -88 / -89 | Windows 패키지·frozen worker, 목표 PC 분석/메모리/조회/취소 검증 |
| P1 사용자 판단 | -90 | 확인·메모·AI 분류 수정의 append 이력 |

추가로 -70의 실제 AI 제공자 연결 검증이 남는다. 코드가 모두 준비되기 전에도 DATA 모듈 자체는 개발되어 있으며, 남은 -84는 그 모듈과 BE 2 계산을 실제 작업 실행에 연결하는 단계다.

## 강현지의 작업

**책임은 실행 흐름 복원·정상 비교·오류 후보와 수치 근거 계산이다.** 실제 로그 원인을 최종 확정하거나 AI 최종 분류를 대신하지 않는다. Jira상 아래 기능 7개는 모두 해야 할 일이다. 별도로 **러너/저장소 보호 -26, CI/CD -27은 완료**했으며 이 7개 기능 분모에는 포함하지 않았다.

| Jira | 해야 할 일 | 우선·의존 관계 |
| --- | --- | --- |
| [-18](https://ssafy.atlassian.net/browse/S15P31B107-18) | 여러 파일 Timestamp 비교·정렬·시간 역전 | DATA -16 완료, -22 dev 병합 완료로 착수 가능 |
| [-19](https://ssafy.atlassian.net/browse/S15P31B107-19) | Run–End 페어링, 누락·중복·고아 End·경계 상태 | High. -22/-18 선행 |
| [-72](https://ssafy.atlassian.net/browse/S15P31B107-72) | Process–Step–Function 계층·이벤트 귀속·PROC–POST·메타데이터 복원 | -22/-18/-19 선행. 실행 조회·통합 실행의 핵심 입력 |
| [-77](https://ssafy.atlassian.net/browse/S15P31B107-77) | 중단·오류·알람을 사건 후보로 묶고 수치 근거 계산 | -22/-19/-72 선행. AI가 최종 선별할 입력 |
| [-80](https://ssafy.atlassian.net/browse/S15P31B107-80) | 정상 기준 항목 대응·통계·수행 편차 후보 계산 | -22/-72 선행. -81/-84/-85 입력 |
| [-82](https://ssafy.atlassian.net/browse/S15P31B107-82) | 정상 기준 편차·σ 히트맵 비교 API | P1. -81 선행 |
| [-83](https://ssafy.atlassian.net/browse/S15P31B107-83) | 같은 레시피 공정군 Step 평균 수행 시간 비교 API | P1. -80/-73 선행 |

## 다음 진행 순서

1. **-22의 dev 병합을 확인했으며 BE 2는 확정 기준으로 착수한다.** 개별 팀원 승인·제품 엔진 완료와 구분한다. J-06 자동화 설정은 변경하지 않는다.
2. 강현지는 **-18→-19→-72**, 이후 **-77/-80**을 우선한다. P1 -82/-83은 해당 P0 계산·API 뒤에 진행한다.
3. 이어진은 -76 병합 뒤 **-87**(bridge)을 구현·검증했다. 검토·병합 뒤 **-88**(Windows 패키지)을 진행한다. -73/-74/-78/-81은 BE 2 계산을 기다려 연결한다.
4. 양쪽 결과를 -84에 연결하고 이력/AI·Windows 통합/목표 PC 검증을 마친다. 실제 AI 제공자 제공 시 -70도 실호출 검증을 보완한다.

이 문서는 담당자에게 메시지를 보내거나 다른 이슈 상태·일정·담당자를 변경한 기록이 아니다. Jira의 현재 목록과 실제 저장소 변경을 함께 보고 작업 순서를 정리한 결과다.
