# Toby 사건 원인 설명 API

Toby는 저장된 사건 하나를 탐색하는 `explanation`을 담당한다. 기존 `selection` 4분류는 별도 계약이다. 요청 경로는 `POST /api/jobs/{job_id}/incidents/{incident_id}/analyses`, 본문은 `{"purpose":"explanation"}`이다. 접수는 202이고 같은 분석 ID로 조회·취소한다. 사건 ID 안에 원문 경로의 `/`가 있어도 처리한다.

## 응답 계약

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
