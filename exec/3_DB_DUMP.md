# 3. DB 덤프

> 기준: 2026-11-18 · `main` · 덤프 파일 [`DB_DUMP.sql`](DB_DUMP.sql) (SQLite, UTF-8, 약 47KB)

## 1. 무엇을 덤프했나

SHERLOG의 DB는 서버 DB가 아니다. **사용자 PC마다 하나씩 있는 SQLite 파일**이다.

- 위치: `%APPDATA%\sherlog-frontend\results\sherlog.db`
- 앱을 처음 실행할 때 백엔드가 `backend/storage/schema.sql`로 만든다.
- 그 뒤 앱 기본 파싱 프로파일 `기본` v11을 넣는다.

`DB_DUMP.sql`은 현재 `main` 백엔드가 **처음 실행할 때 만드는 DB 그대로**를 SQL로 덤프한 것이다.

| 항목 | 값 |
|---|---|
| 스키마 버전 | `PRAGMA user_version=3` |
| 테이블 | 12개, 인덱스·트리거 포함 `CREATE` 문 35개 |
| 들어 있는 행 | `parsing_profile` 1행(`기본-v11`, 승인됨). 나머지 테이블은 비어 있다 |
| 만든 방법 | 저장소에서 조립한 동봉 Python 3.14.10 백엔드(`python -m api`)를 빈 결과 폴더로 한 번 띄운다. 정상 종료한 뒤 Python `sqlite3`의 `iterdump()`로 뽑았다 |

분석 결과(작업·이벤트·실행·사건·정상 기준·AI 결과)는 사용자가 로그를 분석해야 생긴다. 시연 상태의 DB는 [시연 시나리오](4_DEMO_SCENARIO.md) 2장(시연 전 준비)대로 하면 몇 분 안에 다시 만들 수 있다.

## 2. 테이블

자세한 컬럼·제약은 `docs/architecture/TABLE_DEFINITIONS.md`, 관계도는 `docs/architecture/ERD.md`에 있다.

| 테이블 | 내용 |
|---|---|
| `parsing_profile` | 파싱 규칙 버전(로그 종류별 파일 이름·줄 규칙). 승인하면 바꿀 수 없다 |
| `analysis_job` | 분석 요청과 이력(모듈·날짜·프로파일·상태) |
| `log_file` | 원본 로그 파일 위치와 읽은 상태 |
| `parsed_event` | 원문 한 줄을 바꾼 공통 이벤트(파일명·행 번호·Timestamp 보존) |
| `execution` | Process·Step·Function 실행(Run–End 짝) |
| `event_link` | 이벤트 사이의 연결 |
| `normal_baseline` | 정상 기준 버전 |
| `baseline_execution` | 정상 기준에 쓴 학습 표본 |
| `incident` | 특이사항 후보와 알람 묶음 |
| `incident_evidence` | 사건에서 원문으로 가는 근거 |
| `ai_analysis` | 요청별 AI 해석 결과 |
| `error_dictionary` | 에러 분류 사전 버전 |

## 3. 복원하는 방법

새 빈 파일에 넣는다. 이미 있는 DB에 덮어 실행하지 않는다.

```powershell
# Python만 있으면 된다 (저장소 루트에서)
python -c "import sqlite3; c=sqlite3.connect(r'C:\SHERLOG\results\sherlog.db'); c.executescript(open(r'exec\DB_DUMP.sql', encoding='utf-8').read()); c.close()"

# sqlite3 명령줄 도구가 있으면
sqlite3 C:\SHERLOG\results\sherlog.db ".read exec/DB_DUMP.sql"
```

복원한 DB를 앱에서 쓰려면 다음 순서를 지킨다.

1. 앱을 닫는다.
2. 결과 폴더(`%APPDATA%\sherlog-frontend\results`)를 비우거나 다른 이름으로 옮겨 둔다.
3. 복원한 `sherlog.db` 하나만 그 폴더에 둔다.
4. 앱을 실행한다. 설정 파일 `sherlog-settings.json`이 없으면 백엔드가 새로 만든다.

**확인한 것:** 덤프만으로 새 DB를 만들었다. 그 폴더로 백엔드를 띄웠더니 버전·DDL·FK 검사를 통과했고 `GET /api/health`가 `{"status":"ok"}`였다. 이 검사는 백엔드 단독으로 했고, 설치한 앱 화면으로는 하지 않았다.

**주의:**
- 다른 버전(v2 이하, v4 이상)이나 DDL이 다른 DB는 백엔드가 열지 않는다. 원본은 그대로 둔다.
- 운영 중인 DB의 백업·복구는 덤프 대신 `python -m api.result_snapshot create|verify`를 쓴다(`docs/DB_PRESERVATION.md`).
