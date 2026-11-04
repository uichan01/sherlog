# 에러 사전 저장·조회 API

> 2026-11-02 · S15P31B107-198 · [MR !181](https://lab.ssafy.com/s15-final/S15P31B107/-/merge_requests/181) dev 병합(64dc15c)

DATA [형식 문서](architecture/ERROR_DICTIONARY.md)와 ErrorDictionary 모델을 그대로 사용한다. 별도 사전 원천 작성이나 AI 새 분류 제안(-204), 실제 분석 실행기의 분류 호출·결과 저장은 이 작업의 범위가 아니다.

## HTTP

모든 요청은 기존 로컬 세션·Host·Origin 경계를 적용한다. JSON 외 필드·중복/알 수 없는 쿼리·GET 본문은 422이며 입력 원문을 오류에 되돌리지 않는다. 응답은 Cache-Control: no-store다.

| 메서드·경로 | operationId | 동작 |
| --- | --- | --- |
| POST /api/error-dictionaries | createErrorDictionary | body의 dictionary를 DATA 모델로 strict=True 검증한 뒤 등록. 201, Location 헤더와 저장된 dictionary_version/dictionary 반환 |
| GET /api/error-dictionaries/detail?dictionary_version=dummy-errors-v1 | getErrorDictionary | 같은 원본 객체 조회. 없으면 404 |
| GET /api/error-dictionaries?status=draft&limit=100 | listErrorDictionaries | 버전·이름·상태 요약과 page. status 선택, limit 1~500(기본 100), cursor 선택 |

목록은 이름 BINARY→숫자 버전→버전 ID 순서다. 120초 snapshot 커서는 endpoint/status/limit에 묶인다. 잘못되거나 변조된 커서는 400 INVALID_CURSOR, 만료·재기동·목록 변경은 409 CURSOR_STALE 또는 새 세션 서명 불일치 시 400이다. 한 서비스에서 최대 16개·16MiB의 snapshot을 유지한다. 조회 시간/크기 예산 초과는 503이다.

요청 예시(합성 사전):

```json
{
  "dictionary": {
    "name": "example-errors",
    "version": 1,
    "status": "draft",
    "categories": [{"id": "timeout", "name": "시간 초과", "description": "대기 시간 초과 문장"}],
    "patterns": [{"id": "wait_timeout", "category": "timeout", "kind": "error", "template": "Timeout occurred (<*>ms) - <*>"}]
  }
}
```

응답은 dictionary_version: example-errors-v1과 같은 dictionary 객체다. 실행 가능한 전체 예시는 [dummy_errors.json](../backend/parsing/dictionaries/dummy_errors.json), 기계 계약/생성 타입은 [API_CONTRACT](api/API_CONTRACT.json)·[ENDPOINTS](api/ENDPOINTS.md)·[api-types.ts](../frontend/src/shared/api-types.ts)를 따른다. DATA 문서의 축약 예시에는 생략된 warning 카테고리 참조가 있으므로 그대로 등록용 fixture로 사용하지 않는다.

## 버전·검증·보존

- 같은 name-vN은 상태·내용이 같아도 409 RESOURCE_IN_USE다. 모든 등록은 불변 snapshot이며 PUT/PATCH/DELETE는 제공하지 않는다. 초안을 수정하려면 version을 올린다. 승인된 사전도 원본을 보존한다.
- draft/validated/approved 가져오기는 호출자가 확인한 상태의 명시적 등록이다. 이 API가 표본 검증·승인 판단을 대신하거나 AI 제안을 자동 승인하지 않는다. source: llm은 DATA가 정의한 패턴의 출처이며 승인 자체를 뜻하지 않는다.
- 필수 필드 누락·추가 필드·정수 대신 문자열/불리언/실수·지원하지 않는 상태/kind·중복 category/pattern/alarm ID·없는 category 참조·고정 글자 없는 template는 422다. 패턴 종류별 필드와 ID 규칙은 DATA 검증기를 따른다.
- JSON 객체의 생략 필드·배열 순서·문자열 값/알람 ID를 보존한다. 공백/들여쓰기·객체 키 순서의 바이트 동일성을 보장하는 파일 보관 API는 아니다.
- name-vN과 category/pattern ID의 의미는 버전 간 유지한다. 삭제한 ID를 다른 뜻으로 재사용하지 않는 책임은 사전 작성자에게 있다. BE가 자연어 의미의 동일성을 자동 판정하지 않는다.
- 분석·AI·피드백 테이블을 수정하지 않는다. 새 사전으로 과거 결과를 다시 계산하지 않는다. 분류 소비자는 ErrorReport.dictionary_version과 event_ids 근거를 결과에 고정한다. 제안 상태의 AI 출력은 확정 사전과 구분한다.

## 저장 구조와 이전

v3는 독립 error_dictionary(dictionary_version PK, dictionary_json) 1개 테이블·2개 컬럼을 추가한다. 총 12테이블·99컬럼이며 기존 19 FK·11 인덱스는 그대로다. 최소 JSON/버전 일치를 CHECK, UPDATE/DELETE/동일 ID 재등록을 3개 트리거로 차단한다. 단일 writer 트랜잭션에서 중복 확인과 INSERT를 함께 수행한다.

새 설치는 v3로 생성한다. v2 DB를 앱 시작 시 자동 변경하지 않는다. 앱과 외부 DB 도구를 종료하고 다음 명령으로 **새 백업 폴더**에 DB·설정을 백업/검증한 뒤 이전한다.

```powershell
python -m api.upgrade_results "C:\SHERLOG\results" "C:\SHERLOG\before-v3"
```

명령은 source 잠금을 백업부터 COMMIT까지 유지한다. 전체 v2 DDL/FK/quick_check와 설정을 검증하고 커밋된 WAL 포함 백업을 만든 뒤, BEGIN IMMEDIATE 안에서 추가 DDL·user_version=3·최종 DDL/FK/quick_check를 검증한다. 실패 시 트랜잭션을 롤백하고 검증된 v2 백업을 유지한다. 기존 결과 행과 설정을 변경하지 않는다. 실제 사용자 DB·목표 PC에는 실행하지 않았다. 복구/하위 앱 복귀는 [DB 보존 안내](DB_PRESERVATION.md)를 따른다.

## 로컬 검증

Windows Python 3.14.10에서 공통 API+사전 회귀 55개, 업그레이드+재설치/백업 복구 20개를 통과했다. DATA 합성 Timeout Error의 사전 저장→조회→분류에서 같은 카테고리·파일/행 event_id·Timestamp를 확인했다. 분석/AI/피드백을 포함한 기존 11테이블의 전체 행은 새 사전 버전 등록과 이전 전후에 같았다. API 계약 45개(구현 43개/계획 2개), 계약 회귀 14개, ERD 검증 17개, Windows 번들 경계 8개, TypeScript 검사와 bridge 회귀 16개도 통과했다. ERD SVG/PNG를 다시 생성하고 미리보기를 확인했다. 전체 backend/slow 및 MR CI 결과는 MR에 기록한다. 사용자 실제 DB·설비 로그/목표 PC 실측을 사용한 결과는 아니다.
