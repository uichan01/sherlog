# Toby 사건 원인 설명 API

2026-11-10 -542: Toby의 모든 모델 요청은 설정·CLI로 받은 `base_url` 전체를 최종 요청 URL로 사용한다. 경로 자동 추가·끝 슬래시 제거는 하지 않는다. 요청·재시도·후속 편차 설명도 같은 URL을 사용한다. 필드명·인증·토큰/시간 예산·응답 계약은 유지한다. [AI 접속 설정](AI_CONNECTION_SETTINGS.md)을 따른다.

## 2026-11-10 현재 계약: 선택 오류의 경과와 원인 구분

현재 입력은 `toby-native-input-v6-alarm-baseline`, 프롬프트는 `toby-v4-alarm-outcome-v1`이다. 선택 오류 이후 같은 실행의 복구·재이탈·종료 기록과 실행 ID 없는 알람의 ACT/CLR 경과를 최종 입력에 보존한다. 사건 원문만 반복하거나 추가 원인 근거가 부족하면 확인된 경과와 원인 미확인을 반환한다. 공정 연결이 빠진 사건은 접수의 유일한 PM·공정 비교 범위와 worker의 공정 식별이 일치할 때 승인 정상 기준을 사용한다. 내부 `comparison_scope_basis`는 호출 관계를 확정하는 정보가 아니며 공개 응답/사용자 DB 스키마는 유지한다. [후속 검증·한계](TOBY_ALARM_BASELINE_2026-11-10.md), [이전 오류 경과 검증](TOBY_INCIDENT_OUTCOME_2026-11-10.md)을 따른다. 아래 버전은 도입 당시 기록이다.

## 2026-11-09 도입 이력: 많은 편차

현재 입력 버전은 `toby-native-input-v5-deviation-batches`, 프롬프트 버전은 `toby-v4-deviation-batches-v1`이다. 공개 선택 필드 `selected_observation.batch_summary`와 `explanations[].review_status` 및 생성 FE 타입은 -486(MR !371)에 반영됐다. -487(MR !373)은 최초 최대 8항목과 후속 최대 8항목/요청의 분할 실행, 교정 포함 추가 최대 6회, 전체 근거 지문 검사를 연결한다. 12항목 이하의 기존 경로는 유지한다. 반환 항목은 최대 500개/항목·설명 350KB 예산이며 전체 비교값은 사건에 보존한다. 화면의 검토 범위·20개 페이지 표시는 -488(MR !374)이다. [상세 범위·실험](TOBY_DEVIATION_BATCHES_2026-11-09.md)을 따른다. 아래 날짜별 버전은 구현 이력이다.

## 2026-11-09 부분 결과 구현 이력

입력은 `toby-native-input-v4-limited-context`, 프롬프트는 `toby-v4-partial-results-v1`이다. 아래 날짜별 버전은 구현 이력이다. 사건 기준 원문의 시각/PM은 필수지만 실행 시작 정보가 없어도 사건 주변으로 제한하여 분석할 수 있다. `toby.result_quality`는 validated(기존 검증), limited(일부 확인 제한), facts_only(확인된 사건 원문만 제공)이며 구버전 기본값은 validated다. 인과관계 정답을 보장하지 않는다. 무효한 응답 항목은1회 교정 후 의존 판단과 함께 제외하고 감사 기록에 보존한다. [처리 기준·검증](TOBY_PARTIAL_RESULTS_2026-11-09.md)을 따른다.

## 2026-11-09 연동 점검과 10라운드

표준 탐색 예산은 10라운드다. 최종 판단·조건부 후속 검토는 별도 호출이며 Toby 서비스 전체 제한은 600초, HTTP 요청은 최대 180초와 잔여 시간 중 작은 값이다. 잔여 60초 미만이면 추가 탐색을 종료하고 최종 판단을 시도한다. 모든 모델 요청은 입력+예약 출력 30,000토큰을 검사한다. 모의 worker 통합에서 탐색 10회+판단 1회를 검증했고, 저장 합성 로그와 새 정상 기준을 사용한 GPT-4o 실호출도 수행했다. 자세한 결과·남은 제약은 [연동 점검 기록](TOBY_INTEGRATION_AUDIT_2026-11-09.md)을 따른다.

정상 학습 분석이 삭제되어도 `baseline_id`와 승인된 통계는 유지한다. 승인 파라미터 범위는 Function 실행별 평균의 범위이고, Toby의 정상 원문 범위는 개별 측정값의 표본 범위이므로 서로 대체하지 않는다. 다른 Process의 조회에는 선택 Process의 승인 기준을 자동 적용하지 않는다. 내부 입력에 원문 상태·시각/PM 미상 건수·실행 짝 충돌·자동 검색 범위 제한을 별도로 전달한다.

실패 응답의 기존 `error_message`에는 `AI_AUTH_FAILED`, `AI_MODEL_NOT_FOUND`, `AI_REQUEST_REJECTED`, `AI_RATE_LIMITED`, `AI_SERVER_ERROR`, `AI_CONNECTION_FAILED`, `AI_TIMEOUT`, `AI_TOKENIZER_FAILED`, `TOKEN_BUDGET_EXCEEDED`, `EVIDENCE_BUDGET_EXCEEDED`, `AI_STORAGE_FAILED`, `AI_RESPONSE_INVALID` 등이 구분된다. 원격 오류 본문이나 키는 공개하지 않는다. 일시적 결과 조회 실패는 FE에서 최대 3회 재조회하며 새 LLM 분석을 생성하지 않는다. 공개 JSON 필드와 DB 스키마는 변경하지 않았다.

## 2026-11-09 로컬 수정: 백엔드 계산·구조 사건 연결

백엔드가 저장한 `duration_deviation`, `parameter_out_of_range`, `missing_end`, `orphan_end`, `duplicate_run`, `subfunction_end_missing`, `post_missing`는 원문 한 줄만으로 Toby의 독립 오류 탐지기가 재발견할 수 없는 사건이다. 해당 규칙은 저장된 사건 종류·실행 짝·적용 정상 기준을 검증한 뒤 Toby 조사 입력에 직접 연결한다. 시작·종료·측정 원문의 ID와 계산값을 `selected_rule_observation`으로 전달하며, 통계 이탈 자체를 물리적 원인으로 취급하지 않는다. Toby가 복원한 Run–End 상태와 백엔드 기록이 다르면 `native_pairing_disagreement`로 차이를 명시한다. 그 밖의 기존 오류·알람·ABORT는 원래의 독립 탐지 연결을 유지한다.

재분석 식별을 위해 `input_version=toby-native-input-v3`, `prompt_version=toby-v4-recorded-incidents-v2`를 사용한다. 공개 응답 스키마 버전(`context_version=toby-v1`)은 그대로다.

최초 검증은 저장 사건 대표 5종의 입력 재생과 `DRY_RUN`이었다. 이후 수행 시간·파라미터 편차, 정상 원문 삭제, 알람·중단·미종료·중복 실행·고립된 End를 실제 LLM으로 확인했다. 연동 성공과 모델 원인 판단 정확도는 별개이며 UI 화면 직접 검증·사내 LLM 재현은 별도다.

Toby는 저장된 사건 하나를 탐색하는 `explanation`을 담당한다. 기존 `selection` 4분류는 별도 계약이다. 요청 경로는 `POST /api/jobs/{job_id}/incidents/{incident_id}/analyses`, 본문은 `{"purpose":"explanation"}`이다. 접수는 202이고 같은 분석 ID로 조회·취소한다. 사건 ID 안에 원문 경로의 `/`가 있어도 처리한다.

## 입력 생성 변경: toby-native-input-v2

2026-11-05 작업 브랜치에서 미등록 오류 표식의 사건 연결과 시간/PM 미상 행의 분리 처리를 추가했다. 선택 사건의 기준점·시작이 불명확하면 `AI_INPUT_INVALID`로 중단하고, 주변 행만 불명확하면 `response.toby.input_quality`와 `limitations`에 원문 위치·관측 한계를 남긴다. 헤더 E의 의미를 자동 추정하지 않는다. 이전 v1 입력 생성과의 차이·필드·실제 호출 결과는 [파싱–Toby 보완](PARSER_TOBY_FALLBACK.md)을 따른다. 현재 prompt_version은 `toby-v4-input-quality-v1`이다. 아래 날짜별 기록은 당시 구현 이력이다.

### 탐색 기억 (2026-11-04)

공통 서비스 `analyze_incident_from_db`는 `search_ledger=True`를 기본 사용한다. 독립 Toby와 백엔드 소유 워커 모두 같은 서비스 기본값을 사용한다. 이전의 초기 입력+직전 결과에 더해 매 탐색 라운드에 다음을 보낸다.

- `SEARCH HISTORY`: 실제 요청 함수·인자·페이지·조회 요약·반환 ID와 짧은 모델 판단. 모델의 판단/조회 이유는 미확인 해석으로 표시한다.
- `SEARCH MEMORY`: 지금까지 실제 반환된 고유 원문과, PM/모듈/Step/실행/계측명/단위별 처음·마지막·최솟값·최댓값. 서로 다른 조건은 합치지 않는다. 직접 비교 도구의 결과는 해당 도구가 보고한 조건을 함께 보존하며 독립 검증한 정상 기준으로 취급하지 않는다.
- 대표 원문과 다시 열 수 있는 관측 ID. 단순히 요약에 ID가 있다는 이유만으로 원문 인용을 허용하지 않는다. 최초로 조회한 값과 실제 이상 시작 시점도 구분한다.

추가 요약 LLM을 호출하지 않고 코드로 집계한다. 매 라운드 이력은 기본 8,000자, 기억은 10,000자 안에서 구성한다. 필요하면 모델 해석/중복 정보/대표 원문 등을 줄이고 생략 수를 명시하며, 전체 trace와 실제 요청 원장은 비공개 결과에 유지한다. 모든 원문을 무제한 기억하는 구조는 아니다. 최종 분석에는 대표 원문을 앞에 배치하고 요약 이력도 전달한다. 실제 요청의 입력+예약출력 30,000토큰 검사는 계속 적용하며 문자 예산은 정확한 토큰 검사를 대신하지 않는다.

저장 계획에 `search_memory_version=observed-search-memory-v1`, `search_ledger=true`를 기록하고 prompt_version을 `toby-v4-role-contract-memory-v1`로 구분한다. 현재 context_version은 공개 검증 버전에도 사용되므로 기존 `toby-v1`을 유지했다. 공개 JSON 응답과 프론트 파일은 변경하지 않았다. 기억은 같은 분석의 라운드 사이에서 유지하며, 다른 작업이나 재기동 후 자동 대화 재개를 뜻하지 않는다. 과거 결과를 다시 분석하지 않는다.

검증: Toby 26개 테스트와 2개 하위 검사, 관련 BE 16개 테스트 통과. 실제 GPT-4o 단일 합성 장기 이력 사례에서 1라운드에 반환된 최초 이탈 원문은 2~5라운드 입력 전체와 최종 입력에 보존됐다. 모델 요청 7회, 입력 합계95,952/출력848토큰, 요청별 입력+예약출력 최대23,657이었다. 형식 교정은 없었고 직접 오류는 맞혔지만 최초 신호는 여전히 일반 대기 명령을 오선택했다. 미허용 시간 창 요청도1회 있었다. 기억 전달 성공과 원인 판단 정확도 개선을 구분한다.

해당 시험은 여러 Step에 걸친 monitor를 가정한 이전 합성 사례를 메모리 전후 비교용으로 재사용한 것이며, 실설비에서 그런 실행 수명이 확인됐다는 뜻은 아니다. Step별 Function 로그의 별도 실호출 평가는 아직 하지 않았다. 정상 비교의 Step 선택 문제도 이번 변경에서 수정하지 않았다.

### 관측 근거와 후속 검토 보완 (2026-11-04)

최종 후속 구현은 `prompt_version=toby-v4-observation-review-v2`이다. v1 실호출에서 후속 판단이 최초 단서를 다시 낮추는 문제를 확인해 관련 가능성 판단 지시를 정리했다. 기존 기억 버전과 공개 `context_version=toby-v1`은 유지한다. 조회에서 실제 반환한 원문·기억·조회 범위를 병렬 검토와 해당 검토의 재판정까지 전달한다. 조회로 발견한 앞선 실행도 명시적 공유 식별자가 있으면 검토 대상으로 추가하며, 관련 가능성의 최종 판단은 LLM이 한다. 이 연결은 물리적 인과관계의 증명이 아니다.

`get_normal_comparison`과 최종/후속 판단의 수치 비교는 각 이벤트의 Recipe·Step·모듈·계측명·단위를 사용한다. 한 Function에 여러 Step 이벤트가 섞이면 summary.step은 null이고 steps 및 각 비교 행의 step/step_id로 기준을 보존한다. 정상 표본이 없거나 부족하면 수치 이상을 만들어내지 않는다.

첫 신호 검증은 사건 연결과 비정상 관측 근거를 분리한다. 직접 오류의 지지 ID 또는 같은 실행이라는 사실만으로 일반 명령을 첫 이상 신호로 통과시키지 않는다. 근거가 부족한 첫 신호는 이미 인용된 관련 이상 관측 중 검증 가능한 것으로 교정하거나 null로 두고 원래 응답·교정 사유를 비공개 결과에 남긴다. 생소한 비정형 메시지는 별도 finding으로 설명한 모델 판단을 유지할 수 있지만 코드가 이상을 독립 확정한 것으로 표시하지 않는다. 관련 가능성과 물리 원인 미확정은 함께 표현할 수 있다.

후속 검토는 최대 8개 실행·실행당 대표 신호 6개·원문 80개/52,000자 안에서 구성한다. 선택된 신호·연결·복구 근거는 필수로 보존하고 선택적 문맥을 줄이며 생략 수와 미완료 범위를 남긴다. 필수 근거만으로 초과하면 `review_evidence_budget_exceeded`로 실패한다. 요약의 ID만으로 원문 인용은 허용하지 않으며 요청별 입력+예약출력 30,000토큰 검사도 유지한다.

최종 입력도 보호 원문과 기억 대표 원문을 필수로 보존한다. 그래프에 요약된 선택적 실행 경계 원문부터 줄여 ERROR가 상세 입력에서 사라지는 일을 막고, 필수 근거만으로 초과하면 `final_evidence_budget_exceeded`로 실패한다. 프롬프트의 신규 메시지 해석은 코드 검증과 별개다.

최종 회귀: Toby 37개 및 하위 2개, 관련 BE 16개와 API 계약 검사 통과. 실제 GPT-4o는 중간 실패를 포함한 전체 실행 6회(19요청)와 고정 근거 검토 1요청, 총20요청이다. 마지막 세 조건은 유효 인용3/3·직접 ERROR3/3·정답 첫 신호1/3이며, 두 건은 조회 없이 초기 입력에서 탐색을 종료했다. 복구 대조의 첫 신호 적중은 코드 교정 결과다. 고정 근거 검토에서는 최초 이탈과 관련 가능성을 유지했다. [전체 결과와 조건](TOBY_OBSERVATION_REVIEW_RESULTS.md)을 따른다. 전체30건 성능·실설비·설치본 검증을 뜻하지 않는다.

2026-11-02 사용자 요청으로 BE 트리→Toby 변환을 기본 경로에서 제거했다. 기존 변환 구현은 당시 회귀 비교를 위한 helper로 남아 있으나 실행 어댑터는 `native_bridge`를 사용한다. 작업 전체의 저장된 message/PM/시각/원문 위치를 파일·행 순으로 읽고 독립 실행과 공통인 `insert_event→reconstruct→detect`를 호출한다. 검색/판정 프롬프트는 바꾸지 않는다. 실제 사건은 BE 지정 근거와 동일한 원문(또는 내용·시각·PM·모듈이 같은 중복 기록)의 native 규칙 사건에 유일하게 연결한다. BE와 Toby 실행의 차이를 시간만으로 메워서는 안 된다.

정상 기준은 BE included 표본을 native Process에 매핑해 공통 `normal_baseline.from_databases`로 계산한다. 정상 표본 선택은 그대로 유지한다. 예전 평가의 정상96개와 현재 등록5개를 같은 입력이라고 주장하지 않는다. 저장 입력 계획·원장에 input_version을 남긴다. 원문 위치는 BE 경로/시각 문자열로 역변환한다. 원래 PM/message 보존·밀리초 시각이 전제이며 누락/충돌/매핑 불가/20만 이벤트 한도 초과는 실패한다. 운영 프로파일 전반의 동등성이나 정상 범위 정책의 동일성을 보장하지 않는다.

RB0_001에서 독립 실행 DB와 66,567 events·6,495 executions·11,388 readings의 모든 행이 일치했다. 같은 정상5표본의 통계·최초 프롬프트·13개 도구 요청 결과도 일치했다. 정상 기준 적용 실제 GMS gpt-4o API 재호출은48.842초에 completed였고 핵심4행/첫신호3행을 맞혔다. 이는 단일 합성 사례이며 기존30건28/30 성능 유지 검증이 아니다. 예전 입력 변환 경로의 호출 기록은 아래 이력에 보존한다.

이후 RB1과 과거 평가와 같은 사건의 RB2도 입력 대조·실제 API 호출을 마쳤다. 세 사건의 역할별 위치가 모두 정답과 일치했으며 조건·다른 사건을 선택했던 테스트의 구분은 [입력 동등성 평가](TOBY_INPUT_PARITY_RESULTS.md)를 따른다.

### 조건부 탐색 종료 검사 (2026-11-04)

`prompt_version=toby-v4-history-completion-v1`부터 종료 요청을 코드로 검토한다. 현재 버전은 재검토 응답의 전체 허용값과 Step별 비교 지시를 명시한 `toby-v4-history-completion-v2`다. 이미 입력에 나온 수치 이탈 중 사건의 ERROR·알람·지정 근거와 같은 실행이거나 충돌 없는 공유 식별자로 연결된 계열의 이력이 미확인이면 `finish`를 수락하지 않고 남은 라운드에서 LLM이 조회를 선택하게 한다. 초기 입력에 없는 정답 위치를 알려주거나 최소 호출 횟수를 강제하지 않는다. 식별자 연결은 조회할 이유이며 인과관계의 증명이 아니다.

`get_parameter_history(module, metric, cursor)`는 기록된 해당 공정 범위에서 사건 시각까지의 수치를 코드로 검사한다. 각 기록의 Step 정상 기준을 적용하고 식별자·단위를 구분하며, 식별자 부재 시 실행 인스턴스를 구분한다. 최초 이탈·직전 표본·범위 복귀·재이탈·최종 표본·극값을 요약하고 해당 원문을 기존 20줄 페이지 앞에 보존한다. 기준 부재는 unknown이고 수치가 정상 범위로 돌아온 것과 설비 복구는 다르다. 최대8계열의 요약만 제시하며 생략 수를 기록한다. 요약에만 있는 ID는 원문 인용 근거가 아니므로 필요한 원문을 추가로 열 수 있다.

`trace.finish_accepted`, `trace.completion_check`, 비공개 `search_completion`에 수락 여부·미확인 항목을 저장한다. 요청별 30,000토큰/기본5탐색라운드는 유지한다. 예산이 끝나도 미확인 항목이 있으면 결과 limitations에 남긴다. 공개 `retrieval_history.stopped_by_model`은 수락된 finish만 집계하며 기존 저장 결과의 필드 부재는 이전 의미로 읽는다. 공개 응답 형태와 프론트는 변경하지 않았다.

구현 회귀 Toby43개+하위2개, 관련 BE17개 통과. 실제 GPT-4o는 실패 포함4실행/21요청을 수행했다. 세 조건의 마지막 결과는 첫 신호3/3·직접 ERROR3/3·유효 인용3/3이며 복구 대조의 첫 신호는 백엔드 교정 결과다(후처리 전 LLM은2/3). Step별 실행에 관련성 설명 `NEEDS_REVIEW`1건이 남았다. 네 실행 모두 자발적으로 이력 도구를 호출해 finish 거절은0회였으며 차단 동작 자체는 회귀 테스트로 검증했다. 이전 일부 탐색 프롬프트와 조건이 다르므로 단일 구성요소의 성능 향상으로 해석하지 않는다. [실패를 포함한 결과](TOBY_HISTORY_COMPLETION_RESULTS.md)를 따른다.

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

`limitations`와 실제 호출을 합산한 `usage`는 response 공통 필드다. 키·프롬프트·원문 감사 원장은 HTTP로 반환하지 않는다. 조회 이력의 허용된 호출 인자에는 snapshot 정수 ID가 포함될 수 있으나 프론트 원문 이동에는 BE 문자열 이벤트 ID를 사용한다. 출처 모듈은 실제 고장 HW를 뜻하지 않는다.

최신 dev 프론트의 필드 표시 위치와 실제 Electron 검증은 [Toby 프론트 연결](TOBY_FRONTEND_INTEGRATION.md)을 따른다. 이 문서의 앞선 '프론트 미연결' 기록은 당시 상태다.

## 검증 의미

`validation.evidence_version=toby-v1`은 `schema/citations/roles/sources` 네 가지를 검사한다. `numbers/claims`는 `not_checked`이다. 이는 기존 evidence-v1의 의미 검증을 실행한 것처럼 표시하지 않기 위함이다. 인용 유효성이 원인 정답을 보증하지 않는다. 근거 강도도 확률이 아니다.

`findings[].incident_relation`은 사건과의 관계(`direct_log_link`, `plausible`, `not_established`, `unrelated`)이고, `recovery_status`는 복구 관측 상태(`recovered`, `not_observed`, `unknown`)이다. 모델이 두 필드를 모두 `recovered`로 쓴 경우에는 복구 상태를 보존하고 관계만 보수적으로 `not_established`로 정규화하며, 원래 잘못된 값과 정규화 경고를 비공개 감사 기록에 남긴다. 이는 복구 사실만으로 사건과 무관하다고 단정하지 않기 위한 처리다. 그 밖의 관계값 오류는 한 번 교정 재요청하고, 다시 잘못 오면 `INVALID_SCHEMA`로 공개를 막는다. 병렬 검토 이후에도 같은 필드 계약을 재검사한다.

Toby가 보낸 실제 프롬프트에 원문이 있었는지 확인하고, 답변의 모든 ID를 그 출처 목록과 대조하며, 최종 파일·행을 DB에서 재확인한다. 실패 결과는 completed로 표시하지 않으며 원본과 오류를 비공개 input_json에 보존한다. 요청 접수와 완료 시 사건/정상 기준 스냅샷을 재확인한다.

## 실행과 저장

`TobyProvider`를 `create_app(..., analysis_provider=provider)`에 주입한다. 프로세스별 별도 Toby 스냅샷으로 실행하므로 전역 사용량이 다른 분석과 섞이지 않는다. 취소·시간 초과 시 소유한 자식 프로세스를 종료하고 임시 원문 파일을 정리한다. DB 트랜잭션을 연 상태로 모델 호출하지 않는다. 중복 요청은 기존 분석 ID를 포함한 409다.

제공자는 `base_url/model/count_tokens/tokenizer_version/rounds`를 서버 구성에서 받는다. `count_tokens(model,messages)`는 매 모델 호출 전 입력 토큰을 추정한다. 현재 표준 제공자는 모델에 관계없이 GPT-4o 인코딩·프레이밍을 적용하고, 그 추정 입력과 예약 출력의 합이 30,000을 넘으면 worker가 요청을 막는다. 다른 모델의 실제 토큰 수·채팅 포맷과 다를 수 있으므로 서버 한도 준수는 보장하지 않는다. 제공자가 없으면 기존처럼 AI_UNAVAILABLE이다. 독립 CLI는 기존 `GMS_API_KEY`/`OPENAI_API_KEY` 환경 인증을 유지한다. 데스크톱 연결은 아래 비공개 파이프 경로를 사용한다.

이 API의 초기 검증 당시 표준 기동 제공자·전체 로그 실행기는 후속이었다. 이후 자동 실행기 검증은 [전체 경로](TOBY_JOB_PIPELINE_RESULTS.md), 최신 표준 기동 연결은 아래 기록을 따른다.

### 표준 데스크톱 기동 연결 (2026-11-04)

- `ai/toby/provider.py:create_providers(connection)`가 `analysis_provider`를 반환한다. 시작 시 네트워크를 호출하지 않으며 명시적 사건 설명 요청 때만 Toby를 실행한다. -202 후속은 같은 factory에 별도 `proposal_provider`를 추가한다([프로파일 제안](PROFILE_PROPOSALS_API.md)). 프로파일 요청은 Toby 사건 탐색을 실행하지 않는다.
- 사용자가 설정한 OpenAI 호환 서버의 모델 ID를 그대로 요청에 사용한다. 모델 계열 제한은 없다. 입력 예산은 모든 모델에 GPT-4o `tiktoken` 인코딩과 채팅 프레이밍 128토큰 여유를 적용한다. 사내 모델에서는 추정치이므로 실제 토큰 수와 30,000토큰 제한 충족을 보장하지 않는다. 운영 전 서버 응답 `usage`와 한도 초과 동작을 검증해야 한다.
- 토크나이저는 첫 분석 시 지연 로딩한다. 오프라인 배포는 해당 인코딩 캐시도 사전 준비해야 한다. `tiktoken==0.14.0`과 전이 의존성을 BE 개발/런타임·Windows 해시 잠금 파일에 반영했다. 이 변경만으로 설치본 검증이 완료된 것은 아니다.
- Electron safeStorage 파일 → main → BE bootstrap stdin → Toby worker stdin으로 키를 전달한다. 요청별 ContextVar에만 보관하고 argv·환경 변수·스냅샷 JSON·결과 DB·감사 원장에 쓰지 않는다. 빈 키 설정은 인증 없는 호환 서버의 `EMPTY`로 처리하며 이전 CLI 환경키를 우연히 가져오지 않는다.
- Windows/Python 3.11: BE 기동/연결/조회39개, Python·Electron 번들 목록 경계10개 통과. 실제 키가 워커의 HTTP 헤더에만 전달되는 경로는 로컬 모의 서버로 검증했다.
- 실제 Electron 화면에서 합성 RB0(66,567이벤트, 정상5표본을 적용한 기존 작업 복사본)의 분석 버튼으로 `gpt-4o` 호출·저장·재조회·원문 이동까지 완료했다. 새 분석 `e7b7beab45803b8a174b962cd2bb6243`, 모델3회/도구2회, 입력19,399·출력467토큰. 별도 키 저장 화면(-278)은 구현하지 않았으며 테스트가 암호화 설정을 준비했다. 실제 설비·설치본 성능 검증은 아니다.

## 사용자 판단과 원문 조회

완료된 `toby-v1` 분석은 `schema/citations/roles/sources` 통과 시 해당 분석 ID로 확인·관련 없음·메모를 남길 수 있다. `numbers/claims=not_checked`를 기존 버전의 실패로 취급하지 않는다. Toby 원인 설명은 기존 4분류를 반환하지 않으므로 `classification_override`는 허용하지 않는다. 실패하거나 검증을 통과하지 않은 분석은 판단 대상으로 승인하지 않는다.

실행 상세 API는 원문 경로가 포함된 실행 ID도 받는다. 타임라인은 DATA/BE 계층 모듈의 필드별 `metadata_refs`와 기존 평탄 참조 배열을 모두 읽는다. 이 호환 처리는 실행 관계나 원인을 새로 추정하지 않는다.

## 2026-11-02 호출 검증

저장된 합성 로그를 실제 GMS `gpt-4o`로 호출했다. RB0 기준 미지정 조건은 접수→완료→저장/재조회 9.273초, RB1은 8.186초였다. RB0에서 정상 SUCCESS 실행 5개로 정상 기준 등록 API를 호출하고 별도 작업 스냅샷에 적용한 조건은 47.518초에 완료됐다. 모두 출처·역할 참조 검증은 통과했으나, 기준 적용 RB0의 첫 신호는 정상 밸브 명령 줄을 선택했다. 핵심 가스 오류 위치 적중과 첫 신호 오선택을 구분한다. 동일 로그의 반복 소수 호출이며 성능 향상 실험이나 실제 설비 검증 결과가 아니다. 로컬 토큰 계산은 gpt-4o 인코딩과 보수 여유분을 사용했으며 사내 서버 tokenizer 검증은 별도다.

RB2 미종료 사건 호출은 11.999초에 `AI_RESPONSE_INVALID`로 실패했다. 최종 입력 원문에 없는 ID를 마지막 관측 위치로 반환해 `INVALID_ROLE_OUTPUT`으로 차단됐다. 잘못된 ID를 공개하거나 마지막 정상 관측을 오류 원인으로 채워 넣지 않는다. 이 사례의 조회 범위·원문 보존과 최종 판단은 추가 점검 대상이다.

모든 호출의 `usage` 합계가 30,000을 넘는 것과 개별 요청의 Context 한도 초과는 다르다. 한 사건을 여러 번 호출한 누적 사용량과 요청별 입력+예약 출력을 별도 기록한다. 정상 기준 적용 호출의 소요시간에는 실험용 작업 복사·기준 준비도 포함되어 있어 모델 속도 비교에 사용하지 않는다.

Python 배포 빌더와 Electron 사전 검사 양쪽의 ai/toby 파일 목록을 일치시켰다. 두 검사 간 목록 일치·Toby 모듈 누락 거부를 포함한 패키징 경계 테스트 10개와 FE bridge 단위16개를 통과했다. 설치파일 재생성·설치·화면 조작 결과는 아니다.

추가5건 호출 중 S1_001/RM_001에서 Toby의 병렬 검토 후 findings에 추가되는 `counter_event_ids`와 `relation_reason`을 응답 모델이 거부하는 연결 결함을 확인했다. 두 필드를 명시적으로 계약에 추가하고 반증 ID도 BE 문자열 ID로 매핑·출처 검증한다. FE는 연관성 설명과 반증/복구 원문 링크를 표시한다. 알 수 없는 필드를 무조건 허용하거나 버리는 방식으로 처리하지 않는다. Toby 프롬프트·입력·판정 로직은 바꾸지 않았다. 기존 저장된 응답에서 두 필드가 없으면 빈 반증 목록/null 설명을 사용한다.
# 편차 사실과 원인 설명 분리 (2026-11-09)

로컬 미커밋 후속 계약. 기존 필드는 유지하고 `toby.selected_observation`(nullable)을 추가한다. 기존 저장 결과와 ERROR/알람/미종료 사건은 이 필드가 없거나 null이어도 읽는다. 수행 시간/파라미터 편차의 새 분석에만 사용한다. 모델/프롬프트 버전은 `toby-v4-selected-observation-v1`이다.

- `rule_id`, `baseline_id`, `baseline_version`: 선택한 사건과 승인 기준 식별자. 정상 표본 원문이 삭제돼도 저장된 기준과 사건 계산을 사용한다.
- `metrics[]`: 코드가 만드는 관측 사실. `item_id`, `target`, `occurrence`, `comparison_scope`, `unit`, `observed`, `baseline_mean`, `baseline_lower/upper`, `change_percent`, `readings`, `summary`, `evidence_event_ids`, `evidence_truncated`를 포함한다. 모델이 수치를 다시 작성하지 않는다. duration의 값과 평균은 ms, `change_percent`는 %다. 파라미터는 Function 실행 평균이며 단일 순간값의 허용 범위로 해석하지 않는다. exact duplicate 값/근거만 중복 제거한다.
- `explanations[]`: LLM이 반환하는 `item_id`, `status(log_supported|possible|unknown)`, `deviation_role(possible_cause|possible_consequence|undetermined)`, `explanation`, `supporting_event_ids`, `counter_event_ids`. 각 metric에 정확히 하나가 필요하며 status는 **이탈 존재가 아니라 그 이유에 대한 설명 근거**다. 중단으로 짧아진 시간은 중단의 결과일 수 있다. unknown은 undetermined와 함께 반환한다.
- 계산 근거와 설명 근거를 분리한다. 원인 설명에 계산 경계 ID를 반복해서 쓰도록 강요하지 않는다. 설명은 해당 `item_id`를 참조하고, 이유를 뒷받침하는 다른 원문을 인용할 수 있다. 모든 인용은 최종 입력에 실제 제공된 원문 ID여야 하며 API에서는 원래 파일/행의 이벤트 ID로 변환한다.
- 파라미터 설명이 이탈 측정 원문만 인용하면서 원인 가능성을 주장하면 한 번 수정 요청한다. 여전히 같은 방식이면 계산 사실은 유지하고 설명을 원인 미확인으로 낮추며 이전 설명은 비공개 감사 기록에 보존한다. **한 측정 행에 원인까지 함께 적힌 경우에도 보수적으로 미확인 처리할 수 있는 한계**가 있다. 이것은 실제 인과관계의 자동 판정이 아니다.
- 선택 편차의 원인 상태/후보는 해당 설명과 일치시킨다. 다른 ERROR는 기존 `findings`/`sources`에 유지하되 편차를 설명하는 근거와 연결되지 않은 후보는 그 편차의 원인 후보로 승격하지 않는다. 근거가 유효하다는 것만으로 설명이 정답이라고 보증하지 않는다.
- `items_truncated`/`evidence_truncated`는 제공 범위의 제한이다. 입력 항목의 원문을 보호하고 필수 근거로도 예산을 넘으면 기존 예산 오류를 반환한다. 새 근거를 넣기 위해 기존 원인을 임의로 삭제하지 않는다.

화면에는 기존 조사 위치/조회 기록과 함께 `확인된 편차` → `편차가 생긴 이유` → 지지·반증 근거를 표시한다. 이전 완료 결과에 새 필드를 소급 채우지 않으므로 재시작 후 새 분석이 필요하다.

입력 버전은 `toby-native-input-v5-deviation-batches`, 프롬프트는 `toby-v4-deviation-batches-v1`이다. 편차 12개 이하는 기존 경로, 그 이상은 최초 최대 8개 + 추가 최대 8개씩 설명한다. 추가 요청은 교정을 포함해 최대 6회이며 모든 편차를 무제한 분석하지 않는다. `selected_observation.batch_summary`와 `explanations[].review_status`로 검토·미검토·실패·표시 수를 구분한다. API 표시 최대 500항목/항목·설명 직렬화 350KB이며 전체 계산값은 기존 사건에 보존한다. 사건 카드를 합치지 않고 추가 묶음으로 대표 원인을 재선정하지 않는다. [정확한 제한·수치 이력 요약·검증](TOBY_DEVIATION_BATCHES_2026-11-09.md)을 따른다. 아래 버전은 구현 이력이다.
## AI 오류 안내 보강 (-576, 2026-11-13)

저장된 AI 실패는 인증(401)·접근 권한(403)·주소 이동·토크나이저 다운로드/캐시 권한 등을 구분한다. 검토된 오류 코드·문장만 노출하며 원시 모델 응답·예외 메시지는 저장 오류와 복사 상세에 포함하지 않는다. 기존 분석 API/DB 구조는 유지한다. [코드·표시 계약과 검증](AI_ERROR_DIAGNOSTICS.md).
