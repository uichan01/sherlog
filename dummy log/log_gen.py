import random
import hashlib
import os
from datetime import datetime, timedelta

# ============================================================
# 설정
# ============================================================
CONFIG = {
    "output_dir": "dummy_logs",
    "num_days": 1,              # 생성할 로그의 일수
    "logs_per_day": 300,        # 하루에 생성할 독립 함수 실행 세션 수
    "process_chains_per_day": 3,   # 하루에 생성할 PROCESS 체인 수
    # 체인 내 프로세스 반복 간격(초) 범위 — 체인마다 하나를 뽑아 고정 사용 (5분 이내)
    "process_interval_sec": (30, 300),
    # FUNC_FNC_PROC 시나리오 선택:
    #   "success" : 모든 체인이 끝까지 정상 반복 (중단 없음)
    #   "error"   : 모든 체인이 중간에 한 번 ABORTED 후 종료
    #   "mixed"   : 체인 단위로 정상/비정상 랜덤 혼합
    "process_scenario": "success",
    "start_time": datetime(2026, 10, 6, 8, 0, 0),
    "seed": 42,                 # 재현 가능성을 위한 시드 (None이면 랜덤)
}

if CONFIG["seed"] is not None:
    random.seed(CONFIG["seed"])

# ============================================================
# 가상 장비 데이터 (실제 사내 정보와 무관한 더미값)
# ============================================================
MODULES = ["Module1"]

SUBMODULES = {
    "Module1": [
        "Submodule1",  "Submodule2",  "Submodule3",  "Submodule4",  "Submodule5",
        "Submodule6",  "Submodule7",  "Submodule8",  "Submodule9",  "Submodule10",
        "Submodule11", "Submodule12", "Submodule13", "Submodule14", "Submodule15",
    ],
}

FUNCTIONS = {
    "Module1": {
        "Submodule1":  [("FUNCTION1", ["arg1"]), ("FUNCTION10", []), ("FUNCTION101", ["arg1", "arg2"]), ("FUNCTION102", []), ("FUNCTION103", ["arg1"])],
        "Submodule2":  [("FUNCTION2", []), ("FUNCTION5", ["arg1", "arg2"]), ("FUNCTION104", []), ("FUNCTION105", ["arg1"]), ("FUNCTION106", [])],
        "Submodule3":  [("FUNCTION6", []), ("FUNCTION7", ["arg1"]), ("FUNCTION107", ["arg1", "arg2", "arg3"]), ("FUNCTION108", []), ("FUNCTION109", ["arg1"])],
        "Submodule4":  [("FUNCTION3", []), ("FUNCTION8", ["arg1", "arg2", "arg3"]), ("FUNCTION110", []), ("FUNCTION111", ["arg1"]), ("FUNCTION112", [])],
        "Submodule5":  [("FUNCTION4", ["arg1", "arg2", "arg3"]), ("FUNCTION9", []), ("FUNCTION113", []), ("FUNCTION114", ["arg1", "arg2"]), ("FUNCTION115", [])],
        "Submodule6":  [("FUNCTION20", []), ("FUNCTION21", ["arg1"]), ("FUNCTION116", ["arg1"]), ("FUNCTION117", []), ("FUNCTION118", ["arg1", "arg2"])],
        "Submodule7":  [("FUNCTION22", ["arg1", "arg2"]), ("FUNCTION23", []), ("FUNCTION119", []), ("FUNCTION120", ["arg1"]), ("FUNCTION121", [])],
        "Submodule8":  [("FUNCTION24", []), ("FUNCTION25", ["arg1"]), ("FUNCTION122", ["arg1", "arg2"]), ("FUNCTION123", []), ("FUNCTION124", [])],
        "Submodule9":  [("FUNCTION26", ["arg1"]), ("FUNCTION27", []), ("FUNCTION125", []), ("FUNCTION126", ["arg1"]), ("FUNCTION127", ["arg1", "arg2"])],
        "Submodule10": [("FUNCTION28", []), ("FUNCTION29", ["arg1", "arg2"]), ("FUNCTION128", ["arg1"]), ("FUNCTION129", []), ("FUNCTION130", [])],
        "Submodule11": [("FUNCTION30", ["arg1"]), ("FUNCTION31", []), ("FUNCTION131", []), ("FUNCTION132", ["arg1", "arg2"]), ("FUNCTION133", [])],
        "Submodule12": [("FUNCTION32", []), ("FUNCTION33", ["arg1"]), ("FUNCTION134", ["arg1"]), ("FUNCTION135", []), ("FUNCTION136", ["arg1", "arg2"])],
        "Submodule13": [("FUNCTION34", ["arg1", "arg2"]), ("FUNCTION35", []), ("FUNCTION137", []), ("FUNCTION138", ["arg1"]), ("FUNCTION139", [])],
        "Submodule14": [("FUNCTION36", []), ("FUNCTION37", ["arg1"]), ("FUNCTION140", ["arg1", "arg2"]), ("FUNCTION141", []), ("FUNCTION142", [])],
        "Submodule15": [("FUNCTION38", ["arg1"]), ("FUNCTION39", []), ("FUNCTION143", ["arg1"]), ("FUNCTION144", ["arg1", "arg2"]), ("FUNCTION145", [])],
    },
}

# FUNC_FNC_PROC 전용 설정
PROC_MODULE = "Module1"
PROC_SUBMODULE = "FUNC_FNC_PROC"
PROC_FILE_NAME = "I-Func_code.cpp"

# 레시피 스텝 후보
PROCESS_STEPS = [
    "Pressure", "Ramp1", "Ramp2", "STEPNAME4", "STEPNAME5", "STEPNAME6",
    "Etch", "STEPNAME8", "STEPNAME9", "Dechuck",
]

# 프로세스 실행용 더미 데이터 (실제 사내 정보와 무관)
DUMMY_LOT_IDS = ["DUMMYLOT001", "DUMMYLOT002", "DUMMYLOT003"]
DUMMY_WAFER_SUFFIX = ["A01", "A02", "A03", "B01", "B02"]

# 에러 시나리오 (메시지, 가중치)
ERROR_CASES = [
    ("WaitSeconds Error",        20),
    ("Timeout Error",            15),
    ("Interlock Error",           8),
    ("Sensor Read Error",         7),
    ("Motion Error",              6),
    ("Vacuum Error",              5),
    ("Temperature Out of Range",  4),
    ("Robot Position Error",      3),
    ("Wafer Not Detected",        3),
    ("Alarm 1024 : Door Open",    2),
    ("Alarm 2048 : EMO Pressed",  1),
]

RECIPE_NAMES = ["TEST_RCP_01", "TEST_RCP_02", "TEST_RCP_03"]
WAFER_IDS = list(range(1, 26))

FILE_NAMES = ["I-Func_code.cpp"]

# subfunction별 기본 실행시간 (ms)
SUBFUNC_BASE_MS = {1: 15, 2: 25, 3: 40, 4: 60, 5: 90}
SUBFUNC_JITTER_MS = 3
ERROR_DELAY_MS = (300, 5000)

# ============================================================
# 레시피별 스텝/함수 매핑 (결정적: 같은 레시피명 → 항상 같은 함수들)
# ============================================================
def _recipe_seed(recipe_name):
    h = hashlib.md5(recipe_name.encode("utf-8")).hexdigest()
    return int(h, 16) % (2 ** 32)

def build_recipe_steps():
    """
    레시피명 → 스텝 리스트 매핑.
    각 스텝은 (스텝명, [(서브모듈, 함수명, 인자리스트), ...]) 형태이며,
    한 스텝에서 1~4개의 서브모듈 함수가 병렬로 호출됨.
    같은 레시피는 항상 같은 함수를 호출함.
    """
    result = {}
    for recipe in RECIPE_NAMES:
        rng = random.Random(_recipe_seed(recipe))
        module = PROC_MODULE
        num_steps = rng.randint(8, 12)
        steps = []
        for _ in range(num_steps):
            step_name = rng.choice(PROCESS_STEPS)
            k = rng.randint(1, 4)
            chosen_subs = rng.sample(SUBMODULES[module], k)
            execs = []
            for s in chosen_subs:
                fname, fargs = rng.choice(FUNCTIONS[module][s])
                execs.append((s, fname, fargs))
            steps.append((step_name, execs))
        result[recipe] = steps
    return result

RECIPE_STEPS = build_recipe_steps()

# ============================================================
# 유틸리티
# ============================================================
def weighted_choice(pairs):
    values, weights = zip(*pairs)
    return random.choices(values, weights=weights, k=1)[0]

def fmt_ts(dt):
    """[2026/10/06 17:04:45.683] 형식"""
    return dt.strftime("[%Y/%m/%d %H:%M:%S.") + f"{dt.microsecond // 1000:03d}]"

def fmt_loc(line_no, file_name):
    """(  193-I-Func_code.cpp     ) 형식"""
    return f"( {line_no:>4}-{file_name:<20} )"

def jitter_ms(ms_range):
    return timedelta(milliseconds=random.randint(*ms_range))

def get_hour_key(dt):
    return (dt.year, dt.month, dt.day, dt.hour)

def day_to_str(hour_key):
    y, m, d, h = hour_key
    return f"{y:04d}{m:02d}{d:02d}"

def hour_to_str(hour_key):
    y, m, d, h = hour_key
    return f"{h:02d}"

def make_entry(dt, module, submodule, loc, message):
    """
    로그 엔트리. 위치정보(loc)와 메시지(message)를 분리해 저장.
      - 서브모듈 파일: ts[module] loc message
      - sequence     : ts[module] message  (loc은 아예 붙이지 않음)
    """
    return (dt, module, submodule, loc, message)

# ============================================================
# 함수 실행 세션 생성기
# ============================================================
def generate_function_session(module, submodule, start_dt, entries, force_success=None):
    """
    하나의 함수 실행 세션(Run → 중간로그 → End)을 생성.
    (종료시각, 결과상태, 에러메시지)를 반환.

    - force_success=True  : 무조건 [SUCCESS]로 종료 (프로세스 정상 케이스용)
    - force_success=False : 무조건 에러로 [ABORTED] 종료 (프로세스 실패 케이스용)
    - force_success=None  : 가중치에 따라 정상/에러/타임아웃 랜덤 (독립 실행 세션용)

    실행시간 규칙:
      - 정상: subfunction별 SUBFUNC_BASE_MS 고정 시간 ± 작은 지터 → 실행시간 일정
      - 실패: 에러 발생 전까지 ERROR_DELAY_MS 범위의 긴 시간 → 정상과 큰 차이
    """
    dt = start_dt
    func_name, args = random.choice(FUNCTIONS[module][submodule])
    args_str = (" " + " ".join(args)) if args else ""
    file_name = random.choice(FILE_NAMES)
    line_run = random.randint(100, 900)

    if force_success is True:
        scenario = "normal"
    elif force_success is False:
        scenario = weighted_choice([("error", 70), ("timeout", 30)])
    else:
        scenario = weighted_choice([("normal", 75), ("error", 18), ("timeout", 7)])

    # Run 로그
    entries.append(make_entry(
        dt, module, submodule, fmt_loc(line_run, file_name),
        f"[{submodule}] ===> Run {func_name}{args_str} mode."))
    dt += jitter_ms((1, 50))

    if scenario == "normal":
        for _ in range(random.randint(1, 4)):
            sub_no = random.randint(1, 5)
            sub = f"subfunction{sub_no}"
            base = SUBFUNC_BASE_MS[sub_no]

            entries.append(make_entry(
                dt, module, submodule, fmt_loc(random.randint(300, 900), file_name),
                f"{sub} Start."))

            dt += timedelta(milliseconds=base + random.randint(-SUBFUNC_JITTER_MS, SUBFUNC_JITTER_MS))

            value_log = random.choice([
                f"submodule{random.randint(1, 5)} volt : {round(random.uniform(0, 400), 1)}",
                f"submodule{random.randint(1, 5)} temp : {round(random.uniform(20, 350), 1)}",
                f"submodule{random.randint(1, 5)} pressure : {round(random.uniform(0.001, 760), 3)} Torr",
                f"wafer id : Wafer{random.choice(WAFER_IDS):02d}",
                f"recipe : {random.choice(RECIPE_NAMES)}",
                "...",
            ])
            entries.append(make_entry(
                dt, module, submodule, fmt_loc(random.randint(300, 999), file_name),
                value_log))
            dt += timedelta(milliseconds=random.randint(1, SUBFUNC_JITTER_MS))

            entries.append(make_entry(
                dt, module, submodule, fmt_loc(random.randint(300, 900), file_name),
                f"{sub} End."))
            dt += timedelta(milliseconds=random.randint(1, SUBFUNC_JITTER_MS))

        runtime = round(random.uniform(0.001, 45.0), 3)
        entries.append(make_entry(
            dt, module, submodule, fmt_loc(random.randint(200, 400), file_name),
            f"Runtime is {runtime}(sec)"))
        dt += jitter_ms((1, 10))

        entries.append(make_entry(
            dt, module, submodule,
            fmt_loc(line_run + random.randint(1, 30), file_name),
            f"[{submodule}] ===> End {func_name} mode [SUCCESS]"))
        dt += jitter_ms((1, 10))

        return dt, "SUCCESS", None

    elif scenario == "error":
        err_msg = weighted_choice(ERROR_CASES)
        sub_no = random.randint(1, 5)
        sub = f"subfunction{sub_no}"

        # 진행 중이던 로그 (정상과 동일한 일정 시간으로 진행)
        for _ in range(random.randint(0, 2)):
            done_no = random.randint(1, 5)
            done = f"subfunction{done_no}"
            entries.append(make_entry(
                dt, module, submodule, fmt_loc(random.randint(300, 900), file_name),
                f"{done} Start."))
            dt += timedelta(milliseconds=SUBFUNC_BASE_MS[done_no] + random.randint(-SUBFUNC_JITTER_MS, SUBFUNC_JITTER_MS))
            entries.append(make_entry(
                dt, module, submodule, fmt_loc(random.randint(300, 900), file_name),
                f"{done} End."))
            dt += timedelta(milliseconds=random.randint(1, SUBFUNC_JITTER_MS))

        # 실패하는 subfunction: 정상보다 훨씬 오래 걸린 후 에러
        entries.append(make_entry(
            dt, module, submodule, fmt_loc(random.randint(300, 900), file_name),
            f"{sub} Start."))
        dt += timedelta(milliseconds=random.randint(*ERROR_DELAY_MS))

        entries.append(make_entry(
            dt, module, submodule, fmt_loc(random.randint(100, 999), file_name),
            f"ERROR : {err_msg}"))
        dt += jitter_ms((1, 20))

        entries.append(make_entry(
            dt, module, submodule, fmt_loc(random.randint(100, 999), file_name),
            f"[{submodule}] ===> End {func_name} mode [ABORTED]"))
        dt += jitter_ms((1, 10))

        return dt, "ABORTED", err_msg

    else:  # timeout
        timeout_ms = random.choice([3000, 5000, 10000, 30000, 60000])
        sub_no = random.randint(1, 5)
        sub = f"subfunction{sub_no}"

        entries.append(make_entry(
            dt, module, submodule, fmt_loc(random.randint(300, 900), file_name),
            f"{sub} Start."))
        dt += timedelta(milliseconds=timeout_ms)

        entries.append(make_entry(
            dt, module, submodule, fmt_loc(random.randint(100, 999), file_name),
            f"ERROR : Timeout occurred ({timeout_ms}ms) - {sub}"))
        dt += jitter_ms((1, 10))

        entries.append(make_entry(
            dt, module, submodule, fmt_loc(random.randint(100, 999), file_name),
            f"[{submodule}] ===> End {func_name} mode [ABORTED]"))
        dt += jitter_ms((1, 10))

        return dt, "ABORTED", f"Timeout occurred ({timeout_ms}ms)"


# ============================================================
# FUNC_FNC_PROC (프로세스 실행) 세션 생성기
# ============================================================
def generate_process_session(start_dt, entries, scenario="success", recipe=None):
    """
    FUNC_FNC_PROC 프로세스 실행 세션 1회를 생성.

    구조:
      - 레시피별로 RECIPE_STEPS의 스텝/함수를 사용 (같은 레시피 → 같은 함수)
      - 각 스텝에서 1~4개의 서브모듈 함수가 병렬로 호출됨
        (시작은 거의 동시, 실행시간이 각각 다름 → 종료 순서는 호출 순서와 다를 수 있음)
      - 병렬 함수 중 하나라도 [ABORTED]면:
          FUNC_FNC_PROC가 ERROR → End [ABORTED] → Run ABORTED. 후 즉시 중단
      - 모두 SUCCESS면 다음 스텝 진행

    반환: (종료시각, 상태) 튜플
    """
    module = PROC_MODULE
    sub = PROC_SUBMODULE
    dt = start_dt

    lot_id = random.choice(DUMMY_LOT_IDS)
    wafer_suffix = random.choice(DUMMY_WAFER_SUFFIX)
    pj_id = f"{lot_id}_PJ{random.randint(1, 3)}"
    job_ts = dt.strftime("%y%m%d%H%M%S")
    proc_mode = "RUN"
    slot_no = random.randint(0, 24)

    run_args = (
        f"[(@RMS@)]{pj_id}@{job_ts}/{module}/{proc_mode}/Process/{module}/Process/"
        f"{recipe.split('_')[0]}/{recipe}.rcp "
        f"{lot_id}.{wafer_suffix} {lot_id} {slot_no}"
    )

    recipe_steps = RECIPE_STEPS[recipe]

    # 1) Run PROCESS 로그
    entries.append(make_entry(
        dt, module, sub, fmt_loc(random.randint(100, 999), PROC_FILE_NAME),
        f"[{sub}] ===> Run PROCESS  {run_args} mode."))
    dt += timedelta(milliseconds=random.randint(100, 500))

    # 2) 초기 체크 로그
    entries.append(make_entry(
        dt, module, sub, fmt_loc(random.randint(100, 999), PROC_FILE_NAME),
        f"[{sub}] TempChk => Disabled!"))
    dt += timedelta(milliseconds=random.randint(1, 10))

    entries.append(make_entry(
        dt, module, sub, fmt_loc(random.randint(100, 999), PROC_FILE_NAME),
        f"===> [{sub}] WaitEndALC is MODE_SUCCESS.."))
    dt += timedelta(seconds=random.randint(1, 3))

    # 3) Prepare Process
    entries.append(make_entry(
        dt, module, sub, fmt_loc(random.randint(100, 999), PROC_FILE_NAME),
        f"===> [{sub}] Run Prepare Process."))
    dt += timedelta(seconds=random.uniform(1, 10),
                    milliseconds=random.randint(0, 999))

    # 4) 실패 스텝 결정
    if scenario == "success":
        fail_step_no = None
    else:
        fail_step_no = random.randint(1, len(recipe_steps))

    # 5) 스텝 실행
    for step_no, (step_name, execs) in enumerate(recipe_steps, start=1):
        entries.append(make_entry(
            dt, module, sub, fmt_loc(random.randint(100, 999), PROC_FILE_NAME),
            f"===> [{sub}] Run {step_no} Step [{step_name}] Process."))
        dt += jitter_ms((10, 100))

        step_start = dt
        results = []

        # --- 병렬 함수 호출 ---
        for i, (exec_sub, exec_func, exec_args) in enumerate(execs):
            f_start = step_start + timedelta(
                milliseconds=i * random.randint(20, 60) + random.randint(0, 30))

            if fail_step_no is None or step_no < fail_step_no:
                force = True
            elif step_no == fail_step_no:
                force = (i != len(execs) - 1)   # 마지막 함수만 실패
            else:
                force = True

            end_dt, status, err_msg = generate_function_session(
                module, exec_sub, f_start, entries, force_success=force)
            results.append((end_dt, status, err_msg, exec_sub, exec_func))

        step_end = max(r[0] for r in results)

        aborted = [r for r in results if r[1] == "ABORTED"]
        if aborted:
            _, _, err_msg, a_sub, a_func = aborted[0]

            entries.append(make_entry(
                dt, module, sub, fmt_loc(random.randint(100, 999), PROC_FILE_NAME),
                f"[{sub}] ERROR : {err_msg} "
                f"(Step {step_no} [{step_name}], {a_sub} {a_func})"))
            dt += timedelta(milliseconds=random.randint(1, 20))

            entries.append(make_entry(
                dt, module, sub, fmt_loc(random.randint(100, 999), PROC_FILE_NAME),
                f"[{sub}] ===> End  mode [ABORTED]"))
            dt += timedelta(seconds=random.randint(1, 2))

            entries.append(make_entry(
                dt, module, sub, fmt_loc(random.randint(100, 999), PROC_FILE_NAME),
                f"===> [{sub}] Run ABORTED."))
            dt += timedelta(milliseconds=random.randint(1, 100))
            return dt, "ABORTED"

        dt = step_end + timedelta(milliseconds=random.randint(10, 100))

    # 6) Post Process
    entries.append(make_entry(
        dt, module, sub, fmt_loc(random.randint(100, 999), PROC_FILE_NAME),
        f"===> [{sub}] Run Post Process"))
    dt += timedelta(milliseconds=random.randint(100, 800))

    # 7) End [SUCCESS]
    entries.append(make_entry(
        dt, module, sub, fmt_loc(random.randint(100, 999), PROC_FILE_NAME),
        f"[{sub}] ===> End  mode [SUCCESS]"))
    dt += timedelta(seconds=1)

    # 8) Run SUCCESS
    entries.append(make_entry(
        dt, module, sub, fmt_loc(random.randint(100, 999), PROC_FILE_NAME),
        f"===> [{sub}] Run SUCCESS."))
    dt += timedelta(milliseconds=random.randint(1, 100))

    return dt, "SUCCESS"


def generate_alarm_log(module, dt, entries):
    alarm = weighted_choice(ERROR_CASES)
    alarm_id = random.randint(1000, 9999)

    entries.append(make_entry(
        dt, module, "Submodule1",
        fmt_loc(random.randint(100, 999), "I-Alarm_code.cpp"),
        f"ALARM OCCURRED : [{alarm_id}] {alarm}"))
    dt += timedelta(seconds=random.randint(5, 300))
    entries.append(make_entry(
        dt, module, "Submodule1",
        fmt_loc(random.randint(100, 999), "I-Alarm_code.cpp"),
        f"ALARM CLEARED : [{alarm_id}] {alarm}"))
    return dt

# ============================================================
# 프로세스 체인 생성기
# ============================================================
def generate_process_chain(chain_start, entries, scenario):
    """
    하나의 프로세스 체인을 생성.
    같은 레시피의 PROCESS가 일정한 간격(interval)으로 반복 실행되며,
    - scenario="success": 정해진 횟수만큼 모두 성공하고 종료
    - scenario="error"  : 중간 어느 회차에서 ABORTED되면 체인이 거기서 끝남
    체인 내 간격은 5분 이내의 일정한 값 (30~300초 중 체인당 하나를 뽑아 고정)
    """
    recipe = random.choice(RECIPE_NAMES)
    interval = random.randint(*CONFIG["process_interval_sec"])
    max_runs = random.randint(3, 8)

    if scenario == "success":
        fail_run = None
        total_runs = max_runs
    else:
        fail_run = random.randint(2, max_runs)
        total_runs = fail_run

    dt = chain_start
    final_status = "SUCCESS"

    for run_no in range(1, total_runs + 1):
        if run_no > 1:
            dt = dt + timedelta(seconds=interval)

        end_dt, status = generate_process_session(
            dt, entries, scenario=("success" if run_no != fail_run else "error"),
            recipe=recipe)

        if status == "ABORTED":
            final_status = "ABORTED"
            break

        dt = end_dt

    return dt, recipe, interval, final_status

# ============================================================
# 메인 생성 로직
# ============================================================
def generate_logs():
    if CONFIG["seed"] is not None:
        random.seed(CONFIG["seed"])

    out_dir = CONFIG["output_dir"]
    os.makedirs(out_dir, exist_ok=True)

    all_entries = []  # (dt, module, submodule, loc, message)
    base_dt = CONFIG["start_time"]
    proc_scenario = CONFIG["process_scenario"]

    for day in range(CONFIG["num_days"]):
        day_start = base_dt + timedelta(days=day)

        # 독립 함수 실행 세션 생성
        for _ in range(CONFIG["logs_per_day"]):
            module = random.choice(MODULES)
            submodule = random.choice(SUBMODULES[module])
            dt = day_start + timedelta(
                hours=random.randint(8, 19),
                minutes=random.randint(0, 59),
                seconds=random.randint(0, 59),
                milliseconds=random.randint(0, 999),
            )
            dt, _, _ = generate_function_session(module, submodule, dt, all_entries)

        # FUNC_FNC_PROC 프로세스 체인 생성
        for _ in range(CONFIG["process_chains_per_day"]):
            chain_start = day_start + timedelta(
                hours=random.randint(8, 19),
                minutes=random.randint(0, 59),
                seconds=random.randint(0, 59),
                milliseconds=random.randint(0, 999),
            )
            if proc_scenario == "mixed":
                chain_scenario = weighted_choice([("success", 70), ("error", 30)])
            else:
                chain_scenario = proc_scenario
            generate_process_chain(chain_start, all_entries, chain_scenario)

        # 알람 로그 추가
        for _ in range(random.randint(3, 10)):
            module = random.choice(MODULES)
            dt = day_start + timedelta(hours=random.randint(8, 19),
                                       minutes=random.randint(0, 59))
            generate_alarm_log(module, dt, all_entries)

    # ---------- 전체 시각순 정렬 ----------
    all_entries.sort(key=lambda x: x[0])

    # ---------- 서브모듈별 + 시간별 파일 분리 출력 ----------
    submodule_files = {}
    seq_files = {}  # hour_key -> [lines]

    for dt, module, submodule, loc, message in all_entries:
        hour_key = get_hour_key(dt)

        # 서브모듈 파일: 위치정보 포함
        full_line = f"{fmt_ts(dt)}[{module}] {loc} {message}"
        submodule_files.setdefault((module, submodule), {}) \
                       .setdefault(hour_key, []).append(full_line)

        # sequence: 위치정보 없이 메시지만
        #   - FUNC_FNC_PROC의 모든 로그 포함
        #   - 그 외 서브모듈은 Run/End 라인만
        seq_line = f"{fmt_ts(dt)}[{module}] {message}"
        if submodule == PROC_SUBMODULE:
            seq_files.setdefault(hour_key, []).append(seq_line)
        elif ("===> Run " in message) or ("===> End " in message):
            seq_files.setdefault(hour_key, []).append(seq_line)

    # 서브모듈 파일 저장
    total_files = 0
    for (module, submodule), hours in submodule_files.items():
        for hour_key in sorted(hours.keys()):
            day_dir = os.path.join(out_dir, day_to_str(hour_key))
            os.makedirs(day_dir, exist_ok=True)
            filename = os.path.join(
                day_dir,
                f"{submodule}_{hour_to_str(hour_key)}.log")
            with open(filename, "w", encoding="utf-8") as f:
                f.write("\n".join(hours[hour_key]) + "\n")
            total_files += 1
        print(f"  {submodule}: {sum(len(v) for v in hours.values())} lines, "
              f"{len(hours)} hour files")

    # sequence 파일 저장
    seq_count = 0
    for hour_key in sorted(seq_files.keys()):
        day_dir = os.path.join(out_dir, day_to_str(hour_key))
        os.makedirs(day_dir, exist_ok=True)
        filename = os.path.join(
            day_dir,
            f"sequence_{hour_to_str(hour_key)}.log")
        with open(filename, "w", encoding="utf-8") as f:
            f.write("\n".join(seq_files[hour_key]) + "\n")
        seq_count += len(seq_files[hour_key])
    print(f"  sequence: {seq_count} lines, {len(seq_files)} hour files")

    print(f"\nGenerated {len(all_entries)} total log lines "
          f"across {total_files} submodule files + {len(seq_files)} sequence files.")

if __name__ == "__main__":
    # 1차 실행: 정상 케이스
    CONFIG["process_scenario"] = "success"
    CONFIG["output_dir"] = "dummy_logs_success"
    generate_logs()

    # 2차 실행: 비정상 케이스
    CONFIG["process_scenario"] = "error"
    CONFIG["output_dir"] = "dummy_logs_error"
    generate_logs()
