# 사건 목록·상세 API (-78)

2026-10-28 · Python 3.14.10 · 최신 dev 24f0f68 기준. 저장된 사건을 조회하는 BE 1 기능이며 후보 생성(-77, [아래](#후보-생성-규칙과-metrics)), AI 요청·인용 검증(-79/-85), 실제 분석 실행(-84)은 별도다. 합성 저장 데이터를 실제 엔진 결과로 표시하지 않는다.

## 호출과 응답

- `GET /api/jobs/{job_id}/incidents`: `listIncidents`, `IncidentSummaryPage`.
- `GET /api/jobs/{job_id}/incidents/{incident_id}`: `getIncident`, `IncidentDetail`.

두 API는 기존 세션·Host·Origin 검사를 따르고 `Cache-Control: no-store`를 반환한다. Electron에는 JSON 전용 고정 연산으로 추가했다. UI 화면을 실 API로 전환하는 작업은 후속이다. 정확한 DTO와 예시는 [계약](api/API_CONTRACT.json), [예시](api/EXAMPLES.json), [생성 목록](api/ENDPOINTS.md)을 따른다.

목록은 `execution_id`, `candidate_type`, `classification`, `search`, `start`, `end`, `limit`(기본 100, 최대 500), `cursor`를 받는다. 실행 필터는 공정(process)을 선택한 경우 하위 실행의 사건도 포함하며, 그 외 실행은 직접 귀속된 사건만 조회한다. 다른 작업의 실행·사건 또는 없는 작업은 404다. 알 수 없는 쿼리, 중복 쿼리, GET 본문, 빈 ID, 잘못된 enum·limit는 422다. 미분류는 응답에서 `null`이고, 필터는 `classification=unclassified`를 쓴다. `classification=null` 문자열은 받지 않는다.

목록은 수치 근거·AI 원문·feedback·원문 이벤트 전체를 중첩하지 않는다. `items`와 `page`에 **`coverage`를 추가**해 빈 후보 결과를 관측 정상으로 해석하지 않도록 했다. 기존 작업 요약·미니맵과 같은 observed/partial/no_files/unavailable/out_of_scope 규칙을 사용한다. 진행 중 작업은 `page.provisional=true`, 이동 커서 없음이다. 최종 분류가 없거나 목록이 비어 있어도 정상·원인 확정 표시를 새로 만들지 않는다.

제목은 `candidate_type: 대표 근거 message`로 만들며 메시지는 최대 500자로 제한한다. trigger를 우선하고 여러 근거면 event_id·role 순으로 대표를 고른다. trigger가 없는 사건도 실제 boundary 등 근거에서 제목을 파생한다. start_ts/end_ts는 같은 사건 근거의 실제 시각 최솟값·최댓값이며 시각이 모두 없으면 둘 다 null이다. 단일 시각이면 두 값이 같다. 목록은 최초 근거 시각 오름차순, 같은 시각은 incident_id 순이며 시각 미상은 마지막이다. 응답의 로그 시각 원형은 보존한다.

상세는 `incident.metrics`, 기존 `feedback`, 역할별 `evidence.record`와 `latest_analysis_id`를 제공한다. EventRecord는 기존 `/event` API와 같은 DATA ParsedEvent이며 파일명·행 번호·시각·event_id로 `/event`와 `/source`에 이동할 수 있다. 원본 파일을 새로 읽지 않아 파일이 없어도 저장 근거 조회는 가능하다. 원문 파일의 실제 열기는 기존 source API의 변경·크기·경로 검사를 따른다. 근거 없는 사건은 500 `INCIDENT_EVIDENCE_INVALID`이며 성공한 빈 근거 배열로 숨기지 않는다.

## 후보 시간 분포 (-583)

2026-11-13: 이상 분석의 그래프와 목록이 같은 후보를 대상으로 보이도록 `listIncidents` 응답에 다음 필드를 추가했다. 기존 응답·예시와의 호환을 위해 선택 필드이나 현재 서버는 매번 채운다.

| 필드 | 집계 범위 |
| --- | --- |
| `histogram.bins` | 실행·후보 종류·검색·AI 분류를 적용한 전체 후보의 분 단위 `start`, `end`, `count`. 페이지와 시간 선택 전 집계 |
| `histogram.untimed_count` | 같은 범위에서 `start_ts=null`인 후보 수. 시간 막대에는 넣지 않음 |
| `total_count` | 시간 선택까지 적용한 전체 후보 수. 페이지의 `items.length`와 구분 |
| `classification_counts` | 실행·후보 종류·검색을 적용한 뒤, AI 분류·시간 선택 전의 `all`·`unclassified`·4분류 건수. 다른 분류 탭으로 이동할 수 있도록 유지 |

`search`는 최대 200자이며 양끝 공백을 제거하고 화면에 보이는 메시지와 한글 후보 분류명(알람·오류·중단 관련 후보 등)을 대소문자 구분 없이 검색한다. 제목의 내부 영문 종류 접두어(`error:` 등)는 검색 대상에서 제외한다. `start`·`end`는 기존 로컬 로그 시각 형식을 쓰고 함께 제공해야 한다. 실제 존재하는 날짜이고 `start < end`여야 하며, 후보 최초 근거 시각을 **시작 포함·끝 제외**로 거른다. 잘못된 구간은 422다. 시각 미상 후보는 시간 구간을 선택하면 제외된다.

막대를 눌러도 그래프 자체의 집계 범위를 줄이지 않는다. 따라서 시간 선택을 해제하거나 다른 막대를 선택할 수 있고, 다음 페이지의 후보도 선택 구간에 있으면 조회된다. 필터 변경은 커서 서명에 포함되어 이전 조건의 커서를 재사용할 수 없다. 날짜를 포함한 시각으로 집계해 자정을 넘겨도 다른 날의 같은 분이 섞이지 않는다. 원시 알람 ACT 수와 후보 수는 다르므로 화면에는 "알람 관련 후보"처럼 대상이 드러나는 이름을 쓴다.

집계는 기존 최대 5,000개 후보 요약 snapshot을 재사용한다. 원문 전체 재조회·DB 스키마 변경·AI 호출은 추가하지 않는다. `backend/tests/test_incident_distribution.py`에서 페이지 초과·미분류·검색·구간 경계·자정·시각 미상을 검증하고, 화면 검증은 [후속 연결](RESULT_FOLLOWUP_INTEGRATION.md#후보-시간-분포--583-2026-11-13)에 기록한다.

## 코드·AI·사용자 판단

코드는 candidate_type과 metrics를 제공한다. AI 최종 분류는 같은 job/incident의 `completed`, purpose=`selection` 또는 `selection_and_explanation`, validation_json의 `schema="passed"`와 `citations="passed"`, 알려진 4분류가 모두 있는 응답에서 선택한다. 정규화한 UTC requested_at 내림차순, 같은 시각이면 analysis_id 내림차순이다. `classification_analysis_id`는 선택한 분류의 출처다.

요청 전·설명 전용 성공·실패·취소·진행 중·검증 누락/실패는 새 최종 분류가 아니다. 최신 실패가 과거 검증 성공을 가리지 않는다. 상세의 `latest_analysis_id`는 목적·상태와 관계없이 가장 최근 요청이므로 분류 출처와 다를 수 있다. 제공 모델의 응답 스키마·실제 인용·수치·의미 검증은 -79/-85가 저장 전에 수행할 책임이다. 이번 읽기 API는 저장된 검증 보고서를 조회하며 모델 호출이나 문장 의미 검증을 수행하지 않는다.

조회 API는 feedback을 저장된 순서대로 읽으며 사용자 classification_override를 AI 원본 classification에 덮어쓰지 않는다. -90의 [사용자 판단 API](FEEDBACK_API.md)는 terminal 결과의 append·유효한 AI 참조·서버 시각/수정 전후 값·동시 요청·연속 동일 요청의 재시도를 처리한다. 저장된 feedback이 DTO를 위반하면 상세는 500이고 목록은 그 이력을 읽지 않는다. 상세는 매번 DB에서 현재 판단을 읽으며 feedback만 바뀌면 AI 요약 목록 cursor와 코드 캐시는 유지한다.

## 일관성·조회 예산

한 요청은 하나의 짧은 SQLite 읽기 snapshot을 사용한다. 모든 조인은 복합 job 키를 포함하고 목록의 DB 호출 수는 후보 개수에 비례해 증가하지 않는다. 후보별 SQL 하위 조회는 기존 사건/AI 인덱스를 사용한다. AI input/response 전체, metrics/feedback은 목록으로 읽지 않는다. 스키마·테이블·영구 인덱스는 변경하지 않았다.

목록은 작업당 최대 5,000개 후보 요약을 제한적으로 투영·정렬한다. 모든 후보의 요약·선택된 분류·작업/coverage에 대한 digest를 커서에 서명해 포함한다. 다음 페이지 사이 후보 삽입·삭제, 근거 범위·대표 제목·분류 선택이 바뀌면 409 `CURSOR_STALE`로 처음부터 다시 조회한다. 필터·limit·경로가 다르거나 변조·다른 앱 세션 커서는 400 `INVALID_CURSOR`다. 유효 시간은 120초다. 같은 DB를 읽는 동안의 snapshot은 일관되며 종료 작업의 오래된 분류를 캐시하지 않는다.

SQLite/Python 조회 기한 2초, 직렬화 응답 1 MiB, 상세 근거 최대 1,000개를 적용한다. 상세 JSON·이벤트 본문의 크기를 수화 전에 확인하고 최종 응답 크기도 검사한다. 한도 초과는 재시도 가능한 503 `QUERY_BUDGET_EXCEEDED`다. 상세는 선택한 사건만 투영하므로 다른 사건의 대용량·손상 데이터가 상세 조회를 막지 않는다. 작업당 5,000개 초과는 목록 필터와 관계없이 실패한다. 더 큰 실제 규모가 필요하면 별도 서버 정렬/변경 버전 설계를 검증해야 한다.

## 후보 생성 규칙과 metrics

-77 `backend/analysis/incidents.py`의 `build_incidents(segments, hierarchy, rules_version, alarm_observed)`가 -72 계층과 원문 이벤트로 incident·incident_evidence 행을 만든다. 저장·통합 실행은 -84다. 최종 4분류는 저장하지 않으며(AI 전 classification=null) 정상 기준 후보는 -80 `compare()` 결과로 추가한다. 수행 시간(duration)은 -182, 파라미터(parameter)는 -186이다. 기준은 [D05](requirements/DOMAIN_DECISIONS.md#7-d05-사건-묶음과-p2-근거-계약)와 [P2 연동 기준](requirements/P2_INTEGRATION_DECISIONS.md) 2장이다.

| rule_id | candidate_type | trigger | 한 사건으로 묶는 것·근거 |
| --- | --- | --- | --- |
| `process_aborted` | error | 공정 End ABORTED | 공정·Step의 ERROR·결과 줄, 공정 오류 줄의 `call` 링크로 확인된 Function과 Step의 자식으로 이어진(-337) ABORTED Function(그 Function은 따로 세지 않음). 정상 종료한 Step 자식 Function의 줄(복구된 오류 등)은 넣지 않음. WARN은 preceding. 같은 PM 알람은 귀속이면 attributed, 시각만 겹치면 time_only |
| `function_aborted` | error | Function End ABORTED | 그 Function·Subfunction의 ERROR, 위와 같은 알람 연결. 중단 공정과 call 링크 또는 Step 자식(-337)으로 이어지지 않았으면 시각이 겹쳐도 합치지 않음 |
| `error` | error | 첫 ERROR 줄 | 중단 사건에 들지 않은 ERROR. 같은 실행+같은 문장 템플릿(숫자·경로만 다름)은 한 사건. 귀속 실행이 없으면 줄마다 따로. 앞선 WARN은 preceding |
| `alarm` | alarm | 첫 ACT | 같은 PM·같은 알람 ID의 ACT부터 첫 CLR까지. 다른 실행에서 다시 ACT하거나 CLR 뒤 재발하면 새 사건. 모듈 로그 `[4101]`과 SCAMS `[0004101]` 같은 시각은 같은 발생으로 둘 다 근거 |
| `missing_end` | structure | 실행 Run | End 미기록(END_NOT_RECORDED). 10분 이상 공백 여부는 `missing_end_candidate`(확신도)이고 후보 자체는 남김 |
| `subfunction_end_missing` | structure | Subfunction Start | 부모 Function이 SUCCESS로 닫았는데 End가 없음. 부모가 ABORTED면 중단 사건에 딸림 |
| `orphan_end`, `duplicate_run` | structure | 해당 줄 | -19 짝 맞춤 결과 그대로. 단 그 구간에서 같은 키의 첫 공정 Run보다 앞에 나온 공정 End(전날 시작해 자정 뒤 끝난 공정, 전날 분석이 짝을 맞춤)는 관측 한계라 후보가 아니다(-323, 실행 metrics `before_first_run`) |
| `duration_deviation` | duration | 공정 Run | -182. 작업에 고른 정상 기준과 확인된 레시피·공정 종류가 같은 공정에서 평균 대비 \|편차\| > `deviation_percent`(strict)인 수행 시간 항목(공정 전체·Step)을 공정당 한 사건으로 묶는다. 근거는 trigger 공정 Run, 항목의 시작·끝(Step 경계) 줄 boundary. 표본 원문은 저장하지 않고 AI 근거가 `execution.baseline_id`로 comparison 근거를 만든다 |
| `parameter_out_of_range` | parameter | 공정 Run | -186. 고른 기준에 파라미터 항목이 있으면, 대상 공정 Run~End 안·같은 PM의 Function 실행 평균이 기준 허용 범위 밖인 것을 공정당 한 사건으로 묶는다. 근거는 trigger 공정 Run, boundary 공정 End, related 그 값 줄. metrics `observation`은 `PROCESS_WINDOW`(시각으로만 연결, 원인 아님) |
| `post_missing` | structure | SUCCESS PROC End | 같은 PM에서 POST가 관측되는데 다음 PROC 전까지 POST가 없음(멘토 10-29 설비 알람). POST를 하나도 관측하지 못한 PM은 판단하지 않음 |

혼자 있는 WARN 줄과 range_cut(관측 범위 끝·수집 중·파일 실패)은 후보가 아니다. Step은 원래 End가 없어 구조 후보로 세지 않는다. sequence에 같은 기록이 있으면(-72 duplicate 링크) 그 줄도 related 근거로 남긴다. 사건 ID는 `rule_id:trigger event_id`이고 같은 입력이면 사건·근거·수치가 같다. 근거가 없는 사건은 만들지 않는다.

`metrics_json`은 `rule_id`, `rules_version`(작업 설정의 정책 버전), `items`와 규칙별 키(`linked_execution_ids`, `alarm_links`, `observation`, `missing_end_candidate`)다. `items`의 각 항목은 D05 필수 키(`metric_key`, `occurrence`, `value`, `unit`, `null_reason`, `evidence_refs`, `rules_version`)를 가진다. 시간은 ms, 개수는 count다. 값이 없으면 이유가 있고 관측된 0은 그대로 둔다.

| metric_key | 사건 | 값 |
| --- | --- | --- |
| `error.count` | 중단·error | 묶인 ERROR 줄 수 |
| `execution.duration` | 중단·error | 실행 Run→End(Step은 경계) ms. End가 없으면 null `end_not_recorded` |
| `alarm.window_count` | 중단 | 연결된 알람 사건 수. 작업이 알람 로그를 관측하지 못했으면 0이 아니라 null `alarm_not_observed` |
| `alarm.act_count` | alarm | 구간 안 ACT 발생 수(같은 시각의 다른 출처는 한 번) |
| `alarm.active_duration` | alarm | 첫 ACT→첫 CLR ms. CLR이 없으면 null `not_cleared`. occurrence는 같은 PM·ID의 구간 회차 |
| `execution.silence` | missing_end | 마지막 귀속 기록→같은 흐름의 관측 끝 ms(D02 10분 기준과 같은 값) |
| `post.count` | post_missing | 0 |
| `parameter.value` | parameter_out_of_range | 범위 밖 Function 실행마다 하나. 실행 평균(원문 단위), `item_key`·occurrence(공정 안 실행 순서)·`lower`·`upper`·`mean`·`sigma`·`readings`(값 줄 수) |
| `duration.deviation` | duration_deviation | 후보 항목마다 하나. 평균 대비 편차 %. `item_key`(기준 항목 key)·occurrence·`observed_ms`·`mean_ms`·`sigma`(σ=0이면 null, `sigma_reason`)·`out_of_range`. 사건 metrics에는 `baseline_id`·`baseline_version`·`threshold_percent`·`compared_count`·`not_compared`(비교 못 한 항목과 이유)도 둔다 |

생성기 S5(seed 42)의 공정 중단 사건 예시다. 정답의 직접 오류(Submodule5 FUNCTION9의 `Sensor Read Error`)와 관련 알람 4101/4102가 근거에 있다.

```json
{
  "incident_id": "process_aborted:Module1/20261006/FUNC_FNC_PROC_08.log:8",
  "execution_id": "process:Module1/20261006/FUNC_FNC_PROC_08.log:1",
  "candidate_type": "error",
  "metrics": {
    "rule_id": "process_aborted", "rules_version": "rules-demo-v1",
    "items": [
      {"metric_key": "error.count", "occurrence": 1, "value": 2, "unit": "count", "null_reason": null,
       "evidence_refs": ["Module1/20261006/FUNC_FNC_PROC_08.log:7", "Module1/20261006/Submodule5_08.log:5"], "rules_version": "rules-demo-v1"},
      {"metric_key": "execution.duration", "occurrence": 1, "value": 2470.0, "unit": "ms", "null_reason": null,
       "evidence_refs": ["Module1/20261006/FUNC_FNC_PROC_08.log:1", "Module1/20261006/FUNC_FNC_PROC_08.log:8"], "rules_version": "rules-demo-v1"},
      {"metric_key": "alarm.window_count", "occurrence": 1, "value": 2, "unit": "count", "null_reason": null,
       "evidence_refs": ["Module1/20261006/Submodule1_08.log:7", "Module1/20261006/Submodule5_08.log:7"], "rules_version": "rules-demo-v1"}
    ],
    "linked_execution_ids": ["function:Module1/20261006/Submodule5_08.log:1"],
    "alarm_links": [
      {"incident_id": "alarm:Module1/20261006/Submodule1_08.log:7", "link": "time_only"},
      {"incident_id": "alarm:Module1/20261006/Submodule5_08.log:7", "link": "time_only"}
    ]
  }
}
```

근거(role): trigger 공정 End ABORTED · boundary 공정 Run, FUNCTION9 Run · related 공정 ERROR(`Function aborted (Step 2 …, Submodule5 FUNCTION9)`), `Run ABORTED.`, `ERROR : Sensor Read Error`, FUNCTION9 End ABORTED, 알람 4101/4102의 모듈 로그·SCAMS ACT, 그리고 각 줄의 sequence 중복. 알람 두 건은 Function End 뒤에 기록돼 실행 귀속이 아니라 time_only이며 원인으로 확정하지 않는다.

규모: 하루 규모 합성 로그(`log_generator/generate_day.py` 176MB, PM 1대 206만 줄, 알람 로그 제외. 이 생성기는 -175에서 `generate_site.py --day`로 바뀌었다)에서 후보 43,140개, 계산 8.3초·추가 메모리 최대 217MiB였다(로컬 Python 3.14.0). 42,629개가 공정과 확인된 관계가 없는 Function 중단인데, 멘토 더미 생성기가 Function의 약 13%를 무작위로 ABORTED로 끝내기 때문이다(멘토 더미 성공 세트도 582회 중 77회). 실제 설비의 중단 비율을 모르므로 규칙은 바꾸지 않았다(사용자 결정 2026-10-30). 이 수는 작업당 5,000개 목록 한도를 넘었고, 아래 반복 묶음(-181)으로 686개가 됐다.

## 반복 묶음과 선별 값(-181)

같은 종류가 하루에 수십~수백 번 반복되면 목록이 반복으로 덮이고 작업당 5,000개 한도를 넘는다. 실행기는 범위 밖 제외를 마친 뒤 `group_repeats`로 공정 밖 반복을 한 사건으로 묶는다. 규칙 세부 조정은 5차 멘토링 Q2(실제 Function ABORTED 빈도) 답 뒤에 한다.

| 묶는 것 | 묶음 키 |
| --- | --- |
| `function_aborted` | (규칙, PM, Submodule, Function). 공정과 call로 확인된 Function은 이미 공정 사건에 합쳐져 여기 오지 않는다. Step 아래 Function(-337)은 tier 1이라 묶지 않는다 |
| 공정·Step 밖 `error` | (규칙, PM, 문장 템플릿). 숫자·경로만 다른 문장은 같다(-77과 같은 템플릿) |
| 공정·Step 밖 구조 후보(`subfunction_end_missing`, `orphan_end`, `duplicate_run`, `missing_end`) | (규칙, PM, Submodule, Function) |

- 묶지 않는 것: 실행이 공정·Step인 사건(`process_aborted`, `duration_deviation`, `parameter_out_of_range`, `post_missing`, 공정 쪽 error·구조)은 웨이퍼마다 다르므로 그대로 둔다. `alarm`도 그대로 둔다. 중단 사건의 `alarm_links`가 알람 사건 ID를 가리키기 때문이다.
- 묶인 사건: 가장 이른 발생의 사건 ID·실행·trigger·수치를 쓴다. 다른 발생의 trigger는 related 근거가 된다. 근거는 앞 발생 20개까지만 붙인다. metrics `repeat`에는 `count`·`first_ts`·`last_ts`·`occurrences`(앞 50개의 원래 사건 ID·실행 ID·시각)·`truncated`를 두고, items에 `repeat.count`(count)를 더한다. 나머지 발생의 원문은 실행 조회로 찾는다.
- 선별 값: 모든 사건의 metrics `selection`은 `tier`(1 = 실행이 공정·Step이거나 그 아래(-337 Step 자식 Function 포함), 2 = 그 밖)·`repeat_count`·`rank`다. rank는 (tier, 반복 수가 적은 순, 첫 시각, 사건 ID) 순서의 1부터 번호다. 매번 나는 것은 만성 잡음일 수 있어 드문 것을 앞에 둔다(멘토: 의도적·무의미 알람이 많고 레벨로 위험도를 판단할 수 없음). **목록 API 정렬은 바꾸지 않았다**(근거가 가장 이른 시각순). 화면에서 rank로 정렬할지는 FE가 정한다(사용자 결정 2026-11-03).

측정은 -337(Step 자식 Function) 이전 값이다. Step 아래 Function 사건은 이제 묶지 않으므로 묶은 뒤 수가 늘 수 있다(다시 재지 않음). 측정(멘토 더미 생성기 하루치, -175 이전 `generate_day.py` seed 42, 176MB·206만 줄, 로컬 Windows Python 3.14.0):

| 규칙 | 묶기 전 | 묶은 뒤 |
| --- | ---: | ---: |
| function_aborted | 42,629 | 450 |
| subfunction_end_missing | 174 | 78 |
| orphan_end | 152 | 70 |
| error | 87 | 12 |
| duplicate_run | 67 | 45 |
| process_aborted | 28 | 28 |
| missing_end | 3 | 3 |
| **합계** | **43,140** | **686** |

묶기 0.17초, 사건 하나의 근거 최대 112개(상세 상한 1,000)·metrics 최대 11KB다. rank 1~28은 공정 중단이다. 시나리오를 넣지 않은 현재 `generate_site.py --day` 하루치는 216개(구조 후보만)다.

## 검증

`backend/tests/test_incidents_api.py`는 합성 SQLite 사건으로 AI 전/후, 목적·검증·실패 fallback, 소수초 시각 동률, feedback 불변, 원문 이벤트 링크, 타 작업 404/FK, 관측 품질, 양방향 커서·변경/만료/재기동, 누락 근거·쿼리 수·크기/시간 한도·인증을 검증한다. [Node–Python 브리지 회귀](ELECTRON_BACKEND_BRIDGE.md#기본-실행기를-사용하는-브리지-회귀-검증)는 실제 실행기가 만든 오류 후보의 근거와 사용자 판단을 대조한다.

-192 [실제 사건·AI 근거 연동](INCIDENT_INTEGRATION.md)은 합성 로그를 실제 실행기로 분석해 후보/역할별 근거/metrics와 목록·상세·원문·요청형 AI 근거를 대조한다. dev에 병합됐으며(52854af) 실제 LLM 접속·판단 품질 검증은 별도다.
