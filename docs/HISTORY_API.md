# 분석 이력과 보존 API

> 2026-10-30 · S15P31B107-86 · BE 1 이어진 · MR !127 dev f1c5723 병합·CI #252417 성공·Jira 완료 확인

## 목록

`GET /api/jobs`는 저장된 작업 메타데이터만 조회한다. 원문 재파싱, 파일 접근, 이벤트·실행·사건 집계를 하지 않는다. `JobListPage`의 항목은 `JobListItem`이며 루트 경로·원문·무거운 요약을 포함하지 않는다. 실패·취소 작업도 저장된 부분 결과를 다시 열 수 있다.

| 입력 | 규칙 |
| --- | --- |
| `module_id` | 저장된 module_id 정확 일치. 설정에서 지운 모듈·이름이나 경로를 바꾼 모듈의 과거 작업도 조회 가능. 다른 설비의 동명 PM은 섞이지 않음. 항목은 표시용 equipment_id·pm 사본을 함께 준다 |
| `date_from`, `date_to` | `target_date` 기준 양끝 포함, YYYYMMDD 실제 달력 날짜. 시작이 끝보다 늦으면 422 |
| `status` | queued, parsing, analyzing, completed, failed, cancelled |
| `mode` | 기본 full. process_index 이력은 명시해서 조회 |
| `limit` | 기본 100, 1~500 |
| `cursor` | 같은 세션·경로·필터·limit 전용, 120초. 양방향 이동 가능 |

`created_at`의 UTC 시각과 `job_id` 내림차순이다. 소수 초가 없거나 1~6자리인 시각을 정확히 비교하며 저장 원형은 응답에 유지한다. 세션 서명·필터가 잘못된 커서는 400 INVALID_CURSOR, 목록 추가·삭제·상태 변경과 만료는 409 CURSOR_STALE이다. 활성 작업이 있으면 `page.provisional=true`다. 필터에 맞는 최대 5000건·SQLite/Python 2초·16MiB snapshot 예산을 넘으면 503 QUERY_BUDGET_EXCEEDED이므로 날짜·PM·상태로 범위를 좁힌다. snapshot은 최대 16개다.

```text
GET /api/jobs?module_id=<module_id>&date_from=20261001&date_to=20261030&status=failed&limit=100
GET /api/jobs?mode=process_index
```

목록에서 선택한 작업의 진행은 기존 `getJob`, terminal 요약은 `getJobSummary`, 원문은 기존 이벤트/원문 API를 사용한다. API 계약의 나머지 필수 필드는 [계약](api/API_CONTRACT.json)을 따른다.

## 삭제와 참조 보호

`DELETE /api/jobs/{job_id}` 성공은 **204, 빈 본문**이다. `Cache-Control: no-store`를 적용한다. 없는 작업은 404 RESOURCE_NOT_FOUND, 진행 중 작업은 409 JOB_ACTIVE다. 요청 본문·알 수 없는 쿼리는 422다.

다음 참조가 있으면 409 RESOURCE_IN_USE이며 `error.details[].reason`으로 구분한다.

| 사유 | 보호 대상 |
| --- | --- |
| job_executor | terminal 상태를 기록했지만 아직 정리 중인 실제 실행기 |
| active_ai | queued/running AI 또는 취소·시간 초과 후 제공자 정리가 끝나지 않은 요청 |
| export_lease | CSV 전송 전 검사·전송에 사용하는 작업 lease |
| baseline_sample | baseline_execution의 포함·제외 표본 모두 |
| baseline_evidence | 정상 기준 metrics_json의 job_id 인용 |
| profile_evidence | 프로파일 검증·생성 기록의 job_id 인용 |
| ai_evidence | 다른 작업 AI 입력·응답·검증 기록의 job_id 인용 |
| incident_evidence | 다른 작업 사건 metrics_json의 job_id 인용 |

설정에서 선택한 프로파일·정상 기준 자체는 삭제하지 않는다. 선택된 기준의 학습 FK·JSON 인용도 위 검사로 보존한다. 설정 잠금을 잡고 참조 검사와 삭제를 단일 writer의 BEGIN IMMEDIATE 트랜잭션에서 수행한다. 정상 기준 생성과 AI 접수도 같은 writer에서 재검증하므로 삭제와 새 참조가 부분적으로 섞이지 않는다. 정상 기준 API(-81)의 실제 create/preview와의 연동 검증은 해당 API 제공 후 보완한다.

작업별 참조 검사는 SQLite/Python 2초 예산을 적용하며 초과하면 503 QUERY_BUDGET_EXCEEDED로 삭제를 중단한다. 삭제 DML 중 오류도 전체 롤백한다.

삭제 순서는 AI 요청 → 사건 근거 → 이벤트 연결 → 사건 → 이벤트 실행 귀속 NULL → 실행 시작·종료·부모 NULL → 실행 → 이벤트 → 파일 메타데이터 → 작업이다. FK를 끄지 않으며 중간 실패는 전체 롤백한다. 원본 파일·프로파일·정상 기준·다른 작업은 보존한다. DB 위치를 이동하거나 초기화하지 않는다.

커밋 성공 후 해당 작업의 파일 목록 snapshot·실행 요약·미니맵 캐시만 제거한다. 이력 cursor는 다음 조회에서 변경을 감지해 만료한다. 기존 타임라인·사건·AI 조회는 작업 존재와 읽기 snapshot을 확인한다.

## 보관 건수

기존 `settings.retention_count`를 **모든 mode의 terminal 작업 총 보관 건수**로 사용한다. 활성 작업은 계산·삭제 대상에서 제외한다. 오래된 결과부터 같은 참조 보호 검사를 통과한 것만 지운다. 보호된 오래된 결과도 보관 건수에 포함하므로 더 최신의 삭제 가능한 결과가 정리될 수 있다. 보호된 결과만 남으면 한도를 넘겨 보존한다.

기동 복구 후, 작업 종료·취소 후, retention_count 변경 후 정리를 요청하고 60초마다 재시도한다. 동일 실행기의 중복 정리는 한 작업자로 합친다. 한 번의 정리는 하나의 트랜잭션이며 실패하면 그 회차 전체가 롤백된다. 유지보수 실패가 이미 저장한 설정이나 분석 결과를 실패로 바꾸지 않으며 `runtime.history.last_error`에 정제된 코드만 남긴다. 다음 회차에 재시도한다. 5000건 초과 이력은 자동 정리를 중단하므로 목록 필터와 수동 삭제로 줄인다. 앱 종료는 진행 중 정리 작업을 기다린 뒤 DB를 닫는다.

## Electron 연동과 검증

생성한 타입과 preload에 `listJobs`·`deleteJob`을 추가했다. 204 성공은 `{ok:true,status:204,data:null,etag:null}`이며 계약에 선언되지 않은 빈 응답은 기존 BACKEND_PROTOCOL_ERROR다. 홈 목업을 실제 이력으로 전환하거나 삭제 UI를 추가하는 작업은 FE 후속이다.

검증은 실제 사용자 DB·설비 로그 대신 합성 저장 결과로 수행한다. 필터·양방향/변조/만료/변경 커서·정확한 UTC 소수 초 순서·원문 보존·포함/제외 학습 참조·JSON 인용·AI/실행기/CSV 소유권·동시 삭제·참조 생성 경합·전체 롤백·대상 캐시 무효화·보관 정리와 종료를 [HTTP/SQLite 테스트](../backend/tests/test_history_api.py)에서 다룬다. 실제 Windows 목표 PC 성능과 -81/-84 통합 분석은 미검증이다.

2026-10-30 Windows·Python 3.14.10에서 초기 dev a17ed4d 기준 전체 백엔드 **928개**, API 계약 회귀 **14개**, Node bridge 단위 **16개**, 실제 Node→Python→SQLite 통합 **1개**, TypeScript 타입 검사와 Electron main/preload/renderer 프로덕션 빌드를 통과했다. OpenAPI/72개 성공·55개 거부·2개 본문 예시도 검증했다. slow 표식의 규모 검사 1개는 이번 로컬 검증에 포함하지 않았다.

2026-10-30 후속 동기화: dev d3ad7a0의 7개 커밋을 병합한 상태에서 계층·페어링·이력/삭제·실행·타임라인·CSV·작업 회귀 210개와 계약 회귀 14개·API/생성 타입 검사를 통과했다. 충돌은 BE 작업표 1개였으며 양쪽 구현 기록을 통합했다.

```powershell
cd backend
python -m pytest tests/test_history_api.py tests/test_jobs_api.py tests/test_timeline_exports_api.py
cd ..
python scripts/check_api_contract.py
python -m unittest discover -s scripts -p test_api_contract.py
cd frontend
npm run api:check
npm run typecheck
npm run test:bridge:unit
npm run test:bridge
```
