> 사용자 제공 참고 자료 전재 · 2026-10-27 · 원본 SHA-256: ca5dfda764d9c77d54dafbfbad919510dadba9c9874826c54142ec72b38d5973
> 원문의 구현 제안·실험 보고와 실제 서비스 구현을 구분한다. 저장소 연동 결정은 [P2_INTEGRATION_DECISIONS.md](../requirements/P2_INTEGRATION_DECISIONS.md)를 따른다. 관련 실험 보고서 링크는 파일 미제공으로 텍스트로 표시했다.

# P2 사건 원인 분석 설계 및 API 계약 초안

작성일: 2026-10-27 · 상태: **구현 제안**. 아래 REST 경로와 JSON은 아직 구현된 API가 아니다.

## 1. 적용 범위와 실험 근거

P2는 **규칙이나 화면에서 이미 지정한 사건 하나**를 받아, 관련 로그를 찾아 핵심 오류의 관측 위치, 중단 전파, 엔지니어가 확인할 지점을 설명하는 방식이다. 하루치 모든 SUCCESS 공정에서 새 특이사항을 발굴하는 기능은 이 문서의 범위 밖이다. 선행 징후를 별도 결과로 찾는 확장도 현재 보류한다.

현재 실험 구현은 `rb_scale_experiment.py`의 전체 로그 사건 검색과 `rb_prompt_boundary_experiment.py`의 P2 프롬프트를 결합한다. 파일 전체를 LLM에 보내지 않는다.

**실험과 서비스 설계는 구분한다.** 현재 실험은 중단 또는 미종료 Process가 하나뿐인 합성 사례에서 시간 구간을 고르고, 오류·알람과 같은 파일의 인접 원문에 점수를 주어 선별했다. 부모·자식 `execution_id`를 따라 원문을 검색하는 로직, 여러 사건 중 `incident_id`로 선택하는 로직, 다른 PC의 시계 차이를 보정하는 로직은 이 실험에서 검증하지 않았다. 아래 실행 계층 검색은 서비스 구현안이다. 1차 범위는 멘토가 권장한 **PM PC 한 대의 로그**다.

```text
정규화된 하루 로그
  → 규칙이 찾은 중단/미종료 Process 선택
  → 해당 실행·시간대의 관련 이벤트 검색
  → 핵심 오류·알람·실행 경계 원문과 정상 비교를 제한된 크기로 구성
  → 코드가 관측한 종료 상태와 기록 끝을 추가
  → LLM 1회 호출로 사건 유형·근거 ID·설명 반환
  → 인용 ID를 원본 파일·줄에 연결하고 모순을 검증
```

### 현재까지 확인된 성능

| 합성 평가셋 | 유형 | 핵심 근거 이벤트 ID | 원본 출처 검증 후 모듈 |
|---|---:|---:|---:|
| RB0·RB1·RB2, 대용량 배경 로그 6건 | 6/6 | 6/6 | 6/6 |
| S1·S2·S5, 다른 중단 시나리오 6건 | 6/6 | 6/6 | 6/6 |

두 집합은 **같은 합성 생성기**에서 나왔다. RB는 배경 로그를 약 10배 늘린 사례이고, S1·S2·S5는 다른 중단 유형이다. 실제 설비 로그 정확도나 물리적 고장 원인 추론 성능으로 해석하지 않는다. RB2 두 건에서는 LLM의 `cause_visibility` 값과 본문 설명이 어긋났다. 따라서 서비스 응답에서 관측된 오류·기록 상태와 실제 물리 원인의 확인 여부를 분리한다.

## 2. P2가 실제로 LLM에 주는 정보

| 묶음 | 내용 | 목적 |
|---|---|---|
| 사건 기준점 | 선택된 Process의 Run 이벤트, ABORT/미종료 상태, Recipe | 다른 웨이퍼·Process와 혼동 방지 |
| 실행 원문 | 사건 구간에서 선별한 Sequence·Submodule 이벤트의 ID, 시간, 원문, 파일·줄 | 직접 오류, 관련 알람, Run/End 전파 확인 |
| 정상 비교 | 같은 Recipe의 완료된 정상 실행 수와 Step 수 등 비교 요약 | 현재 실행에서 달라진 부분 해석 |
| 코드 관측 경계 | Process 시작·종료 이벤트 ID, 종료 상태, End 없는 Function Run, 제공된 파일의 마지막 이벤트 | ABORT와 기록상 미종료를 구분 |
| 출력 지시 | `first_observed_source`와 `next_checks`를 분리하고 인용 ID를 요구 | 원문 출처와 다음 점검 위치 혼동 방지 |

현재 A0 계열 Context의 정상 비교는 **정상 실행의 통계·요약**이다. 정상 실행 원문을 추가 검색해 붙이는 전략은 P2의 검증된 필수 구성요소가 아니다. P2의 수집 경계는 **분석에 제공된 파일 기준**이다. End가 없다는 사실만으로 PC 강제 종료나 HW 고장을 확정하지 않는다.

LLM 입력은 30,000토큰 한도에 맞춰야 한다. 이 한도는 **입력과 출력을 합친 값**이며, 실험은 출력 상한 1,200토큰과 사전 입력 예산 검사를 사용했다. 운영에서는 실제 토크나이저/API `usage`로 확인하고, 예산 초과 시 근거 우선순위에 따라 재선별해야 한다.

## 3. 로그에서 결과까지 필요한 통합 처리 흐름

아래는 백엔드와 데이터 처리를 나누지 않은 **하나의 처리 계약**이다. 현재 실험 코드에서 수행하는 것과 서비스에서 추가로 필요한 것을 구분했다.

1. **파일을 수집하고 공통 이벤트로 만든다.** 선택한 PM·기간의 다중 파일을 읽어 시간순으로 정렬하고 `event_id`, `timestamp`, `module/submodule`, `function`, `status`, `message`, `parameters`, `source_file`, `line_number`, `parse_status`를 저장한다. Sequence와 상세 파일에 같은 논리 이벤트가 중복되면 두 원문 위치를 보존한다. `event_id`는 분석 작업 안에서 안정적이고 유일해야 한다. 원문이 모호하면 파싱 신뢰도와 미해석 상태를 남긴다.
2. **실행과 사건을 만든다.** Run–End 짝으로 Process→Step→Function의 `execution_id`를 만들고 `SUCCESS`, `ABORTED`, `END_NOT_RECORDED` 등 **관측 상태**를 기록한다. 기존 규칙의 오류·알람·미종료 후보를 `incident_id`로 묶는다. 같은 시간에 여러 Process가 겹치면 시간 범위만으로 귀속시키지 말고 실행 관계·파일·모듈 정보를 함께 사용한다. 연결을 추정했다면 확인된 연결과 구분한다.
3. **사건 하나의 근거를 조회한다.** `incident_id`가 가리키는 실행의 시작·종료, 직접 ERROR, 알람, 하위 Function의 Run/End, 관련 상위 ABORT, 요청값·측정값·재시도·복구 기록을 모은다. 같은 시간대 타 모듈 알람도 후보로 보되 시간상 가까움만으로 원인이라 단정하지 않는다. 현재 RB 실험은 ABORT 또는 열린 Process가 **하나만 있는 사례**에서 자동 선택했다. 실제 서비스는 사건 ID로 명시적으로 선택해야 한다.
4. **정상 비교와 기록 경계를 붙인다.** 같은 Recipe·PROC/POST·Step의 승인된 정상 기준을 조회하고 표본 수·버전을 함께 제공한다. 기준이 없으면 `null`로 두고 분석한다. Process의 실제 종료 기록 여부, 열린 Function Run, **제공된 파일의 마지막 시각**을 코드로 계산한다. 로그 기간이 진행 중이거나 파일 수집이 미완료라면 단순 미종료와 `LOG_CUTOFF`를 구분하도록 수집 완료 상태도 필요하다.
5. **토큰 예산에 맞게 입력을 구성한다.** 실행 개요와 종료 상태는 항상 남기고, 직접 오류·알람·열린 Run·그 전후 핵심 원문을 우선한다. 같은 Function의 시작부터 종료까지 필요한 요청·응답·측정·복구 원문을 선별한다. 반복 원문은 요약하되 사용한 `event_id`와 실제 파일·줄을 잃지 않는다. 포함·제외한 이벤트 수와 최종 `visible_event_ids`를 기록한다. 핵심 근거를 담을 수 없으면 조용히 잘라내지 말고 검색 범위를 줄이거나 실패 상태를 반환한다.
6. **LLM에 한 번 분석시킨다.** 사건 유형(`DIRECT_ERROR`, `ALARM_ONLY` 등), 첫 직접 관측 출처의 **이벤트 ID**, 관련 이벤트 ID, 관측 사실, 해석, 한계, 추가 확인 위치를 구조화 JSON으로 받는다. 기존 P2 실험의 `LOG_CUTOFF` 출력은 서비스에서는 `END_NOT_RECORDED` 관측 상태와 별도의 기록 중단 의심 여부로 분리한다. LLM이 쓴 모듈명은 잠정값으로 취급한다. 복구된 경고를 미해결 장애로 바꾸거나 로그에 없는 물리 원인을 단정하지 않도록 지시한다.
7. **결과를 검증·저장한다.** 모든 인용 ID가 실제 LLM 입력 원문에 있는지 검사하고, 첫 출처 ID의 원본 `source_module`·파일·줄을 서버 데이터에서 확정한다. 이후 중단된 모듈은 `affected_executions`로 분리한다. 인용 ID가 잘못됐거나 출처가 모호하면 `unresolved`로 두며 임의로 원인을 만들어 보정하지 않는다. 유형·ID·서술 간 충돌은 검토 표시를 남긴다. 원본 LLM JSON, 검증 결과, 모델·프롬프트·파서·정상 기준 버전을 함께 보존한다.

### 사건 검색 범위와 선별 우선순위

서비스 검색은 고정된 `사건 시각 ±30초`만 사용하지 않는다. `incident_id → execution_id → parent_execution_id`로 해당 Process와 Step을 찾고, **관련 Function의 Run 시각부터 사건 종료 또는 관측된 기록 끝까지** 조회한다. 요청값이 오류보다 몇 분 먼저 기록돼도 같은 실행에 속하면 후보가 된다. 다른 모듈의 알람은 실행 트리 바깥에 있을 수 있으므로 같은 PM의 사건 전후 시간 검색을 별도로 수행한다. 두 검색 결과를 이벤트 ID로 합치고 중복 원문 위치는 함께 보존한다.

| 검색 묶음 | 조회·선별 기준 | Context 처리 |
|---|---|---|
| 사건 지정 근거 | 규칙 후보가 인용한 직접 ERROR·알람·미종료 Run ID | **필수 원문**. ID·시각·원본 위치를 그대로 보존 |
| 실행 경계 | 선택된 Process/Step/Function의 Run·End, 종료 상태, 관련 자식과 상위 ABORT | **필수 경계**. 자식 실행 전체는 개요로 보이되 상세 원문은 관련성에 따라 선택 |
| 사건 실행 내부 | 같은 Function의 시작부터 사건 종료까지 요청값, 측정값, 응답, 재시도, 복구 여부 | 높은 우선순위. 시작 요청과 오류 직전·직후 변화 지점을 먼저 보존 |
| 같은 Step의 다른 실행 | 사건 시각 이전의 직접 오류·알람·상태 변화 | 높은 우선순위. 실행 연결 여부와 시간상 연관만 있는지를 구분 |
| 같은 PM의 다른 모듈 | 사건 전후 선행 알람·상태 변화 | 후보로 수집. 시간상 근접만으로 인과관계를 확정하지 않음 |
| 앞선 Step과 정상 기준 | 앞선 Step의 종료·경고 요약, 같은 Recipe·PROC/POST·Step의 승인 정상 통계 | 예산이 허용할 때 요약과 필요한 원문만 포함. 기준이 없으면 `null` |

위의 **필수**는 실행 전체의 모든 상세 줄을 전송한다는 뜻이 아니다. 사건 존재와 실행 경계를 입증하는 원문을 보존한다는 뜻이다. 필수 근거만으로 예산을 초과하면 임의로 잘라 분석을 계속하지 않고, 해당 사건의 검색 범위를 다시 나누거나 `evidence_budget_exceeded` 상태로 반환한다. 여러 Process가 겹칠 때는 시각이 겹친다는 이유만으로 다른 실행의 원문을 선택된 Process의 자식으로 표시하지 않는다. 실행 귀속이 불확실한 이벤트에는 `association: time_only`처럼 관계의 근거를 남긴다.

### Context 압축과 근거 추적

선별 단계는 `retrieved`(DB에서 조회), `included_raw`(원문 한 줄을 LLM에 제시), `included_summary`(계산·요약만 제시), `excluded`(입력에서 제외)를 구분한다. **원문 인용 유효성 검사는 `included_raw`의 ID만** 기준으로 한다. 요약에 `EVT-1234`가 적혔다고 원문이 LLM에 보였다고 계산하지 않는다.

반복 수치 로그는 템플릿의 등장 횟수뿐 아니라 시작값·마지막값·최솟값·최댓값·급변 시점과 각 지점의 원본 이벤트 ID를 요약한다. 의미 있는 전환점의 원문은 별도로 보존한다. 반복 메시지를 합칠 때에도 요청값·측정값·재시도·복구의 순서를 지우지 않는다.

디버그용 입력 기록에는 포함/제외 ID와 이유를 남긴다. 하루 전체 이벤트의 제외 ID를 API 응답에 싣는다는 뜻이 아니라, **사건별 Context를 재현하고 누락을 조사할 수 있는 기록**을 뜻한다. 최소 예시는 다음과 같다.

```json
{
  "retrieved_events": 5,
  "included_raw_event_ids": ["EVT-0064", "EVT-0065"],
  "included_summary_source_ids": ["EVT-0030", "EVT-0031"],
  "excluded_event_ids": ["EVT-0040"],
  "exclusion_reasons": {"EVT-0040": "repeated_measurement"},
  "truncated_events": 1,
  "input_token_estimate": 5100
}
```

정답 근거가 있는 평가셋에서는 `Evidence Recall@Budget = 입력 원문에 들어간 정답 근거 ID 수 / 전체 정답 근거 ID 수`를 측정한다. 정답 라벨이 없는 운영 로그에서는 이 수치를 정확도로 표시하지 않고, 대신 필수 근거 보존 여부·원문 인용 유효성·제외 사유를 관찰한다.

### 구현 시 특히 고정할 규칙

- `VALUE_INTERLOCK` 파일의 알람 ID와 후속 `Submodule8` ABORT가 함께 있으면 **로그 기록 위치**는 `VALUE_INTERLOCK`, **영향받은 실행**은 `Submodule8`이다. 로그 기록 위치가 물리적 고장 부품이라는 뜻은 아니다.
- 관측 상태 `END_NOT_RECORDED`는 **수집된 범위에 대응 End가 없다는 뜻**이다. 수집 중이면 `INGESTION_INCOMPLETE`를 함께 표시한다. 수집 완료만으로 로그 자체가 비정상적으로 끊겼다고 확정하지 않는다. 파일 손상·기록 급중단 등 별도 단서가 있을 때만 `LOG_CUTOFF_SUSPECTED`를 해석 후보로 제시하고, 사용자 대기·Retry/Ignore 대기 등의 가능성을 남긴다. 현재 합성 P2 실험의 `LOG_CUTOFF` 라벨은 이 운영 상태 구분과 동일한 판정이 아니다.
- 현재 실험의 합성 파일명에서 모듈명을 추출하는 규칙은 운영 데이터 계약으로 사용하지 않는다. 파서가 저장한 `source_module`을 기준으로 한다.
- 정상 기준이 없거나 파싱/연결 신뢰도가 낮으면 결과에 그 제한을 노출한다.
- 검증은 **참조 유효성**(ID가 실제 입력 원문에 있음), **출처·상태 일치**(파일·행·모듈·Run/End 상태가 저장 데이터와 맞음), **원인 해석의 타당성**으로 나눈다. 앞의 두 수준은 코드로 검사할 수 있지만, `citations_valid=true`만으로 이벤트 간 인과관계나 물리적 원인이 정답이라고 보증할 수 없다. 근거 없는 인과 단정은 검토 대상으로 표시한다.

## 4. API 제안: 화면에서 사건 설명 요청

PC 안에서 실행되는 FastAPI를 가정한다. 프론트는 원문 로그 전체를 요청 본문에 보내지 않고 **이미 저장된 작업·사건 ID**를 넘긴다. 긴 분석은 작업으로 실행한다.

### 4-1. 분석 시작

`POST /api/v1/analysis-jobs/{job_id}/incidents/{incident_id}/explanation`

| 위치 | 필드 | 형식 | 뜻 |
|---|---|---|---|
| Path | `job_id` | string | 분석 기간·로그 폴더·파싱 결과가 묶인 작업 ID |
| Path | `incident_id` | string | 규칙이 만든 사건 ID. 해당 `job_id` 소속인지 검사 |
| Body | `baseline_id` | string 또는 null, 선택 | 명시한 승인 정상 기준. 생략하면 같은 Recipe·조건의 활성 기준 자동 선택 |
| Body | `reanalyze` | boolean, 선택·기본 `false` | 기존 완료 결과가 있으면 재사용할지 여부 |

```json
{
  "baseline_id": null,
  "reanalyze": false
}
```

응답 `202 Accepted`:

```json
{
  "analysis_id": "IA-00042",
  "job_id": "JOB-20261027-01",
  "incident_id": "INC-0007",
  "status": "queued",
  "result_url": "/api/v1/incident-explanations/IA-00042"
}
```

같은 사건의 완료 결과를 재사용했다면 기존 `analysis_id`와 `status: "completed"`를 반환할 수 있다. **재사용 조건은 사건 ID만 같다는 것이 아니다.** 실제 선택된 정상 기준 버전, 모델 설정, 프롬프트 버전, Context 구성 버전, 파싱 프로파일 버전, 입력 로그/사건 데이터의 스냅샷을 정규화해 `request_fingerprint`를 만들고, 이 값이 같은 완료 결과만 재사용한다. 같은 지문으로 실행 중인 요청이 있으면 새 LLM 호출을 만들지 않고 기존 `analysis_id`를 반환한다. `reanalyze=true`는 같은 지문이어도 새 분석을 생성한다. 사건이 없으면 `404`, 작업과 사건이 맞지 않으면 `404`, 아직 파싱/사건 생성이 끝나지 않았으면 `409`, 지정 정상 기준이 호환되지 않으면 `422`, LLM 연결 실패는 작업 `failed`와 오류 코드로 기록한다.

### 4-2. 상태 및 결과 조회

`GET /api/v1/incident-explanations/{analysis_id}`

진행 중이면 `status`와 `stage`(`retrieving`, `building_context`, `llm_call`, `validating`)를 반환한다. 완료 시에는 아래 형태를 제안한다. 수치·문장은 예시다.

```json
{
  "analysis_id": "IA-00042",
  "job_id": "JOB-20261027-01",
  "incident_id": "INC-0007",
  "execution_id": "EX-PROC-0042",
  "status": "completed",
  "trigger_type": "ALARM_ONLY",
  "observed_trigger": {
    "summary": "Value Interlock 알람 기록 후 공정 중단",
    "evidence_event_ids": ["EVT-0064"]
  },
  "first_observed_source": {
    "event_id": "EVT-0064",
    "source_module": "VALUE_INTERLOCK",
    "function": null,
    "timestamp": "2026-10-06T08:17:03.497",
    "source_locations": [
      {"source_file": "20261006/VALUE_INTERLOCK_08.log", "line_number": 1}
    ],
    "resolution_status": "verified"
  },
  "affected_executions": [
    {
      "execution_id": "EX-FUNC-0124",
      "module": "Submodule8",
      "function": "FUNCTION124",
      "status": "ABORTED",
      "evidence_event_ids": ["EVT-0065"]
    }
  ],
  "observed_facts": [
    {"text": "알람 이후 FUNCTION124가 ABORTED로 기록됨", "evidence_event_ids": ["EVT-0064", "EVT-0065"]}
  ],
  "interpretation": "알람과 함수 중단이 이어서 관측됨. 실제 센서나 HW 고장 원인은 로그만으로 확인되지 않음.",
  "physical_cause": {"status": "unconfirmed", "reason": "직접 원인 로그 없음"},
  "normal_comparison": {"baseline_id": "BASE-ETCH-A-01", "sample_count": 20},
  "next_checks": [
    {"module": "Submodule8", "reason": "해당 시점의 센서 상태 확인", "evidence_event_ids": ["EVT-0064"]}
  ],
  "limitations": ["알람 기록만으로 HW 원인을 확정할 수 없음"],
  "validation": {
    "citations_valid": true,
    "source_module_conflict": true,
    "needs_review": false
  },
  "provenance": {
    "prompt_version": "P2",
    "parser_profile_version": "PROFILE-03",
    "model": "configured-model",
    "context_version": "P2-C1",
    "request_fingerprint": "sha256:example",
    "input_tokens": 5000,
    "output_tokens": 300
  }
}
```

`source_module_conflict: true`는 LLM의 모듈명과 원본 출처가 달랐지만 **인용 ID의 원본 위치로 교정했다**는 내부 검증 표시다. 이 경우에도 이벤트 ID 자체가 잘못됐다면 `needs_review: true`로 표시해야 한다. `citations_valid: true`는 **인용 ID와 원문 참조가 유효하다**는 뜻이며, 인용한 이벤트가 실제 원인이라는 증명은 아니다. `normal_comparison`은 기준이 없으면 `null`이다. `observed_trigger`와 `physical_cause`를 분리해 RB2에서 드러난 `cause_visibility`의 모호함을 피한다.

### 4-3. 화면에서 원문으로 이동

`GET /api/v1/analysis-jobs/{job_id}/events/{event_id}/source`

응답은 해당 논리 이벤트의 원본 위치 배열과 원문 줄을 반환한다. Sequence와 Submodule 파일에 중복 기록되었다면 여러 위치를 모두 반환한다. 파일 경로는 등록된 로그 루트 아래인지 검증하고, 외부 임의 경로 읽기를 허용하지 않는다.

```json
{
  "event_id": "EVT-0064",
  "locations": [
    {
      "source_file": "20261006/VALUE_INTERLOCK_08.log",
      "line_number": 1,
      "timestamp": "2026-10-06T08:17:03.497",
      "raw_line": "[2026/10/06 08:17:03.497] ... ALARM OCCURRED ..."
    }
  ]
}
```

## 5. 내부 분석 입력 계약

REST 요청을 받은 서비스가 AI 분석 함수에 넘길 것은 `incident_id` 문자열만이 아니라 **검증 가능한 사건 증거 묶음**이다. 이는 외부 공개 API가 아닌 모듈 사이의 데이터 구조 제안이다.

```json
{
  "job_id": "JOB-20261027-01",
  "incident_id": "INC-0007",
  "execution_id": "EX-PROC-0042",
  "recipe": "TEST_RCP_03",
  "process_type": "PROC",
  "boundary": {
    "process_start_event_id": "EVT-0001",
    "process_terminal_event_id": "EVT-0068",
    "terminal_status": "ABORTED",
    "open_function_runs": [],
    "provided_logs_last_timestamp": "2026-10-06T09:00:00.000",
    "ingestion_complete": true
  },
  "execution_summary": ["Step 1 SUCCESS", "Step 2 ABORTED"],
  "normal_comparison": {"baseline_id": "BASE-ETCH-A-01", "sample_count": 20, "differences": []},
  "raw_events": [
    {
      "event_id": "EVT-0064",
      "timestamp": "2026-10-06T08:17:03.497",
      "source_module": "VALUE_INTERLOCK",
      "execution_id": "EX-PROC-0042",
      "source_file": "20261006/VALUE_INTERLOCK_08.log",
      "line_number": 1,
      "raw_line": "... ALARM OCCURRED ..."
    }
  ],
  "visible_event_ids": ["EVT-0064"],
  "context_metrics": {
    "retrieved_events": 3,
    "included_raw_events": 1,
    "included_summary_events": 1,
    "excluded_events": 1,
    "included_raw_event_ids": ["EVT-0064"],
    "included_summary_source_ids": ["EVT-0030"],
    "exclusion_reasons": {"EVT-0040": "repeated_measurement"}
  },
  "context_version": "P2-C1",
  "request_fingerprint": "sha256:example"
}
```

AI 모듈은 이 중 필요한 정보를 P2 프롬프트로 변환하고 원본 LLM JSON을 돌려준다. 저장·화면 제공 전에는 서버가 `visible_event_ids`와 원본 이벤트 저장소로 인용을 검사한다. 예시의 `execution_id` 연결과 정상 기준 값은 형식을 설명하기 위한 것으로, RB 실험에서 모두 검증한 관계라는 뜻은 아니다.

## 6. 구현 완료를 판단할 최소 기준

- 사건 ID 하나를 주면 해당 사건의 원문이 선택되고, 동시 실행된 다른 Process의 로그가 원인으로 섞이지 않는다.
- 직접 오류, 알람만 있는 사건, 기록상 End 누락을 구분한다. 로그 수집이 진행 중일 때는 End 누락을 확정하지 않는다.
- 핵심 근거 ID가 LLM 입력에 포함된 비율과 실제 선택된 비율을 **별도 지표**로 기록한다.
- 모든 화면 근거가 원본 파일·줄로 열리고, 모듈명은 인용 ID의 정규화 출처로 검증된다.
- 코드가 관측한 상태, LLM 해석, 확인되지 않은 물리 원인이 별도 필드로 보인다.
- API 결과에는 모델·프롬프트·파서·정상 기준 버전과 입력/출력 토큰을 남겨 재현할 수 있다.
- 같은 PM의 Process가 겹치는 경우, 오류보다 2분 전 같은 Function의 요청값, 실행 트리 밖 타 모듈 알람, 같은 Function 반복 실행, 수집 완료 후 End 누락, 직접 원인 로그 부재, 반복 수치 중 급변을 반례로 시험한다. 정답이 있는 데이터에서는 `Evidence Recall@Budget`와 최종 핵심 ID 적중을 따로 보고한다.

관련 실험: RB_PROMPT_BOUNDARY_RESULTS.md (관련 보고서 미제공), P2_OTHER_SCENARIOS_RESULTS.md (관련 보고서 미제공).
