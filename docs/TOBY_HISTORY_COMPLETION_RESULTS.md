# 조건부 종료 검사 및 수치 이력 조회 결과

2026-11-04 KST · GPT-4o · 합성 개발 사례 · 실패 실행도 포함

## 구현

- 이미 제시된 관련 수치 이탈의 이력이 미확인이면 finish를 보류한다. 기본 5라운드를 넘겨 재시도하지 않는다.
- 계측 대상·단위를 분리하고 각 이벤트의 Step 정상 범위로 최초 이탈, 직전 표본, 범위 복귀·재이탈, 마지막 표본을 계산한다.
- 계산한 지점의 원문을 기존 20줄 페이지 앞에 배치한다. 요약에만 있는 ID는 원문 인용으로 인정하지 않는다.
- v2는 재검토 프롬프트에 허용 enum 전체와 Step별 정상 비교 기준을 명시했다. 원인 정답이나 특정 모듈명은 프롬프트에 추가하지 않았다.

## 조건

- 원본 장기 Function 61,640줄, Step별 독립 실행 61,696줄, 복구 대조 61,697줄. 각17파일·정상 Process5개.
- 모두 운영 기본 탐색 프롬프트(baseline), 탐색 기억 활성화, 최대5탐색라운드, 입력+예약출력30,000토큰 제한.
- 초기 입력에 지속 이탈의 최초 지점은 없었다. 정답은 평가에만 사용하고 LLM에 전달하지 않았다.
- 동일 합성 개발 사례이며 새 seed·실설비·전체30건·HTTP/Electron 재평가가 아니다. 공통 Toby 서비스로 실제 LLM을 호출했다.

## 전체 실행 기록

| 조건 | 버전 | 상태 | 첫 신호(최종) | 직접 ERROR | LLM 요청 | 도구 호출 | 관련성 검증 |
| --- | --- | --- | --- | --- | ---: | ---: | --- |
| 장기 Function | v1 | VALID_CITATIONS | 맞음 | 맞음 | 5 | 3 | CONSISTENT_WITH_EXTRACTED_FACTS |
| Step별 Function · 첫 실행 | v1 | INVALID_PARALLEL_ASSESSMENT | 맞음 | 맞음 | 6 | 3 | INVALID_OUTPUT |
| 복구 후 다른 채널 오류 | v1 | VALID_CITATIONS | 맞음 | 맞음 | 3 | 2 | CONSISTENT_WITH_EXTRACTED_FACTS |
| Step별 Function · 재검토 보완 후 | v2 | VALID_CITATIONS | 맞음 | 맞음 | 7 | 3 | NEEDS_REVIEW |

## 해석

- 각 조건의 마지막 결과: 유효 인용3/3, 첫 신호3/3, 직접 ERROR3/3. 후처리 전 LLM 답변만 보면 첫 신호2/3이다.
- 복구 대조는 모델이 복구된 압력 이탈을 첫 신호로 골랐고 기존 백엔드 복구/관련성 검증이 직접 ERROR로 교정했다. LLM 단독3/3으로 표시하지 않는다.
- Step별 첫 실행은 위치를 맞혔어도 not_recovered라는 허용되지 않은 enum 때문에 INVALID_PARALLEL_ASSESSMENT였다. 성공에서 제외하고 원본을 보존했다.
- 재검토 보완 후 Step별 실행은 형식·인용을 통과했지만 마지막 Step 실행의 공유 식별자 연결을 인용으로 설명하지 못해 NEEDS_REVIEW 경고1건이 남았다. 첫 위치 적중은 전체 관련성 설명의 완전성을 보장하지 않는다.
- 네 실행 모두 LLM이 스스로 이력 조회를 선택했고 finish 거절은0회였다. 종료 검사 자체의 거절/재개/예산 소진은 회귀 테스트로 검증했으며 실호출에서의 차단 효과와 분리한다.
- 이전 마지막3조건의 첫 신호1/3보다 이번 위치 결과는 좋아졌지만 입력 요약·도구 안내도 함께 바뀌었다. 이전 일부는 targeted_search였으므로 종료 검사 하나의 효과 또는 통계적 정확도 상승으로 해석하지 않는다.
- 장기/Step별 지속 이탈: parameter_history → 사건 주변+상하위 실행 → finish. 복구 대조: 사건 주변+parameter_history → finish. 도구 개수보다 근거 보존과 적절한 중단이 목적이다.

## 사용량과 검증

- 중간 실패 포함 전체4실행, 실제 LLM 21요청. 입력 320,245/출력 3,419토큰.
- 개별 요청의 입력+예약출력 최대 24,459/30,000. 누적 사용량과 Context 한도는 다르다.
- Toby43개+하위2개, 관련BE17개 통과. API46동작/예시74 positive·56 negative·5 inline 계약 검사 통과.

## 남은 범위

- 이미 관측한 이탈 중 코드로 실행/식별자 연결을 확인한 범위에 종료 검사를 적용한다. 원문에 의미상 연결만 있거나 초기 단서 자체가 누락된 경우를 모두 해결하지는 않는다.
- 정상 기준이 없거나 계측 대상 식별자가 없을 때는 검토 범위가 줄어든다. 요약은 최대8계열이며 생략/미확인을 기록한다.
- Step별 후속 관련성 설명1건은 검토가 필요하다. 실설비 인과관계나 전체 오류 미탐지율은 이번 시험에서 평가하지 않았다.

## 원본

- `tool_diversity_case/live_20261104_124453`: analysis.json, evaluation.json, experiment_setup.json, private_prompt_audit.json.
- `tool_diversity_stepwise/live_20261104_124453`: analysis.json, evaluation.json, experiment_setup.json, private_prompt_audit.json.
- `tool_diversity_recovered/live_20261104_124453`: analysis.json, evaluation.json, experiment_setup.json, private_prompt_audit.json.
- `tool_diversity_stepwise/live_20261104_124640`: analysis.json, evaluation.json, experiment_setup.json, private_prompt_audit.json.

실행 코드: `tool_diversity_scenario.py`. 집계 코드: `summarize_history_completion.py`. 숫자 근거: `history_completion_results.json`.
