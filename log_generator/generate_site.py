"""여러 PM·여러 날짜의 합성 사이트를 만든다(S15P31B107-170). 모듈 → 날짜 → 하루 전체 분석 흐름을 시험하는 데이터다.

<output>/YYYYMMDD/PMN/{sequence|SubmoduleK|FUNC_FNC_PROC|FUNC_FNC_POST}_HH.log     모듈 로그(Base\날짜\모듈 폴더, 1차 멘토링 구조).
                                                                                폴더 이름은 PMN, 로그 줄 머리 이름은 ModuleN으로 일부러 다르다
<output>/ModuleN_alarm/YYYYMMDD.log                                                SCAMS 알람(기본: PM마다, 줄의 PM 이름은 PMN)
<output>/alarm/YYYYMMDD.log                                                        alarm_layout="equipment"면 설비 하나에 하나
<output>/truth/labels.jsonl · processes.jsonl · metadata.json · noise.json · incidents.json(시나리오를 넣었을 때)
                                                                                줄별 정답·공정 정답·생성 조건·노이즈 위치·사건 정답
                                                                                patch_diff.json(패치 후 B 세트일 때, 기대 차이)
                                                                                baseline_truth.json(정상 기준 세트일 때, 평균·σ 정답)

줄 모양과 줄별 정답은 generate_dataset.RunBuilder를 그대로 쓴다. 여기서는 PM마다 날짜를 이어 가는 시간축을 짜고,
Step에 레시피별 길이(PROC 1~5분, POST 30초~2분)를 준다. 모든 파일은 CRLF·UTF-8이고, 기록이 없는 시간에는 파일이 없다.
웨이퍼는 4차 멘토링 규칙대로 FOUP·로드 포트·PM 병렬로 배정하고, PM1은 날이 바뀌기 전 PROC로 자정을 넘긴다(-171).
시나리오는 기존 S0~S5·RS0~RS2의 대상 공정을 PM 하나에 하나씩 넣는다(-207). 사건이 아닌 노이즈 N1·N2·N4·N5·N6을 넣고
정답에 노이즈로 표시한다(-173). 같은 Submodule 안의 함수 실행은 다른 함수끼리도 겹치지 않는다. 4차 멘토링 시나리오(-172)는
뒤 작업이다. --day는 실제 규모 하루(-175)로, 파싱 속도·저장 측정에 쓴다(정답은 truth/processes.jsonl 공정 단위만).
--ab는 패치 전후 비교(-211)용 A·B 두 사이트다. B는 A와 PATCH_* 차이만 다르다.
--baseline은 정상 기준 세트(-240)다. Step 길이를 평균·σ를 정해 뽑고, 마지막 날(비교 기간)에 BASELINE_SHIFT 한 항목만 길게 한다.

python log_generator/generate_site.py --output datasets/site-small
python log_generator/generate_site.py --demo --output datasets/demo   # 멘토 시연용(-207): 설비 1 · PM 3 · 1일 · 오류 3건 + README
python log_generator/generate_site.py --day --output datasets/site-day   # PM 3 · 1일 · PM마다 약 176MB·파일 2,200여 개
python log_generator/generate_site.py --ab --output datasets/patch-ab   # <output>/A(패치 전) · <output>/B(패치 후), PM 3 · 1일
python log_generator/generate_site.py --baseline --output datasets/baseline-set   # PM 3 · 3일(기준 2일 + 비교 1일), cv 5%
python log_generator/generate_site.py --team   # 팀 공통 개발용(-306): 저장소의 synthetic_logs/team을 다시 만든다(PM 3 · 5일 + README)
"""
from __future__ import annotations

import argparse
import itertools
import json
import random
import re
import shutil
import statistics
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

from generate_dataset import (LEVELS, POST_RECIPES, POST_SUBMODULE, PROCESS_SUBMODULES, PROJECT_ROOT, RECIPE_STEPS,
                              SCAMS_BACKGROUND, SCAMS_EVENTS, SCENARIO_ALARM, SCENARIOS, RunBuilder, legacy)

GENERATOR = "log_generator/generate_site.py"
RULES_VERSION = 3  # -173: 노이즈, 같은 Submodule 안 겹침 없음
START = datetime(2026, 10, 6)
SUBMODULES = legacy.SUBMODULES[legacy.PROC_MODULE]
FUNCTIONS = legacy.FUNCTIONS[legacy.PROC_MODULE]
# 합성 가정(metadata.json의 assumptions에도 적는다)
GAP_MINUTES = (15, 45)        # 공정(PROC+POST) 사이 웨이퍼 교체·대기
LAST_START = timedelta(hours=1, minutes=30)  # 사이트 끝 전 이만큼 남았을 때까지만 공정을 시작한다(가장 긴 공정 약 70분)
BACKGROUND_PER_HOUR = 10      # 공정과 무관한 Submodule 함수 실행
FOUP_SIZE, LOAD_PORTS = 25, "ABC"  # FOUP 하나에 웨이퍼 25장(슬롯 0~24), 로드 포트 A·B·C(4차 멘토링)
PROCESS_RUN = re.compile(r"/([^/]+)\.rcp(?: (\S+) (\S+) (\d+))? mode\.$")  # 레시피, PROC만 웨이퍼·LOT·슬롯
# 노이즈(-173, 생성기 계획 5장): 사건이 아닌 흔들림. 정답에 노이즈로 표시해 프로그램이 잘못 짚은 수(오탐)를 잰다.
# N3(같은 Submodule 안 겹친 실행)는 넣지 않는다(11-06 결정). --day(실제 규모 하루)는 측정용이라 노이즈를 넣지 않는다
BLANK_PER_LINES = 5_000   # N1 문자열 끝 줄바꿈이 남긴 빈 줄(10-29 멘토). sequence에 같이 쓰지 않는 줄 뒤에 이만큼에 하나
SPLIT_SHARE = 1 / 16      # N1 메시지가 두 줄로 쪼개짐(둘째 줄은 줄 머리 없음). N5 ERROR·WARNING 줄의 이만큼, 전체로 약 50,000줄에 1
IDLE_PER_DAY, IDLE_HOURS = (1, 2), (2, 3)  # N2 PM이 쉬는 구간: 날마다 1~2구간, 구간마다 2~3시간. 그 시간에는 파일이 없다
ALARMS_PER_DAY = (4, 6)   # N4 공정과 무관한 알람(ACT·CLR, 반은 RCV도) PM마다 하루
RECOVER_SHARE = 1 / 60    # N5 공정 밖 함수 실행 중 복구된 Timeout ERROR → WARNING → Retry SUCCESS로 끝나는 몫(PM마다 하루 약 2건)
STEP_JITTER_MS, PM_OFFSET_MS = 100, 150  # N6 Step 길이 흔들림 σ와 PM별 고정 차이 한도. M1(Step 하나가 1~3초 김)보다 충분히 작게
ASSUMPTIONS = [
    "알람 위치는 확정 전이다(5차 멘토링 질문). 기본은 PM마다 알람 루트, alarm_layout=\"equipment\"면 설비 하나에 알람 파일 하나다. "
    "알람 줄의 PM 이름(PMN)은 로그 줄 머리 이름(ModuleN)과 달라 별칭으로 잇는다",
    "Step 길이의 기준은 레시피·Step마다 고정: PROC 60~300초, POST 30~120초(10-21 멘토: Step 5분 이하, 레시피 60분 이하). "
    f"실제 길이는 PM별 고정 차이(±{PM_OFFSET_MS}ms 안)와 σ {STEP_JITTER_MS}ms로 흔들린다(N6, 정상 기준 세트는 σ = 기준 × cv)",
    f"공정 사이 대기 {GAP_MINUTES[0]}~{GAP_MINUTES[1]}분, 공정과 무관한 함수 실행 PM마다 시간당 {BACKGROUND_PER_HOUR}회",
    "같은 Submodule 안에서는 함수 실행이 겹치지 않는다(다른 함수끼리도). 겹친 실행(N3)은 넣지 않는다(-173, 11-06 결정)",
    "쪼개진 메시지(N1)의 모양은 가정이다(멘토 샘플 대기): 둘째 줄은 줄 머리 없이 메시지 끝 단어이고, N5의 ERROR·WARNING 줄에만 생긴다",
    "레시피는 공정마다 무작위다. FOUP(LOT)마다 웨이퍼 25장, 로드 포트는 A·B·C를 차례로 쓴다. 웨이퍼 k는 PM ((k-1) mod PM 수)+1이 "
    "맡아 PM n 로그의 웨이퍼 값은 늘 LOT.Xnn(n)이고 슬롯은 k-1이다. PM마다 제 몫을 차례로 돌고 FOUP 경계에서 서로 기다리지 않는다",
    "PROC 안의 함수 Run 뒤에 그 공정 동안 바뀌지 않는 `wafer id : Wafer<k>` 줄이 있다(멘토 더미는 줄마다 무작위)",
    "PM1은 날이 바뀌기 전 마지막 PROC를 23시 50분대에 시작해 자정 뒤에 끝내고, POST는 다음 날 시작한다",
]
# 멘토 시연(-207): PM마다 오류 시나리오 하나, 첫날 그 시각 이후 첫 공정에 넣는다
DEMO_SCENARIOS = {1: ("S1", "10:00"), 2: ("RS0", "13:00"), 3: ("RS1", "15:00")}
DEMO_TEXT = {
    "S1": ("직접 오류로 공정 중단", "Step 2 마지막 함수의 직접 ERROR → 함수 ABORTED → 공정 ERROR·End ABORTED로 전파된다. "
           "Step 1의 Timeout ERROR는 Retry로 복구돼 사건이 아니다"),
    "RS0": ("호출 연쇄 중단", "가장 아래 PHY_GAS01 로그에 직접 ERROR(유량이 설정값보다 낮음)가 있고, AGN_GSP → FUNC_FNC_PROC 순서로 "
            "ABORTED가 전파된다. 원인 위치는 PHY 로그다"),
    "RS1": ("인터록 알람만 있고 원인 로그 없음", "Step 4에서 VALUE_INTERLOCK 알람 뒤 함수와 공정이 ABORTED된다. 직접 원인 ERROR·센서 값 "
            "로그는 없다. 원인을 확정하지 않고 알람을 근거로 확인 사항만 낸다"),
}
# 패치 전후 비교(-211): B(패치 후)에만 넣는 차이. A(패치 전)는 보통 사이트이고, B는 A를 다 만든 뒤 이것만 바꾼다
PATCH_STEP = ("TEST_RCP_02", 2, 60)  # 이 레시피 PROC의 이 Step이 60초 길어진다
# 패치 비교는 고른 공정의 Run~End 안만 본다(-307). 그래서 아래 차이는 모두 패치한 레시피(PATCH_STEP) PROC 공정 안에 넣는다
PATCH_WARNING = ("Submodule12", "WARNING : transient wait, recovered")  # 그 공정마다 늘린 Step 안에 이 경고 1줄
PATCH_ALARM = ("0164034", 3)  # PM마다 하루 3건 더, ACT는 그날 그 공정 중 하나의 Run~End 안
# 정상 기준 세트(-240): Step 길이를 평균 step_seconds, σ = 평균 × cv로 공정마다 뽑는다. 마지막 날(비교 기간)에만
# 이 PM·레시피·Step의 평균을 이 비율만큼 늘린다
BASELINE_SHIFT = ("Module2", "TEST_RCP_01", 3, 0.20)
# 팀 공통 개발 세트(-306): 위 세트들을 한 사이트의 날짜로 나눠 넣는다. 첫날 사건(시연 시나리오), 둘째·셋째 날 정상 기준 기간,
# 넷째 날 비교 날(BASELINE_SHIFT), 다섯째 날 패치 후(PATCH_*). 모듈 하나만 등록해도 모든 기능을 시험할 수 있다
TEAM_DAYS, TEAM_BASELINE_DAYS, TEAM_PATCH_FROM = 5, (1, 3), 4
STEP_RUN = re.compile(r"\] Run (\d+) Step \[(.*)\] Process\.$")


def step_seconds(recipe: str, step_no: int) -> int:
    """레시피·Step마다 고정된 Step 길이(초)."""
    low, high = (30, 120) if recipe in POST_RECIPES else (60, 300)
    return random.Random(f"{recipe}:{step_no}").randint(low, high)


def background_alarm(rng: random.Random, day: int, alarm_pm: str, alarm_id: str, message: str, severity: int,
                     dt: datetime | None = None) -> list:
    """공정과 무관한 SCAMS 알람 하나: ACT → CLR, 반은 RCV도. dt를 주면 그 시각에 ACT(패치 알람)."""
    dt = dt or START + timedelta(days=day, milliseconds=rng.randrange(86_399_000))
    level = f"[Severity:{severity}]"
    rows = [(dt, f"[ACT][{alarm_id}][{alarm_pm}][{message}]{level}", None),
            (dt + timedelta(milliseconds=1), f"[CLR][{alarm_id}][{alarm_pm}]{level}", None)]
    if rng.random() < 0.5:
        rows.append((dt + timedelta(milliseconds=rng.randint(300, 500)),
                     f"[RCV][{alarm_id}][{alarm_pm}]{level}[By:, RID:0002->Clear]", None))
    return rows


class PmBuilder(RunBuilder):
    """PM 한 대의 사이트 기간 전체. 정상 공정·공정 밖 함수와, 주면 시나리오 공정 하나."""

    def __init__(self, pm: str, seed: int, variation: float, scenario: str | None = None, chamber: int = 1, chambers: int = 1,
                 noisy: bool = False):
        super().__init__(scenario, 1, seed, variation, 0.0, pm=pm)
        self.chamber = chamber
        self.wafers = self.foup_wafers(chambers)
        self.patch_diff: list[dict] | None = None  # 패치 후(B) 세트면 기대 차이(apply_patch)
        self.step_cv, self.shift_day, self.started = 0.0, None, None  # 정상 기준 세트(-240)
        self.step_rng = random.Random(f"{seed}:steps")  # Step 길이만 따로 뽑는 난수(다른 뽑기 규칙은 그대로)
        # 노이즈(-173). 끄면(--day) Step 길이가 기준값 그대로이고 쉬는 구간·복구 오류가 없다
        self.noisy = noisy
        self.offset_ms = random.Random(f"{seed}:n6").randint(-PM_OFFSET_MS, PM_OFFSET_MS) if noisy else 0  # N6 PM별 고정 차이
        self.idle: list[tuple[datetime, datetime]] = []  # N2 쉬는 구간 [시작, 끝)

    def foup_wafers(self, chambers: int):
        """이 PM이 차례로 맡는 (LOT, 웨이퍼, 슬롯). 웨이퍼 k는 PM ((k-1) mod PM 수)+1로 가서 웨이퍼 값의 접미사는 늘 이 PM 번호다."""
        for i in itertools.count():
            lot = f"DUMMYLOT{i + 1:03d}"
            for k in range(self.chamber, FOUP_SIZE + 1, chambers):
                yield lot, f"{lot}.{LOAD_PORTS[i % len(LOAD_PORTS)]}{self.chamber:02d}", k - 1

    def step_hold(self, recipe: str, step_no: int) -> timedelta:
        base = step_seconds(recipe, step_no) + self.offset_ms / 1000  # N6 PM별 고정 차이
        if self.step_cv:  # 정상 기준 세트(-240): σ = 기준 × cv
            pm, shifted, shifted_no, share = BASELINE_SHIFT
            mean = base * (1 + share) if (self.pm, recipe, step_no, self.started.date()) == (pm, shifted, shifted_no, self.shift_day) else base
            return timedelta(seconds=round(max(1.0, self.step_rng.gauss(mean, base * self.step_cv)), 3))  # 로그 시각처럼 밀리초 단위
        if self.noisy:  # N6 작은 흔들림
            return timedelta(seconds=round(self.step_rng.gauss(base, STEP_JITTER_MS / 1000), 3))
        return timedelta(seconds=base)

    def next_wafer(self) -> tuple[str, str, int]:
        lot, wafer, slot = next(self.wafers)
        self.wafer_id = f"Wafer{slot + 1:02d}"
        return lot, wafer, slot

    def build_site(self, days: int, inject_at: datetime | None = None, background_per_hour: int = BACKGROUND_PER_HOUR):
        end = START + timedelta(days=days)
        self.idle = self.idle_windows(days) if self.noisy else []
        t = START + timedelta(minutes=self.rng.randint(0, 30), milliseconds=self.rng.randrange(1000))
        # PM1은 날이 바뀌기 전 마지막 PROC를 23:50~23:59에 시작한다(자정 넘김). 그 전 공정이 끝나면 그때까지 쉰다
        anchors = [START + timedelta(days=d, minutes=-10, seconds=self.rng.randrange(600))
                   for d in range(1, days)] if self.chamber == 1 else []
        injected = self.scenario is None
        while t + LAST_START < end:
            rest = next((w for w in self.idle if t < w[1] and w[0] < t + LAST_START), None)
            if rest:  # N2 쉬는 구간에 걸릴 수 있는 공정은 시작하지 않고 구간이 끝난 뒤 이어 간다
                t = rest[1] + timedelta(minutes=self.rng.randint(*GAP_MINUTES), milliseconds=self.rng.randrange(1000))
                continue
            primary = not injected and t >= inject_at
            if primary:  # 시나리오 공정의 레시피는 generate_dataset과 같게 고른다
                self.recipe = "TEST_RCP_03" if self.scenario in ("RS0", "RS1") else self.rng.choice(legacy.RECIPE_NAMES)
                self.target_recipe, injected = self.recipe, True
            else:
                self.recipe = self.rng.choice(legacy.RECIPE_NAMES)
            self.steps = RECIPE_STEPS[self.recipe]
            self.post_recipe = POST_RECIPES[legacy.RECIPE_NAMES.index(self.recipe) % len(POST_RECIPES)]
            self.started = t
            done = self.build_process(t, primary=primary)
            t = done + timedelta(minutes=self.rng.randint(*GAP_MINUTES), milliseconds=self.rng.randrange(1000))
            t = next((a for a in anchors if done < a <= t + LAST_START), t)  # 다음 공정이 기준 시각을 넘을 수 있으면 기준 시각에 시작
        if not injected:
            raise ValueError(f"{self.pm}: {inject_at} 뒤에 시나리오 공정을 넣을 자리가 없다")
        self.wafer_id = None  # 공정 밖 함수에는 wafer id 줄이 없다
        busy, windows = self.function_spans(), self.process_windows()
        for hour in range(days * 24):
            h0 = START + timedelta(hours=hour)
            if self.resting(h0, h0 + timedelta(hours=1, milliseconds=-1)):
                continue  # N2 쉬는 시간에는 공정 밖 함수도 돌지 않는다
            placed = 0
            while placed < background_per_hour:
                sub = self.rng.choice(SUBMODULES)
                func, args = self.rng.choice(FUNCTIONS[sub])
                start = h0 + timedelta(milliseconds=self.rng.randrange(3_599_000))
                recover = self.noisy and self.rng.random() < RECOVER_SHARE  # N5
                mark, errors = len(self.events), len(self.recovered_error_ids)
                self.function(start, sub, func, args, "recover" if recover else "normal")
                span = (self.events[mark].dt, self.events[-1].dt)
                spans = busy.setdefault(sub, [])
                if (any(span[0] <= e and s <= span[1] for s, e in spans) or self.resting(*span)
                        or (recover and any(span[0] <= e and s <= span[1] for s, e in windows))):
                    # 같은 Submodule의 실행과 겹치거나 쉬는 시간에 걸리면 버리고 다시 뽑는다. 복구 오류는 공정 시간 밖에만 둔다
                    # (공정 안이면 패치·모듈 비교가 고른 공정의 차이로 센다)
                    del self.events[mark:], self.recovered_error_ids[errors:]
                    continue
                del self.recovered_error_ids[errors:]  # 시나리오 공정의 복구 오류(사건 정답)가 아니다
                for e in self.events[mark:]:
                    if e.label["event_type"] in ("error", "info"):  # ERROR · WARNING retry · Retry SUCCESS
                        e.label["noise"] = "N5"
                spans.append(span)
                placed += 1
        return self

    def idle_windows(self, days: int) -> list[tuple[datetime, datetime]]:
        """N2: 날마다 1~2구간 PM이 쉰다. 정시에 시작해 2~3시간이고, 앞 구간은 02~11시·뒤 구간은 12~21시 안이라 서로와
        자정 넘김 공정에 걸리지 않는다. 따로 뽑는 난수라 다른 뽑기 규칙은 그대로다."""
        rng, windows = random.Random(f"{self.seed}:n2"), []
        for day in range(days):
            for half in sorted(rng.sample((0, 1), rng.randint(*IDLE_PER_DAY))):
                hours = rng.randint(*IDLE_HOURS)
                start = START + timedelta(days=day, hours=rng.randint(2 + 10 * half, 11 + 10 * half - hours))
                windows.append((start, start + timedelta(hours=hours)))
        return windows

    def resting(self, start: datetime, end: datetime) -> bool:
        """[start, end]가 쉬는 구간 [시작, 끝)에 걸리는지."""
        return any(start < e and s <= end for s, e in self.idle)

    def process_windows(self) -> list[tuple[datetime, datetime]]:
        """공정(PROC·POST)마다 Run~마지막 공정 줄. 패치 후 세트는 공정이 PATCH_STEP만큼 늘 수 있어 끝을 그만큼 넉넉히 둔다."""
        spans = []
        for e in self.events:  # 공정 줄은 만든 순서대로 이어져 있다
            if e.submodule in PROCESS_SUBMODULES:
                if e.label["event_type"] == "process_run":
                    spans.append([e.dt, e.dt])
                spans[-1][1] = e.dt
        return [(s, e + timedelta(seconds=PATCH_STEP[2])) for s, e in spans]

    def check_idle(self) -> None:
        """쉬는 구간에 줄이 있으면 그 시간 파일이 생겨 N2 정답이 틀린다. 말없이 쓰지 않고 멈춘다."""
        hit = next((e for e in self.events if self.resting(e.dt, e.dt)), None)
        if hit:
            raise ValueError(f"{self.pm}: 쉬는 구간 안 {hit.dt}에 줄이 있다({hit.message})")

    def mark_n1(self, split: bool) -> None:
        """N1을 줄마다 정한다: 문자열 끝 줄바꿈이 남긴 빈 줄과, split이면 N5 ERROR·WARNING 줄이 두 줄로 쪼개짐. sequence에도
        쓰는 줄(공정 줄·함수 Run/End)은 두 파일이 어긋나지 않게 뺀다. 만든 순서대로 뽑아 패치 후(B) 세트의 A 줄은 A와 같다."""
        rng = random.Random(f"{self.seed}:n1")
        for e in self.events:
            if e.submodule in PROCESS_SUBMODULES or e.label["event_type"] in ("function_run", "function_end"):
                continue
            if split and e.label.get("noise") == "N5" and e.message.startswith(("ERROR : ", "WARNING : ")) and rng.random() < SPLIT_SHARE:
                e.label["n1"] = "split"
            elif rng.random() < 1 / BLANK_PER_LINES:
                e.label["n1"] = "blank"

    def apply_patch(self, start: datetime = START) -> None:
        """패치 후(B) 세트. 다 만든 뒤 PATCH_STEP을 늘리고 그 공정마다 늘린 Step 안에 PATCH_WARNING 한 줄을 넣는다.
        날짜마다 기대 차이를 patch_diff에 남긴다. 새 줄의 난수는 A 줄을 다 뽑은 뒤에 써서 나머지 줄은 A와 같다. 늘린 Step 뒤
        줄(이어진 POST까지)만 그만큼 늦어지고 다음 공정 시작은 A와 같다(그 사이 대기가 준다). start: 이 시각부터 시작한
        공정만 바꾼다(팀 세트는 패치 날부터). 바꾼 PROC 공정의 Run~End는 patch_windows에 남겨 패치 알람을 그 안에 넣는다."""
        recipe, step_no, seconds = PATCH_STEP
        sub, message = PATCH_WARNING
        events, steps, warnings, lines = self.events, Counter(), Counter(), []
        self.patch_windows = []
        for i, e in enumerate(events):  # 공정 줄은 만든 순서대로 이어져 있다(PROC → POST → 다음 PROC, 공정 밖 함수는 맨 뒤)
            if (e.label["event_type"] != "process_run" or e.submodule != legacy.PROC_SUBMODULE or f"/{recipe}.rcp " not in e.message
                    or e.dt < start):
                continue
            step = next(j for j in range(i, len(events)) if f"] Run {step_no} Step [" in events[j].message)
            first = next(j for j in range(step + 1, len(events)) if events[j].submodule == legacy.PROC_SUBMODULE)
            last = next(j for j in range(first, len(events))
                        if events[j].submodule == POST_SUBMODULE and events[j].label["event_type"] == "process_result")
            for x in events[first:last + 1]:
                x.dt += timedelta(seconds=seconds)
            end = next(x for x in events[first:last + 1] if x.submodule == legacy.PROC_SUBMODULE and x.label["event_type"] == "process_end")
            self.patch_windows.append((e.dt, end.dt))
            lines.append(events[step].dt + timedelta(seconds=seconds / 2))  # 늘어난 Step 2 한가운데쯤
            if last + 1 < len(events) and events[last + 1].label["event_type"] == "process_run" and events[last + 1].dt <= events[last].dt:
                raise ValueError(f"{self.pm}: {recipe} Step {step_no}을 늘리면 다음 공정과 겹친다")
            steps[f"{e.dt:%Y%m%d}"] += 1
        for dt in lines:
            self.add(dt, sub, message, event_type="info", level="WARN")
            warnings[f"{dt:%Y%m%d}"] += 1
        if any(b[0] <= a[1] for spans in self.function_spans().values() for a, b in itertools.pairwise(sorted(spans))):
            raise ValueError(f"{self.pm}: {recipe} Step {step_no}을 늘리면 같은 Submodule의 함수 실행이 겹친다")
        self.patch_diff = []
        for date, n in sorted(steps.items()):  # 공정 항목의 날짜는 공정 시작 날짜
            base = {"pm": self.pm, "date": date, "process_type": "PROC", "recipe": recipe, "runs": n, "delta_ms": seconds * 1000}
            self.patch_diff += [{"item": "step_time", **base, "step_no": step_no, "step_name": RECIPE_STEPS[recipe][step_no - 1][0]},
                                {"item": "process_time", **base}]
        self.patch_diff += [{"item": "event_count", "pm": self.pm, "date": date, "submodule": sub,
                             "level": "WARN", "message": message, "a": 0, "b": n} for date, n in sorted(warnings.items())]

    def function_spans(self) -> dict[str, list[tuple[datetime, datetime]]]:
        """Submodule마다 이미 만든 함수 실행의 Run~End 구간. 같은 Submodule 안의 실행은 다른 함수끼리도 겹치지 않는다(-173):
        Subfunction 줄에는 함수 이름이 없어 겹치면 BE가 귀속을 가리지 못한다."""
        spans, open_runs = {}, {}
        for e in self.events:
            if e.label["event_type"] == "function_run":
                open_runs[e.submodule] = e.dt
            elif e.label["event_type"] == "function_end":
                spans.setdefault(e.submodule, []).append((open_runs.pop(e.submodule), e.dt))
        return spans

    def alarm_rows(self, days: int, alarm_pm: str) -> list[tuple[datetime, str, str | None, str | None]]:
        """SCAMS 알람 (시각, 본문, 모듈 로그 이벤트 ID, 노이즈). 모듈 로그의 ALARM OCCURRED마다 ACT → RCV → CLR,
        그 밖에 날마다 공정과 무관한 4~6건(N4). 모듈 로그와 따로 뽑아 모듈 로그가 바뀌지 않게 한다."""
        rng = random.Random(f"{self.seed}:{self.pm}:scams")
        rows = []
        for e in self.events:
            match = SCENARIO_ALARM.search(e.message)
            if match:
                alarm_id = f"{int(match.group(1)):07d}"
                response = e.dt + timedelta(seconds=rng.randint(2, 30), milliseconds=rng.randint(0, 999))
                rows += [(e.dt, f"[ACT][{alarm_id}][{alarm_pm}][{match.group(2)}][Severity:2]", e.id, None),
                         (response, f"[RCV][{alarm_id}][{alarm_pm}][Severity:2][By:admin, RID:{rng.randint(1, 99):04d}->Clear]", None, None),
                         (response + timedelta(milliseconds=30), f"[CLR][{alarm_id}][{alarm_pm}][Severity:2]", None, None)]
        for day in range(days):
            for _ in range(rng.randint(*ALARMS_PER_DAY)):
                rows += [(*row, "N4") for row in background_alarm(rng, day, alarm_pm, *rng.choice(SCAMS_BACKGROUND))]
        if self.patch_diff is not None:  # 패치 후(B): 그날 패치한 공정 안에 이 알람을 per_day건 더한다. A 알람이 바뀌지 않게 난수를 따로 쓴다
            alarm_id, per_day = PATCH_ALARM
            spec, patch_rng = next(x for x in SCAMS_BACKGROUND if x[0] == alarm_id), random.Random(f"{self.seed}:{self.pm}:patch")
            for day in range(days):
                date, day_end = f"{START + timedelta(days=day):%Y%m%d}", START + timedelta(days=day + 1)
                # 공정 시작 날짜 기준(Step 차이와 같다). 자정을 넘는 공정이면 ACT가 그날 파일에 남도록 자정 1초 전까지만 쓴다
                windows = [(run, min(end, day_end - timedelta(seconds=1))) for run, end in self.patch_windows
                           if f"{run:%Y%m%d}" == date and run < day_end - timedelta(minutes=1)]
                if not windows:  # 패치 전 날짜(팀 세트)이거나 그날 패치한 레시피 공정이 없다
                    continue
                before = sum(body.startswith(f"[ACT][{alarm_id}]") and f"{dt:%Y%m%d}" == date for dt, body, _, _ in rows)
                for _ in range(per_day):
                    run, end = patch_rng.choice(windows)
                    rows += [(*row, None) for row in
                             background_alarm(patch_rng, day, alarm_pm, *spec, dt=run + (end - run) * patch_rng.uniform(0.1, 0.9))]
                self.patch_diff.append({"item": "alarm_count", "pm": self.pm, "alarm_pm": alarm_pm, "date": date,
                                        "alarm_id": alarm_id, "a": before, "b": before + per_day})
        return sorted(rows, key=lambda row: row[0])

    def incident(self, places: dict[str, list[str]], alarm_places: dict[str, list[str]], alarm_pm: str) -> dict:
        """넣은 시나리오의 정답. 근거는 출력 폴더 기준 `상대경로:행`(모듈 로그 `날짜/모듈/파일`, 알람 `알람 루트/날짜.log`)이다.
        원인은 가설로만 둔다."""
        by_id = {e.id: e for e in self.events}

        def ref(eid):
            e = by_id[eid]
            return {"ts": e.dt.isoformat(timespec="milliseconds"), "message": e.message,
                    "evidence": places[eid] + alarm_places.get(eid, [])}

        return {
            "pm": self.pm, "alarm_pm": alarm_pm, "scenario": self.scenario, "scenario_type": SCENARIOS[self.scenario][0],
            "recipe": self.target_recipe,
            "expected_process_status": self.status, "process_start": ref(self.target_process_start_event_id),
            "core_errors": [ref(x) for x in self.core_error_ids],
            "first_anomaly": ref(self.first_anomaly_event_id) if self.first_anomaly_event_id else None,
            "propagation": [ref(x) for x in self.propagation_ids],
            "recovered_errors": [ref(x) for x in self.recovered_error_ids],
            "related_alarms": [ref(x) for x in self.related_alarm_ids],
            "investigation_target": self.target, "anomaly_type": (self.anomaly_details or {}).get("type"),
            "cause_is_hypothesis": True, "hardware_root_cause_verified": False,
        }


def run_times(builder: PmBuilder) -> list[tuple[str, str, str, str, int]]:
    """공정마다 (공정 종류, 레시피, 시작 날짜, 항목 키, ms). 키와 경계는 BE 정상 기준(-80 observe)과 같다:
    process는 Run → End, step:번호:이름은 Step 줄 → 다음 Step 줄(마지막 Step은 그 뒤 첫 공정 줄)."""
    rows, run, step = [], None, None
    for e in builder.events:  # 공정 줄은 만든 순서대로 이어져 있다. 한 PM은 한 번에 한 공정만 돈다
        if e.submodule not in PROCESS_SUBMODULES:
            continue
        kind = e.label["event_type"]
        if step and kind in ("step_run", "process_note", "process_end"):
            rows.append((*run[:3], step[0], (e.dt - step[1]) // timedelta(milliseconds=1)))
            step = None
        if kind == "process_run":
            ptype = "PROC" if e.submodule == legacy.PROC_SUBMODULE else "POST"
            run = (ptype, PROCESS_RUN.search(e.message).group(1), f"{e.dt:%Y%m%d}", e.dt)
        elif kind == "step_run":
            no, name = STEP_RUN.search(e.message).groups()
            step = (f"step:{no}:{name}", e.dt)
        elif kind == "process_end":
            rows.append((*run[:3], "process", (e.dt - run[3]) // timedelta(milliseconds=1)))
    return rows


def baseline_truth(builders: list[PmBuilder], days: int, cv: float, first: int = 0, compare_day: int | None = None) -> dict:
    """정상 기준 세트(-240)의 정답. 항목마다 정해 둔 평균·σ(Step만)·비교 기간의 기대 차이와, 생성한 공정에서 잰 기간별
    수·평균·σ(모집단 σ, BE와 같음). 기준 기간은 first ~ compare_day 앞날, 비교 기간은 compare_day(기본 마지막 날)이고
    그 밖의 날(팀 세트의 사건 날·패치 날)은 세지 않는다."""
    compare_day = days - 1 if compare_day is None else compare_day
    compare = f"{START + timedelta(days=compare_day):%Y%m%d}"
    baseline_dates = [f"{START + timedelta(days=d):%Y%m%d}" for d in range(first, compare_day)]
    pm, shifted, shifted_no, share = BASELINE_SHIFT
    offsets = {builder.pm: builder.offset_ms for builder in builders}  # N6 PM별 고정 차이는 정해 둔 평균에 든다
    shift_ms = round((step_seconds(shifted, shifted_no) * 1000 + offsets[pm]) * share, 3)
    found: dict[tuple, dict[str, list[int]]] = {}
    for builder in builders:
        for ptype, recipe, date, key, ms in run_times(builder):
            period = "compare" if date == compare else "baseline" if date in baseline_dates else None
            if period:
                found.setdefault((builder.pm, ptype, recipe, key), {"baseline": [], "compare": []})[period].append(ms)
    items = []
    for (item_pm, ptype, recipe, key), periods in sorted(found.items()):
        row = {"pm": item_pm, "process_type": ptype, "recipe": recipe, "key": key}
        if key != "process":
            mean = step_seconds(recipe, int(key.split(":")[1])) * 1000 + offsets[item_pm]
            row["set"] = {"mean_ms": mean, "sigma_ms": round(mean * cv, 3)}
        hit = (item_pm, ptype, recipe) == (pm, "PROC", shifted) and key in ("process", f"step:{shifted_no}:{RECIPE_STEPS[shifted][shifted_no - 1][0]}")
        row["expected_shift_ms"] = shift_ms if hit else 0
        for period, values in periods.items():
            row[period] = {"count": len(values), "mean_ms": round(statistics.fmean(values), 3),
                           "sigma_ms": round(statistics.pstdev(values), 3)} if values else None
        items.append(row)
    return {"cv": cv, "baseline_dates": baseline_dates, "compare_dates": [compare],
            "shift": {"pm": pm, "process_type": "PROC", "recipe": shifted, "step_no": shifted_no, "share": share},
            "items": items}


def process_rows(builder: PmBuilder, folder: str, refs: dict[str, str]) -> list[dict]:
    """공정 정답(truth/processes.jsonl) 한 줄씩. refs: 공정 시작 이벤트 ID → 공정 파일의 `상대경로:행`.
    PROC·POST는 따로 한 줄이다(D03, 묶지 않음). End가 없는 공정(로그가 끊김)도 끝 시각·상태를 비워 남긴다."""
    rows, open_runs = [], {}

    def row(run, end=None):
        recipe, wafer, lot, slot = PROCESS_RUN.search(run.message).groups()
        return {"pm": builder.pm, "folder": folder,
                "process_type": "PROC" if run.submodule == legacy.PROC_SUBMODULE else "POST", "recipe": recipe,
                "lot": lot, "wafer": wafer, "slot": None if slot is None else int(slot), "date": f"{run.dt:%Y%m%d}",
                "start_ts": run.dt.isoformat(timespec="milliseconds"),
                "end_ts": end.dt.isoformat(timespec="milliseconds") if end else None,
                "status": end.label["status"] if end else None,
                "scenario": builder.scenario if run.id == builder.target_process_start_event_id else None,
                "evidence": refs[run.id]}

    for e in builder.events:  # 한 PM에서는 한 번에 한 공정만 돌아 Run 다음 End가 그 공정의 끝이다
        if e.label["event_type"] == "process_run":
            if e.submodule in open_runs:  # End 없이 다음 공정이 시작됐다(로그가 끊긴 공정)
                rows.append(row(open_runs[e.submodule]))
            open_runs[e.submodule] = e
        elif e.label["event_type"] == "process_end":
            rows.append(row(open_runs.pop(e.submodule), e))
    rows += [row(run) for run in open_runs.values()]
    return sorted(rows, key=lambda r: r["start_ts"])


def split_label(pm: str, rel: str, no: int) -> dict:
    """N1 쪼개진 메시지의 둘째 줄. 줄 머리가 없어 기본 프로파일(continuation 꺼짐)은 못 읽은 줄(unparsed)로 남긴다."""
    return {"source_root": pm, "source_file": rel, "line_no": no, "generator_event_id": None, "log_type": "submodule",
            "ts": None, "pm": pm, "event_type": None, "level": None, "process_type": None, "submodule": None,
            "function": None, "args": [], "status": None, "params": [], "noise": "N1"}


def write_lines(path: Path, lines: list[str]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\r\n")


def write_json(path: Path, data: object) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")  # OS와 무관하게 LF


def prepare(output: Path) -> None:
    """비어 있거나 이 생성기가 만든 폴더만 쓴다. 실제 로그 루트를 잘못 가리켜도 지우지 않는다."""
    if output.exists() and any(output.iterdir()):
        marker = output / "truth" / "metadata.json"
        if output.is_symlink() or not marker.is_file() or json.loads(marker.read_text(encoding="utf-8")).get("generator") != GENERATOR:
            raise ValueError(f"{output}: 비어 있지 않고 사이트 생성기가 만든 폴더도 아니어서 쓰지 않는다")
        shutil.rmtree(output)
    output.mkdir(parents=True, exist_ok=True)


def generate_site(output: Path, *, pms: int = 3, days: int = 2, seed: int = 42, variation: float = 0.15,
                  alarm_layout: str = "pm", scenarios: dict[int, tuple[str, str]] | None = None, patched: bool = False,
                  step_cv: float = 0.0, patch_from: int = 0, baseline_days: tuple[int, int] | None = None,
                  split_lines: bool = True) -> dict:
    """scenarios: {PM 번호: (시나리오, "HH:MM")} — 첫날 그 시각 이후 첫 공정을 그 시나리오의 대상 공정으로 만든다.
    patched: 패치 후(B) 세트(-211). 같은 인자로 만든 사이트와 PATCH_* 차이만 다르고, 기대 차이를 truth/patch_diff.json에 쓴다.
    patch_from: 패치를 넣기 시작하는 날(0부터). 기본 0은 모든 날이고, 그 앞날은 같은 사이트 안의 패치 전이다(팀 세트).
    step_cv: 0보다 크면 정상 기준 세트(-240). Step 길이를 σ = 평균 × step_cv로 뽑고 정답을 truth/baseline_truth.json에 쓴다.
    baseline_days: (기준 기간 첫날, 비교 날), 0부터. 기본은 (0, 마지막 날). 기준 기간은 비교 날 앞날까지다.
    시나리오(첫날)·정상 기준·패치는 날짜가 겹치지 않을 때만 한 사이트에 함께 넣는다. 겹치면 정답이 서로를 망가뜨린다.
    노이즈 N1·N2·N4·N5·N6은 늘 넣고 위치를 truth/noise.json에 쓴다. split_lines: N1 중 쪼개진 메시지도 넣을지(팀 세트는 뺀다)."""
    scenarios = scenarios or {}
    first, compare_day = baseline_days or (0, days - 1)
    if pms < 1 or days < 1 or not 0 <= variation <= 1 or alarm_layout not in ("pm", "equipment"):
        raise ValueError("pms·days는 1 이상, variation은 0~1, alarm_layout은 pm 또는 equipment")
    if any(n not in range(1, pms + 1) or scenario not in SCENARIOS for n, (scenario, _) in scenarios.items()):
        raise ValueError(f"시나리오는 PM 1~{pms}에 {sorted(SCENARIOS)} 중 하나")
    if patched and not (0 <= patch_from < days and (patch_from >= 1 or not scenarios)):
        raise ValueError("패치는 사이트 안의 날에 넣고, 시나리오 날(첫날)에는 넣지 않는다(중단된 공정에는 늘릴 Step·경고 자리가 없다)")
    if step_cv and (not 0 < step_cv <= 0.5 or not 0 <= first < compare_day < days or pms < int(BASELINE_SHIFT[0].removeprefix("Module"))
                    or (scenarios and first < 1) or (patched and patch_from <= compare_day)):
        raise ValueError(f"정상 기준 세트는 step_cv 0~0.5, 기준 기간 하루 이상과 그 뒤 비교 날, {BASELINE_SHIFT[0]}이 있어야 하고, "
                         "기준·비교 날에는 시나리오·패치를 넣지 않는다")
    builders = []
    for n in range(1, pms + 1):  # 다 만든 뒤에 쓴다: 중간에 실패하면 반쯤 쓴 폴더가 남지 않게
        pm, alarm_pm = f"Module{n}", f"PM{n}"
        scenario, at = scenarios.get(n, (None, None))
        inject_at = datetime.combine(START.date(), datetime.strptime(at, "%H:%M").time()) if at else None
        builder = PmBuilder(pm, random.Random(f"{seed}:{pm}").getrandbits(64), variation, scenario, n, pms, noisy=True)
        if step_cv:
            builder.step_cv, builder.shift_day = step_cv, (START + timedelta(days=compare_day)).date()
        builder.build_site(days, inject_at)
        if patched:
            builder.apply_patch(START + timedelta(days=patch_from))
        builder.check_idle()
        builder.mark_n1(split_lines)
        builders.append((builder, alarm_pm))
    prepare(output)
    labels, summary, alarm_rows, processes = [], [], [], []
    noise = {"blank_lines": [], "split_lines": [], "idle": [], "recovered_errors": [], "background_alarms": [],
             "step_offset_ms": {}, "step_jitter_ms": 0 if step_cv else STEP_JITTER_MS}
    places: dict[str, dict[str, list[str]]] = {}
    for n, (builder, alarm_pm) in enumerate(builders, 1):
        pm, scenario = builder.pm, builder.scenario
        folder = alarm_pm  # 모듈 폴더 이름(PMn)은 로그 줄 머리 이름(Modulen)과 다를 수 있다고 보고 일부러 다르게 둔다
        by_id = {e.id: e for e in builder.events}
        places[pm], refs = {}, {}
        for name, lines in sorted(builder.log_lines().items()):
            day, file_name = name.split("/")
            rel = f"{day}/{folder}/{file_name}"  # Base\YYYYMMDD\모듈 폴더\ (1차 멘토링 기록의 구조). source_file은 Base 기준
            log_type = "sequence" if file_name.startswith("sequence_") else "submodule"
            text, no = [], 0
            for eid, line in lines:
                e = by_id[eid]
                n1 = e.label.get("n1") if log_type == "submodule" else None
                text += line.rsplit(" ", 1) if n1 == "split" else [line]  # 둘째 줄은 메시지 끝 단어만(줄 머리 없음)
                no += 1
                labels.append({**builder.label(e, rel, no, log_type), "noise": e.label.get("noise")})
                places[pm].setdefault(eid, []).append(f"{rel}:{no}")
                if file_name.startswith(PROCESS_SUBMODULES):  # 공정 정답의 근거는 sequence가 아니라 공정 파일의 줄
                    refs[eid] = f"{rel}:{no}"
                if e.label.get("noise") == "N5" and e.label["event_type"] == "error":
                    noise["recovered_errors"].append(f"{rel}:{no}")
                if n1:
                    no += 1
                    noise[f"{n1}_lines"].append(f"{rel}:{no}")
                    if n1 == "blank":
                        text.append("")
                    else:
                        labels.append(split_label(pm, rel, no))
            write_lines(output / rel, text)
        processes += process_rows(builder, folder, refs)
        noise["idle"] += [{"pm": pm, "folder": folder, "start": s.isoformat(timespec="milliseconds"),
                           "end": e.isoformat(timespec="milliseconds")} for s, e in builder.idle]
        noise["step_offset_ms"][pm] = builder.offset_ms
        equipment, alarm_root = ("EQ1", "alarm") if alarm_layout == "equipment" else (f"EQ{n}", f"Module{n}_alarm")
        alarm_rows += [(alarm_root, dt, body, eid, pm, tag) for dt, body, eid, tag in builder.alarm_rows(days, alarm_pm)]
        runs = [e for e in builder.events if e.label["event_type"] == "process_run"]
        summary.append({"pm": pm, "folder": folder, "equipment_id": equipment, "path_template": "{날짜}/" + folder,
                        "alarm_root": alarm_root, "alarm_pm": alarm_pm,
                        "proc_runs": sum(e.submodule == legacy.PROC_SUBMODULE for e in runs),
                        "post_runs": sum(e.submodule != legacy.PROC_SUBMODULE for e in runs), "scenario": scenario})
    alarm_files: dict[tuple[str, str], list[tuple[datetime, str, str | None, str, str | None]]] = {}
    for root, dt, body, eid, pm, tag in alarm_rows:
        alarm_files.setdefault((root, f"{dt:%Y%m%d}.log"), []).append((dt, body, eid, pm, tag))
    alarm_places: dict[str, dict[str, list[str]]] = {item["pm"]: {} for item in summary}
    for (root, name), rows in sorted(alarm_files.items()):
        rows.sort(key=lambda row: row[0])  # 설비 하나에 모으면 PM들의 줄이 시각순으로 섞인다
        write_lines(output / root / name, [f"{legacy.fmt_ts(dt)}[SCAMS] {body}" for dt, body, _, _, _ in rows])
        for no, (dt, body, eid, pm, tag) in enumerate(rows, 1):
            kind = SCAMS_EVENTS[body[1:4]]
            labels.append({
                "source_root": root, "source_file": name, "line_no": no, "generator_event_id": eid,
                "log_type": "alarm", "ts": dt.isoformat(timespec="milliseconds"), "pm": pm, "event_type": kind,
                "level": LEVELS.get(kind, "INFO"), "process_type": None, "submodule": None, "function": None,
                "args": [], "status": None, "params": [], "noise": tag,
            })
            if tag and kind == "alarm_act":
                noise["background_alarms"].append(f"{root}/{name}:{no}")
            if eid:
                alarm_places[pm].setdefault(eid, []).append(f"{root}/{name}:{no}")
    metadata = {
        "generator": GENERATOR, "rules_version": RULES_VERSION, "seed": seed, "normal_variation": variation,
        "start_date": f"{START:%Y-%m-%d}", "days": days, "alarm_layout": alarm_layout, "pms": summary,
        "alarm_roots": {item["equipment_id"]: item["alarm_root"] for item in summary},
        "pm_aliases": {item["alarm_pm"]: item["pm"] for item in summary},
        "assumptions": ASSUMPTIONS, "synthetic_assumption": True, "hardware_root_cause_verified": False,
        "noise": {  # 생성 조건(비율). 실제로 넣은 위치는 truth/noise.json
            "N1": {"blank_per_lines": BLANK_PER_LINES, "split_share_of_n5_error_warning_lines": SPLIT_SHARE if split_lines else 0},
            "N2": {"idle_per_day": IDLE_PER_DAY, "idle_hours": IDLE_HOURS},
            "N4": {"alarms_per_pm_day": ALARMS_PER_DAY},
            "N5": {"recover_share_of_background_functions": RECOVER_SHARE},
            "N6": {"pm_offset_ms_max": PM_OFFSET_MS, "step_jitter_ms": noise["step_jitter_ms"]},
        },
    }
    (output / "truth").mkdir()
    write_json(output / "truth" / "noise.json", noise)
    (output / "truth" / "labels.jsonl").write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in labels),
                                                   encoding="utf-8", newline="\n")
    (output / "truth" / "processes.jsonl").write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in processes),
                                                      encoding="utf-8", newline="\n")
    if scenarios:
        write_json(output / "truth" / "incidents.json",
                   [b.incident(places[b.pm], alarm_places[b.pm], alarm_pm) for b, alarm_pm in builders if b.scenario])
    if patched:
        before, rule = ((f"같은 사이트의 {START + timedelta(days=patch_from):%Y%m%d} 앞 날짜(패치 전)",
                         "패치 날의 아래 차이 밖의 줄은 패치 전 날과 같은 규칙으로 만든다") if patch_from else
                        ("같은 인자(시드 포함)로 patched 없이 만든 사이트(generate_ab의 A)",
                         "아래 차이 밖의 줄은 A와 내용·시각이 같다. 더한 줄만큼 행 번호가 밀리고, 늘린 Step 뒤 줄은 그만큼 늦다"))
        write_json(output / "truth" / "patch_diff.json", {
            "before": before,
            "rule": rule,
            "patch": {"step": PATCH_STEP, "warning": PATCH_WARNING, "alarm": PATCH_ALARM},
            "differences": [d for b, _ in builders for d in b.patch_diff],
        })
    if step_cv:
        write_json(output / "truth" / "baseline_truth.json", baseline_truth([b for b, _ in builders], days, step_cv, first, compare_day))
    write_json(output / "truth" / "metadata.json", metadata)
    return metadata


def generate_ab(output: Path, *, pms: int = 3, days: int = 1, seed: int = 42, variation: float = 0.15) -> dict:
    """패치 전후 비교 세트(-211): <output>/A(패치 전), <output>/B(패치 후). 둘 다 사이트 모양이고 각 폴더만 지우고 다시 쓴다.
    기본 1일: 자정을 넘는 공정이 없어 하루 분석 하나가 날짜 하나의 차이 정답과 그대로 맞는다."""
    generate_site(output / "A", pms=pms, days=days, seed=seed, variation=variation)
    return generate_site(output / "B", pms=pms, days=days, seed=seed, variation=variation, patched=True)


def generate_baseline(output: Path, *, pms: int = 3, days: int = 3, seed: int = 42, variation: float = 0.15,
                      cv: float = 0.05) -> dict:
    """정상 기준 세트(-240): 마지막 날 앞은 기준 기간, 마지막 날은 비교 기간이다. 정답은 truth/baseline_truth.json."""
    if cv <= 0:  # generate_site는 0을 '기준 세트 아님'으로 읽어 정답 없는 보통 사이트를 만든다
        raise ValueError("cv는 0보다 커야 한다")
    return generate_site(output, pms=pms, days=days, seed=seed, variation=variation, step_cv=cv)


def generate_team(output: Path, *, seed: int = 42, variation: float = 0.15, cv: float = 0.05) -> dict:
    """팀 공통 로컬 개발 세트(-306): PM 3대 × 5일 한 사이트, 알람은 PM마다. 날짜마다 역할이 있어 모듈 하나만 등록해도
    모든 기능을 시험한다. 첫날 시연 시나리오(PM마다 사건 하나), 둘째·셋째 날 정상 기준 기간, 넷째 날 비교 날(BASELINE_SHIFT),
    다섯째 날 패치 후(PATCH_*). Step 길이는 모든 날 σ = 평균 × cv로 흔들린다. 정답과 쓰는 법은 truth/와 README.md."""
    meta = generate_site(output, pms=3, days=TEAM_DAYS, seed=seed, variation=variation, scenarios=DEMO_SCENARIOS,
                         step_cv=cv, baseline_days=TEAM_BASELINE_DAYS, patched=True, patch_from=TEAM_PATCH_FROM,
                         split_lines=False)  # 쪼개진 메시지는 모양이 멘토 확인 전이라 팀 세트에 넣지 않는다(11-09 금준영)
    write_team_readme(output, meta)
    return meta


def text_bytes(builder: RunBuilder, events: list) -> int:
    """events가 모듈 로그 파일에 차지할 바이트(sequence 사본 포함, 줄은 ASCII, CRLF)."""
    return sum(len(line) + 2 for lines in builder.log_lines(events).values() for _, line in lines)


def generate_site_day(output: Path, *, pms: int = 3, seed: int = 42, variation: float = 0.15, size_mb: float = 176,
                      submodules: int = 90) -> dict:
    """실제 규모 하루(-175). PM마다 약 size_mb, 파일 약 (submodules + 3) × 24개(기본값이면 실제 수치 176MB·2,231개 규모).
    파싱 속도·저장 측정용이라 줄별 정답·시나리오·알람은 없고 공정 정답(truth/processes.jsonl)만 쓴다.
    공정은 사이트와 같게 짜고, 남은 시간은 Submodule마다 시간당 같은 바이트가 되게 함수 실행으로 채워 한 시간씩 바로 쓴다."""
    if pms < 1 or submodules < 1 or size_mb <= 0 or not 0 <= variation <= 1:
        raise ValueError("pms·submodules는 1 이상, size_mb는 0보다 크고 variation은 0~1")
    names = [f"Submodule{i}" for i in range(1, submodules + 1)]
    functions = {name: FUNCTIONS[SUBMODULES[i % len(SUBMODULES)]] for i, name in enumerate(names)}  # 15개 함수 목록을 돌려 쓴다
    day_end = START + timedelta(days=1)
    builders = [PmBuilder(f"Module{n}", random.Random(f"{seed}:Module{n}").getrandbits(64), variation, None, n, pms)
                .build_site(1, background_per_hour=0) for n in range(1, pms + 1)]
    for builder in builders:  # 쓰기 전에 막는다: 자정을 넘긴 공정 줄은 쓸 시간 파일이 없고, 작은 size_mb는 채울 몫이 없다
        if builder.events[-1].dt >= day_end:
            raise ValueError(f"{builder.pm}: 공정이 자정을 넘는다")
        if text_bytes(builder, builder.events) >= size_mb * 2**20:
            raise ValueError(f"size_mb가 {builder.pm}의 공정 줄보다 작다")
    prepare(output)
    summary, processes = [], []
    for n, builder in enumerate(builders, 1):
        pm, folder = builder.pm, f"PM{n}"
        filler = RunBuilder(None, 1, random.Random(f"{seed}:{pm}:day").getrandbits(64), variation, 0.0, pm=pm)
        taken = builder.function_spans()  # 공정 안 함수 실행. 채우는 실행이 같은 Submodule의 실행과 겹치지 않게 한다(-173)
        by_hour: dict[int, list] = {}
        for e in builder.events:
            by_hour.setdefault(e.dt.hour, []).append(e)
        target = (size_mb * 2**20 - text_bytes(builder, builder.events)) / 24 / submodules  # Submodule 하나·한 시간
        refs, totals = {}, {"files": 0, "lines": 0, "bytes": 0}
        pending, spans = [], {}
        for hour in range(24):
            h0 = START + timedelta(hours=hour)
            h1 = h0 + timedelta(hours=1)
            spans = {key: [s for s in v if s[1] >= h0] for key, v in spans.items()}  # 앞 시간에서 넘어온 실행만 남긴다
            filler.events = []
            for sub in names:
                written, misses = 0, 0
                while written < target:
                    func, args = filler.rng.choice(functions[sub])
                    mark = len(filler.events)
                    filler.function(h0 + timedelta(milliseconds=filler.rng.randrange(3_600_000)), sub, func, args, "normal")
                    span = (filler.events[mark].dt, filler.events[-1].dt)
                    near = spans.setdefault(sub, [])
                    if span[1] >= day_end or any(span[0] <= e and s <= span[1] for s, e in near + taken.get(sub, [])):
                        del filler.events[mark:]  # 날을 넘기거나 같은 Submodule의 실행과 겹치면 버리고 다시 뽑는다
                        misses += 1
                        if misses > 1000:
                            raise ValueError(f"{sub}: 한 시간 {target:,.0f}바이트를 겹치지 않게 채울 수 없다(submodules를 늘린다)")
                        continue
                    near.append(span)
                    written += text_bytes(filler, filler.events[mark:])
            events = pending + by_hour.get(hour, []) + filler.events
            pending = [e for e in events if e.dt >= h1]  # 시간을 넘긴 줄은 다음 시간 파일에 쓴다
            for name, lines in builder.log_lines([e for e in events if e.dt < h1]).items():
                day, file_name = name.split("/")
                rel = f"{day}/{folder}/{file_name}"
                write_lines(output / rel, [line for _, line in lines])
                if file_name.startswith(PROCESS_SUBMODULES):  # 공정 파일에는 공정 줄만 있어 채운 실행과 ID가 섞이지 않는다
                    refs.update({eid: f"{rel}:{no}" for no, (eid, _) in enumerate(lines, 1)})
                totals["files"] += 1
                totals["lines"] += len(lines)
                totals["bytes"] += (output / rel).stat().st_size
        processes += process_rows(builder, folder, refs)
        summary.append({"pm": pm, "folder": folder, "equipment_id": f"EQ{n}", "path_template": "{날짜}/" + folder,
                        "proc_runs": sum(p["process_type"] == "PROC" for p in processes if p["pm"] == pm),
                        "post_runs": sum(p["process_type"] == "POST" for p in processes if p["pm"] == pm), **totals})
    metadata = {
        "generator": GENERATOR, "rules_version": RULES_VERSION, "mode": "day", "seed": seed, "normal_variation": variation,
        "start_date": f"{START:%Y-%m-%d}", "days": 1, "size_mb": size_mb, "submodules": submodules, "pms": summary,
        "assumptions": [
            "파싱 속도·저장 측정용이다. 줄별 정답·시나리오·알람 파일은 없고 정답은 공정 단위(truth/processes.jsonl)뿐이다",
            f"공정은 사이트와 같게 짠다(Step PROC 60~300초·POST 30~120초, 공정 사이 {GAP_MINUTES[0]}~{GAP_MINUTES[1]}분)",
            f"남은 시간은 Submodule {submodules}개(공급 생성기 15개의 함수 목록을 돌려 씀)가 시간당 같은 바이트가 되게 "
            "공정과 무관한 함수 실행으로 채운다. 같은 Submodule 안의 함수 실행은 다른 함수끼리도 겹치지 않는다(-173)",
            "노이즈(-173)는 넣지 않는다: Step 길이는 기준값 그대로이고 쉬는 구간·복구 오류·빈 줄이 없다",
        ],
        "synthetic_assumption": True, "hardware_root_cause_verified": False,
    }
    (output / "truth").mkdir()
    (output / "truth" / "processes.jsonl").write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in processes),
                                                      encoding="utf-8", newline="\n")
    write_json(output / "truth" / "metadata.json", metadata)
    return metadata


def write_demo_readme(output: Path, meta: dict) -> None:
    """멘토 시연용 설정 안내와 정답 메모. 근거 위치는 incidents.json에서 그대로 옮긴다."""
    incidents = json.loads((output / "truth" / "incidents.json").read_text(encoding="utf-8"))
    day = meta["start_date"]
    lines = [
        "# SHERLOG 시연용 예시 로그", "",
        "합성 데이터다. 실제 설비 로그가 아니며, 원인은 모두 가설이다(로그에 없는 HW 원인은 확정하지 않는다).",
        f"생성: `python log_generator/generate_site.py --demo` (시드 {meta['seed']}). 같은 명령이면 같은 파일이 나온다.", "",
        "## 분석 설정", "",
        "이 폴더를 `D:\\SHERLOG_DEMO`에 풀었다고 할 때의 값이다. 다른 곳에 풀었으면 앞부분만 바꾼다.", "",
        "모듈 폴더 이름(`PM1`)과 로그 줄에 적힌 PM 이름(`Module1`)은 일부러 다르게 만들었다. 실제 설비도 다를 수 있다.", "",
        "| 설비 ID | 모듈 폴더 | 로그에 적힌 PM 이름 | 로그 경로 | 별칭(알람에 적힌 이름) |", "|---|---|---|---|---|",
    ]
    lines += [f"| {item['equipment_id']} | {item['folder']} | {item['pm']} | "
              f"`D:\\SHERLOG_DEMO\\{item['path_template'].replace('/', chr(92))}` | {item['alarm_pm']} |" for item in meta["pms"]]
    folders = {item["pm"]: item["folder"] for item in meta["pms"]}
    lines += ["", f"- 알람 파일(설비 {', '.join(meta['alarm_roots'])}): "
              + ", ".join(f"`D:\\SHERLOG_DEMO\\{root}\\{{날짜}}.log`" for root in meta["alarm_roots"].values()),
              "- 자료 종류: 합성(`SYNTHETIC`), 가림 범위: 없음(합성 데이터)",
              f"- 분석할 날짜: {day} (PM마다 하루 전체)", "",
              "## 나와야 하는 사건", ""]
    for no, inc in enumerate(incidents, 1):
        title, expect = DEMO_TEXT.get(inc["scenario"], (inc["scenario_type"], ""))
        start = inc["process_start"]
        lines += [f"### {no}. {folders[inc['pm']]}({inc['pm']}) · {start['ts'][11:16]} 시작 공정 · {title}", "",
                  f"- 공정: PROC {inc['recipe']}, 결과 {inc['expected_process_status']} — `{start['evidence'][0]}`",
                  f"- 무엇이 보여야 하나: {expect}"]
        for label, refs in (("핵심 오류", inc["core_errors"]), ("관련 알람", inc["related_alarms"]),
                            ("전파", inc["propagation"]), ("사건이 아닌 복구 오류", inc["recovered_errors"])):
            lines += [f"- {label}: `{r['message']}` — " + ", ".join(f"`{e}`" for e in r["evidence"]) for r in refs]
        if inc["investigation_target"]:
            target = inc["investigation_target"]
            lines.append(f"- 확인할 곳: Step {target['step_number']}의 {target['submodule']} `{target['function']}`")
        lines.append("")
    total = sum(item["proc_runs"] for item in meta["pms"])
    lines += ["## 사건이 아닌 것", "",
              f"- 나머지 PROC {total - len(incidents)}건과 그 뒤 POST는 모두 정상(SUCCESS)이다.",
              *noise_notes(output),
              "- 근거 위치는 이 폴더 기준 `날짜 폴더/모듈 폴더/파일:행`(알람은 `alarm/날짜.log:행`)이다. "
              "줄별 정답은 `truth/labels.jsonl`, 사건 정답은 `truth/incidents.json`."]
    (output / "README.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def noise_notes(output: Path) -> list[str]:
    """README의 '사건이 아닌 것' 줄(-173). 수와 값은 truth/noise.json에서 그대로 옮긴다."""
    noise = json.loads((output / "truth" / "noise.json").read_text(encoding="utf-8"))
    offsets = " · ".join(f"{pm} {ms:+d}ms" for pm, ms in noise["step_offset_ms"].items())
    notes = [f"- 공정 시간 밖 함수의 복구된 `ERROR : Timeout Error` {len(noise['recovered_errors'])}건(N5): 바로 뒤 "
             "`Retry SUCCESS.`로 복구돼 사건이 아니다.",
             f"- 공정과 무관한 알람 {len(noise['background_alarms'])}건(N4, PM마다 하루 {ALARMS_PER_DAY[0]}~{ALARMS_PER_DAY[1]}건 ACT·CLR, "
             "일부 RCV).",
             f"- PM이 2~3시간 쉬는 구간 {len(noise['idle'])}개(N2): 그 시간에는 그 PM의 로그 파일이 없다.",
             f"- 빈 줄 {len(noise['blank_lines'])}개(N1): 파서가 건너뛴다."]
    if noise["split_lines"]:
        notes.append(f"- 두 줄로 쪼개진 메시지 {len(noise['split_lines'])}개(N1): 둘째 줄은 줄 머리가 없어 못 읽은 줄로 남는다.")
    notes += [f"- Step 길이의 PM별 고정 차이(N6): {offsets}. 모두 1초보다 훨씬 작다.",
              "- 노이즈 위치는 `truth/noise.json`에 있다."]
    return notes


def write_team_readme(output: Path, meta: dict) -> None:
    """팀 세트의 등록 방법·날짜별 역할·기능마다 고를 것과 나와야 하는 것. 숫자와 근거 위치는 정답 파일에서 그대로 옮긴다."""
    def load(name):
        return json.loads((output / "truth" / name).read_text(encoding="utf-8"))

    def day(d):
        return f"{START + timedelta(days=d):%Y-%m-%d}"

    incidents, base, patch = load("incidents.json"), load("baseline_truth.json"), load("patch_diff.json")
    shift = base["shift"]
    (shifted,) = [x for x in base["items"] if x["expected_shift_ms"] and x["key"] != "process"]
    step_name = shifted["key"].split(":", 2)[2]
    folders = {item["pm"]: item["folder"] for item in meta["pms"]}
    first, compare = TEAM_BASELINE_DAYS
    p_recipe, p_step, p_seconds = PATCH_STEP
    p_sub, p_message = PATCH_WARNING
    warn = sum(d["b"] for d in patch["differences"] if d["item"] == "event_count")
    lines = [
        "# SHERLOG 팀 공통 개발용 합성 로그", "",
        "합성 데이터다. 실제 설비 로그가 아니며, 원인은 모두 가설이다.",
        "저장소의 `synthetic_logs/team`에 들어 있어 최신 `dev`를 받으면 함께 갱신된다. 손으로 고치지 말고 "
        f"`python log_generator/generate_site.py --team`(시드 {meta['seed']})으로 다시 만든다. 같은 명령이면 누구나 같은 파일을 얻는다.", "",
        "## 등록", "",
        "이 폴더가 로그 루트다. 분석 설정의 모듈 찾기에서 이 폴더를 고르면 PM1~PM3가 나온다. "
        "모듈 폴더 이름(`PM1`)과 로그 줄에 적힌 PM 이름(`Module1`)은 일부러 다르게 만들었다.", "",
        "| 모듈 폴더 | 로그에 적힌 PM 이름 | 로그 경로 | 알람 경로 | 별칭(알람에 적힌 이름) |", "|---|---|---|---|---|",
    ]
    lines += [f"| {item['folder']} | {item['pm']} | `<이 폴더>\\{{날짜}}\\{item['folder']}` | "
              f"`<이 폴더>\\{item['alarm_root']}\\{{날짜}}.log` | {item['alarm_pm']} |" for item in meta["pms"]]
    lines += ["", "로컬 Electron에 한 번에 등록하려면 `docs/architecture/DATA_HANDOFF.md` 8장의 시드 명령에서 "
              "`SHERLOG_SEED_LOGS`를 이 폴더로 둔다. 기본 프로파일(dummy-etch)로 모든 줄을 읽는다.", "",
              "## 날짜별 역할", "", "| 날짜 | 들어 있는 것 |", "|---|---|",
              f"| {day(0)} | PM마다 오류 시나리오 하나(아래 사건), 나머지 공정은 정상 |",
              f"| {day(first)} ~ {day(compare - 1)} | 정상 공정만(정상 기준 기간) |",
              f"| {day(compare)} | {shift['pm']} {shift['recipe']} PROC Step {shift['step_no']}({step_name})만 평균 "
              f"+{shift['share']:.0%}(비교 날) |",
              f"| {day(TEAM_PATCH_FROM)} | 패치 후: {p_recipe} PROC Step {p_step} +{p_seconds}초, 그 공정마다 Step {p_step} 안에 "
              f"{p_sub} `{p_message}` 줄 1개, 알람 {PATCH_ALARM[0]}이 PM마다 +{PATCH_ALARM[1]}건(그 공정 안) |", "",
              f"모든 날: Step 길이는 레시피·Step마다 정한 평균에서 σ {base['cv']:.0%}로 흔들린다. PM1은 날마다 마지막 PROC가 자정을 "
              "넘고 그 POST는 다음 날 공정이다. 사건이 아닌 노이즈는 아래 '사건이 아닌 것'에 있다.", "",
              "## 기능별로 고를 것과 나와야 하는 것", "",
              "| 기능 | 고를 것 | 나와야 하는 것 | 정답 |", "|---|---|---|---|",
              f"| 하루 분석·사건·AI 분석·타임라인 | PM1~PM3 · {day(0)} | 아래 사건 {len(incidents)}건 | `truth/incidents.json` |",
              f"| 정상 기준 만들기 | {folders[shift['pm']]} · {day(first)}~{day(compare - 1)} 분석의 {shift['recipe']} PROC 공정 | "
              f"Step {shift['step_no']} 평균 약 {shifted['set']['mean_ms'] / 1000:.0f}초, σ 약 {shifted['set']['sigma_ms'] / 1000:.1f}초 | "
              "`truth/baseline_truth.json`의 baseline |",
              f"| 편차 사건·히트맵 | 위 정상 기준으로 {folders[shift['pm']]} · {day(compare)} | Step {shift['step_no']}만 약 "
              f"+{shifted['expected_shift_ms'] / 1000:.0f}초(약 {shift['share'] / base['cv']:.0f}σ). 다른 Step은 차이 없음 | "
              "`truth/baseline_truth.json`의 compare |",
              f"| 모듈 비교 | {day(compare)}의 PM1·PM2·PM3 {shift['recipe']} PROC 공정 | {folders[shift['pm']]}의 Step "
              f"{shift['step_no']}만 약 +{shift['share']:.0%}. 다른 Step도 σ {base['cv']:.0%} 흔들림으로 5% 근처 색이 몇 칸 나올 수 있다 "
              "| 위와 같음 |",
              f"| 패치 전후 비교 | 같은 PM의 {day(compare - 1)}(전)·{day(TEAM_PATCH_FROM)}(후) 분석에서 {p_recipe} · PROC 공정. "
              f"{day(compare)}은 {folders[shift['pm']]} Step이 늘어난 날이라 패치 전으로 쓰지 않는다 | {p_recipe} PROC Step {p_step} "
              f"+{p_seconds}초, WARNING 줄이 고른 B 공정마다 1줄 새로 생김(세 PM 합계 {warn}줄), 알람 {PATCH_ALARM[0]}이 PM마다 "
              f"{PATCH_ALARM[1]}건 B 공정 안에 새로 남(A 공정 안에 그 알람이 우연히 있으면 증가) | `truth/patch_diff.json` |",
              "| 자정 넘김 | PM1 · 아무 날 | 마지막 PROC의 End는 다음 날 파일에, 그 POST는 다음 날 공정 | `truth/processes.jsonl` |", "",
              "패치 비교는 고른 공정의 Run~End 안만 본다(공정 밖 줄·알람은 세지 않는다). 그래서 패치 차이는 모두 패치한 레시피 "
              "PROC 공정 안에 넣었다.", "",
              f"## {day(0)} 사건", ""]
    for no, inc in enumerate(incidents, 1):
        title, expect = DEMO_TEXT.get(inc["scenario"], (inc["scenario_type"], ""))
        start = inc["process_start"]
        lines += [f"### {no}. {folders[inc['pm']]}({inc['pm']}) · {start['ts'][11:16]} 시작 공정 · {title}", "",
                  f"- 공정: PROC {inc['recipe']}, 결과 {inc['expected_process_status']} — `{start['evidence'][0]}`",
                  f"- 무엇이 보여야 하나: {expect}"]
        lines += [f"- 핵심 오류: `{r['message']}` — " + ", ".join(f"`{e}`" for e in r["evidence"]) for r in inc["core_errors"]]
        lines += [f"- 관련 알람: `{r['message']}` — " + ", ".join(f"`{e}`" for e in r["evidence"]) for r in inc["related_alarms"]]
        lines.append("")
    lines += ["## 사건이 아닌 것", "", *noise_notes(output), "",
              "## 정답 파일", "",
              "- `truth/labels.jsonl`: 모든 줄의 필드 정답, `truth/processes.jsonl`: 공정(PROC·POST 따로) 하나에 한 줄",
              "- `truth/incidents.json`: 사건 정답(근거는 이 폴더 기준 `날짜/모듈 폴더/파일:행`, 알람은 `알람 폴더/날짜.log:행`)",
              f"- `truth/baseline_truth.json`: 기준 기간 {', '.join(base['baseline_dates'])} · 비교 날 {', '.join(base['compare_dates'])}의 "
              "항목별 수·평균·σ와 기대 차이",
              f"- `truth/patch_diff.json`: {day(TEAM_PATCH_FROM)}의 기대 차이",
              "- `truth/noise.json`: 노이즈(N1 빈 줄·N2 쉬는 구간·N4 알람·N5 복구 오류의 위치, N6 PM별 Step 차이)",
              "- `truth/metadata.json`: 권장 설정값(`alarm_roots`, `pm_aliases`)"]
    (output / "README.md").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--pms", type=int, default=3)
    parser.add_argument("--days", type=int, help="기본 2일(--ab는 1일, --baseline은 3일)")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--normal-variation", type=float, default=0.15)
    parser.add_argument("--demo", action="store_true", help="멘토 시연용: 설비 1 · PM 3 · 1일 · PM마다 오류 시나리오 1건 + README")
    parser.add_argument("--day", action="store_true", help="실제 규모 하루(-175): PM마다 약 --size-mb, 공정 정답만")
    parser.add_argument("--size-mb", type=float, default=176)
    parser.add_argument("--submodules", type=int, default=90)
    parser.add_argument("--ab", action="store_true", help="패치 전후 비교용(-211): <output>/A · <output>/B, 기대 차이는 B/truth/patch_diff.json")
    parser.add_argument("--baseline", action="store_true", help="정상 기준 세트(-240): Step 길이 σ = 평균 × --cv, 마지막 날은 비교 기간")
    parser.add_argument("--cv", type=float, default=0.05)
    parser.add_argument("--team", action="store_true", help="팀 공통 로컬 개발용(-306): PM 3 · 5일 한 사이트에 사건·정상 기준·비교·패치 날 + README")
    args = parser.parse_args()
    if args.team:
        output = args.output or PROJECT_ROOT / "synthetic_logs" / "team"  # 저장소에 올려 팀이 같이 쓴다
        meta = generate_team(output, seed=args.seed, variation=args.normal_variation, cv=args.cv)
    elif args.demo:
        output = args.output or PROJECT_ROOT / "datasets" / "demo"
        meta = generate_site(output, pms=3, days=1, seed=args.seed, variation=args.normal_variation,
                             alarm_layout="equipment", scenarios=DEMO_SCENARIOS)
        write_demo_readme(output, meta)
    elif args.day:
        output = args.output or PROJECT_ROOT / "datasets" / "site-day"
        meta = generate_site_day(output, pms=args.pms, seed=args.seed, variation=args.normal_variation,
                                 size_mb=args.size_mb, submodules=args.submodules)
    elif args.ab:
        output = args.output or PROJECT_ROOT / "datasets" / "patch-ab"
        meta = generate_ab(output, pms=args.pms, days=1 if args.days is None else args.days, seed=args.seed,
                           variation=args.normal_variation)
    elif args.baseline:
        output = args.output or PROJECT_ROOT / "datasets" / "baseline-set"
        meta = generate_baseline(output, pms=args.pms, days=3 if args.days is None else args.days, seed=args.seed,
                                 variation=args.normal_variation, cv=args.cv)
    else:
        output = args.output or PROJECT_ROOT / "datasets" / "site-small"
        meta = generate_site(output, pms=args.pms, days=2 if args.days is None else args.days, seed=args.seed,
                             variation=args.normal_variation)
    for item in meta["pms"]:
        extra = f", {item['scenario']}" if item.get("scenario") else ""
        if "files" in item:
            extra += f", 파일 {item['files']:,}개 · {item['lines']:,}줄 · {item['bytes'] / 2**20:.1f}MB"
        print(f"{item['pm']}: PROC {item['proc_runs']}, POST {item['post_runs']}{extra}")
    print(f"-> {output}")


if __name__ == "__main__":
    main()
