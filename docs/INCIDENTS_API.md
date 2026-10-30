# 사건 목록·상세 API (-78)

2026-10-28 · Python 3.14.10 · 최신 dev 24f0f68 기준. 저장된 사건을 조회하는 BE 1 기능이며 후보 생성(-77), AI 요청·인용 검증(-79/-85), 실제 분석 실행(-84)은 별도다. 합성 저장 데이터를 실제 엔진 결과로 표시하지 않는다.

## 호출과 응답

- `GET /api/jobs/{job_id}/incidents`: `listIncidents`, `IncidentSummaryPage`.
- `GET /api/jobs/{job_id}/incidents/{incident_id}`: `getIncident`, `IncidentDetail`.

두 API는 기존 세션·Host·Origin 검사를 따르고 `Cache-Control: no-store`를 반환한다. Electron에는 JSON 전용 고정 연산으로 추가했다. UI 화면을 실 API로 전환하는 작업은 후속이다. 정확한 DTO와 예시는 [계약](api/API_CONTRACT.json), [예시](api/EXAMPLES.json), [생성 목록](api/ENDPOINTS.md)을 따른다.

목록은 `execution_id`, `candidate_type`, `classification`, `limit`(기본 100, 최대 500), `cursor`를 받는다. 실행 필터는 해당 실행에 직접 귀속된 사건에 적용하며 자손으로 확장하지 않는다. 다른 작업의 실행·사건 또는 없는 작업은 404다. 알 수 없는 쿼리, 중복 쿼리, GET 본문, 빈 ID, 잘못된 enum·limit는 422다. 미분류는 응답의 `null`이며 `classification=null` 문자열 필터는 받지 않는다.

목록은 수치 근거·AI 원문·feedback·원문 이벤트 전체를 중첩하지 않는다. `items`와 `page`에 **`coverage`를 추가**해 빈 후보 결과를 관측 정상으로 해석하지 않도록 했다. 기존 작업 요약·미니맵과 같은 observed/partial/no_files/unavailable/out_of_scope 규칙을 사용한다. 진행 중 작업은 `page.provisional=true`, 이동 커서 없음이다. 최종 분류가 없거나 목록이 비어 있어도 정상·원인 확정 표시를 새로 만들지 않는다.

제목은 `candidate_type: 대표 근거 message`로 만들며 메시지는 최대 500자로 제한한다. trigger를 우선하고 여러 근거면 event_id·role 순으로 대표를 고른다. trigger가 없는 사건도 실제 boundary 등 근거에서 제목을 파생한다. start_ts/end_ts는 같은 사건 근거의 실제 시각 최솟값·최댓값이며 시각이 모두 없으면 둘 다 null이다. 단일 시각이면 두 값이 같다. 목록은 최초 근거 시각 오름차순, 같은 시각은 incident_id 순이며 시각 미상은 마지막이다. 응답의 로그 시각 원형은 보존한다.

상세는 `incident.metrics`, 기존 `feedback`, 역할별 `evidence.record`와 `latest_analysis_id`를 제공한다. EventRecord는 기존 `/event` API와 같은 DATA ParsedEvent이며 파일명·행 번호·시각·event_id로 `/event`와 `/source`에 이동할 수 있다. 원본 파일을 새로 읽지 않아 파일이 없어도 저장 근거 조회는 가능하다. 원문 파일의 실제 열기는 기존 source API의 변경·크기·경로 검사를 따른다. 근거 없는 사건은 500 `INCIDENT_EVIDENCE_INVALID`이며 성공한 빈 근거 배열로 숨기지 않는다.

## 코드·AI·사용자 판단

코드는 candidate_type과 metrics를 제공한다. AI 최종 분류는 같은 job/incident의 `completed`, purpose=`selection` 또는 `selection_and_explanation`, validation_json의 `schema="passed"`와 `citations="passed"`, 알려진 4분류가 모두 있는 응답에서 선택한다. 정규화한 UTC requested_at 내림차순, 같은 시각이면 analysis_id 내림차순이다. `classification_analysis_id`는 선택한 분류의 출처다.

요청 전·설명 전용 성공·실패·취소·진행 중·검증 누락/실패는 새 최종 분류가 아니다. 최신 실패가 과거 검증 성공을 가리지 않는다. 상세의 `latest_analysis_id`는 목적·상태와 관계없이 가장 최근 요청이므로 분류 출처와 다를 수 있다. 제공 모델의 응답 스키마·실제 인용·수치·의미 검증은 -79/-85가 저장 전에 수행할 책임이다. 이번 읽기 API는 저장된 검증 보고서를 조회하며 모델 호출이나 문장 의미 검증을 수행하지 않는다.

조회 API는 feedback을 저장된 순서대로 읽으며 사용자 classification_override를 AI 원본 classification에 덮어쓰지 않는다. -90의 [사용자 판단 API](FEEDBACK_API.md)는 terminal 결과의 append·유효한 AI 참조·서버 시각/수정 전후 값·동시 요청·연속 동일 요청의 재시도를 처리한다. 저장된 feedback이 DTO를 위반하면 상세는 500이고 목록은 그 이력을 읽지 않는다. 상세는 매번 DB에서 현재 판단을 읽으며 feedback만 바뀌면 AI 요약 목록 cursor와 코드 캐시는 유지한다.

## 일관성·조회 예산

한 요청은 하나의 짧은 SQLite 읽기 snapshot을 사용한다. 모든 조인은 복합 job 키를 포함하고 목록의 DB 호출 수는 후보 개수에 비례해 증가하지 않는다. 후보별 SQL 하위 조회는 기존 사건/AI 인덱스를 사용한다. AI input/response 전체, metrics/feedback은 목록으로 읽지 않는다. 스키마·테이블·영구 인덱스는 변경하지 않았다.

목록은 작업당 최대 5,000개 후보 요약을 제한적으로 투영·정렬한다. 모든 후보의 요약·선택된 분류·작업/coverage에 대한 digest를 커서에 서명해 포함한다. 다음 페이지 사이 후보 삽입·삭제, 근거 범위·대표 제목·분류 선택이 바뀌면 409 `CURSOR_STALE`로 처음부터 다시 조회한다. 필터·limit·경로가 다르거나 변조·다른 앱 세션 커서는 400 `INVALID_CURSOR`다. 유효 시간은 120초다. 같은 DB를 읽는 동안의 snapshot은 일관되며 종료 작업의 오래된 분류를 캐시하지 않는다.

SQLite/Python 조회 기한 2초, 직렬화 응답 1 MiB, 상세 근거 최대 1,000개를 적용한다. 상세 JSON·이벤트 본문의 크기를 수화 전에 확인하고 최종 응답 크기도 검사한다. 한도 초과는 재시도 가능한 503 `QUERY_BUDGET_EXCEEDED`다. 상세는 선택한 사건만 투영하므로 다른 사건의 대용량·손상 데이터가 상세 조회를 막지 않는다. 작업당 5,000개 초과는 목록 필터와 관계없이 실패한다. 더 큰 실제 규모가 필요하면 별도 서버 정렬/변경 버전 설계를 검증해야 한다.

## 검증

`backend/tests/test_incidents_api.py`는 합성 SQLite 사건으로 AI 전/후, 목적·검증·실패 fallback, 소수초 시각 동률, feedback 불변, 원문 이벤트 링크, 타 작업 404/FK, 관측 품질, 양방향 커서·변경/만료/재기동, 누락 근거·쿼리 수·크기/시간 한도·인증을 검증한다. `frontend/tests/seed-packaged-source.py`는 Windows 번들 bridge 테스트에 저장 후보 하나를 주입하며 실제 후보 생성 엔진을 대신하지 않는다. 최종 실행 수치와 CI 결과는 연결한 MR/Jira 기록에 남긴다.
