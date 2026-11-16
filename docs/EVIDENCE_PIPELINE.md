# 사건 근거 패키징·응답 검증 (-85)

2026-10-29 · Python 3.14.10 · dev 39f7721의 -79 위에 구현. HTTP 연산은 31/40개로 유지한다. 실제 AI 모델·tokenizer·의미 검토 제공자는 기본 runtime에 없으며 설정으로 AI를 허용해도 제공자가 없으면 503 AI_UNAVAILABLE이다. 합성 제공자 검증을 실제 모델 품질로 표시하지 않는다.

## 입력 범위와 정상 기준

AnalysisContext는 저장 incident_evidence, 사건 실행과 가장 가까운 Process의 관측 상태·duration·metrics, 작업에 적용된 정상 기준을 읽는다. 임의 외부 URL·파일 검색이나 다른 사건 검색을 추가하지 않는다. 관련 실행·전환점 검색 확장은 -77/-84의 저장 근거 생성과 연결할 후속이다.

정상 기준은 Process.baseline_id와 작업 생성 당시 config.baselines의 동결 선택이 일치해야 한다. PM·recipe·PROC/POST·profile_version·rules_version을 대조한다. baseline_execution.included=1인 완료 full 작업의 호환 Process만 표본으로 허용하며 대상 Process 자체를 정상 표본으로 사용할 수 없다. item.sample_refs는 그 포함 실행 또는 자식의 실제 저장 이벤트/시작·종료여야 한다. 파라미터 항목(-186)은 포함 표본 공정의 Run~End 시각 안 param 줄도 허용한다(Function은 공정의 자식이 아니라 시각으로만 연결). 제외 표본·다른 기준·다른 recipe의 원문을 가져오지 않는다. 기준이 적용되지 않았으면 baseline=null이다. -372: 경고 뒤 지운 표본 분석(metrics가 인용하지만 저장 작업에 없는 job_id)은 `baseline.deleted_sample_jobs`로 보내고 그 인용·원문은 뺀다. 기준 값은 그대로 쓰며, 표본이 모두 지워졌으면 included_samples·evidence가 빈 채로 적용한다.

기존 normal_baseline.metrics_json의 {rules_version,items}를 읽고 통계를 재계산하지 않는다. 계산 엔진(-80)과 정상 기준 API(-81)는 후속이다. 기준 관계는 최대 200개, 항목 200개, 고유 표본 원문 1,000개, 기준 JSON 1 MiB로 제한한다. 고유 표본 원문 1,000개는 거절 조건이 아니다(-608): 항목마다 `1,000 ÷ 항목 수`개까지 앞에서부터 담는다(통계는 모든 값으로 계산된 그대로). 기준을 만들 때 센서 항목은 인용을 400개까지 저장해, 센서 5종 기준(1,264줄)이 AI 해석에서 통째로 거절됐기 때문이다. AI 해석(Toby)은 통계만 모델에 보내고 인용 목록은 보내지 않는다. 기준 근거를 거절할 때는 걸린 검사를 `baseline.check` 상세와 문장으로 구분한다(`api/evidence_repository.CHECKS`). 같은 이벤트를 여러 항목이 참조하면 출처·파일·행·시각이 일치해야 한다. 불일치는 409 BASELINE_SCOPE_MISMATCH다.

## 실제 전송 입력

EvidenceAnalysisProvider는 사건 trigger/boundary를 필수 원문으로 보존하고, 나머지 저장 근거와 허용 정상 표본을 순서대로 선별한다. trigger/boundary가 없으면 첫 사건 근거가 필수다. 동일 (job_id,event_id)는 역할이 여러 개여도 한 이벤트로 센다.

| 내부 기록 | 내용 | 원문 인용 |
| --- | --- | --- |
| retrieved | 범위 검사를 통과해 조회한 ID | 조회만으로 허용하지 않음 |
| included_raw | 전체 EventRecord와 역할을 실제 프롬프트에 넣은 근거 | 허용 |
| included_summary | 원문 없이 이벤트 유형별 개수와 ID만 전달한 근거 | 불가 |
| excluded | raw/summary 예산에서 빠진 ID와 token_budget 사유 | 불가 |
| visible_event_ids | included_raw의 고유 ID와 정확히 같은 집합 | 허용 범위 표시 |

raw·summary·excluded는 retrieved를 중복 없이 분할한다. 기준 통계와 raw 인용을 구분하며 baseline.items의 sample_refs에 ID가 있어도 included_raw에 없으면 raw Citation으로 사용할 수 없다. 현재 summary는 개수·ID만 제공한다. 반복 파라미터 최소/최대 요약이나 최적 Evidence Recall을 구현했다고 주장하지 않는다.

모델에 보낼 system/user 메시지 전체를 구성한 뒤 제공자의 정확한 tokenizer로 계산한다. 시스템 안전 지시·템플릿·직렬화된 전체 입력을 포함해야 한다. 생성 호출은 계산한 메시지를 그대로 받는다. 어댑터가 출력 스키마·도구·접두 메시지 등을 추가하면 그 전체 비용도 같은 counter에서 계산해야 하며 숨겨진 추가 입력은 계약 위반이다. 문자 수 기반 운영 대체값은 없다.

입력+예약 출력은 30,000토큰 이하, 기본 출력 예약은 1,200이며 서버 제공자 구성에서 변경할 수 있다. max_evidence_lines는 실제 raw 고유 이벤트 수에 적용한다. 필수 원문을 한도 안에 넣지 못하면 413 EVIDENCE_BUDGET_EXCEEDED다. 선택은 보수적인 prefix 탐색이며 최종 입력도 다시 계산한다. 실제 usage는 제공자가 반환한 값만 저장하고 없으면 null이다.

plan fingerprint는 전체 문맥, 선별 집합·순서, 실제 프롬프트, 모델·prompt/tokenizer/reviewer/context/rules 버전, 적용 기준·포함 표본, 출력 예약·입력 계산값에 묶인다. JSON 객체 키 순서에는 안정적이다. 접수와 완료 게시 직전에 저장 출처가 바뀌지 않았는지 재검사한다. 접수한 provider 인스턴스를 보존해 실행 중 구성 교체로 모델이 바뀌지 않게 한다.

사건 원문 조회는 최대 1,000개/문맥 1 MiB, 읽기 snapshot 2초를 지킨다. 정확한 prompt·선별 장부·원본 문맥을 함께 보존하는 ai_analysis.input_json은 최대 4 MiB다. 전체 로그 폴더나 키는 넣지 않는다. 일반 API에는 prompt·장부·원본 JSON을 내보내지 않는다.

## 공개 DTO와 코드 검증

CitedText는 text/evidence_refs에 statistic_refs·measurements·states를 추가한다. raw 참조와 통계 참조 중 하나 이상이 필요하다. 기존 raw 문장은 그대로 사용할 수 있다. 통계 문장은 빈 evidence_refs와 명시적 statistic_refs를 사용할 수 있다. 최종 response에는 사건 raw 인용이 최소 하나 있어야 한다.

- statistic_refs: baseline_id/key/occurrence로 적용 기준 항목을 지정한다.
- measurements: event_parameter(파라미터 index), incident_metric(path), execution_metric(execution_id/path), baseline_statistic(항목/field) 중 하나로 값·단위를 선언한다.
- states: execution_id와 pairing_status/end_status/duration_method의 실제 관측값을 선언한다.

서버는 included_raw의 job/event ID, source_file·line_no·Timestamp를 대조한다. .5와 .500000처럼 같은 시각 표현은 허용하고 응답에는 저장된 원형을 돌려준다. 유효한 동일 이벤트의 source_root 오류만 서버 출처로 교정하고 비공개 conflict 장부를 남긴다. 잘못된 이벤트 ID·다른 작업·다른 파일·행·시각은 교정하지 않는다.

수치는 finite Decimal 동등성으로 비교하고 단위도 정확히 대조한다. 반올림·단위 변환·미관측 duration을 0으로 바꾸는 것을 허용하지 않는다. 문장에 있는 수치도 선언값과 대조하며 검증된 시각·행·식별자 숫자는 계산 수치와 구분한다. 실행 상태 선언은 원래 관측을 덮어쓸 수 없다. 이 검사는 선언된 수치/상태의 출처 검사이며 자연어의 모든 의미를 증명하는 검사는 아니다.

## 문장 의미 검토와 완료 게시

observed_facts·suspected_points·selection_reason·limitations·next_checks의 각 항목에 대한 ClaimAssessment가 빠짐없이 한 개씩 필요하다. 요청에 고정된 review_version과 같아야 한다. supported가 아니거나 physical_cause_assertion=true인 항목, 누락·중복 검토가 있으면 완료를 거부한다. 검토 어댑터는 정확한 입력·응답·항목 목록으로 의미와 인과 타당성을 평가해야 하며 무조건 passed를 돌려주는 구현은 운영 제공자가 아니다. 별도 원격 검토를 한다면 숨겨진 비예산 AI 호출로 처리하지 말고 별도 예산/usage 계약을 먼저 정의해야 한다.

completed는 schema/citations/numbers/claims 모두 passed이고 evidence_version=evidence-v1인 경우만 공개한다. 선택 목적은 classification·selection_reason·사건 raw 선택 근거가 필요하고 explanation의 classification은 null이다. 실패·취소는 response=null이다. 검증 과정의 전체 reviews/conflicts는 비공개 validation_json에 남기며 공개 validation에는 단계 결과·버전·conflict_count·시각만 제공한다.

과거 2개 단계만 통과한 stored completed는 DB 원본을 바꾸지 않고 조회에서 failed/REVALIDATION_REQUIRED·response=null로 투영한다. 사건의 최신 AI 분류에서도 제외한다. 새 analysis_id로 재요청해야 한다. 기존 원본을 삭제하거나 새 검증을 통과한 것으로 간주하지 않는다.

## 확인 범위와 남은 연결

합성 HTTP/SQLite 테스트는 exact prompt 전달, 토큰·줄 경계, 제외 표본/summary-only 인용 거부, 시각 원형·출처 교정, 숫자·단위·실행 상태 변조, 의미 검토 누락/허위 원인 거부, 과거 결과 차단을 확인한다. OpenAPI·예시·생성 TypeScript 및 실제 Windows Python 번들의 bridge 저장 응답 조회도 함께 검증한다.

실제 AI 모델/tokenizer/reviewer 정확도·비용·Evidence Recall, 실제 -77/-80/-84 출력과의 통합, 결과 화면 연결과 목표 PC 검증은 남는다. 제공자 주입 인터페이스와 실패 경계가 준비됐다는 의미이며 실제 설비 원인 분석 품질의 인수 완료는 아니다. [요청형 API](ANALYSES_API.md), [P2 결정](requirements/P2_INTEGRATION_DECISIONS.md), [BE 현황](BE_IMPLEMENTATION_STATUS.md)을 함께 본다.

-192의 [실제 사건·AI 근거 연동](INCIDENT_INTEGRATION.md)은 실제 DATA/BE 2 결과로 만든 사건에 이 경로를 적용한다. 합성 vocabulary/tokenizer/응답 제공자로 전송 프롬프트·저장 metrics·파일/행/Timestamp와 작업 경계를 대조하며, 실제 AI 모델 품질을 검증한 결과는 아니다.
