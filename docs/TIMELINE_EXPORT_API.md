# 타임라인 미니맵·CSV API

> S15P31B107-75 · Python 3.14.10 · -74 JSON과 동일한 저장 근거·필터를 사용한다.

| 호출 | 결과 |
| --- | --- |
| GET /api/jobs/{job_id}/timeline/overview | TimelineOverview JSON |
| GET /api/jobs/{job_id}/timeline · Accept: application/json | 기존 Timeline 페이지 |
| GET /api/jobs/{job_id}/timeline · Accept: text/csv | terminal 공정의 CSV 스트림 |

기존 세션·Host/Origin·공통 오류 검사를 유지한다. `execution_id`는 같은 작업의 process 하나다. 공정·자손·확인 공유 근거, log_type/submodule/level/event_type·반열린 기간·near_errors 교집합은 [타임라인 JSON](TIMELINE_API.md)과 같다. CSV도 소수 초 동률을 정확히 비교하고 원래 ts를 보존하며 시각 미상은 말미에 둔다.

## 미니맵

시각이 있는 선택 이벤트를 최대 120개의 등폭 반열린 bin으로 집계한다. 시작은 요청 start 또는 첫 선택 시각, 끝은 요청 end 또는 마지막 선택 시각+1마이크로초다. 정수 마이크로초로 경계를 투영해 폭 차이는 최대 1마이크로초이며, 기간보다 많은 bin을 만들지 않는다. 동일 시각만 있으면 1개, 시각 있는 이벤트가 없으면 빈 bins다. 빈 중간 bin도 반환한다. 표시 가능한 마지막 연도를 넘어서는 끝 경계는 422로 범위 축소를 안내한다.

events·errors·alarms는 저장된 선택 집합의 수다. 오류는 level=ERROR 또는 event_type=error, 알람은 alarm_act/alarm_clr/alarm_rcv다. 같은 이벤트가 두 조건을 충족하면 각각의 수에 포함될 수 있다. NULL ts는 bin에 넣지 않고 untimed_count로 분리하며 기간 필터가 있으면 제외한다.

TimelineOverview에 다음 공개 필드를 함께 추가했다.

- coverage: 당시 작업의 source_root별 observed/partial/no_files/unavailable/out_of_scope·실제 ParseStats 또는 null·경고. -73의 동일 DTO를 재사용한다. 필터 결과가 0이거나 bin이 비어 있어도 관측 상태를 함께 판단한다.
- provisional: 진행 중 snapshot이면 true. terminal만 동결 결과로 캐시한다.

coverage는 작업의 관측 문맥이다. 개별 bin의 미관측 구간을 모두 관측했다는 뜻이 아니며, 0은 해당 저장 집합에서 센 이벤트 수다. 관측 불가·부분 관측을 정상/알람 0건으로 바꾸지 않는다.

범위·시각 집계는 메시지/원문을 읽지 않는 SQL 집계다. 공정·자손·공유 근거의 시각 범위에서 bin을 집계하고, 시각 미상은 별도의 NULL 인덱스 범위에서 센다. 소수 초를 부동소수 epoch로 반올림하지 않는다. 일반 범위는 정수 초와 소수 부분을 따로 계산하고, 64비트 곱셈 범위를 넘는 연도 범위는 균형 비교식으로 집계한다. near_errors는 기존의 제한 버퍼 조회를 재사용하며 전체 이벤트 목록을 메모리에 모으지 않는다. 요청당 2초·응답 1MiB 초과는 503 QUERY_BUDGET_EXCEEDED다. 기존 v3 대용량 결과 실측은 [공정 탐색 검증](TIMELINE_API.md#대용량-작업의-공정-탐색)을 참고한다.

terminal 캐시는 job/process·정규화 필터·당시 작업/공정 서명에 묶인 16항목/8MiB LRU다. 반환값은 복사하고 hit도 작업 존재·공정 범위를 재확인한다. 진행 중은 캐시하지 않으며 AI/feedback을 코드 집계에 섞지 않는다. FE는 공정/필터 변경 때 호출하고 목록 스크롤·진행률 poll마다 다시 집계하지 않는다.

## CSV

완료·실패·취소된 terminal만 허용한다. 진행 중은 409 JOB_NOT_TERMINAL이다. CSV에는 cursor/anchor_event_id/limit를 보내지 않는다(422). 같은 필터의 전체를 내보내며 페이지 크기를 전체 한도로 사용하지 않는다.

응답 헤더를 보내기 전에 최대 100001개의 선택 키를 검사한다. 100000행을 넘으면 JSON 오류 413 EXPORT_TOO_LARGE이며 CSV 헤더/일부 파일을 먼저 보내지 않는다. 첫 배치도 전송 전에 준비해 초기 오류를 정상 오류 응답으로 반환한다. 한도 검사는 원문·전체 CSV를 메모리에 만들지 않는다. 이 준비와 각 읽기 배치도 2초 예산을 적용한다.

UTF-8 BOM·CRLF·고정 컬럼은 다음과 같다.

```text
job_id,event_id,source_root,source_file,line_no,ts,event_type,level,message
```

쉼표·따옴표·개행은 CSV 인용 규칙으로 처리한다. =,+,-,@로 시작하거나 공백 뒤 그런 문자가 오는 텍스트·탭/개행으로 시작하는 텍스트는 export에서만 작은따옴표를 앞에 붙인다. 저장 메시지·속성·원문은 수정하지 않는다. NULL은 빈 셀, line_no는 원래 정수다. 응답은 text/csv; charset=utf-8 및 attachment; filename="sherlog-timeline.csv"다.

준비 전에 공통 Database writer에서 작업별 lease를 획득한다. writer 대기는 최대 5초이며 초과하면 503 DB_BUSY이고, 취소된 획득이 나중에 lease를 남기지 않는다. writer 연결의 임시 트리거가 같은 작업의 analysis_job/log_file/parsed_event/execution 추가·변경·삭제를 DB_JOB_IN_USE(409)로 막아 스트림의 동결 근거를 보호한다. 다른 작업, 후속 AI/feedback 쓰기는 계속 가능하다. 임시 트리거는 연결 종료 시 사라지고 배포 schema.sql·11테이블/97컬럼·인덱스·user_version은 유지한다. 후속 -86 삭제도 공통 writer를 사용한다.

최대 1024개 키/근거의 배치마다 read snapshot·cursor를 닫고 그 뒤에 네트워크로 보낸다. 전송을 기다리는 동안 DB read/쓰기 트랜잭션을 유지하지 않으므로 긴 WAL read를 만들지 않는다. 전체 CSV·원문을 캐시하지 않는다. 동시에 2개, 준비/전송을 포함해 120초까지 허용한다. 느린 수신자·중단·배치 실패·종료·응답이 소비되지 않은 경우도 lease·배치·타이머를 정리한다.

전송이 시작된 뒤 오류/시간 초과가 생기면 연결을 중단하고 정리한다. 이미 시작한 200 응답을 413/JSON으로 바꾸거나 정상 완료한 파일로 처리하지 않는다. 네이티브 다운로드 호출자는 전송 중단을 실패로 처리해야 한다.

Electron 고정 JSON bridge에 getTimelineOverview를 추가했다(25개 구현 operationId). CSV는 네이티브 HTTP 스트리밍 인터페이스이며 renderer에 범용 URL/헤더 호출을 노출하지 않는다. FE의 파일 저장 IPC/버튼 연결과 실제 화면 전환은 후속이다. 이 작업은 실제 -72 복원/-84 실행기나 설비 분석 완료를 뜻하지 않는다.

## 검증

`backend/tests/test_timeline_exports_api.py`는 독립 정답으로 JSON/미니맵/CSV의 집합·순서를 대조한다. 0/1/120 bin·소수 초/연도 경계·시각 미상·관측 품질·캐시, 실제 100000/100001행, CSV 인용/수식 방지, 실제 writer 삭제/변경 경합, 중단·느린 수신자·실패/종료·미소비 응답 만료를 검사한다. 중단된 전송은 200 뒤 413을 내보내지 않으며 배치 사이 writer 커밋/checkpoint가 완료됨을 확인한다.

2026-10-28 개발 Windows·Python 3.14.10에서 10만 합성 이벤트(1ms 간격)의 미니맵 첫 HTTP는 약 0.307초, 캐시 HTTP는 약 0.010초였다. 실제 DDL·SQLite·따뜻한 로컬 DB의 1회 실험이며 실제 설비/목표 PC 성능 보증은 아니다. `SHERLOG_OVERVIEW_SCALE=100000`으로 재현하며 선택도가 낮은 범위·더 큰 집계는 예산 초과 시 필터 축소가 필요할 수 있다.
