# P2 사건 분석의 BE 연동 기준

> 2026-10-27 · Jira -22 D05 · 사용자 위임에 따른 결정 · 제품 실행기 구현은 후속 -77/-79/-85

사용자가 제공한 [P2 설계 참고본](../ai/P2_INCIDENT_ANALYSIS_DESIGN.md)을 기존 API·DATA·저장 계약과 대조했다. 원문의 REST/JSON은 구현 제안이며 그대로 운영 API로 등록하지 않는다. 원문에 적힌 합성 6/6 실험은 제공 문서의 보고이며 이번 저장소에서 재현한 정확도 결과가 아니다. 관련 실험 코드·결과 보고서는 제공되지 않았다.

## 1. 적용 범위와 책임

P2는 **사용자가 선택한 사건 하나**를 설명한다. BE 2가 하루 로그에서 후보를 만드는 기능과 구분한다. SUCCESS 실행의 수행 편차 후보를 계산하는 -80은 그대로 필요하며, P2가 하루 전체를 자동 선별하는 역할을 대신하지 않는다.

DATA는 기존 ParsedEvent 원형을 제공한다. BE 2는 실행·사건·관측 상태·통계를 계산한다. BE 1은 같은 작업/사건의 조회·입력 예산·저장·검증을 관리한다. AI는 선택된 사건의 최종 4분류와 설명·확인 지점을 제공한다. trigger_type(DIRECT_ERROR/ALARM_ONLY 등)은 사건의 관측 유형이며 core_error/anomaly/related_alarm/reference_alarm과 다른 축이다.

## 2. 사건 묶음 결정

1. 사건은 한 job/PM/process에 속한다. 겹치는 시간만으로 다른 Process의 오류를 합치지 않는다.
2. 공정 중단은 실제 Process ABORTED End를 사건 기준점으로 삼는다. 같은 중단 기준점과 확인된 실행 관계를 공유하는 하위 오류·상위 전파는 한 사건의 근거로 연결할 수 있다. 이 연결이 곧 물리적 인과관계의 증명은 아니다.
3. 독립 ERROR/알람 반복은 같은 실행·Function occurrence·같은 신호(alarm_id 또는 파서가 확인한 메시지 유형)의 한 미복구 구간에서만 묶는다. 복구/CLEAR·다음 실행 경계가 나오면 새 구간이다. 단순 문자열 유사도·고정 시간창으로 합치지 않는다. 신호나 구간을 확인할 수 없으면 별도 후보를 유지한다.
4. End 미기록은 실행별 후보로 보존한다. 확인된 상위 중단 사건에 연결할 수 있지만 중복 원문을 삭제하지 않는다. 실행이 다른 여러 End 누락을 시간만으로 하나의 원인으로 합치지 않는다.
5. 다른 모듈의 선행 알람은 같은 PM의 별도 시간 검색에서 관련 후보로 수집한다. 연결 근거가 시간뿐이면 time_only로 표시하고 Process의 자식이나 확정 원인으로 바꾸지 않는다.

## 3. 검색과 입력 선별

incident→execution→parent를 따라 Process/Step/Function을 확인한다. 관련 Function의 Run부터 실제 사건 종료 또는 관측 끝까지 검색하므로 2분 전 요청값도 후보에 포함된다. 고정 ±30초만으로 검색하지 않는다. 다른 모듈 검색은 실행 트리 조회와 구분하고 사건의 확인된 시간 범위로 제한한다. 더 넓은 검색이 필요하면 명시적으로 확장하고 입력 버전에 남긴다.

필수 원문은 사건 지정 근거와 실제 실행 경계다. 요청값·측정값·재시도·복구의 전환점은 높은 우선순위로 선별한다. 반복값 요약에는 개수·시작/끝·최소/최대와 근거 ID를 보존한다. 정상 기준은 승인 버전·유효 표본 수·항목별 통계로 제공하며, 없으면 null이다. 정상 표본 원문을 자동으로 모두 검색·전송하지 않는다.

| 입력 기록 | 의미 | 원문 인용 허용 |
| --- | --- | --- |
| retrieved | 같은 사건 범위에서 조회한 이벤트 | 조회만 했다면 불가 |
| included_raw | 실제 프롬프트에 원문을 넣은 이벤트 | 사건 또는 적용 기준의 포함 표본이며 출처 일치 시 가능 |
| included_summary | 통계·계산 요약에만 사용한 이벤트 | ID가 요약에 적혀 있어도 원문 인용 불가 |
| excluded | 예산/관련성에 따라 제외한 이벤트 | 불가, 제외 이유 기록 |

included_raw·included_summary·excluded는 사건별 조회 집합을 중복 없이 분할한다. raw와 summary가 같은 이벤트를 쓰면 raw로 한 번 분류한다. visible_event_ids는 included_raw와 정확히 같다. 실제 입력 원문 범위와 샘플 출처를 별도로 검증한다.

입력+예약 출력≤30,000토큰, 기본 출력 예약은 P2 실험과 같은 1,200토큰으로 시작한다. 구성에서 변경하면 fingerprint에 포함한다. 실제 모델 tokenizer로 사전 계산하며 tokenizer가 없으면 실호출을 성공 처리하지 않는다. max_evidence_lines도 함께 지킨다. 필수 원문을 모두 담을 수 없으면 evidence_budget_exceeded로 실패하고 사용자에게 범위 축소를 안내한다. 입력 토큰 추정량과 API의 실제 usage는 구분하며 미제공 usage는 null이다.

## 4. 관측·출처·해석 검증

End가 없다는 관측은 END_NOT_RECORDED다. 수집 중이면 INGESTION_INCOMPLETE를 함께 기록하고 최종 End 누락을 확정하지 않는다. 수집 완료만으로 로그 끊김이 증명되지 않는다. LOG_CUTOFF_SUSPECTED는 파일 손상·기록 급중단 등 **별도 근거가 있는 해석 후보**로만 남긴다. 대기/Retry/Ignore 가능성을 지우지 않는다. 이 이름들은 진단 어휘이며 기존 pairing/AI/작업 enum을 추가하지 않는다.

LLM이 반환한 첫 관측 출처의 event_id를 서버가 실제 입력·저장 이벤트와 대조한다. 원본 module/submodule·파일·행은 서버의 DATA 원형/출처 관계에서 구하며 파일 이름이나 LLM의 모듈 문자열로 확정하지 않는다. 예를 들어 VALUE_INTERLOCK에 기록된 알람과 Submodule8의 ABORTED는 각각 **기록 출처**와 **영향받은 실행**이다. 출처가 곧 고장 부품은 아니다.

잘못된 모듈명은 유효한 동일 이벤트 ID의 저장 출처로 교정하고 conflict 기록을 남긴다. 이벤트 ID 자체가 입력에 없거나 다른 작업 소속이면 임의의 비슷한 ID로 교정하지 않는다. 결과를 검증 실패/검토 대상으로 남기고 completed 분류로 노출하지 않는다. 출처가 없는 경우도 unresolved이며 추정값으로 채우지 않는다.

검증 수준은 ① 원문 인용 ID 유효성 ② 출처/시각/수치/Run–End 관측 일치 ③ 설명의 의미·인과 타당성으로 구분한다. ①②가 통과해도 ③의 정확도나 HW 원인이 확정된 것은 아니다. 근거 없는 물리 원인 단정은 검토 대상으로 표시한다. AI가 실행의 ABORTED나 미관측 상태를 덮어쓰지 않는다.

## 5. 기존 계약에 적용할 위치

| 첨부 제안 | 이번 결정 / 기존 계약 |
| --- | --- |
| /api/v1/analysis-jobs/.../explanation | 새 경로를 만들지 않는다. 기존 POST /api/jobs/{job_id}/incidents/{incident_id}/analyses와 purpose를 사용한다. explanation만 성공해도 최종 4분류는 확정되지 않는다. |
| /api/v1/incident-explanations/{id} | 기존 GET /api/jobs/{job_id}/analyses/{analysis_id}, 취소는 해당 /cancel 계약을 유지한다. |
| 이벤트 source 경로 | 기존 GET /api/jobs/{job_id}/source?event_id=...와 EventDetail.links를 이용한다. 등록 루트/작업 경계·410/409 원문 변경 처리는 기존 계약을 유지한다. |
| 문자열 EVT/JOB 식별자·timestamp/line_number | 예제 별칭이다. DATA event_id는 문자열, 저장 job/실행/사건 PK는 기존 타입을 유지한다. ts/line_no와 서버 매핑을 사용하고 DATA 필드를 바꾸지 않는다. |
| baseline_id/reanalyze 입력 | 현재 AnalysisCreate는 purpose만 받는다. 작업에 동결된 정상 기준 버전을 사용하고, 재요약은 기존 계약대로 새 analysis_id다. 새 요청 필드를 조용히 추가하지 않는다. |
| first_observed_source/affected_executions/physical_cause | 의미와 내부 증거 구성을 채택한다. 현 AnalysisResponse에 없는 독립 출력 필드의 공개 DTO/예시 변경은 -79/-85에서 함께 구현·검증한다. 현재는 새로운 필드가 이미 제공된다고 표시하지 않는다. |
| 정상 비교 통계의 출처 | baseline_id/version·항목 키·sample_refs를 구분한다. 요약에 사용한 표본 ID를 raw Citation으로 위장하지 않는다. -85의 statistic_refs가 baseline_id/key/occurrence를 지정하며 measurements가 값/단위의 출처를 검증한다. states는 실제 실행 관측을 대조한다. [구현 범위](../EVIDENCE_PIPELINE.md). |
| 재사용·중복 호출 | 입력 fingerprint로 호환성/동일 요청을 검사한다. 기존 진행 중 중복은 409+analysis_id 안내를 유지하고, POST가 완료 결과를 자동 재사용하는 동작은 추가하지 않는다. |

fingerprint는 job/incident 스냅샷·purpose·파싱 프로파일·정상 기준 버전 또는 null·모델 설정·프롬프트/Context/규칙 버전·선별된 입력 및 토큰 예산으로 만든다. JSON 객체 키 순서 변화에는 안정적이되 이벤트 순서나 버전·기준이 달라지면 다른 값이어야 한다. 요청 시각 같은 비의미 값은 제외한다. 실패 결과를 완료 결과로 재사용하지 않는다.

원본 AI JSON과 검증 결과·입력 선별 기록·버전·실제 usage는 기존 ai_analysis JSON 저장 위치에 보존한다. 새 테이블/복사 컬럼은 추가하지 않는다. 일반 화면에 원본 프롬프트·전체 진단 JSON을 그대로 내려주지 않는다.

## 6. 후속 구현과 인수 조건

- -77: 실행/발생 회차/복구 경계를 지키는 사건 묶음, 관측 경계·근거·metrics 계산.
- -79: 사용자 요청형 큐·단일 사건 검색·provider·취소·버전/입력 fingerprint 기반은 MR !111로 병합. 실제 AI 제공자 연결은 후속.
- -85: 실제 입력 원문 기반 문장별 인용·출처/수치/상태·토큰 검사와 의미 검토 게이트를 구현. 공개 DTO/예시/저장 매핑을 함께 변경. 실제 AI 제공자의 정확도·허위 원인 확정 평가는 후속.
- -80/-81: 정상 기준 통계·표본/단위/occurrence 호환성 제공.

동시 Process, 오류보다 2분 전 요청값, 트리 밖 알람, 동일 Function 반복, 복구 후 재발, 수집 중/완료 후 End 미기록, summary-only 인용, 다른 작업 ID, 출처 모듈 불일치, 필수 근거 예산 초과를 반례로 사용한다. 라벨이 있는 평가에서는 Evidence Recall@Budget과 최종 선택 ID 적중을 별도로 보고한다. 운영 로그에 정답 라벨이 없으면 이 값을 정확도로 표시하지 않는다. 이번 참고 계산의 통과는 실제 AI 제공자나 BE 2 엔진 인수 완료가 아니다.
