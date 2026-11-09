# Toby AI 호출·백엔드 연동 오류 경로 점검

> 게시 추적: S15P31B107-486으로 구현·검증 기록을 반영한다. 아래 로컬/미커밋 표기는 실험 당시 상태를 보존한 것이다. 화면 정리는 -488, 대량 편차 분할은 -487로 분리한다. 실제 설비·사내 모델 검증은 별도다.

## 후속 수정 및 실제 LLM 검증 (현재 상태)

2026-11-09 사용자 후속 요청으로 아래 최초 감사에서 발견한 문제를 수정했다. 로컬 미커밋이며 기존 사용자 앱 DB는 바꾸지 않았다. 결과 DB 복사본, 저장된 합성 로그와 파라미터를 변경한 별도 복사본을 사용해 공개 HTTP API → 별도 Toby worker → 저장된 접속 설정의 GPT-4o → 검증·저장·조회·원문 링크까지 실제 호출했다. 상세 표와 남은 한계는 [검증 결과](TOBY_INTEGRATION_RESULTS_2026-11-09.md)에 기록한다.

| 발견 사항 | 적용한 해결 | 남은 경계 |
|---|---|---|
| 인증·토큰·서버 실패가 응답 오류로 합쳐짐 | 제한된 오류 코드만 worker→provider→DB→FE로 전달 | 외부 서버 장애 자체를 고치는 기능은 아님. 오류 본문·키는 노출하지 않음 |
| 정상 학습 분석 삭제 후 기준 연결 실패 | 승인 통계와 정상 원문을 분리, 기준 ID 유지, 원문 가용 상태 표시 | 삭제된 원문을 재생성하지 않음 |
| 승인 범위와 Toby 재계산 범위의 의미 차이 | 실행별 평균 범위와 개별 원문 표본 범위를 구분해 제공, 다른 실행의 승인 기준 오적용 방지 | 모든 계측의 공학적 정상 범위를 뜻하지 않음 |
| 10라운드인데 120초에 종료 | Toby 전체 600초, 개별 HTTP 최대180초/잔여시간, 잔여60초 미만에 탐색 종료 후 판단 | 최종 판단 완료 보장 아님. 입력 재구성은 즉시 중단되지 않을 수 있음 |
| 독립 CLI의 토큰 검사 누락 | counter 미주입 시 공통 GPT-4o 계산기 사용 | 사내 모델의 실제 토큰과 차이 가능 |
| 목표 작업 20만 이벤트 초과 | 초과시에만 선택 실행/Process 범위+같은 PM 앞600초/뒤120초+직접 근거로 축소, 제한 사실 전달 | 축소 범위도20만 초과면 명시적 거부. 범용 전체 DB 탐색 전환은 아님 |
| 임의 도구 인자/잘못된 JSON 형태 | 도구별 허용 인자·타입 검사, 객체가 아닌 모델 응답 거부 | 근거 없는 원인 추론까지 자동 검증하는 것은 아님 |
| 최종 저장 실패 후 running 잔류 | 일시 저장3회 시도, 실패 상태 별도 추적, 조회 시 실패 표시·저장 복구 | DB를 읽을 수도 없으면 조회 자체가 실패. 재기동 시 기존 작업 복구 적용 |
| 화면의 일시적 상태 조회 실패 | 최대3회 재조회, 다른 사건 선택/종료 시 중단 | 새 LLM 분석을 자동 재요청하지 않음 |
| 상위 Process만 미종료일 때 마지막 원문 누락 | 선택 실행의 마지막 소속 이벤트를 원문으로 보존; 통계/미종료 사건의 관측 끝까지 조사 개요 확장 | 마지막 기록은 장비 정지 원인의 증거가 아님 |
| 없는 입력 제한을 LLM이 한계에 기재 | 실제 제외 건수·충돌·범위 제한을 명시적으로 전달하고 프롬프트 수정 | 충돌/범위의 허구 기재는 줄었으나 일반적인 ‘입력 품질 불완전’ 문구는 일부 남음 |

`prompt_version=toby-v4-recorded-incidents-v2`, `input_version=toby-native-input-v3`, 공개 응답은 기존 `toby-v1`이다. 정상 원문이 없는 경우에도 승인 통계를 사용하며 `all_training_raw_deleted` 등 상태를 전달한다. 정상 원문 재구성이 예산·귀속 문제로 불가능하면 승인 통계로 제한하고 원문 비교 불가를 밝힌다.

## 최초 감사 기록 (수정 전 상태 보존)

**아래의 120초 제한·오류 코드 혼합·외부 호출 미수행 등은 후속 수정 전의 발견 기록이다. 현재 동작은 위 표와 연결된 검증 결과를 따른다.**

- 기준: 2026-11-09 로컬 작업 트리. 이전 통계·구조 사건 연결 수정 포함, 미커밋.
- 요청: AI 호출 경로의 실패 가능 원인 조사, 기본 탐색 5 → 10라운드.
- 범위: 사건 분석 버튼 → Electron 통신 → 분석 API → 저장 사건/정상 기준 → Toby 메모리 DB → 작업 프로세스 → 검색 도구/모델 → 검증 → DB → 결과 조회/화면.
- 방법: 경로별 코드 검토, 격리 DB와 로컬 모의 HTTP 모델 서버를 사용하는 회귀·통합 테스트. 외부 GPT 또는 사내 LLM을 새로 호출한 결과가 아니다. 운영 환경의 모든 장애를 재현했다는 의미는 아니다.
- 파싱 프로파일 생성은 별도 파이프라인이다. 이번 라운드 변경은 사건 분석에만 적용한다.

## 이번 변경과 확인

서비스 factory, provider, 저장소 adapter, 독립 분석 함수와 백엔드 CLI의 기본 탐색 예산을 10으로 통일했다. 라운드마다 최대 2개 검색을 실행하며, 모델의 종료 요청이 검사를 통과하면 조기 종료할 수 있다. 최종 판단 1회와 조건부 후속 검토·형식 수정·HTTP 재시도는 라운드 밖에서 추가된다. 공개 API에는 사용자가 라운드를 지정하는 필드가 없고, 코드/CLI에서 명시적으로 지정하는 1~20 범위는 유지한다. FE 진행 표시의 분모는 provider가 전달한 `total_rounds`를 사용하므로 5라는 고정 UI 값은 없다.

평가 실행기에는 `--rounds`와 결과의 `max_search_rounds`를 추가했다. 다른 라운드 예산의 저장 결과는 resume 시 재사용하지 않는다. 기존 5라운드 평가 수치를 10라운드 결과로 바꾸지 않는다.

### 토큰과 시간 제한

- 30,000토큰은 **요청 1회의 입력 + 예약 최대 출력** 한도다. 출력 3,000이면 계산상 입력 27,000까지 가능하다. 다음 요청에 다시 전송하는 이전 조회 내용도 입력에 포함된다.
- 10라운드 전체 토큰 합계는 30,000을 넘을 수 있다. 사용량/비용 집계는 전체 요청 합계다.
- 현재 GPT-4o 토크나이저를 사용한다. 타 모델에서 서버의 실제 토큰과 동일하다고 보장하지 않는다. 128토큰의 메시지 여유는 모델 차이를 보장하는 안전율이 아니다.
- **서비스 전체 120초 제한은 그대로다.** 이는 최대 10라운드를 수행할 수 있다는 상한이며 10회 수행 보장이 아니다. 입력 준비·정상 표본 재구성·후속 판단도 시간을 사용한다. 느린 사내 모델에서는 시간 제한을 별도 설계해야 한다.
- 직접 CLI는 토큰 계산기를 주입하지 않는 경로가 있어 문자 수 압축만 적용될 수 있다. 서비스와 같은 요청별 토큰 검사가 모든 독립 실행에 강제된 상태는 아니다.

## 우선 해결할 항목

| 우선순위 | 확인 내용 | 영향 | 다음 수정 방향 |
|---|---|---|---|
| P0 | worker의 HTTP/토큰/JSON 예외가 `ValueError('Toby worker failed')`로 합쳐짐 | 인증·접속 문제인데 AI 응답 검증 실패로 안내 | 원문 오류·키를 노출하지 않는 제한된 오류 코드와 HTTP 상태를 worker → provider → 저장/FE까지 전달 |
| P0 | 정상 학습 원문을 모두 삭제하면 adapter는 baseline_id=None을 전달하지만 통계 사건은 기준 ID 일치를 요구 | 보존된 정상 통계로 만든 duration/parameter 사건이 분석 준비에서 실패 가능 | 적용 기준 ID·저장 통계와 재구성 가능한 정상 원문을 분리. 통계 근거만 남은 상태를 명시적으로 지원 |
| P1 | 10라운드와 무관하게 전체 120초 제한 | 10라운드 전에 시간 종료 가능 | 실측 응답 시간을 바탕으로 전체/개별 요청/최종 판단 잔여 시간을 조정하고 시간 소진을 표시 |
| P1 | BE 저장 통계와 Toby가 정상 표본을 재계산한 범위가 다름 | FE의 편차 판정과 LLM 도구의 정상 범위 설명이 다를 수 있음 | 각 통계의 출처·방법·범위를 구분해 전달하거나 승인 통계를 도구에도 직접 사용 |
| P1 | 한 사건에도 작업 전체를 복사하며 목표 20만 이벤트, 정상 표본 작업 합계 20만 이벤트 상한 | 하루 로그가 크면 모델 호출 전 거부 | 사건의 실행/시간 범위로 DB 조회하는 adapter와 페이지 조회 도구로 전환 |
| P1 | 일부 데이터/저장 용량 오류가 응답 형식 오류 또는 SOURCE_CHANGED로 합쳐짐 | 해결 방법 안내가 실제 원인과 다름 | 입력·용량·출처변경·응답검증 예외를 분리하고 실패 단계 보존 |
| P1 | DB 쓰기 실패는 실패 상태 저장 자체도 실패할 수 있음 | 진행 중 상태가 남을 가능성 | 종료 저장 실패 감지·상태 회복 및 재시작 복구 검증 |
| P2 | 상태 조회 1회 실패 시 FE polling 중단 | 실제 분석이 끝나도 화면은 조회 오류/이전 상태에 남음 | 일시 통신 오류의 제한적 재조회와 수동 복구 동작 보완 |

위 항목은 발견 내용과 제안이다. 이번 변경에서 해결된 것으로 표시하지 않는다. 이전 턴에서 수정한 통계·구조 사건 자체의 입력 연결과 구분한다.

## 단계별 실패·제한 목록

`방어`는 잘못된 입력/출력을 막는 의도된 검사, `보완`은 진단·처리 개선이 필요한 경로, `제약`은 성공해도 분석 범위를 제한하는 조건이다. 코드 검토만 한 항목을 실측 장애로 세지 않는다.

### 1. 연결 설정·접수

| ID | 조건 / 현재 동작 | 구분 | 코드 |
|---|---|---|---|
| C01 | AI 설정 없음, provider import 실패, 의존성 누락 시 provider가 등록되지 않아 AI_UNAVAILABLE | 방어·설치 확인 필요 | `backend/api/ai_providers.py` |
| C02 | 주소/스킴/키/모델명 검증 실패, 원격 HTTP에 비어 있지 않은 키 설정 불가. 주소만 맞아도 서버 모델 ID·접근 권한이 틀리면 HTTP 실패 | 방어 | `backend/api/config.py`, `ai/toby/incident_analyzer.py` |
| C03 | 서버가 chat/completions, messages, max_tokens, temperature, JSON response_format 또는 choices/message/content 형식을 지원하지 않음 | 보완·사내 서버 미검증 | `incident_analyzer._json_response` |
| C04 | 토크나이저 라이브러리/캐시 없음. 시작 시 lazy load이므로 첫 요청에서 뒤늦게 실패할 수 있음 | 보완·설치 확인 필요 | `ai/toby/provider.py`, `api/ai_providers.py` |
| C05 | 존재하지 않는 job/incident, 미종료 작업 또는 full 외 모드, 근거 없는 사건 거부. TERMINAL에는 실패/취소 작업도 들어갈 수 있어 완료 성공과 같은 의미가 아님 | 방어 | `AnalysisRepository.context` |
| C06 | explanation 외 purpose, 같은 사건의 진행 중 요청, 동시 8개 상한, 설정 변경, 서비스 종료 시 거부 | 방어 | `AnalysisService.create`, `AnalysisRepository.available` |
| C07 | 사전 근거 1,000개 초과 또는 context/metrics 용량 초과. Toby가 추가 검색할 수 있어도 이 접수 검사를 먼저 통과해야 함 | 제약 | `AnalysisRepository.context` |

### 2. 데이터·사건·정상 기준 연결

| ID | 조건 / 현재 동작 | 구분 | 코드 |
|---|---|---|---|
| D01 | 사건 기준 원문 또는 실행 시작의 시각/PM 미상은 AI_INPUT_INVALID. 주변 미상 행은 최대 10개 출처/파일 이웃으로 전달되지만 시계열에 정상 편입되지 않음 | 방어·제약 | `native_bridge.build_snapshot/build_corpus` |
| D02 | timestamp 형식 오류, 밀리초보다 세밀한 시각, event_id 끝의 행 번호 불량, 같은 상대 경로가 서로 다른 root에 존재, 원문 ID 충돌 | 방어·진단 보완 | `native_bridge.build_corpus` |
| D03 | 목표 작업 전체가 200,000 이벤트 초과. 정상 표본은 표본 작업 전체를 각각 읽고 합계 200,000 초과 시 거부 | 제약 | `backend_bridge.MAX_SNAPSHOT_EVENTS`, `native_bridge` |
| D04 | BE 프로파일로 구조화한 결과와 Toby 메시지 재해석이 다름. 중첩/반복/병렬 실행, End 누락, 모듈·Step 소속 추정이 달라질 수 있음 | 보완 | `log_pipeline.reconstruct`, `native_bridge.native_execution` |
| D05 | 직접 오류/알람/ABORT 사건이 native detect에서 안 나오거나 둘 이상이면 NOT_CLASSIFIED/AMBIGUOUS. 통계·구조 규칙은 이전 수정에서 저장 사실을 검증해 별도로 수용 | 방어·일부 수정됨 | `native_bridge.build_snapshot` |
| D06 | 저장 구조 사건의 rule/candidate_type/pairing 불일치, 부모 순환, native와 BE의 서로 다른 Process 귀속 | 방어 | `_validate_recorded_rule`, `_backend_process` |
| D07 | 정상 기준의 recipe/PROC·POST/프로파일/PM·module/rules_version/분석 config 적용 여부가 불일치. 현재 분석 자신을 정상 표본에 포함해도 거부 | 방어 | `evidence_repository.applied_baseline` |
| D08 | BE에서는 정상인 표본을 Toby가 SUCCESS+recipe의 유일한 Process로 복원하지 못함. 정상 표본 작업의 주변 미상 시각/PM도 엄격 검사에 걸릴 수 있음 | 보완 | `native_bridge.build_normal_reference`, `normal_baseline.from_databases` |
| D09 | 정상 기준을 만들어도 이전 분석 작업에 소급 연결되지 않음. process_id 미상 알람에는 공정 기준을 자동 선택하지 않음 | 제약 | `execution_scope`, `applied_baseline` |
| D10 | 정상 학습 분석 전체 삭제 후 BE 통계는 남으나 Toby 정상 원문은 없음. 새 통계 사건의 기준 일치 검사와 충돌. 일부 표본 삭제 시 Toby 재계산은 남은 표본만 사용 | 보완·코드 확인 | `TobyStorageAdapter.analyze`, `analyze_stored_incident` |
| D11 | Toby는 메시지에서 수치/단위/템플릿을 다시 추출하고 min/max/median을 계산. BE에서 설정한 평균±편차 등 승인 범위와 반드시 같지 않음. key(레시피·Step·모듈·수치명·단위)가 다르면 비교가 비어 있음 | 제약·보완 | `normal_baseline.py`, `llm_tools.normal_comparisons` |

### 3. 검색 도구·컨텍스트·모델

| ID | 조건 / 현재 동작 | 구분 | 코드 |
|---|---|---|---|
| T01 | process 귀속이 없으면 전체 공정 목록 조회는 빈 결과. 수치 이력은 같은 PM의 전 10분/후 2분으로 제한 | 제약 | `llm_tools._execute` |
| T02 | 초기 트리 200개, 경계 80개, 수치 목록 50개 상한. 원문은 페이지별 선별. 10라운드라도 전체 로그 전수 열람을 의미하지 않음 | 제약 | `llm_tools.initial/_page` |
| T03 | 부모·자식 조회는 바로 위 부모와 바로 아래 자식; 전체 후손을 한 번에 조회하지 않음. 시간 조회는 알려진 event ID 기준, 같은 PM의 전 최대600초/후 최대120초 | 제약 | `get_execution_context`, `get_events_around` |
| T04 | Process에 get_normal_comparison을 호출하면 execution_id로 직접 소속된 행만 조회. 자식 전체의 정상 비교를 했다고 이해하면 범위 오해 | 제약 | `get_normal_comparison` |
| T05 | 미지원 도구, 없는 ID, 다른 PM/공정 실행, 잘못된 relation/window/cursor, 중복 호출은 도구 오류/생략. 횟수만 늘려도 같은 요청을 반복하면 실효 검색이 늘지 않음 | 방어·제약 | `llm_tools.call`, `incident_analyzer.analyze` |
| T06 | 일부 도구 인자의 타입이 SQL 전달 전에 엄격 검증되지 않음. 잘못된 list/dict 바인딩의 sqlite 예외는 ValueError/TypeError 포착 범위 밖일 수 있음 | 보완·코드 확인 | `llm_tools._execute`, `incident_analyzer.analyze` |
| T07 | JSON 자체가 객체가 아니거나 choices/content가 null/누락이면 계약 처리 중 실패. 잘못된 enum·bool·배열·근거 ID도 최종 검증 실패. 형식 수정은 유한하며 성공 보장 아님 | 방어·보완 | `_json_response`, `_schema_issues`, `analysis_models` |
| T08 | 매 요청의 입력+예약 출력 30k 초과, 필수 근거만으로 압축 예산 초과, 이력/요약 메타데이터 크기 초과는 요청 전 거부. 길이 종료 때 6k 출력 재시도도 예산을 다시 검사 | 방어 | `_json_response`, `_bounded`, `_final_context_text` |
| T09 | 정상 범위 복귀는 장비 복구 확정이 아님. 실제 인과관계는 유효 ID·동일 실행·시간 선후 검사만으로 보장하지 못함 | 판단 한계 | `signal_lifecycle`, `attribution_validation` |
| T10 | CLI 경로에 토큰 counter 미주입, 타 모델 토크나이저 오차. 서비스와 동일한 30k 사전 검사를 실행한다고 볼 수 없음 | 보완 | `service`, `request_audit`, `provider` |

### 4. 작업 프로세스·저장·화면

| ID | 조건 / 현재 동작 | 구분 | 코드 |
|---|---|---|---|
| R01 | 인증401/403, 모델/경로404, 요청400, 서버429/5xx, 연결 거부·시간 초과. 재시도 대상은 최대4회이며 전체120초 안에서 처리 | 외부 오류·진단 보완 | `_json_response`, `AnalysisService` |
| R02 | worker는 예외 종류만 error.json에 남기지만 provider가 읽지 않고 모든 비정상 종료를 ValueError로 처리. HTTP401도 AI_RESPONSE_INVALID가 됨 | 보완·모의 API 재현 | `toby_worker.main`, `TobyProvider._explain` |
| R03 | 임시 폴더 쓰기/DB backup/worker import/Python 실행 경로/pipe/JSON 프레임 실패. 출력 파일 미생성, 감사기록16MiB 초과 등 | 환경·보완 | `TobyProvider._explain` |
| R04 | 총120초 제한이 worker의 개별 HTTP180초보다 먼저 적용. 입력 재구성 단계는 동기 작업이라 즉시 중단되지 않을 수도 있음 | 제약·보완 | `AnalysisService._invoke`, `TobyProvider` |
| R05 | native 인용 ID → BE ID 매핑 실패, 최종 원문에 없던 인용, 역할 필드 모순, 관련성 enum, 필드 개수/길이, 공개 응답1MiB 초과 | 방어 | `backend_bridge`, `toby_response`, `analysis_models` |
| R06 | 최종 인용 위치와 저장된 출처가 다르거나 context signature 변경 시 거부. 번호 일치 자체는 실제 원인 정답 보장이 아님 | 방어 | `verify_stored_sources`, `AnalysisRepository.finish` |
| R07 | ApiError를 광범위하게 SOURCE_CHANGED로 저장. 예: 감사 기록 저장 용량 오류. ValueError인 일부 입력 오류도 AI_RESPONSE_INVALID가 됨 | 보완·코드 확인 | `AnalysisService._run` |
| R08 | DB 잠금/디스크 가득 참/쓰기 실패 시 결과 저장과 실패 상태 저장이 함께 실패할 수 있음. 진행 상태가 남는 경로는 장애 주입 미실시 | 보완·미재현 | `AnalysisRepository.start/attach_toby_audit/finish` |
| R09 | 오래된 결과의 응답 스키마/검증버전 불일치 시 REVALIDATION_REQUIRED 또는 ANALYSIS_METADATA_INVALID. 서버 출력과 Electron의 포함 계약이 다르면 BACKEND_PROTOCOL_ERROR | 방어·배포 동기화 필요 | `get_unit`, `frontend/src/main/backend-controller.ts` |
| R10 | 결과 조회 HTTP10초/응답8MiB 제한, JSON/스키마 거부. FE는 분석 상태를1.5초마다 조회하나 일시 조회 실패 후 자동 polling은 중단됨 | 제약·보완 | `backend-controller.ts`, `results/backend/followupModel.ts` |
| R11 | 앱 종료/사용자 취소는 완료 결과 게시를 차단. 앱 재기동은 실행 중 작업 복구가 필요하며 새 설정·provider도 재기동 후 적용 | 방어·운영 확인 | `AnalysisService.cancel/close`, 앱 시작 복구 |

## 검증 기록

- 새 기본값을 사용한 HTTP API → 실제 별도 Python worker → 로컬 모의 모델 → DB 저장/조회에서 탐색 10회 + 최종 판단 1회 완료. 도구 실행 기록 10개, 라운드 1~10, 저장 metadata.rounds=10 확인.
- 위 테스트의 토큰 계산기는 요청마다 입력 27,000을 반환하고 출력 예약3,000을 사용한다. 11회 각각 허용됨을 검증했다. 실제 텍스트 토큰을 측정한 성능 실험은 아니다.
- 입력 계산30,000 + 예약 출력3,000에서는 HTTP 모델 호출0회, 실패 상태 반환. 현재 진단은 AI_RESPONSE_INVALID로 합쳐지는 문제를 별도 기록했다.
- HTTP401 모의 서버는1회 호출 후 실패 상태를 저장하고 결과를 게시하지 않았다. 공개 진단이 AI_RESPONSE_INVALID인 것을 재현했다.
- 관련 회귀는 slow 분류까지 포함해 **135개와 하위 검사7개 통과**, 실패/선택 제외0개다. 조건은 `ai/toby/tests`, BE의 `test_toby_api`, `test_toby_desktop_provider`, `test_toby_bridge`, `test_toby_retrieval`, `test_parser_toby_fallback`, `test_analyses_api`이며 모의 HTTP 서버/격리 DB 기반이다. 프로젝트 전체 테스트를 돌렸다는 뜻은 아니다. 집계는 개발 일지와 작업공간 `change/toby_integration_audit_2026-11-09.xml`에 남겼다. 10라운드의 실제 모델 정확도·응답 시간·비용은 아직 측정하지 않았다.

## 후속 수정 순서

1. worker 오류 코드를 안전하게 전달하고 입력/출력/토큰/접속/용량/저장 실패를 구분한다.
2. 정상 기준 ID·저장 통계·남아 있는 정상 원문을 분리해 삭제된 학습 분석 및 부분 표본에도 동작하게 한다.
3. 입력 준비·탐색·최종 판단의 시간 예산과 중단 처리를 설계한다.
4. 작업 전체 복사를 사건 범위 DB 조회로 전환하며 같은 로그의 근거 보존을 비교한다.
5. 조회 도구 인자 스키마, 실패 감사기록, 상태 조회 재시도를 보완한다.
