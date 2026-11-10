# SHERLOG 저장·조회 정합성 규칙

> 기준: [테이블 정의서](TABLE_DEFINITIONS.md) · 검토일: 2026-10-26

컬럼·FK를 추가하지 않고 11개 테이블·97개 컬럼으로 기능을 구현하는 규칙이다. 아래 JSON 내부 키와 BE 검증은 **구현 계약안**이며 기존 DATA 출력 형식의 변경이나 BE 구현 완료를 뜻하지 않는다. 재현 코드는 [review_erd.py](../../scripts/review_erd.py)에 있다.

## 1. 원문 시각을 보존하면서 정확하게 비교한다

DATA의 `ts`는 저장·응답 모두 원래 문자열을 유지한다. `.5`와 `.500000`, 정각과 `.000000`은 같은 시각이다. 문자열의 순서는 시각의 대소를 대체로 보존하지만 같은 시각의 서로 다른 표현까지 동등하게 처리하지 못한다. 예를 들어 `ts >= '2026-10-06T23:59:59.500000'`은 같은 시각인 `.5` 행을 제외한다.

비교할 때만 아래 키를 계산한다. 입력은 DATA 계약의 `YYYY-MM-DDTHH:MM:SS`와 선택적 소수 1~6자리로 검증한다. NULL·형식 오류는 시각 미상으로 분리하고 기간 계산에 넣지 않는다.

```sql
substr(ts, 1, 19) || '.' || substr(substr(ts, 21) || '000000', 1, 6)
```

초 단위 문자열로 인덱스에서 후보를 좁힌 뒤 정확한 키로 필터링·정렬한다. `coarse_start`는 시작 초, `coarse_end`는 종료 초의 다음 초이며, 실제 반열린 구간 `[start_key, end_key)`은 소수 6자리의 비교 전용 파라미터다. 자정의 다음 초·다음 날짜는 날짜 연산으로 계산한다.

```sql
WITH candidates AS (
    SELECT e.*,
           substr(e.ts, 1, 19) || '.' ||
           substr(substr(e.ts, 21) || '000000', 1, 6) AS time_key
    FROM parsed_event AS e
    WHERE e.job_id = :job_id
      AND e.ts >= :coarse_start AND e.ts < :coarse_end
)
SELECT event_id, ts, message, file_id, byte_offset, time_key
FROM candidates
WHERE time_key >= :start_key AND time_key < :end_key
ORDER BY time_key, file_id, byte_offset, event_id
LIMIT :page_size;
```

커서는 `(time_key, file_id, byte_offset, event_id)`를 사용하고 같은 조건·정렬의 마지막 튜플 다음부터 읽는다. raw `ts`만으로 동등 시각을 나누거나 페이지를 건너뛰지 않는다. 반환하는 `ts`와 표시값은 원래 문자열이다. 비교 키는 파생 조회값으로 DB에 저장하지 않는다.

시간 차이는 Python에서 날짜·시·분·초·소수 부분을 파싱해 정수 마이크로초로 계산한다. 로컬 로그 시각에 임의의 시간대를 붙이거나 부동소수 epoch로 변환하지 않는다. 마이크로초 비교에 SQLite 날짜 함수의 소수 초 반올림 결과를 사용하지 않는다. SQLite 날짜 함수의 지원 정밀도는 [공식 문서](https://www.sqlite.org/lang_datefunc.html)를 참고한다.

## 2. 실행 속성은 확인한 이벤트에서만 복원한다

통합 조회의 시간순과 구조 복원을 위한 원문 파일 위치는 다른 정보다. 사용자가 수락한 [D01 기준](../requirements/DOMAIN_DECISIONS.md#3-d01-시각-비교와-구조-복원)은 원문순 구조 복원·조회 시간순·역전 경고·음수 시간 null을 구분한다. 교차 파일은 같은 논리 흐름의 연속성과 유일한 실행 근거가 있을 때만 연결한다. 이 기준은 조회 키를 바꾸거나 실제 -18/-19 엔진이 구현됐다는 뜻이 아니다.

이름·레시피·LOT·웨이퍼·슬롯·서브모듈의 복사 컬럼을 없앤 만큼 조회가 시작 이벤트 하나에만 의존하면 안 된다.

1. 조회 대상에서 부모를 따라 가장 가까운 실제 `process` 실행을 찾는다. 부모 순환·다른 작업 참조는 허용하지 않는다.
2. 공정의 시작·종료 이벤트와 공정에 직접 귀속된 메타데이터 이벤트에서 고정 attrs 키를 읽는다. Step/Function/Subfunction의 이름은 해당 실행의 실제 경계 근거에서 읽는다.
3. 공정 밖의 공유 줄이나 자손에 귀속된 별도 메타데이터를 사용해야 하면 BE 2가 같은 작업·공정의 근거임을 검증한 이벤트 ID를 `execution.metrics_json.metadata_refs`에 남긴다. 문자열 값 자체를 복사하지 않는다. 모든 자손의 attrs를 일괄 합산하지 않는다.
4. 같은 값이 여러 근거에 있으면 하나의 확인값으로 응답한다. 없으면 `missing`, 서로 다른 값이 있으면 `conflict`와 근거를 응답한다. 첫 값·마지막 값을 임의로 고르지 않는다. 근거 자체를 바꾸어야 하는 재분석은 새 작업이다.
5. 레시피 미기록·충돌, 공정 유형 충돌, 프로파일 불일치이면 자동 정상 기준 적용·학습을 중단하고 비교 불가 사유를 보여 준다. POST 웨이퍼 미기록은 그대로 남기며 확인된 `wafer_run_id` 관계와 원문 값은 구분한다.

고정 키는 `lot`, `pj`, `recipe`, `wafer`, `slot`, `step_no`, `step_name`, `subfunction`, `alarm_id`다. `lot`→LOT 표시, `wafer`→웨이퍼 표시, `slot`→슬롯 표시, `recipe`→레시피 표시이며 별도 저장 열로 복제하지 않는다. `execution.step_no`만 기존 합의대로 정수로 확인해 보존하고 `ordinal`은 관측 순서를 유지한다.

최초 검토에서 더미 프로파일의 별도 `wafer id :` 규칙이 `attrs.wafer_id`를 생성하는 불일치를 발견했다. 최신 dev의 S15P31B107-50에서 해당 그룹이 고정 키 `wafer`로 수정됐고 검증기도 고정 attrs를 확인한다. 이후 10-29 멘토 답(공정 시작 줄의 `LOT.A03`이 공정의 기준값이고 `A03`은 로드 포트와 챔버 번호, `wafer id`는 부가 정보. 10-30 다시 확인, S15P31B107-150)에 따라 S15P31B107-143(기본 프로파일 v6)에서 이 줄의 값을 고정 키가 아닌 `wafer_id`로 다시 뗐다. 공정의 `wafer`는 공정 시작 줄의 값 하나이며, 현재 개발은 이 계약을 따른다. 과거 작업의 attrs는 소급 수정하거나 출처 없이 별칭을 바꾸지 않는다.

## 3. 미관측·실패와 실제 0건을 구분한다

파일별 통계는 기존 `log_file.parse_stats_json`에 다음처럼 저장한다. DATA `ParseStats`의 필드명은 유지하며 같은 행의 `source_root`, `source_file`만 저장 중복을 피하고 DATA 응답 재구성 시 조인한다.

```json
{
  "state": "parsed",
  "stats": {
    "ok": 10,
    "partial": 1,
    "unparsed": 0,
    "unparsed_reasons": {"line_incomplete": 1},
    "rule_hits": {"process_run": 1},
    "elapsed_ms": 4.2
  },
  "error": null
}
```

`state`는 `pending`, `parsed`, `failed`, `cancelled`다. 실패·취소·아직 반환되지 않은 통계는 `stats: null`로 두고 실제로 센 0과 구분한다. 처리 전 기본 `{}`는 미관측이며 완료 트랜잭션에서 처리 상태를 확정한다. 실패가 있어도 DATA가 유효한 부분 통계를 제공했다면 해당 값과 실패 상태를 함께 보존하되 전체 파일 관측으로 표시하지 않는다. `ok + partial + unparsed`는 읽어 반환한 통계이며, 미완성 줄·②에서 남긴 이벤트 수와 `line_count`를 같다고 가정하지 않는다.

루트 접근 실패처럼 파일 행 자체가 없는 문제는 `analysis_job.error_json`에 남긴다.

```json
{
  "issues": [
    {"stage": "catalog", "source_root": "alarm", "code": "permission_denied", "message": "지정한 알람 루트를 읽을 수 없음"}
  ]
}
```

`completed`는 선택 범위의 처리가 종료되었다는 뜻이며, 일부 루트 실패 경고가 공존할 수 있다. BE 1은 모든 선택 루트의 열거·처리 결과를 확정한 뒤 완료한다. 성공적으로 열거한 선택 루트에 대상 파일이 없으면 ‘파일 없음’, 파일을 읽어 알람이 없으면 ‘관측된 알람 0건’, 접근 실패는 ‘관측 불가’로 구분한다. 선택하지 않은 알람 루트는 ‘분석 범위 밖’이다. 경고를 파일 수·합계의 복사 JSON으로 대체하지 않는다.

## 4. JSON을 컬럼 중복의 우회 저장소로 쓰지 않는다

| 저장 위치 | 보존할 독립 정보 | 넣지 않을 복사값 |
| --- | --- | --- |
| profile_json | 실행할 DATA ParsingProfile 원본 | 별도 name·version·status 열을 다시 만들지 않음 |
| generation_json | 후보 생성 요청의 출처·모델·샘플 참조·제안 이유 | 현재 profile_json 전체의 반복 사본 |
| config_json | 접수 시점 설비 식별번호·PM 이름, 루트 경로·출처·선택 범위·탐지 정책 버전 | module_id·target_date·profile_version·진행률 |
| parse_stats_json | 파일 처리 상태·실제 ParseStats·실패 | 같은 행의 경로·크기·오프셋·행 수, 작업 합계 |
| execution.metrics_json | 경계 선택·계산 방법·규칙 버전·메타데이터 근거 ID | 원문 이름·recipe·LOT·wafer·시각·상태·단순 시간 차이 |
| normal_baseline.metrics_json | 버전별 통계·사용자가 정한 범위·단위·항목별 sample_refs | 학습 실행 전체·원문 파라미터 값의 반복 배열 |
| incident.metrics_json | 당시 탐지 규칙 버전·판정 근거·정책상 판정값 | 제목·원문 시각·조회만으로 구할 반복 횟수 |
| ai_analysis.input_json | 실제 전송한 제한된 요청 스냅샷 | DB 조회 편의용 전체 로그·전체 실행 트리 |
| ai_analysis.response_json | 실제 응답·classification·제공된 usage | 같은 분류·모델·토큰 수를 별도 컬럼에 반복 |
| validation_json | 검사 항목·결과·실패 참조 | 검사한 입력·응답 전체의 반복 사본 |

정상 기준의 통계·허용 범위, 당시 규칙의 판정 결과, 실제 AI 요청 스냅샷은 이력 재현을 위해 보존하는 별도 결과다. ‘다시 계산할 수 있다’는 이유만으로 사용자가 승인한 기준이나 당시 AI 입력을 없애지 않는다. 반대로 원문 이름·시각·단순 차이는 불변 근거로 정확히 재계산할 수 있으므로 복사하지 않는다. 규칙 버전은 설정과 연결하고 변경 가능한 현재 코드로 과거 판단을 조용히 바꾸지 않는다.

baseline_execution은 **공정 단위**의 학습 포함·제외 관계다. 기준 metrics의 `sample_refs`는 **개별 항목**에 실제 사용한 이벤트·실행 참조의 부분집합이다. 예를 들어 공정은 포함됐지만 pressure 결측이면 그 항목 표본에서는 빠질 수 있으므로 두 저장 위치는 중복 관계가 아니다. sample_refs는 포함된 학습 공정 또는 그 실제 자손의 근거에만 연결하고 FK가 없는 JSON 참조는 BE가 별도 검증한다.

## 5. 트랜잭션 확정 전 검사

| 책임 | 반드시 검사할 내용 |
| --- | --- |
| BE 1 | 연결마다 foreign_keys=ON, DATA 모델·ID 형식·JSON 스키마, 같은 파일 경로 유일성, 0≤read_offset≤size_bytes, line_count≥0, 진행률 범위 |
| BE 1 | 승인 프로파일만 작업 사용, 사용된 승인 규칙 불변, 프로파일 ID와 원본 name/version 일치, 종료 상태와 finished_at 일치 |
| BE 1 | 완료·실패·취소 결과의 원문·설정·실행 동결, 후속 AI·피드백만 허용. 진행 중 데이터의 재읽기·이전 작업 복사 금지 |
| BE 2 | 실행 부모 순환 금지, 실제 관측 계층·Step 번호, 시작/종료 유형·공정 유형·시간 순서 일치, 범위 잘림·고아 End·경계 계산 구분 |
| BE 2 | wafer_run_id는 확인한 세트만 사용, 같은 작업에서 PROC·POST 최대 하나씩, 추정 웨이퍼 ID 생성 금지 |
| BE 2 | 학습은 완료된 process, 적용·학습 기준은 같은 PM·recipe·process_type·profile_version, 기준 버전·통계 불변 |
| BE 2 | 사건 근거 최소 1개, 이벤트 연결 자기 참조 금지·duplicate 방향 정규화, 추정 관계와 확인 관계 분리 |
| AI·BE | 인용이 같은 사건 근거 또는 적용 기준의 실제 포함 표본인지 확인, 파일·행·시각·수치 검증, 실패 응답을 완료 결과로 노출하지 않음 |

FK는 존재와 같은 작업 참조를 보장하지만 부모 순환·같은 레시피·완료 동결까지 보장하지 않는다. 새 [SQLite 초기 DDL](../../backend/storage/schema.sql)은 부모 순환과 승인 규칙·기준 행의 덮어쓰기를 트리거로 차단하고 타입·JSON 형태·행 상태를 CHECK로 검사한다. 그 밖의 업무 검증과 동결을 실제 Repository에 붙이는 작업은 남아 있다. 구체적인 SQL/BE 책임은 [SQLite 적용 안내](SQLITE_SCHEMA.md)를 따른다. SQLite 외래 키 동작과 NULL 복합 FK 조건은 [공식 문서](https://www.sqlite.org/foreignkeys.html)를 따른다.

## 6. 저장과 삭제 순서

이벤트를 execution_id=NULL로 저장 → 실행과 실제 경계 FK 저장 → 이벤트 귀속 갱신 순서로 처리한다. 원본 파일은 작업당 한 번 읽고, 파일 결과를 받은 즉시 배치 저장해 하루치 이벤트를 메모리에 모으지 않는다.

삭제는 학습·설정 참조와 진행 중 요청을 먼저 확인한다. 작업·AI 처리 중이면 취소·종료를 확정한다. 학습 표본으로 쓰인 작업은 보존한다. 삭제 가능하면 한 트랜잭션에서 AI 요청·사건 근거·이벤트 연결 → 사건 → 이벤트 귀속 NULL 및 실행 시작·종료·부모 NULL → 실행 → 이벤트 → 파일 → 작업 순서로 삭제한다. 실패하면 전체 롤백한다. 파일별 삭제를 위해 FK를 잠시 끄지 않는다.

## 7. 검증 범위

`python scripts/review_erd.py`는 정의서에서 11개 테이블·19개 FK·2개 UNIQUE·11개 인덱스를 읽어 메모리 SQLite에 만들고, 같은 작업 참조·소수 초 경계·메타데이터 누락/충돌·정상 기준 범위·부모 순환·학습 보존·삭제 순서를 검증한다. 검증 함수는 이 문서의 규칙을 재현하는 참고 구현이며 운영 Repository나 API는 아니다.

`python scripts/review_erd.py --benchmark-events 2000000`은 별도 임시 DB에 합성 이벤트를 저장하고 제한된 타임라인 조회를 측정한다. 장비 로그를 읽거나 사용자 DB를 변경하지 않는다. 성능 결과와 조건은 [설계 검토](ERD_REVIEW.md)에 기록한다.

위 실험은 검토용 DDL·1초 후보 조회다. 실제 배포 DDL의 200만 이벤트·공정 전체 정렬/첫·깊은 페이지 비교는 [개발 준비·성능 검토](../api/DEVELOPMENT_REVIEW.md)를 따른다. [제한 조회 참고 코드](../../scripts/api_query_reference.py)는 동일 시각 표현·자정·빈 기간을 포함한 정방향 키셋 조회를 재현한다. 전체 필터/미니맵/HTTP 성능까지 검증한 구현은 아니다.

실제 배포할 SQLite 생성 SQL 자체의 검증은 [backend/tests/test_sqlite_schema.py](../../backend/tests/test_sqlite_schema.py)가 수행한다. 위 설계 검토용 생성기와 구분하며 실행 명령과 결과는 [SQLite 안내](SQLITE_SCHEMA.md)를 따른다.
