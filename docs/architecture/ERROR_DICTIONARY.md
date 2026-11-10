# 에러 분류 사전 형식

> 2026-11-02 · S15P31B107-210 · DATA 금준영. BE 저장·조회(-198, 이어진)와 AI 새 분류 제안(-204, 정의찬)이 이 문서를 기준으로 한다.

에러 분류 사전은 ERROR 줄과 알람 발생 줄을 "어떤 종류의 문장인가"로 묶는 목록이다. 파싱 프로파일과 따로 둔다. 레벨·이벤트 유형은 로그 형식마다 다르지만 에러 분류는 설비가 달라도 공통이기 때문이다. 분류는 로그에 적힌 문장의 종류일 뿐 원인이 아니다. 배경과 한계는 [DATA 설계](DATA_ARCHITECTURE.md) 11장에 있다.

- 코드: [`backend/parsing/error_dictionary.py`](../../backend/parsing/error_dictionary.py) — 형식 `ErrorDictionary`, 분류 `classify(이벤트, 사전) → ErrorReport`
- JSON Schema: [`backend/parsing/schemas/error_dictionary.schema.json`](../../backend/parsing/schemas/error_dictionary.schema.json). 모델을 고치면 `backend`에서 `python -m parsing.error_dictionary`로 다시 만든다(테스트가 최신인지 확인한다)
- 예시(시작 사전): [`backend/parsing/dictionaries/dummy_errors.json`](../../backend/parsing/dictionaries/dummy_errors.json) — 카테고리 10개, 에러 문장 12종, 알람 4종

## 1. 사전 파일

JSON 파일 하나가 사전 한 버전이다. 모르는 키는 거부한다.

| 키 | 값 | 규칙 |
|---|---|---|
| `name` | 사전 이름 | 비어 있으면 안 된다 |
| `version` | 1 이상의 정수 | `name-v버전`이 사전 버전 ID다(`dummy-errors-v1`) |
| `status` | `draft` / `validated` / `approved` | 프로파일과 같은 흐름(2장) |
| `categories[]` | `id`, `name`, `description` | `id`는 영문 소문자·숫자·`_`이고 한 번씩만 쓴다. `name`은 화면에 보일 이름(필수), `description`은 어떤 문장을 묶는지 |
| `patterns[]` | `id`, `category`, `kind`, `template` 또는 `alarm_id`, `source`, `note` | 아래 |

패턴 하나:

| 키 | 값 | 규칙 |
|---|---|---|
| `id` | 패턴 ID | 영문 소문자·숫자·`_`, 사전 안에서 한 번씩 |
| `category` | 카테고리 `id` | `categories`에 있어야 한다 |
| `kind` | `error` / `alarm` | |
| `template` | 에러 문장 모양. 바뀌는 자리는 `<*>` | `error`만. 고정 글자가 있어야 한다(`<*>`만인 템플릿은 아무 문장에나 맞아 거부) |
| `alarm_id` | 알람 ID 문자열(앞자리 0 유지) | `alarm`만. 사전 안에서 한 번씩 |
| `source` | `manual` / `llm` | 기본 `manual`. AI 제안을 사람이 승인해 넣은 패턴은 `llm` |
| `note` | 넣은 이유 | 선택. AI 제안이면 그 이유를 옮긴다 |

```json
{
  "name": "dummy-errors", "version": 1, "status": "draft",
  "categories": [{"id": "timeout", "name": "시간 초과", "description": "대기·시간 초과를 알리는 문장"}],
  "patterns": [
    {"id": "timeout_occurred", "category": "timeout", "kind": "error", "template": "Timeout occurred (<*>ms) - <*>"},
    {"id": "submodule_warning", "category": "warning", "kind": "alarm", "alarm_id": "0160722"}
  ]
}
```

**맞추는 순서:** 에러 패턴은 위에서부터 처음 맞은 하나만 쓴다. 더 구체적인 템플릿을 앞에 둔다. 알람은 `alarm_id`가 같은 패턴 하나다.

## 2. 버전과 상태

- 흐름은 파싱 프로파일과 같다: `draft` → (예시 로그로 확인) `validated` → (사람이 승인) `approved`.
- **승인된 사전은 바꾸지 않는다.** 고칠 것이 있으면 `version`을 하나 올린 새 `draft`를 만든다. 초안(`draft`)은 제자리에서 고쳐도 된다.
- **ID는 버전이 바뀌어도 같은 뜻이다.** 카테고리·패턴 ID의 뜻을 바꾸지 않고, 지운 ID는 다른 뜻으로 다시 쓰지 않는다. 그래야 지난 분석의 분류와 새 분석을 같은 ID로 비교할 수 있다.
- 분석 결과(`ErrorReport`)에는 쓴 사전 버전(`dictionary_version`)이 남는다. 사전이 바뀌어도 지난 결과를 다시 쓰지 않는다(-198 조건).

## 3. 분류 결과 `ErrorReport`

`classify(events, dictionary)`는 분석 작업의 이벤트를 받아 아래를 돌려준다. 분석 중에는 LLM을 부르지 않는다.

| 키 | 값 |
|---|---|
| `dictionary_version` | 쓴 사전 버전 ID |
| `total` | 분류 대상 줄 수: 이벤트 유형 `error` 줄과 `alarm_act` 줄. 알람 처리·수신(CLR·RCV)은 빼고, 오류 후보도 넣지 않는다 |
| `known[]` | 사전에 있는 패턴별 묶음 |
| `new[]` | 사전에 없는 것. 에러 문장은 숫자·경로를 `<*>`로 바꾼 템플릿 후보로, 알람은 알람 ID로 묶는다. AI 제안(5장)의 입력이다 |
| `candidates[]` | **오류 후보.** 오류로 읽히지 않았지만 오류로 보이는 줄(아래). 분류하지 않는다 |

묶음 하나(`ErrorGroup`): `kind`(`error`/`alarm`), `key`(패턴 ID 또는 템플릿 후보·알람 ID), `category`(새 패턴·후보는 비어 있음), `reason`(후보만), `count`(원문 줄 수. Sequence·Submodule에 같은 기록이 있으면 둘 다 센다), `text`(첫 줄의 문장), `event_ids`(근거 줄 앞에서 3개. 원문 파일·행으로 이어진다).

**에러 문장 대상:** `error` 줄은 `attrs.error`(기본 프로파일의 에러 규칙이 뽑는 이름)에, 없으면 메시지 전체에 템플릿을 맞춘다. 알람은 `attrs.alarm_id`로 맞춘다. 어떤 줄이 `error`인지는 사전이 아니라 **파싱 프로파일 규칙**이 정한다. ABORTED End 줄은 레벨이 ERROR여도 유형이 `function_end`·`process_end`라 대상이 아니다(직접 오류가 아니라 전파다).

## 4. 오류 후보 `candidates` (-210)

프로파일 규칙이 모르는 새 형태의 오류(`FATAL : …`, `Exception …`)는 `unparsed`가 되어 `error` 이벤트가 아니므로 사전에 보이지 않았다. 이런 줄을 분류하지 않고 따로 드러낸다.

| `reason` | 무엇 |
|---|---|
| `unparsed` | 어느 규칙에도 안 걸린 줄 중 오류 낱말이 있는 줄. 낱말: `error`, `fatal`, `fail`·`failed`·`failure`, `exception`, `abort`·`aborted`, `fault`(대소문자 무시, 낱말 단위), `오류`, `에러`, `실패`, `고장` |
| `log_level` | 로그에 적힌 레벨이 ERROR(`level_source=log`)인데 유형이 `info`로 읽힌 줄. 레벨 글자가 있는 로그에서 일반 규칙이 받아 버린 경우다. 어느 규칙에도 안 걸렸지만 줄 머리의 레벨 글자가 ERROR인 줄(`attrs.observed_header_level`, -202)도 오류 낱말이 없으면 이 사유다 |

- 템플릿 후보(숫자·경로를 `<*>`로)로 묶고 근거 `event_ids`를 남긴다. `total`에 넣지 않는다.
- 뜻: "프로파일이 이 줄을 오류로 읽지 못한다"는 신호다. 고칠 곳은 사전이 아니라 **프로파일 규칙**이다(규칙을 더하거나 이벤트 유형을 `error`로). 고친 뒤 다시 분석하면 `known`·`new`로 옮겨 간다.
- 오류 낱말도 ERROR 레벨 글자도 없는 못 읽은 줄은 후보가 아니다. 그런 줄은 파일 통계(`unparsed`·사유)로만 남는다.

## 5. AI가 새 분류를 제안할 때 (-204)

1. **입력:** 사용자가 요청하면 `ErrorReport.new`의 묶음(템플릿 후보·알람 ID, `text`, `count`, 근거 `event_ids`의 원문)과 지금 사전의 `categories`를 AI에 준다. `candidates`는 넘기지 않는다(먼저 프로파일을 고칠 일이다).
2. **AI 출력(묶음마다):** 기존 카테고리 `id`에 넣거나, 새 카테고리(`id`·`name`·`description`)를 제안한다. 패턴 `id`, 템플릿(템플릿 후보를 다듬은 것, 고정 글자 필수) 또는 알람 ID, 이유를 함께 낸다. 원인을 단정하지 않고 문장의 종류만 말한다.
3. **사전에 더하기:** 지금 사전을 바탕으로 `version`을 하나 올린 새 `draft`를 만든다. 새 카테고리를 `categories` 끝에, 새 패턴을 `patterns` 끝에 `source: "llm"`, `note: AI 이유`로 붙인다. 끝에 붙여서 기존 패턴의 맞추는 순서를 바꾸지 않는다.
4. **검사:** `ErrorDictionary.model_validate`(이 문서의 형식 규칙)를 통과해야 한다. 같은 분석 이벤트로 `classify`를 다시 돌렸을 때 기존 `known` 묶음의 카테고리가 바뀌지 않아야 한다.
5. **승인:** 자동 승인하지 않는다. 사람이 이유와 근거 원문을 보고 승인하면 `approved`가 된다. 거절한 제안은 사전에 넣지 않는다.

## 6. BE 저장·조회가 지킬 것 (-198)

- 사전 한 버전을 JSON 원문 그대로 저장하고, 넣기 전에 DATA `ErrorDictionary.model_validate`로 검사한다. 같은 사전 버전 ID를 두 번 넣지 않는다.
- 승인된 버전은 바꾸지 않는다(2장). 분석 결과는 쓴 `dictionary_version`과 함께 저장하고, 사전이 바뀌어도 지난 결과를 다시 계산해 덮어쓰지 않는다.
- `ErrorReport`의 필드 이름을 바꾸거나 지우지 않는다. `event_ids`는 원문 파일·행으로 가는 근거다.
- AI 제안(5장)과 확정 사전은 구분해 둔다. 제안은 새 `draft` 버전이 되기 전까지 사전이 아니다.

BE -198은 [저장·조회 API](../ERROR_DICTIONARIES_API.md)와 v3 테이블을 제공한다(MR !181, dev 병합 64dc15c). 등록은 모든 상태를 불변 snapshot으로 보존하므로 초안의 제자리 편집 API는 제공하지 않는다. 수정은 새 version으로 등록한다. 실제 분석 실행기의 classify 호출/결과 저장과 AI 제안·승인은 별도 연동이다.
