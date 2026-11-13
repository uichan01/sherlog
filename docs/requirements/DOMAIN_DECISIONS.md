# 실행 상태·탐지 수치·책임 기준 검토표

> S15P31B107-22 · 2026-10-27 · 기준 dev 202aef3 · **사용자 수락·위임에 따른 기준 확정 / MR 병합 대기**

D01은 사용자가 제안대로 진행하라고 수락했다. D02~D06은 사용자가 판단을 위임했으며, D05에는 제공된 P2 설계를 참고하도록 지시했다. 이에 따라 아래 기준을 결정했다. 강현지·금준영·정의찬·박규연 등 개별 담당자가 별도로 검토·승인했다고 기록하지 않는다. 사용자 지시와 담당자의 구현 책임을 구분한다.

[요구사항 MD](REQUIREMENTS_SPEC.md)와 Word를 함께 갱신한다. [DOMAIN_REVIEW_CASES.json](DOMAIN_REVIEW_CASES.json)은 합성 입력·정답과 결정 근거, [domain_review_reference.py](../../scripts/domain_review_reference.py)는 규칙 검증 참고 계산이다. 업무 기준 확정은 제품 실행기 구현과 다르다. production_enabled=false이며 실제 BE 2 계산·AI 연동은 해당 후속 이슈에서 구현한다.

## 1. 원본 필수 기능과 FR 대응

원본 [기업 명세](../PROJECT_SPECIFICATION.pdf)의 필수 1은 다중 파일 통합(FR-07/08), 필수 2는 정규화와 프로파일(FR-04/05/06), 필수 3은 Run–End/중단과 LLM 자연어 요약(FR-09/11/12)에 대응한다. LLM 요약도 필수 3에 포함된다.

P0/P1은 구현 순서다. P0가 이미 구현됐다는 뜻은 아니다. 각 행의 보류 이유는 우선순위와 별개로 남긴다.

| FR | 범위 | 담당 | 적용 기준·연동 | 남은 조건·보류 이유 |
| --- | --- | --- | --- | --- |
| FR-01 | P0 | BE 1·FE 1 | 설정·PM 경로·권한 | 실제 Electron 폴더 선택/연결 |
| FR-02 | P0 | BE 1·BE 2·FE 1 | 시작 날짜로 공정 선택, 자정 종료 포함 | D02/D03의 확정 기준으로 -19/-72 구현 |
| FR-03 | P0 | DATA·BE 1·FE 1 | Alarm 별칭·선택 루트·coverage | 미관측을 알람 0건으로 바꾸지 않음 |
| FR-04 | P0 | DATA·BE 1·FE 1 | DATA 검증·승인 동결 | 실제 FE 연동 |
| FR-05 | P0 | AI·DATA·BE 1·FE 1 | 사용자 요청→후보→검증→승인 | 실제 AI 제공자 미제공(-70) |
| FR-06 | P0 | DATA·BE 1 | DATA 원형·실패 통계 보존 | 실제 통합 실행기(-84) |
| FR-07 | P0 | BE 2·BE 1 | D01 시간 비교·원문 순서 분리 | D01 기준으로 -18 구현 |
| FR-08 | P0 | BE 1·FE 2 | 범위/필터/키셋/원문·CSV 계약 | 실행 복원 뒤 조회 API 연결 |
| FR-09 | P0 | BE 2 | D02 경계·중복·누락·시간 역전 | D02 기준으로 -19 구현 |
| FR-10 | P0 | BE 2·FE 2 | D03 PROC/POST, D04 요약/표시 | D03/D04 기준으로 -72/-73 구현 |
| FR-11 | P0 | BE 2·AI·FE 2 | D05 후보/수치와 AI 최종 4분류 분리 | D05/P2 기준으로 -77/-79/-85 구현 |
| FR-12 | P0 | AI·BE 1·FE 2 | 요청형 AI, 입력+출력 예약≤30,000토큰 | 실제 tokenizer/provider·근거 평가 |
| FR-13 | P1 | BE 1·FE 2 | 사용자 판단 append, AI 결과와 분리 | P0 조회/AI 뒤(-90) |
| FR-14 | P0 | BE 2·BE 1·FE 1 | D06 항목 대응·단위·정상 기준 버전 | D06 기준으로 -80 구현 |
| FR-15 | P0 | BE 2·FE 2 | D06 설정 임계치, 초과는 strict > | D06 표본/항목 대응 구현 뒤(-80) |
| FR-16 | P1 | BE 2·FE 2 | σ 비교, 표준편차 0은 null | P0 정상 기준 뒤(-82) |
| FR-17 | P1 | BE 2·FE 2 | 2~6 공정군·동일 레시피/공정 유형/프로파일 | P0 실행·통계 뒤(-83) |
| FR-18 | 범위 밖 | FE·BE | 패치 전후 비교 미제공 | 원본 추가 기능, 이번 출시 제외 |
| FR-19 | P0 | BE 1·FE 1 | -71 작업 상태/취소/복구 병합 | 실제 분석 실행기(-84)는 별도 |
| FR-20 | P0 | BE 1·FE 1 | 이력·참조 보존·삭제 | 실제 Repository/보존(-86) |
| FR-21 | P0 | BE 1·FE 1 | 기존 설정 API·분석별 스냅샷 | 새 고급 정책은 합의 후, 소급 변경 금지 |
| FR-22 | P0 | FE 1 | 첫 사용 빈 상태·단계 안내 | 실제 초기 상태 연결, 새 BE API 불필요 |

실시간 감시·공정 제어는 제외한다. 로그에 없는 HW 원인을 확정하지 않는다. 원래 명세의 추가 기능인 동적 에러 분류 사전도 후순위이며, 현재 AI 4분류와 혼동하지 않는다.

## 2. 서로 다른 상태 축

| 축 | 확정 기준 |
| --- | --- |
| pairing_status | 기존 DDL/API의 paired / missing_end / duplicate_run / orphan_end / range_cut / boundary_only 유지 |
| End 상태 | 실제 End 원문만 사용. 미관측이면 null. paired ABORTED도 가능 |
| 웨이퍼 표시 | D04의 중단/판단 불가/주의/특이사항 없음. 저장 pairing enum과 별개 |
| 코드 후보·metrics | BE 2가 계산한 후보·규칙 버전·관측 근거. 최종 AI 분류와 별개 |
| AI 최종 분류 | 검증된 completed selection/selection_and_explanation의 core_error/anomaly/related_alarm/reference_alarm. 요청 전·실패·explanation-only는 null |
| 사용자 판단 | 확인함/관련 없음/메모·분류 수정 append. 원문·후보·과거 AI 결과를 덮어쓰지 않음 |

관측된 ABORTED를 AI가 SUCCESS로 바꿀 수 없고, 사용자의 ‘관련 없음’도 원문 상태를 지우지 않는다. API/저장 위치는 기존 계약을 유지한다.

## 3. D01 시각 비교와 구조 복원

**사용자가 제안대로 진행하도록 수락했다.** 원문 ts·행·byte_offset은 보존한다. 비교할 때만 소수 초 6자리의 정수 마이크로초로 해석한다. .5/.500000은 동률이며 타임라인은 `(time_key,file_id,byte_offset,event_id)`, 기간은 `[start,end)`다. 파일 ID에 실제 시간/연속 순서의 의미를 부여하지 않는다.

같은 논리 로그 흐름의 구조 복원은 원문 기록 순서를 사용한다. Run(10:00:02)→End(10:00:01)이면 동일 실행 근거를 확인해 연결하되 negative_duration으로 시간은 null이다. 조회에서는 End→Run으로 보일 수 있고 시간 역전 경고·양쪽 원문을 유지한다. 임의 시간대·절댓값·0초 보정은 하지 않는다.

교차 파일 연결은 같은 job/PM/프로파일·로그 흐름·실행/부모/계층/대상이며, 승인 프로파일/수집 메타데이터가 파일의 연속성을 증명하고 후보가 하나일 때만 허용한다. 파일명 정렬·mtime·함수명·시간 근접만으로 연결하지 않는다. 연속성/귀속이 모호하면 각각의 경계 근거와 association_unresolved를 남긴다. 명시적 호출 ID 등 실제 근거가 있으면 이를 우선하고, 정상적인 병렬/중첩 호출을 같은 이름만으로 중복 취급하지 않는다.

## 4. D02 실행 경계와 End 미기록

process→step→function→subfunction은 실제 부모/경계 근거로 구성한다. End 미기록이라는 관측과 장비 중단·로그 끊김이라는 해석은 구분한다. 아래 우선순위로 최종 판정한다.

| 조건 | 최종 기준 |
| --- | --- |
| 실제 대응 End 있음 | paired. SUCCESS/ABORTED 등 실제 상태 보존. 14분 걸려도 End가 있으면 10분 누락 후보 아님 |
| 같은 job/논리 흐름/부모/계층/대상의 Run이 다시 나옴 | 명시적 호출 근거가 없으면 End를 아직 열린 같은 대상 Run 중 가장 최근 Run에 연결(스택). 겹친 실행은 각각 paired이고, End가 모자라 더 늦은 Run이 있는데도 열린 채 남은 앞 Run만 duplicate_run과 근거 보존. 공정은 겹치지 않으므로 다음 공정 Run이 앞 공정을 닫음(lot·pj·recipe·wafer·slot이 모두 같으면 duplicate_run, 다르면 End 미기록. -43 확인 전 잠정). 명시적 병렬 호출은 호출 키로 분리 |
| End만 있음 | orphan_end, 가상 Run·시작·수행 시간 생성 금지 |
| 실제 End 없고 확인된 상위 종료 경계 있음 | boundary_only. 가장 가까운 실제 상위 종료가 해당 자식이 열려 있는 범위를 닫는다고 확인된 경우만 사용. 실제 end_event/end_status는 null, method=boundary_only로 파생 시간 표시 |
| 필수 실행 로그 수집 중/선택 범위 잘림/파일 유실·실패 | terminal 저장 시 range_cut. 수집 중에는 잠정 END_NOT_RECORDED+INGESTION_INCOMPLETE이며 최종 누락 확정 금지 |
| 완전 관측이 확정됐지만 대응 End 없음 | missing_end. 미기록 구조는 시간 문턱 전에도 보존하되 문턱 미만은 낮은 확신/판단 불가, 문턱 이상일 때 시간 기반 누락 후보 표시 |

missing_end_minutes의 기존 기본 10분을 모든 계층에 동일하게 적용한다. 정확히 10분을 포함하는 **경과시간≥문턱**이며 작업 설정 스냅샷으로 동결한다. 아직 지원하지 않는 함수별 자동 문턱/새 설정 필드는 추가하지 않는다. 이는 End가 끝까지 없는 실행의 후보 우선순위이며, 정상적인 긴 수행 시간의 오류 판정이 아니다. 실제 End/유효 상위 경계가 시간 문턱보다 우선한다.

‘완전 관측’은 필수 논리 흐름의 대상 파일 열거·파싱 완료와 선택/연속 구간의 공백 없음이 확인된 경우다. Alarm만 선택 안 했다는 이유로 실행 경계 관측을 불완전으로 만들지는 않는다. 경과시간은 같은 논리 흐름의 확인된 관측 끝−**그 실행(과 자손)에 귀속된 마지막 기록**이며, 다른 모듈의 마지막 시각으로 늘리지 않는다(2026-10-30 -72, 멘토 10-21 "열린 Run의 마지막 기록 뒤 공백"). Run 뒤로 그 실행의 기록이 없으면 Run 기점과 같다. 역전/미상 시각이면 시간 문턱 결과는 null+이유다.

미판정 null을 NOT NULL인 execution.pairing_status에 저장하지 않는다. terminal에는 위 기존 enum 중 근거에 맞는 값을 사용한다. ‘missing_end’는 수집된 범위에 대응 End가 없다는 의미이지 HW 고장/프로그램 강제 종료의 확정이 아니다. LOG_CUTOFF_SUSPECTED는 별도의 실제 단서가 있을 때만 해석 후보로 남긴다. boundary_only·음수 시간·미관측을 SUCCESS나 0초로 보정하지 않는다.

2026-10-28 -19 구체화: DATA가 더미 `Submodule10_23.log`에서 같은 함수가 겹친 실행(Run, Run, End, End)을 확인했다([DATA_HANDOFF](../architecture/DATA_HANDOFF.md) 3장). 기존 문구대로면 실제 ABORTED 실행 하나가 duplicate_run·orphan_end로 사라지므로 위 스택 규칙으로 바꿨다. 기존 정답은 결과가 같고(목록 순서만 변경) `overlapping-same-function` 예제를 추가했다. Subfunction의 부모는 같은 흐름에서 그때 열려 있던 가장 최근 Function이고, 부모의 실제 End가 열린 자식을 닫으면 boundary_only다. 흐름을 넘는 부모(공정↔Function)는 -72에서 정한다. 10분 경과시간의 기점(관측 끝−Run, 또는 열린 Run의 마지막 기록 뒤 공백)은 -72 귀속 뒤 다시 확인한다.

2026-10-30 -72 구체화: 공정과 Function 사이에는 호출 ID가 없고 같은 PM·시각뿐이므로 **Function은 공정·Step의 자식으로 잇지 않는다**(시간 근접만으로 연결 금지, 11-06 -337에서 아래처럼 바뀜). 트리는 process→step, function→subfunction 두 갈래다. 공정 오류 줄이 함수를 이름으로 적고(`attrs.target_submodule`·`target_function`) 그 Step 구간에 같은 PM의 그 Run이 하나뿐이면 event_link `call`(confirmed)만 남긴다. Step에는 End가 없어 다음 Step·Step 뒤 공정 노트·공정 End가 경계(boundary_only)이고, 공정 End가 없으면 마지막 Step도 공정과 같이 missing_end/range_cut이다. 10분 경과시간은 위처럼 마지막 귀속 기록부터 잰다. 웨이퍼가 없는 공정(POST)은 Run이 다시 나와도 같은 공정인지 가릴 값이 없으므로 duplicate_run이 아니라 missing_end다.

2026-11-06 -337 변경(금준영 결정, BE 2 강현지·D01/D02 확정자 이어진 확인 요청): 시각이 아니라 같은 PM sequence 로그 한 파일의 **기록 순서**로 Function을 Step의 자식으로 잇는다(D01 "같은 논리 로그 흐름의 구조 복원은 원문 기록 순서를 사용한다"). 대상은 Step 줄 뒤·다음 경계(다음 Step·공정 노트·공정 End·공정 Run) 전에 Run이 찍히고, 다음 Step이나 다음 공정 Run보다 먼저 End가 찍힌 Function이다. 공정 End 뒤의 End는 중단 공정 모양이라 인정하고, End가 아예 없는 Function은 다음 Step·공정 Run 없이 파일이 끝날 때만 그 Step에 둔다. Step·Run·End는 원본과 1:1 duplicate로 확인된 sequence 사본만 쓴다. 공정 밖·준비 단계(Step 1 전)·다음 Step을 넘긴 Function은 부모 없이 둔다. Function 행 metrics에 `parent_method=sequence_order`와 `parent_evidence_event_ids`(sequence의 Step·Run·End 줄)를 남긴다. 공정 오류 줄의 call 링크는 그대로다. 근거: 5차 멘토링(11-05) 로그에 호출자 값 없음. 멘토 더미 success 세트의 공정 안 Function 282개는 모두 Step 줄 뒤 시작·다음 Step 전 종료였고, error 세트 264개 중 2개만 공정 End 뒤 종료였다. 팀 공통 로그(`synthetic_logs/team`) 10-06은 PM마다 공정 시간 안의 Function 중 Step 1 전 준비 단계의 1개 말고 모두 Step 자식이 된다. 한 Submodule 흐름이 여럿인 경우(스레드·모니터링, 10-14 멘토)는 예외라 그 때문에 공정 타임라인의 센서값·중단 원인 추적·Step별 분석을 포기하지 않는다. 사건은 [INCIDENTS_API](../INCIDENTS_API.md)를 따른다: 중단 공정은 Step 자식 ABORTED Function을 합치고, 정상 종료한 Step 자식 Function의 줄은 중단 근거에 넣지 않는다.

## 5. D03 PROC와 POST의 웨이퍼 실행 묶음

**PROC와 POST는 웨이퍼 세트로 묶지 않는다**(2026-10-30, -149). 4차 멘토링(10-29)에서 POST 줄에는 LOT·웨이퍼가 없다고 확인됐고, DATA 결정(DATA_ARCHITECTURE 4.4 10-30)대로 POST는 웨이퍼 없이 모듈마다 도는 별개 공정이다. 목록에서는 같은 PM의 시작 시각순으로 PROC 뒤에 놓일 뿐이며 날짜는 각자의 시작 시각을 따른다. (-72의 순서 묶음은 이 결정으로 대체했다.)

wafer_run_id는 원문 wafer 번호 자체가 아니라 **PROC 실행 회차**마다 하나다. 같은 wafer/slot 재사용도 새 웨이퍼 실행이고, End가 없는 PROC도 한 장이다. 구성은 metrics_json `expected_process_types: ["PROC"]`로 남긴다. POST의 wafer_run_id는 NULL이고 미연결 실행으로 세지 않는다. POST의 lot·wafer·slot은 missing이며 PROC 값을 복사하지 않는다. 메타데이터는 confirmed/missing/conflict와 근거 ID로 제공한다. "PROC 뒤 POST가 없음"(멘토 10-29: 설비가 알람을 띄움)은 웨이퍼 묶음이 아니라 -77 사건 후보에서 다룬다.

## 6. D04 상태 타일과 표시 우선순위

타일은 **전체 처리 웨이퍼 / 중단 / 주의 / 특이사항 없음 / 판단 불가**다. 확인된 wafer_run_id를 한 번만 세며 뒤 네 타일의 합은 전체다. 사건 수·PROC/POST 수와 다르다. wafer_run_id가 없는 PROC 등은 별도 미연결 실행 수/경고로 보여 숨기지 않는다. 2026-10-30 -149: POST는 웨이퍼 실행에 들지 않으므로(D03) 타일 상태에도, 미연결 실행 수에도 넣지 않는다. 아래 표의 POST 열은 묶음을 전제했던 이전 예시이며 지금은 PROC 열만 상태를 정한다.

상태 선택 우선순위는 **관측된 중단 → 판단 불가 → 주의 → 특이사항 없음**으로 확정한다. PROC/POST Process의 실제 End ABORTED가 있으면 중단이다. 하위 Function만 ABORTED이고 Process가 SUCCESS면 곧바로 웨이퍼 중단으로 바꾸지 않고 후보/복구 근거를 표시한다.

중단이 없고 경계/관측/식별이 불완전하거나 프로파일상 필요한 PROC/POST가 빠지면 판단 불가다. 완전 관측에서 코드 후보가 있으면 주의, 없으면 특이사항 없음이다. AI 미요청 자체는 판단 불가의 사유가 아니며 ‘특이사항 없음’은 관측한 코드 기준이지 정상 보증이 아니다. 중단이 있어도 관측 공백과 다른 후보를 함께 유지한다.

| PROC / POST | 표시 | 전체 / 중단 / 주의 / 없음 / 판단 불가 |
| --- | --- | --- |
| ABORTED / range_cut | 중단 + 관측 공백 경고 | 1 / 1 / 0 / 0 / 0 |
| SUCCESS+후보 / range_cut | 판단 불가 + 후보 보존 | 1 / 0 / 0 / 0 / 1 |
| SUCCESS+후보 2건 / SUCCESS | 주의 | 1 / 0 / 1 / 0 / 0 |
| SUCCESS / SUCCESS, 완전 관측·후보 없음 | 특이사항 없음 | 1 / 0 / 0 / 1 / 0 |

기존 목록 확인 순서(중단→주의→판단 불가→특이사항 없음)는 그대로이며 한 웨이퍼 상태 선택과 별개다. AI 전 핵심 오류 수는 null/미판정이고 코드 후보 수로 대체하지 않는다. 분석 중 집계는 잠정치, terminal 결과는 동결한다.

## 7. D05 사건 묶음과 P2 근거 계약

[P2_INTEGRATION_DECISIONS.md](P2_INTEGRATION_DECISIONS.md)에 사건 경계·검색·metrics·출처/해석·기존 API 매핑을 고정했다. 사용자가 제공한 [P2 설계](../ai/P2_INCIDENT_ANALYSIS_DESIGN.md)의 단일 사건 분석·실제 입력 원문 인용·관측 상태 분리를 채택했다. 실험 API 경로·필드·성과를 제품 구현으로 간주하지 않는다.

metrics 필수 키는 rules_version/evidence_refs/metric_key/occurrence/value/unit/null_reason이다. value=null이면 이유가 필요하고 관측된 0은 그대로 보존한다. occurrence는 같은 정규 항목의 실행 내 1부터 시작하는 회차다. 수행 시간은 ms, 상대 편차는 %, 개수는 count이며 파라미터 단위는 원문을 유지한다. 단위 미상은 unknown과 비교 불가 사유로 표시한다. 규칙 버전·정상 기준 버전·실제 sample_refs를 보존한다.

BE 2는 후보·수치를, AI는 요청된 사건의 최종 4분류·설명을 제공한다. 입력+예약 출력≤30,000토큰이며 실제 usage 미제공은 null이다. summary-only ID는 원문 인용으로 허용하지 않는다. 파일명으로 출처 모듈을 추측하지 않으며 관측 출처·영향받은 실행·물리 원인 미확정을 구분한다. 세부 내부 구조와 새 공개 필드는 -77/-79/-85에서 실제 DTO·예시·검증과 함께 구현한다.

2026-10-30 -77 구체화: 사건 경계는 P2 2장 그대로다. 공정/Function ABORTED End가 기준점이고, 공정 오류 줄의 `call` 링크로 확인된 Function만 공정 사건에 합친다(시각만 겹치는 Function 중단은 따로). ERROR에는 복구 표시 줄이 없어 **같은 실행+같은 문장 템플릿**을 한 미복구 구간으로 보고, 귀속 실행이 없는 ERROR는 줄마다 따로 둔다. 알람은 같은 PM·ID의 ACT~CLR이고 다른 실행에서 다시 ACT하면 새 구간이다. WARN 줄은 같은 실행 사건의 preceding 근거로만 쓰고 혼자서는 후보가 아니다. range_cut은 관측 한계라 후보가 아니고, missing_end는 10분 미만이어도 후보로 남기며 10분 여부는 확신도다. 부모 Function이 SUCCESS인데 End가 없는 Subfunction(boundary_only)과, POST가 관측되는 PM에서 SUCCESS PROC 뒤 다음 PROC 전까지 POST가 없는 경우(멘토 10-29 설비 알람)를 structure 후보로 둔다. candidate_type은 API enum(alarm·error·structure·duration·parameter)을 유지하고 세부 규칙은 metrics `rule_id`로 구분한다. 알람 로그를 관측하지 못한 작업의 알람 수는 null이다. 규칙표·metrics 키·예시는 [사건 API](../INCIDENTS_API.md#후보-생성-규칙과-metrics). (사용자 결정 2026-10-30)

## 8. D06 정상 기준과 비교 정책

기존 계약을 유지해 항목별 최소 유효 표본은 **1개**다. 임의의 새 하드 최소값을 추가하지 않는다. 1개면 stddev=0 경고, 5개 미만은 low_sample_count 경고로 표본 부족을 드러낸다. 5개는 운영 정확도 보증이 아니라 초기 경고 정책이며 실제 로그 평가로 새 규칙 버전에서 조정한다. σ=0 또는 유효한 σ 계산 불가면 z-score=null이다.

학습은 terminal 작업의 완전 관측·paired SUCCESS Process를 기본 대상으로 한다. ABORTED·실제 경계 미완성·필수 파일 실패·recipe/process_type/profile/단위 충돌은 해당 실행/항목에서 제외하며 이유를 보존한다. 복구된 ERROR/알람·후보가 있는 실행은 기본 제외하되 사용자가 근거와 제외/포함 사유를 확인해 정상 표본으로 명시 선택할 수 있다. 강제 제외인 불완전 실행을 임의 포함해 SUCCESS로 바꾸지는 않는다. 기준 없는 실행도 명시적 오류 후보 분석은 가능하다.

-573: 크기 제한으로 제외된 필수 파일의 시간대가 공정 Run–End와 겹치지 않는 것으로 확인되면 해당 공정의 표본 검사를 계속한다. 파일 시간대를 확인할 수 없거나 겹치면 필수 파일 실패로 처리한다.

자동 이상치 제거는 하지 않는다. 사용자가 표본을 제외하면 실제 사용 sample_refs와 제외 이력을 동결한다. PM/recipe/process_type/profile_version, 원문 Step 번호/이름·부모 경로의 정규 key, occurrence, unit이 맞는 항목끼리 비교한다. 같은 Step이 2번 나오면 1회차끼리/2회차끼리 대응하고 누락된 회차를 다음 회차로 당겨 맞추지 않는다. 단위 자동 변환은 하지 않는다.

범위 모드는 기존 min_max / 평균±3σ(모집단) / ±percent(평균 절댓값) / manual(lower<upper)을 유지한다. 값 결측·단위 불일치·기준값 0은 null+이유다. 수행 시간 하한은 0 이상이다. 기준 100ms·설정 5%에서 105ms는 후보가 아니고 105.001ms는 후보다. 감소 방향도 절댓값을 사용한다. decimal로 strict > 경계를 계산한다.

2026-10-30 -80 구체화: 항목은 **수행 시간만** 먼저 만든다. 공정 전체(`process`)와 Step(`step:{원문 번호}:{이름}`, 같은 Step 재등장은 occurrence 2)이며 Step은 End가 없어 다음 Step·공정 노트·공정 End 경계까지다. 파라미터 줄은 Function 파일에만 있고 Function은 Step에 확인된 관계로 이어지지 않아(D01) Step별 파라미터 항목은 Step↔Function 호출 근거를 멘토에게 확인한 뒤 정한다(사용자 결정). recipe는 -72 메타데이터가 confirmed일 때만 같은 레시피로 본다. 통계는 표본 값에서 Decimal로 다시 계산하고(입력 평균·σ를 받지 않음), 값 결측·단위/종류 불일치·항목 없음은 그 항목에서만 표본을 빼고 이유를 남긴다. 수행 시간 후보는 평균 대비 |편차|>deviation_percent, 파라미터 후보는 허용 범위 밖이다. 생성기·멘토 더미의 Step 시간은 표준편차가 평균의 15~40%라 5% 기준이면 대부분 Step이 후보가 된다. 실제 설비의 Step 시간 안정성은 멘토 확인 대상이다. 구현: `backend/analysis/baseline.py`.

P1 모듈 비교 색은 별도 계약이다. |편차|<5% 무색, 5% 이상 10% 미만 주황, 10% 이상 빨강이다. 그룹은 2~6개, Step 평균·중앙값/첫 공정 기준, 동률은 key/occurrence순 상위 4개다. 기준을 바꾸면 새 불변 버전을 만들고 과거 작업에 소급하지 않는다.

## 9. 결정 근거와 후속 책임

| ID | 결정 방식 | 후속 구현 책임 | 기준 상태 |
| --- | --- | --- | --- |
| D01 | 사용자 ‘너가 추천한대로 진행해줘’ 수락 | BE 2·DATA, -18 | decided |
| D02 | 사용자 판단 위임, 관측/해석 분리로 구체화 | BE 2, -19 | decided |
| D03 | 사용자 판단 위임, 2026-10-30 DATA 결정(4.4)으로 PROC·POST를 묶지 않음·wafer_run = PROC 회차. DATA 최종 -43, 순서 묶음(-159)은 -168로 되돌림 | BE 2·DATA, -72·-149·-168 | decided |
| D04 | 사용자 판단 위임, 배타 집계·보수적 상태 표시 | BE 2·FE 2, -73 및 화면 | decided |
| D05 | 사용자 판단 위임과 P2 참고 지시 | BE 2·AI·BE 1·FE 2, -77/-79/-85 | decided |
| D06 | 사용자 판단 위임, 기존 최소 표본/통계와 호환 | BE 2·BE 1, -80/-81 | decided |

현재 개별 담당자의 추가 리뷰 기록은 없다. 이를 팀원 전원의 승인으로 표현하지 않는다. 사용자 위임으로 업무 기준을 결정했으므로 ‘미합의로 인한 차단’은 해소됐고, 후속 작업은 이 MR이 dev에 병합된 뒤 같은 버전의 문서/정답으로 착수한다. 다른 담당자의 이슈를 구현 완료로 변경하지 않는다. 새 입력으로 규칙을 바꾸면 근거·rules_version·정답 예제와 계약을 함께 갱신한다.

-22 자체는 사용자 MR 병합 대기이며 아직 완료 처리하지 않는다. 기존 J-06 자동화는 MR 병합 시 준비 조건과 GitLab 상태를 검사해 완료할 수 있다. 이번에는 업무 기준 결정 근거를 갖췄지만 최종 완료는 실제 병합·검증을 확인한다. 자동화 설정은 변경하지 않는다.

## 10. 재현과 검증 범위

```powershell
python scripts/domain_review_reference.py
python -m unittest discover -s scripts -p test_domain_review.py
python scripts/check_api_contract.py
python -m unittest discover -s scripts -p test_api_contract.py
python scripts/api_query_reference.py
```

참고 계산은 합성 정답·승인 근거·원문/요약 인용 경계·타일/학습/예산·Word/MD 대응을 검증한다. 실제 BE 2 엔진·사내 AI·전체 프로그램의 정확도/성능 완료가 아니다. Word는 기존 A4·표/문단 스타일·10/23 결정 이력을 보존하고 MD와 함께 수정·렌더링해 확인한다. 원격 CI 결과는 MR/Jira에 기록한다.

2026-10-27 검증: 합성 정답 98개·도메인 회귀 16개, 기존 API 회귀 13개·40 operations·DATA 7개 모델/중첩·SQL enum·64 positive/50 negative/2 inline·조회 경계 검사를 통과했다. MD/Word 본문 88블록(표 30개)이 일치한다. 기본 render_docx.py는 LibreOffice 부재로 사용할 수 없어 설치된 Word의 격리된 비표시 인스턴스로 PDF를 내보내고 22페이지를 이미지로 확인했다. 변경 이력 표와 마지막 절의 페이지 나눔도 보완했다. PDF/PNG 중간 파일은 커밋하지 않는다. 제공된 P2 실험 성능은 이번 검증 결과에 합산하지 않았다.
