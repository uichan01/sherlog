# Toby: 사건 하나의 로그 탐색과 확인 지점 안내


Toby는 **규칙이 선택한 사건 하나**를 출발점으로 로그를 조회하고, LLM이 관측된 오류·선행 신호·중단 전파·확인 불가 사항을 구분하도록 하는 AI 모듈이다. 이 폴더에는 여러 파일 파싱·시계열 통합, 실행 복원, 선택적 정상 기준, 규칙 사건 탐지, 조회 도구, LLM 분석, 근거 검증까지 독립 실행 가능한 파이프라인을 담았다. 규칙에 걸리지 않은 새 사건을 하루 전체에서 자동 발견하는 기능은 이 모듈의 입력 범위가 아니다.

## 현재 연결 상태

2026-11-09 선행 -486(dev 5625d075)과 후속 -487(MR !373)의 구현을 기준으로 확인했다. API 선택 필드는 -486, 대량 편차 실행 연결은 -487, 결과 화면은 별도 -488(MR !374) 범위다. 아래 실행·연동 안내는 현재 코드 기준이며, 버전별 실험은 문서 끝의 변경 이력과 각 결과 문서에서 구분한다.

- **파싱 프로파일:** `provider.py`가 `profile_staged.py`의 `StagedProfileProposalProvider`를 주입한다. 현재 작업 프롬프트는 `profile-proposal-v20-source-filename-repair`다. v19의 파일명 일반화에 상대 경로/basename 불일치·부분 소속 캡처 보정을 더했다. 선택 최대500파일과 실패 상세를 공개 계약에 반영했고, Toby 사건 탐색의 도구/라운드 예산과는 별개다. 실제 GPT-4o108파일 생성 및4,618줄 전체 파싱 결과는 [프로파일 결과](../../docs/PROFILE_STAGED_RESULTS.md#프로파일-생성-거부와-표본-선택-개선)를 따른다. 기존 승인본을 자동 변경하지 않는다.
- **생성 절차와 예산:** 헤더 설정을 검증한 뒤 메시지 모양을 최대 3개씩 묶어 규칙을 생성·검사한다. 설정·규칙 묶음·마지막 검토의 각 단계에서 최대 2회 수정하며, 종류 전체를 통틀어 2회라는 뜻은 아니다. 종류별 총 32회 모델 요청, 최대 3종류 병렬, API 전체 120초 및 요청별 입력+예약출력 30,000토큰 예산을 적용한다. 전체 선택 표본에 알려진 검사 실패가 남으면 저장하지 않으며, 사용자의 승인은 별도다.
- **생성 코드 구분:** `profile_provider.py`의 `ProfileProposalProvider`는 현재 단계별 provider가 상속하는 공통 기반과 이전 비교 경로다. 표준 앱이 이 클래스를 직접 주입하는 것은 아니다. 현재 단계별 프롬프트는 `profile_staged_prompt.py`에 있다. 프로파일 생성은 Toby의 사건 탐색 라운드를 실행하지 않는다.
- **사건 분석:** 같은 factory가 `TobyProvider`를 주입해 공개 `AnalysisService`와 연결한다. 현재 `prompt_version=toby-v4-alarm-outcome-v1`, `input_version=toby-native-input-v6-alarm-baseline`, `context_version=toby-v1`이며 탐색 기억은 기본 활성화다. 실행 ID 없는 알람의 ACT/CLR 경과와 공정 연결이 빠진 사건의 승인 기준 전달을 보완했다([조건·검증](../../docs/TOBY_ALARM_BASELINE_2026-11-10.md)). 접수·저장·조회·취소·진행 중 중복 요청 차단과 실제 모델 연결은 구현돼 있다. [분석 API](../../docs/TOBY_ANALYSIS_API.md)와 [프론트 연결](../../docs/TOBY_FRONTEND_INTEGRATION.md)을 참고한다. 대량 편차의 후속 분할 실행은 -487에서 연결했다.
- **데스크톱 접속:** 표준 BE 부트스트랩의 접속값을 사용하며 키는 비공개 stdin 파이프로 전달한다. 모델 ID는 제한하지 않으며, 현재 factory는 모든 모델의 입력 예산을 GPT-4o 방식으로 추정한다. 기동만으로 LLM을 호출하지 않는다. [기동 지원 범위](../../docs/TOBY_ANALYSIS_API.md#표준-데스크톱-기동-연결-2026-11-04)를 따른다.

## 실행 흐름

2026-11-04 후속: `review_context.py`가 실제 탐색에서 확보한 원문·관측 기억·이벤트별 정상 비교를 병렬/앞선 실행 검토까지 전달한다. 같은 실행에 속하는 일반 명령은 그 사실만으로 첫 이상 신호가 되지 않으며 관련 가능성과 물리적 원인 확정을 따로 판단한다. [구현·예산·검증 범위](../../docs/TOBY_ANALYSIS_API.md#관측-근거와-후속-검토-보완-2026-11-04)를 따른다.

같은 날 조기 종료 보완: `search_completion.py`는 관측된 관련 이탈의 미확인 이력을 검사하고 `parameter_history.py`는 계측 대상·단위별 Step 정상 비교와 전환점을 계산한다. 물리 원인 판정이나 최소 호출 횟수 강제가 아니다. [종료 검사 계약](../../docs/TOBY_ANALYSIS_API.md#조건부-탐색-종료-검사-2026-11-04)과 [실제 GPT-4o 검증·남은 경고](../../docs/TOBY_HISTORY_COMPLETION_RESULTS.md)를 참고한다.

2026-11-04 후속: 서비스의 탐색 기억을 기본 활성화했다. 매 라운드 이전 조회 조건·페이지·미확인 해석을 구분한 이력과, 실제 반환 원문의 계측 대상/Step/실행/단위별 처음·마지막·최솟값·최댓값 및 대표 원문을 다시 전달한다. 기억은 인과 판정이나 정상 기준이 아니며, 해당 분석 안에서만 유지한다. 문자 예산으로 압축하고 생략 여부를 기록한다. [동작·검증·한계](../../docs/TOBY_ANALYSIS_API.md#탐색-기억-2026-11-04)를 따른다.

```text
분석 기간의 .log 파일들 ─┐
                       ├─ 파싱·시각 정렬·실행 복원 ─ 규칙 사건 목록
선택한 정상 .log 파일들 ─┘                  │
                        사건 ID 선택 ──────┘
                             │
          사건 원문·Process/Step/Function 경계·관측 사실
                             │
                 LLM 탐색 요청 (최대 10라운드)
                             │
      SQLite 조회 도구 → 요약·정상 비교·선별 원문(20개/페이지)
                             │
               LLM 최종 판단 및 병렬 실행 검토
                             │
       인용 ID·출처·첫 신호 역할·응답 일관성 검증
                             │
         analysis.json + 파일명/시각/행 번호 링크
```

### 탐색 라운드와 LLM 호출 횟수

**현재 표준 서비스 설정은 탐색 최대 10라운드이며, 전체 LLM 호출을 10회로 제한한다는 뜻은 아니다.**

| 구간 | 실제 동작 |
| --- | --- |
| 탐색 | 라운드마다 LLM이 검색 또는 종료를 선택한다. 검색이면 코드가 최대 2개 조회 도구를 실행한다. SQLite 도구 실행 자체는 LLM 호출이 아니다. |
| 조기 종료 | 모델의 종료 요청을 코드가 관측 이력 기준으로 검사하고 수락하면 10라운드 전에 끝날 수 있다. |
| 최종 판단 | 탐색 후 LLM을 1회 호출한다. 10라운드를 모두 사용하면 이 단계까지 기본 11회다. |
| 조건부 후속 처리 | 병렬·앞선 실행의 관련성 검토, 재검토, 응답 형식 수정·재시도가 있으면 모델 호출이 더 늘어난다. |

표준 factory는 `rounds=10`을 주입한다. `TobyProvider`와 `scripts/run_toby_backend.py --rounds`는 1~20 범위로 설정할 수 있지만 공개 분석 요청 본문에는 이 옵션이 없다. Toby 전체 제한은 600초이며 잔여 60초 미만이면 최종 판단 시간을 남기고 추가 탐색을 종료한다. 취소·토큰·시간 예산 때문에 10회 수행을 보장하지 않는다. 실제 요청은 비공개 `api_calls`/요청 감사 원장으로 확인하고 공개 `retrieval_history`의 도구 횟수와 구분한다. 파싱 프로파일 생성의 호출 예산은 별개다. 독립 실행도 counter가 없으면 GPT-4o 토크나이저로 요청당 입력+예약출력 30,000을 검사한다.

30,000토큰은 각 모델 요청의 입력과 예약 출력 합계 한도다. 이전 라운드의 조회 결과·기억을 다시 전송하면 그 요청의 입력에도 포함된다. 서비스와 독립 실행은 요청마다 검사하며, 별도 counter가 없으면 GPT-4o 토크나이저를 사용한다. 다른 모델에서는 실제 서버 토큰 수와 다를 수 있는 추정치다. 연동 오류 점검과 남은 한계는 [2026-11-09 점검](../../docs/TOBY_INTEGRATION_AUDIT_2026-11-09.md)을 참고한다.

초기 입력은 **선택 사건의 원문**, 해당 Process의 실행 그래프(최대 200개), 경계 이벤트(최대 80개), 관측된 오류·수치 차이·열린 실행 끝·겹친 실행 개요를 포함한다. 특정 정답 Step이나 원인 위치는 제공하지 않는다. 정상 기준은 사용자가 별도로 선택한 성공 Process에서 만든다. 선택하지 않았거나 비교 가능한 표본이 없으면 기준 부재를 그대로 전달한다. 성공 상태만으로 엔지니어가 승인한 정상이라고 가정하지 않는다.

LLM이 요청할 수 있는 도구는 아래와 같다. 도구의 반환은 **관측 사실**이며 원인 판정이 아니다.

| 도구 | 입력 | 조회 범위·반환 |
| --- | --- | --- |
| `get_process_inventory` | `cursor?` | 선택 Process 전체의 모듈·이벤트 종류·계측 목록 요약과 선별 원문 |
| `get_execution_context` | `execution_id`, `relation=self\|parents_children`, `cursor?` | 지정 실행과 확인된 부모·자식 경계 및 원문 |
| `get_events_around` | 이미 보인 `event_id`, `before_seconds≤600`, `after_seconds≤120`, `cursor?` | 같은 PM의 시간 창. 다른 Process가 섞일 수 있음을 표시 |
| `get_normal_comparison` | `execution_id`, `cursor?` | 같은 Recipe·Step·Module의 정상 표본 범위·템플릿 차이와 원문 |
| `get_parameter_history` | `module`, `metric`, `cursor?` | 선택 Process의 해당 계측 이력 |
| `open_events` | 이미 보인 `event_ids` 1~8개 | 요약에서 관심을 가진 원문 다시 열기 |

도구는 한 번에 최대 20개 원문을 반환하고 다음 페이지는 반환된 `next_cursor`로만 요청한다. 일반적인 반복 값은 요약하고, 명시적 오류·중단·정상 범위 이탈·설정값과 측정값 차이 등은 선별 원문으로 보존한다. 숫자 차이와 시각상 선행만으로 인과관계를 확정하지 않는다. 병렬 실행은 공유 요청/채널 ID, 명시적 모듈 연결, 같은 실행의 복구 기록을 별도로 확인한다.

## 독립 실행

저장소 루트에서 실행한다. Python 표준 라이브러리만 사용한다.

```powershell
python -m ai.toby --target C:\logs\target --normal C:\logs\normal --output C:\analysis\run1 --dry-run
$env:GMS_API_KEY = '<로컬 환경에서 설정>'
python -m ai.toby --target C:\logs\target --normal C:\logs\normal --output C:\analysis\run2 --gms --model gpt-4o
```

`--normal`은 선택 사항이다. `--gms`를 쓰지 않으면 `OPENAI_BASE_URL`, `OPENAI_MODEL`, `OPENAI_API_KEY`를 환경 변수로 설정한다. 키와 실제 설비 로그는 Git에 넣지 않는다. `--dry-run`은 LLM을 호출하지 않고 파싱·탐지·초기 Context만 확인한다. 출력 폴더는 비어 있어야 한다. 다른 사건을 지정하려면 먼저 생성된 `incidents.json`의 ID를 확인하고 **새 출력 폴더**에서 `--incident I-000001`로 재실행한다. ID는 같은 입력 로그 집합에서만 재현된다.

출력 파일:

- `target.sqlite`: 파싱 이벤트, 계측값, Process/Step/Function 실행 관계와 원문 위치.
- `incidents.json`: 규칙 사건 목록. `incident_id`는 이 실행에서 생성된 식별자다.
- `normal_baseline.json`, `normal_baseline.normal.sqlite`: 정상 로그를 선택했을 때만 생성.
- `analysis.json`: 검색 이력, LLM 입력/응답, 검증 결과, 출처. 운영 API에는 필요한 공개 필드만 골라 반환한다.

## 백엔드 연결 계약

`analyze_incident_from_db(db, incident, normal_baseline, *, base_url, model, dry_run=False, rounds=10)`는 **Toby의 SQLite 스키마**를 받는다. 백엔드 저장소 연결에는 `backend/api/toby_adapter.py`의 `TobyStorageAdapter(database).analyze(job_id, incident_id, ...)`를 사용한다. 이 어댑터가 백엔드의 종료된 full 작업·사건·적용 정상 기준을 확인한다. 이후 `native_bridge.py`가 저장된 작업 전체의 message·PM·시각·원문 위치를 원본 파일/행 순서로 읽고 독립 실행과 같은 insert_event→reconstruct 경로로 Toby 메모리 DB를 구성한다. 직접 오류·알람·ABORT는 detect로 사건을 연결하고, BE 통계·구조 규칙 사건은 저장된 규칙·실행·근거를 검증해 연결한다. BE 트리를 LLM 트리로 복사하지 않으며 원본 파일을 다시 읽지도 않는다. 실제 모델 요청마다 보낸 원문 ID를 기록하고 최종 인용 ID가 그 원문에 있었는지도 확인한다. 요약에 ID만 등장한 행은 원문 인용으로 인정하지 않는다.

완료된 백엔드 DB를 별도 프로세스에서 점검할 때는 백엔드 앱을 종료한 뒤 다음 명령을 실행한다. 백엔드가 실행 중인 결과 폴더는 단일 소유 잠금으로 보호되므로 두 번째 작업자가 직접 열 수 없다. 실행 중 점검에는 백엔드가 승인한 읽기 스냅샷을 사용해야 한다.

```powershell
python scripts/run_toby_backend.py --result-directory C:\SHERLOG\results --job-id JOB_ID --incident-id INCIDENT_ID --dry-run --output C:\analysis\toby-dry-run.json
```

실제 모델 호출에서는 `--dry-run`을 빼고 `GMS_API_KEY`를 프로세스 환경에 설정한다. `--base-url`, `--model`, `--rounds`로 서버와 탐색 한도를 변경할 수 있다. `--base-url`과 `OPENAI_BASE_URL`에는 `/chat/completions`까지 포함한 전체 요청 URL을 지정한다. 사용자 정의 경로도 그대로 사용하며 경로를 자동으로 붙이지 않는다(-542). 출력 파일에는 프롬프트 감사 원장을 넣지 않으며, 원문 로그가 포함될 수 있으므로 로컬에 보관한다.

```python
from api.toby_adapter import TobyStorageAdapter

result = TobyStorageAdapter(database).analyze(
    job_id, incident_id, base_url=llm_base_url, model=llm_model,
    rounds=10, count_tokens=matching_sync_model_tokenizer,
)
```

`result["backend_refs"]`에는 백엔드의 문자열 `event_id`로 되돌린 `anchor_event_id`, `primary_event_id`, `first_observed_signal_id`, `last_observed_event_id`, 복수 `cause_candidates`, `sources`가 있다. 각 `sources` 항목은 `job_id`, `event_id`, `source_root`, `source_file`, `line_no`, `ts`, `source_module`을 포함한다. 경로 구분자와 시각의 문자열 표기는 BE 원문 링크 계약으로 되돌린다. `valid_for_publication`은 인용·출력 상태 검증이며 원인 정답을 뜻하지 않는다. 내부 숫자 ID는 원본 파일/행 순서로 생성된다. 공개 실행 ID는 동일한 Run 원문 또는 내용이 같은 중복 기록으로 BE 실행을 유일하게 확인할 때만 연결한다. 일치하지 않는 실행을 시간만으로 같은 실행이라고 표시하지 않는다.

`count_tokens(model, messages)`는 요청 전 입력 예산을 계산한다. 표준 factory는 모든 모델에 GPT-4o의 `tiktoken` 인코딩, 메시지 포맷 비용, 128토큰 여유분을 적용하고 추정한 입력과 예약 출력의 합이 30,000토큰을 넘으면 요청을 막는다. 다른 모델의 실제 토크나이저·chat template과 다를 수 있으므로 30,000토큰 준수를 보장하는 계산은 아니다. 사내 모델 적용 전 서버 응답 `usage`와 한도 초과 동작을 확인하고 필요하면 전용 계산기로 교체한다. 계산기를 제공하지 않는 독립 실험에서는 문자 수 제한만 적용된다. `private_prompt_audit`에는 각 실제 요청의 system/user 전문, 모델, 예약 출력, 사전 토큰 수, 서버 사용량, 응답 원문을 기록한다. API 응답으로 보내지 말고 서버 내부 검증·재현에만 사용한다.

백엔드 프로파일이 한 줄의 첫 번째 수치만 구조화했더라도 공통 `insert_event`가 원문 message에서 Toby 수치·템플릿을 추출한다. 정상 비교는 기준의 included 표본을 같은 native 실행으로 매핑한 뒤 독립 실행과 같은 `normal_baseline.from_databases`로 계산한다. BE 승인 표본 5개를 과거 평가의 96개로 임의 확대하지 않는다. 비교 대상 표본이 다르면 입력 전체도 같다고 주장하지 않는다. BE duration/승인 허용범위를 Toby의 수치 min/max와 동일한 기준이라고 표시하지 않는다.

native 검색에 편입하는 행은 원래 PM·message와 밀리초 시각을 전제로 한다. 대상 작업의 주변 행에 PM/시각이 없으면 실행·시간 귀속을 만들지 않고 `input_quality`로 분리한다. 누락 건수와 최대 10개 표본의 원문 발췌(각 400자), 파일·행, 물리적 앞뒤 위치를 전달하며 생략 여부를 표시한다. 전체 원문은 BE에 남는다. **선택 사건 기준점의 PM/시각이 없으면** 모델 호출 전에 `AI_INPUT_INVALID`로 거부한다. 해당 실행의 시작 경계만 불완전하면 확인된 사건 주변으로 제한 분석하고 누락 범위를 표시한다. 정상 기준 corpus의 PM/시각 누락과 승인된 정상 통계의 유효성은 별도로 검사한다. [부분 입력 처리](../../docs/TOBY_PARTIAL_RESULTS_2026-11-09.md)를 따른다.

원문 경로 충돌, 사건 실행의 유일한 매핑 실패, 지원하지 않는 시각 정밀도는 입력 오류다. 대상 작업이 20만 이벤트를 넘으면 선택 실행/Process의 시작~종료(미종료는 관측 끝)와 같은 PM의 앞 600초·뒤 120초, 직접 사건 근거로 범위를 줄이며 제한 사실을 입력에 남긴다. 줄인 범위도 20만을 넘으면 근거 예산 오류로 중단한다. 정상 corpus 재구성이 불가능해도 승인 통계가 있으면 기준 ID·저장 통계는 유지하고 원문 비교 불가를 명시한다. 승인 통계는 실행 평균/수행 시간, 원문 표본 범위는 개별 수치의 기술 통계로 구분한다. 이전 BE 트리 변환으로 자동 대체하지 않으며 DATA의 모든 프로파일 동등성을 검증한 것은 아니다. 다음 도구는 정상 원문 기반 비교를 점검한다.

```powershell
python scripts/check_toby_input_parity.py --result-directory C:\SHERLOG\results --reference-db C:\analysis\standalone\target.sqlite --reference-analysis C:\analysis\standalone\analysis.json --job-id JOB_ID --incident-id INCIDENT_ID --baseline-id BASELINE_ID --output C:\analysis\parity.json
```

이 진단은 독립 실행 DB와 events/executions/readings, 같은 표본의 정상 통계, 최초 system/user 프롬프트, 도구 반환을 비교하며 LLM을 호출하지 않는다. 선택 옵션 reference-analysis를 주면 기존 분석과 선택 사건도 같은지 검사한다. 정상 기준을 쓰지 않으면 baseline-id를 생략한다. 진단의 단일 reference DB는 대상 로그와 정상 표본이 같은 corpus인 조건을 지원한다. 여러 정상 source job은 실행 경로에서 지원하지만 이 진단에서는 별도 reference DB 대조가 필요하다.

| 필요한 값 | 의미 |
| --- | --- |
| `incident_id`, `kind`, `anchor_event_id` | 규칙이 선택한 사건의 ID, 종류, 기준 원문 이벤트 |
| `process_id`, `execution_id` | 사건이 속한 Process와 실행. 모르면 `null`을 유지 |
| `events.id`, `ts`, `pm`, `module`, `kind`, `message` | 통합 시계열 원문과 관측 위치 |
| `events.process_id`, `step_id`, `execution_id`, `association` | 실행 귀속과 연결 확실성 (`time_only` 등) |
| `events.source_file`, `source_line` | 원문 이동에 필요한 파일 상대 경로와 행 번호 |
| `executions.id`, `parent_id`, `kind`, `status`, `start/end_event_id`, `start/end_ts`, `recipe` | 실행 계층·경계. End가 없으면 `null` |
| `readings.event_id`, `metric`, `value`, `unit` | 원문에 실제 기록된 수치 |
| `normal_baseline` | `normal_baseline.py` 형식의 선택 정상 통계, 없으면 `None` |

### 공개 HTTP API

`TobyProvider`를 주입한 분석 서비스는 현재 `purpose=explanation`을 지원한다. [Toby 분석 API](../../docs/TOBY_ANALYSIS_API.md)와 [공개 DTO](../../backend/api/analysis_models.py)를 따른다.

```http
POST /api/jobs/{job_id}/incidents/{incident_id}/analyses
Content-Type: application/json

{"purpose": "explanation"}
```

백엔드는 작업·사건 소속과 입력을 확인하고 분석을 비동기로 접수한다. 접수 응답은 HTTP 202의 `Analysis`이며 `analysis_id`와 `Location`으로 조회한다. `reanalyze` 필드는 없고, 같은 작업·사건·목적의 진행 중 요청은 중복으로 거부한다. 완료 결과를 자동 재사용하는 옵션은 없다. 기존 결과는 조회하며, 다시 분석하려면 새 POST를 보낸다. LLM API 주소·모델·탐색 한도는 서버에서 설정한다.

| 동작 | 경로 |
| --- | --- |
| 상태·결과 조회 | `GET /api/jobs/{job_id}/analyses/{analysis_id}` |
| 취소 | `POST /api/jobs/{job_id}/analyses/{analysis_id}/cancel` (본문 없음) |
| 해당 사건의 분석 이력 | `GET /api/jobs/{job_id}/incidents/{incident_id}/analyses` |

공개 응답의 최상위 `status`는 `queued/running/completed/failed/cancelled`다. 완료된 Toby 결과는 `response.engine="toby"`, `response.toby` 아래에 역할별 위치·복수 원인 후보·지지/반증 근거·관련성 이유·복구 상태·실제 조회 기록(`retrieval_history`)·입력 품질(`input_quality`)을 담는다. 원문 이동에는 BE 문자열 ID와 `sources`를 사용한다. `response.limitations`, `response.usage`, `validation`도 함께 반환한다. 프롬프트 전문과 비공개 감사 원장은 공개 응답에 포함하지 않는다.

### 독립 실행의 내부 결과 예시

아래는 독립 실행 `analysis.json`의 핵심 필드를 발췌한 설명용 예시다. 완전한 공개 HTTP 응답 예시는 아니다. 숫자 ID는 해당 Toby 작업 DB 안에서만 의미가 있다. 공개 API 변환 시 `backend_refs`와 `sources`로 BE 문자열 ID·원문 파일·시각·행을 연결한다.

```json
{
  "status": "VALID_CITATIONS",
  "incident": {"incident_id": "I-000003", "kind": "ABORTED_EXECUTION", "anchor_event_id": 28},
  "answer": {
    "primary_event_id": 193,
    "roles": {
      "first_observed_signal_id": 192,
      "abort_observation_event_ids": [194, 28],
      "last_observed_event_id": null,
      "parallel_context_event_ids": [],
      "cause_status": "direct_log_evidence"
    },
    "findings": [{"event_id": 193, "evidence_event_ids": [192], "observation_status": "directly_observed", "incident_relation": "direct_log_link", "recovery_status": "not_observed", "description": "관측된 오류 설명"}],
    "cause_candidates": [{"lead_event_id": 193, "supporting_event_ids": [192], "evidence_strength": "high", "physical_cause_status": "not_confirmed"}],
    "parallel_assessments": [],
    "physical_cause_confirmed": false,
    "limitations": ["실제 하드웨어 원인은 로그만으로 확인되지 않음"]
  },
  "sources": [{"event_id": 192, "source_file": "gas.log", "source_line": 12, "source_module": "GAS_CTRL", "ts": "2026-10-30T10:00:01.000"}],
  "invalid_citation_ids": [],
  "attribution_validation": {"first_signal_link_supported": true, "first_signal_basis": "earlier_cited_same_execution_signal"}
}
```

`first_observed_signal_id`는 사건 관련성이 확인된 가장 이른 이상 관측, `primary_event_id`는 엔지니어가 먼저 열 핵심 원문이다. `last_observed_event_id`는 `OPEN_AT_CAPTURE_END` 또는 `END_NOT_RECORDED` 사건에서 미종료 실행·미종료 자식의 마지막 관측 원문만 가리킨다. ABORT End처럼 종료가 확인된 사건을 포함한 나머지 사건에서는 `null`이다. 실제 제공 원문에서 위치를 확인할 수 없으면 추정 ID를 채우지 않는다. 이를 어긴 응답은 자동으로 값을 지워 성공 처리하지 않고 `INVALID_ROLE_OUTPUT`으로 보존한다. End가 없는 사건에서 첫 이상 원문이 없으면 `first_observed_signal_id=null`이 정상적인 표현일 수 있다. `cause_candidates`는 배열이며 근거 강도는 로그 **근거의 강도**이지 물리적 원인 확률이 아니다. `VALID_CITATIONS`는 원문 ID 검증을 통과했다는 뜻이지 원인 정답 인증이 아니다.

## 검증 범위와 남은 과제

2026-10-30 합성 로그 30건(`gpt-4o`, 온도 0, 최대 탐색 5라운드)의 실제 재호출에서 정답 근거 원문은 30/30건 입력에 있었고, 단절 9/9건은 마지막 관측 위치를 맞혔다. 나머지 21건의 첫 신호는 18/21건, 역할에 맞는 위치를 합친 수치는 **27/30건**이다. 당시 최종 결정적 검증 코드를 같은 실제 LLM 응답에 재적용한 결과는 19/21건, 합계 **28/30건**이었다(추가 LLM 호출 없음). 직접 오류가 있는 18건 모두 적어도 한 핵심 오류 후보를 제시했지만, 독립 오류 두 개를 모두 후보로 올리는 데는 2/2건 실패했다. 30건 모두 인용 ID는 유효했고, 복구된 경고를 핵심 후보로 올린 사례는 없었다. 새 호출 총 95회, 입력 705,770토큰, 출력 14,320토큰이었다. 이 집합은 이전 실패를 우선 뽑은 **동일 합성 생성기** 사례다. 실제 설비 성능으로 일반화할 수 없다.

현재 공개 서비스에는 `toby-v1` 동적 원문 검증, 비공개 요청 감사, 결과 조회, 진행 중 중복 요청 차단, 소유 worker의 취소·600초 제한이 연결돼 있다. 인증/접속/토큰/용량/저장 오류를 분리하고, 최종 DB 저장 일시 실패를 재시도한다. FE의 상태 조회 일시 실패도 최대 3회 재조회한다. 초기 `evidence-v1` 고정 패킷과 별도 경로다. 과거 입력 대조는 [독립/BE 입력 대조](../../docs/TOBY_INPUT_PARITY_RESULTS.md), 이번 실제 GPT-4o 호출은 [2026-11-09 연동 검증](../../docs/TOBY_INTEGRATION_AUDIT_2026-11-09.md)을 따른다. 연동 성공은 원인 추론 정확도를 보장하지 않는다.

남은 검증은 다음과 같다.

- 최신 코드·모델·프롬프트를 고정한 30건 재평가. 위 **28/30은 2026-10-30 저장 응답의 재검증 기록**이며 현재 버전의 새 호출 성능을 뜻하지 않는다. 당시 첫 신호 오답 2건과 복수 직접 오류 누락 2건의 개선 여부도 별도 확인해야 한다.
- 실제 설비·사내 모델·다양한 파싱 형식에 대한 품질 검증. 인용 ID·출처 검증 통과는 물리적 원인이나 설명 내용 전체의 정답을 보장하지 않는다. 공개 검증도 `numbers/claims=not_checked`, `causal_correctness=not_verified`를 구분한다.
- 하루 176MB급 실제 부하 검증. 기본 20만 이벤트 이하 작업은 전체 corpus를 유지하고 초과할 때만 사건 범위로 제한한다. 합성 210,009줄 중 선택 범위 9줄과 원인 단서 보존을 확인했지만, 하나의 사건 범위가 20만 줄을 넘는 경우 및 임의의 과거·다른 PM까지 탐색하는 범용 DB 도구로 전환한 것은 아니다.

## 파싱 프로파일 변경 이력

아래는 이전 버전에서 수행한 실험과 당시 한계다. **현재 주입 클래스·호출 예산·지원 상태는 문서 앞의 ‘현재 연결 상태’를 따른다.** 예를 들어 v18의 파일명 미완료는 v19 보완 전 기록이다.

당시 파싱 프로파일 생성은 `profile-proposal-v18-alarm-payload`(-301)이다. 선택 PM과 다른 Alarm도 헤더에서 태그를 버리지 않고 원문 PM을 `module`로 추출한다. 실제 GPT-4o 공개 API 표본580줄 생성과 Alarm17줄 필드 보존을 확인했으며, 전체 파일명 일반화는 별도 미완료다. [결과·제한](../../docs/PROFILE_STAGED_RESULTS.md#선택-pm과-다른-알람의-원문-보존)을 따른다.

당시 파싱 프로파일 생성은 `profile-proposal-v17-file-ownership`이다. 파일명과 반복된 본문 출처·실행 경계가 같은 모듈을 가리킬 때 `submodule` 파일명 캡처를 요구하고, 누락된 캡처를 저장 규칙에 보완한다. 혼합 모듈 파일에 단일 소속을 붙이지 않으며 수동 승인과 Toby 분석 로직은 유지한다. 569줄의 실제 GPT-4o 생성→파싱→사건 저장→선택 사건 분석에서 하위 실행 부모 연결 35/35, 중복 Run 오탐 0건을 확인했다. [조건·결과·한계](../../docs/PROFILE_STAGED_RESULTS.md#파일명-소속-추출-보완)를 따른다.

이전 v16은 `profile-proposal-v16-source-origin-errors`다. 원문으로 확인한 Process문법·경로/인자·결과/상태·ERROR출처를 보완하며 같은 요청의 검증된 동일본문 규칙만 재사용한다. 각 종류 전체선택표본을 다시 검사하고 요청이 끝나면 공유내역을 폐기한다. 실제실험/지원범위는 [기록](../../docs/PROFILE_STAGED_RESULTS.md#공정-문법-및-출처-검증-보완)을 따른다. Toby원인분석·공개API·승인과기존예산은유지한다.

당시 파싱 프로파일 생성은 `profile-proposal-v14-source-argument-preservation`이다. 공정 인자·WARNING 역할·알람 본문 경계를 보완하고 미등록 본문은 관측 헤더와 함께 `unparsed`로 보존한다. 실제 GPT-4o 생성 후 선택한493줄과 기존219줄 전체를 DATA에서 검사했다. 대표 파일 API 검증과 전체 검사를 구분하며 미등록 오류 자동 탐지를 보장하지 않는다. [당시 결과·범위](../../docs/PROFILE_STAGED_RESULTS.md#공정-인자와-미등록-메시지-보완)를 따른다.

당시 파싱 프로파일 생성은 `profile-proposal-v13-representative-examples`다. 모델 원문은 그룹별 대표/실패 예시로 제한하고 실제 토큰 크기로 축소하며, worker의 전체 선택표본 검사를 유지한다. 생략한 변형의 검사 실패는 후속 모델 입력에 반영한다. 관련161검사와 기존219줄의 실제 생성/저장/원본 검증은 통과했다.493줄의 예산 초과는 해소됐지만 공정 인자 누락4줄 때문에 전체 생성은 실패했다. [구현·실패·남은 범위](../../docs/PROFILE_STAGED_RESULTS.md#대표-원문과-전체-선택-표본-검증)를 먼저 따른다.

당시 프로파일 생성 버전은 `profile-proposal-v12-source-error-frame`이다. 명시적 ERROR 규칙의 고정 문구는 해당 그룹 원문에서 보존하고 확인된 변수 위치만 캡처한다. 다른98줄/기존219줄의 실제 GPT-4o 새 생성→저장→원본98/98·219/219와 이전 오타 정규식의 추가LLM0회 재현을 통과했다. 지원 문법의 구조 검증 결과이며 필드 의미/실설비/원인 판단 성능은 별도다. [구현·검증 범위](../../docs/PROFILE_STAGED_RESULTS.md#원문으로-error-고정-문구-보존)를 먼저 따른다.

당시 프로파일 생성 버전은 `profile-proposal-v11-capture-value-feedback`이다. Alarm의 원문 시각/등록PM 헤더 일반화와 metadata/수치 라벨 경계를 보완하고, 실제 문자열과 캡처 패턴의 충돌을 비공개 피드백에 제공한다. 관련146검사와 기존219줄의 실제 생성→저장→원본219/219는 통과했다. 다른 합성98줄은 모델의 원문 문구 오타1행 때문에 전체 생성에 실패했으며 범용성 확보로 해석하지 않는다. [새 형식의 실패와 검증](../../docs/PROFILE_STAGED_RESULTS.md#다른-로그-형식의-실패와-필드-경계-보완)을 먼저 따른다.

v8 당시 파싱 검증: v8 실제 GPT-4o API 생성→저장→원본 재검증에서 복합219/219(Sequence80·Submodule130·Alarm9)를 확인했다. 제안59.890초·원본 검증 포함62.047초이며 수동 승인 전 validated 상태다. 필드 의미 검토는 남아 있고 Toby의 장애 원인 분석 정확도 수치와는 별개다. [중간 실패와 최종 결과](../../docs/PROFILE_STAGED_RESULTS.md#마지막-변수-보존과-최종-실호출-complex_22)를 함께 확인한다.

프로파일 생성 후속 버전은 `profile-proposal-v8-source-metadata-header`다. 원문 위치가 확인된 헤더·코드 메타데이터를 보존하고, 원문으로 검증되는 함수/수치/문자열 기록의 구조 오류를 보정한 뒤 전체 검사를 수행한다. 가명 식별자는 저장 규칙의 상수로 두지 않고 공정 인자를 센서값/단위로 단정하지 않는다. `backend/parsing/proposal_rule_repairs.py`의 보정은 저장 프로파일에 반영하며 검토 수치를 남긴다. 규칙 순서 보정과 실제 선택 원문 기반 템플릿은 유지한다. 실제 실행/원본 검증과 미확인 의미는 [당시 실험](../../docs/PROFILE_STAGED_RESULTS.md#원문-구조-기반-헤더필드-보정)을 따른다.

필드 검증 후속은 BE의 PM 메타데이터·원문 위치와 비교하고 식별자 변형을 시험한다. `proposal_fields.py`는 확인 가능한 역할만 검사하며 이전 후보의 임의 값을 정답으로 고정하지 않는다. 공개 generation의 `field_validation`은 코드 검사/검토 사유다. [당시 결과](../../docs/PROFILE_PROPOSAL_RESULTS.md#필드-역할단위일반화-검증-추가-2026-11-04)는 단순 형식 개선과 복합 형식 실패를 구분한다.

같은 날 프로파일 v5 후속: 선택 원문을 문장 모양별로 묶고, `profile_patch.py`로 실패 규칙/미매칭 그룹만 수정한다. 서버의 `proposal_templates.py`가 실제 원문과 named capture로 템플릿을 구성한다. 전체 표본 재검사·최대 호출 수·토큰/시간 제한은 유지하며 GPT-4o JSON 객체 응답 옵션을 사용한다. [부분 수정 계약](../../docs/PROFILE_PROPOSALS_API.md#문장-묶음부분-수정서버-템플릿)과 [실패를 포함한 평가](../../docs/PROFILE_PROPOSAL_RESULTS.md#문장-묶음부분-수정원문-템플릿-2026-11-04)를 참고한다.

2026-11-09 -487: 많은 편차의 입력 분할·추가 설명은 `deviation_batches.py`, 반복 수치 이력 구간 요약은 `parameter_history.py`가 담당한다. 사건 카드와 편차 계산식을 합치는 기능이 아니다. 추가 설명 요청은 교정 포함 최대 6회이며 미검토·실패를 따로 반환한다. [계약·한도·실호출 검증](../../docs/TOBY_DEVIATION_BATCHES_2026-11-09.md)을 먼저 확인한다. 게시 상태는 MR !373, 별도 화면은 -488의 MR !374를 따른다.
