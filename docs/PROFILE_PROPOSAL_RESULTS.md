# 프로파일 제안 실제 모델 연결 결과

2026-11-04 KST · S15P31B107-202 · Windows/Python 3.11 · GMS `gpt-4o`

## 구현 범위

`POST /api/profiles/proposals` → 기존 DATA 표본 선택 → 실제 모델로 종류별 프로파일 생성 → DATA 스키마/파일 분류/앞200행 검증 → 새 draft 저장 → 상세 재조회까지 연결했다. 사용자의 별도 검증/승인 API를 유지한다. 이 기능은 Toby 사건 원인 탐색과 독립적이다. 공개 요청/응답 DTO나 프론트 코드는 변경하지 않았다.

표준 BE 기동의 기존 접속 설정을 사용한다. `ai.toby.provider.create_providers`가 `analysis_provider`와 `proposal_provider`를 반환한다. 시작하거나 일반 로그를 파싱할 때 모델을 호출하지 않는다. 제안 요청 하나에서 sequence/submodule/alarm을 순차 호출한다. 각 호출은 입력+예약출력8,000≤30,000, 전체 요청은120초 한도다. 자동 재시도·LLM 재수정·미리 만든 정규식 대체는 없다.

## 실제 실험 조건

- API 실험은 BE를 `python -m api`로 새로 기동하고, 설정 등록→제안→상세 재조회→별도 검증을 실제 HTTP로 수행했다. 프로파일/결과 DB 행을 주입하지 않았다. 키는 기존 로컬 파일에서 읽어 비공개 stdin으로 전달했다.
- 복합 더미: 저장소의 멘토 더미 `dummy_logs/dummy_logs_success/20261006`에서 Sequence80행, FUNC_FNC_PROC80행, Submodule13 50행을 발췌하고 SCAMS 형식의 합성 알람9행을 추가했다. 총4파일219행. 실제 설비 로그가 아니다.
- 단순 합성: `make_profile_proposal_smoke_logs.py`로 함수 Run/End, 두 수치 파라미터, 알람 ACT/CLR을 각10행씩 생성했다. 총3파일30행. 연결용 소규모 입력이며 실설비 대표성이 없다.
- 모델에는 샘플과 실제 DATA 스키마/필수 필드 설명만 전달했다. 정답 정규식·기존 수동 프로파일을 전달하지 않았다. temperature=0, max_tokens=8000이다.
- 아래 통과 행 수는 DATA의 필수 필드·형식·템플릿 검사다. 이벤트 분류 의미, 전체 식별자 추출, 레시피 의미까지 정답과 비교한 정확도가 아니다. 검증은 파일당 최대200행이고, 이번 입력은 전부 그 이하이다.

## 모든 API 실행 결과

| 로컬 결과 폴더 | 조건 | 실제 모델 요청 | HTTP / 초안 저장 | Sequence | Submodule | Alarm | 제안 소요 |
| --- | --- | ---: | --- | ---: | ---: | ---: | ---: |
| profile_proposal_live_v1 | 복합, 초기 지시 | 2 | 422 / 0 | — | — | — | 16.547초 |
| profile_proposal_live_v2 | 복합, 허용 키 명시 | 3 | 201 / 1 | 60/80 | 38/130 | 9/9 | 18.406초 |
| profile_proposal_live_v3 | 복합, 상세 지시 확대 | 2 | 422 / 0 | — | — | — | 12.953초 |
| profile_proposal_live_v4 | 복합, 모양별 표본 재배열 | 1 | 422 / 0 | — | — | — | 6.500초 |
| profile_proposal_live_v4_retry | v4 동일 조건 재실행 | 3 | 201 / 1 | 48/80 | 14/130 | 9/9 | 19.484초 |
| profile_proposal_live_v5 | 복합, 짧은 지시+JSON Mode | 2 | 422 / 0 | — | — | — | 15.125초 |
| profile_proposal_live_v5_smoke | 단순 합성, v5 | 3 | 422 / 0 | — | — | — | 11.657초 |
| profile_proposal_live_v2_smoke | 단순 합성, 기본 v2 재확인 | 3 | 422 / 0 | — | — | — | 12.375초 |

API8실행/실제 모델19요청이며 저장2회·거부6회다. 별도로 Submodule 응답 구조를 진단하기 위해 실제 모델2요청을 수행했다(v1 실패, v3 구조 검사 통과). 합계21요청을 수행했으며 실패 요청까지 포함한 전체 토큰 합은 수집하지 않았으므로 비용을 산출하지 않는다. 서로 다른 개발 중 조건을 섞은 결과로 일반 성공률을 주장하지 않는다. 실패를 성공한 재시도로 덮어쓰지 않았다.

모든 실패 실행은 SQLite의 parsing_profile/analysis_job/ai_analysis가0행이었다. 저장된 두 실행도 parsing_profile만1행이고 분석 작업/원인 분석 행은0행이다. 성공 직후 상태는draft였고, 별도 validate 요청 후validated가 됐다. approve는 호출하지 않았다.

### 기본 v2의 사용량

| 종류 | 모델 보고 입력 | 모델 보고 출력 | 사전 입력 계산(여유128 포함) | 입력 계산+예약출력 |
| --- | ---: | ---: | ---: | ---: |
| Sequence | 6,937 | 662 | 7,065 | 15,065 |
| Submodule | 11,469 | 912 | 11,597 | 19,597 |
| Alarm | 2,692 | 510 | 2,820 | 10,820 |

모델 보고 입력 합21,098/출력 합2,084. 요청별 최대 예산19,597로30,000보다 작았다. 사전 계산과 실제 usage는 별도 필드이며 DATA의 바이트 기반 샘플 추정치를 모델 사용량으로 사용하지 않았다.

## 판단과 남은 문제

**모델 연결과 검증·저장은 구현됐지만, 자동 프로파일 생성 품질은 충분하지 않다.** v2의 복합 더미 검사 통과는107/219행(48.9%)이며 단순 합성에서도 표본 검증 거부가 관측됐다.

- v1 진단에서는 허용되지 않은 `MessageRule.param_unit` 속성이 나왔다. v2에서 단위 캡처 그룹과 객체 속성의 차이를 명시했다.
- 복합 더미에서는 공정/Step 규칙의 필수 submodule 그룹·process_type_map 누락, 요청 인자가 있는 함수 시작 누락, 메시지 순서/공백과 정규식 불일치, 일반 메시지 누락이 보였다. 일부 식별자를 접두사 없이 숫자만 캡처한 문제는 통과 수치만으로 걸러지지 않는다.
- 긴 지시(v3), 표본 재배열(v4), JSON Mode(v5)는 이번 입력에서 품질 개선을 입증하지 못했다. 기본 구현은 실제 복합 입력 저장을 확인한 **profile-proposal-v2**를 유지한다. JSON Mode/Tool Calling을 필수로 요구하지 않는다. 단일 실행의 성적을 근거로 v2의 통계적 우월성을 주장하지 않는다.
- 기존 BE는 모든 종류가 최소 일부 행을 읽으면 검토용 draft 저장을 허용한다. `201`, `can_proceed`, `validated`는 전체 파싱 성공을 뜻하지 않는다. 종류 하나라도none이면422이며, 부분 성공의 비율은 generation/별도 검증 보고서에서 확인해야 한다.
- 다음 품질 작업은 실패한 원문의 규칙/필수 그룹 검증 피드백을 활용한 제한된 재생성 방식을 검토하는 것이다. 이 단계는 현재 구현하지 않았으며, 도입 시 호출별 예산·전체 사용량·시간 제한·실패 기록 계약부터 정해야 한다.
- 사내 vLLM/model/tokenizer, 설치본/Python3.14, 실제 설비 로그, 새로운 형식의 마스킹과 의미 정확도는 검증하지 않았다. Toby의 과거 원인 분석28/30 성능과 별개의 기능/지표다.

## 자동 검사

- `test_profile_model_provider.py`, `test_profile_proposals.py`, `test_toby_desktop_provider.py`: 보완 후84 passed(52.29초). 최종 v2 복원 후 provider28개 재검증(5.38초).
- `test_ai_providers.py`:19 passed(47.66초).
- `scripts/test_windows_backend.py`:10 passed. 런타임/개발/Windows lock 정합성과 새 AI 모듈 번들 목록 포함을 확인했다. 설치파일 실행 검증은 아니다.
- `scripts/check_api_contract.py`:46개 공개 operation 및 DATA/예시 계약 통과.
- 구조/잘린 출력/HTTP 실패/시간 초과/취소/토큰 초과/저장 방지/키 비노출은 테스트용 HTTP 응답으로 검증했다. 이 테스트 수치를 실제 모델 생성 정확도로 해석하지 않는다.

## 재실행

로그와 결과는 Git 밖의 오늘 날짜 폴더에 둔다. 기존 결과 폴더는 덮어쓰지 않는다.

```powershell
python scripts/make_profile_proposal_smoke_logs.py ..\AI관련파일\2026-11-04\profile_check_inputs_new
python scripts/check_profile_proposals_live.py --logs ..\AI관련파일\2026-11-04\profile_check_inputs_new --date 20261006 --file sequence:20261006/sequence.log --file submodule:20261006/submodule.log --file alarm:20261006/alarm.log --output ..\AI관련파일\2026-11-04\profile_check_run_new --key-file <로컬-키-파일> --live
```

기본은 GMS/GPT-4o이며 `--base-url`, `--model`로 접속값을 지정한다. 운영 factory의 지원 tokenizer 범위를 따라야 한다. 키 파일 내용은 셸 인자/출력/보고서에 넣지 않는다.

`request.json`, `response.json`, `summary.json`, `backend.stderr.txt`를 저장한다. 저장 성공 시 `profile.json`, `validation.json`도 남긴다. summary에는 HTTP 결과와 저장 행 수, 파싱 통과 수치를 별도로 기록한다. 종료코드0은 이번 표본 전체 통과,1은 제안/검증 실패,2는 흐름 완료 후 부분 파싱이다. 이번 단순 합성 입력도 모델이 실패했으므로 명령 실행만으로 성공을 보장하지 않는다.

원시 실험 자료는 로컬 `AI관련파일/2026-11-04/profile_proposal_*`에 보관했고 Git에는 코드와 이 요약만 추가한다.
