# BE 구현 현황과 남은 작업

> 2026-11-02 KST · dev 6e6fb7b 기준 · -90 dev 80d64b9/-163 dev dbd8523 병합·Jira 완료 확인 · -81 MR !153 dev 5e0a070 병합·CI/Jira 완료 확인 · -248 저장 크기 결함 수정·리뷰 준비 · 실제 분석/AI/목표 PC 연동 검증 대기

## 이 작업표의 사용·갱신 규칙

- 모든 BE 코드·테스트·설정·API·저장 구조·관련 문서 작업 전에 이 문서를 먼저 읽는다. 담당 범위·선행 조건·우선순위를 확인한 뒤 착수할 Jira와 최신 dev의 구현을 대조한다.
- 구현 범위·완료/대기 상태·의존성·다음 작업 순서가 바뀌면 같은 커밋 또는 MR에서 기준일과 관련 표·집계를 갱신한다.
- MR 검토 대기·dev 병합 완료·실제 AI 등 외부 연동/검증 대기를 구분한다. 다른 담당자의 확인되지 않은 진행 상태를 임의로 완료 처리하지 않는다.

이 규칙은 저장소 [AGENTS.md](../AGENTS.md)의 필수 개발 지침이며, [백엔드 실행 안내](BACKEND_SETUP.md)에서도 이 문서로 연결한다.

## 집계 기준

-248 검증(2026-11-02): 수정 전 실제 HTTP/SQLite 두 재현 실패를 확인한 뒤 정상 기준·이력·공통 API 103개와 API 계약 검사를 통과했다. 저장 메트릭 UTF-8 예산 수정은 리뷰 준비 상태이며 dev 미병합이다.

기존 BE Task/Bug 37개 조사에서 정한 labels=be-implementation인 **구현 계획 30개**를 기능 진행률의 분모로 유지한다. 설계·인프라·자동화와 이후 EC2 PoC(-99)는 별도다. 담당은 이어진 23개, 강현지 7개다. [구현 계획 Jira 조회](https://ssafy.atlassian.net/issues/?jql=project%20%3D%20S15P31B107%20AND%20labels%20%3D%20be-implementation%20AND%20issuetype%20in%20%28Task%2C%20Bug%29%20ORDER%20BY%20key)는 시간에 따라 바뀔 수 있으며 아래는 기준일의 snapshot이다. 이슈 개수 비율은 코드량·제품 완성도·성능 비율이 아니다.

## 어느 정도 구현했는가

| 담당 | 계획 | 구현·병합 완료 | BE 기반 병합 / 외부 연결 대기 | 구현·검토/병합 대기 | 미착수 |
| --- | --- | --- | --- | --- | --- |
| 이어진 | 23 | 17 | 4 (-70/-79/-85/-88) | 0 | 2 |
| 강현지 | 7 | 5 (-18/-19/-72/-77/-80) | 0 | 0 | 2 |
| BE 합계 | 30 | 22 | 4 | 0 | 4 |

실제 구현·병합 완료는 이어진 **17/23≈74%**, 강현지 **5/7≈71%**, BE 전체 **22/30≈73%**다. -70은 BE 기반 병합 후 실제 AI 제공자 검증 대기다. -87은 dev 6786ef8에 병합된 코드를 확인했다. -88은 MR !90이 dev ec4ccad에 병합됐고 병합 후 CI 246788도 성공했다. Jira는 완료로 전환됐으나 최종 통합 분석·새 Windows/목표 PC 등 제품 검증은 남아 기반 병합/외부 연결 대기로 구분한다. 2026-10-28 사용자 요청으로 MR !76/!86의 실제 dev 병합과 CI 성공을 대조해 Jira -76/-87의 오래된 해야 할 일 표시를 완료로 정리했다. -73은 MR !97의 dev 0a3d62d 병합·CI 247664 성공과 Jira 자동 완료를 확인했다. -74는 MR !98 dev cc8cfbc 병합·CI 247809 성공·Jira 자동 완료를 확인했다. -75는 MR !102 dev 436b20d 병합·CI 248062 성공·Jira 자동 완료를 확인했다. -78은 MR !106 dev b269cf2 병합·CI 248345 성공·Jira 자동 완료를 확인했다. -79는 MR !111 dev 39f7721 병합·CI 249003 성공·Jira 자동 완료를 확인했다. 요청 관리 기반은 병합됐고 실제 AI 연결은 대기다. -85는 MR !112 dev 8d34e23 병합과 Jira 완료를 확인했다. 실제 -77/-80/AI 제공자·tokenizer·reviewer 연결/품질 검증은 남아 기반 병합·외부 연결 대기로 구분한다. -86은 MR !127 dev f1c5723 병합·MR CI #252417 성공·Jira 완료를 확인했다. -90은 dev 80d64b9에 병합됐고 Jira 완료다. -81은 MR !153 dev 5e0a070 병합·Jira 완료이며 MR CI #258150(1,069개 테스트)와 dev CI #258210 성공을 확인했다. -84 실제 분석 연동은 후속이다. -72는 MR !126 dev d3ad7a0 병합과 Jira 완료를 확인했다. 실행 계층·이벤트 귀속 구현은 병합됐고 -84의 실제 저장/통합 실행 연결은 후속이다. -99는 MR !92 dev 병합·CI 성공 근거를 기록했고, 실제 분석 worker 등 남은 검증을 구분해 담당자·완료 판정은 유지했다.

HTTP 계약은 dev에서 -81 정상 기준 4개를 포함해 **39/41개 구현**이며 -79 AI 요청 관리 4개는 dev 병합 완료다. -85는 이 API의 근거·응답 검증을 강화하며 경로 수를 추가하지 않는다. -78 사건 목록·상세는 MR !106 dev 병합 완료다. -75 미니맵 JSON·CSV는 MR !102 dev 436b20d 병합을 확인했다. -87은 기존 20개 구현 API의 타입 고정 bridge·기동/종료·연결 상태를 제공하고 -88은 패키징 방식을 변경한다. 이 두 작업 자체는 HTTP API를 추가하지 않았다. -70은 제공자가 없으면 503, -79도 제공자가 없으면 503이며 실제 실행기(-84)가 없는 작업은 queued/awaiting_executor다.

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
| [-73](https://ssafy.atlassian.net/browse/S15P31B107-73) | [실행 목록·상세·terminal 요약](EXECUTIONS_API.md), D04·관측 품질·조회 예산/캐시. MR !97 dev 병합·CI 성공. 실제 -72/-84 연동 대기 |
| [-74](https://ssafy.atlassian.net/browse/S15P31B107-74) | [타임라인 JSON](TIMELINE_API.md), 필터·양방향 키셋·anchor·ERROR 이동·near_errors·시각 미상. MR !98 dev 병합·CI 성공. 실제 -72/-84 연동 대기 |
| [-75](https://ssafy.atlassian.net/browse/S15P31B107-75) | [미니맵·CSV](TIMELINE_EXPORT_API.md), 관측 품질·제한 캐시·전송 전 행 검사·writer lease·배치/중단 정리. MR !102 dev 병합·CI 성공 |
| [-76](https://ssafy.atlassian.net/browse/S15P31B107-76) | 이벤트 상세·양방향 관계·저장 크기 내 원문 조회, MR !76 dev 병합·CI 성공 |
| [-78](https://ssafy.atlassian.net/browse/S15P31B107-78) | [사건 목록·상세](INCIDENTS_API.md), 검증된 분류/출처·원문 근거·feedback 읽기·coverage/변경 커서. MR !106 dev 병합·CI 성공 |
| [-87](https://ssafy.atlassian.net/browse/S15P31B107-87) | [Electron bridge](ELECTRON_BACKEND_BRIDGE.md), 세션·ready/health·20개 고정 API·종료/worker 소유권·연결 실패/재시도, MR !86 dev 병합 |
| [-22](https://ssafy.atlassian.net/browse/S15P31B107-22) | D01~D06·P2 연동·98개 예제·요구사항 MD/Word 기준 확정, dev 0c2dbbc 병합 |
| [-86](https://ssafy.atlassian.net/browse/S15P31B107-86) | [이력·보존 API](HISTORY_API.md), 목록/삭제·참조 보호·캐시 무효화·보관 정리·Electron 33개 bridge. MR !127 dev f1c5723 병합·MR CI #252417 성공·Jira 완료. 실제 -81/-84 연동은 후속 |

- **-70 병합, 실제 AI 대기:** 사용자 지정 파일→DATA 샘플러→AI 주입 계약→후보 검사→새 draft 저장. 실제 AI 생성기는 사용자 확인 기준 아직 없다. [제안 API](PROFILE_PROPOSALS_API.md).
- **-22 병합 완료:** [결정표](requirements/DOMAIN_DECISIONS.md)와 [정답 예제](requirements/DOMAIN_REVIEW_CASES.json), 요구사항 MD·Word v0.4, [P2 연동 기준](requirements/P2_INTEGRATION_DECISIONS.md). D01~D06은 사용자 수락·위임으로 decided이며 실제 BE 2/AI 엔진 구현은 별도다.
- 기능 집계 밖에서도 **ERD/DDL(-53), API 설계(-54), Jira 자동화/웹후크(-8/-10/-57)**를 완료했다.

## 이어진의 외부 연결 대기·미착수 2개와 후속 작업

| 묶음 | Jira | 남은 결과와 선행 조건 |
| --- | --- | --- |
| AI 요청 관리 | -79 | [요청형 AI API](ANALYSES_API.md) MR !111 dev 병합·Jira 완료. 사건별 접수·이력/상태·취소·중복 방지·timeout/복구·provider 주입 기반. 기본 제공자 없음·실제 AI 호출 검증 대기 |
| 앱 패키징 | -88 | [embeddable Python B방식](WINDOWS_PACKAGING.md) Python 3.14.10·cp314 번들·NSIS·ACL/재설치·DB 오류·Linux 조립 검증. 현재 비관리자 계정의 기본 userData 설치/보존 및 실제 SQLite FULL 롤백/복구 추가 검증. MR !90 dev 병합·CI 성공. -84 실제 분석·새 Windows/목표 PC·OS 공간 소진 등 최종 검증 대기. EC2 PoC는 강현지 -99와 분담 |
| AI 근거·검증 | -85 | [근거 패키징·검증](EVIDENCE_PIPELINE.md) MR !112 dev 8d34e23 병합·Jira 완료. exact prompt/tokenizer 포트·선별 장부·포함 정상 표본·수치/상태 출처·의미 검토 게이트. 합성 검증과 실제 -77/-80/AI 품질 검증을 구분 |
| 정상 기준 API | -81 | [정상 기준 API](BASELINES_API.md) MR !153 dev 5e0a070 병합·CI/Jira 완료. -80 계산 재사용·표본 품질/범위·미리보기·원자적 버전/표본 관계·불변 상세·호환 목록/양방향 커서. 정상 기준 4개 bridge는 생성 계약으로 연결. -84 실제 분석·-196 비교 bridge/-219 FE 연결은 후속 |
| 통합 실행 | -84 | DATA 파일을 한 번 읽고 BE 분석 단계로 연결해 배치 저장. -71 및 BE 2 -72/-77/-80 선행 |
| 목표 PC 검증 | -89 | 목표 PC 실제 분석/메모리/조회/취소 검증. -88 번들·-84 통합 실행기 제공 후 진행 |
| P1 사용자 판단 | -90 | [사용자 판단 API](FEEDBACK_API.md) dev 80d64b9 병합·Jira 완료. terminal 작업의 확인/관련 없음/메모·유효 AI 분류 수정·서버 시각/수정 전후·동시 append·연속 중복 재사용·원본 보존·34개 bridge |

추가로 -70의 실제 AI 제공자 연결 검증이 남는다. 코드가 모두 준비되기 전에도 DATA 모듈 자체는 개발되어 있으며, 남은 -84는 그 모듈과 BE 2 계산을 실제 작업 실행에 연결하는 단계다.

## 배포 결과 보존 후속 -197

-197은 기존 30개 구현 계획 분모 밖의 5주차 후속 작업이다. 스키마 v2·동일 DDL을 배포 보존 기준으로 명시했고, v0/v1/상위 버전의 원본 보존·거부 정책과 -163의 v1 미이전 결정을 유지했다. 새 스키마나 버전 변환은 추가하지 않았다.

시작과 명시적 오프라인 백업의 버전·DDL·FK 검사를 `Database.verify_existing`으로 공유한다. `api.result_snapshot create/verify`는 앱 소유 잠금, 읽기 전용 원본, 커밋 WAL 포함 SQLite backup, 설정 원형 복사와 SHA256/크기 완료 표식을 제공한다. 실패한 새 출력 폴더는 완료 표식이 없어 거부하며 원본·이전 백업을 덮어쓰지 않는다. 복구는 앱을 종료하고 검증된 DB/설정을 같은 절대 경로로 함께 복원하는 절차다.

로컬 검증에서 11개 테이블 전체 행과 9개 API 응답·설정 바이트를 재기동/백업 복구 전후로 대조했다. 전체 백엔드 1,087개·slow CSV 10만 행 1개 통과 후 마지막 보완은 보존 전용 12개로 재검증했다. 관련 85개 테스트·API 계약 검사·Windows 번들 회귀 8개도 통과했다. 이 작업은 dev 미병합·리뷰 준비 상태이며 상세 지원 표와 절차는 [DB 버전과 재설치 보존](DB_PRESERVATION.md)을 따른다. 실제 새 NSIS 설치파일·목표 PC 검증은 -228/-89에서 수행한다. -84는 -180, -193은 -200의 미완료 선행을 기다린다. -248은 MR !156 리뷰 대기다.

## 강현지의 작업

패키징 협업으로 **-99 EC2 Windows 설치파일 빌드 PoC**가 별도 등록되어 있다. 담당자는 강현지이며 2026-10-28부터 설치파일 빌드·배포는 INFRA 파트다(-111, 컨벤션 §3). Python 포함 백엔드 번들(-88)은 제외한 범위다. MR !92에서 EC2 러너의 `package-backend` → `package-windows` 잡으로 설치파일을 만들고 Windows 설치·`test:packaged:backend`를 확인했다([기록](WINDOWS_PACKAGING.md#-99-ec2-설치파일-빌드-2026-10-28--강현지)). 2026-10-28 dev 34f2dd1 병합·CI 247504 성공을 확인했다. Jira에는 병합 근거를 기록하되 실제 분석 worker 등 남은 완료 조건을 충족한 것으로 간주하지 않는다. 기존 기능 계획 30개 집계에는 포함하지 않는다.

**책임은 실행 흐름 복원·정상 비교·오류 후보와 수치 근거 계산이다.** 실제 로그 원인을 최종 확정하거나 AI 최종 분류를 대신하지 않는다. Jira에서 -18/-19는 완료이며 -18 dev 1e9fe1a, -19 MR !96 dev 24f0f68 병합을 확인했다. -72는 MR !126 dev d3ad7a0 병합·Jira 완료를 확인했으며, 나머지 4개 기능의 완료는 확인하지 않았다. BE 2 코드는 `backend/analysis/`에 둔다. 별도로 **러너/저장소 보호 -26, CI/CD -27은 완료**했으며 이 7개 기능 분모에는 포함하지 않았다.

| Jira | 해야 할 일 | 우선·의존 관계 |
| --- | --- | --- |
| [-18](https://ssafy.atlassian.net/browse/S15P31B107-18) | 여러 파일 Timestamp 비교·정렬·시간 역전 | dev 1e9fe1a 병합·Jira 완료. `analysis/ordering.py`: 비교 키·타임라인 키·로그 흐름 구간·역전 진단·음수 시간 null. 역전 진단 저장/표시는 -84/-74 후속 |
| [-19](https://ssafy.atlassian.net/browse/S15P31B107-19) | Run–End 페어링, 누락·중복·고아 End·경계 상태 | MR !96 dev 24f0f68 병합·Jira 완료. `analysis/pairing.py`: 구간 단위 스택 짝 맞춤(겹친 실행 각각 paired)·Subfunction 부모 범위와 부모 End의 boundary_only·공정 재등장 잠정(-43)·range_cut/missing_end·10분 후보·duration. D02 문구·`overlapping-same-function` 예제(99개) 갱신. 흐름을 넘는 부모(공정↔Function)와 boundary_only 승격은 -72, 저장은 -84 |
| [-72](https://ssafy.atlassian.net/browse/S15P31B107-72) | Process–Step–Function 계층·이벤트 귀속·PROC–POST·메타데이터 복원 | MR !126 dev d3ad7a0 병합·Jira 완료 확인. 후속 -149(-159를 -168로 되돌려 DATA 최종 -43과 같음): PROC·POST를 묶지 않음(PROC마다 wafer_run_id, POST는 NULL·미연결 수 제외). `analysis/hierarchy.py` `build_hierarchy(segments)`: execution 행(process→step, function→subfunction, ordinal·step_no·boundary_only Step)·이벤트 귀속·event_link(sequence duplicate 1:1, 공정 오류 줄의 call)·공정 메타데이터 confirmed/missing/conflict·웨이퍼 실행(wafer_run_id)·10분 후보(마지막 귀속 기록 기점). D02·D03 문구 갱신. Function은 공정 자식으로 잇지 않음. 저장은 -84 |
| [-77](https://ssafy.atlassian.net/browse/S15P31B107-77) | 중단·오류·알람을 사건 후보로 묶고 수치 근거 계산 | MR !145 dev c61f34b 병합. `analysis/incidents.py` `build_incidents(segments, hierarchy, rules_version, alarm_observed)`: 공정/Function 중단(call로 확인된 Function은 공정 사건에 합침)·같은 실행+같은 문장 ERROR·같은 PM/ID ACT~CLR 알람·End 미기록/orphan/duplicate/부모 SUCCESS 아래 Subfunction End 없음/PROC 뒤 POST 없음, 역할별 근거와 D05 metrics 항목. 규칙·예시는 [사건 API](INCIDENTS_API.md#후보-생성-규칙과-metrics). 저장은 -84, 정상 편차(duration·parameter)는 -80 |
| [-80](https://ssafy.atlassian.net/browse/S15P31B107-80) | 정상 기준 항목 대응·통계·수행 편차 후보 계산 | MR !146 dev f00b546 병합. `analysis/baseline.py`: `observe`(공정·Step 수행 시간, 같은 Step 재등장 occurrence), `sample_reasons`/`scope_mismatch`(SUCCESS·PM/recipe confirmed/process_type/profile), `build_items`(Decimal 평균·모집단 σ·min_max/mean_3sigma/percent/manual, 항목별 표본 제외 이유·경고), `compare`(편차 %·σ·범위 이탈·후보). 파라미터 항목은 Step↔Function 관계 확인 뒤(D06 -80 구체화). -81 API·-82 히트맵·-84 후보 저장에서 연결 |
| [-82](https://ssafy.atlassian.net/browse/S15P31B107-82) | 정상 기준 편차·σ 히트맵 비교 API | P1. -81 선행 |
| [-83](https://ssafy.atlassian.net/browse/S15P31B107-83) | 같은 레시피 공정군 Step 평균 수행 시간 비교 API | P1. -80/-73 선행 |

**[-163](https://ssafy.atlassian.net/browse/S15P31B107-163) 이어진 부재로 대신 진행(2026-10-30):** FE 요청에 따라 모듈을 **설비 식별번호 + 로그에 적힌 PM 이름**으로 구분하고 서버 발급 `module_id`로 이력을 잇는다. -67/-68/-71/-86 영역이며 기존 30개 계획 분모에는 넣지 않는다. dev dbd8523 병합·Jira 완료 확인. 기존 로컬 검증은 전체 백엔드 999개·계약 검사 통과이며, 실제 -84 연동은 후속이다.

- 설정: `modules[].module_id·equipment_id·pm·aliases`, `alarm_roots{설비}`, `default_module_id`. 같은 설비 안 PM·별칭 중복 422, 다른 설비 동명 PM 허용, module_id 서버 발급·불변·설비 변경 거부([설정 API](SETTINGS_API.md#모듈-식별))
- DB: `analysis_job`·`normal_baseline`의 `pm` → `module_id`, SCHEMA_VERSION 2. 출시 전 로컬 더미 데이터뿐이라 팀 결정으로 v1 DB·설정은 이전하지 않음
- API: 카탈로그·작업·이력·프로파일 선택·제안은 module_id만 받음. 작업 config_json·응답에 접수 시점 equipment_id·pm 사본. 파싱에는 같은 설비 별칭·알람 루트만 전달
- PM 이름 후보: `POST /api/modules/pm-candidates`가 등록 전 로그 표본(파일 20개×200줄)에서 이름 후보와 파일명·행 번호 근거를 single/multiple/none으로 준다. 접근 실패는 403/404/503. 자동 등록하지 않음([카탈로그 API](CATALOG_API.md#pm-이름-후보-등록-전)). HTTP 계약 35/41개 구현
- FE: 생성 타입 재생성, 로그 선택·프로파일 검증·작업 접수·결과·설정 화면의 카탈로그 호출을 module_id로 변경(FE 모듈 `id` = 서버 `module_id`). **FE 후속(하수연, 같은 브랜치) 반영:** 설정 어댑터 `settingsView`·`settingsWrite`의 module_id 왕복·서버 발급 응답 비교, 설비 입력·별칭 중복·설비별 알람 루트, PM 후보 근거 선택 및 기존 테스트 수정. 타입 검사 오류 해소·모델/실제 Electron 검증은 [FE 기록](MODULE_IDENTITY_FRONTEND.md) 참조. 전체 작업은 dev dbd8523 병합·Jira 완료이며 기존 30개 분모에는 넣지 않음
- 후속: -84는 `config.pm`·`config.pm_aliases`를 DATA에 그대로 넘긴다

## 다음 진행 순서

1. **-22의 dev 병합을 확인했으며 BE 2는 확정 기준으로 착수한다.** 개별 팀원 승인·제품 엔진 완료와 구분한다. J-06 자동화 설정은 변경하지 않는다.
2. 강현지는 **-72 MR !126 dev 병합·Jira 완료**를 확인했고 **-77 MR !145**, **-80 MR !146**을 dev에 병합했다. P1 -82/-83은 해당 P0 계산·API 뒤에 진행한다.
3. 이어진은 **-90/-163의 dev 병합·Jira 완료를 확인했고 -81 정상 기준 API의 dev 병합·CI/Jira 완료를 확인**했다. -81은 dev 5e0a070에 병합됐으며 정상 기준 4개는 생성 bridge로 연결했다. -196 비교 bridge·-219 FE 연결·-84 실제 분석/AI 품질 검증은 후속이다. -77/-80은 병합됐고 -84는 아직 해야 할 일인 -180 진입 함수를 기다린다. 독립 작업 -197(DB·결과 보존)은 착수 가능하다. 이후 사건/조회·취소/오류·번들·목표 PC 검증 순서로 진행한다. 실제 AI 모델/tokenizer/reviewer 연결·품질 평가는 계속 별도다.
4. 양쪽 결과를 -84에 연결하고 이력/AI·Windows 통합/목표 PC 검증을 마친다. 실제 AI 제공자 제공 시 -70도 실호출 검증을 보완한다.

팀원에게 메시지는 보내지 않았다. 사용자 요청에 따라 -73/-74/-75/-76/-78/-87과 -19의 완료 근거를 대조하고 -79 병합 완료·-85 진행 중을 정리했으며 다른 담당자의 미확인 작업을 완료 처리하지 않았다. Jira의 현재 목록과 실제 저장소 변경을 함께 보고 작업 순서를 정리한 결과다.

MR !95로 dev 58d6b2a에 병합된 패키징 후속 **-110**은 기존 브랜드 아이콘과 워드마크를 앱 exe·NSIS 설치/제거 파일·설치 시작/상단/완료 화면에 적용한다. 담당 이어진, 별도 2포인트 작업으로 기존 30개 계획 분모에는 추가하지 않는다. 원본 브랜드 자산과 API/DB 계약은 유지한다.

2026-10-30 대조: 로그인 계정 이어진의 남은 Task/Bug는 -81/-84/-89/-90이다. -81은 -80, -84는 -77/-80, -89는 -84 선행을 기다린다. -72는 dev에 병합됐으며 -84에서 그 출력을 연결한다. -86의 기존 저장 구조 기반 보호·삭제를 먼저 구현했으며 다른 담당자의 미완료 작업을 완료로 바꾸지 않았다. -90은 P1이며 선행 -78/-85/-22는 Jira 완료다. 팀원에게 메시지는 보내지 않았다.

-86 최종 검토(2026-10-30): 최신 dev a17ed4d 반영·전체 백엔드 928개·계약 회귀 14개·bridge 단위 16개·실제 Node→Python→SQLite 통합 1개·타입 검사/Electron 빌드 통과. slow 규모 검사 1개와 -81/-84 실제 연동·목표 PC 검증은 후속이다. 이 결과는 dev 병합 완료를 뜻하지 않는다.

MR !127 동기화(2026-10-30): dev d3ad7a0의 7개 커밋을 병합하며 이 작업표의 충돌 2곳을 통합했다. -72의 MR !126 dev 병합·Jira 완료와 -86의 검토 대기 기록을 구분해 보존했다. 병합 후 계층/페어링/이력·삭제/실행·타임라인·CSV/작업 210개와 API 계약 회귀 14개·API/생성 타입 검사가 통과했다. 최초 MR CI #252301은 성공했으며 병합 커밋의 CI는 별도 확인한다.

2026-10-30 다음 작업: -86 병합과 원격/로컬 브랜치 정리를 확인하고 dev acabc5b를 반영했다. -81/-84/-89는 선행 계산/통합 실행을 기다리므로 선행 -78/-85/-22가 모두 완료된 -90을 착수했다. 기존 미추적 자산과 이전 검증 산출물을 보존하고 별도 worktree에서 작업한다.

-90 최종 검증(2026-10-30): 최신 dev acabc5b 기준 사용자 판단/사건/이력 119개·공통 API 29개·계약 회귀 14개·bridge 단위 16개·실제 Node→Python→SQLite 통합 1개·타입 검사/Electron 빌드 통과. 전체 실행은 989개 통과·기존 경로 기대 누락 1개 실패였으며 새 경로를 반영한 뒤 공통 API 29개를 재검증했다. 리뷰 준비를 마쳤으며 dev 병합은 대기 중이다. slow 1개·FE 입력 UI·실제 분석/AI 품질 검증은 후속이다.

2026-11-02 -81: 기준 dev 1f86cb1, 정상 기준 4개 API 로컬 구현·검증. 단일 writer 재검증/버전/관계 원자 저장·포함/제외/항목별 사유·표본 출처·목록 커서 및 참조 보호를 확인한다. 현재 Jira 진행 중이며 dev 미병합이다. 정상 기준 4개는 생성 bridge에 반영했다. 실제 -84 분석과 -196 비교 bridge/-219 FE·AI 연동은 후속이다. 앞선 2026-10-30 기록은 당시 검증 이력이다.

-81 최종 검증(2026-11-02): Windows Python 3.14.10·합성 SQLite 표본으로 전체 백엔드 회귀 1,064개 통과(slow 1개 제외). 마지막 경계 조건 보완 후 정상 기준 전용 35개를 다시 통과했다. API 계약 검사·계약 회귀 14개·bridge 단위 16개·실제 Node→Python→SQLite 통합 1개·타입 검사/Electron 빌드 통과. 브랜치 `feat/S15P31B107-81-baseline-api`에서 AI 평가 데이터만 추가된 최신 dev 11a42d3를 반영하고 MR 리뷰 준비를 마쳤다. dev 미병합이며 병합은 사용자가 진행한다. 상세 동작·한도·후속은 [정상 기준 API](BASELINES_API.md)를 따른다.

2026-11-02 병합 확인: -81 MR !153은 dev 5e0a070에 병합됐으며 MR CI #258150·dev CI #258210 성공, Jira 자동 완료, 원격 브랜치 삭제를 확인했다. 로컬 기능 브랜치도 삭제했고 검증 산출물은 detached worktree에 보존했다. 이후 발견한 저장 메트릭 예산 결함은 별도 Bug -248(1포인트 초안·활성 스프린트 unplanned)으로 등록했다. 기존 30개 계획 분모에는 추가하지 않는다. -248은 전체 metrics_json UTF-8 바이트를 저장 전에 검사하며 허용된 응답과 상세 조회의 한도를 맞춘다. 실제 -84/-180과 AI 제공자 연동 완료를 뜻하지 않는다.

2026-11-02 -203 작업 중: `feat/S15P31B107-203-toby-integration`에서 백엔드 저장 사건을 Toby 메모리 검색 스키마로 변환하는 브리지와 `TobyStorageAdapter`를 추가했다. BE의 작업·사건·적용 정상 기준 확인을 재사용하고, 원문 메시지에서 Toby 방식으로 계측값·템플릿을 추출하며 원본 이벤트 ID·파일·행으로 역매핑한다. 실제 백엔드 SQLite 픽스처의 건조 실행 1건과 브리지 단위 6건이 통과했다. 공개 `AnalysisService`에는 아직 주입하지 않았다. 기존 `evidence-v1` 고정 패킷 검증은 Toby의 탐색 중 추가 원문 인용을 허용하지 않고, Toby 동기 LLM 호출은 API 120초·취소 계약을 충족하지 못한다. 해당 계약 변경과 실제 LLM/API 검증은 미완료이며 -84 작업 완료로 취급하지 않는다.

-203 로그 기반 연결 점검(2026-11-02): 합성 RB0_001의 206개 파일·66,567줄을 실제 DATA 파서와 BE 계층/사건 생성 함수로 처리해 별도 실험 DB에 저장했다. 원문 파싱은 모두 ok였고, 코드가 찾은 ABORT Process 사건 1건을 Toby에 전달했다. 이 과정에서 -72의 항목별 `metadata_refs` 객체와 API의 목록 형식 가정, `boundary_event_id`와 기존 API의 `boundary_end_event_id` 키 차이를 발견했다. `ExecutionResolver`는 실제 계층 생성 형식과 이전 저장 형식을 모두 읽되 원문 귀속·참조 검증을 유지하도록 보완했다. 모델의 잘못된 역할 ID도 어댑터 예외로 응답 전체를 잃지 않고 원본·매핑 오류·발행 불가 상태로 보존한다. 이 점검은 -84의 HTTP 작업 실행기를 수동 조합으로 대신한 실험이며, 프론트 분석 요청 API의 연동 완료를 뜻하지 않는다.

동일 사례의 GMS `gpt-4o` 실호출 재검증: 검색 판단 2회·최종 분석 1회, LLM 경로 9.646초. 핵심 오류는 `PHY_GAS01_08.log:4`, 첫 이상 신호는 `:3`으로 합성 정답과 일치했고 인용 위치 10개는 원문 파일·행과 일치했다. 별도 정상 기준은 없었다. 입력+예약 출력의 요청별 최댓값은 20,541토큰으로 30,000 이하였다. 다만 `last_observed_event_id`에 최종 원문 입력에 없는 ID가 있어 `INVALID_ROLE_OUTPUT`·발행 불가로 반환했다. 원인 위치 적중과 전체 응답 검증 통과를 구분하며, 완전한 성공으로 표시하지 않는다. 실험 코드는 로컬 `AI관련파일/2026-11-02/backend_toby_smoke.py`, 결과는 같은 날짜의 `backend_smoke_RB0_live`에 보존했다. 인증 키는 저장소에 추가하지 않았다.

-203 후속 역할 수정·재평가(2026-11-02): AI 최종 프롬프트와 역할 검증에 마지막 관측 ID의 적용 조건을 추가했다. `OPEN_AT_CAPTURE_END`/`END_NOT_RECORDED`에만 적용하며 ABORT 종료 등이 확인된 사건은 null을 반환한다. 모델 값을 자동 삭제해 성공 처리하지 않는다. 같은 RB0_001을 새 BE DB로 구성해 gpt-4o를 1회 재실행한 결과, 모델 원본 응답에서 마지막 위치가 null이었고 `VALID_CITATIONS`·발행 가능한 형식으로 반환했다. 핵심 오류·첫 신호는 이전과 동일하게 정답 일치, 원문 출처 10/10 일치, 매핑 오류 없음. 준비 포함 31.793초·모델 API 시간 합계 9.884초·모델 요청 3회, 입력+예약 출력 최대 20,686토큰. Toby 단위 16개와 BE 연결 5개 통과. 단일 합성 사례의 연결/출력 검증이며 물리 원인 정확성, 전체 30건 성능, 별도 정상 기준과 프론트 분석 요청 API 검증은 아니다. 결과는 로컬 `backend_smoke_RB0_role_fix`에 보존했다.

-203 후속 HTTP 연결(2026-11-02): 기존 분석 접수·조회·취소 경로에 `TobyProvider`를 주입할 수 있도록 연결했다. `response.engine=toby`, `response.toby`의 타입·공통 OpenAPI·생성 FE 타입을 추가했고, 복수 후보/역할/병렬 평가/문자열 BE ID를 보존한다. 기존 evidence-v1은 유지하며 Toby 검증은 toby-v1의 schema/citations/roles/sources를 사용한다. 기존 의미·수치 검증을 실행했다고 가장하지 않는다. 자식 프로세스에서 Toby를 실행하고 요청별 사전 토큰 계산, 취소·시간 초과 시 종료, 비공개 탐색 원장 저장을 연결했다. 실제 계층 생성 ID의 `/`도 사건·분석 HTTP 경로에서 처리한다. 합성 RB0_001로 실제 GMS HTTP 요청 202→completed·조회/이력·비공개 저장까지 9.273초에 통과했다(로컬 tiktoken+128 여유 계산기로 수행, 운영 tokenizer 보증 아님). 백엔드 관련123개·Toby16개·계약 검사 통과. 표준 기동 제공자 설정, 정상 기준 포함 실호출, FE 표시, -84 실행기·전체 설치본 검증은 후속이다. 상세는 [Toby 분석 API](TOBY_ANALYSIS_API.md)를 따른다.

-203 FE 응답 소비 연결(2026-11-02): 기존 사건 상세의 AI 영역에 Toby 응답을 분기해 복수 후보·근거 강도·관계/복구·역할별 원문 링크·한계를 표시한다. 기존 evidence 응답은 그대로 읽고 Toby는 toby-v1 검증/문자열 ID 출처를 확인한 뒤 표시한다. 생성 API 타입 검사와 FE 후속 모델11개가 통과했다. Electron 화면·설치본을 직접 조작해 검증한 결과는 아니다.

-203 정상 기준·사용자 판단 후속(2026-11-02): 합성 RB0에서 SUCCESS 실행 5개로 기준 등록 API를 호출하고 별도 작업의 고정 기준으로 적용한 뒤 실제 gpt-4o 설명·저장/조회까지 완료했다(47.518초). 기준 미지정 RB1 호출도 완료했다(8.186초). 출처 검증 통과와 원인 정답을 구분하며, 기준 적용 RB0는 핵심 오류 위치 적중·첫 신호 오선택이다. Toby 검증 버전으로 확인/관련 없음/메모를 허용하고 4분류 수정은 거부한다. 원문 경로가 들어간 실행 ID와 계층 metadata_refs 타임라인 호환을 보완했다. 관련 회귀에서 126개 통과 후 새 테스트의 시각 포함 커서 비교만 실패해 증거 비교로 수정했고, 수정 범위 56개를 재검증했다. 표준 기동 모델/tokenizer 설정·-84 자동 실행기·Electron/설치본 검증은 남아 있다.

-203 배포 검사 후속(2026-11-02): Python 빌더의 Toby 런타임 포함과 Electron 검사 목록을 일치시켰다. 실제 빌더 입력 목록을 사용한 양쪽 검사 일치·모듈 누락 거부를 포함한 패키징 테스트10개, FE 타입/생성 계약 검사·bridge 단위16개 통과. RB2 실제 gpt-4o 호출은 최종 입력에 없는 마지막 관측 ID를 반환해11.999초에 검증 실패로 차단했다. 실패 원장과 원문은 로컬에 보존했으며 연동 성공이나 모델 정확도 성공으로 집계하지 않는다. 실제 설치본 검증과 운영 모델/tokenizer 구성은 여전히 미완료다.

-203 입력 동등성 수정(2026-11-02): 사용자 요청으로 실제 어댑터 입력을 `toby-native-input-v1`으로 변경했다. BE 실행 트리 복사 대신 저장된 원문 message/PM/시각을 파일·행 순서로 재배열해 독립 Toby와 같은 이벤트 추출·실행 복원·규칙 사건 선택·정상 통계 집계 함수를 사용한다. 포함 정상 표본은 유지하고 표본이나 사건 매핑 불가를 임의 보충하지 않는다. BE 시각 문자열/경로·ID는 출력 링크에 보존한다. 예전 BE 변환 helper는 당시 회귀용으로 남아 있으며 기본 API 경로에서는 사용하지 않는다. `check_toby_input_parity.py`로 RB0/1/2의 이벤트·실행·수치 전체 행, 동일 표본 정상 통계, 초기 프롬프트와 도구13/97/6회 반환이 독립 DB와 일치함을 확인했다. 이벤트 수는66,567/65,909/70,935이다. 정상5표본 RB0 실제 API gpt-4o는48.842초에 완료·저장/조회·출처 검증 통과, 핵심4행·첫신호3행 적중. Toby20개·BE 연결/API9개·패키징10개 통과. 이 결과는 이전28/30 유지나 실제 설비 성능을 뜻하지 않는다. 원래 PM/message·밀리초 시각의 보존과 동일한 corpus/정상 표본이 전제이며 누락·충돌·20만 이벤트 초과 시 실패한다. 자동 작업 실행기·운영 모델/tokenizer·설치본 검증은 남아 있다.

-203 같은 사건의 최종 대조(2026-11-02): 첫 추가 RB2 호출은 스크립트가 가장 이른08시 미종료 사건을 골라 과거21시 평가 사건과 달랐다. 두 결과를 같은 정답으로 평가하지 않으며, 실제 API의 사건 입력은 바꾸지 않았다. 과거와 같은21시 Run을 지정한 추가 입력 대조에서78개 도구 요청 결과까지 일치했고 실제 gpt-4o는35.020초에 completed·마지막 Submodule10_21.log2행 적중·원문1/1검증을 통과했다. RB1도26.080초에 completed·첫 Interlock1행 적중·원문7/7검증 통과. RB0 포함 동일 사건3건의 역할별 위치 모두 적중이다. 공통화한 정상 집계의 전체96표본 결과도 과거 저장 통계와 일치했다. 입력 동등성 구현은7a298fa에 중간 커밋했으며 진단에 reference-analysis 사건 일치 검사와 회귀를 추가했다. 관련96개 통과 후 연결/API10개 재검증. 상세와 한계는 [입력 동등성 평가](TOBY_INPUT_PARITY_RESULTS.md)를 따른다.

-203 추가5건에서 발견한 응답 계약 보완(2026-11-02): 정상 기준을 적용한5건의 실제 gpt-4o 호출에서 첫 회차 API완료3/5,2건은 Toby VALID_CITATIONS 이후 findings.counter_event_ids/relation_reason 추가 필드를 공개 모델이 거부했다. 두 필드를 명시적으로 추가하고 반증 ID의 BE 매핑·출처 검증·FE 표시 및 생성 타입을 함께 맞췄다. Toby 입력/프롬프트/원인 판단 코드는 고정했다. 연결/API11개·FE 후속11개·타입/생성 계약 검사 통과. 실패2건의 동일 기준/동일 사건 실제 API 재호출은 진행 예정이며 최초 실패를 성공으로 덮어쓰지 않는다.

-203 추가5건 최종 재검증(2026-11-02): 계약 수정721a3f5 후 실패2건을 같은 정상 기준/사건으로 실제 gpt-4o 재호출6회, 첫 system/user 프롬프트 동일 확인. 최초5건15회와 합계21회 호출이며 최초 실패 결과는 보존했다. 최종 API완료5/5·역할별 위치5/5·원문42/42일치,5건 모두 정상5표본 적용·기준ID 일치, 요청별 입력+예약출력 최대16,716. RM_001은 진공 오류도 관측했지만 원인 후보에는 가스만 올라 두 독립 핵심오류 후보1/2인 한계를 남겼다. 회귀109개·FE후속11개·bridge16개·타입/계약 검사 통과. 물리원인 정확성·실설비 검증·자동 로그 실행기 완료와 구분한다. 사례별 수치와 재현 위치는 [입력 동등성 평가](TOBY_INPUT_PARITY_RESULTS.md)의 추가5건 절을 따른다.
