# AI 실패 단계와 상세 안내

2026-11-13 · S15P31B107-576 · 정의찬 · 최신 dev `c39249c1` 기준, MR 검토 대상

프로파일 생성의 “AI 입력 준비 실패”만으로 토큰 초과와 토크나이저 준비 실패를 구분하기 어려웠다. 접속 확인·프로파일 생성·사건 분석에서 원인, 실패 단계, 다음 조치, 복사 가능한 오류 상세를 표시한다.

| 원인 | 안내 |
| --- | --- |
| 입력+예약 출력 초과 | 전체 30,000토큰, 프로파일 출력 8,000·입력 22,000 한도와 표본 축소 |
| 토크나이저 다운로드·캐시 권한·그 밖의 로딩 실패 | 각각 다운로드, 접근 권한, 설치/캐시 확인 |
| 401·403·404·3xx·429·5xx | 인증, 접근 권한, 모델/경로, 최종 URL, 사용량, 서버 오류 구분 |
| 연결·시간·입력·응답 검증·저장 실패 | 각 단계에 맞는 확인 사항 |

기존 API의 HTTP 상태·상위 코드는 유지한다. 프로파일 오류의 `details`에는 `generation.stage`, `generation.log_type`, `ai.reason`, 확인 가능한 `ai.http_status`·안전한 예외 종류를 담는다. 예: `AI_UNAVAILABLE` 응답 안에 `ai.reason=AI_ACCESS_DENIED`, `ai.http_status=403`. 단계는 `initializing`, `preparing_input`, `generating`, `repairing_full_trial`을 구분하며 기존 schema/settings/rules 진단도 유지한다.

사건 분석의 저장 오류에는 허용된 코드와 검토된 문장만 남긴다. FE는 알려진 상세 필드와 요청/분석 ID만 복사하며 모델 응답·로그 원문·경로·키·임의 예외 메시지는 출력하지 않는다. AI 모듈이 없는 배포도 시작되도록 BE 제공자 계약에서 예외 형식을 정의한다. 알람 없는 모듈 생성(-572), 단계형 입력 축소(-566), 기본 오류 안내(-569/-570), 새 AI 결과 요약(-562)을 보존한다.

검증은 합성 표본·HTTP 모의 응답·로컬 브라우저를 사용한다. 실제 사내 LLM 장애 원인이나 설치본 동작을 확인한 것으로 해석하지 않는다. `backend`의 `test_ai_failure_details.py`, `test_profile_model_provider.py`, `test_profile_proposals.py`, `test_profile_staged.py`, `test_toby_api.py`, `test_toby_desktop_provider.py`, `test_profile_provider_bundle.py`, `test_optional_ai_startup.py`, `test_ai_providers.py`를 실행한다. 오래 걸리는 회귀도 포함하려면 `-m 'slow or not slow'`를 붙인다.

FE 모델 테스트 502개 및 API 계약 50개·타입 검사·Electron 빌드 통과. `node tests/ai-error-details-smoke.cjs`에서 실제 React 오류 카드 3종, 상세 펼치기·안전한 복사, 900/420px·밝은/어두운 테마를 확인했다. 화면은 `frontend/test-results/AI_ERROR_DETAILS_*.png`에 저장한다.

BE는 위 목록 203개 중 202개가 통과했다. `test_unknown_group_or_attempted_locked_rule_change_is_not_saved`는 모의 호출 횟수를 12회 이하로 고정한 기존 slow 테스트이며, 같은 dev BE에서도 15회로 실패함을 재현했다(변경본 동시 실행에서는 21회). 무효 후보 미저장은 통과하며 이번 변경은 생성 재시도 횟수를 바꾸지 않는다. 기존 기대값·병렬 호출 취소 시점을 따로 검토할 사항으로 남긴다.

CI 후속: 독립 Toby 번들에는 API 패키지가 없으므로 공통 `TobyFailure`는 BE 예외를 상속하지 않는다. 프로파일 제공자 경계에서 `ProposalProviderFailure`로 변환해 진단을 전달한다. 이 경계로 독립 AI 번들과 AI 없는 BE 기동을 모두 보존하며, `python -m unittest discover -s scripts -p test_windows_backend.py`로 번들 배치도 검사한다.
