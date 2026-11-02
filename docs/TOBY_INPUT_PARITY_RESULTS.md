# Toby 입력 동등성 및 API 재호출 기록

2026-11-02, S15P31B107-203. 사용자의 요청은 BE 연동에서도 기존 독립 Toby와 같은 입력 구성 로직을 사용하도록 하는 것이다.

## 변경

- `native_bridge`가 작업 전체의 저장 message·PM·시각·원문 위치를 파일/행 순으로 정렬한다. BE가 만든 트리를 복사하지 않고 독립 Toby와 공통 `insert_event→reconstruct→detect`를 호출한다.
- 정상 기준은 BE included 표본만 native Process에 매핑한 뒤 공통 `normal_baseline.from_databases`로 집계한다. 정상 표본을 임의로 늘리지 않는다.
- 사건은 BE 지정 근거와 같은 원문 또는 동일한 중복 기록의 native 규칙 사건에 연결한다. 추정 정답이나 평가 라벨을 입력하지 않는다. BE와 native 실행을 유일하게 연결할 수 없으면 임의 ID를 만들지 않는다.
- 공개 출처는 BE 문자열 ID·슬래시 경로·원래 시각 표기로 반환한다. 내부 프롬프트의 숫자 ID·실행 구조는 native 형식이다. 프롬프트·탐색/판정 전략은 변경하지 않았다.
- 기존 트리 변환 코드는 `_legacy_build_*`라는 이름의 과거 회귀 helper로 보존하며 실제 어댑터와 공개 build 함수는 native 경로만 사용한다.

## 입력 대조

기존 독립 평가의 target.sqlite와 모든 events/executions/readings 행을 대조했다. 정상 기준이 있는 RB0는 독립 DB에서도 같은 included 5표본을 사용했다. RB1/RB2는 양쪽 모두 정상 기준 미지정 조건이다. 초기 system/user 프롬프트와 조회 결과도 비교했다.

| 사례 | 이벤트 | 실행 | 수치 | 비교한 도구 요청 | 결과 |
|---|---:|---:|---:|---:|---|
| RB0_001 | 66,567 | 6,495 | 11,388 | 13 | 전체 행·정상 통계·초기 입력·도구 반환 일치 |
| RB1_001 | 65,909 | 6,351 | 11,276 | 97 | 전체 행·초기 입력·도구 반환 일치 |
| RB2_002, 과거 평가와 같은 21시 공정 | 70,935 | 6,863 | 12,137 | 78 | 전체 행·초기 입력·도구 반환 일치 |

정상96개를 썼던 과거 평가와 이번5표본의 프롬프트 전체가 같다는 뜻은 아니다. 정상 선택이 같을 때 입력이 같다는 검증이다. 공통화한 정상 집계 함수를 과거 RB0 전체96표본에도 적용해 기존 저장 metrics/templates/표본 수와 일치함을 별도로 확인했다.

진단 실행 예시:

```powershell
python scripts/check_toby_input_parity.py --result-directory C:\SHERLOG\results --reference-db C:\analysis\standalone\target.sqlite --reference-analysis C:\analysis\standalone\analysis.json --job-id JOB_ID --incident-id INCIDENT_ID --baseline-id BASELINE_ID --output C:\analysis\parity.json
```

`reference-analysis`는 과거에 선택한 사건까지 같은지 검사하는 선택 옵션이다. 사건이 다르면 테이블이 같아도 동등성 통과로 보고하지 않는다. 이 진단은 모델 호출과 정답 라벨을 사용하지 않는다. baseline-id는 기준 미지정이면 생략한다. 현재 단일 reference DB 진단의 정상 표본은 같은 corpus여야 한다.

## 실제 API → GPT-4o → 저장·조회

GMS gpt-4o, 최대5탐색 라운드. 정답 파일은 모델 실행이 끝난 뒤 평가에만 사용했다. 아래 세 건은 과거 독립 평가와 같은 사건임을 대조했다.

| 사례 | 정상 기준 | 결과 | 역할별 위치 | 시간 | 원문 위치 검증 |
|---|---|---|---|---:|---|
| RB0_001 | 승인5표본 | completed | 핵심 GAS4행·첫 신호3행 적중 | 48.842초 | 5/5 |
| RB1_001 | 없음 | completed | VALUE_INTERLOCK1행 첫 신호 적중 | 26.080초 | 7/7 |
| RB2_002 | 없음 | completed | 첫 신호 null·Submodule10_21.log2행 마지막 관측 적중 | 35.020초 | 1/1 |

세 건 모두 저장/이력 조회, schema/citations/roles/sources 검증을 통과했다. numbers/claims는 not_checked이며 실제 인과관계 정답을 코드로 검증했다는 의미가 아니다. 사전 토큰 계산은 gpt-4o 인코딩+채팅 비용+128 여유분을 사용하는 실험용 계산기다. 요청별 입력+예약 출력 최대는 각각9,009/14,775/15,070으로30,000 이하였다. 시간에는 native 입력 구성과 정상 기준 집계가 포함되며 모델 호출 시간만의 비교가 아니다.

처음 추가 호출한 RB2는 테스트 스크립트가 가장 이른 미종료 사건(08시)을 골랐지만 과거 평가는21시 공정이었다. 그 결과는 저장하되 목표21시 공정의 정답 위치로 평가하지 않는다. 이후 과거와 같은 공정의 Run 위치를 사건 입력으로 지정해 위 평가를 수행했다. 실제 API는 호출자가 지정한 사건을 분석하며 정답 사건으로 자동 교체하지 않는다.

## 한계와 남은 연결

- 세 개 합성 사례의 결과이며 기존30건28/30 유지, 실제 설비 정확도, 신규 이상 발견률을 뜻하지 않는다.
- 기존 DATA/BE 함수를 실험 스크립트가 조합해 DB를 준비한 뒤 설명 API를 호출했다. -84 자동 로그 작업 실행기 완료 검증은 아니다.
- 원래 PM/message 보존과 밀리초 시각이 전제다. 누락·경로 충돌·사건/표본 매핑 불가·중복 및 작업/정상 corpus20만 이벤트 한도 초과는 실패한다. DATA의 모든 프로파일에 대한 보편적 입력 동등성은 검증하지 않았다.
- BE 승인 duration/허용범위와 Toby의 수치 min/max 비교는 별도 의미다. 이번 변경은 기존 Toby 입력을 보존하는 것이며 BE의 범위 정책으로 알고리즘을 교체한 것이 아니다.
- Toby20개·BE 분석/근거/연결 관련96개 테스트 통과 후 진단의 다른 사건 거부 검증을 추가해 연결/API10개를 재검증했다. 패키징 경계10개·API 계약 검사도 통과했다. 설치본 재생성·화면 조작 검증은 아니다.

로컬 원장: `AI관련파일/2026-11-02/native_input_*_parity.json`, `toby_native_http_rb*`, `native_pipeline_evaluation_final.json`. 실제 키·원문·프롬프트 원장은 Git에 포함하지 않는다.

## 추가5건 실제 호출 평가

같은 날 기존3건과 다른 사례5건을 추가했다. 과거 첫 신호 실패2건과 복수오류·복구 경고 포함 복합오류·미종료 사례를 목적 표집했다. 랜덤 표본은 아니다. 모두 정상 기준 등록 API에서 같은 Recipe/PROC의 SUCCESS5표본을 등록하고 적용했다. 사건 원문 경계는 과거 평가와 같게 지정했고 정답은 모델 응답 저장 후 채점에만 사용했다. Toby 입력/프롬프트/판정 전략은 수정하지 않았다.

| 사례 | 상황 | 최초 API 결과 | 최종 API 결과 | 역할별 위치 | 직접 핵심오류 후보 |
|---|---|---|---|---|---|
| synthetic/RS1_001 | 인터록, 과거 첫신호 오답 | completed | completed | Interlock1행 적중 | 직접 오류 정답 없음 |
| synthetic_state_seed43/S1_001 | 센서 직접 오류, 과거 첫신호 오답 | 계약 검증 실패 | 재호출 completed | Submodule10_08.log44행 적중 | 1/1 |
| synthetic_p2_multi_error_seed79/RM_001 | 가스·진공 독립 오류 | 계약 검증 실패 | 재호출 completed | PHY_GAS01_08.log3행 적중 | **1/2** |
| synthetic_two_stage_seed77/S5_001 | 복합 오류·복구된 경고 | completed | completed | Submodule10_08.log44행 적중 | 1/1 |
| synthetic/RS2_002 | End 미기록 | completed | completed | 첫 신호 null·Submodule5_21.log2행 마지막 관측 적중 | 직접 오류 정답 없음 |

첫 회차는 API완료3/5, 실제 모델 호출15회였다. 실패2건도 Toby 자체는 VALID_CITATIONS였으나 병렬 검토 후 findings에 추가되는 counter_event_ids/relation_reason을 BE 응답 모델이 허용하지 않았다. 두 필드의 명시적 DTO·BE 문자열 ID 매핑·반증 출처 검증·FE 표시를 추가했고721a3f5에 커밋했다. 일반 extra 필드를 무조건 허용하거나 해당 근거를 버리지 않았다.

실패2건만 같은 정상 기준 ID·사건으로 실제 모델을 재호출했다(총6회). 두 건의 최초 system/user 프롬프트가 첫 회차와 동일함을 비교했다. 최초 실패 결과는 보존했다. 최종 API완료5/5, 역할별 위치5/5, 원문 출처42/42가 원본 파일/행과 일치했다. 최종 결과의 요청별 입력+예약 출력 최대는16,716으로30,000 이하였다. 기준 등록·입력 재구성 등 준비를 포함한 최종 소요시간은 순서대로17.510/11.278/53.242/15.449/17.561초다. 재호출은 기존 기준을 재사용했으므로 최초 소요시간과 속도를 비교하지 않는다.

**복수오류 탐지의 한계는 남는다.** RM_001에서 진공 압력 초과 원문도 LLM 입력과 findings에 들어갔지만, 병렬 검토에서 가스와의 연결 근거가 부족하다고 분류돼 cause_candidates에서는 빠졌다. 총 후보 수2개 중 다른1개는 상위 기능 오류여서 두 독립 핵심오류를 모두 제시한 것으로 세지 않는다. S5의 알려진 복구 오류는 direct_log_link 후보로 잘못 올리지 않았지만 상위 중단/오류를 별도 후보로 올리는 현상은 남아 있다. 따라서 위치5/5를 모든 오류 후보나 원인 분석의100% 정확도로 해석하면 안 된다.

API/연결/분석/피드백 회귀109개·FE 후속11개·bridge16개·타입/생성 계약 검사 통과. 이번5건도 합성 사례이며 실제 설비 성능이나30건 전체 재평가가 아니다. 원본/코드/최초 실패/수정 후 응답은 로컬 `AI관련파일/2026-11-02/toby_native_extra5`와 `toby_native_extra5.py`, `retry_native_extra5_contract.py`에 보존했다. 최종 집계 파일은 `summary_after_contract_fix.json`이다.
