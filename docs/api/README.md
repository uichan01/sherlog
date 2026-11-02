# SHERLOG API 개발 참고

> 2026-10-26 · 계약 v0.1.0 · [Jira S15P31B107-54](https://ssafy.atlassian.net/browse/S15P31B107-54) · 팀 검토용 설계안

ERD와 SQLite 초기 DDL은 dev에 반영됐다. **S15P31B107-25에서 로컬 HTTP·health·공통 오류·세션 확인을, -66에서 DB 연결·버전·공통 트랜잭션을 구현했다. -67에서 설정 GET/PUT·ETag·원자적 파일 교체를 구현했다. -68에서 경로/날짜/파일 카탈로그 4개 API와 메타데이터 snapshot·취소 가능한 분리 작업자를 구현했다. -69에서 수동 프로파일 등록·편집·200행 표본 검증·승인 6개 API와 승인 불변 저장을 구현했다. [프로파일 API](../PROFILES_API.md)를 따른다. -70에서 [AI 프로파일 제안 BE 연동](../PROFILE_PROPOSALS_API.md)을 구현했다. 실제 AI 생성기는 아직 없어 기본 runtime은 503이며, 주입형 계약·DATA 샘플링·후보 검사·draft 저장까지 검증했다. -71은 [작업 생명주기 API](../JOBS_API.md)의 접수·진행률·취소·파일 상태·중단 복구를 구현했다. -76은 [원문 API](../SOURCE_API.md)의 이벤트 상세·관계와 저장 크기 내 원문을 구현했다. 실제 AI 제공자와 DATA/BE 통합 실행기(-84)는 후속 범위다.** 아래 파일은 전체 설계 계약이며 실행 서버의 Swagger 추출본이 아니다. 실제 구현 경로만 있는 /api/openapi.json 및 [백엔드 실행 안내](../BACKEND_SETUP.md)와 구분한다.

## 읽는 순서와 기준

1. [API_SPEC.md](API_SPEC.md): 화면 호출 순서, 상태·실패·보존 규칙, 저장 매핑과 검토 항목.
2. [ENDPOINTS.md](ENDPOINTS.md): API별 목적·담당·입력·성공/오류 응답과 DTO 필드표.
3. [API_CONTRACT.json](API_CONTRACT.json): OpenAPI 3.1.0 형식의 전체 요청·응답 타입. 필수/선택·null·enum·수치 범위의 기준.
4. [EXAMPLES.json](EXAMPLES.json): 가상 ID와 더미 경로로 만든 요청·응답 예시, 거부되어야 할 입력 예시.
5. [RUNTIME_CONTRACT.md](RUNTIME_CONTRACT.md): Electron/Python 기동·종료, SQLite 연결·작업 저장, 메모리와 동시성 구현 규칙.
6. [DEVELOPMENT_REVIEW.md](DEVELOPMENT_REVIEW.md): 요구사항별 준비 상태, 발견한 문제, 실제 DDL의 200만 이벤트 실험, 남은 구현·검증 조건.

저장 구조는 [TABLE_DEFINITIONS.md](../architecture/TABLE_DEFINITIONS.md), 원문/시각/참조 규칙은 [QUERY_RULES.md](../architecture/QUERY_RULES.md)가 기준이다. API에서 조인·계산해 반환하는 필드를 DB 컬럼으로 추가하지 않는다. DATA 타입은 현재 `backend/parsing`의 모델이 기준이다. 차이가 나면 해당 기준과 API 문서를 함께 확인해 수정한다.

## 범위

41개 동작 중 P0는 로그 선택부터 프로파일·작업·실행·근거·요청형 AI·정상 기준까지의 기본 흐름이다. P1은 사용자 판단, 히트맵, 모듈 비교다. 이 브랜치에는 정상 기준 4개 API(-81)를 포함한 39개 동작이 `x-implementation: implemented`, 히트맵/모듈 비교 2개는 planned이며 P0라는 이유로 구현 완료가 되지 않는다. 현재 health는 DB 생성/호환성·FK·WAL과 설정 파일 준비를 포함한다. 설정 동작·기본값·재기동/오류는 [설정 API](../SETTINGS_API.md)를 따른다. 중단 job/AI 상태 복구는 -71에서 제공하고 실제 분석 엔진은 후속 범위다. 계정·권한 관리 테이블, 이벤트·관계 직접 수정 API, 실시간 감시, 패치 전후 비교 API는 만들지 않는다.

폴더 선택은 이미 있는 `window.sherlog.selectFolder()` IPC를 사용한다. 현재 renderer에는 고정 operationId bridge가 있으며 이 브랜치는 정상 기준 4개를 포함한 39개를 연결한다. 비교 API 연결은 -196, 정상 기준 FE 화면은 -219에서 진행한다. Python DATA 함수를 React에서 직접 부르지 말고 로컬 API 및 Electron 연동을 통해 연결한다. 목업 어댑터는 mock임을 명시한다.

## 화면별 호출 입구

아래 경로 앞에는 `/api`가 붙는다. 앱과 로컬 백엔드를 함께 배포하므로 URL 버전 구분은 두지 않는다. 자세한 매개변수는 상세 목록을 따른다.

| 화면 | 호출 흐름 |
| --- | --- |
| SC-00 홈 | 가벼운 `GET /jobs` → 진행 중이면 `GET /jobs/{job_id}` 폴링. terminal 결과 열기에서 `/summary` 조회 |
| SC-01 로그 선택 | `GET /settings` → 폴더 IPC → `POST /modules/path-template` → `POST /modules/pm-candidates`(PM 이름 확인) → `PUT /settings`(설비 식별번호·PM 이름, 응답의 module_id 보관) → `POST /modules/check` → `GET /modules/dates` → `GET /modules/files`; 첫 사용은 시각/레시피 미확인으로 다음 단계 진행. 승인 프로파일 선택 후 `process_index` 작업으로 보완 |
| SC-02 읽는 방법 | `GET /profiles` → `POST /profiles/validate`; 공정 색인에 쓸 프로파일도 approved 필요 |
| SC-02a 후보 검토 | `POST /profiles/proposals` 또는 `POST /profiles` → `GET /profiles/detail` → `PUT /profiles/draft` → 검증 → `POST /profiles/approve` |
| SC-03/03a 정상 기준 | 호환 `GET /normal-baselines` → 완료 공정 목록 → `POST /normal-baselines/preview` → `POST /normal-baselines` |
| SC-03b/04 시작·진행 | `POST /jobs` (`full`) → Location 폴링 → 필요 시 `POST /jobs/{job_id}/cancel` → 파일별 오류 조회 |
| SC-05 웨이퍼 실행 | `GET /jobs/{job_id}/summary` → `GET /jobs/{job_id}/executions`; 확인된 wafer_run_id로만 PROC/POST 묶기 |
| SC-06 타임라인 | 실행 상세 → `GET /jobs/{job_id}/timeline` + `/timeline/overview` → `/event` → `/source`; CSV는 timeline의 Accept 변경 |
| SC-07/08 사건·AI | `GET /jobs/{job_id}/incidents` → 사건 상세 → 사용자 요청 시 사건의 `/analyses` POST → AI 요청 조회 |
| SC-09 히트맵 (P1) | 기준 상세 → `POST /normal-baselines/{baseline_id}/compare` |
| SC-10 모듈 비교 (P1) | 필요한 PM을 `process_index` 작업으로 읽음 → `POST /comparisons/modules` |
| SC-11 관리 | `GET /settings` → `PUT /settings`; 프로파일·정상 기준은 각 버전 API 사용 |

## 검증과 수정

```powershell
# 저장소 루트. 문서 검증 전용이며 backend 배포 의존성이 아니다.
python -m pip install -r backend/requirements-dev.lock
python scripts/check_api_contract.py
python -m unittest discover -s scripts -p test_api_contract.py

# API_CONTRACT.json을 고쳤다면 상세 목록을 다시 생성하고 검증한다.
python scripts/check_api_contract.py --render
```

OpenAPI 문서 구조, 내부 참조, 요청·응답 예시, DATA 스키마의 일치 여부를 확인한다. EXAMPLES.json의 `part: data_model` 예시는 HTTP 전체 응답을 반복하지 않고 DATA DTO를 스키마와 실제 모델 양쪽에 검증한다. S15P31B107-65의 회귀 테스트는 미분류 파일 목록·빈 목록·기본값·잘못된 타입과 접근 거부를 구분하고, 7개 DATA 모델 및 중첩 스키마에 차이가 생기면 검사가 실패하는지 확인한다. 실행 중 API에 대한 통합 테스트나 성능 검증으로 해석하지 않는다. 검토할 때는 [API_SPEC.md의 미결정 항목](API_SPEC.md#10-검토와-후속-구현)을 함께 확인한다.

MR CI의 api-contract job은 위 문서 검사·회귀 테스트 13개와 `scripts/api_query_reference.py`의 경계 사례 검사를 실행한다. 구현 표시는 실제 app factory의 라우트 메타데이터와 대조하며 이 검사에서는 lifespan·HTTP·DB를 시작하지 않는다. 실제 HTTP·자식 프로세스 검증은 backend job의 전체 pytest에서 실행한다. 대용량 합성 실험은 [개발 검토](DEVELOPMENT_REVIEW.md)의 명령으로 별도 재현한다.

근거 형식: [OpenAPI 3.1.0 공식 명세](https://spec.openapis.org/oas/v3.1.0.html). 외부 사이트에 실제 설비 로그나 설정을 업로드하지 말고 로컬 도구로 열어 본다.

2026-11-02: -81의 [정상 기준 API](../BASELINES_API.md)를 이 브랜치에 구현했다. dev 병합·실제 분석 실행기·FE 연결과 구분한다.
