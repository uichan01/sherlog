# AI 프로파일 제안 BE 연동

> 2026-10-27 · S15P31B107-70 · BE 1 이어진 / AI 정의찬 / DATA 금준영

## 현재 구현 범위

2026-11-13 -576: 입력 한도·토크나이저 로딩·인증/권한/접속·생성/수정 단계 실패에 `generation.stage`, `generation.log_type`, `ai.reason`, 확인된 HTTP 상태를 제공한다. 상위 API 코드·HTTP 상태는 유지하며 안전한 상세만 화면과 복사 기능에 전달한다. [원인별 안내와 계약](AI_ERROR_DIAGNOSTICS.md).

2026-11-10 -542: 제공자는 접속 설정의 `base_url`을 최종 요청 URL로 그대로 사용한다. `/chat/completions`를 추가하지 않으며 끝 슬래시도 보존한다. GMS 전체 주소와 기존 `/v1` 설정의 변경 방법은 [AI 접속 설정](AI_CONNECTION_SETTINGS.md)을 따른다. 아래 과거 버전의 경로 설명은 당시 기록이다.

최신 작업 구현은 `profile-proposal-v20-source-filename-repair`다(-305, 로컬 브랜치). 기존 v19의 파일명 일반화에 더해, 모델이 상대 경로 전체에 적용한 규칙이나 소속 식별자를 일부만 캡처한 규칙을 실제 basename·본문 출처 근거로 보정한다. 근거가 부족한 파일에는 소속을 추정해 채우지 않고 기존 수동 검토를 유지한다. 공개 표본 선택 한도는 20→500개이며 읽기·토큰·시간 예산은 유지한다. [재현·검증·한계](PROFILE_STAGED_RESULTS.md#프로파일-생성-거부와-표본-선택-개선)를 따른다. 아래 버전 설명은 이력이다.

실패 응답은 기존 `ErrorResponse.details`에 `generation.stage`(settings/rules/sample/schema/call_limit), `generation.log_type`, `samples.files.<0부터 시작하는 인덱스>`와 검토된 문제 코드를 제공한다. 모델 응답 자체가 쓸 수 없으면 `ai.validation`(`response_truncated`, `response_refused`, `response_envelope_invalid`, `response_too_large`)을 준다. `response_envelope_invalid`이면 `ai.envelope`가 깨진 부위를 말한다(-607): `not_json` 본문이 JSON 아님, `choices` choices가 하나가 아니거나 message 없음, `tool_calls` 답 대신 도구 호출, `content_empty` 내용 없음, `reasoning_only` reasoning_content에만 답이 있음, `finish_reason:<값>` 종료 상태가 stop이 아님(값은 영문·밑줄 32자 이내만 그대로, 그 밖은 `other`, 없으면 `null`), `usage_invalid` usage 형식 오류, `output_over` 출력 토큰이 요청 최대치 초과. 이 밖의 값은 상세에 싣지 않는다. 디버그 로그 `ai_profile_failed`에는 같은 값을 `envelope`(콜론은 점)로 남긴다. 서버가 센 입력 토큰은 실패 사유가 아니다. 예를 들어 `file_pattern_mismatch`, `missing_or_wrong_file_capture:submodule`을 FE가 한글 설명으로 바꾼다. 원문·프롬프트·모델 응답·키는 공개 진단에 포함하지 않는다. 결과 저장 폴더의 `profile-failures/<request_id>.json`에 같은 코드·상세와 기록 시각을 최대100건 보관한다. 저장 실패는 기존 API 오류를 대체하지 않는다. 과거 요청 ID의 상세는 소급 복구하지 못한다.

최신 작업 버전은 `profile-proposal-v16-source-origin-errors`다. 소유 원문으로 확인한 공정 경로/인자·결과/End·status를 보완하고 같은 요청의 검증된 동일본문 Process규칙을 종류간 재사용한다. 공유규칙도 대상전체검사를 거치며 요청종료시 폐기한다. ERROR기록출처와본문참조를구분하고, 검증된헤더식별자의리터럴고정을보완한다. 공개요청/응답·DB·승인·기존예산은변경하지않는다. [조건·지원문법·실제검증](PROFILE_STAGED_RESULTS.md#공정-문법-및-출처-검증-보완)을따른다. 아래버전설명은이력이다.

현재 버전은 `profile-proposal-v14-source-argument-preservation`이다. 기존 Process 정규식이 읽고도 버리던 비공백 인자를 메타데이터로 보존하고, 명시적 WARNING의 error 오분류와 알람 헤더의 본문 태그 소비를 보완했다. 생성된 규칙으로 선택한493줄 전체·기존219줄 전체를 DATA에서 검사했다. 미등록 본문은 `unparsed`로 원문/관측 헤더를 보존하며, 오류 표현 또는 매핑된 ERROR 헤더 레벨은 오류 사전의 후보로 남긴다. 모든 미등록 문장을 정상으로 분류하거나 자동 승인하지 않는다. [구현·실호출·범위](PROFILE_STAGED_RESULTS.md#공정-인자와-미등록-메시지-보완)를 따른다. 아래 버전은 이력이다.

`generation.policy.sample_validation_scope`는 `full_selected_sample`, `original_validation_scope`는 `first_200_physical_lines_per_selected_file`이며 제안 단계의 검사 범위다. 별도 검증 API는 대표 파일을 선택해 파일당200줄까지 검사한다. 일부만 파싱되면 `warnings`에 `PARTIAL_PARSE_COVERAGE`를 추가한다. `validated`/`approved`가 원본 전체 파싱이나 의미 정확도를 보장하지 않으며, 기존 수동 승인 적격 정책은 유지한다. `review_required.multiple_numeric_assignments`는 한 줄에 여러 수치 대입이 있다는 검토 표시로, 복수 파라미터 자동 추출 완료가 아니다.

현재 버전은 `profile-proposal-v13-representative-examples`다. 모델에는 그룹별 대표/실패 원문을 최대4줄로 제공하고 실제 요청 크기에 따라 상한을 줄이지만, worker의 전체 선택 표본 검사는 유지한다. 미포함 변형이 실패하면 다음 요청에 넣으며 그룹·스키마·원문 일부를 임의 삭제해 통과시키지 않는다. 내부 `model_selection`은 검증 완료 판정이 아닌 포함 수와 검사 정책이다. 공개 API 계약과 수동 승인·호출 제한은 유지한다.493줄의 토큰 초과는 해소됐지만 공정 인자 누락으로 전체 생성은 실패했고, 기존219줄의 생성/저장/원본 검증은 통과했다. [범위·실제 결과](PROFILE_STAGED_RESULTS.md#대표-원문과-전체-선택-표본-검증)를 먼저 따른다. 아래 버전별 설명은 이력이다.

현재 버전은 `profile-proposal-v12-source-error-frame`이다. 미관측 규칙의 실제 원문 그룹 전체가 동일한 명시적 ERROR 구조이면 고정 문구를 원문에서 보존하고, 확인된 소속·단순 key=value·숫자 위치만 변수로 구성한다. 미확인/복합 문법은 추측하지 않으며 보완된 규칙도 전체 검증과 수동 승인을 거친다. 공개 API/DB 계약은 유지한다. 다른98줄·기존219줄의 실제 새 생성/저장/원본 검사와 이전 오타 응답의 추가 LLM 없는 고정 재현을 [최신 검증](PROFILE_STAGED_RESULTS.md#원문으로-error-고정-문구-보존)에 기록했다. 아래 버전별 실패는 이력이다.

2026-11-04 후속 버전은 `profile-proposal-v11-capture-value-feedback`다. 원문에서 등록 PM·시각의 공통 접두 구조가 확인되면 Alarm도 식별자 일반화를 적용한다. 시각과 PM 사이의 action/level 등 추가 필드를 상수로 삼지 않고 미지원·혼합 형식은 기존 모델 규칙의 검증으로 남긴다. 수치 라벨 검증은 이미 추출한 메타데이터 값의 원문 위치를 제외하며, 하위 함수의 상태 안내를 레시피 공정 이벤트로 간주하지 않도록 지시한다. 미매칭 행의 단순 캡처와 실제 key=value의 충돌은 비공개 모델 피드백에 제공하며 규칙을 자동으로 넓히거나 역할을 확정하지 않는다. 공개 계약·수동 승인·호출 예산은 유지한다. [새 형식 실패와 수정 검증](PROFILE_STAGED_RESULTS.md#다른-로그-형식의-실패와-필드-경계-보완)을 따른다. 아래 버전 설명은 이력이다.

최신 -202 작업 브랜치의 생성 버전은 `profile-proposal-v8-source-metadata-header`다. 원문으로 확인한 ts/등록PM/코드 위치 헤더, 명시적 함수·수치·문자열 문법, 가명 식별자 일반화/공정 인자 보존을 보정하고 전체 원문을 재검사한다. 수동 승인·공개 요청/응답·DB 계약을 유지한다. `generation.field_validation.<종류>.review_required.server_source_rule_repairs`는 서버가 보정한 누적 규칙 수이며 의미 정확도 점수가 아니다. 아래 v5~v7 설명·미완료 수치는 과거 이력이다. [최신 구현과 실제 원본 검사](PROFILE_STAGED_RESULTS.md#원문-구조-기반-헤더필드-보정)를 먼저 따른다.

2026-11-04 규칙 충돌 후속: 생성 프롬프트는 `profile-proposal-v7-rule-conflict-repair`다. 잠금과 적용 순서를 구분하고, 격리 작업자에서 실제 원문 검증을 통과하는 대안을 먼저 적용한다. 각 후보의 전체 표본과 이전 원문 근거를 계속 검사하며 임의 점수로 규칙을 정렬하지 않는다. 공개 입출력·승인 계약은 유지한다. 아래 이전 실행 수치는 해당 시점의 이력이며 최신 결과는 [규칙 충돌 수정 기록](PROFILE_STAGED_RESULTS.md#규칙-충돌-수정-구현)을 따른다.

> 2026-11-04 최신 작업 브랜치: 표준 factory는 `profile_staged.py`의 헤더→최대3개 문장 그룹→규칙별 수정→전체 재검사 제공자를 사용한다. 종류별 총32호출/각 단계 수정최대2회/최종 검토1회, 세 종류 최대3개 병렬, API전체120초/호출별3만 토큰이다. `attempts.phase/group_ids`와 호출 정책을 기록한다. [전체 계약·실제 실패/미완료 범위](PROFILE_STAGED_RESULTS.md)를 따른다. **복합 전체 생성은 아직 성공하지 못했으며 dev 미병합**이다. 아래 v5 생성/부분 수정 설명은 비교 제공자의 이력이다. 공통 공개 요청/저장/승인 계약은 계속 적용한다.

POST /api/profiles/proposals(proposeProfile)의 파일 선택→DATA 샘플링→주입형 AI 제공자→후보 검사→새 draft 저장을 연결했다. 2026-11-04 -202 작업 브랜치에서 실제 생성기·프롬프트를 추가하고 기존 GPT-4o 토큰 계산기와 연결했다. 기동 접속값이 없거나 provider를 주입하지 않은 runtime은 계속 503 AI_UNAVAILABLE을 반환한다. 테스트용 StubProvider 및 HTTP 모의 응답은 BE 계약 검증이며 실제 모델 품질의 근거가 아니다.

아래 BE 주입 계약은 그대로 유지한다. 실제 구현은 `ai/toby/profile_provider.py`, 프롬프트는 `profile_prompt.py`이며 사건 원인 탐색과 독립된 기능이다. 표준 `ai.toby.provider.create_providers`가 사건 분석과 프로파일 제안 provider를 함께 반환한다. 기동 시 네트워크 호출은 없다. 승인 흐름은 [프로파일 API](PROFILES_API.md), 표본의 원래 의미는 [DATA 연동 안내](architecture/DATA_HANDOFF.md)를 따른다.

### 실제 생성기(-202, 2026-11-04)

- 현재 `profile-proposal-v5-grouped-patch`: DATA 스키마·필수 값・PM 메타데이터・원문 필드 위치를 제공하고, 선택한 원문을 문장 모양별 `message_groups`로 묶는다. 같은 파일/행은 한 번만 넣고 모든 선택 원문을 보존한다. 그룹마다 모델을 별도로 호출하지 않고 종류별 한 요청으로 생성한다. 특정 평가 프로파일이나 정답 정규식은 입력하지 않는다. `param_unit`은 규칙 속성이 아닌 이름 있는 정규식 그룹이다.
- 기존 접속 설정의 GPT-4o 계열 모델로 `/chat/completions`를 호출한다. 세 종류를 순차 처리하며 **종류별 최초 생성1회+검증 피드백 수정 최대2회**, 전체 최대9회다. HTTP 실패·출력 잘림·거절·usage 오류는 자동 재시도하지 않는다. JSON 객체 응답 옵션(`response_format.type=json_object`)을 사용하고 응답은 별도로 엄격하게 검증한다. 형식 옵션만으로 정규식/필드 의미가 보장되지는 않는다. 기본 프로파일 대체나 Tool Calling은 사용하지 않는다. [Chat Completions 공식 계약](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create)을 사용하되 사내 호환 서버 검증은 별도다.
- 기존 tokenizer로 스키마·지시·표본을 포함한 동일 messages를 계산/전송한다. GPT-4o는 tiktoken 계산에 기존 chat framing 여유128을 추가한 보수적 사전 값이다. `max_tokens=8000`, 각 호출의 사전 입력이 18,000(`INPUT_TOKENS`, -607 전 22,000) 이하인지 검사한다. 사내 모델 토크나이저가 더 많이 세는 차이를 남겨 둔 값이다. 알려지지 않은 모델은 임의 토크나이저로 대신하지 않으며 사전 값을 실제 usage로 기록하지 않는다.
- 응답의 `finish_reason=stop`, JSON 중복 키/스키마, 요청 name/version/log_type 및 draft/llm 상태, 실제 usage 형식과 출력 토큰이 `max_tokens` 이하인지를 확인한다. 서버가 센 입력 토큰은 서버 토크나이저 값이므로 실패 사유로 삼지 않는다(-607). 잘린/거절/잘못된 응답은 422 UNSUPPORTED_PROFILE, 접속 실패는 503, 시간 초과는 504로 실패한다. usage가 없으면 null이다.
- 실패 로그에는 검사 단계·허용된 스키마 필드명/배열 인덱스·호출별 토큰/검증 행 수·검사 실패 코드별 수를 남긴다. 원시 모델 응답·정규식·검증 예외 메시지·알 수 없는 추가 키는 로깅하지 않는다.
- HTTPX async I/O로 취소 시 연결을 정리한다. 세 종류 전체의 기존120초 한도를 유지한다. 키는 부트스트랩의 메모리 접속값에서 HTTP Authorization 헤더에만 전달하며 프롬프트·결과·DB에 기록하지 않는다.
- 개발·런타임·Windows 잠금 파일에 HTTPX 의존성을 반영했다. 관련 회귀84개, 최종 provider28개, 기동부19개, Windows 번들 경계10개와 API 계약 검사를 통과했다. 실제 GPT-4o 호출·실패·파싱 수치는 [실험 결과](PROFILE_PROPOSAL_RESULTS.md)를 따른다. 설치본·사내 서버는 미검증이다.

**생성 품질의 현재 한계:** v2는 복합219행 중107행만 검증 통과한 부분 초안을 저장했다. v3 수정 단계에서도 필수 값 검사를 통과한 소속·단위 오류가 남았다. 현재 provider는 확인 가능한 필드 역할·단위와 식별자 변형까지 검사하고 실패가 남으면 최대2회 수정 후422로 종료한다. 최종 단순30행과 별도 두 파일(각24행)은 지정한 의미 필드까지 통과했지만 복합 더미는 여전히 첫 종류에서 실패했다. 별도 원본 파일200행 검사와 수동 프로파일 경로의 `partial` 정책은 유지한다. `draft`/`validated`는 자동 파싱 완성이나 모든 의미의 정확도를 보장하지 않는다. [최신 평가](PROFILE_PROPOSAL_RESULTS.md#필드-역할단위일반화-검증-추가-2026-11-04)를 따른다.

### 제한된 자동 수정

```text
종류 하나의 표본 → 최초 생성 → JSON/스키마/동일 요청 검사
  → 격리 작업자에서 원문/named capture로 template 구성 → DATA 전체 선택 표본 실행
  → 유효 초안이 있으면 실패 규칙/미매칭 그룹/허용된 공통 설정만 패치(최대2회)
  → 최초 JSON/스키마부터 무효라 패치할 초안이 없으면 전체 초안 재요청
  → 통과한 줄까지 모두 재실행 → 세 종류 병합
  → 원본 파일별200행 검사·입력 변경 여부 확인 → 검토용 draft 저장
```

### 문장 묶음·부분 수정·서버 템플릿

`ai/toby/profile_patch.py`가 패치 범위를 검증한다. `replacements`는 실제 실패한 rule_id에만 적용하고 규칙 분리/삭제를 허용한다. `additions`는 미매칭 원문이 있는 group_id에만 허용한다. 공통 `header/file_patterns/process_type_map/level` 설정은 대응 실패가 검출된 필드만 수정할 수 있다. 다른 규칙과 요청 식별 정보는 모델이 변경하지 못한다. 패치의 규칙 ID 중복도 최종 DATA 스키마로 거부한다.

초안과 패치는 `template`을 생성할 필요가 없다. `backend/parsing/proposal_templates.py`가 **실제 header를 뺀 message**에서 이름 있는 캡처 구간을 `<*>`로 치환하고 나머지 문구를 보존한다. 겹치거나 공백만 사이에 둔 캡처는 합쳐 선택 인자를 처리한다. 값이 빈 채로 잡힌 캡처도 `<*>` 자리로 센다(-606): 알람 RCV 줄의 `By:`처럼 값이 비기도 하는 필드를 한 규칙이 읽으면 템플릿은 `[By:<*>, RID:<*>->Clear]` 하나다. 이전에는 빈 값 줄에서 `[By:, …]`가 따로 나와 맞는 규칙이 `template_ambiguous`·`template_mismatch`로 떨어졌다. 변수 추출값 자체는 바꾸지 않는다. 한 규칙에서 서로 다른 상수 프레임이 나오면 `template_ambiguous`, 관측된 매칭이 없으면 `template_unobserved`로 수정 요청한다. 만능 템플릿을 만들어 통과시키지 않는다. regex 실행은 기존 취소 가능한 작업자 안에서 수행한다.

패치 요청에는 대상 규칙·관련 원문 그룹·검사 피드백과 잠긴 규칙 ID를 제공한다. 이전 전체 JSON 응답을 대화에 반복하지 않는다. 패치 자체가 무효여도 원래 표본 실패 피드백을 보존해 다음 요청에 함께 전달한다. 매번 **전체 선택 표본과 기존 원문 근거**를 재검사하므로 부분 수정이 다른 줄을 망가뜨린 경우를 차단한다. 저장/반환되는 `profile_json`은 서버가 구성한 템플릿을 포함하며 공개 API/DB 형식은 유지한다.

이 방식은 정규식/이벤트 의미를 코드가 자동으로 정답으로 만드는 방식이 아니다. 현재 복합 입력의 실제 잔여 실패는 [문장 묶음 평가](PROFILE_PROPOSAL_RESULTS.md#문장-묶음부분-수정원문-템플릿-2026-11-04)에 기록한다.

- 피드백: 원래 상대 파일/행·원문·헤더 제거 후 message·적용 규칙·실제 추출값·누락 필드·필요한 캡처 그룹. 실패 조합(사유/규칙/파일)별 최대24예시와 통과 규칙별 최대12예시를 제공하고 제외한 예시 수를 명시한다. 최초 요청에는 선택 표본 전체, 부분 수정에는 실패 관련 그룹 원문을 제공하며 재검사는 선택 표본 전체에 수행한다.
- 스키마 오류에는 필드 경로·검사 유형을 전달한다. 리터럴 매칭은 필드를 채우지 않으며, `process_type_map`만 넣어도 `submodule`이 없으면 실패한다는 실행 의미를 명시한다.
- 수정을 위해 별도 정답 규칙/장비 이름/수치 기준을 주입하지 않는다. 패치는 현재 초안에서 뽑은 대상 규칙/공통 설정과 최신 표본 피드백만 제공한다. 유효 초안이 없는 스키마 수정에만 직전 assistant 후보를 전달하며 실패 이력 전체를 누적하지 않는다.
- 선택된 표본의 모든 줄을 DATA `parse_sample_lines`/행·템플릿 검사로 다시 확인한다. 연속되지 않은 표본을 continuation으로 합치지 않는다. 종류 파일 패턴·공정 파일 표기, 식별자의 숫자 접미사만 추출하는 경우도 검사한다.
- 이전 후보의 전체 추출값을 정답으로 고정하지 않는다. 원문·PM 메타데이터로 확인된 `verified_anchors`만 보호한다. 새 원문 검사가 뒷받침하는 소속·함수·단위 교정은 허용하며, 확인된 ERROR/함수 경계/수치 근거가 사라지면 `regression:*`으로 재검토한다. 임의 `attrs`와 확인하지 못한 레시피 의미를 정답으로 동결하지 않는다.
- 검증은 원문을 임시 파일에 쓰지 않고 별도 `proposal_check_worker.py`에서 수행한다. 생성된 정규식의 조회·매칭은 작업자에서만 실행하며10초 초과/취소 시 자식을 정리한다. 전체 요청120초 제한은 그대로다.
- 입력이 18,000(`INPUT_TOKENS`) 이하인지 **수정 호출마다** 다시 계산한다(-607 전: 입력+예약출력8,000≤30,000). 넘으면 표본/실패 원문을 몰래 잘라 계속하지 않고422 TOKEN_BUDGET_EXCEEDED로 종료한다. 수정 한도 후 검사 실패가 남으면422이며 DB에 초안을 저장하지 않는다.
- 필수 값/형식 검사는 의미 정답 검사가 아니다. PM과 Submodule 구분, 레시피 의미, 선택 사항인 단위, 아직 관측하지 못한 이름·형식은 별도 검토/파일 평가가 필요하다.

### 빠른 생성과 잘린 답 (-610)

2026-11-17 · S15P31B107-610 · 금준영. 시연에서 생성이 1분 걸리던 것을 20초대로, 멘토 서버(0.1.10)의 `response_truncated` 실패를 이어지는 시도로 바꿨다.

- **묶음 크기:** 규칙 호출 한 번에 문장 모양 최대 3개(`BATCH_GROUPS`)를 순서대로 묻는다. -610에서 8개로 늘렸다가 -613에서 되돌렸다: 줄이 긴 실제 로그에서는 8개를 18,000토큰에 맞추느라 모양마다 예시 줄(4→1)과 수정 피드백을 줄이고, 그래도 넘으면 생성이 실패한다.
- **첫 묶음 동시 전송(-610, -613에서 제거):** 종류마다 첫 묶음 최대 6개를 한꺼번에 보내던 것을 뺐다. 동시 요청이 세 종류 합쳐 최대 18개라 사내 서버에서 429·대기가 날 수 있고, 다른 묶음이 만든 규칙을 모른 채 겹치는 규칙을 썼다. 지금은 앞 묶음을 검사해 이미 읽힌 모양을 빼고 다음 묶음을 묻는다.
- **같은 요청 반복 금지:** 모델은 온도 0이라 같은 요청에 같은 답을 낸다. 실측에서 같은 틀린 수정이 다섯 번 왕복했다. 같은 묶음에서 이미 보낸 요청이 다시 만들어지면 피드백에 `repeated` 안내를 붙여 한 번 더 묻고, 그것도 보낸 적 있으면 그 묶음은 마지막 점검으로 넘긴다. 마지막 점검은 안내만 붙이고 시도를 다 쓴다: 마지막 시도에서 서버가 원문으로 확인한 알람 틀을 복구하기 때문이다(`test_profile_alarm_recovery`).
- **잘린 답:** 출력 한도(8,000)에서 잘린 답은 생성 전체 실패가 아니라 실패한 시도 하나다(`outcome=schema_invalid`, usage 없음). 설정 단계는 "짧게" 피드백(`stage=output_limit`)으로 다시 묻고, 규칙 단계는 묶음이 둘 이상이면 반으로 나눠 앞 절반부터 묻는다. 그 종류의 이후 묶음도 줄어든 크기를 쓴다. 마지막 답이 잘린 채 실패하면 실패 이유가 `ai.validation=response_truncated`라 화면이 출력 한도를 원인으로 보인다. 전체 기간 자동 수정(`repair`)의 잘린 답은 전처럼 바로 실패한다.
- **프롬프트:** reasons는 1~3개, 각 80자 이내, 규칙마다 쓰지 않는다. JSON은 들여쓰기 없이 한 줄.
- **표본 자동 선택(FE):** 기본 프로파일(`builtin=latest`) 버전으로 모듈 파일 목록을 받아 그 파일 종류를 파일명 관례보다 먼저 쓴다. 전에는 `AGN_GSP_09`·`PHY_GAS01_09`처럼 관례 밖 이름이 "종류 미확인"으로 빠져, AI 후보의 파일 규칙에 없는 파일이 되어 전체 기간 시험이 `unknown_log_type`으로 실패했다. 기본 프로파일 목록을 못 받으면 전처럼 파일명만 본다.
- **남은 한계:** AI가 쓰는 파일 이름 규칙은 표본에서 본 이름을 나열한다. 다른 날에 처음 나온 submodule 이름(예: 사건 때만 생기는 파일)은 그 프로파일로 "종류 모름"이 된다. → -612에서 고쳤다([아래](#다른-날-처음-나온-submodule-이름--612)).
- **실측:** 이 PC, OpenAI 직접 연결 gpt-4o, 시연 4차본 Module2 10/07(파일 310개, 표본 sequence 19·submodule 33·alarm 7 모양). 전체 22.3·23.5초(AI 호출 13~15초, 검증·전체 기간 시험 약 7초). 그날 8,102줄과 10/06 7,357줄 모두 미파싱·부분 0. 1회 비용 약 0.3달러(입력 약 10만·출력 약 5천 토큰). 같은 요청 반복을 막기 전 1회는 36.8초였다. GMS 경유·멘토 사내 서버는 측정하지 않았다. -613으로 되돌린 뒤(3개·순서대로) 같은 조건 1회 48.4초, 미파싱 0.

### 생성 결과에 전체 기간 검증을 함께 저장 (-611)

2026-11-17 · S15P31B107-611 · 금준영.

- proposeProfile은 후보를 저장한 뒤, 생성 중에 이미 한 전체 기간 시험 파싱과 그날 200줄 표본 검사로 validateProfile(full=true)와 같은 검증을 저장한다. 승인 도장(`_approval` format 2, 규칙 요약, 설정 태그, 파일 서명)도 같다.
- 응답의 `validation`이 채워지고, 프로파일 상태는 그 검증에 따라 `validated`(승인 가능) 또는 `draft`(예: 알람 제외 동의가 필요)다. -611 전에는 늘 `draft`, `validation: null`이었다.
- 화면은 `validation.full_trial`이 있으면 다시 검증하지 않고 바로 검토 화면으로 간다. 대신 서버가 200줄 표본 검사를 한 번 더 한다(약 1초). 실측(설치본과 같은 빌드, GMS gpt-4o, 시연 4차본 Module2 10/07): 생성 버튼부터 검토 화면까지 27.5·32.7초(-611 전 34.6·35.5초).
- 이 저장이 실패하면(다른 검증이 진행 중, 설정 변경 등) 디버그 로그에 `proposal_validation_skipped`를 남기고 검증 없는 초안을 돌려준다. 화면은 전처럼 validateProfile을 부른다.
- 승인 때는 전처럼 파일을 다시 조회해 저장한 서명과 비교한다. 생성 뒤 파일이 바뀌었으면 다시 검증을 요구한다.

### 다른 날 처음 나온 submodule 이름 (-612)

2026-11-17 · S15P31B107-612 · 금준영. AI 프로파일의 submodule 파일 이름 규칙이 표본에서 본 이름만 읽어, 다른 날 처음 나온 이름(사건 때만 생기는 파일 등)이 "종류 모름"으로 분석에서 빠졌다. 기본 프로파일 v11의 `^(?!(?i:sequence)_\d{2}\.log$)(?P<submodule>[A-Z]\w*?)_(?P<hour>\d{2})\.log$`에는 없던 문제다.

- **원인:** 설정 단계에서 모델이 표본 이름을 나열한다(gpt-4o 실측 `AGN_GSP_\d+\.log$`·`PHY_GAS01_\d+\.log$`·`Submodule\d+_\d+\.log$` 등, 프롬프트도 "같은 이름 계열의 여러 번호가 관측된 경우만 일반화"라고 안내한다). 서버 파일명 보정 세 단계(`complete_file_ownership`·`repair_filename_domain`·`generalize_file_patterns`)도 원문으로 확인한 이름이나 같은 계열 번호만 일반화하고, 표본 줄이 적은 파일은 시각까지 고정한다(`^(?P<submodule>Submodule11)_(?P<hour>13)\.log$`). 시연 10/07 표본의 submodule 규칙 34개 중 처음 보는 이름을 읽는 것이 없었다.
- **바꾼 것(서버 보정, 프롬프트는 그대로):** `generalize_file_patterns` 끝에서 일반 규칙을 하나 붙인다(`_unseen_owner_fallbacks`). 본문 태그·실행 경계로 소속이 확인되고 원문 시각으로 hour/date 자리가 확인된 파일 이름에서 소속 자리를 식별자 범위 `[A-Za-z_][\w.:-]*`로, 시각 자리를 일반 범위로 둔다. 같은 모양인 다른 종류의 표본 이름은 앞의 `(?!...)`로 뺀다. 시연 실측 결과: `^(?!(?:sequence)_(?:(?:[01]\d|2[0-3]))\.log$)(?P<submodule>[A-Za-z_][\w.:-]*)_(?P<hour>(?:[01]\d|2[0-3]))\.log$`.
- **지키는 것:** 맨 뒤에 붙으므로 표본 파일은 전처럼 앞 규칙으로 읽힌다. 이 규칙에 맞는 표본 파일 가운데 하나라도 원문이 다른 소속(다른 태그·섞인 소속)이나 다른 시각을 보이면 붙이지 않는다. 모델 규칙이 이미 처음 보는 이름까지 읽으면(소속 글자를 바꾼 이름으로 확인) 붙이지 않는다. `process_file_patterns`는 바꾸지 않으므로 처음 보는 이름은 공정 파일이 되지 않는다. 검토 표시는 기존 `review_required.server_file_variable_repairs`와 "표본 외 파일의 종류와 본문 호환성도 검토하세요" 안내다.
- **한계:** 이름에 시각이 없는 배치에는 일반 규칙을 만들지 않는다. 처음 보는 이름의 파일이 실제로는 다른 종류여도 submodule로 읽는다(기본 프로파일 v11과 같다). 그 본문은 submodule 문장 규칙으로 읽으므로 맞지 않는 줄은 미파싱으로 드러난다. 모델이 캡처 없이 쓴 계열 규칙(`Submodule\d+_\d+\.log$`)이 먼저 맞는 처음 보는 번호는 종류는 맞지만 소속·시각 캡처가 없다(기존 동작).
- **실측:** 이 PC, OpenAI 직접 gpt-4o, 시연 4차본 Module2 10/07로 생성 1회 25.9초(-610의 22~24초 범위, 모델 규칙은 -610과 같은 이름 나열). submodule 파일 규칙 35개 중 마지막이 일반 규칙. 10/06 전체 기간 검증: 파일 288개·7,357줄 미파싱·부분 0, 승인 가능. 두 날짜의 실제 파일 이름과 처음 보는 이름 4개(`HEATER_A_05`·`NEW_UNIT_23`·`VALUE_INTERLOCK_14`·`Submodule16_02`)를 그 프로파일로 분류하면 "종류 모름" 0. 같은 표본(파일 225개)에서 `generalize_file_patterns`는 0.26초. 시험: `test_profile_filename_generalization.test_name_first_seen_on_another_day_still_reads_as_submodule`(검사 작업 경유).

### 원문으로 확인 가능한 필드와 일반화 검사

- `ProposalInput.selected_pm`, `pm_aliases`, `target_date`는 BE의 기존 선택·등록 정보다. 상대 파일 정보와 함께 전달하며 절대 루트/자격증명은 넣지 않는다. Alarm은 다른 PM이 섞일 수 있어 선택 PM으로 덮지 않는다.
- `source_observations`는 등록 PM 태그 바로 뒤 식별자, 명시적 Run/End mode 경계, 독립적인 이름=숫자 기록에서 확인한 원문 값/문자 범위다. 최대12개 대표 모양을 제공한다. **정답 프로파일/정규식이 아니며** 정적 코드로 찾은 관측값이다. Python 문자 오프셋이며 byte_offset이 아니다.
- `proposal_fields.py`는 실제 named group의 원문 범위와 비교해 PM을 하위 모듈로 잡은 경우, 소속/전체 함수/상태 누락, 숫자 일부 캡처, 원문 단위·파라미터 이름 누락을 검사한다. 단위는 인접한 원문 토큰을 보존하며 물리적 의미·설정/측정 구분이나 단위 환산을 추정하지 않는다.
- 등록 PM을 확인할 수 있는 `[PM] [식별자]` 구조 및 명시적 경계에 한해 역할을 검사한다. 설명문 속 인용된 Run 문자열을 실행 경계로 확정하지 않는다. 다른 문법의 역할을 임의로 채우지 않으며 확인할 수 없는 소속/함수/파라미터 및 레시피는 `review_required`로 남긴다.
- 원문 식별자의 길이·대소문자·숫자 형태를 유지해 글자만 바꾼 `identifier_probe`를 실행한다. 종류별 최대24개, 규칙/필드 조합당1개다. 실제 장애 로그가 아닌 **합성 검사 반례**이며 PM·소속·함수가 리터럴로 고정된 경우를 검출한다. PROC/POST 매핑 키인 Process 소속은 임의로 바꾸지 않는다. 유한한 반례 통과가 모든 새 형식 지원을 증명하지 않는다.
- `generation.field_validation`은 모델 판단이 아닌 코드 검사 메타데이터다. 종류별 `sample_rows`, `identifier_probes`, `passed_identifier_probes`, `review_required`(사유별 행 수)를 제공한다. 현재 검토 사유는 `unverified_submodule_role`, `unverified_function_role`, `unverified_parameter_binding`, `unverified_recipe_semantics`다. 빈 사유는 이 검사가 아는 실패/검토 사항이 없다는 뜻이며 의미 정확도100%가 아니다.
- 프론트 요청 DTO는 유지하며 검토 화면이 새 메타데이터를 표시하는 UI는 이번 작업에 포함하지 않았다. 기존 승인 프로파일을 실행하는 파서와 Toby 원인 분석은 그대로 사용한다.

## HTTP 요청과 응답

### 별도 알람 경로의 표본 (-294)

FE는 기존 `listCatalogFiles`를 모듈용(`source` 생략 또는 `module`)과 설비 알람용(`source=alarm`)으로 각각 호출한다. 알람 조회는 선택 `module_id`의 `equipment_id`에 등록된 경로만 사용한다. [카탈로그 계약](CATALOG_API.md#프로파일-표본의-모듈알람-출처-선택--294)의 출처별 페이지·총 개수·미등록/빈 날짜/접근 오류를 그대로 표시한다. 목록 레이아웃 문제 -290과 BE 조회 범위 수정은 별개다.

제안 요청 형식은 바꾸지 않는다. 알람 목록의 `source_root`와 `source_file`을 그대로 넣고 사용자가 선택한 종류 `log_type=alarm`을 지정한다. 예를 들어 날짜 파일 템플릿이면 아래처럼 `alarm`/`20261006.log`다. 모듈 항목은 반환된 원문 PM 이름/상대 경로를 쓴다. 제안 서비스는 등록 경로·해당 날짜의 파일·본문 접근을 재확인하고, 생성된 규칙의 DATA 검증을 통과해야 미승인 프로파일을 저장한다. 아래 예시는 해당 설비의 알람 루트가 등록된 경우다. 별도 루트가 없을 때 모듈 폴더 안의 알람 파일을 선택하는 기존 동작도 유지한다.

```json
{
  "name":"new-equipment",
  "version":1,
  "samples":{
    "module_id":"<module_id>",
    "target_date":"20261006",
    "files":[
      {"source_root":"Module1","source_file":"20261006/sequence.log","log_type":"sequence"},
      {"source_root":"Module1","source_file":"20261006/submodule.log","log_type":"submodule"},
      {"source_root":"alarm","source_file":"20261006.log","log_type":"alarm"}
    ]
  },
  "instructions":"이전 후보에서 누락한 End 변형도 구분해 주세요."
}
```

instructions는 선택이며 기본 빈 문자열, 최대 2000자다. 원문 전체·키를 넣는 용도가 아니며 generation에 저장하지 않는다. API가 사용자 문장의 모든 비밀을 자동 식별하는 기능은 제공하지 않는다. 세션·Host·Origin과 공통 ErrorResponse를 사용하고 쿼리·추가 필드·중복 파일 참조를 거부한다.

Sequence/Submodule은 각각 최소 1개, 전체 최대 500개다. Alarm은 선택이다(11-13 -572): 알람 파일이 없는 모듈은 Alarm 표본 없이 알람 규칙 없는 후보를 만들고, 검증에서 수동 등록 프로파일과 같은 알람 제외 동의(`ALARM_UNAVAILABLE_*`)를 받는다. FE는 알람 경로가 그날 파일을 보여 주면 Alarm 표본을 요구한다. 진행률의 `total_kinds`는 선택한 종류 수(2 또는 3)다. log_type은 사용자가 확인한 제안용 표본 종류이며 파일명으로 확정한 종류가 아니다. FE 자동 선택은 등록 경로·파일명 관례로 추천한 뒤 사용자가 수정할 수 있다. selection은 module_id로 받는다(이름·별칭 불가). Sequence/Submodule은 선택 PM 루트만, Alarm은 설정에 전용 alarm_root가 있으면 그 루트(source_root=alarm)만 사용한다. 전용 루트가 없으면 선택 PM 루트의 Alarm 파일을 사용한다.

source_file은 등록 root_dir 기준 상대 경로이며 카탈로그에서 선택 날짜의 실제 파일과 일치해야 한다. 절대 경로·부모 이동·역슬래시·다른 PM/날짜 참조를 거부한다. 실제 경계 밖 링크도 거부한다. 설정·파일의 크기/수정 시각/식별 정보/읽기 권한을 표본 선택과 저장 전에 대조한다.

성공은 201 ProfileRecord·ETag·URL 인코딩한 상세 Location·Cache-Control: no-store다. name/version으로 DATA version_id를 사용한다. 승인 상태로 저장하지 않는다. -611부터는 생성 때 한 전체 기간 시험과 200줄 표본 검사로 validateProfile(full=true)와 같은 검증(`_approval` 도장 포함)을 함께 저장해, 응답 프로파일은 그 검증에 따라 `validated` 또는 `draft`이고 `validation`이 채워진다(저장 실패 시 전처럼 draft·validation 없음). AI 제안을 사용하려면 approveProfile을 거친다(검증이 없거나 draft면 validateProfile 먼저). 중복 버전은 기존 값을 덮어쓰지 않고 409 RESOURCE_IN_USE다.

## DATA 샘플링과 검증

> -566(2026-11-13): 용량 한도(당시 파일당 4MiB·합계 16MiB·500개; -577에서 아래와 같이 확대)는 표본을 읽을 때의 메모리 한도이고, 토큰 한도와는 따로다. 토큰은 호출당 30,000(출력 8,000 → 입력 22,000, -607부터 입력 18,000)이고 표본 줄 몫은 약 18,000(바이트÷3 어림)이다. 단계형 생성의 **설정 단계**(header·시각 형식·파일 이름 규칙)와 사전 토큰 검사만, 묶음당 한 줄로도 입력 한도를 넘으면 실패한 줄이 있는 묶음과 입력에서 흔한 묶음부터 넣고 나머지 묶음과 그 모양(`sample.shapes`)을 뺀다. 뺀 수는 `model_selection.omitted_groups`·`omitted_shapes`로 입력에 남는다. 문장 규칙은 다음 단계가 표본 전체 묶음을 3개씩 보내 만들므로 빠지는 묶음이 없고, 규칙 단계·단일 호출 방식은 지금처럼 묶음을 빼지 않고 실패한다. 호출 한도(종류당 64)에 닿았을 때 이미 90% 이상 읽는 후보가 있으면 그 후보를 `selection.reason=repair_limit`으로 돌려준다(없으면 지금처럼 `call_limit` 실패). 11-12 멘토 실PC에서 표본 425개로 생성이 시작도 못 한 일(-558·-563)에 대한 수정이다.

내용을 읽는 샘플러는 별도 자식 프로세스로 실행한다. DATA select_sample을 종류마다 한 번 호출하고 seed=0, 샘플 예산 18000토큰 추정치, 이어진 구간·모양별 대표 선택을 그대로 사용한다. Alarm 파일당 16MiB·기타 파일당 4MiB, 전체 32MiB, 물리 행 128KiB, 파일당 100000행, 입출력 8MiB 한도로 메모리 사용을 제한한다. 초과는 일부 파일만 성공으로 저장하지 않고 503 QUERY_BUDGET_EXCEEDED다. 빈 필수 표본도 거부한다.

선택 파일 크기를 본문 읽기·AI 호출 전에 검사한다. Alarm 파일16MiB·기타 파일4MiB/합계32MiB 초과이면 `details=[{"field":"samples.files","reason":"sample_read_budget"}]`로 대표 파일 선택을 안내한다. 선택 개수 500개가 LLM에 파일 전체를 전송하거나 하루치 전체를 검증한다는 뜻은 아니다. 이보다 큰 자료의 스트리밍 표본 추출은 이번 범위에 포함하지 않는다.

2026-11-13 -577: FE 자동 선택과 수동 추가에도 같은 한도를 적용한다. 등록된 별도 Alarm 경로의 정확히 16MiB 파일·합계 32MiB, 행 길이 256/4096바이트의 4조건을 실제 표본/검증 작업자와 후보 저장까지 검증했다. 알람 전체 파싱 한도도 16MiB로 맞춘다. [재현과 남은 검증](AI_ALARM_SAMPLE_LIMITS.md).

DATA는 알려진 SEMES LOT/wafer 자리에서 발견한 값을 같은 모양의 가명으로 바꾼다. **전체 비밀·임의 장비 식별자에 대한 익명화가 아니다.** 상대 파일명과 원래 행 번호는 유지되고, 원문에 있는 경로·기타 식별자를 모두 지우지 않는다. 절대 등록 루트·자격증명은 provider 입력에 보내지 않는다. 새로운 형식/외부 전송 정책에서 추가 마스킹이 필요하면 DATA·AI와 먼저 형식을 정한다. 파일명의 날짜·시각과 원문 시각을 임의로 바꾸지 않는다.

제공자가 돌려준 후보는 ParsingProfile의 strict JSON 검사·정규식/규칙 의미 검사를 통과해야 한다. 요청한 name/version·draft/llm·해당 로그 종류 하나가 일치해야 하며 승인 상태·다른 이름·다른 종류를 받아 보정해 저장하지 않는다. 세 후보를 합친 뒤 DATA 파일 분류가 사용자의 지정 종류와 일치하는지 확인한다. 원본 파일의 앞 200행에 check_profile을 실행해 can_proceed와 각 종류의 관측/파일 성공을 확인한다. 이 검증의 원문 예시는 provider에 보내거나 generation에 저장하지 않는다.

## AI 제공자 주입 계약

기준 코드: [proposal_provider.py](../backend/api/proposal_provider.py). 앱 구성 시 create_app(config, proposal_provider=provider), 또는 사용자 runtime_factory에서 open_runtime(config, proposal_provider=provider)로 주입한다. 커스텀 runtime_factory와 create_app의 provider 인자를 동시에 지정하면 구성 오류다. HTTP 요청으로 모듈 경로·키·모델을 주입하지 않는다. 제공자가 사용하는 HTTP client와 키 수명은 해당 구성자가 관리한다.

| 호출/타입 | BE가 요구하는 계약 |
| --- | --- |
| ProposalInput | name, version, DATA LogSample 하나, instructions, selected_pm/pm_aliases/target_date(선택). `selected_file_kinds`는 이번 선택 파일의 상대 경로→종류, `observed_submodules`는 선택 원문에서 확인한 소속 식별자 목록(기본 빈 값). 파일 경로는 상대 source_file이며 LogSample text는 DATA 가명 처리 결과 |
| count_input_tokens(request) → int | **실제 사용할 모델의 토크나이저**로 전체 지시문·스키마·입력 직렬화까지 센 정확한 입력 토큰 수. bool/음수/None/추정치 불가 |
| generate(request, max_output_tokens=8000) | 동일 입력으로 한 종류의 ParsingProfile JSON을 생성. 취소를 준수하고 모델·프롬프트 선택/보완은 AI가 담당 |
| ProposalOutput | profile_json(최대 1MiB), model, prompt_version, reasons, usage, attempts/field_validation(선택) |
| ProviderUsage 또는 null | 실제 제공된 input_tokens/output_tokens만 기록. 일부/전체 미제공은 null. 추정 샘플 토큰으로 채우지 않음 |
| ProposalAttempt | attempt(종류 내 1~64), phase(draft/settings/rules/final), group_ids(최대 3, -610~-612는 8), counted_input_tokens, usage, outcome(schema_invalid/sample_invalid/valid), sample_total/sample_passed. 원문 없음 |

기존 비교 제공자는 세 종류를 순차, 현재 staged 제공자는 최대3개 병렬로 요청하며 **각 호출마다** 사전 입력이 18,000(`INPUT_TOKENS`) 이하인지 검사한다(-607 전: 전체 입력+예약 출력 8000≤30000). DATA UTF-8 바이트/3 추정치는 표본 선택에만 쓴다. 이 추정치를 모델 usage로 저장하거나 정확한 토큰 계산을 대신하지 않는다. 토큰 초과는 422 TOKEN_BUDGET_EXCEEDED이며 provider 생성 호출을 하지 않는다. 실제 제공 usage는 형식과 출력 토큰(≤ `max_tokens`)만 검사한다. 서버가 센 입력 토큰은 서버 토크나이저 값이라 실패 사유가 아니다(-607: 사내 모델이 앱 기준 22,000 이하 요청을 23,900으로 셌다). 생성·토큰 계산에서 발생한 원시 예외 메시지는 공개하지 않는다.

**남은 확인:** 관측한 규칙 누락/필수 그룹 누락의 개선과 별도 형식 평가, 사내 모델/tokenizer·인증·usage 계약 및 설치본 검증이 남았다. 새로운 로그 형식의 마스킹 완전성은 보장하지 않는다.

## 저장·시간 제한·늦은 결과

generation_json에는 종류별 모델·프롬프트 버전·이유·최종 호출 usage, 선택한 파일/행 참조, DATA의 실제 읽은 입력 행 수와 선택 행 수, 추정 표본 토큰, 200행 검증의 수치, 토큰 정책·시각을 보관한다. `attempts`는 호출별 실제 사용량/검사 결과이며 `aggregate_usage`는 최초 생성과 수정 호출의 합이다. 어느 호출이 usage를 보고하지 않으면 해당 합계 필드는null로 두어 일부 합계를 전체 사용량으로 보이지 않는다. 3만 토큰 제한은 합계가 아닌 각 호출에 적용한다. 공개 generation 허용 키에 두 필드를 추가했으며 기존 usage는 최종 호출 의미를 유지한다. 원시 프롬프트·응답·샘플 text·키는 저장하지 않는다. 기존 parsing_profile 4개 컬럼과 DATA DTO를 유지한다.

제안은 전역 1개, 전체 준비 예산 최대 120초다. 메타데이터는 카탈로그의 2개 제한(표본 날짜 파일 목록 30초 -510, 표본 읽기 확인 5초), 샘플러는 30초·1개, 내용 검증은 기존 ProfileRunner의 2개 작업자·파일당 30초 제한을 공유한다. 전체 준비 시간 초과는 504 AI_TIMEOUT이며 자식 정리를 기다린다. 따라서 취소 정리 시간은 응답까지 추가될 수 있다.

취소/timeout된 provider 호출은 늦게 반환해도 결과를 버린다. 남은 provider task가 정리되기 전에는 재요청을 503 BUSY로 막아 작업이 무제한 쌓이지 않게 한다. provider는 취소를 준수해야 하며 runtime 종료는 소유한 요청·provider·샘플러 task와 프로세스 정리를 기다린다. Python에서 취소를 무시하는 임의 외부 구현을 강제로 안전 종료할 수 있다고 보장하지 않는다.

파일 I/O와 제공자 호출은 DB 트랜잭션 밖에서 한다. 마지막 저장은 settings.guard→단일 writer 안에서 설정·기한·중복 버전을 재확인하고 profile/generation을 함께 INSERT한다. 오류는 롤백한다. 최종 짧은 커밋이 접수된 뒤 HTTP 연결이 끊기면 기존 원자적 저장 정책대로 커밋 완료를 기다릴 수 있다. provider 자체의 늦은 반환이 DB를 쓰는 callback은 없다.

| 오류 | 의미 |
| --- | --- |
| 403 / 404 | 루트/파일 접근 거부 또는 선택 날짜 리소스 없음 |
| 409 SOURCE_CHANGED / RESOURCE_IN_USE | 선택·생성 중 표본/설정 변경 또는 중복 버전 |
| 422 VALIDATION_ERROR / UNSUPPORTED_PROFILE / TOKEN_BUDGET_EXCEEDED | 잘못된 선택, 후보 구조/종류/표본 파싱 실패, 토큰 초과 |
| 503 AI_UNAVAILABLE / BUSY / QUERY_BUDGET_EXCEEDED | 제공자 미연결·호출/토크나이저 실패, 동시 처리 제한, 샘플/조회 한도 |
| 504 AI_TIMEOUT | 전체 준비 기한 또는 제공자 timeout |

## 검증 근거

test_profile_proposals.py는 합성 임시 파일·실제 SQLite·DATA 자식 프로세스와 **테스트용** StubProvider로 BE 계약을 검증한다. 등록 루트/날짜·세 종류·가명 처리·정확한 입력 예산·usage null·비정상 JSON/규칙/분류/파싱·중복 버전·원자적 롤백·생성 중 변경·샘플러 timeout·늦은 결과 격리·연결 취소/종료를 포함한다. 실제 AI 생성이나 실제 SMB·배포 패키지 성능은 검증 범위가 아니다. 전체 검사 명령은 [API 개발 참고](api/README.md)를 따른다.
