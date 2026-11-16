# AI 실패 단계와 상세 안내

2026-11-13 · S15P31B107-576 · 정의찬 · 최신 dev `c39249c1` 기준, MR 검토 대상

프로파일 생성의 “AI 입력 준비 실패”만으로 토큰 초과와 토크나이저 준비 실패를 구분하기 어려웠다. 접속 확인·프로파일 생성·사건 분석에서 원인, 실패 단계, 다음 조치, 복사 가능한 오류 상세를 표시한다.

| 원인 | 안내 |
| --- | --- |
| 입력+예약 출력 초과 | 전체 30,000토큰, 프로파일 출력 8,000·입력 18,000(-607 전 22,000) 한도와 표본 축소 |
| 토크나이저 다운로드·캐시 권한·그 밖의 로딩 실패 | 각각 다운로드, 접근 권한, 설치/캐시 확인 |
| 401·403·404·3xx·429·5xx | 인증, 접근 권한, 모델/경로, 최종 URL, 사용량, 서버 오류 구분 |
| 연결·시간·입력·응답 검증·저장 실패 | 각 단계에 맞는 확인 사항 |

기존 API의 HTTP 상태·상위 코드는 유지한다. 프로파일 오류의 `details`에는 `generation.stage`, `generation.log_type`, `ai.reason`, 확인 가능한 `ai.http_status`·안전한 예외 종류를 담는다. 예: `AI_UNAVAILABLE` 응답 안에 `ai.reason=AI_ACCESS_DENIED`, `ai.http_status=403`. 단계는 `initializing`, `preparing_input`, `generating`, `repairing_full_trial`을 구분하며 기존 schema/settings/rules 진단도 유지한다.

사건 분석의 저장 오류에는 허용된 코드와 검토된 문장만 남긴다. FE는 알려진 상세 필드와 요청/분석 ID만 복사하며 모델 응답·로그 원문·경로·키·임의 예외 메시지는 출력하지 않는다. AI 모듈이 없는 배포도 시작되도록 BE 제공자 계약에서 예외 형식을 정의한다. 알람 없는 모듈 생성(-572), 단계형 입력 축소(-566), 기본 오류 안내(-569/-570), 새 AI 결과 요약(-562)을 보존한다.

검증은 합성 표본·HTTP 모의 응답·로컬 브라우저를 사용한다. 실제 사내 LLM 장애 원인이나 설치본 동작을 확인한 것으로 해석하지 않는다. `backend`의 `test_ai_failure_details.py`, `test_profile_model_provider.py`, `test_profile_proposals.py`, `test_profile_staged.py`, `test_toby_api.py`, `test_toby_desktop_provider.py`, `test_profile_provider_bundle.py`, `test_optional_ai_startup.py`, `test_ai_providers.py`를 실행한다. 오래 걸리는 회귀도 포함하려면 `-m 'slow or not slow'`를 붙인다.

FE 모델 테스트 502개 및 API 계약 50개·타입 검사·Electron 빌드 통과. `node tests/ai-error-details-smoke.cjs`에서 실제 React 오류 카드 3종, 상세 펼치기·안전한 복사, 900/420px·밝은/어두운 테마를 확인했다. 화면은 `frontend/test-results/AI_ERROR_DETAILS_*.png`에 저장한다.

BE는 위 목록 203개 중 202개가 통과했다. `test_unknown_group_or_attempted_locked_rule_change_is_not_saved`는 모의 호출 횟수를 12회 이하로 고정한 기존 slow 테스트이며, 같은 dev BE에서도 15회로 실패함을 재현했다(변경본 동시 실행에서는 21회). 무효 후보 미저장은 통과하며 이번 변경은 생성 재시도 횟수를 바꾸지 않는다. 기존 기대값·병렬 호출 취소 시점을 따로 검토할 사항으로 남긴다.

CI 후속: 독립 Toby 번들에는 API 패키지가 없으므로 공통 `TobyFailure`는 BE 예외를 상속하지 않는다. 프로파일 제공자 경계에서 `ProposalProviderFailure`로 변환해 진단을 전달한다. 이 경계로 독립 AI 번들과 AI 없는 BE 기동을 모두 보존하며, `python -m unittest discover -s scripts -p test_windows_backend.py`로 번들 배치도 검사한다.

## 원인 한 줄과 진단 코드 (-604, 2026-11-16)

AI 프로파일 생성이 표본 검증이나 전체 기간 시험 파싱에서 실패하면, 실패 창에 두 줄을 더 보인다(접힌 오류 상세를 열지 않아도 보이고, '오류 상세 복사'에도 들어간다). 현장에서 파일을 넘기지 않고 화면만 보고 판단하거나, 코드 한 줄을 불러 주거나 타이핑해 전달하기 위한 것이다.

```text
원인 요약: Sequence 표본 300줄 중 261줄(87%) 읽음 · 맞는 규칙이 없는 줄 36 · 시작·끝·오류 역할을 틀리게 읽음 3 · 이름 바꿔 넣기 검사 4/5 · 모델 호출 41회
진단 코드: SEQ-S 261/300 N36 R3 P4/5 C41
```

진단 코드 읽는 법:

| 자리 | 뜻 |
| --- | --- |
| `SEQ` · `SUB` · `ALM` · `ALL` | Sequence · Submodule · Alarm · 프로파일 전체 |
| `-T` `-R` `-S` `-X` `-L` `-F` | 파일·머리말 설정 · 파싱 규칙 · 표본 검증 · 응답 구조 · 호출 한도 · 전체 기간 시험 파싱 |
| `261/300` | 읽은 줄 / 검사한 줄. 90% 미만이면 부분 허용 대상이 아니다 |
| `N` | 맞는 규칙이 없는 줄(`no_rule_matched`) |
| `H` | 머리말이 안 맞는 줄(`header_mismatch`) |
| `R` | 시작·끝·오류 역할을 틀리게 읽음(`wrong_role:*`, `role_conflict:*`) |
| `W` | 값을 잘못 뽑음(`wrong_capture:*`, `missing_capture:*` 등) |
| `T` | 시각을 못 읽음(`ts_truncated`, `ts_format_mismatch`, `bad_format:ts`) |
| `I` | 다른 이름에는 안 맞는 규칙(`identifier_probe:*`) |
| `F` | 파일 규칙 불일치 |
| `M` | 그 밖의 문제 |
| `P4/5` | 이름 바꿔 넣기 검사 통과 / 전체. 하나라도 떨어지면 부분 허용 대상이 아니다 |
| `C41` | 이 로그 종류에서 모델을 부른 횟수 |
| `U` `Q` `A` | 전체 기간에서 못 읽은 줄 · 일부만 읽은 줄 · 자동 수정 횟수 |

- 90% 이상을 읽고도 실패했다면 `N`·`H`가 아닌 글자(`R` `W` `T` `I` 등)가 하나라도 있거나 `P`가 전부 통과가 아니다. 틀리게 읽은 줄은 부분 허용하지 않기 때문이다.
- 숫자는 실패 직전 마지막 검사 결과다. 서버는 `ErrorResponse.details`의 `generation.summary`(예 `t=300;p=261;pt=5;pp=4;c=41;N=36;R=3`)로 주고, 화면이 문장과 코드로 바꾼다. 형식이 맞지 않으면 두 줄을 보이지 않는다.
- 들어가는 것은 정수와 위 글자뿐이다. 사유 코드는 묶음 글자로 바뀌므로 로그 원문·파일 이름·모듈·LOT 이름은 들어갈 수 없다. 같은 숫자를 디버그 로그(`ai_profile_failed`)와 실패 기록(`profile-failures`)에도 남긴다.
- 디버그 로그 줄은 `{"ev":"ai_profile_failed","code":"UNSUPPORTED_PROFILE","stage":"sample","kind":"sequence","counts":{"t":300,"p":261,"pt":5,"pp":4,"c":41,"N":36,"R":3}}` 모양이다. 0.1.7에서는 숫자 키 `t`가 기록 시각 필드 `t`와 겹쳐 숫자 요약이 있는 실패의 줄이 조용히 빠졌다. -605(0.1.8)부터 숫자를 `counts` 한 필드로 묶어 남긴다.
- 파일 단위 실패(종류를 모르는 파일, 읽기 실패)와 응답 구조 실패처럼 검사한 줄이 없는 경우에는 두 줄이 나오지 않는다.
- 이 한 줄은 어떤 조건에서 떨어졌는지까지 알려 준다. 어느 줄 모양을 못 읽었는지는 원문이 있어야 하므로 [AI HTTP 원문 기록](AI_HTTP_TRACE.md)을 현장에서 직접 확인한다.

## 서버가 센 입력 토큰과 앱의 입력 한도 (-607, 2026-11-16)

멘토 사내 서버에서 AI 프로파일 생성이 "AI 응답 검증 실패 — choices·message·종료 상태 또는 토큰 사용량 형식이 예상과 다릅니다"로 실패했다. 응답 기록은 HTTP 200, `finish_reason` `stop`, `content` 있음, `prompt_tokens` 23,900 · `completion_tokens` 6,034였다. 앱은 보내기 전에 입력을 GPT-4o 토크나이저로 세어 22,000토큰 안에 맞췄는데, 사내 모델은 같은 입력을 자기 토크나이저로 23,900토큰으로 셌다. 앱은 응답의 입력 토큰이 22,000을 넘으면 답을 버렸다.

- 서버가 센 입력 토큰으로는 실패시키지 않는다(프로파일 생성의 응답 검사·후보 검사·수정 검사, AI 해석의 응답 검사). 서버가 요청을 받아 끝까지 답했다면 서버 한도 안이다. 서버 한도를 넘으면 서버가 400으로 거절하고 앱은 "AI 요청 형식 거부"로 안내한다.
- 출력 토큰이 요청한 최대치(프로파일 8,000, AI 해석 예약값)를 넘는 응답은 지금처럼 거절한다.
- 프로파일 생성이 호출 하나에 보내는 입력을 앱 기준 18,000토큰으로 낮췄다(`api.proposal_provider.INPUT_TOKENS`). 서버가 20% 더 세어도 18,000 × 1.2 + 8,000 = 29,600으로 30,000 안이다. 넘치는 예시 줄은 지금처럼 대표 줄만 남기고 줄인다.
- AI 해석의 입력 크기는 바꾸지 않았다(개발 PC 기록 최대 약 19,000토큰).
- 응답 형식이 깨지면 공개 오류 상세 `ai.envelope`가 깨진 부위를 말하고(`not_json`, `choices`, `tool_calls`, `content_empty`, `reasoning_only`, `finish_reason:<값>`, `usage_invalid`, `output_over`), 화면은 그 원인 하나만 안내한다. 값 목록은 [프로파일 제안 API](PROFILE_PROPOSALS_API.md)에 있다.
