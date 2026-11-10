# 이벤트 상세와 근거 원문 조회

> 2026-10-27 · S15P31B107-76 · BE 1 이어진 · dev 병합(1bd6597)

| API | 결과 |
| --- | --- |
| `GET /api/jobs/{job_id}/event?event_id=…` | `EventDetail`: DATA `ParsedEvent` 원형과 BE 작업/파일/실행 ID, 들어오고 나가는 연결 관계 |
| `GET /api/jobs/{job_id}/source?event_id=…&before=15&after=15` | `SourceExcerpt`: 원문 행 번호·내용·대상 표시, 파일 추가 상태와 문맥 생략 방향 |

`event_id`는 URL 인코딩한 쿼리로 전달한다. 예: `Module1/20261006/sequence.log:12`. `/`와 `:`를 보존하며 마지막 `:` 뒤에서만 행 번호를 복원한다. 앞뒤 행 수는 각각 0~15, 생략하면 각각 15다. 중복/알 수 없는 쿼리, 비정수 행 수, GET 본문은 422다. 세션·Host·Origin과 공통 오류 규칙을 적용하고 성공 응답은 `Cache-Control: no-store`다. 임의 파일 경로를 받지 않는다.

## -338 양방향 원문 커서 (2026-11-06 로컬 검증, dev 미병합)

최초 요청은 기존처럼 `event_id`와 앞뒤 최대 15행을 사용한다. 응답의 선택적 `before_cursor`·`after_cursor`를 같은 작업·원래 이벤트의 `cursor` 쿼리로 보내면 그 방향의 물리 행 최대 15개를 이어 읽는다. 커서와 명시적 `before/after`를 함께 보내면 422다. 처음/저장 당시 EOF의 해당 커서는 null이며, 기존 `truncated_before/after`는 바이트 예산으로 생략됐다는 의미를 유지한다.

커서는 서버 프로세스의 임의 키로 서명하고 작업·원래 이벤트·저장 파일 메타데이터에 묶는다. 유효 기간은 10분이며 새 페이지마다 새 커서를 발급한다. 변조·잘못된 형식은 `400 INVALID_CURSOR`, 만료·다른 이벤트/snapshot은 `409 CURSOR_STALE`다. 서버 재시작 시 최초 문맥을 다시 조회한다. 임의 경로·바이트 위치를 클라이언트 입력으로 받지 않는다. 매 페이지 기존 경로·파일 변경 검증을 다시 하고 저장 크기 밖으로 나가지 않는다. 페이지당 원본 바이트 최대 1MiB이며 다음 물리 행이 예산보다 커서 진행할 수 없으면 413으로 끝낸다.

`backend/tests/test_events_api.py`·`test_source_paging.py` 45개가 통과했다. 추가 테스트는 UTF-8/BOM/CP949, CRLF/LF와 저장 EOF, 양방향 연속 행·변조·이벤트 경계·만료·파일 변경을 실제 격리 HTTP/SQLite/작업자로 검증한다. 기존 호출의 앞뒤 행 수와 이벤트 DTO·DB 구조는 변경하지 않는다.

## 저장 결과와 원문의 분리 (기존 정책)

이벤트 상세는 하나의 짧은 읽기 snapshot에서 같은 `job_id`의 이벤트·파일·프로파일 버전·양방향 관계를 조회한다. `args_json`, `params_json`, `attrs_json`은 DATA 필드로 복원하며 소수 초·메시지·실행 귀속을 바꾸지 않는다. 관계의 `confirmed/inferred`와 원래 방향을 유지한다. 원문 파일을 열거나 AI를 호출하지 않는다.

원문은 작업 `config_json.roots[source_root].path_template`의 DATA `root_dir`와 저장된 상대 파일명을 결합한다. 현재 설정을 수정해도 과거 작업의 원문 위치는 바뀌지 않는다. 다른 작업의 이벤트는 404다. 원문 삭제·권한 오류가 있어도 이벤트 상세를 조회할 수 있으며 기존 AI 저장 결과도 변경하지 않는다. AI 결과 조회 자체는 별도 후속 API다.

## 경로·변경 확인

- 실제 경로가 등록 루트 안에 있는지 확인한다. 절대 경로·상위 이동·Windows 드라이브/UNC·대체 데이터 스트림(ADS)을 거부한다. Windows는 열린 파일 핸들의 최종 경로도 확인해 junction 변경으로 외부 파일을 여는 경우를 차단한다.
- 파일/기준 폴더 없음은 `410 SOURCE_MISSING`, 접근 거부는 `403 SOURCE_ACCESS_DENIED`다. 오류 본문에 실제 경로·원시 예외·로그를 넣지 않는다.
- 저장 크기보다 감소하거나 같은 크기에서 mtime이 달라지면 `409 SOURCE_CHANGED`다. 읽기 전후 파일 핸들·현재 경로·크기·수정 시각도 확인한다.
- 커졌으면 `state=appended`로 반환하고 저장된 `size_bytes`까지만 읽는다. 당시 마지막 `line_incomplete` 행을 이후 바이트로 연장하지 않는다. 해시는 만들지 않는다. 크기 증가와 함께 앞부분까지 수정된 경우의 검출은 기존 append-only 가정 밖이다.

## 읽기 한도와 작업자

저장 `byte_offset`부터 8KiB 블록으로 대상 행과 뒤쪽 문맥을 읽고, 앞쪽은 같은 위치에서 역방향으로 읽는다. 파일 처음부터 행을 세지 않는다. 대상 행은 개행 포함 원본 바이트 최대 64KiB이며 초과하면 `413 SOURCE_LINE_TOO_LARGE`다. 전체 반환 행의 원본 바이트 합은 1MiB 이하다. 앞쪽 문맥을 먼저 확보하고 남은 예산에서 뒤쪽을 읽는다.

문맥은 중간에서 자르지 않고 온전한 물리 행만 반환한다. 바이트 한도로 요청한 행을 생략하면 `truncated_before/after=true`다. 실제 BOF·저장 EOF에 행이 없어서 요청 수보다 적은 것은 생략이 아니다. 저장 EOF의 미완성 마지막 행은 당시 바이트 전체가 하나의 행이다. DATA처럼 LF로 나누고 끝 CR을 제거하며, 작업에 고정된 프로파일의 인코딩 순서·대체 문자·첫 행 BOM 처리를 적용한다. DATA가 병합한 여러 줄 메시지도 이벤트 상세에는 그대로 두며 원문 응답은 물리 행으로 표시한다.

원문 파일 I/O 동안 DB 트랜잭션을 유지하지 않는다. 기존 `CatalogRunner`를 별도 인스턴스로 사용해 최대 2개 소유 자식 프로세스·5초 실행으로 제한한다. 혼잡은 503 BUSY, 시간 초과는 503 QUERY_BUDGET_EXCEEDED다. HTTP 취소·앱 종료 시 생성 중인 작업자까지 정리한다. Windows frozen 실행 파일의 작업자 진입점과 목표 PC 검증은 기존 -88/-89 후속 범위다.

## 검증

`backend/tests/test_events_api.py`는 실제 HTTP·SQLite·분리 작업자와 합성 로그로 검증한다. UTF-8/BOM/CP949·CRLF/LF·빈 행·미완성 마지막 줄·다중 줄 메시지, 작업 경계·양방향 링크, 파일 유실/감소/수정/append, 경로 탈출·권한·읽기 경합, 64KiB/1MiB 한도·생략/BOF/EOF 구분을 확인한다. 128MiB 파일 후반 offset의 읽기를 계측해 앞부분 전체 스캔이 없음을 확인한다. API 계약 검사도 DTO·행 수 한도·응답 형식을 실제 라우트와 대조한다.

2026-10-27 Windows·Python 3.12.14에서 전체 backend **590개 통과**를 확인했다. 최종 연결 조회의 인덱스 분리 후 원문 API **40개도 재검증을 통과**했다. OpenAPI/예시 검사(40개 동작·65개 성공·50개 거부·2개 본문 예시), 계약 회귀 14개, 도메인 회귀 16개와 조회/98개 도메인 참고 예제도 통과했다. 테스트 실행에는 기존 개발 가상환경을 사용했으며 로컬 HTTP가 차단된 sandbox에서는 소켓을 허용하는 실행 환경으로 검증했다.

```powershell
cd backend
python -m pytest tests/test_events_api.py
cd ..
python scripts/check_api_contract.py
python -m unittest discover -s scripts -p test_api_contract.py
```

DATA/BE 통합 실행기(-84)가 저장할 이벤트를 조회하는 기능이다. 이 API 구현을 실제 분석 실행 완료로 표시하지 않는다. 실제 설비 로그와 사용자 DB는 테스트에 사용하지 않는다.
