# SHERLOG API 개발 참고

> 2026-11-02 · 계약 v0.1.0 · dev ff33fe1 대조 · 46개 동작 모두 구현(-82 compareBaseline · -83 compareModules · -187 comparePatches)

이 디렉터리는 전체 설계 계약과 구현 상태를 함께 관리한다. **실제 method/path/operationId는 app factory 라우트와 대조하며, 각 동작의 x-implementation을 기준으로 한다.** 실행 서버의 /api/openapi.json에는 실제 구현된 46개가 들어간다. 전체 계약은 Swagger 추출본이 아니다. 구현·MR·병합·외부 검증 상태는 [BE 작업표](../BE_IMPLEMENTATION_STATUS.md), 기동 명령은 [백엔드 실행 안내](../BACKEND_SETUP.md)를 따른다.

## 읽는 순서와 기준

1. [API_SPEC.md](API_SPEC.md): 화면 호출 순서·상태·실패·보존 규칙과 저장 매핑.
2. [ENDPOINTS.md](ENDPOINTS.md): 생성한 구현 집계·동작별 입력/응답·DTO 필드표.
3. [API_CONTRACT.json](API_CONTRACT.json): OpenAPI 3.1 전체 요청·응답 타입과 구현 상태의 기준.
4. [EXAMPLES.json](EXAMPLES.json): 가상 ID·더미 경로의 정상/거부 예시.
5. [RUNTIME_CONTRACT.md](RUNTIME_CONTRACT.md): Electron/Python 기동·종료·SQLite·작업/메모리 경계.
6. [DEVELOPMENT_REVIEW.md](DEVELOPMENT_REVIEW.md): 당시 설계 검토·합성 규모 실험. 현재 제품 통과 여부는 최신 작업표와 각 기능 검증 기록을 확인한다.

저장 구조는 [테이블 정의](../architecture/TABLE_DEFINITIONS.md), 원문/시각/참조 규칙은 [저장·조회 규칙](../architecture/QUERY_RULES.md)이 기준이다. API의 계산 필드를 DB 컬럼으로 추가하지 않는다. DATA 타입은 backend/parsing 모델과 함께 대조한다.

## 구현과 실제 연결 범위

현재 implemented 46개는 health·설정·카탈로그/등록 전 탐색·프로파일·작업/이력·실행/타임라인/원문·사건/사용자 판단·요청형 AI·정상 기준·[에러 사전](../ERROR_DICTIONARIES_API.md) API다. planned는 없다. compareBaseline은 -82, compareModules는 -83, 패치 전후 비교 comparePatches는 -187에서 구현했다. 패치 전후 비교 -187은 별도 미완료 작업이며 현재 45개 계약에 포함되지 않는다.

정상 기준 4개 API(-81), module_id(-163), 등록 전 discoverModules(-252), BE 1 파일 실행 단계(-255)는 dev 병합 완료다. -254에서 새 모듈 후보 탐색/다중 등록 FE를 연결했다. 기존 inferPathTemplate/findPmCandidates는 호환·수동 입력 경로가 남아 유지하며 삭제는 별도 호출자 점검 후 진행한다.

고정 operationId Electron bridge와 생성 타입은 implemented 46개를 연결한다. 폴더 선택은 window.sherlog.selectFolder()를 사용하고 renderer에서 DATA 함수를 직접 호출하지 않는다. 실제 FE 화면별 연결/검증은 해당 FE 문서와 구분하며 목업 어댑터는 mock임을 표시한다.

**API 구현은 실제 전체 분석이나 AI 호출 성공을 뜻하지 않는다.** 기본 JobService.executor=None이면 queued/awaiting_executor로 대기한다. -180 경량 저장 행/segment 진입 함수는 dev d796c76 병합·Jira 완료다. 현재 analyze는 모든 segment를 받은 뒤 계산하며, -84의 실제 호출·관계 저장·완료 판정은 후속이다. provider=None인 AI 요청은 기존 503이며 -193/-200 및 AI 구현/실호출 검증이 남는다. 정상 기준 선택 분석은 -182, 비교 bridge는 -196, 목표 PC 성능은 -89와 함께 확인한다.

## 화면별 호출 입구

아래 경로 앞에는 /api가 붙는다. 동작별 입력·실패·상태는 전체 계약을 따른다.

| 화면 | 호출 흐름 |
| --- | --- |
| SC-00 홈 | GET /jobs 이력 → 활성 작업 GET /jobs/{job_id} 폴링 → terminal에서 /summary |
| SC-01 모듈/로그 선택 | GET /settings → 폴더 IPC → POST /modules/discover → 후보 확인·설비/PM 입력 → PUT /settings → POST /modules/check → GET /modules/dates·/modules/files. 기존 경로/PM 후보 API도 유지 |
| SC-02 읽는 방법 | GET /profiles → POST /profiles/validate. 실제 작업은 approved 프로파일 필요 |
| SC-02a 후보 검토 | POST /profiles/proposals 또는 /profiles → GET /profiles/detail → PUT /profiles/draft → 검증 → POST /profiles/approve |
| SC-03/03a 정상 기준 | GET /normal-baselines → 완료 공정 표본 → POST /normal-baselines/preview → POST /normal-baselines |
| SC-03b/04 시작·진행 | POST /jobs → Location 폴링 → 필요 시 /cancel → 파일별 상태. 기본 실행기 없음과 실제 완료 구분 |
| SC-05 실행 | GET /jobs/{job_id}/summary·/executions. PROC/POST는 별도 공정이며 POST의 wafer_run_id는 NULL |
| SC-06 타임라인 | 실행 상세 → /timeline·/timeline/overview → /event·/source. CSV는 timeline의 Accept 변경 |
| SC-07/08 사건·AI | /incidents → 사건 상세 → 명시 요청 시 /analyses POST → 요청 조회/취소 |
| SC-09 히트맵 | POST /normal-baselines/{baseline_id}/compare (-82) |
| SC-10 모듈 비교 | POST /comparisons/modules (-83) |
| 패치 비교 | POST /comparisons/patches (-187) |
| SC-11 관리 | GET/PUT /settings, 프로파일·정상 기준 버전 API |

## 검증과 수정

```powershell
# 저장소 루트, 공식 Python 3.14.10과 개발 의존성 사용
python -m pip install -r backend/requirements-dev.lock
python scripts/check_api_contract.py
python -m unittest discover -s scripts -p test_api_contract.py
python scripts/api_query_reference.py
node frontend/scripts/generate-api.cjs --check

# 계약 설명/구조 수정 후 상세 목록 재생성
python scripts/check_api_contract.py --render
# DTO/operation 변경이 있으면 FE 타입도 재생성
node frontend/scripts/generate-api.cjs
```

계약 검사는 OpenAPI·내부 참조·예시·8개 DATA 모델/중첩 타입·SQLite enum·실제 라우트의 일치와 Markdown 링크·생성 문서 드리프트를 확인한다. 서버 lifespan·HTTP·사용자 DB·설비 로그를 시작하지 않는다. 실제 HTTP/자식 프로세스는 backend 테스트, 설치파일/목표 PC·AI 실호출은 별도 검증이다. 기능별 당시 테스트 수를 새 전체 실행의 수치로 합산하지 않는다.
