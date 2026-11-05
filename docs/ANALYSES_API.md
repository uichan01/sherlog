# 요청형 AI 분석 API (-79)

2026-10-29 · Python 3.14.10 · dev d1a3baf에서 구현. 저장된 사건에 대한 요청 관리와 AI 어댑터 주입 계약이다. 실제 모델·프롬프트·토크나이저 제공자는 없으며 기본 runtime은 AI를 호출하지 않는다. -85 근거 패키징·토큰/인용·수치/상태·의미 검토 게이트를 연결했다. -77 후보 생성, -84 실행기와 실제 AI 제공자 실연동은 후속이다. [근거 검증 상세](EVIDENCE_PIPELINE.md).

## 공개 경로

| operationId | 경로 | 성공 |
| --- | --- | --- |
| createAnalysis | POST /api/jobs/{job_id}/incidents/{incident_id}/analyses | 202 Analysis, Location |
| listAnalyses | GET /api/jobs/{job_id}/incidents/{incident_id}/analyses | 200 AnalysisSummaryPage |
| getAnalysis | GET /api/jobs/{job_id}/analyses/{analysis_id} | 200 Analysis |
| cancelAnalysis | POST /api/jobs/{job_id}/analyses/{analysis_id}/cancel | active 접수 202 + Location, terminal 200 |

모든 응답은 기존 세션·Host·Origin 경계와 Cache-Control: no-store를 따른다. Location의 job ID를 URL 인코딩한다. 생성 본문은 purpose(selection/explanation/selection_and_explanation)만 받는다. 모델·프롬프트·키·외부 URL을 클라이언트가 지정할 수 없다. 목록은 limit(기본 100, 1~500)과 cursor만 받는다. 알 수 없는/중복 쿼리, GET·cancel 본문, 잘못된 enum·타입·빈 ID는 422다.

## 접수와 상태

같은 작업에 존재하는 사건, 종료된 full 작업(completed/failed/cancelled), 실제 사건 근거, 현재 설정의 ai_enabled=true가 필요하다. 진행 중/process_index는 409 JOB_NOT_READY, 근거 없음은 409 INCIDENT_EVIDENCE_REQUIRED, AI 꺼짐은 409 AI_DISABLED다. 다른 작업/없는 사건·AI 요청은 404다. 초기 설정은 AI 꺼짐이며 사용자가 명시적으로 허용해야 한다.

준비한 사건 스냅샷을 provider.prepare에 넘겨 모델·프롬프트 버전과 정확한 전체 입력 토큰 수를 받는다. prepare는 템플릿·시스템 지시를 포함해 generate가 실제 사용할 입력 전체를 계산해야 한다. 추정값을 실제 usage로 저장하지 않는다. 입력+예약 출력(기본 1,200)은 30,000토큰 이하여야 한다. -85가 실제 전송할 raw/summary/excluded를 구분하고 max_evidence_lines를 실제 raw에 적용한다. 필수 원문을 넣지 못하면 413 EVIDENCE_BUDGET_EXCEEDED다. 사건 조회는 최대 1,000개·문맥 1 MiB, 저장하는 전체 비공개 plan은 4 MiB로 제한한다. 입력/출력 구성 자체의 예산 초과도 거부한다.

기본 provider=None은 503 AI_UNAVAILABLE이며 새 요청 행을 만들지 않는다. 준비 중 제공자 장애·유효하지 않은 plan은 503, 준비 시간 초과는 504 AI_TIMEOUT이다. 서버에서 provider를 주입해도 prepare 뒤 설정 ETag와 같은 사건 근거를 writer에서 다시 확인한다. 바뀌면 409 SOURCE_CHANGED이며 접수하지 않는다.

접수는 기존 ai_analysis에 새 analysis_id·requested_at·queued 상태와 타입이 정해진 입력 문맥·모델/프롬프트 버전·토큰 수·예약 출력·근거 서명을 한 번 저장한다. 코드 작업 결과를 수정하지 않으며 테이블·컬럼·영구 인덱스를 추가하지 않았다. 같은 사건·purpose의 queued/running은 409 ANALYSIS_IN_PROGRESS와 기존 analysis_id를 반환한다. 접수 전 동일 목적 준비 중은 503 BUSY다. 목적이 다르면 별도 요청이며 재요약은 기존 행을 덮어쓰지 않고 새 ID다. 동시에 준비/실행/정리 중인 요청은 최대 8개다.

202는 접수 당시 queued 스냅샷이며 완료를 뜻하지 않는다. 서버 소유 태스크가 commit과 dispatch를 함께 맡는다. HTTP 연결이 접수 커밋 도중 취소돼도 이미 수락한 트랜잭션과 dispatch를 마친다. 작업 완료가 자동 AI 호출을 일으키지 않는다.

## 제공자·검증 계약

`backend/api/analysis_provider.py`의 AnalysisProvider는 비동기 prepare → generate → validate를 제공한다. AnalysisContext에는 해당 사건의 코드 수치·실행 관측·역할별 저장 EventRecord와 적용 기준/포함 표본만 있으며 feedback·설정 루트·키는 포함하지 않는다. AnalysisPlan에는 실제 전송할 전체 프롬프트를 비공개로 보존한다. 서비스는 각 호출에 깊은 복사본을 주고 외부 I/O 동안 DB 트랜잭션을 열어 두지 않는다. prepare와 실행·검증을 합한 요청 예산은 최대 120초다. 제공자는 취소와 자체 HTTP timeout을 지켜야 한다.

BE는 AnalysisResponse DTO, 응답 1 MiB, 실제 제공 usage 타입/상한, 선택 목적의 classification·비어 있지 않은 이유·선택 인용을 검사한다. explanation은 classification=null이다. 인용 ID가 입력 문맥에 실제 존재하는지, 출처·파일·행·원형 시각이 같은지, 중복 인용과 문장별 참조가 해소되는지도 검사한다. 그 뒤 독립 수치/상태 검사와 provider.validate의 schema/citations/numbers/claims=passed 및 전체 문장의 같은 버전 의미 검토를 통과해야 completed로 저장한다. 저장 직전 근거 서명과 취소 상태를 writer에서 재확인한다. 검증 실패나 근거 변경은 completed로 표시하지 않는다.

허용 문맥은 **해당 사건 근거와 적용 정상 기준의 실제 포함 학습 표본**이다. 임의 검색 이벤트·제외 표본은 허용하지 않는다. -85의 EvidenceAnalysisProvider가 전체 prompt의 exact tokenizer 호출, 선별 장부, 수치/상태 출처와 의미 검토 게이트를 제공한다. 실제 AI 어댑터의 tokenizer·의미 평가 품질은 별도 실호출 검증이 필요하다. 테스트 어댑터가 passed를 반환한 결과는 실제 AI 품질·HW 원인의 증명이 아니다.

## AI 접속 설정과 시작 주입 (-193)

접속값은 OpenAI 호환 엔드포인트 하나다(GMS 또는 vLLM, 어느 쪽인지는 -200 결정). Electron main이 userData의 `ai-connection.bin`(OS safeStorage 암호화)을 읽어 기동마다 비공개 stdin 부트스트랩에 `ai: {base_url, model, api_key?}`로 넣는다. argv·환경 변수·결과 DB·설정 파일에는 넣지 않는다. 값을 저장하는 설정 화면/IPC는 FE -278에서 구현·검증했다([범위와 검증](AI_CONNECTION_SETTINGS.md), 병합 상태는 Jira·GitLab MR 기록 기준). 파일이 없거나 복호화되지 않으면 `ai`를 보내지 않는다.

| 입력 | 처리 |
| --- | --- |
| `ai` 없음 | provider 없음 → 기존 503 AI_UNAVAILABLE |
| `ai`가 객체가 아님·`base_url`/`model` 누락·모르는 필드 | 부트스트랩 거부(종료 코드 2, 입력을 되풀이하지 않음) |
| 값이 잘못됨(http·https가 아닌 주소, 주소에 계정·쿼리, 공백 있는 키, **키를 원격 http로 보내려는 경우** 등) | 경고 한 줄 후 AI 없이 기동. 비AI 분석은 그대로. 사내 LLM은 http·키 없음·승인 IP만(멘토 MM 2026-11-04)이라 키 없는 원격 http는 받는다(-287). 키가 있으면 https나 루프백 http만 |
| 유효한 값 | `api.ai_providers.create_providers(연결값)` → AI 모듈 `ai.toby.provider`의 `create_providers(connection)`가 돌려준 `proposal_provider`/`analysis_provider`를 `create_app`에 주입 |
| AI 모듈 없음·import 실패·모르는 포트 | 예외 이름만 경고하고 AI 없이 기동(503 유지). 예외 문자열은 키를 담을 수 있어 남기지 않는다 |

AI 모듈 계약: `create_providers`는 네트워크를 부르지 않고 provider 객체만 만든다. 실제 호출은 사용자가 요청한 기존 API에서만 일어난다. 인증·접속 실패는 provider 예외 → 503 AI_UNAVAILABLE, 시간 초과는 504 AI_TIMEOUT으로 기존 서비스가 바꾸며 예외 내용은 로그·응답에 남지 않는다. 설정 AI 사용(`ai_enabled`)이 꺼져 있으면 연결값이 있어도 AI_DISABLED다. 연결값이 있다는 것만으로 health나 화면에 AI 사용 가능을 표시하지 않는다.

검증(`tests/test_ai_providers.py`, 2026-11-04 Windows · Python 3.14): 주소 규칙과 repr에서 키 숨김, 모듈 없음·고장·모르는 포트일 때 빈 주입과 로그에 키 없음, 가짜 AI 모듈로 실제 `python -m api` 부트스트랩 → 연결값 전달 · ready · stderr에 키 없음, 잘못된 값은 AI 없이 기동, 잘못된 필드 구조는 거부. Electron은 `backend-controller.test.mjs`에서 `ai`가 있을 때만 부트스트랩에 실리고 재시작 때 다시 읽으며 argv에 없음을 확인한다. **모의 모듈 검증이며 실제 모델 호출은 -202/-203의 provider가 생긴 뒤 확인한다.** 동봉 Python에 AI 모듈을 넣는 것은 -228이다.

같은 날 -203 후속(작업 브랜치): 실제 `ai.toby.provider` factory를 구현하고 Electron 버튼에서 GPT-4o를 호출했다. `analysis_provider`만 연결하며 임의 사내 모델의 tokenizer는 자동 대체하지 않는다. 최신 키 전달·의존성·실호출 범위는 [Toby 표준 기동 연결](TOBY_ANALYSIS_API.md#표준-데스크톱-기동-연결-2026-11-04)을 따른다. 위 모의 검증 기록은 당시 범위로 보존한다.

## 실패·취소·복구

Toby 입력 준비에서 선택 사건 기준점·실행 시작의 시각/PM을 확인하지 못하면 `AI_INPUT_INVALID`로 실패하며 파일·행과 누락 이유를 안내한다. 모델 응답 검증 실패와 구분한다. 주변 시간 미상 행은 별도 품질 정보로 보존하며 가능한 범위에서 분석한다([구체 정책·응답](PARSER_TOBY_FALLBACK.md)).

202 이후의 제공자 오류·시간 초과는 GET의 200 Analysis 안에서 status=failed와 안전한 AI_UNAVAILABLE/AI_TIMEOUT 메시지로 조회한다. 새 HTTP 요청의 503/504와 구분한다. 스키마·인용·검증 실패는 AI_RESPONSE_INVALID, 실행 중 근거 변경은 SOURCE_CHANGED다. 외부 예외 문자열·키·진단 원문을 응답하거나 로그에 출력하지 않는다.

실패·취소 응답의 response는 항상 null이다. 타입·크기 검사를 통과한 응답은 진단/실제 usage 보존을 위해 DB에 남길 수 있으나 조회 상세에서 가린다. usage가 미제공이면 null이며 prepare의 입력 계산값을 사용량으로 복사하지 않는다. validation은 schema/citations/numbers/claims/evidence_version/conflict_count/서버 checked_at만 공개하고 나머지 내부 JSON은 가린다. 수행하지 않은 단계는 not_checked로 남기며 수행한 검증의 실제 passed/failed 결과를 보존한다.

cancel은 writer에서 취소 요청을 저장하고 실행 태스크에 신호를 보낸다. 완료 게시보다 취소가 먼저 확정되면 cancelled이고, 완료가 먼저 확정됐으면 terminal 200을 그대로 돌려준다. 늦게 도착한 제공자 결과는 성공으로 덮어쓰지 않는다. 제공자가 취소를 늦게 처리하면 상태가 terminal이어도 해당 실제 태스크가 끝날 때까지 같은 목적 소유권/실행 한도를 유지한다.

lifespan 종료는 접수 태스크·수락된 publication·실행·제공자 자식을 정리한 뒤 DB를 닫는다. 종료 사유는 APP_SHUTDOWN이다. 재기동은 기존 JobRepository.interrupt를 재사용해 고아 queued/running을 PROCESS_INTERRUPTED/failed로 확정하고 과거 completed DB 원본은 보존한다. 현재 4단계·evidence-v1 검증이 없는 결과는 조회에서 failed/REVALIDATION_REQUIRED·response=null이며 사건 분류에서도 제외한다. 정상 종료 시 기존 공통 복구는 남은 active AI를 cancelled로 확정한다.

## 조회와 검증

목록은 정규화한 requested_at와 analysis_id 내림차순이며 상세 response/입력/validation JSON을 중첩하지 않는다. 키·limit에 묶인 120초 서명 커서와 양방향 이동을 제공하며 새 요청·상태·공개 사용량 변경 시 409 CURSOR_STALE이다. 변조·다른 조건/세션은 400 INVALID_CURSOR다. 작업/사건당 최대 5,000개 가벼운 이력을 투영하고 읽기 snapshot 2초·응답 1 MiB를 넘으면 503 QUERY_BUDGET_EXCEEDED다. 목록의 provisional=false는 요청 상태의 완료를 뜻하지 않는다. 각 항목의 status를 따른다.

Electron에는 고정 JSON 연산 4개를 추가해 구현된 API가 31/40개다. 화면 API 전환은 별도다. [API 계약](api/API_CONTRACT.json)·[예시](api/EXAMPLES.json)·[생성 경로/DTO](api/ENDPOINTS.md)·[사건 조회](INCIDENTS_API.md)를 함께 갱신했다. 합성 HTTP/SQLite 회귀는 `backend/tests/test_analyses_api.py`, 실제 Windows 번들 bridge의 저장 응답 조회/terminal 취소/제공자 미설정 거부는 frontend tests로 검증한다. 최종 수치와 CI 결과는 Jira/MR에 기록한다.
