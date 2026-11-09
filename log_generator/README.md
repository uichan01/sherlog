# SEMES 합성 로그 데이터셋 생성기

현재 구현 범위는 **S0~S5, RS0~RS2**입니다. SEMES 측 보안 사유로 실제 설비 로그를 제공받지 못했으므로, 제공된 더미 로그를 기반으로 LLM 평가용 시나리오 로그를 생성합니다. 함께 복사한 `log_gen.py`의 레시피별 Step/Function 목록, 메시지 형식, 시간별 sequence·서브모듈 파일 구성을 재사용합니다. 입력 자료에는 ZIP 원본 대신 압축 해제된 `dummy_logs_success`, `dummy_logs_error` 디렉터리가 있습니다.

## 기존 생성기 분석

- `build_recipe_steps()`가 레시피명 해시로 8~12개 Step과 Step당 1~4개 병렬 Submodule/Function을 고정합니다. 각 Function 내부에 1~4개의 무작위 Subfunction을 생성합니다.
- 정상 Process는 모든 Step을 완료하고 SUCCESS, 오류 Process는 무작위 Step의 마지막 호출을 ABORTED로 만든 뒤 Process ERROR → End ABORTED → Run ABORTED를 출력합니다.
- 원본에서는 호출 계획의 Function 이름과 실제 `generate_function_session()`의 Function 이름이 **독립 추첨**됩니다. Process ERROR는 계획 이름을 쓸 수 있어 실제 실패 Function과 어긋날 수 있습니다.
- 정상 Subfunction 시간은 번호별 기본값 ±3ms입니다. ERROR/Timeout에서는 별도 지연을 뽑습니다. `Runtime is ...`는 실제 경과 시간과 무관한 난수입니다. 수치 파라미터는 조건과 무관한 균등 난수이고 ERROR 발생 여부도 별도 추첨입니다.
- 모든 원본 이벤트는 해당 Submodule 파일에 기록됩니다. Process 전체 이벤트와 일반 Function의 Run/End만 sequence 파일에 중복 기록됩니다. 파일은 날짜·시간별로 나뉩니다.

## 생성 규칙과 범위

| 시나리오 | 주입 규칙 | 결과 |
| --- | --- | --- |
| S0 | 첫 Step의 Function에서 복구 가능한 Timeout ERROR와 재시도 성공 | Process SUCCESS, 핵심 오류 없음 |
| S1 | 첫 Step에는 무관한 복구 ERROR, 두 번째 Step 마지막 Function에 직접 Sensor Read ERROR | Function ABORTED와 Process 중단 전파 |
| S2 | 첫 Step에는 무관한 복구 ERROR, 두 번째 Step 마지막 Function에 지연 WARNING 후 WaitSeconds ERROR | 첫 징후와 직접 ERROR를 분리, Process 중단 |
| S3 | 두 번째 Step 마지막 Function을 한 번 더 실행하거나 Subfunction End 하나를 누락 | Process SUCCESS, ERROR 없는 구조 이상. 누락형은 End 대응 검사에서 명시적 예외 |
| S4 | 두 번째 Step 마지막 Function의 `submodule2 temp` 세 측정값에 이동·점진 변화·변동성 증가 중 하나를 주입 | Process SUCCESS, ERROR 없는 수치 이상 |
| S5 | 두 번째 Step 마지막 Function에 직접 ERROR, 이후 두 Submodule 파일에 중단 알람, 별도 Function 두 개에 복구 가능한 ERROR | 직접 오류·전파·무관 오류의 우선순위 구분 |
| RS0 | Etch Step에서 `AGN_GSP.setflow`가 `PHY_GAS01.setflow`를 호출. 밸브 Open 명령 뒤 낮은 유량과 직접 ERROR를 PHY 파일에 기록 | PHY → AGN → FNC_PROC 순서로 ABORTED. Sequence에는 호출·종료 전파가 보임 |
| RS1 | Etch Step 중 `VALUE_INTERLOCK` 알람 하나만 기록. 원래 호출된 Function과 FNC_PROC는 ABORTED | 센서의 ATM 오인식은 가설로만 보관. 직접 원인 ERROR/센서값 로그 없음 |
| RS2 | 두 번째 Step의 Function과 Subfunction을 시작한 직후 로그 종료 | 종료·ABORTED 로그 없음. Recipe Step 일부만 진행하고 Run/End 짝이 열려 있음 |

지연과 Timeout의 관계, 온도·시간 분포는 **평가용 합성 가정**이며 검증된 HW 인과관계가 아닙니다. 정상 수치는 레시피·Subfunction별 기준에 작은 변동을 더합니다. Function `Runtime`은 생성된 실행 경과 시간으로 계산합니다. 병렬 Function은 호출 계획에 있는 이름으로 기록하고, Step은 모든 병렬 호출의 종료 후 진행합니다.

각 Run은 `datasets/synthetic/<시나리오>_NNN/` 아래에 `logs/`, `alarm/`, `ground_truth.json`, `event_mapping.json`, `labels.jsonl`, `metadata.json`을 갖습니다. **LLM 입력에는 `logs/`와 `alarm/`만 전달**하세요. 이벤트 ID는 로그 메시지에 들어가지 않으며, `event_mapping.json`은 동일 이벤트의 서브모듈·sequence 위치를 모두 담습니다. Ground Truth는 합성 시나리오에서 주입한 사건만 정답으로 표시하며 `target_process_start_event_id`로 배경 Process와 평가 대상을 구분합니다.

한 Run은 대상 Process 외에 하루에 분산된 독립 Function 300회와 정상 배경 Process 최소 10회를 포함합니다. 레시피마다 로그 길이가 달라 총 6,500행에 도달할 때까지 배경 Process를 보충합니다. 원본 더미 로그의 파일 수·행 수에 가까운 평가 입력을 만들기 위한 구성입니다. 배경 Process는 대상 Run의 이상 주입과 별개로 SUCCESS로 완료됩니다. 한 PM에서는 한 번에 한 공정만 돌므로, 배경 Process(뒤따르는 POST 포함)가 다른 공정과 시간이 겹치면 버리고 시작 시각을 다시 뽑습니다. S0~S2·S5에서 배경 Function의 복구 가능한 Timeout은 두 건으로 제한하고, S3·S4에서는 ERROR 없이 생성합니다. 실제 배경 실행 횟수는 Run별 `metadata.json`에 기록됩니다.

SUCCESS로 끝난 PROC(대상·배경 모두) 뒤에는 2초 뒤 POST 실행이 이어집니다. POST는 웨이퍼 없이 도는 ISD 공정이라는 멘토 설명을 따라 별개 레시피(`TEST_ISD_01`·`TEST_ISD_02`, 레시피 이름으로 정한 3~5 Step)를 쓰고, `FUNC_FNC_POST_HH.log`와 sequence에 기록됩니다. 중단되거나 끊긴 PROC 뒤에는 POST가 없습니다. 4차 멘토링(10-29) 답에 따라 POST 시작 줄에는 LOT·웨이퍼·슬롯을 넣지 않습니다. 나머지 모양(Job 번호 `PJ1@시각`, 레시피 경로)은 **PROC 줄과 같다고 가정**했습니다. POST 실행 수와 레시피는 `metadata.json`의 `post_process_runs`·`post_recipe`에 기록되고, 검증기는 PROC·POST가 한 세트로 나오는지 확인합니다.

`alarm/YYYYMMDD.log`는 멘토가 준 SCAMS 알람 형식(`dummy_logs/Alarm log format.txt`)의 날짜별 파일입니다. 모듈 로그의 `ALARM OCCURRED : [N]` 줄마다 같은 시각에 ACT 줄(ID는 7자리로 채움)이 있고, 수십 초 뒤 작업자의 RCV(`By:admin, RID:...->Clear`)와 CLR이 이어집니다. 이 연결은 `ground_truth.json`의 `scams_alarm_lines`에 있습니다. 그 밖에 형식 예시를 본뜬 배경 알람 4~6건이 들어가고, 그중 CLR 한 줄은 일부러 `[Severity:N]`을 뺐습니다(`metadata.json`의 `scams_missing_severity_lines`). PM 이름은 모듈 로그와 같은 `Module1`입니다. 알람은 별도 난수로 뽑으므로 `logs/`의 내용은 알람 파일이 없던 때와 같습니다.

`labels.jsonl`은 `logs/`·`alarm/`의 모든 줄에 대한 줄별 필드 정답입니다. 한 줄이 JSON 하나이고, 필드 이름은 DATA 출력(`ParsedEvent`)과 같습니다: `source_root`(`Module1` 또는 `alarm`), `source_file`, `line_no`, `generator_event_id`(`event_mapping.json`의 키, 배경 알람은 null), `log_type`, `ts`, `pm`, `event_type`, `level`, `process_type`, `submodule`, `function`, `args`, `status`, `params`. 정답은 생성기가 줄을 만드는 자리에서 붙이고, 레벨만 설계 문서 6.3의 규칙으로 정합니다. LLM 프로파일을 채점할 때 쓰므로 LLM에는 보내지 않습니다. backend의 `tests/test_generator_labels.py`가 기본 프로파일로 읽은 결과와 정답이 모든 줄에서 같은지 확인합니다.

## 사용

```bash
python log_generator/generate_dataset.py --all --seed 42
python log_generator/generate_dataset.py --scenario S2 --count 5 --seed 42
python log_generator/generate_dataset.py --scenario RS0 --count 5 --seed 42
python log_generator/generate_dataset.py --scenario S0 --count 3 --seed 7 --normal-variation 0.2 --noise-ratio 0.1
python log_generator/validate_dataset.py --dataset datasets/synthetic
python log_generator/test_dataset.py -v
```

## 합성 사이트 (여러 PM·여러 날짜)

모듈 → 날짜 → 하루 전체 분석 흐름을 시험하는 데이터는 `generate_site.py`로 만듭니다(S15P31B107-170). 기본은 PM 3대 × 2일(2026-10-06~07)이고 로그는 약 6MB입니다.

```bash
python log_generator/generate_site.py --output datasets/site-small
python log_generator/generate_site.py --output datasets/site-small --pms 3 --days 2 --seed 42
```

```
<output>/
  20261006/PM1/sequence_00.log, Submodule1_00.log, FUNC_FNC_PROC_00.log, FUNC_FNC_POST_00.log, …   Base\날짜\모듈 폴더(1차 멘토링 구조)
  20261006/PM2/ …  20261006/PM3/ …  20261007/…                                                        폴더는 PMn, 로그 줄 머리는 [Modulen]
  Module1_alarm/20261006.log  Module2_alarm/ …  Module3_alarm/ …                                      PM마다 SCAMS 알람 루트
  truth/labels.jsonl  processes.jsonl  metadata.json  noise.json
```

- 줄 모양과 줄별 정답은 `generate_dataset.py`의 `RunBuilder`를 그대로 씁니다. PM n의 줄 머리와 레시피 경로는 `Module<n>`입니다.
- PM마다 공정(PROC → 2초 뒤 POST)을 날짜를 넘어 이어서 돌립니다. 공정 사이 대기는 15~45분, PM마다 하루 약 22장입니다. Step 길이의 기준은 레시피·Step마다 고정(PROC 60~300초, POST 30~120초)이고, 실제 길이는 노이즈 N6만큼 흔들립니다.
- 웨이퍼 배정(S15P31B107-171, 4차 멘토링): FOUP(LOT `DUMMYLOT001`, `DUMMYLOT002`, …)마다 웨이퍼 25장이고 로드 포트는 A·B·C를 차례로 씁니다. 웨이퍼 k(슬롯 k-1)는 PM ((k-1) mod PM 수)+1이 맡아, PM n 로그의 PROC 줄 웨이퍼 값은 늘 `LOT.<포트>0n`입니다(3대면 PM1이 슬롯 0·3·6…). PM마다 제 몫을 차례로 돌고 FOUP 경계에서 서로 기다리지 않습니다. POST 줄에는 LOT·웨이퍼가 없습니다.
- PROC 안의 함수 Run 뒤에는 `wafer id : Wafer<k>` 줄이 있고, 한 공정 동안 값이 바뀌지 않습니다(멘토 더미는 줄마다 무작위).
- 자정 넘김: PM1은 날이 바뀌기 전 마지막 PROC를 23시 50분대에 시작해 자정 뒤에 끝내고, POST는 다음 날 폴더에서 시작합니다(그 전 공정이 끝나면 그때까지 쉽니다).
- 공정과 무관한 Submodule 함수 실행을 PM마다 시간당 10회 넣습니다. 같은 Submodule 안에서는 함수 실행이 다른 함수끼리도 겹치지 않게 다시 뽑습니다(-173). Subfunction 줄에는 함수 이름이 없어 겹치면 BE 2가 귀속을 가리지 못하기 때문입니다. 겹친 실행(N3)은 노이즈로도 넣지 않습니다(11-06 결정).
- 알람은 PM마다 날마다 공정과 무관한 4~6건(노이즈 N4)입니다. 알람 줄의 PM 이름은 `PM<n>`이라 로그 줄 머리 이름(`Module<n>`)과 다릅니다. 분석 설정에서 모듈의 별칭(`aliases`)으로 잇습니다(`metadata.json`의 `pm_aliases`). 설정은 설비마다 알람 파일 하나라, 기본(PM마다 알람 루트)은 PM마다 설비를 하나씩(`EQ1`~`EQ3`) 등록합니다. `generate_site(..., alarm_layout="equipment")`면 설비 하나에 `alarm/YYYYMMDD.log` 하나로 씁니다.
- `generate_site(..., scenarios={PM 번호: (시나리오, "HH:MM")})`는 첫날 그 시각 뒤 첫 공정을 `generate_dataset.py`의 그 시나리오 대상 공정으로 만듭니다. 사건 정답은 `truth/incidents.json`(핵심 오류·전파·관련 알람·확인할 곳, 근거는 출력 폴더 기준 `날짜/모듈 폴더/파일:행`·알람은 `alarm/날짜.log:행`, 원인은 가설)입니다. 넣을 자리가 없거나 없는 PM·시나리오면 오류를 냅니다.
- 모든 파일은 CRLF·UTF-8이고, 기록이 없는 시간에는 시간 파일이 없습니다. 같은 시드면 바이트 단위로 같습니다.
- 출력 폴더가 비어 있지 않으면, 이 생성기가 만든 폴더(`truth/metadata.json`의 `generator`)일 때만 지우고 다시 씁니다. 실제 로그 폴더를 잘못 가리켜도 지우지 않습니다.
- `truth/labels.jsonl`은 모든 줄의 필드 정답입니다. `source_root`는 모듈 로그면 로그에 적힌 PM 이름(`Module1`), 알람이면 알람 루트 폴더 이름(`Module1_alarm`·`alarm`)이고, `source_file`은 출력 폴더 기준 상대 경로(`20261006/PM1/…`)입니다. 알람 줄의 `pm`은 별칭을 적용한 이름(`Module1`)입니다. backend의 `tests/test_site_generator.py`가 기본 프로파일로 읽은 결과와 비교합니다.
- `truth/processes.jsonl`은 공정 하나(PROC·POST 따로, D03)에 한 줄입니다: `pm`·`folder`·`process_type`·`recipe`·`lot`·`wafer`·`slot`(POST는 비움)·`date`(시작 날짜)·`start_ts`·`end_ts`·`status`(End가 없으면 비움)·`scenario`(넣은 대상 공정만)·`evidence`(공정 파일의 시작 줄 `날짜/모듈 폴더/파일:행`). 테스트가 기본 프로파일로 읽은 공정 시작과 수·날짜·위치가 같은지 확인합니다.
- 4차 멘토링 시나리오(-172), 사이트 검증기(-174)는 뒤 작업입니다.

#### 노이즈 (S15P31B107-173)

사건이 아닌 흔들림을 넣고 정답에 노이즈로 표시해, 프로그램이 잘못 짚은 수(오탐)를 잴 수 있게 합니다(생성기 계획 5장). 비율은 `truth/metadata.json`의 `noise`, 실제로 넣은 위치는 `truth/noise.json`에 씁니다. 실제 규모 하루(`--day`)는 측정용이라 넣지 않습니다.

| ID | 내용 | 기본 비율 | 정답 |
|---|---|---|---|
| N1 | 문자열 끝 줄바꿈이 남긴 빈 줄(10-29 멘토). 파서는 이벤트 없이 `blank`로만 셉니다(-231) | sequence에 같이 쓰지 않는 줄 5,000줄에 1 | `noise.json`의 `blank_lines`(빈 줄 위치) |
| N1 | 메시지가 두 줄로 쪼개짐. 둘째 줄은 줄 머리 없이 메시지 끝 단어이고, 기본 프로파일(continuation 꺼짐)은 못 읽은 줄로 남깁니다. 모양은 가정(멘토 샘플 대기)이고 N5의 ERROR·WARNING 줄에만 생깁니다 | 그 줄의 1/16(전체로 약 50,000줄에 1) | `split_lines`, 둘째 줄의 줄별 정답 `noise: "N1"` |
| N2 | PM이 쉬는 구간. 정시에 시작해 그 시간에는 그 PM의 파일이 없습니다. 앞 구간 02~11시, 뒤 구간 12~21시 안이라 자정 넘김과 겹치지 않습니다 | 날마다 1~2구간, 구간마다 2~3시간 | `idle` |
| N4 | 공정과 무관한 알람 ACT·CLR(반은 RCV도) | PM마다 하루 4~6건 | `background_alarms`(ACT 위치), 알람 줄 정답 `noise: "N4"` |
| N5 | 공정 시간 밖 함수의 복구된 `ERROR : Timeout Error` → `WARNING : retry after Timeout Error` → `Retry SUCCESS.` 공정 안이면 패치·모듈 비교가 고른 공정의 차이로 세므로 공정 시간 밖에만 둡니다 | 공정 밖 함수 실행의 1/60(PM마다 하루 약 2건) | `recovered_errors`(ERROR 위치), 세 줄의 정답 `noise: "N5"` |
| N6 | Step 길이의 PM별 고정 차이와 흔들림. M1(Step 하나가 1~3초 김, 멘토: 1초 차이도 특이사항)보다 충분히 작게 둡니다 | PM별 ±150ms 안, σ 100ms(정상 기준 세트는 σ = 기준 × cv) | `step_offset_ms`, `step_jitter_ms`. `baseline_truth.json`의 평균에도 듭니다 |

N3(같은 Submodule 안 겹친 실행)는 넣지 않습니다. backend의 `tests/test_site_generator.py`가 빈 줄·쪼개진 줄이 정답 위치에만 있는지, 기본 프로파일이 빈 줄을 건너뛰고 둘째 줄을 못 읽은 줄로 남기는지, 쉬는 구간에 파일이 없는지, N5가 공정 시간 밖이고 바로 뒤에 `Retry SUCCESS.`가 오는지, 로그에서 잰 Step 길이의 흔들림이 1초의 절반 안인지 확인합니다.

### 실제 규모 하루 (`--day`, S15P31B107-175)

```bash
python log_generator/generate_site.py --day --output datasets/site-day
python log_generator/generate_site.py --day --output datasets/site-day --pms 1 --size-mb 176 --submodules 90
```

파싱 속도·저장 측정용입니다(설계 문서 9장). PM 3대 × 1일, PM마다 약 176MB·205만 줄·파일 2,200여 개(Submodule 90개 + sequence·PROC·POST, 24시간)로 실제 환경 수치(하루 176MB·2,231개)에 맞춥니다. 3대를 만드는 데 2분쯤 걸립니다.

- 공정은 사이트와 같게 짜고, 남은 시간은 Submodule마다 시간당 같은 바이트가 되게 공정과 무관한 함수 실행으로 채웁니다. Submodule 16 이상은 공급 생성기 15개의 함수 목록을 돌려 씁니다. 같은 Submodule 안의 함수 실행은 다른 함수끼리도 겹치지 않습니다(-173). 노이즈는 넣지 않습니다.
- 한 시간씩 만들어 바로 쓰므로 하루치를 메모리에 쌓지 않습니다. 시간을 넘긴 실행의 줄은 다음 시간 파일에 씁니다.
- 줄별 정답·시나리오·알람 파일은 없습니다. 정답은 `truth/processes.jsonl`(위 사이트와 같은 형식)뿐입니다.
- 측정: backend에서 `python -m parsing.bench "../datasets/site-day/{날짜}/PM1" 20261006 --workers 1 4 8`.

### 멘토 시연 세트 (`--demo`, S15P31B107-207)

```bash
python log_generator/generate_site.py --demo --output datasets/demo
```

설비 하나(`EQ1`)에 PM 3대 × 1일(2026-10-06), 알람 파일 하나(`alarm/20261006.log`)입니다. PM1 10시 뒤 첫 공정은 S1(직접 오류로 공정 중단), PM2 13시 뒤는 RS0(PHY → AGN → FNC_PROC 호출 연쇄 중단), PM3 15시 뒤는 RS1(인터록 알람만, 원인 로그 없음)이고 나머지 공정은 정상입니다. 폴더 안 `README.md`에 분석 설정값(설비 ID·모듈 경로·별칭·알람 경로)과 나와야 하는 사건의 근거 파일·행이 자동으로 적힙니다. 로그는 약 3MB입니다.

### 패치 전후 비교 세트 (`--ab`, S15P31B107-211)

```bash
python log_generator/generate_site.py --ab --output datasets/patch-ab
```

패치 전후 비교(FR-18)의 계산·화면을 검증하는 데이터입니다. `<output>/A`(패치 전)는 같은 시드로 만든 보통 사이트와 바이트까지 같고, `<output>/B`(패치 후)는 A를 다 만든 뒤 아래 세 가지만 바꿉니다. 두 폴더 모두 위 사이트와 모양이 같습니다. 기본은 PM 3대 × 1일입니다. 자정을 넘는 공정이 없어 PM·날짜 하나의 분석이 차이 정답의 날짜 하나와 그대로 맞습니다(`--days`로 늘릴 수 있습니다).

| 항목 | B에서 바뀌는 것 | 생성기 상수 |
|---|---|---|
| Step 시간 | `TEST_RCP_02` PROC의 Step 2(`STEPNAME4`)가 실행마다 60초 길어집니다. 그 뒤 줄(이어진 POST 포함)이 60초 늦어져 그 PROC 전체 시간도 60초 늘고, 다음 공정 시작은 A와 같습니다(그 사이 대기가 60초 줍니다) | `PATCH_STEP` |
| 이벤트 빈도 | 그 `TEST_RCP_02` PROC 공정마다 늘어난 Step 2 한가운데에 `Submodule12`의 `WARNING : transient wait, recovered` 줄을 하나 남깁니다. A에는 이 줄이 없습니다 | `PATCH_WARNING` |
| 알람 빈도 | 알람 `0164034`(Leak rate 경고)가 PM마다 하루 3건 더 납니다. ACT는 그날 그 `TEST_RCP_02` PROC 공정 중 하나의 Run~End 안입니다 | `PATCH_ALARM` |

패치 비교는 고른 공정의 Run~End 안만 봅니다(-307). 그래서 세 차이 모두 패치한 레시피 PROC 공정 안에 넣습니다. 그 공정들을 고르면 차이가 모두 보이고, 공정 사이의 줄·알람은 비교에 들어가지 않습니다.

- 이 밖의 줄은 A와 내용·시각이 같습니다. 새 줄의 난수를 A 줄을 다 뽑은 뒤에 쓰기 때문입니다. 더한 줄만큼 행 번호는 밀립니다. 파라미터 값 차이는 넣지 않았습니다(-211 범위 밖).
- Step을 늘려 다음 공정이나 같은 Submodule의 함수 실행과 겹치게 되면 말없이 쓰지 않고 오류로 멈춥니다.
- 차이 정답은 `B/truth/patch_diff.json`입니다. 목록에 없는 (PM, 날짜, 항목)은 차이가 0입니다.

```json
{
  "before": "같은 인자(시드 포함)로 patched 없이 만든 사이트(generate_ab의 A)",
  "rule": "아래 차이 밖의 줄은 A와 내용·시각이 같다. …",
  "patch": {"step": ["TEST_RCP_02", 2, 60], "warning": ["Submodule12", "WARNING : transient wait, recovered"], "alarm": ["0164034", 3]},
  "differences": [
    {"item": "step_time", "pm": "Module1", "date": "20261006", "process_type": "PROC", "recipe": "TEST_RCP_02", "runs": 7, "delta_ms": 60000, "step_no": 2, "step_name": "STEPNAME4"},
    {"item": "process_time", "pm": "Module1", "date": "20261006", "process_type": "PROC", "recipe": "TEST_RCP_02", "runs": 7, "delta_ms": 60000},
    {"item": "event_count", "pm": "Module1", "date": "20261006", "submodule": "Submodule12", "level": "WARN", "message": "WARNING : transient wait, recovered", "a": 0, "b": 7},
    {"item": "alarm_count", "pm": "Module1", "alarm_pm": "PM1", "date": "20261006", "alarm_id": "0164034", "a": 2, "b": 5}
  ]
}
```

| `item` | 단위 | 값 |
|---|---|---|
| `step_time` | PM · 공정 시작 날짜 · 레시피 · Step | 그 레시피 PROC 수 `runs`, 실행마다 B − A `delta_ms`(평균 차이도 같음). Step 시간은 그 Step 시작 줄부터 다음 Step 시작 줄까지입니다(BE 정상 기준 항목 `step:2:STEPNAME4`) |
| `process_time` | PM · 공정 시작 날짜 · 레시피 | 위와 같음. 공정 Run 줄부터 End 줄까지 |
| `event_count` | PM · 줄 날짜 · Submodule · 줄 문장 | A·B 줄 수 `a`·`b`(B는 그날 패치한 공정 수와 같습니다) |
| `alarm_count` | 알람 줄의 PM 이름 `alarm_pm` · 알람 파일 날짜 · 알람 ID | A·B의 그날 ACT 줄 수 `a`·`b`(차이 3건은 모두 패치한 공정 안) |

backend의 `tests/test_site_generator.py`가 두 세트에서 Step·공정 시간, (PM·날짜·Submodule·종류·수준)별 줄 수, 알람 ID별 ACT 수를 직접 세어 차이가 이 파일과 같고 나머지는 같은지, A의 줄이 B에 모두 그대로 있는지 확인합니다. B도 기본 프로파일로 모든 줄을 정답대로 읽고 같은 Submodule의 함수 실행·공정이 겹치지 않는지 사이트와 같은 테스트를 거칩니다. 노이즈는 A·B가 같고(빈 줄은 만든 순서대로 뽑아 B에 더한 줄 뒤에만 더 생길 수 있음), 노이즈 줄은 패치 차이로 세지 않습니다.

### 정상 기준 세트 (`--baseline`, S15P31B107-240)

```bash
python log_generator/generate_site.py --baseline --output datasets/baseline-set
python log_generator/generate_site.py --baseline --output datasets/baseline-set --pms 3 --days 3 --cv 0.05
```

정상 기준 편차·σ 히트맵(-82)과 모듈 비교(-83)의 계산을 검증하는 데이터입니다. 보통 사이트는 Step 길이가 레시피·Step마다 정한 기준에서 N6(σ 100ms)만큼만 흔들립니다. 이 세트는 Step 길이를 공정마다 평균 = 그 고정값, σ = 평균 × `--cv`(기본 5%)인 정규분포로 뽑습니다. 기본은 PM 3대 × 3일이고, 앞 2일(10-06~07)은 기준 기간, 마지막 날(10-08)은 비교 기간입니다.

- 비교 기간에는 `BASELINE_SHIFT` 한 항목만 평균이 20% 깁니다: Module2(폴더 PM2) `TEST_RCP_01` PROC Step 3(`Pressure`, 평균 86초 → 103.2초, 약 4σ). 다른 항목은 기준 기간과 같은 분포입니다.
- Step 길이는 따로 뽑는 난수라 레시피 고르기·알람 같은 다른 뽑기 규칙은 보통 사이트와 같습니다. 길이가 달라지므로 공정 시작 시각은 보통 사이트와 다릅니다.
- 정답은 `truth/baseline_truth.json`입니다.

```json
{
  "cv": 0.05, "baseline_dates": ["20261006", "20261007"], "compare_dates": ["20261008"],
  "shift": {"pm": "Module2", "process_type": "PROC", "recipe": "TEST_RCP_01", "step_no": 3, "share": 0.2},
  "items": [
    {"pm": "Module2", "process_type": "PROC", "recipe": "TEST_RCP_01", "key": "step:3:Pressure",
     "set": {"mean_ms": 86000, "sigma_ms": 4300.0}, "expected_shift_ms": 17200.0,
     "baseline": {"count": 11, "mean_ms": 85873.727, "sigma_ms": 4509.991},
     "compare": {"count": 6, "mean_ms": 101597.833, "sigma_ms": 3449.712}}
  ]
}
```

| 필드 | 뜻 |
|---|---|
| `key` | BE 정상 기준 항목과 같은 키입니다. `process`는 공정 Run → End, `step:번호:이름`은 Step 줄 → 다음 Step 줄(마지막 Step은 그 뒤 첫 공정 줄)입니다 |
| `set` | 뽑을 때 쓴 평균·σ입니다(Step만. `process`는 Step 합과 고정 줄 간격이라 따로 정한 값이 없습니다) |
| `expected_shift_ms` | 비교 기간 평균이 기준 기간보다 길어야 하는 양입니다. 늘린 Step과 그 레시피 PROC의 `process`만 0이 아닙니다 |
| `baseline`·`compare` | 그 기간에 시작한 공정에서 잰 수·평균·모집단 σ입니다(BE와 같은 식). 공정이 없으면 null |

backend의 `tests/test_site_generator.py`가 정답의 기간별 값이 로그 줄에서 BE 정의로 잰 값과 같은지 확인합니다. 또 평균이 정해 둔 값의 표준오차 4배 안인지, 모든 Step 실행을 합친 σ 비율이 1 ± 0.1인지, 늘린 Step만 차이가 잡음보다 충분히 큰지도 봅니다. 기준 세트도 기본 프로파일로 모든 줄을 정답대로 읽는 등 사이트와 같은 테스트를 거칩니다.

### 팀 공통 개발 세트 (`--team`, S15P31B107-306)

```bash
python log_generator/generate_site.py --team   # 저장소의 synthetic_logs/team을 다시 만든다
```

팀원 모두가 Electron에서 로컬 개발할 때 같이 쓰는 로그입니다. 저장소의 `synthetic_logs/team`에 올려 두어 최신 `dev`를 받으면 함께 갱신됩니다. 생성기를 바꾸면 위 명령으로 다시 만들어 같은 MR에 올립니다. `tests/test_site_generator.py`가 저장소 파일과 생성기 출력이 바이트까지 같은지 확인하므로, 다시 만들지 않으면 CI가 실패합니다. 줄별 정답(`labels.jsonl`, 60MB 넘음)은 올리지 않습니다. 위 세트들을 한 사이트(PM 3대 × 5일, 알람은 PM마다)의 날짜로 나눠 넣어서, 로그 루트 하나만 등록하면 모든 기능을 시험할 수 있습니다. 폴더 안 `README.md`에 등록 값, 날짜별 역할, 기능마다 고를 것과 나와야 하는 것이 정답 파일의 숫자로 적힙니다.

| 날짜 | 들어 있는 것 | 정답 |
|---|---|---|
| 10-06 | PM마다 오류 시나리오 하나(시연 세트와 같은 S1·RS0·RS1) | `truth/incidents.json` |
| 10-07~08 | 정상 공정만(정상 기준 기간) | `truth/baseline_truth.json`의 baseline |
| 10-09 | Module2 `TEST_RCP_01` PROC Step 3만 +20%(비교 날) | `truth/baseline_truth.json`의 compare |
| 10-10 | 패치 후(Step +60초, WARNING 줄, 알람 +3) | `truth/patch_diff.json` |

- 모든 날의 Step 길이가 σ 5%로 흔들립니다(`--cv`). 그래서 비교 화면에 5% 근처 색이 몇 칸 나올 수 있습니다.
- 노이즈는 빈 줄(N1)·쉬는 구간(N2)·알람(N4)·복구 오류(N5)·PM별 Step 차이(N6)를 넣습니다. 쪼개진 메시지(N1)는 모양이 멘토 확인 전이고 AI 프로파일 초안의 전체 기간 시험(미파싱 0이어야 승인)을 막으므로 넣지 않습니다(11-09). 위치는 `truth/noise.json`, 개수는 폴더 `README.md`의 '사건이 아닌 것'에 있습니다.
- 패치 전으로는 10-08을 씁니다. 10-09는 PM2의 Step이 늘어난 날이라 패치와 무관한 차이가 섞입니다.
- 시나리오·정상 기준·패치는 서로 다른 날에만 넣습니다. 같은 날에 겹치면 정답이 서로를 망가뜨리므로 `generate_site`가 오류로 거부합니다.
- 이 옵션을 더해도 다른 세트(보통 사이트·시연·A/B·정상 기준)의 로그는 바이트까지 같습니다. 정답 JSON·README는 저장소에 올리는 파일을 어느 OS에서 만들어도 같도록 LF로 씁니다(전에는 Windows에서 CRLF).
- 테스트는 사이트와 같은 불변식 4개, 정상 기준 정답, 패치 날의 줄·알람·Step 차이, 날짜가 겹치는 조합 거부를 봅니다. 실제 BE에서는 10-06 사건, PM2 10-08→10-10 패치 비교(Step 2 +66.6초, WARNING 0→34줄), 10-09 모듈 비교(PM2 Step 3 +16.7%)를 확인했습니다(11-05).

생성 결과(`datasets/`)는 다시 만들 수 있으므로 Git에 넣지 않습니다(`.gitignore`).

두 생성기 모두 **자기가 만든 폴더만** 지우고 다시 씁니다(`--ab`는 `<output>/A`·`<output>/B` 각각). 사이트 생성기는 `truth/metadata.json`의 `generator`, 시나리오 생성기는 실행 폴더(`S1_001` 등) `metadata.json`의 `source_generator`를 보고, 아니면 아무것도 지우지 않고 오류로 멈춥니다(-258). `--output`이 실제 로그 폴더를 잘못 가리켜도 그 안의 파일은 그대로 남습니다.

`--all`의 기본 규모는 S0 10개, S1~S5와 RS0~RS2 각 5개로 총 50 Run입니다. 같은 시드·옵션·시나리오·순번이면 바이트 단위로 동일하게 재생성됩니다. 검증기는 형식, Timestamp, Run/End, 레시피 구조, PROC·POST 세트, 공정 시간 겹침, SCAMS 알람 형식과 시나리오 알람의 시각, 줄별 정답이 모든 줄에 하나씩 있는지, 상태·주입 조건, 중복 이벤트 일치, 모든 매핑 위치와 Ground Truth 참조를 검사합니다. 테스트는 재현성과 매핑 훼손 감지도 확인합니다.
