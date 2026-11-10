# DB 버전과 재설치 보존


> 2026-11-02 · -197 기반 dev 병합 완료 · -198 v3 사전 저장·명시적 이전 MR !181 dev 병합(64dc15c)

## 지원 기준

| 입력 DB | 현재 앱의 처리 |
| --- | --- |
| v3 + 배포 DDL 일치 + 정상 FK | 결과·설정을 보존해 다시 사용한다. |
| v2 | 앱 시작은 DB_UNSUPPORTED_VERSION으로 거부하고 원본을 보존한다. 앱/외부 DB 도구 종료 후 아래 명시적 백업·이전 명령을 사용한다. |
| v0 / v1 | DB_UNSUPPORTED_VERSION으로 거부한다. 출시 전 v1은 -163의 미이전 결정을 유지한다. |
| v4 이상·알 수 없는 버전 | 거부하고 원본을 보존한다. 하위 앱이 user_version을 낮추거나 DB를 초기화하지 않는다. |
| 지원 버전이지만 DDL/FK 불일치 | DB_SCHEMA_MISMATCH / DB_CORRUPT로 거부한다. |

현재 SCHEMA_VERSION=3이다. v2의 11테이블·97컬럼·19FK에 불변 error_dictionary 1테이블·2컬럼·3트리거만 추가한다. 시작은 v3만 허용하고, 백업/검증 도구는 v2와 v3를 각각 배포 DDL과 비교한다. v2 DDL은 storage/migrations/schema_v2.sql에 고정한다. 기존 DB에 초기 생성 SQL을 다시 실행하지 않는다.

2026-11-09 -485: 기존 DB 시작은 소유 잠금 안에서 쓰기 연결을 열기 전에 읽기 전용 버전·DDL·전체 FK 검증을 한 번 수행한다. 쓰기 연결 후 같은 전체 검사를 반복하던 비용을 제거했다. 새 DB의 DDL 생성 후 검증과 명시적 백업/이전의 전체 검증은 유지한다. DB v3·손상 거부·원본 보존 정책은 그대로다. [대용량 재시작의 측정과 보존 검증](LARGE_DB_STARTUP_RECOVERY.md)을 따른다.

## v2에서 v3로 명시적 이전

앱과 외부 DB 도구를 닫고 backend 폴더에서 실행한다. 백업은 새 폴더만 허용한다.

```powershell
python -m api.upgrade_results "C:\SHERLOG\results" "C:\SHERLOG\before-v3"
python -m api.result_snapshot verify "C:\SHERLOG\before-v3"
```

source OS 잠금을 백업부터 COMMIT까지 유지한다. v2의 전체 DDL/FK/quick_check와 설정을 검증하고 SQLite backup으로 커밋된 WAL을 포함한 DB·설정 백업을 만든다. 백업의 완료 표식·해시·구조를 확인한 뒤 BEGIN IMMEDIATE 안에서 v2를 재검증하고 2_to_3.sql과 user_version=3을 적용한다. 최종 v3 DDL/FK/quick_check가 성공해야 COMMIT한다. 실패는 전체 DDL/버전 트랜잭션을 ROLLBACK하며 기존 결과 행·설정을 변경하지 않는다. 완료된 v2 백업은 계속 유지한다.

하위 v2 앱은 v3 DB를 열 수 없다. 되돌리려면 앱을 종료하고 현재 v3 결과 폴더도 별도 보관한 뒤, 이전 직전 v2 백업의 DB·설정을 **원래 절대 경로**로 함께 복구하고 v2 앱을 사용한다. 이전 이후 v3에서 추가한 사전·결과는 v2 백업에 없으므로 자동 역변환/합병하지 않는다. 실패한 이전을 재시도할 때도 기존 백업을 덮어쓰지 않는다. 사용자 실제 DB·목표 PC에 이전 명령을 실행한 상태는 아니다.

설치 폴더와 결과 폴더는 분리하며 appId=com.sherlog.desktop, NSIS deleteAppDataOnUninstall=false를 유지한다. 설치본 결과 위치는 Electron userData 아래 results다. [SQLite 실행 기반](architecture/SQLITE_RUNTIME.md)과 [Windows 패키징](WINDOWS_PACKAGING.md)을 따른다.

## 명시적 백업

앱을 정상 종료하고 같은 결과 폴더를 사용하는 SHERLOG·외부 DB 도구·설정 편집기를 모두 닫는다. 저장소에서는 `backend`를 작업 폴더로 사용한다. 경로는 로컬 고정 디스크의 절대 경로여야 한다.

```powershell
python -m api.result_snapshot create "C:\SHERLOG\results" "C:\SHERLOG\backup-20261102"
python -m api.result_snapshot verify "C:\SHERLOG\backup-20261102"
```

새 백엔드 번들을 만든 설치본에서는 동봉 `resources\backend\python\python.exe -B -X utf8 -m api.result_snapshot`으로 같은 명령을 실행할 수 있다. 기존 번들에 새 모듈이 있다고 가정하지 않는다.

`create`는 앱과 같은 OS 소유 잠금을 획득한다. 앱이 실행 중이면 DB_IN_USE로 거부하며 백업 폴더를 만들지 않는다. 읽기 전용으로 버전·DDL·FK·quick_check와 설정 DTO를 확인한 뒤 SQLite backup API로 커밋된 WAL까지 독립 DB에 담고 설정 원형 바이트를 복사한다. 원본 DB에 쓰기 연결을 열거나 checkpoint·버전 갱신을 하지 않는다. 프로세스 소유 잠금은 외부 SQLite 도구를 차단하지 않으므로 백업 중 외부 수정은 중단해야 한다.

출력 폴더는 **새 폴더만** 허용하며 원본과 겹치는 경로·기존 백업은 거부한다. 결과는 `sherlog.db`, `sherlog-settings.json`, 마지막 완료 표식인 `snapshot.json`이다. 파일을 fsync한 뒤 완료 표식에 형식/스키마 버전·파일 크기·SHA256을 기록한다. `verify`는 완료 표식·두 파일의 해시/크기·DB 구조/무결성·설정 DTO를 다시 확인한다. 오류 출력은 경로·SQL·설정 내용 없이 코드만 반환한다. 물리 장치의 전원 손실 내구성은 별도 검증 대상이다.

이 백업은 결과 DB와 설정을 보관한다. 외부 원본 로그는 복사하지 않는다. 원문 탐색을 유지하려면 저장된 source_root·파일명·행 번호·Timestamp가 가리키는 원본 로그도 기존 위치에 보존해야 한다. 백업과 실제 사용자 DB·설정을 Git/Jira에 첨부하지 않는다.

## 실패와 복구

1. 백업 중 공간 부족·시간 초과·입출력 실패가 나면 원본을 그대로 사용한다. 실패한 새 폴더는 완료 표식이 없으므로 `verify`가 거부한다. 기존 백업을 덮어쓰지 않고 원인을 해결한 뒤 다른 새 폴더로 재시도한다.
2. 복구 전 앱과 관련 프로세스를 종료하고 `verify`가 성공한 백업을 준비한다. DB와 설정은 한 쌍이다.
3. 현재 결과 폴더 전체를 별도 이름으로 보관한 다음, **기존과 같은 절대 경로**에 빈 결과 폴더를 만든다. 확인된 백업의 DB와 설정 두 파일을 복사한다. 이전 폴더의 WAL/SHM을 새 DB와 섞지 않는다. 두 파일 복사가 끝나기 전에는 앱을 실행하지 않는다.
4. 앱 시작 후 작업·실행·사건·AI 결과·정상 기준과 설정의 module_id/기준/프로파일 참조를 확인한다. 복사 실패·검증 실패 시 앱을 실행하지 않고 보관한 원래 폴더로 돌아간다. 원본과 검증된 백업은 확인이 끝날 때까지 유지한다.

설정에는 result_directory의 절대 경로가 저장된다. 다른 위치로 복사한 DB/설정을 그대로 앱에 연결하는 이동 기능은 이 작업에 포함하지 않는다. 실행 중 경로 변경은 기존 RESULT_DIRECTORY_CHANGE_REQUIRES_MIGRATION으로 거부한다. 지원하지 않는 DB 오류를 해결하려고 파일을 삭제하거나 user_version만 올리지 않는다.

## 검증 범위

이하 -197 당시 기록(v2): 2026-11-02 Windows Python 3.14.10·SQLite: 전체 백엔드 회귀 1,087개, slow CSV 10만 행 규모 1개 통과. 마지막 보완 후 보존 전용 12개를 재검증했다. 관련 저장/공통 API 85개·API 계약 검사·Windows 번들 회귀 8개도 통과했다. 전체 회귀는 보존 전용 마지막 1개 추가 전 실행 결과이며 이를 합산해 새 전체 실행 수치로 표시하지 않는다.

`backend/tests/test_result_preservation.py`는 합성 결과로 11개 테이블을 모두 채우고 새 앱 런타임으로 재기동한 뒤, 검증된 백업을 같은 위치로 복구해 전체 행과 9개 API 응답을 대조한다. 작업·파일·실행·이벤트 연결·사건/근거·AI 결과·피드백·정상 기준/학습 관계와 설정 바이트를 보존하며 FK 오류가 없는지 확인한다. 저장된 합성 AI 결과의 보존 검증이며 실제 AI 품질 검증은 아니다.

추가로 커밋된 WAL 포함, 실행 중 백업 거부, 공간 부족/시간 초과 후 원본 재개·재시도, v0/v1/v3/v999 원본 보존, 기존 출력 경로/중첩 경로 거부, 변조/미완료 백업 거부, CLI 오류 비노출과 설치 식별·userData 보존 설정을 확인한다. OS 공간 부족은 합성 ENOSPC 주입이며 디스크를 실제로 채우지 않는다. 버전 변환이 없어 이전 SQL 중간 실패는 새로 만들지 않으며 기존 저장 계층의 초기 DDL·트랜잭션 실패 롤백 검증을 함께 실행한다.

실제 NSIS 재설치·업데이트·제거 검증기는 `frontend/tests/packaged-storage.cjs`에 있다. 이 작업의 새 전체 관계/API 검증은 소스 앱 런타임의 교체·재기동/복구 검사다. 새 설치파일의 실제 설치·목표 PC 검증은 -228/-89에서 해당 번들·설치파일과 함께 기록한다.
