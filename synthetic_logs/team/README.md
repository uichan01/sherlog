# SHERLOG 팀 공통 개발용 합성 로그

합성 데이터다. 실제 설비 로그가 아니며, 원인은 모두 가설이다.
저장소의 `synthetic_logs/team`에 들어 있어 최신 `dev`를 받으면 함께 갱신된다. 손으로 고치지 말고 `python log_generator/generate_site.py --team`(시드 42)으로 다시 만든다. 같은 명령이면 누구나 같은 파일을 얻는다.

## 등록

이 폴더가 로그 루트다. 분석 설정의 모듈 찾기에서 이 폴더를 고르면 PM1~PM3가 나온다. 모듈 폴더 이름(`PM1`)과 로그 줄에 적힌 PM 이름(`Module1`)은 일부러 다르게 만들었다.

| 모듈 폴더 | 로그에 적힌 PM 이름 | 로그 경로 | 알람 경로 | 별칭(알람에 적힌 이름) |
|---|---|---|---|---|
| PM1 | Module1 | `<이 폴더>\{날짜}\PM1` | `<이 폴더>\Module1_alarm\{날짜}.log` | PM1 |
| PM2 | Module2 | `<이 폴더>\{날짜}\PM2` | `<이 폴더>\Module2_alarm\{날짜}.log` | PM2 |
| PM3 | Module3 | `<이 폴더>\{날짜}\PM3` | `<이 폴더>\Module3_alarm\{날짜}.log` | PM3 |

로컬 Electron에 한 번에 등록하려면 `docs/architecture/DATA_HANDOFF.md` 8장의 시드 명령에서 `SHERLOG_SEED_LOGS`를 이 폴더로 둔다. 기본 프로파일(dummy-etch)로 모든 줄을 읽는다.

## 날짜별 역할

| 날짜 | 들어 있는 것 |
|---|---|
| 2026-10-06 | PM마다 오류 시나리오 하나(아래 사건), 나머지 공정은 정상 |
| 2026-10-07 ~ 2026-10-08 | 정상 공정만(정상 기준 기간) |
| 2026-10-09 | Module2 TEST_RCP_01 PROC Step 3(Pressure)만 평균 +20%(비교 날) |
| 2026-10-10 | 패치 후: TEST_RCP_02 PROC Step 2 +60초, 그 공정마다 Step 2 안에 Submodule12 `WARNING : transient wait, recovered` 줄 1개, 알람 0164034이 PM마다 +3건(그 공정 안) |

모든 날: Step 길이는 레시피·Step마다 정한 평균에서 σ 5%로 흔들린다. PM1은 날마다 마지막 PROC가 자정을 넘고 그 POST는 다음 날 공정이다. 사건이 아닌 노이즈는 아래 '사건이 아닌 것'에 있다.

## 기능별로 고를 것과 나와야 하는 것

| 기능 | 고를 것 | 나와야 하는 것 | 정답 |
|---|---|---|---|
| 하루 분석·사건·AI 분석·타임라인 | PM1~PM3 · 2026-10-06 | 아래 사건 3건 | `truth/incidents.json` |
| 정상 기준 만들기 | PM2 · 2026-10-07~2026-10-08 분석의 TEST_RCP_01 PROC 공정 | Step 3 평균 약 86초, σ 약 4.3초 | `truth/baseline_truth.json`의 baseline |
| 편차 사건·히트맵 | 위 정상 기준으로 PM2 · 2026-10-09 | Step 3만 약 +17초(약 4σ). 다른 Step은 차이 없음 | `truth/baseline_truth.json`의 compare |
| 모듈 비교 | 2026-10-09의 PM1·PM2·PM3 TEST_RCP_01 PROC 공정 | PM2의 Step 3만 약 +20%. 다른 Step도 σ 5% 흔들림으로 5% 근처 색이 몇 칸 나올 수 있다 | 위와 같음 |
| 패치 전후 비교 | 같은 PM의 2026-10-08(전)·2026-10-10(후) 분석에서 TEST_RCP_02 · PROC 공정. 2026-10-09은 PM2 Step이 늘어난 날이라 패치 전으로 쓰지 않는다 | TEST_RCP_02 PROC Step 2 +60초, WARNING 줄이 고른 B 공정마다 1줄 새로 생김(세 PM 합계 21줄), 알람 0164034이 PM마다 3건 B 공정 안에 새로 남(A 공정 안에 그 알람이 우연히 있으면 증가) | `truth/patch_diff.json` |
| 자정 넘김 | PM1 · 아무 날 | 마지막 PROC의 End는 다음 날 파일에, 그 POST는 다음 날 공정 | `truth/processes.jsonl` |

패치 비교는 고른 공정의 Run~End 안만 본다(공정 밖 줄·알람은 세지 않는다). 그래서 패치 차이는 모두 패치한 레시피 PROC 공정 안에 넣었다.

## 2026-10-06 사건

### 1. PM1(Module1) · 10:54 시작 공정 · 직접 오류로 공정 중단

- 공정: PROC TEST_RCP_01, 결과 ABORTED — `20261006/PM1/FUNC_FNC_PROC_10.log:11`
- 무엇이 보여야 하나: Step 2 마지막 함수의 직접 ERROR → 함수 ABORTED → 공정 ERROR·End ABORTED로 전파된다. Step 1의 Timeout ERROR는 Retry로 복구돼 사건이 아니다
- 핵심 오류: `ERROR : Sensor Read Error` — `20261006/PM1/Submodule10_10.log:9`

### 2. PM2(Module2) · 13:31 시작 공정 · 호출 연쇄 중단

- 공정: PROC TEST_RCP_03, 결과 ABORTED — `20261006/PM2/FUNC_FNC_PROC_13.log:6`
- 무엇이 보여야 하나: 가장 아래 PHY_GAS01 로그에 직접 ERROR(유량이 설정값보다 낮음)가 있고, AGN_GSP → FUNC_FNC_PROC 순서로 ABORTED가 전파된다. 원인 위치는 PHY 로그다
- 핵심 오류: `ERROR : Gas flow below setpoint after valve Open command` — `20261006/PM2/PHY_GAS01_13.log:4`

### 3. PM3(Module3) · 18:25 시작 공정 · 인터록 알람만 있고 원인 로그 없음

- 공정: PROC TEST_RCP_03, 결과 ABORTED — `20261006/PM3/FUNC_FNC_PROC_18.log:1`
- 무엇이 보여야 하나: Step 4에서 VALUE_INTERLOCK 알람 뒤 함수와 공정이 ABORTED된다. 직접 원인 ERROR·센서 값 로그는 없다. 원인을 확정하지 않고 알람을 근거로 확인 사항만 낸다
- 관련 알람: `ALARM OCCURRED : [5201] Value Interlock` — `20261006/PM3/VALUE_INTERLOCK_18.log:1`, `Module3_alarm/20261006.log:11`

## 사건이 아닌 것

- 공정 시간 밖 함수의 복구된 `ERROR : Timeout Error` 20건(N5): 바로 뒤 `Retry SUCCESS.`로 복구돼 사건이 아니다.
- 공정과 무관한 알람 72건(N4, PM마다 하루 4~6건 ACT·CLR, 일부 RCV).
- PM이 2~3시간 쉬는 구간 22개(N2): 그 시간에는 그 PM의 로그 파일이 없다.
- 빈 줄 15개(N1): 파서가 건너뛴다.
- Step 길이의 PM별 고정 차이(N6): Module1 +139ms · Module2 -110ms · Module3 +139ms. 모두 1초보다 훨씬 작다.
- 노이즈 위치는 `truth/noise.json`에 있다.

## 정답 파일

- `truth/labels.jsonl`: 모든 줄의 필드 정답, `truth/processes.jsonl`: 공정(PROC·POST 따로) 하나에 한 줄
- `truth/incidents.json`: 사건 정답(근거는 이 폴더 기준 `날짜/모듈 폴더/파일:행`, 알람은 `알람 폴더/날짜.log:행`)
- `truth/baseline_truth.json`: 기준 기간 20261007, 20261008 · 비교 날 20261009의 항목별 수·평균·σ와 기대 차이
- `truth/patch_diff.json`: 2026-10-10의 기대 차이
- `truth/noise.json`: 노이즈(N1 빈 줄·N2 쉬는 구간·N4 알람·N5 복구 오류의 위치, N6 PM별 Step 차이)
- `truth/metadata.json`: 권장 설정값(`alarm_roots`, `pm_aliases`)
