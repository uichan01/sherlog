# Toby 실제 분석 화면 연결

2026-11-04 · `feat/S15P31B107-203-toby-integration` · `origin/dev be96245` 병합 후 작업.

팀원의 `AiAnalysisResult` 배치를 유지하면서 `engine=toby` 응답을 연결했다. 공통 `suspected_points`는 Toby에서 빈 배열이므로 그것만 읽으면 후보가 있어도 0개로 표시된다. Toby는 `response.toby`를 사용하고 다른 엔진의 공통 응답 표시는 유지한다.

## 필드와 표시 위치

| API 값 | 위치 / 의미 |
| --- | --- |
| `cause_candidates[]` | 후보별 카드. 복수 후보와 반환 순서를 보존 |
| 후보 `role`, `evidence_strength`, `incident_relation`, `description` | 직접 오류/선행 신호/기타 관측, 근거 강도 높음·중간·낮음, 사건 관련성, 설명 |
| 후보 `lead_event_id`, `supporting_event_ids`, `counter_event_ids` | 대표 원문과 **지지·반증 근거 보기** |
| `findings[].relation_reason` | 같은 대표 이벤트 후보의 **관련성 판단 이유**, 해당 관측 상세 |
| `findings[]`의 관측 상태·관련성·복구·설명·지지/반증 ID | **관측별 판단**. 원인 후보로 채택되지 않은 관측도 보존 |
| `parallel_assessments[]` | **다른 실행과의 관련성 검토**: 실행 ID·신호·관련성·이유·복구·지지/반증 |
| `primary_event_id` | **우선 조사 위치**. 다른 인용으로 자동 대체하지 않음 |
| `first_observed_signal_id` | **최초 관측 신호**. 인용 시각을 정렬해 프론트에서 추정하지 않음 |
| `last_observed_event_id` | 미종료 사건의 **마지막 관측 위치**. 오류 원인과 구분하는 안내 |
| `abort_observation_event_ids`, `parallel_context_event_ids` | 관측된 중단 기록 / 병렬·주변 실행 근거 |
| `cause_status`, `physical_cause_confirmed` | 로그상 근거 수준과 물리적 원인 확인 여부 |
| 사건 유형·규칙 지정 이벤트·공정/사건 실행 ID·`baseline_id` | **분석 대상 · 정상 기준 · 원문 목록** |
| `sources[]` | 파일·행·시각·출처 모듈과 원문 이동. source_root/이벤트 ID 툴팁 |
| `retrieval_history` | 실제 모델/도구 호출 수, 전달 원문 수, 최종 입력 원문 수 |
| `retrieval_history.calls[]` | **실제 도구 조회 기록**: 라운드·함수명·인자·범위/시각·조회/후보/반환 수·페이지·다른 공정 포함·실패/생략 |
| `pending_queries`, `stopped_by_model` | 미조회 다음 페이지와 탐색 종료 요청 수락 여부 |
| 공통 사용 토큰·한계·추가 확인 사항 | 분석 기록 / 분석 한계 / 제공된 추가 확인 사항 |
| 모델·프롬프트·분석/작업/사건 ID·요청/완료 시각·검증 보고서 | 메타 정보와 접기 영역 |

### 누락·불확실한 값

- 관련성 이유가 없으면 **미제공**이다. description을 복사해 별도 판단인 것처럼 만들지 않는다.
- `not_observed`는 **검사 구간에서 복구 미관측**이다. 영구 장애로 표시하지 않는다.
- 첫 신호 null은 **사건과 연결된 첫 신호 미확인**이다. 마지막 관측으로 채우지 않는다.
- 조회 기록이 없는 이전 결과는 **미기록**이다. 호출 0회/원문 0줄로 바꾸지 않는다.
- 모델 전달 원문 수는 중복 제거 이벤트 수, 조회·반환 누계는 재조회 중복 포함이다.
- 도구 인자의 숫자 ID는 `analysis_snapshot` 임시 ID다. 원문 이동에는 BE 문자열 이벤트 ID를 사용한다.
- 인용 유효성과 원인 정확도는 다르며 근거 강도도 확률이 아니다.
- 공개 API에 없는 프롬프트·탐색 reasoning 원장·내부 검토 경고는 UI에서 만들지 않는다. 조회 기록은 코드가 집계한 실행 내역이다.

## 연결

```text
사건 선택 → AI 버튼 → IPC createAnalysis(purpose=explanation)
  → BE 저장 사건·정상 기준 → Toby → LLM 탐색·판단·출처 검증
  → 결과 저장 → getAnalysis → 전용 표시 → 기존 이벤트/원문 조회
```

화면 조회만으로 AI를 호출하지 않는다. 사건 화면은 목적 선택과 별도 전송 동의 체크 없이 `AI 해석 요청` 버튼에서 `purpose=explanation`을 보낸다. AI 사용 설정·이력·취소는 유지한다. 실제 factory와 암호화 설정 전달은 [표준 기동 연결](TOBY_ANALYSIS_API.md#표준-데스크톱-기동-연결-2026-11-04)을 따른다. 키 입력·저장 화면(-278)은 별도다.

## 검증

**합성 로그와 실제 GPT-4o 응답**을 사용했다. 실제 설비 평가가 아니다.

| 조건 | 수행 / 결과 |
| --- | --- |
| 새 RB0 호출 | Electron → 표준 BE → GPT-4o → 저장/조회/화면. 정상5표본을 적용한 기존 작업 복사본, 66,567이벤트 |
| 새 응답 | `e7b7beab45803b8a174b962cd2bb6243`, completed, 후보1·관측2, 첫 신호 `PHY_GAS01_08.log:3`, 우선 조사 `:4` |
| 실제 사용량 | LLM3회/도구2회, 입력19,399·출력467토큰. 조회 누계404행/반환21행, 전체 전달 원문23개·최종22개, 미조회 쿼리1개 |
| 관련성 이유 | 새 RB0는 별도 이유 없음 → 미제공. 기존 S1의 관측5개/이유3개/다른 실행 검토1개를 저장 API → 화면으로 재생 |
| 복수 후보 | 기존 RB0 실제 응답의 후보2개 표시·원문 이동 |
| 미종료 | 기존 RB2 공개 JSON을 React 컴포넌트로 렌더링: 후보0·첫 신호 null·마지막 관측 표시. schema v2 DB의 최신 Electron 기동은 실패, DB를 임의 이전하지 않음 |
| 화면 | 원문 이동, 라이트/다크, 1440·1280·1000 폭에서 문서 가로 넘침 없음. 다크 배지 색상 보완 |
| 자동 검사 | BE39개, FE 후속11개, bridge17개, 번들 목록10개, API 계약·생성 타입·빌드 통과 |

로컬 결과: `AI관련파일/2026-11-04/toby_frontend_live_v4`, `toby_frontend_replay_multi`, `toby_frontend_replay_s1_verified2`. 키·DB·감사 기록은 Git에 넣지 않는다. 이미 파싱된 작업의 AI 버튼 이후를 검사했으며 새 파싱/전체30건 재평가가 아니다. 설치본/Python3.14·사내 모델은 미검증이다.

### 재실행

```powershell
cd frontend
npm run build
# summary.json + results/sherlog.db가 있는 기존 실험 폴더
npm run test:toby:ui -- --case "<실험 폴더>" --output "<새 폴더>" --python "<Python 경로>"
# 실제 호출은 --live를 명시. 키 자체를 인자로 쓰지 않음
npm run test:toby:ui -- --case "<실험 폴더>" --output "<새 폴더>" --python "<Python 경로>" --live --key-file "<로컬 키 파일>"
# DB 없이 저장 응답의 null/미종료 역할 렌더링 검사
node tests/toby-response-render-smoke.cjs "<공개 analysis JSON>"
```

원본 DB는 수정하지 않고 새 폴더에 SQLite backup을 만든다. `--live`는 테스트용 암호화 설정을 준비하고 종료 시 그 파일을 제거한다. 키는 Renderer/argv/환경 변수/결과 DB에 전달하지 않는다. 이전 DB의 UI 렌더링 검사와 최신 서버의 DB 검증은 구분한다.
