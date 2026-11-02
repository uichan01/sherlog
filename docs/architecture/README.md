# ERD·DB 개발 참고

> 작업: [S15P31B107-53](https://ssafy.atlassian.net/browse/S15P31B107-53) · 기준 브랜치: 최신 dev

## 읽는 순서

1. [TABLE_DEFINITIONS.md](TABLE_DEFINITIONS.md): 구현 기준. 전체 11개 테이블·97개 컬럼·19개 FK와 컬럼별 필요 이유.
2. [ERD.md](ERD.md): 전체 관계와 이미지. [PNG](images/SHERLOG_ERD.png)·[SVG](images/SHERLOG_ERD.svg)·[Mermaid](ERD.mmd) 포함.
3. [QUERY_RULES.md](QUERY_RULES.md): 시각 비교·실행 속성 복원·파일 실패/0건 구분·JSON 저장·트랜잭션 규칙.
4. [SQLITE_SCHEMA.md](SQLITE_SCHEMA.md): 실제 프로그램 DB의 [초기 생성 SQL](../../backend/storage/schema.sql), 제약 범위와 적용 예시.
5. [ERD_CLOUD_IMPORT.md](ERD_CLOUD_IMPORT.md): ERDCloud에 넣을 [MySQL 시각화 SQL](ERD_CLOUD.sql). 운영 SQLite에 실행하지 않음.
6. [SQLITE_RUNTIME.md](SQLITE_RUNTIME.md): 실제 앱의 DB 최초 생성·버전 거부·단일 writer·읽기 snapshot·직렬화와 Repository 사용법.
7. [API 개발 참고](../api/README.md): 같은 저장 구조로 제공할 요청·응답·상태·원문 API 계약. HTTP 서비스 구현 완료를 뜻하지 않음.

충돌 시 테이블 정의서를 기준으로 SQL·그림을 함께 고친다. 변경 이유는 [검토 보고서](ERD_REVIEW.md)와 [34개 컬럼 정리 내역](SCHEMA_REDUCTION.md), FK와 도구 표시 차이는 [관계 대조표](ERD_RELATION_MAP.md)·[SQL 대조 결과](ERD_CLOUD_AUDIT.md)를 참고한다.

## 파트별 연결할 부분

| 파트 | 개발할 때 지킬 계약 |
| --- | --- |
| BE 1 | 새 DB 초기화·연결마다 FK ON·파일별 배치 저장·Repository·상태/진행 API·완료 동결·삭제 트랜잭션. 초기 생성과 기존 DB 업그레이드를 구분 |
| BE 2 | Run–End·부모 실행·원문 귀속·PROC/POST 별도 공정·정상 기준·사건 근거. recipe 등 원문 속성을 중복 저장하지 않고 확인 근거와 충돌 상태 제공 |
| DATA | 기존 ParsedEvent·FileState·ParseStats 필드 유지. 고정 attrs 및 ② 색인의 상태/통계는 dev의 -50·-51 구현을 사용. 작업마다 파일을 한 번 처음부터 읽음 |
| AI | 사건/포함 정상 표본만 인용·실제 요청/응답/검증 결과 저장·분류는 AI 원본과 사용자 피드백을 구분 |
| FE | 작업 상태·원문 상태·파싱 품질·페어링·AI 상태를 구분. 미관측·충돌·비교 불가를 0이나 정상으로 표시하지 않음 |

프로파일·정상 기준은 버전으로 고정한다. 원문 로그를 수정·복사하지 않으며 API 키를 저장하거나 커밋하지 않는다. SQL이 검사하는 제약과 BE가 확정 전에 검사할 업무 규칙은 SQLite 안내의 3~5장을 따른다.

## 검증과 변경 방법

```powershell
cd backend
python -m pip install -r requirements-dev.txt
python -m pytest tests/test_sqlite_schema.py tests/test_models.py tests/test_profile.py -q
```

새 테이블 생성 SQL 자체를 실행해 정의서와 컬럼·키·기본값·인덱스를 대조한다. [테스트](../../backend/tests/test_sqlite_schema.py)는 DATA 예제 25개 저장/복원·잘못된 참조/상태/JSON·승인 규칙 덮어쓰기·부모 순환·삭제를 검증한다. `python scripts/review_erd.py`는 별도 설계 검토용 참고 구현이다. SQL/컬럼/관계를 바꾸면 정의서·SQLite SQL·Mermaid·ERDCloud SQL·이미지를 함께 수정하고 테스트한다.

## 제공 범위

이 디렉터리는 개발 계약·DDL·시각 자료·검증 기준을 다룬다. 현재 앱에는 -66의 DB runtime과 기능별 Repository/API가 구현됐고 -163의 스키마 v2·-197의 버전 거부/백업·복구 정책도 dev에 병합됐다. 기존 DB를 자동 업그레이드하지 않으며 실시간 감시·공정 제어는 범위 밖이다. 현재 구현·병합·외부 검증은 [BE 작업표](../BE_IMPLEMENTATION_STATUS.md)를 따른다.
