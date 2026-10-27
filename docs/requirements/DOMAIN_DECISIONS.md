# 실행 상태·탐지 수치·책임 기준 검토표

> S15P31B107-22 · 2026-10-27 · 기준 dev 4becc85 · **팀 검토 전**

이 문서는 BE 2·AI·FE 2가 같은 입력을 보고 같은 결과를 논의하기 위한 자료다. 기존 API/DDL 계약은 출처를 표시하고, 아직 합의하지 않은 업무 규칙은 `review_required`로 구분한다. 테스트 통과나 MR 병합은 팀의 업무 규칙 승인과 다르다. 검토자 확인은 아직 받지 않았다.

[요구사항 MD](REQUIREMENTS_SPEC.md)와 같은 폴더의 Word는 함께 갱신한다. 기계 검증용 입력·예상 출력은 [DOMAIN_REVIEW_CASES.json](DOMAIN_REVIEW_CASES.json), 검토용 계산은 [domain_review_reference.py](../../scripts/domain_review_reference.py)에 있다. 이 계산은 제품 실행기에 연결하지 않는다. 기존 HTTP enum·DATA DTO·DB 스키마는 변경하지 않는다.

## 1. 원본 필수 기능과 FR 대응

원본 [기업 명세](../PROJECT_SPECIFICATION.pdf)의 필수 1은 다중 파일 통합(FR-07/08), 필수 2는 정규화와 프로파일(FR-04/05/06), 필수 3은 Run–End/중단과 LLM 자연어 요약(FR-09/11/12)에 대응한다. LLM 요약도 필수 3에 포함된다.

P0/P1은 구현 순서다. P0가 이미 구현됐다는 뜻은 아니다. 각 행의 보류 이유는 우선순위와 별개로 남긴다.

| FR | 범위 | 담당 | 적용 기준·연동 | 남은 조건·보류 이유 |
| --- | --- | --- | --- | --- |
| FR-01 | P0 | BE 1·FE 1 | 설정·PM 경로·권한 | 실제 Electron 폴더 선택/연결 |
| FR-02 | P0 | BE 1·BE 2·FE 1 | 시작 날짜로 공정 선택, 자정 종료 포함 | D02/D03의 범위·연결 확인 |
| FR-03 | P0 | DATA·BE 1·FE 1 | Alarm 별칭·선택 루트·coverage | 미관측을 알람 0건으로 바꾸지 않음 |
| FR-04 | P0 | DATA·BE 1·FE 1 | DATA 검증·승인 동결 | 실제 FE 연동 |
| FR-05 | P0 | AI·DATA·BE 1·FE 1 | 사용자 요청→후보→검증→승인 | 실제 AI 제공자 미제공(-70) |
| FR-06 | P0 | DATA·BE 1 | DATA 원형·실패 통계 보존 | 실제 통합 실행기(-84) |
| FR-07 | P0 | BE 2·BE 1 | D01 시간 비교·원문 순서 분리 | BE 2의 페어링 순서 검토 |
| FR-08 | P0 | BE 1·FE 2 | 범위/필터/키셋/원문·CSV 계약 | 실행 복원 뒤 조회 API 연결 |
| FR-09 | P0 | BE 2 | D02 경계·중복·누락·시간 역전 | 누락 10분 적용 조건 등 미합의 |
| FR-10 | P0 | BE 2·FE 2 | D03 PROC/POST, D04 요약/표시 | 그룹·표시 우선순위 미합의 |
| FR-11 | P0 | BE 2·AI·FE 2 | D05 후보/수치와 AI 최종 4분류 분리 | 사건 묶음·반복 근거 규칙 검토 |
| FR-12 | P0 | AI·BE 1·FE 2 | 요청형 AI, 입력+출력 예약≤30,000토큰 | 실제 tokenizer/provider·근거 평가 |
| FR-13 | P1 | BE 1·FE 2 | 사용자 판단 append, AI 결과와 분리 | P0 조회/AI 뒤(-90) |
| FR-14 | P0 | BE 2·BE 1·FE 1 | D06 항목 대응·단위·정상 기준 버전 | 최소 표본·이상치 제외 정책 미합의 |
| FR-15 | P0 | BE 2·FE 2 | D06 설정 임계치, 초과는 strict > | 표본/항목 대응 확정 뒤(-80) |
| FR-16 | P1 | BE 2·FE 2 | σ 비교, 표준편차 0은 null | P0 정상 기준 뒤(-82) |
| FR-17 | P1 | BE 2·FE 2 | 2~6 공정군·동일 레시피/공정 유형/프로파일 | P0 실행·통계 뒤(-83) |
| FR-18 | 범위 밖 | FE·BE | 패치 전후 비교 미제공 | 원본 추가 기능, 이번 출시 제외 |
| FR-19 | P0 | BE 1·FE 1 | -71 작업 상태/취소/복구 병합 | 실제 분석 실행기(-84)는 별도 |
| FR-20 | P0 | BE 1·FE 1 | 이력·참조 보존·삭제 | 실제 Repository/보존(-86) |
| FR-21 | P0 | BE 1·FE 1 | 기존 설정 API·분석별 스냅샷 | 새 고급 정책은 합의 후, 소급 변경 금지 |
| FR-22 | P0 | FE 1 | 첫 사용 빈 상태·단계 안내 | 실제 초기 상태 연결, 새 BE API 불필요 |

실시간 감시·공정 제어는 제외한다. 로그에 없는 HW 원인을 확정하지 않는다. 원래 명세의 추가 기능인 동적 에러 분류 사전도 후순위이며, 현재 AI 4분류와 혼동하지 않는다.

## 2. 서로 다른 상태 축

| 축 | 의미·출처 | 섞지 않을 것 |
| --- | --- | --- |
| pairing_status | 실제 DDL/API: paired / missing_end / duplicate_run / orphan_end / range_cut / boundary_only | ABORTED를 pairing_status로 저장하지 않음 |
| End 상태 | 실제 End 로그의 SUCCESS/ABORTED 등 원문 상태, End 미관측이면 null | missing_end나 AI 해석으로 End를 만들어 내지 않음 |
| 웨이퍼 표시 | 중단/주의/특이사항 없음/판단 불가: D04의 **검토안** | API/SQL enum으로 추가하지 않음 |
| 코드 후보·metrics | BE 2가 계산한 candidate_type·규칙 버전·관측 근거 | 핵심 오류 등 최종 AI 분류를 코드로 확정하지 않음 |
| AI 최종 분류 | 검증된 completed selection/selection_and_explanation 결과의 core_error/anomaly/related_alarm/reference_alarm | 요청 전·실패·explanation-only면 null |
| 사용자 판단 | 확인함/관련 없음/메모·분류 수정 이력 | 원문·후보·기존 AI 결과를 덮어쓰지 않음 |

예: 실제 Run과 ABORTED End가 있으면 `paired`와 `ABORTED`를 함께 보존한다. AI 전에는 classification=null이다. 사용자가 ‘관련 없음’을 남겨도 관측된 ABORTED나 원래 AI 응답이 사라지지 않는다. API 출처는 [API_SPEC §5~7](../api/API_SPEC.md), 저장 출처는 [TABLE_DEFINITIONS](../architecture/TABLE_DEFINITIONS.md)다.

## 3. D01 시각 비교와 파일 순서

**기존 조회 계약:** 원문 `ts`는 보존하고 비교할 때만 소수 초를 6자리로 해석한다. `.5`와 `.500000`은 동등하다. 타임라인 정렬은 `(time_key, file_id, byte_offset, event_id)`, 기간은 `[start,end)`다. 날짜/시각을 정수 마이크로초로 비교하고 임의 시간대를 붙이지 않는다. [QUERY_RULES](../architecture/QUERY_RULES.md)를 따른다.

**검토안 D01:** 파일 내 구조 복원은 물리 위치 `(file_id,byte_offset,event_id)`를 별도로 보존하고, 시각 역전을 경고한다. 파일을 시간순으로 다시 써서 역전 사실을 지우지 않는다. 여러 파일의 시간순 조회가 같은 파일의 Run/End 구조를 뒤집어서는 안 된다. 교차 파일 경계의 귀속·동일 실행 증명 규칙은 BE 2가 확인해야 한다. 원문 위치 기반 복원과 통합 시계열 조회는 별도 뷰다.

예제 `time-reversal`: 원문 Run(10:00:02)→End(10:00:01)은 파일순에서 Run→End, 조회에서는 End→Run이다. 음수 수행 시간을 0으로 만들지 않고 null/negative_duration을 남긴다. `fraction-tie`는 표시 원문이 달라도 비교 동률을 위치 키로 안정적으로 푼다.

## 4. D02 실행 경계·누락 검토안

process→step→function→subfunction은 실제 경계·소유 모듈·작업의 근거로만 연결한다. 이름만 같다고 다른 실행/작업에 붙이지 않는다. 반복되는 같은 항목은 `occurrence`(1부터)를 구분한다. 다음은 **review_required**이며 -19/-72에서 팀 확인 후 구현한다.

| 입력 | 검토용 예상 결과 | 확인할 정책 |
| --- | --- | --- |
| Run→SUCCESS/ABORTED End | paired, 실제 End 상태 보존 | 원문에서 확인한 동일 대상·실행 범위만 연결 |
| Run A→Run A→End A | 앞 실행 duplicate_run, 뒤 실행 paired | 최근 열린 같은 키를 닫는 안. 앞 Run 보존, 조용히 삭제하지 않음 |
| End A만 있음 | orphan_end, 시작/수행 시간 null | 가상 Run 생성 금지 |
| 공정 종료 경계만 있고 실제 하위 End 없음 | pairing_status=boundary_only, 실제 End는 null, 경계 근거로 파생 종료 | duration은 경계 시각이 유효할 때만, 성공 End로 대체 금지 |
| Run 뒤 관측 10분 미만 | 미판정(null, 검토용), duration null | timeout 판정 전, 0으로 채우지 않음 |
| 연속 관측이 충분하고 설정 10분 도달, End 없음 | missing_end 후보 | ≥10분을 제안. 정확히 10분 포함 여부는 미합의 |
| 10분이 지나도 선택 범위/필수 파일이 잘림 | range_cut, missing_end 확정 금지 | 관측 완전성이 시간 문턱보다 우선 |
| End 시각이 Run보다 빠름 | 음수 duration=null + negative_duration | 원문·pairing 근거는 유지, 원인 추정 금지 |

미판정 null은 검토용 중간 상태이며 NOT NULL인 execution.pairing_status에 저장하지 않는다. 저장 전 최종 경계 판정 정책도 검토 대상이다.

10분은 설정 스냅샷의 기본 예시다. 모든 함수에 같은 10분을 강제하지 않는다. 적용 계층(process/step/function)·로그 종료를 관측 완료로 인정할 조건은 BE 2·DATA 확인이 필요하다. 파일 마지막 시각 하나만으로 정상 종료를 증명하지 않는다.

## 5. D03 자정·PROC/POST·속성

**기존 계약:** 선택 날짜에 시작한 공정은 다음 날 끝나도 대상이다. 레시피·LOT·웨이퍼·슬롯은 실제 이벤트 참조에서 구한다. 없으면 missing, 상충하면 conflict다. POST에 wafer가 없다고 직전 PROC의 값을 무조건 복사하지 않는다.

**검토안 D03:** 같은 작업/PM·확인된 웨이퍼 연결 근거가 있는 PROC/POST만 한 `wafer_run_id`로 묶는다. 자정에서 그룹을 강제로 나누지 않는다. 확인된 관계가 없으면 미연결 실행으로 따로 표시하고 ‘처리한 웨이퍼 수’에 임의 가산하지 않는다. 동일 슬롯 재사용·여러 PROC 뒤 POST의 연결 기준은 미합의다. JSON의 `midnight-group`/`metadata-conflict`가 이 차이를 보여 준다.

## 6. D04 요약 타일 5개와 표시 상태

SC-05 상단의 **전체 처리 웨이퍼 / 중단 / 주의 / 특이사항 없음 / 판단 불가**다. 첫 타일이 전체이고 나머지 네 타일은 배타적인 웨이퍼 집계다. 공정 개수·사건 개수·AI 핵심 오류 개수와 다른 값이다.

**검토안:** 확인된 wafer_run_id 하나를 한 번 센다. 여러 사건·PROC/POST가 같은 웨이퍼에 있어도 전체는 1이다. 표시 우선순위는 **관측된 중단 → 판단 불가 → 주의 → 특이사항 없음**을 제안한다. 중단 증거는 유지하고, 중단이 없으면 관측 공백을 주의보다 먼저 보여 잘못 안심시키지 않기 위한 안이다. raw pairing 상태나 AI 분류를 곧바로 화면 상태에 넣지 않는다. 빈 그룹·불완전 관측·이상 End 상태는 판단 불가로 남긴다.

| 같은 웨이퍼의 PROC / POST | 검토안 표시 | 전체 / 중단 / 주의 / 없음 / 판단 불가 |
| --- | --- | --- |
| ABORTED / End 미관측 | 중단 (관측 공백 경고도 유지) | 1 / 1 / 0 / 0 / 0 |
| SUCCESS + 후보 / range_cut | 판단 불가 (후보도 보존) | 1 / 0 / 0 / 0 / 1 |
| SUCCESS + 후보 2건 / SUCCESS | 주의 | 1 / 0 / 1 / 0 / 0 |
| SUCCESS / SUCCESS, 후보 없음·완전 관측 | 특이사항 없음 | 1 / 0 / 0 / 1 / 0 |

SC-05의 기존 **목록 확인 순서**(중단→주의→판단 불가→특이사항 없음)와 **한 웨이퍼의 상태 선택 우선순위**는 별개다. 본 안으로 목록 정렬까지 바꾸지 않는다. 분석 중 집계는 잠정치로 표시한다. AI 전 ‘핵심 오류’ 수는 미판정(null)이며 코드 후보 수를 대신 넣지 않는다. 이 타일 계산은 아직 제품 API에 등록하지 않는다.

## 7. D05 후보→수치→요청형 AI→사용자 판단

BE 2는 후보와 수치를 계산하고, AI는 사용자가 요청한 사건에 대해 최종 4분류와 설명을 제공한다. 입력 근거+예약 출력 합계는 30,000토큰 이하다. 실제 usage 미제공은 null이며 추정량을 실제 사용량으로 표시하지 않는다. AI queued/running/completed/failed/cancelled와 분석 작업 상태는 별도다. 근거 검증 실패·다른 사건 인용은 완료 분류로 노출하지 않는다.

metrics **제안 키**: `rules_version`, `evidence_refs`, `metric_key`, `occurrence`, `value`, `unit`, `null_reason`. `value=null`이면 이유를 필수로 하고 관측된 0은 이유 없이 0으로 보존한다. `occurrence`는 같은 항목의 실행별 반복 회차다. 상세 지표·키는 BE 2·AI 검토 후 고정한다. 기존 DB metrics_json이나 DATA DTO에 이 객체를 자동 저장하는 변경은 없다.

수치는 해당 사건·실행의 실제 근거 ID로 연결한다. 정상 기준 지표는 실제 학습 sample_refs와 버전을 추가한다. 없는 로그를 생성하거나 근거 대신 HW 원인명을 확정하지 않는다.

## 8. D06 정상 기준·5% 경계·단위

**기존 API 계약:** 같은 레시피/공정 유형/프로파일의 동일 항목·occurrence끼리 비교한다. 서로 다른 단위는 자동 변환하지 않고 null/unit_mismatch, 결측은 null/missing_value, 기준값 0으로 나누는 편차는 null/zero_reference다. 수행 시간 비교 예시는 ms, 상대 편차는 %다.

범위 모드: min/max, 평균±3σ(모집단 표준편차), ±percent는 평균 절댓값 기준, manual은 lower<upper다. σ=0이면 z-score는 null이다. 불완전 실행·ABORTED·속성 충돌의 학습 포함 여부, 최소 유효 표본 수·이상치 제외 정책은 미합의다. 임의 기본값으로 학습을 확정하지 않는다.

P0 수행 편차 후보는 설정된 deviation_percent를 **초과(>)**할 때다. 기준 100ms, 문턱 5%: 104.999ms는 false, 105ms도 false, 105.001ms는 true다. 감소 방향도 절댓값으로 비교한다. decimal로 경계를 계산해 float 반올림으로 결과를 뒤집지 않는다.

P1 **모듈 비교 색**은 별도 계약이다. |편차|<5% 무색, 5%≤|편차|<10% 주황, 10% 이상 빨강이므로 정확히 5%는 주황이면서 P0 ‘5% 초과’ 후보는 아니다. 그룹은 2~6개, Step 평균·중앙값/첫 공정 기준, 동률은 항목 키·occurrence로 정렬해 상위 4개를 제시한다. 숫자 경계 검사는 엔진/표본 품질 검증을 대신하지 않는다.

## 9. 미합의·검토자 기록

| ID | 확인할 항목 | 확인이 필요한 담당 | 상태·승인 근거 |
| --- | --- | --- | --- |
| D01 | 시간 역전 시 구조 복원 순서·교차 파일 연결 | BE 2·DATA | review_required, 확인 없음 |
| D02 | 중복 Run 귀속·경계 종료·10분 포함 여부/적용 계층 | BE 2 | review_required, 확인 없음 |
| D03 | PROC/POST 그룹 증명·슬롯 재사용 | BE 2·DATA·FE 2 | review_required, 확인 없음 |
| D04 | 웨이퍼 표시 우선순위·배타 집계·AI 전 수치 | BE 2·FE 2 | review_required, 확인 없음 |
| D05 | 후보 묶음·metrics 필수 키/단위·최종 AI 연동 | BE 2·AI·FE 2 | review_required, 확인 없음 |
| D06 | 학습 포함/최소 표본/이상치 정책·반복 대응 | BE 2·BE 1 | review_required, 확인 없음 |

검토자는 ID별로 승인/수정/보류와 근거를 Jira -22에 남기고 이 표·JSON의 상태를 함께 갱신한다. 현재 `reviewed_by=[]`이며 팀 승인으로 해석하면 안 된다. MR 병합 뒤에도 미합의 항목이 남으면 -22를 완료로 닫거나 관련 BE 2 차단을 해제하지 않는다. 그동안 선행이 갖춰진 BE 1 -76(원문 근거) 또는 -87(bridge)을 진행할 수 있다.

운영 주의: 현재 [J-06 자동화](../JIRA_AUTOMATION.md#j-06-완료-절차)는 MR 병합과 준비 필드를 확인하지만 업무 규칙의 승인 여부는 검사하지 않는다. 따라서 검토 자료 MR을 먼저 병합하면 Jira가 자동 완료로 바뀔 수 있다. 미합의가 남았다면 병합 후 상태를 다시 확인해 진행 중으로 되돌리고 차단 관계를 유지한다. 이번 작업은 자동화 설정을 변경하지 않는다.

## 10. 재현 명령

```powershell
python scripts/domain_review_reference.py
python -m unittest discover -s scripts -p test_domain_review.py
python scripts/check_api_contract.py
python -m unittest discover -s scripts -p test_api_contract.py
python scripts/api_query_reference.py
```

첫 명령은 합성 입력의 검토용 결과·문서 대응을 검사한다. 실제 BE 2 엔진·AI 호출·화면 완성도는 검증하지 않는다. Word/MD의 모든 표·제목·문단 대응도 검사하며, Word 렌더링은 별도로 눈으로 확인한다.

2026-10-27 로컬 검증: 합성 정답 50개, 회귀 테스트 9개, Word/MD 본문 88블록(표 30개 포함) 대응을 통과했다. 잘못된 승인 표시·중복 웨이퍼·5% 경계 정답 변조·Word만 수정한 불일치를 거부하는 검사도 포함한다. 기존 API 검사는 40개 동작·DATA 7개 모델/중첩 타입·SQL enum, 예시 64 positive/50 negative/2 inline과 회귀 13개, 제한 조회 참고 검사를 통과했다.

Word는 기존 A4·표/문단 스타일을 보존하고 목차·페이지 번호를 갱신했다. 기본 render_docx.py는 이 Windows PC에 LibreOffice가 없어 실행할 수 없었다. 설치된 Microsoft Word의 격리된 비표시 인스턴스로 PDF를 내보내고 pypdfium2로 21페이지를 이미지화해 전 페이지의 누락·잘림·표 제목·빈 페이지를 확인했다. PDF/PNG 중간 산출물은 커밋 대상이 아니다. 로컬 회귀 첫 실행의 임시 폴더 권한 오류는 정상 임시 폴더를 사용하는 재실행으로 확인했으며 테스트를 제외하지 않았다. 원격 backend/frontend/API CI 결과는 MR에 별도로 기록한다.
