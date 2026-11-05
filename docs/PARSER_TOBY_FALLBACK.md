# 미등록 오류와 시간 미상 로그의 Toby 연결

2026-11-05 · S15P31B107-165 · 최신 dev `d284b97`에서 분기한 `feat/S15P31B107-165-parser-toby-fallback` 작업. dev 병합·사내 설비 검증 완료를 뜻하지 않는다.

## 1. 오류 표식과 본문 파싱을 분리

일반 숫자 규칙에 매칭된 `Controller ERROR code: 77`은 기존 `param`과 숫자를 유지한다. 새 형태의 `ERROR [CODE] ...`는 기존 `unparsed`와 원문을 유지한다. 이와 별도로 `backend/parsing/error_signals.py`가 다음 관측을 후보로 수집한다.

- 승인 프로파일의 `level_group`·`level_map`으로 확인한 헤더 ERROR. `attrs.observed_header_level`을 경량 분석 입력에도 보존한다.
- 메시지 시작의 ERROR/FATAL/FAULT/EXCEPTION 표식과 구분자, ERROR/FAULT code·state 필드 등 제한된 일반 프레임.
- 구조 경계와 알람은 기존 규칙을 사용한다. 임의 문장 속 ERROR 단어 하나로 확정 오류를 만들지 않는다.

ABORT에 연결된 후보는 해당 사건의 `related` 원문에 포함한다. 그 밖에는 SUCCESS 실행 안이어도 `candidate_type=error`, `metrics.rule_id=error_signal_candidate`, `review_required=true`인 별도 사건으로 저장한다. 원문과 파싱 상태를 바꾸거나 기존 `error.count`에 확정 오류로 더하지 않는다. Sequence에만 존재하는 미등록 표식도 보존한다.

선택 분석 시 Toby에는 `ERROR_SIGNAL_CANDIDATE`와 판별 근거를 전달한다. 후보는 검토할 표식이며 공정 실패·HW 고장의 확정이 아니다. 파싱·사건 저장 과정에서는 LLM을 호출하지 않는다. 기존 분석 버튼을 통한 요청에서만 호출한다.

`error_dictionary.classify`의 후보에도 같은 표식을 반영한다. `reason=error_marker`는 파싱 성공한 다른 유형 내부의 오류 표식이다. `unparsed`·`log_level`과 구분하며 신규 에러 분류체계 자동 확정을 뜻하지 않는다.

### 헤더 레벨의 한계

알 수 없는 포맷의 E를 자동으로 ERROR라 해석하지 않는다. 생성 프로파일에 `code_level`만 있고 매핑이 없다면 검토 경고 `unmapped_source_level`을 남긴다. 일반 본문 규칙에 오류 표식이 포함되면 `error_marker_outside_error_rule`을 남긴다. 기존 승인 프로파일은 자동 수정하지 않는다. 의미를 확인한 매핑을 가진 새 프로파일로 검증·승인하고 작업을 다시 실행해야 한다. 이미 저장된 과거 사건/분석을 자동으로 바꾸지 않는다.

## 2. 시간·PM이 없는 행

원문은 BE에 남겨 두고 Toby의 시간순 이벤트·실행 복원·정상 통계에서 분리한다. 시간을 이웃 행에서 복사하거나 실행 소속을 추측하지 않는다.

| 경우 | 처리 |
| --- | --- |
| 사건 기준점과 실행 시작은 유효하며 주변 일부 행의 시간/PM이 없음 | 정상적으로 읽힌 행으로 분석하고 `input_quality` 및 `limitations`에 불완전성을 표시 |
| 선택 사건의 기준점 또는 연결된 실행 시작의 시간/PM이 없음 | 모델 호출 전 중단. `AI_INPUT_INVALID`와 파일·행·누락 이유 반환 |
| 승인 정상 표본을 Toby 기준으로 변환할 때 시간/PM 누락 | 기존 엄격한 거부 유지. 표본을 조용히 제외해 정상 범위를 바꾸지 않음 |
| 실제 모델 출력의 구조·역할·인용이 틀림 | 기존 `AI_RESPONSE_INVALID` 유지 |

`AI_INPUT_INVALID`는 접수 후 조회되는 Analysis의 `status=failed`, `response=null`, `error_message` 코드와 안전한 설명이다. 입력 준비 실패를 모델 응답 실패로 표시하지 않는다.

### 새 응답 필드

`response.toby.input_quality`는 없으면 null인 선택 필드다. 과거 응답도 읽을 수 있다.

```json
{
  "unpositioned_count": 1,
  "samples": [{
    "event_id": "PM/path.log:2",
    "source_root": "PM",
    "source_file": "path.log",
    "line_no": 2,
    "missing_fields": ["ts"],
    "raw_excerpt": "ERROR: header could not be parsed",
    "raw_truncated": false,
    "previous": {"event_id": "PM/path.log:1", "line_no": 1, "ts": "2026-11-05T10:00:00.000"},
    "following": null,
    "association": "unestablished"
  }],
  "samples_truncated": false
}
```

표본은 작업 전체의 시간/PM 미상 행에서 파일·행 순서로 최대 10개, 각 본문 최대 400자다. 특정 사건의 원인 후보 상위 10개가 아니다. 앞뒤 정보는 동일 파일·루트의 물리적 위치이며 시간 순서나 인과관계를 보장하지 않는다. 전체 원문은 기존 원문 API의 BE event_id로 확인할 수 있다.

초기 탐색·최종 판단 입력에 같은 품질 정보를 제공한다. 해당 문자열 ID는 Toby 시간순 원문의 정수 ID와 다른 영역이므로 `findings`·`first_observed_signal_id` 등의 인용으로 사용하지 못한다. 요약 본문을 봤다는 이유로 시간순 원문 회수율에 포함하지 않는다. 반환 표본 및 이웃의 파일·행·시각은 서버가 저장 원본과 대조한다. 별도의 품질 원문 표본 UI는 추가하지 않았고, 파일·행과 제외 건수는 기존 `limitations` 영역에도 표시한다.

입력 버전 `toby-native-input-v2`, 프롬프트 버전 `toby-v4-input-quality-v1`. 정상 기준 계산식, 검색 도구·라운드 예산, 입력+예약 출력 30,000토큰 검사는 유지한다.

## 3. 실제 호출 검증

기존 GPT-4o v16 생성 프로파일의 규칙으로 알려진 표본을 검증·승인한 뒤 새 오류를 추가했다. 매 조건 3파일·11줄의 합성 로그, 정상 기준 없음, 모델 GPT-4o, 최대 탐색 5라운드. DB에 결과를 직접 넣지 않고 설정→프로파일 등록/승인→작업→사건 조회→분석 API를 실행했다. 헤더 매핑 조건만 명시적 E→ERROR/I→INFO를 추가 승인했다.

| 조건 | 수정 후 사건 | 실제 분석 결과 | 모델 요청 수 |
| --- | ---: | --- | ---: |
| 기존 ERROR + ABORT | 2 | 완료, 대상 오류 원문 인용 | 3 |
| 본문 미등록 ERROR + ABORT | 2 | 완료, 대상 오류 원문 인용 및 사건 근거 포함 | 3 |
| 본문 미등록 ERROR + SUCCESS | 1 (이전 0) | 완료, 대상 오류 원문 인용 | 5 |
| 주변 헤더 실패 + ABORT | 2 | 완료, 시간 미상 1줄 별도 표시; 첫 신호 null | 4 |
| ERROR code가 param/INFO로 파싱 + SUCCESS | 1 (이전 0) | 완료, 대상 오류 원문 인용 | 4 |
| 의미 미승인 헤더 E만 있음 | 0 | 자동 오류 승격·모델 호출 안 함 | 0 |
| 승인 헤더 ERROR, 미등록 본문 + SUCCESS | 1 | 완료, 대상 오류 원문 인용 | 4 |
| 선택 사건 기준점 자체의 시간 누락 | 1 | AI_INPUT_INVALID, 해당 파일·2행 안내 | 0 |

총 8작업 완료, 분석 접수 7건 중 기대한 6건 완료·필수 입력 불가 1건 명시적 거부, 실제 모델 요청 23회. 파싱/사건 저장만 했을 때 AI 결과는 8조건 모두 0건이다. 시간 있는 오류 5건에서 대상 원문을 실제 전달·인용했다. 헤더 실패 행은 시간순 원문 근거로 승격하지 않았으며 품질 정보로 전달했다.

저장 결과를 다시 읽어 출처 14개를 실제 합성 파일·행·시각과 대조해 일치를 확인했다. 요청별 입력+예약 출력은 최대 9,010토큰이었다. `review_parser_toby_fallback.py`와 `parser_toby_fallback_review.json`에 재검증 조건·결과를 저장했다.

로컬 회귀: 관련 BE 212개 통과(기존 slow 표식 15개 제외), 파싱 엔진/필드/생성/미등록 본문 91개 통과, Toby 43개+하위2개 통과, Windows 패키징 12개+하위8개 통과. 범위가 겹치는 검사는 합산하지 않는다. 번들의 평탄화된 모듈 경로와 소스 트리 단독 실행 경로를 모두 검사했다. API 계약 46동작/77긍정/56부정/5인라인 예시 및 FE 생성 타입·TypeScript 검사 통과. 설치본 E2E·원격 CI는 이번 작업에서 실행하지 않았다.

이는 연결·원문 보존·실패 분류 검증이다. 오류 후보의 원인 해석 정확도, 다양한 설비 포맷의 파싱 의미, 실제 정상 기준 품질을 검증한 결과가 아니다. SUCCESS만으로 복구를 확정하지 않으며 과거 Toby 정확도와 합산하지 않는다.

로컬 실행 코드·원문·DB·프롬프트 감사: 작업 공간 `AI관련파일/2026-11-05/check_parser_toby_fallback.py`, `parser_toby_fallback_dry_01`, `parser_toby_fallback_live_01`. 키와 실행 원본/DB는 저장소에 포함하지 않는다. 저장소의 재현 가능한 회귀는 `backend/tests/test_parser_toby_fallback.py`에 있다.

## 후속: 파일명 소속과 하위 실행 연결

같은 날 별도의 569줄 전체 파이프라인 검사에서 생성 프로파일의 파일명 `submodule` 캡처 누락을 발견했다. v17은 원문으로 확인되는 파일 소속을 저장 규칙에 보완하고 혼합 파일을 거부한다. 새 GPT-4o 생성·실제 파싱·사건 저장·선택 사건 분석에서 하위 부모 연결 35/35, 중복 Run 오탐 0건, 실제 ABORT 사건 3건 유지와 원문 인용 2/2 일치를 확인했다. 위 8조건 실험과 별도이며, [상세 구현·검증·남은 범위](PROFILE_STAGED_RESULTS.md#파일명-소속-추출-보완)를 따른다.
