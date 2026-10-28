# 공정 타임라인 API

> S15P31B107-74/-75 · Python 3.14.10 · JSON 및 [미니맵·CSV](TIMELINE_EXPORT_API.md) 구현.

`GET /api/jobs/{job_id}/timeline?execution_id={process_id}`는 기존 세션·Host/Origin 검사와 Electron의 고정 `getTimeline` bridge를 사용한다. 결과/타임라인 화면 목업을 실제 API로 전환하거나 -72 복원 엔진/-84 통합 실행기를 구현한 것은 아니다.

## 범위와 근거

같은 작업의 process 하나와 가장 가까운 그 공정에 속하는 자손 이벤트를 읽는다. 다른 process 아래로 넘어가지 않는다. 실행들의 실제 경계와 공정 `metrics_json.metadata_refs`도 포함한다. 공유 참조는 같은 job의 실제 이벤트이며, 소유자가 있으면 현재 공정의 자손이어야 한다. 없는/다른 공정의 참조는 500 `EXECUTION_METADATA_INVALID`다. 단순히 같은 시간에 있다는 이유나 추정 EventLink만으로 공유 이벤트를 추가하지 않는다. 이벤트 ID의 중복은 한 번만 반환한다.

파일 위치·시각·메시지·속성은 저장된 DATA `EventRecord`를 일괄 조인해 복원한다. 원문 파일을 다시 열지 않는다. 파일 삭제 후에도 저장 결과는 조회할 수 있고 원문 열기 결과는 별도 -76 API가 판단한다. process가 아니면 422, 없는/다른 작업의 공정은 404다.

## 필터와 순서

| 입력 | 의미 |
| --- | --- |
| log_type / submodule / level / event_type | 단일 값의 교집합. DATA enum을 유지한다. |
| start / end | 현지 시각 `[start,end)`. 한쪽만 지정할 수 있다. 실제 달력 값·순서를 검사하고 시간대는 붙이지 않는다. |
| near_errors | 기본 false. 오류/알람 앞뒤 각각 15개 이벤트의 합집합과 다른 필터를 교차한다. |
| limit | 기본 100, 1~500. |
| cursor | 같은 job/process·경로·필터·limit·세션 전용 양방향 키셋. |
| anchor_event_id | 그 이벤트부터 시작하는 페이지. cursor와 동시 사용 불가. |

비교 전용 마이크로초 문자열과 `file_id,byte_offset,event_id`로 정렬한다. `.5`와 `.500000`, 정각과 `.000000`은 같은 시각이며 동률은 원문 위치·이벤트 ID로 결정한다. 반환 ts는 원형 그대로다. DB의 NULL ts는 알려진 시각 뒤에 원문 위치순으로 모인다. 기간 필터가 있으면 시각 미상을 기간 안으로 넣지 않으며 `untimed_count=0`이다. 기간이 없으면 같은 필터를 만족한 시각 미상 전체 수다. 저장된 non-NULL ts가 실제 달력 시각이 아니면 정상 순서로 꾸미지 않고 근거 오류로 중단한다. DATA 파서는 읽을 수 없는 시각을 NULL과 parse 사유로 저장한다.

오류는 `level=ERROR` 또는 `event_type=error`, 알람은 `alarm_act/alarm_clr/alarm_rcv`다. near_errors의 이웃은 **필터 적용 전 현재 공정의 통합 이벤트 순서**에서 결정한다. 다른 파일이나 자손, 알려진 시각과 시각 미상 경계를 가로지를 수 있다. 원문 15행과 다르며, 겹친 이웃은 중복 반환하지 않는다. 필터 밖 오류도 주변 문맥을 정하지만 다른 공정의 오류는 영향을 주지 않는다.

`previous_error_event_id/next_error_event_id`는 동일 필터에서 현재 페이지 경계 바깥의 가장 가까운 ERROR를 가리킨다. 알람만 있다는 이유로 ERROR 이동 대상으로 바꾸지 않는다. 빈 페이지이면 둘 다 null이다.

## 페이지와 오류

정방향/역방향 모두 같은 집합·정렬이다. anchor는 처음 항목으로 포함하며 앞 페이지는 anchor 이전으로 이동한다. 필터·공정 범위 밖 anchor는 422, 해당 job에 없는 이벤트는 404, cursor와 동시 사용은 400이다.

HMAC 커서는 timed/untimed 구간과 정확한 위치, 경로/필터 binding, 동결 작업·공정 서명에 묶이며 120초간 유효하다. 변조·다른 조건/세션은 400 `INVALID_CURSOR`, 만료·대상 변경은 409 `CURSOR_STALE`이다. terminal 결과 동결은 기존 저장 계약을 따른다. 진행 중 첫 페이지는 `page.provisional=true`이고 양쪽 cursor를 주지 않는다. anchor도 현재 snapshot의 잠정 결과다.

미선언·중복 쿼리, GET 본문은 422다. 지원하지 않는 Accept는 406 `NOT_ACCEPTABLE`이다. -75에서 [미니맵·CSV](TIMELINE_EXPORT_API.md)를 구현했다. CSV는 terminal만 허용하고 cursor/anchor/limit 없이 같은 필터의 전체를 제한 스트림한다. 이 문서의 페이지/1MiB 규칙은 JSON 조회 기준이며 CSV 수명·행 한도는 -75 문서를 따른다.

## 부하 제한과 검증

기존 DDL·11개 인덱스·DATA DTO를 유지한다. raw ts 인덱스에서 초 후보를 찾고 그 초 안에서만 정확한 키로 정렬한다. 빈 초/날짜는 다음 실제 이벤트로 건너뛰며 깊은 OFFSET이나 전체 공정 선행 정렬을 사용하지 않는다. 시각 미상은 기존 인덱스의 NULL 구간을 키셋으로 읽는다.

near_errors는 작은 배치와 이전 15개·앞선 16개 버퍼로 판단하며 전체 공정/오류 이웃 목록을 메모리에 모으지 않는다. 최종 페이지의 DATA JSON은 한 번의 일괄 조인으로 복원한다. 참고 코드의 scope 10,000개 제한을 사용자 제한으로 옮기지 않는다. 재귀 scope와 모든 SQL/Python 복원에는 요청당 2초, 응답에는 1MiB 한도를 적용한다. 초과 시 503 `QUERY_BUDGET_EXCEEDED`이며 부분 페이지/부분 건수를 성공으로 반환하지 않는다. 조밀한 한 초, 선택도가 낮은 필터·ERROR 탐색·대량 시각 미상 집계는 예산을 넘을 수 있다.

`backend/tests/test_timeline_api.py`는 실제 HTTP/SQLite로 양방향 전체 페이지를 독립 정답과 대조하고 동률·자정·시각 미상·공유/자손·near_errors·anchor·ERROR 이동·보안/입력·만료/변경·예산을 확인한다. 기본 규모 회귀 외에 `SHERLOG_TIMELINE_SCALE=1000000`으로 100만 합성 이벤트를 저장해 동일 필터의 첫/깊은 anchor 및 실제 다음 커서를 실측한다. 실제 설비·목표 PC 성능 보증과 구분한다.

2026-10-28 Windows 개발 PC·Python 3.14.10·실제 DDL/인덱스·같은 process 100만 행(초당 4개)에서 첫 200개 HTTP는 0.633초, 끝 300개 앞 anchor부터의 200개 HTTP는 0.950초였다. 시간 필터를 좁히지 않았고 ERROR 탐색·시각 미상 수·응답 복원을 포함한다. 양쪽 실제 다음 cursor 조회도 통과했다. 따뜻한 로컬 DB의 1회 실험이며 동시 전체 회귀 중 측정했다. 10,005개 자손 시험에서는 재귀 JOIN의 실행 순서를 부모 인덱스로 고정해 참고 코드의 10,000 scope 제한을 이식하지 않았음을 확인한다. 조밀한 한 초와 실제 로그/긴 JSON·cold cache·목표 PC에서는 별도 실측한다.
