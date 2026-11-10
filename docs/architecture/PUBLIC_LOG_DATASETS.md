# 공개 로그 데이터셋 조사

> 작성일: 2026-10-26 · 작성: 금준영(DATA) · 관련 이슈: [S15P31B107-49](https://ssafy.atlassian.net/browse/S15P31B107-49) · 쓰는 곳: [DATA 파트 설계](DATA_ARCHITECTURE.md) 10장 "채점"

LLM이 처음 보는 로그 형식에서도 파싱 프로파일을 잘 만드는지 잰다. 우리 엔진이 그 프로파일로 읽은 결과를 공개 데이터셋의 줄별 정답과 비교한다. SEMES 형식의 뜻 옮기기(Run·End 등)는 공개 데이터로 잴 수 없어서 생성기 정답으로 잰다. 여기서 재는 것은 필드 추출과 템플릿뿐이다.

웹 문서와 작은 원문 파일로 조사했다. 결론을 좌우하는 사실은 원문과 우리 코드로 다시 확인했다(4장). "(추론)"은 확인하지 않은 판단이다. 데이터 자체는 Git에 넣지 않는다. 받는 스크립트와 인용만 둔다.

## 1. 추천

| 용도 | 데이터셋 | 이유 |
|---|---|---|
| LLM 프로파일 빠른 시험 | Loghub-2k 수정판 A (logpai/logparser `data/loghub_2k_corrected`, 커밋 `d9d4180`, 2025-06-10) | 16개 시스템 × 2,000줄이다. 줄마다 정답 템플릿과 줄 머리 열(날짜·시각·레벨·컴포넌트)이 있다. Windows가 라벨과 함께 들어 있는 유일한 판본이다 |
| 최종 채점 | Loghub-2.0 (Zenodo 10.5281/zenodo.8275861 v1) | 주석이 가장 엄격하고(5명 주석, 일치도 0.926) 규모가 크다. Windows·Android가 없고 줄 머리 열이 빠져 있어, Windows 점수는 2k 수정판 A 값을 쓴다 |
| 대체안 | Loghub-2k 수정판 B (loghub-2.0 저장소 `2k_dataset`) | Loghub-2.0이 크기·이용 조건으로 막히면 쓴다. 14개 시스템이고 Windows는 없다 |

- **처음 시작할 시스템**
  - Windows: 줄 머리가 `날짜 시각, 레벨 컴포넌트`이다
  - Android: 레벨이 한 글자(I/D/V/W/E)이고 템플릿이 158개다
  - HealthApp: `|`로 구분하고, 시각이 `20171223-22:15:29:606` 꼴이다
  - Proxifier: 연도 없는 대괄호 줄 머리이고, 템플릿이 8개라 점검용으로 쓴다
  - 여유가 있으면 Mac(템플릿 341개, 줄 머리에 선택 부분이 있음)
- **LLM 입력:** 2k 파일 하나가 170~593KB다(약 4만~15만 토큰, 추론). 사내 vLLM 문맥 30,000에 다 들어가지 않는다. LLM에는 `select_sample`이 토큰 예산(18,000, 설계 8장) 안에서 고른 줄을 준다. 엔진은 2,000줄 전체를 읽어 채점한다.
- **판본 잇기:** HealthApp·Proxifier·Mac은 Loghub-2.0에도 있어 2k 점수와 전체 점수를 이어서 볼 수 있다.
- **판본 표기:** "수정판"이 두 가지이고 서로 다르다. 결과에는 판본(저장소·커밋·파일 이름)을 함께 적는다.

## 2. 비교표

| 데이터셋 | 줄별 정답(템플릿·헤더) | 규모 | Windows | 라이선스 | 알려진 문제·수정판 | 적합성 |
|---|---|---|---|---|---|---|
| Loghub-2k 원본 (Zhu et al. ICSE'19) | 있음. `LineId` + 헤더 열 + `Content`, `EventId`, `EventTemplate`(`<*>`) | 16개 × 2,000줄, 템플릿 Apache 6 ~ Mac 341(평균 81.9) | 있음, 라벨 있음. 템플릿 50개, 레벨은 모두 `Info`, 컴포넌트 CBS 1,973 / CSI 27 | 저장소 LICENSE: research or academic work, 저장소 표기·논문 인용·고지문 포함 | 주석 과정이 엄격하지 않아 오류·불일치 지적 | 쓸 수 있지만 수정판이 낫다 |
| Loghub-2k 수정판 A (Khan et al. ICSE'22, logparser) | 원본 형식 + `*_structured_corrected.csv`, `*_templates_corrected.csv`. 헤더 열 유지 | 16개 × 2,000줄. 바뀐 템플릿: Windows 50개 중 11개, Android 166→158, Linux 118→116, Mac 341개 중 123개, Proxifier 8개 모두, HealthApp 75개 중 13개 | 있음, Windows도 수정됨(시각 `<*>.<*>`→`<*>` 등) | 데이터 라이선스 따로 없음. loghub 조건을 따른다고 봄(추론) | Content 열에 공백이 더 들어간 오류 보고 | 빠른 시험용 1순위 |
| Loghub-2k 수정판 B (loghub-2.0 `2k_dataset`) | 같은 형식, 헤더 열 유지 | 14개 시스템 | 없음 | `2k_dataset/LICENSE.txt` = loghub 조건 | 수정판 A와 다름: 다른 줄 Linux 8, Proxifier 16, Mac 6, HealthApp 2 | 대체안 |
| Loghub-2.0 / LogPub (Jiang et al. ISSTA'24) | 템플릿 있음. 헤더 열은 빠짐(메인테이너: 정규식으로 다시 뽑으라고 답함) | 14개, 평균 약 360만 줄, 템플릿 평균 249.1. 압축 합계 965.6MB | 없음 | 저장소 LICENSE는 research or academic work, Zenodo는 CC BY 4.0(출처끼리 다름) | HPC 템플릿 오류 신고(#7, 수정 커밋 없음), Hadoop 템플릿 하나 `<` 미닫힘 | 최종 채점용(Windows 제외) |
| LogPM (Zenodo 7827589) | 템플릿 문자열 없음(메시지, 파라미터 마스크, 정규식 번호) | 10개 시스템, 2.1GB | 없음 | CC BY 2.0 | 손으로 쓴 정규식으로 만든 라벨 | 부적합: PA를 계산할 수 없다 |
| LogBase (ISSTA'25) | 템플릿 85,300개, 로그는 LLM이 만듦 | 130개 프로젝트 | 확인 못함 | 확인 못함 | 실제 로그가 아님 | 부적합 |
| Loghub 원본 전체(Windows 26GiB, HDFS, BGL 등) | 줄별 템플릿 없음. "Labeled"는 이상 탐지 라벨로 보임(추론) | — | 템플릿 라벨 없음 | Zenodo 8196385 CC BY 4.0, 저장소는 연구·학술 조건 | Hadoop 라벨 오류 신고 #56 | 불가 |

## 3. 지표 (Loghub-2.0 평가 코드 기준)

- **GA:** 정답 묶음과 정확히 같은 묶음에 들어간 줄의 비율이다. 공식 코드는 결과의 `EventTemplate` 문자열로 묶는다(규칙 ID가 아니다).
- **PA:** `EventTemplate` 문자열이 정확히 같은 줄의 비율이다. 공백 정리 같은 정규화는 없다.
- **FGA, FTA:** 템플릿 단위 F1이다. GA·PA와 입력이 같아 함께 계산할 수 있다.
- **규칙에 안 걸린 줄:** 공식 코드는 빈 템플릿 `""`로 채워 한 묶음으로 본다. 우연히 점수를 얻지 않게, 줄마다 고유한 값을 주는 편이 낫다(추론).
- **PA 정규화:** 수정판 정답은 Khan 규칙(Loghub-2.0 `common.py`의 `correct_single_template`)으로 정리된 꼴이다. 원문 그대로의 PA와, 같은 정규화를 적용한 PA를 함께 낸다(추론).

## 4. 원문과 코드로 직접 확인한 것

- loghub·loghub-2.0 저장소 LICENSE 원문: "freely available for research or academic work"와 저장소 표기·논문 인용 조건.
- Zenodo 8275861 메타데이터: `cc-by-4.0`, 2023-08-23.
- loghub-2.0 README에 Windows·Android가 없다.
- logparser `data/loghub_2k_corrected/Windows/Windows_2k.log_templates_corrected.csv`가 있다.
- **우리 코드:**
  - 기본 프로파일에는 템플릿이 같은 규칙 쌍이 세 개 있다: `process_end`·`process_end_aborted`, `process_result`·`process_result_aborted`, `function_end`·`function_end_aborted`
  - 검증기의 줄 판정(`validator._Line`)은 줄마다 `rule_id`를 가진다
  - `datetime.strptime("10.30 16:49:06", "%m.%d %H:%M:%S")`는 `1900-10-30 16:49:06`이다

## 5. 채점기를 만들 때 정할 것

1. **GA 묶음 기준.** 설계 10장은 "같은 규칙에 걸린 줄을 한 묶음"으로 정의했다. 그런데 공식 지표는 템플릿 문자열로 묶는다. 우리 기본 프로파일처럼 템플릿은 같고 레벨만 다른 규칙 쌍이 있으면, 규칙 기준 GA는 깎인다. 템플릿 문자열 기준을 권한다.
2. **연도 없는 시각.** Proxifier·Android·Linux 등은 1900년으로 읽혀 검증기의 "시각 날짜 = 파일 날짜" 검사에 모두 걸린다. 공개 로그용 처리가 필요하다.
3. **컴포넌트.** 따로 둔 컴포넌트 필드는 없다. 공개 로그의 컴포넌트는 `submodule` 이름으로 잡는다(설계 5장, 10-26에 문서를 고침).
4. **줄별 규칙 ID.** 채점을 막지 않는다. 검증기의 `_Line.rule_id`로 프로파일의 `template`을 찾으면 된다. 엔진 출력에 넣으려면 `ParsedEvent.rule_id`를 더해야 한다. 그 경우 DATA가 정하고 API 계약도 같이 고친다([DATA 연동 안내](DATA_HANDOFF.md) 7장).
5. **줄 머리 비교.** 시스템마다 정답 열의 뜻이 다르다. 예를 들어 Linux의 `Level` 열은 모두 호스트 이름 `combo`이고, PID는 `19939.0`처럼 실수다. 시스템별 열 대응표가 필요하다.
6. **평가 코드.** loghub-2.0 LICENSE는 데이터만 다루고, 평가 코드의 라이선스는 없다. GA·PA·FGA·FTA는 직접 구현한다(수십 줄).
7. **이용 조건.** 이 프로젝트가 "research or academic work"에 해당하는지는 나중에 따로 확인한다(금준영). 확인 전까지 데이터는 Git에 넣지 않고 로컬에서만 쓴다.

**채점기에서 정한 것 (10-26, [S15P31B107-91](https://ssafy.atlassian.net/browse/S15P31B107-91)):** 1번은 템플릿 문자열 기준으로 정했다. 6번은 직접 구현했다. 2번은 연도 없는 시각 형식에서 날짜 비교를 건너뛰도록 검증기를 고쳤다([S15P31B107-92](https://ssafy.atlassian.net/browse/S15P31B107-92)). 5번은 아직 남았다(아래 6장).

## 6. 채점하는 법

```bash
python scripts/fetch_loghub_2k.py Proxifier          # datasets/public/loghub_2k_corrected/d9d4180/Proxifier/ 에 받는다(Git에 안 들어감)
cd backend
python -m parsing.scoring ../datasets/public/loghub_2k_corrected/d9d4180/Proxifier/Proxifier_2k.log \
    ../datasets/public/loghub_2k_corrected/d9d4180/Proxifier/Proxifier_2k.log_structured_corrected.csv \
    proxifier_profile.json proxifier
```

- **받는 스크립트**([`scripts/fetch_loghub_2k.py`](../../scripts/fetch_loghub_2k.py)): logparser 커밋 `d9d4180`(전체 해시 고정)의 `<시스템>_2k.log`, `_structured_corrected.csv`, `_templates_corrected.csv`를 받는다. 기본은 Windows·Android·HealthApp·Proxifier다. 이미 받은 파일은 건너뛴다.
- **채점기**([`backend/parsing/scoring.py`](../../backend/parsing/scoring.py)): 프로파일로 파일을 읽어, 줄마다 걸린 규칙의 `template`을 정답 CSV의 `EventTemplate`과 `LineId`로 맞춰 비교한다. 결과(`Score`)는 줄 수, 규칙에 걸린 줄 수, 정답·예측 템플릿 수, GA·PGA·RGA·FGA, PA, PTA·RTA·FTA다.
  - 정의는 3장의 공식 코드와 같다. 그 코드에는 라이선스가 없어 옮기지 않고 정의만 따라 다시 썼다.
  - GA·FGA는 예측 템플릿 문자열로 묶는다. 그래서 템플릿이 같은 두 규칙(ABORTED용과 일반)은 한 묶음이 된다.
  - 규칙에 안 걸린 줄은 줄마다 따로인 예측으로 본다. 어느 지표에서도 맞은 것으로 치지 않는다(정답이 한 줄짜리 묶음이어도 우연히 맞지 않는다). 정답이 빈 줄은 공식 코드처럼 뺀다.
  - FTA는 공식 코드처럼, 예측 묶음의 정답이 모두 그 템플릿 문자열과 같으면 맞은 것으로 본다. 그 정답 템플릿의 줄이 다 모였는지는 보지 않는다.
  - PA는 문자열이 똑같아야 맞다. 공백이나 `<*>` 정규화는 하지 않는다.
  - 검증기의 줄 판정을 작업자 하나에서 돌린다. LLM이 만든 정규식이 폭주해도 30초 제한으로 멈추고 오류를 낸다.
- **아직 재지 않는 것**
  - 줄 머리 열(시각·레벨·컴포넌트)의 비교. 시스템별 열 대응표가 먼저 필요하다(5장 5번).
  - Loghub-2.0 전체 채점.
- **알아 둘 것:** 연도 없는 시각은 출력 `ts`에 1900년으로 나온다(`1900-10-30T16:49:06`). 원문에 없는 연도라 비교에만 쓰고, 화면에 날짜로 보여 주지 않는다.

**실데이터 확인 (10-26, Proxifier)**
- 받은 파일 3개(약 0.57MB)의 크기가 GitHub 목록과 같았고, `datasets/`는 Git에 잡히지 않았다.
- 템플릿 8개를 보고 손으로 프로파일을 만들어 2,000줄을 채점했다. 프로파일은 커밋하지 않았다.
  - 처음 프로파일은 1,759줄만 걸렸다(GA 0.51, PA 0.88). 놓친 줄 241개 중 210줄은 `lifetime <1 sec`처럼 값에 공백이 있었고, 31줄은 줄 끝에 공백이 붙어 있었다. 걸린 줄 중 템플릿이 틀린 줄은 없었다.
  - 정규식을 고친 뒤 2,000줄이 모두 걸렸고 모든 지표가 1.0이었다. 정답의 `LineId`와 엔진의 줄 번호가 실제 파일에서도 맞고, 줄바꿈 없이 끝나는 마지막 줄도 채점된다.
- 같은 처음 프로파일을 검증기에 돌리면 놓친 241줄이 규칙별 `near_miss`(210·30·1)로 나왔다. 보완 루프가 고칠 곳을 찾을 수 있다. -92 전에는 연도 없는 시각 때문에 모든 줄이 `bad_format:ts`로 떨어졌다.
- 이 함정 두 가지(줄 끝 공백, 값 안의 공백)를 AI 프롬프트 규칙에 넣었다([DATA 연동 안내](DATA_HANDOFF.md) 4장 7번).

**실데이터 확인 (10-27, Windows·Android·HealthApp, [S15P31B107-93](https://ssafy.atlassian.net/browse/S15P31B107-93))**

목적: 엔진이 줄 머리를 담을 수 없는 형식이 있으면 LLM도 그 형식의 좋은 프로파일을 만들 수 없다. 그래서 형식마다 엔진이 담을 수 있는 상한을 쟀다.

방법:
- 줄 머리 정규식만 손으로 쓰고, 메시지 규칙은 정답 템플릿에서 기계적으로 만들었다(`<*>` → `.*?`, 공백 → `\s+`, 고정 글자가 많은 규칙부터).
- 이렇게 만든 "기준 프로파일"의 점수는 템플릿이 완벽할 때 엔진이 낼 수 있는 상한이다. LLM의 실력을 뜻하지 않는다.
- 데이터 약 1.9MB와 프로파일은 `datasets/`에만 두고 커밋하지 않았다.

| 시스템 | 규칙 | GA | PA | FTA | 남은 차이 |
|---|---|---|---|---|---|
| Windows | 50 | 1.0 | 1.0 | 1.0 | 없음 |
| Android | 158 | 0.999 | 0.9995 | 0.9905 | 1줄. 정답 템플릿 두 개가 공백 하나만 다르다(`on:<*>`·`on: <*>`). 앞 규칙이 받는다 |
| HealthApp | 75 | 1.0 | 1.0 | 1.0 | 없음 |
| Proxifier | 8 | 1.0 | 1.0 | 1.0 | 없음(손으로 쓴 규칙) |

줄 머리 정규식(`ts_format`과 레벨 대응은 괄호 안):

```text
Windows    ^(?P<ts>\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}), (?P<lvl>\w+)\s+(?P<submodule>\S+)\s+      (%Y-%m-%d %H:%M:%S, Info·Warning·Error)
Android    ^(?P<ts>\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3})\s+(?P<pid>\d+)\s+(?P<tid>\d+) (?P<lvl>[VDIWEF]) (?P<submodule>[^:]*?):    (%m-%d %H:%M:%S.%f, V·D·I·W·E·F)
HealthApp  ^(?P<ts>\d{8}-\d{1,2}:\d{1,2}:\d{1,2}:\d+)\|(?P<submodule>[^|]*)\|(?P<pid>\d+)\|      (%Y%m%d-%H:%M:%S:%f, 레벨 없음)
Proxifier  ^\[(?P<ts>\d{2}\.\d{2} \d{2}:\d{2}:\d{2})\] (?P<submodule>.+?) -     (%m.%d %H:%M:%S, 레벨 없음)
```

- **엔진은 네 형식의 줄 머리를 모두 담았다.**
  - 2,000줄이 모두 `ok`였다.
  - 레벨은 `level_group`·`level_map`으로 옮겨졌다. Android는 V·D → DEBUG, I → INFO, W → WARN, E·F → ERROR다.
  - 시각은 밀리초 ISO 문자열로 나왔다. 연도 없는 Android는 1900년이다.
  - PID·TID처럼 대응하는 필드가 없는 줄 머리 값은 `attrs`로 갔다.
- **찾은 함정 (AI 프롬프트 규칙에 넣었다, [DATA 연동 안내](DATA_HANDOFF.md) 4장 7·8번)**
  - 시각 자릿수가 고정되지 않았다(HealthApp `22:16:0:119`). 처음 정규식은 `\d{2}`로 써서 582줄을 놓쳤다.
  - 메시지 앞에 공백이 붙은 줄이 있다(HealthApp `| getTodayTotalDetailSteps`). 줄 끝 공백(Proxifier)과 같은 함정이다.
- **검증기 (10-27):** Windows(2016-09-28~29)와 HealthApp(2017-12-23~24)은 한 파일이 이틀에 걸친다. 그래서 "시각 날짜 = 파일 날짜" 검사에 둘째 날 줄이 떨어졌다. 날짜별 파일이 아닌 로그에는 `check_profile(..., check_dates=False)`를 쓴다. 그러면 Windows는 `all`, Android·HealthApp은 아래 정답 쪽 문제 한 줄씩만 남는다.
- **정답 쪽 문제**
  - HealthApp 템플릿 하나(`totalSteps=<*> Calories:<*> …`)에 원문에 없는 공백이 들어 있다. 원문은 `7163Calories:`다.
  - 검증기는 이 줄을 `template_mismatch`로 바르게 표시한다. 그런데 원문대로 템플릿을 쓴 LLM은 이 줄의 PA를 잃는다.
  - 공식 PA는 문자열이 똑같아야 맞으므로 이런 줄은 상한을 깎는다.

## 7. 시험 데이터 장부 (10-27, -106)

공개 로그를 보고 검증기·엔진의 규칙(사유, 숫자, 목록)을 고치면, 그 로그로는 그 규칙이 범용인지 다시 잴 수 없다. 이미 그 로그에 맞췄기 때문이다. 실제 SEMES 로그는 끝까지 못 보므로, 고친 것은 **고칠 때 안 본 로그**로만 정직하게 잰다. 그래서 어느 로그를 어느 규칙에 썼는지 여기에 적는다.

**쓰는 순서**
1. 로그 A에서 문제를 찾는다.
2. 형식 이름 없이 규칙으로 고친다. 특정 형식의 모양이나 Loghub 채점 관례는 엔진·검증기에 넣지 않는다(형식 지식은 프로파일에 둔다).
3. 기본 프로파일(SEMES 더미) 결과가 그대로인지 본다.
4. 그 규칙에 아직 안 쓴 시스템으로 잰다. 잰 결과로 또 고치면, 그 시스템도 아래 표에서 "썼다"로 옮기고 다음 확인은 또 다른 시스템으로 한다.

돌려 보기만 하고 아무것도 고치지 않은 것(측정)은 쓴 것으로 치지 않는다. 데이터는 모두 고정 커밋 `d9d4180`의 수정판 A이고, `python scripts/fetch_loghub_2k.py <시스템>`으로 받는다(`datasets/`, Git에 넣지 않음).

| 시스템 | 정답 템플릿 | 시각의 소수 초 | 만드는 데 쓴 것 | 상태 |
|---|---|---|---|---|
| Proxifier | 8 | 없음 | 채점기 확인(-91), 연도 없는 시각(-92), 프롬프트 규칙 7, LLM 실험, `ts_examples`(-94), `broad_slot` 숫자(-95) | 썼다 |
| HealthApp | 75 | `:606` | 기준 프로파일(-93), 프롬프트 규칙 8·10, LLM 실험, `broad_slot`(-95), `ts_truncated`(-105) | 썼다 |
| Windows | 50 | 없음 | `check_dates`(-93), LLM 실험, `broad_slot`(-95) | 썼다 |
| Android | 158 | `.811` | 기준 프로파일(-93)만. LLM 실험·-95·-105에는 쓰지 않았다 | 검사 규칙에는 안 씀(10-27 측정) |
| Apache | 6 | 없음 | 없음 | 안 씀(10-27 측정) |
| BGL | 120 | 줄 안의 필드에 마이크로초(`15.42.50.675872`) | 없음 | 안 씀(10-27 측정) |
| HDFS | 14 | 없음(`081109 203615`) | 없음 | 안 씀(10-27 측정) |
| HPC | 46 | 없음(유닉스 시각) | 없음 | 안 씀(10-27 측정) |
| Hadoop | 114 | `,978` | 없음 | 안 씀(10-27 측정) |
| Linux | 116 | 없음(연도 없는 syslog) | 없음 | 안 씀(10-27 측정) |
| Mac | 343 | 없음(연도 없는 syslog) | 없음 | 안 씀(10-27 측정) |
| OpenSSH | 26 | 없음(연도 없는 syslog) | `broad_slot` 형태 비교(-108) | 썼다 |
| OpenStack | 43 | `.008` | 없음 | 안 씀(10-27 측정) |
| Spark | 36 | 없음(`17/06/09 20:10:40`) | 없음 | 안 씀(10-27 측정) |
| Thunderbird | 149 | 없음 | 없음 | 안 씀(10-27 측정) |
| Zookeeper | 50 | `,747` | 없음 | 안 씀(10-27 측정) |

- 모두 2,000줄이다(정답 CSV 기준). 12종은 10-27에 받았고 합쳐 약 8.3MB다(36개 파일).

**측정 결과 (10-27, -107)**

안 쓴 12종과 Android, 합쳐 13종에 LLM 실험과 같은 절차로 gpt-5-mini 프로파일을 만들고(보완 1회, 약 $0.20), 규칙은 고치지 않고 쟀다.

| 검사 | 걸린 것 | 잘못 걸린 것 | 놓친 것 |
|---|---|---|---|
| `broad_slot`(-95) | 5건(HPC 1, Hadoop 1, Mac 3). 모두 정답 템플릿 2개를 묶은 규칙이다 | 0 | 정답 템플릿 2개 이상을 묶은 규칙 29개 중 23개(1개는 `generic_template`으로 걸림). 아래 |
| `ts_truncated`(-105) | 0건 | 0 | 잴 경우가 없었다. 소수 초가 있는 5종 중 4종(Hadoop·Zookeeper·OpenStack·Android)은 LLM이 `%f`를 맞게 썼고, BGL은 유닉스 시각(`%s`)을 골라 시각 자체를 못 읽었다(`ts_format_mismatch`) |
| 연도 없는 시각(-92) | 시각 형식에 연도가 없는 7종(유닉스 시각 2종 포함)에서 날짜 비교를 켜도 `bad_format:ts` 0건 | 0 | — |

`broad_slot`이 놓친 23개
- **한 단어 값의 차이 8개:** 예를 들어 OpenStack `GET`/`POST`/`DELETE`, Linux `startup`/`shutdown`, HPC `boot`/`wait`/`halt`. 일부러 둔 변수일 수 있어 설계에서 뺀 경우다. Loghub는 이런 값을 다른 템플릿으로 본다.
- **선택 필드·`키=값`·식별자의 차이 12개:** 예를 들어 Linux `authentication failure; … user=<*>`가 있는 줄과 없는 줄, Spark `mapred.tip.id is deprecated`. 글자로만 된 단어가 세 개 미만이라 문장으로 보지 않았다.
- **문장이 다른데 놓친 3개:**
  - OpenSSH `Failed password for invalid user admin`과 `Failed password for root`: 사용자 이름이 글자로만 된 값이라 문장 모양이 47종이 됐고, 9종 이상이라 자유 글로 봤다. 코드의 `shortcut:` 주석에 적은 한계가 실제로 나왔다.
  - Mac GoogleSoftwareUpdateAgent: 문장이 16종이라 자유 글로 봤다.
  - OpenSSH `Received disconnect`: 다른 문장 줄은 템플릿 모양과 달라 `template_mismatch`로 따로 잡혔다. 맞는 줄에는 문장이 한 종류뿐이었다.

그 밖에 본 것
- 1회차에 모델·스키마 검사에 떨어진 프로파일 6종(없는 `event_type` 4종, `ts`에 시각 형식 없음 2종)은 보완에서 모두 고쳐졌다.
- **엔진 한계:** 유닉스 시각(`1077804742`)만 있는 형식(HPC)은 시각을 읽을 수 없다. Python `strptime`에 `%s`가 없어 모든 줄이 `ts_format_mismatch`가 되고, 값은 `ts_examples`로 보인다. SEMES 로그는 날짜·시각 문자열이라 지금은 고치지 않는다.
- Thunderbird는 줄 머리 정규식이 한 줄도 안 맞았고(`header_mismatch` 2,000줄), 판정 `none`으로 드러났다.
- 측정만 했으므로 13종의 상태는 "안 씀"으로 두었다. 공개 로그 3종(Proxifier·HealthApp·Windows)을 보고 정한 숫자 "세 단어 이상, 2~8종"은 처음 보는 형식에서 잘못 걸린 것은 없었지만, 글자로만 된 값이 바뀌는 문장과 9종 이상의 문장은 놓쳤다.

**`broad_slot` 수정 뒤 다시 잼 (10-27, -108)**

OpenSSH `invalid user`를 보고 `broad_slot`을 문장 모양 대신 형태(길이가 같고 한 자리만 다른 값은 같은 형태)로 비교하게 바꿨다. OpenSSH는 위 표에서 "썼다"로 옮겼고, 확인은 나머지 12종으로 했다.

| 데이터 | 걸린 것(전 → 후) | 잘못 걸린 것 | 놓친 것(전 → 후) |
|---|---|---|---|
| 안 쓴 12종(OpenSSH 제외) | 5 → 6 | 0 | 19 → 18 |
| OpenSSH(수정에 씀) | 0 → 2 | 0 | 4 → 2 |
| 설계 데이터 3종의 LLM 프로파일 35개 | 22 → 28 | 0 | — |
| 기본 프로파일(더미·생성기 18개 실행), 기준 프로파일 4개, Claude 프로파일 6개 | 0 → 0 | 0 | — |

- 안 쓴 12종에서 새로 잡은 것: HPC `Targeting domains`, Mac `network changed`. 빠진 것: Mac `Network is down`/`unreachable`(한 단어 차이라 한 형태가 됐다).
- 이 재측정으로 규칙을 또 고치지 않았으므로 12종은 "안 씀"으로 남는다.

## 8. 확인하지 못한 것

- Khan et al. 논문 본문(접속 실패). 수정 규칙은 파일과 코드로만 확인했다.
- 수정판 A와 B 중 어느 쪽이 원 저자 판본인지, 왜 다른지.
- Loghub-2.0 전체 CSV의 열 구성(BGL만 메인테이너 답변으로 확인).
- Zenodo 판에 HPC 오류 수정이 반영됐는지(기록은 2024-03 이후 변경 없음, 신고는 2024-06).
- Windows·Android가 Loghub-2.0에서 빠진 이유.
- LogPM 줄 수와 줄 머리 포함 여부, LogBase 입수처·라이선스.
- 토큰 수는 바이트로 어림했고, 사내 vLLM 토크나이저로 재지 않았다.
- `sampling.py`의 줄 머리 감지(SEMES 모양 기준)가 공개 로그에서도 쓸 만한지(실행해 보지 않음).

## 9. 출처

- loghub: https://github.com/logpai/loghub , LICENSE https://raw.githubusercontent.com/logpai/loghub/master/LICENSE
- Windows 2k: https://raw.githubusercontent.com/logpai/loghub/master/Windows/Windows_2k.log_structured.csv , https://raw.githubusercontent.com/logpai/loghub/master/Windows/README.md
- loghub-2.0: https://github.com/logpai/loghub-2.0 , LICENSE https://raw.githubusercontent.com/logpai/loghub-2.0/main/LICENSE , issues #3 #4 #7
- 2k_dataset: https://github.com/logpai/loghub-2.0/tree/main/2k_dataset , https://raw.githubusercontent.com/logpai/loghub-2.0/main/2k_dataset/LICENSE.txt
- Zenodo Loghub-2.0: https://zenodo.org/record/8275861 , Loghub: https://zenodo.org/records/8196385
- logparser 데이터: https://github.com/logpai/logparser/tree/main/data , https://github.com/logpai/logparser/tree/main/data/loghub_2k_corrected , LICENSE https://raw.githubusercontent.com/logpai/logparser/main/LICENSE.md
- 논문: Loghub https://arxiv.org/abs/1811.03509 , Loghub-2.0 https://arxiv.org/abs/2308.10828 , https://arxiv.org/html/2504.04877v2 , https://arxiv.org/html/2412.05254 , https://arxiv.org/abs/2512.21811
- LogPM: https://zenodo.org/records/7827589 , LogBase: https://conf.researchr.org/details/issta-2025/issta-2025-papers/91/LogBase-A-Large-Scale-Benchmark-for-Semantic-Log-Parsing
- loghub 이슈 #56: https://github.com/logpai/loghub/issues/56
- 평가 코드: https://raw.githubusercontent.com/logpai/loghub-2.0/main/benchmark/logparser/utils/evaluator.py , https://raw.githubusercontent.com/logpai/loghub-2.0/main/benchmark/evaluation/utils/PA_calculator.py , https://raw.githubusercontent.com/logpai/loghub-2.0/main/benchmark/evaluation/utils/common.py
