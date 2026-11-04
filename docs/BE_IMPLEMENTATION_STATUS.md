# BE 구현 현황과 남은 작업

> 2026-11-04 -202 필드 검증 후속: 선택 PM/별칭/날짜·초기 원문 필드 위치, 소속/단위·이름 변형 검사와 원문 근거만 보호하는 교정을 추가했다. `generation.field_validation`에 검사 수치/검토 사유를 반환한다. 실제 API4실행/모델16요청에서 단순 입력 최종30/30 및 별도 두 파일의 파싱·의미 각각24/24를 확인했고, 복합 더미는 첫 종류에서 실패해 저장0이다. BE/DATA159개·계약·번들10개 통과. [최신 평가](PROFILE_PROPOSAL_RESULTS.md#필드-역할단위일반화-검증-추가-2026-11-04)를 따른다. 작업 브랜치이며 dev 미병합·다른 장비/실설비/설치본 검증은 별도다.

> 2026-11-04 -202 후속: 실제 생성기에 DATA 검증 피드백 수정(종류별 최대2회)을 추가했다. 전체 선택 표본 재검사·이전 근거 손실 차단·작업자 시간 제한·수정 호출별3만 토큰·호출별/합계 usage를 연결했다. 최종 관련93개, DATA 엔진/validator 포함61개(일부 중복), API 계약·번들10개 통과. 실제 GPT-4o API5실행/18요청+진단3요청에서 단순 입력2실행은30/30행 검증, 복합3실행은 실패를422로 차단했다. 별도 입력에서는 의미 필드8/24 및 이름 변경 시 파싱8/24여서 자동 생성 품질 보완이 남는다. [전체 결과](PROFILE_PROPOSAL_RESULTS.md#검증-피드백-수정-추가-2026-11-04)를 따른다. dev 미병합이며 기존 수동 승인·Toby 사건 판단·프론트는 변경하지 않았다.

> 2026-11-04 -202 구현: 최신 dev 8398d8d에서 `feat/S15P31B107-202-profile-proposal-provider`를 생성했다. 기존 -70의 표본·검증·draft 저장에 실제 `ProfileProposalProvider`를 주입하고, 취소 가능한 HTTP 호출·엄격한 JSON/usage 검사·30,000토큰 한도를 연결했다. 관련 회귀84개·최종 provider28개·기동19개·번들 경계10개·API 계약 통과. GPT-4o 실제 API8실행 중 초안 저장2회/검증 거부6회를 확인했고, 복합 더미의 기본 v2는107/219행만 DATA 검증 통과여서 생성 품질 보완이 남았다([실험 결과](PROFILE_PROPOSAL_RESULTS.md)). 원인 분석 모델 정확도 평가가 아니며 dev 미병합이다. -203은 MR !231/dev 0b7c38e로 병합·Jira 완료돼 아래 작업 브랜치 상태 기록은 과거 이력이다.

> 2026-11-04 KST · dev 88282a2 기준 · -82·-83·-181·-186·-187·-196·-193·-269 병합·Jira 완료 · 남은 BE: -89 목표 PC 성능, -228 AI 모듈 번들(-202/-203 대기)
>
> 같은 날 -203 앱 연동: 최신 `origin/dev be96245`를 작업 브랜치에 병합했다. 표준 기동에서 실제 `ai.toby.provider.create_providers`를 연결하고 GPT-4o 토큰 계산·요청별 키 전달을 구현했다. Windows/Python 3.11에서 BE 관련39개·패키징 경계10개 통과. Electron 분석 버튼 → 실제 GPT-4o3회 → 결과 저장/표시·원문 이동을 합성 RB0 1건으로 검증했다. 설치본/Python 3.14·사내 모델 tokenizer와 -278 설정 저장 화면은 미검증/별도이며 다른 담당자의 완료 상태는 변경하지 않는다.
>
> 2026-11-04 KST · -203 실행기/정상 기준/Toby 실제 API 검증 갱신 · AI 작업 브랜치에 origin/dev 1ac6d99 반영 · 다른 담당자 표는 기존 스냅샷을 유지
>
> 같은 날 -203 후속: 실제 도구 호출 원장을 `response.toby.retrieval_history`로 제공하는 BE 응답 확장을 구현했다. 기존 응답은 null 허용, 프론트 파일은 변경하지 않았다. 검증 결과와 공개 필드 의미는 [Toby 분석 API](TOBY_ANALYSIS_API.md#실제-조회-내역-retrieval_history-2026-11-04)를 따른다. 표준 기동 provider(-193)·Electron/설치본 검증은 여전히 별도다.
>
> 같은 날 탐색 기억 후속: 공통 Toby 서비스/BE 워커에서 조회 이력과 관측 수치·대표 원문을 다음 라운드에 전달하도록 기본 활성화했다. private 계획의 기억/프롬프트 버전을 구분하고 공개 검증 버전은 유지했다. 회귀 및 실제 GPT-4o 단일 사례에서 기억 유지 확인, 최초 신호 오선택은 남았다. [검증과 제한](TOBY_ANALYSIS_API.md#탐색-기억-2026-11-04)을 따른다. 프론트/공개 응답 변경은 없다.
>
> 같은 날 관측 검토 후속: 이벤트별 Step 정상 비교, 병렬 검토까지 탐색 기억 전달, 첫 신호의 비정상 근거 검증 및 최종 필수 원문 보존을 구현했다. provider 버전은 `toby-v4-observation-review-v2`이며 공개 응답은 유지한다. Toby37개+하위2개/BE16개·계약 검사 통과. 실제 GPT-4o 최종3조건은 직접 ERROR3/3·첫 신호1/3이며 조기 종료 문제가 남았다. 고정 근거 재검토와 중간 실패도 [실험 결과](TOBY_OBSERVATION_REVIEW_RESULTS.md)에 보존했다. 최신 원격 dev 5918fc4와 Jira -203(해야 할 일)을 조회했으며 dev를 현재 기능 브랜치에 추가 병합하거나 Jira 상태를 변경하지 않았다.
>
> 같은 날 조기 종료 후속: 관측된 관련 수치 이력 미확인 시 finish를 보류하고, 파라미터 조회에 Step별 정상 복귀·재이탈과 원문 전환점을 추가했다. 현재 `toby-v4-history-completion-v2`, Toby43개+하위2개/BE17개·계약 검사 통과. 실제 GPT-4o4실행/21요청에서 중간 enum 실패1건을 보존했고, 조건별 마지막 결과는 첫 신호3/3·직접 ERROR3/3·유효 인용3/3이다. 복구 대조는 백엔드 교정이며 Step별 관련성 검토 경고1건이 남았다. 실호출의 종료 거절은0회로 차단 동작과 위치 향상 해석을 구분한다. [전체 결과](TOBY_HISTORY_COMPLETION_RESULTS.md)를 따른다. 공개 스키마는 유지하고 stopped_by_model 집계만 수락된 종료를 반영한다.
>
> 이전 기준: 2026-11-03 · dev 40360bf · -82(!212)·-83(!213)·-181(!208)·-186(!211) 병합·Jira 완료. 당시 검토 대기였던 -187은 이번 fetch의 dev 1ac6d99에 포함됐다.

## 이 작업표의 사용·갱신 규칙

2026-11-04 MR !231 병합 전 CI 보완: 첫 파이프라인의 BE/BE-slow는 `backend`에서 pytest 실행 시 형제 `ai` 패키지를 찾지 못해 수집 단계에서 실패했다. pytest의 검색 경로에 저장소 루트를 추가하고 Toby 변경도 BE·번들 CI를 실행하도록 연결했다. 제품 기동/LLM 판단 로직은 변경하지 않았으며, 재검증 완료 여부는 MR 파이프라인과 개발 일지에 기록한다.

BE 코드·테스트·설정·API·저장 구조·관련 문서를 바꾸기 전에 이 표의 담당·범위·선행 조건을 최신 Jira/dev와 대조한다. 작업 결과가 구현 범위·상태·의존성·다음 순서를 바꾸면 같은 커밋/MR에서 기준일·관련 표·집계를 갱신한다. [AGENTS.md](../AGENTS.md), [백엔드 실행 안내](BACKEND_SETUP.md), [Jira 컨벤션](JIRA_CONVENTION.md)을 따른다.

Jira 완료, dev 병합, MR 검토 대기, 실제 외부 연동/목표 PC 검증은 서로 다른 상태다. 아래 완료 표시는 해당 이슈의 범위에 한하며 제품 전체 분석·AI 품질·배포 검증 완료를 뜻하지 않는다. 다른 담당자의 확인되지 않은 작업을 완료 처리하지 않는다.

## 집계 기준과 현재 수치

기존 **labels=be-implementation인 Task/Bug 30개**를 분모로 고정한다. 이 목록에는 도메인 판정 기준 -22가 포함된다. 별도 설계 -53/-54, 인프라·자동화, 이후 추가 업무는 이 분모에 더하지 않는다. [계획 Jira 조회](https://ssafy.atlassian.net/issues/?jql=project%20%3D%20S15P31B107%20AND%20labels%20%3D%20be-implementation%20AND%20issuetype%20in%20%28Task%2C%20Bug%29%20ORDER%20BY%20key)는 현재값이며 이 문서는 위 기준일의 snapshot이다.

| 담당 | 계획 | 계획 범위 완료·dev 반영 | BE 기반 병합 / 외부 검증 대기 | 구현·검토/병합 대기 | 계획 범위 미완료 |
| --- | --- | --- | --- | --- | --- |
| 이어진 | 22 | 17 | 4 (-70/-79/-85/-88) | 0 | 1 (-89) |
| 강현지 | 8 | 8 (-18/-19/-72/-77/-80/-82/-83/-84) | 0 | 0 | 0 |
| 합계 | 30 | 25 | 4 | 0 | 1 |

현재 담당자 기준으로 -84는 강현지에게 이관됐다(이어진 22개·강현지 8개). 계획 범위 완료는 이어진 17/22≈77%, 강현지 8/8=100%, 합계 25/30≈83%다. 실제 외부 검증이 남은 4개는 별도 열로 구분하며 코드량·제품 완성도·성능 비율이 아니다. -84 완료도 정상 기준 편차(-182)·목표 PC 통과를 대신하지 않는다.

## 기존 계획의 완료 범위

아래 25개는 Jira 완료와 dev 반영을 확인했다. 이전 문서의 미병합/선행 대기 표시는 이 표로 대체한다. 상세 구현과 당시 검증 수치는 각 기능 문서 및 git 이력을 따른다.

| Jira | 담당 | dev에 반영된 결과·후속 경계 |
| --- | --- | --- |
| -22 | 이어진 | 실행 상태·탐지 수치·코드/AI 책임 기준. dev 5e0ad42, 실제 엔진 완료와 구분 |
| -25 | 이어진 | 로컬 FastAPI·세션/Host/Origin·health·공통 오류·프로세스 실행 기반 |
| -65 | 이어진 | DATA DTO·unknown_files·계약/예시·회귀 검사 |
| -66 | 이어진 | SQLite 생성/버전·FK/WAL·FULL·단일 writer·짧은 reader·원자적 트랜잭션 |
| -67 | 이어진 | [설정 API](SETTINGS_API.md), ETag·원자적 교체·기본 참조/경로·접수 snapshot |
| -68 | 이어진 | [카탈로그 API](CATALOG_API.md), metadata worker·snapshot 커서·취소 |
| -69 | 이어진 | [프로파일 API](PROFILES_API.md), 표본 검증·승인·불변 저장 |
| -71 | 이어진 | [작업 API](JOBS_API.md), 접수·진행률·취소·파일 상태·중단 복구. 앱 진입점 실행기 주입은 -84 |
| -73 | 이어진 | [실행 조회](EXECUTIONS_API.md), terminal 요약·관측 품질. 실제 -84 결과 조회 검증은 -227 |
| -74 | 이어진 | [타임라인 JSON](TIMELINE_API.md), 양방향 키셋·anchor·ERROR 이동·시각 미상 |
| -75 | 이어진 | [미니맵·CSV](TIMELINE_EXPORT_API.md), 필터 일치·조회 예산·writer lease·중단 정리 |
| -76 | 이어진 | [원문 API](SOURCE_API.md), 이벤트/관계·저장 크기 내 원문·변경/유실 구분 |
| -78 | 이어진 | [사건 조회](INCIDENTS_API.md), 저장 후보·검증된 AI 분류·사용자 판단·근거. 실제 후보 연결은 -192 |
| -81 | 이어진 | [정상 기준 API](BASELINES_API.md), 미리보기·버전/표본 관계·불변 상세·호환 목록. MR !153, dev 5e0a070 |
| -86 | 이어진 | [이력·보존](HISTORY_API.md), 참조 보호·원자적 삭제·terminal 보관. MR !127, dev f1c5723 |
| -87 | 이어진 | [Electron bridge](ELECTRON_BACKEND_BRIDGE.md), 기동/종료·연결 상태·고정 operationId. 현재 생성 bridge는 46개 동작(-82 · -83 · -187 비교 API 포함) |
| -90 | 이어진 | [사용자 판단](FEEDBACK_API.md), 확인/메모/분류 수정의 append 이력. dev 80d64b9·Jira 완료. FE 확인/관련 없음/메모는 -218 병합, 분류 수정 UI·실제 분석 검증은 후속 |
| -18 | 강현지 | analysis/ordering.py, 시각 비교·로그 흐름 구간·역전 진단. dev 1e9fe1a |
| -19 | 강현지 | analysis/pairing.py, Run–End·누락/중복/고아 End·경계·duration. MR !96, dev 24f0f68 |
| -72 | 강현지 | analysis/hierarchy.py, 계층·이벤트 귀속·sequence duplicate/call·메타데이터. MR !126, dev d3ad7a0. 후속 확정 기준에 따라 PROC마다 wafer_run_id, POST는 NULL·별도 공정 |
| -77 | 강현지 | analysis/incidents.py, 중단/ERROR/ACT~CLR 알람·구조적 이상·역할별 근거/metrics. MR !145, dev c61f34b |
| -84 | 강현지 | [기본 분석 실행기](JOB_EXECUTOR.md), MR !177·dev 1b0c084 병합·Jira 완료. 파일 단계→-180→실행/귀속/링크/사건/근거 저장·complete, 앱/미리보기 주입. 정상 기준 편차는 -182 후속 |
| -80 | 강현지 | analysis/baseline.py, 항목 대응·Decimal 통계·표본 품질·수행 시간 비교. MR !146, dev f00b546. 편차→사건 연결은 -182 |
| -82 | 강현지 | [기준 대비 비교](BASELINES_API.md#기준-대비-비교-82) `POST /api/normal-baselines/{baseline_id}/compare`. -80 `compare()`·-81 표본 범위 검사 재사용, σ=0·미대응·범위 불일치는 null+reason. MR !212, dev 3a149f4 병합·Jira 완료. |
| -83 | 강현지 | [모듈 비교](BASELINES_API.md#모듈-비교-83-공정-선택--279) `POST /api/comparisons/modules`. 2~6 공정군·중앙값/첫 그룹 기준·5/10% 색·top 4, 결측은 0이 아니라 null+reason. MR !213, dev 4281ed7 병합·Jira 완료. |

## 기반 병합 후 외부 연결·제품 검증 대기

| Jira | dev에 반영된 기반 | 남은 검증 |
| --- | --- | --- |
| -70 | [AI 프로파일 제안](PROFILE_PROPOSALS_API.md), DATA 표본→제공자 포트→후보 검증→draft 저장 | -202 작업 브랜치에서 실제 생성기·제한된 수정·실호출 검증을 진행했다. 의미 정확도/다른 형식 품질과 dev 병합은 대기. 접속값/provider 미지정 시503 유지 |
| -79 | [요청형 AI 관리](ANALYSES_API.md), 접수/이력·중복 방지·취소·timeout/복구. MR !111, dev 39f7721 | 실제 사건 분석 provider 연결·실호출. 기본 provider 없음 |
| -85 | [근거·검증](EVIDENCE_PIPELINE.md), exact prompt/tokenizer 포트·선별 장부·인용·수치/상태·의미 검토. MR !112, dev 8d34e23 | 실제 -77/-80 결과와 AI tokenizer/reviewer·품질 평가 |
| -88 | [Windows 번들](WINDOWS_PACKAGING.md), embeddable Python 3.14.10·고정 wheel·기동/보존·오류 회귀. MR !90, dev ec4ccad | 실제 전체 분석·선택 AI 모듈·새 Windows/목표 PC·OS 공간 소진 등 최종 제품 검증(-228/-89) |

## 기존 계획의 미완료 범위

| Jira | 담당·상태 | 남은 결과·선행 조건 |
| --- | --- | --- |
| -89 | 강현지 · 진행 중 | 2026-11-04 개발 PC에서 동봉 백엔드로 완료·취소를 측정했다([기록](ANALYSIS_BENCHMARK.md#-89-개발-pc-측정-2026-11-04)): 하루치 177MB 완료 486~966초·작업 집합 최대 1.98GiB·DB 1.88GB, 취소 관측 최대 489ms. 하루치 단일 파일(153MB)은 DATA 8MiB 상한으로 명시적 실패한다. 목표 PC 사양·성능 예산 합의와 그 PC의 설치파일(-184) 재측정, 깊은 cursor·동시 쓰기 등은 남았다. |

## 분모 밖의 병합 완료·협업 범위

| Jira | 병합 근거 | 완료한 범위와 남은 연결 |
| --- | --- | --- |
| -163 | dev dbd8523·Jira 완료 | 설비 식별번호+로그 PM 이름·별칭·설비별 Alarm 루트, 서버 발급 module_id, 스키마 v2. 출시 전 v1 데이터는 이전하지 않는 팀 결정 유지 |
| -197 | MR !157, dev 1e0997c·Jira 완료 | [DB·결과 보존](DB_PRESERVATION.md), v2 지원·미지원 원본 보존/거부·명시적 백업/복구·재기동 대조. 새 설치파일/목표 PC 검증은 후속 |
| -248 | MR !156, dev 76aba02·Jira 완료 | 정상 기준 metrics_json 전체 UTF-8 예산 검사, 생성 후 조회 불가 방지 |
| -252 | MR !162, dev e8b230c·Jira 완료 | [배치 저장·경량 DB 조회·계측](EVENT_INGEST.md), 등록 전 discoverModules API. BE 2 공식 DTO/segment·실제 하루치 RSS는 후속 |
| -255 | MR !168, dev 847fd93·Jira 완료 | [파일 실행 단계](FILE_PIPELINE.md), 접수 snapshot·공정/범위 선택·job 내 중복 방지·DATA 순차 저장·취소/부분 실패. -84 전체 완료와 구분 |
| -254 (FE) | MR !169, dev 3de8eb1·Jira 완료 | [모듈 탐색 FE](MODULE_DISCOVERY_FRONTEND.md), discoverModules 후보 확인·다중 등록. 기존 path-template/pm-candidates API는 호환/수동 입력 경로가 남아 유지하며 별도 호출자 점검 후 정리 |

-110 브랜드 패키징은 MR !95/dev 58d6b2a, -99 EC2 설치파일 PoC는 MR !92/dev 34f2dd1의 별도 이력이다. INFRA 설치파일 빌드와 BE Python 번들 책임을 구분하며 실제 전체 분석/공개 배포 완료 근거로 대신하지 않는다.

FE -218([사용자 판단 입력](INCIDENT_FEEDBACK_FRONTEND.md))도 dev ff33fe1 병합·Jira 완료다. 확인/관련 없음/메모와 서버 이력 재조회·재실행 복원을 연결했으며 분류 수정 UI·실제 분석/AI 품질 검증은 후속이다. 기존 BE 30개 분모에는 더하지 않는다.

## BE 2 진입 함수 -180 병합 완료

강현지의 [MR !171](https://lab.ssafy.com/s15-final/S15P31B107/-/merge_requests/171)은 dev d796c76에 병합됐고 Jira 완료를 재조회했다. 기존 30개 분모 밖의 후속 Task이며 BE 2 코드는 변경하지 않고 다음 입출력·담당자 기록을 반영했다.

- 입력: analysis/pipeline.py의 FIELDS로 -252 event_batches를 읽고 read_segments(files, batches, complete=)가 경량 Event를 만든다. 이벤트 필드 12개·attrs 키 12개와 반복 문자열 intern을 사용하며 log_type은 파일 흐름에서 채운다.
- 출력: analyze() → Analysis(hierarchy, incidents). 실행·귀속·event_link·사건 후보를 반환하며 execution_id UPDATE와 사건/근거 저장은 -84 몫이다([기본 분석 실행기](JOB_EXECUTOR.md)의 저장 형식 변환 참고).
- 호출자 책임: 선택 끝/실패 파일에서 구간이 잘렸는지 complete(group)로 판정하고 실제 Alarm 관측 여부를 전달한다. 실행기 연결·최종 상태 확정은 -84 MR !177/dev 1b0c084에 병합됐다.
- 현재 read_segments는 구간별 경량 이벤트 목록을 만들고 analyze는 전체 segment를 list로 보관한다. 경량화와 임의 크기 입력의 메모리 상한 보장을 구분한다.
- -180 담당자 기록: PM 1대 site-day 177MB·205만 줄, Windows 작업자 4에서 ParsedEvent 113초·최대 RSS 9.0GB → 경량 57초·1.8GB, 실행/링크/사건 수 동일. -199에서 재측정한 값이 아니며 측정 스크립트·추가 절감은 -188이다. 전체 -84 저장/완료·목표 PC 통과로 대신 표시하지 않는다.
- -188(강현지, MR !179/dev fe611fc 병합): `cd backend && python -m analysis.bench "<경로 틀>" <날짜>`가 -84 경로(DATA → -252 저장 → event_batches → read_segments → 계층·사건)를 단계별 초·RSS로 잰다. PM 1대 site-day 177MB·205만 줄, Windows 작업자 4: 저장 209~233초·DB 1.0GB, BE 2 읽기 29초·계층 9~11초·사건 2초, 최대 RSS 1.8GB. analyze()가 읽기·계산 동안 순환 GC를 멈춰(gc_paused) BE 2 49초 → 40~42초, 실행/링크/사건 수 동일(`--keep-gc`로 비교). 남은 시간은 -252 저장(쓰기 대기)과 event_batches 조회(약 20초)이며 BE 2 계산이 아니다. 목표 PC 측정은 아니다.

## 현재 진행·대기 중인 후속 업무

| Jira | 담당·현재 상태 | 다음 조건 |
| --- | --- | --- |
| -182 | 강현지 · 완료 | dev 76afa820 병합·Jira 완료. 정상 기준 수행 시간 편차→사건 후보(`duration_deviation`)·근거·`execution.baseline_id`. [기본 분석 실행기](JOB_EXECUTOR.md) 정상 기준 항목 |
| -181 | 강현지 · MR !208, dev 9c4435d 병합·Jira 완료 | 공정 밖 반복 후보 묶음(`group_repeats`)·`selection`(tier·repeat_count·rank). 멘토 더미 하루치 43,140 → 686. [사건 API](INCIDENTS_API.md#반복-묶음과-선별-값-181) |
| -186 | 강현지 · MR !211, dev 45b11ef 병합·Jira 완료 | 파라미터 정상 기준 항목(`param:{주인}:{이름}`, 공정 시간 안 Function 실행 평균)·`parameter_out_of_range` 사건·AI 근거 허용. 생성기 S4 이동 1건만 검출. FE 기준 만들기 화면의 파라미터 항목 고르기는 FE 후속 |
| -199 | 이어진 · 완료 | MR !172·dev 5978f6b 병합. 최신 기능·상태 변화는 각 후속 MR에서 갱신 |
| -192 | 이어진 · 완료 | MR !184·dev 52854afb 병합·Jira 완료. [사건·AI 근거 실제 연동](INCIDENT_INTEGRATION.md)과 불완전 알람 관측의 0건 오판 방지 |
| -194 | 이어진 · 완료 | MR !187·dev 50ae909b 병합·Jira 완료. [실패 응답](JOBS_API.md#실제-실패-응답) Windows 검증 및 불완전한 입력의 부분 관측·파일 진단 |
| -195 | 이어진 · 완료 | MR !189·dev 3a81d331 병합·Jira 완료. [실제 실행기 복구](JOBS_API.md#실제-실행기-중단-검증), Windows 취소·종료·배치 보존·재읽기 |
| -227 | 이어진 · 완료 | MR !191·dev 9ee7008c 병합·Jira 완료. [실제 결과 조회 검증](EXECUTIONS_API.md#실제-분석-결과-조회-검증), 실행·타임라인·CSV·원문·이력 대조 |
| -261 | 이어진 · 완료 | MR !192·dev d8c97a66 병합·Jira 완료. [동봉 Python 실제 분석](WINDOWS_PACKAGING.md#동봉-python의-실제-분석-검증), 원문·취소·재기동 확인 |
| -262 | 이어진 · 완료 | MR !195·dev 57d38743 병합·Jira 완료. [실제 브리지 회귀](ELECTRON_BACKEND_BRIDGE.md#기본-실행기를-사용하는-브리지-회귀-검증), 실제 분석·조회·취소·복구 |
| -263 | 이어진 · 완료 | MR !196·dev 866e5a9a 병합·Jira 완료. [반복 HTTP 계측](ANALYSIS_BENCHMARK.md)으로 개발·동봉 Python의 분석·조회 시간, 작업 건수와 DB/WAL/SHM 샘플을 기록한다. |
| -266 | 이어진 · 완료 | MR !201·dev 689742c1 병합·Jira 완료. [대용량 작업 요약 조회](EXECUTIONS_API.md#대용량-작업-요약-조회)에서 기존 결과 DB의 공정 시각과 알람 히스토그램을 한 번에 집계한다. |
| -267 | 이어진 · 완료 | MR !203·dev b8a6d322 병합·Jira 완료. [대용량 공정 타임라인](TIMELINE_API.md#대용량-작업의-공정-탐색) JSON·미니맵 탐색 범위를 좁히고 기존 v3 합성 DB에서 검증했다. |
| -268 | 이어진 · 완료 | MR !204·dev 85e5adee 병합·Jira 완료. [단계별 취소 측정](ANALYSIS_BENCHMARK.md#단계별-취소-측정)에서 파싱·분석·저장 중 취소 응답과 종료 지연을 기록한다. |
| -269 | 이어진 · 완료 | dev 22c3be2 병합·Jira 완료. [Windows 자원 측정](ANALYSIS_BENCHMARK.md#windows-프로세스-자원-측정)에서 백엔드와 작업자의 누적 CPU 시간과 표본별 작업 집합 크기를 기록한다. |
| -193 | 강현지(이어진 부재 대행) · 완료 | dev 19f844b 병합·Jira 완료. [AI 접속 설정과 시작 주입](ANALYSES_API.md#ai-접속-설정과-시작-주입--193): stdin 부트스트랩 `ai` → `ai.toby.provider.create_providers` 주입, 없거나 고장이면 503 유지. 모의 모듈로 검증, 실모델 호출은 -202/-203 뒤. 저장 화면/IPC는 FE -278(하수연) |
| -228 | 강현지(이어진 부재 대행) · 진행 중 | 비AI 실행은 -261에서 먼저 검증, 2026-11-04 dev 8bb2555 번들로 재확인. -193 주입 대상인 `ai/toby` 런타임이 개발 실행·번들 경로에 아직 없다. -193/-202/-203의 실제 adapter 소스·리소스·의존성이 확정되면 Windows 번들 import·주입·호출 검증 |
| -196 | 강현지(이어진 부재 대행) · 완료 | MR !221·dev a95537d 병합·Jira 완료. 정상 기준 4개·compareBaseline·compareModules·comparePatches가 생성 operationIds(46개)로 고정 IPC에 연결됨. api:check·bridge 단위 16개 통과, 실제 Electron smoke는 FE -219·-220·-221·-273 기록. [브리지 문서](ELECTRON_BACKEND_BRIDGE.md#정상-기준비교-api-연결-확인--196-2026-11-04) |
| -187 | 강현지 · MR !215, dev 1ac6d99 병합·Jira 완료 | [패치 전후 비교](BASELINES_API.md#패치-전후-비교-187) `POST /api/comparisons/patches`. 사건(묶음 키별)·알람(ID별)·WARN·ERROR 줄(템플릿별)·Step 시간(-83 계산), 계약 새로 추가. -211 A/B 정답과 대조 통과 |
| -203 | 정의찬 · 작업 브랜치 구현·검증, dev 미병합(Jira 해야 할 일 유지) | [동일 입력5건 독립/연동 실호출](TOBY_PAIRED_PIPELINE_RESULTS.md) 뒤 최신 dev 프론트 연동. 표준 기동 -193의 실제 factory·키 전달·GPT-4o 토큰 계산 연결, Electron 버튼→실제 모델→저장/화면·원문 이동 1건 통과. [AI API](TOBY_ANALYSIS_API.md)의 최신 검증 참고. 설치본·사내 모델 tokenizer·설정 저장 화면(-278)은 별도 |
| -198 | 이어진 · 완료 | [사전 저장/조회 API](ERROR_DICTIONARIES_API.md), MR !181·dev 64dc15c1 병합·Jira 완료. API 3개·v3 저장·v2 백업 후 명시적 이전. AI 제안/실제 분류 실행·결과 저장은 별도 |
| -279 | 강현지 · MR 검토 대기 | [모듈 비교](BASELINES_API.md#모듈-비교-83-공정-선택--279)가 그룹마다 고른 공정(1~500개, 여러 날 가능)을 받는다. 하루 단위 요청 형태는 없애고 FE는 그날 레시피 공정 전체를 기본으로 보낸다. 공정을 직접 고르는 FE 선택기는 후속 |

## HTTP 계약과 기본 실행 상태

현재 계약 **46개 동작 모두 implemented**다(-187 comparePatches가 마지막). implemented 표시는 app factory의 method/path/operationId와 대조한다. /api/openapi.json 자체는 이 46개 동작 집계에서 제외한 메타데이터 경로다. 생성 bridge도 implemented 46개이며 내부 JobContext 파일/저장 포트는 HTTP 수에 더하지 않는다.

[ENDPOINTS](api/ENDPOINTS.md)는 [API_CONTRACT.json](api/API_CONTRACT.json)에서 생성하며 [API 안내](api/README.md)와 [백엔드 실행 안내](BACKEND_SETUP.md)를 함께 따른다. 앱 진입점·미리보기는 -84 run_job을 주입한다(MR !177/dev 1b0c084 병합 완료). 주입하지 않은 create_app 기본 executor=None이면 작업은 queued/awaiting_executor, 실제 AI provider가 없으면 AI 요청은 기존 503이다. health 성공은 DB/설정/중단 복구 준비이며 BE 2 분석·AI 접속 성공을 보증하지 않는다.

## 다음 진행 순서와 검증 근거

1. -199/-255/-180/-84/-198/-192/-194/-195/-227/-261/-262/-263/-266/-267/-268은 dev 병합·Jira 완료다. -269는 목표 PC 검증을 위해 실제 분석 중 Windows 프로세스 자원 계측을 추가한다.
2. 정상 기준 선택 분석의 편차 사건은 -182(강현지)가 연결했다. FE 확인 화면의 "비교 미수행" 안내 문구는 FE 후속이다.
3. -193 설정·주입 통로는 -200 결정과 무관하게(GMS·vLLM 모두 OpenAI 호환) 먼저 연결했다. 실행기와 확정 provider를 -228 Windows 번들에서 검증하고 설치파일 준비 후 -89 목표 PC 검증을 진행한다.

이번 대조는 Jira 계획 30개와 추가 업무 상태, 주요 병합 커밋의 origin/dev 포함 여부, 실제 FastAPI 라우트·계약·생성 bridge를 기준으로 한다. -255의 [MR CI #259288](https://lab.ssafy.com/s15-final/S15P31B107/-/pipelines/259288)는 당시 커밋 57dcfc7c에서 backend 1,172개 통과·1개 OS 검사 건너뜀 및 계약/FE/보안/번들 성공을 확인한 이력이다. 이 결과를 -199에서 새 전체 테스트를 실행한 수치나 BE 2/설비 PC 실측으로 표시하지 않는다. 저장 계측의 합성 결과·FULL/NORMAL·관측 크기 구분은 [EVENT_INGEST](EVENT_INGEST.md)의 정의를 유지한다.

## DATA가 고친 BE 코드 -257

2026-11-02 금준영 승인으로 DATA가 프로파일 표본 검증(-69)의 파일 고르기를 고쳤다(dev 병합 48aa3fb). `profile_service._scan`은 종류마다 이름순 첫 파일 하나 대신 DATA `parsing.catalog.quick_check_files`를 쓴다. 종류·파일 이름 묶음(이름에서 숫자를 뗀 것)마다 가장 큰 파일 하나(종류당 최대 20개)와 종류를 모르는 파일 전부다. 이전에는 submodule이 늘 공정 파일(`FUNC_FNC_PROC_*`)이라 함수·값·오류 줄 규칙을 확인하지 못했다.

- HTTP·스키마·`max_lines=200`·승인 조건은 그대로다. 기존 30개 분모와 집계는 바뀌지 않는다.
- 고르는 파일이 바뀌어 표본 서명이 달라진다. 배포 전에 검증만 하고 승인하지 않은 프로파일은 승인할 때 다시 검증을 요구받는다. 승인된 프로파일은 영향이 없다.

## Toby integration history (-203)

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

## -203 실행기와 Toby 정상 기준 연결 · 중간 중단 지점

2026-11-02 최신 origin/dev `52854af`를 확인해 -84/-180/-192 실행기가 이미 병합됐음을 재확인했다. 이전 '실행기 미연결' 설명은 그 당시 AI 작업 브랜치 기준으로, 최신 앱 진입점의 상태와 다르다. 현재 브랜치에 dev를 병합한 커밋은 `7de4a9e`이며 API 계약·생성 타입은 양쪽 기능을 보존해 재생성했다. 병합 직후 실행기/Toby API/브리지/실제 loopback 사건 통합 검사 29개가 통과했다(95.61초).

추가한 `api/job_baselines.py`는 저장한 Process에 사용자가 명시적으로 선택한 정상 기준을 연결한다. 동일 module/profile/규칙 버전·확정 Recipe/PROC·POST를 확인하고 AI API의 applied_baseline 검증을 재사용한다. 정상 표본을 임의 보충하거나 LLM을 호출하지 않는다. 기준 선택 오류는 BASELINE_ATTACHMENT_FAILED를 남기고 완료로 처리하지 않는다. BE 수행 시간 편차 사건 계산(-182)은 별도로 남아 있어 BASELINE_NOT_COMPARED 진단을 유지한다.

사용자 요청으로 여기서 중단한다. 추가 기준 연결·잘못된 기준 차단 검사와 기존 자정/범위 실행기 검사 6개 통과(6.80초, 생성기 3개 제외). 정상 기준 연결→native Toby 건조 실행에서 normal_source가 유지되고 AI 저장 행이 생성되지 않음을 확인했다. 아직 이 변경을 포함한 실제 자동 실행기→정상 기준→Toby GPT-4o 전체 경로는 호출하지 않았다. 다음 작업은 저장 결과 주입 없이 POST /api/jobs로 실제 파일을 처리하고, 승인 정상 표본으로 기준 등록·적용한 별도 작업의 사건을 POST analyses로 분석하는 것이다. 표준 기동 AI provider 설정(-193), Electron 직접 조작·설치본 및 목표 PC 검증은 별도다. 원격 푸시/MR/dev 병합은 이번 작업에서 수행하지 않았다.
