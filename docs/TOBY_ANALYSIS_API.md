# Toby 사건 원인 설명 API

Toby는 저장된 사건 하나를 탐색하는 `explanation`을 담당한다. 기존 `selection` 4분류는 별도 계약이다. 요청 경로는 `POST /api/jobs/{job_id}/incidents/{incident_id}/analyses`, 본문은 `{"purpose":"explanation"}`이다. 접수는 202이고 같은 분석 ID로 조회·취소한다. 사건 ID 안에 원문 경로의 `/`가 있어도 처리한다.

## 입력 생성 변경: toby-native-input-v1

### 탐색 기억 (2026-11-04)

공통 서비스 `analyze_incident_from_db`는 `search_ledger=True`를 기본 사용한다. 독립 Toby와 백엔드 소유 워커 모두 같은 서비스 기본값을 사용한다. 이전의 초기 입력+직전 결과에 더해 매 탐색 라운드에 다음을 보낸다.

- `SEARCH HISTORY`: 실제 요청 함수·인자·페이지·조회 요약·반환 ID와 짧은 모델 판단. 모델의 판단/조회 이유는 미확인 해석으로 표시한다.
- `SEARCH MEMORY`: 지금까지 실제 반환된 고유 원문과, PM/모듈/Step/실행/계측명/단위별 처음·마지막·최솟값·최댓값. 서로 다른 조건은 합치지 않는다. 직접 비교 도구의 결과는 해당 도구가 보고한 조건을 함께 보존하며 독립 검증한 정상 기준으로 취급하지 않는다.
- 대표 원문과 다시 열 수 있는 관측 ID. 단순히 요약에 ID가 있다는 이유만으로 원문 인용을 허용하지 않는다. 최초로 조회한 값과 실제 이상 시작 시점도 구분한다.

추가 요약 LLM을 호출하지 않고 코드로 집계한다. 매 라운드 이력은 기본 8,000자, 기억은 10,000자 안에서 구성한다. 필요하면 모델 해석/중복 정보/대표 원문 등을 줄이고 생략 수를 명시하며, 전체 trace와 실제 요청 원장은 비공개 결과에 유지한다. 모든 원문을 무제한 기억하는 구조는 아니다. 최종 분석에는 대표 원문을 앞에 배치하고 요약 이력도 전달한다. 실제 요청의 입력+예약출력 30,000토큰 검사는 계속 적용하며 문자 예산은 정확한 토큰 검사를 대신하지 않는다.

저장 계획에 `search_memory_version=observed-search-memory-v1`, `search_ledger=true`를 기록하고 prompt_version을 `toby-v4-role-contract-memory-v1`로 구분한다. 현재 context_version은 공개 검증 버전에도 사용되므로 기존 `toby-v1`을 유지했다. 공개 JSON 응답과 프론트 파일은 변경하지 않았다. 기억은 같은 분석의 라운드 사이에서 유지하며, 다른 작업이나 재기동 후 자동 대화 재개를 뜻하지 않는다. 과거 결과를 다시 분석하지 않는다.

검증: Toby 26개 테스트와 2개 하위 검사, 관련 BE 16개 테스트 통과. 실제 GPT-4o 단일 합성 장기 이력 사례에서 1라운드에 반환된 최초 이탈 원문은 2~5라운드 입력 전체와 최종 입력에 보존됐다. 모델 요청 7회, 입력 합계95,952/출력848토큰, 요청별 입력+예약출력 최대23,657이었다. 형식 교정은 없었고 직접 오류는 맞혔지만 최초 신호는 여전히 일반 대기 명령을 오선택했다. 미허용 시간 창 요청도1회 있었다. 기억 전달 성공과 원인 판단 정확도 개선을 구분한다.

해당 시험은 여러 Step에 걸친 monitor를 가정한 이전 합성 사례를 메모리 전후 비교용으로 재사용한 것이며, 실설비에서 그런 실행 수명이 확인됐다는 뜻은 아니다. Step별 Function 로그의 별도 실호출 평가는 아직 하지 않았다. 정상 비교의 Step 선택 문제도 이번 변경에서 수정하지 않았다.

2026-11-02 사용자 요청으로 BE 트리→Toby 변환을 기본 경로에서 제거했다. 기존 변환 구현은 당시 회귀 비교를 위한 helper로 남아 있으나 실행 어댑터는 `native_bridge`를 사용한다. 작업 전체의 저장된 message/PM/시각/원문 위치를 파일·행 순으로 읽고 독립 실행과 공통인 `insert_event→reconstruct→detect`를 호출한다. 검색/판정 프롬프트는 바꾸지 않는다. 실제 사건은 BE 지정 근거와 동일한 원문(또는 내용·시각·PM·모듈이 같은 중복 기록)의 native 규칙 사건에 유일하게 연결한다. BE와 Toby 실행의 차이를 시간만으로 메워서는 안 된다.

정상 기준은 BE included 표본을 native Process에 매핑해 공통 `normal_baseline.from_databases`로 계산한다. 정상 표본 선택은 그대로 유지한다. 예전 평가의 정상96개와 현재 등록5개를 같은 입력이라고 주장하지 않는다. 저장 입력 계획·원장에 input_version을 남긴다. 원문 위치는 BE 경로/시각 문자열로 역변환한다. 원래 PM/message 보존·밀리초 시각이 전제이며 누락/충돌/매핑 불가/20만 이벤트 한도 초과는 실패한다. 운영 프로파일 전반의 동등성이나 정상 범위 정책의 동일성을 보장하지 않는다.

RB0_001에서 독립 실행 DB와 66,567 events·6,495 executions·11,388 readings의 모든 행이 일치했다. 같은 정상5표본의 통계·최초 프롬프트·13개 도구 요청 결과도 일치했다. 정상 기준 적용 실제 GMS gpt-4o API 재호출은48.842초에 completed였고 핵심4행/첫신호3행을 맞혔다. 이는 단일 합성 사례이며 기존30건28/30 성능 유지 검증이 아니다. 예전 입력 변환 경로의 호출 기록은 아래 이력에 보존한다.

이후 RB1과 과거 평가와 같은 사건의 RB2도 입력 대조·실제 API 호출을 마쳤다. 세 사건의 역할별 위치가 모두 정답과 일치했으며 조건·다른 사건을 선택했던 테스트의 구분은 [입력 동등성 평가](TOBY_INPUT_PARITY_RESULTS.md)를 따른다.

## 응답 계약

### 실제 조회 내역: retrieval_history (2026-11-04)

신규 완료 응답은 `response.toby.retrieval_history`에 서버가 실제 도구 실행 원장에서 계산한 내역을 추가한다. 기존 요청 경로/본문·원인 후보·역할·출처 검증은 유지한다. 기록이 없는 이전 저장 응답은 `null`로 읽히며 재분석이나 DB 마이그레이션은 하지 않는다. 프론트 구현/생성 타입은 이번 변경에서 수정하지 않았다.

| 필드 | 의미 |
| --- | --- |
| `id_namespace` | `analysis_snapshot`. 아래 호출 인자의 숫자 ID는 해당 분석 안에서만 유효한 Toby ID이며, 공개 이벤트/실행 조회 API에 그대로 사용할 수 없다. 기존 `sources`의 문자열 BE ID와 구분한다. |
| `model_calls` / `tool_calls` | 실제 모델 요청 수 / 도구 실행 시도 수. 중복으로 건너뛴 요청은 도구 수에서 제외한다. `calls`에는 실패·건너뛴 요청도 상태와 함께 남는다. |
| `calls[]` | 순서대로 round·tool·arguments·status·error_code 및 조회 범위/행 수/페이지 정보를 제공한다. |
| `rows_scanned_total` | 각 실행의 조회 행 수 합계. 같은 행을 다시 조회하면 중복 계산한다. 한 실행이라도 행 수가 없으면 `null`이며 도구 실행이 없으면 0이다. 하루 전체 로그 크기나 고유 행 수가 아니다. |
| `raw_returned_total` | 각 도구가 반환한 원문 수 합계. 중복 포함이며 모델이 읽은 고유 원문 수와 다르다. |
| `model_visible_raw_count` | 초기 입력을 포함한 실제 모델 요청 전체에서 원문으로 제공한 고유 이벤트 수. 요약에만 등장한 ID는 제외한다. 모델 요청 원장 자체가 비어 있으면 `null`이다. |
| `final_input_raw_count` | Toby가 최종 분석용 `raw_events`에 선택한 고유 ID 수. 별도 anchor/boundary 입력을 합친 전체 입력 크기나 토큰 수는 아니다. 기록이 없으면 `null`이다. |
| `pending_queries` | 반환된 다음 페이지를 실제로 읽지 않은 서로 다른 검색 조건 수. 남은 총 페이지 수나 누락 오류 수가 아니다. |
| `stopped_by_model` | 탐색 결정에 명시적 `finish`가 있었는지. false이면 예산 종료 등으로 최종 분석에 들어갔을 수 있으며, 전체 조사 완료 여부가 아니다. |

각 `calls[]`의 인자는 허용된 도구 파라미터만 제공한다. 허용되지 않은 키/형식은 제외하고 `arguments_omitted=true`로 표시한다. 원문·프롬프트·모델 탐색 이유·오류 상세 문자열·서버 주소·키는 제공하지 않는다. 실패 원인은 `tool_error` 등 코드만 반환한다.

`start_ts/end_ts`는 도구가 반환한 실제 시간 조회 범위이며 없는 경우 `null`이다. 다른 도구의 범위를 추측해 채우지 않는다. `rows_scanned/candidate_count`도 미제공 시 `null`이다. `effective_cursor`는 도구가 실제 처리한 페이지, `arguments.cursor`는 요청한 페이지다. 잘못된 cursor를 도구가 0으로 교정했다면 요청했던 페이지를 읽었다고 계산하지 않는다. 다음 페이지 방문 여부는 같은 도구·같은 검색 조건의 성공한 실행만 기준으로 한다. 시간상 겹치는 다른 검색, 실패, 중복 요청으로는 페이지가 읽힌 것으로 처리하지 않는다.

```json
{
  "tool": "get_events_around",
  "round": 1,
  "arguments": {"event_id": 132, "before_seconds": 5, "after_seconds": 5},
  "status": "succeeded",
  "start_ts": "2026-10-06T08:16:55.871000",
  "end_ts": "2026-10-06T08:17:05.871000",
  "includes_other_processes": true,
  "rows_scanned": 386,
  "candidate_count": 141,
  "raw_returned": 20,
  "effective_cursor": 0,
  "next_cursor": 1,
  "unread_next_page": true
}
```

위는 앞선 합성 RB0 실호출 기록에서 발췌한 일부 필드 예시다. 전체 DTO는 [공개 API 계약](api/API_CONTRACT.json)의 `TobyRetrievalHistory/TobyToolCall/TobyToolArguments`를 따른다. 조회 기록은 검색의 관측 사실이며 인과관계 정답 검증이나 근거 인용 목록을 대체하지 않는다.

검증: 집계·페이지·오류 비노출·이전 응답 호환성 및 실제 HTTP 저장/재조회 등 관련 BE 64개 테스트와 API 계약 검사(46개 동작, 예시74개 유효/56개 무효/inline5개) 통과. 새 합성 RB0 GPT-4o 실호출도32.76초에 완료했다(분석 ID `eb695e541d3034f7ec532193fe1bd360`). 모델3회/도구2회·조회합계388행·도구반환21줄·전체 모델 원문23개·최종 선택22개·미조회 조건1개를 실제 원장과 대조했고 공개 응답 저장/재조회 일치를 확인했다. 로컬 원장/DB/키는 Git에 포함하지 않는다. 제품 FE가 이 정보를 표시하거나 Electron/설치본이 검증됐다는 뜻은 아니다. 프론트 후속 시 `npm run api:generate`로 새 계약의 타입을 생성해야 한다.

`Analysis.response.engine`이 `toby`이면 `response.toby`를 표시한다. 기존 `classification/selection_reason`은 null, `observed_facts/suspected_points/selection_evidence_refs/next_checks`는 빈 배열로 남겨 기존 클라이언트가 역직렬화할 수 있게 한다. 이 빈 배열은 이상이 없다는 판단이 아니다.

| 필드 | 의미 |
|---|---|
| `primary_event_id` | 먼저 열 핵심 원문 |
| `first_observed_signal_id` | 사건과 관련된 최초 이상 관측, 모르면 null |
| `last_observed_event_id` | 미종료 사건에서만 마지막 관측 원문, 나머지는 null |
| `findings[]` | 원문 사실·관련성·복구 여부·설명 |
| `cause_candidates[]` | 복수 후보, 지지/반증 ID, 근거 강도 high/medium/low, 물리 원인 미확인 |
| `abort_observation_event_ids` | 중단 기록 순서의 근거. 인과관계 확정 아님 |
| `parallel_context_event_ids` | 병렬 관측 근거 |
| `sources[]` | job_id, BE 문자열 event_id, 실제 파일·행·시각·출처 모듈 |
| `baseline_id` | 백엔드에서 선택·적용한 정상 기준, 없으면 null |

`limitations`와 실제 호출을 합산한 `usage`는 response 공통 필드다. 키·프롬프트·원문 감사 원장·내부 정수 ID는 HTTP로 반환하지 않는다. 프론트는 원문 이동에 BE 문자열 이벤트 ID를 사용한다. 출처 모듈은 실제 고장 HW를 뜻하지 않는다.

## 검증 의미

`validation.evidence_version=toby-v1`은 `schema/citations/roles/sources` 네 가지를 검사한다. `numbers/claims`는 `not_checked`이다. 이는 기존 evidence-v1의 의미 검증을 실행한 것처럼 표시하지 않기 위함이다. 인용 유효성이 원인 정답을 보증하지 않는다. 근거 강도도 확률이 아니다.

Toby가 보낸 실제 프롬프트에 원문이 있었는지 확인하고, 답변의 모든 ID를 그 출처 목록과 대조하며, 최종 파일·행을 DB에서 재확인한다. 실패 결과는 completed로 표시하지 않으며 원본과 오류를 비공개 input_json에 보존한다. 요청 접수와 완료 시 사건/정상 기준 스냅샷을 재확인한다.

## 실행과 저장

`TobyProvider`를 `create_app(..., analysis_provider=provider)`에 주입한다. 프로세스별 별도 Toby 스냅샷으로 실행하므로 전역 사용량이 다른 분석과 섞이지 않는다. 취소·시간 초과 시 소유한 자식 프로세스를 종료하고 임시 원문 파일을 정리한다. DB 트랜잭션을 연 상태로 모델 호출하지 않는다. 중복 요청은 기존 분석 ID를 포함한 409다.

제공자는 `base_url/model/count_tokens/tokenizer_version/rounds`를 서버 구성에서 받는다. `count_tokens(model,messages)`는 매 모델 호출 전 전체 메시지와 해당 모델의 채팅 포맷을 포함한 입력 토큰을 세어야 한다. 각 요청의 입력+예약 출력 30,000 한도를 worker가 확인한다. 모델마다 다른 tokenizer를 임의로 대체하지 않는다. 제공자가 없으면 기존처럼 AI_UNAVAILABLE이다. GMS 키는 `GMS_API_KEY`, 로컬 호환 서버는 `OPENAI_API_KEY` 환경에서만 읽는다.

표준 기동의 제공자/토큰 계산기 구성과 전체 로그 자동 실행기는 별도 연결 사항이다. 이번 API 연결이 파싱 작업 실행기(-84) 완료를 의미하지 않는다.

## 사용자 판단과 원문 조회

완료된 `toby-v1` 분석은 `schema/citations/roles/sources` 통과 시 해당 분석 ID로 확인·관련 없음·메모를 남길 수 있다. `numbers/claims=not_checked`를 기존 버전의 실패로 취급하지 않는다. Toby 원인 설명은 기존 4분류를 반환하지 않으므로 `classification_override`는 허용하지 않는다. 실패하거나 검증을 통과하지 않은 분석은 판단 대상으로 승인하지 않는다.

실행 상세 API는 원문 경로가 포함된 실행 ID도 받는다. 타임라인은 DATA/BE 계층 모듈의 필드별 `metadata_refs`와 기존 평탄 참조 배열을 모두 읽는다. 이 호환 처리는 실행 관계나 원인을 새로 추정하지 않는다.

## 2026-11-02 호출 검증

저장된 합성 로그를 실제 GMS `gpt-4o`로 호출했다. RB0 기준 미지정 조건은 접수→완료→저장/재조회 9.273초, RB1은 8.186초였다. RB0에서 정상 SUCCESS 실행 5개로 정상 기준 등록 API를 호출하고 별도 작업 스냅샷에 적용한 조건은 47.518초에 완료됐다. 모두 출처·역할 참조 검증은 통과했으나, 기준 적용 RB0의 첫 신호는 정상 밸브 명령 줄을 선택했다. 핵심 가스 오류 위치 적중과 첫 신호 오선택을 구분한다. 동일 로그의 반복 소수 호출이며 성능 향상 실험이나 실제 설비 검증 결과가 아니다. 로컬 토큰 계산은 gpt-4o 인코딩과 보수 여유분을 사용했으며 사내 서버 tokenizer 검증은 별도다.

RB2 미종료 사건 호출은 11.999초에 `AI_RESPONSE_INVALID`로 실패했다. 최종 입력 원문에 없는 ID를 마지막 관측 위치로 반환해 `INVALID_ROLE_OUTPUT`으로 차단됐다. 잘못된 ID를 공개하거나 마지막 정상 관측을 오류 원인으로 채워 넣지 않는다. 이 사례의 조회 범위·원문 보존과 최종 판단은 추가 점검 대상이다.

모든 호출의 `usage` 합계가 30,000을 넘는 것과 개별 요청의 Context 한도 초과는 다르다. 한 사건을 여러 번 호출한 누적 사용량과 요청별 입력+예약 출력을 별도 기록한다. 정상 기준 적용 호출의 소요시간에는 실험용 작업 복사·기준 준비도 포함되어 있어 모델 속도 비교에 사용하지 않는다.

Python 배포 빌더와 Electron 사전 검사 양쪽의 ai/toby 파일 목록을 일치시켰다. 두 검사 간 목록 일치·Toby 모듈 누락 거부를 포함한 패키징 경계 테스트 10개와 FE bridge 단위16개를 통과했다. 설치파일 재생성·설치·화면 조작 결과는 아니다.

추가5건 호출 중 S1_001/RM_001에서 Toby의 병렬 검토 후 findings에 추가되는 `counter_event_ids`와 `relation_reason`을 응답 모델이 거부하는 연결 결함을 확인했다. 두 필드를 명시적으로 계약에 추가하고 반증 ID도 BE 문자열 ID로 매핑·출처 검증한다. FE는 연관성 설명과 반증/복구 원문 링크를 표시한다. 알 수 없는 필드를 무조건 허용하거나 버리는 방식으로 처리하지 않는다. Toby 프롬프트·입력·판정 로직은 바꾸지 않았다. 기존 저장된 응답에서 두 필드가 없으면 빈 반증 목록/null 설명을 사용한다.
